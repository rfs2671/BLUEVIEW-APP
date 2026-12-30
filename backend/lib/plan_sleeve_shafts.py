"""WHERE A FLOOR HAS NO SLAB TO PUT A HOLE IN: elevator shafts, stairs, chutes, the shafts of ducts and pipes, the openings the framing plan leaves, and past the
edge of the building.

    of_page(page)                 the names of them that one architect's plan prints. Kept by the reading
    of_floor(doc, seen, walls)    the areas of one floor, each with its outline, its kind and the sheets it comes from, and what could NOT be outlined
    add(docs, held, walls)        every floor with its "shafts", held against its holes, and in "checked" what they were held against and what not
    holds(hole, doc)              the areas one hole stands in, cuts into or stands at, and how far it goes past the edge (lib.plan_sleeve_engineer writes the lines)
    map_of(doc)                   the same for the screen where a person puts a hole: it asks while he moves it (frontend/src/utils/sleeveNear.js)

An outline comes from the framing plan (a slab opening it draws, or an area it crosses out) or from the architect's walls about a printed name. The name says what
it is; an outline without a name is "an opening". A name whose walls do not close about it gives no area: it is said that nothing was held against it. No area is
guessed from another floor, and a floor on which none was read is never said to be fine.

WHO MAY STAND WHERE. A duct in a duct shaft, a sprinkler or standpipe riser in a stair or at a chute, and a pipe in a shaft are where they belong: the drawings put
them there. A person is asked about each of them: what is added by hand is on no drawing.

Pure: a page or a document in, plain data out."""
from __future__ import annotations

import logging
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: the most a space about a name may measure (square feet), by kind: larger is a room
MOST_SF = {"elevator": 260.0, "stair": 320.0, "chute": 40.0, "shaft": 160.0}
#: a gap in the walls no wider than this is a crack of the reading, not a way out (inches)
CRACK_IN = 3.0
#: an elevator's doors are no swinging leaf and may not have been read as a door: a gap this wide in the walls of a shaft is taken as shut (inches)
LIFT_DOOR_IN = 48.0
#: a stair's name printed this near a flight that the framing plan leaves open is that flight's (inches)
NAME_BESIDE_IN = 48.0
#: the edge read from the walls is used when it has this share of the floor's columns and walls in it, of the rooms the plan names, and of the holes it draws
EDGE_HAS = 0.95
#: two outlines are one area when the smaller has this share of itself in the other
SAME = 0.5
#: an opening between the walls no wider than this is closed when the outer edge of the building is looked for (inches)
EDGE_GAP_IN = 60.0
#: a building is at least this large (square feet)
LEAST_SF = 150.0

_KIND = (("elevator", {"ELEVATOR", "ELEVATORS", "ELEV", "LIFT", "HOISTWAY"}), ("chute", {"CHUTE"}), ("stair", {"STAIR", "STAIRS", "STAIRWAY", "STAIRWELL"}), ("shaft", {"SHAFT", "SHAFTS", "CHASE"}))
_WITH = {"elevator": {"SHAFT", "CAR", "PASSENGER", "FREIGHT", "SERVICE", "PIT", "HOISTWAY", "NO", "STRETCHER"},
         "stair": {"EXIT", "EGRESS", "UP", "DN", "SCISSOR", "SCISSORS", "ENCLOSURE", "NO", "MAIN", "SHAFT"},
         "chute": {"TRASH", "REFUSE", "GARBAGE", "LAUNDRY", "LINEN", "COMPACTOR", "RECYCLING", "SHAFT"},
         "shaft": {"MECH", "MECHANICAL", "DUCT", "DUCTS", "PIPE", "PIPES", "PLUMBING", "PLBG", "PLUMB", "VENT", "EXHAUST", "EXH", "AIR", "SUPPLY", "ELEC", "ELECTRIC", "ELECTRICAL", "UTILITY",
                   "KITCHEN", "TOILET", "DRYER", "GARAGE", "FRESH", "RATED", "HR", "GAS", "RETURN", "HVAC"}}
