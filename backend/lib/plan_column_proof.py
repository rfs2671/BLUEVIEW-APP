"""THE COLUMNS OF A FLOOR: THE STRUCTURAL PLAN DECIDES, THE ARCHITECT'S DRAWING CORROBORATES (rulings 2026-12-22).

The count and the size of the columns on a floor are the STRUCTURAL plan's: its columns registered to the architect's floor
plan (lib.plan_structural, the clash lane's S~A pairing by title floor: each structural row is placed on ONE architectural page,
`a_sheet`, in that page's frame, `polygon_a`), drawn at this level, inside the painted drawing's box. Each is one column at its
own size; its formwork is its perimeter x the height. (The slab ruling of 2026-12-21, applied to columns: the structural plan
decides, an architect's mismatch is a contradiction.)

The floor is CONFIRMED only when the architect's drawing corroborates the structural read. Every structural column is either
  (a) MATCHED to a concrete body the architect paints (a plan_walls COLUMN row that does not lie within a wall's thickness:
      plan_walls_ink.stands), its size allowed to differ. A match is tight: each outline, grown by the registration's
      tolerance (the pair's worst anchor residual `max_in` x REG_PT_PER_IN plus half the two pens), holds the other's centre,
      AND the centres lie within the larger of (the residual + half the structural pen) and a quarter of the column's short
      side. A column the architect paints partly as one with a concrete wall (its top inside the wall above, or cast into
      a wall's end) is matched through the CONCRETE MASS: a body that sticks out of the walls like a column, whose centre
      the grown outline holds, and whose mass - it and every concrete body or wall touching it, clipped to the grown
      outline - covers MASS_COVER of the column's core (the outline shrunk by the residual). Its faces are the ones the
      body leaves exposed; or
  (b) NAMED as a contradiction: "S-202 draws a 12" x 30" column here; the architect draws 12" x 24" turned 90°, shifted
      13 in. Engineer to confirm." - the nearest body the architect paints there (any, a wall's end included), or "the
      architect draws no column here".
A body the architect paints free-standing (touching no wall and no other concrete body), or whose size the drawing prints as a column size
(plan_walls_ink.printed_column_sizes), that no structural column matches, is a contradiction too: "the architect draws a
column the structural plan does not show". Every other body no structural column matches is a "concrete piece, check on site".

The floor is REFUSED when: no structural plan is registered to it; its registration is not confident, or records no residual
("registration not stored yet": the stored structure rows do not carry it until the clash lane writes it); the drawing's box
is not on the rows, or a row predates this rule ("read the plan again"); the scale is not verified; two structural columns
stand closer together than the match tolerance (neither can be matched); two or more bodies the architect draws free-standing
are not on the structural plan, or the structural plan reads no column inside a drawing where the architect paints bodies
("structural columns may be missing from the read"); or the architect draws nothing at two or more structural columns ("the
structural read may hold columns that are not there").

Pure: rows in, verdicts out. Nothing here reads a drawing.
"""
from __future__ import annotations

import itertools
import math
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib.plan_align import to_arch_point, to_sheet_point
from lib.plan_lineup import scale_of
#: the shared registration rule (plan_sheet.register_offset) states its residuals in inches of a 1/4" = 1'-0" sheet: this
#: many points each (plan_structure_vs_arch.REG_PT_PER_IN)
REG_PT_PER_IN = 1.5
#: the structural outline's pen and the architect's fill edge, in points (plan_structure_vs_arch.limits)
STRUCT_PEN_PT = 1.02
ARCH_EDGE_PT = 0.24

PIECE = "concrete piece, check on site"
WHY_IN_WALL = "it lies within the thickness of a wall it touches: that wall's end or a piece of it"
WHY_NO_STRUCTURE = "no structural plan is registered to this floor to say whether it is a column"
WHY_NO_MATCH = "no column of the structural plan of this floor stands at its place, and it is not free-standing"
WHY_FLOOR_REFUSED = "the floor's columns are not confirmed (see the floor's column line)"
WHY_NOT_READ = "the stored row does not say where it stands against the walls (read before this rule): read the plan again"
ENGINEER = "Engineer to confirm."
#: how much of a structural column's core the architect's concrete mass must cover for a body that sticks out of a concrete
#: wall to be that column (ruling 2026-12-22)
MASS_COVER = 0.90


def _key_page(d: Dict[str, Any]) -> List[tuple]:
    """The ways a page is named: its page id, and its file and page number."""
    out = []
    if d.get("page_id"):
        out.append(("page", str(d["page_id"])))
    if d.get("file_id") is not None and d.get("page_number") is not None:
        out.append(("file", str(d["file_id"]), int(d["page_number"])))
    return out


#: the registration fields a stored structure row carries (lib.plan_structural.run_track, the clash lane, #1137 e8e0b3f2):
#: row["registration"] = {..., "rms_in", "max_in", "a_sheet", "verdict"}; verdict is "usable", a refusal reason, or
#: "not registered"; rms_in / max_in are None (never 0) when the pair did not register. A row stored before them has no
#: "verdict" (or no "registration" at all): its registration is NOT STORED YET, and proves nothing.
USABLE = "usable"
NOT_STORED = "registration not stored yet"


def stored_registration(reg: Any) -> Tuple[str, Optional[float], str]:
    """(state, residual in points, why) of a stored structure row's registration: state "usable" (the verdict is usable
    AND the worst anchor residual `max_in` is recorded), "not stored" (a row written before the fields, or a usable verdict
    with no residual) or "refused" (the verdict, or the takeoff's own confidence floors, refuse it)."""
    from lib.plan_takeoff_trades import registration_ok
    if not isinstance(reg, dict) or "verdict" not in reg:
        return "not stored", None, NOT_STORED
    if reg.get("verdict") != USABLE:
        return "refused", None, f"registration verdict: {reg.get('verdict') or 'not registered'}"
    ok, why = registration_ok(reg)
    if not ok:
        return "refused", None, why
    if reg.get("max_in") is None:
        return "not stored", None, NOT_STORED + " (the usable registration records no residual)"
    return USABLE, float(reg["max_in"]) * REG_PT_PER_IN, ""


def residual_pt(reg: Optional[Dict[str, Any]]) -> Optional[float]:
    """A stored registration's worst anchor residual in points of the architectural page, or None when it is not usable
    or records none (stored_registration)."""
    return stored_registration(reg)[1]


def _centre(pts) -> Tuple[float, float]:
    return (sum(float(p[0]) for p in pts) / len(pts), sum(float(p[1]) for p in pts) / len(pts))


def _sides_pt(pts) -> Tuple[float, float]:
    from shapely.geometry import Polygon
    mr = Polygon([tuple(map(float, p)) for p in pts]).minimum_rotated_rectangle
    c = list(mr.exterior.coords)
    a, b = math.dist(c[0], c[1]), math.dist(c[1], c[2])
    return (min(a, b), max(a, b))


