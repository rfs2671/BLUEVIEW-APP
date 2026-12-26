"""IS A DOOR OR WINDOW DRAWN HERE? - the second fact an excused place rests on (lib.plan_lookalikes).

"None is drawn there" is said only when it can be known. Offices name their layers as they like (A-DOOR, XR-PLAN$0$A-DOOR,
AE-DOOR, A-DOOR_NEW, A-WALL-STOR), and some draw a door on the wall layer. So the ink that COULD be an opening is:

  * every line on a layer whose name says door, window, glass, storefront ... in any office's spelling;
  * two parallel lines a wall's thickness apart or less (a leaf, a frame, a sliding panel, a window's glass) on a layer whose
    name says nothing the app knows (0, WHITE, X-14): what that layer holds is not known;
  * every door swing, on whatever layer: an arc of a quarter turn or so, of a door's size, with all the floor it sweeps.

Only a layer named in the closed list of OTHER things (walls, floors, fixtures, notes ...) is known to hold no opening."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: a word of a layer's name that says opening (whole words, any office's spelling)
OPENING_WORD = re.compile(
    r"DOORS?|DRS?|DOR|WINDOWS?|WNDWS?|WDWS?|WIND|WIN|WND|GLAZ(?:ING|E)?|GLASS|GLS|STOR|STRF|STFR|STOREFRONTS?|SF|CURT(?:AIN)?|CW|CWAL|"
    r"CURTAINWALL|OPENINGS?|OPNGS?|OPNS?|OPEN|FENE?S?(?:TRATION)?|FENS|SASH|SILLS?|JAMBS?|LEAF|LEAVES|SWING|GATES?|SHUTTERS?|LOUVERS?|SKYLIGHTS?|"
    r"ENTR(?:Y|ANCE)?|FRAMES?|HATCHWAY")
#: a word that says the layer is writing: a door TAG's layer is not the door
WRITING_WORD = re.compile(r"ANNO|ANN|IDEN|IDENT|TAGS?|TEXTS?|TXT|DIMS?|DIMENSIONS?|NOTES?|LEGN|LEGENDS?|KEYN|KEYNOTES?|SCHD|SCHEDULES?|LABELS?|LABL|"
                          r"LEADERS?")
#: the closed list of other things a layer is named for
OTHER_WORD = re.compile(
    r"WALLS?|WAL|PART|PARTITIONS?|PATT|HATCH(?:ES)?|HTCH|FULL|PRHT|FIRE|FLOR|FLOORS?|FLR|FIXT|FIXTURES?|PLUMB(?:ING)?|PLMB|PLBG|PFIX|SANR|DOMW|TOIL|TPTN|"
    r"FURN|FURNITURE|GRIDS?|COLS?|COLUMNS?|BEAMS?|JOIS|JOISTS?|STRS?|STAIRS?|HRAL|RAIL|RAILS?|RAILINGS?|EVTR|ELEV|ELEVATORS?|CLNG|CEIL|CEILINGS?|RCP|SOFF|SOFFITS?|ROOF|"
    r"LITE|LIGHTS?|LIGHTING|EQPM|EQUIP(?:MENT)?|APPL|APPLIANCES?|CASE|CASEWORK|MILL|MILLWORK|CABINETS?|COUNTERS?|AREA|AREAS|ROOMS?|ROOMNAMES?|SPACES?|INSUL|INSULATION|"
    r"SITE|TREES?|PLNT|LANDSCAPE|PROP|TOPO|PARKING|PRKG|PAVING|SIDEWALKS?|SYMB?S?|SYMBOLS?|TTLB|TITLE|TITLEBLOCK|TBLK|REVS?|REVC|REVISIONS?|NPLT|BUBBLES?|REFR|BORDERS?|BRDR|SHBD|MECH|HVAC|DUCTS?|ELEC|POWR|POWER|SPKL|SPRINKLERS?|SLAB|SLABS|CONC|CONCRETE|"
    r"FNDN|FOUNDATIONS?|STEEL|STL|CMU|BRICK|STUDS?|VPORT|VIEWPORTS?|DEFPOINTS|OTLN|SHAFTS?|CHASES?|CORE|SECTIONS?|SIGNS?|TABLES?|PROPERTY")


def layer_words(layer: Any) -> List[str]:
    """the words of a layer's own name, without the drawing it came from (XR-PLAN|A-DOOR, XR-PLAN$0$A-DOOR)"""
    return [w for w in re.split(r"[^A-Z]+", re.split(r"\||\$\d+\$", str(layer or "").upper())[-1]) if w]


def holds_other_things(layer: Any) -> bool:
    """a layer named for other things and not for writing: a circle on it (a detector, a fixture) is one of them, no tag"""
    return layer_says(layer) == "other" and not any(WRITING_WORD.fullmatch(w) for w in layer_words(layer))