#: a name with one of these on its own line or the next is a room beside it
_ROOM = {"LOBBY", "MACHINE", "ROOM", "RM", "CONTROL", "CONTROLS", "VESTIBULE", "CORRIDOR", "HALL", "ACCESS"}
_AIR = {"MECH", "MECHANICAL", "DUCT", "DUCTS", "VENT", "EXHAUST", "EXH", "AIR", "SUPPLY", "KITCHEN", "TOILET", "DRYER", "GARAGE", "FRESH", "RETURN", "HVAC"}
_ROOMS = {"BEDROOM", "KITCHEN", "KITCHENETTE", "LIVING", "BATHROOM", "BATH", "TOILET", "LOBBY", "CORRIDOR", "RETAIL", "OFFICE", "LAUNDRY", "FOYER", "GYM", "LOUNGE"}
#: what each kind is called
_ORDER = ("elevator", "chute", "stair", "duct_shaft", "shaft", "opening")
_MANY = {"elevator": "the elevator shafts", "stair": "the stairs", "chute": "the chute", "shaft": "the shafts", "duct_shaft": "the duct shafts", "opening": "the openings in the slab"}
#: both sides of an opening for an elevator or a stair are at least this (inches; lib.plan_clash_rooms.HOISTWAY_IN)
LARGE_IN = 54.0
WORDS = {"elevator": "an elevator shaft", "stair": "a stair", "chute": "a chute", "shaft": "a shaft", "duct_shaft": "a duct shaft", "opening": "an opening in the slab"}

Pt = Tuple[float, float]
log = logging.getLogger(__name__)


# ── what one plan prints and crosses out ────────────────────────────────────

def _turned(boxes: Sequence[tuple]) -> List[List[tuple]]:
    """The words of each reading direction, laid so that all read left to right: (word, x0, y0, x1, y1, the middle on the page)."""
    out: Dict[str, List[tuple]] = {}
    for b in boxes:
        w = re.sub("[.,:;#()\"'\u201c\u201d]", "", str(b[0]).upper())
        if not w:
            continue
        x0, y0, x1, y1 = map(float, b[1:5])
        way = b[5] if len(b) > 5 else "ltr"
        lay = {"btt": (-y1, x0, -y0, x1), "ttb": (y0, -x1, y1, -x0)}.get(way, (x0, y0, x1, y1))
        out.setdefault(way if way in ("btt", "ttb") else "ltr", []).append((w, *lay, (x0, y0, x1, y1)))
    return list(out.values())


def _lines(ws: List[tuple]) -> List[List[tuple]]:
    """Words that stand one after another on a line, a word and a space apart at most."""
    ws, out = sorted(ws, key=lambda w: ((w[2] + w[4]) / 2, w[1])), []
    left = list(ws)
    while left:
        ln = [left.pop(0)]
        high, mid = ln[0][4] - ln[0][2], (ln[0][2] + ln[0][4]) / 2
        near = sorted((w for w in left if abs((w[2] + w[4]) / 2 - mid) <= 0.4 * max(high, 1e-6)), key=lambda w: w[1])
        for w in near:
            if -0.3 * high <= w[1] - ln[-1][3] <= 1.2 * high:
                ln.append(w)
        for w in reversed(near):
            if w not in ln and -0.3 * high <= ln[0][1] - w[3] <= 1.2 * high:
                ln.insert(0, w)
        left = [w for w in left if w not in ln]
        out.append(ln)
    return out


def _kind(tokens: Sequence[str]) -> Optional[str]:
    for kind, names in _KIND:
        if any(t in names for t in tokens):
            ok = names | _WITH[kind]
            return kind if all(t in ok or re.fullmatch(r"\d{1,4}(?:SF)?|[A-Z]", t) for t in tokens) else None
    return None


