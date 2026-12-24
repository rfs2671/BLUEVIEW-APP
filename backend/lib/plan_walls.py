"""Walls by type: linear feet of each wall type, read from the plan's own wall
layer, the wall-type tags, and the viewport's VERIFIED scale.

Operator's spec (Roy, 2026-10-28): "Walls by type: length (LF) per wall type
per apartment/floor/building from the A-Wall layer + wall-type tags +
verified scale, reconciled with the partition types on A-500. Refuse where
scale doesn't verify or a wall carries no type. Render every wall colored by
type for by-eye check."

    floor_walls(page, scale_sheet=..., space=..., widest_door_in=...)
                                  one plan: every wall, its type or refusal
    partition_types(words)        the wall / partition types A-500 defines
    reconcile(plan_tags, table)   the plans' tags against that table
    floor_of(title)               the level a plan's title names, or None
    render(page, result, path)    every wall coloured by type (by-eye check)

MEASURED ON 588 BOYLAND, 2026-10-28 (bv-worktrees/T1_walls_measure.md), all
A plans of AR 3.28.25, AR 8.18.26, the owner's post-CO set and SET_UPDATED:

  A WALL IS TWO FACES. The wall layer (NCS major group WALL, the same layer
  plan_space_layers validates) draws each wall as two parallel face lines,
  its hatch as diagonals, and an exterior wall's skins (EPS, sheathing) as
  extra lines under an inch apart against its outer face. So along each axis,
  at every stretch where the set of covering lines is constant, the lines
  are walked across the axis: a line within LAYER_GAP_IN of the previous one
  is the same face's skin; the next line beyond is the far face, and the two
  are a wall when MIN_T_IN <= thickness <= the legend's thickest wall plus
  THICK_MARGIN_IN. The wall's length is the stretch's length: measured along
  the wall, between faces, never a centreline guessed through a corner.

  ONE WALL ACROSS A JOINT. Collinear pieces of one thickness are one wall
  (a RUN) across a gap the drawing explains - a T junction (a perpendicular
  wall's band fills the gap), one face running on through it, a doorway
  (door or glazing geometry in a gap no wider than the widest scheduled
  door) or a drafting gap under an inch. Nothing else joins two pieces: a
  corridor between two walls on one line is not a wall.

  THE TAG IS A DIAMOND WITH A LEADER. Wall-type tags (W1, P3, ...) are the
  words inside a diamond drawn on the WALL TAGS layer; the diamond's leader
  - an axis-aligned line from one of its corners - runs to the wall it names
  and ends on that wall's far face. A tag names the wall its leader ends in
  (or crosses); a tag with no leader names the one wall its diamond touches.
  A tag that names no wall, or two, is unattached and listed. A leader that
  crosses one wall and ends in the end of another names the crossed one only
  when two independent facts say so (settle_crossings); else it is asked.

  A RUN TAKES ITS TAG'S TYPE. Two tags of different types on one run (the
  stair wall P1 that continues past the stair as corridor wall P2) cut it
  at the ONE joint between them; if more than one joint lies between them,
  where the type changes is not on the drawing and the pieces between are
  refused (AMBIGUOUS), never split by a guess.

  REFUSED, NEVER COUNTED:
    * a wall in a viewport whose scale did not verify (plan_scale) - no
      length can be stated for it at all;
    * a wall no tag reaches (UNTYPED): listed, with its length and where it
      is, and counted in no type - "untyped" is not a type;
    * a wall between two differently-typed tags with no single joint to cut
      at (AMBIGUOUS).

  A PIECE SHORTER THAN IT IS THICK is a jamb or a junction square: it joins
  the run whose END it touches (its first or last stretch); touching none,
  two, or a joint inside a run, it is listed as a short piece and counted
  nowhere.

The lengths in a run's figure:
    drawn_lf     where both faces are drawn
    joint_lf     the explained joints inside it (T junctions, one-face
                 stretches, drafting gaps) and its absorbed end pieces
    opening_lf   doorways bridged inside it - reported, NOT in lf
    lf           drawn_lf + joint_lf
A CORNER IS WHAT THE FACES SAY. Where both walls stop at the other's
face (A-101.00's four corners), the square has one face per axis, no band:
it is in neither figure. Where one wall's both faces run into the square
(A-100.00's east corners, where the side wall begins below an opening), it
is that wall's end: W2 there is 70'-0" less ONE W1 = 69'-2". A wall abutting
another stops at its face; a wall running through a T keeps the square.

Pure of the database and of R2. Nothing here writes.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib.plan_space_layers import PLAIN_OTHER_ROLES, is_known_not_wall, is_removal_layer, own_layer_name, role_of

# ── constants (inches are REAL inches, converted by the viewport's scale) ──

#: A face line shorter than this is hatch or a symbol stroke, not a wall face.
#: The exterior walls' stucco hatch is 1.7" strokes; the thinnest wall's end
#: cap (P3, 4") is 4".
MIN_FACE_IN = 2.0
#: The thinnest wall (plan_space_layers.pair_fraction uses the same floor).
MIN_T_IN = 2.0
#: Lines closer than this to the previous one are one face's skins: the
#: exterior walls draw EPS / sheathing / finish 0.3"-0.8" apart. The thinnest
#: wall core on A-500 (P3, 2 1/2" studs) is far wider.
LAYER_GAP_IN = 1.0
#: The thickest wall is the legend's thickest plus this (a drawn 12" concrete
#: wall with its finish).
THICK_MARGIN_IN = 2.0
#: Two pieces are one wall's when their centres and thicknesses agree this
#: closely (the drawing is exact: measured spread 0.0" on every Boyland run).
CENTER_TOL_IN = 0.5
THICK_TOL_IN = 0.5
#: A gap no wider than this is a drafting gap.
SMALL_GAP_IN = 1.0
#: How far beyond a face the apartment on that side is read, and how often.
SIDE_PROBE_IN = 3.0
SAMPLE_STEP_IN = 6.0
#: A coordinate equal within this many points is the same line.
EPS_PT = 0.05
#: A DOOR JAMB RETURN is the stub of a wall face the drawing runs on past a
#: doorway's edge, shorter than MIN_FACE_IN (588 Boyland A-100.00: the east
#: door D2's two 1" returns). It is kept as a face only when it ends ON a
#: door's edge, beside the door, across the door's own width: the 1.7" hatch
#: strokes it would otherwise be mistaken for never end on a door's edge.
JAMB_MIN_IN = 0.5
JAMB_TOL_PT = 0.5

#: A-500's heading sits right of its diamond (measured: 67pt) and 13pt above
#: the diamond's centre.
HEAD_REACH_PT = 100.0
HEAD_DROP_PT = 20.0
#: A cell with no tag to its right ends this far from its diamond (A-500's
#: cells are 324pt wide).
CELL_FALLBACK_PT = 320.0

#: AN UNLISTED LAYER THAT DRAWS WALLS (2026-12-23, walls on any set): a layer outside the closed vocabulary
#: (lib.plan_space_layers.role_of / is_known_not_wall) whose lines pair as faces MIN_T_IN to UNLISTED_MAX_T_IN apart
#: over at least UNLISTED_MIN_LF on one floor, inside a drawing whose scale verified, is ASKED about ("Are these
#: walls?", lib.plan_layer_questions) and the floor is not confirmed until a person answers.
UNLISTED_MAX_T_IN = 24.0
UNLISTED_MIN_LF = 4.0
#: at most this many of a layer's paired pieces are kept on the row (the picture shows them)
UNLISTED_KEEP = 400

#: HATCH IS FILL (2026-12-23). A FAMILY of at least HATCH_MIN_STROKES axis-aligned strokes of ONE length (their ends
#: within HATCH_END_PT), parallel and evenly spaced (each gap within HATCH_EVEN_SHARE of the one before, HATCH_GAP_IN
#: apart at most), each shorter than HATCH_STROKE_MAX_IN, is a pattern, never a wall face: layered set B strokes a 6"
#: wall across every 2" (1,191 pieces of 2" "wall", about 460 LF). A wall's own faces are two lines, never five evenly.
HATCH_MIN_STROKES = 5
HATCH_STROKE_MAX_IN = 24.0
HATCH_END_PT = 0.3
HATCH_EVEN_SHARE = 0.05
HATCH_GAP_IN = (0.25, 6.0)
#: ... and a piece lying INSIDE a perpendicular wall's band (both its ends between that wall's faces, within this) is a
#: stroke across that wall: fill, whatever its spacing.
INSIDE_TOL_PT = 0.5
#: OVERLAPPING BANDS ARE ONE WALL (2026-12-23). Two counted parallel walls whose bands overlap by more than this, over a
#: common stretch, are one wall: its outermost pair of faces. Its thickness is SETTLED when exactly one thickness of the
#: legend is within LEGEND_FIT_IN of the outermost faces' (lib.plan_wall_legend.AGREE_IN), else it is "not settled".
OVERLAP_MIN_IN = 0.25
LEGEND_FIT_IN = 0.5
#: A STAIR'S RAIL IS NOT A WALL (2026-12-23). A counted wall along a flight (lib.plan_stairs: its length runs the way the
#: stair climbs), starting and stopping with it within STAIR_END_TOL_IN, its band no farther than STAIR_RAIL_REACH_IN
#: beyond the flight's sides, is the flight's rail or open edge: listed "not counted, stair", in no figure.
STAIR_END_TOL_IN = 6.0
STAIR_RAIL_REACH_IN = 8.0
#: a rail, a guard or a flight's open edge is drawn no thicker than this (edfc8771's rail: 4"); a pair along a flight
#: thicker - a stud wall with its board, 4 7/8" and up - is a wall (the reference set's 6" wall between its two
#: flights, untagged: counted, untyped)
STAIR_RAIL_MAX_IN = 4.5
#: AN L CORNER IS TAKEN ONCE (2026-12-23). Where a wall's end meets the far face of a perpendicular wall's band and that
#: wall's end meets this one's (both stop at the other's face: the square has one face per axis and is in neither band),
#: the square goes to ONE of them - the longer, as a painted set's corner does (lib.plan_walls_ink.cut_rectangles); equal:
#: the horizontal one. Faces meet within CORNER_TOL_IN.
CORNER_TOL_IN = 0.5

#: the layer of the wall-type tags: WALL TAGS, A-WALL-TAG, and the NCS name for them, A-WALL-IDEN (layered set B)
WALL_TAG_LAYER = re.compile(r"(?i)(?:^|\|)(?:[A-Z]-)?WALL[ _-]?(?:TAGS?|IDEN)$")
TAG_TEXT = re.compile(r"^[A-Z]{1,2}\d{1,2}[A-Z]?$")

TYPED, UNTYPED, AMBIGUOUS = "typed", "untyped", "ambiguous"
#: a wall its own printed PARAPET note names (read_parapet_notes): its own line, length only (ruled 2026-12-23)
PARAPET = "parapet"
INTERIOR, DEMISING, PERIMETER, NO_APARTMENT = "interior", "demising", "perimeter", "no apartment"


# ── geometry ───────────────────────────────────────────────────────────────

@dataclass
class Piece:
    """A stretch of one wall: band [s, e] across the axis, span [a, b] along
    it, in points. axis "h" runs along x (band in y); "v" along y."""
    axis: str
    s: float
    e: float
    a: float
    b: float
    vp: int = -1
    jamb: bool = False

    @property
    def c(self) -> float:
        return (self.s + self.e) / 2

    @property
    def t(self) -> float:
        return self.e - self.s

    @property
    def length(self) -> float:
        return self.b - self.a

    def rect(self) -> Tuple[float, float, float, float]:
        return (self.a, self.s, self.b, self.e) if self.axis == "h" else (self.s, self.a, self.e, self.b)


def _upper_set(names: Iterable[str]) -> frozenset:
    return frozenset(own_layer_name(n).upper() for n in names or () if own_layer_name(n))


def is_wall_layer(layer, wall_layers: frozenset = frozenset()) -> bool:
    """A wall layer: in the closed vocabulary (role_of), or one a person said draws walls (`wall_layers`, own names in
    upper case) - never ink to be removed."""
    if is_removal_layer(layer):
        return False
    return role_of(layer) == "wall" or own_layer_name(layer).upper() in wall_layers


def wall_lines(page, wall_layers: Iterable[str] = (), only_named: bool = False) -> Dict[str, List[Tuple[float, float, float]]]:
    """{"h": [(y, x0, x1)], "v": [(x, y0, y1)]} - the axis-aligned straight
    segments on every wall-role layer (plan_space_layers.role_of), and on every
    layer a person said draws walls (`wall_layers`, lib.plan_layer_questions).
    only_named: the segments of `wall_layers` alone."""
    out: Dict[str, List[Tuple[float, float, float]]] = {"h": [], "v": []}
    extra = _upper_set(wall_layers)
    for d in page.drawings:
        # ink TO BE REMOVED is no wall (lib.plan_space_layers.is_removal_layer,
        # #918): an A-WALL-DEMO wall is demolition, never wall LF
        if only_named:
            if own_layer_name(d.get("layer")).upper() not in extra or is_removal_layer(d.get("layer")):
                continue
        elif not is_wall_layer(d.get("layer"), extra):
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            if abs(x2 - x1) < 0.1 and abs(y2 - y1) > 0:
                out["v"].append((x1, min(y1, y2), max(y1, y2)))
            elif abs(y2 - y1) < 0.1 and abs(x2 - x1) > 0:
                out["h"].append((y1, min(x1, x2), max(x1, x2)))
    return out


def bands(lines: Sequence[Tuple[float, float, float]], ppi: float,
          max_t_in: float, keep: Sequence[Tuple[float, float, float]] = (), fits: Sequence[float] = ()
          ) -> List[Tuple[float, float, float, float]]:
    """[(s, e, a, b)] wall pieces along one axis (see the module note).
    `keep`: face stubs shorter than MIN_FACE_IN that are nevertheless faces
    (jamb_stubs). `fits`: the legend's wall thicknesses (inches). THE OUTERMOST FACE (2026-12-23): when a pair's
    thickness is none of them and the next face beyond it pairs with nothing, that face is the wall's far face and the
    one between is a layer inside it (layered set B draws a 10" exterior wall as 2" of skins, a stud line and the
    inner face: 3" read before). Without `fits` nothing changes."""
    L = [(c, a, b) for c, a, b in lines if b - a >= MIN_FACE_IN * ppi - EPS_PT or (c, a, b) in keep]
    if not L:
        return []
    arr = np.array(L, dtype=float)
    bps = np.unique(np.round(np.concatenate([arr[:, 1], arr[:, 2]]), 3))
    gap, lo_t, hi_t = LAYER_GAP_IN * ppi, MIN_T_IN * ppi, max_t_in * ppi
    raw = []
    for u, v in zip(bps[:-1], bps[1:]):
        if v - u < EPS_PT:
            continue
        m = (arr[:, 1] <= u + EPS_PT) & (arr[:, 2] >= v - EPS_PT)
        cs = np.unique(np.round(arr[m, 0], 2))
        i, n = 0, len(cs)
        while i < n:
            start = last = cs[i]
            j = i + 1
            while j < n and cs[j] - last < gap:
                last = cs[j]
                j += 1
            if j >= n:
                break
            far = cs[j]
            if lo_t <= far - start <= hi_t:
                end, k = far, j + 1
                while k < n and cs[k] - end < gap:
                    end = cs[k]
                    k += 1
                if fits and k < n and not any(abs((end - start) / ppi - f) <= LEGEND_FIT_IN for f in fits):
                    # the next face: an orphan (it pairs with nothing beyond it) within a wall's thickness is the far face
                    e2, k2 = cs[k], k + 1
                    while k2 < n and cs[k2] - e2 < gap:
                        e2 = cs[k2]
                        k2 += 1
                    pairs_on = k2 < n and lo_t <= cs[k2] - cs[k] <= hi_t
                    if not pairs_on and e2 - start <= hi_t:
                        end, k = e2, k2
                raw.append((float(start), float(end), float(u), float(v)))
                i = k
            else:
                i = j
    raw.sort(key=lambda r: (round(r[0], 1), round(r[1], 1), r[2]))
    out: List[List[float]] = []
    for s, e, u, v in raw:
        if out and abs(out[-1][0] - s) < 0.1 and abs(out[-1][1] - e) < 0.1 \
                and u - out[-1][3] <= 2 * EPS_PT:
            out[-1][3] = v
        else:
            out.append([s, e, u, v])
    return [tuple(x) for x in out]


def jamb_stubs(lines: Dict[str, Sequence[Tuple[float, float, float]]], doors: Sequence[tuple],
               ppi: float) -> Dict[str, List[Tuple[float, float, float]]]:
    """{axis: [(c, a, b)]} - wall face stubs shorter than MIN_FACE_IN, at least
    JAMB_MIN_IN long, that END ON A DOOR'S EDGE beside it (outside the door's
    extent along the wall) and lie across the door's width: the wall's face
    running on past a doorway as a jamb return."""
    lo, hi = JAMB_MIN_IN * ppi - EPS_PT, MIN_FACE_IN * ppi - EPS_PT
    out: Dict[str, List[Tuple[float, float, float]]] = {"h": [], "v": []}
    for ax, ls in lines.items():
        for c, a, b in ls:
            if not (lo <= b - a < hi):
                continue
            for x0, y0, x1, y1 in doors:
                across, along = ((x0, x1), (y0, y1)) if ax == "v" else ((y0, y1), (x0, x1))
                if not (across[0] - JAMB_TOL_PT <= c <= across[1] + JAMB_TOL_PT):
                    continue
                if (abs(b - along[0]) <= JAMB_TOL_PT and a < along[0]) \
                        or (abs(a - along[1]) <= JAMB_TOL_PT and b > along[1]):
                    out[ax].append((c, a, b))
                    break
    return out


def opening_role(layer, plain: bool = True) -> Optional[str]:
    """"door" / "glaz" / "wall" / None: the layer's one role (lib.plan_space_layers.role_of - NCS or a plain DOOR(S) /
    WINDOW(S) / GLAZING), a column's none. `plain` is kept for its callers: a layer's role is decided once."""
    r = role_of(layer)
    return None if r == "column" else r


def opening_boxes(page, roles: Sequence[str] = ("door", "glaz"), plain: bool = False
                  ) -> List[Tuple[float, float, float, float]]:
    """The bounding box of every door / glazing SUBPATH. A CAD path operator
    holds thousands of unrelated strokes; its drawing rect can span the sheet
    (it joined two bedroom walls 29 feet apart across the stair, measured)."""
    from lib.plan_sheet import symbol_objects
    out = []
    for o in symbol_objects(page):
        # a door or window drawn to be removed opens no wall (#918)
        if opening_role(o.get("layer"), plain) in roles and not is_removal_layer(o.get("layer"))                 and o.get("points"):
            xs = [p[0] for p in o["points"]]
            ys = [p[1] for p in o["points"]]
            out.append((min(xs), min(ys), max(xs), max(ys)))
    return out


# ── tags ───────────────────────────────────────────────────────────────────

#: A LAYER OF SYMBOLS (2026-12-23): its own name holds one of these words. Its diamonds are read as wall tags ONLY on a
#: plan whose wall-tag layers draw none, and only those whose text is a tag the set's legend defines (read_tags)
SYMBOL_LAYER_WORDS = frozenset({"SYMBOL", "SYMBOLS", "SYMB", "TAG", "TAGS", "IDEN"})


def _is_symbol_layer(layer) -> bool:
    from lib.plan_space_layers import _WORDS
    return any(w.upper() in SYMBOL_LAYER_WORDS for w in _WORDS.findall(own_layer_name(layer)))


def read_tags(page, legend_tags: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """read_tags_on(page) for the WALL TAGS layers; on a plan where they draw no diamond, and when `legend_tags` (the
    tags the set's legend defines) is given, the diamonds of its SYMBOL layers whose text is one of them."""
    tags = read_tags_on(page, lambda layer: bool(WALL_TAG_LAYER.search(layer or "")))
    if tags or not legend_tags:
        return tags
    known = {str(t).upper() for t in legend_tags}
    got = []
    for t in read_tags_on(page, _is_symbol_layer):
        if t["text"] in known:
            got.append(t)
        elif not_in_legend(t["text"], known):
            # A TAG THE LEGEND DOES NOT DEFINE (14A where the legend has 14): read to be named, never typed
            t["not_in_legend"] = t["text"][:-1]
            got.append(t)
    for t in got:
        t["on_symbol_layer"] = True
    return got


def not_in_legend(text: str, known: Iterable[str]) -> bool:
    """A legend tag and ONE capital letter (14A beside 14), itself no legend tag - a closed shape: 14AB, A14, 14-A
    are no tag at all."""
    known = set(known)
    return len(text) >= 2 and text not in known and text[-1].isalpha() and text[-1].isupper() \
        and text[-1].isascii() and text[:-1] in known


def _ld_key(ld: Sequence[float]) -> Tuple[float, ...]:
    """A leader's place, rounded: the tie-break between leaders of one length (never the drawing order)."""
    return tuple(round(float(z), 2) for z in ld)


def read_tags_on(page, layer_ok) -> List[Dict[str, Any]]:
    """[{"text", "x", "y", "box", "leader", "end"}] - every diamond drawn on
    a WALL TAGS layer, the words inside it (joined: "W 1" is W1) and its
    leader: the longest axis-aligned line on that layer that starts at one of
    the diamond's corners and ends outside it. `end` is the leader's far end;
    both None when the diamond has no leader. "others": its other leaders (the
    longest from each corner in each direction), longest first, ties by place:
    a tag with several leaders names every wall a leader reaches."""
    diag, axial = [], []
    for d in page.drawings:
        if not layer_ok(d.get("layer") or ""):
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            dx, dy = abs(x2 - x1), abs(y2 - y1)
            if dx > 2 and dy > 2 and abs(dx - dy) < 0.15 * max(dx, dy):
                diag.append((x1, y1, x2, y2))
            elif (dx < 0.1) != (dy < 0.1) and max(dx, dy) > 1:
                axial.append((x1, y1, x2, y2))
    parent = list(range(len(diag)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    ends = defaultdict(list)
    for i, (x1, y1, x2, y2) in enumerate(diag):
        for p in ((x1, y1), (x2, y2)):
            ends[(round(p[0]), round(p[1]))].append(i)
    for (kx, ky), ids in ends.items():
        for ddx in (-1, 0, 1):
            for ddy in (-1, 0, 1):
                for j in ends.get((kx + ddx, ky + ddy), ()):
                    parent[find(j)] = find(ids[0])
    groups = defaultdict(list)
    for i in range(len(diag)):
        groups[find(i)].append(diag[i])
    words = list(page.words)
    tags = []
    for g in groups.values():
        xs = [v for s in g for v in (s[0], s[2])]
        ys = [v for s in g for v in (s[1], s[3])]
        box = (min(xs), min(ys), max(xs), max(ys))
        if len(g) < 4 or box[2] - box[0] < 8 or box[3] - box[1] < 8:
            continue
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        hw = (box[2] - box[0]) / 2
        inside = sorted((w for w in words if abs(w[1] - cx) + abs(w[2] - cy) <= hw * 1.02),
                        key=lambda w: w[1])
        text = re.sub(r"\s+", "", "".join(w[0] for w in inside)).upper()
        corners = [(cx, box[1]), (cx, box[3]), (box[0], cy), (box[2], cy)]
        # EVERY LEADER (2026-12-23): the longest line leaving each corner in each direction (a shorter one along it is
        # covered by it). A tag with several leaders names every wall a leader reaches (floor_walls); the order is by
        # length, then place, never by the order they are drawn in
        per_dir: Dict[Tuple[int, int, int], Tuple[float, Tuple[float, float, float, float]]] = {}
        for x1, y1, x2, y2 in axial:
            for (px, py), (qx, qy) in (((x1, y1), (x2, y2)), ((x2, y2), (x1, y1))):
                outside = not (box[0] - 1 <= qx <= box[2] + 1 and box[1] - 1 <= qy <= box[3] + 1)
                k = next((n for n, (vx, vy) in enumerate(corners) if abs(px - vx) < 1.0 and abs(py - vy) < 1.0), None)
                if outside and k is not None:
                    ln = abs(qx - px) + abs(qy - py)
                    key = (k, int(math.copysign(1, qx - px)) if abs(qx - px) >= 0.1 else 0,
                           int(math.copysign(1, qy - py)) if abs(qy - py) >= 0.1 else 0)
                    ld = (px, py, qx, qy)
                    if key not in per_dir or (ln, _ld_key(ld)) > (per_dir[key][0], _ld_key(per_dir[key][1])):
                        per_dir[key] = (ln, ld)
        ranked = [ld for _ln, ld in sorted(per_dir.values(), key=lambda v: (-round(v[0], 3), _ld_key(v[1])))]
        leader = ranked[0] if ranked else None
        end = (leader[2], leader[3]) if leader else None
        tags.append({"text": text, "x": cx, "y": cy, "box": box, "leader": leader, "end": end, "others": ranked[1:]})
    tags.sort(key=lambda t: (round(t["y"], 1), round(t["x"], 1)))
    return tags


def end_on(ld: Sequence[float], pieces: Sequence[Piece], tol: float = 1.0) -> Tuple[List[int], List[int]]:
    """(the pieces whose END the leader runs into - along the wall, stopping inside it, coming from outside it; the
    pieces across the leader that it crosses on the way, those of a joint where the ended wall meets them included)."""
    px, py, qx, qy = ld
    vertical = abs(qx - px) < 0.1
    axis = "h" if vertical else "v"
    coord, along = (qy, qx) if vertical else (qx, qy)
    start = py if vertical else px
    lo, hi = sorted((start, coord))
    on = [i for i, p in enumerate(pieces) if p.axis != axis and p.s - tol <= along <= p.e + tol
          and p.a + tol < coord < p.b - tol and not (p.a <= start <= p.b)]
    stems = [pieces[i] for i in on]
    crossed = [i for i, p in enumerate(pieces) if p.axis == axis and p.e >= lo - tol and p.s <= hi + tol
               and (p.a - tol <= along <= p.b + tol
                    or any(abs(p.b - st.s) <= tol or abs(p.a - st.e) <= tol for st in stems))] if on else []
    return on, crossed


def attach(tag: Dict[str, Any], pieces: Sequence[Piece]) -> Tuple[Optional[int], str]:
    """(index of the piece the tag names, how) or (None, why not)."""
    tol = 1.0
    if tag.get("leader"):
        px, py, qx, qy = tag["leader"]
        vertical = abs(qx - px) < 0.1
        axis = "h" if vertical else "v"          # a leader runs ACROSS its wall
        coord, along = (qy, qx) if vertical else (qx, qy)
        hits = [i for i, p in enumerate(pieces) if p.axis == axis
                and p.s - tol <= coord <= p.e + tol and p.a - tol <= along <= p.b + tol]
        # A LEADER INTO A WALL'S END (end-on: it runs along the wall and stops inside its end, coming from outside it)
        lo, hi = sorted((py, qy)) if vertical else sorted((px, qx))
        on, crossed = end_on(tag["leader"], pieces, tol)
        if on:
            # ... that crosses another wall on the way (a T: the stem's end, the bar it crosses at the joint where the
            # stem meets it) names neither: both are asked (ruled 2026-12-23), never chosen - unless two independent
            # facts settle it (settle_crossings)
            if crossed or hits:
                return None, "its leader crosses one wall and ends in the end of another: which it names is asked"
            if len(on) == 1:
                return on[0], "leader ends in its end"
            return None, f"its leader ends in {len(on)} walls"
        if len(hits) == 1:
            return hits[0], "leader ends in it"
        if len(hits) > 1:
            return None, f"its leader ends in {len(hits)} walls"
        hits = [i for i, p in enumerate(pieces) if p.axis == axis
                and p.e >= lo - tol and p.s <= hi + tol and p.a - tol <= along <= p.b + tol]
        if len(hits) == 1:
            return hits[0], "leader crosses it"
        return None, (f"its leader reaches {len(hits)} walls" if hits else "its leader reaches no wall")
    x0, y0, x1, y1 = tag["box"]
    hits = []
    for i, p in enumerate(pieces):
        r = p.rect()
        if r[0] <= x1 and r[2] >= x0 and r[1] <= y1 and r[3] >= y0:
            hits.append(i)
    if len(hits) == 1:
        return hits[0], "diamond on it"
    return None, f"no leader, and the diamond touches {len(hits)} walls"


def attach_all(tag: Dict[str, Any], pieces: Sequence[Piece], run_of: Sequence[int]
               ) -> Tuple[List[Tuple[int, Optional[Tuple[float, float, float, float]]]], str]:
    """A TAG WITH SEVERAL LEADERS NAMES EVERY WALL A LEADER ENDS IN OR CROSSES (ruled 2026-12-23): each leader is
    attached on its own (attach); the tag names each distinct wall (run) reached - two leaders into one wall are one tag,
    on that wall's piece first along it. A leader that reaches no wall, or several, says nothing while another leader
    names one. -> ([(piece, the leader naming it)], how), walls in place order; ([], why not) when none names one (the
    first leader's reason). Independent of the order the leaders, pieces or walls are drawn in."""
    lds = ([tag["leader"]] if tag.get("leader") else []) + list(tag.get("others") or [])
    if not lds:
        i, how = attach(tag, pieces)
        return ([(i, None)] if i is not None else []), how
    by_run: Dict[int, Tuple[Tuple[float, ...], int, Tuple[float, float, float, float]]] = {}
    first_why, hows = None, []
    for ld in lds:
        i, how = attach(dict(tag, leader=ld, end=(ld[2], ld[3])), pieces)
        if first_why is None:
            first_why = how
        if i is None:
            continue
        hows.append(how)
        p = pieces[i]
        key = (round(p.a, 2), round(p.s, 2), round(p.b, 2)) + _ld_key(ld)
        r = run_of[i]
        if r not in by_run or key < by_run[r][0]:
            by_run[r] = (key, i, ld)
    if not by_run:
        return [], first_why or "its leader reaches no wall"
    named = sorted(((v[1], v[2]) for v in by_run.values()),
                   key=lambda il: (pieces[il[0]].axis, round(pieces[il[0]].c, 2), round(pieces[il[0]].a, 2)))
    return named, hows[0] if len(named) == 1 else f"its {len(lds)} leaders reach {len(named)} walls"


def settle_crossings(got: Sequence[Dict[str, Any]], pieces: Sequence[Piece], run_of: Sequence[int], joints,
                     legend_tags: Optional[Dict[str, Optional[float]]], ppi: float,
                     hatched: Optional[Sequence[bool]] = None, lone: Iterable[int] = ()) -> None:
    """In place on `got` ([{"tag", "named", "how"}], attach_all's answers for every tag of a viewport). A LEADER THAT
    CROSSES ONE WALL AND ENDS IN THE END OF ANOTHER names the wall it crosses when TWO INDEPENDENT FACTS hold (ruled
    2026-12-23): (1) the wall it ends in carries its own tag of another type, by a leader that settles it (attach), at
    the thickness the legend gives that type; (2) the crossed wall is drawn at the thickness the legend gives this tag's
    type (within PROOF_AGREE_IN). Either missing, it names neither and is asked as before.

    What a tag settled HERE never settles another (the facts are read from attach_all's answers alone), so the tags'
    order does not matter. A crossed wall reached only where the ended wall meets it (a joint) and already tagged another
    type is left as it is: which side of the joint the tag would name is not drawn."""
    want_of = {str(k).upper(): float(v) for k, v in (legend_tags or {}).items() if v is not None}
    if not want_of:
        return
    fits = lambda i, text: abs(pieces[i].t / ppi - want_of[text]) <= PROOF_AGREE_IN      # noqa: E731
    lone = set(lone)
    tags_on: Dict[int, List[str]] = defaultdict(list)        # as attach_all settled them
    by_leader: Dict[int, set] = defaultdict(set)
    runs: Dict[int, List[int]] = defaultdict(list)
    for i, r in enumerate(run_of):
        runs[r].append(i)
    for g in got:
        for i, ld in g["named"]:
            if not g["tag"].get("not_in_legend"):
                tags_on[i].append(g["tag"]["text"])
                if ld is not None:
                    by_leader[i].add(g["tag"]["text"])

    def own_type(i: int) -> Optional[str]:
        """The one type of the part of its wall piece i is in, when a leader of that type's tag settles it."""
        for part, types in split_types(runs[run_of[i]], pieces, joints, tags_on, None, hatched):
            if i in part:
                if types and len(types) == 1 and any(types[0] in by_leader[j] for j in part) \
                        and (types[0].upper() not in want_of or fits(i, types[0].upper())):
                    return types[0]
                return None
        return None

    def crosses(ld, stem: Piece, near: Sequence[int]) -> Tuple[List[int], bool]:
        """(of `near`, the pieces the leader truly crosses, is it through a joint): its line lies in the piece, or runs
        through the joint between two pieces drawn on both sides of it, their band on the leader before the ended wall
        begins. A wall that stops at a corner beside the leader, or only meets the ended wall's side, is not crossed."""
        vertical = abs(ld[2] - ld[0]) < 0.1
        start, along = (ld[1], ld[2]) if vertical else (ld[0], ld[3])
        body = [i for i in near if pieces[i].a - 1.0 <= along <= pieces[i].b + 1.0]
        lo, hi = sorted((start, stem.a if start < stem.a else stem.b))
        rest = [i for i in near if i not in body and pieces[i].s >= lo - 1.0 and pieces[i].e <= hi + 1.0]
        joint = {k for i in rest for j in rest if pieces[i].b < along < pieces[j].a
                 and min(pieces[i].e, pieces[j].e) > max(pieces[i].s, pieces[j].s) for k in (i, j)}
        return body + sorted(joint), bool(joint)

    more = []
    for g in got:
        t = g["tag"]
        text = str(t["text"]).upper()
        if text not in want_of or t.get("not_in_legend"):
            continue
        for ld in ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or []):
            on, near = end_on(ld, pieces)
            if len(on) != 1 or not near:
                continue
            crossed, joint = crosses(ld, pieces[on[0]], near)
            if len({run_of[i] for i in crossed}) != 1 or run_of[crossed[0]] in lone:
                continue
            own = own_type(on[0])
            if own is None or own.upper() == text or not all(fits(i, text) for i in crossed):
                continue
            if joint and {x for i in runs[run_of[crossed[0]]] for x in tags_on.get(i, ())} - {t["text"]}:
                continue
            i = min(crossed, key=lambda k: (round(pieces[k].a, 2), round(pieces[k].s, 2), round(pieces[k].b, 2)))
            more.append((g, i, ld, own))
    for g, i, ld, own in more:
        if run_of[i] not in {run_of[k] for k, _ld in g["named"]}:
            g["named"] = sorted(g["named"] + [(i, ld)], key=lambda il: (
                pieces[il[0]].axis, round(pieces[il[0]].c, 2), round(pieces[il[0]].a, 2)))
            g["how"] = f"leader crosses it and ends in the end of a wall tagged {own}"


#: A TAG TYPES ONLY THE WALL ITS LEADER ENDS IN OR CROSSES (ruled 2026-12-23, replacing that day's "a tag at a corner
#: names both its walls"). A diamond set in the inside of an L or T corner, its leader into one leg within CORNER_TAG_IN of
#: the corner, never types the other leg: the reference set's four closet walls of one design were typed on two of them
#: only because the drafter set the diamond on the closet side there, and a stair end wall was cut in two by the tag of
#: the wall meeting it. The other leg stays untyped; when it is as thick, the tag is its SUGGESTED answer in the one
#: question per thickness per set (lib.plan_layer_questions), never its type.
CORNER_TAG_IN = 18.0


def corner_mate(tag: Dict[str, Any], i: int, pieces: Sequence[Piece], ppi: float) -> Optional[int]:
    """The other leg of the corner whose inside the tag sits in (see CORNER_TAG_IN), or None: a suggestion only."""
    ld = tag.get("leader")
    if not ld:
        return None
    p = pieces[i]
    hit = (ld[2], ld[3])
    along = hit[0] if p.axis == "h" else hit[1]
    reach = CORNER_TAG_IN * ppi
    best = None
    for j, q in enumerate(pieces):
        if q.axis == p.axis or j == i or abs(q.t - p.t) > THICK_TOL_IN * ppi:
            continue                             # a leg of another thickness is another type: never named by it
        # the legs meet: q's band touches p's end, and q's span reaches p's band (an L or a T)
        for end in (p.a, p.b):
            if not (q.s - 1.0 <= end <= q.e + 1.0 or abs(end - q.s) <= 1.0 or abs(end - q.e) <= 1.0):
                continue
            if not (q.a - 1.0 <= p.e and q.b + 1.0 >= p.s):
                continue
            gap = 0.0 if q.s <= along <= q.e else min(abs(along - q.s), abs(along - q.e))
            if gap > reach:                      # from the leader to the other leg's nearer face
                continue
            # the diamond sits inside the corner: on q's side of p's end, beyond p's band on q's side
            cx, cy = tag["x"], tag["y"]
            u, w = (cx, cy) if p.axis == "h" else (cy, cx)
            inside_end = (u <= end + 1.0) if end == p.b else (u >= end - 1.0)
            q_mid = (q.a + q.b) / 2
            on_q_side = (w <= p.s) if q_mid < p.s else (w >= p.e)
            if inside_end and on_q_side:
                if best is None or gap < best[0]:
                    best = (gap, j)
    return None if best is None else best[1]


# ── runs ───────────────────────────────────────────────────────────────────

# ── ONE WALL BROKEN BY ITS OWN OPENINGS (ruled 2026-12-23) ─────────────────────────────────────────────────────────
#
# Walls on one line, of one thickness and one construction (hatched or not), separated only by a drawn door, elevator
# door or window, are one wall for its TYPE: the tag of any of them is the type of all (share_through_openings). It
# moves no length: each keeps the length it was measured with. It stops at a gap no opening is drawn across, at a wall
# standing in the gap (where the thickness or the hatch changes the line is another wall), and where the walls carry
# different tags - a wall between two of them is asked, never given either (lib.plan_layer_questions BETWEEN_Q).
#
# An opening is read from a layer named for it: NCS (A-DOOR, A-GLAZ) or plainly (layered set A's "DOORS" and
# "WINDOW") - a closed vocabulary, decided once in lib.plan_space_layers.role_of and read by every rule here: the door
# jambs, the opening joins of join_runs and the openings that pass a type along (ruled 2026-12-23).
OPENING_LAYER_NAMES = {k: v for k, v in PLAIN_OTHER_ROLES.items() if v in ("door", "glaz")}
#: openings explain a gap when their boxes together cover this share of the gap along the line, each no longer than
#: the gap and two wall thicknesses (never a path that spans the sheet) and within one wall thickness of the band
OPENING_SPAN_SHARE = 0.8
#: a hatch subpath (a layer named for its pattern) whose centre lies this far inside a piece marks the piece hatched
HATCH_WORDS = frozenset({"HATCH", "HATCHING", "PATT", "PATTERN", "POCHE"})


def hatch_points(page) -> List[Tuple[float, float]]:
    """The centre of every subpath on a layer named for its pattern (FIRE RATING HATCH, A-WALL-PATT)."""
    from lib.plan_sheet import symbol_objects
    from lib.plan_space_layers import _WORDS
    out = []
    for o in symbol_objects(page):
        if o.get("points") and any(w.upper() in HATCH_WORDS for w in _WORDS.findall(own_layer_name(o.get("layer")))):
            xs = [p[0] for p in o["points"]]
            ys = [p[1] for p in o["points"]]
            out.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))
    return out


def _hatched(rects: Sequence[Tuple[float, float, float, float]], points: Sequence[Tuple[float, float]]) -> List[bool]:
    """Per rect: does a hatch subpath (or a fill stroke dropped from the wall layer) lie inside it."""
    cell = 24.0
    grid: Dict[Tuple[int, int], List[Tuple[float, float]]] = defaultdict(list)
    for x, y in points:
        grid[(int(x // cell), int(y // cell))].append((x, y))
    out = []
    for x0, y0, x1, y1 in rects:
        hit = False
        for i in range(int(x0 // cell), int(x1 // cell) + 1):
            for j in range(int(y0 // cell), int(y1 // cell) + 1):
                if any(x0 + 0.5 < x < x1 - 0.5 and y0 + 0.5 < y < y1 - 0.5 for x, y in grid.get((i, j), ())):
                    hit = True
                    break
            if hit:
                break
        out.append(hit)
    return out


# ── A WINDOW DRAWN IN A WALL IS NOT WALL (ruled 2026-12-23) ────────────────────────────────────────────────────────
#
# A set may draw a wall's two faces straight through its windows (layered set B): the pair never breaks. What marks
# the window is the wall's own fill: it stops at the jambs, and a frame or glass is drawn between, as lines along the
# wall inside its faces, whatever their layer is called. Solid feet end there: the piece is cut, and the window is
# named in not_counted with its length (solid + windows = the run's length). Only a filled wall is cut, at a stretch
# of at least WINDOW_MIN_IN, and only by lines lying within the stretch (a middle line the wall's whole length is
# not glass).
WINDOW_MIN_IN = 18.0
#: fill strokes this close (inches) are one run of fill
WINDOW_FILL_JOIN_IN = 4.0
#: the frame or glass lines inside the faces cover at least this share of the stretch, and end within WINDOW_END_PT of it
WINDOW_GLASS_SHARE = 0.5
WINDOW_END_PT = 3.0


def along_segments(page) -> Dict[str, List[Tuple[float, float, float]]]:
    """{"h": [(y, x0, x1)], "v": [(x, y0, y1)]}: every straight horizontal / vertical stroke on the page, any layer but
    the annotation ones (dimensions, text)."""
    from lib.plan_space_layers import ANNOTATION, _WORDS
    out: Dict[str, List[Tuple[float, float, float]]] = {"h": [], "v": []}
    for d in getattr(page, "drawings", None) or ():
        words = {w.upper() for w in _WORDS.findall(own_layer_name(d.get("layer")))}
        if words & ANNOTATION:
            continue
        for it in d.get("items") or ():
            if not it or it[0] != "l":
                continue
            (x0, y0), (x1, y1) = it[1], it[2]
            if abs(y0 - y1) <= 0.2 and abs(x1 - x0) > 0.5:
                out["h"].append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
            elif abs(x0 - x1) <= 0.2 and abs(y1 - y0) > 0.5:
                out["v"].append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    return out


#: a dark solid fill is a column's or a wall's poche only off the annotation and symbol layers (their glyphs are filled
#: paths, one of them as big as the sheet) and no bigger than this on either side
SOLID_MAX_PT = 200.0
SOLID_NOT_WORDS = frozenset({"SYMBOL", "SYMBOLS", "SYMB", "TAG", "TAGS", "TTLB", "TITLE"})


def solid_boxes(page) -> List[Tuple[float, float, float, float]]:
    """The box of every dark solid fill on the page (a concrete column's or wall's poche): never a window's inside."""
    from lib.plan_space_layers import ANNOTATION, _WORDS
    out = []
    for d in getattr(page, "drawings", None) or ():
        col = d.get("colour") or d.get("fill_colour")
        if not (d.get("filled") and col is not None
                and sum(float(c) for c in col[:3]) < 1.5 * (255 if max(col[:3]) > 1 else 1)):
            continue
        x0, y0, x1, y1 = d["rect"]
        words = {w.upper() for w in _WORDS.findall(own_layer_name(d.get("layer")))}
        if words & (ANNOTATION | SOLID_NOT_WORDS) or x1 - x0 > SOLID_MAX_PT or y1 - y0 > SOLID_MAX_PT:
            continue
        out.append((x0, y0, x1, y1))
    return out


def window_stretches(p: "Piece", fill_across: Sequence[Tuple[float, float, float]],
                     hatch: Sequence[Tuple[float, float]], along: Sequence[Tuple[float, float, float]],
                     ppi: float, solids: Sequence[Tuple[float, float, float, float]] = ()) -> List[Tuple[float, float]]:
    """The spans [a, b] along piece `p` that are windows drawn in it (see the section note). fill_across: the dropped
    fill strokes running across this axis (c, a, b); hatch: hatch subpath centres; along: strokes along this axis;
    solids: dark solid fills (a stretch half filled solid is a column or poche, never a window)."""
    s0, s1 = p.s, p.e
    pos = [c for c, a, b in fill_across if p.a - 0.5 <= c <= p.b + 0.5 and a <= s1 + 1.0 and b >= s0 - 1.0
           and min(b, s1) - max(a, s0) >= 0.3 * (s1 - s0)]
    pos += [(x if p.axis == "h" else y) for x, y in hatch
            if (s0 < (y if p.axis == "h" else x) < s1) and p.a <= (x if p.axis == "h" else y) <= p.b]
    if not pos:
        return []
    pos.sort()
    join = WINDOW_FILL_JOIN_IN * ppi
    runs = [[pos[0], pos[0]]]
    for c in pos[1:]:
        if c - runs[-1][1] <= join:
            runs[-1][1] = c
        else:
            runs.append([c, c])
    edges = [p.a] + [z for r in runs for z in r] + [p.b]
    gaps = [(edges[i], edges[i + 1]) for i in range(0, len(edges) - 1, 2)]
    out = []
    for g0, g1 in gaps:
        if g1 - g0 < WINDOW_MIN_IN * ppi:
            continue
        # the lines along the stretch (a skin line that only reaches past a jamb into the opening is not one of them)
        inside = [(a, b) for c, a, b in along if s0 + 0.8 < c < s1 - 0.8
                  and min(b, g1) - max(a, g0) > max(WINDOW_END_PT, 0.25 * (g1 - g0))]
        # a line that runs on past the stretch into the wall's fill is a layer of the wall, never glass (past the
        # piece's own end - a corner - it may run on)
        lo_fill, hi_fill = g0 > p.a + EPS_PT, g1 < p.b - EPS_PT
        if not inside or any((lo_fill and a < g0 - WINDOW_END_PT) or (hi_fill and b > g1 + WINDOW_END_PT)
                             for a, b in inside):
            continue
        if _span_len(_union((max(a, g0), min(b, g1)) for a, b in inside)) >= WINDOW_GLASS_SHARE * (g1 - g0):
            # the window runs jamb to jamb: its frame's ends, inside the stretch the fill leaves open
            gr = (g0, s0, g1, s1) if p.axis == "h" else (s0, g0, s1, g1)
            # a solid of its own in the stretch (it starts and ends there: a wall's poche along its whole run is not)
            mine = [((b_[0], b_[2]) if p.axis == "h" else (b_[1], b_[3])) for b_ in solids if _overlaps(b_, gr, 0.5)]
            mine = [(a, b) for a, b in mine if a >= g0 - WINDOW_END_PT and b <= g1 + WINDOW_END_PT]
            if _span_len(_union((max(a, g0), min(b, g1)) for a, b in mine)) >= 0.5 * (g1 - g0):
                continue                   # filled solid: a concrete column or poche, not a window
            # the window is jamb to jamb: every line along the wall lying in the stretch (a frame box at a jamb too,
            # however short), never only the glass between the boxes
            own = [(a, b) for c, a, b in along if s0 + 0.8 < c < s1 - 0.8
                   and a >= g0 - WINDOW_END_PT and b <= g1 + WINDOW_END_PT and b - a > EPS_PT] or inside
            out.append((max(g0, min(a for a, _b in own)), min(g1, max(b for _a, b in own))))
    return out


def credit_windows(walls: List[Dict[str, Any]], windows: Sequence[tuple], ppi: float) -> List[tuple]:
    """SOLID + WINDOW = GROSS, in place: every window cut out of a wall (window_stretches) is in exactly one wall's
    opening_lf. One joined through (join_runs, an "opening" joint) already is; one at a run's end, or where the run was
    split at it, is credited to the wall on its line whose end is within its thickness. window_lf: every window's feet
    in the wall. -> the windows that border no counted wall (named, in no gross)."""
    if not windows:
        return []
    alone = []
    boxes = [(_box(w["pieces"]), w) for w in walls if w.get("pieces") and w.get("status") != "not_counted"]
    for x0, y0, x1, y1 in windows:
        on = []
        for (b0, c0, b1, c1), w in boxes:
            ax = w["axis"]
            g0, g1, s0, s1 = (x0, x1, y0, y1) if ax == "h" else (y0, y1, x0, x1)
            a0, a1, t0, t1 = (b0, b1, c0, c1) if ax == "h" else (c0, c1, b0, b1)
            if min(s1, t1) - max(s0, t0) < 0.5 * (s1 - s0):
                continue                                   # not on the window's band
            if a0 <= g0 + EPS_PT and a1 >= g1 - EPS_PT:
                on = None                                  # inside a wall joined through it: already in opening_lf
                w["window_lf"] = round(w.get("window_lf", 0.0) + (g1 - g0) / ppi / 12, 2)
                break
            # its end within one wall thickness of the window's jamb: a piece shorter than the wall is thick, left at
            # the jamb by the cut, is absorbed into the wall as its end (absorb_short), and a frame box is 3 pt
            reach = (s1 - s0) + WINDOW_END_PT
            d = min(abs(a1 - g0), abs(a0 - g1))
            if d <= reach:
                on.append((d, w))
        if on is None:
            continue
        if not on:
            alone.append((x0, y0, x1, y1))
            continue
        w = min(on, key=lambda dw: dw[0])[1]
        ln = round((((x1 - x0) if w["axis"] == "h" else (y1 - y0))) / ppi / 12, 2)
        w["opening_lf"] = round(w.get("opening_lf", 0.0) + ln, 2)
        w["window_lf"] = round(w.get("window_lf", 0.0) + ln, 2)
        # ... and the wall's extent runs over it: its box is its gross, never shorter (plan_walls_area)
        g0, g1 = (x0, x1) if w["axis"] == "h" else (y0, y1)
        if w.get("from_pt") is not None:
            w["from_pt"], w["to_pt"] = round(min(w["from_pt"], g0), 1), round(max(w["to_pt"], g1), 1)
    return alone


def share_through_openings(walls: List[Dict[str, Any]], openings: Sequence[tuple],
                           hatch: Sequence[Tuple[float, float]], ppi: float, max_t_in: float,
                           legend_tags: Optional[Dict[str, Optional[float]]] = None) -> None:
    """ONE WALL BROKEN BY ITS OWN OPENINGS (see the section note), in place: an untyped wall on one line with tagged
    walls, past openings only, takes their type when they agree, and is marked between_types when the nearest tagged
    wall on each side differs (status AMBIGUOUS-asked: never chosen). Only a TAG types along the line: a wall typed this
    way never types the next one. PAST A PIER (a column wrap of another type in the line) the type is taken only when
    walls tagged on BOTH sides agree and no wall on that line is tagged with another type the legend draws as thick
    (layered set A: types 2 and 3 are both 11 1/4"); otherwise it is asked, the one side's type suggested. No length
    moves."""
    reach = 2 * (max_t_in + THICK_TOL_IN) * ppi
    tol_t, tol_c = THICK_TOL_IN * ppi, CENTER_TOL_IN * ppi
    live = [w for w in walls if w.get("status") in (TYPED, UNTYPED) and w.get("pieces")]
    boxes = {id(w): _box(w["pieces"]) for w in walls if w.get("pieces")}
    hatched = dict(zip((id(w) for w in live), _hatched([boxes[id(w)] for w in live], hatch)))

    def ext(w):
        """a pier's box along its whole counted extent: its absorbed ends are the pier (a column wrap from its jog)"""
        x0, y0, x1, y1 = boxes[id(w)]
        f, t = w.get("from_pt"), w.get("to_pt")
        if f is None or t is None:
            return x0, y0, x1, y1
        return (min(x0, f), y0, max(x1, t), y1) if w["axis"] == "h" else (x0, min(y0, f), x1, max(y1, t))

    def line(w):
        x0, y0, x1, y1 = boxes[id(w)]
        return (x0, x1, y0, y1) if w["axis"] == "h" else (y0, y1, x0, x1)   # along a0..a1, across s0..s1
    lines: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in live:
        lines[w["axis"]].append(w)
    for ax, ws in lines.items():
        ws.sort(key=lambda w: line(w)[0])
        nxt: Dict[int, Dict[str, Any]] = {}
        prv: Dict[int, Dict[str, Any]] = {}
        via_pier: set = set()
        for i, w in enumerate(ws):
            a0, a1, s0, s1 = line(w)
            for o in ws[i + 1:]:
                b0, b1, t0, t1 = line(o)
                if b0 - a1 > 40 * 12 * ppi:
                    break
                if b0 <= a1 + EPS_PT or abs((s0 + s1) - (t0 + t1)) / 2 > tol_c \
                        or abs((s1 - s0) - (t1 - t0)) > tol_t or hatched[id(w)] != hatched[id(o)]:
                    continue
                g0, g1, lo, hi = a1, b0, min(s0, t0), max(s1, t1)
                near = max(1.0, hi - lo)          # a door drawn just outside the band (an elevator's, at the shaft)
                gap = (g0, lo, g1, hi) if ax == "h" else (lo, g0, hi, g1)
                # A PIER IN LINE is passed like an opening: a wall on this axis, thicker, whose band holds this line's
                # whole band and whose length lies inside the gap (a column wrap in a facade keeps its own type)
                piers = [x for x in walls if id(x) in boxes and x is not w and x is not o and x.get("axis") == ax
                         and _overlaps(ext(x), gap) and _holds(ext(x), ax, lo, hi, g0, g1, tol_t)]
                # the openings' cover of the gap: a door drawn as two leaves, or as panel and frame, is many boxes
                cover = _union([(max(c0 if ax == "h" else c2, g0), min(c1 if ax == "h" else c3, g1))
                                for c0, c2, c1, c3 in list(openings) + [ext(x) for x in piers]
                                if (c1 - c0 if ax == "h" else c3 - c2) <= (g1 - g0) + reach
                                and (c2 if ax == "h" else c0) <= hi + near and (c3 if ax == "h" else c1) >= lo - near
                                and min(c1 if ax == "h" else c3, g1) > max(c0 if ax == "h" else c2, g0)])
                if _span_len(cover) < OPENING_SPAN_SHARE * (g1 - g0):
                    continue
                # a wall standing in the gap: the line is another wall past it
                if any(x is not w and x is not o and all(x is not y for y in piers) and _overlaps(boxes[id(x)], gap)
                       for x in walls if id(x) in boxes):
                    continue
                if id(w) not in nxt and id(o) not in prv:
                    nxt[id(w)], prv[id(o)] = o, w
                    if piers:
                        via_pier.add(frozenset((id(w), id(o))))
                break
        def tagged(x):
            return x["status"] == TYPED and bool(x.get("tags")) and x.get("type_from") != "opening"
        legend = {str(k): float(v) for k, v in (legend_tags or {}).items() if v is not None}
        todo = [w for w in ws if w["status"] == UNTYPED and not w.get("struct_mark") and not w.get("unknown_tags")]
        for w in todo:
            sides, pier = [], False
            for step in (prv, nxt):
                y, x, seen = w, step.get(id(w)), 0
                while x is not None:
                    pier = pier or frozenset((id(y), id(x))) in via_pier
                    if tagged(x) or x.get("unknown_tags") or seen >= 50:
                        break
                    y, x, seen = x, step.get(id(x)), seen + 1
                # a wall tagged with a type the legend does not define stops it: the line past it is not known
                sides.append(x["type"] if x is not None and tagged(x) else None)
            types = sorted({t for t in sides if t})
            if len(types) == 1 and None in sides and not pier:
                w.update(status=TYPED, type=types[0], type_from="opening",
                         why=f"one wall with the wall tagged {types[0]} past a drawn door or window on its line")
            elif len(types) == 1 and None in sides:
                if not w.get("suggested_type"):
                    w["suggested_type"] = types[0]
                w["why"] = (f"on one line with a wall tagged {types[0]} past a column wrap of another type, on one side "
                            "only: asked, never typed")
            elif len(types) == 1 and not pier:
                w.update(status=TYPED, type=types[0], type_from="opening",
                         why=f"one wall with the wall tagged {types[0]} past a drawn door or window on its line")
            elif len(types) == 1:
                a0, a1, s0, s1 = line(w)
                same = {t_ for x in ws if x.get("tags") and x["status"] == TYPED and x.get("type") != types[0]
                        for t_ in [x["type"]] if t_ in legend and types[0] in legend
                        and abs(legend[t_] - legend[types[0]]) <= PROOF_AGREE_IN
                        and abs((line(x)[2] + line(x)[3]) - (s0 + s1)) / 2 <= tol_c}
                if same:
                    w.update(status=AMBIGUOUS, type=None, between_types=sorted({types[0]} | same),
                             why=f"on one line with walls tagged {types[0]} past drawn doors or windows, but the line also "
                                 f"carries type {', '.join(sorted(same))}, drawn as thick: asked")
                else:
                    w.update(status=TYPED, type=types[0], type_from="opening",
                             why=f"one wall with the walls tagged {types[0]} on both sides past a column wrap and drawn "
                                 f"doors or windows on its line, no other type of that thickness on it")
            elif len(types) == 2:
                w.update(status=AMBIGUOUS, type=None, between_types=types,
                         why=f"between walls tagged {types[0]} and {types[1]} past drawn doors or windows: asked")


def _segment_meets_box(ld: Sequence[float], box: Sequence[float], tol: float) -> bool:
    """The segment (x0, y0, x1, y1) meets the box (x0, y0, x1, y1) grown by tol: it ends in it, crosses it or touches it."""
    x0, y0, x1, y1 = (float(z) for z in ld)
    bx0, by0, bx1, by1 = box[0] - tol, box[1] - tol, box[2] + tol, box[3] + tol
    t0, t1 = 0.0, 1.0
    for p_, q_ in ((-(x1 - x0), x0 - bx0), (x1 - x0, bx1 - x0), (-(y1 - y0), y0 - by0), (y1 - y0, by1 - y0)):
        if abs(p_) < 1e-12:
            if q_ < 0:
                return False
            continue
        r_ = q_ / p_
        if p_ < 0:
            t0 = max(t0, r_)
        else:
            t1 = min(t1, r_)
        if t0 > t1:
            return False
    return True


#: A GUESS NEVER BEATS A TAG (ruled 2026-12-23): a wall no tag of its own types - typed along its line past an opening,
#: or any other inference - is not typed when ANY tag's leader ends in it, crosses it or touches it end-on and that tag
#: is unattached (it is not settled which wall it names), of a type the legend does not define, or of another type. Its
#: true reason is said. Layered set B: a 2A leader crosses a 6" wall and ends in the end of the wall below it; the crossed
#: wall was typed 2 from its line.
LEADER_REACH_PT = 1.0


def guess_never_beats_a_tag(walls: List[Dict[str, Any]], tag_leaders: Sequence[Tuple[str, Sequence[Sequence[float]], str]]
                            ) -> None:
    """In place. `tag_leaders` = [(text, leaders, state)] with state "named" (it names a wall), "unattached" or
    "unknown" (the legend does not define it). A wall without its own tag that a guess typed goes back to untyped when a
    leader of such a tag reaches it; every untyped wall an unattached tag's leader reaches is marked `tag_reach` (it is
    asked in that tag's question, never in its thickness's)."""
    if not tag_leaders:
        return
    for w in walls:
        if not w.get("pieces"):
            continue
        # the wall's box: its pieces and what lies between them on its line (the joint a wall meets it at, a column, a
        # doorway it runs on across) - the same reach tag_candidates offers a person
        bx = _box(w["pieces"])
        reach = [(t, st) for t, lds, st in tag_leaders if any(_segment_meets_box(ld, bx, LEADER_REACH_PT) for ld in lds)]
        if not reach:
            continue
        guessed = w.get("status") == TYPED and (not w.get("tags") or w.get("type_from") == "opening")
        if guessed:
            bad = sorted({(t, st) for t, st in reach if st != "named" or t != w.get("type")})
            if bad:
                t, st = bad[0]
                was = w.get("type")
                w.update(status=UNTYPED, type=None, type_from=None,
                         why=(f"tag {t}'s leader reaches this wall, and it is not settled which wall it names"
                              if st == "unattached" else
                              f"tag {t}'s leader reaches this wall, and the legend does not define {t}: not typed"
                              if st == "unknown" else
                              f"tag {t}'s leader reaches this wall: it is not typed {was} by a guess from its line"),
                         guess_refused=was)
        if w.get("status") in (UNTYPED, AMBIGUOUS):
            # (a wall between two types too: the tag may name it - it is offered in that tag's question as well)
            un = sorted({t for t, st in reach if st == "unattached"})
            if un:
                w["tag_reach"] = un
                if not w.get("guess_refused") and w.get("status") == UNTYPED:
                    w["why"] = (f"tag {un[0]}'s leader reaches this wall, and it is not settled which wall it names: "
                                "asked in that tag's question")


def _holds(box, ax: str, lo: float, hi: float, g0: float, g1: float, tol: float) -> bool:
    """Does the wall in `box` hold the band lo..hi across (within tol) and lie along inside the gap g0..g1."""
    x0, y0, x1, y1 = box
    a0, a1, s0, s1 = (x0, x1, y0, y1) if ax == "h" else (y0, y1, x0, x1)
    return s0 <= lo + tol and s1 >= hi - tol and (s1 - s0) > (hi - lo) + tol and a0 >= g0 - EPS_PT and a1 <= g1 + EPS_PT


def _overlaps(a, b, e: float = 0.5) -> bool:
    return a[0] < b[2] - e and b[0] < a[2] - e and a[1] < b[3] - e and b[1] < a[3] - e


def join_runs(pieces: Sequence[Piece], ppi: float, openings: Sequence[tuple],
              lines: Dict[str, Sequence[tuple]], max_t_in: float,
              widest_door_in: Optional[float], windows: Sequence[tuple] = ()
              ) -> Tuple[List[int], List[Tuple[int, int, str, float]]]:
    """(run id per piece, joints [(i, j, why, gap_in)]): collinear pieces of
    one thickness joined across the gaps the drawing explains. A gap that is a window cut out of a wall (`windows`,
    window_stretches: rects) is joined as an opening, never as length: the faces drawn through it are its frame."""
    n = len(pieces)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    ctol, ttol, small = CENTER_TOL_IN * ppi, THICK_TOL_IN * ppi, SMALL_GAP_IN * ppi

    def face_covers(ax, c, g0, g1):
        for lc, la, lb in lines.get(ax, ()):
            if abs(lc - c) <= 0.25 and la <= g0 + 0.25 and lb >= g1 - 0.25:
                return True
        return False
    joints = []
    for x, p in enumerate(pieces):
        best = None
        for y, q in enumerate(pieces):
            if y == x or q.axis != p.axis or abs(q.c - p.c) > ctol or abs(q.t - p.t) > ttol \
                    or q.a < p.b - EPS_PT:
                continue
            if best is None or q.a < pieces[best].a:
                best = y
        if best is None:
            continue
        q = pieces[best]
        g0, g1 = p.b, q.a
        lo_s, hi_e = min(p.s, q.s), max(p.e, q.e)
        why = None
        if g1 - g0 <= small:
            why = "drafting gap"
        elif face_covers(p.axis, p.s, g0, g1) or face_covers(p.axis, p.e, g0, g1):
            why = "one face continues"
        elif g1 - g0 <= (max_t_in + THICK_TOL_IN) * ppi:
            for r in pieces:
                if r.axis != p.axis and r.s <= g0 + ctol and r.e >= g1 - ctol \
                        and r.a - ctol <= hi_e and r.b + ctol >= lo_s:
                    why = "junction"
                    break
        if why is None and widest_door_in and g1 - g0 <= (widest_door_in + 2.0) * ppi:
            gr = (g0, lo_s, g1, hi_e) if p.axis == "h" else (lo_s, g0, hi_e, g1)
            for b in openings:
                if b[0] < gr[2] and b[2] > gr[0] and b[1] < gr[3] and b[3] > gr[1]:
                    why = "opening"
                    break
        if why and why != "opening" and windows:
            gr = (g0, lo_s, g1, hi_e) if p.axis == "h" else (lo_s, g0, hi_e, g1)
            if any(_overlaps(b, gr, 0.5) for b in windows):
                why = "opening"          # one wall past its window: the window in opening_lf (gross), never in lf
        if why:
            parent[find(best)] = find(x)
            joints.append((x, best, why, (g1 - g0) / ppi))
    return [find(i) for i in range(n)], joints


def absorb_short(short: Sequence[Piece], pieces: Sequence[Piece], run_of: Sequence[int],
                 ppi: float) -> Tuple[List[Tuple[Piece, int]], List[Piece]]:
    """A piece shorter than it is thick touching an END of exactly one run -
    the run's first or last stretch, beyond it - its band inside that run's
    band widened by half a thickness, is that run's end (a jamb, a wall
    turning into a corner). One inside a run's extent is a joint's square,
    already in the run's joint length: left over, never counted twice.
    -> ([(short piece, index of the run's piece it ends)], left over)."""
    small = SMALL_GAP_IN * ppi
    ext: Dict[int, Tuple[float, float]] = {}
    for i, p in enumerate(pieces):
        lo, hi = ext.get(run_of[i], (p.a, p.b))
        ext[run_of[i]] = (min(lo, p.a), max(hi, p.b))
    got, left = [], []
    for q in short:
        hit: Dict[int, int] = {}
        bridged: Dict[int, Piece] = {}
        for i, p in enumerate(pieces):
            if p.axis != q.axis:
                continue
            if not (q.s >= p.s - p.t / 2 - 0.25 and q.e <= p.e + p.t / 2 + 0.25):
                continue
            lo, hi = ext[run_of[i]]
            at_end = abs(q.a - p.b) <= small and abs(p.b - hi) <= EPS_PT
            at_start = abs(p.a - q.b) <= small and abs(p.a - lo) <= EPS_PT
            if at_end or at_start:
                hit[run_of[i]] = i
                continue
            # A STRETCH IS THE THICKNESS DRAWN AT IT, whatever wall abuts there: a short piece as thick as the run's
            # end, separated from it only by the end of a wall abutting the band's face (its face broken by it), is
            # that end, the abutting wall's width included (layered set A: a column wrap below its jog, a closet wall
            # abutting it - the stretch was counted in the thinner wall above the jog)
            if abs(q.s - p.s) > 0.5 or abs(q.e - p.e) > 0.5:
                continue
            g = (q.b, p.a) if (q.b < p.a and abs(p.a - lo) <= EPS_PT) else \
                (p.b, q.a) if (p.b < q.a and abs(p.b - hi) <= EPS_PT) else None
            if g is None or g[1] - g[0] <= small or g[1] - g[0] > p.t:
                continue
            if any(r.axis != q.axis and r.s <= g[0] + small and r.e >= g[1] - small and (r.e - r.s) <= (g[1] - g[0]) + small
                   and any(abs(z - f) <= small for z in (r.a, r.b) for f in (p.s, p.e)) for r in pieces):
                hit[run_of[i]] = i
                bridged[run_of[i]] = Piece(q.axis, q.s, q.e, min(q.a, g[0]), max(q.b, g[1]), q.vp, q.jamb)
        if len(hit) == 1:
            r_ = next(iter(hit))
            got.append((bridged.get(r_, q), hit[r_]))
        else:
            left.append(q)
    return got, left


def split_types(ids: Sequence[int], pieces: Sequence[Piece], joints, tags_on: Dict[int, List[str]],
                between: Optional[Dict[int, set]] = None, hatched: Optional[Sequence[bool]] = None
                ) -> List[Tuple[List[int], Optional[List[str]]]]:
    """[(piece ids, types)] - a run cut where its type changes (see the
    module note). types None: between two types with no single joint. A run joined across a crossing wall where
    the hatch changes (`hatched`: per piece) is cut there first: another construction, so a tag never crosses it."""
    order = sorted(ids, key=lambda i: pieces[i].a)
    if hatched is not None:
        at = {}
        for i, j, why, _g in joints:
            if i in ids and j in ids and why == "junction" and hatched[i] != hatched[j]:
                at[min(order.index(i), order.index(j))] = True
        if at:
            out_, start_ = [], 0
            for c in sorted(at) + [len(order) - 1]:
                seg = order[start_:c + 1]
                start_ = c + 1
                if seg:
                    out_ += split_types(seg, pieces, joints, tags_on, between)
            return out_
    pos = {i: k for k, i in enumerate(order)}
    after = {}
    for i, j, why, _g in joints:
        if i in pos and j in pos:
            after[min(pos[i], pos[j])] = why
    tagged = sorted((pos[i], t) for i, ts in tags_on.items() if i in pos for t in ts)
    cuts, refused = set(), set()
    for (k1, t1), (k2, t2) in zip(tagged, tagged[1:]):
        if t1 == t2:
            continue
        cand = [k for k in range(k1, k2) if after.get(k) and after[k] != "drafting gap"]
        if len(cand) == 1:
            cuts.add(cand[0])
        else:
            refused.update(range(k1 + 1, k2))
            cuts.update({k1, k2 - 1})
            if between is not None:
                for k in range(k1 + 1, k2):
                    between.setdefault(order[k], set()).update({t1, t2})
    out, start = [], 0
    for c in sorted(cuts) + [len(order) - 1]:
        part = order[start:c + 1]
        start = c + 1
        if not part:
            continue
        if all(pos[i] in refused for i in part):
            out.append((part, None))
        else:
            out.append((part, sorted({t for i in part for t in tags_on.get(i, ())})))
    return out


# ── apartments ─────────────────────────────────────────────────────────────

def _unit_at(space, x, y):
    lo, cp = space["lo"], space["cell_pt"]
    r, c = int((y - lo[1]) / cp), int((x - lo[0]) / cp)
    for t, mask in sorted((space.get("units") or {}).items()):
        if 0 <= r < mask.shape[0] and 0 <= c < mask.shape[1] and mask[r, c]:
            return t
    return None


def scope_of(u1: Optional[str], u2: Optional[str]) -> Tuple[str, List[str]]:
    """Which apartments a wall belongs to, by what lies on its two sides."""
    if u1 and u1 == u2:
        return INTERIOR, [u1]
    if u1 and u2:
        return DEMISING, sorted([u1, u2])
    if u1 or u2:
        return PERIMETER, [u1 or u2]
    return NO_APARTMENT, []


def apportion(space, ps: Sequence[Piece], ppi: float) -> Dict[str, float]:
    """{"interior|2A": fraction, "demising|2A+2B": ..., ...} of the pieces'
    drawn length, read SIDE_PROBE_IN beyond each face every SAMPLE_STEP_IN.
    The membership map (plan_space) is the apartment; a wall runs past
    several, so it is split, never given to the one it mostly bounds."""
    acc: Counter = Counter()
    off = SIDE_PROBE_IN * ppi
    tot = 0.0
    for q in ps:
        n = max(1, int(math.ceil(q.length / (SAMPLE_STEP_IN * ppi))))
        w = q.length / n
        for k in range(n):
            m = q.a + (k + 0.5) * w
            if q.axis == "h":
                u1, u2 = _unit_at(space, m, q.s - off), _unit_at(space, m, q.e + off)
            else:
                u1, u2 = _unit_at(space, q.s - off, m), _unit_at(space, q.e + off, m)
            sc, us = scope_of(u1, u2)
            acc[sc + "|" + "+".join(us)] += w
            tot += w
    return {k: v / tot for k, v in sorted(acc.items())} if tot else {}


# ── what is not a wall: fill and stairs; one wall, once ──────────────────

def _union(spans: Iterable[Tuple[float, float]]) -> List[Tuple[float, float]]:
    out: List[List[float]] = []
    for a, b in sorted((min(a, b), max(a, b)) for a, b in spans):
        if out and a <= out[-1][1] + EPS_PT:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _span_len(spans: Sequence[Tuple[float, float]]) -> float:
    return sum(b - a for a, b in spans)


def _common(x: Sequence[Tuple[float, float]], y: Sequence[Tuple[float, float]]) -> float:
    """The length two unions of spans share."""
    got, i, j = 0.0, 0, 0
    while i < len(x) and j < len(y):
        lo, hi = max(x[i][0], y[j][0]), min(x[i][1], y[j][1])
        if hi > lo:
            got += hi - lo
        if x[i][1] < y[j][1]:
            i += 1
        else:
            j += 1
    return got


def _minus(x: Sequence[Tuple[float, float]], y: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    out = []
    for a, b in x:
        cur = a
        for c, d in y:
            if d <= cur or c >= b:
                continue
            if c > cur:
                out.append((cur, c))
            cur = max(cur, d)
        if cur < b:
            out.append((cur, b))
    return [(a, b) for a, b in out if b - a > EPS_PT]


def fill_strokes(lines: Dict[str, Sequence[Tuple[float, float, float]]], ppi: float) -> Dict[str, set]:
    """{axis: indices into lines[axis]} - the strokes of every hatch FAMILY: at least HATCH_MIN_STROKES strokes of one
    length (ends within HATCH_END_PT), each shorter than HATCH_STROKE_MAX_IN, parallel and evenly spaced. Fill, never
    a wall's face (see HATCH_MIN_STROKES)."""
    out: Dict[str, set] = {"h": set(), "v": set()}
    lo_g, hi_g = HATCH_GAP_IN[0] * ppi, HATCH_GAP_IN[1] * ppi
    fams: List[Tuple[str, float, float, float, float, float]] = []     # (axis, pitch, first, last, start, end)
    for ax, ls in lines.items():
        keyed: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        for i, (c, a, b) in enumerate(ls):
            if b - a < HATCH_STROKE_MAX_IN * ppi:
                keyed[(int(round(a / HATCH_END_PT)), int(round(b / HATCH_END_PT)))].append(i)
        # strokes of one length: their ends within HATCH_END_PT (neighbouring keys join)
        keys = sorted(keyed)
        parent = {k: k for k in keys}

        def find(k):
            while parent[k] != k:
                parent[k] = parent[parent[k]]
                k = parent[k]
            return k
        for k in keys:
            for da in (-1, 0, 1):
                for db in (-1, 0, 1):
                    o = (k[0] + da, k[1] + db)
                    if o in parent and o != k:
                        parent[find(o)] = find(k)
        groups: Dict[Tuple[int, int], List[int]] = defaultdict(list)
        for k in keys:
            groups[find(k)].extend(keyed[k])
        for idx in groups.values():
            if len(idx) < HATCH_MIN_STROKES:
                continue
            idx.sort(key=lambda i: ls[i][0])
            slots: List[List[int]] = []
            for i in idx:                                  # the same stroke drawn twice is one slot
                if slots and ls[i][0] - ls[slots[-1][0]][0] <= EPS_PT:
                    slots[-1].append(i)
                else:
                    slots.append([i])
            run = [slots[0]]

            def close(r):
                if len(r) >= HATCH_MIN_STROKES:
                    out[ax].update(i for sl in r for i in sl)
                    cs = [ls[sl[0]][0] for sl in r]
                    fams.append((ax, (cs[-1] - cs[0]) / (len(cs) - 1), cs[0], cs[-1],
                                 min(ls[i][1] for sl in r for i in sl), max(ls[i][2] for sl in r for i in sl)))
            for sl in slots[1:]:
                d = ls[sl[0]][0] - ls[run[-1][0]][0]
                if not (lo_g <= d <= hi_g):
                    close(run)
                    run = [sl]
                    continue
                if len(run) >= 2:
                    d0 = ls[run[-1][0]][0] - ls[run[-2][0]][0]
                    if abs(d - d0) > max(0.2, HATCH_EVEN_SHARE * d0):
                        close(run)
                        run = [run[-1], sl]
                        continue
                run.append(sl)
            close(run)
    # A FAMILY CUT SHORT IN THE MIDDLE (where a tag's leader runs through it): two families of one pitch and one band
    # on one lattice, one to three strokes apart; the strokes between them, on the lattice and starting or ending with
    # the families, are the pattern cut short - fill, never two faces of a wall (layered set B: two cross-hatch strokes
    # cut short at a 2A leader read as a 2" wall inside a 6" one). Beyond a family's last stroke nothing is taken: a
    # wall's end line one pitch past the hatch is its face.
    for f in fams:
        for g in fams:
            ax, pitch, _c0, c1, a0, b0 = f
            if g[0] != ax or g[2] <= c1 or abs(g[1] - pitch) > max(0.2, HATCH_EVEN_SHARE * pitch) \
                    or abs(g[4] - a0) > HATCH_END_PT or abs(g[5] - b0) > HATCH_END_PT:
                continue
            tol = max(0.2, HATCH_EVEN_SHARE * pitch)
            k_gap = (g[2] - c1) / pitch
            if abs(k_gap - round(k_gap)) * pitch > tol or not (2 <= round(k_gap) <= 4):
                continue
            for i, (c, a, b) in enumerate(lines.get(ax) or ()):
                if i in out[ax] or not (c1 < c < g[2]) or b - a >= HATCH_STROKE_MAX_IN * ppi:
                    continue
                k = (c - c1) / pitch
                if abs(k - round(k)) * pitch > tol or a < a0 - HATCH_END_PT or b > b0 + HATCH_END_PT:
                    continue
                if abs(a - a0) <= HATCH_END_PT or abs(b - b0) <= HATCH_END_PT:
                    out[ax].add(i)
    return out


def inside_perpendicular(pieces: Sequence[Piece]) -> List[bool]:
    """Per piece: True when it lies INSIDE a perpendicular piece's band - a stroke across that wall, from face to face."""
    out = [False] * len(pieces)
    for ax in ("h", "v"):
        other = [q for q in pieces if q.axis != ax]
        if not other:
            continue
        qs = np.array([[q.s, q.e, q.a, q.b] for q in other], dtype=float)
        t = INSIDE_TOL_PT
        for i, p in enumerate(pieces):
            if p.axis != ax:
                continue
            hit = (qs[:, 0] - t <= p.a) & (p.b <= qs[:, 1] + t) & (qs[:, 2] - t <= p.s) & (p.e <= qs[:, 3] + t)
            # ONE BOX, TWO READINGS: when the perpendicular piece lies inside this one's band too (a short closed stub,
            # its ends read as faces across it), they are one wall - the reading along its length (the thinner) stays
            mutual = (p.s - t <= qs[:, 2]) & (qs[:, 3] <= p.e + t) & (p.a - t <= qs[:, 0]) & (qs[:, 1] <= p.b + t)
            thinner = (p.e - p.s) < (qs[:, 1] - qs[:, 0])
            # A WALL'S END AT A JUNCTION: held only by a box shorter than it is thick (a junction's square, two end
            # lines read across it) and itself ending on the face of a wall that crosses it - it is that wall's stem,
            # not a stroke (the reference set's corridor wall lost every junction to its door jambs)
            short = (qs[:, 3] - qs[:, 2]) < (qs[:, 1] - qs[:, 0])
            held = hit & ~(mutual & thinner)
            if held.any() and short[held].all() and _ends_on_a_face(p, pieces):
                held[:] = False
            out[i] = bool(held.any())
    return out


def _ends_on_a_face(p: Piece, pieces: Sequence[Piece]) -> bool:
    """Does an end of `p` lie on a face line of a perpendicular piece longer than it is thick that reaches p's band
    (spans it, or stops at its edge: the crossing wall's faces broken where p's wall meets it)."""
    for q in pieces:
        if q.axis == p.axis or q.b - q.a < q.e - q.s:
            continue
        if q.a - INSIDE_TOL_PT <= p.e and p.s <= q.b + INSIDE_TOL_PT and any(
                abs(end - f) <= INSIDE_TOL_PT for end in (p.a, p.b) for f in (q.s, q.e)):
            return True
    return False


def stair_flights(page, sheet) -> Tuple[List[Dict[str, Any]], str]:
    """([{"axis", "rect"}] of every flight of a stair lib.plan_stairs reads at a verified scale, "" or why none were
    read). Its `axis` is the way its tread lines run: the stair climbs across it."""
    try:
        from lib import plan_stairs
        got = plan_stairs.read_page(page, sheet)
    except Exception as e:                      # noqa: BLE001 - a failed stair read never sinks the walls
        return [], f"stairs not read ({type(e).__name__}): no wall was taken for a stair's rail"
    fl = []
    for st in got.get("stairs") or []:
        if not st.get("scale_verified"):
            continue
        for f in st.get("flights") or []:
            fl.append({"axis": f["axis"], "rect": tuple(float(z) for z in f["rect"])})
    return fl, ""


def is_stair_line(w: Dict[str, Any], flights: Sequence[Dict[str, Any]], ppi: float) -> bool:
    """A counted wall along a flight, starting and stopping with it, no farther than a rail from its sides, no thicker
    than a rail (STAIR_RAIL_MAX_IN)."""
    if float(w["thick_in"]) > STAIR_RAIL_MAX_IN:
        return False
    lo, hi = w["_spans"][0][0], w["_spans"][-1][1]
    s, e = w["_band"]
    end, reach = STAIR_END_TOL_IN * ppi, STAIR_RAIL_REACH_IN * ppi
    for f in flights:
        if f["axis"] == w["axis"]:
            continue                             # along the treads, not along the climb
        r = f["rect"]
        (t0, t1), (a0, a1) = ((r[0], r[2]), (r[1], r[3])) if f["axis"] == "v" else ((r[1], r[3]), (r[0], r[2]))
        if lo >= t0 - end and hi <= t1 + end and s >= a0 - reach and e <= a1 + reach:
            return True
    return False


def _one_wall(members: Sequence[Dict[str, Any]], fits: Sequence[float], ppi: float, space, v) -> Dict[str, Any]:
    """Overlapping counted parallel walls as ONE wall: the outermost pair of faces, its length counted once."""
    ps = [q for w in members for q in w["_ps"]]
    s, e = min(w["_band"][0] for w in members), max(w["_band"][1] for w in members)
    spans = _union(x for w in members for x in w["_spans"])
    drawn = _union((q.a, q.b) for q in ps)
    opens = _minus(_union(x for w in members for x in w["_open"]), spans)
    L, D = _span_len(spans), _span_len(drawn)
    T = (e - s) / ppi
    fit = sorted({round(float(x), 3) for x in fits if abs(float(x) - T) <= LEGEND_FIT_IN})
    types = sorted({w["type"] for w in members if w["status"] == TYPED})
    w = {"axis": members[0]["axis"], "center_pt": round((s + e) / 2, 1),
         "from_pt": round(spans[0][0], 1), "to_pt": round(spans[-1][1], 1), "thick_in": round(T, 2),
         "pieces": sorted([[round(z, 1) for z in q.rect()] for q in ps]),
         "drawn_lf": round(D / ppi / 12, 2), "joint_lf": round((L - D) / ppi / 12, 2),
         "opening_lf": round(_span_len(opens) / ppi / 12, 2), "lf": round(L / ppi / 12, 2),
         "tags": sorted(t for m in members for t in m["tags"]), "viewport": v.title,
         "merged_from": len(members), "thickness_settled": len(fit) == 1,
         "legend_thick_in": fit[0] if len(fit) == 1 else None,
         "thickness_why": "" if len(fit) == 1 else (
             f"thickness not settled: its outermost faces are {T:.2f} in apart and "
             + ("no thickness of the legend is within 1/2 in of it" if not fit else
                f"{len(fit)} thicknesses of the legend are within 1/2 in of it ({', '.join(f'{x:g}' for x in fit)})"))}
    if len(types) == 1 and not any(m["status"] == AMBIGUOUS for m in members):
        w.update(status=TYPED, type=types[0], why="")
    elif len(types) > 1:
        w.update(status=AMBIGUOUS, type=None, why="one wall drawn as overlapping bands, tagged " + ", ".join(types))
    elif any(m["status"] == AMBIGUOUS for m in members):
        w.update(status=AMBIGUOUS, type=None, why=next(m["why"] for m in members if m["status"] == AMBIGUOUS))
    else:
        w.update(status=UNTYPED, type=None, why="no wall-type tag reaches this wall")
        # a corner tag's suggestion survives the merge when its members' suggestions agree (CORNER_TAG_IN)
        sug = {m["suggested_type"] for m in members if m.get("suggested_type")}
        if len(sug) == 1:
            w["suggested_type"] = next(iter(sug))
    if space is not None:
        w["apartments"] = {k: round(f * w["lf"], 2) for k, f in apportion(space, ps, ppi).items()}
    w.update(_ps=ps, _ptags=[t for m in members for t in m["_ptags"]], _spans=spans, _open=opens,
             _joints=_minus(spans, drawn), _band=(s, e))
    if any(m.get("corner_lf") for m in members):
        w["corner_lf"] = round(sum(m.get("corner_lf", 0.0) for m in members), 2)
        w["_corner_pt"] = sum(m.get("_corner_pt", 0.0) for m in members)
    return w


def trim_joints(ws: List[Dict[str, Any]], ppi: float, max_gap_pt: float, space=None,
                legend_tags: Optional[Dict[str, Optional[float]]] = None) -> List[Dict[str, Any]]:
    """A JOINT IS NOT A WALL WHERE A THICKER READING OF IT STANDS. A run joined across a gap because one face runs on
    (or a junction, a drafting gap) does not count the stretch of that gap where a THICKER parallel wall whose band
    overlaps its own stands - drawn, joined, or across the junction between two of its parts (no wider than
    `max_gap_pt`): that is the same wall read by its outermost faces, counted there (layered set B: a 3" band of skins
    at the north wall's two corners, joined along 73 ft over the 10" wall drawn between them). A run cut in two by it
    is two walls; the rest of an overlap is one wall (merge_overlaps).
    A THINNER WALL OF ANOTHER TYPE DRAWN IN THE JOINT is that wall, not the joint: where a thinner parallel wall whose
    band overlaps stands DRAWN, tagged with a type other than this run's and drawn at that type's legend thickness
    (`legend_tags`, within PROOF_AGREE_IN), the joint is cut (layered set A: a type-5 run, 17 1/2" at each column,
    joined along the 11 1/4" type-2 exterior wall between two columns). The walls of one drawing, the cut ones replaced."""
    tol = OVERLAP_MIN_IN * ppi
    out: List[Dict[str, Any]] = []
    for i, A in enumerate(ws):
        if not A.get("_joints"):
            out.append(A)
            continue
        s1, e1 = A["_band"]
        theirs: List[Tuple[float, float]] = []
        for j, B in enumerate(ws):
            if j == i or B["axis"] != A["axis"]:
                continue
            s2, e2 = B["_band"]
            # only a THICKER reading (its faces outside A's) takes a stretch from A's joint. A thinner reading inside
            # A's joint is A's own wall seen through a missing face: one wall with it (merge_overlaps)
            if min(e1, e2) - max(s1, s2) <= tol:
                continue
            if (e2 - s2) <= (e1 - s1) + EPS_PT:
                tb = B.get("type") if B.get("status") == TYPED else None
                want = (legend_tags or {}).get(tb) if tb is not None else None
                if (want is not None and tb != (A.get("type") if A.get("status") == TYPED else None)
                        and all(abs(q.t / ppi - float(want)) <= PROOF_AGREE_IN for q in B["_ps"])):
                    theirs += [(q.a, q.b) for q in B["_ps"]]
                continue
            theirs += list(B["_spans"])
        if not theirs:
            out.append(A)
            continue
        stands = _union(theirs)
        # across a junction between two of its parts (a run of it cut where its type changes)
        stands = _union(stands + [(b, c) for (_a, b), (c, _d) in zip(stands, stands[1:]) if c - b <= max_gap_pt])
        cut = _union((max(a, g0), min(b, g1)) for a, b in stands for g0, g1 in A["_joints"] if min(b, g1) > max(a, g0))
        if _span_len(cut) <= 2 * EPS_PT:
            out.append(A)
            continue
        old = A["lf"]
        left = _minus(A["_spans"], cut)
        groups = [g for g in left if any(g[0] - EPS_PT <= q.a and q.b <= g[1] + EPS_PT for q in A["_ps"])]
        for g in groups:
            k = [n for n, q in enumerate(A["_ps"]) if g[0] - EPS_PT <= q.a and q.b <= g[1] + EPS_PT]
            ps = [A["_ps"][n] for n in k]
            part = dict(A)
            part["_ps"] = ps
            part["_ptags"] = [A["_ptags"][n] for n in k]
            part["_spans"] = [g]
            part["_joints"] = _minus([g], _union((q.a, q.b) for q in ps))
            part["_open"] = [o for o in A["_open"] if g[0] <= o[0] and o[1] <= g[1]]
            part["_band"] = (min(q.s for q in ps), max(q.e for q in ps))
            part["pieces"] = [[round(z, 1) for z in q.rect()] for q in ps]
            part["tags"] = sorted(t for ts in part["_ptags"] for t in ts)
            part["drawn_lf"] = round(sum(q.length for q in ps) / ppi / 12, 2)
            part["lf"] = round((g[1] - g[0]) / ppi / 12, 2)
            part["joint_lf"] = round(part["lf"] - part["drawn_lf"], 2)
            part["opening_lf"] = round(_span_len(part["_open"]) / ppi / 12, 2)
            part["from_pt"], part["to_pt"] = round(g[0], 1), round(g[1], 1)
            part["center_pt"] = round(ps[0].c, 1)
            part["thick_in"] = round(sum(q.t * q.length for q in ps) / sum(q.length for q in ps) / ppi, 2)
            part["joint_trimmed_lf"] = round((old - _span_len(left) / ppi / 12) / max(len(groups), 1), 2)
            if space is not None:
                part["apartments"] = {kk: round(f * part["lf"], 2) for kk, f in apportion(space, ps, ppi).items()}
            out.append(part)
    return out


def merge_overlaps(ws: List[Dict[str, Any]], fits: Sequence[float], ppi: float, space, v) -> List[Dict[str, Any]]:
    """The walls of one drawing with every cluster of overlapping parallel walls made one (see OVERLAP_MIN_IN).
    Walls in no cluster are returned exactly as they were."""
    n = len(ws)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    tol = OVERLAP_MIN_IN * ppi
    for ax in ("h", "v"):
        ids = [i for i in range(n) if ws[i]["axis"] == ax]
        ids.sort(key=lambda i: ws[i]["_band"][0])
        for k, i in enumerate(ids):
            s1, e1 = ws[i]["_band"]
            for j in ids[k + 1:]:
                s2, e2 = ws[j]["_band"]
                if s2 >= e1 - tol:
                    break
                if min(e1, e2) - max(s1, s2) <= tol:
                    continue
                if _common(ws[i]["_spans"], ws[j]["_spans"]) > 2 * EPS_PT:
                    parent[find(j)] = find(i)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    out = []
    for i in range(n):
        g = groups.get(find(i))
        if g is None:
            continue
        if len(g) == 1:
            out.append(ws[i])
        else:
            out.append(_one_wall([ws[j] for j in g], fits, ppi, space, v))
        groups.pop(find(i))
    return out


def _within(o: Dict[str, Any], sq: Tuple[float, float, float, float], tol: float) -> bool:
    """Whether every drawn piece of wall `o` lies inside the square (x0, y0, x1, y1), to `tol`."""
    x0, y0, x1, y1 = sq
    return all(r[0] >= x0 - tol and r[1] >= y0 - tol and r[2] <= x1 + tol and r[3] <= y1 + tol
               for r in (q.rect() for q in o["_ps"]))


def take_corners(ws: List[Dict[str, Any]], ppi: float, space, stubs: Sequence[Piece] = ()) -> List[Dict[str, Any]]:
    """Give each L corner square to ONE of its two walls (see CORNER_TOL_IN). The skins and layer lines drawn INSIDE
    the square (the wall's layers turning the corner) are that corner, not walls of their own: they are taken with it.
    An L whose other leg is a STUB (a short piece, shorter than it is thick: the wall between the corner and a window)
    gives the square to the wall - the stub is counted nowhere, and the square was in no figure.
    The walls of one drawing, those taken into a corner removed."""
    tol = CORNER_TOL_IN * ppi
    base = {id(w): w["lf"] for w in ws}
    used = set()
    gone = set()
    hs = [w for w in ws if w["axis"] == "h"]
    vs = [w for w in ws if w["axis"] == "v"]

    def blockers(x, y, sq, skip):
        """(another wall stands in the square and runs out of it, [walls drawn wholly inside it])"""
        inside = []
        for o in ws:
            if o is skip[0] or o is skip[1] or id(o) in gone:
                continue
            ox0, oy0, ox1, oy1 = _box([q.rect() for q in o["_ps"]])
            if ox1 < sq[0] - tol or ox0 > sq[2] + tol or oy1 < sq[1] - tol or oy0 > sq[3] + tol:
                continue
            if _within(o, sq, tol):
                inside.append(o)
                continue
            s, e = o["_band"]
            u, c = (x, y) if o["axis"] == "h" else (y, x)
            if s - EPS_PT <= c <= e + EPS_PT and any(a - EPS_PT <= u <= b + EPS_PT for a, b in o["_spans"]):
                return True, inside
        return False, inside
    def respan(w, spans):
        w["_spans"] = _union(spans)
        w["lf"] = round(_span_len(w["_spans"]) / ppi / 12, 2)
        w["joint_lf"] = round(max(0.0, w["lf"] - w["drawn_lf"]), 2)
        w["from_pt"], w["to_pt"] = round(w["_spans"][0][0], 1), round(w["_spans"][-1][1], 1)

    def ends(w):
        """Every end of the wall's spans: its two outer ends and each end at an opening (a door it runs on across)."""
        return [(side, sp[0] if side < 0 else sp[1]) for sp in w["_spans"] for side in (-1, 1)]

    def clip(w, side, at, face):
        """The wall's span that ends at `at` cut back to `face`."""
        out_ = []
        for p, q in w["_spans"]:
            if side < 0 and abs(p - at) <= EPS_PT:
                p = max(p, face)
            elif side > 0 and abs(q - at) <= EPS_PT:
                q = min(q, face)
            if q - p > EPS_PT:
                out_.append((p, q))
        return out_

    for H in hs:
        hs_, he_ = H["_band"]
        for side, xe in ends(H):
            if (id(H), round(xe, 1)) in used:
                continue
            # an end of H that stops at a face of V, or inside V's band (a joint run into it), is an L with V
            for V in vs:
                vs_, ve_ = V["_band"]
                if not vs_ - tol <= xe <= ve_ + tol:
                    continue
                hit = None
                for vside, ye in ends(V):
                    if (id(V), round(ye, 1)) not in used and hs_ - tol <= ye <= he_ + tol:
                        hit = (vside, ye)
                        break
                if hit is None:
                    continue
                vside, ye = hit
                sq = (vs_, hs_, ve_, he_)
                blocked, inside = blockers((vs_ + ve_) / 2, (hs_ + he_) / 2, sq, (H, V))
                if blocked:
                    continue
                for o in inside:
                    gone.add(id(o))
                owner, other = (H, V) if base[id(H)] >= base[id(V)] - 0.005 else (V, H)
                a, b = ((vs_, ve_) if owner is H else (hs_, he_))
                had = _span_len(owner["_spans"])
                respan(owner, list(owner["_spans"]) + [(a, b)])
                owner["_corner_pt"] = owner.get("_corner_pt", 0.0) + (_span_len(owner["_spans"]) - had)
                owner["corner_lf"] = round(owner["_corner_pt"] / ppi / 12, 2)
                # the other wall runs to the FACE of the one that took the corner
                if other is H:
                    face, end_, at = (ve_ if side < 0 else vs_), side, xe
                else:
                    face, end_, at = (he_ if vside < 0 else hs_), vside, ye
                clipped = clip(other, end_, at, face)
                if clipped and _span_len(clipped) < _span_len(other["_spans"]) - EPS_PT:
                    # summed over its corners: a wall trimmed at both ends says both (it said only the last)
                    other["_trim_pt"] = other.get("_trim_pt", 0.0) + _span_len(other["_spans"]) - _span_len(clipped)
                    other["corner_trim_lf"] = round(other["_trim_pt"] / ppi / 12, 2)
                    respan(other, clipped)
                if inside:
                    owner["corner_pieces"] = owner.get("corner_pieces", 0) + sum(len(o["_ps"]) for o in inside)
                # the corner's ends, as they now stand, take no second corner
                used.update({(id(H), round(xe, 1)), (id(V), round(ye, 1))})
                for w_ in (H, V):
                    used.update((id(w_), round(z, 1)) for _sd, z in ends(w_)
                                if (w_ is H and vs_ - tol <= z <= ve_ + tol) or (w_ is V and hs_ - tol <= z <= he_ + tol))
                break
    # AN L WITH A STUB: a wall's free end inside a stub's band, the stub's end on the wall's band
    for W in ws:
        if id(W) in gone:
            continue
        ws_, we_ = W["_band"]
        for side in (-1, 1):
            xe = W["_spans"][0][0] if side < 0 else W["_spans"][-1][1]
            if (id(W), round(xe, 1)) in used:
                continue
            for q in stubs:
                if q.axis == W["axis"] or not q.s - tol <= xe <= q.e + tol:
                    continue
                # a LEG: one end on W's band, the other out of it (a piece wholly inside the band is the square itself)
                if not any(ws_ - tol <= ye <= we_ + tol for ye in (q.a, q.b)) or (
                        ws_ - tol <= q.a and q.b <= we_ + tol):
                    continue
                a, b = q.s, q.e
                if (side < 0 and b > xe + tol) or (side > 0 and a < xe - tol):
                    continue                                # the stub's band lies back over the wall: no corner
                c = (ws_ + we_) / 2
                x, y = ((a + b) / 2, c) if W["axis"] == "h" else (c, (a + b) / 2)
                sq = (a, ws_, b, we_) if W["axis"] == "h" else (ws_, a, we_, b)
                blocked, _inside = blockers(x, y, sq, (W, W))
                if blocked:
                    continue
                had = _span_len(W["_spans"])
                respan(W, list(W["_spans"]) + [(min(a, xe), max(b, xe))])
                W["_corner_pt"] = W.get("_corner_pt", 0.0) + (_span_len(W["_spans"]) - had)
                W["corner_lf"] = round(W["_corner_pt"] / ppi / 12, 2)
                used.add((id(W), round(xe, 1)))
                break
    if space is not None:
        for w in ws:
            if w.get("corner_lf") and w.get("apartments") is not None:
                w["apartments"] = {k: round(f * w["lf"], 2) for k, f in apportion(space, w["_ps"], ppi).items()}
    return [w for w in ws if id(w) not in gone]


# ── one plan ───────────────────────────────────────────────────────────────

#: A DASHED OPENING (2026-12-23): a layer whose own name holds one of these WORDS and whose ink is mostly dashed draws
#: openings, not walls - named "opening, not counted", never asked. Both facts are needed; the words are a closed list.
OPENING_WORDS = frozenset({"OPEN", "OPENING", "OPENINGS"})
#: a dash: a stroke no longer than DASH_MAX_PT on paper, its gap to the next collinear stroke DASH_GAP_PT; a dashed
#: line is at least DASH_MIN_STROKES of them in a row; a layer is drawn dashed when DASHED_SHARE of its ink is
DASH_MAX_PT, DASH_GAP_PT, DASH_MIN_STROKES, DASHED_SHARE = 18.0, (0.3, 18.0), 3, 0.8


def is_opening_layer(layer_name) -> bool:
    """Whether the layer's own name holds an OPENING_WORDS word (A-Wall-Open, A-WALL-OPENING)."""
    from lib.plan_space_layers import _WORDS
    return any(w.upper() in OPENING_WORDS for w in _WORDS.findall(own_layer_name(layer_name)))


def dashed_share(lines: Dict[str, Sequence[Tuple[float, float, float]]]) -> float:
    """The share of the ink {axis: [(coord, a, b)]} drawn as dashed lines (see DASH_MAX_PT)."""
    total = dashed = 0.0
    for ls in lines.values():
        rows: Dict[float, List[Tuple[float, float]]] = {}
        for c, a, b in ls:
            rows.setdefault(round(c, 1), []).append((a, b))
            total += b - a
        for segs in rows.values():
            segs.sort()
            run: List[Tuple[float, float]] = []
            for a, b in segs + [(float("inf"), float("inf"))]:
                if (b - a <= DASH_MAX_PT and run and DASH_GAP_PT[0] <= a - run[-1][1] <= DASH_GAP_PT[1]):
                    run.append((a, b))
                    continue
                if len(run) >= DASH_MIN_STROKES:
                    dashed += sum(q - p for p, q in run)
                run = [(a, b)] if b - a <= DASH_MAX_PT else []
    return dashed / total if total > 0 else 0.0


#: A LAYER PROVEN BY ITS TAGS: at least this many places where a wall-type diamond's leader ends on the layer's paired
#: faces AND the pair's drawn thickness is that tag's legend thickness (within PROOF_AGREE_IN)
PROOF_MIN_PLACES = 3
PROOF_AGREE_IN = 0.5


def prove_layers(unlisted: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]], sheet,
                 legend_tags: Dict[str, Optional[float]]) -> List[Dict[str, Any]]:
    """[{layer, places: [{tag, at, thick_in, legend_in}], why}] - the unlisted layers its tags prove hold walls."""
    out = []
    for u in unlisted:
        places = []
        for t in tags:
            want = legend_tags.get(t["text"])
            if want is None or not t.get("end"):
                continue
            # every leader's end (a tag with several leaders, read_tags_on): the tag is one place, proved by any of them
            for qx, qy in [tuple(t["end"])] + [(ld[2], ld[3]) for ld in (t.get("others") or [])]:
                v = sheet.at(qx, qy)
                if v is None or not v.verified or not v.pt_per_in:
                    continue
                hit = None
                for r in u.get("all_pieces") or u["pieces"]:
                    x0, y0, x1, y1 = r
                    if not (x0 - 1 <= qx <= x1 + 1 and y0 - 1 <= qy <= y1 + 1):
                        continue
                    w, h = x1 - x0, y1 - y0
                    if max(w, h) < 2 * min(w, h):
                        continue                              # no clear axis: no thickness to compare
                    th = min(w, h) / v.pt_per_in
                    if abs(th - float(want)) <= PROOF_AGREE_IN:
                        hit = {"tag": t["text"], "at": [round(t["x"], 1), round(t["y"], 1)],
                               "thick_in": round(th, 2), "legend_in": float(want)}
                        break
                if hit:
                    places.append(hit)
                    break
        if len(places) >= PROOF_MIN_PLACES:
            out.append({"layer": u["layer"], "places": places,
                        "why": (f"layer {u['layer']!r} is walls: {len(places)} wall-type tags' leaders end on its paired "
                                f"faces, each drawn at its type's legend thickness "
                                f"({', '.join(sorted({p['tag'] for p in places}, key=lambda x: (len(x), x)))})")})
    return out


#: an unlisted pair this much covered by counted walls' bands is those walls' inner lines
INNER_SHARE = 0.9
#: A STRUCTURAL OUTLINE (2026-12-23): a closed rectangle on an S-discipline layer of the architect's own sheet (S-Cols).
#: An unlisted pair on one (inside it to OUTLINE_TOL_PT, its thickness the outline's short side to OUTLINE_TOL_PT) is a
#: column under STRUCT_WALL_ASPECT, else a shear wall
STRUCT_LAYER = re.compile(r"(?i)^S-[A-Z]")
OUTLINE_TOL_PT = 1.5
STRUCT_WALL_ASPECT = 3.0


def structural_outlines(page) -> List[Tuple[float, float, float, float]]:
    """Every closed axis-aligned outline drawn on an S-discipline layer of the page (STRUCT_LAYER)."""
    from lib import plan_structural as PSt
    return [(x0, y0, x1, y1) for x0, y0, x1, y1, _L in
            PSt._closed_rects(page.drawings, lambda d: bool(STRUCT_LAYER.match(own_layer_name(d.get("layer")))), None)]


def on_outline(r: Sequence[float], outlines: Sequence[Tuple[float, float, float, float]]
               ) -> Optional[Tuple[float, float, float, float]]:
    """The structural outline the pair `r` lies on, or None."""
    t = min(r[2] - r[0], r[3] - r[1])
    for o in outlines:
        if (o[0] - OUTLINE_TOL_PT <= r[0] and r[2] <= o[2] + OUTLINE_TOL_PT and o[1] - OUTLINE_TOL_PT <= r[1]
                and r[3] <= o[3] + OUTLINE_TOL_PT and abs(min(o[2] - o[0], o[3] - o[1]) - t) <= OUTLINE_TOL_PT):
            return o
    return None


def _aspect(o: Sequence[float]) -> float:
    a, b = sorted((o[2] - o[0], o[3] - o[1]))
    return b / a if a > 0 else float("inf")


def _covered(r: Sequence[float], walls: Sequence[Dict[str, Any]], tol: float = 0.6) -> List[Tuple[float, float]]:
    """The stretches of the rectangle `r` (a pair of an unlisted layer) that lie inside a counted wall's band."""
    h = (r[2] - r[0]) >= (r[3] - r[1])
    a, b, s_, e_ = (r[0], r[2], r[1], r[3]) if h else (r[1], r[3], r[0], r[2])
    got = []
    for w in walls:
        if (w["axis"] == "h") != h:
            continue
        ws, we = w["_band"]
        if not (ws - tol <= s_ and e_ <= we + tol):
            continue
        got += [(max(a, x), min(b, y)) for x, y in w["_spans"] if min(b, y) > max(a, x)]
    return _union(got)


def inner_lines(out: Dict[str, Any], sheet, outlines: Sequence[Tuple[float, float, float, float]] = ()) -> None:
    """LINES INSIDE A COUNTED WALL ARE ITS OWN (in place): each unlisted layer's pairs that lie between a counted
    wall's faces (INNER_SHARE of their length) are that wall's inner lines - one NOT COUNTED record per layer, never
    asked; the layer is asked by the rest of its length alone, and not at all under UNLISTED_MIN_LF."""
    keep = []
    for u in out.get("unlisted_layers") or []:
        rects = u.pop("all_pieces", None) or u["pieces"]
        inner_pt, rest = 0.0, []
        lf_rest = 0.0
        cols: Dict[Tuple[float, ...], float] = {}
        for r in rects:
            o = on_outline(r, outlines) if outlines else None
            if o is not None and _aspect(o) < STRUCT_WALL_ASPECT:
                v0 = sheet.at((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
                ppi0 = getattr(v0, "pt_per_in", None) if v0 is not None else None
                cols[tuple(round(z, 1) for z in o)] = cols.get(tuple(round(z, 1) for z in o), 0.0) + (
                    max(r[2] - r[0], r[3] - r[1]) / ppi0 / 12 if ppi0 else 0.0)
                continue
            ln = max(r[2] - r[0], r[3] - r[1])
            cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            v = sheet.at(cx, cy)
            ppi = getattr(v, "pt_per_in", None) if v is not None else None
            if not ppi or ln <= 0:
                continue
            cov = _span_len(_covered(r, out["walls"]))
            if cov >= INNER_SHARE * ln:
                inner_pt += ln / ppi / 12
            else:
                rest.append(r)
                lf_rest += ln / ppi / 12
        if cols:
            out["not_counted"].append({"why": (f"column: {len(cols)} of layer {u['layer']!r}'s fills lie on a structural "
                                               f"column's outline (an S-discipline layer of this sheet) - the columns' "
                                               f"count, not walls"), "lf": round(sum(cols.values()), 1), "axis": None,
                                       "thick_in": None, "rect": u["bbox"], "columns": len(cols),
                                       "outlines": [list(k) for k in cols][:UNLISTED_KEEP],
                                       "viewport": ", ".join(u.get("viewports") or []), "layer": u["layer"]})
        if inner_pt > 0:
            out["not_counted"].append({"why": (f"inner lines: {inner_pt:.1f} LF of layer {u['layer']!r}'s paired lines lie "
                                               f"inside counted walls (between their faces) - those walls' own lines, "
                                               f"not walls"), "lf": round(inner_pt, 1), "axis": None, "thick_in": None,
                                       "rect": u["bbox"], "viewport": ", ".join(u.get("viewports") or []),
                                       "layer": u["layer"]})
        if lf_rest < UNLISTED_MIN_LF:
            continue
        if inner_pt > 0:
            u["paired_lf"] = round(lf_rest, 1)
            u["pieces"] = sorted(rest, key=lambda r: -((r[2] - r[0]) + (r[3] - r[1])))[:UNLISTED_KEEP]
            u["n_pieces"] = len(rest)
            u["inner_lf"] = round(inner_pt, 1)
            u["bbox"] = [min(r[0] for r in rest), min(r[1] for r in rest), max(r[2] for r in rest), max(r[3] for r in rest)]
        keep.append(u)
    if keep:
        out["unlisted_layers"] = keep
    else:
        out.pop("unlisted_layers", None)


def unlisted_layers(page, sheet, wall_layers: Iterable[str] = (), not_wall_layers: Iterable[str] = (),
                    openings: Optional[List[Dict[str, Any]]] = None, keep_all: bool = False) -> List[Dict[str, Any]]:
    """Every layer OUTSIDE the closed vocabulary that draws paired faces on this plan: [{layer, paired_lf, pieces,
    bbox, viewports}], largest first. A layer a person answered about (`wall_layers` / `not_wall_layers`) is not one,
    nor a layer named for what it is (is_known_not_wall), nor ink to be removed. Only drawings whose scale verified are
    read: a length is stated in feet. A layer named an opening AND drawn dashed (is_opening_layer, dashed_share) is not
    asked: it is appended to `openings` (when given) as "opening, not counted"."""
    told = _upper_set(wall_layers) | _upper_set(not_wall_layers)
    by_layer: Dict[str, Dict[str, list]] = {}
    for d in page.drawings:
        layer = d.get("layer")
        name = own_layer_name(layer)
        if not name or role_of(layer) is not None or is_known_not_wall(layer) or is_removal_layer(layer) \
                or name.upper() in told:
            continue
        acc = by_layer.setdefault(name, {"h": [], "v": []})
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            if abs(x2 - x1) < 0.1 and abs(y2 - y1) > 0:
                acc["v"].append((x1, min(y1, y2), max(y1, y2)))
            elif abs(y2 - y1) < 0.1 and abs(x2 - x1) > 0:
                acc["h"].append((y1, min(x1, x2), max(x1, x2)))
    out = []
    for name, lines in sorted(by_layer.items()):
        by_vp: Dict[int, Dict[str, list]] = {}
        for ax, ls in lines.items():
            for c, a, b in ls:
                x, y = ((a + b) / 2, c) if ax == "h" else (c, (a + b) / 2)
                v = sheet.at(x, y)
                if v is None or not v.verified or not v.pt_per_in:
                    continue
                by_vp.setdefault(sheet.viewports.index(v), {"h": [], "v": []})[ax].append((c, a, b))
        lf, rects, titles = 0.0, [], []
        for k, ls in sorted(by_vp.items()):
            v = sheet.viewports[k]
            got = 0.0
            for ax in ("h", "v"):
                for s_, e_, a_, b_ in bands(ls[ax], v.pt_per_in, UNLISTED_MAX_T_IN):
                    got += (b_ - a_) / v.pt_per_in / 12.0
                    rects.append([round(a_, 1), round(s_, 1), round(b_, 1), round(e_, 1)] if ax == "h"
                                 else [round(s_, 1), round(a_, 1), round(e_, 1), round(b_, 1)])
            if got > 0:
                lf += got
                titles.append(v.title or v.scale_text)
        if lf < UNLISTED_MIN_LF:
            continue
        if is_opening_layer(name) and dashed_share(lines) >= DASHED_SHARE:
            if openings is not None:
                openings.append({"layer": name, "lf": round(lf, 1), "axis": None, "thick_in": None,
                                 "rect": [min(r[0] for r in rects), min(r[1] for r in rects),
                                          max(r[2] for r in rects), max(r[3] for r in rects)],
                                 "viewport": ", ".join(titles),
                                 "why": (f"opening, not counted: layer {name!r} is named an opening and draws its "
                                         f"{lf:.1f} LF of paired lines dashed - not a wall")})
            continue
        out.append({"layer": name, "paired_lf": round(lf, 1),
                    "bbox": [min(r[0] for r in rects), min(r[1] for r in rects),
                             max(r[2] for r in rects), max(r[3] for r in rects)],
                    "pieces": sorted(rects, key=lambda r: -((r[2] - r[0]) + (r[3] - r[1])))[:UNLISTED_KEEP],
                    **({"all_pieces": rects} if keep_all else {}),
                    "n_pieces": len(rects), "viewports": titles})
    out.sort(key=lambda u: -u["paired_lf"])
    return out


def floor_walls(page, *, scale_sheet=None, space=None, widest_door_in: Optional[float] = None,
                legend_thickest_in: Optional[float] = None, wall_layers: Iterable[str] = (),
                not_wall_layers: Iterable[str] = (), set_legend: Optional[Tuple[float, str]] = None,
                legend_thicknesses: Optional[Sequence[float]] = None,
                legend_tags: Optional[Dict[str, Optional[float]]] = None) -> Dict[str, Any]:
    """Every wall on one plan with its type, length and apartments, or the
    reason it has none. `page` is a lib.plan_page.PlanPage; `scale_sheet`
    its plan_scale.Sheet (read when None); `space` its plan_space map (no
    apartments when None); `widest_door_in` the door schedule's widest door
    (plan_derive.widest_door_in; None: no doorway joins two pieces).
    `wall_layers` / `not_wall_layers`: the layers a person said do / do not draw walls on this set
    (lib.plan_layer_questions); every OTHER unlisted layer that draws paired faces is listed in
    "unlisted_layers" and the floor is not confirmed until it is answered.
    `set_legend`: (thickest wall, where) of the SET's wall legend (lib.plan_wall_legend.thickest_in) - the bound on a
    wall's thickness when this sheet prints no legend of its own; a sheet that prints one is bounded by it, as before.
    `legend_thicknesses`: every wall thickness the legend prints for this floor (the SET's, lib.plan_wall_legend.
    thicknesses_in); None: the sheet's own legend's. They settle the thickness of a wall drawn as overlapping bands.
    `legend_tags`: {tag: its legend thickness or None} the set's legend defines. On a plan whose wall-tag layers draw
    no diamond, its SYMBOL layers' diamonds of those tags are its tags (read_tags), and an unlisted layer they prove
    holds walls (prove_layers) is read as walls with no question - a pair on it of no wall type's thickness is named,
    not counted."""
    from lib import plan_scale
    from lib.plan_sheet import thickest_legend_wall_in

    out: Dict[str, Any] = {"refusal": None, "viewports": [], "walls": [], "by_type": {},
                           "untyped_lf": 0.0, "ambiguous_lf": 0.0, "tags": [], "unattached": [],
                           "short_pieces": [], "refused_viewports": [], "off_viewport_pt": 0.0,
                           "fill": [], "not_counted": [], "parapet_lf": 0.0, "parapet_notes": []}
    _sheet: List[Any] = []

    def sheet_of():
        if not _sheet:
            _sheet.append(scale_sheet if scale_sheet is not None else plan_scale.read_sheet(page))
        return _sheet[0]
    proven_lines: Dict[str, Dict[float, List[Tuple[float, float]]]] = {}
    if legend_tags:
        # A LAYER ITS TAGS PROVE: read as walls, no question (prove_layers)
        sym = read_tags(page, legend_tags)
        if any(t.get("on_symbol_layer") for t in sym):
            unl = unlisted_layers(page, sheet_of(), wall_layers, not_wall_layers, keep_all=True)
            got = prove_layers(unl, [t for t in sym if not t.get("not_in_legend")], sheet_of(),
                               {str(k).upper(): v for k, v in legend_tags.items()})
            if got:
                out["proven_layers"] = [{k: p[k] for k in ("layer", "places", "why")} for p in got]
                wall_layers = tuple(wall_layers) + tuple(p["layer"] for p in got)
                mine = wall_lines(page, tuple(p["layer"] for p in got), only_named=True)
                for ax in ("h", "v"):
                    for c, a, b in mine[ax]:
                        proven_lines.setdefault(ax, {}).setdefault(round(c, 1), []).append((a, b))
    lines = wall_lines(page, wall_layers)
    # A FILL ON A STRUCTURAL SHEAR WALL'S OUTLINE IS A WALL: its two faces are read with the wall layers
    souts = structural_outlines(page)
    if souts:
        for u in unlisted_layers(page, sheet_of(), wall_layers, not_wall_layers, keep_all=True):
            for r in u["all_pieces"]:
                o = on_outline(r, souts)
                if o is None or _aspect(o) < STRUCT_WALL_ASPECT:
                    continue
                if (r[2] - r[0]) >= (r[3] - r[1]):
                    lines["h"] += [(r[1], r[0], r[2]), (r[3], r[0], r[2])]
                else:
                    lines["v"] += [(r[0], r[1], r[3]), (r[2], r[1], r[3])]
                out.setdefault("structural_walls", []).append({"layer": u["layer"], "rect": [round(z, 1) for z in r],
                                                               "outline": [round(z, 1) for z in o]})

    def ask_layers(keep=False):
        # ONLY when there is one: a plan whose every paired-face layer is in the vocabulary writes what it wrote before
        u = unlisted_layers(page, sheet_of(), wall_layers, not_wall_layers, openings=out["not_counted"], keep_all=keep)
        if u:
            out["unlisted_layers"] = u
    if not lines["h"] and not lines["v"]:
        # a drawing printed WITHOUT layers (Baily, Legion) has none to read: its walls are
        # read from what it draws (plan_walls_unlayered). A page that has layers - and no
        # wall layer - is still refused here, exactly as before.
        from lib import plan_walls_unlayered as _ul
        if _ul.is_unlayered(page):
            return _ul.floor_walls(page, scale_sheet=scale_sheet, space=space,
                                   widest_door_in=widest_door_in, legend_thickest_in=legend_thickest_in)
        out["refusal"] = "no wall layer on this sheet"
        ask_layers()
        if out.get("unlisted_layers"):
            inner_lines(out, sheet_of(), structural_outlines(page))
        return out
    if legend_thickest_in is None:
        try:
            legend_thickest_in = thickest_legend_wall_in(page.words)
        except ValueError:
            if not set_legend or set_legend[0] is None:
                out["refusal"] = "no wall legend on this sheet to bound a wall's thickness" + (
                    f", and {set_legend[1]}" if set_legend else "")
                ask_layers()
                if out.get("unlisted_layers"):
                    inner_lines(out, sheet_of(), structural_outlines(page))
                return out
            legend_thickest_in = float(set_legend[0])
            out["thickness_bound"] = f"{legend_thickest_in:g} in, the thickest wall of the set's legend ({set_legend[1]})"
    max_t_in = legend_thickest_in + THICK_MARGIN_IN
    if legend_thicknesses is None:
        from lib.plan_sheet import legend_wall_thicknesses
        try:
            legend_thicknesses = [float(t) for t, _w in legend_wall_thicknesses(page.words)]
        except Exception:                        # noqa: BLE001 - no legend on the sheet: no thickness settles
            legend_thicknesses = []
    fits = [float(t) for t in legend_thicknesses or ()]
    _stairs: List[Any] = []

    def flights():
        if not _stairs:
            got, why = stair_flights(page, sheet_of())
            _stairs.append(got)
            if why:
                out["stair_read"] = why
        return _stairs[0]
    sheet = sheet_of()
    ask_layers(keep=True)                         # every pair kept: the ones inside counted walls are theirs (inner_lines)
    by_vp: Dict[int, Dict[str, list]] = {}
    for ax, ls in lines.items():
        for c, a, b in ls:
            x, y = ((a + b) / 2, c) if ax == "h" else (c, (a + b) / 2)
            v = sheet.at(x, y)
            if v is None:
                out["off_viewport_pt"] += b - a
                continue
            by_vp.setdefault(sheet.viewports.index(v), {"h": [], "v": []})[ax].append((c, a, b))
    out["off_viewport_pt"] = round(out["off_viewport_pt"], 1)
    openings = opening_boxes(page)
    doors = opening_boxes(page, ("door",))
    kin_openings = opening_boxes(page, plain=True)
    along = along_segments(page)
    solids = solid_boxes(page)
    hatch_pts = hatch_points(page)
    tags = read_tags(page, legend_tags)
    out["tags"] = [{"text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1)} for t in tags]
    claimed = set()
    for k in sorted(by_vp):
        v = sheet.viewports[k]
        paper = sum(b - a for ax in "hv" for _c, a, b in by_vp[k][ax])
        out["viewports"].append({"title": v.title, "scale": v.scale_text, "verified": bool(v.verified),
                                 "refusal": v.refusal, "wall_line_paper_pt": round(paper, 1)})
        if not v.verified or not v.pt_per_in:
            out["refused_viewports"].append({
                "title": v.title, "bbox": [round(z, 1) for z in v.drawing_bbox],
                "why": "scale not verified: " + (v.refusal or "no verified scale"),
                "wall_line_paper_pt": round(paper, 1)})
            continue
        ppi = v.pt_per_in
        # HATCH IS FILL: a family of short, parallel, evenly spaced strokes is a pattern, never a face
        drop = fill_strokes(by_vp[k], ppi)
        ink = {ax: [ln for i, ln in enumerate(by_vp[k][ax]) if i not in drop[ax]] for ax in ("h", "v")}
        stubs = jamb_stubs(ink, doors, ppi)
        pieces = [Piece(ax, s, e, a, b, vp=k) for ax in ("h", "v")
                  for s, e, a, b in bands(ink[ax], ppi, max_t_in, stubs[ax], fits)]
        # ... and a piece inside a perpendicular wall's band is a stroke across that wall
        across = inside_perpendicular(pieces)
        fill_lf = sum(p.length for p, x in zip(pieces, across) if x) / ppi / 12
        pieces = [p for p, x in zip(pieces, across) if not x]
        # A WINDOW DRAWN IN A WALL: the piece is cut where its fill stops and glass is drawn (window_stretches)
        vp_windows = []
        if drop["h"] or drop["v"] or hatch_pts:
            cut = []
            for p in pieces:
                other = "v" if p.axis == "h" else "h"
                ws_ = window_stretches(p, [by_vp[k][other][i] for i in drop[other]], hatch_pts, along[p.axis], ppi,
                                       solids)
                a = p.a
                for g0, g1 in ws_:
                    if g0 - a > EPS_PT:
                        cut.append(Piece(p.axis, p.s, p.e, a, g0, vp=k))
                    a = g1
                    rect = (g0, p.s, g1, p.e) if p.axis == "h" else (p.s, g0, p.e, g1)
                    vp_windows.append(rect)
                    out["not_counted"].append({
                        "why": ("window: drawn in the wall - its fill stops at the jambs and a frame or glass is "
                                "drawn between, so the solid wall ends there"),
                        "lf": round((g1 - g0) / ppi / 12, 2), "axis": p.axis, "thick_in": round(p.t / ppi, 2),
                        "rect": [round(z, 1) for z in rect], "viewport": v.title})
                if ws_:
                    if p.b - a > EPS_PT:
                        cut.append(Piece(p.axis, p.s, p.e, a, p.b, vp=k))
                else:
                    cut.append(p)
            pieces = cut
        if drop["h"] or drop["v"] or fill_lf:
            out["fill"].append({"viewport": v.title, "strokes": len(drop["h"]) + len(drop["v"]),
                                "pieces_across_a_wall": int(sum(across)), "pieces_across_lf": round(fill_lf, 1)})
        for p in pieces:
            p.jamb = p.length < MIN_FACE_IN * ppi - EPS_PT and any(
                p.axis == ax and p.s - 1.0 <= c <= p.e + 1.0 and a < p.b and b > p.a
                for ax in (p.axis,) for c, a, b in stubs[ax])
        short = [p for p in pieces if p.length < p.t and not p.jamb]
        pieces = [p for p in pieces if p.length >= p.t or p.jamb]
        run_of, joints = join_runs(pieces, ppi, openings, ink, max_t_in, widest_door_in, vp_windows)
        ends, short = absorb_short(short, pieces, run_of, ppi)
        stub_legs = list(short)                         # not a lone jamb return: those never take a corner
        # a jamb return that joined no wall is a short piece: listed, counted nowhere
        alone = defaultdict(list)
        for i, r in enumerate(run_of):
            alone[r].append(i)
        lone = {r for r, ix in alone.items() if all(pieces[i].jamb for i in ix)}
        short = short + [pieces[i] for r in lone for i in alone[r]]
        out["short_pieces"] += [{"axis": q.axis, "rect": [round(z, 1) for z in q.rect()],
                                 "length_in": round(q.length / ppi, 1)} for q in short]
        tags_on: Dict[int, List[str]] = defaultdict(list)
        mates: List[Tuple[int, str]] = []
        unknown_on: Dict[int, List[Tuple[str, str]]] = defaultdict(list)
        vp_leaders: List[Tuple[str, List[Tuple[float, float, float, float]], str]] = []
        fill_at = [((a + b) / 2, c) if ax == "h" else (c, (a + b) / 2)
                   for ax in ("h", "v") for i_, (c, a, b) in enumerate(by_vp[k][ax]) if i_ in drop[ax]]
        hatch_at = _hatched([p.rect() for p in pieces], hatch_pts + fill_at)
        vp_tags: List[Dict[str, Any]] = []
        for ti, t in enumerate(tags):
            if ti in claimed:
                continue
            x0, y0, x1, y1 = v.drawing_bbox
            if not (x0 <= t["x"] <= x1 and y0 <= t["y"] <= y1):
                continue
            claimed.add(ti)
            named, how = attach_all(t, pieces, run_of)
            vp_tags.append({"tag": t, "named": named, "how": how})
        settle_crossings(vp_tags, pieces, run_of, joints, legend_tags, ppi, hatch_at, lone)
        for g_ in vp_tags:
            t, named, how = g_["tag"], g_["named"], g_["how"]
            i = named[0][0] if named else None
            lds_ = ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or [])
            if lds_:
                vp_leaders.append((t["text"], [tuple(ld) for ld in lds_],
                                   "unattached" if i is None else "unknown" if t.get("not_in_legend") else "named"))
            if i is None:
                out["unattached"].append({"text": t["text"], "x": round(t["x"], 1),
                                          "y": round(t["y"], 1), "why": how,
                                          # where its leaders run and its box: the walls they reach are offered to a
                                          # person (tag_candidates, lib.plan_layer_questions TAG_Q)
                                          "leaders": [[round(z, 1) for z in ld] for ld in
                                                      ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or [])],
                                          "box": [round(z, 1) for z in t["box"]]})
            elif t.get("not_in_legend"):
                for i_, _ld in named:
                    unknown_on[i_].append((t["text"], t["not_in_legend"]))
            else:
                mine = {run_of[i_] for i_, _ld in named}
                for i_, ld in named:
                    tags_on[i_].append(t["text"])
                    j = corner_mate(dict(t, leader=ld, end=(ld[2], ld[3])) if ld else t, i_, pieces, ppi)
                    if j is not None and run_of[j] not in mine:      # a leg a leader reaches is typed, not suggested
                        mates.append((j, t["text"]))
        # A TAG TYPES ONLY THE WALL ITS LEADER ENDS IN OR CROSSES (see CORNER_TAG_IN): the other leg of its corner is
        # only SUGGESTED that type, for the question of its thickness
        suggest_on: Dict[int, set] = defaultdict(set)
        for j, text in mates:
            suggest_on[j].add(text)
        runs: Dict[int, List[int]] = defaultdict(list)
        for i, r in enumerate(run_of):
            runs[r].append(i)
        vp_walls = []
        for r in sorted(runs, key=lambda r: (pieces[runs[r][0]].axis, round(pieces[runs[r][0]].c, 1),
                                             min(pieces[i].a for i in runs[r]))):
            if r in lone:
                continue
            between: Dict[int, set] = {}
            for part, types in split_types(runs[r], pieces, joints, tags_on, between, hatch_at):
                vp_walls.append(_wall(part, types, pieces, joints, ends, ppi, v, space, tags_on))
                sug = sorted({t_ for i in part for t_ in suggest_on.get(i, ())})
                if len(sug) == 1 and vp_walls[-1]["status"] == UNTYPED:
                    vp_walls[-1]["suggested_type"] = sug[0]
                unk = sorted({u for i in part for u in unknown_on.get(i, ())})
                if unk and vp_walls[-1]["status"] == UNTYPED:
                    vp_walls[-1].update(
                        unknown_tags=[u for u, _b in unk],
                        why="tagged " + ", ".join(f"{u}, which the legend does not define (it defines {b})"
                                                  for u, b in unk) + ": not typed, never read as the tag it has")
                if types is None and any(i in between for i in part):
                    # BETWEEN TWO TAGS of different types across openings: asked, never chosen (lib.plan_layer_questions)
                    vp_walls[-1]["between_types"] = sorted(set().union(*(between.get(i, set()) for i in part)))
        # A STAIR'S RAIL IS NOT A WALL: named, in no figure
        fl = flights() if vp_walls else []
        if fl:
            keep = []
            # a run with wall fill or a wall tag is never a rail (ruled 2026-12-23): layered set A's wall between two
            # flights and its corridor wall carry the wall hatch and a type 9 diamond
            filled = dict(zip((id(w) for w in vp_walls),
                              _hatched([_box(w["pieces"]) for w in vp_walls], hatch_pts + fill_at)))
            for w in vp_walls:
                if is_stair_line(w, fl, ppi) and not w.get("tags") and not filled[id(w)]:
                    out["not_counted"].append({"why": "stair: a pair of lines along a flight, starting and stopping with "
                                                      "it (a rail or the flight's open edge), not a wall",
                                               "lf": w["lf"], "axis": w["axis"], "thick_in": w["thick_in"],
                                               "rect": [round(z, 1) for z in _box(w["pieces"])], "viewport": v.title})
                else:
                    keep.append(w)
            vp_walls = keep
        # ON A PROVEN LAYER, a pair of no wall type's thickness (a door's, a fixture's outline) is named, not counted
        if proven_lines:
            keep = []
            for w in vp_walls:
                if _on_proven_layer(w, proven_lines) and not any(
                        abs(w["thick_in"] - float(t)) <= PROOF_AGREE_IN for t in legend_tags.values() if t is not None):
                    out["not_counted"].append({
                        "why": (f"a pair of lines on layer {', '.join(p['layer'] for p in out['proven_layers'])!s} "
                                f"{w['thick_in']:g} in apart: no wall type of the legend is that thick (a door's or a "
                                f"fixture's outline), not a wall"),
                        "lf": w["lf"], "axis": w["axis"], "thick_in": w["thick_in"],
                        "rect": [round(z, 1) for z in _box(w["pieces"])], "viewport": v.title,
                        "layer": ", ".join(p["layer"] for p in out["proven_layers"])})
                else:
                    keep.append(w)
            vp_walls = keep
        # ONE WALL, ONCE: a joint over another reading of the wall is not counted; overlapping bands are one wall; an
        # L corner is taken once (and a corner over a parallel remnant is that wall's, once)
        vp_walls = trim_joints(vp_walls, ppi, (max_t_in + THICK_TOL_IN) * ppi, space, legend_tags)
        vp_walls = merge_overlaps(vp_walls, fits, ppi, space, v)
        vp_walls = take_corners(vp_walls, ppi, space, stub_legs)
        vp_walls = merge_overlaps(vp_walls, fits, ppi, space, v)
        share_through_openings(vp_walls, kin_openings + vp_windows, hatch_pts + fill_at, ppi, max_t_in, legend_tags)
        guess_never_beats_a_tag(vp_walls, vp_leaders)
        for rect in credit_windows(vp_walls, vp_windows, ppi):
            for n_ in out["not_counted"]:
                if n_.get("why", "").startswith("window:") and n_.get("rect") == [round(z, 1) for z in rect]:
                    n_["why"] += "; it borders no counted wall, so it is in no wall's gross"
        out["walls"].extend(vp_walls)
    for ti, t in enumerate(tags):
        if ti not in claimed:
            out["unattached"].append({"text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1),
                                      "why": "outside every drawing with a verified scale"})
    # A WALL CARRYING A STRUCTURAL WALL MARK (SW2): named, never asked its type - the structural rule settles it
    marks = [(_norm_word(w_[0]), float(w_[1]), float(w_[2])) for w_ in (getattr(page, "words", None) or ())
             if len(w_) >= 3 and STRUCT_MARK.match(_norm_word(w_[0]))]
    for w in out["walls"] if marks else ():
        on = [t for t, x, y in marks if _walls_at((x, y), [w], STRUCT_MARK_TOL_PT)]
        if on:
            w["struct_mark"] = on[0]
    # A PARAPET IS NAMED BY ITS OWN PRINTED NOTE, never by its look (ruled 2026-12-23)
    notes = name_parapets(page, out["walls"]) if out["walls"] else []
    by_type: Counter = Counter()
    for w in out["walls"]:
        if w["status"] == PARAPET:
            out["parapet_lf"] += w["lf"]
        elif w["status"] == TYPED:
            by_type[w["type"]] += w["lf"]
        elif w["status"] == UNTYPED:
            out["untyped_lf"] += w["lf"]
        elif w["status"] == AMBIGUOUS:
            out["ambiguous_lf"] += w["lf"]
    out["by_type"] = {k: round(by_type[k], 2) for k in sorted(by_type)}
    out["untyped_lf"] = round(out["untyped_lf"], 2)
    out["ambiguous_lf"] = round(out["ambiguous_lf"], 2)
    out["parapet_lf"] = round(out["parapet_lf"], 2)
    out["figures"] = figures(out["by_type"], out["untyped_lf"], out["ambiguous_lf"])
    out["types_on_plan"] = sorted({t["text"] for t in tags if t["text"]})
    if out.get("unlisted_layers"):
        inner_lines(out, sheet, souts)
    for i, w in enumerate(out["walls"], 1):
        w["id"] = i
    # A TAG WHOSE LEADER ENDS WHERE WALLS MEET names no wall: the walls without a type its leaders reach are offered to a
    # person (2026-12-23), never guessed
    for u in out["unattached"]:
        if u.get("leaders"):
            u["candidates"] = tag_candidates(u["leaders"], out["walls"], u["text"])
    out["parapet_notes"] = [{k: v for k, v in n.items() if k != "_wall"} for n in notes]
    for n, src in zip(out["parapet_notes"], notes):
        n["wall"] = src["_wall"]["id"] if src.get("_wall") is not None else None
    for w in out["walls"]:
        for key in [x for x in w if x.startswith("_")]:
            del w[key]
    # A PRINTED DIMENSION THE COUNT MISSES IS A LINE TO CHECK (ruled 2026-12-23): beside the wall total, never a number
    from lib import plan_walls_dimcheck as _dc
    cks = _dc.checks(page, sheet, out)
    if cks:
        out["dim_checks"] = [{k: q[k] for k in ("text", "printed_in", "measured_in", "residual_in", "axis", "a", "b",
                                                 "line", "viewport", "types", "say")} for q in cks]
    return out


# ── a tag that names no wall: the walls its leaders reach ──────────────────

#: a wall is offered for a tag that names no wall when the tag's leader touches its run (its pieces' box, this many
#: points round) and it is at least this many feet long
TAG_REACH_PT = 1.0
TAG_CANDIDATE_MIN_LF = 1.0


def tag_candidates(leaders: Sequence[Sequence[float]], walls: Sequence[Dict[str, Any]],
                   text: Optional[str] = None) -> List[Dict[str, Any]]:
    """[{"wall", "axis", "thick_in", "lf", "rect", "pieces"}]: the walls without a type a tag's leaders reach (with
    `text`, also a wall between two types that guess_never_beats_a_tag found that tag's leader on)."""
    out = []
    for w in walls:
        if w.get("status") not in (UNTYPED, AMBIGUOUS) or float(w.get("lf") or 0) < TAG_CANDIDATE_MIN_LF \
                or not w.get("pieces"):
            continue
        if w.get("status") == AMBIGUOUS and (text is None or text not in (w.get("tag_reach") or ())):
            continue
        xs = [r[0] for r in w["pieces"]] + [r[2] for r in w["pieces"]]
        ys = [r[1] for r in w["pieces"]] + [r[3] for r in w["pieces"]]
        box = (min(xs), min(ys), max(xs), max(ys))
        for ld in leaders:
            # (the reach guess_never_beats_a_tag uses: a wall offered here is never asked by its thickness)
            if _segment_meets_box(ld, box, TAG_REACH_PT):
                out.append({"wall": w.get("id"), "axis": w["axis"], "thick_in": w["thick_in"], "lf": w["lf"],
                            "rect": [min(xs), min(ys), max(xs), max(ys)], "pieces": w["pieces"]})
                break
    return out


# ── a parapet, named by its own printed note ───────────────────────────────

#: the note's word, and the words its head may hold: [height [HIGH]] PARAPET [WALL], then nothing or WITH ... (what its
#: cap is). ANY other word in the head line ("PARAPET ABOVE", "LOW PARAPET") and the note names nothing: it is listed
#: with its words. A closed vocabulary: a note is read only when every word of its head is known.
PARAPET_WORD = re.compile(r"^PARAPETS?$")
_HEIGHT = re.compile(r"""^(?:(\d{1,2})'(?:-?(\d{1,2})(?:")?)?|(\d{1,3})")$""")
_AFTER_OK = frozenset({"WITH", "W/"})
#: a line of the note: words this close (times the text height) along it are one line; a next line starts within this
#: far below the one before
LINE_GAP_H, NEXT_LINE_H = 1.3, 0.9
#: a leader starts within this far of the note (points, plus half the text height) and ends with an arrowhead: a closed
#: three-sided shape no bigger than ARROW_MAX_PT with a corner within ARROW_AT_PT of the leader's end
LEADER_REACH_PT, ARROW_MAX_PT, ARROW_AT_PT = 2.5, 15.0, 2.0
#: the arrow's tip names the wall its band holds, within this many points
TIP_TOL_PT = 1.0
#: a structural wall's mark written on a wall (SW2, SW-3A): the structural plan's wall, never asked its type here
STRUCT_MARK = re.compile(r"^SW-?\d{1,2}[A-Z]?$")
STRUCT_MARK_TOL_PT = 2.0


def _norm_word(t: str) -> str:
    return (str(t).upper().replace("\u2019", "'").replace("\u2032", "'").replace("\u2033", '"')
            .replace("\u201d", '"').replace("\u201c", '"').strip(",.;:"))


def height_in(token: str) -> Optional[float]:
    """3'-6" -> 42.0, 3'6" -> 42.0, 4' -> 48.0, 42" -> 42.0; None for anything else."""
    m = _HEIGHT.match(_norm_word(token))
    if not m:
        return None
    if m.group(3):
        return float(m.group(3))
    inch = int(m.group(2) or 0)
    return None if inch >= 12 else float(int(m.group(1)) * 12 + inch)


def feet_inches(v: float) -> str:
    """42.0 -> 3'-6\"."""
    ft, inch = divmod(int(round(v)), 12)
    return f"{ft}'-{inch}\""


def _frame(b):
    """A word box in its own reading frame: (u0, v0, u1, v1), u along the line, v down to the next line; None for
    text read right to left."""
    _t, x0, y0, x1, y1, d = b
    if d == "ltr":
        return (x0, y0, x1, y1)
    if d == "btt":
        return (-y1, x0, -y0, x1)
    if d == "ttb":
        return (y0, -x1, y1, -x0)
    return None


def _note_head(boxes, i):
    """The words of the line PARAPET box `i` stands in, in reading order, and the boxes of the note's lines (the head
    line and the lines under it)."""
    me = _frame(boxes[i])
    h = me[3] - me[1]
    same = [b for b in boxes if b[5] == boxes[i][5] and _frame(b) is not None]
    on = lambda f, g: min(f[3], g[3]) - max(f[1], g[1]) > 0.5 * h     # noqa: E731
    line = [boxes[i]]
    lo, hi = me[0], me[2]
    grew = True
    while grew:
        grew = False
        for b in same:
            f = _frame(b)
            if b in line or not on(f, me):
                continue
            if lo - LINE_GAP_H * h <= f[2] <= lo + 0.5 or hi - 0.5 <= f[0] <= hi + LINE_GAP_H * h:
                line.append(b)
                lo, hi = min(lo, f[0]), max(hi, f[2])
                grew = True
    line.sort(key=lambda b: _frame(b)[0])
    block = list(line)
    bottom = max(_frame(b)[3] for b in line)
    while True:
        nxt = [b for b in same if b not in block and bottom - 0.2 * h <= _frame(b)[1] <= bottom + NEXT_LINE_H * h
               and _frame(b)[2] >= lo - h and _frame(b)[0] <= hi + h]
        if not nxt:
            break
        block += nxt
        bottom = max(_frame(b)[3] for b in nxt)
    return line, block, h


def _read_head(words):
    """(height in inches or None, why not read or ""): the head line's words against the closed vocabulary."""
    ws = [_norm_word(w) for w in words]
    k = next(n for n, w in enumerate(ws) if PARAPET_WORD.match(w))
    before, after = ws[:k], ws[k + 1:]
    if after and after[0] == "WALL":
        after = after[1:]
    if after and after[0] not in _AFTER_OK:
        return None, "its words are not all known: " + " ".join(words)
    if not before:
        return None, ""
    if before[-1] in ("HIGH", "TALL"):
        before = before[:-1]
    if len(before) == 1 and height_in(before[0]) is not None:
        return height_in(before[0]), ""
    return None, "its words are not all known: " + " ".join(words)


def _chains(page):
    """Every open run of straight lines one drawing draws (not filled): [[its points, end to end]], and every small
    filled three-sided shape: [corners]."""
    runs, arrows = [], []
    for d in page.drawings:
        segs = [((it[1][0], it[1][1]), (it[2][0], it[2][1])) for it in d.get("items") or () if it[0] == "l"]
        if not segs:
            continue
        if d.get("filled") and len(segs) == 3:
            pts = [segs[0][0], segs[1][0], segs[2][0]]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            if max(xs) - min(xs) <= ARROW_MAX_PT and max(ys) - min(ys) <= ARROW_MAX_PT and abs(
                    segs[2][1][0] - segs[0][0][0]) < 0.6 and abs(segs[2][1][1] - segs[0][0][1]) < 0.6:
                arrows.append(pts)
            continue
        if d.get("filled"):
            continue
        # a run: each line starts where the one before ends
        pts = [segs[0][0], segs[0][1]]
        for p, q in segs[1:]:
            if abs(p[0] - pts[-1][0]) < 0.6 and abs(p[1] - pts[-1][1]) < 0.6:
                pts.append(q)
            else:
                pts = None
                break
        runs.extend([pts] if pts else [list(sg) for sg in segs])
    return runs, arrows


def _near_box(pt, box, reach):
    return box[0] - reach <= pt[0] <= box[2] + reach and box[1] - reach <= pt[1] <= box[3] + reach


def _walls_at(pt, walls, tol):
    hits = []
    for w in walls:
        for q in w["pieces"]:
            x0, x1 = sorted((q[0], q[2]))
            y0, y1 = sorted((q[1], q[3]))
            if x0 - tol <= pt[0] <= x1 + tol and y0 - tol <= pt[1] <= y1 + tol:
                hits.append(w)
                break
    return hits


def _tips(bb, h, runs, arrows) -> List[Tuple[float, float]]:
    """Where the leaders of the note in box `bb` point: the tip of each one's arrowhead."""
    reach = LEADER_REACH_PT + 0.5 * h
    tips = []
    for pts in runs:
        # a leader: one end outside the note, carrying the arrowhead (a note set just under its wall has a leader a few
        # points long), and the run starting at the note (any other point of it within reach: a leader drawn with the
        # note's underline turns at its corner)
        for q, rest in ((pts[-1], pts[:-1]), (pts[0], pts[1:])):
            if _near_box(q, bb, 0.5) or not any(_near_box(x, bb, reach) for x in rest):
                continue
            for ar in arrows:
                if min((c[0] - q[0]) ** 2 + (c[1] - q[1]) ** 2 for c in ar) <= ARROW_AT_PT ** 2:
                    tips.append(max(ar, key=lambda c: (c[0] - q[0]) ** 2 + (c[1] - q[1]) ** 2))
                    break
    return list(dict.fromkeys((round(t[0], 1), round(t[1], 1)) for t in tips))


def name_parapets(page, walls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """EVERY PARAPET NOTE ON THE PLAN, and the wall each one names (ruled 2026-12-23).

    A note is a line of text holding the word PARAPET whose head words are all known (_read_head). It names a wall:
      by its LEADER - a run of lines from the note (starting within LEADER_REACH_PT of it) whose far end carries an
        arrowhead (a small filled three-sided shape with a corner at that end); the arrow's TIP (its corner farthest
        from the end) lies on exactly one wall's band;
      or by being WRITTEN ON IT - the word PARAPET lies on exactly one wall's band.
    A line from the note with no arrowhead (a hatch clipped around the text) is not a leader. A wall the note names
    becomes status PARAPET with {"height_in" (the note's printed height, or None), "note", "how", "at"}; nothing else
    about it changes. -> [{"text", "at", "height_in", "how", "why", "_wall"}] one per note (why "" when it names a
    wall)."""
    boxes = [b for b in getattr(page, "directed_word_boxes", None) or () if len(b) >= 6]
    out: List[Dict[str, Any]] = []
    if not boxes:
        return out
    runs = arrows = None
    seen = set()
    for i, b in enumerate(boxes):
        if not PARAPET_WORD.match(_norm_word(b[0])) or _frame(b) is None or i in seen:
            continue
        line, block, h = _note_head(boxes, i)
        seen.update(n for n, x in enumerate(boxes) if x in line and PARAPET_WORD.match(_norm_word(x[0])))
        text = " ".join(str(x[0]) for x in line)
        at = [round((b[1] + b[3]) / 2, 1), round((b[2] + b[4]) / 2, 1)]
        note = {"text": text, "at": at, "height_in": None, "how": "", "why": "", "_wall": None}
        hgt, why = _read_head([x[0] for x in line])
        bb = (min(x[1] for x in block), min(x[2] for x in block), max(x[3] for x in block), max(x[4] for x in block))
        if runs is None:
            runs, arrows = _chains(page)
        if why:
            # a head of words that are not all known names nothing; it is LISTED when it points at something (a leader
            # with an arrowhead) or is written on a wall - a paragraph of general notes that mentions parapets is text
            if _tips(bb, h, runs, arrows) or _walls_at(((b[1] + b[3]) / 2, (b[2] + b[4]) / 2), walls, 0.0):
                note["why"] = why
                out.append(note)
            continue
        out.append(note)
        note["height_in"] = hgt
        tips = _tips(bb, h, runs, arrows)
        named, how = [], ""
        if tips:
            hits = [_walls_at(t, walls, TIP_TOL_PT) for t in tips]
            if any(len(x) > 1 for x in hits):
                note["why"] = f"its leader's arrow reaches {max(len(x) for x in hits)} walls (a corner): names neither"
                continue
            named = list({id(x[0]): x[0] for x in hits if x}.values())
            how = "leader"
            if not named:
                note["why"] = "its leader reaches no wall"
                continue
        else:
            hits = _walls_at(((b[1] + b[3]) / 2, (b[2] + b[4]) / 2), walls, 0.0)
            if len(hits) > 1:
                note["why"] = f"it is written on {len(hits)} walls: names neither"
                continue
            if not hits:
                note["why"] = "no leader with an arrowhead, and it is not written on a wall: it reaches no wall"
                continue
            named, how = hits, "written on it"
        if len(named) > 1:
            note["why"] = f"its leaders reach {len(named)} walls: names none of them"
            continue
        w = named[0]
        note.update(how=how, _wall=w)
        prev = w.get("parapet")
        if prev and prev.get("height_in") != hgt:
            heights = sorted({x for x in (prev.get("height_in"), hgt) if x is not None})
            prev["height_in"] = None
            prev["height_why"] = ("two notes on this wall give different heights: "
                                  + " and ".join(feet_inches(x) for x in heights))
            continue
        if prev:
            continue
        w["parapet"] = {"height_in": hgt, "note": text, "how": how, "at": at}
        w["status"] = PARAPET
        w["why"] = f"named a parapet by the printed note \"{text}\" ({how})"
    return out


def _on_proven_layer(w: Dict[str, Any], proven: Dict[str, Dict[float, List[Tuple[float, float]]]]) -> bool:
    """Whether both faces of every piece of wall `w` are drawn on a proven layer."""
    for q in w["_ps"]:
        rows = proven.get(q.axis) or {}
        for c in (q.s, q.e):
            segs = [seg for k in (round(c - 0.1, 1), round(c, 1), round(c + 0.1, 1)) for seg in rows.get(k, ())]
            if not any(a < q.b - EPS_PT and b > q.a + EPS_PT for a, b in segs):
                return False
    return True


def _box(rects: Sequence[Sequence[float]]) -> Tuple[float, float, float, float]:
    return (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects))


def figures(by_type: Dict[str, float], untyped_lf: float, ambiguous_lf: float
            ) -> Dict[str, Dict[str, float]]:
    """THE FIGURES, AS RULED (Roy, 2026-10-28, question 52): each type is its
    TAGGED length, and every type's figure carries the untyped and ambiguous
    length of the same scope beside it - a wall no tag reaches may be any
    type, so no type's figure is ever said without it. There is NO all-walls
    total: one would fold the untyped walls into a sum that hides them.
    {type: {"tagged_lf", "untyped_lf_beside", "ambiguous_lf_beside"}}."""
    return {t: {"tagged_lf": round(lf, 2), "untyped_lf_beside": round(untyped_lf, 2),
                "ambiguous_lf_beside": round(ambiguous_lf, 2)}
            for t, lf in sorted(by_type.items())}


def _wall(part, types, pieces, joints, ends, ppi, v, space, tags_on) -> Dict[str, Any]:
    ps = [pieces[i] for i in part]
    inside = set(part)
    joint_in = Counter()
    for i, j, why, g in joints:
        if i in inside and j in inside:
            joint_in[why] += g
    end_in = sum(q.length / ppi for q, i in ends if i in inside)
    drawn = sum(q.length for q in ps) / ppi / 12
    joint = (joint_in["junction"] + joint_in["one face continues"] + joint_in["drafting gap"]
             + end_in) / 12
    w = {"axis": ps[0].axis, "center_pt": round(ps[0].c, 1),
         "from_pt": round(min(q.a for q in ps), 1), "to_pt": round(max(q.b for q in ps), 1),
         "thick_in": round(sum(q.t * q.length for q in ps) / sum(q.length for q in ps) / ppi, 2),
         "pieces": [[round(z, 1) for z in q.rect()] for q in ps],
         "drawn_lf": round(drawn, 2), "joint_lf": round(joint, 2),
         "opening_lf": round(joint_in["opening"] / 12, 2), "lf": round(drawn + joint, 2),
         "tags": sorted(t for i in part for t in tags_on.get(i, ())),
         "viewport": v.title}
    if types is None:
        w.update(status=AMBIGUOUS, type=None,
                 why="between two tags of different types, with no single joint to cut at")
    elif len(types) == 1:
        w.update(status=TYPED, type=types[0], why="")
    elif not types:
        w.update(status=UNTYPED, type=None, why="no wall-type tag reaches this wall")
    else:                                  # unreachable: split_types cuts every change
        w.update(status=AMBIGUOUS, type=None, why="tags of different types: " + ", ".join(types))
    if space is not None:
        w["apartments"] = {k: round(f * w["lf"], 2) for k, f in apportion(space, ps, ppi).items()}
    # what it counts, along its line (pieces, explained joints, absorbed ends) and its band: one wall, once
    spans, opens, gaps = [(q.a, q.b) for q in ps], [], []
    for i, j, why, _g in joints:
        if i in inside and j in inside:
            (opens if why == "opening" else gaps).append((pieces[i].b, pieces[j].a))
    spans += gaps + [(q.a, q.b) for q, i in ends if i in inside]
    w.update(_ps=ps, _ptags=[list(tags_on.get(i, ())) for i in part], _spans=_union(spans), _open=_union(opens),
             _joints=_union(gaps),
             _band=(min(q.s for q in ps), max(q.e for q in ps)))
    # its extent is what it counts: an absorbed end (a jamb return) is in its lf, so it is inside from..to
    w["from_pt"], w["to_pt"] = round(w["_spans"][0][0], 1), round(w["_spans"][-1][1], 1)
    return w


# ── the level a plan is ────────────────────────────────────────────────────

def floor_of(sheet_title: Optional[str]) -> Optional[str]:
    """The ONE level the plan's title names (FLOOR_2, MEZZANINE, ROOF), or
    None. Floor identity comes from the sheet number and its title, never a
    registration fit (Roy's rule): a title that names no level - SET_UPDATED
    titles every plan "FLOOR PLAN" - or two, gives no floor."""
    from lib.plans.level_suggestion import tokens_in
    toks, _left = tokens_in(sheet_title or "")
    toks = sorted(set(toks))
    return toks[0] if len(toks) == 1 else None


# ── A-500: the types the set defines ───────────────────────────────────────

def _headings(ws):
    """[(kind, number, text, x, y)] for every "WALL TYPE <n>" / "PARTITION
    TYPE <n>" printed on one line."""
    out = []
    for t, x, y in ws:
        if t.upper() not in ("WALL", "PARTITION"):
            continue
        line = sorted((w for w in ws if abs(w[2] - y) <= 2 and x < w[1] <= x + 90), key=lambda w: w[1])
        if len(line) >= 2 and line[0][0].upper() == "TYPE" and re.fullmatch(r"\d{1,2}", line[1][0]):
            out.append((t.upper(), int(line[1][0]), f"{t.upper()} TYPE {line[1][0]}", x, y))
    return out


def partition_types(words: Sequence[Tuple[str, float, float]]) -> Dict[str, Dict[str, Any]]:
    """{tag: {"heading", "kind", "number", "description", "consistent"}} -
    every tag word (W1, P3) on a wall-type sheet with a heading "<WALL |
    PARTITION> TYPE <n>" beside it (to its right, within HEAD_REACH_PT
    across and HEAD_DROP_PT up or down: A-500 centres its diamond on the
    heading's three lines), and the line under that heading. `consistent`:
    the tag's letter and number agree with its heading (W - WALL,
    P - PARTITION). A tag with no heading beside it is not read."""
    ws = [(str(t), float(x), float(y)) for t, x, y in words]
    heads = _headings(ws)
    out: Dict[str, Dict[str, Any]] = {}
    for t, x, y in ws:
        tag = t.upper()
        if not TAG_TEXT.match(tag):
            continue
        near = sorted((math.hypot(hx - x, hy - y), k) for k, (_kd, _n, _tx, hx, hy) in enumerate(heads)
                      if 0 < hx - x <= HEAD_REACH_PT and abs(hy - y) <= HEAD_DROP_PT)
        if not near:
            continue
        kind, num, txt, hx, hy = heads[near[0][1]]
        # the cell: from the diamond to the next tag on its row
        nxt = [u[1] for u in ws if TAG_TEXT.match(u[0].upper()) and abs(u[2] - y) <= 4 and u[1] > x + 1]
        right = min(nxt) if nxt else x + CELL_FALLBACK_PT
        below = sorted((w for w in ws if 6 <= w[2] - hy <= 16 and x + 10 <= w[1] < right - 10),
                       key=lambda w: w[1])
        letter, digits = re.match(r"^([A-Z]+)(\d+)", tag).groups()
        out[tag] = {"heading": txt, "kind": kind.lower(), "number": num,
                    "description": " ".join(w[0] for w in below),
                    "consistent": int(digits) == num and letter[0] == kind[0]}
    return dict(sorted(out.items()))


def reconcile(plan_tags: Dict[str, Iterable[str]], table: Dict[str, Any]) -> Dict[str, Any]:
    """The plans' wall-type tags against the types a wall-type sheet defines.
    `plan_tags` {sheet label: tags read on it}. Every tag on a plan must be a
    type in the table, and every type in the table should be drawn somewhere
    - each is listed either way, never dropped."""
    on = defaultdict(set)
    for sheet, ts in plan_tags.items():
        for t in ts:
            if t:
                on[t].add(sheet)
    defined = set(table)
    return {"matched": sorted(set(on) & defined),
            "on_plans_not_in_table": {t: sorted(on[t]) for t in sorted(set(on) - defined)},
            "in_table_not_on_plans": sorted(defined - set(on)),
            "unreadable_tags_on": sorted({s for s, ts in plan_tags.items() if "" in set(ts)})}


# ── the by-eye check ───────────────────────────────────────────────────────

#: Colours a reader can tell apart; types beyond the palette cycle it.
PALETTE = [(20, 40, 140), (0, 120, 255), (0, 150, 0), (255, 140, 0), (170, 0, 220), (0, 190, 190),
           (150, 90, 40), (255, 0, 160), (0, 90, 60), (120, 120, 0), (90, 0, 90), (60, 60, 60)]
UNTYPED_RGB, AMBIGUOUS_RGB, REFUSED_RGB, SHORT_RGB = (230, 0, 0), (0, 0, 0), (170, 170, 170), (255, 220, 0)


def colours(types: Iterable[str]) -> Dict[str, Tuple[int, int, int]]:
    """One colour per type, by the type's sorted position: the same type has
    the same colour on every sheet rendered with the same list."""
    return {t: PALETTE[i % len(PALETTE)] for i, t in enumerate(sorted(set(types)))}


def render(page, result: Dict[str, Any], path: str, *, title: str = "", dpi: int = 100,
           types: Optional[Iterable[str]] = None) -> str:
    """Every wall of `result` (floor_walls) on the faded sheet, filled in its
    type's colour; UNTYPED red, AMBIGUOUS black, walls of a refused viewport
    grey (their raw wall-layer lines: no scale, no wall), short pieces
    yellow; each tag outlined in its type's colour with its leader, an
    unattached tag in red. A key with each type's LF is drawn top left."""
    from PIL import Image, ImageDraw, ImageFont
    k = dpi / 72.0
    im = page.render((0, 0, page.width, page.height), dpi).convert("RGB")
    im = Image.blend(im, Image.new("RGB", im.size, "white"), 0.75)
    d = ImageDraw.Draw(im)
    col = colours(list(types or []) + [w["type"] for w in result["walls"] if w.get("type")])

    def box(r, fill):
        d.rectangle([r[0] * k, r[1] * k, r[2] * k, r[3] * k], fill=fill)
    for v in result.get("refused_viewports") or []:
        x0, y0, x1, y1 = v["bbox"]
        for ax, ls in wall_lines(page).items():
            for c, a, b in ls:
                xm, ym = ((a + b) / 2, c) if ax == "h" else (c, (a + b) / 2)
                if x0 <= xm <= x1 and y0 <= ym <= y1:
                    seg = [(a * k, c * k), (b * k, c * k)] if ax == "h" else [(c * k, a * k), (c * k, b * k)]
                    d.line(seg, fill=REFUSED_RGB, width=2)
    for w in result["walls"]:
        fill = (col.get(w["type"]) if w["status"] == TYPED else
                UNTYPED_RGB if w["status"] == UNTYPED else AMBIGUOUS_RGB)
        for r in w["pieces"]:
            box(r, fill)
    for q in result.get("short_pieces") or []:
        box(q["rect"], SHORT_RGB)
    bad = {(u["x"], u["y"]) for u in result.get("unattached") or []}
    for t in read_tags(page):
        x0, y0, x1, y1 = t["box"]
        c = UNTYPED_RGB if (round(t["x"], 1), round(t["y"], 1)) in bad else col.get(t["text"], UNTYPED_RGB)
        d.polygon([(t["x"] * k, y0 * k), (x1 * k, t["y"] * k), (t["x"] * k, y1 * k), (x0 * k, t["y"] * k)],
                  outline=c, width=3)
        if t["leader"]:
            a, b, cc, e = t["leader"]
            d.line([(a * k, b * k), (cc * k, e * k)], fill=c, width=3)
    try:
        font = ImageFont.truetype("arial.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    y = 20
    d.text((20, y), title or "walls by type", fill=(0, 0, 0), font=font)
    y += 30
    rows = [(t, col[t], f"{t}: {lf:.1f} LF tagged (+{result['untyped_lf']:.1f} LF untyped on this plan)")
            for t, lf in result["by_type"].items()]
    rows += [("", UNTYPED_RGB, f"UNTYPED (no tag reaches it): {result['untyped_lf']:.1f} LF"),
             ("", AMBIGUOUS_RGB, f"AMBIGUOUS (type change not drawn): {result['ambiguous_lf']:.1f} LF"),
             ("", REFUSED_RGB, f"REFUSED (scale not verified): {len(result.get('refused_viewports') or [])} viewport(s)"),
             ("", SHORT_RGB, f"short pieces, counted nowhere: {len(result.get('short_pieces') or [])}")]
    for _t, c, text in rows:
        d.rectangle([20, y, 50, y + 20], fill=c)
        d.text((60, y), text, fill=(0, 0, 0), font=font)
        y += 26
    im.save(path)
    return path


# ── stored rows (the glyph pass's `walls` step; plan_glyph_pass) ──────────

#: Its own collection, like plan_areas: a wall row is no plan record, so
#: search never ranks it and the eval's record baseline does not move.
def wall_lf_parts(w: Dict[str, Any]) -> Tuple[Optional[float], float]:
    """(the wall's own measured length or None when the row has none, the length carried from column faces), feet.
    Takes a stored row, its payload or a reader's wall dict. See wall_lf."""
    p = w.get("payload") if isinstance(w.get("payload"), dict) else w
    try:
        own = None if p.get("lf") is None else float(p.get("lf"))
    except (TypeError, ValueError):
        own = None
    try:
        on = float(p.get("lf_on_column_faces") or 0.0)
    except (TypeError, ValueError):
        on = 0.0
    return own, (on if on > 0 else 0.0)


def wall_lf(w: Dict[str, Any]) -> float:
    """THE length of a wall (ruling 2026-12-22, P1-3): its own measured `lf` plus the framing on column faces that continues
    its line (`lf_on_column_faces`, feet: lib.plan_walls_ink.face_pieces_of). Takes a stored row, its payload or a reader's
    wall dict. The export, the wall confirmation and /wall-takeoff, and the reader's own totals all read a wall's length
    HERE (or through wall_lf_parts): no other code reads either field for a quantity (tests/test_wall_effective_lf.py)."""
    own, on = wall_lf_parts(w)
    return round((own or 0.0) + on, 4) if on else (own or 0.0)


def wall_length_share(payload: Dict[str, Any], share: float) -> Dict[str, Any]:
    """`payload` holding only `share` (0 to 1) of its wall's length, both parts of it: some of a row's pieces as a row
    of their own (lib.plan_wall_confirm.takeoff_rows)."""
    own, on = wall_lf_parts(payload)
    return {**payload, "lf": (own or 0.0) * share, **({"lf_on_column_faces": on * share} if on else {})}


COLLECTION = "plan_walls"
RECORD_TYPE = "wall"
#: 1 (2026-10-28): first version. Rows of a LAYERED set carry this and nothing else; they are unchanged.
WALLS_VERSION = 1
#: a row for a layer outside the closed vocabulary that draws paired faces (status OPEN: asked, not answered)
UNLISTED_LAYER = "unlisted_layer"
OPEN = "open"
#: a row for a printed PARAPET note that names no wall (name_parapets): its words and why
PARAPET_NOTE = "parapet_note"
#: a row for what is drawn like a wall and is not one (a stair's rail, a dashed opening) and one per drawing for its hatch
NOT_COUNTED, FILL = "not_counted", "fill"
#: Rows of a LAYERLESS set (source "unlayered") also carry `unlayered_version`. 2 (2026-12-21): the concrete stair, elevator
#: and shear walls are read from their stipple; columns, rails drawn under a room label and free-standing fixtures are kept
#: OUT of the walls (the oracle_proof row lists them: columns, not_walls); a door at a corner is bridged by its size
#: label. 5 (2026-12-22): a column is a row of its own (kind "column": size, perimeter, exposed and wrapped faces); a short
#: concrete body a wall tag's leader ends in, and a concrete wall's return, are walls; board that stays on a column is its wrap.
#: 6 (2026-12-22): a column row says where it stands against the walls it touches (`stands`), the column size printed on the
#: drawing that it is (`printed_size`) and its drawing's box (`viewport_box`); a column filled as two bodies is one column.
#: The column count and sizes come from the structural plan at the takeoff; these bodies corroborate it
#: (lib.plan_column_proof).
#: 1 (implicit, no key): everything before.
UNLAYERED_VERSION = 6

#: THE WORDS A PERSON READS for how a wall got its type (takeoff, Excel, questions): a type the drawing TAGGED on the wall
#: says nothing; every other way says so, plainly, and is never worded like a tag.
TYPE_BY_WORDS = {
    "tag": "tagged on the wall",
    "legend": "type read from the legend (its paint and thickness are drawn for this one type)",
    "legend thickness": "type read from the legend by thickness only, not tagged on the wall",
    "same line": "type read from the same wall line, not tagged on this wall",
    "other floor": "type read from the same wall on another floor, not tagged on this floor",
    "room rule": "type read by a rule measured on this set, not tagged on the wall",
    "paint": "furring painted on a concrete wall",
}
#: payload.kind of a row
WALL, REFUSED_VIEWPORT, REFUSED_SHEET, UNATTACHED_TAG = (
    "wall", "refused_viewport", "refused_sheet", "unattached_tag")
#: a COLUMN of a painted (layerless) set: its size, material, perimeter and exposed / wrapped faces (plan_walls_ink.column_faces);
#: a wall's length stops at its faces. Status MEASURED: the geometry is the paint's; no length of it is in any wall.
COLUMN, MEASURED = "column", "measured"
REFUSED, UNATTACHED = "refused", "unattached"
#: a printed dimension the counted run disagrees with (plan_walls_dimcheck.checks): status CHECK, a line for the person
#: beside the wall total, never a number and never a question
DIM_CHECK, CHECK = "dim_check", "check"
#: The page fields every row cites (plan_areas.CITE).
CITE = ("project_id", "company_id", "file_id", "file_hash", "file_name",
        "page_id", "page_number", "sheet_number", "sheet_title", "discipline")


def _in_box(x: float, y: float, b) -> bool:
    return b[0] <= x <= b[2] and b[1] <= y <= b[3]


def wall_rows(result: Dict[str, Any], page: Dict[str, Any], *,
              track: Optional[str] = None) -> List[Dict[str, Any]]:
    """The rows one plan writes (floor_walls' result, the page it cites):

      wall              one per wall (a run, or its part where the type
                        changes): status typed / untyped / ambiguous, its
                        type, lf (drawn + joints), drawn / joint / opening
                        LF, thickness, where it is, its tags, its apartments
      refused_viewport  one per drawing whose scale did not verify: no wall
                        in it has a length; the tags drawn in it are named
                        on this row, not one row each
      refused_sheet     the plan as a whole (no wall layer, no wall legend)
      unattached_tag    a tag that names no wall, in a drawing that verified

    Every row says its track and the plan's floor - the ONE level its title
    names (floor_of), or None. Nothing here is a total: a floor's or the
    building's figure is the sum of its typed rows, with its untyped rows'
    LF beside it (ruling 52)."""
    floor = floor_of(page.get("sheet_title"))
    base = {k: page.get(k) for k in CITE}

    def row(kind, status, **payload):
        return {**base, "record_type": RECORD_TYPE, "unit": None, "status": status,
                "payload": {"kind": kind, "track": track, "floor": floor,
                            "drawing_track": page.get("drawing_track"),
                            "drawing_track_label": page.get("drawing_track_label"),
                            "walls_version": WALLS_VERSION, **payload}}
    out: List[Dict[str, Any]] = []
    if result.get("refusal"):
        out.append(row(REFUSED_SHEET, REFUSED, why=result["refusal"]))
    scale = {v["title"]: v["scale"] for v in result.get("viewports") or []}
    #: the drawing's box on the page, by title: a painted read's extent (the column census counts the structural plan's
    #: columns inside it, lib.plan_column_proof)
    vbox = {v["title"]: v.get("bbox") for v in result.get("viewports") or []}
    leg_rows = (result.get("legend") or {}).get("rows") or []
    for w in result.get("walls") or []:
        xs = [r[0] for r in w["pieces"]] + [r[2] for r in w["pieces"]]
        ys = [r[1] for r in w["pieces"]] + [r[3] for r in w["pieces"]]
        out.append(row(WALL, w["status"], wall_type=w.get("type"), lf=w["lf"],
                       drawn_lf=w["drawn_lf"], joint_lf=w["joint_lf"], opening_lf=w["opening_lf"],
                       thick_in=w["thick_in"], axis=w["axis"],
                       rect=[min(xs), min(ys), max(xs), max(ys)], pieces=w["pieces"],
                       tags=w["tags"], apartments=w.get("apartments"),
                       **({"quads": w["quads"], "skew_deg": w["skew_deg"]} if w.get("quads") else {}),
                       **({"looks": w["looks"]} if w.get("looks") else {}),
                       **({"open_air": w["open_air"]} if w.get("open_air") else {}),
                       # one wall drawn as overlapping bands (merge_overlaps) and an L corner it took (take_corners)
                       **({k: w[k] for k in ("merged_from", "thickness_settled", "legend_thick_in", "thickness_why")}
                          if w.get("merged_from") else {}),
                       **({"corner_lf": w["corner_lf"]} if w.get("corner_lf") else {}),
                       **({"joint_trimmed_lf": w["joint_trimmed_lf"]} if w.get("joint_trimmed_lf") else {}),
                       **({"corner_pieces": w["corner_pieces"]} if w.get("corner_pieces") else {}),
                       **({"corner_trim_lf": w["corner_trim_lf"]} if w.get("corner_trim_lf") else {}),
                       # a wall its own printed PARAPET note names (name_parapets): the note, how it reaches it, its height
                       **({"parapet": w["parapet"]} if w.get("parapet") else {}),
                       # a structural wall's mark written on it (SW2): never asked its type (lib.plan_layer_questions)
                       **({"struct_mark": w["struct_mark"]} if w.get("struct_mark") else {}),
                       # an untagged wall between two tags of different types (split_types): asked which it is
                       **({"between_types": w["between_types"]} if w.get("between_types") else {}),
                       # untyped, in the inside of a corner whose tag's leader ends in the other leg: that tag is the
                       # suggested answer of its thickness question, never its type (see CORNER_TAG_IN)
                       **({"suggested_type": w["suggested_type"]}
                          if w.get("suggested_type") and w.get("status") == UNTYPED else {}),
                       # tagged with a type the legend does not define (14A beside 14): named, never typed
                       **({"unknown_tags": w["unknown_tags"]} if w.get("unknown_tags") else {}),
                       # a tag that names no wall reaches it (guess_never_beats_a_tag): asked in that tag's question
                       **({"tag_reach": w["tag_reach"]} if w.get("tag_reach") else {}),
                       **({"guess_refused": w["guess_refused"]} if w.get("guess_refused") else {}),
                       # windows cut out of it (window_stretches): in opening_lf, never in lf - gross = lf + opening_lf
                       **({"window_lf": w["window_lf"]} if w.get("window_lf") else {}),
                       viewport=w.get("viewport"), scale_text=scale.get(w.get("viewport"), ""),
                       why=w.get("why") or "",
                       **({"source": result["source"], "proof_share": w.get("proof_share"), "proof_by": w.get("proof_by"),
                           "measured_type": w.get("measured_type"), "type_note": w.get("type_note"),
                           "unlayered_version": UNLAYERED_VERSION, "viewport_box": vbox.get(w.get("viewport"))}
                          if result.get("source") else {}),
                       # a painted set (plan_walls_ink): what kind of body the paint drew, and what is in doubt about it
                       **({"wall_kind": w["kind"], "type_by": w.get("type_by"), "stub": w.get("stub"),
                           "free_ends": w.get("free_ends") or [], "furring_of": w.get("furring_of"),
                           # framing on a column's face that continues this wall's line: its length goes with this wall,
                           # once (feet; plan_walls_ink.face_pieces_of) - `lf` stays the wall's own measured length
                           **({"lf_on_column_faces": w["lf_on_column_faces"]} if w.get("lf_on_column_faces") else {}),
                           "room_check": w.get("room_check"), "thick_note": w.get("thick_note"), "thick_by": w.get("thick_by"),
                           **({"tag_conflict": w["tag_conflict"]} if w.get("tag_conflict") else {}),
                           # a painted wall whose type the drawing does not show: the legend entries of its thickness, quoted
                           **({"type_options": [{"tag": r["tag"], "says": r.get("describes") or r.get("text") or ""}
                                                for r in leg_rows if abs(r["thickness_in"] - w["thick_in"]) <= 0.75]}
                              if w["status"] == "untyped" and w.get("proof_by") else {})} if w.get("kind") else {})))
    for o in result.get("oracle") or []:
        # layerless drawings only: what the room-area oracle found on this drawing
        rs = [x for x in o.get("rooms") or [] if x.get("oracle")]
        by = Counter(x["status"] for x in rs)
        out.append(row("oracle_proof", "proof", viewport=o.get("viewport"), oracle_rooms=len(rs),
                       matched=by.get("matched", 0), shared=by.get("shared", 0),
                       disagrees=by.get("disagrees", 0), open=by.get("open", 0) + by.get("off_plan", 0),
                       tolerance_pct=2.0, dimension_strings=(o.get("dimensions") or {}).get("strings"),
                       dimension_strings_agreeing=(o.get("dimensions") or {}).get("agree"),
                       apartments=o.get("apartments") or [],
                       # where each printed room's label stands: a wall belongs to the apartment of the room it bounds
                       room_marks=[{"name": x["name"], "x": x["at"][0], "y": x["at"][1], "value": x.get("value")}
                                   for x in (o.get("rooms") or []) if x.get("at")],
                       shaft_marks=list(result.get("shaft_marks") or []),
                       # what the reader found and kept OUT of the walls (a picture shows it, a count never includes it)
                       unlayered_version=UNLAYERED_VERSION, pt_per_in=o.get("pt_per_in"),
                       columns=[c["rect"] for c in result.get("columns") or [] if c.get("viewport") == o.get("viewport")],
                       paint=next((p_ for p_ in result.get("paint") or [] if p_.get("viewport") == o.get("viewport")), None),
                       not_walls=[n for n in result.get("not_walls") or [] if n.get("viewport") == o.get("viewport")],
                       window_openings=[c["rect"] for c in result.get("window_openings") or [] if c.get("viewport") == o.get("viewport")],
                       why=(f"{by.get('matched', 0)} of {len(rs)} rooms printed twice on the sheet close and "
                            "match their printed area within 2%; a wall length is kept only beside such a room, or where a "
                            "chain of printed dimensions that agree with the drawing spans it end to end")))
    for c in result.get("columns") or []:
        if c.get("perimeter_in") is None:
            continue              # (a column an older reading lists by its box only: no size, no faces - shown on the oracle row)
        out.append(row(COLUMN, MEASURED, material=c.get("material"), size_in=c["size_in"], perimeter_in=c["perimeter_in"],
                       exposed_in=c["exposed_in"], wrapped_in=c["wrapped_in"], faces=c.get("faces") or [], rect=c["rect"],
                       quad=c.get("quad"), viewport=c.get("viewport"), scale_text=scale.get(c.get("viewport"), ""),
                       viewport_box=vbox.get(c.get("viewport")) or c.get("extent"),
                       # where it stands against the walls it touches, and a column size the drawing prints that it is
                       # (plan_walls_ink.stands / printed_size_of): what lib.plan_column_proof needs besides the structure
                       stands=c.get("stands"), stands_why=c.get("stands_why"), printed_size=c.get("printed_size"),
                       face_strips=int(c.get("face_strips") or 0), face_framed=int(c.get("face_framed") or 0),
                       # every piece on its faces and where each one went (plan_walls_ink.face_pieces_of): the takeoff's
                       # furring, board and short-piece lengths, and the accounting that the parts add up
                       **({"face_pieces": c["face_pieces"], "face_account": c["face_account"]}
                          if c.get("face_account") is not None else {}),
                       # a round or many-sided body (plan_walls_ink.round_columns): its size is its rectangle, its
                       # perimeter its own outline's
                       **({"shape": c["shape"]} if c.get("shape") else {}),
                       why=c.get("why") or "", unlayered_version=UNLAYERED_VERSION))
    refused = result.get("refused_viewports") or []
    in_refused: Dict[int, List[str]] = defaultdict(list)
    for u in result.get("unattached") or []:
        k = next((i for i, v in enumerate(refused) if _in_box(u["x"], u["y"], v["bbox"])), None)
        if k is not None:
            in_refused[k].append(u["text"])
            continue
        out.append(row(UNATTACHED_TAG, UNATTACHED, tag=u["text"], at=[u["x"], u["y"]], why=u["why"],
                       **({"candidates": u["candidates"], "box": u.get("box")} if u.get("candidates") else {})))
    for k, v in enumerate(refused):
        out.append(row(REFUSED_VIEWPORT, REFUSED, viewport=v["title"], rect=v["bbox"], why=v["why"],
                       wall_line_paper_pt=v["wall_line_paper_pt"],
                       tags_in_it=sorted(in_refused.get(k, []))))
    for u in result.get("unlisted_layers") or []:
        # a layer outside the closed vocabulary that draws paired faces: asked once per set (lib.plan_layer_questions);
        # this floor's walls are not confirmed until it is answered. LAST, so no other row's ordinal moves
        out.append(row(UNLISTED_LAYER, OPEN, layer=u["layer"], paired_lf=u["paired_lf"], rect=u["bbox"],
                       pieces=u["pieces"], n_pieces=u["n_pieces"], viewports=u["viewports"],
                       why=(f"layer {u['layer']!r} is not a wall layer by name and draws {u['paired_lf']:g} LF of paired "
                            f"faces on this plan: nobody has said whether they are walls")))
    # WHAT IS NOT A WALL, NAMED (2026-12-23): a stair's rail, a hatch, a dashed opening. LAST, so no other row's ordinal moves
    for nc in result.get("not_counted") or []:
        out.append(row(NOT_COUNTED, NOT_COUNTED, why=nc["why"], lf=nc.get("lf"), axis=nc.get("axis"),
                       thick_in=nc.get("thick_in"), rect=nc.get("rect"), viewport=nc.get("viewport"),
                       **({"layer": nc["layer"]} if nc.get("layer") else {})))
    for f in result.get("fill") or []:
        out.append(row(FILL, NOT_COUNTED, viewport=f["viewport"], strokes=f["strokes"],
                       pieces_across_a_wall=f["pieces_across_a_wall"], pieces_across_lf=f["pieces_across_lf"],
                       why=(f"hatch: {f['strokes']} strokes of evenly spaced families and {f['pieces_across_a_wall']} "
                            f"pieces across another wall's band ({f['pieces_across_lf']:g} LF) are fill, not walls")))
    # A PARAPET NOTE THAT NAMES NO WALL (2026-12-23), named with its words and why. LAST, so no other row's ordinal moves
    for n in result.get("parapet_notes") or []:
        if n.get("wall") is None:
            out.append(row(PARAPET_NOTE, UNATTACHED, text=n["text"], at=n["at"], height_in=n.get("height_in"),
                           why=n.get("why") or ""))
    # A PRINTED DIMENSION THE COUNT MISSES (2026-12-23): a line to check. LAST, so no other row's ordinal moves
    for q in result.get("dim_checks") or ():
        out.append(row(DIM_CHECK, CHECK, **{("line_at" if k == "line" else k): v for k, v in q.items()}))
    for i, r in enumerate(out):
        r["ordinal"] = i
    return out


__all__ = ["MIN_FACE_IN", "MIN_T_IN", "LAYER_GAP_IN", "THICK_MARGIN_IN", "CENTER_TOL_IN", "THICK_TOL_IN",
           "SMALL_GAP_IN", "TYPED", "UNTYPED", "AMBIGUOUS", "PARAPET", "PARAPET_NOTE", "name_parapets", "height_in",
           "feet_inches", "Piece", "wall_lines", "bands",
           "opening_boxes", "read_tags", "attach", "join_runs", "absorb_short", "split_types", "scope_of",
           "apportion", "floor_walls", "figures", "floor_of", "wall_rows", "COLLECTION", "RECORD_TYPE",
           "WALLS_VERSION", "WALL", "COLUMN", "UNLISTED_LAYER", "OPEN", "NOT_COUNTED", "FILL", "fill_strokes",
           "inside_perpendicular", "stair_flights", "is_stair_line", "merge_overlaps", "take_corners", "trim_joints", "unlisted_layers",
           "is_opening_layer", "dashed_share", "OPENING_WORDS",
           "prove_layers", "read_tags_on", "PROOF_MIN_PLACES", "is_wall_layer",
           "UNLISTED_MAX_T_IN", "UNLISTED_MIN_LF", "MEASURED", "REFUSED_VIEWPORT", "REFUSED_SHEET", "UNATTACHED_TAG", "REFUSED", "UNATTACHED", "partition_types", "reconcile", "colours", "render"]
