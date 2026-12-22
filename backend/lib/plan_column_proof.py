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
from typing import Any, Dict, List, Optional, Sequence, Tuple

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


def structure_by_page(structure_rows: Sequence[Dict[str, Any]]) -> Dict[tuple, Dict[str, Any]]:
    """The structural plan registered to each architectural page (any of its rows placed there) and its columns placed on
    it: {page name: {"columns": [{"poly", "centre", "label", "sheet"}], "residual_pt", "reg_ok", "reg_why", "not_stored",
    "sheets"}}. One column once, however many floors a typical structural plan gives it. A column drawn below this level
    (dashed: it stops under this slab) is not this floor's."""
    pages: Dict[tuple, Dict[str, Any]] = {}
    alias: Dict[tuple, tuple] = {}
    largest: Dict[str, float] = {}          # the longest side of any column the structural plan proves, per sheet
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
        pg = pages.setdefault(k, {"columns": [], "seen": set(), "residual_pt": None, "reg_ok": True, "reg_why": "",
                                  "not_stored": "", "sheets": set(), "names": set()})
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
        if r.get("element") != "column" or r.get("placement") != "placed" or not r.get("polygon_a") \
                or (r.get("attrs") or {}).get("drawn_as", "at_level") != "at_level":
            continue
        lg = _long_side_in((r.get("attrs") or {}).get("size_in"))
        if s and lg:
            largest[str(s)] = max(largest.get(str(s), 0.0), lg)
        poly = [[float(x), float(y)] for x, y in r["polygon_a"]]
        sig = repr([[round(x, 1), round(y, 1)] for x, y in poly])
        if sig in pg["seen"]:
            continue
        pg["seen"].add(sig)
        pg["columns"].append({"poly": poly, "centre": _centre(poly), "label": r.get("label") or "", "sheet": s})
    # what the structural reader SKIPPED (lib.plan_structural.track_row: each pair's `skipped`, {what, why, at} with `at` in
    # the S sheet's frame; A = S - (dx, dy), plan_structural.to_arch): every outline that could be a column, placed on the
    # architectural page its pair registered to
    for r in structure_rows or []:
        if r.get("record_type") != "structure_track":
            continue
        for p in r.get("pairs") or []:
            names = _key_page(p.get("a_sheet") or {})
            if not names or p.get("skipped") is None:
                continue
            k = next((alias[n] for n in names if n in alias), names[0])
            for n in names:
                alias.setdefault(n, k)
            pg = pages.setdefault(k, {"columns": [], "residual_pt": None, "reg_ok": True, "reg_why": "",
                                      "not_stored": NOT_STORED, "sheets": [], "names": set()})
            pg["names"].update(names)
            pg["skips_stored"] = True
            rg = p.get("registration") or {}
            sh = (p.get("s_sheet") or {}).get("sheet_number") or p.get("s") or ""
            for e in p["skipped"]:
                if not could_be_a_column(e):
                    continue
                if too_big_for_a_column(e.get("size_in"), largest.get(str(sh))):
                    pg.setdefault("skipped_too_big", []).append({**e, "sheet": sh})
                    continue
                at = e.get("at")
                if not at or rg.get("dx") is None or rg.get("dy") is None:
                    pg.setdefault("skipped_unplaced", []).append({**e, "sheet": sh})
                    continue
                xy = (float(at[0]) - float(rg["dx"]), float(at[1]) - float(rg["dy"]))
                if any(math.dist(xy, o["at"]) < 0.5 and o["why"] == (e.get("why") or "") for o in pg.get("skipped") or []):
                    continue                     # one outline the reader listed twice (S-203 on Baily)
                pg.setdefault("skipped", []).append({
                    "what": e.get("what"), "why": e.get("why") or "", "sheet": sh, "at": xy, "track": r.get("track"),
                    "box": [float(v) for v in e["box"]] if e.get("box") and len(e["box"]) == 4 else None,
                    "size_in": list(e["size_in"]) if e.get("size_in") else None,
                    "dx": float(rg["dx"]), "dy": float(rg["dy"]),
                    "s_page": dict(p.get("s_sheet") or {}), "a_sheet": dict(p.get("a_sheet") or {})})
    for pg in pages.values():
        pg.pop("seen", None)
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


#: NO COLUMN IS BIGGER THAN THIS (ruling 2026-12-22): a skipped outline with either side over COLUMN_SIDE_MAX_IN, or over
#: LARGEST_COLUMN_TIMES x the longest side of any column the structural plan proves on that sheet (whichever is smaller), is
#: not a column (a revision cloud round an opening, a slab edge). An outline with no measured size stays in.
COLUMN_SIDE_MAX_IN = 60.0
LARGEST_COLUMN_TIMES = 2.0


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


