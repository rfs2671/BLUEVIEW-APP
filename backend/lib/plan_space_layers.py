"""Apartment membership from the PDF's own CAD LAYERS - the primary path.

Measured 2026-09-21/22 on A-103.00, A-100.01 and A-101.00: every sheet carries
its CAD layers as PDF optional content, and the wall layer is the walls - no
dimension strings, no dashed linework, no furniture on it - with doorways as
clean gaps. Scored against render-read truth on 47 items: 47 correct, 0 wrong
(the geometric pipeline: 29 correct, 0 wrong, 18 refused on A-101.00).

1. LAYERS by National CAD Standard name: a discipline letter, a dash, the
   major group WALL / GLAZ / DOOR in any case, optional minor groups - except
   annotation modifiers (A-DOOR-IDEN is door TAGS, not doors).
2. VALIDATION per sheet: the fraction of axis-aligned wall-layer length with a
   parallel partner face between 2in and the legend's thickest wall must reach
   PAIR_MIN. No wall layer, or below it: the caller falls back to geometry.
3. BARRIERS = wall-layer + glazing-layer lines (the walls' own hatch included).
4. DOORWAYS = gaps in a wall-layer face line no wider than the widest door on
   the set's door schedule, confirmed by door-layer geometry IN the gap
   (overlapping its span and crossing its line - a door's arc and leaf start
   at the hinge on the jamb). The two faces' gaps are paired and sealed.
5. PINHOLES: an enclosed free region narrower than the legend's thickest wall
   is barrier - the strip between a window's glass lines was a doorless
   0.8 sq ft "room" that 19 PTAC units resolved to before this rule.
6. ROOMS = regions with every doorway sealed; the GRAPH joins them through
   doorways. OUTDOORS = regions connected to the page edge, nothing else.
   COMMON = a room with no tag that a doorway joins to >= 2 unit rooms, or
   that prints CORRIDOR / LOBBY / STAIR. Without common and outdoor rooms, a
   connected group holding one unit's tag is that unit; two or more -> every
   room in it UNKNOWN (refused); none -> non-unit.
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Optional, Sequence

import numpy as np
from scipy import ndimage

from lib import plan_cells as pc
from lib.plan_sheet import (CELL_IN, PT_PER_INCH, edge_regions, net_by_tag,
                            plan_unit_tags, rasterise, room_names,
                            thickest_legend_wall_in)

log = logging.getLogger(__name__)

PAIR_MIN = 0.5            # validation: half the wall-layer length has a partner
COMMON_WORDS = ("CORRIDOR", "LOBBY", "STAIR", "STAIRS", "STAIRWAY", "VESTIBULE")
ANNOTATION = {"IDEN", "TEXT", "DIMS", "DIM", "NOTE", "NOTES", "ANNO", "PATT"}

# ── THE CLOSED LAYER VOCABULARY (2026-12-23, walls on any set) ──────────────
# A layer is a wall layer ONLY when its own name - after every xref prefix - is one of these, and never by a
# guess at what an unknown name means. Every other layer that draws paired faces is ASKED about, once per set
# (lib.plan_layer_questions), and a floor holding one is never confirmed until a person has answered.
#   NCS     <discipline>-WALL[-minor...]   every minor in WALL_MINORS (A-WALL, A-Wall, A-WALL-FULL, I-WALL-PRHT,
#           A-WALL-EXST, A-WALL-DEMO - ink to be removed is still dropped by is_removal_layer). A minor that names
#           annotation (A-WALL-IDEN / -PATT / -DIMS) is not a wall; ANY OTHER minor (A-Wall-Hidden, A-Wall-Open,
#           A-WALL-CNTR, A-WALL-HEAD) is not a wall layer by name either: it is asked about.
#   PLAIN   WALL, WALLS, PARTITION, PARTITIONS   (layered set A draws its walls on "PARTITION" and "WALL")
# XREF PREFIXES: "<xref>|<layer>" (an attached reference) and "<xref>$0$<layer>" (a bound one) - the layer is the part
# after the last "|" and the last "$<n>$".
PLAIN_ROLES = {"WALL": "wall", "WALLS": "wall", "PARTITION": "wall", "PARTITIONS": "wall"}
#: A LAYER'S ROLE IS DECIDED ONCE (ruled 2026-12-23): a layer whose WHOLE own name is one of these words has that role,
#: for every reader (role_of, ncs_role_of, lib.plan_walls.opening_role) - layered set A's DOORS, WINDOW and PARTITION
PLAIN_OTHER_ROLES = {"DOOR": "door", "DOORS": "door", "WINDOW": "glaz", "WINDOWS": "glaz", "GLAZING": "glaz",
                     "COLUMN": "column", "COLUMNS": "column", "COL": "column", "COLS": "column"}


def plain_role(layer_name):
    """The role of a layer named plainly (the whole own name one word of PLAIN_ROLES / PLAIN_OTHER_ROLES), else None."""
    u = own_layer_name(layer_name).upper()
    return PLAIN_ROLES.get(u) or PLAIN_OTHER_ROLES.get(u)
#: the NCS minors (and status fields) of a wall layer that still draws this floor's walls
WALL_MINORS = frozenset("""FULL PRHT PART PARTIAL MOVE EXTR EXT EXTERIOR INTR INT INTERIOR CORE SHFT FIRE RATE RATED
    CMU MASN CONC STUD MTL GYP NEW NEWW N EXST EXIST EXISTING E DEMO D""".split())

_BOUND_XREF = re.compile(r"^.*\$\d+\$")


def own_layer_name(layer_name) -> str:
    """A layer's own name: every xref prefix taken off ("BASE|A-WALL" and "BASE$0$A-WALL" are A-WALL)."""
    short = (layer_name or "").split("|")[-1].strip()
    return _BOUND_XREF.sub("", short).strip()