def names_of(boxes: Sequence[tuple]) -> List[Dict[str, Any]]:
    """The elevators, stairs, chutes and shafts a plan names: [{"kind", "text", "at_pt"}]. The name is a line of its own: a note that speaks of a shaft is none, and
    neither is an elevator's lobby or machine room."""
    out: List[Dict[str, Any]] = []
    for ws in _turned(boxes):
        # only lines near one of the words are made: a sheet has tens of thousands of words
        keys = [w for w in ws if any(w[0] in names for _k, names in _KIND)]
        near = [w for w in ws if any(abs(w[2] - k[2]) <= 4 * (k[4] - k[2]) and abs(w[1] - k[1]) <= 40 * (k[4] - k[2]) for k in keys)]
        lines = _lines(near)
        for ln in lines:
            kind = _kind([w[0] for w in ln])
            if not kind or not any(w in keys for w in ln):
                continue
            x0, x1, y0, y1 = ln[0][1], ln[-1][3], min(w[2] for w in ln), max(w[4] for w in ln)
            high = y1 - y0
            beside = [o for o in lines if o is not ln and o[0][1] <= x1 and o[-1][3] >= x0 and -0.2 * high <= max(min(w[2] for w in o) - y1, y0 - max(w[4] for w in o)) <= high]
            words = [w[0] for o in beside for w in o]
            if any(w in _ROOM for w in words):
                continue
            if kind == "shaft" and any(w in _WITH["shaft"] for w in words):      # "MECH" over "SHAFT"
                ln = ln + [w for o in beside if all(v[0] in _WITH["shaft"] for v in o) for w in o]
            text = " ".join(w[0] for w in sorted(ln, key=lambda w: (round(w[2] / max(high, 1e-6)), w[1])))
            box = [min(w[5][0] for w in ln), min(w[5][1] for w in ln), max(w[5][2] for w in ln), max(w[5][3] for w in ln)]
            at = [round((box[0] + box[2]) / 2, 2), round((box[1] + box[3]) / 2, 2)]
            if all(math.dist(at, o["at_pt"]) > 4 for o in out):
                out.append({"kind": kind, "text": text, "at_pt": at})
    return out


def of_page(page) -> Dict[str, Any]:
    """What the reading keeps of one architect's plan, in its points: the names, and where it prints the name of a room (what is a room is inside the building)."""
    boxes = getattr(page, "directed_word_boxes", None) or []
    rooms = [[round((float(b[1]) + float(b[3])) / 2, 1), round((float(b[2]) + float(b[4])) / 2, 1)] for b in boxes if re.sub(r"[^A-Z]", "", str(b[0]).upper()) in _ROOMS]
    return {"names": names_of(boxes), "rooms": rooms[:400]}


# ── the areas of one floor ──────────────────────────────────────────────────

def _parts(g) -> list:
    """The polygons a shape is made of."""
    if g is None or g.is_empty:
        return []
    return [q for h in g.geoms for q in _parts(h)] if hasattr(g, "geoms") else [g] if g.geom_type == "Polygon" and g.area > 0 else []


def _poly(pts):
    """The area inside an outline. One that crosses or touches itself has several pieces, and all of them are kept; None when it holds no area at all."""
    from shapely.geometry import LineString, Polygon
    from shapely.ops import polygonize, unary_union
    ps = [(float(x), float(y)) for x, y in pts]
    if len(set(ps)) < 3 or not all(math.isfinite(v) for p in ps for v in p):
        return None
    q = Polygon(ps)
    if q.is_valid:
        return q
    ring = ps + [ps[0]]

    def turns(p) -> int:                                  # how often the outline goes round a point: 0 is outside of it, or in a hole it goes round the other way
        return sum((1 if y1 > y0 else -1) for (x0, y0), (x1, y1) in zip(ring, ring[1:]) if (y0 <= p.y) != (y1 <= p.y) and x0 + (p.y - y0) * (x1 - x0) / (y1 - y0) > p.x)
    g = unary_union([f for f in polygonize(unary_union(LineString(ring))) if turns(f.representative_point())])
    return g if _parts(g) else None


def _space(at: Pt, solid, ppi: float, most_sf: float, shut_in: float = 0.0):
    """The clear space about a point between the walls, doors shut; None when the walls do not close about it or it is a room. `shut_in`: a gap in the walls up to
    this wide is a door that was not read as one."""
    from shapely.geometry import Point, box
    half = max(20.0, 1.6 * math.sqrt(most_sf)) * 12.0 * ppi
    x, y = at
    crack = CRACK_IN / 2 * ppi
    frame = box(x - half, y - half, x + half, y + half)
    near = solid.intersection(frame)
    if shut_in:
        near = near.buffer(shut_in / 2 * ppi, join_style=2).buffer(-shut_in / 2 * ppi, join_style=2).union(near)
    free = frame.difference(near.buffer(crack, join_style=2))
    p = Point(x, y)
    for q in getattr(free, "geoms", [free]):
        if q.contains(p):
            if q.bounds[0] <= frame.bounds[0] or q.bounds[1] <= frame.bounds[1] or q.bounds[2] >= frame.bounds[2] or q.bounds[3] >= frame.bounds[3]:
                return None
            q = q.buffer(crack, join_style=2)
            return _poly(q.exterior.coords).simplify(0.2) if q.geom_type == "Polygon" and q.area / (144.0 * ppi * ppi) <= most_sf else None
    return None