def layer_says(layer: Any) -> str:
    """"opening" | "other" | "" (nothing the app knows). A name that says door AND writing (A-DOOR-IDEN) is writing."""
    words = layer_words(layer)
    if any(WRITING_WORD.fullmatch(w) for w in words):
        return "other"
    if any(OPENING_WORD.fullmatch(w) for w in words):
        return "opening"
    return "other" if any(OTHER_WORD.fullmatch(w) for w in words) else ""


# ── a door's swing ─────────────────────────────────────────────────────────
#: the leaf of a door on a plan, in points: 2'-0" at 1/8" = 1'-0" is 18, 6'-0" at 1/4" is 108
LEAF_PT = (13.0, 115.0)
SWEEP_DEG = (38.0, 190.0)
_STEP_DEG = 48.0            # the most one drawn piece of an arc turns


def _runs(page) -> List[Tuple[str, List[Tuple[float, float]]]]:
    """(layer, the points of one pen-down run, curves flattened), and the arcs a CAD export broke into loose strokes joined
    again end to end on their layer"""
    from lib import plan_openings as op
    out: List[Tuple[str, List[Tuple[float, float]]]] = []
    loose: Dict[str, List[Tuple[Tuple[float, float], Tuple[float, float]]]] = {}
    for d in page.drawings:
        layer, run = str(d.get("layer") or ""), []

        def close(run):
            if len(run) == 2:
                if 0.3 < math.dist(run[0], run[1]) <= 40.0:
                    loose.setdefault(layer, []).append((run[0], run[1]))
            elif len(run) > 2:
                out.append((layer, run))
        for it in d.get("items") or []:
            pts = op._curve_points(it) if it[0] == "c" else [tuple(p) for p in it[1:3]] if it[0] == "l" else []
            if not pts:
                continue
            if run and math.dist(run[-1], pts[0]) > 0.05:
                close(run)
                run = []
            run = run + pts[1:] if run else list(pts)
        close(run)
    for layer, segs in loose.items():
        out += [(layer, r) for r in _joined(segs)]
    return out


def _joined(segs) -> List[List[Tuple[float, float]]]:
    """loose strokes as chains, through the points where exactly two of them meet"""
    key = lambda p: (round(p[0] * 2), round(p[1] * 2))
    at: Dict[Any, List[int]] = {}
    for i, (a, b) in enumerate(segs):
        at.setdefault(key(a), []).append(i)
        at.setdefault(key(b), []).append(i)
    used, out = set(), []
    for i in range(len(segs)):
        if i in used:
            continue
        used.add(i)
        chain = [segs[i][0], segs[i][1]]
        for grow_end in (True, False):
            while len(chain) < 400:
                p = chain[-1] if grow_end else chain[0]
                here = at.get(key(p), ())
                j = next((j for j in here if j not in used), None) if len(here) == 2 else None
                if j is None:
                    break
                used.add(j)
                a, b = segs[j]
                q = b if key(a) == key(p) else a
                chain.append(q) if grow_end else chain.insert(0, q)
        if len(chain) >= 4:
            out.append(chain)
    return out


def _circle(a, b, c) -> Optional[Tuple[float, float, float]]:
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-6:
        return None
    A, B, C = a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, c[0] ** 2 + c[1] ** 2
    x = (A * (b[1] - c[1]) + B * (c[1] - a[1]) + C * (a[1] - b[1])) / d
    y = (A * (c[0] - b[0]) + B * (a[0] - c[0]) + C * (b[0] - a[0])) / d
    return x, y, math.dist((x, y), a)


def _bends(run) -> List[List[Tuple[float, float]]]:
    """the stretches of a run that keep turning the same way, a little at every point: its arcs"""
    out, cur, way = [], [], 0
    for i in range(1, len(run) - 1):
        a, b, c = run[i - 1], run[i], run[i + 1]
        t = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]))
        t = (t + 180.0) % 360.0 - 180.0
        side = 0 if abs(t) < 0.4 or abs(t) > _STEP_DEG else (1 if t > 0 else -1)
        if side and side == way:
            cur.append(c)
            continue
        if len(cur) >= 4:
            out.append(cur)
        cur, way = ([a, b, c], side) if side else ([], 0)
    if len(cur) >= 4:
        out.append(cur)
    return out