def ncs_role_of(layer_name):
    """'wall' / 'glaz' / 'door' / None for an NCS layer name, as every reading but the wall count has always read it
    (the room outlines, the plan's extent for registration, the structural wall check): the part after the last "|",
    any minor but annotation. The WALL COUNT reads role_of, the closed vocabulary. A plainly named layer has the role
    its name says, for this reader as for every other (plain_role)."""
    plain = plain_role(layer_name)
    if plain:
        return plain
    short = (layer_name or "").split("|")[-1].strip()
    m = re.fullmatch(r"([A-Za-z])-(WALL|GLAZ|DOOR)((?:-[A-Za-z0-9]+)*)", short,
                     re.I)
    if not m:
        return None
    minors = {x.upper() for x in m.group(3).split("-") if x}
    if minors & ANNOTATION:
        return None
    return m.group(2).lower()


def role_of(layer_name):
    """'wall' / 'glaz' / 'door' / None for a layer name in the closed vocabulary (NCS, or a plain WALL / PARTITION),
    after every xref prefix. A wall layer's every minor is in WALL_MINORS; doors and glazing read as ncs_role_of."""
    short = own_layer_name(layer_name)
    plain = plain_role(layer_name)
    if plain:
        return plain
    m = re.fullmatch(r"([A-Za-z])-(WALL|GLAZ|DOOR)((?:-[A-Za-z0-9]+)*)", short,
                     re.I)
    if not m:
        return None
    minors = {x.upper() for x in m.group(3).split("-") if x}
    if minors & ANNOTATION:
        return None
    if m.group(2).upper() == "WALL" and not minors <= WALL_MINORS:
        return None
    return m.group(2).lower()