def edge_of(solid, ppi: float):
    """The outer edge of the building from its walls, doors and windows shut: a yard that is open to the outside is outside. None when too little of it was read."""
    reach = EDGE_GAP_IN / 2 * ppi
    g = solid.buffer(reach, join_style=2)
    whole = [w for w in (_poly(q.exterior.coords) for q in _parts(g)) if w is not None]
    from shapely.ops import unary_union
    g = unary_union(whole).buffer(-reach, join_style=2)
    parts = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area >= LEAST_SF * 144.0 * ppi * ppi]
    return parts or None


def _members(doc: dict, under: bool) -> list:
    """The columns and walls of a floor that have an area."""
    got = [_poly(m["polygon_pt"]) for m in doc.get("frame_members") or () if m.get("kind") in ("column", "shear_wall", "wall") and (under or not m.get("under"))]
    return [q for q in got if q is not None]


def _whole(edge, doc: dict, rooms: Sequence[Pt], ppi: float):
    """The edge, when the columns and walls of the floor stand in it, and the rooms the plan names between them: walls that were read for a part of the floor only,
    or a front that is open wider than a door, do not say where the building ends."""
    from shapely.geometry import MultiPoint, Point
    from shapely.ops import unary_union
    mem = _members(doc, under=True)                        # those under this slab hold it too
    if not edge or not mem:
        return edge if edge and len(edge) == 1 else None
    whole = unary_union(edge).buffer(CRACK_IN * ppi)
    if sum(whole.contains(q.centroid) for q in mem) < EDGE_HAS * len(mem):
        return None
    among = MultiPoint([p for m in mem for q in _parts(m) for p in q.exterior.coords]).convex_hull
    holes = [r["at_pt"] for k in ("sleeves", "outlets", "ducts") for r in doc.get(k) or ()]
    return edge if all(sum(whole.contains(Point(p)) for p in ps) >= EDGE_HAS * len(ps) for ps in ([p for p in rooms if among.contains(Point(p))], holes)) else None


def _ring(q) -> List[List[float]]:
    return [[round(float(x), 2), round(float(y), 2)] for x, y in list(q.exterior.coords)[:-1]]