def _new_page() -> Dict[str, Any]:
    return {"columns": [], "seen": set(), "residual_pt": None, "reg_ok": True, "reg_why": "", "not_stored": "",
            "sheets": set(), "names": set(), "skip_sheets": set(), "noskip_sheets": set(), "no_scale_sheets": set(),
            "groups": defaultdict(list)}


def laid_box(box: Sequence[float], reg: Dict[str, Any], way: Callable) -> List[float]:
    """A box of one sheet on the other: `way` is plan_align.to_arch_point, or to_sheet_point for the way back."""
    (x0, y0), (x1, y1) = way(box[0], box[1], reg), way(box[2], box[3], reg)
    return [min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)]


def _box_poly(e: Dict[str, Any]):
    """An outline's box in the ARCHITECT's frame (its S-frame box less the registration), or a small square at its place."""
    from shapely.geometry import Point, box as _box
    b = e.get("box_a")
    if b:
        return _box(*b)
    return Point(e["at"]).buffer(UNSIZED_PT / 2.0, cap_style=3)


def _overlaps(a, b) -> bool:
    """Two outlines are ONE ENTITY when they overlap by at least ENTITY_OVERLAP of the smaller one's area."""
    if not a.intersects(b):
        return False
    small = min(a.area, b.area)
    return small > 0 and a.intersection(b).area >= ENTITY_OVERLAP * small