#: LAYERS THAT ARE NOT WALLS BY NAME - a closed list too: a layer whose own name holds one of these WORDS (split on
#: "-", "_", "." and spaces) is never asked about. Anything else that draws paired faces is asked. The plumbing fixtures
#: (BATH ... VANITY, 2026-12-23) are a fixture's outline: layered set A's BATH layer draws a service sink.
NOT_WALL_WORDS = frozenset("""
    DOOR DOORS GLAZ GLAZING WINDOW WINDOWS WIND
    DIM DIMS DIMENSION DIMENSIONS TEXT ANNO NOTE NOTES IDEN TAG TAGS SYMB SYMBOL SYMBOLS KEYN
    HATCH HATCHING PATT PATTERN POCHE
    GRID GRIDS COLS COLUMN COLUMNS
    FURN FURNITURE EQPM EQUIP EQUIPMENT FIXT FIXTURE FIXTURES PFIX PLUMB PLUMBING CASE CASEWORK MILLWORK APPL
    BATH BATHS BATHTUB BATHTUBS TUB TUBS SINK SINKS WC WCS TOILET TOILETS LAV LAVS LAVATORY LAVATORIES SHOWER SHOWERS
    URINAL URINALS VANITY VANITIES
    STAIR STAIRS STRS RAIL RAILS RAILING HRAL ELEV ELEVATOR
    CLNG CEILING ROOF SITE PROP PROPERTY LOT BOUNDARY LANDSCAPE PLNT
    TTLB TITLE BORDER VIEWPORT VPORT DEFPOINTS XREF
    ROOM ROOMS AREA AREAS NPLT
    FLOR FLOOR FINISH FNSH
    TABLE TABLES KITCHEN CABINET CABINETS COUNTER COUNTERS LIGHTS LIGHTING SILL SILLS
    ABOVE BELOW OVHD OVERHEAD HIDDEN HIDD DASHED DASH
    SECT SECTION SECTIONS CUT ZONE ZONES ZON UTILITY UTILITIES UTIL ELEC ELECTRICAL MECH HVAC
    CLOUD CLOUDS REVCLOUD REVISION REVISIONS DELTA TOPO CONTOUR CONTOURS ADJ ADJACENT NEIGHBOR NEIGHBOUR
""".split())
#: the NCS disciplines that never draw an architect's wall: civil, electrical, fire protection, general, hazardous,
#: landscape, mechanical, plumbing, equipment, telecom, survey, distributed energy, contractor (E-Elec, G-IMPT, P-FIXT,
#: Z-Zon-Deduc). A (architectural), I (interiors), S (structural) and X (other) are not on this list.
NOT_WALL_DISCIPLINES = frozenset("CEFGHLMPQTVWZ")
_NCS_DISCIPLINE = re.compile(r"^([A-Z])[A-Z]?-[A-Z]")
#: the words of a layer that annotates or fills walls rather than drawing them: a wall layer carrying one of these
#: (A-WALL-PATT, WALL HATCH, A-WALL-DIMS) is known not to be walls. A wall layer carrying any OTHER not-wall word
#: (A-WALL-ABOVE, WALL-ROOF) is not known either way: it is asked, never dropped.
ANNOTATION_WORDS = frozenset("""DIM DIMS DIMENSION DIMENSIONS TEXT ANNO NOTE NOTES IDEN TAG TAGS SYMB SYMBOL SYMBOLS KEYN
    HATCH HATCHING PATT PATTERN POCHE NPLT DEFPOINTS""".split())

#: a layer name's words: split at separators, at a lower-to-upper change (propertyLINES) and around digits (STAIR1).
#: LIGHT is not a word of the list: "LIGHT-LINE" is a lineweight, and a lineweight says nothing about what it draws.
_WORDS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")


def is_known_not_wall(layer_name) -> bool:
    """True when the layer's own name says what it is and it is not a wall (doors, dimensions, hatch, columns...)."""
    short = own_layer_name(layer_name)
    if not short:
        return False
    words = [w.upper() for w in _WORDS.findall(short)]
    if any(w in PLAIN_ROLES for w in words):
        # named for walls: known not to be walls only when it says it annotates or fills them
        return any(w in ANNOTATION_WORDS for w in words)
    m = _NCS_DISCIPLINE.match(short.upper())
    if m and m.group(1) in NOT_WALL_DISCIPLINES:
        return True
    return any(w in NOT_WALL_WORDS for w in words)


#: A LAYER WHOSE INK IS TO BE REMOVED - the one predicate every reading
#: shares (rulings 25, 37, 38, 2026-10-28): the layer's own name (after the
#: last xref "|") is TO REMOVE, or ends in the standard CAD status suffix
#: -DEMO (A-WALL-DEMO, A-DOOR-DEMO). An EXISTING layer is never one: -EXST,
#: EXISTING and P-Pipe-Existing are work that stays. role_of() does not
#: consult it: A-WALL-DEMO is still role "wall" there, so a reading that must
#: not count removed work asks is_removal_layer() as well.
REMOVAL_LAYER = re.compile(r"(?i)^(?:TO REMOVE|.*-DEMO)$")