def of_floor(doc: dict, seen: Optional[Dict[str, Any]], walls: Any = None) -> Dict[str, Any]:
    """{"areas": [{"id", "kind", "name", "polygon_pt", "sheets", "drawn", "tolerance_in", "sf"}], "edge": {"rings", "sheet"} or None: the outer walls, "around": the line
    round the columns and walls where no edge was read, "lost": [the names without an outline], "looked": whether the architect's plan was looked at for names, and
    "unread" only when there are some: [the sheets that draw an opening whose outline holds no area or could not be worked out]}. One shape that cannot be used is
    named so, and takes nothing else with it.

    `seen`: `of_page` of this floor's architect's plan, None when the plan was not looked at. `walls`: lib.plan_sleeve_walls.Page of it."""
    from shapely.geometry import Point
    from shapely.ops import unary_union
    fr = doc.get("frame") or {}
    ppi, sheet = fr.get("ppi"), str(fr.get("a_sheet") or "the architect's plan")
    if not ppi:
        return {"areas": [], "edge": None, "around": None, "lost": [], "looked": False}
    tol = max([float(m.get("tolerance_in") or 0.0) for m in doc.get("frame_members") or ()] or [0.0])
    found: List[dict] = []

    unread: List[str] = []

    def put(poly, name, sheets, drawn, tolerance):
        whole = _parts(poly)
        for q in [q for q in whole if len(whole) == 1 or q.area >= ppi * ppi]:      # a crumb of less than a square inch is where two of its lines cross
            found.append({"poly": q, "names": [name] if name else [], "sheets": [s for s in sheets if s], "drawn": drawn, "tolerance_in": round(float(tolerance or 0.0), 2)})
    for o in doc.get("openings") or ():
        try:
            q = _poly(o["polygon_pt"])
        except Exception:
            log.exception("an opening of %s could not be outlined", o.get("sheet"))
            q = None
        if q is None:
            unread.append(str(o.get("sheet") or "the framing plan"))
        put(q, None, [o.get("sheet")], "opening", o.get("tolerance_in"))
    for s, areas in doc.get("crossed") or ():
        for x0, y0, x1, y1 in areas:
            q = _poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
            if q is None:
                unread.append(str(s or "the framing plan"))
            elif not any(q.intersection(f["poly"]).area >= 0.8 * min(q.area, f["poly"].area) for f in found):
                put(q, None, [s], "crossed", tol)
    names = list((seen or {}).get("names") or ())
    solid = None
    if walls is not None:
        solid = unary_union([walls.walls, *(q for _w, q in walls.gaps), *_members(doc, under=False)])
    lost = []
    for n in names:
        at = Point(n["at_pt"])
        mine = [f for f in found if f["poly"].buffer(CRACK_IN * ppi).contains(at)]
        try:
            space = _space(n["at_pt"], solid, ppi, MOST_SF[n["kind"]]) if solid is not None else None
            if space is None and solid is not None and n["kind"] == "elevator" and not mine:
                space = _space(n["at_pt"], solid, ppi, MOST_SF[n["kind"]], LIFT_DOOR_IN)
        except Exception:
            log.exception("the space about %s on %s could not be worked out", n["text"], sheet)
            space = None
        for f in mine:
            f["names"].append(n)
        # what the framing plan draws is the opening itself; a stair's landings, and a shaft only the architect draws, are the space between the walls
        if space is not None and (not mine or n["kind"] == "stair"):
            same = next((f for f in found if f["drawn"] == "walls" and f["poly"].intersection(space).area >= 0.9 * space.area), None)
            if same is None:
                put(space, n, [sheet], "walls", 0.0)
            else:
                same["names"].append(n)
        elif space is None and not mine:
            lost.append(n)
    for n in [n for n in lost if n["kind"] == "stair"]:  # its walls do not close: the flights beside the name are the stair
        by = sorted((f["poly"].distance(Point(n["at_pt"])), k) for k, f in enumerate(found) if not f["names"] or all(m["kind"] == "stair" for m in f["names"]))
        near = [found[k] for d, k in by if d <= NAME_BESIDE_IN * ppi]
        for f in near:
            f["names"].append(n)
        if near:
            lost.remove(n)
    for f in found:                                      # a flight the framing plan leaves open, in a stair the architect names
        if not f["names"]:
            for g in found:
                if g["names"] and g["drawn"] == "walls" and f["poly"].intersection(g["poly"]).area >= SAME * f["poly"].area:
                    f["names"] = [dict(n, near=True) for n in g["names"]]
                    f["sheets"] = f["sheets"] + [s for s in g["sheets"] if s not in f["sheets"]]
                    break
        elif f["drawn"] != "walls":
            f["sheets"] = f["sheets"] + ([sheet] if sheet not in f["sheets"] else [])
    out = []
    for f in found:
        kinds = [n["kind"] for n in f["names"]]
        kind = next((k for k in ("elevator", "stair", "chute", "shaft") if k in kinds), "opening")
        if kind == "shaft" and any(set(n["text"].split()) & _AIR for n in f["names"]):
            kind = "duct_shaft"
        texts = sorted({n["text"] for n in f["names"] if n["kind"] == kind or kind == "duct_shaft" and n["kind"] == "shaft"})
        out.append({"kind": kind, "name": " and ".join(texts) or None, "polygon_pt": _ring(f["poly"]), "sheets": f["sheets"], "drawn": f["drawn"], "tolerance_in": f["tolerance_in"],
                    "sf": round(f["poly"].area / (144.0 * ppi * ppi), 1)})
    out.sort(key=lambda a: (a["kind"], a["polygon_pt"][0]))
    for k, a in enumerate(out, 1):
        a["id"] = f"area-{k}"
    try:
        edge = _whole(edge_of(solid, ppi), doc, (seen or {}).get("rooms") or (), ppi) if solid is not None else None
    except Exception:
        log.exception("the edge of the building on %s could not be worked out", sheet)
        edge = None
    return {"areas": out, "edge": {"rings": [_ring(q) for q in edge], "sheet": sheet} if edge else None, "lost": [{"kind": n["kind"], "text": n["text"], "at_pt": n["at_pt"]} for n in lost],
            "around": None if edge else _around(doc), "looked": seen is not None, **({"unread": unread} if unread else {})}