def too_big_for_a_column(size_in: Any, largest_in: Optional[float]) -> bool:
    lg = _long_side_in(size_in)
    if lg is None:
        return False
    limit = COLUMN_SIDE_MAX_IN if not largest_in else min(COLUMN_SIDE_MAX_IN, LARGEST_COLUMN_TIMES * largest_in)
    return lg > limit


def could_be_a_column(e: Dict[str, Any]) -> bool:
    what, why = str(e.get("what") or ""), str(e.get("why") or "")
    if what.startswith(_SKIP_NOT_COLUMN_WHAT) or what.endswith("drawn as stopping under this slab"):
        return False
    if what == "concrete outline" and (why.startswith("it encloses") or " is neither a column " in why):
        return False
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


def _drawn_differently(s: Dict[str, Any], body: Optional[Dict[str, Any]], ppi: float, sheet: str) -> str:
    here = f"{sheet or 'The structural plan'} draws a {size_words(s['size_in'])} column here; the architect draws "
    if body is None:
        return here + "no column here. " + ENGINEER
    q = body["quad"]
    a = size_words(body["size_in"])
    turn = abs(_long_axis_deg(q) - _long_axis_deg(s["poly"])) % 180.0
    turned = min(turn, 180.0 - turn) > 45.0 and abs(body["size_in"][0] - body["size_in"][1]) > 1.0
    d_in = math.dist(_centre(q), s["centre"]) / ppi
    out = a + (" turned 90°" if turned else "")
    if d_in >= 0.5:
        out += f", shifted {round(d_in):g} in"
    elif not turned and size_words(body["size_in"]) == size_words(s["size_in"]):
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
    units = _cq.units(S, project_id)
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
    verdicts: Dict[int, Dict[str, Any]] = {}
    floors: Dict[tuple, Dict[str, Any]] = {}
    for k, rows in by_page.items():
        sk = next((alias[n] for n in [k] + sorted(names_of[k]) if n in alias), None)
        pg = S.get(sk) if sk is not None else None
        ppi = ppis.get(k)
        sh = "/".join(pg["sheets"]) if pg and pg["sheets"] else "the structural plan"
        fl = {"sheet": str(reps[k].get("sheet_number") or ""), "confirmed": False, "reason": "", "sentence": "",
              "structural_sheets": list(pg["sheets"]) if pg else [], "rep": reps[k], "has_plan": pg is not None,
              "columns": [], "architect_only": [], "at_skipped": [], "pieces": [],
              # every concrete body the architect paints on this floor (the furring and board on their faces are framing
              # whatever the structural plan says of the bodies: plan_takeoff_trades.column_lines)
              "arch_rows": list(rows)}
        floors[k] = fl
        bodies = []
        for r in rows:
            p = r["payload"]
            q = p.get("quad") or []
            if len(q) < 3:
                continue
            bodies.append({"row": r, "quad": q, "centre": _centre(q), "size_in": sorted(float(v) for v in p.get("size_in")),
                           "stands": p.get("stands"), "in_wall": p.get("stands") == STANDS_IN_WALL,
                           "printed": bool(p.get("printed_size")), "ppi": pt_per_inch(p.get("scale_text"))})
        # the structural columns inside the drawing, each at its own size by the scale of the drawing it stands in; those
        # outside every drawing's box are listed (never dropped); one in no proven scale (or in two drawings of different
        # scales) cannot be sized
        bx = boxes.get(k) or []
        fl["outside"], fl["unscaled"], fl["skipped"], fl["skipped_all"], fl["person_cols"], fl["said_not"] = \
            [], [], [], [], [], []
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
                fl["columns"].append({**s, "size_in": [a / sp, b / sp], "perimeter_in": 2.0 * (a + b) / sp, "ppi": sp,
                                      "short_pt": a, "long_pt": b, "match": None, "contradiction": None})
            fl["skipped_all"] = [e for e in pg.get("skipped") or [] if not bx or _in_box(e["at"], bx)]
            fl["skipped"] = [e for e in fl["skipped_all"] if unit_state.get(e.get("unit")) not in (_cq.YES, _cq.NO)]
            fl["person_cols"] = [e for e in fl["skipped_all"] if unit_state.get(e.get("unit")) == _cq.YES]
            fl["said_not"] = [e for e in fl["skipped_all"] if unit_state.get(e.get("unit")) == _cq.NO]
            fl["skipped_unplaced"] = list(pg.get("skipped_unplaced") or [])
        cols = fl["columns"]
        # the floor's refusals that come before any matching
        if pg is None:
            fl["reason"] = "no structural plan is registered to this floor: the column count comes from the structural plan"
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
        elif not pg.get("skips_stored"):
            fl["reason"] = (f"{_n(len(cols), 'column')} on the structural plan ({sh}); {SKIPS_NOT_STORED}: what its reader "
                            f"could not measure is not on the structure rows, so a column it skipped would go uncounted")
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
                        and _grown_covers(b["quad"], s["centre"], grow):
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
                if bi in got_b or b["in_wall"] or not sg.covers(Point(b["centre"])):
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
                        f"draws a {size_words(b['size_in'])} column at ({x:.0f}, {y:.0f}) on the sheet. " + ENGINEER)
                fl["at_skipped"].append({"row": r, "sentence": sent})
                verdicts[id(r)] = {"role": "at a skipped outline", "why": sent}
            elif not b["in_wall"] and ((b["stands"] == STANDS_FREE and bi not in touches) or b["printed"]):
                x, y = b["centre"]
                sent = (f"the architect draws a {size_words(b['size_in'])} column at ({x:.0f}, {y:.0f}) on the sheet that "
                        f"{sh} does not show" + (" (its size is printed on the drawing)" if b["printed"] else "") +
                        ". " + ENGINEER)
                fl["architect_only"].append({"row": r, "sentence": sent})
                verdicts[id(r)] = {"role": "architect only", "why": sent}
            else:
                why = WHY_IN_WALL if b["in_wall"] else WHY_NO_MATCH
                fl["pieces"].append((r, why))
                verdicts[id(r)] = {"role": "piece", "why": why}
        # the floor
        standing = [b for b in bodies if not b["in_wall"]]
        k_diff = sum(1 for s in cols if s["match"] is None and s.get("near") is not None)
        k_only = len(fl["architect_only"])
        k_skip = len(fl["skipped"]) + len(fl["skipped_unplaced"])
        if k_skip:
            whys = sorted({str(e.get("why") or e.get("what") or "") for e in fl["skipped"] + fl["skipped_unplaced"]})
            k_q = len({e.get("unit") for e in fl["skipped"]})
            fl["reason"] = (f"the structural read skipped {_n(k_skip, 'outline')} it could not measure ({'; '.join(whys)}): "
                            f"structural columns may be missing from the read" +
                            (f"; {_n(k_q, 'question')} to answer (\"Is this a column?\")" if k_q else ""))
        elif crowded:
            i, j = crowded[0]
            fl["reason"] = (f"two columns of the structural plan stand closer together than they can be told apart (at "
                            f"({cols[i]['centre'][0]:.0f}, {cols[i]['centre'][1]:.0f}) and ({cols[j]['centre'][0]:.0f}, "
                            f"{cols[j]['centre'][1]:.0f}) on the sheet): neither is matched")
        elif not cols and standing:
            fl["reason"] = (f"structural columns may be missing from the read: the structural plan ({sh}) shows no column "
                            f"inside this drawing, and the architect draws {_n(len(standing), 'concrete body', 'concrete bodies')} "
                            f"standing out of the walls")
        elif k_only >= 2:
            fl["reason"] = (f"structural columns may be missing from the read: the architect draws {k_only} free-standing "
                            f"columns the structural plan ({sh}) does not show")
        elif nothing >= 2:
            fl["reason"] = (f"the structural read may hold columns that are not there: the architect draws nothing at "
                            f"{nothing} of its columns")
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
        if fl["reason"]:
            fl["sentence"] = f"{said}: {fl['reason']}: check"
            continue
        fl["confirmed"] = bool(cols) or bool(fl["person_cols"])
        fl["sentence"] = said if fl["confirmed"] else f"no column on the structural plan ({sh}) or the architect's drawing"
    return {"columns": verdicts, "pages": floors, "units": units}


def _n(n: int, word: str, plural: Optional[str] = None) -> str:
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def page_of(row: Dict[str, Any]) -> Optional[tuple]:
    """The page name `decide` keys a wall row's floor by."""
    names = _key_page(row)
    return names[0] if names else None


__all__ = ["USABLE", "NOT_STORED", "stored_registration", "REG_PT_PER_IN", "STRUCT_PEN_PT", "ARCH_EDGE_PT", "PIECE", "ENGINEER", "WHY_IN_WALL", "WHY_NO_STRUCTURE",
           "WHY_NO_MATCH", "WHY_FLOOR_REFUSED", "WHY_NOT_READ", "residual_pt", "structure_by_page", "decide", "page_of",
           "size_words", "match_tol_pt"]