def is_removal_layer(layer_name) -> bool:
    """True when `layer_name` (xref-prefixed or not) names ink to be removed."""
    return bool(REMOVAL_LAYER.match(own_layer_name(layer_name)))

def pair_fraction(segs, ppi, thick_in):
    """Fraction of axis-aligned wall length with a parallel face 2in..thick."""
    lo_pt, hi_pt = 2.0 * ppi, thick_in * ppi
    runs = {"v": [], "h": []}
    for x1, y1, x2, y2 in segs:
        if abs(x2 - x1) < 0.5 and abs(y2 - y1) > 0:
            runs["v"].append((x1, min(y1, y2), max(y1, y2)))
        elif abs(y2 - y1) < 0.5 and abs(x2 - x1) > 0:
            runs["h"].append((y1, min(x1, x2), max(x1, x2)))
    tot = cov = 0.0
    for ax, rr in runs.items():
        rr.sort()
        cs = np.array([r[0] for r in rr])
        for c, a, b in rr:
            tot += b - a
            i0, i1 = np.searchsorted(cs, c - hi_pt), np.searchsorted(cs, c + hi_pt)
            spans = sorted((max(a, s), min(b, e)) for c2, s, e in rr[i0:i1]
                           if lo_pt <= abs(c2 - c) <= hi_pt and min(b, e) > max(a, s))
            cur = None
            for s, e in spans:
                if cur is None or s > cur[1]:
                    if cur: cov += cur[1] - cur[0]
                    cur = [s, e]
                else:
                    cur[1] = max(cur[1], e)
            if cur: cov += cur[1] - cur[0]
    return (cov / tot if tot else 0.0), tot / ppi / 12

def face_gaps(segs, max_pt):
    """[(axis, coord, a, b)] gaps (0 < b-a <= max_pt) in wall-layer face lines."""
    lines = defaultdict(list)
    for x1, y1, x2, y2 in segs:
        if abs(x2 - x1) < 0.5 and abs(y2 - y1) > 0:
            lines[("v", round(x1 / pc.WALL_COLLINEAR_TOL_PT))].append(
                (x1, min(y1, y2), max(y1, y2)))
        elif abs(y2 - y1) < 0.5 and abs(x2 - x1) > 0:
            lines[("h", round(y1 / pc.WALL_COLLINEAR_TOL_PT))].append(
                (y1, min(x1, x2), max(x1, x2)))
    out = []
    for (ax, _k), rr in lines.items():
        rr.sort(key=lambda r: r[1])
        c = float(np.mean([r[0] for r in rr]))
        end = rr[0][2]
        for _c, a, b in rr[1:]:
            if a - end > pc.WALL_COLLINEAR_TOL_PT and a - end <= max_pt:
                out.append((ax, c, end, a))
            end = max(end, b)
    return out

def pair_doorways(gaps, thick_pt, door_boxes, reach_pt):
    """Pair face gaps across one wall; keep those with door-layer geometry.

    Returns ([doorway rect (x0,y0,x1,y1)], confirmed_gaps, unconfirmed_gaps).
    """
    used, doors, conf, unconf = set(), [], [], []
    def has_door(ax, c0, c1, a, b):
        # DOOR-LAYER GEOMETRY IN THE GAP (the stated rule): it overlaps the
        # gap's span AND crosses the gap's line. A real door's arc and leaf
        # start at the hinge on the jamb, so they always cross it. The first
        # version accepted anything within 56in of the line, and the 1B
        # bathroom's own door arc - 44in away - "confirmed" an 8in gap in the
        # bathroom's far wall, joining it to 1A (A-100.01, 2026-09-22).
        t = reach_pt
        for x0, y0, x1, y1 in door_boxes:
            if ax == "h":
                if x1 >= a - 1 and x0 <= b + 1 and y1 >= c0 - t and y0 <= c1 + t:
                    return True
            else:
                if y1 >= a - 1 and y0 <= b + 1 and x1 >= c0 - t and x0 <= c1 + t:
                    return True
        return False
    for i, (ax, c, a, b) in enumerate(gaps):
        if i in used:
            continue
        best = None
        for j, (ax2, c2, a2, b2) in enumerate(gaps):
            if j == i or j in used or ax2 != ax:
                continue
            if 0 < abs(c2 - c) <= thick_pt and min(b, b2) - max(a, a2) > 0.5 * min(b - a, b2 - a2):
                if best is None or abs(c2 - c) < abs(gaps[best][1] - c):
                    best = j
        if best is not None:
            c2, a2, b2 = gaps[best][1], gaps[best][2], gaps[best][3]
            lo_c, hi_c = min(c, c2), max(c, c2)
            aa, bb = min(a, a2), max(b, b2)
            if has_door(ax, lo_c, hi_c, aa, bb):
                used |= {i, best}
                doors.append((aa, lo_c, bb, hi_c) if ax == "h" else (lo_c, aa, hi_c, bb))
                conf += [gaps[i], gaps[best]]
                continue
        if has_door(ax, c, c, a, b):
            used.add(i)
            doors.append((a, c, b, c) if ax == "h" else (c, a, c, b))
            conf.append(gaps[i])
        else:
            unconf.append(gaps[i])
    return doors, conf, unconf


