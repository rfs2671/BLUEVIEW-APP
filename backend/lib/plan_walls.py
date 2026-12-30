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

import bisect
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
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
#: two walls drawn with their layers are of one make-up when each layer and the gap agree this well (inches)
SAME_MAKE_IN = 0.3
#: A STAIR'S RAIL IS NOT A WALL (2026-12-23). A counted wall along a flight (lib.plan_stairs: its length runs the way the
#: stair climbs), starting and stopping with it within STAIR_END_TOL_IN, its band no farther than STAIR_RAIL_REACH_IN
#: beyond the flight's sides, is the flight's rail or open edge: listed "not counted, stair", in no figure. A wall tag on
#: it, or diagonal hatch between its lines (is_hatched), says it is a wall, and it stays one: the wall between two flights.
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


#: WHICH TWO FACES ARE A WALL (2026-12-24). Where three or more parallel lines stand within a wall's thickness of each
#: other the pairing is chosen over the whole stretch, never by the order they are read in: a pair scores for running on
#: together before and after (PAIR_RUNS, the most), for being as thick as a wall of the legend, for having the wall's
#: fill between, and for the lines it explains as its own layers. A second wall built against the first shares its face.
PAIR_RUNS, PAIR_FITS, PAIR_FILL, PAIR_LAYER = 3.0, 2.0, 1.0, 1.0
#: a box drawn against a wall (a line closed by a return at both ends) no longer than this many times its depth, with no
#: fill, no tag: a shelf, a ledge, a tub's end - named, never a wall
BOX_ASPECT = 8.0


#: A DASHED LINE on a wall layer (2026-12-24): at least DASH_ROW strokes of one line, each gap no longer than the strokes
#: beside it and under DASH_GAP_MAX_IN, all of one length and one gap (the first and last stroke may be cut). It is one
#: line. It is a wall's outermost layer where the wall with it is exactly as thick as a legend type; never a face of its
#: own (a rating line, an edge above), nor beside a pair that is a legend type without it. THE FACES OF EQUAL ROOMS ARE NO
#: DASHES (2026-12-25): a dash is no longer than DASH_STROKE_PT on paper, and where a line is drawn across both ends of most
#: of the gaps, walls stand in the gaps and the strokes are the faces between them.
DASH_ROW, DASH_GAP_MAX_IN, DASH_STROKE_PT = 4, 12.0, 36.0


def undash(lines: Dict[str, Sequence[Tuple[float, float, float]]], ppi: float
           ) -> Tuple[Dict[str, List[Tuple[float, float, float]]], Dict[str, set]]:
    """({axis: lines, every dashed row joined into one}, {axis: the joined rows})."""
    out: Dict[str, List[Tuple[float, float, float]]] = {}
    rows: Dict[str, set] = {"h": set(), "v": set()}
    for ax, ls in lines.items():
        by: Dict[float, List[Tuple[float, float, float]]] = defaultdict(list)
        for ln in ls:
            by[round(ln[0], 1)].append(ln)
        over = sorted(lines.get("v" if ax == "h" else "h") or ())

        def crossed(c, x, g) -> bool:
            """A line across this one stands at `x`, longer than the gap is wide, and reaches it."""
            return any(a - 1.0 <= c <= b + 1.0 and b - a > g for _z, a, b in
                       over[bisect.bisect_left(over, (x - 0.6,)):bisect.bisect_right(over, (x + 0.6, math.inf))])

        def faces(row) -> bool:
            """Walls stand in most of the gaps of this row of strokes."""
            gs = [(p[2], q[1]) for p, q in zip(row, row[1:])]
            return 2 * sum(crossed(row[0][0], g0, g1 - g0) and crossed(row[0][0], g1, g1 - g0) for g0, g1 in gs) > len(gs)
        keep: List[Tuple[float, float, float]] = []
        for c in sorted(by):
            row = sorted(set(by[c]), key=lambda ln: (ln[1], ln[2]))
            k = 0
            while k < len(row):
                z = k + 1
                while z < len(row):
                    g = row[z][1] - row[z - 1][2]
                    if not (0.2 * ppi < g < DASH_GAP_MAX_IN * ppi) or (z - 1 > k and abs(g - (row[z - 1][1] - row[z - 2][2])) > max(0.3, 0.1 * g)):
                        break
                    if z - 1 > k and (abs((row[z - 1][2] - row[z - 1][1]) - (row[k + 1][2] - row[k + 1][1])) > 0.3
                                      or g > row[z - 1][2] - row[z - 1][1] + 0.3):
                        break
                    z += 1
                if z - k >= DASH_ROW and max(q[2] - q[1] for q in row[k:z]) <= DASH_STROKE_PT and not faces(row[k:z]):
                    one = (row[k][0], row[k][1], row[z - 1][2])
                    keep.append(one)
                    rows[ax].add(one)
                    k = z
                else:
                    keep.append(row[k])
                    k += 1
        out[ax] = keep
    return out, rows


def _spans_by_coord(L: Sequence[Tuple[float, float, float]], join: float) -> Dict[float, List[List[float]]]:
    out: Dict[float, List[List[float]]] = defaultdict(list)
    for c, a, b in sorted((round(c, 2), a, b) for c, a, b in L):
        sp = out[c]
        if sp and a <= sp[-1][1] + join:
            sp[-1][1] = max(sp[-1][1], b)
        else:
            sp.append([a, b])
    return out


#: a strip in front of a wall is a space (furring, a chase) from this deep; a thinner one is the wall's own boards and channels
STRIP_IN = 3.0

ONE_WALL, TWO_WALLS = "one", "two"
#: two readings of one stretch: the outer face of the one runs on past the other's by at least this many inches
RUNS_PAST_IN = 2.0
#: two stretches of the same lines this near each other are parted by a wall that crosses them, not by an opening
JOINT_IN = 16.0
#: a wall goes on past a doorway up to this wide (a pair of doors in its frame): the same lines on the other side of it
PAST_DOOR_IN = 80.0


class OneOrTwo:
    """ONE WALL DRAWN WITH ITS LAYERS, OR TWO WALLS SIDE BY SIDE (2026-12-25). Two pairs of lines less than STRIP_IN apart that
    run together, the whole as thick as a wall of the legend, are either: brick, a cavity and the wall behind is drawn just as
    two walls against each other are. ONLY A TAG TELLS: one where a tag on it is of a type as thick as the whole, two where the
    legend's thickness of its type is nearer a part than the whole; a type the legend gives no thickness for says nothing. What a tag proves holds for the same four lines wherever they run on (past a door, a window) and
    for the wall that goes on from it round a corner, layer for layer; never for another wall that merely looks the same. Where
    nothing tells it is `unsure`: the caller holds its feet, with that reason.
    `tags`: {axis: [(along, across, inches | None)]}, where each tag's leader ends and how thick the legend makes its type;
    `thick`: {tag: that thickness}."""

    def __init__(self, tags: Dict[str, Sequence[Tuple[float, float, Optional[float]]]], ppi: float,
                 thick: Optional[Dict[str, Optional[float]]] = None):
        self.tags, self.ppi, self.thick = tags, ppi, dict(thick or {})
        self.seen: List[Dict[str, Any]] = []            # the stretches: {"axis", "f" (its four lines), "a", "b", "out", "one"}
        self.unsure: List[Tuple[str, Tuple[float, ...], float, float]] = []
        self.settled = False

    def says(self, f, th: Optional[float]) -> Optional[str]:
        """What a type `th` inches thick says of the four lines `f`: the walls side by side are one only where the type's own
        thickness fits the whole, and better than either wall by itself (2026-12-25)."""
        if th is None:
            return None
        whole, part = abs(f[3] - f[0] - th * self.ppi), min(abs(q - p - th * self.ppi) for p, q in (f[:2], f[2:]))
        return TWO_WALLS if part <= whole else ONE_WALL if whole <= LEGEND_FIT_IN * self.ppi else None

    def tagged(self, axis, f, a, b) -> List[Optional[str]]:
        """What the tags ending in the stretch say: [ONE_WALL | TWO_WALLS | None, a tag that does not tell]."""
        near = min(1.0, 0.4 * self.ppi)
        return [self.says(f, th) for x, y, th in self.tags.get(axis, ()) if a - 1.0 <= x <= b + 1.0 and f[0] - near <= y <= f[3] + near]

    @staticmethod
    def _same(f, g, tol: float = 0.3) -> bool:
        return all(abs(p - q) <= tol for p, q in zip(f, g))

    def see(self, axis, f, u, v, out, past=None) -> Optional[str]:
        """What the stretch u..v of the four lines `f` is; before settle() it is noted. `out`: how far each of them runs;
        `past`: how far with what goes on of it past a doorway."""
        if not self.settled:
            z = next((z for z in reversed(self.seen) if z["axis"] == axis and abs(z["b"] - u) <= 2 * EPS_PT and self._same(z["f"], f)), None)
            if z is None:
                self.seen.append({"axis": axis, "f": tuple(f), "a": u, "b": v, "out": out, "past": past or out, "one": None})
            else:
                z["b"] = v
                for k, new in (("out", out), ("past", past or out)):
                    z[k] = tuple((min(p[0], q[0]), max(p[1], q[1])) for p, q in zip(z[k], new))
            return TWO_WALLS                             # (nothing is joined before all is seen)
        return next((z["one"] for z in self.seen if z["axis"] == axis and z["a"] - 1.0 <= (u + v) / 2 <= z["b"] + 1.0 and self._same(z["f"], f)), None)

    def apart(self, axis, cs) -> set:
        """The neighbouring lines among `cs` that are the facing faces of two walls."""
        if not self.settled:
            return set()
        on = lambda c: next((z for z in cs if abs(z - c) <= 0.3), None)               # noqa: E731
        got = set()
        for z in self.seen:
            if z["axis"] == axis and z["one"] == TWO_WALLS:
                at = [on(c) for c in z["f"]]
                if None not in at:
                    got.add((at[1], at[2]))
        return got

    def two(self, axis, c0, mids, c3) -> bool:
        """The lines c0 and c3 are the outer faces of two walls side by side, never of one."""
        on = lambda c, zs: any(abs(z - c) <= 0.3 for z in zs)                         # noqa: E731
        return self.settled and any(z["axis"] == axis and z["one"] == TWO_WALLS and on(z["f"][0], (c0,)) and on(z["f"][3], (c3,))
                                    and on(z["f"][1], mids) and on(z["f"][2], mids) for z in self.seen)

    def _turns(self, p, q) -> bool:
        """The stretch `q` goes on from `p` round a corner, layer for layer."""
        if p["axis"] == q["axis"]:
            return False
        tol = SMALL_GAP_IN * self.ppi + 0.6
        # (each ends in the other: neither of its outer lines runs on past it, as at a T)
        ends = lambda z, o: any(o["f"][0] - tol <= e <= o["f"][3] + tol and all(
            r[k] >= o["f"][0] - tol if k == 0 else r[k] <= o["f"][3] + tol for r in (z["out"][0], z["out"][3]))
            for k, e in ((0, z["a"]), (1, z["b"])))                                                          # noqa: E731
        if not (ends(p, q) and ends(q, p)):
            return False

        def layers(z, o):                                # from the side away from the other leg
            m = (z["f"][1] - z["f"][0], z["f"][2] - z["f"][1], z["f"][3] - z["f"][2])
            return m if (o["a"] + o["b"]) > (z["f"][0] + z["f"][3]) else m[::-1]
        return all(abs(x - y) <= SAME_MAKE_IN * self.ppi for x, y in zip(layers(p, q), layers(q, p)))

    def settle(self) -> None:
        """Every stretch seen, settled as far as the tags tell."""
        near = JOINT_IN * self.ppi
        for z in self.seen:
            # (a leader that ends where another wall crosses ends between two stretches of these lines)
            line = [o for o in self.seen if o is not z and o["axis"] == z["axis"] and self._same(o["f"], z["f"])]
            a = min([z["a"]] + [o["b"] for o in line if 0 < z["a"] - o["b"] <= near])
            b = max([z["b"]] + [o["a"] for o in line if 0 < o["a"] - z["b"] <= near])
            got = self.tagged(z["axis"], z["f"], a, b)
            z["one"] = TWO_WALLS if TWO_WALLS in got else ONE_WALL if ONE_WALL in got else None
        # two readings share a pair and one tag ends in it (a lining stands inside a layered shell): the wall is the one whose
        # own outer face runs on past the other's
        for p in self.seen:
            for q in self.seen:
                if p["one"] == q["one"] == ONE_WALL and p["axis"] == q["axis"] and self._same(p["f"][2:], q["f"][:2]) \
                        and min(p["b"], q["b"]) > max(p["a"], q["a"]):
                    d = (p["out"][0][1] - p["out"][0][0]) - (q["out"][3][1] - q["out"][3][0])
                    if abs(d) > RUNS_PAST_IN * self.ppi:
                        (q if d > 0 else p)["one"] = TWO_WALLS
        while True:
            new = []
            for z in self.seen:
                if z["one"] is None:
                    line = {o["one"] for o in self.seen if o["axis"] == z["axis"] and o["one"] and self._same(o["f"], z["f"])}
                    got = line or {o["one"] for o in self.seen if o["one"] and self._turns(o, z)}
                    if len(got) == 1:
                        new.append((z, got.pop()))
            if not new:
                break
            for z, one in new:
                z["one"] = one
        for z in self.seen:
            if z["one"] is None and self._runs_alone(z):
                z["one"] = TWO_WALLS
        self.settled, self.unsure = True, []

    @staticmethod
    def _runs_alone(z) -> bool:
        """One of the two pairs stops and the other, both its lines, runs on by more than the whole is thick, past a doorway in
        it too: it is a wall by itself."""
        t = z["f"][3] - z["f"][0]
        return any(min(c[1], d[1]) - max(a[1], b[1]) > t or min(a[0], b[0]) - max(c[0], d[0]) > t
                   for p, q, r, s in (z["out"], z["past"]) for a, b, c, d in ((p, q, r, s), (r, s, p, q)))

    def doubted(self, w: Dict[str, Any]) -> Optional[str]:
        """Why the wall `w` is in no figure: most of it is a stretch nothing settles; None when it is settled."""
        if not w.get("_spans"):
            return None
        s, e = w["_band"]
        on = [(f, u, v) for ax, f, u, v in self.unsure if ax == w["axis"] and abs(f[0] - s) <= 0.6 and abs(f[3] - e) <= 0.6]
        if not on or _common(w["_spans"], _union((u, v) for _f, u, v in on)) <= 0.5 * _span_len(w["_spans"]):
            return None
        # (a tag on it, where its type's own thickness tells, has told: one wall)
        tags = sorted(set(w.get("tags") or ()) | set(w.get("unknown_tags") or ()))
        f = on[0][0]
        if any(self.says(f, self.thick.get(x)) == ONE_WALL for x in tags):
            return None

        def nearer(x) -> bool:
            """The type's own thickness is nearer the two together than either by itself."""
            return bool(self.thick.get(x)) and self.says(f, self.thick[x]) != TWO_WALLS

        def as_thick(x) -> str:
            if nearer(x):
                return "nearer both together than one of them"
            return "as thick as one of them by itself" if any(abs(q - p - self.thick[x] * self.ppi) <= LEGEND_FIT_IN * self.ppi
                                                              for p, q in (f[:2], f[2:])) else "not as thick as both together"
        # (a type nearer the whole, yet not as thick: one wall drawn off its legend, asked and held as such - legend_mismatch)
        if tags and all(nearer(x) for x in tags):
            return None
        mute = "No wall-type tag on it says which" if not tags else "Tagged " + ", ".join(
            x + (f", which the legend gives as {feet_inches(float(self.thick[x]))}: {as_thick(x)}" if self.thick.get(x) else
                 ", and the legend gives no thickness of that type to say which") for x in tags)
        a, g, b, t = (feet_inches(z / self.ppi) for z in (f[1] - f[0], f[2] - f[1], f[3] - f[2], f[3] - f[0]))
        return (f"two pairs of lines side by side, {a} and {b} thick with {g} between them: one wall {t} thick drawn with its "
                f"layers, or two walls against each other. {mute}, so its feet are in no figure")


def bands(lines: Sequence[Tuple[float, float, float]], ppi: float,
          max_t_in: float, keep: Sequence[Tuple[float, float, float]] = (), fits: Sequence[float] = (),
          cross: Sequence[Tuple[float, float, float]] = (), fill: Sequence[Tuple[float, float]] = (),
          soft: Iterable[float] = (), aside: Optional[List[Dict[str, Any]]] = None,
          ends_in: Sequence[Tuple[float, float]] = (), dashed: Iterable[Tuple[float, float, float]] = (),
          columns: Sequence[Tuple[float, float, float, float]] = (), side: Optional["OneOrTwo"] = None, axis: str = "h"
          ) -> List[Tuple[float, float, float, float]]:
    """[(s, e, a, b)] wall pieces along one axis (see the module note and PAIR_RUNS).
    `keep`: face stubs shorter than MIN_FACE_IN that are nevertheless faces
    (jamb_stubs). `fits`: the legend's wall thicknesses (inches). `cross`: the lines across this axis (a box's returns).
    `fill`: (along, across) of the hatch strokes. `soft`: the coordinates of a structural outline's lines, never the
    outer face where a wall line lies beyond. `ends_in`: (along, across) where wall-type tags' leaders end. `side`: which
    pairs side by side are one wall drawn with its layers and which are two (OneOrTwo; filled, then read), on this `axis`.
    `aside` (a list, filled): what is drawn against a wall and is not read as one: {"s", "e", "a", "b", "kind"} with kind
    "box" (closed by a return at both ends), "line" (a line beside it at no wall's thickness), "furring" (IN FRONT OF A
    WALL, 2026-12-24: the wall's own face runs on past the strip, where the line before it stops, so the wall is as thick
    there as it is past it, whatever wall type the two together are as thick as) or "wrap" (a column's: see `columns`).
    `columns`: (along from, across from, along to, across to) of the drawn columns. A strip in front of a wall that one column
    fills together with that wall is the wrap of that column: one wall of the full depth when a legend's wall is that thick,
    else named; never a second wall.
    THE OUTERMOST FACE: lines between a wall's two faces are its layers (layered set B draws a 10" exterior wall as 2"
    of skins, a stud line and the inner face). A WALL BUILT AGAINST ANOTHER: the line beyond a pair, a wall's thickness
    off, is a second wall's far face when it carries its own fill, or a tag's leader ends in it, or both are as thick as
    a wall of the legend - unless the two together are one wall of the legend too (then the line between is its layer);
    the gap between the two is in neither's thickness."""
    L = [(c, a, b) for c, a, b in lines if b - a >= MIN_FACE_IN * ppi - EPS_PT or (c, a, b) in keep]
    if not L:
        return []
    arr = np.array(L, dtype=float)
    bps = np.unique(np.round(np.concatenate([arr[:, 1], arr[:, 2]]), 3))
    gap, lo_t, hi_t = LAYER_GAP_IN * ppi, MIN_T_IN * ppi, max_t_in * ppi
    spans = _spans_by_coord(L, hi_t)
    softs = {round(c, 2) for c in soft}
    dash: Dict[float, List[Tuple[float, float]]] = defaultdict(list)
    drows = set(dashed)
    for c, a, b in drows:                              # ... where no solid line is drawn over it
        dash[round(c, 2)] += _minus([(a, b)], _union((x0, x1) for y, x0, x1 in lines
                                                     if (y, x0, x1) not in drows and abs(y - c) <= 0.1))
    is_dash = lambda cs, m: bool(dash) and all(any(a <= m <= b for a, b in dash.get(c, ())) for c in cs)   # noqa: E731
    pts = np.array(sorted(fill), dtype=float) if len(fill) else None
    fit = lambda t: any(abs(t / ppi - f) <= LEGEND_FIT_IN for f in fits)         # noqa: E731
    _filled: Dict[tuple, bool] = {}

    def filled(s, e, u, v) -> bool:
        if pts is None:
            return False
        key = (round(s, 1), round(e, 1), round(u, 1), round(v, 1))
        if key not in _filled:
            i, j = np.searchsorted(pts[:, 0], [u, v])
            c = pts[i:j, 1]
            _filled[key] = bool(((c > s + 0.5) & (c < e - 0.5)).any())
        return _filled[key]

    def span(c, m):
        for a, b in spans.get(c, ()):
            if a - EPS_PT <= m <= b + EPS_PT:
                return a, b
        return m, m

    def past(c, m):
        """... and with what goes on of the line past a doorway."""
        a, b = span(c, m)
        for x, y in spans.get(c, ()):
            b = y if 0 < x - b <= PAST_DOOR_IN * ppi else b
        for x, y in reversed(spans.get(c, ())):
            a = x if 0 < a - y <= PAST_DOOR_IN * ppi else a
        return a, b

    def together(ci, cj, m) -> Tuple[float, float]:
        """The longest stretch round `m` over which a line of each cluster runs."""
        best = (m, m)
        for x in ci:
            a0, b0 = span(x, m)
            for y in cj:
                a1, b1 = span(y, m)
                got = (max(a0, a1), min(b0, b1))
                if got[1] - got[0] > best[1] - best[0]:
                    best = got
        return best

    def boxed(s, e, a, b) -> bool:
        """Closed at both ends, at one of them by a return that stops at its two faces, and short for its depth."""
        sk = 2.0 * ppi                                                            # the skin of the wall it stands on
        ends = [[(lo, hi) for c, lo, hi in cross if abs(c - x) <= 1.0 and lo <= s + sk and hi >= e - sk] for x in (a, b)]
        return bool(ends[0] and ends[1]) and b - a <= BOX_ASPECT * (e - s) and any(
            lo >= s - 1.0 and hi <= e + 1.0 for es in ends for lo, hi in es)

    def runs_on(c, m, a, b, t) -> bool:
        """The line at `c` runs on past the stretch a..b, at one end, by more than `t`."""
        x, y = span(c, m)
        return max(a - x, y - b) > t

    def in_front(cl, i, k, j, a, b, m) -> bool:
        """The line k between i and j is the face of a wall as thick as one of the legend, with an empty strip on its other
        side: it runs on past the stretch of the pair by more than the pair is thick. Never where a tag's leader ends in the
        pair, over the length the line k runs in it: the tag says what stands there."""
        t = cl[j][-1] - cl[i][0]
        x, y = span(cl[k][0], m)
        if any(max(a, x) <= p <= min(b, y) and cl[i][0] < q < cl[j][-1] for p, q in ends_in):
            return False
        for z, strip in (((cl[k][0], cl[j][-1]), (cl[i][-1], cl[k][0])), ((cl[i][0], cl[k][-1]), (cl[k][-1], cl[j][0]))):
            if min(b, y) - max(a, x) >= strip[1] - strip[0] >= STRIP_IN * ppi and fit(z[1] - z[0]) and not filled(strip[0], strip[1], a, b) and any(runs_on(c, m, a, b, t) for c in cl[k]):
                return True
        return False

    def choose(cl, u, v) -> Tuple[List[Tuple[int, int]], List[Tuple[int, int, int]]]:
        """(the walls, the second walls or lines drawn against one of them: (from, to, the shared cluster))"""
        n, m = len(cl), (u + v) / 2
        ok = {}
        dsh = [is_dash(c, m) for c in cl]

        def whole(i, j) -> bool:
            """Without its dashed line the pair is as thick as a wall of the legend: the dashes are drawn beside that wall (a
            finish, an edge above), however thick the two together are (2026-12-24: a 10" wall with a line 4" off read 14")."""
            k = [z for z in range(i, j + 1) if not dsh[z]]
            return len(k) >= 2 and fit(cl[k[-1]][-1] - cl[k[0]][0])
        for i in range(n):
            for j in range(i + 1, n):
                if side is not None and j > i + 1 and side.two(axis, cl[i][0], [c for z in range(i + 1, j) for c in cl[z]], cl[j][-1]):
                    continue
                if (dsh[i] or dsh[j]) and (dsh[i] and dsh[j] or all(dsh[i + 1:j]) or not fit(cl[j][-1] - cl[i][0]) or whole(i, j)):
                    continue
                if lo_t <= cl[j][0] - cl[i][0] and cl[j][0] - cl[i][0] <= hi_t:
                    ok[(i, j)] = together(cl[i], cl[j], m)
        if not ok:
            return [], []
        top = max(b - a for a, b in ok.values()) or 1.0
        val = {}
        for (i, j), (a, b) in ok.items():
            t = cl[j][-1] - cl[i][0]
            f = fit(t) if fits else None
            # a box drawn against a wall (a tub's end) is as thick as some wall type by chance: no credit for it where a
            # pair on one of its own lines runs on past it (2026-12-24: two boxes ate the wall between them)
            if f and n > 2 and not filled(cl[i][0], cl[j][-1], a, b) and boxed(cl[i][0], cl[j][-1], a, b) and any(
                    y - x >= 1.5 * (b - a) for k, (x, y) in ok.items() if k != (i, j) and set(k) & {i, j}):
                f = False
            # a line between the two that runs on well past them is a wall's own face, not a layer of this pair: what
            # stands beyond it is added to that wall (a jamb, a box), and the thickness of both is no wall type's
            on = [k for k in range(i + 1, j) if max((y - x_ for z in ((i, k), (k, j)) if z in ok for x_, y in (ok[z],)),
                                                    default=0.0) >= 2.0 * (b - a) or in_front(cl, i, k, j, a, b, m)]
            if on and f:
                f = None
            x = (0.5 if f is False else 1.0) + (PAIR_FITS if f else 0.0) + PAIR_RUNS * (b - a) / top \
                + PAIR_LAYER * (j - i - 1 - len(on))
            if n > 2 and filled(cl[i][0], cl[j][-1], a, b):
                x += PAIR_FILL
            for k, beyond in ((i, range(i)), (j, range(j + 1, n))) if softs else ():
                if all(c in softs for c in cl[k]) and any(
                        c not in softs for z in beyond if abs(cl[z][0] - cl[j if k == i else i][0]) <= hi_t for c in cl[z]):
                    x -= PAIR_RUNS
            val[(i, j)] = x
        best: List[Tuple[float, float, Tuple[Tuple[int, int], ...]]] = [(0.0, 0.0, ())]
        for j in range(n):
            pick = best[j]
            for i in range(j):
                if (i, j) in val:
                    w = best[i]
                    got = (w[0] + val[(i, j)], w[1] - (cl[j][-1] - cl[i][0]), w[2] + ((i, j),))
                    if got[0] > pick[0] + 1e-6 or (abs(got[0] - pick[0]) <= 1e-6 and got[1] > pick[1] + 1e-6):
                        pick = got
            best.append(pick)
        prim = list(best[n][2])
        # ONE WALL DRAWN WITH ITS LAYERS, OR TWO WALLS SIDE BY SIDE: OneOrTwo settles it over the whole plan
        if side is not None and fits:
            both = []
            for (i, j), (p, q) in zip(prim, prim[1:]):
                (a0, b0), (a1, b1) = ok[(i, j)], ok[(p, q)]
                if (i, q) in ok and p > j and cl[p][0] - cl[j][-1] < STRIP_IN * ppi and fit(cl[q][-1] - cl[i][0]) \
                        and abs(a0 - a1) <= hi_t and abs(b0 - b1) <= hi_t:
                    f4 = (cl[i][0], cl[j][-1], cl[p][0], cl[q][-1])
                    both.append((side.see(axis, f4, u, v, [span(c, m) for c in f4], [past(c, m) for c in f4]), (i, j), (p, q), f4))
            far = lambda f4: max(b - a for a, b in (span(f4[0], m), span(f4[3], m)))                    # noqa: E731
            for one, ij, pq, f4 in sorted((z for z in both if z[0] != TWO_WALLS), key=lambda z: (z[0] != ONE_WALL, -far(z[3]))):
                if ij in prim and pq in prim:
                    prim[prim.index(ij):prim.index(ij) + 2] = [(ij[0], pq[1])]
                    skins.append((u, v, f4[0], f4[3], {c for z in range(ij[0], pq[1] + 1) for c in cl[z]}))
                    if one is None:
                        side.unsure.append((axis, f4, u, v))
            # ... and two whose lines were taken for layers between the faces of one (their gap is so small)
            for i, j in prim:
                if not any(s_[2] == cl[i][0] and s_[3] == cl[j][-1] and s_[0] == u for s_ in skins):
                    mids = [c for z in range(i + 1, j) for c in cl[z]]
                    for c1, c2 in zip(mids, mids[1:]):
                        f4 = (cl[i][0], c1, c2, cl[j][-1])
                        if c2 - c1 < STRIP_IN * ppi and min(f4[1] - f4[0], f4[3] - f4[2]) >= lo_t and fit(f4[3] - f4[0]) and (
                                fit(f4[1] - f4[0]) and fit(f4[3] - f4[2]) or side.tagged(axis, f4, *ok[(i, j)])) \
                                and side.see(axis, f4, u, v, [span(c, m) for c in f4], [past(c, m) for c in f4]) is None:
                            side.unsure.append((axis, f4, u, v))
        used = {k for i, j in prim for k in (i, j)}
        inner = {k for i, j in prim for k in range(i + 1, j)}
        second = []
        for i, j in prim:
            for a, b, sh in ((i - 1, i, i), (j, j + 1, j)):
                o = a if sh == b else b
                if 0 <= o < n and o not in used and o not in inner and (a, b) in ok:
                    second.append((a, b, sh))
        return prim, second

    skins: List[Tuple[float, float, float, float, set]] = []      # (from, to, face, face, its lines) of the walls drawn with their layers
    cells = []                                         # (u, v, clusters, walls, second)
    for u, v in zip(bps[:-1], bps[1:]):
        if v - u < EPS_PT:
            continue
        m = (arr[:, 1] <= u + EPS_PT) & (arr[:, 2] >= v - EPS_PT)
        cs = np.unique(np.round(arr[m, 0], 2)).tolist()
        cl: List[List[float]] = []
        apart = side.apart(axis, cs) if side is not None else ()
        for c in cs:
            if cl and c - cl[-1][-1] < gap and (cl[-1][-1], c) not in apart:
                cl[-1].append(c)
            else:
                cl.append([c])
        k = 0
        while k < len(cl):                             # lines farther apart than a wall never pair: chain by chain
            z = k + 1
            while z < len(cl) and cl[z][0] - cl[z - 1][0] <= hi_t:
                z += 1
            if z - k > 1:
                chain = cl[k:z]
                prim, second = choose(chain, u, v)
                if prim:
                    cells.append((float(u), float(v), chain, prim, second))
            k = z

    def layers_only(u, v, ci, cj) -> bool:
        """The layers of a wall drawn with them, running on where another wall meets it: the face on that side is broken there."""
        for a, b, s, e, cs in skins:
            if not (set(ci) | set(cj)) <= cs or v - u > hi_t + EPS_PT or not (abs(b - u) <= 2 * EPS_PT or abs(a - v) <= 2 * EPS_PT):
                continue
            at = u if abs(b - u) <= 2 * EPS_PT else v
            far = e if abs(ci[0] - s) <= EPS_PT else s if abs(cj[-1] - e) <= EPS_PT else None
            if far is not None and any(abs(c - at) <= 1.0 and (lo if far == e else hi) >= far - 1.5 and abs((lo if far == e else hi) - far) <= 1.5
                                       for c, lo, hi in cross):
                return True
        return False
    if skins:
        cut = []
        for u, v, cl, prim, second in cells:
            on = [(i, j) for i, j in prim if not layers_only(u, v, cl[i], cl[j])]
            cut.append((u, v, cl, on, [z for z in second if len(on) == len(prim) or any(z[2] in ij for ij in on)]))
        cells = cut

    def merge(raw):
        raw.sort(key=lambda r: (round(r[0], 1), round(r[1], 1), r[2]))
        out: List[List[float]] = []
        for s, e, u, v in raw:
            if out and abs(out[-1][0] - s) < 0.1 and abs(out[-1][1] - e) < 0.1 and u - out[-1][3] <= 2 * EPS_PT:
                out[-1][3] = v
            else:
                out.append([s, e, u, v])
        return [tuple(x) for x in out]
    # the second walls: judged on their whole stretch
    raw2 = []
    for u, v, cl, _prim, second in cells:
        for i, j, sh in second:
            raw2.append((cl[i][-1] if sh == i else cl[i][0], cl[j][0] if sh == j else cl[j][-1], u, v))
    walls2, layer2 = [], []
    for s, e, a, b in merge(raw2):
        t = e - s
        closed = all(any(abs(c - x) <= 1.0 and lo <= s + 1.0 and hi >= e - 1.0 for c, lo, hi in cross) for x in (a, b))
        box = closed and b - a <= BOX_ASPECT * t
        tagged = any(a <= x <= b and s + 0.5 < y < e - 0.5 for x, y in ends_in)
        # the face the strip shares with its wall, and whether that wall runs on where the strip stops
        own = [c for u, v, cl, prim, _sec in cells if u >= a - EPS_PT and v <= b + EPS_PT for pi, pj in prim
               for k_, x in ((pi, e), (pj, s)) if abs(cl[k_][0] - x) <= gap or abs(cl[k_][-1] - x) <= gap for c in cl[k_]]
        mid = (a + b) / 2
        out_ = [span(z, mid) for z in (s, e) if z not in own]
        far = [z for u, v, cl, prim, _sec in cells if u >= a - EPS_PT and v <= b + EPS_PT for pi, pj in prim
               if set(cl[pi] + cl[pj]) & set(own) for z in (cl[pi][0], cl[pj][-1])] + [s, e]
        said = any(a <= x <= b and min(far) < y < max(far) for x, y in ends_in)
        ahead = not said and b - a >= t >= STRIP_IN * ppi and not filled(s, e, a, b) and len(out_) == 1 and any(
            x < a - t and out_[0][0] >= a - 1.0 or y > b + t and out_[0][1] <= b + 1.0 for x, y in (span(c, mid) for c in set(own)))
        beside = [cl[pj][0] - cl[pi][0] for u, v, cl, prim, _sec in cells if u >= a - EPS_PT and v <= b + EPS_PT
                  for pi, pj in prim if abs(cl[pj][0] - s) <= gap or abs(cl[pi][-1] - e) <= gap]
        # (a wall of its own with a face of its own beside the other's: one wall or two, OneOrTwo)
        f4s = [f4 for u, v, cl, prim, _sec in cells if u >= a - EPS_PT and v <= b + EPS_PT for pi, pj in prim
               for f4 in ((cl[pi][0], cl[pj][0], s, e) if abs(cl[pj][-1] - s) <= EPS_PT else (s, e, cl[pi][-1], cl[pj][-1])
                          if abs(cl[pi][0] - e) <= EPS_PT else None,) if f4 and f4[2] - f4[1] > EPS_PT] if side is not None and fit(t) else []
        says = {side.see(axis, f4, a, b, [span(c, mid) for c in f4], [past(c, mid) for c in f4]) for f4 in f4s
                if fit(f4[1] - f4[0]) and fit(f4[3] - f4[2]) and fit(f4[3] - f4[0])}
        both = [max(cl[pj][-1], e) - min(cl[pi][0], s) for u, v, cl, prim, _sec in cells if u >= a - EPS_PT and v <= b + EPS_PT
                for pi, pj in prim if abs(cl[pj][0] - s) <= gap or abs(cl[pi][-1] - e) <= gap]
        wrap = any(min(z[2], b) - max(z[0], a) > 0.5 * min(b - a, z[2] - z[0]) and min(z[3], e) - max(z[1], s) > 0.5 * t
                   and (z[3] > e + 2.0 or z[1] < s - 2.0) for z in columns)
        if wrap and both:
            if all(fit(z) for z in both):
                layer2.append((s, e, a, b))
            elif aside is not None:
                aside.append({"s": s, "e": e, "a": a, "b": b, "kind": "wrap"})
        elif says and says <= {None, ONE_WALL}:
            layer2.append((s, e, a, b))
            if None in says:
                side.unsure += [(axis, f4, a, b) for f4 in f4s]
        elif filled(s, e, a, b) or (fit(t) and tagged) or says == {TWO_WALLS}:
            walls2.append((s, e, a, b))
        elif ahead and both and all(fit(z) for z in both) and beside and all(fit(z) for z in beside):
            if aside is not None:
                aside.append({"s": s, "e": e, "a": a, "b": b, "kind": "furring"})
        elif not box and both and all(fit(z) for z in both):
            layer2.append((s, e, a, b))                # the two together are ONE wall of the legend, a layer line in it
        elif fit(t) and not box and beside and all(fit(z) for z in beside):
            walls2.append((s, e, a, b))
        elif aside is not None:
            aside.append({"s": s, "e": e, "a": a, "b": b, "kind": "box" if closed else "line"})
    raw = list(walls2)
    for u, v, cl, prim, _second in cells:
        on = [(s, e) for s, e, a, b in walls2 if a - EPS_PT <= u and v <= b + EPS_PT]
        for i, j in prim:
            s, e = cl[i][0], cl[j][-1]
            if len(cl[i]) > 1 and any(abs(e2 - cl[i][0]) <= EPS_PT for _s2, e2 in on):
                s = cl[i][-1]
            if len(cl[j]) > 1 and any(abs(s2 - cl[j][-1]) <= EPS_PT for s2, _e2 in on):
                e = cl[j][0]
            for s2, e2, a, b in layer2:
                if a - EPS_PT <= u and v <= b + EPS_PT:
                    if any(abs(e2 - c) <= EPS_PT for c in cl[i]):
                        s = min(s, s2)
                    if any(abs(s2 - c) <= EPS_PT for c in cl[j]):
                        e = max(e, e2)
            raw.append((s, e, u, v))
    return merge(raw)