def _around(doc: dict) -> Optional[List[List[float]]]:
    from lib.plan_sleeve_places import _outline
    q = _outline([m for m in doc.get("frame_members") or () if m.get("kind") in ("column", "shear_wall", "wall")])
    return None if q is None else [[round(float(x), 2), round(float(y), 2)] for x, y in q]


# ── one hole ────────────────────────────────────────────────────────────────

def right_there(area: dict, who: str, trade: str = "") -> bool:
    """Whether a hole belongs in this area. `who`: "pipe", "outlet", "duct", "riser" (sprinkler and standpipe) as the drawings place them, or "person"."""
    kind, name = area["kind"], set(str(area.get("name") or "").split())
    if who == "person":
        return kind == "shaft" and trade in ("electric", "fire_alarm", "low_voltage") and bool(name & {"ELEC", "ELECTRIC", "ELECTRICAL"})
    if kind in ("shaft", "duct_shaft"):
        return True
    if kind == "opening":                                # one as large as a hoistway or a stair is no pipe's own; the rows of a smaller one say it already
        return who in ("duct", "riser") or min(_sides(area)) < LARGE_IN * area["ppi"]
    return who == "riser" and kind in ("stair", "chute") or who == "duct" and kind == "chute"


def _sides(area: dict) -> Tuple[float, float]:
    P = np.array(area["polygon_pt"], float)
    return tuple(P.max(0) - P.min(0))


def _who(h: Any) -> Tuple[str, str]:
    from lib.plan_sleeve_added import TRADES
    if h.row.get("basis") == "person" and h.row.get("trade") in TRADES:
        return "person", h.row["trade"]
    return "duct" if h.duct else "riser" if h.riser else "outlet" if str(h.no).startswith("F-") else "pipe", ""


def past(h: Any, rings: Sequence[Sequence[Sequence[float]]], ppi: float) -> Tuple[float, float]:
    """(how far the middle of a hole stands past an edge, how far its farthest side does), in inches; below zero inside."""
    from lib.plan_sleeve_places import _dist

    def off(p):
        got = [_dist(np.array(r, float), p) for r in rings]
        return min((-d if inside else d) for d, inside in got) / ppi
    mid = off(h.at)
    return mid, mid + h.r if h.poly is None else max(off(tuple(p)) for p in h.poly)


def holds(h: Any, doc: dict) -> List[dict]:
    """What one hole (lib.plan_sleeve_engineer._Hole) stands in, one thing at most of each of the two: an area without a slab, and past the edge.
    {"of": "area" | "edge" | "around", "area", "how": "in" | "cuts" | "at", "gap", "tol"}. What the drawings place is named only where it is sure."""
    from lib.plan_sleeve_engineer import _to_poly
    s, ppi = doc.get("shafts") or {}, (doc.get("frame") or {}).get("ppi")
    if not ppi:
        return []
    who, trade = _who(h)
    out, found = [], []
    for a in s.get("areas") or ():
        if right_there(dict(a, ppi=ppi), who, trade):
            continue
        gap, inside, d = _to_poly(h, np.array(a["polygon_pt"], float), ppi)
        tol = max(h.tol, a.get("tolerance_in") or 0.0)
        if gap > tol:
            continue
        how = "in" if inside and d > tol else "cuts" if gap < -tol and (h.known or h.poly is not None) else "at"
        if how != "at" or who == "person":
            found.append({"of": "area", "area": a, "how": how, "gap": gap, "tol": tol})
    if found:                                             # a flight and the stair about it are one thing: the nearer to sure, then what the framing plan draws
        out.append(min(found, key=lambda t: (("in", "cuts", "at").index(t["how"]), _ORDER.index(t["area"]["kind"]), t["area"]["drawn"] == "walls", t["gap"])))
    edge, around = s.get("edge"), s.get("around")
    if edge or around and who == "person":
        mid, far = past(h, edge["rings"] if edge else [around], ppi)
        if mid > h.tol:
            out.append({"of": "edge" if edge else "around", "area": None, "how": "in", "gap": -mid, "tol": h.tol})
        elif who == "person" and edge and far > -h.tol:
            out.append({"of": "edge", "area": None, "how": "cuts" if far > h.tol and h.known else "at", "gap": -far, "tol": h.tol})
    return out