def validate(page, sheet: dict) -> dict:
    """Layer roles on the page and the validation verdict, no raster work."""
    roles = defaultdict(list)
    names = defaultdict(set)
    for s, layer in sheet["att"]:
        r = ncs_role_of(layer)
        if r:
            roles[r].append(s)
            names[r].add(layer.split("|")[-1])
    door_boxes = []
    for d in page.drawings:
        if ncs_role_of(d["layer"]) == "door":
            names["door"].add(d["layer"].split("|")[-1])
            door_boxes.append(d["rect"])
    thick_in = sheet.get("legend_wall_in") or thickest_legend_wall_in(sheet["words"])      # the set's legend, when the plan prints none
    frac, wall_ft = pair_fraction(roles["wall"], PT_PER_INCH, thick_in)
    ok = bool(roles["wall"]) and frac >= PAIR_MIN
    why = None if ok else ("no wall layer" if not roles["wall"]
                           else f"wall layer failed validation "
                                f"(paired fraction {frac:.2f} < {PAIR_MIN})")
    return {"ok": ok, "why": why, "pair_fraction": frac, "wall_ft": wall_ft,
            "roles": roles, "door_boxes": door_boxes, "thick_in": thick_in,
            "layer_names": {k: sorted(v) for k, v in names.items()}}