def _merge_skips(es: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Overlapping skipped outlines on one page: ONE entity (one question). Its box holds every one; its size is the largest
    one's; its reasons are every one's."""
    if len(es) == 1:
        return es[0]
    es = sorted(es, key=lambda e: (round(e["at"][0], 2), round(e["at"][1], 2), e.get("why") or ""))
    big = max(es, key=lambda e: (_box_poly(e).area, round(e["at"][0], 2), round(e["at"][1], 2)))
    out = dict(big)
    ba = [e["box_a"] for e in es if e.get("box_a")]
    if ba:
        out["box_a"] = [min(b[0] for b in ba), min(b[1] for b in ba), max(b[2] for b in ba), max(b[3] for b in ba)]
        out["box"] = laid_box(out["box_a"], out, to_sheet_point)
        out["at"] = ((out["box_a"][0] + out["box_a"][2]) / 2.0, (out["box_a"][1] + out["box_a"][3]) / 2.0)
    out["why"] = "; ".join(sorted({e.get("why") or "" for e in es}))
    out["proven"] = all(e.get("proven") for e in es)
    out["parts"] = len(es)
    return out


#: two outlines read off two framing sheets are one column when they share this much of what they cover together: two registrations put a
#: 12 in column up to about an inch apart; a column of another size on another floor stays its own
SAME_OUTLINE_SHARE = 0.8


def _same_outline(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> bool:
    from shapely.geometry import Polygon
    p, q = Polygon(a), Polygon(b)
    if not (p.is_valid and q.is_valid and p.intersects(q)):
        return False
    both = p.intersection(q).area
    return both >= SAME_OUTLINE_SHARE * (p.area + q.area - both)


def structure_by_page(structure_rows: Sequence[Dict[str, Any]]) -> Dict[tuple, Dict[str, Any]]:
    """The structural plan registered to each architectural page (any of its rows placed there) and its columns placed on
    it: {page name: {"columns": [{"poly", "centre", "label", "sheet", "shape"}], "residual_pt", "reg_ok", "reg_why",
    "not_stored", "sheets", "skipped", "not_counted", ...}}. One column once, however many floors a typical structural plan
    gives it. A column drawn below this level (dashed: it stops under this slab) is not this floor's.
    ONE SET OF ENTITIES (ruling 2026-12-22, P1-4/P1-5/P1-7): an L-shape's parts with one outline_group are ONE column (the
    joined outline); every outline the structural reader skipped that overlaps a measured column IS that column (never asked:
    `on_columns`); skipped outlines that overlap each other are ONE entity (one question). An outline with a side over
    COLUMN_SIDE_MAX_IN is not a column: `not_counted`, named with its size and place."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    pages: Dict[tuple, Dict[str, Any]] = {}
    alias: Dict[tuple, tuple] = {}
    for r in structure_rows or []:
        if r.get("record_type") not in (None, "structure"):
            continue
        a = r.get("a_sheet") or {}
        names = _key_page(a)
        if not names:
            continue
        k = next((alias[n] for n in names if n in alias), names[0])
        for n in names:
            alias.setdefault(n, k)
        pg = pages.setdefault(k, _new_page())
        pg["names"].update(names)
        s = (r.get("s_sheet") or {}).get("sheet_number")
        if s:
            pg["sheets"].add(str(s))
        state, res, why = stored_registration(r.get("registration"))
        if state == "refused":
            pg["reg_ok"], pg["reg_why"] = False, why
        elif state == "not stored":
            pg["not_stored"] = why
        elif res is not None:
            pg["residual_pt"] = max(pg["residual_pt"] or 0.0, res)
        if r.get("element") in ("shear_wall", "wall") and r.get("placement") == "placed" and r.get("polygon_a") \
                and (r.get("attrs") or {}).get("drawn_as", "at_level") == "at_level":
            pg.setdefault("walls", []).append([[float(x), float(y)] for x, y in r["polygon_a"]])
        if r.get("element") != "column" or r.get("placement") != "placed" or not r.get("polygon_a") \
                or (r.get("attrs") or {}).get("drawn_as", "at_level") != "at_level":
            continue
        poly = [[float(x), float(y)] for x, y in r["polygon_a"]]
        grp = (r.get("attrs") or {}).get("outline_group")
        if grp:
            pg["groups"][(str(s or ""), str(grp))].append((poly, r))
            continue
        sig = repr([[round(x, 1), round(y, 1)] for x, y in poly])
        if sig in pg["seen"]:
            continue
        pg["seen"].add(sig)
        if any(c["sheet"] != s and _same_outline(poly, c["poly"]) for c in pg["columns"]):
            continue          # floors 4, 5 and 6 on one typical plan, a framing sheet each: the same column drawn three times
        at_ = r.get("attrs") or {}
        rnd = at_.get("shape") == SHAPE_ROUND and _f(at_.get("diameter_in")) and _f(at_.get("perimeter_in"))
        pg["columns"].append({"poly": poly, "centre": _centre(poly), "label": r.get("label") or "", "sheet": s,
                              "shape": SHAPE_ROUND if rnd else "",
                              **({"diameter_in": _f(at_["diameter_in"]), "perimeter_attr_in": _f(at_["perimeter_in"])}
                                 if rnd else {})})
    # AN L-SHAPE'S PARTS ARE ONE COLUMN: the parts of one outline_group joined, its perimeter the joined outline's
    for pg in pages.values():
        for (sh, _g), parts in sorted(pg.pop("groups").items()):
            u = unary_union([Polygon(q).buffer(0.05, join_style=2) for q, _r in parts]).buffer(-0.05, join_style=2)
            if u.geom_type != "Polygon" or u.is_empty:
                for q, r in parts:                       # parts that do not join: each its own column, as drawn
                    pg["columns"].append({"poly": q, "centre": _centre(q), "label": r.get("label") or "", "sheet": sh or None,
                                          "shape": ""})
                continue
            # the reader's joined outline (#1137 c27ac84d: attrs outline_polygon, stored once on one part, in the S frame):
            # moved onto the parts' joined outline in this page's frame (the registration is a translation), used when
            # it is that outline - else the parts' union
            op = next(((r.get("attrs") or {}).get("outline_polygon") for _q, r in parts
                       if (r.get("attrs") or {}).get("outline_polygon")), None)
            if op and len(op) >= 4:
                og = Polygon([tuple(map(float, v)) for v in op])
                ox0, oy0, ox1, oy1 = og.bounds
                ux0, uy0, ux1, uy1 = u.bounds
                if og.is_valid and abs((ox1 - ox0) - (ux1 - ux0)) <= 1.0 and abs((oy1 - oy0) - (uy1 - uy0)) <= 1.0:
                    from shapely.affinity import translate
                    moved = translate(og, ux0 - ox0, uy0 - oy0)
                    if moved.symmetric_difference(u).area <= 0.05 * u.area:
                        u = moved
            q = [[round(x, 3), round(y, 3)] for x, y in list(u.exterior.coords)[:-1]]
            sig = repr([[round(x, 1), round(y, 1)] for x, y in q])
            if sig in pg["seen"]:
                continue
            pg["seen"].add(sig)
            mr = u.minimum_rotated_rectangle
            shape = SHAPE_L if u.area < 0.95 * mr.area else ""
            c = u.centroid
            pg["columns"].append({"poly": q, "centre": (c.x, c.y), "label": parts[0][1].get("label") or "",
                                  "sheet": sh or None, "shape": shape, "parts": len(parts)})
    # what the structural reader SKIPPED (lib.plan_structural.track_row: each pair's `skipped`, {what, why, at} with `at` in
    # the S sheet's frame; A = its size factor * S - (dx, dy), plan_align.to_arch_point): every outline that could be a column, placed on the
    # architectural page its pair registered to
    raw: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    for r in structure_rows or []:
        if r.get("record_type") != "structure_track":
            continue
        for p in r.get("pairs") or []:
            names = _key_page(p.get("a_sheet") or {})
            if not names:
                continue
            k = next((alias[n] for n in names if n in alias), names[0])
            for n in names:
                alias.setdefault(n, k)
            pg = pages.setdefault(k, {**_new_page(), "not_stored": NOT_STORED})
            pg.pop("groups", None)
            pg["names"].update(names)
            sh = str((p.get("s_sheet") or {}).get("sheet_number") or p.get("s") or "")
            if p.get("skipped") is None:
                pg["noskip_sheets"].add(sh)
                continue
            pg["skip_sheets"].add(sh)
            rg = p.get("registration") or {}
            for e in p["skipped"]:
                if not could_be_a_column(e):
                    continue
                if NO_SINGLE_SCALE in str(e.get("why") or ""):
                    pg["no_scale_sheets"].add(sh)
                at = e.get("at")
                if not at or rg.get("dx") is None or rg.get("dy") is None:
                    if not_a_column_by_size(e.get("size_in")):
                        pg.setdefault("not_counted", []).append({**e, "sheet": sh, "at": None, "placed": False,
                                                                 "for": not_a_column_by_size(e.get("size_in"))})
                    else:
                        pg.setdefault("skipped_unplaced", []).append({**e, "sheet": sh})
                    continue
                dx, dy = float(rg["dx"]), float(rg["dy"])
                way = {n: v for n, v, one in (("ratio", scale_of(rg), 1.0), ("rotation", int(rg.get("rotation") or 0), 0)) if v != one}
                box = [float(v) for v in e["box"]] if e.get("box") and len(e["box"]) == 4 else None
                raw[k].append({
                    "what": e.get("what"), "why": e.get("why") or "", "sheet": sh, "proven": bool(e.get("proven")),
                    "at": to_arch_point(float(at[0]), float(at[1]), rg), "track": r.get("track"),
                    "box": box, "box_a": laid_box(box, rg, to_arch_point) if box else None,
                    "size_in": list(e["size_in"]) if e.get("size_in") else None, "dx": dx, "dy": dy, **way,
                    "s_page": dict(p.get("s_sheet") or {}), "a_sheet": dict(p.get("a_sheet") or {})})
    for k, es in raw.items():
        pg = pages[k]
        # a skipped outline that overlaps a MEASURED member - a column or a concrete wall the reader read at this level - is
        # that member's drawing (a thin-pen outline round a column, a hatch on a wall): never asked, never counted again
        cols = [Polygon([tuple(v) for v in c["poly"]]) for c in pg["columns"]] + \
            [Polygon([tuple(v) for v in q]) for q in pg.get("walls") or [] if len(q) >= 3]
        keep = []
        for e in es:
            why_size = not_a_column_by_size(e.get("size_in"))
            if why_size:
                pg.setdefault("not_counted", []).append({**e, "placed": True, "for": why_size})
                continue
            g = _box_poly(e)
            if any(_overlaps(g, c) for c in cols):
                pg.setdefault("on_columns", []).append(e)        # that column: never asked, never counted again
                continue
            keep.append((e, g))
        # overlapping outlines are ONE entity (transitively), whatever order the reader listed them in
        parent = list(range(len(keep)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i, j in itertools.combinations(range(len(keep)), 2):
            if _overlaps(keep[i][1], keep[j][1]):
                parent[find(i)] = find(j)
        groups: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for i, (e, _g) in enumerate(keep):
            groups[find(i)].append(e)
        ents = [_merge_skips(g) for g in groups.values()]
        pg["skipped"] = sorted(ents, key=lambda e: (round(e["at"][0], 1), round(e["at"][1], 1), e["sheet"]))
    for pg in pages.values():
        pg.pop("seen", None)
        pg.pop("groups", None)
        pg["sheets"] = sorted(pg["sheets"])
    return pages


#: WHAT THE STRUCTURAL READER SKIPPED THAT IS NO COLUMN - a closed vocabulary (lib.plan_structural_concrete,
#: plan_structural): a part of an outline (too thin, no texture of its own), a member drawn as stopping under this slab, a
#: dashed or hatched box or pair (drawn below), an opening, an outline that encloses other members (a band, an envelope) or
#: whose measured size is neither a column's nor a wall's. Anything else it skipped - an outline it could not measure (not
#: rectilinear, not splittable, no single scale) or a reason not on this list - COULD be a column.
_SKIP_NOT_COLUMN_WHAT = ("concrete outline part", "hatched dashed box", "open dashed pair", "dashed rectangle",
                         "dashed rectangles", "opening")


BOARD_MIN_WORDS = '1/2"'   # lib.plan_walls_ink.BOARD_MIN_IN, in words
BOARD_MAX_WORDS = '1-1/4"'  # lib.plan_walls_ink.BOARD_MAX_IN, in words (two layers of 5/8")
SKIPS_NOT_STORED = "the structural reader's skipped outlines are not stored yet"


#: NO COLUMN IS BIGGER THAN THIS (ruling 2026-12-22, corrected): a skipped outline with a side over COLUMN_SIDE_MAX_IN is not
#: a column (a revision cloud round an opening, a slab edge); it is NAMED on its floor with its size and place. The ONLY
#: size exclusion. An outline with no measured size stays in.
COLUMN_SIDE_MAX_IN = 60.0
#: NO COLUMN IS THINNER THAN THIS (coordinator, 2026-12-22, on the d35fabcc reader's texture strips - dots along a section
#: cut): a skipped outline whose SHORT side is under COLUMN_SIDE_MIN_IN is not a column; named on its floor as a count
COLUMN_SIDE_MIN_IN = 6.0
#: two outlines are one entity when they overlap by this share of the smaller one's area
ENTITY_OVERLAP = 0.5
#: the square an outline with no box is taken to fill at its place (points)
UNSIZED_PT = 8.0
#: a skipped outline's reason that says its sheet prints no scale: the floor cannot finish through questions
NO_SINGLE_SCALE = "no single scale"
#: an L-shaped column (the joined parts of one outline_group that do not fill their rectangle)
SHAPE_L = "L-shaped"
#: a column the structural reader reads as a circle (#1137 c27ac84d: attrs shape "round", diameter_in, perimeter_in = pi D,
#: a 32-point polygon_a): its size is its diameter, its perimeter the reader's pi x D, never 2 x (L + T)
SHAPE_ROUND = "round"


def _f(v: Any) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) and x > 0 else None


def is_round(c: Dict[str, Any]) -> bool:
    """A round column: a structural one read as a circle, or a round or many-sided body the architect paints."""
    return str(c.get("shape") or "") in (SHAPE_ROUND, "round or many-sided")
#: what the floor names and does not count
NOT_COUNTED_ITEM = "Outlines not counted as columns"
NOT_COUNTED_BIG = f"a side over {COLUMN_SIDE_MAX_IN:g} in: bigger than any column"
NOT_COUNTED_OUTSIDE = "outside the drawing's box"
NOT_COUNTED_THIN = f"under {COLUMN_SIDE_MIN_IN:g} in on the short side: thinner than any column"
#: what is named ONCE per sheet as a count with its places, never one by one
NOT_COUNTED_AS_A_COUNT = (NOT_COUNTED_OUTSIDE, NOT_COUNTED_THIN)


def _long_side_in(v: Any) -> Optional[float]:
    """The longer side of a stored column size: "12x24" (plan_structural_concrete attrs) or [w, h]."""
    try:
        if isinstance(v, str):
            a, b = v.lower().split("x")
            return max(float(a), float(b))
        if v and len(v) == 2:
            return max(float(v[0]), float(v[1]))
    except (TypeError, ValueError):
        return None
    return None


def too_big_for_a_column(size_in: Any, _unused: Any = None) -> bool:
    lg = _long_side_in(size_in)
    return lg is not None and lg > COLUMN_SIDE_MAX_IN


def too_thin_for_a_column(size_in: Any) -> bool:
    try:
        a = min(float(v) for v in size_in)
    except (TypeError, ValueError):
        return False
    return math.isfinite(a) and a < COLUMN_SIDE_MIN_IN


def not_a_column_by_size(size_in: Any) -> Optional[str]:
    """Why an outline of this size is no column (NOT_COUNTED_THIN / NOT_COUNTED_BIG), or None. A strip both thinner and
    longer than any column is named for its thinness: what it is (a line of texture), not its length."""
    if too_thin_for_a_column(size_in):
        return NOT_COUNTED_THIN
    if too_big_for_a_column(size_in):
        return NOT_COUNTED_BIG
    return None


def could_be_a_column(e: Dict[str, Any]) -> bool:
    what, why = str(e.get("what") or ""), str(e.get("why") or "")
    if what.startswith(_SKIP_NOT_COLUMN_WHAT) or what.endswith("drawn as stopping under this slab"):
        return False
    if what == "concrete outline" and why.startswith("it encloses"):
        return False
    # (ruling 2026-12-22, corrected: "neither a column nor a wall" is no reason to leave out an outline within 60 in - the
    # size limit, too_big_for_a_column, is the only size exclusion)
    return True


def _grown_covers(poly, pt, grow: float) -> bool:
    from shapely.geometry import Point, Polygon
    return Polygon([tuple(p) for p in poly]).buffer(grow, join_style=2).covers(Point(pt))


def _in_box(pt, boxes) -> bool:
    return any(b and b[0] <= pt[0] <= b[2] and b[1] <= pt[1] <= b[3] for b in boxes)


def _long_axis_deg(pts) -> float:
    """The direction of an outline's long side, degrees in [0, 180)."""
    from shapely.geometry import Polygon
    c = list(Polygon([tuple(map(float, p)) for p in pts]).minimum_rotated_rectangle.exterior.coords)
    e = max(((c[0], c[1]), (c[1], c[2])), key=lambda e: math.dist(*e))
    return math.degrees(math.atan2(e[1][1] - e[0][1], e[1][0] - e[0][0])) % 180.0


def _iw(x: float) -> str:
    """A size in inches as a column is named: to the half inch."""
    return f'{round(float(x) * 2.0) / 2.0:g}"'


def size_words(size_in) -> str:
    a, b = sorted(float(v) for v in size_in)
    return f"{_iw(a)} x {_iw(b)}"


def match_tol_pt(short_pt: float, residual: float) -> float:
    """How far apart two centres may be and still be one column: the larger of the residual plus half the structural pen,
    and a quarter of the column's short side (points)."""
    return max(residual + STRUCT_PEN_PT / 2.0, 0.25 * short_pt)


def shaped(size_in, shape: Any = "") -> str:
    """A column's size in words, with its shape when it is not a rectangle ('24" round', '30" x 30" L-shaped'). A round
    column is its diameter."""
    if shape == SHAPE_ROUND and size_in:
        return f'{_iw(max(float(v) for v in size_in))} round'
    return size_words(size_in) + (f" {shape}" if shape else "")


def _drawn_differently(s: Dict[str, Any], body: Optional[Dict[str, Any]], ppi: float, sheet: str) -> str:
    here = f"{sheet or 'The structural plan'} draws a {shaped(s['size_in'], s.get('shape'))} column here; the architect draws "
    if body is None:
        return here + "no column here. " + ENGINEER
    q = body["quad"]
    a = shaped(body["size_in"], body.get("shape"))
    turn = abs(_long_axis_deg(q) - _long_axis_deg(s["poly"])) % 180.0
    turned = min(turn, 180.0 - turn) > 45.0 and abs(body["size_in"][0] - body["size_in"][1]) > 1.0
    d_in = math.dist(_centre(q), s["centre"]) / ppi
    out = a + (" turned 90°" if turned else "")
    if d_in >= 0.5:
        out += f", shifted {round(d_in):g} in"
    elif not turned and shaped(body["size_in"], body.get("shape")) == shaped(s["size_in"], s.get("shape")):
        out += ", shifted under 1 in"
    if body.get("in_wall"):
        out += ", within a wall's thickness (a wall's end, not a column)"
    return here + out + ". " + ENGINEER


def decide(wall_rows: Sequence[Dict[str, Any]], structure_rows: Sequence[Dict[str, Any]] = (),
           answers: Optional[Dict[str, Dict[str, Any]]] = None, project_id: Any = "") -> Dict[str, Any]:
    """-> {"columns": {id(row): {"role": "matched" | "drawn differently" | "architect only" | "piece", "why"}},
           "pages": {page name: floor}}.

    floor: {"sheet", "confirmed", "reason" (why refused, "" when confirmed), "sentence" (the floor's column sentence),
            "structural_sheets", "rep" (a wall row of the page), "has_plan",
            "columns": [{"label", "sheet", "centre", "size_in" (sorted, inches), "perimeter_in", "match" (wall row | None),
                         "contradiction" (sentence | None)}],
            "architect_only": [{"row", "sentence"}], "pieces": [(row, why)]}"""
    from lib.plan_takeoff_trades import pt_per_inch
    from lib.plan_walls_ink import FACE_REACH_PT, STANDS_FREE, STANDS_IN_WALL
    from lib import plan_column_questions as _cq
    S = structure_by_page(structure_rows)
    # every outline the structural reader skipped that could be a column is ONE question per place (lib.plan_column_questions):
    # a person's yes makes it a column whose size is not measured, a no leaves it out, anything else keeps the floor refused
    units = _cq.units(S, project_id, answers or {})
    unit_state = {u["id"]: _cq.state(u, answers or {})[0] for u in units}
    alias = {n: k for k, pg in S.items() for n in pg["names"]}
    by_page: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    reps: Dict[tuple, Dict[str, Any]] = {}
    boxes: Dict[tuple, List[List[float]]] = defaultdict(list)
    names_of: Dict[tuple, set] = defaultdict(set)
    ppis: Dict[tuple, Optional[float]] = {}
    concrete: Dict[tuple, List[List[tuple]]] = defaultdict(list)
    #: each drawing on the sheet: its box and the scale its rows carry (one structural column is sized by the drawing it
    #: stands in, never by another drawing's scale on the same sheet)
    views: Dict[tuple, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    for r in wall_rows or []:
        p = r.get("payload") or {}
        if (r.get("record_type") or "wall") != "wall" or not p.get("unlayered_version"):
            continue
        names = _key_page(r)
        if not names:
            continue
        k = names[0]
        names_of[k].update(names)
        reps.setdefault(k, r)
        if p.get("scale_text") and not ppis.get(k):
            ppis[k] = pt_per_inch(p.get("scale_text"))
        if p.get("viewport_box") and p["viewport_box"] not in boxes[k]:
            boxes[k].append(p["viewport_box"])
        if p.get("viewport_box"):
            v = views[k].setdefault(repr((str(p.get("viewport") or ""), [round(float(z), 1) for z in p["viewport_box"]])),
                                    {"box": p["viewport_box"], "scales": set()})
            v["scales"].add(str(p.get("scale_text") or ""))
        rows_k = by_page.setdefault(k, [])
        if p.get("kind") == "wall" and p.get("wall_kind") == "concrete":
            # a concrete wall's body, piece by piece (a skewed wall's pieces are its quads): the architect's concrete MASS
            qs = p.get("quads") or []
            for i, pc in enumerate(p.get("pieces") or []):
                q = qs[i] if i < len(qs) and qs[i] else [(pc[0], pc[1]), (pc[2], pc[1]), (pc[2], pc[3]), (pc[0], pc[3])]
                concrete[k].append([tuple(map(float, v)) for v in q])
        if p.get("kind") == "column" and p.get("perimeter_in") is not None:
            rows_k.append(r)
    settled = _settled(S, by_page, names_of, alias, units, unit_state)
    verdicts: Dict[int, Dict[str, Any]] = {}
    floors: Dict[tuple, Dict[str, Any]] = {}
    for k, rows in by_page.items():
        sk = next((alias[n] for n in [k] + sorted(names_of[k]) if n in alias), None)
        pg = S.get(sk) if sk is not None else None
        ppi = ppis.get(k)
        sh = "/".join(pg["sheets"]) if pg and pg["sheets"] else "the structural plan"
        fl = {"sheet": str(reps[k].get("sheet_number") or ""), "confirmed": False, "reason": "", "s_key": sk if pg else None, "sentence": "",
              "structural_sheets": list(pg["sheets"]) if pg else [], "rep": reps[k], "has_plan": pg is not None,
              "columns": [], "architect_only": [], "at_skipped": [], "pieces": [],
              # every concrete body the architect paints on this floor (the furring and board on their faces are framing
              # whatever the structural plan says of the bodies: plan_takeoff_trades.proven_column_lines)
              "arch_rows": list(rows)}
        floors[k] = fl
        bodies = []
        for r in rows:
            p = r["payload"]
            q = p.get("quad") or []
            if len(q) < 3:
                continue
            bodies.append({"row": r, "quad": q, "centre": _centre(q), "size_in": sorted(float(v) for v in p.get("size_in")),
                           "shape": str(p.get("shape") or ""),
                           "stands": p.get("stands"), "in_wall": p.get("stands") == STANDS_IN_WALL,
                           "printed": bool(p.get("printed_size")), "ppi": pt_per_inch(p.get("scale_text"))})
        # the structural columns inside the drawing, each at its own size by the scale of the drawing it stands in; those
        # outside every drawing's box are listed (never dropped); one in no proven scale (or in two drawings of different
        # scales) cannot be sized
        bx = boxes.get(k) or []
        fl["outside"], fl["unscaled"], fl["skipped"], fl["skipped_all"], fl["person_cols"], fl["said_not"] = \
            [], [], [], [], [], []
        fl["not_counted"], fl["askable"], fl["on_columns"], fl["explained"] = [], False, [], []
        if pg is not None:
            for s in pg["columns"]:
                if bx and not _in_box(s["centre"], bx):
                    fl["outside"].append(s)
                    continue
                inn = [v for v in views.get(k, {}).values() if _in_box(s["centre"], [v["box"]])]
                sps = {pt_per_inch(t) for v in inn for t in v["scales"]} if inn else {None}
                if len(sps) != 1 or None in sps:
                    fl["unscaled"].append(s)
                    continue
                sp = sps.pop()
                a, b = _sides_pt(s["poly"])
                from shapely.geometry import Polygon as _Pg
                per = _Pg([tuple(v) for v in s["poly"]]).length    # the outline's own perimeter (an L's joined outline)
                size_, per_in = [a / sp, b / sp], per / sp
                if s.get("shape") == SHAPE_ROUND:                   # a circle: its diameter, pi x D (the reader's)
                    size_, per_in = [s["diameter_in"], s["diameter_in"]], s["perimeter_attr_in"]
                fl["columns"].append({**s, "size_in": size_, "perimeter_in": per_in, "ppi": sp,
                                      "short_pt": a, "long_pt": b, "match": None, "contradiction": None})
            fl["skipped_all"] = [e for e in pg.get("skipped") or [] if not bx or _in_box(e["at"], bx)]
            fl["on_columns"] = list(pg.get("on_columns") or [])
            # NOTHING VANISHES: an outline left out by its size, or lying outside the drawing's box, is named on the floor
            for e in pg.get("not_counted") or []:
                out_ = e.get("placed") and bx and not _in_box(e["at"], bx)
                fl["not_counted"].append({**e, "for": NOT_COUNTED_OUTSIDE if out_ else e["for"]})
            for e in pg.get("skipped") or []:
                if bx and not _in_box(e["at"], bx):
                    fl["not_counted"].append({**e, "placed": True, "for": NOT_COUNTED_OUTSIDE})
            fl["explained"] = [e for e in fl["skipped_all"] if e.get("unit") in settled]
            fl["skipped_all"] = [e for e in fl["skipped_all"] if e.get("unit") not in settled]
            fl["skipped"] = [e for e in fl["skipped_all"] if unit_state.get(e.get("unit")) not in (_cq.YES, _cq.NO)]
            fl["person_cols"] = [e for e in fl["skipped_all"] if unit_state.get(e.get("unit")) == _cq.YES]
            fl["said_not"] = [e for e in fl["skipped_all"] if unit_state.get(e.get("unit")) == _cq.NO]
            fl["skipped_unplaced"] = list(pg.get("skipped_unplaced") or [])
        cols = fl["columns"]
        # the floor's refusals that come before any matching
        missing_sk = sorted((set(pg["sheets"]) | set(pg["noskip_sheets"])) - set(pg["skip_sheets"])) if pg else []
        if pg is None:
            fl["reason"] = "no structural plan is registered to this floor: the column count comes from the structural plan"
        elif pg["no_scale_sheets"]:
            ns_ = ", ".join(sorted(pg["no_scale_sheets"]))
            fl["reason"] = (f"this structural sheet prints no single scale ({ns_}): the outlines its reader skipped there "
                            f"cannot be measured, so the floor's columns cannot be counted from it - a person cannot settle "
                            f"that by answering")
        elif fl["unscaled"] or (not cols and not ppi):
            n_u = len(fl["unscaled"])
            fl["reason"] = (f"scale of this drawing not proven: {_n(n_u, 'column')} of the structural plan stand in a "
                            f"drawing whose scale is not verified, or in two drawings of different scales"
                            if n_u else f"scale of this drawing not proven "
                                        f"({reps[k]['payload'].get('scale_text') or 'blank'})")
        elif not pg["reg_ok"]:
            fl["reason"] = f"the structural plan's registration on this floor is not confident ({pg['reg_why']})"
        elif not bx:
            fl["reason"] = ("the stored rows do not say where the drawing is on the sheet, so the structural plan's columns "
                            "cannot be counted inside it: read the plan again")
        elif any(b["stands"] is None for b in bodies):
            fl["reason"] = WHY_NOT_READ
        elif missing_sk or not pg["skip_sheets"]:
            fl["reason"] = (f"{_n(len(cols), 'column')} on the structural plan ({sh}); {SKIPS_NOT_STORED}"
                            f"{' for ' + ', '.join(missing_sk) if missing_sk else ''}: what its reader could not measure is "
                            f"not on the structure rows, so a column it skipped would go uncounted")
        elif pg["not_stored"] or pg["residual_pt"] is None:
            fl["reason"] = (f"{_n(len(cols), 'column')} on the structural plan ({sh}); {pg['not_stored'] or NOT_STORED}: "
                            f"its registration residual to this drawing is not on the structure rows, so the architect's "
                            f"drawing cannot corroborate them")
        if fl["reason"]:
            # the floor is refused before any matching: with no structural plan the bodies are all there is to show, so
            # each is listed; else the floor's own line says why and the bodies are not listed one by one
            for b in bodies:
                why = WHY_IN_WALL if b["in_wall"] else WHY_NO_STRUCTURE if pg is None else WHY_FLOOR_REFUSED
                if pg is None:
                    fl["pieces"].append((b["row"], why))
                verdicts[id(b["row"])] = {"role": "piece", "why": why}
            fl["sentence"] = fl["reason"] + ": check"
            continue
        res = pg["residual_pt"]
        grow = res + (STRUCT_PEN_PT + ARCH_EDGE_PT) / 2.0
        # two structural columns closer than the match tolerance cannot be told apart: neither is matched
        crowded = []
        for i, j in itertools.combinations(range(len(cols)), 2):
            d = math.dist(cols[i]["centre"], cols[j]["centre"])
            if d <= max(match_tol_pt(cols[i]["short_pt"], res), match_tol_pt(cols[j]["short_pt"], res)):
                crowded.append((i, j))
        # (a) the tight match: one to one, nearest first, never a body within a wall's thickness
        cands = []
        for bi, b in enumerate(bodies):
            if b["in_wall"]:
                continue
            for j, s in enumerate(cols):
                d = math.dist(b["centre"], s["centre"])
                if d <= match_tol_pt(s["short_pt"], res) and _grown_covers(s["poly"], b["centre"], grow) \
                        and _grown_covers(b["quad"], s["centre"], grow) and is_round(s) == is_round(b):
                    cands.append((d, bi, j))
        got_b: Dict[int, int] = {}
        for _d, bi, j in sorted(cands):
            if bi in got_b or cols[j]["match"] is not None:
                continue
            got_b[bi] = j
            cols[j]["match"] = bodies[bi]["row"]
        # (a') THE CONCRETE MASS: a column the architect paints partly as one with a concrete wall (its top 10 in inside the
        # wall above, or cast into a wall's end) is read as the part that sticks out. A structural column still unmatched is
        # matched to a body that sticks out of the walls like a column (not within a wall's thickness) and whose centre it
        # holds (grown by the tolerance) when the architect's concrete MASS there - that body and every concrete body or
        # concrete wall touching it, clipped to the structural outline grown by the tolerance - covers MASS_COVER of the
        # column's core (its outline shrunk by the residual: a mass off by the registration still covers it).
        from shapely.geometry import Point, Polygon
        from shapely.ops import unary_union
        polys = [Polygon([tuple(map(float, p)) for p in b["quad"]]) for b in bodies]
        walls_c = [Polygon(q) for q in concrete.get(k, []) if len(q) >= 3]
        mcands = []
        for j, s in enumerate(cols):
            if s["match"] is not None:
                continue
            sp = Polygon([tuple(p) for p in s["poly"]])
            sg = sp.buffer(grow, join_style=2)
            core = sp.buffer(-res, join_style=2)
            if core.is_empty or core.area <= 0:
                core = sp
            for bi, b in enumerate(bodies):
                if bi in got_b or b["in_wall"] or not sg.covers(Point(b["centre"])) or is_round(s) != is_round(b):
                    continue
                touching = [polys[bi]] + [g for g in walls_c + [polys[o] for o in range(len(bodies)) if o != bi]
                                          if g.distance(polys[bi]) <= FACE_REACH_PT]
                if len(touching) < 2:
                    continue
                cov = unary_union(touching).intersection(sg).intersection(core).area / core.area
                if cov >= MASS_COVER:
                    mcands.append((-cov, math.dist(b["centre"], s["centre"]), bi, j))
        for _c, _d, bi, j in sorted(mcands):
            if bi in got_b or cols[j]["match"] is not None:
                continue
            got_b[bi] = j
            cols[j]["match"] = bodies[bi]["row"]
            cols[j]["by_mass"] = True
        # (a'') A PART OF A MATCHED COLUMN: a body (not within a wall's thickness) lying wholly inside a matched structural
        # column's outline, grown by the tolerance, is that column's paint - an L the architect fills as two bodies
        for bi, b in enumerate(bodies):
            if bi in got_b or b["in_wall"]:
                continue
            for j, s in sorted(enumerate(cols), key=lambda js: math.dist(js[1]["centre"], b["centre"])):
                if s["match"] is None or is_round(s) or is_round(b):
                    continue
                sg = Polygon([tuple(p) for p in s["poly"]]).buffer(grow, join_style=2)
                if polys[bi].area > 0 and polys[bi].intersection(sg).area >= MASS_COVER * polys[bi].area:
                    got_b[bi] = j
                    s.setdefault("part_bodies", []).append(b["row"])
                    break
        # (b) every unmatched structural column is named, with the nearest body the architect paints there (any)
        pairs = []
        for j, s in enumerate(cols):
            if s["match"] is not None:
                continue
            for bi, b in enumerate(bodies):
                if bi in got_b:
                    continue
                d = math.dist(b["centre"], s["centre"])
                if d <= (s["long_pt"] + max(b["size_in"]) * s["ppi"]) / 2.0:
                    pairs.append((d, bi, j))
        near: Dict[int, int] = {}
        used = set()
        for _d, bi, j in sorted(pairs):
            if bi in used or j in near:
                continue
            near[j] = bi
            used.add(bi)
        nothing = 0
        for j, s in enumerate(cols):
            if s["match"] is not None:
                continue
            b = bodies[near[j]] if j in near else None
            nothing += b is None
            s["contradiction"] = _drawn_differently(s, b, s["ppi"], s.get("sheet") or sh)
            s["near"] = b["row"] if b else None
        # FREE-STANDING is touching nothing: no wall (the row's `stands`) and no other concrete body the architect paints
        # (two bodies that touch are one concrete mass drawn in parts - an L, a column with a fill on its face - never a
        # column the structural plan forgot)
        touches = {bi for bi in range(len(bodies)) for bj in range(len(bodies))
                   if bi != bj and polys[bi].distance(polys[bj]) <= FACE_REACH_PT}
        for bi, b in enumerate(bodies):
            r = b["row"]
            if bi in got_b:
                verdicts[id(r)] = {"role": "matched", "why": ""}
            elif bi in used:
                verdicts[id(r)] = {"role": "drawn differently", "why": ""}
            elif not b["in_wall"] and any(polys[bi].distance(Point(e["at"])) <= max(b["size_in"]) * (b["ppi"] or 1.0) / 2.0
                                          for e in fl["person_cols"]):
                e = min(fl["person_cols"], key=lambda e: polys[bi].distance(Point(e["at"])))
                e.setdefault("bodies", []).append(r)
                verdicts[id(r)] = {"role": "a column a person confirmed", "why": ""}
            elif not b["in_wall"] and any(polys[bi].distance(Point(e["at"])) <= max(b["size_in"]) * (b["ppi"] or 1.0) / 2.0
                                          for e in fl["skipped"]):
                e = min(fl["skipped"], key=lambda e: polys[bi].distance(Point(e["at"])))
                x, y = b["centre"]
                sent = (f"{e['sheet'] or sh} has an outline here its reader could not measure ({e['why']}); the architect "
                        f"draws a {shaped(b['size_in'], b['shape'])} column at ({x:.0f}, {y:.0f}) on the sheet. " + ENGINEER)
                fl["at_skipped"].append({"row": r, "sentence": sent})
                verdicts[id(r)] = {"role": "at a skipped outline", "why": sent}
            elif not b["in_wall"] and ((b["stands"] == STANDS_FREE and bi not in touches) or b["printed"]):
                x, y = b["centre"]
                sent = (f"the architect draws a {shaped(b['size_in'], b['shape'])} column at ({x:.0f}, {y:.0f}) on the sheet that "
                        f"{sh} does not show" + (" (its size is printed on the drawing)" if b["printed"] else "") +
                        ". " + ENGINEER)
                fl["architect_only"].append({"row": r, "sentence": sent})
                verdicts[id(r)] = {"role": "architect only", "why": sent}
            else:
                why = WHY_IN_WALL if b["in_wall"] else WHY_NO_MATCH
                fl["pieces"].append((r, why))
                verdicts[id(r)] = {"role": "piece", "why": why}
        # the floor
        standing = [b for b in bodies if not b["in_wall"]
                    and verdicts[id(b["row"])]["role"] not in ("a column a person confirmed", "at a skipped outline")]
        k_diff = sum(1 for s in cols if s["match"] is None and s.get("near") is not None)
        k_only = len(fl["architect_only"])
        k_skip = len(fl["skipped"]) + len(fl["skipped_unplaced"])
        other = ""
        if crowded:
            i, j = crowded[0]
            other = (f"two columns of the structural plan stand closer together than they can be told apart (at "
                     f"({cols[i]['centre'][0]:.0f}, {cols[i]['centre'][1]:.0f}) and ({cols[j]['centre'][0]:.0f}, "
                     f"{cols[j]['centre'][1]:.0f}) on the sheet): neither is matched")
        elif not cols and not fl["person_cols"] and standing:
            other = (f"structural columns may be missing from the read: the structural plan ({sh}) shows no column "
                     f"inside this drawing, and the architect draws {_n(len(standing), 'concrete body', 'concrete bodies')} "
                     f"standing out of the walls")
        elif k_only >= 2:
            other = (f"structural columns may be missing from the read: the architect draws {k_only} free-standing "
                     f"columns the structural plan ({sh}) does not show")
        elif nothing >= 2:
            other = (f"the structural read may hold columns that are not there: the architect draws nothing at "
                     f"{nothing} of its columns")
        whys = sorted({str(e.get("why") or e.get("what") or "") for e in fl["skipped"] + fl["skipped_unplaced"]})
        # answering CAN finish this floor: nothing else refuses it, and every outline it skipped has a place to show
        fl["askable"] = not other and not fl["skipped_unplaced"]
        if other:
            # answering cannot finish this floor: it says why, and asks nothing
            fl["reason"] = other + (f"; the structural read also skipped {_n(k_skip, 'outline')} it could not measure "
                                    f"({'; '.join(whys)})" if k_skip else "")
        elif k_skip:
            k_q = len({e.get("unit") for e in fl["skipped"]})
            # THE COLUMNS READ ARE THERE whatever the outlines nobody could measure turn out to be: the floor's number is
            # "at least" those, never nothing (2026-12-26)
            fl["least"] = (f"{_n(k_skip, 'outline')} the app could not measure {'is' if k_skip == 1 else 'are'} not in it"
                           + (f" ({_n(k_q, 'question')} to answer)" if fl["askable"] and k_q else ""))
            fl["reason"] = (f"the structural read skipped {_n(k_skip, 'outline')} it could not measure ({'; '.join(whys)}): "
                            f"structural columns may be missing from the read" +
                            (f"; {_n(k_q, 'question')} to answer (\"Is this a column?\")" if fl["askable"] else ""))
        said = f"{_n(len(cols), 'column')} (structural, {sh})"
        if k_diff:
            said += f", {k_diff} drawn differently by the architect"
        if nothing:
            said += f", {nothing} not drawn by the architect"
        if k_only:
            said += f", {k_only} drawn by the architect only"
        if k_skip:
            said += f", {_n(k_skip, 'outline')} the structural reader could not measure"
        if fl["person_cols"]:
            said += f", {_n(len(fl['person_cols']), 'column')} of unmeasured size a person confirmed"
        if fl["said_not"]:
            said += f", {_n(len(fl['said_not']), 'outline')} a person said is not a column"
        said += explained_words(fl["explained"])
        if fl["reason"]:
            fl["sentence"] = f"{said}: {fl['reason']}: check"
            continue
        fl["confirmed"] = bool(cols) or bool(fl["person_cols"])
        fl["sentence"] = said if fl["confirmed"] else f"no column on the structural plan ({sh}) or the architect's drawing"
    covered = {n for k, fl in floors.items() if fl.get("s_key") is not None for n in S[fl["s_key"]]["names"]}
    return {"columns": verdicts, "pages": floors, "units": units, "covered": covered}


#: what the structural reader proves a skipped outline to be (lib.plan_explained), as the floor names it
EXPLAINED = {"note symbol": ("note symbol", "note symbols"), "end of a hatched wall": ("end of a hatched wall", "ends of hatched walls")}


def explained_words(es: Sequence[Dict[str, Any]]) -> str:
    """", 2 note symbols and 1 end of a hatched wall that are no columns" for the outlines the app settled itself, or ""."""
    n: Dict[str, int] = defaultdict(int)
    for e in es:
        n[str(e.get("what") or "")] += int(e.get("parts") or 1)
    if not n:
        return ""
    return ", " + " and ".join(_n(v, *EXPLAINED.get(k, ("outline", None))) for k, v in sorted(n.items(), reverse=True)) + \
        (" that are no columns" if sum(n.values()) > 1 else " that is no column")


def _settled(S: Dict[tuple, Dict[str, Any]], by_page: Dict[tuple, List[Dict[str, Any]]], names_of: Dict[tuple, set], alias: Dict[tuple, tuple],
             units: Sequence[Dict[str, Any]], unit_state: Dict[str, Any]) -> set:
    """THE QUESTIONS THE DRAWINGS ANSWER THEMSELVES: the units whose every outline (a) the structural reader PROVES to be a note
    symbol or the end of a hatched wall, and (b) stands where the architect draws no concrete body - on a floor whose
    architect's drawing does show columns where the structural plan has them, so that "none here" means none. A person's yes or
    no stands over it. One outline of a unit short of the proof, and the whole unit is asked."""
    from shapely.geometry import Polygon
    from lib import plan_column_questions as _cq
    bodies: Dict[tuple, List[Any]] = defaultdict(list)
    for k, rows in by_page.items():
        sk = next((alias[n] for n in [k] + sorted(names_of[k]) if n in alias), None)
        if sk is not None:
            bodies[sk] += [Polygon([tuple(map(float, p)) for p in r["payload"]["quad"]]) for r in rows if len(r["payload"].get("quad") or []) >= 3]
    clear: Dict[tuple, bool] = {}

    def shows_columns(k: tuple) -> bool:
        if k not in clear:
            cols = [Polygon([tuple(p) for p in c["poly"]]) for c in S[k]["columns"]]
            clear[k] = bool(S[k]["reg_ok"]) and S[k]["residual_pt"] is not None and any(_overlaps(b, c) for b in bodies[k] for c in cols)
        return clear[k]

    def nothing_there(k: tuple, e: Dict[str, Any]) -> bool:
        g = _box_poly(e)
        near = g.buffer(S[k]["residual_pt"] or 0.0, join_style=2)
        return not any(near.covers(b.centroid) or near.intersection(b).area > CLIPPED * min(g.area, b.area) for b in bodies[k])

    out = set()
    for u in units:
        if unit_state.get(u["id"]) in (_cq.YES, _cq.NO):
            continue
        if all(e.get("proven") and e.get("what") in EXPLAINED and shows_columns(k) and nothing_there(k, e)
               for k, e in zip(u["pages"], u["members"])):
            out.add(u["id"])
    return out


#: a body the architect paints beside an outline may reach over its box by this share of the smaller one
CLIPPED = 0.1


def _n(n: int, word: str, plural: Optional[str] = None) -> str:
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def page_of(row: Dict[str, Any]) -> Optional[tuple]:
    """The page name `decide` keys a wall row's floor by."""
    names = _key_page(row)
    return names[0] if names else None


__all__ = ["USABLE", "NOT_STORED", "stored_registration", "REG_PT_PER_IN", "STRUCT_PEN_PT", "ARCH_EDGE_PT", "PIECE", "ENGINEER", "WHY_IN_WALL", "WHY_NO_STRUCTURE",
           "WHY_NO_MATCH", "WHY_FLOOR_REFUSED", "WHY_NOT_READ", "residual_pt", "structure_by_page", "decide", "page_of",
           "size_words", "match_tol_pt"]