def _source(a: dict) -> str:
    names = f"{a['name']} on {a['sheets'][-1]}" if a.get("name") and a["sheets"] else a.get("name") or ""
    drawn = "" if a["drawn"] == "walls" or not a["sheets"] else f"{a['sheets'][0]} {'leaves an opening' if a['drawn'] == 'opening' else 'crosses the floor out'} there"
    return "; ".join(t for t in (names, drawn) if t)


def said(t: dict, who: str, is_: str) -> str:
    """The line of the engineer's list for what `who` stands in."""
    from lib.plan_sleeve_places import feet
    far = "nearer than the drawings can be read"
    if t["of"] == "area":
        what, src = WORDS[t["area"]["kind"]], _source(t["area"])
        text = f"{who} {is_} inside {what}" if t["how"] == "in" else f"{who} cut{'s' if is_ == 'is' else ''} into {what}" if t["how"] == "cuts" else f"{who} {is_} at the edge of {what}, {far} ({feet(max(0.0, t['gap']))} clear, read to within {feet(t['tol'])})"
        return text + (f" ({src})" if src else "")
    if t["of"] == "around":
        return f"{who} {is_} {feet(-t['gap'])} outside the line round the columns and walls of this floor. Where the slab ends could not be read: there may be none there"
    if t["how"] == "in":
        return f"{who} {is_} {'up to ' if is_ == 'are' else ''}{feet(-t['gap'])} outside the outer walls of the floor: there may be no slab there"
    return f"{who} cut{'s' if is_ == 'is' else ''} into the outer edge of the floor" if t["how"] == "cuts" else f"{who} {is_} at the outer edge of the floor, {far}"


# ── the floors ──────────────────────────────────────────────────────────────

_ALL = "elevator shafts, stairs, openings in the slab and the edge of the slab"
_FAILED = f"{_ALL}: they could not be worked out on this floor"


def held_words(s: dict) -> Tuple[Optional[str], List[str]]:
    """(what the holes were held against, [what they were not held against, as "NOT CHECKED against .." goes on])"""
    if s.get("failed"):
        return None, [_FAILED]
    kinds = [k for k in _ORDER if any(a["kind"] == k for a in s["areas"])]
    parts = [_MANY[k] for k in kinds] + (["the outer walls"] if s.get("edge") else [])
    sheets = sorted({x for a in s["areas"] for x in a["sheets"]} | ({s["edge"]["sheet"]} if s.get("edge") else set()))
    yes = f"The holes were held against {', '.join(parts[:-1]) + ' and ' + parts[-1] if len(parts) > 1 else parts[0]} too ({', '.join(sheets)})." if parts else None
    no = []
    if not s["looked"]:
        no.append("the elevators, stairs and shafts that the architect's plan names: this reading did not look for them. Read the drawings again" if s["areas"] else
                  "elevator shafts, stairs and openings in the slab: this reading did not look for them. Read the drawings again")
    elif not s["areas"] and not s["lost"]:
        no.append("elevator shafts, stairs and openings in the slab: none could be read on this floor")
    for k in ("elevator", "stair", "chute", "shaft"):
        n = [x["text"] for x in s["lost"] if x["kind"] == k]
        if n:
            no.append(f"{', '.join(dict.fromkeys(n))} of the architect's plan: the walls around the name do not close, so the outline is not known")
    for x in dict.fromkeys(s.get("unread") or ()):
        n = s["unread"].count(x)
        no.append(f"{'an opening' if n == 1 else f'{n} openings'} that {x} draws in the slab: {'its outline' if n == 1 else 'their outlines'} could not be read")
    if not s.get("edge"):
        no.append("the edge of the slab: where it ends could not be read" + ("; a hole that a person placed was held against the line round the columns and walls" if s.get("around") else ""))
    return yes, no