def swings(page) -> List[Dict[str, Any]]:
    """[{"x", "y" (the hinge), "r" (the leaf), "arc" (its points), "layer"}] - every arc drawn like a door's swing"""
    got = getattr(page, "_drawn_swings", None)         # (_door_swings is lib.plan_door_leaves' own)
    if got is not None:
        return got
    from lib.plan_space_layers import is_removal_layer
    got, seen = [], set()
    for layer, run in _runs(page):
        if is_removal_layer(layer):
            continue
        for arc in _bends(run):
            c = _circle(arc[0], arc[len(arc) // 2], arc[-1])
            if c is None or not LEAF_PT[0] <= c[2] <= LEAF_PT[1]:
                continue
            x, y, r = c
            if any(abs(math.dist((x, y), p) - r) > max(0.6, 0.03 * r) for p in arc):
                continue
            sweep = sum(2 * math.degrees(math.asin(min(1.0, math.dist(p, q) / (2 * r)))) for p, q in zip(arc, arc[1:]))
            key = (round(x), round(y), round(r))
            if SWEEP_DEG[0] <= sweep <= SWEEP_DEG[1] and key not in seen:
                seen.add(key)
                got.append({"x": x, "y": y, "r": r, "arc": arc, "layer": layer})
    try:
        page._drawn_swings = got
    except Exception:
        pass
    return got


# ── the ink ────────────────────────────────────────────────────────────────
Seg = Tuple[Tuple[float, float], Tuple[float, float], bool]


def ink(page) -> List[Seg]:
    """[(a, b, known)]: every segment that is, or could be, an opening. `known`: the drawing says so (its layer's name, or a
    swing); not known: the layer's name says nothing. A swing brings the floor its leaf sweeps (spokes from the hinge)."""
    got = getattr(page, "_opening_ink", None)
    if got is not None:
        return got
    from lib import plan_openings as op
    from lib.plan_space_layers import is_removal_layer
    says: Dict[str, str] = {}
    out: List[Seg] = []
    for d in page.drawings:
        layer = str(d.get("layer") or "")
        if layer not in says:
            says[layer] = "other" if is_removal_layer(layer) else layer_says(layer)
        if says[layer] == "other":
            continue
        for it in d.get("items") or []:
            pts = op._curve_points(it, 4) if it[0] == "c" else [tuple(p) for p in it[1:3]] if it[0] == "l" else []
            out += [(a, b, says[layer] == "opening") for a, b in zip(pts, pts[1:])]
    for s in swings(page):
        out += [(a, b, True) for a, b in zip(s["arc"], s["arc"][1:])]
        out += [((s["x"], s["y"]), p, True) for p in s["arc"]]
    try:
        page._opening_ink = out
    except Exception:
        pass
    return out


def dist(x: float, y: float, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    k = 0.0 if not n else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / n))
    return math.hypot(x - a[0] - k * dx, y - a[1] - k * dy)


def nearest(segs: Sequence[Seg], x: float, y: float, own: Optional[Sequence[float]] = None) -> Optional[float]:
    """how far the nearest ink that could be an opening stands from (x, y); None when there is none. `own`: the outline round
    the place itself is the tag and not an opening, whatever layer it is on."""
    def mine(a, b):
        return own is not None and all(own[0] - 1 <= p[0] <= own[2] + 1 and own[1] - 1 <= p[1] <= own[3] + 1 for p in (a, b))
    return min((dist(x, y, a, b) for a, b, known in segs if not mine(a, b)), default=None)


#: two lines that may be one opening: as long as a small window or a wide door, and no farther apart than a wall is thick
PAIR_LONG_PT, PAIR_APART_PT = (9.0, 130.0), (0.6, 14.0)


def _paired(a: Seg, others: Sequence[Seg]) -> bool:
    (x0, y0), (x1, y1), _k = a
    n = math.hypot(x1 - x0, y1 - y0)
    if not PAIR_LONG_PT[0] <= n <= PAIR_LONG_PT[1]:
        return False
    ux, uy = (x1 - x0) / n, (y1 - y0) / n
    for (p0, q0), (p1, q1), _j in others:
        m = math.hypot(p1 - p0, q1 - q0)
        if not n / 1.4 <= m <= n * 1.4 or abs(ux * (q1 - q0) - uy * (p1 - p0)) > 0.06 * m:
            continue
        s, t = sorted(((p0 - x0) * ux + (q0 - y0) * uy, (p1 - x0) * ux + (q1 - y0) * uy))
        gap = abs((p0 - x0) * uy - (q0 - y0) * ux)
        if PAIR_APART_PT[0] <= gap <= PAIR_APART_PT[1] and min(n, t) - max(0.0, s) >= 0.6 * max(n, m):
            return True
    return False


def drawn_within(segs: Sequence[Seg], x: float, y: float, reach: float, own: Optional[Sequence[float]] = None) -> bool:
    """is a door or window drawn, or possibly drawn, within `reach` of (x, y)?"""
    loose = []
    for s in segs:
        a, b, known = s
        if min(a[0], b[0]) > x + reach or max(a[0], b[0]) < x - reach or min(a[1], b[1]) > y + reach or max(a[1], b[1]) < y - reach:
            continue
        if own is not None and all(own[0] - 1 <= p[0] <= own[2] + 1 and own[1] - 1 <= p[1] <= own[3] + 1 for p in (a, b)):
            continue
        if dist(x, y, a, b) > reach:
            continue
        if known:
            return True
        loose.append(s)
    return any(_paired(s, loose) for s in loose)