def one_or_two(doubt: Sequence[Tuple[Dict[str, Any], str]], title: Optional[str]) -> List[Dict[str, Any]]:
    """The rows of the walls OneOrTwo could not settle: named with their feet, one row for each make-up."""
    out = []
    for why in sorted({y for _w, y in doubt}):
        mine = [w for w, y in doubt if y == why]
        lf, tags = round(sum(w["lf"] for w in mine), 2), sorted({t for w in mine for t in list(w.get("tags") or ()) + list(w.get("unknown_tags") or ())})
        out.append({"what": "one wall or two", "lf": lf, "n": len(mine), "viewport": title, **({"tags": tags} if tags else {}),
                    "why": f"{why}: {lf:,.1f} ft as one wall, {2 * lf:,.1f} ft as two",
                    # (its joints with the walls that meet it are in its feet: they are in its places too; a wall drawn at an angle
                    # is where its pieces are on the sheet, never where its own turned lines would put it)
                    "places": [[round(z, 1) for z in q] for w in mine for q in (
                        _wall_boxes(dict(w, _open=())) if w.get("_spans") and w.get("axis") in ("h", "v") and not w.get("quads") else w["pieces"])]})
    return out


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


#: the wall tags of one plan are drawn in diamonds of one size, to this share of it
TAG_SIZE_SHARE = 0.15


def _is_symbol_layer(layer) -> bool:
    from lib.plan_space_layers import _WORDS
    return any(w.upper() in SYMBOL_LAYER_WORDS for w in _WORDS.findall(own_layer_name(layer)))