def add(docs: Sequence[dict], held: Dict[str, Any], walls: Any = None) -> List[dict]:
    """`held["shafts"]`: {the architect's page: `of_page`}; absent in a reading older than the look for them. `walls`: {page: lib.plan_sleeve_walls.Page}."""
    from lib import plan_sleeve_engineer as E
    out = []
    for d in docs:
        pid = str((d.get("frame") or {}).get("a_page_id") or "")
        known = bool(d["frame"].get("ppi") and pid)
        try:
            s = of_floor(d, (held.get("shafts") or {}).get(pid), (walls or {}).get(pid))
            yes, no = held_words(s) if known else (None, [f"{_ALL}: this floor has no plan whose scale is known"])
            hit = any(holds(h, dict(d, shafts=s)) for h in E.holes(d))
        except Exception:                                 # the drawing of every floor stands on this step: what it cannot work out is said, and the drawing is made
            log.exception("the shafts of %s could not be worked out", d["floor"].get("key"))
            s, yes, no, hit = {"areas": [], "edge": None, "around": None, "lost": [], "looked": True, "failed": True}, None, [_FAILED], False
        c = d.get("checked") or {"framing": False, "text": "NOT CHECKED against columns, walls, beams or stairs", "not_held": []}
        d = dict(d, checked=dict(c, not_held=[*(c.get("not_held") or ()), *no], shafts=yes))
        d = dict(d, shafts=s)
        out.append(E.decided(d) if hit else d)
    return out


# ── the screen ──────────────────────────────────────────────────────────────

def map_of(doc: dict) -> Dict[str, Any]:
    """What the screen holds a place against while a person moves it, with the words it asks: the areas and the edge, the columns, walls and beams, and the holes
    that are drawn (a person's own by their "id": the one that is being moved is not held against itself), each with the limits the sheet uses."""
    from lib import plan_sleeve_added as AD, plan_sleeve_engineer as E, plan_sleeve_outlet_sheet as OS, plan_sleeve_places as P, plan_sleeve_sheet as H, plan_sleeve_sizes as Z
    ppi, s = doc["frame"]["ppi"], doc.get("shafts") or {"areas": [], "edge": None, "around": None, "lost": [], "looked": False}
    areas = [{"kind": a["kind"], "what": WORDS[a["kind"]], "from": _source(a), "ring": a["polygon_pt"], "tol": a["tolerance_in"], "drawn": a["drawn"] != "walls", "rank": _ORDER.index(a["kind"]), "fine_for": [t for t in AD.TRADES if right_there(dict(a, ppi=ppi), "person", t)]} for a in s["areas"]]
    members = []
    for m in doc.get("frame_members") or ():
        word = P._BLOCKING.get(m["kind"])
        if word:
            members.append({"what": (f"{word} {m['tag']}" if m.get("tag") else f"a {word}") + (" under this slab" if m.get("under") else ""), "ring": m["polygon_pt"], "tol": m.get("tolerance_in") or 0.0,
                            "near": word == "column" and m.get("material") == "concrete"})
    marks = []
    for h in E.holes(doc):
        r = h.row
        who, trade = _who(h)
        name = "sleeve" if who == "pipe" else "outlet" if who == "outlet" else "hole" if who != "person" else AD.TRADES[trade].one
        service = f"added {trade}" if who == "person" else "duct" if who == "duct" else str(r.get("service") or "")
        service = "sprinkler" if who == "riser" and service not in H.SERVICES else service
        colour = OS.COLOUR if who == "outlet" else H.colour_of(service)
        word = "outlet of a fixture" if who == "outlet" else AD.TRADES[trade].one if who == "person" else H.service_word(service) if service in H.SERVICES else "to confirm"
        marks.append({"no": str(h.no), "name": f"{name} {h.no}", "at": [round(v, 2) for v in h.at], "r": round(h.r, 3), "tol": h.tol, "trade": word, "colour": "#" + "".join(f"{round(v * 255):02X}" for v in colour),
                      **({"id": r["id"]} if who == "person" else {}), **({"ring": [[round(float(x), 2), round(float(y), 2)] for x, y in h.poly]} if h.poly is not None else {})})
    rule = doc["hole_rule"]
    sizes = np.arange(AD.LEAST_IN, AD.MOST_IN + 0.01, 0.25)
    bore = {f"{v:g}": Z.hole_for({"status": "printed", "inches": float(v)}, rule)["d_in"] or float(v) for v in sizes}
    yes, no = held_words(s)
    return {"areas": areas, "edge": s["edge"]["rings"] if s.get("edge") else None, "around": s.get("around"), "members": members, "marks": marks,
            "hole": {"by_size": bore, "none": Z.FORMED[0], "gap": AD.GAP_IN}, "tol": AD.tolerance(doc, 0.0), "limits": {"between": E.BETWEEN_IN, "column": P.NEAR_COLUMN_IN},
            "not_checked": [f"Not checked against {t}." for t in no]}