def build(page, sheet: dict, unit_tags: Sequence[str],
          widest_door_in: Optional[float]) -> dict:
    """Membership map from layers, or {"fallback": reason} when they fail."""
    v = validate(page, sheet)
    if not v["ok"]:
        return {"fallback": v["why"], "validation": v}
    if not widest_door_in:
        return {"fallback": "no door-schedule width to bound a doorway",
                "validation": v}
    roles, door_boxes, thick_in = v["roles"], v["door_boxes"], v["thick_in"]
    words, corners = sheet["words"], sheet["corners"]
    ppi = PT_PER_INCH
    lo, hi = corners.min(0) - 20, corners.max(0) + 20
    cell_pt = CELL_IN * ppi
    grid = rasterise(roles["wall"] + roles["glaz"], lo, hi, cell_pt)
    gaps = face_gaps(roles["wall"], widest_door_in * ppi)
    doors, _conf, unconf = pair_doorways(gaps, thick_in * ppi, door_boxes,
                                         CELL_IN * ppi)   # crosses the line
    for x0, y0, x1, y1 in doors:
        c0, r0 = int((x0 - lo[0]) / cell_pt), int((y0 - lo[1]) / cell_pt)
        c1, r1 = int((x1 - lo[0]) / cell_pt), int((y1 - lo[1]) / cell_pt)
        grid[max(r0, 0):r1 + 1, max(c0, 0):c1 + 1] = True
    # pinholes are wall
    labf, _nf = ndimage.label(~grid)
    edge_l = set(np.unique(np.concatenate(
        [labf[0], labf[-1], labf[:, 0], labf[:, -1]]))) - {0}
    filled = 0
    for L, sl in enumerate(ndimage.find_objects(labf), 1):
        if sl is None or L in edge_l:
            continue
        hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if min(hh, ww) * CELL_IN >= thick_in:
            continue
        grid[sl] |= labf[sl] == L
        filled += 1

    def to_cell(x, y):
        return int((y - lo[1]) / cell_pt), int((x - lo[0]) / cell_pt)
    lab, n = ndimage.label(~grid)
    h, w = lab.shape

    def lab_at(x, y):
        r, c = to_cell(x, y)
        return int(lab[r, c]) if 0 <= r < h and 0 <= c < w else 0

    edges = set()
    for x0, y0, x1, y1 in doors:
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        horiz = (x1 - x0) >= (y1 - y0)            # doorway along x -> step in y
        half = ((y1 - y0) if horiz else (x1 - x0)) / 2
        sides = []
        for sgn in (1, -1):
            got = 0
            for dd in np.arange(half + cell_pt, half + 30 * ppi, cell_pt / 2):
                got = lab_at(mx, my + sgn * dd) if horiz else lab_at(mx + sgn * dd, my)
                if got:
                    break
            sides.append(got)
        if sides[0] and sides[1] and sides[0] != sides[1]:
            edges.add(tuple(sorted(sides)))
    adj = defaultdict(set)
    for a_, b_ in edges:
        adj[a_].add(b_)
        adj[b_].add(a_)

    outdoors = edge_regions(lab)
    tags = plan_unit_tags(corners, words, unit_tags,
                          inside=lambda x, y: lab_at(x, y) not in outdoors
                          and lab_at(x, y) != 0)
    tag_room = {t: lab_at(x, y) for t, (x, y) in tags.items()}
    room_tags = defaultdict(list)
    for t, L in tag_room.items():
        if L:
            room_tags[L].append(t)
    rnames = room_names(lab, words, to_cell)
    common = set()
    for L in range(1, n + 1):
        if L in room_tags or L in outdoors:
            continue
        units_adj = {t for k in adj.get(L, ()) for t in room_tags.get(k, [])}
        nm = rnames.get(L, "")
        if len(units_adj) >= 2 or any(wd in nm.split() for wd in COMMON_WORDS):
            common.add(L)

    seen, groups = set(), []
    for L in range(1, n + 1):
        if L in seen or L in common or L in outdoors:
            continue
        stack, comp = [L], []
        seen.add(L)
        while stack:
            u = stack.pop()
            comp.append(u)
            for v_ in adj.get(u, ()):
                if v_ not in seen and v_ not in common and v_ not in outdoors:
                    seen.add(v_)
                    stack.append(v_)
        groups.append(comp)
    units, refused, incomplete, member = {}, [], {}, {}
    for comp in groups:
        tg = sorted({t for L in comp for t in room_tags.get(L, [])})
        if len(tg) == 1:
            for L in comp:
                member[L] = tg[0]
        elif len(tg) >= 2:
            refused.append((np.isin(lab, comp), ["UNKNOWN"] + tg))
            for t in tg:
                incomplete[t] = (f"UNKNOWN - its rooms reach "
                                 f"{[u for u in tg if u != t]} without passing "
                                 "through common area")
    for t in tags:
        if not tag_room.get(t):
            incomplete[t] = "tag sits on a barrier cell - no room"
    for t in sorted(tags):
        rooms = [L for L, u in member.items() if u == t]
        if rooms:
            units[t] = np.isin(lab, rooms)
    net = net_by_tag(words, tags)
    ratio = {t: (int(m.sum()) * CELL_IN ** 2 / 144, net.get(t))
             for t, m in units.items()}
    return {"method": "layers", "units": units, "refused": refused,
            "incomplete": incomplete, "ratio": ratio, "net": net,
            "closed_lab": lab, "public": np.isin(lab, sorted(common)),
            "grid": grid, "names": rnames, "outdoors": outdoors,
            "door_rooms": {int(x) for e in edges for x in e},
            "lo": lo, "cell_pt": cell_pt, "tags": tags, "validation": v,
            "doorways": len(doors), "unconfirmed_gaps": len(unconf),
            "pinholes_filled": filled, "common": sorted(common)}