def read_tags(page, legend_tags: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """read_tags_on(page) for the WALL TAGS layers; on a plan where they draw no diamond, and when `legend_tags` (the
    tags the set's legend defines) is given, the diamonds of its SYMBOL layers whose text is one of them."""
    # A WALL TAG IS KNOWN BY ITS LAYER AND ITS NAME, NOT BY ITS SHAPE (2026-12-24): a word in another closed shape on that
    # layer is one where the legend defines it (with no legend read, where it is short)
    want = {str(t).upper() for t in legend_tags or ()}
    tags = [t for t in read_tags_on(page, lambda layer: bool(WALL_TAG_LAYER.search(layer or "")), True, want)
            if not t.get("shape") or (t["text"] in want or not_in_legend(t["text"], want) or t["text"].endswith(NOT_SURE_TAG) if want
                                      else 0 < len(t["text"]) <= 5 and t["shape"] != "long")]
    for t in tags:
        if t.pop("shape", None) and want and t["text"] not in want and not t["text"].endswith(NOT_SURE_TAG):
            t["not_in_legend"] = t["text"][:-1]
    if tags or not legend_tags:
        return tags
    known = {str(t).upper() for t in legend_tags}
    got, read = [], read_tags_on(page, _is_symbol_layer, known=known)
    size = [(t["box"][2] - t["box"][0]) / 2 for t in read if t["text"] in known]
    for t in read:
        one = [w for w in t.get("words") or () if w in known]
        if t["text"] in known:
            got.append(t)
        elif not_in_legend(t["text"], known):
            # A TAG THE LEGEND DOES NOT DEFINE (14A where the legend has 14): read to be named, never typed
            t["not_in_legend"] = t["text"][:-1]
            got.append(t)
        elif len(one) == 1 and any(abs((t["box"][2] - t["box"][0]) / 2 - h) <= TAG_SIZE_SHARE * h for h in size):
            # ... and a type of the legend with a word that is not understood, in a diamond as large as the plan's tags
            t["not_in_legend"] = one[0]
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


def _symbols(diag: Sequence[Tuple[float, float, float, float]]) -> Tuple[List[Tuple[float, float, float]], set]:
    """(the diamonds [(centre x, centre y, half its width)], the strokes that are their sides). A DIAMOND IS ITS OWN CLOSED
    SHAPE (2026-12-24): four equal sides, each ending where the next begins. A stroke that leaves it is never a side, even
    one running on in a side's own direction. A diamond whose sides are drawn in several strokes is the one its joined
    strokes all lie on."""
    ends: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for i, (x1, y1, x2, y2) in enumerate(diag):
        for p in ((x1, y1), (x2, y2)):
            ends[(round(p[0]), round(p[1]))].append(i)

    def at(p):
        kx, ky = round(p[0]), round(p[1])
        return {j for ddx in (-1, 0, 1) for ddy in (-1, 0, 1) for j in ends.get((kx + ddx, ky + ddy), ())}

    def far(i, p):
        x1, y1, x2, y2 = diag[i]
        return (x2, y2) if math.dist(p, (x1, y1)) <= math.dist(p, (x2, y2)) else (x1, y1)
    ln = [math.dist(s[:2], s[2:]) for s in diag]
    got: List[Tuple[float, float, float]] = []
    sides: set = set()
    for i, s in enumerate(diag):
        p0, p1 = s[:2], s[2:]
        for j in at(p1):
            if j == i or abs(ln[j] - ln[i]) > 0.1 * ln[i] or math.dist(far(j, p1), p0) < 0.5 * ln[i]:
                continue
            p2 = far(j, p1)
            p3 = (p0[0] + p2[0] - p1[0], p0[1] + p2[1] - p1[1])
            if abs(math.dist(p0, p2) - ln[i] * math.sqrt(2)) > 0.12 * ln[i]:
                continue                                   # (not square: two strokes in one line, a chevron)
            k = [z for z in at(p2) if z not in (i, j) and math.dist(far(z, p2), p3) <= 1.5]
            m = [z for z in at(p0) if z not in (i, j) and math.dist(far(z, p0), p3) <= 1.5]
            if k and m:
                cx, cy = (p0[0] + p2[0]) / 2, (p0[1] + p2[1]) / 2
                half = max(abs(p0[0] - p2[0]), abs(p0[1] - p2[1])) / 2
                sides |= {i, j} | set(k) | set(m)
                if half >= 4:
                    got.append((cx, cy, half))
    # (an outline drawn twice, a hair apart, is one diamond: its outermost)
    one: List[Tuple[float, float, float]] = []
    for g in sorted(got, key=lambda g: (-round(g[2], 1), g)):
        if not any(abs(g[0] - o[0]) + abs(g[1] - o[1]) <= o[2] / 2 for o in one):
            one.append(g)
    got = one
    # ... the sides drawn in several strokes: joined strokes that all lie on one diamond's outline
    parent = list(range(len(diag)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, s in enumerate(diag):
        for p in (s[:2], s[2:]):
            for j in at(p):
                parent[find(j)] = find(i)
    groups = defaultdict(list)
    for i in range(len(diag)):
        groups[find(i)].append(i)
    for g in groups.values():
        if len(g) < 4 or any(i in sides for i in g):
            continue
        xs = [v for i in g for v in (diag[i][0], diag[i][2])]
        ys = [v for i in g for v in (diag[i][1], diag[i][3])]
        cx, cy, half = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (max(xs) - min(xs)) / 2
        if half >= 4 and all(abs(abs(x - cx) + abs(y - cy) - half) <= 1.5 for i in g
                             for x, y in (diag[i][:2], diag[i][2:])):
            got.append((cx, cy, half))
            sides |= set(g)
    return got, sides


#: a tag's outline that is no diamond (a hexagon, a circle) is at most this wide (points) and as wide as it is high, to this ratio
#: (OUTLINE_LONG where the legend defines its word: a pill, a long lozenge)
OUTLINE_MAX_PT, OUTLINE_ASPECT, OUTLINE_LONG = 48.0, 1.8, 5.0


def outlines(strokes: Sequence[Tuple[float, float, float, float]], words: Sequence[tuple]) -> Tuple[List[Dict[str, Any]], set]:
    """([{"at": (centre x, centre y, half its width), "ring": its corners, "text"}], the strokes that are their sides). A WALL TAG
    IS DRAWN IN ANY CLOSED SHAPE (2026-12-24): round a word, strokes that go once round it, each starting where the last
    ended, always turning the same way. Read only on a wall-tag layer; a stroke that leaves the shape is never a side."""
    ends: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for i, s in enumerate(strokes):
        for p in {(round(s[0]), round(s[1])), (round(s[2]), round(s[3]))}:
            ends[p].append(i)
    out, sides = [], set()
    for w in words:
        cx, cy = float(w[1]), float(w[2])
        if any(abs(cx - o["at"][0]) + abs(cy - o["at"][1]) < o["at"][2] / 2 for o in out):
            continue
        near = sorted({i for dx in range(-int(OUTLINE_MAX_PT / 2), int(OUTLINE_MAX_PT / 2) + 1)
                       for dy in range(-int(OUTLINE_MAX_PT / 2), int(OUTLINE_MAX_PT / 2) + 1)
                       for i in ends.get((round(cx) + dx, round(cy) + dy), ())})
        step: Dict[int, Tuple[Tuple[float, float], Tuple[float, float], float]] = {}
        for i in near:                                       # each stroke turned the same way round the word
            p, q = strokes[i][:2], strokes[i][2:]
            t = math.atan2((p[0] - cx) * (q[1] - cy) - (p[1] - cy) * (q[0] - cx), (p[0] - cx) * (q[0] - cx) + (p[1] - cy) * (q[1] - cy))
            if abs(t) > 1e-3 and max(math.dist(p, (cx, cy)), math.dist(q, (cx, cy))) <= OUTLINE_MAX_PT / 2 * math.sqrt(2):
                step[i] = (p, q, t) if t > 0 else (q, p, -t)
        for i in sorted(step, key=lambda k: (math.dist(step[k][0], (cx, cy)), k)):
            path, turned = [i], step[i][2]
            while turned < 2 * math.pi - 0.02 and len(path) <= 64:
                a, b, _t = step[path[-1]]
                on = [k for k, (c, d, _u) in step.items() if k not in path and math.dist(b, c) <= LEADER_JOIN_PT and (
                    b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0]) >= -1e-6 * math.dist(a, b)]
                if not on:
                    break
                k = min(on, key=lambda z: (math.dist(step[z][1], (cx, cy)), z))
                path.append(k)
                turned += step[k][2]
            if abs(turned - 2 * math.pi) > 0.02 or math.dist(step[path[-1]][1], step[path[0]][0]) > LEADER_JOIN_PT or len(path) < 4:
                continue
            ring = [step[k][0] for k in path]
            xs, ys = [p[0] for p in ring], [p[1] for p in ring]
            wd, ht = max(xs) - min(xs), max(ys) - min(ys)
            if min(wd, ht) < 8 or max(wd, ht) > OUTLINE_MAX_PT or max(wd, ht) > OUTLINE_LONG * min(wd, ht):
                continue
            from shapely.geometry import Point, Polygon
            body = Polygon(ring)
            out.append({"at": ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, wd / 2), "ring": ring,
                        "words": [z for z in words if body.covers(Point(z[1], z[2]))], "box": (min(xs), min(ys), max(xs), max(ys)),
                        "long": max(wd, ht) > OUTLINE_ASPECT * min(wd, ht)})
            sides |= set(path)
            break
    return out, sides


def split_symbols(shapes: Sequence[Dict[str, Any]], name) -> List[Dict[str, Any]]:
    """ONE SYMBOL WITH A LINE ACROSS IT IS ONE TAG (2026-12-25): of the outlines that are one symbol (one lies in the other, or
    they are its two halves on either side of the line), the whole where all its words are the name of a type of the legend
    (`name`: words -> that name, or ""): P4 over 1 HR is the P4-1HR; else its halves, as they are drawn: P4, its rating below."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    out, used = [], set()
    body = [Polygon(o["ring"]).buffer(0) for o in shapes]
    wide = [o["box"][2] - o["box"][0] for o in shapes]

    def one(i, j) -> bool:
        both = body[i].buffer(0.3).intersection(body[j].buffer(0.3))
        x0, y0, x1, y1 = both.bounds or (0, 0, 0, 0)
        return both.area > 0.5 * min(body[i].area, body[j].area) or (
            abs(wide[i] - wide[j]) <= 1.0 and x1 - x0 >= 0.9 * wide[i] and y1 - y0 <= 1.5)
    for i, o in enumerate(shapes):
        if i in used:
            continue
        near = [j for j in range(i, len(shapes)) if j not in used and abs(o["at"][0] - shapes[j]["at"][0]) <= OUTLINE_MAX_PT
                and abs(o["at"][1] - shapes[j]["at"][1]) <= OUTLINE_MAX_PT]
        group = [i]
        for k in group:
            group += [j for j in near if j not in group and one(k, j)]
        used |= set(group)
        if len(group) == 1:
            out.append(o)
            continue
        words = []
        for k in group:
            words += [w for w in shapes[k]["words"] if w not in words]
        big = max(group, key=lambda k: (len(shapes[k]["words"]), body[k].area, -k))
        whole = shapes[big]
        if len(whole["words"]) < len(words):
            u = unary_union([body[k].buffer(0.3) for k in group])
            if u.geom_type != "Polygon":
                out += [shapes[k] for k in group]
                continue
            x0, y0, x1, y1 = u.bounds
            whole = {"at": ((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2), "ring": list(u.exterior.coords)[:-1], "words": words,
                     "box": (x0, y0, x1, y1), "long": max(x1 - x0, y1 - y0) > OUTLINE_ASPECT * min(x1 - x0, y1 - y0)}
        halves = [k for k in group if len(shapes[k]["words"]) < len(words)]
        out += [whole] if not halves or name(words) else [shapes[k] for k in halves]
    return out


#: a leader's strokes end within this many points of the outline they start on, and of each other
LEADER_START_PT, LEADER_JOIN_PT, LEADER_STROKES_MAX = 1.0, 0.6, 6
#: ... and it ends at least this far from the outline (a letter's stroke pokes out of a tight diamond by less)
LEADER_MIN_PT = 2.5


def _leaders(cx: float, cy: float, half: float, strokes: Sequence[Tuple[float, float, float, float]],
             starts: Dict[Tuple[int, int], List[int]], ring: Sequence[Tuple[float, float]] = ()
             ) -> List[List[Tuple[float, float, float, float]]]:
    """Every leader of the diamond (or of the outline whose corners are `ring`): the chains of strokes that start on its outline and end away from it, each a list of
    strokes from the diamond outward. An arrowhead's strokes turn back: the leader ends at the arrow's tip."""
    def near(p, tol):
        x, y = p
        return {j for i in (-1, 0, 1) for k in (-1, 0, 1) for j in starts.get((round(x) + i, round(y) + k), ())
                if min(math.dist(p, strokes[j][:2]), math.dist(p, strokes[j][2:])) <= tol}
    edge = lambda p: abs(p[0] - cx) + abs(p[1] - cy) - half                       # noqa: E731
    if ring:
        from shapely.geometry import Point, Polygon
        body = Polygon(ring)
        edge = lambda p: body.exterior.distance(Point(p)) * (-1 if body.covers(Point(p)) else 1)     # noqa: E731
        first = {j for d in range(int(body.exterior.length) + 1) for z in [body.exterior.interpolate(d)] for j in near((z.x, z.y), 3.0)}
    else:
        first = {j for d in range(int(-half) - 2, int(half) + 3) for s in (-1, 1)
                 for j in near((cx + d, cy + s * max(0.0, half - abs(d))), 3.0)}
    out = []
    for j in sorted(first):
        x1, y1, x2, y2 = strokes[j]
        for p, q in (((x1, y1), (x2, y2)), ((x2, y2), (x1, y1))):
            if abs(edge(p)) > LEADER_START_PT * 1.05 or edge(q) <= LEADER_START_PT or math.dist(p, q) <= 1.0:
                continue
            if _slanted((*p, *q)) and any(_runs_past(strokes[k], p, q) and edge(max(
                    (strokes[k][:2], strokes[k][2:]), key=lambda z: math.dist(z, p))) > LEADER_START_PT for k in near(p, LEADER_JOIN_PT) if k != j):
                continue                                   # a line of another symbol passing by, not one that starts here
            todo = [[(p, q)]]
            while todo:
                path = todo.pop()
                (a, b), used = path[-1], {frozenset((s[0], s[1])) for s in path}
                on = []
                for k in sorted(near(b, LEADER_JOIN_PT)) if len(path) < LEADER_STROKES_MAX else ():
                    u, w = strokes[k][:2], strokes[k][2:]
                    if math.dist(b, w) < math.dist(b, u):
                        u, w = w, u
                    n0, n1 = math.dist(a, b), math.dist(u, w)
                    if frozenset((u, w)) in used or k == j or n1 <= 1.0 or edge(w) <= LEADER_START_PT:
                        continue
                    if ((b[0] - a[0]) * (w[0] - u[0]) + (b[1] - a[1]) * (w[1] - u[1])) / (n0 * n1) < -0.25:
                        continue
                    on.append(path + [(u, w)])
                if on:
                    todo += on
                elif edge(b) >= LEADER_MIN_PT:
                    out.append([(*s[0], *s[1]) for s in path])
    return out


#: what a printed dimension is written with
DIM_WORD = re.compile(r"^[\d'\"\u2019\u201d\u2032\u2033\u00bc-\u00be\u215b-\u215e/.\-\u2013]+$")
DIM_LAYER_WORDS = frozenset({"DIM", "DIMS", "DIMENSION", "DIMENSIONS"})
#: the words of one dimension stand on one line, within this share of its letters' height, and this near each other; a word no
#: farther off the line than DIM_NEAR_OFF (the lower digit of its fraction) may be the dimension's or the tag's: nobody knows
DIM_LINE_OFF, DIM_NEAR_OFF, DIM_WORD_GAP = 0.35, 1.5, 0.8
#: the end of a tag's text whose words may be another note's too: quoted, never a type
NOT_SURE_TAG = "?"


def dimension_lines(page) -> Dict[str, List[Tuple[float, float, float]]]:
    """{"h": [(y, x0, x1)], "v": [(x, y0, y1)]}: the straight strokes drawn on layers named for dimensions."""
    from lib.plan_space_layers import _WORDS
    out: Dict[str, List[Tuple[float, float, float]]] = {"h": [], "v": []}
    for d in getattr(page, "drawings", None) or ():
        if DIM_LAYER_WORDS & {w.upper() for w in _WORDS.findall(own_layer_name(d.get("layer")))}:
            for it in d.get("items") or ():
                if it and it[0] == "l":
                    (x0, y0), (x1, y1) = it[1], it[2]
                    if abs(y0 - y1) <= 0.2 < abs(x1 - x0):
                        out["h"].append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
                    elif abs(x0 - x1) <= 0.2 < abs(y1 - y0):
                        out["v"].append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    return out


def _box_of(w: Sequence[Any], boxes: Sequence[tuple]) -> Optional[tuple]:
    return next((b for b in boxes if b[0] == w[0] and abs((b[1] + b[3]) / 2 - w[1]) < 0.01 and abs((b[2] + b[4]) / 2 - w[2]) < 0.01), None)


def _along(way: str):
    """(from, to along the line of a word printed `way`, from, to across it) of a box."""
    return (lambda z: (z[1], z[3], z[2], z[4])) if way in ("ltr", "rtl") else (lambda z: (z[2], z[4], z[1], z[3]))


def dimension_run(b: tuple, boxes: Sequence[tuple], off: float) -> List[tuple]:
    """The words beside the printed word `b` (text, box, direction), it among them, that spell feet or inches together (2'-6, a
    small 1/2, an inch mark), each no farther off the line than `off` of the letters' height; [] when they spell none."""
    if not DIM_WORD.match(b[0]):
        return []
    way = b[5] if len(b) > 5 else "ltr"
    along = _along(way)
    line, tall = [b], along(b)[3] - along(b)[2]
    while True:
        a0, a1 = min(along(z)[0] for z in line), max(along(z)[1] for z in line)
        tall = max(tall, max(along(z)[3] - along(z)[2] for z in line))
        more = [z for z in boxes if not any(z is o for o in line) and (z[5] if len(z) > 5 else "ltr") == way and DIM_WORD.match(z[0])
                and any(abs(sum(along(z)[2:]) - sum(along(o)[2:])) / 2 <= off * tall for o in line)
                and along(z)[0] <= a1 + DIM_WORD_GAP * tall and along(z)[1] >= a0 - DIM_WORD_GAP * tall]
        if not more:
            break
        line += more
    return line if re.search("['\"\u2019\u201d\u2032\u2033]", "".join(z[0] for z in line)) else []


def of_a_dimension(b: tuple, boxes: Sequence[tuple], dims: Dict[str, Sequence[Tuple[float, float, float]]]) -> bool:
    """Is the printed word `b` a piece of a dimension: the words on its line beside it spell one (dimension_run), and a
    dimension's line is drawn along them."""
    line = dimension_run(b, boxes, DIM_LINE_OFF)
    if not line:
        return False
    way = b[5] if len(b) > 5 else "ltr"
    along = _along(way)
    a0, a1 = min(along(z)[0] for z in line), max(along(z)[1] for z in line)
    tall = max(along(z)[3] - along(z)[2] for z in line)
    lo, hi = min(along(z)[2] for z in line), max(along(z)[3] for z in line)
    return any(lo - tall <= c <= hi + tall and min(q, a1 + tall) > max(p, a0 - tall) and q - p >= tall
               for c, p, q in dims.get("h" if way in ("ltr", "rtl") else "v", ()))


def _bare_word(t: Any) -> str:
    return re.sub(r"\s+", "", str(t)).upper()


def tag_words(inside: Sequence[tuple], boxes: Sequence[tuple], dims: Any = None, known: Iterable[str] = ()) -> List[List[str]]:
    """The words of a tag, line by line down and left to right on a line. EVERY WORD INSIDE THE SYMBOL IS THE TAG'S
    (2026-12-25); only a dimension's own pieces printed over it are not (of_a_dimension; `dims`: () -> dimension_lines).
    WHERE IT IS NOT KNOWN WHICH A WORD IS every word is quoted, with a question mark (NOT_SURE_TAG), which is no type: a word left
    that may be the dimension's too, beside another left or a piece taken off that is itself a type of the legend (`known`); or a
    piece taken off that stands clear of the words left, in the middle of them, and spells another type with them (P4 over 2); or no word is left."""
    by_x = sorted(inside, key=lambda w: w[1])
    at = [(w, _box_of(w, boxes)) for w in by_x] if len(by_x) > 1 else []
    if not at or any(b is None for _w, b in at):
        return [[_bare_word(w[0]) for w in by_x]] if by_x else []
    if dims is not None and any(DIM_WORD.match(w[0]) for w in by_x):
        left = [(w, b) for w, b in at if not of_a_dimension(b, boxes, dims())]
        gone, names = [(w, b) for w, b in at if not any(w is z for z, _b in left)], {str(t).upper() for t in known or ()}
        its = lambda b: all(abs(b[1] + b[3] - q[1] - q[3]) <= 0.5 * max(b[3] - b[1], q[3] - q[1]) and (  # noqa: E731
            (b[2] + b[4]) / 2 > q[4] or (b[2] + b[4]) / 2 < q[2]) for _w, q in left)
        near = [dimension_run(b, boxes, DIM_NEAR_OFF) for _w, b in left]
        # (P4 over 8": words of the symbol alone that are a type of the legend as they stand)
        whole = lambda: tag_text([[_bare_word(w[0]) for w, _b in sorted(at, key=lambda z: (z[0][2], z[0][1]))]], names) in names and all(  # noqa: E731
            any(z is b for _w, b in at) for r in near for z in r)
        if not left or (len(left) > 1 or any(_bare_word(w[0]) in names for w, _b in gone)) and any(len(r) > 1 for r in near) and not whole() \
                or any(its(b) and tag_text([[_bare_word(z[0]) for z, _b in sorted(left + [(w, b)], key=lambda q: q[0][2])]], names) in names
                       for w, b in gone):
            return [[" ".join(_bare_word(w[0]) for w, _b in sorted(at, key=lambda z: (z[0][2], z[0][1]))) + NOT_SURE_TAG]]
        at = left
    one_line = lambda p, q: min(p[4], q[4]) - max(p[2], q[2]) > 0.5 * min(p[4] - p[2], q[4] - q[2])     # noqa: E731
    lines: List[List[tuple]] = []
    for w, b in sorted(at, key=lambda z: (z[0][2], z[0][1])):
        if lines and one_line(lines[-1][0][1], b):
            lines[-1].append((w, b))
        else:
            lines.append([(w, b)])
    return [[_bare_word(w[0]) for w, _b in sorted(ln, key=lambda z: z[0][1])] for ln in lines]


def tag_text(words: Sequence[Sequence[str]], known: Iterable[str] = ()) -> str:
    """The name a tag's words (tag_words) spell: the type of the legend (`known`) written with exactly those words (P4 over 1HR
    is its P4-1HR), else all of them joined (P4 over A is P4A) - never one of them alone."""
    flat = [w for ln in words for w in ln if w]
    names = {str(t).upper(): str(t).upper() for t in known or ()}
    if len(flat) > 1:
        parts = lambda t: [z for z in re.split(r"[\s_.\-\u2013]+", t) if z]        # noqa: E731
        spelt = {t for t in names if parts(t) == [y for w in flat for y in parts(w)]}
        bare = lambda t: "".join(parts(t))                                         # noqa: E731
        for got in (spelt, {t for t in names if bare(t) == bare("".join(flat))}):
            if got:
                return got.pop() if len(got) == 1 else ""
    return "".join(flat)


def read_tags_on(page, layer_ok, any_shape: bool = False, known: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """[{"text", "x", "y", "box", "leader", "end"}] - every diamond drawn on
    a WALL TAGS layer (_symbols), the words inside it (tag_words, tag_text; `known`: the legend's tags; none: "", a tag that could not be read; "words": when they are
    several) and its
    leader: the longest line, or chain of lines, on that layer that starts on
    the diamond's outline and ends away from it, at any angle. `leader` is its last stroke, `end` its far end;
    both None when the diamond has no leader. "others": its other leaders (the
    longest from each place in each direction), longest first, ties by place:
    a tag with several leaders names every wall a leader reaches. "paths": {a leader: the strokes before its last}.
    `any_shape`: words in a hexagon, a circle or another closed shape too (outlines)."""
    diag, rest, bent = [], [], []
    for d in page.drawings:
        if not layer_ok(d.get("layer") or ""):
            continue
        for it in d["items"]:
            if it[0] not in ("l", "c"):
                continue
            (x1, y1), (x2, y2) = it[1], it[-1 if it[0] == "c" else 2]
            dx, dy = abs(x2 - x1), abs(y2 - y1)
            if it[0] == "c" and any_shape:
                bz = [tuple(sum(c * float(p[z]) for c, p in zip(((1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u ** 3),
                                                                it[1:5])) for z in (0, 1)) for u in (0, 1 / 6, 1 / 3, 0.5, 2 / 3, 5 / 6, 1)]
                bent += [(*p, *q) for p, q in zip(bz, bz[1:])]
            if it[0] == "l" and dx > 2 and dy > 2 and abs(dx - dy) < 0.15 * max(dx, dy):
                diag.append((x1, y1, x2, y2))
            elif max(dx, dy) > 1:
                rest.append((x1, y1, x2, y2))
    symbols, sides = _symbols(diag)
    strokes = sorted(set(rest + [s for i, s in enumerate(diag) if i not in sides]))
    words = list(page.words)
    shapes: List[Dict[str, Any]] = []
    if any_shape:
        free = [w for w in words if not any(abs(w[1] - x) + abs(w[2] - y) <= h * 1.02 for x, y, h in symbols)]
        lines = sorted(set(strokes + bent))
        shapes, used = outlines(lines, free) if lines and free else ([], set())
        gone = {lines[i] for i in used}
        strokes = [s for s in strokes if s not in gone]
    starts: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for j, s in enumerate(strokes):
        for p in {(round(s[0]), round(s[1])), (round(s[2]), round(s[3]))}:
            starts[p].append(j)
    _boxes: List[List[tuple]] = []

    def boxes():
        if not _boxes:
            _boxes.append(list(getattr(page, "directed_word_boxes", None) or ()))
        return _boxes[0]
    _dims: List[Dict[str, Any]] = []

    def dims():
        if not _dims:
            _dims.append(dimension_lines(page))
        return _dims[0]
    if len(shapes) > 1:
        names = {str(t).upper() for t in known or ()}
        shapes = split_symbols(shapes, lambda ws: tag_text(tag_words(ws, boxes(), dims, known), known) in names)
    tags = []
    for (cx, cy, hw), shape in [(z, None) for z in symbols] + [(o["at"], o) for o in shapes]:
        box = (cx - hw, cy - hw, cx + hw, cy + hw) if shape is None else shape["box"]
        inside = [w for w in words if abs(w[1] - cx) + abs(w[2] - cy) <= hw * 1.02] if shape is None else shape["words"]
        said = tag_words(inside, boxes() if len(inside) > 1 else (), dims, known)
        text, own = tag_text(said, known), [w for ln in said for w in ln if w]
        # EVERY LEADER (2026-12-23): the longest line leaving each place in each direction (a shorter one along it is
        # covered by it). A tag with several leaders names every wall a leader reaches (floor_walls); the order is by
        # length, then place, never by the order they are drawn in
        ranked: List[List[Tuple[float, float, float, float]]] = []
        size = lambda path: round(sum(math.dist(s[:2], s[2:]) for s in path), 1)             # noqa: E731
        for path in sorted(([_straight(s) for s in path] for path in _leaders(
                cx, cy, hw, strokes, starts, shape["ring"] if shape else ())),
                           key=lambda path: (size(path), _ld_key(path[-1])), reverse=True):
            if not any(math.dist(path[0][:2], o[0][:2]) <= LEADER_START_PT * 2 and (
                    math.dist(path[-1][2:], o[-1][2:]) <= LEADER_START_PT * 2 or len(path) == 1 and _one_way(path[0], o[0])) for o in ranked):
                ranked.append(path)
        ranked.sort(key=lambda path: (-size(path), _ld_key(path[-1])))
        leader = ranked[0][-1] if ranked else None
        end = (leader[2], leader[3]) if leader else None
        paths = {tuple(p[-1]): p[:-1] for p in ranked if len(p) > 1}
        tags.append({"text": text, "x": cx, "y": cy, "box": box, "leader": leader, "end": end,
                     "others": [p[-1] for p in ranked[1:]], **({"paths": paths} if paths else {}),
                     **({"words": own} if len(own) > 1 else {}),
                     **({"shape": "long" if shape["long"] else "outline"} if shape else {})})
    tags.sort(key=lambda t: (round(t["y"], 1), round(t["x"], 1)))
    return tags


def _runs_past(s: Sequence[float], p: Sequence[float], q: Sequence[float]) -> bool:
    """Does the stroke s, which ends at p, run on in the line p -> q (one line passing p, not two that start there)."""
    u = s[:2] if math.dist(s[2:], p) <= math.dist(s[:2], p) else s[2:]
    vx, vy, wx, wy = p[0] - u[0], p[1] - u[1], q[0] - p[0], q[1] - p[1]
    n = math.hypot(vx, vy) * math.hypot(wx, wy)
    return n > 0 and (vx * wx + vy * wy) / n > 0.5


def _straight(s: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    """A stroke within 2 degrees of level or upright, as it is meant (a leader drawn as a thin outline has sides a hair off)."""
    x0, y0, x1, y1 = s
    dx, dy = abs(x1 - x0), abs(y1 - y0)
    return (x1, y0, x1, y1) if 0 < dx <= 0.035 * dy else (x0, y1, x1, y1) if 0 < dy <= 0.035 * dx else s


def _one_way(a: Sequence[float], b: Sequence[float]) -> bool:
    """Do two strokes run the same way, within 4 degrees."""
    ux, uy, vx, vy = a[2] - a[0], a[3] - a[1], b[2] - b[0], b[3] - b[1]
    n = math.hypot(ux, uy) * math.hypot(vx, vy)
    return n > 0 and (ux * vx + uy * vy) / n >= 0.9975


def _slanted(ld: Sequence[float]) -> bool:
    return abs(ld[2] - ld[0]) >= 0.1 and abs(ld[3] - ld[1]) >= 0.1


def end_on(ld: Sequence[float], pieces: Sequence[Piece], tol: float = 1.0) -> Tuple[List[int], List[int]]:
    """(the pieces whose END the leader runs into - along the wall, stopping inside it, coming from outside it; the
    pieces across the leader that it crosses on the way, those of a joint where the ended wall meets them included)."""
    px, py, qx, qy = ld
    if _slanted(ld):
        return [], []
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


def joint_at(ld: Sequence[float], pieces: Sequence[Piece], joints, tol: float = 1.0) -> Optional[Tuple[int, int]]:
    """The two pieces of one wall between which a leader ENDS: in the joint where another wall meets it (its face is
    broken there, so no piece is drawn), or where one of its faces is missing and nothing else is drawn in the gap; never
    in a doorway. A joint of a wall is that wall: sliding a leader along a wall across a joint never changes the wall it
    names."""
    px, py, qx, qy = ld
    for i, j, why, _g in joints or ():
        p, q = pieces[i], pieces[j]
        coord, along = (qy, qx) if p.axis == "h" else (qx, qy)
        if why != "opening" and (_slanted(ld) or p.axis == ("h" if abs(qx - px) < 0.1 else "v")) and p.b - EPS_PT <= along <= q.a + EPS_PT \
                and min(p.s, q.s) - tol <= coord <= max(p.e, q.e) + tol and not _drawn_in(i, j, along, pieces) \
                and not (why == "unproven" and any(_drawn_in(i, j, (max(r.a, p.b) + min(r.b, q.a)) / 2, pieces) for r in pieces
                                                   if r.axis == p.axis and min(r.b, q.a) - max(r.a, p.b) > EPS_PT)):
            return i, j
    return None


def _drawn_in(i: int, j: int, along: float, pieces: Sequence[Piece]) -> bool:
    """Is another wall of the same direction drawn in the joint between pieces i and j at `along`: it is that wall there,
    not the joint (a facade between two column wraps)."""
    p, q = pieces[i], pieces[j]
    return any(k not in (i, j) and r.axis == p.axis and r.a - 1.0 <= along <= r.b + 1.0
               and min(r.e, max(p.e, q.e)) - max(r.s, min(p.s, q.s)) > EPS_PT for k, r in enumerate(pieces))


def corner_at(ld: Sequence[float], pieces: Sequence[Piece], tol: float = 1.0) -> Optional[Tuple[float, float, float, float]]:
    """The corner square a leader ends in: two walls both stop at it, so the square is in neither's drawn pieces."""
    x, y = ld[2], ld[3]
    for h in pieces:
        if h.axis != "h" or not h.s - tol <= y <= h.e + tol:
            continue
        for v in pieces:
            if v.axis != "v" or not v.s - tol <= x <= v.e + tol:
                continue
            if (abs(h.b - v.s) <= tol or abs(h.a - v.e) <= tol) and (abs(v.b - h.s) <= tol or abs(v.a - h.e) <= tol):
                return v.s, h.s, v.e, h.e
    return None


def _attach_any(tag: Dict[str, Any], path: Sequence[Sequence[float]], pieces: Sequence[Piece],
                run_of: Optional[Sequence[int]], joints, tol: float = 1.0) -> Tuple[Optional[int], str]:
    """attach for a leader at any angle, or of several strokes (`path`, from the diamond outward): the wall it ends in;
    ending in none, the one wall it crosses. The wall it is does not depend on the angle it comes in at."""
    run = (lambda i: run_of[i]) if run_of is not None else (lambda i: i)
    ld = path[-1]
    x, y = ld[2], ld[3]

    def met(s, r):
        return _segment_meets_box(s, r, 0.0)
    ends_in = [i for i, p in enumerate(pieces) if (lambda r: r[0] - tol <= x <= r[2] + tol and r[1] - tol <= y <= r[3] + tol)(p.rect())]
    over = [i for i, p in enumerate(pieces) if any(met(s, p.rect()) for s in path)]
    over += [i for i, j, why, _g in joints or () if why not in ("opening", "unproven") for g in [(
        (pieces[i].b, min(pieces[i].s, pieces[j].s), pieces[j].a, max(pieces[i].e, pieces[j].e)) if pieces[i].axis == "h" else
        (min(pieces[i].s, pieces[j].s), pieces[i].b, max(pieces[i].e, pieces[j].e), pieces[j].a))]
        if g[2] > g[0] and g[3] > g[1] and any(met(s, g) for s in path)
        and not _drawn_in(i, j, (pieces[i].b + pieces[j].a) / 2, pieces)]
    if len({run(i) for i in ends_in}) > 1:
        return None, f"its leader ends in {len({run(i) for i in ends_in})} walls"
    if ends_in:
        i = min(ends_in, key=lambda k: (pieces[k].a, pieces[k].s))
        # through the wall's own end, past another wall: it names neither (as a straight leader does)
        along = (x, ld[0]) if pieces[i].axis == "h" else (y, ld[1])
        end_on_ = not pieces[i].a <= along[1] <= pieces[i].b and any(_segments_cross(
            ld, (z, pieces[i].s, z, pieces[i].e) if pieces[i].axis == "h" else (pieces[i].s, z, pieces[i].e, z))
            for z in (pieces[i].a, pieces[i].b))
        if end_on_ and any(run(k) != run(i) for k in over):
            return None, "its leader crosses one wall and ends in the end of another: which it names is asked"
        return i, "leader ends in it"
    jn = joint_at(ld, pieces, joints, tol)
    if jn is not None:
        return jn[0], "leader ends in it"
    if corner_at(ld, pieces, tol) is not None:
        return None, "its leader ends in the corner where two walls meet: which it names is asked"
    if len({run(i) for i in over}) == 1:
        return min(over, key=lambda k: (pieces[k].a, pieces[k].s)), "leader crosses it"
    return None, (f"its leader reaches {len({run(i) for i in over})} walls" if over else "its leader reaches no wall")


def _segments_cross(a: Sequence[float], b: Sequence[float]) -> bool:
    side = lambda s, x, y: (s[2] - s[0]) * (y - s[1]) - (s[3] - s[1]) * (x - s[0])       # noqa: E731
    return side(a, b[0], b[1]) * side(a, b[2], b[3]) <= 0 and side(b, a[0], a[1]) * side(b, a[2], a[3]) <= 0


def attach(tag: Dict[str, Any], pieces: Sequence[Piece], run_of: Optional[Sequence[int]] = None, joints=()
           ) -> Tuple[Optional[int], str]:
    """(index of the piece the tag names, how) or (None, why not). With `run_of` / `joints` (join_runs) a wall is its
    whole run: its pieces and the joints between them. WHAT A LEADER ENDS IN COMES FIRST: only a leader that ends in no
    wall names the wall it crosses."""
    tol = 1.0

    def one(ids):
        """the ids are pieces of one wall"""
        return run_of is not None and len({run_of[i] for i in ids}) == 1
    before = (tag.get("paths") or {}).get(tuple(tag["leader"])) if tag.get("leader") else None
    if tag.get("leader") and (before or _slanted(tag["leader"])):
        return _attach_any(tag, list(before or ()) + [tag["leader"]], pieces, run_of, joints, tol)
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
            if one(hits):
                return min(hits, key=lambda i: (max(pieces[i].a - along, along - pieces[i].b), pieces[i].a)), "leader ends in it"
            return None, f"its leader ends in {len(hits)} walls"
        jn = joint_at(tag["leader"], pieces, joints, tol)
        if jn is not None:
            return jn[0], "leader ends in it"
        if corner_at(tag["leader"], pieces, tol) is not None:
            return None, "its leader ends in the corner where two walls meet: which it names is asked"
        hits = [i for i, p in enumerate(pieces) if p.axis == axis
                and p.e >= lo - tol and p.s <= hi + tol and p.a - tol <= along <= p.b + tol]
        # ... a wall crossed at one of its joints is crossed
        hits += [i for i, j, why, _g in joints or () if why not in ("opening", "unproven") and pieces[i].axis == axis
                 and pieces[i].b + tol < along < pieces[j].a - tol
                 and max(pieces[i].e, pieces[j].e) >= lo - tol and min(pieces[i].s, pieces[j].s) <= hi + tol
                 and not _drawn_in(i, j, along, pieces)]
        if len(hits) == 1 or (hits and one(hits)):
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


def _joint_over(ld, col, pieces: Sequence[Piece], joints) -> Optional[tuple]:
    """The joint of the wall across the leader that lies over the column `col`, where the leader ends: a joint of that
    line elsewhere on a larger outline (a core, a pit) is not the leader's."""
    if _slanted(ld):
        return next((q for ax in ((ld[2], ld[3] - 1.0, ld[2], ld[3]), (ld[2] - 1.0, ld[3], ld[2], ld[3]))
                     for q in [_joint_over(ax, col, pieces, joints)] if q is not None), None)
    axis = "h" if abs(ld[2] - ld[0]) < 0.1 else "v"
    c0, c1, d0, d1 = (col[0], col[2], col[1], col[3]) if axis == "h" else (col[1], col[3], col[0], col[2])
    for q in joints or ():
        p, r = pieces[q[0]], pieces[q[1]]
        if q[2] != "opening" and p.axis == axis and p.b - 1.0 <= ld[2 if axis == "h" else 3] <= r.a + 1.0 and c0 - 1.0 <= (p.b + r.a) / 2 <= c1 + 1.0 and r.a - p.b > EPS_PT \
                and min(max(p.e, r.e), d1) - max(min(p.s, r.s), d0) > EPS_PT and not _drawn_in(q[0], q[1], (p.b + r.a) / 2, pieces):
            return q
    return None


def _at_columns(tag: Dict[str, Any], pieces: Sequence[Piece], joints, columns: Sequence[Tuple[float, float, float, float]]
                ) -> Tuple[Dict[str, Any], List[tuple], List[Tuple[float, float, float, float]]]:
    """(the tag without its leaders that end in a column where no wall is drawn, the joints of a wall over those columns,
    those leaders that end in a column no wall's joint spans)."""
    lds = ([tag["leader"]] if tag.get("leader") else []) + list(tag.get("others") or [])
    if not columns or not lds:
        return tag, [], []
    keep, jn, bare = [], [], []
    for ld in lds:
        x, y = ld[2], ld[3]
        col = next((c for c in columns if c[0] - 1.0 <= x <= c[2] + 1.0 and c[1] - 1.0 <= y <= c[3] + 1.0), None)
        if col is None or any(r[0] - 1.0 <= x <= r[2] + 1.0 and r[1] - 1.0 <= y <= r[3] + 1.0 for r in (p.rect() for p in pieces)):
            keep.append(ld)
            continue
        at = _joint_over(ld, col, pieces, joints)
        if at is not None:
            jn.append(at)
        elif attach(dict(tag, leader=ld), pieces)[0] is None:
            bare.append(ld)
        else:
            keep.append(ld)
    if not jn and not bare:
        return tag, [], []
    return dict(tag, leader=keep[0] if keep else None, end=(keep[0][2], keep[0][3]) if keep else None, others=keep[1:]), jn, bare


def judge_leaders(tag: Dict[str, Any], pieces: Sequence[Piece], run_of: Sequence[int], joints=()
                  ) -> List[Dict[str, Any]]:
    """EACH LEADER OF A TAG IS JUDGED ON ITS OWN (2026-12-24): [{"ld", "piece", "how", "state"}] with state
      named    it settles one wall (`piece`)
      asked    it reaches walls and does not say which one it names (it crosses one and ends in the end of another, ends
               where walls meet, or reaches several): those walls are asked, whatever its other leaders name
      nothing  it reaches no wall."""
    out = []
    for ld in ([tag["leader"]] if tag.get("leader") else []) + list(tag.get("others") or []):
        i, how = attach(dict(tag, leader=ld, end=(ld[2], ld[3])), pieces, run_of, joints)
        out.append({"ld": ld, "piece": i, "how": how,
                    "state": "named" if i is not None else "nothing" if how == "its leader reaches no wall" else "asked"})
    return out


def attach_all(tag: Dict[str, Any], pieces: Sequence[Piece], run_of: Sequence[int], joints=()
               ) -> Tuple[List[Tuple[int, Optional[Tuple[float, float, float, float]]]], str]:
    """A TAG WITH SEVERAL LEADERS NAMES EVERY WALL A LEADER ENDS IN OR CROSSES (ruled 2026-12-23): each leader is
    attached on its own (judge_leaders); the tag names each distinct wall (run) reached - two leaders into one wall are
    one tag, on that wall's piece first along it. -> ([(piece, the leader naming it)], how), walls in place order;
    ([], why not) when none names one (the first leader's reason; a doubt before a leader that reaches nothing).
    Independent of the order the leaders, pieces or walls are drawn in."""
    judged = judge_leaders(tag, pieces, run_of, joints)
    if not judged:
        i, how = attach(tag, pieces)
        return ([(i, None)] if i is not None else []), how
    by_run: Dict[int, Tuple[Tuple[float, ...], int, Tuple[float, float, float, float]]] = {}
    for g in judged:
        if g["piece"] is None:
            continue
        i, ld = g["piece"], g["ld"]
        p = pieces[i]
        key = (round(p.a, 2), round(p.s, 2), round(p.b, 2)) + _ld_key(ld)
        r = run_of[i]
        if r not in by_run or key < by_run[r][0]:
            by_run[r] = (key, i, ld)
    if not by_run:
        return [], next((g["how"] for g in judged if g["state"] == "asked"), judged[0]["how"])
    named = sorted(((v[1], v[2]) for v in by_run.values()),
                   key=lambda il: (pieces[il[0]].axis, round(pieces[il[0]].c, 2), round(pieces[il[0]].a, 2)))
    return named, (next(g["how"] for g in judged if g["piece"] is not None) if len(named) == 1
                   else f"its {len(judged)} leaders reach {len(named)} walls")


def settle_crossings(got: Sequence[Dict[str, Any]], pieces: Sequence[Piece], run_of: Sequence[int], joints,
                     legend_tags: Optional[Dict[str, Optional[float]]], ppi: float,
                     hatched: Optional[Sequence[bool]] = None, lone: Iterable[int] = ()) -> None:
    """In place on `got` ([{"tag", "named", "how"}], attach_all's answers for every tag of a viewport). A LEADER THAT
    CROSSES ONE WALL AND ENDS IN THE END OF ANOTHER names the wall it crosses when TWO INDEPENDENT FACTS hold (ruled
    2026-12-23): (1) the wall it ends in carries its own tag of another type, by a leader that settles it (attach), at
    the thickness the legend gives that type; (2) the crossed wall is drawn at the thickness the legend gives this tag's
    type (within PROOF_AGREE_IN) and the wall it ends in is NOT: a thickness both walls have says nothing about which of
    them the tag names. Either missing, it names neither and is asked as before. The ended wall's own tag counts only
    when no wall meets it between the leader's end and that tag: past a joint its type may have changed.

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
    at_of: Dict[Tuple[int, str], List[float]] = defaultdict(list)      # where along the wall each settling leader ends
    runs: Dict[int, List[int]] = defaultdict(list)
    for i, r in enumerate(run_of):
        runs[r].append(i)
    for g in got:
        for i, ld in g["named"]:
            if not g["tag"].get("not_in_legend"):
                tags_on[i].append(g["tag"]["text"])
                if ld is not None:
                    by_leader[i].add(g["tag"]["text"])
                    at_of[(i, g["tag"]["text"])].append(ld[2] if pieces[i].axis == "h" else ld[3])

    def clear(i: int, at: float, j: int, to: float) -> bool:
        """No wall meets the run of pieces i and j between the two places along it."""
        lo, hi = sorted((at, to))
        s, e = min(pieces[i].s, pieces[j].s), max(pieces[i].e, pieces[j].e)
        return not any(r.axis != pieces[i].axis and r.length >= r.t and r.e > lo + 1.0 and r.s < hi - 1.0
                       and r.a - 1.0 <= e and r.b + 1.0 >= s for r in pieces)

    def own_type(i: int, at: float) -> Optional[str]:
        """The one type of the part of its wall piece i is in, when a leader of that type's tag settles it with no wall
        meeting it between `at` (where the leader ends) and that tag."""
        for part, types in split_types(runs[run_of[i]], pieces, joints, tags_on, None, hatched):
            if i in part:
                if types and len(types) == 1 and any(clear(i, at, j, to) for j in part for to in at_of[(j, types[0])]) \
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
            own = own_type(on[0], ld[3] if abs(ld[2] - ld[0]) < 0.1 else ld[2])
            if own is None or own.upper() == text or not all(fits(i, text) for i in crossed) or fits(on[0], text):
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


#: a stretch is filled by a solid fill that covers this share of it
SOLID_SHARE = 0.5


def hatch_solids(page) -> List[Any]:
    """The bodies painted solid on a layer named for its pattern (hatch_points): one fill may cover many walls, and it fills
    every stretch it covers (2026-12-24), not only the one its centre happens to lie in."""
    from types import SimpleNamespace

    from lib.plan_space_layers import _WORDS
    from lib.plan_walls_ink import fill_shapes
    ds = [dict(d, width=None) for d in page.drawings if d.get("filled") and any(
        w.upper() in HATCH_WORDS for w in _WORDS.findall(own_layer_name(d.get("layer"))))]
    return [s["poly"] for s in fill_shapes(SimpleNamespace(drawings=ds), (-math.inf, -math.inf, math.inf, math.inf))] if ds else []


def _hatched(rects: Sequence[Tuple[float, float, float, float]], points: Sequence[Tuple[float, float]],
             solid: Sequence[Any] = ()) -> List[bool]:
    """Per rect: does a hatch subpath (or a fill stroke dropped from the wall layer) lie inside it, or a solid fill cover it."""
    if solid:
        from shapely.geometry import box
        from shapely.strtree import STRtree
        tree = STRtree(list(solid))

        def full(r):
            b = box(*r)
            return b.area > 0 and sum(b.intersection(solid[int(i)]).area for i in tree.query(b)) >= SOLID_SHARE * b.area
        return [a or full(r) for a, r in zip(_hatched(rects, points), rects)]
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


def short_fill(rects: Sequence[Tuple[float, float, float, float]], axes: Sequence[str], hatched: Sequence[bool],
               points: Sequence[Tuple[float, float]], ppi: float) -> List[bool]:
    """`hatched` with every stretch TOO SHORT TO SHOW ITS FILL read as the wall it stands in line with (2026-12-24): one
    shorter than HATCH_MIN_STROKES of that wall's own strokes would take, and in any case than that many of the widest
    pitch, is no other construction for having none."""
    out = list(hatched)
    if not any(out) or all(out):
        return out
    along = lambda i: (rects[i][0], rects[i][2], rects[i][1], rects[i][3]) if axes[i] == "h" else (          # noqa: E731
        rects[i][1], rects[i][3], rects[i][0], rects[i][2])
    longest = HATCH_MIN_STROKES * HATCH_GAP_IN[1] * ppi
    pitch: Dict[int, float] = {}
    for i, hit in enumerate(hatched):
        a0, a1, s0, s1 = along(i)
        if hit or a1 - a0 >= longest:
            continue
        near: Dict[int, Tuple[float, int]] = {}
        for j in range(len(rects)):
            if j == i or axes[j] != axes[i]:
                continue
            b0, b1, t0, t1 = along(j)
            if abs((s0 + s1) - (t0 + t1)) / 2 > CENTER_TOL_IN * ppi or abs((s1 - s0) - (t1 - t0)) > THICK_TOL_IN * ppi:
                continue
            d, side = (a0 - b1, -1) if b1 <= a0 + EPS_PT else (b0 - a1, 1)
            if d >= -EPS_PT and (side not in near or d < near[side][0]):
                near[side] = (d, j)
        for _d, j in near.values():
            if not hatched[j]:
                continue
            if j not in pitch:
                x0, y0, x1, y1 = rects[j]
                n = sum(1 for x, y in points if x0 + 0.5 < x < x1 - 0.5 and y0 + 0.5 < y < y1 - 0.5)
                pitch[j] = (along(j)[1] - along(j)[0]) / max(n, 1)
            if (a1 - a0) < HATCH_MIN_STROKES * pitch[j]:
                out[i] = True
    return out


def fill_stops(p: "Piece", across: Sequence[Tuple[float, float, float]], points: Sequence[Tuple[float, float]], ppi: float,
               met: Sequence[Tuple[float, float]] = ()) -> Optional[float]:
    """WHERE ANOTHER CONSTRUCTION BEGINS IN ONE PAIR OF FACES (2026-12-24): the place along `p` of a line drawn across it from
    face to face at which its fill stops - strokes run up to the line on one side, none stand on the other for more than one
    and a half of their pitch, nor any other line drawn across. The corner where a wall of `met` [(from, to)] along `p` takes it over is that wall's to
    fill and says nothing. None: the fill runs through, or stops at no line."""
    pos = sorted((x if p.axis == "h" else y) for x, y in points
                 if p.s + 0.5 < (y if p.axis == "h" else x) < p.e - 0.5 and p.a < (x if p.axis == "h" else y) < p.b)
    if len(pos) < HATCH_MIN_STROKES:
        return None
    steps = sorted(b - a for a, b in zip(pos, pos[1:]) if b - a > EPS_PT)
    pitch = max(steps[len(steps) // 2], SMALL_GAP_IN * ppi) if steps else 0.0
    if not pitch or pos[-1] - pos[0] > 2 * pitch * len(pos):
        return None
    # (further lines across it past that place, no face of a wall that meets it, are strokes of a fill at no even spacing:
    # that side is not bare)
    lines = [c for c, a, b in across if p.a + 1.0 < c < p.b - 1.0 and a <= p.s + 1.0 and b >= p.e - 1.0]
    strokes = [z for z in lines if not any(q0 - 1.0 <= z <= q1 + 1.0 for q0, q1 in met)]
    for c in lines:
        for end, last in ((p.b, pos[-1]), (p.a, pos[0])):
            bare = _span_len(_minus([(min(c, end), max(c, end))], _union(met)))
            if bare > 1.5 * pitch and abs(last - c) <= pitch + 1.0 and not any(
                    min(c, end) + EPS_PT < z < max(c, end) - EPS_PT for z in pos + strokes):
                return c
    return None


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
#: a stroke or a solid fill over this share of the wall's depth is its fill
FILL_DEPTH_SHARE = 0.3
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


def _fills_depth(z: Sequence[float], r: Sequence[float], axis: str) -> bool:
    """Does the solid z fill the stretch r of a wall along `axis` for at least half the wall's depth: a column or poche. A thin
    filled strip along a face (a property line's dash) fills nothing."""
    k = 1 if axis == "h" else 0
    return _overlaps(z, r, 0.5) and min(z[k + 2], r[k + 2]) - max(z[k], r[k]) >= 0.5 * (r[k + 2] - r[k])


def fill_spans(p: "Piece", full: Sequence[Any]) -> List[Tuple[float, float]]:
    """The spans [a, b] of the piece that a solid fill of its own covers, over FILL_DEPTH_SHARE of the wall's depth or more.
    A fill that runs on past a face over half the span is the fill of a wall that crosses this one or that it ends in."""
    if not full:
        return []
    from shapely.geometry import box
    r, out = p.rect(), []
    body = box(*r)
    k = 0 if p.axis == "h" else 1

    def beyond(z, a, b) -> bool:
        for f0, f1 in ((p.s - 2.25, p.s - 0.75), (p.e + 0.75, p.e + 2.25)):
            strip = box(a, f0, b, f1) if k == 0 else box(f0, a, f1, b)
            if z.intersection(strip).area > 0.5 * strip.area:
                return True
        return False
    for z in full:
        zb = z.bounds
        if zb[0] >= r[2] or zb[2] <= r[0] or zb[1] >= r[3] or zb[3] <= r[1]:
            continue
        got = z.intersection(body)
        for g in getattr(got, "geoms", [got]):
            if g.area > 0:
                a, b = g.bounds[k], g.bounds[k + 2]
                if g.area >= FILL_DEPTH_SHARE * (b - a) * (p.e - p.s) and not beyond(z, a, b):
                    out.append((a, b))
    return out


def window_stretches(p: "Piece", fill_across: Sequence[Tuple[float, float, float]],
                     hatch: Sequence[Tuple[float, float]], along: Sequence[Tuple[float, float, float]],
                     ppi: float, solids: Sequence[Tuple[float, float, float, float]] = (),
                     full: Sequence[Any] = ()) -> List[Tuple[float, float]]:
    """The spans [a, b] along piece `p` that are windows drawn in it (see the section note). fill_across: the dropped
    fill strokes running across this axis (c, a, b); hatch: hatch subpath centres; along: strokes along this axis;
    solids: dark solid fills (a stretch half filled solid is a column or poche, never a window); full: the bodies of the
    solid fills (hatch_solids). A SOLID FILL FILLS ALL IT COVERS (2026-12-25), not the point its centre is at."""
    s0, s1 = p.s, p.e
    pos = [c for c, a, b in fill_across if p.a - 0.5 <= c <= p.b + 0.5 and a <= s1 + 1.0 and b >= s0 - 1.0
           and min(b, s1) - max(a, s0) >= FILL_DEPTH_SHARE * (s1 - s0)]
    pos += [(x if p.axis == "h" else y) for x, y in hatch
            if (s0 < (y if p.axis == "h" else x) < s1) and p.a <= (x if p.axis == "h" else y) <= p.b]
    filled = sorted([(c, c) for c in pos] + fill_spans(p, full))
    if not filled:
        return []
    join = WINDOW_FILL_JOIN_IN * ppi
    runs = [list(filled[0])]
    for c, d in filled[1:]:
        if c - runs[-1][1] <= join:
            runs[-1][1] = max(runs[-1][1], d)
        else:
            runs.append([c, d])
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
            mine = [((b_[0], b_[2]) if p.axis == "h" else (b_[1], b_[3])) for b_ in solids if _fills_depth(b_, gr, p.axis)]
            mine = [(a, b) for a, b in mine if a >= g0 - WINDOW_END_PT and b <= g1 + WINDOW_END_PT]
            if _span_len(_union((max(a, g0), min(b, g1)) for a, b in mine)) >= 0.5 * (g1 - g0):
                continue                   # filled solid: a concrete column or poche, not a window
            # the window is jamb to jamb: every line along the wall lying in the stretch (a frame box at a jamb too,
            # however short), never only the glass between the boxes
            own = [(a, b) for c, a, b in along if s0 + 0.8 < c < s1 - 0.8
                   and a >= g0 - WINDOW_END_PT and b <= g1 + WINDOW_END_PT and b - a > EPS_PT] or inside
            out.append((max(g0, min(a for a, _b in own)), min(g1, max(b for _a, b in own))))
    return out


#: AN OPENING IS NEVER SOLID WALL, HOWEVER ITS FACES ARE DRAWN (2026-12-24). What stands in a wall's band decides, never
#: whether one face, both or none run through it (a sill, a header, a threshold, the face of the wall behind). GLAZING: a
#: stretch of the band holding lines along it, inside the faces, on a layer named for glass, windows or sills.
GLASS_WORDS = frozenset({"GLAZ", "GLAZING", "GLASS", "WINDOW", "WINDOWS", "WIND", "SILL", "SILLS", "STOREFRONT", "MULLION", "MULLIONS"})
#: two panes this close (inches) are one window: a mullion or a frame box stands between them
MULLION_IN = 6.0


def is_glass_layer(layer) -> bool:
    from lib.plan_space_layers import ANNOTATION_WORDS, _WORDS
    if is_removal_layer(layer):
        return False
    words = {w.upper() for w in _WORDS.findall(own_layer_name(layer))}
    return (role_of(layer) == "glaz" or bool(words & GLASS_WORDS)) and not words & ANNOTATION_WORDS


def glazing_lines(page) -> Dict[str, List[Tuple[float, float, float]]]:
    """{"h": [(y, x0, x1)], "v": [(x, y0, y1)]}: the straight strokes drawn on layers named for glass, windows or sills."""
    class _P:
        drawings = [d for d in getattr(page, "drawings", None) or () if is_glass_layer(d.get("layer"))]
    return along_segments(_P)


def glazing_stretches(axis: str, s: float, e: float, lo: float, hi: float,
                      glass: Dict[str, Sequence[Tuple[float, float, float]]], ppi: float,
                      solids: Sequence[Tuple[float, float, float, float]] = ()) -> List[Tuple[float, float]]:
    """The stretches [a, b] of the band s..e, within lo..hi, where glazing is drawn inside the two faces. One filled
    solid (a column behind the glass line) is none."""
    out = []
    for a, b in _union((max(a, lo) - MULLION_IN / 2 * ppi, min(b, hi) + MULLION_IN / 2 * ppi) for c, a, b in glass[axis]
                       if s + 0.8 < c < e - 0.8 and min(b, hi) - max(a, lo) > EPS_PT):
        a, b = max(lo, a + MULLION_IN / 2 * ppi), min(hi, b - MULLION_IN / 2 * ppi)
        if b - a < WINDOW_MIN_IN * ppi:
            continue
        r = (a, s, b, e) if axis == "h" else (s, a, e, b)
        mine = [((z[0], z[2]) if axis == "h" else (z[1], z[3])) for z in solids if _fills_depth(z, r, axis)]
        if _span_len(_union((max(x, a), min(y, b)) for x, y in mine if min(y, b) > max(x, a))) < 0.5 * (b - a):
            out.append((a, b))
    return out


#: a window's frame is no deeper than this (inches): a closed box deeper than it inside a wall is a column
FRAME_DEEP_IN = 6.0
#: ... and one unit is no longer than this (inches): a longer frame that nothing else calls a window is a wall or a window
WINDOW_LONG_IN = 96.0


def framed_stretches(p: "Piece", along: Sequence[Tuple[float, float, float]], across: Sequence[Tuple[float, float, float]],
                     ppi: float, max_t_in: float, solids: Sequence[Tuple[float, float, float, float]] = (),
                     columns: Sequence[Tuple[float, float, float, float]] = ()) -> List[Tuple[float, float]]:
    """A FRAME DRAWN INSIDE A WALL, WHATEVER ITS LAYER (2026-12-25: glass drawn on the wall's own layer, the faces and the fill
    running on over it, was counted solid): the stretches [a, b] where lines along the wall, strictly inside its faces, start and
    stop together well inside the wall and are closed at both ends - one line or more by a jamb from face to face, two or more by
    the frame's own ends. A line that goes on at the same depth past what stands beside it is a layer of the wall. Which of them
    are windows is the caller's to say (window_or_wall)."""
    tol, own = 0.75, defaultdict(list)
    for c, a, b in along:
        if p.s + 0.8 < c < p.e - 0.8 and b > p.a and a < p.b:
            own[round(c, 1)].append((a, b))
    if not own:
        return []
    lines = [(c, a, b) for c, sp in own.items() for a, b in _union(sp)]
    ends = [(c, a, b) for c, a, b in across if a >= p.s - 1.0 and b <= p.e + 1.0]
    out: List[Tuple[float, float]] = []
    for c, a, b in sorted(lines):
        if b - a < WINDOW_MIN_IN * ppi or a < p.a + ppi or b > p.b - ppi or any(x < b and y > a for x, y in out):
            continue
        mates = [z for z in lines if abs(z[1] - a) <= tol and abs(z[2] - b) <= tol]
        lo, hi = min(z[0] for z in mates), max(z[0] for z in mates)
        shut = lambda at, f0, f1: _span_len(_union((max(u, f0), min(v, f1)) for x, u, v in ends                 # noqa: E731
                                                   if abs(x - at) <= tol and min(v, f1) > max(u, f0))) >= 0.9 * (f1 - f0)
        if not all(shut(at, p.s, p.e) or hi - lo >= ppi and shut(at, lo, hi) for at in (a, b)):
            continue
        if hi - lo > FRAME_DEEP_IN * ppi and all(shut(at, lo, hi) for at in (a, b)):
            continue                                     # (a box as deep as a column and closed by itself: a column in its wrap)
        if any(z[0] in [m[0] for m in mates] and (0 < a - z[2] <= max_t_in * ppi or 0 < z[1] - b <= max_t_in * ppi) for z in lines):
            continue
        r = (a, p.s, b, p.e) if p.axis == "h" else (p.s, a, p.e, b)
        mine = [((z[0], z[2]) if p.axis == "h" else (z[1], z[3])) for z in solids if _fills_depth(z, r, p.axis)]
        mine += [((z[0], z[2]) if p.axis == "h" else (z[1], z[3])) for z in columns if _overlaps(z, r, 1.0)]
        if any(x >= a - WINDOW_END_PT and y <= b + WINDOW_END_PT and y - x >= 0.5 * (b - a) for x, y in mine):
            continue                                     # (filled solid by itself, or the outline of a column: no window)
        out.append((a, b))
    return out


def tag_ends_in(p: "Piece", a: float, b: float, tags: Sequence[Dict[str, Any]]) -> bool:
    """Does a wall-type tag's leader end in the stretch a..b of the wall (a tag with no leader: does it stand in it)."""
    return any(p.s - 1.0 <= (y if p.axis == "h" else x) <= p.e + 1.0 and a < (x if p.axis == "h" else y) < b
               for t in tags for x, y in [(ld[2], ld[3]) for ld in tag_leaders(t)] or [(t["x"], t["y"])])


def tag_leaders(t: Dict[str, Any]) -> List[Tuple[float, float, float, float]]:
    return ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or [])


def tag_names(p: "Piece", a: float, b: float, tags: Sequence[Dict[str, Any]], pieces: Sequence["Piece"]) -> bool:
    """Would a wall-type tag name the stretch a..b, were it a wall by itself: by the one rule that joins a tag to a wall
    (attach), so a leader that runs through it and ends in no wall, or a tag that stands against it, tells as it does anywhere."""
    if b - a <= 2.0:
        return False
    q = Piece(p.axis, p.s, p.e, a + 1.0, b - 1.0)
    x0, y0, x1, y1 = q.rect()
    rest = [z for z in pieces if z is not p]
    for t in tags:
        lds = tag_leaders(t)
        if not lds and not a < (t["x"] if p.axis == "h" else t["y"]) < b:
            continue
        for ld in lds or [None]:
            path = [t["box"]] if ld is None else list((t.get("paths") or {}).get(tuple(ld)) or ()) + [ld]
            if any(min(s[0], s[2]) <= x1 + 1.0 and max(s[0], s[2]) >= x0 - 1.0 and min(s[1], s[3]) <= y1 + 1.0
                   and max(s[1], s[3]) >= y0 - 1.0 for s in path) and attach(dict(t, leader=ld), [q] + rest)[0] == 0:
                return True
    return False


def window_or_wall(p: "Piece", a: float, b: float, tags: Sequence[Dict[str, Any]], pieces: Sequence["Piece"],
                   windows: Sequence[tuple], ppi: float) -> str:
    """"wall", "window" or "either": A TAG BEATS A SHAPE (2026-12-25). A stretch drawn as a closed frame that a wall-type tag
    names is wall: a rated stretch is drawn with a line in it and a line across at each end, as a window is. With no tag it is a
    window where something says so - `windows`, the boxes drawn on layers named for windows (a leader that only passes through
    such a box unsays nothing), or a length one window can have; else nobody knows, and its feet are held."""
    if tag_ends_in(p, a, b, tags):
        return "wall"
    r = (a, p.s, b, p.e) if p.axis == "h" else (p.s, a, p.e, b)
    if any(_overlaps(z, r, 1.0) for z in windows):
        return "window"
    return "wall" if tag_names(p, a, b, tags, pieces) else "window" if b - a <= WINDOW_LONG_IN * ppi else "either"


def door_stretches(p: "Piece", doors: Sequence[tuple], across: Sequence[Tuple[float, float, float]], ppi: float
                   ) -> List[Tuple[float, float]]:
    """The stretches [a, b] of a wall whose two faces run through a DOOR drawn in it: a door symbol at the wall's band,
    and a jamb drawn across the wall from face to face at each of its two ends (or the door's own frame, as deep as the
    wall)."""
    tol, out, jambs = 3.0 * ppi, [], None
    bx = [(b[0], b[2], b[1], b[3]) if p.axis == "h" else (b[1], b[3], b[0], b[2]) for b in doors]
    for d0, d1 in _union((a, b) for a, b, c0, c1 in bx if c0 <= p.e + 1.0 and c1 >= p.s - 1.0):
        if d1 - d0 < WINDOW_MIN_IN * ppi or d0 < p.a - tol or d1 > p.b + tol:
            continue
        jambs = jambs if jambs is not None else [c for c, a, b in across if abs(a - p.s) <= 1.0 and abs(b - p.e) <= 1.0]
        j0 = [c for c in jambs if abs(c - d0) <= tol]
        j1 = [c for c in jambs if abs(c - d1) <= tol]
        if j0 and j1:
            out.append((max(p.a, max(j0)), min(p.b, min(j1))))
        elif any(min(c1, p.e) - max(c0, p.s) >= 0.8 * p.t and a <= d0 + tol and b >= d1 - tol for a, b, c0, c1 in bx):
            out.append((max(p.a, d0), min(p.b, d1)))
    return [(a, b) for a, b in out if b - a >= WINDOW_MIN_IN * ppi]


#: a curb stands off the wall's face by more than this
CURB_OFF_IN = 0.5


def without_curbs(ink: Dict[str, List[Tuple[float, float, float]]], glass: Dict[str, Sequence[Tuple[float, float, float]]],
                  ppi: float, max_t_in: float) -> Dict[str, List[Tuple[float, float, float]]]:
    """THE FACE IS THE LINE THAT BREAKS AT THE JAMBS: a line running unbroken past a window's jambs, within a face's own
    skins of a line that stops at every one of them, is a curb, a sill or the slab's edge. It is no wall's face along
    that line. One within CURB_OFF_IN of any line that stops there is the same face drawn as a skin, and stays: a wall is as thick as drawn."""
    out = {}
    skin, far = LAYER_GAP_IN * ppi + 0.5, max_t_in * ppi
    for ax in ("h", "v"):
        by = _spans_by_coord([ln for ln in ink[ax] if ln[2] - ln[1] >= MIN_FACE_IN * ppi], 0.5)
        drop: Dict[float, List[Tuple[float, float]]] = defaultdict(list)
        cs = sorted(by)
        ends = defaultdict(list)                          # where the strokes of a line begin and end
        for c, a, b in ink[ax]:
            ends[round(c, 2)] += [a, b]
        at = lambda c, x: any(abs(z - x) <= 1.0 for z in ends[round(c, 2)])                 # noqa: E731
        for c in cs:
            for (a0, g0), (g1, b1) in zip(by[c], by[c][1:]):
                if g1 - g0 < WINDOW_MIN_IN * ppi:
                    continue
                runs = [c2 for c2 in cs if any(a <= g0 - 1.0 and b >= g1 + 1.0 for a, b in by[c2])]
                near = [c2 for c2 in runs if abs(c2 - c) <= skin and not any(
                    abs(c2 - c3) <= CURB_OFF_IN * ppi and c3 not in runs and any(abs(b - g0) <= 1.0 for _a, b in by[c3]) for c3 in cs)
                        and not (at(c2, g0) and at(c2, g1))]       # (wall, window, wall in one line: the face itself)
                if near and _span_len(_union((max(a, g0), min(b, g1)) for y, a, b in glass[ax]
                                             if abs(y - c) <= far and min(b, g1) > max(a, g0))) >= OPENING_SPAN_SHARE * (g1 - g0):
                    for c2 in near:                    # ... and beside every stretch of that face, not only at the window
                        drop[c2] += [(a0, b1)] + [(a, b) for a, b in by[c]]
        if not drop:
            out[ax] = ink[ax]
            continue
        out[ax] = []
        for c, a, b in ink[ax]:
            gone = drop.get(round(c, 2))
            out[ax] += [(c, a, b)] if not gone else [(c, x, y) for x, y in _minus([(a, b)], _union(gone)) if y - x > EPS_PT]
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
                           legend_tags: Optional[Dict[str, Optional[float]]] = None,
                           columns: Sequence[Tuple[float, float, float, float]] = (), solid: Sequence[Any] = ()) -> None:
    """ONE WALL BROKEN BY ITS OWN OPENINGS (see the section note), in place: an untyped wall on one line with tagged
    walls, past openings only, takes their type when they agree, and is marked between_types when the nearest tagged
    wall on each side differs (status AMBIGUOUS-asked: never chosen). Only a TAG types along the line: a wall typed this
    way never types the next one. PAST A PIER (a column wrap of another type in the line, or a structural column of
    `columns` standing in it from end to end: another type may begin there) the type is taken only when
    walls tagged on BOTH sides agree and no wall on that line is tagged with another type the legend draws as thick
    (layered set A: types 2 and 3 are both 11 1/4"); otherwise it is asked, the one side's type suggested. No length
    moves."""
    reach = 2 * (max_t_in + THICK_TOL_IN) * ppi
    tol_t, tol_c = THICK_TOL_IN * ppi, CENTER_TOL_IN * ppi
    live = [w for w in walls if w.get("status") in (TYPED, UNTYPED) and w.get("pieces")]
    boxes = {id(w): _box(w["pieces"]) for w in walls if w.get("pieces")}
    in_order = [boxes[id(w)] for w in live]
    hatched = dict(zip((id(w) for w in live), short_fill(in_order, [w["axis"] for w in live], _hatched(in_order, hatch, solid), hatch, ppi)))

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
        at_column: set = set()
        for i, w in enumerate(ws):
            a0, a1, s0, s1 = line(w)
            for o in ws[i + 1:]:
                b0, b1, t0, t1 = line(o)
                if b0 - a1 > 40 * 12 * ppi:
                    break
                if b0 <= a1 + EPS_PT or abs((s0 + s1) - (t0 + t1)) / 2 > tol_c \
                        or abs((s1 - s0) - (t1 - t0)) > tol_t or hatched[id(w)] != hatched[id(o)] \
                        or another_type(s1 - s0, t1 - t0, legend_tags, ppi):
                    continue
                g0, g1, lo, hi = a1, b0, min(s0, t0), max(s1, t1)
                near = max(1.0, hi - lo)          # a door drawn just outside the band (an elevator's, at the shaft)
                gap = (g0, lo, g1, hi) if ax == "h" else (lo, g0, hi, g1)
                # A PIER IN LINE is passed like an opening: a wall on this axis, thicker, whose band holds this line's
                # whole band and whose length lies inside the gap (a column wrap in a facade keeps its own type)
                piers = [x for x in walls if id(x) in boxes and x is not w and x is not o and x.get("axis") == ax
                         and _overlaps(ext(x), gap) and _holds(ext(x), ax, lo, hi, g0, g1, tol_t)]
                cols = [c for c in columns if _overlaps(c, gap)]
                # the openings' cover of the gap: a door drawn as two leaves, or as panel and frame, is many boxes
                cover = _union([(max(c0 if ax == "h" else c2, g0), min(c1 if ax == "h" else c3, g1))
                                for c0, c2, c1, c3 in list(openings) + [ext(x) for x in piers] + cols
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
                    if piers or cols:
                        via_pier.add(frozenset((id(w), id(o))))
                        if not piers:
                            at_column.add(frozenset((id(w), id(o))))
                break
        def tagged(x):
            return x["status"] == TYPED and bool(x.get("tags")) and x.get("type_from") != "opening"
        legend = {str(k): float(v) for k, v in (legend_tags or {}).items() if v is not None}
        todo = [w for w in ws if w["status"] == UNTYPED and not w.get("struct_mark") and not w.get("unknown_tags")]
        for w in todo:
            sides, pier, what = [], False, "a column wrap of another type"
            for step in (prv, nxt):
                y, x, seen, over, how = w, step.get(id(w)), 0, False, what
                while x is not None:
                    over = over or frozenset((id(y), id(x))) in via_pier
                    how = "a column" if frozenset((id(y), id(x))) in at_column else how
                    if tagged(x) or x.get("unknown_tags") or seen >= 50:
                        break
                    y, x, seen = x, step.get(id(x)), seen + 1
                # a wall tagged with a type the legend does not define stops it: the line past it is not known
                sides.append(x["type"] if x is not None and tagged(x) else None)
                if sides[-1] and over:                    # (a pier on the side no tagged wall is found says nothing)
                    pier, what = True, how
            types = sorted({t for t in sides if t})
            if len(types) == 1 and None in sides and not pier:
                w.update(status=TYPED, type=types[0], type_from="opening",
                         why=f"one wall with the wall tagged {types[0]} past a drawn door or window on its line")
            elif len(types) == 1 and None in sides:
                if not w.get("suggested_type"):
                    w["suggested_type"] = types[0]
                w["why"] = (f"on one line with a wall tagged {types[0]} past {what}, on one side "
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
                    w.update(status=AMBIGUOUS, type=None, between_openings=True, between_types=sorted({types[0]} | same),
                             why=f"on one line with walls tagged {types[0]} past drawn doors or windows, but the line also "
                                 f"carries type {', '.join(sorted(same))}, drawn as thick: asked")
                else:
                    w.update(status=TYPED, type=types[0], type_from="opening",
                             why=f"one wall with the walls tagged {types[0]} on both sides past {what.replace(' of another type', '')} "
                                 f"and drawn doors or windows on its line, no other type of that thickness on it")
            elif len(types) == 2:
                w.update(status=AMBIGUOUS, type=None, between_openings=True, between_types=types,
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


def part_at_doorways(pieces: Sequence["Piece"], run_of: List[int], joints: List[tuple],
                     tag_at: Dict[int, List[Tuple[float, str]]],
                     tag_leaders: Sequence[Tuple[str, Sequence[Sequence[float]], str]], windows: Sequence[tuple]) -> None:
    """In place, on `run_of` and `joints`. A TAG PAST A DOOR IS A GUESS WHERE ANOTHER TAG STANDS: a doorway joins two
    stretches of one line into one wall, and the tag of one types them all. A stretch between doorways with no tag of its
    own, reached by the leader of a tag of another type than the wall's own tags (it names no wall, or another, or the
    legend does not define it), is parted from the wall at its doorways: a wall by itself, untyped and asked, exactly as
    where the doors' widths are not known. A window parts nothing: a wall goes on over and under it."""
    def doorway(jn):
        i, j, why, _g = jn
        p, q = pieces[i], pieces[j]
        lo, hi = min(p.s, q.s), max(p.e, q.e)
        gap = (p.b, lo, q.a, hi) if p.axis == "h" else (lo, p.b, hi, q.a)
        return why == "opening" and not any(_overlaps(b, gap, 0.5) for b in windows)
    doors: Dict[int, List[tuple]] = defaultdict(list)
    for jn in joints:
        if doorway(jn):
            doors[run_of[jn[0]]].append(jn)
    if not doors or not tag_leaders:
        return
    members: Dict[int, List[int]] = defaultdict(list)
    for i, r in enumerate(run_of):
        members[r].append(i)
    n = len(pieces)
    for r, jns in doors.items():
        types = {t for i in members[r] for _x, t in tag_at.get(i, ())}
        if not types:
            continue
        after = sorted(pieces[j].a for _i, j, _why, _g in jns)       # each doorway's far side, along the line
        stretch: Dict[int, List[int]] = defaultdict(list)
        for i in members[r]:
            stretch[sum(a <= pieces[i].a + EPS_PT for a in after)].append(i)
        own = {}
        for k, ix in stretch.items():
            rects = [pieces[i].rect() for i in ix]
            # (a tag that names a wall of its own may stand between two pieces, on the column wrap there: it says nothing of
            # them. One that names none is held against all of the stretch, the joint where a wall meets it included)
            own[k] = not any(tag_at.get(i) for i in ix) and any(
                t not in types and any(_segment_meets_box(ld, bx, LEADER_REACH_PT) for ld in lds
                                       for bx in (rects if st == "named" else [_box(rects)]))
                for t, lds, st in tag_leaders)
        if not any(own.values()):
            continue
        # each parted stretch is a wall by itself, and so is each row of stretches left between them
        label, before = r, None
        for k in sorted(stretch):
            if before is not None and (own[k] or own[before]):
                label = n + min(stretch[k])
            for i in stretch[k]:
                run_of[i] = label
            before = k
    joints[:] = [jn for jn in joints if run_of[jn[0]] == run_of[jn[1]]]


def _holds(box, ax: str, lo: float, hi: float, g0: float, g1: float, tol: float) -> bool:
    """Does the wall in `box` hold the band lo..hi across (within tol) and lie along inside the gap g0..g1."""
    x0, y0, x1, y1 = box
    a0, a1, s0, s1 = (x0, x1, y0, y1) if ax == "h" else (y0, y1, x0, x1)
    return s0 <= lo + tol and s1 >= hi - tol and (s1 - s0) > (hi - lo) + tol and a0 >= g0 - EPS_PT and a1 <= g1 + EPS_PT


def _overlaps(a, b, e: float = 0.5) -> bool:
    return a[0] < b[2] - e and b[0] < a[2] - e and a[1] < b[3] - e and b[1] < a[3] - e


#: the longest stretch (inches) of a wall left out behind its own printed mark, the mark in the middle of it
LABEL_GAP_IN = 36.0


def join_runs(pieces: Sequence[Piece], ppi: float, openings: Sequence[tuple],
              lines: Dict[str, Sequence[tuple]], max_t_in: float,
              widest_door_in: Optional[float], windows: Sequence[tuple] = (), bridges: Sequence[Piece] = (),
              columns: Sequence[tuple] = (), fill: Sequence[Tuple[float, float]] = (),
              breaks: Sequence[Tuple[str, float, float, float]] = (), labels: Sequence[Tuple[float, float]] = ()
              ) -> Tuple[List[int], List[Tuple[int, int, str, float]]]:
    """(run id per piece, joints [(i, j, why, gap_in)]): collinear pieces of
    one thickness joined across the gaps the drawing explains. WHAT IS DRAWN IN THE GAP COMES FIRST: a window (`windows`,
    rects) or a door in it is an opening, never length, whatever face, sill or header line crosses it. ONE FACE RUNNING ON
    proves the gap solid only over joints - walls that meet it, `columns`, the wall's own `fill`, and no more than a
    wall's thickness left unexplained. A longer gap with one face is UNPROVEN: one wall by its line, its feet in none.
    `breaks` [(axis, s, e, place)]: where another construction begins (fill_stops): never joined across. `labels` [(x, y)]:
    the wall's own mark (SW4) printed in it, its lines and fill left out behind the words: one wall."""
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
        if any(ax == p.axis and g0 - EPS_PT <= c <= g1 + EPS_PT and min(e, hi_e) - max(s, lo_s) > EPS_PT for ax, s, e, c in breaks):
            continue
        gr = (g0, lo_s, g1, hi_e) if p.axis == "h" else (lo_s, g0, hi_e, g1)
        one = (max_t_in + THICK_TOL_IN) * ppi
        meet = [(r.s, r.e) for r in pieces if r.axis != p.axis and r.a - ctol <= hi_e and r.b + ctol >= lo_s
                and r.s < g1 and r.e > g0]
        runs_on = g1 - g0 > small and (face_covers(p.axis, p.s, g0, g1) or face_covers(p.axis, p.e, g0, g1))
        if g1 - g0 <= small or g1 - g0 <= LABEL_GAP_IN * ppi and any(
                abs(x - (gr[0] + gr[2]) / 2) <= 3.0 and abs(y - (gr[1] + gr[3]) / 2) <= 3.0 for x, y in labels):
            why = "drafting gap"
        elif any(b.axis == p.axis and abs(b.a - g0) <= small and abs(b.b - g1) <= small and abs(b.c - p.c) <= ctol for b in bridges):
            why = "one face continues"
        elif any(_overlaps(b, gr, 0.5) for b in windows) or (runs_on and g1 - g0 > one and not _minus(
                [(g0 + small, g1 - small)], _union(meet)) == [] and _span_len(_union(
                (max(b[0], g0), min(b[2], g1)) if p.axis == "h" else (max(b[1], g0), min(b[3], g1))
                for b in openings if _overlaps(b, gr, 0.0))) >= OPENING_SPAN_SHARE * (g1 - g0)):
            why = "opening"              # one wall past its window or door: in opening_lf (gross), never in lf
        elif runs_on:
            # (another reading of this wall drawn in the gap: trim_joints and merge_overlaps settle which it is)
            known = meet + [(r.a, r.b) for r in pieces if r.axis == p.axis and r is not p and r is not q and r.a < g1 and r.b > g0
                            and min(r.e, hi_e) - max(r.s, lo_s) > OVERLAP_MIN_IN * ppi]
            known += [((b[0], b[2]) if p.axis == "h" else (b[1], b[3])) for b in columns if _overlaps(b, gr, 0.5)]
            pts = sorted((x if p.axis == "h" else y) for x, y in fill if gr[0] < x < gr[2] and gr[1] < y < gr[3]) if fill else []
            known += [(a, b) for a, b in zip(pts, pts[1:]) if b - a <= WINDOW_FILL_JOIN_IN * ppi]
            left = _minus([(g0, g1)], _union((max(a, g0), min(b, g1)) for a, b in known))
            door = g1 - g0 > one and widest_door_in and g1 - g0 <= (widest_door_in + 2.0) * ppi and any(
                _overlaps(b, gr, 0.0) for b in openings)
            why = "opening" if door else "one face continues" if all(b - a <= one for a, b in left) else "unproven"
        elif g1 - g0 <= (3 if len(meet) > 1 else 2) * one:       # (two walls, and less than a thickness between them)
            if g1 - g0 <= (max_t_in + THICK_TOL_IN) * ppi and any(a <= g0 + ctol and b >= g1 - ctol for a, b in meet):
                why = "junction"
            elif len(meet) > 1:
                # two walls meeting the line from its two sides a little out of line: each breaks one face, and between
                # them both faces are drawn, however short that stretch is
                if all(b - a <= small or face_covers(p.axis, p.s, a, b) and face_covers(p.axis, p.e, a, b)
                       for a, b in _minus([(g0 + ctol, g1 - ctol)], _union(meet))):
                    why = "junction"
        if why is None and widest_door_in and g1 - g0 <= (widest_door_in + 2.0) * ppi:
            for b in openings:
                if b[0] < gr[2] and b[2] > gr[0] and b[1] < gr[3] and b[3] > gr[1]:
                    why = "opening"
                    break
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


#: a junction's square is in line with the wall that crosses there, at most this far (inches) from its end: past a door
HEAD_REACH_IN = 48.0


def at_junction(q: Piece, pieces: Sequence[Piece], ppi: float) -> bool:
    """Is the piece the square of a junction: as long as a wall across it is thick, in that wall's own band, touching it
    or past a door from its end. Its outline may be drawn wider than either wall (a head, a corner's finish): it is no
    stretch of another thickness."""
    small = SMALL_GAP_IN * ppi
    return any(r.axis != q.axis and abs(r.s - q.a) <= small and abs(r.e - q.b) <= small
               and max(r.a - q.e, q.s - r.b) <= HEAD_REACH_IN * ppi for r in pieces)


def runs_through(q: Piece, pieces: Sequence[Piece], short: Sequence[Piece], ppi: float
                 ) -> Tuple[Optional[Piece], bool]:
    """A WALL KEEPS ITS OWN BAND PAST WHAT STANDS OUT OF IT. The short piece q is drawn as thick as the wall it is in line
    with AND what butts that wall there (the stub beside a door, a return, a finish). It is that wall's own stretch, in
    the wall's band, where the wall goes on past it, where it is no longer than the wall is thick (a nib at its end), or
    where it is a junction's square (at_junction). What stands out is its own piece (ends_of_a_wall). -> (that stretch, does the wall go on past it); (None, False): q is something else (a step of the
    wall, a wall by itself)."""
    small, ctol, ttol = SMALL_GAP_IN * ppi, CENTER_TOL_IN * ppi, THICK_TOL_IN * ppi
    on = [p for p in pieces if p is not q and p.axis == q.axis and q.s <= p.s + small and q.e >= p.e - small
          and q.t > p.t + small and (abs(p.b - q.a) <= small or abs(q.b - p.a) <= small)]
    if not on:
        return None, False
    # the end of a wall as thick as q itself, parted from it by the end of a wall abutting there: that wall's own stretch
    if any(o.axis == q.axis and abs(o.s - q.s) <= 0.5 and abs(o.e - q.e) <= 0.5 and small < max(o.a - q.b, q.a - o.b) <= o.t
           and any(r.axis != q.axis and r.s <= min(o.b, q.b) + small and r.e >= max(o.a, q.a) - small
                   and r.t <= max(o.a - q.b, q.a - o.b) + small
                   and any(abs(z - f) <= small for z in (r.a, r.b) for f in (q.s, q.e)) for r in pieces)
           for o in pieces if o is not q):
        return None, False
    p = max(on, key=lambda p: (p.length, -p.a))
    past = any(o is not p and abs(o.c - p.c) <= ctol and abs(o.t - p.t) <= ttol and (o.a < q.a) != (p.a < q.a) for o in on)
    others = [o for o in short if o is not q and o.axis != q.axis]
    if past or q.length <= p.t + small or at_junction(q, list(pieces) + others, ppi):
        return Piece(q.axis, p.s, p.e, q.a, q.b, q.vp, True), past
    return None, False


def ends_of_a_wall(short: Sequence[Piece], pieces: Sequence[Piece], openings: Sequence[tuple], tips: Sequence[Tuple[float, float]],
                   ppi: float, bridges: Optional[List[Piece]] = None) -> Tuple[List[Piece], List[Piece]]:
    """(the short pieces that are wall, the rest). SHORTER THAN IT IS THICK is tested on the whole wall, never on a piece
    of it (2026-12-24): a piece in line with a wall of its thickness past a drawn opening (the pier between a window and
    a corner), or touching the end of a wall it lies in line with (the wall steps round a column), is that wall; and a
    piece a wall-type tag's leader ends in is always a wall."""
    ctol, ttol, small = CENTER_TOL_IN * ppi, THICK_TOL_IN * ppi, SMALL_GAP_IN * ppi
    got, left = [], []
    weak: List[Piece] = []                               # wall only for touching the end of a wall of another thickness
    for q in short:
        through, past = runs_through(q, pieces, short, ppi)
        if through is not None:
            # between two stretches of one wall it is their joint (a type may change there), joined by join_runs
            if past and bridges is not None:
                bridges.append(through)
            else:
                got.append(through)
            # what stands out of the wall and no other piece draws is a short piece of its own: named, never dropped
            for a, b in ((q.s, through.s), (through.e, q.e)):
                nib = Piece("v" if q.axis == "h" else "h", q.a, q.b, a, b, q.vp)
                if b - a > LAYER_GAP_IN * ppi + 0.5 and not any(
                        o is not q and _overlaps(o.rect(), nib.rect(), 0.5) for o in list(pieces) + list(short)):
                    left.append(nib)
            continue
        r = q.rect()
        area = max((r[2] - r[0]) * (r[3] - r[1]), 1e-9)

        def shared(o):
            z = o.rect()
            return max(0.0, min(r[2], z[2]) - max(r[0], z[0])) * max(0.0, min(r[3], z[3]) - max(r[1], z[1])) / area
        if any(o.axis != q.axis and shared(o) > 0.3 for o in pieces):
            left.append(q)                               # the other reading of a wall already read
            continue
        is_wall = any(r[0] - 0.5 <= x <= r[2] + 0.5 and r[1] - 0.5 <= y <= r[3] + 0.5 for x, y in tips)
        steps = False
        for p in () if is_wall else pieces:
            if p.axis != q.axis or min(p.e, q.e) - max(p.s, q.s) < 0.5 * min(p.t, q.t):
                continue
            g0, g1 = (q.b, p.a) if q.b <= p.a + EPS_PT else (p.b, q.a)
            if g1 < g0 - EPS_PT:
                continue
            if g1 - g0 <= small and q.s >= p.s - p.t / 2 - 0.25 and q.e <= p.e + p.t / 2 + 0.25 and at_junction(q, pieces, ppi):
                continue                                 # the head this wall ends in (absorb_short), not a wall of its own
            if g1 - g0 <= small and q.length >= 0.25 * q.t:
                # (as thick: absorb_short / join_runs take it)
                steps = is_wall = is_wall or abs(p.c - q.c) > ctol or abs(p.t - q.t) > ttol
                continue                                 # (a wall of its own thickness past an opening may still claim it)
            elif abs(p.c - q.c) <= ctol and abs(p.t - q.t) <= ttol:
                lo, hi = min(p.s, q.s), max(p.e, q.e)
                near = max(1.0, hi - lo)
                bx = [(b[0], b[2], b[1], b[3]) if p.axis == "h" else (b[1], b[3], b[0], b[2]) for b in openings]
                cover = _union([(max(b0, g0), min(b1, g1)) for b0, b1, c0, c1 in bx if c0 <= hi + near and c1 >= lo - near
                                and b1 - b0 <= (g1 - g0) + 4 * near and min(b1, g1) > max(b0, g0)])
                if _span_len(cover) >= OPENING_SPAN_SHARE * (g1 - g0):
                    is_wall, steps = True, False
                    break
        (got if is_wall else left).append(q)
        if is_wall and steps:
            weak.append(q)
    # ONE BOX, TWO READINGS: a square both a step at one wall's end and the end of another wall of its own thickness past
    # an opening is the second's, once
    for q in weak:
        if any(o.axis != q.axis and not any(o is z for z in weak) and _overlaps(o.rect(), q.rect(), 0.5) for o in got):
            got = [o for o in got if o is not q]
            left.append(q)
    return got, left


#: a closed box on the wall layer that touches no wall, no longer than this many times its thickness, is a column-like
#: box: named, never a wall
COLUMN_LIKE_ASPECT = 3.0


def stub_of(p: Piece, pieces: Sequence[Piece], tips: Sequence[Tuple[float, float]], fits: Sequence[float],
            ppi: float) -> Piece:
    """A box no longer than COLUMN_LIKE_ASPECT times its depth lying flat against a longer wall is the end of a wall that
    MEETS it (the stub beside a door), read along that wall, when it is as thick that way as a wall of the legend and not
    this way; a tag's leader ends in none of it. Else p itself."""
    r = p.rect()
    fit = lambda t: any(abs(t / ppi - f) <= LEGEND_FIT_IN for f in fits)         # noqa: E731
    if fit(p.t) or not fit(p.length):
        return p
    if p.length > COLUMN_LIKE_ASPECT * p.t or any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for x, y in tips):
        return p
    if any(q is not p and q.axis == p.axis and q.length > p.length and (abs(q.e - p.s) <= 1.0 or abs(p.e - q.s) <= 1.0)
           and q.a - 1.0 <= p.a and p.b <= q.b + 1.0 for q in pieces):
        return Piece("v" if p.axis == "h" else "h", p.a, p.b, p.s, p.e, p.vp, p.jamb)
    return p


def in_the_gap(p: Piece, pieces: Sequence[Piece]) -> bool:
    """Is the piece made of the closed ends of two stretches of ONE wall across it (its two faces are their ends): the
    gap a column, a post or an opening stands in, whatever its length - never a wall of its own."""
    def ends(at, side):
        return any(q.axis != p.axis and q is not p and abs((q.b if side < 0 else q.a) - at) <= 1.0
                   and abs(q.s - p.a) <= 1.0 and abs(q.e - p.b) <= 1.0 for q in pieces)
    return ends(p.s, -1) and ends(p.e, 1)


def piers_of(bodies: Sequence[Piece], openings: Sequence[tuple], along: Dict[str, Sequence[Tuple[float, float, float]]],
             ink: Dict[str, Sequence[Tuple[float, float, float]]], columns: Sequence[tuple], ppi: float,
             max_t_in: float = 24.0) -> Tuple[List[Tuple[Piece, Piece]], List[Tuple[Piece, Piece]], List[Piece]]:
    """A SHORT BODY BETWEEN OPENINGS IS ITS WALL'S PIER (2026-12-24): one no longer than COLUMN_LIKE_ASPECT times its
    thickness (a thinner strip only with a drawn opening on BOTH its sides: the nib between two doors), closed at both ends, lying in the band of a wall as thick as it, with nothing but drawn openings between (a door or
    window symbol, or lines drawn along the gap inside the band) - whatever its length, and whichever way its box was
    read. -> ([(the body, the pier read along its wall)], [(a body in line with a wall with nothing drawn between, read
    along it)], [the bodies a structural column fills])."""
    ctol, ttol = CENTER_TOL_IN * ppi, THICK_TOL_IN * ppi
    small = SMALL_GAP_IN * ppi
    cand: Dict[int, Tuple[float, float, float, float]] = {}
    thin = {n for n, p in enumerate(bodies) if max(p.length, p.t) > COLUMN_LIKE_ASPECT * min(p.length, p.t)}
    longest = max_t_in * ppi
    for n, p in enumerate(bodies):
        if p.jamb or n in thin and p.length > longest:
            continue
        r = p.rect()
        if all(any(abs(c - z) <= 1.0 and a <= lo + 1.0 and b >= hi - 1.0 for c, a, b in ink[ax])
               for ax, zs, lo, hi in (("v", (r[0], r[2]), r[1], r[3]), ("h", (r[1], r[3]), r[0], r[2])) for z in zs):
            cand[n] = r
    filled = [n for n, r in cand.items() if any(
        max(0.0, min(r[2], c[2]) - max(r[0], c[0])) * max(0.0, min(r[3], c[3]) - max(r[1], c[1]))
        >= 0.9 * (r[2] - r[0]) * (r[3] - r[1]) for c in columns)]
    got: Dict[int, Piece] = {}
    line: Dict[int, Piece] = {}
    walls = [p for n, p in enumerate(bodies) if n not in cand or n in thin]

    def is_an_end(r) -> bool:
        """the body touches the end of a wall it lies in line with: it is that wall's end already"""
        for q in walls:
            s, e, a, b = (r[1], r[3], r[0], r[2]) if q.axis == "h" else (r[0], r[2], r[1], r[3])
            if min(e, q.e) - max(s, q.s) >= 0.5 * min(e - s, q.t) and min(abs(q.a - b), abs(a - q.b)) <= small:
                return True
        return False
    todo = [n for n in cand if n not in filled and (n in thin or not is_an_end(cand[n]))]
    while todo:
        new = []
        for n in todo:
            r = cand[n]
            for ax in ("h", "v"):
                s, e, a, b = (r[1], r[3], r[0], r[2]) if ax == "h" else (r[0], r[2], r[1], r[3])
                me = Piece(ax, s, e, a, b, bodies[n].vp)
                if n in thin and bodies[n].axis == ax:
                    continue                             # (a thin wall along its own line is a wall, no strip across one)
                sides = set()
                for q in walls:
                    if q.axis != ax or abs(q.c - me.c) > ctol or abs(q.t - me.t) > ttol or not (q.a >= b - EPS_PT or q.b <= a + EPS_PT):
                        continue
                    g0, g1 = (b, q.a) if q.a >= b - EPS_PT else (q.b, a)
                    if g1 - g0 <= small or any(_overlaps(o.rect(), (g0, s, g1, e) if ax == "h" else (s, g0, e, g1), 0.5)
                                               for o in walls if o is not q and o.axis == ax):
                        continue
                    bx = [(o[0], o[2], o[1], o[3]) if ax == "h" else (o[1], o[3], o[0], o[2]) for o in openings]
                    near = max(1.0, e - s)
                    by_box = _union((max(x0, g0), min(x1, g1)) for x0, x1, c0, c1 in bx if c0 <= e + near and c1 >= s - near
                                    and x1 - x0 <= (g1 - g0) + 4 * near and min(x1, g1) > max(x0, g0))
                    by_line = _union((max(x0, g0), min(x1, g1)) for c, x0, x1 in along[ax] if s + 0.8 < c < e - 0.8
                                     and x0 >= g0 - WINDOW_END_PT and x1 <= g1 + WINDOW_END_PT and min(x1, g1) > max(x0, g0))
                    if max(_span_len(by_box), _span_len(by_line)) >= OPENING_SPAN_SHARE * (g1 - g0):
                        sides.add(q.a >= b - EPS_PT)
                        if n in thin and len(sides) < 2:
                            continue
                        got[n] = me
                        break
                    if n not in thin:
                        line.setdefault(n, me)
                if n in got:
                    new.append(n)
                    break
        if not new:
            break
        walls += [got[n] for n in new]
        todo = [n for n in todo if n not in new]
    return ([(bodies[n], got[n]) for n in sorted(got)], [(bodies[n], line[n]) for n in sorted(line) if n not in got],
            [bodies[n] for n in filled])


def column_like(pieces: Sequence[Piece], short: Sequence[Piece], ink: Dict[str, Sequence[Tuple[float, float, float]]],
                openings: Sequence[tuple], tips: Sequence[Tuple[float, float]], ppi: float) -> List[int]:
    """The pieces that are free-standing closed boxes (see COLUMN_LIKE_ASPECT): all four sides drawn, touching no other
    piece, in line with no wall past an opening, no tag's leader in them."""
    out = []
    for i, p in enumerate(pieces):
        if p.length > COLUMN_LIKE_ASPECT * p.t or p.jamb:
            continue
        x = ink["v" if p.axis == "h" else "h"]
        if not all(any(abs(c - z) <= 1.0 and a <= p.s + 1.0 and b >= p.e - 1.0 for c, a, b in x) for z in (p.a, p.b)):
            continue
        r = p.rect()
        g = (r[0] - 1.0, r[1] - 1.0, r[2] + 1.0, r[3] + 1.0)
        inside = lambda o: o[0] >= g[0] and o[1] >= g[1] and o[2] <= g[2] and o[3] <= g[3]       # noqa: E731
        if any(o is not p and _overlaps(o.rect(), g, 0.0) and not inside(o.rect()) for o in list(pieces) + list(short)):
            continue
        if any(g[0] <= tx <= g[2] and g[1] <= ty <= g[3] for tx, ty in tips):
            continue
        if ends_of_a_wall([p], [o for o in pieces if o is not p], openings, (), ppi)[0]:
            continue
        out.append(i)
    return out


#: THE INK ON THE WALL LAYERS IS ACCOUNTED FOR (2026-12-24): a line at least this long (inches) that no counted wall, box,
#: window or hatch explains is named with its feet
UNREAD_MIN_IN = 12.0


def unread_lines(ink: Dict[str, Sequence[Tuple[float, float, float]]], covers: Sequence[Tuple[float, float, float, float]],
                 ppi: float) -> List[Tuple[str, float, float, float]]:
    """[(axis, coordinate, from, to)]: the wall-layer lines, axis-aligned, lying in none of the boxes `covers`."""
    out = []
    tol = LAYER_GAP_IN * ppi + 0.5
    for ax in ("h", "v"):
        by: Dict[float, List[Tuple[float, float]]] = defaultdict(list)
        for c, a, b in ink[ax]:
            by[round(c, 1)].append((a, b))
        for c, sp in by.items():
            inside = _union((x0, x1) if ax == "h" else (y0, y1) for x0, y0, x1, y1 in covers
                            if (y0 if ax == "h" else x0) - tol <= c <= (y1 if ax == "h" else x1) + tol)
            inside = [(a - tol, b + tol) for a, b in inside]
            for a, b in _minus(_union(sp), _union(inside)):
                if b - a >= UNREAD_MIN_IN * ppi:
                    out.append((ax, c, a, b))
    # the same line drawn twice a hair apart is one line
    out.sort()
    kept: List[Tuple[str, float, float, float]] = []
    for ax, c, a, b in out:
        if not any(k[0] == ax and abs(k[1] - c) < LAYER_GAP_IN * ppi and min(k[3], b) - max(k[2], a) > 0.8 * (b - a) for k in kept):
            kept.append((ax, c, a, b))
    return kept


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


def type_change(x1: float, x2: float, s: float, e: float, axis: str, pieces: Sequence[Piece], run_joints,
                across: Sequence[Tuple[float, float, float]], hatched: Optional[Sequence[bool]], ppi: float
                ) -> List[Tuple[float, float]]:
    """WHERE THE TYPE CHANGES between two tags of different types at x1 < x2 along one line (2026-12-24): [(from, to)] -
    one place (the line is cut there), or the stretch between the outermost of several (or of none), which is in
    neither tag's figure. A place is anything drawn where a type can change: a doorway or window, a wall meeting the line
    on either side (its faces broken there or not), one face broken, a change of hatch, a line drawn across the wall
    from face to face. A line across or a change of hatch settles it over the others."""
    places: List[List[float]] = []
    strong: List[Tuple[float, float]] = []
    held: List[Tuple[float, float]] = []
    walls = [r for r in pieces if r.axis != axis and r.length >= r.t and r.a - 1.0 <= e and r.b + 1.0 >= s]
    for r in walls:
        (held if r.s - EPS_PT <= x1 <= r.e + EPS_PT or r.s - EPS_PT <= x2 <= r.e + EPS_PT else
         places if x1 < (r.s + r.e) / 2 < x2 else []).append([r.s, r.e])
    edges: List[float] = []
    for i, j, why, _g in run_joints:
        g0, g1 = pieces[i].b, pieces[j].a
        if why in ("opening", "unproven"):
            edges += [g0, g1]
        if not x1 < (g0 + g1) / 2 < x2:
            continue
        if hatched is not None and hatched[i] != hatched[j]:
            strong.append((g0, g1))
        if why in ("opening", "one face continues", "unproven") and not any(r.s < g1 and r.e > g0 for r in walls):
            places.append([g0, g1])
    through = [f for r in walls if r.a <= s + 1.0 and r.b >= e - 1.0 for f in (r.s, r.e)]
    for c, a, b in across:
        if x1 < c < x2 and abs(a - s) <= 1.0 and abs(b - e) <= 1.0 and not any(
                abs(c - f) <= 1.0 for f in edges + through):
            strong.append((c, c))
    if strong:
        lo, hi = min(p[0] for p in strong), max(p[1] for p in strong)
        if hi - lo <= 1.0 * ppi or len(strong) == 1:
            return [(lo, hi)]
        return [(lo, lo), (hi, hi)]
    places.sort()
    one: List[List[float]] = []
    for lo, hi in places:                         # a wall on each side of the line at one place is one place
        if one and lo < one[-1][1]:
            one[-1][1] = max(one[-1][1], hi)
        else:
            one.append([lo, hi])
    if len(one) == 1:
        return [(one[0][0], one[0][1])]
    if not one:
        # the leader ends where a wall meets the line: the square there is the tag's, the change is past it
        at = sorted({p for lo, hi in held for p in ((hi,) if lo - EPS_PT <= x1 <= hi + EPS_PT else (lo,))})
        return [(at[0], at[0])] if len(at) == 1 and x1 <= at[0] <= x2 else [(x1, x1), (x2, x2)]
    return [(one[0][0], one[0][1]), (one[-1][0], one[-1][1])]


def opening_links(pieces: Sequence[Piece], run_of: Sequence[int], openings: Sequence[tuple], ppi: float, max_t_in: float,
                  hatched: Sequence[bool]) -> List[Tuple[int, int]]:
    """[(i, j)]: the last piece of one run and the first of the next on one line, one thickness and one construction, a
    drawn opening (door, window) between them and no wall in the gap. The type may change at the opening, and it may
    change anywhere else between their tags: the runs' tags are read together (cut_types), their lengths apart."""
    out = []
    ctol, ttol, reach = CENTER_TOL_IN * ppi, THICK_TOL_IN * ppi, 2 * (max_t_in + THICK_TOL_IN) * ppi
    for i, p in enumerate(pieces):
        nxt = [j for j, q in enumerate(pieces) if j != i and q.axis == p.axis and q.a >= p.b - EPS_PT
               and min(p.e, q.e) - max(p.s, q.s) > EPS_PT]
        j = min(nxt, key=lambda k: pieces[k].a) if nxt else None
        if j is None or run_of[i] == run_of[j]:
            continue
        q = pieces[j]
        g0, g1, lo, hi = p.b, q.a, min(p.s, q.s), max(p.e, q.e)
        if abs(q.c - p.c) > ctol or abs(q.t - p.t) > ttol or hatched[i] != hatched[j] or g1 - g0 <= EPS_PT:
            continue
        near = max(1.0, hi - lo)
        boxes = [(b[0], b[2], b[1], b[3]) if p.axis == "h" else (b[1], b[3], b[0], b[2]) for b in openings]
        cover = _union([(max(b0, g0), min(b1, g1)) for b0, b1, c0, c1 in boxes
                        if b1 - b0 <= (g1 - g0) + reach and c0 <= hi + near and c1 >= lo - near
                        and min(b1, g1) > max(b0, g0)])
        gap = (g0, lo, g1, hi) if p.axis == "h" else (lo, g0, hi, g1)
        if _span_len(cover) >= OPENING_SPAN_SHARE * (g1 - g0) and not any(
                _overlaps(r.rect(), gap) for k, r in enumerate(pieces) if k not in (i, j)):
            out.append((i, j))
    return out


#: a stretch is drawn exactly as thick as a type of the legend when within this of it (inches)
EXACT_IN = 0.1


def another_type(a: float, b: float, legend_tags: Optional[Dict[str, Optional[float]]], ppi: float) -> bool:
    """Two stretches of one line drawn `a` and `b` points thick, each exactly as thick as a type of the legend, and as no
    type both are (2026-12-24: a 11 1/2" partition whose line an outside wall of 12" goes on in): two walls, one tag."""
    if abs(a - b) <= EPS_PT:
        return False
    of = lambda t: {k for k, x in (legend_tags or {}).items() if x is not None and abs(t / ppi - float(x)) <= EXACT_IN}  # noqa: E731
    x, y = of(a), of(b)
    return bool(x and y and not x & y)


def cut_types(ids: Sequence[int], pieces: List[Piece], run_of: List[int], joints: List[tuple], ends: List[tuple],
              tag_at: Dict[int, List[Tuple[float, str]]], hatched: List[bool],
              across: Sequence[Tuple[float, float, float]], ppi: float, links: Sequence[Tuple[int, int]] = (),
              legend_tags: Optional[Dict[str, Optional[float]]] = None
              ) -> List[Tuple[List[int], Optional[List[str]], List[str]]]:
    """[(piece ids, types, between)] - a run cut where its type changes (type_change), in place on the pieces, joints,
    ends and tags: a piece may be cut in two. types None: the stretch between two types, `between` = both. `ids` may be
    several runs of one line (`links`, opening_links): their tags are read together, and each run stays its own part."""
    order = sorted(ids, key=lambda i: pieces[i].a)
    axis = pieces[order[0]].axis
    s, e = min(pieces[i].s for i in order), max(pieces[i].e for i in order)
    mine = [q for q in joints if q[0] in ids and q[1] in ids] + [
        (i, j, "opening", 0.0) for i, j in links if i in ids and j in ids]
    marks = sorted((x, t) for i in order for x, t in tag_at.get(i, ()))
    bounds: List[Tuple[float, float, bool]] = []          # (from, to, is a tag standing on the cut the far side's)
    between: List[Tuple[float, float, List[str]]] = []
    # another construction past a crossing wall: a tag never crosses it
    for i, j, why, _g in mine:
        if why == "junction" and hatched[i] != hatched[j] or another_type(pieces[i].t, pieces[j].t, legend_tags, ppi):
            bounds.append((pieces[i].b, pieces[j].a, False))
    for (x1, t1), (x2, t2) in zip(marks, marks[1:]):
        if t1 == t2 or any(x1 <= (lo + hi) / 2 <= x2 for lo, hi, _b in bounds if hi > lo):
            continue
        got = type_change(x1, x2, s, e, axis, pieces, mine, across, hatched, ppi)
        if got == [(x1, x1), (x2, x2)] and x2 - x1 <= e - s:
            continue                                      # two tags at one place, nothing drawn between: the wall is asked
        # (a tag standing on a cut keeps the side away from the other tag: the stretch between is neither's)
        bounds += [(lo, hi, abs((lo + hi) / 2 - x2) <= EPS_PT) for lo, hi in got]
        if len(got) == 2:
            between.append(((got[0][0] + got[0][1]) / 2, (got[1][0] + got[1][1]) / 2, sorted({t1, t2})))
    cuts = [(pieces[i].b + pieces[j].a) / 2 for i, j in links if i in ids and j in ids]
    for lo, hi, far_side in sorted(set(bounds)):
        c = (lo + hi) / 2
        if any(abs(c - z) <= EPS_PT for z in cuts):
            continue
        jn = next((q for q in joints if q[0] in ids and q[1] in ids and pieces[q[0]].b - EPS_PT <= c <= pieces[q[1]].a + EPS_PT), None)
        if jn is not None:
            i, j, why, _g = jn
            g0, g1 = pieces[i].b, pieces[j].a
            joints.remove(jn)
            if why not in ("opening", "unproven") and g1 - g0 > EPS_PT and not any(
                    r.axis != axis and r.a <= s + 1.0 and r.b >= e - 1.0 and r.s < g1 - EPS_PT and r.e > g0 + EPS_PT for r in pieces):
                # the joint is this line's: half to each side (a wall running through it holds it itself)
                p, q = pieces[i], pieces[j]
                if c > g0:
                    ends.append((Piece(axis, p.s, p.e, g0, c, p.vp), i))
                if g1 > c:
                    ends.append((Piece(axis, q.s, q.e, c, g1, q.vp), j))
            cuts.append(c)
            continue
        i = next((k for k in ids if pieces[k].a + EPS_PT < c < pieces[k].b - EPS_PT), None)
        if i is None:
            continue
        p, n = pieces[i], len(pieces)
        pieces.append(Piece(p.axis, p.s, p.e, c, p.b, p.vp, p.jamb))
        p.b = c
        run_of.append(run_of[i])
        hatched.append(hatched[i])
        ids = list(ids) + [n]
        joints[:] = [((n if a == i else a), b, w, g) for a, b, w, g in joints]
        ends[:] = [(q, n if k == i and q.a >= c - EPS_PT else k) for q, k in ends]
        edge = c - EPS_PT if far_side else c + EPS_PT
        moved = [m for m in tag_at.get(i, ()) if m[0] > edge]
        if moved:
            tag_at[i] = [m for m in tag_at[i] if m[0] <= edge]
            tag_at[n] = moved
        cuts.append(c)
    parts: List[Tuple[List[int], Optional[List[str]], List[str]]] = []
    order = sorted(ids, key=lambda i: pieces[i].a)
    edges_ = [-math.inf] + sorted(cuts) + [math.inf]
    for lo, hi in zip(edges_, edges_[1:]):
        part = [i for i in order if lo < (pieces[i].a + pieces[i].b) / 2 < hi]
        if not part:
            continue
        types = sorted({t for i in part for _x, t in tag_at.get(i, ())})
        both = next((b for x0, x1, b in between if x0 - EPS_PT <= lo and hi <= x1 + EPS_PT), None)
        if both and all(min(abs(x - lo), abs(x - hi)) <= 2 * EPS_PT for i in part for x, _t in tag_at.get(i, ())):
            parts.append((part, None, both))              # (a tag standing between two others of other types names neither side)
        elif len(types) > 1:
            parts.append((part, None, types))
        else:
            parts.append((part, types, []))
    return parts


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
    """Per piece: True when it lies INSIDE a perpendicular piece's band - a stroke across that wall, from face to face.
    A band SHORTER THAN IT IS THICK is no wall and holds none: it is two faces of the wall that crosses it (a 4" wall
    through a 6" one, a door's jamb return at a corner), and that wall keeps its pieces."""
    out = [False] * len(pieces)
    for ax in ("h", "v"):
        other = [q for q in pieces if q.axis != ax and q.length >= q.t - EPS_PT]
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
            thinner = (p.e - p.s) < (qs[:, 1] - qs[:, 0]) - 0.1
            # ... a SQUARE box: the reading in line with another piece of its band, else the horizontal one
            even = mutual & (np.abs((p.e - p.s) - (qs[:, 1] - qs[:, 0])) <= 0.1)
            if even.any():
                mine = _in_line(p, pieces)
                theirs = any(_in_line(other[k], pieces) for k in np.nonzero(even)[0])
                if mine and not theirs or mine == theirs and ax == "h":
                    thinner = thinner | even
            # A WALL'S END AT A JUNCTION: held only by a box shorter than it is thick (a junction's square, two end
            # lines read across it) and itself ending on the face of a wall that crosses it - it is that wall's stem,
            # not a stroke (the reference set's corridor wall lost every junction to its door jambs)
            short = (qs[:, 3] - qs[:, 2]) < (qs[:, 1] - qs[:, 0])
            held = hit & ~(mutual & thinner)
            if held.any() and short[held].all() and _ends_on_a_face(p, pieces):
                held[:] = False
            out[i] = bool(held.any())
    return out


def _in_line(p: Piece, pieces: Sequence[Piece]) -> bool:
    """Another piece of the same direction has the same two faces."""
    return any(q is not p and q.axis == p.axis and abs(q.s - p.s) <= 0.5 and abs(q.e - p.e) <= 0.5 for q in pieces)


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


def slanted_strokes(page) -> np.ndarray:
    """[(x0, y0, x1, y1)] of every straight stroke of the page that runs along neither axis."""
    got = [(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])) for d in page.drawings for it in d["items"]
           if it[0] == "l" for a, b in [(it[1], it[2])] if abs(a[0] - b[0]) > EPS_PT and abs(a[1] - b[1]) > EPS_PT]
    return np.array(got, dtype=float).reshape(-1, 4)


def is_hatched(box: Sequence[float], slanted: np.ndarray) -> bool:
    """Slanted strokes drawn between this band's faces, enough of them and along at least half of it: a cut body."""
    t = INSIDE_TOL_PT
    q = slanted[(slanted[:, 0] >= box[0] - t) & (slanted[:, 1] >= box[1] - t) & (slanted[:, 2] <= box[2] + t) & (slanted[:, 3] <= box[3] + t)]
    if len(q) < HATCH_MIN_STROKES:
        return False
    k = 0 if box[2] - box[0] >= box[3] - box[1] else 1
    cells = {int(4 * (m - box[k]) / (box[k + 2] - box[k])) for m in (q[:, k] + q[:, k + 2]) / 2}
    return len(cells & {0, 1, 2, 3}) >= 3       # quarters of its length that hold one: a break line crosses a rail in one place


def _filled_along(box: Sequence[float], points: Sequence[Tuple[float, float]], solid: Sequence[Any] = ()) -> bool:
    """A wall's fill in this band: a solid fill over it, or hatch marks along it (in three of its four quarters, as is_hatched: a break
    line on the hatch layer crosses a rail in one place, and is no fill)."""
    if solid and _hatched([tuple(box)], (), solid)[0]:
        return True
    x0, y0, x1, y1 = box
    k = 0 if x1 - x0 >= y1 - y0 else 1
    a, n = (x0, x1 - x0) if k == 0 else (y0, y1 - y0)
    return len({int(4 * (p[k] - a) / n) for p in points if x0 + 0.5 < p[0] < x1 - 0.5 and y0 + 0.5 < p[1] < y1 - 0.5}) >= 3


def _own_faces(ps: Sequence[Piece], tol: float) -> Tuple[float, float]:
    """The two faces of a wall read as overlapping bands: the outermost line on each side - but not one drawn over less
    than twice the thickness it would give the wall (the end of a wall that meets it, a corner's return: 2026-12-24)."""
    s, e = min(q.s for q in ps), max(q.e for q in ps)
    while True:
        for side in (0, 1):
            on = [q for q in ps if (q.s <= s + tol if side == 0 else q.e >= e - tol)]
            rest = [q for q in ps if q not in on]
            if rest and _span_len(_union((q.a, q.b) for q in on)) < 2.0 * (e - s):
                s2, e2 = (min(q.s for q in rest), e) if side == 0 else (s, max(q.e for q in rest))
                if e2 - s2 > EPS_PT and any(q.s <= s2 + tol and q.e >= e2 - tol for q in ps):
                    s, e = s2, e2
                    break
        else:
            return s, e


def _one_wall(members: Sequence[Dict[str, Any]], fits: Sequence[float], ppi: float, space, v) -> Dict[str, Any]:
    """Overlapping counted parallel walls as ONE wall: the outermost pair of faces, its length counted once."""
    ps = [q for w in members for q in w["_ps"]]
    s, e = _own_faces(ps, OVERLAP_MIN_IN * ppi)
    if any(q.s < s - EPS_PT or q.e > e + EPS_PT for q in ps):
        ps = [replace(q, s=max(q.s, s), e=min(q.e, e)) for q in ps if min(q.e, e) - max(q.s, s) > EPS_PT]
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


def take_from(w: Dict[str, Any], cut: Sequence[Tuple[float, float]], ppi: float) -> float:
    """The stretches `cut` along a wall leave its length, in place: they are counted in another wall. Its drawn pieces
    are clipped where they stood drawn. -> the points taken off."""
    left = _minus(w["_spans"], _union(cut))
    off = _span_len(w["_spans"]) - _span_len(left)
    if off <= EPS_PT or not left:
        return 0.0
    ps, tags = [], []
    for q, ts in zip(w["_ps"], w["_ptags"]):
        parts = _minus([(q.a, q.b)], _union(cut))
        for n, (a, b) in enumerate(parts):
            ps.append(q if (a, b) == (q.a, q.b) else Piece(q.axis, q.s, q.e, a, b, q.vp, q.jamb))
            tags.append(ts if n == 0 else [])
    if not ps:
        return 0.0
    if len(ps) != len(w["_ps"]) or any(a is not b for a, b in zip(ps, w["_ps"])):
        w["_ps"], w["_ptags"] = ps, tags
        w["pieces"] = [[round(z, 1) for z in q.rect()] for q in ps]
        w["drawn_lf"] = round(_span_len(_union((q.a, q.b) for q in ps)) / ppi / 12, 2)
    w["_spans"] = left
    w["_joints"] = _minus(w.get("_joints") or [], _union(cut))
    w["lf"] = round(_span_len(left) / ppi / 12, 2)
    w["joint_lf"] = round(max(0.0, w["lf"] - w["drawn_lf"]), 2)
    w["from_pt"], w["to_pt"] = round(left[0][0], 1), round(left[-1][1], 1)
    w["_trim_pt"] = w.get("_trim_pt", 0.0) + off
    w["corner_trim_lf"] = round(w["_trim_pt"] / ppi / 12, 2)
    return off


def leave_unproven(walls: Sequence[Dict[str, Any]], gaps: Sequence[Tuple[str, float, float, float, float]], ppi: float
                   ) -> List[Tuple[float, float, float, float]]:
    """A GAP WITH ONE FACE AND NOTHING IN IT leaves every wall's length, in place, once the readings of the walls are
    settled (join_runs, "unproven"): `gaps` = [(axis, s, e, from, to)]. What another reading of the wall draws there stays
    counted. -> the stretches taken off, as boxes."""
    out = []
    for ax, s, e, g0, g1 in gaps:
        for w in walls:
            s1, e1 = w["_band"]
            if w["axis"] != ax or min(e, e1) - max(s, s1) < 0.5 * min(e - s, e1 - s1):
                continue
            cut = _minus([(max(a, g0), min(b, g1)) for a, b in w["_spans"] if min(b, g1) - max(a, g0) > EPS_PT],
                         _union((q.a, q.b) for q in w["_ps"]))
            cut = [c for c in cut if c[1] - c[0] > EPS_PT]
            if cut:
                was = w.get("_trim_pt"), w.get("corner_trim_lf")
                take_from(w, cut, ppi)
                w["_trim_pt"], w["corner_trim_lf"] = was[0] or 0.0, was[1]           # (no corner took it)
                if was[1] is None:
                    del w["corner_trim_lf"]
                out += [(a, s, b, e) if ax == "h" else (s, a, e, b) for a, b in cut]
    return out


def side_by_side(A: Dict[str, Any], B: Dict[str, Any], tol: float) -> bool:
    """Are two parallel walls whose bands overlap ONE wall read twice: their DRAWN pieces stand side by side over a common
    stretch, or one is drawn wholly inside the other's band in one of its joints (its own wall seen through a missing
    face). Walls that share only a joint, a crossing wall or a corner square stand end to end: two walls."""
    da, db = _union((q.a, q.b) for q in A["_ps"]), _union((q.a, q.b) for q in B["_ps"])
    if _common(da, db) > 2 * EPS_PT:
        return True
    for x, y, dy in ((A, B, db), (B, A, da)):
        if x["_band"][0] - tol <= y["_band"][0] and y["_band"][1] <= x["_band"][1] + tol and any(
                g0 - EPS_PT <= a and b <= g1 + EPS_PT for a, b in dy for g0, g1 in x.get("_joints") or ()):
            return True
    return False


def _facing(members: Sequence[Dict[str, Any]], tol: float) -> bool:
    """Do the outermost two faces of the members face each other at one place (a thickness is a distance between two
    faces drawn over one stretch, never between two walls end to end)."""
    s, e = min(w["_band"][0] for w in members), max(w["_band"][1] for w in members)
    near = [(q.a, q.b) for w in members for q in w["_ps"] if q.s <= s + tol]
    far = [(q.a, q.b) for w in members for q in w["_ps"] if q.e >= e - tol]
    return _common(_union(near), _union(far)) > 2 * EPS_PT


#: two bands sharing less of the thinner than this are two walls, one built against the other
BUILT_AGAINST = 0.5


def _reband(w: Dict[str, Any], s: float, e: float, ppi: float) -> None:
    """Give a wall the band s..e (its shared skin left to the wall it is built against)."""
    if e - s < MIN_T_IN * ppi:
        return
    w["_ps"] = [replace(q, s=max(q.s, s), e=min(q.e, e)) for q in w["_ps"] if min(q.e, e) - max(q.s, s) > EPS_PT]
    w["_band"] = (s, e)
    w["center_pt"], w["thick_in"] = round((s + e) / 2, 1), round((e - s) / ppi, 2)
    w["pieces"] = sorted([round(z, 1) for z in q.rect()] for q in w["_ps"])


def merge_overlaps(ws: List[Dict[str, Any]], fits: Sequence[float], ppi: float, space, v) -> List[Dict[str, Any]]:
    """The walls of one drawing with every cluster of overlapping parallel walls made one (see OVERLAP_MIN_IN). Only
    walls drawn side by side are one (side_by_side); where two walls share length end to end, the shared stretch stays
    in one of them: the one it is drawn in, else the thicker.
    Walls in no cluster are returned exactly as they were."""
    n = len(ws)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    tol = OVERLAP_MIN_IN * ppi
    shared: List[Tuple[int, int]] = []
    beside: List[Tuple[int, int]] = []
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
                    if side_by_side(ws[i], ws[j], tol):
                        if min(e1, e2) - max(s1, s2) < BUILT_AGAINST * min(e1 - s1, e2 - s2):
                            # A WALL BUILT AGAINST ANOTHER, sharing its skin: two walls; the skin is the thicker one's
                            beside.append((i, j))
                            continue
                        parent[find(j)] = find(i)
                    else:
                        shared.append((i, j))
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    for i, j in beside:
        if find(i) != find(j):
            A, B = ws[i], ws[j]
            if _common(A["_spans"], B["_spans"]) > 2 * EPS_PT:
                thin, thick = sorted((A, B), key=lambda w: w["_band"][1] - w["_band"][0])
                (s, e), (s2, e2) = thin["_band"], thick["_band"]
                _reband(thin, *((e2, e) if e > e2 else (s, s2)), ppi)

    def part_them(i, j):
        """the stretch two walls share stays in one: where it is drawn, else in the thicker"""
        A, B = ws[i], ws[j]
        both = [(max(a, c), min(b, d)) for a, b in A["_spans"] for c, d in B["_spans"] if min(b, d) - max(a, c) > EPS_PT]
        for g in both:
            da = _common([g], _union((q.a, q.b) for q in A["_ps"]))
            db = _common([g], _union((q.a, q.b) for q in B["_ps"]))
            ta, tb = A["_band"][1] - A["_band"][0], B["_band"][1] - B["_band"][0]
            keep_a = (round(da, 1), round(ta, 1), -A["_spans"][0][0]) >= (round(db, 1), round(tb, 1), -B["_spans"][0][0])
            if not take_from(B if keep_a else A, [g], ppi):
                take_from(A if keep_a else B, [g], ppi)
    out = []
    for i in range(n):
        g = groups.get(find(i))
        if g is None:
            continue
        if len(g) == 1:
            out.append(ws[i])
        elif _facing([ws[j] for j in g], tol):
            out.append(_one_wall([ws[j] for j in g], fits, ppi, space, v))
        else:
            # three bands and more, the outermost faces never opposite each other: walls end to end, the thickest first
            left = sorted(g, key=lambda j: (-(ws[j]["_band"][1] - ws[j]["_band"][0]), ws[j]["_band"][0], ws[j]["_spans"][0][0]))
            for a_, x in enumerate(left):
                for y in left[a_ + 1:]:
                    if min(ws[x]["_band"][1], ws[y]["_band"][1]) - max(ws[x]["_band"][0], ws[y]["_band"][0]) > tol:
                        cov = _union(ws[x]["_spans"])
                        if _span_len(_minus(ws[y]["_spans"], cov)) <= 2 * EPS_PT:
                            ws[y]["_gone"] = True
                        else:
                            take_from(ws[y], cov, ppi)
            out += [ws[j] for j in g if not ws[j].get("_gone")]
        groups.pop(find(i))
    alive = {id(w) for w in out}
    for i, j in shared:
        if id(ws[i]) in alive and id(ws[j]) in alive:
            part_them(i, j)
    return out


def _within(o: Dict[str, Any], sq: Tuple[float, float, float, float], tol: float) -> bool:
    """Whether every drawn piece of wall `o` lies inside the square (x0, y0, x1, y1), to `tol`."""
    x0, y0, x1, y1 = sq
    return all(r[0] >= x0 - tol and r[1] >= y0 - tol and r[2] <= x1 + tol and r[3] <= y1 + tol
               for r in (q.rect() for q in o["_ps"]))


#: a face is drawn through a square when a line at it (within FACE_AT_PT) covers this share of the square
FACE_AT_PT, FACE_SHARE = 0.75, 0.9
#: one wall is thicker than another by more than this share of the thicker (12" and 14" are as thick: the longer runs through)
THICKER_SHARE = 0.2


def faces_through(axis: str, band: Tuple[float, float], lo: float, hi: float,
                  ink: Dict[str, Sequence[Tuple[float, float, float]]]) -> int:
    """How many of a wall's two faces are drawn through lo..hi along it."""
    n = 0
    for f in band:
        got = _union((max(a, lo), min(b, hi)) for c, a, b in ink.get(axis, ())
                     if abs(c - f) <= FACE_AT_PT and min(b, hi) - max(a, lo) > EPS_PT)
        n += _span_len(got) >= FACE_SHARE * (hi - lo)
    return n


def runs_past(w: Dict[str, Any], o: Dict[str, Any]) -> bool:
    """The wall `w` runs on past the band of the wall `o` on both sides of it."""
    lo, hi = o["_band"]
    return any(a < lo - 1.0 for a, _b in w["_spans"]) and any(b > hi + 1.0 for _a, b in w["_spans"])


def thicker_across(w: Dict[str, Any], others: Sequence[Dict[str, Any]]) -> set:
    """The ids of the thicker walls (THICKER_SHARE) that cross `w`, each running on past the other on both sides."""
    t = lambda z: z["_band"][1] - z["_band"][0]                      # noqa: E731
    return {id(o) for o in others if t(o) - t(w) > THICKER_SHARE * t(o) and runs_past(w, o) and runs_past(o, w)}


def square_owner(H: Dict[str, Any], V: Dict[str, Any], ink, base: Dict[int, float],
                 across: Optional[Dict[int, set]] = None) -> Tuple[Dict[str, Any], bool]:
    """(the wall the square of a crossing, a T or a corner belongs to, is it said by the drawing). THE WALL WHOSE FACES
    ARE DRAWN THROUGH IT (2026-12-24): both its faces cross the square, or its outer face runs on past while the other's
    faces stop at its near face. As many faces of each fall to the tie: the wall that runs on past the square on both sides;
    A PARTITION IN LINE ACROSS A ROW OF ROOMS STOPS AT EACH PARTY WALL IT CROSSES (2026-12-25: `across`, thicker_across; two
    such walls or more: at a single crossing nothing tells, and a wall's printed length may run through it); else the longer,
    else the horizontal one."""
    if ink is not None:
        nh, nv = faces_through("h", H["_band"], *V["_band"], ink), faces_through("v", V["_band"], *H["_band"], ink)
        if nh != nv:
            return (H, True) if nh > nv else (V, True)

    ph, pv = runs_past(H, V), runs_past(V, H)
    if ph != pv:
        return (H, True) if ph else (V, True)
    for thin, thick in ((H, V), (V, H)) if across else ():
        if id(thick) in across.get(id(thin), ()) and len(across[id(thin)]) > 1:
            return thick, False
    return (H, False) if base.get(id(H), H["lf"]) >= base.get(id(V), V["lf"]) - 0.005 else (V, False)


def once_at_crossings(ws: List[Dict[str, Any]], ppi: float, ink) -> None:
    """EACH SQUARE WHERE TWO WALLS MEET IS COUNTED ONCE, in place: where both count it, the wall it does not belong to
    (square_owner) gives it up; where only the wrong one counts it and the owner stops at it, it moves."""
    hs = [w for w in ws if w["axis"] == "h"]
    vs = [w for w in ws if w["axis"] == "v"]
    base = {id(w): w["lf"] for w in ws}
    cover = lambda w, lo, hi: _common(w["_spans"], [(lo, hi)])      # noqa: E731
    across = {id(w): thicker_across(w, os_) for ws_, os_ in ((hs, vs), (vs, hs)) for w in ws_}
    for H in hs:
        for V in vs:
            (hs_, he_), (vs_, ve_) = H["_band"], V["_band"]
            ch, cv = cover(H, vs_, ve_), cover(V, hs_, he_)
            if ch <= EPS_PT and cv <= EPS_PT:
                continue
            fh, fv = ch / (ve_ - vs_), cv / (he_ - hs_)
            if fh > 0.05 and fv > 0.05:
                own, _said = square_owner(H, V, ink, base, across)
                if own is H:
                    take_from(V, [(hs_, he_)], ppi)
                else:
                    take_from(H, [(vs_, ve_)], ppi)
                continue
            # one counts it: does it belong to the other, which stops at it?
            has, other = (H, V) if fh > fv else (V, H)
            lo, hi = H["_band"] if other is V else V["_band"]
            if (fh if has is H else fv) < 0.95 or not any(
                    abs(a - hi) <= CORNER_TOL_IN * ppi or abs(b - lo) <= CORNER_TOL_IN * ppi for a, b in other["_spans"]):
                continue
            own, said = square_owner(H, V, ink, base, across)
            if own is not other or not said:
                continue
            hlo, hhi = (vs_, ve_) if has is H else (hs_, he_)
            if take_from(has, [(hlo, hhi)], ppi):
                had = _span_len(other["_spans"])
                other["_spans"] = _union(list(other["_spans"]) + [(lo, hi)])
                other["lf"] = round(_span_len(other["_spans"]) / ppi / 12, 2)
                other["joint_lf"] = round(max(0.0, other["lf"] - other["drawn_lf"]), 2)
                other["from_pt"], other["to_pt"] = round(other["_spans"][0][0], 1), round(other["_spans"][-1][1], 1)
                other["_corner_pt"] = other.get("_corner_pt", 0.0) + (_span_len(other["_spans"]) - had)
                other["corner_lf"] = round(other["_corner_pt"] / ppi / 12, 2)


def take_corners(ws: List[Dict[str, Any]], ppi: float, space, stubs: Sequence[Piece] = (), ink=None) -> List[Dict[str, Any]]:
    """Give each L corner square to ONE of its two walls (see CORNER_TOL_IN; whose it is: square_owner). The skins and layer lines drawn INSIDE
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
                owner = square_owner(H, V, ink, base)[0]
                other = V if owner is H else H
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
    # A CORNER NO WALL HOLDS (2026-12-24): a lining stands so near one wall of the corner that the other's inner face stops at
    # the lining. Both walls' outer faces are drawn on to the corner all the same: it is an L of the two, never in no row
    reach = SMALL_GAP_IN * ppi + EPS_PT
    for H in hs if ink is not None else ():
        for V in vs:
            if id(H) in gone or id(V) in gone:
                continue
            (hs_, he_), (vs_, ve_) = H["_band"], V["_band"]
            if _common(H["_spans"], [(vs_, ve_)]) > EPS_PT or _common(V["_spans"], [(hs_, he_)]) > EPS_PT:
                continue
            xe = next((z for sd, z in ends(H) if (vs_ - reach <= z <= vs_ + EPS_PT if sd > 0 else ve_ - EPS_PT <= z <= ve_ + reach)), None)
            ye = next((z for sd, z in ends(V) if (hs_ - reach <= z <= hs_ + EPS_PT if sd > 0 else he_ - EPS_PT <= z <= he_ + reach)), None)
            if xe is None or ye is None or not faces_through("h", H["_band"], min(xe, vs_), max(xe, ve_), ink) \
                    or not faces_through("v", V["_band"], min(ye, hs_), max(ye, he_), ink):
                continue
            blocked, inside = blockers((vs_ + ve_) / 2, (hs_ + he_) / 2, (vs_, hs_, ve_, he_), (H, V))
            if blocked:
                continue
            gone.update(id(o) for o in inside)
            owner = square_owner(H, V, ink, base)[0]
            for w, z, (lo, hi) in ((H, xe, (vs_, ve_)), (V, ye, (hs_, he_))):
                had = _span_len(w["_spans"])
                if w is owner:
                    respan(w, list(w["_spans"]) + [(min(z, lo), max(z, hi))])
                    w["_corner_pt"] = w.get("_corner_pt", 0.0) + (_span_len(w["_spans"]) - had)
                    w["corner_lf"] = round(w["_corner_pt"] / ppi / 12, 2)
                elif z < lo or z > hi:
                    respan(w, list(w["_spans"]) + [(z, lo) if z < lo else (hi, z)])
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
    return [box for box, _corners, _L in
            PSt.closed_outlines(page.drawings, lambda d: bool(STRUCT_LAYER.match(own_layer_name(d.get("layer")))), None)]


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


#: a pair of an unlisted layer this close (inches) to a counted wall's face, and thinner than LAYER_MAX_IN, is a layer of
#: that wall; a box whose longest side is under BOX_MAX_IN and under BOX_LONG times its other side is no wall (a column's
#: outline, or its two halves round the column's number; a fixture); BOX_GAP_IN: how far apart the two halves may stand
ALONG_IN, LAYER_MAX_IN = 1.0, 3.0
BOX_MAX_IN, BOX_LONG, BOX_GAP_IN = 48.0, 3.0, 18.0


def _on_walls(r: Sequence[float], walls: Sequence[Dict[str, Any]], ppi: float, crossing: bool = True) -> List[Tuple[float, float]]:
    """The stretches of the pair `r` that are a counted wall's own: inside its band (half the thinner of the two), a thin
    layer along its face, or (`crossing`) across it."""
    h = (r[2] - r[0]) >= (r[3] - r[1])
    a, b, s, e = (r[0], r[2], r[1], r[3]) if h else (r[1], r[3], r[0], r[2])
    got = []
    for w in walls:
        ws, we = w["_band"]
        if (w["axis"] == "h") == h:
            ov = min(e, we) - max(s, ws)
            if ov >= 0.5 * min(e - s, we - ws) or (ov >= -ALONG_IN * ppi and e - s <= LAYER_MAX_IN * ppi):
                got += [(max(a, x), min(b, y)) for x, y in w["_spans"] if min(b, y) > max(a, x)]
        elif crossing and min(b, we) > max(a, ws) and any(min(e, y) - max(s, x) >= 0.5 * (e - s) for x, y in w["_spans"]):
            got.append((max(a, ws), min(b, we)))
    return _union(got)


def short_box(b: Sequence[float], ppi: float) -> bool:
    """A box no longer than BOX_MAX_IN and under BOX_LONG times its other side."""
    s, l_ = sorted((b[2] - b[0], b[3] - b[1]))
    return l_ <= BOX_MAX_IN * ppi and l_ < BOX_LONG * max(s, 1e-6)


def _boxes_of(rects: Sequence[Sequence[float]], ppi: float) -> List[Tuple[List[int], Tuple[float, float, float, float]]]:
    """The pairs in groups that touch; then two groups alone that are the halves of one short box (in line, of one width,
    no farther apart than BOX_GAP_IN: a column drawn round its number): [(indices, the group's box)]."""
    n = len(rects)
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    for i in range(n):
        for j in range(i + 1, n):
            a, b = rects[i], rects[j]
            if max(a[0], b[0]) - min(a[2], b[2]) <= 1.0 and max(a[1], b[1]) - min(a[3], b[3]) <= 1.0:
                par[find(j)] = find(i)
    by: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        by[find(i)].append(i)
    out = [(ids, (min(rects[i][0] for i in ids), min(rects[i][1] for i in ids), max(rects[i][2] for i in ids),
                  max(rects[i][3] for i in ids))) for ids in by.values()]
    done, got = set(), []
    for i, (ids, a) in enumerate(out):
        if i in done:
            continue
        for j in range(i + 1, len(out)):
            b = out[j][1]
            u = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
            gx, gy = max(a[0], b[0]) - min(a[2], b[2]), max(a[1], b[1]) - min(a[3], b[3])
            if j not in done and short_box(u, ppi) and not (short_box(a, ppi) and short_box(b, ppi)) and (
                    (0 < gx <= BOX_GAP_IN * ppi and abs(a[1] - b[1]) <= 1.0 and abs(a[3] - b[3]) <= 1.0)
                    or (0 < gy <= BOX_GAP_IN * ppi and abs(a[0] - b[0]) <= 1.0 and abs(a[2] - b[2]) <= 1.0)):
                done.add(j)
                ids, a = ids + out[j][0], u
                break
        got.append((ids, a))
    return got


def inner_lines(out: Dict[str, Any], sheet, outlines: Sequence[Tuple[float, float, float, float]] = (),
                fits: Sequence[float] = ()) -> None:
    """LINES INSIDE A COUNTED WALL ARE ITS OWN (in place): each unlisted layer's pairs that lie between a counted
    wall's faces (INNER_SHARE of their length) are that wall's inner lines - one NOT COUNTED record per layer, never
    asked. So are its thin layers along a face. A short closed box (a column's outline, a fixture: BOX_MAX_IN) is no wall:
    named, never asked about; a short piece against a counted wall's end is named with its feet as not measured. The layer
    is asked by its LONG pieces alone, and not at all under UNLISTED_MIN_LF. A pair partly inside a counted wall is asked by
    the rest of it, and a pair closer than STRIP_IN, thinner than every wall of the legend (`fits`; a plan with no legend: every tagged wall counted on it), is no wall: named."""
    keep = []
    than = "any wall of the legend" if fits else "any tagged wall of the plan"
    fits = fits or [float(w["thick_in"]) for w in out["walls"] if w.get("status") == TYPED and w.get("tags") and w.get("thick_in")]
    for u in out.get("unlisted_layers") or []:
        rects = [list(r) for r in dict.fromkeys(tuple(r) for r in u.pop("all_pieces", None) or u["pieces"])]    # (a box is paired both ways)
        inner_pt, rest = 0.0, []
        lf_rest = 0.0
        slim: List[float] = []
        stubs: List[Tuple[List[float], float]] = []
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
            cov = _span_len(_on_walls(r, out["walls"], ppi))
            if cov >= INNER_SHARE * ln:
                inner_pt += ln / ppi / 12
                continue
            t_ = min(r[2] - r[0], r[3] - r[1]) / ppi
            if fits and t_ < STRIP_IN and not any(abs(t_ - f) <= LEGEND_FIT_IN for f in fits):
                slim.append(ln / ppi / 12)
                continue
            h_ = (r[2] - r[0]) >= (r[3] - r[1])
            on = _on_walls(r, out["walls"], ppi, crossing=False)
            z0, z1 = (r[0], r[2]) if h_ else (r[1], r[3])
            inner_pt += _span_len(on) / ppi / 12
            for a_, b_ in zip([z0] + [b for _a, b in on], [a for a, _b in on] + [z1]):
                if b_ - a_ <= 0.05:
                    continue
                q_ = [a_, r[1], b_, r[3]] if h_ else [r[0], a_, r[2], b_]
                if on and (b_ - a_) < t_ * ppi:
                    stubs.append((q_, (b_ - a_) / ppi / 12))
                else:
                    rest.append(q_)
                    lf_rest += (b_ - a_) / ppi / 12
        if slim:
            out["not_counted"].append({"why": (f"{len(slim)} pairs of lines on layer {u['layer']!r} ({sum(slim):.1f} LF), closer together "
                                               f"than {than} is thick - not walls"), "lf": round(sum(slim), 1), "axis": None,
                                       "thick_in": None, "rect": u["bbox"], "viewport": ", ".join(u.get("viewports") or []),
                                       "layer": u["layer"]})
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
        # WHAT IS NOT LONG IS NOT ASKED (2026-12-24): one question about columns, bicycles and wall ends had no true answer
        drop: List[int] = []
        near_wall: List[int] = []
        feet_of = {}
        for i, r in enumerate(rest):
            v = sheet.at((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
            feet_of[i] = max(r[2] - r[0], r[3] - r[1]) / v.pt_per_in / 12
        if rest:
            ppi = sheet.at((rest[0][0] + rest[0][2]) / 2, (rest[0][1] + rest[0][3]) / 2).pt_per_in
            wboxes = [b for w in out["walls"] for b in _wall_boxes(w)]
            for ids, bx in _boxes_of(rest, ppi):
                if not short_box(bx, ppi):
                    ids = [i for i in ids if _aspect(rest[i]) < BOX_LONG and feet_of[i] * 12 <= BOX_MAX_IN
                           and any(_overlaps(rest[i], q, -1.5) for q in wboxes)]     # a stub at a counted wall's end
                    near_wall += ids
                elif any(_overlaps(bx, q, -1.5) for q in wboxes):
                    near_wall += ids
                else:
                    drop += ids
        for ids, dest in ((drop, "not_counted"), (near_wall, "not_measured")):
            at_end = stubs if dest == "not_measured" else []
            if not ids and not at_end:
                continue
            ft_ = round(sum(feet_of[i] for i in ids) + sum(f for _q, f in at_end), 1)
            if dest == "not_counted":
                out[dest].append({"why": (f"boxes: {len(ids)} short closed pairs of layer {u['layer']!r} ({ft_:g} LF) are as "
                                          f"long as they are wide (columns, fixtures) - not walls"), "lf": ft_, "axis": None,
                                  "thick_in": None, "rect": u["bbox"], "viewport": ", ".join(u.get("viewports") or []),
                                  "layer": u["layer"]})
            else:
                out[dest].append({"what": "short pieces on another layer", "lf": ft_, "n": len(ids) + len(at_end),
                                  "why": (f"short pieces at the ends of counted walls, drawn on layer {u['layer']!r}, which is "
                                          f"not a wall layer by name: not in those walls' length"),
                                  "places": [[round(z, 1) for z in q] for q in [rest[i] for i in ids] + [q for q, _f in at_end]][:UNLISTED_KEEP],
                                  "viewport": (u.get("viewports") or [""])[0]})
        gone = set(drop) | set(near_wall)
        rest = [r for i, r in enumerate(rest) if i not in gone]
        lf_rest -= sum(feet_of[i] for i in gone)
        if lf_rest < UNLISTED_MIN_LF:
            if rest:
                out["not_counted"].append({"why": (f"lines on layer {u['layer']!r} drawn as two faces ({lf_rest:.1f} LF), not a "
                                                   f"wall layer by name: too few to ask about, not counted"),
                                           "lf": round(lf_rest, 1), "axis": None, "thick_in": None, "rect": u["bbox"],
                                           "viewport": ", ".join(u.get("viewports") or []), "layer": u["layer"]})
            continue
        if inner_pt > 0 or gone or slim:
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


def dash_pairs(rects: Sequence[List[float]], lines: Dict[str, Sequence[Tuple[float, float, float]]]
               ) -> Dict[Tuple[float, ...], List[List[float]]]:
    """{one pair: the short pairs in it}: DASH_MIN_STROKES or more pairs in one line at DASH_GAP_PT are the dashes of one
    dashed pair of lines. A pair with a stroke across at an end is a closed box (a column of a row of columns), no dash."""
    ends = {ax: {(round(c), round(z)) for c, a, b in ls for z in (a, b)} for ax, ls in lines.items()}

    def boxed(r: Sequence[float], h: bool) -> bool:
        a, b, s, e = (r[0], r[2], r[1], r[3]) if h else (r[1], r[3], r[0], r[2])
        return any((round(x) + i, round(y) + j) in ends.get("v" if h else "h", ())
                   for x in (a, b) for y in (s, e) for i in (-1, 0, 1) for j in (-1, 0, 1))
    got: Dict[Tuple[float, ...], List[List[float]]] = {}
    for h in (True, False):
        rows: Dict[Tuple[float, float], List[List[float]]] = defaultdict(list)
        for r in rects:
            if ((r[2] - r[0]) >= (r[3] - r[1])) == h or max(r[2] - r[0], r[3] - r[1]) <= DASH_MAX_PT:
                rows[(r[1], r[3]) if h else (r[0], r[2])].append(r)
        i = 0 if h else 1
        for row in rows.values():
            run: List[List[float]] = []
            for r in sorted(row, key=lambda q: q[i]) + [None]:
                if r is not None and (r[i + 2] - r[i] > DASH_MAX_PT or boxed(r, h)):
                    continue
                if r is not None and run and DASH_GAP_PT[0] <= r[i] - run[-1][i + 2] <= DASH_GAP_PT[1]:
                    run.append(r)
                    continue
                if len(run) >= DASH_MIN_STROKES:
                    got[tuple([*run[0][:2], *run[-1][2:]])] = run
                run = [r] if r is not None else []
    return got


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
        joined = dash_pairs(rects, lines)
        for r in joined:
            lf += (max(r[2] - r[0], r[3] - r[1]) - sum(max(q[2] - q[0], q[3] - q[1]) for q in joined[r])) / sheet.at(
                (r[0] + r[2]) / 2, (r[1] + r[3]) / 2).pt_per_in / 12.0
        inside = {id(q) for qs in joined.values() for q in qs}
        rects = [q for q in rects if id(q) not in inside] + [list(r) for r in joined]
        out.append({"layer": name, "paired_lf": round(lf, 1),
                    "bbox": [min(r[0] for r in rects), min(r[1] for r in rects),
                             max(r[2] for r in rects), max(r[3] for r in rects)],
                    "pieces": sorted(rects, key=lambda r: -((r[2] - r[0]) + (r[3] - r[1])))[:UNLISTED_KEEP],
                    **({"all_pieces": rects} if keep_all else {}),
                    "n_pieces": len(rects), "viewports": titles})
    out.sort(key=lambda u: -u["paired_lf"])
    return out


#: a layer named for what stands below the cut (under a stair, under a beam): skipped as no wall layer, but a partition of a closet
#: under the stairs is drawn on it, and its door on this plan opens in it
BELOW_WORDS = frozenset({"BELOW", "BLW"})


def walls_below(page, sheet, doors: Sequence[Tuple[float, float, float, float]], walls: Sequence[Dict[str, Any]],
                fits: Sequence[float] = ()) -> List[Dict[str, Any]]:
    """[not_measured entries]: the pairs of lines a wall's thickness apart on a layer named for what is below, that one of this
    plan's doors stands in line with (2026-12-24). Whether they are partitions of this floor or an edge under it is not drawn: named
    with their feet, never silent."""
    from lib.plan_space_layers import _WORDS
    lines: Dict[Tuple[str, int], Dict[str, list]] = {}
    for d in page.drawings:
        name = own_layer_name(d.get("layer"))
        if not name or is_removal_layer(d.get("layer")) or role_of(d.get("layer")) is not None \
                or not any(w.upper() in BELOW_WORDS for w in _WORDS.findall(name)):
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            v = sheet.at((x1 + x2) / 2, (y1 + y2) / 2)
            if v is None or not v.verified or not v.pt_per_in:
                continue
            acc = lines.setdefault((name, sheet.viewports.index(v)), {"h": [], "v": []})
            if abs(x2 - x1) < 0.1 and abs(y2 - y1) > 0:
                acc["v"].append((x1, min(y1, y2), max(y1, y2)))
            elif abs(y2 - y1) < 0.1 and abs(x2 - x1) > 0:
                acc["h"].append((y1, min(x1, x2), max(x1, x2)))
    out = []
    for (name, k), ls in sorted(lines.items()):
        v = sheet.viewports[k]
        ppi = v.pt_per_in
        got = []
        for ax in ("h", "v"):
            for s, e, a, b in bands(ls[ax], ppi, UNLISTED_MAX_T_IN, fits=fits):
                t = (e - s) / ppi
                if t < STRIP_IN or b - a < e - s or (fits and not any(abs(t - f) <= LEGEND_FIT_IN for f in fits)):
                    continue
                r = (a, s, b, e) if ax == "h" else (s, a, e, b)
                near = (LAYER_GAP_IN + 3.0) * ppi
                lined = any(min(abs(z1 - a), abs(z0 - b)) <= near and min(w1, e) - max(w0, s) >= -0.5 * ppi        # (a leaf swung open stands on the wall's face)
                            for q in doors for z0, z1, w0, w1 in [(q[0], q[2], q[1], q[3]) if ax == "h" else (q[1], q[3], q[0], q[2])])
                if lined and not any(_overlaps(r, q, 0.5) for w in walls for q in w.get("pieces") or ()):
                    got.append(([round(z, 1) for z in r], (b - a) / ppi / 12))
        if got:
            out.append({"what": "drawn on a layer of things below", "n": len(got), "lf": round(sum(f for _r, f in got), 2),
                        "places": [r for r, _f in got], "viewport": v.title,
                        "why": f"two lines a wall's thickness apart, in line with a door of this plan, on layer {name!r}, which is named for "
                               "what is below the cut (a closet under the stairs is drawn so): whether it is a wall of this floor is not "
                               "drawn, so it is not measured as one"})
    return out


def _wall_boxes(w: Dict[str, Any]) -> List[Tuple[float, float, float, float]]:
    """A wall's counted stretches and the openings in it, as boxes."""
    s, e = w["_band"]
    return [(a, s, b, e) if w["axis"] == "h" else (s, a, e, b) for a, b in list(w["_spans"]) + list(w.get("_open") or [])]


#: a rail's note in full: its height, what it is made of, and the word itself - nothing else ("CHAIR RAIL" is no edge)
RAIL_WORD = re.compile(r"^(?:RAIL|RAILS|RAILING|RAILINGS|GUARD|GUARDS|GUARDRAIL|GUARDRAILS|PARAPET|PARAPETS)$")
RAIL_SAYS = frozenset({"WI", "IRON", "WROUGHT", "METAL", "MTL", "STEEL", "STL", "GLASS", "ALUM", "ALUMINUM", "HIGH", "H", "TALL", "MIN",
                       "NEW", "BALCONY", "TERRACE"})
#: a rail's note is written along its line: no farther off than this many of its letter heights
RAIL_NOTE_H = 1.5
#: ... and an edge is closed by the wall behind it: over this share of its length, in one plane
EDGE_BACKED = 0.6


def rail_notes(page) -> List[Tuple[Tuple[float, float, float, float], str]]:
    """[(its box, the way it reads)]: every note of the plan that names a rail, a guard or a parapet and nothing else."""
    boxes = [b for b in getattr(page, "directed_word_boxes", None) or () if len(b) >= 6]
    out = []
    for i, b in enumerate(boxes):
        if not RAIL_WORD.match(_norm_word(b[0])) or _frame(b) is None:
            continue
        line, _block, _h = _note_head(boxes, i)
        words = [_norm_word(x[0]).replace(".", "") for x in line]
        if all(RAIL_WORD.match(w) or w in RAIL_SAYS or height_in(w) is not None for w in words if w):
            out.append(((min(x[1] for x in line), min(x[2] for x in line), max(x[3] for x in line), max(x[4] for x in line)),
                        "h" if b[5] == "ltr" else "v"))
    return out


def balcony_edges(lines_: Sequence[Tuple[str, float, float, float]], solid: Sequence[Tuple[float, float, float, float]],
                  openings: Sequence[Tuple[float, float, float, float]], notes: Sequence[Tuple[Sequence[float], str]],
                  ppi: float) -> List[int]:
    """THE EDGE OF A BALCONY OR A TERRACE IS NO WALL (2026-12-24): the indexes of the single lines that
      a rail's, a guard's or a parapet's note is written along, with every line that meets it; or
      close an outline OUTSIDE the building with its outer face: the lines meet end to end around a corner, both ends of the
      chain stop on the face of a counted wall that runs on, nothing of the building stands beyond any of them, and behind the
      longest one, in the plane the chain stops at, a wall (or a door or window in it) stands over EDGE_BACKED of its length.
    A line inside the building, or one that takes the place of its outer wall, is none; one straight line between two walls
    may be either, so only a note names it."""
    tol = 3.0
    boxes = [tuple(b) for b in list(solid) + list(openings)]
    ends = [((a, c), (b, c)) if ax == "h" else ((c, a), (c, b)) for ax, c, a, b in lines_]
    on = lambda p, i: (abs(p[1] - lines_[i][1]) if lines_[i][0] == "h" else abs(p[0] - lines_[i][1])) <= tol and (       # noqa: E731
        lines_[i][2] - tol <= (p[0] if lines_[i][0] == "h" else p[1]) <= lines_[i][3] + tol)
    head = list(range(len(lines_)))

    def root(i):
        while head[i] != i:
            i = head[i]
        return i
    for i in range(len(lines_)):
        for j in range(i):
            if any(on(p, j) for p in ends[i]) or any(on(p, i) for p in ends[j]):
                head[root(i)] = root(j)
    chains: Dict[int, List[int]] = defaultdict(list)
    for i in range(len(lines_)):
        chains[root(i)].append(i)

    def ray(ax, c, at, way):
        """How far from the line, on side `way`, the building begins at `at` along it; None: never."""
        k = 1 if ax == "h" else 0
        got = [((b[k] - c) if way > 0 else (c - b[k + 2])) for b in boxes if b[1 - k] < at < b[3 - k]
               and ((b[k + 2] > c + tol) if way > 0 else (b[k] < c - tol))]
        return min(got) if got else None

    def noted(i):
        ax, c, a, b = lines_[i]
        k = 0 if ax == "h" else 1
        for bb, way in notes:
            h = bb[3 - k] - bb[1 - k]
            gap = max(bb[1 - k] - c, c - bb[3 - k], 0.0)
            if way == ax and gap <= RAIL_NOTE_H * h and a - tol <= (bb[k] + bb[k + 2]) / 2 <= b + tol:
                return True
        return False

    def on_a_face(i, p):
        """The end `p` of line `i` stops on the long side of a counted wall that runs on past it to at least one side by
        more than its thickness, and is not that wall's own end."""
        k = 0 if lines_[i][0] == "h" else 1                         # the line's own direction
        for b in solid:
            t, lg = b[k + 2] - b[k], b[3 - k] - b[1 - k]            # the wall's extent along the line, and across it
            if lg > t and min(abs(p[k] - b[k]), abs(p[k] - b[k + 2])) <= tol and b[1 - k] - tol <= p[1 - k] <= b[3 - k] + tol and (
                    max(p[1 - k] - b[1 - k], b[3 - k] - p[1 - k]) > t):
                return True
        return False

    out: List[int] = []
    for ix in chains.values():
        if any(noted(i) for i in ix):
            out += ix
            continue
        free = [(i, p) for i in ix for p in ends[i] if not any(on(p, j) for j in ix if j != i)]
        if len(free) != 2 or not all(on_a_face(i, p) for i, p in free):
            continue
        ok = True
        for i in ix:
            ax, c, a, b = lines_[i]
            ats = [a + (b - a) * (n + 0.5) / 12 for n in range(12)]
            sides = {w: [ray(ax, c, z, w) for z in ats] for w in (1, -1)}
            if not any(all(x is None for x in s) for s in sides.values()):
                ok = False                                          # the building stands on both sides of it
                break
        if not ok:
            continue
        ax, c, a, b = lines_[max(ix, key=lambda i: lines_[i][3] - lines_[i][2])]
        ats = [a + (b - a) * (n + 0.5) / 24 for n in range(24)]
        deep = [p[1 if ax == "h" else 0] - c for _i, p in free]
        for d in deep:
            if abs(d) > tol and sum(1 for z in ats for x in (ray(ax, c, z, 1 if d > 0 else -1),)
                                    if x is not None and abs(x - abs(d)) <= tol) >= EDGE_BACKED * 24:
                out += ix
                break
    return sorted(out)


#: two lines of a glass partition stand at least this far apart: closer, they are one pane drawn twice
PANE_IN = 0.75
#: ... and a pair no longer than the first and no thicker than the second is a glass door's leaf drawn open: a door, counted with them
LEAF_LONG_IN, LEAF_THICK_IN = 48.0, 2.5


def in_a_wall(b: Sequence[float], walls: Sequence[Tuple[float, float, float, float]], tol: float) -> bool:
    """The opening's box `b` stands in a wall: a counted wall of its own direction ends at one of its ends, in its band."""
    ax = 0 if b[2] - b[0] >= b[3] - b[1] else 1
    return any(min(w[3 - ax], b[3 - ax]) - max(w[1 - ax], b[1 - ax]) > 0.5 * min(b[3 - ax] - b[1 - ax], w[3 - ax] - w[1 - ax])
               and w[ax + 2] - w[ax] >= w[3 - ax] - w[1 - ax]
               and w[ax] <= b[ax + 2] + tol and w[ax + 2] >= b[ax] - tol for w in walls)


def glazed_partitions(glass: Dict[str, Sequence[Tuple[float, float, float]]], covers: Sequence[Tuple[float, float, float, float]],
                      v, ppi: float, max_t_in: float) -> List[Tuple[float, Tuple[float, float, float, float]]]:
    """GLASS IS NAMED TOO (2026-12-24): [(feet, box)] for each run of two or more parallel lines on a glass layer, no farther
    apart than a wall is thick, that lies in no counted wall and no opening (`covers`). Each once, whatever it is drawn of."""
    out: List[Tuple[float, Tuple[float, float, float, float]]] = []
    bb = getattr(v, "drawing_bbox", None)
    for ax in ("h", "v"):
        by: Dict[float, List[Tuple[float, float]]] = defaultdict(list)
        for c, a, b in glass[ax]:
            x, y = ((a + b) / 2, c) if ax == "h" else (c, (a + b) / 2)
            if bb is None or (bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3]):
                by[round(c, 1)].append((a, b))
        ls = sorted(((c, a, b) for c, sp in by.items() for a, b in _union(sp) if b - a >= UNREAD_MIN_IN * ppi),
                    key=lambda z: (z[1] - z[2], z))
        used = set()
        for i, (c, a, b) in enumerate(ls):
            if i in used:
                continue
            near = [j for j, z in enumerate(ls) if j != i and j not in used and abs(z[0] - c) <= max_t_in * ppi
                    and min(z[2], b) - max(z[1], a) > 0.5 * (z[2] - z[1])]
            if not any(abs(ls[j][0] - c) >= PANE_IN * ppi for j in near):
                continue
            used |= {i, *near}
            cs = [c] + [ls[j][0] for j in near]
            r = (a, min(cs), b, max(cs)) if ax == "h" else (min(cs), a, max(cs), b)
            if b - a <= LEAF_LONG_IN * ppi and max(cs) - min(cs) <= LEAF_THICK_IN * ppi:
                continue
            if any(_overlaps(r, z, 0.5) and _common_share(r, z) > 0.5 for z in covers):
                continue
            left = _minus([(a, b)], _union(((z[0], z[2]) if ax == "h" else (z[1], z[3])) for z in covers if _overlaps(r, z, 0.5)))
            for x, y in left:
                if y - x >= UNREAD_MIN_IN * ppi:
                    q = (x, r[1], y, r[3]) if ax == "h" else (r[0], x, r[2], y)
                    if not any(_overlaps(q, z, 0.5) for _f, z in out):
                        out.append(((y - x) / ppi / 12, q))
    return out


def _common_share(r: Sequence[float], z: Sequence[float]) -> float:
    """The share of box `r` that box `z` covers."""
    got = max(0.0, min(r[2], z[2]) - max(r[0], z[0])) * max(0.0, min(r[3], z[3]) - max(r[1], z[1]))
    return got / max((r[2] - r[0]) * (r[3] - r[1]), 1e-9)


def _not_measured(walls: Sequence[Dict[str, Any]], short: Sequence[Piece], aside: Dict[str, List[Dict[str, Any]]],
                  ink: Dict[str, Sequence[Tuple[float, float, float]]], boxes: Sequence[Tuple[float, float, float, float]],
                  openings: Sequence[tuple], flights: Sequence[Dict[str, Any]], ppi: float, v,
                  dashed: Dict[str, Iterable[Tuple[float, float, float]]],
                  unproven: Sequence[Tuple[float, float, float, float]] = (),
                  set_aside: Sequence[Tuple[float, Tuple[float, float, float, float]]] = (),
                  notes: Sequence[Tuple[Sequence[float], str]] = (), glazed: Sequence[tuple] = ()) -> List[Dict[str, Any]]:
    """EVERY LINE ON THE WALL LAYERS ENDS SOMEWHERE (2026-12-24): what is in no counted wall is named with its feet and
    why, one entry per reason: {"what", "why", "lf", "n", "places", "viewport"}."""
    solid = [b for w in walls for b in _wall_boxes(w)]
    out = []

    def share(r):
        area = max((r[2] - r[0]) * (r[3] - r[1]), 1e-9)
        got = 0.0
        for b in solid:
            got += max(0.0, min(r[2], b[2]) - max(r[0], b[0])) * max(0.0, min(r[3], b[3]) - max(r[1], b[1]))
        return got / area

    def say(what, why, items):
        """items: [(feet, box)]"""
        if items:
            out.append({"what": what, "why": why, "lf": round(sum(f for f, _r in items), 2), "n": len(items),
                        "places": [[round(z, 1) for z in r] for _f, r in items], "viewport": v.title})
    # the short pieces outside every wall, each box once (it may read both ways: along its length)
    left: List[Tuple[float, Tuple[float, float, float, float]]] = []
    stair: List[Tuple[float, Tuple[float, float, float, float]]] = []
    for q in sorted(short, key=lambda q: (-q.length, q.rect())):
        r = q.rect()
        if share(r) > 0.5 or any(_inside(r, b, 1.0) for b in boxes) or any(
                _inside(r, z, 1.0) or _inside(z, r, 1.0) for _f, z in left + stair):
            continue
        on = any(f["rect"][0] - 2 <= (r[0] + r[2]) / 2 <= f["rect"][2] + 2 and f["rect"][1] - 2 <= (r[1] + r[3]) / 2 <= f["rect"][3] + 2
                 for f in flights)
        (stair if on else left).append((q.length / ppi / 12, r))
    say("box in line with a wall", "a closed box as thick as the wall it is in line with, and no door or window drawn between "
        "them: a pier of it or a column, not in any figure", list(set_aside))
    say("short pieces", "shorter than the wall is thick, not in line with a wall they touch: not in any figure", left)
    say("stair lines", "short pairs of lines inside a stair (its treads): not walls", stair)
    box, line, front, wrap = [], [], [], []
    for ax in ("h", "v"):
        for g in aside[ax]:
            r = (g["a"], g["s"], g["b"], g["e"]) if ax == "h" else (g["s"], g["a"], g["e"], g["b"])
            if share(r) > 0.3 or any(_inside(r, b, 1.0) for b in boxes) or g["b"] - g["a"] < UNREAD_MIN_IN * ppi:
                continue
            {"box": box, "furring": front, "wrap": wrap}.get(g["kind"], line).append(((g["b"] - g["a"]) / ppi / 12, r))
    say("boxes against a wall", "a box closed at both ends drawn against a wall (a shelf, a ledge, a tub's end): not "
        "counted as a wall", box)
    say("lines beside a wall", "a line drawn beside a counted wall, not as far off as any wall of the legend is thick: "
        "not counted as a second wall", line)
    say("furring in front of a wall", "a line drawn in front of a counted wall whose own face runs on behind it: furring or a "
        "lining, not counted as part of the wall's thickness or as a second wall", front)
    say("a column's wrap", "the boards around a column that stands in a counted wall: not counted as a second wall", wrap)
    covers = solid + list(boxes) + [r for _f, r in left + stair + box + line + front + wrap] + [tuple(b) for b in openings]
    lines_ = unread_lines(ink, covers, ppi)
    say("dashed lines", "a dashed line on the wall layer, a legend wall's thickness from no wall: not a wall",
        [((b - a) / ppi / 12, (a, c, b, c) if ax == "h" else (c, a, c, b)) for ax, c, a, b in lines_
         if any(abs(d[0] - c) <= 0.2 and d[1] - 1.0 <= a and b <= d[2] + 1.0 for d in dashed[ax])])
    lines_ = [(ax, c, a, b) for ax, c, a, b in lines_
              if not any(abs(d[0] - c) <= 0.2 and d[1] - 1.0 <= a and b <= d[2] + 1.0 for d in dashed[ax])]
    # a wall's own gap with one face running over it, and no door, window, column or wall in it
    over = []
    for r in unproven:
        ax = "h" if r[2] - r[0] >= r[3] - r[1] else "v"
        g0, g1, s, e = (r[0], r[2], r[1], r[3]) if ax == "h" else (r[1], r[3], r[0], r[2])
        mine = [ln for ln in lines_ if ln[0] == ax and s - 1.0 <= ln[1] <= e + 1.0 and min(ln[3], g1) - max(ln[2], g0) > 0.5 * (g1 - g0)]
        if mine:
            over.append(((g1 - g0) / ppi / 12, r))
            lines_ = [ln for ln in lines_ if ln not in mine]
    say("one face over a gap", "only one face of the wall is drawn over this stretch, with no door or window: an opening or "
        "wall, not added to the wall's type", over)
    edge = set(balcony_edges(lines_, solid + [tuple(b) for b in boxes], [tuple(b) for b in openings], notes, ppi))
    say("balcony or terrace edge", "a single line outside the building's outer wall, or one a rail's note is written along: a "
        "rail or a slab edge, not a wall",
        [((b - a) / ppi / 12, (a, c, b, c) if ax == "h" else (c, a, c, b)) for i, (ax, c, a, b) in enumerate(lines_) if i in edge])
    lines_ = [ln for i, ln in enumerate(lines_) if i not in edge]
    say("glazed partition or storefront", "lines drawn on a glass layer, in no counted wall and no wall's window: a glazed partition, a "
        "storefront or a window whose wall is not measured, not framing or sheetrock", list(glazed))
    say("one face only", "a line on the wall layer with no second face within a wall's thickness: its wall, if it is one, "
        "is not measured", [((b - a) / ppi / 12, (a, c, b, c) if ax == "h" else (c, a, c, b)) for ax, c, a, b in lines_])
    return out


def _inside(r, b, tol: float) -> bool:
    return r[0] >= b[0] - tol and r[1] >= b[1] - tol and r[2] <= b[2] + tol and r[3] <= b[3] + tol


def floor_walls(page, *, scale_sheet=None, space=None, widest_door_in: Optional[float] = None,
                legend_thickest_in: Optional[float] = None, wall_layers: Iterable[str] = (),
                not_wall_layers: Iterable[str] = (), set_legend: Optional[Tuple[float, str]] = None,
                legend_thicknesses: Optional[Sequence[float]] = None,
                legend_tags: Optional[Dict[str, Optional[float]]] = None) -> Dict[str, Any]:
    """_read_floor's answer, and A YES ONLY ADDS (2026-12-24): the layers a person said draw walls (`wall_layers`) never
    change how the drawing's own wall layers are read. Those are read first, without them; then the answered layers are
    read alone, and what they draw is added only where no counted wall stands. No wall already counted is paired again,
    made thinner, split or untyped by the answer."""
    kw = dict(scale_sheet=scale_sheet, space=space, widest_door_in=widest_door_in, legend_thickest_in=legend_thickest_in,
              set_legend=set_legend, legend_thicknesses=legend_thicknesses, legend_tags=legend_tags)
    told = _upper_set(wall_layers)
    more = sorted({own_layer_name(d.get("layer")) for d in page.drawings
                   if own_layer_name(d.get("layer")).upper() in told and not is_wall_layer(d.get("layer"))}) if told else []
    if not more:
        return _read_floor(page, wall_layers=wall_layers, not_wall_layers=not_wall_layers, **kw)
    base = _read_floor(page, not_wall_layers=not_wall_layers, **kw)
    if not base["walls"] or base.get("source") == "unlayered":
        return _read_floor(page, wall_layers=wall_layers, not_wall_layers=not_wall_layers, **kw)
    if kw.get("scale_sheet") is None:
        from lib import plan_scale
        kw["scale_sheet"] = plan_scale.read_sheet(page)
    add_answered(base, _read_floor(page, wall_layers=more, not_wall_layers=not_wall_layers, only_answered=True, **kw),
                 kw["scale_sheet"], ", ".join(more))
    # (answered: no longer asked)
    left = [u for u in base.pop("unlisted_layers", ()) if u["layer"].upper() not in told]
    if left:
        base["unlisted_layers"] = left
    return base


def add_answered(base: Dict[str, Any], more: Dict[str, Any], sheet, layers: str) -> None:
    """What `more` (the answered layers, read alone) draws where no wall of `base` stands is added to `base` (in place);
    the rest is those walls' own lines, named with its feet."""
    def ppi_at(q):
        v = sheet.at((q[0] + q[2]) / 2, (q[1] + q[3]) / 2)
        return getattr(v, "pt_per_in", None) if v is not None else None
    # (a wall's whole run, its doorways too: lines across a counted wall's door are no wall of their own)
    have = [b for w in base["walls"] for b in (w["pieces"] if w.get("quads") else [_box(w["pieces"])])]
    named = {(t["text"], t["x"], t["y"]) for t in base["tags"]} - {(u["text"], u["x"], u["y"]) for u in base["unattached"]}
    held = {t for t, _x, _y in named}
    inner: Dict[str, List[float]] = defaultdict(list)
    scraps: Dict[str, List[Tuple[float, List[float]]]] = defaultdict(list)
    reached = set()
    for w in more["walls"]:
        k = 0 if w["axis"] == "h" else 1
        keep, gone = [], 0.0
        for q in w["pieces"]:
            spans = [(q[k], q[k + 2])]
            for b in have:
                if min(q[3 - k], b[3 - k]) - max(q[1 - k], b[1 - k]) <= 0.5:
                    continue
                spans = [(p, r) for a, z in spans for p, r in ((a, min(z, b[k])), (max(a, b[k + 2]), z)) if r - p > 0.05]
            left = sum(z - a for a, z in spans)
            gone += (q[k + 2] - q[k]) - left
            for a, z in spans:
                r = list(q)
                r[k], r[k + 2] = round(a, 1), round(z, 1)
                keep.append(r)
        ppi = ppi_at(w["pieces"][0])
        if not ppi:
            continue
        if gone > 0.5:
            inner[w.get("viewport")].append(gone / ppi / 12)
            # (what is left at a counted wall's end is a wall only when it is longer than thick, and a foot at least)
            thick = max(min(q[3 - k] - q[1 - k] for q in w["pieces"]), 12.0 * ppi)
            for r in [r for r in keep if r[k + 2] - r[k] < thick]:
                scraps[w.get("viewport")].append(((r[k + 2] - r[k]) / ppi / 12, r))
                keep.remove(r)
            if not keep:
                continue
            if w.get("quads"):
                scraps[w.get("viewport")] += [((r[k + 2] - r[k]) / ppi / 12, r) for r in keep]
                continue
            lf = round(sum(r[k + 2] - r[k] for r in keep) / ppi / 12, 2)
            w.update(pieces=keep, lf=lf, drawn_lf=lf, joint_lf=0.0, opening_lf=0.0, from_pt=min(r[k] for r in keep),
                     to_pt=max(r[k + 2] for r in keep), **({"window_lf": 0.0} if w.get("window_lf") else {}))
        reached |= {t for t in w.get("tags") or ()}
        w["why"] = (w["why"] + "; " if w.get("why") else "") + f"drawn on layer {layers}, which a person said draws walls"
        base["walls"].append(w)
    # a tag that names a wall of these layers alone is no longer a tag that names none
    base["unattached"] = [u for u in base["unattached"] if not (u["text"] in reached and u["text"] not in held and not any(
        (u["text"], u["x"], u["y"]) == (m["text"], m["x"], m["y"]) for m in more["unattached"]))]
    # (the read without the answer named the layer's lines inside counted walls: the same lines, said once)
    mine = _upper_set(layers.split(", "))
    was = [n for n in base["not_counted"] if str(n.get("layer") or "").upper() in mine and str(n["why"]).startswith("inner lines")]
    for vp in sorted({n.get("viewport") for n in was} | set(inner), key=str):
        lf = max(sum(inner.get(vp, ())), sum(n["lf"] for n in was if n.get("viewport") == vp))
        base["not_counted"] = [n for n in base["not_counted"] if not (any(n is x for x in was) and n.get("viewport") == vp)]
        base["not_counted"].append({"why": f"{lf:.1f} LF of layer {layers} lie on walls already counted: those walls' own "
                                           f"lines, not counted again", "lf": round(lf, 1), "axis": None, "thick_in": None,
                                    "rect": None, "viewport": vp, "layer": layers})
    for vp, ss in scraps.items():
        base["not_measured"].append({"what": "short pieces on another layer", "lf": round(sum(f for f, _r in ss), 2), "n": len(ss),
                                     "why": f"short ends of layer {layers}'s lines beside counted walls: not in any figure",
                                     "places": [[round(z, 1) for z in r] for _f, r in ss], "viewport": vp})
    # (the answered layer's single lines are not walls' faces by its name: said once, never as a wall not measured)
    for m in more.get("not_measured") or ():
        base["not_measured" if m["what"] in ("short pieces", "drawn curved or at an angle") else "not_counted"].append(
            m if m["what"] in ("short pieces", "drawn curved or at an angle") else
            {"why": f"layer {layers}: {m['why']}", "lf": m["lf"], "axis": None, "thick_in": None, "rect": None,
             "viewport": m["viewport"], "layer": layers})
    by: Counter = Counter()
    tot = {UNTYPED: 0.0, AMBIGUOUS: 0.0, PARAPET: 0.0}
    for i, w in enumerate(base["walls"], 1):
        w["id"] = i
        if w["status"] == TYPED:
            by[w["type"]] += w["lf"]
        elif w["status"] in tot:
            tot[w["status"]] += w["lf"]
    base["by_type"] = {k: round(by[k], 2) for k in sorted(by)}
    base["untyped_lf"], base["ambiguous_lf"], base["parapet_lf"] = (round(tot[s], 2) for s in (UNTYPED, AMBIGUOUS, PARAPET))
    base["figures"] = figures(base["by_type"], base["untyped_lf"], base["ambiguous_lf"])


def off_the_plan(out: Dict[str, Any]) -> List[Tuple[str, Optional[str], List[float]]]:
    """A PLACE IS WHERE THE INK IS (2026-12-25): [(what the row is, its drawing, the place)] of every place of any row - a wall's
    pieces, what is named with its feet, what is not counted - that touches no part of the drawing it was read from."""
    at: Dict[Any, List[Sequence[float]]] = defaultdict(list)
    for v in out.get("viewports") or ():
        if v.get("bbox"):
            at[v.get("title")].append(v["bbox"])
    got = []
    for what, title, places in [("wall", w.get("viewport"), w.get("pieces")) for w in out.get("walls") or ()] + [
            (str(m.get("what")), m.get("viewport"), m.get("places")) for m in out.get("not_measured") or ()] + [
            ("not counted", n.get("viewport"), [n["rect"]] if n.get("rect") else ()) for n in out.get("not_counted") or ()]:
        got += [(what, title, list(q)) for q in places or () if at.get(title) and not any(
            min(q[2], b[2]) >= max(q[0], b[0]) - 1.0 and min(q[3], b[3]) >= max(q[1], b[1]) - 1.0 for b in at[title])]
    return got


def only_on_the_plan(out: Dict[str, Any]) -> None:
    """Nobody is sent to a place off the plan: such a place leaves its row, which keeps its feet and says so."""
    off = off_the_plan(out)
    for m in out.get("not_measured") or () if off else ():
        bad = [q for w, t, q in off if (w, t) == (str(m.get("what")), m.get("viewport"))]
        keep = [q for q in m.get("places") or () if list(q) not in bad]
        if len(keep) < len(m.get("places") or ()):
            m["why"] = f"{m.get('why')} ({len(m['places']) - len(keep)} of its places could not be shown)"
            m["places"] = keep


def leave_a_row(out: Dict[str, Any], sheet) -> None:
    """EVERY DRAWING READ LEAVES A ROW (2026-12-24, in place): one whose scale verified and that holds no wall, no line
    named and no question is refused by name with why, so an empty floor is never a quiet zero."""
    def inside(q, b):
        return q and _in_box((q[0] + q[2]) / 2, (q[1] + q[3]) / 2, b)
    for v in sheet.viewports:
        b = getattr(v, "drawing_bbox", None)
        if not (v.verified and v.pt_per_in and b):
            continue
        if any(inside(q, b) for w in out["walls"] for q in w["pieces"][:1]) \
                or any(inside(q, b) for m in out["not_measured"] for q in m["places"][:1]) \
                or any(inside(u.get("bbox"), b) for u in out.get("unlisted_layers") or ()) \
                or any(inside(r["bbox"], b) for r in out["refused_viewports"]):
            continue
        ink = next((x["wall_line_paper_pt"] for x in out["viewports"] if x.get("bbox") == [round(z, 1) for z in b]), 0.0)
        if ink or any(_in_box(t["x"], t["y"], b) for t in out["tags"]):
            out["refused_viewports"].append({
                "title": v.title, "bbox": [round(float(z), 1) for z in b], "wall_line_paper_pt": ink,
                "why": "no wall could be read in this drawing: " + ("the lines on its wall layer do not pair into walls" if ink
                                                                   else "it carries wall-type tags and nothing is drawn on a wall layer")})
        else:
            out["not_counted"].append({"why": "nothing is drawn on a wall layer in this drawing", "lf": 0.0, "axis": None,
                                       "thick_in": None, "rect": [round(float(z), 1) for z in b], "viewport": v.title})


def _read_floor(page, *, scale_sheet=None, space=None, widest_door_in: Optional[float] = None,
                legend_thickest_in: Optional[float] = None, wall_layers: Iterable[str] = (),
                not_wall_layers: Iterable[str] = (), set_legend: Optional[Tuple[float, str]] = None,
                legend_thicknesses: Optional[Sequence[float]] = None,
                legend_tags: Optional[Dict[str, Optional[float]]] = None, only_answered: bool = False) -> Dict[str, Any]:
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
                           "fill": [], "not_counted": [], "not_measured": [], "parapet_lf": 0.0, "parapet_notes": []}
    _sheet: List[Any] = []

    def sheet_of():
        if not _sheet:
            _sheet.append(scale_sheet if scale_sheet is not None else plan_scale.read_sheet(page))
        return _sheet[0]
    proven_lines: Dict[str, Dict[float, List[Tuple[float, float]]]] = {}
    if legend_tags and not only_answered:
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
    lines = wall_lines(page, wall_layers, only_named=only_answered)
    col_boxes = [o for o in structural_outlines(page) if _aspect(o) < STRUCT_WALL_ASPECT]
    # A FILL ON A STRUCTURAL SHEAR WALL'S OUTLINE IS A WALL: its two faces are read with the wall layers
    souts = structural_outlines(page)
    soft_at: Dict[str, List[float]] = {"h": [], "v": []}
    if souts and not only_answered:
        for u in unlisted_layers(page, sheet_of(), wall_layers, not_wall_layers, keep_all=True):
            for r in u["all_pieces"]:
                o = on_outline(r, souts)
                if o is None or _aspect(o) < STRUCT_WALL_ASPECT:
                    continue
                if (r[2] - r[0]) >= (r[3] - r[1]):
                    lines["h"] += [(r[1], r[0], r[2]), (r[3], r[0], r[2])]
                    soft_at["h"] += [r[1], r[3]]
                else:
                    lines["v"] += [(r[0], r[1], r[3]), (r[2], r[1], r[3])]
                    soft_at["v"] += [r[0], r[2]]
                out.setdefault("structural_walls", []).append({"layer": u["layer"], "rect": [round(z, 1) for z in r],
                                                               "outline": [round(z, 1) for z in o]})

    def ask_layers(keep=False):
        # ONLY when there is one: a plan whose every paired-face layer is in the vocabulary writes what it wrote before
        u = unlisted_layers(page, sheet_of(), wall_layers, not_wall_layers, openings=out["not_counted"], keep_all=keep)
        if u:
            out["unlisted_layers"] = u
    # WALLS DRAWN AT AN ANGLE OR CURVED (2026-12-24): the wall layers' other strokes, read in their own frames
    from lib import plan_walls_offaxis as _off
    off_seg, off_cur = _off.ink(page, wall_layers, only_named=only_answered)
    if not lines["h"] and not lines["v"] and not off_seg and not off_cur:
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
    from_legend = legend_thicknesses is not None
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
    off_vp: Dict[int, Tuple[list, list]] = defaultdict(lambda: ([], []))
    for which, items in enumerate((off_seg, off_cur)):
        for it in items:
            v = sheet.at((it[0][0] + it[-1][0]) / 2, (it[0][1] + it[-1][1]) / 2)
            if v is not None:
                k = sheet.viewports.index(v)
                off_vp[k][which].append(it)
                by_vp.setdefault(k, {"h": [], "v": []})
    off_walls: List[Dict[str, Any]] = []
    out["off_viewport_pt"] = round(out["off_viewport_pt"], 1)
    openings = opening_boxes(page)
    doors = opening_boxes(page, ("door",))
    kin_openings = opening_boxes(page, plain=True)
    drawn_windows = opening_boxes(page, ("glaz",), plain=True)
    along = along_segments(page)
    glass = glazing_lines(page)
    rails = rail_notes(page)
    solids = solid_boxes(page)
    hatch_pts, hatch_full = hatch_points(page), hatch_solids(page)
    tags = read_tags(page, legend_tags)
    out["tags"] = [{"text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1)} for t in tags]
    # every window and door drawn on the plan: what a wall's openings may be (lib.plan_wall_gate.facts)
    out["openings"] = [(tuple(b), "door") for b in kin_openings]
    out["columns_drawn"] = [tuple(b) for b in col_boxes]
    struct_at = [(float(w_[1]), float(w_[2])) for w_ in (getattr(page, "words", None) or ())
                 if len(w_) >= 3 and STRUCT_MARK.match(_norm_word(w_[0]))]
    out["leaders"] = []                                  # where each tag's leaders run (lib.plan_wall_gate.facts)
    claimed = set()
    for k in sorted(by_vp):
        v = sheet.viewports[k]
        paper = sum(b - a for ax in "hv" for _c, a, b in by_vp[k][ax]) + sum(
            math.dist(it[0], it[-1]) for items in (off_vp[k] if k in off_vp else ()) for it in items)
        out["viewports"].append({"title": v.title, "scale": v.scale_text, "verified": bool(v.verified),
                                 **({"bbox": [round(z, 1) for z in v.drawing_bbox]} if getattr(v, "drawing_bbox", None) else {}),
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
        ink, dashed = undash(ink, ppi)
        faces_ = without_curbs(ink, glass, ppi, max_t_in)
        stubs = jamb_stubs(faces_, doors, ppi)
        aside: Dict[str, List[Dict[str, Any]]] = {"h": [], "v": []}
        marks_at = hatch_pts + [((a + b) / 2, c) if ax == "h" else (c, (a + b) / 2)
                                for ax in ("h", "v") for i_, (c, a, b) in enumerate(by_vp[k][ax]) if i_ in drop[ax]]
        tips = [(ld[2], ld[3]) for t in tags for ld in ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or [])]
        thick_ = {t["text"]: float(th) if th else None for t in tags if t["text"] for th in ((legend_tags or {}).get(t["text"]),)}
        said_ = [(ld[2], ld[3], thick_[t["text"]]) for t in tags if t["text"]
                 for ld in ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or []) or [(0, 0, t["x"], t["y"])]]
        turn = lambda ax, q: q if ax == "h" else [(y, x) for x, y in q]           # noqa: E731 - (along, across)
        side_ = OneOrTwo({"h": said_, "v": [(y, x, th) for x, y, th in said_]}, ppi, thick_)
        for _again in range(2):                          # (what is seen over the whole plan first, then read)
            aside["h"], aside["v"] = [], []
            pieces = [Piece(ax, s, e, a, b, vp=k) for ax in ("h", "v")
                      for s, e, a, b in bands(faces_[ax], ppi, max_t_in, stubs[ax], fits, ink["v" if ax == "h" else "h"],
                                              turn(ax, marks_at), soft_at[ax], aside[ax], turn(ax, tips), dashed[ax],
                                              [z if ax == "h" else (z[1], z[0], z[3], z[2]) for z in list(solids) + col_boxes],
                                              side_, ax)]
            if side_.settled or not side_.seen:
                break
            side_.settle()
        # ... and a piece inside a perpendicular wall's band is a stroke across that wall
        across = inside_perpendicular(pieces)
        fill_lf = sum(p.length for p, x in zip(pieces, across) if x) / ppi / 12
        pieces = [p for p, x in zip(pieces, across) if not x]
        # A WINDOW DRAWN IN A WALL: the piece is cut where its fill stops and glass is drawn (window_stretches)
        vp_windows = []
        vp_doors: List[Tuple[float, float, float, float]] = []

        gap_windows: List[Tuple[float, float, float, float]] = []
        either: List[Tuple[float, float, float, float]] = []             # a wall or a window: held (window_or_wall)

        def window_here(axis, s, e, g0, g1, why, into):
            rect = (g0, s, g1, e) if axis == "h" else (s, g0, e, g1)
            if any(_overlaps(rect, z, 0.5) for z in vp_windows + gap_windows):
                return
            into.append(rect)
            out["not_counted"].append({"why": why, "lf": round((g1 - g0) / ppi / 12, 2), "axis": axis,
                                       "thick_in": round((e - s) / ppi, 2), "rect": [round(z, 1) for z in rect],
                                       "viewport": v.title})
        cut, breaks = [], []
        for p in pieces:
            other = "v" if p.axis == "h" else "h"
            by_glass = glazing_stretches(p.axis, p.s, p.e, p.a, p.b, glass, ppi, solids)
            by_fill = window_stretches(p, [by_vp[k][other][i] for i in drop[other]], hatch_pts, along[p.axis], ppi,
                                       solids, hatch_full) if drop["h"] or drop["v"] or hatch_pts else []
            # (glass and the wall's fill may tell of one window: jamb to jamb)
            ws_ = _union([z for z in by_glass if not any(min(z[1], w[1]) > max(z[0], w[0]) for w in by_fill)] + by_fill)
            fr_ = [z for z in framed_stretches(p, along[p.axis], along[other], ppi, max_t_in, solids, col_boxes)
                   if not any(min(z[1], w[1]) > max(z[0], w[0]) for w in ws_)]
            # (what glass on its own layer says is no shape; what only the lines or the fill say, a tag's leader unsays)
            is_ = {z: window_or_wall(p, *z, tags, pieces, drawn_windows, ppi) for z in fr_}
            is_.update({z: window_or_wall(p, *z, tags, pieces, drawn_windows, ppi) for z in ws_ if z in by_fill
                        and not glazing_stretches(p.axis, p.s, p.e, z[0], z[1], glass, ppi)})
            held_fr = [z for z in fr_ + ws_ if is_.get(z) == "either"]
            either += [(g0, p.s, g1, p.e) if p.axis == "h" else (p.s, g0, p.e, g1) for g0, g1 in held_fr]
            breaks += [(p.axis, p.s, p.e, (g0 + g1) / 2) for g0, g1 in held_fr]            # (never joined across: not known)
            ws_ = sorted(z for z in ws_ + fr_ if is_.get(z, "window") == "window")
            for g0, g1 in ws_:
                window_here(p.axis, p.s, p.e, g0, g1, (
                    "window: a closed frame is drawn inside the wall's faces (a window, or a recess in the wall), so it is not "
                    "counted as solid wall" if (g0, g1) in fr_ else
                    "window: drawn in the wall - its fill stops at the jambs and a frame or glass is drawn between, so the "
                    "solid wall ends there" if any(abs(g0 - w[0]) < 0.01 for w in by_fill) else
                    "window: glass, a frame or a sill is drawn inside the wall's faces, so the solid wall ends there"), vp_windows)
            ds_ = [z for z in door_stretches(p, doors, along[other], ppi)
                   if not any(min(z[1], w[1]) > max(z[0], w[0]) for w in ws_ + held_fr)]
            vp_doors += [(g0, p.s, g1, p.e) if p.axis == "h" else (p.s, g0, p.e, g1) for g0, g1 in ds_]
            a = p.a
            for g0, g1 in sorted(list(ws_) + ds_ + held_fr):
                if g0 - a > EPS_PT:
                    cut.append(Piece(p.axis, p.s, p.e, a, g0, vp=k))
                a = g1
            if ws_ or ds_ or held_fr:
                if p.b - a > EPS_PT:
                    cut.append(Piece(p.axis, p.s, p.e, a, p.b, vp=k))
            else:
                cut.append(p)
        pieces = []
        for p in cut:
            other = "v" if p.axis == "h" else "h"
            # (a stroke of the fill itself is such a line only where a wall that meets this one has its face)
            met = [(r.s, r.e) for r in cut if r.axis != p.axis and r.a <= p.e + 1.0 and r.b >= p.s - 1.0]
            faces = [z for q in met for z in q]
            c = fill_stops(p, ink[other] + [by_vp[k][other][i] for i in drop[other] if any(
                abs(by_vp[k][other][i][0] - z) <= 1.0 for z in faces)], marks_at, ppi, met) if marks_at else None
            if c is None:
                pieces.append(p)
                continue
            pieces += [replace(p, b=c), replace(p, a=c)]
            breaks.append((p.axis, p.s, p.e, c))
        if drop["h"] or drop["v"] or fill_lf:
            out["fill"].append({"viewport": v.title, "strokes": len(drop["h"]) + len(drop["v"]),
                                "pieces_across_a_wall": int(sum(across)), "pieces_across_lf": round(fill_lf, 1)})
        for p in pieces:
            p.jamb = p.length < MIN_FACE_IN * ppi - EPS_PT and any(
                p.axis == ax and p.s - 1.0 <= c <= p.e + 1.0 and a < p.b and b > p.a
                for ax in (p.axis,) for c, a, b in stubs[ax])
        pieces = [stub_of(p, pieces, tips, fits, ppi) for p in pieces]
        gaps_ = [p for p in pieces if in_the_gap(p, pieces)]
        for p in gaps_:
            out["not_counted"].append({"why": "the gap between two closed ends of one wall (a column or an opening stands "
                                              "in it): not wall", "lf": None, "axis": p.axis, "thick_in": round(p.t / ppi, 2),
                                       "rect": [round(z, 1) for z in p.rect()], "viewport": v.title})
        pieces = [p for p in pieces if not any(p is g for g in gaps_)]
        piers, in_line, filled_ = piers_of(pieces, kin_openings + vp_windows, along, ink, col_boxes, ppi, max_t_in)
        if piers:
            # (a pier's box reads both ways: its other reading is the same body)
            same = lambda p, q: all(abs(x - y) <= 1.0 for x, y in zip(p.rect(), q.rect()))           # noqa: E731
            pieces = [p for p in pieces if not any(same(p, m) for _b, m in piers)]
            piers = [m for n, (_b, m) in enumerate(piers) if not any(same(m, z) for _y, z in piers[:n])]
            pieces += piers
        is_pier = lambda p: any(p is m for m in piers)                                               # noqa: E731
        short = [p for p in pieces if p.length < p.t and not p.jamb and not is_pier(p)]
        pieces = [p for p in pieces if p.length >= p.t or p.jamb or is_pier(p)]
        bridges: List[Piece] = []
        got_, short = ends_of_a_wall(short, pieces, kin_openings + vp_windows, tips, ppi, bridges)
        pieces = pieces + got_
        # ... and one whose faces stop at the jambs, or one of them, is the same window, said the same way
        for i, p in enumerate(pieces):
            nxt = [q for q in pieces if q.axis == p.axis and q.a > p.b + EPS_PT and min(p.e, q.e) - max(p.s, q.s) > 0.5 * p.t]
            q = min(nxt, key=lambda z: z.a) if nxt else None
            if q is None or abs(q.c - p.c) > CENTER_TOL_IN * ppi or abs(q.t - p.t) > THICK_TOL_IN * ppi:
                continue
            # (a thinner wall that goes on from either end is wall: the window begins where it stops)
            on = [(z.a, z.b) for z in pieces if z is not p and z is not q and z.axis == p.axis and z.a < q.a and z.b > p.b
                  and min(p.e, z.e) - max(p.s, z.s) > 0.5 * min(p.t, z.t)]
            g0 = max([p.b] + [b for a, b in on if a <= p.b + SMALL_GAP_IN * ppi and b < q.a])
            g1 = min([q.a] + [a for a, b in on if b >= q.a - SMALL_GAP_IN * ppi and a > g0])
            got = glazing_stretches(p.axis, p.s, p.e, g0, g1, glass, ppi, solids)
            if g1 - g0 >= WINDOW_MIN_IN * ppi and _span_len(got) >= OPENING_SPAN_SHARE * (g1 - g0):
                window_here(p.axis, p.s, p.e, g0, g1,
                            "window: glass, a frame or a sill is drawn between the wall's two ends: not wall", gap_windows)
        boxes_ = column_like(pieces, short, ink, kin_openings + vp_windows, tips, ppi)
        boxes_ = sorted({i for i in boxes_ if not is_pier(pieces[i])} | {i for i, p in enumerate(pieces) if any(p is z for z in filled_)})
        set_aside: List[Tuple[float, Tuple[float, float, float, float]]] = []
        col_rects = [pieces[i].rect() for i in boxes_] + [p.rect() for p in gaps_]
        if boxes_:
            for i in boxes_:
                p = pieces[i]
                at_ = next((m for b_, m in in_line if b_ is p), None)
                if at_ is not None:
                    set_aside.append((at_.length / ppi / 12, at_.rect()))
                    continue
                out["not_counted"].append({"why": (f"a free-standing closed box {p.t / ppi:.0f} x {p.length / ppi:.0f} in, "
                                                   "touching no wall: column-like, not a wall"),
                                           "lf": None, "axis": p.axis, "thick_in": round(p.t / ppi, 2),
                                           "rect": [round(z, 1) for z in p.rect()], "viewport": v.title})
            pieces = [p for i, p in enumerate(pieces) if i not in set(boxes_)]
        run_of, joints = join_runs(pieces, ppi, openings, faces_, max_t_in, widest_door_in, vp_windows + vp_doors, bridges,
                                   solids + souts + col_rects, marks_at, breaks, struct_at)
        unproven_ = [(pieces[i].axis, min(pieces[i].s, pieces[j].s), max(pieces[i].e, pieces[j].e), pieces[i].b, pieces[j].a)
                     for i, j, why, _g in joints if why == "unproven"]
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
        hatch_at = short_fill([p.rect() for p in pieces], [p.axis for p in pieces],
                              _hatched([p.rect() for p in pieces], hatch_pts + fill_at, hatch_full), hatch_pts + fill_at, ppi)
        vp_tags: List[Dict[str, Any]] = []
        wraps: Dict[Tuple[int, int], List[str]] = defaultdict(list)
        free_tips: List[Tuple[Dict[str, Any], Tuple[float, float]]] = []
        at_columns: List[Tuple[List[str], float, Tuple[float, float, float, float]]] = []
        tag_at: Dict[int, List[Tuple[float, str]]] = defaultdict(list)       # where along its wall each tag stands
        for ti, t in enumerate(tags):
            if ti in claimed:
                continue
            x0, y0, x1, y1 = v.drawing_bbox
            if not (x0 <= t["x"] <= x1 and y0 <= t["y"] <= y1):
                continue
            claimed.add(ti)
            # A LEADER THAT ENDS IN A COLUMN names what stands AT THE COLUMN, never the wall that runs on past it: where
            # that wall's own faces are not drawn over the column, the stretch is named with its feet, in no figure
            if not t["text"]:
                out["unattached"].append({"text": "", "x": round(t["x"], 1), "y": round(t["y"], 1),
                                          "why": "the word in this wall-type tag could not be read: it types no wall"})
                continue
            t, at_col, open_col = _at_columns(t, pieces, joints, col_boxes)
            for jn in at_col:
                wraps[jn[:2]].append(t["text"])
            if (at_col or open_col) and not t.get("leader"):
                if not at_col:
                    out["unattached"].append({"text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1),
                                              "why": "its leader ends in a column, and no wall is drawn there"})
                continue
            named, how = attach_all(t, pieces, run_of, joints)
            vp_tags.append({"tag": t, "named": named, "how": how, "leaders": judge_leaders(t, pieces, run_of, joints)})
            free_tips += [(t, (g["ld"][2], g["ld"][3])) for g in vp_tags[-1]["leaders"] if g["state"] == "nothing"]
        for (i, j), texts in sorted(wraps.items()):
            jn = next(q for q in joints if q[:2] == (i, j))
            joints.remove(jn)
            p, q = pieces[i], pieces[j]
            r = (p.b, min(p.s, q.s), q.a, max(p.e, q.e)) if p.axis == "h" else (min(p.s, q.s), p.b, max(p.e, q.e), q.a)
            at_columns.append((sorted(set(texts)), (q.a - p.b) / ppi / 12, r))
        settle_crossings(vp_tags, pieces, run_of, joints, legend_tags, ppi, hatch_at, lone)
        for g_ in vp_tags:
            t, named, how = g_["tag"], g_["named"], g_["how"]
            i = named[0][0] if named else None
            # EACH LEADER ON ITS OWN: one that settles nothing raises the tag's question whatever the others name
            settled = {tuple(ld) for _i, ld in named if ld is not None}
            open_ = [g for g in g_["leaders"] if g["state"] == "asked" and tuple(g["ld"]) not in settled]
            for g in g_["leaders"]:
                sq = corner_at(g["ld"], pieces) if g in open_ else None
                vp_leaders.append((t["text"], [tuple(g["ld"])] + ([sq] if sq else []) + [
                    tuple(s_) for s_ in (t.get("paths") or {}).get(tuple(g["ld"]), ())],
                                   "unattached" if i is None or g in open_ else
                                   "unknown" if t.get("not_in_legend") else "named"))
                out["leaders"].append({"tag": t["text"], "x": t["x"], "y": t["y"], "state": vp_leaders[-1][2],
                                       "segs": [tuple(s_) for s_ in (t.get("paths") or {}).get(tuple(g["ld"]), ())] + [tuple(g["ld"])]})
            if not g_["leaders"]:
                out["leaders"].append({"tag": t["text"], "x": t["x"], "y": t["y"], "box": tuple(t["box"]), "segs": [],
                                       "state": "unattached" if i is None else "unknown" if t.get("not_in_legend") else "named"})
            ask_ = ([g["ld"] for g in g_["leaders"]] if i is None else [g["ld"] for g in open_])
            if i is None or open_:
                out["unattached"].append({"text": t["text"], "x": round(t["x"], 1),
                                          "y": round(t["y"], 1),
                                          "why": how if i is None else "one of its leaders settles no wall: " + open_[0]["how"],
                                          # where its leaders run and its box: the walls they reach are offered to a
                                          # person (tag_candidates, lib.plan_layer_questions TAG_Q)
                                          "leaders": [[round(z, 1) for z in ld] for ld in ask_]
                                          + [[round(z, 1) for z in sq] for sq in (corner_at(ld, pieces) for ld in ask_) if sq],
                                          "box": [round(z, 1) for z in t["box"]],
                                          **({"names_others": True} if i is not None else {})})
            if i is None:
                pass
            elif t.get("not_in_legend"):
                for i_, _ld in named:
                    unknown_on[i_].append((t["text"], t["not_in_legend"]))
            else:
                mine = {run_of[i_] for i_, _ld in named}
                for i_, ld in named:
                    tag_at[i_].append((((ld[2], ld[3]) if ld else (t["x"], t["y"]))[0 if pieces[i_].axis == "h" else 1],
                                       t["text"]))
                    j = corner_mate(dict(t, leader=ld, end=(ld[2], ld[3])) if ld else t, i_, pieces, ppi)
                    if j is not None and run_of[j] not in mine:      # a leg a leader reaches is typed, not suggested
                        mates.append((j, t["text"]))
        part_at_doorways(pieces, run_of, joints, tag_at, vp_leaders, vp_windows)
        # A TAG TYPES ONLY THE WALL ITS LEADER ENDS IN OR CROSSES (see CORNER_TAG_IN): the other leg of its corner is
        # only SUGGESTED that type, for the question of its thickness
        suggest_on: Dict[int, set] = defaultdict(set)
        for j, text in mates:
            suggest_on[j].add(text)
        runs: Dict[int, List[int]] = defaultdict(list)
        for i, r in enumerate(run_of):
            runs[r].append(i)
        vp_walls = []
        # runs of one line past a drawn opening are read together for where the type changes
        links = [(i, j) for i, j in opening_links(pieces, run_of, kin_openings + vp_windows, ppi, max_t_in, hatch_at)
                 if run_of[i] not in lone and run_of[j] not in lone]
        head = {r: r for r in runs}

        def head_of(r):
            while head[r] != r:
                r = head[r]
            return r
        for i, j in links:
            head[head_of(run_of[j])] = head_of(run_of[i])
        line_runs: Dict[int, List[int]] = defaultdict(list)
        for r, ix in runs.items():
            line_runs[head_of(r)] += ix
        runs = line_runs
        for r in sorted(runs, key=lambda r: (pieces[runs[r][0]].axis, round(pieces[runs[r][0]].c, 1),
                                             min(pieces[i].a for i in runs[r]))):
            if r in lone:
                continue
            for part, types, both in cut_types(runs[r], pieces, run_of, joints, ends, tag_at, hatch_at,
                                               ink["v" if pieces[runs[r][0]].axis == "h" else "h"], ppi, links, legend_tags):
                tags_on.update({i: [t_ for _x, t_ in tag_at[i]] for i in part if tag_at.get(i)})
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
                if types is None:
                    # BETWEEN TWO TAGS of different types: asked, never chosen (lib.plan_layer_questions)
                    vp_walls[-1]["between_types"] = both
        # A STAIR'S RAIL IS NOT A WALL: named, in no figure
        fl = flights() if vp_walls else []
        if fl:
            keep, slanted = [], None
            # a run with wall fill or a wall tag is never a rail (ruled 2026-12-23): layered set A's wall between two
            # flights and its corridor wall carry the wall hatch and a type 9 diamond
            filled = {id(w): _filled_along(_box(w["pieces"]), hatch_pts + fill_at, hatch_full) for w in vp_walls}
            for w in vp_walls:
                rail = not w["tags"] and not filled[id(w)] and is_stair_line(w, fl, ppi)
                if rail:
                    slanted = slanted_strokes(page) if slanted is None else slanted
                    rail = not is_hatched(_box(w["pieces"]), slanted)
                if rail:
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
        vp_walls = take_corners(vp_walls, ppi, space, stub_legs, ink)
        vp_walls = merge_overlaps(vp_walls, fits, ppi, space, v)
        over_gaps = leave_unproven(vp_walls, unproven_, ppi)
        once_at_crossings(vp_walls, ppi, ink)
        doubt = [(w, why_) for w in vp_walls for why_ in (side_.doubted(w),) if why_]
        vp_walls = [w for w in vp_walls if not any(w is d for d, _why in doubt)]
        out["not_measured"] += one_or_two(doubt, v.title)
        if either:
            out["not_measured"].append({
                "what": "wall or window", "lf": round(sum(max(r[2] - r[0], r[3] - r[1]) for r in either) / ppi / 12, 2), "n": len(either),
                "why": "a stretch of the wall longer than one window is drawn differently (a closed frame inside its faces, or lines where "
                       "its fill stops), with no wall-type tag that names it and no window layer to say what it is: a stretch of wall built "
                       "otherwise, or a window", "viewport": v.title,
                "places": [[round(z, 1) for z in r] for r in either]})
        held_ = [d for d, _why in doubt]                     # (named with their feet already: their lines are not named again)
        bodies_ = [b for w in vp_walls + held_ for b in _wall_boxes(w)]
        out["not_measured"] += _not_measured(vp_walls + held_, short, aside, ink, col_rects, vp_windows + either + kin_openings, flights() if vp_walls else [],
                                             ppi, v, dashed,
                                             over_gaps, set_aside, rails,
                                             glazed_partitions(glass, bodies_ + [tuple(b) for b in vp_windows + gap_windows]
                                                               + [tuple(b) for b in kin_openings if in_a_wall(b, bodies_, 6.0 * ppi)],
                                                               v, ppi, max_t_in))
        if k in off_vp:
            got, left_, on = _off.walls(off_vp[k][0], off_vp[k][1], bodies_ + col_rects,
                                        [(t["text"], tip) for t, tip in free_tips if not t.get("not_in_legend")],
                                        ppi, max_t_in, fits, space, v, kin_openings, legend_tags)
            off_walls += [w for w in got if not w.get("_doubt")]
            out["not_measured"] += one_or_two([(w, w["_doubt"]) for w in got if w.get("_doubt")], v.title)
            reached = {(tt["text"], round(tt["x"], 1), round(tt["y"], 1)) for i_, _w in on
                       for tt in [[t for t, _tip in free_tips if not t.get("not_in_legend")][i_]]}
            out["unattached"] = [u for u in out["unattached"] if (u["text"], u["x"], u["y"]) not in reached]
            if left_:
                out["not_measured"].append({
                    "what": "drawn curved or at an angle", "lf": round(sum(f_ for f_, _r in left_), 2), "n": len(left_),
                    "why": "lines on the wall layer drawn curved or at an angle, with no second face a wall's thickness "
                           "away: not measured", "places": [r for _f, r in left_], "viewport": v.title})
        for texts in sorted({tuple(t_) for t_, _f, _r in at_columns}):
            here = [(f_, r) for t_, f_, r in at_columns if tuple(t_) == texts]
            out["not_measured"].append({
                "what": "wall at a column", "tags": list(texts), "lf": round(sum(f_ for f_, _r in here), 2), "n": len(here),
                "why": "tagged " + ", ".join(texts) + " at a column: the wall's own faces are not drawn over the column, so "
                       "it is not in any figure", "places": [[round(z, 1) for z in r] for _f, r in here], "viewport": v.title})
        share_through_openings(vp_walls, kin_openings + vp_windows, hatch_pts + fill_at, ppi, max_t_in, legend_tags, col_boxes, hatch_full)
        guess_never_beats_a_tag(vp_walls, vp_leaders)
        out["openings"] += [(tuple(b), "window") for b in vp_windows + gap_windows] + [(tuple(b), "door") for b in vp_doors]
        for rect in credit_windows(vp_walls, vp_windows + gap_windows, ppi):
            for n_ in out["not_counted"]:
                if n_.get("why", "").startswith("window:") and n_.get("rect") == [round(z, 1) for z in rect]:
                    n_["why"] += "; it borders no counted wall, so it is in no wall's gross"
        out["walls"].extend(vp_walls)
    out["not_measured"] += walls_below(page, sheet, kin_openings, out["walls"], fits)
    for ti, t in enumerate(tags):
        if ti not in claimed:
            out["unattached"].append({"text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1),
                                      "why": "outside every drawing with a verified scale"})
    # A WALL CARRYING A STRUCTURAL WALL MARK (SW2): named, never asked its type - the structural rule settles it
    marks = [(_norm_word(w_[0]), float(w_[1]), float(w_[2])) for w_ in (getattr(page, "words", None) or ())
             if len(w_) >= 3 and STRUCT_MARK.match(_norm_word(w_[0]))]
    for w in out["walls"] if marks else ():
        # (a mark printed in the stretch left out behind it stands between the pieces of its wall)
        ps = w.get("pieces") if w.get("axis") in ("h", "v") and not w.get("quads") else None
        on = [t for t, x, y in marks if _walls_at((x, y), [w], STRUCT_MARK_TOL_PT) or ps and (x, y) in struct_at
              and min(q[0] for q in ps) <= x <= max(q[2] for q in ps) and min(q[1] for q in ps) <= y <= max(q[3] for q in ps)]
        if on:
            w["struct_mark"] = on[0]
    # A PARAPET IS NAMED BY ITS OWN PRINTED NOTE, never by its look (ruled 2026-12-23)
    ppi_of = {v_.title: v_.pt_per_in for v_ in sheet.viewports if v_.pt_per_in}
    poured = concrete_points(page)
    mark_fill(out["walls"], poured, lambda w: 12.0 * (ppi_of.get(w.get("viewport")) or 1.5))
    mark_concrete(out["walls"], poured, page, lambda w: ppi_of.get(w.get("viewport")) or 1.5)
    lines_beside(page, out["walls"], ppi_of)
    notes = name_parapets(page, out["walls"]) if out["walls"] else []
    spread_parapets(out["walls"])
    by_type: Counter = Counter()
    for w in out["walls"] + off_walls:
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
        # (a figure printed somewhere on the sheet, on a set with no legend, is no wall thickness when no wall is so thin: a 2" note
        # made two lines of a bicycle rack a wall to ask about, 2026-12-25)
        inner_lines(out, sheet, souts, fits if from_legend else [f for f in fits if f >= STRIP_IN])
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
        # what its length covers, its joints included: no two rows cover one place (lib.plan_wall_gate)
        if w.get("_spans") and w.get("_band") and not w.get("quads"):
            s_, e_ = w["_band"]
            w["cover"] = [[round(z, 2) for z in ((a, s_, b, e_) if w["axis"] == "h" else (s_, a, e_, b))] for a, b in w["_spans"]]
        for key in [x for x in w if x.startswith("_")]:
            del w[key]
    # A PRINTED DIMENSION THE COUNT MISSES IS A LINE TO CHECK (ruled 2026-12-23): beside the wall total, never a number
    from lib import plan_walls_dimcheck as _dc
    cks = _dc.checks(page, sheet, out)
    if cks:
        out["dim_checks"] = [{k: q[k] for k in ("text", "printed_in", "measured_in", "residual_in", "axis", "a", "b",
                                                 "line", "viewport", "types", "say")} for q in cks]
    for w in off_walls:
        out["walls"].append({**{x: y for x, y in w.items() if not x.startswith("_")}, "id": len(out["walls"]) + 1})
    if not only_answered:
        leave_a_row(out, sheet)
    only_on_the_plan(out)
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


#: a layer whose own name holds one of these words draws the fill of a poured or laid wall
CONCRETE_WORDS = frozenset({"CONC", "CONCRETE", "CMU", "MASONRY", "BLOCK", "BRICK"})
#: a wall is filled where the fill's strokes stand in this share of its length, foot by foot
FILL_SHARE = 0.5


def concrete_points(page) -> List[Tuple[float, float]]:
    """The centre of every subpath on a layer named for concrete, block or brick."""
    from lib.plan_sheet import symbol_objects
    from lib.plan_space_layers import _WORDS
    out = []
    for o in symbol_objects(page):
        if o.get("points") and any(w.upper() in CONCRETE_WORDS for w in _WORDS.findall(own_layer_name(o.get("layer")))):
            xs, ys = [p[0] for p in o["points"]], [p[1] for p in o["points"]]
            out.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))
    # ONE SOLID SHAPE FILLS A WALL AS ITS HATCH DOES (2026-12-24): an upright rectangle painted solid on such a layer
    for d in page.drawings:
        if not d.get("filled") or not any(w.upper() in CONCRETE_WORDS for w in _WORDS.findall(own_layer_name(d.get("layer")))):
            continue
        ls = [it for it in d["items"] if it[0] == "l"]
        if len(ls) != len(d["items"]) or not 3 <= len(ls) <= 6:
            continue
        xs, ys = [q[0] for it in ls for q in it[1:3]], [q[1] for it in ls for q in it[1:3]]
        # (drawn as its outline or as two triangles: every line runs from a corner of its box to another, all four are met)
        at = {(min((min(xs), max(xs)), key=lambda z: abs(z - x)), min((min(ys), max(ys)), key=lambda z: abs(z - y)))
              if min(abs(x - min(xs)), abs(x - max(xs))) <= 0.5 and min(abs(y - min(ys)), abs(y - max(ys))) <= 0.5 else None
              for it in ls for x, y in it[1:3]}
        if None in at or len(at) != 4:
            continue
        nx, ny = (max(1, int((max(z) - min(z)) / 6.0)) for z in (xs, ys))
        out += [(min(xs) + (max(xs) - min(xs)) * (i + 0.5) / nx, min(ys) + (max(ys) - min(ys)) * (j + 0.5) / ny)
                for i in range(nx) for j in range(ny)]
    return out


#: a line drawn along a wall's face is a layer of it no farther off than this, and over this share of its length
BESIDE_IN, BESIDE_SHARE = 8.0, 0.8


def lines_beside(page, walls: Sequence[Dict[str, Any]], ppi_of: Dict[Any, float]) -> None:
    """w["beside"] = [{"in", "layer"}] for a TYPED wall: the lines drawn along one of its faces, outside its two face lines and
    over its length, on a layer whose name says neither wall nor what else it draws ("LIGHT-LINE" is a lineweight): what the
    legend's thickness is compared with besides the faces (lib.plan_wall_legend.apply). It moves no figure."""
    from lib.plan_space_layers import is_known_not_wall
    want = [w for w in walls if w["status"] == TYPED and w.get("axis") in ("h", "v") and w.get("pieces")]
    if not want:
        return
    ok: Dict[Any, bool] = {}

    def plain(layer):
        if layer not in ok:
            ok[layer] = bool(own_layer_name(layer)) and not (is_wall_layer(layer) or is_known_not_wall(layer) or is_glass_layer(layer)
                                                             or is_removal_layer(layer) or role_of(layer) or is_opening_layer(layer))
        return ok[layer]

    class _P:
        drawings = [d for d in page.drawings if plain(d.get("layer"))]
    ls = along_segments(_P)
    name = {}
    for d in _P.drawings:
        for it in d["items"]:
            if it[0] == "l":
                for z in (0, 1):
                    if abs(it[1][1 - z] - it[2][1 - z]) <= 0.1:
                        name.setdefault(("hv"[z], round(it[1][1 - z], 1)), own_layer_name(d.get("layer")))
    for w in want:
        ppi, k = ppi_of.get(w.get("viewport")) or 1.5, 0 if w["axis"] == "h" else 1
        total = sum(q[k + 2] - q[k] for q in w["pieces"])
        by: Dict[Tuple[int, float], List[Tuple[float, float]]] = defaultdict(list)
        for q in w["pieces"]:
            for c, a, b in ls[w["axis"]]:
                x, y = max(a, q[k]), min(b, q[k + 2])
                off = q[1 - k] - c if c < q[1 - k] else c - q[3 - k]
                if y > x and 0.5 * ppi < off <= BESIDE_IN * ppi:
                    by[(-1 if c < q[1 - k] else 1, round(c, 1))].append((x, y, off))
        got = []
        for (side, c), sp in sorted(by.items()):
            if _span_len(_union([(x, y) for x, y, _o in sp])) >= BESIDE_SHARE * total:
                got.append({"in": round(sp[0][2] / ppi, 2), "layer": name.get((w["axis"], c), ""), "side": side})
        if got:
            w["beside"] = got


#: ... and stands clear of both faces by this share of the wall's thickness: a neighbour's hatch along its edge is not its own
FILL_INSIDE = 0.15


def mark_fill(walls: Sequence[Dict[str, Any]], points: Sequence[Tuple[float, float]], foot_of) -> None:
    """w["fill"] = "concrete" for the walls whose drawn pieces hold concrete strokes over FILL_SHARE of their length."""
    if not points:
        return
    cell = 48.0
    grid: Dict[Tuple[int, int], List[Tuple[float, float]]] = defaultdict(list)
    for x, y in points:
        grid[(int(x // cell), int(y // cell))].append((x, y))
    for w in walls:
        k, hit, n = (0 if w["axis"] == "h" else 1), 0, 0
        for q in w["pieces"]:
            lo, hi = q[k], q[k + 2]
            step = max(foot_of(w), (q[3 - k] - q[1 - k]))
            m = max(1, int(round((hi - lo) / step)))
            got = set()
            m_ = max(0.5, FILL_INSIDE * (q[3 - k] - q[1 - k]))
            for i in range(int(q[0] // cell), int(q[2] // cell) + 1):
                for j in range(int(q[1] // cell), int(q[3] // cell) + 1):
                    for x, y in grid.get((i, j), ()):
                        if lo + 0.5 < (x, y)[k] < hi - 0.5 and q[1 - k] + m_ < (x, y)[1 - k] < q[3 - k] - m_:
                            got.add(min(m - 1, int(((x, y)[k] - lo) / (hi - lo) * m)))
            hit, n = hit + len(got), n + m
        if n and hit >= FILL_SHARE * n:
            w["fill"] = "concrete"


#: the concrete's own face runs along this share of a piece, and the concrete between its faces is at least this thick
CONCRETE_FACE_SHARE = 0.9
CONCRETE_MIN_IN = 5.5


def mark_concrete(walls: Sequence[Dict[str, Any]], points: Sequence[Tuple[float, float]], page, ppi_of) -> None:
    """w["concrete"] = the concrete of a filled wall that is drawn with its lining, one rect a piece (2026-12-26). The wall of the
    takeoff is the concrete and what is fixed to it (10 in poured and 4 in of insulation: 14 in); the engineer draws the 10 in alone.
    The concrete's faces are the nearest lines on either side of all its fill that run along the whole piece. A wall one piece of
    which shows no such pair, or whose concrete is the whole wall, is given none; a piece with no line inside stays as wide as it is."""
    mine = [w for w in walls if w.get("fill") == "concrete" and w.get("pieces")]
    if not mine or not points:
        return
    runs: Tuple[List[Tuple[float, float, float]], List[Tuple[float, float, float]]] = ([], [])       # along x, along y: (across, from, to)
    for d in page.drawings:
        for it in d["items"]:
            if it[0] == "l":
                ends = [(it[1], it[2])]
            elif it[0] == "re":
                x0, y0, x1, y1 = tuple(it[1])[:4]
                ends = [((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)), ((x0, y0), (x0, y1)), ((x1, y0), (x1, y1))]
            else:
                continue
            for p, q in ends:
                for k in (0, 1):
                    if abs(p[1 - k] - q[1 - k]) <= EPS_PT < abs(p[k] - q[k]):
                        runs[k].append(((p[1 - k] + q[1 - k]) / 2, min(p[k], q[k]), max(p[k], q[k])))
    lines = [np.array(r, dtype=float).reshape(-1, 3) for r in runs]
    spots = np.array(points, dtype=float).reshape(-1, 2)
    for w in mine:
        k, ppi, got, lined = (0 if w["axis"] == "h" else 1), ppi_of(w), [], False
        for r in w["pieces"]:
            lo, hi, s, e = r[k], r[k + 2], r[1 - k], r[3 - k]
            fill = spots[(spots[:, k] > lo) & (spots[:, k] < hi) & (spots[:, 1 - k] > s) & (spots[:, 1 - k] < e)][:, 1 - k]
            near = lines[k][(lines[k][:, 0] >= s - EPS_PT) & (lines[k][:, 0] <= e + EPS_PT) & (lines[k][:, 1] < hi) & (lines[k][:, 2] > lo)]
            if not len(fill) or not len(near):
                break

            def whole(at: float) -> bool:
                on = near[np.abs(near[:, 0] - at) <= EPS_PT]
                return _span_len(_union((max(a, lo), min(b, hi)) for _c, a, b in on.tolist())) >= CONCRETE_FACE_SHARE * (hi - lo)
            below = next((c for c in sorted(set(near[:, 0].tolist()), reverse=True) if c <= fill.min() + EPS_PT and whole(c)), None)
            above = next((c for c in sorted(set(near[:, 0].tolist())) if c >= fill.max() - EPS_PT and whole(c)), None)
            if below is None or above is None or above - below < CONCRETE_MIN_IN * ppi:
                break
            lined = lined or below - s > LAYER_GAP_IN * ppi or e - above > LAYER_GAP_IN * ppi
            got.append([round(z, 2) for z in ((lo, below, hi, above) if k == 0 else (below, lo, above, hi))])
        else:
            if lined:
                w["concrete"] = got


def spread_parapets(walls: Sequence[Dict[str, Any]]) -> None:
    """A PARAPET NOTE NAMES THE WHOLE ROOF EDGE (2026-12-24): from the wall the note reaches, on through its corners and
    its straight joints, while the wall stays the same - no tag, the same thickness (1/2"), the same fill. A wall that only
    runs INTO it (a T) is another wall. Two notes of different heights that meet leave the height not said."""
    tol = 2.0

    def meets(A, B) -> bool:
        (sa, ea), (sb, eb) = [(w["center_pt"] - t / 2, w["center_pt"] + t / 2) for w, t in ((A, ta(A)), (B, ta(B)))]
        if A["axis"] == B["axis"]:
            return min(ea, eb) - max(sa, sb) >= 0.8 * min(ea - sa, eb - sb) and min(
                abs(A["to_pt"] - B["from_pt"]), abs(B["to_pt"] - A["from_pt"])) <= tol
        return any(sb - tol <= z <= eb + tol for z in (A["from_pt"], A["to_pt"])) and any(
            sa - tol <= z <= ea + tol for z in (B["from_pt"], B["to_pt"]))

    def ta(w):
        k = 1 if w["axis"] == "h" else 0
        q = w["pieces"][0]
        return q[k + 2] - q[k]
    todo = [w for w in walls if w["status"] == PARAPET]
    while todo:
        A = todo.pop()
        for B in walls:
            if B is A or B.get("viewport") != A.get("viewport") or B.get("fill") != A.get("fill") or B.get("struct_mark") \
                    or abs(B["thick_in"] - A["thick_in"]) > LEGEND_FIT_IN or not B["pieces"] or not A["pieces"]:
                continue
            if B["status"] == PARAPET:
                if B["parapet"].get("spread") and B["parapet"].get("height_in") != A["parapet"].get("height_in") \
                        and not B["parapet"].get("height_why") and meets(A, B):
                    B["parapet"].update(height_in=None, height_why="two parapet notes of different heights reach this wall")
                continue
            if B["status"] != UNTYPED or B.get("tags") or B.get("tag_reach") or not meets(A, B):
                continue
            B["parapet"] = {**{k: v for k, v in A["parapet"].items() if k != "height_why"}, "how": "the same wall goes on",
                            "spread": True}
            B["status"], B["type"] = PARAPET, None
            B["why"] = f"the same wall as the one the printed note \"{A['parapet']['note']}\" names, past a corner or a joint"
            todo.append(B)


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
             + joint_in["unproven"] + end_in) / 12              # (what is unproven leaves it: leave_unproven)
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

_LEVEL_TOKEN = {"subcellar": "SUB_CELLAR", "cellar": "CELLAR", "mezzanine": "MEZZANINE", "roof": "ROOF", "bulkhead": "BULKHEAD",
                "bulkhead_top": "BULKHEAD", "elevator_bulkhead": "BULKHEAD", "stair_bulkhead": "BULKHEAD"}


def floor_of(sheet_title: Optional[str], beside: Iterable[Optional[str]] = ()) -> Optional[str]:
    """The ONE level the plan's title names (FLOOR_2, MEZZANINE, ROOF), or
    None. Floor identity comes from the sheet number and its title, never a
    registration fit (Roy's rule): a title that names no level - SET_UPDATED
    titles every plan "FLOOR PLAN" - or two, gives no floor. `beside`: the
    titles of the set's other plans. "T.O. BULKHEAD PLAN" is the bulkhead's
    plan, unless one of them is titled for the bulkhead itself."""
    from lib.plan_sheet_roles import title_levels
    from lib.plan_title_floors import floors_read
    from lib.plans.level_suggestion import tokens_in
    said = floors_read(sheet_title)
    if said.numbers is None:
        return None
    levels = title_levels(sheet_title)
    if levels == ["bulkhead_top"] and any(title_levels(t) == ["bulkhead"] for t in beside):
        return None
    toks = {f"FLOOR_{lv}" if lv.isdigit() else _LEVEL_TOKEN.get(lv) for lv in levels}
    if not toks and all(re.match(r"level \d+$|ground floor$", x) for x in said.names):
        # names the one reader has no number for: the level table's own (GROUND, FOUNDATION, 5 FLOOR PLAN). Never LEVEL 5: only the whole set
        # can show that it is the 5th floor (lib.plan_floors_by_the_set), and then the title says so
        toks = {x for x in tokens_in(sheet_title or "")[0] if x in ("GROUND", "FOUNDATION") or f"level {x[6:]}" not in said.names
                and re.search(rf"(?<![\w./-])0?{x[6:]} FLOOR\b(?! PLANS)", str(sheet_title or ""), re.I)}
    if toks == {"ROOF", "BULKHEAD"}:
        return "ROOF"                       # the walls of a bulkhead drawn on the roof plan stand on the roof
    return toks.pop() if len(toks) == 1 else None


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
def ink_lf(payload: Dict[str, Any]) -> float:
    """The feet of wall ink a "not_measured" row names: drawn, in no wall's length."""
    return float(payload.get("lf") or 0.0)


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
#: a row for wall-layer ink that is in no counted wall (one per drawing and reason): what, feet, places and why
NOT_MEASURED = "not_measured"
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
    "person": "type answered by a person for walls with no tag",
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


def _legend_says(legend: Dict[str, Any], tag: Any) -> Dict[str, Any]:
    """What the legend's words say of a wall's tag (lib.plan_wall_evidence): block, a tag of several walls, or a tag the
    legend does not have. {} for a wall with no tag or a legend that was not read."""
    from lib.plan_walls_unlayered import is_wall_tag, norm_tag
    if not tag or not is_wall_tag(str(tag)):
        return {}
    t = norm_tag(str(tag))
    mine = [r for r in legend.get("rows") or [] if r["tag"] == t]
    out: Dict[str, Any] = {}
    if t in (legend.get("block") or []):
        out["legend_block"] = True
    if len({r["thickness_in"] for r in mine}) > 1:
        out["legend_rows"] = [{"thickness_in": r["thickness_in"], "says": r.get("describes") or r.get("text") or "",
                               **({"fill": r["fill"]} if r.get("fill") else {})} for r in mine]
    if legend.get("tags") and not mine and t not in legend["tags"]:
        out["legend_missing"] = True
    return out


def tag_mismatch(c: Dict[str, Any], page: Dict[str, Any]) -> Dict[str, Any]:
    """The question of a painted wall whose tag is drawn otherwise (lib.plan_layer_questions MISMATCH_Q), or {}: a tag of
    another KIND of wall is the architect's to settle, and an entry with several thicknesses gives none to ask about. A
    CONCRETE wall is counted by the thickness it is drawn, whatever its type is called: Yes and No would give the same feet, so
    nobody is asked (2026-12-26); its line says the legend and the drawing differ and to ask the architect."""
    if (not c.get("wall_kind") or "concrete" in (c["wall_kind"], c.get("legend_kind")) or len(c.get("legend_in") or ()) != 1):
        return {}
    t = round(float(c["measured_in"]) * 2) / 2.0
    return {"tag_mismatch": {"tag": c["tag"], "drawn_in": c["measured_in"],
                             "legend": {"sheet": page.get("sheet_number"), "page": page.get("page_number"), "thick_in": c["legend_in"][0],
                                        "thick_from": "the legend printed on that sheet"}},
            "mismatch_key": f"MISMATCH:{c['tag']}:{t:g}"}


def wall_rows(result: Dict[str, Any], page: Dict[str, Any], *,
              track: Optional[str] = None, beside: Iterable[Optional[str]] = ()) -> List[Dict[str, Any]]:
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
    floor = floor_of(page.get("sheet_title"), beside)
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
    vps = list(result.get("viewports") or [])

    def drawing_of(title, rect=None) -> Dict[str, Any]:
        """The drawing a thing stands in: the one of its title, and among several of one title (or of none) the one whose
        own box holds it - never the last one read (2026-12-24: a second drawing with no title blanked a floor's scale)."""
        same = [v for v in vps if v["title"] == title]
        if len(same) > 1 and rect:
            c = ((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2)
            held = [v for v in same if v.get("bbox") and _in_box(c[0], c[1], v["bbox"])]
            same = sorted(held, key=lambda v: (v["bbox"][2] - v["bbox"][0]) * (v["bbox"][3] - v["bbox"][1])) or same
        good = [v for v in same if v.get("scale")]
        return (same[:1] if same and same[0].get("scale") else good[:1] or same[:1] or [{}])[0]

    def scale_at(title, rect=None) -> str:
        return drawing_of(title, rect).get("scale") or ""

    #: the drawing's box on the page: a painted read's extent (the column census counts the structural plan's columns
    #: inside it, lib.plan_column_proof)
    def vbox_at(title, rect=None):
        return drawing_of(title, rect).get("bbox")
    leg_rows = (result.get("legend") or {}).get("rows") or []

    def legend_fill(tag, thick):
        """"concrete" / "framed": the fill of the legend's swatch of `tag` at this thickness (plan_walls_ink marks it on
        the legend row), or None when no swatch of it was read."""
        mine = [r for r in leg_rows if r.get("fill") and str(r["tag"]).upper() == str(tag or "").upper()]
        at = [r for r in mine if abs(r["thickness_in"] - thick) <= 0.75] or mine
        fills = {r["fill"] for r in at}
        return fills.pop() if len(fills) == 1 else None
    for w in result.get("walls") or []:
        xs = [r[0] for r in w["pieces"]] + [r[2] for r in w["pieces"]]
        ys = [r[1] for r in w["pieces"]] + [r[3] for r in w["pieces"]]
        out.append(row(WALL, w["status"], wall_type=w.get("type"), lf=w["lf"],
                       drawn_lf=w["drawn_lf"], joint_lf=w["joint_lf"], opening_lf=w["opening_lf"],
                       thick_in=w["thick_in"], axis=w["axis"],
                       rect=[min(xs), min(ys), max(xs), max(ys)], pieces=w["pieces"],
                       tags=w["tags"], apartments=w.get("apartments"),
                       **({"quads": w["quads"], "skew_deg": w["skew_deg"]} if w.get("quads") else {}),
                       # drawn curved or at an angle (lib.plan_walls_offaxis): its length is its centre line's
                       **({"shape": w["shape"]} if w.get("quads") and w.get("shape") else {}),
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
                       # filled with concrete / block (fill_of): never offered a framed type
                       **({"fill": w["fill"]} if w.get("fill") else {}),
                       # the lines drawn along its faces on other layers (lines_beside): the legend is compared with them too
                       **({"beside": w["beside"]} if w.get("beside") else {}),
                       # an untagged wall between two tags of different types (split_types): asked which it is
                       **({"between_types": w["between_types"]} if w.get("between_types") else {}),
                       # ... with drawn doors or windows between it and them: said only where they were found
                       **({"between_openings": True} if w.get("between_openings") else {}),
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
                       viewport=w.get("viewport"), scale_text=scale_at(w.get("viewport"), w["pieces"][0] if w["pieces"] else None),
                       why=w.get("why") or "",
                       **_legend_says(result.get("legend") or {}, w.get("type")),
                       **({"legend_fill": legend_fill(w.get("type"), w["thick_in"])}
                          if w.get("type") and legend_fill(w.get("type"), w["thick_in"]) else {}),
                       # a wall with no type on a set with no paint: the legend entries of its thickness, to ask about
                       **({"type_choices": [{"tag": r["tag"], "says": r.get("describes") or r.get("text") or "",
                                             "thickness_in": r["thickness_in"]}
                                            for r in leg_rows if abs(r["thickness_in"] - w["thick_in"]) <= 0.75]}
                          if result.get("source") and not w.get("kind") and w["status"] == "untyped"
                          and w.get("proof_by") else {}),
                       **({"source": result["source"], "proof_share": w.get("proof_share"), "proof_by": w.get("proof_by"),
                           "measured_type": w.get("measured_type"), "type_note": w.get("type_note"),
                           "unlayered_version": UNLAYERED_VERSION, "viewport_box": vbox_at(w.get("viewport"), w["pieces"][0] if w["pieces"] else None)}
                          if result.get("source") else {}),
                       # a painted set (plan_walls_ink): what kind of body the paint drew, and what is in doubt about it
                       **({"wall_kind": w["kind"], "type_by": w.get("type_by"), "stub": w.get("stub"),
                           "free_ends": w.get("free_ends") or [], "furring_of": w.get("furring_of"),
                           # framing on a column's face that continues this wall's line: its length goes with this wall,
                           # once (feet; plan_walls_ink.face_pieces_of) - `lf` stays the wall's own measured length
                           **({"lf_on_column_faces": w["lf_on_column_faces"]} if w.get("lf_on_column_faces") else {}),
                           "room_check": w.get("room_check"), "thick_note": w.get("thick_note"), "thick_by": w.get("thick_by"),
                           **({"tag_conflict": w["tag_conflict"]} if w.get("tag_conflict") else {}),
                           # tagged a type of the same kind that the legend draws in another thickness: asked, as on layers
                           **(tag_mismatch(w["tag_conflict"], page) if w.get("tag_conflict") and w["status"] == UNTYPED else {}),
                           # a painted wall whose type the drawing does not show: the legend entries of its thickness, quoted
                           **({"type_options": w["type_options"] if w.get("type_options") is not None else
                                               [{"tag": r["tag"], "says": r.get("describes") or r.get("text") or "",
                                                 "thickness_in": r["thickness_in"],
                                                 **({"fill": r["fill"]} if r.get("fill") else {})}
                                                for r in leg_rows if abs(r["thickness_in"] - w["thick_in"]) <= 0.75]}
                              if w["status"] == "untyped" and w.get("proof_by") else {})} if w.get("kind") else {})))
    types_here = {str(t): [float(x) for x in th] for t, th in ((result.get("legend") or {}).get("by_tag") or {}).items()}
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
                       # the wall types the legend on this very sheet defines: what a sheet without one is read against
                       **({"legend_types": types_here} if types_here else {}),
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
                       quad=c.get("quad"), viewport=c.get("viewport"), scale_text=scale_at(c.get("viewport"), c["rect"]),
                       viewport_box=vbox_at(c.get("viewport"), c["rect"]) or c.get("extent"),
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
                       **({"candidates": u["candidates"], "box": u.get("box")} if u.get("candidates") else {}),
                       # where its leader runs: is the wall it ends in of its type already (lib.plan_tag_said)?
                       **({"leaders": u["leaders"]} if u.get("leaders") and "crosses one wall and ends" in str(u["why"]) else {})))
    # the plan itself (the sheet's largest drawing, never a detail beside it) is a picture: said on its row (lib.plan_empty.pictures)
    def size(v):
        return (v["bbox"][2] - v["bbox"][0]) * (v["bbox"][3] - v["bbox"][1])
    largest = max([size(v) for v in (*(result.get("viewports") or ()), *refused) if v.get("bbox")], default=0.0)
    for k, v in enumerate(refused):
        out.append(row(REFUSED_VIEWPORT, REFUSED, viewport=v["title"], rect=v["bbox"], why=v["why"],
                       wall_line_paper_pt=v["wall_line_paper_pt"],
                       tags_in_it=sorted(in_refused.get(k, [])), **({"lf": v["lf"]} if v.get("lf") else {}),
                       **({"picture": True} if v.get("picture") and size(v) >= largest else {})))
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
    # WALL INK IN NO FIGURE, NAMED WITH ITS FEET (2026-12-24). LAST, so no other row's ordinal moves
    for m in result.get("not_measured") or []:
        out.append(row(NOT_MEASURED, REFUSED, what=m["what"], why=m["why"], lf=m["lf"], n=m["n"], places=m["places"],
                       viewport=m["viewport"], scale_text=scale_at(m["viewport"], (m["places"] or [None])[0]),
                       **({"tags": m["tags"]} if m.get("tags") else {})))
    # A PARAPET NOTE THAT NAMES NO WALL (2026-12-23), named with its words and why. LAST, so no other row's ordinal moves
    for n in result.get("parapet_notes") or []:
        if n.get("wall") is None:
            out.append(row(PARAPET_NOTE, UNATTACHED, text=n["text"], at=n["at"], height_in=n.get("height_in"),
                           why=n.get("why") or ""))
    # A PRINTED DIMENSION THE COUNT MISSES (2026-12-23): a line to check. LAST, so no other row's ordinal moves
    for q in result.get("dim_checks") or ():
        out.append(row(DIM_CHECK, CHECK, **{("line_at" if k == "line" else k): v for k, v in q.items()}))
    # NO SQUARE FOOT IN TWO ROWS, NO TAG LOST, and which other tags reach each wall: the evidence its last gate reads
    from lib import plan_wall_gate
    from lib.plan_takeoff_trades import pt_per_inch
    plan_wall_gate.facts(result, out, lambda r: pt_per_inch(r["payload"].get("scale_text")), lambda tag, x, y, why: row(
        UNATTACHED_TAG, UNATTACHED, tag=tag, at=[round(x, 1), round(y, 1)], why=why))
    for i, r in enumerate(out):
        r["ordinal"] = i
    return out


__all__ = ["MIN_FACE_IN", "MIN_T_IN", "LAYER_GAP_IN", "THICK_MARGIN_IN", "CENTER_TOL_IN", "THICK_TOL_IN",
           "SMALL_GAP_IN", "TYPED", "UNTYPED", "AMBIGUOUS", "PARAPET", "PARAPET_NOTE", "name_parapets", "height_in",
           "feet_inches", "Piece", "wall_lines", "bands",
           "opening_boxes", "read_tags", "attach", "join_runs", "absorb_short", "split_types", "scope_of",
           "apportion", "floor_walls", "figures", "floor_of", "wall_rows", "COLLECTION", "RECORD_TYPE",
           "WALLS_VERSION", "WALL", "COLUMN", "UNLISTED_LAYER", "OPEN", "NOT_COUNTED", "NOT_MEASURED", "FILL", "fill_strokes",
           "inside_perpendicular", "stair_flights", "is_stair_line", "merge_overlaps", "take_corners", "trim_joints", "unlisted_layers",
           "is_opening_layer", "dashed_share", "OPENING_WORDS",
           "prove_layers", "read_tags_on", "PROOF_MIN_PLACES", "is_wall_layer",
           "UNLISTED_MAX_T_IN", "UNLISTED_MIN_LF", "MEASURED", "REFUSED_VIEWPORT", "REFUSED_SHEET", "UNATTACHED_TAG", "REFUSED", "UNATTACHED", "partition_types", "reconcile", "colours", "render"]
