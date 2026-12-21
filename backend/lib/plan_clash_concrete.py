"""CLASH, CONCRETE: pipes, risers and floor sleeves against cast-in-place columns, shear walls and beams.

lib.plan_clash reads a building framed in cold-formed steel (a shear wall or braced frame, its hold-down
zones). A concrete building has columns, concrete shear walls and beams, and its engineer draws the floor
sleeves on a sheet of their own (lib.plan_sleeves). This module is the concrete half. It is called by
plan_clash.check_gated ONLY when the project has concrete structure rows or sleeve rows; otherwise
check_gated is exactly what it was, so a steel project's stored rows do not change.

THE OUTPUT IS STILL "flag for engineer review": never pass, never fail, never "clear". A thing not
checked is listed with its reason, per floor. Roy's drawing-tolerance ruling stands: an overlap smaller than
the registration residual reads "within drawing tolerance, verify on site".

── WHAT IS CHECKED, AND WHY (the rules, in plain words) ─────────────────────────────────────────────────

  A VERTICAL thing is a riser (a design stack circle from lib.plan_stacks) or a sleeve / opening (lib.plan_sleeves).
  It goes through the slab of the floor it is drawn on, and on down.

  V1  a vertical thing inside or touching a COLUMN, drawn at this level OR drawn below. A column is
      continuous: the column under this slab is in the way of a pipe that goes down through it.
  V2  a vertical thing inside or touching a concrete SHEAR WALL, at this level or below, for the same reason.
  V3  a vertical thing inside or touching a BEAM drawn AT THIS LEVEL: the beam is cast with this slab, and a
      pipe through its width is a hole through the beam. A beam drawn BELOW belongs to the slab under, whose
      own plan is checked with its own sleeves: it is not used here and is counted, not dropped
  --  a SLAB OPENING is not a clash. A thing inside one is in a hole the engineer drew; it is not flagged. Whether
      every sleeve has an opening or a core is approved is NOT checked
  H   a HORIZONTAL pipe (a drawn run, not a riser circle) crossing a column or a concrete shear wall drawn AT THIS
      LEVEL, in plan, and only where the plumbing sheet draws runs. Walls and columns drawn below are another
      storey's: a run on this plan does not pass through them. A run crossing a BEAM at this level is flagged for
      its plan position only: no pipe height and no beam depth is drawn, so the heights are NOT checked
  --  REBAR IS NOT READ. A pipe near rebar is never flagged

  THE SIZE. A riser circle's radius is a drawn symbol (lib.plan_stacks may draw it larger or smaller than the pipe).
  A sleeve ring is drawn at its printed size at the plan's scale when plan_sleeves finds that (`size_confirmed`).
  Where the size is NOT confirmed no overlap amount is claimed from it: the thing is flagged by its CENTRE
  (inside the face: how far inside the centre stands), or, when only its drawn symbol reaches the face while the
  centre is outside, it is listed as "touches by the drawn symbol only" under the tolerance heading - never as a
  clash and never dropped - and the item says the size is not confirmed.

  THE DRAWN SCALE. Baily's plans are 3/16" = 1'-0", the registration module counts in 1/4" inches: every residual
  and every distance here is converted with the plan's own scale (`scales`), never the module default.

── TYPICAL PLANS ───────────────────────────────────────────────────────────────────────────────────────

  A plan titled for floors 5, 6 and 7 is drawn once. Its risers and its structure are counted once for EACH floor the
  title names, labelled typical (one flag per floor). The sleeve sheets are one per floor already.

── WHAT THE SLEEVE SHEET ADDS ──────────────────────────────────────────────────────────────────────────

  * sleeves against columns, walls, beams, exactly as risers
  * DRAWING DIFFERENCES (never clashes): a design riser with no sleeve of its system near it; a sleeve set away from
    its riser; and, where the sleeve sheet redraws columns and walls, a column or wall the two sheets do not
    agree on. They are listed on the "Drawings disagree" list for someone to verify.
  * the sleeve sheet's own redraw of columns and walls is used as the structure ONLY when no structural sheet is
    placed on that floor, and every flag then says so
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_clash as C
from lib.plan_sheet import PT_PER_INCH

CONCRETE = "concrete"
ELEMENTS = ("column", "shear_wall", "beam", "slab_opening")
SOLID = ("column", "shear_wall")

KIND_V_COLUMN = "vertical_at_column"
KIND_V_WALL = "vertical_in_concrete_wall"
KIND_V_BEAM = "vertical_through_beam"
KIND_H = "horizontal_pipe_in_concrete"
KIND_DIFF_SLEEVE = "riser_sleeve_difference"
KIND_DIFF_STRUCT = "structure_difference"
CONCRETE_KINDS = (KIND_V_COLUMN, KIND_V_WALL, KIND_V_BEAM, KIND_H)
_KIND_FOR = {"column": KIND_V_COLUMN, "shear_wall": KIND_V_WALL, "beam": KIND_V_BEAM}

#: a riser and a sleeve of one system are the same penetration when their centres are within this (in)
MATCH_IN = 12.0
#: the picture of a spot shows the sleeves drawn within this of the pipes (in)
SPOT_RADIUS_IN = 60.0
#: a sleeve within this of a riser (further than MATCH_IN) is "set away from its riser"; past it, no sleeve near
NEAR_MAX_IN = 30.0
#: a column on one sheet and the other are the same column when their centres are within this (in)
SAME_ELEMENT_IN = 12.0
#: an overlap no deeper than one drawn line (paper points) is a symbol sitting on the face, not a hole through it
DRAWN_LINE_PT = 1.0

#: the riser systems plan_stacks names -> the sleeve sheet's legend names
RISER_TO_SLEEVE = {"sanitary": ("sanitary",), "vent": ("vent",), "storm": ("storm", "cd drain"),
                   "hot water": ("dhw",), "hot water return": ("dhwr",), "cold water": ("dcw",),
                   "gas": ("gas",)}

REDRAW_SOURCE = "sleeve_sheet_redraw"
REDRAW_NOTE = ("structure as redrawn on the sleeve sheet, not read from the structural sheets: no structural sheet "
               "is placed on this floor")
SIZE_NOT_CONFIRMED = "the pipe size is not confirmed (it is a drawn symbol), so this goes by where the middle of the pipe is"

CONCRETE_LIMITS = [
    {"what": "the roof", "why": "the roof is checked only where the list shows it under what was checked, floor by "
     "floor; where it is not shown, no flag does not mean it is clear"},
    {"what": "rebar", "why": "reinforcing steel is not read from the drawings: a pipe near rebar is never flagged, and no "
     "flag or absence of a flag says anything about rebar"},
    {"what": "slab penetrations", "why": "whether each sleeve or opening has an approved core or slab opening is not "
     "checked: a thing inside a drawn slab opening is not flagged, and one outside it is not flagged either"},
    {"what": "ducts through shear walls", "why": "duct runs are not read; a duct opening is read only where the sleeve "
     "sheet draws one"},
    {"what": "anything with unproven height", "why": "this is a plan-view comparison: no pipe's, beam's or wall's height is "
     "proven from the drawings, so a pipe drawn across a beam in plan may pass above or below it. Every flag is "
     "for an engineer to look at, none is a finding"},
]

_STRUCT_WORD = {"column": "column", "shear_wall": "shear wall", "beam": "beam"}


# ══════════════════════════════════════════════════════════════════════════
# 1. Which rows are concrete, and which floors a plan names
# ══════════════════════════════════════════════════════════════════════════

def is_concrete_row(r: dict) -> bool:
    return (r.get("attrs") or {}).get("material") == CONCRETE


def split_structure(rows: Iterable[dict]) -> Tuple[List[dict], List[dict]]:
    """(steel-path rows, concrete rows). A row is concrete only by `attrs.material`; everything else,
    including every hold_down row, stays on the steel path, in its original order."""
    steel, conc = [], []
    for r in rows:
        (conc if is_concrete_row(r) else steel).append(r)
    return steel, conc


def floors_of(title: Optional[str]) -> List[str]:
    """The floors a plan's printed title names, as the pass reads them for every plan (plan_structural.title_levels):
    FLOOR_5 -> "5", ROOF -> "roof". A typical plan's title returns every floor it names (5TH-7TH -> 5, 6, 7);
    a title naming no set of floors returns []."""
    from lib import plan_structural as S
    out = []
    for lv in S.title_levels(title) or ():
        out.append(lv[len("FLOOR_"):] if lv.startswith("FLOOR_") else lv.lower())
    return out


def level_name(floor: str) -> str:
    f = str(floor)
    return f"FLOOR_{f}" if f.isdigit() else f.upper()


def floor_words(floor: str) -> str:
    f = str(floor)
    if f.isdigit():
        n = int(f)
        suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        return f"{n}{suf} floor"
    return f"{f} floor" if f != "roof" else "roof"


def _ppi(scales: Dict[str, float], a_pid: Optional[str]) -> Optional[float]:
    v = (scales or {}).get(str(a_pid)) if a_pid else None
    return float(v) if v else None


def _in(pt: float, ppi: float) -> float:
    return pt / ppi


def _scaled_residual(p_view: Optional[dict], s_view: Optional[dict], ppi: float) -> Optional[dict]:
    """plan_clash.residual_for, in REAL inches of this plan: the registration counts in the module's 1/4" inch
    (PT_PER_INCH pt each), so a 3/16" plan's inches are PT_PER_INCH / ppi larger."""
    r = C.residual_for(p_view, s_view)
    if r is None:
        return None
    k = PT_PER_INCH / ppi
    out = dict(r)
    for key in ("residual_in", "p_to_a_max_in", "s_to_a_max_in", "p_to_a_rms_in", "s_to_a_rms_in"):
        if out.get(key) is not None:
            out[key] = round(float(out[key]) * k, 3)
    out["scale_note"] = (f"counted in this plan's own inches ({ppi:g} pt per inch), not the 1/4 inch default"
                         if abs(k - 1.0) > 1e-9 else None)
    return out


def _pid(ref: Optional[dict]) -> Optional[str]:
    v = (ref or {}).get("page_id")
    return str(v) if v else None


def _a_key(row: dict) -> Tuple[Any, Optional[str]]:
    return row.get("track"), C._a_page_id(row)


# ══════════════════════════════════════════════════════════════════════════
# 2. The gate: which sheets are the same floor
# ══════════════════════════════════════════════════════════════════════════

_SHEET_NO = C._PLAN_SHEET


def _seq(sheet_number: Optional[str]) -> Optional[Tuple[str, int, int]]:
    m = _SHEET_NO.match(str(sheet_number or "").strip().upper())
    return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None


def _title(ref: Optional[dict], idx: Dict[str, dict]) -> Optional[str]:
    t = (ref or {}).get("sheet_title")
    return t if t else (idx.get(str((ref or {}).get("page_id"))) or {}).get("sheet_title")


def _same_floors(a: Sequence[str], b: Sequence[str]) -> bool:
    return bool(a) and sorted(a) == sorted(b)


def gate(structure: Sequence[dict], plumbing: Sequence[dict], sleeves: Sequence[dict],
         pages: Iterable[dict]) -> Dict[str, Any]:
    """{"structure", "plumbing", "sleeves", "refused", "basis"}: the concrete rows whose pair is shown by the
    printed floors of its titles and its series offset, plus a not_checked entry for every pair that is not.

    THE RULE is plan_clash.pair_gate's, with two changes for a concrete set: the floors a title names are a SET
    (a typical plan names 5, 6 and 7), and the series digit is the sheet's own (S-2xx plans). The registration must
    meet the shared confidence floors (re-read from the row); an S pair must also pass its wall check. A sleeve
    sheet's pair is decided in plan_sleeves (title floor, one plan); here its registration is re-read."""
    idx = C._index_by_page(pages)
    refused: List[dict] = []
    basis: Dict[Tuple, dict] = {}

    # ── S pairs ───────────────────────────────────────────────────────────
    spairs: Dict[Tuple, dict] = {}
    wrong_level: List[dict] = []
    for r in structure:
        lv = r.get("level")
        if lv is not None and (r.get("attrs") or {}).get("source") != REDRAW_SOURCE:
            fl_ = floors_of(_title(r.get("a_sheet"), idx))
            if fl_ and str(lv) not in [level_name(f) for f in fl_]:
                wrong_level.append(r)          # a row labelled for a floor its plan's title does not name
    for r in structure:
        if any(r is w for w in wrong_level):
            continue
        if (r.get("attrs") or {}).get("source") == REDRAW_SOURCE:
            continue
        s, a = r.get("s_sheet") or {}, r.get("a_sheet") or {}
        k = (r.get("track"), str(s.get("page_id")), str(a.get("page_id")))
        d = spairs.setdefault(k, {"rows": [], "s": s, "a": a, "reg": r.get("registration")})
        d["rows"].append(r)
    for k, d in spairs.items():
        s, a = d["s"], d["a"]
        sf, af = floors_of(_title(s, idx)), floors_of(_title(a, idx))
        why = None
        if not sf:
            why = f"{s.get('sheet_number')}'s printed title {_title(s, idx)!r} does not name a floor"
        elif not af:
            why = f"{a.get('sheet_number')}'s printed title {_title(a, idx)!r} does not name a floor"
        elif not _same_floors(sf, af):
            why = (f"{s.get('sheet_number')} prints floor(s) {', '.join(sf)} ({_title(s, idx)!r}) and "
                   f"{a.get('sheet_number')} prints {', '.join(af)} ({_title(a, idx)!r}): not the same floor(s), "
                   "whatever the registration says")
        d.update(floors=sf, why=why)
    by_track_series: Dict[Tuple, List] = defaultdict(list)
    for k, d in spairs.items():
        if d["why"] is None:
            si, ai = _seq(d["s"].get("sheet_number")), _seq(d["a"].get("sheet_number"))
            d["off"] = (si[2] - ai[2]) if si and ai else None
            by_track_series[(k[0], si[1] if si else None)].append((k, d))
    for (track, ser), ok in by_track_series.items():
        maj = C._majority([d["off"] for _k, d in ok])
        for k, d in ok:
            if d["off"] is None:
                d["why"] = (f"{d['s'].get('sheet_number')} or {d['a'].get('sheet_number')} is not a numbered plan "
                            "sheet: the series offset cannot be read")
            elif maj is None:
                d["why"] = "the track's S/A pairs state no one series offset"
            elif d["off"] != maj:
                d["why"] = (f"{d['s'].get('sheet_number')} pairs with {d['a'].get('sheet_number')} at "
                            f"{d['off']:+d} in the series; the track's offset is {maj:+d}")
    for k, d in spairs.items():
        if d["why"] is None:
            d["why"] = C._floors_problem(d["reg"]) or C._wall_problem(d["reg"])
        if d["why"]:
            refused.append(C._not_checked(
                "structure pair", f"{d['s'].get('sheet_number')} on {d['a'].get('sheet_number')}", k[0],
                None, C._sheet(d["a"]), "the pair is not shown to be one floor: " + d["why"],
                rows_held_back=len(d["rows"]), basis="refused", material=CONCRETE))
    if wrong_level:
        refused.append(C._not_checked(
            "structure rows", f"{len(wrong_level)} rows", wrong_level[0].get("track"), None, C._sheet(wrong_level[0].get("a_sheet")),
            "the pair is not shown to be one floor: these rows are labelled for a floor the plan's printed title does not name",
            rows_held_back=len(wrong_level), basis="refused", material=CONCRETE))
    bad_s = {k for k, d in spairs.items() if d["why"]}
    keep_s = [r for r in structure
              if not any(r is w for w in wrong_level) and (r.get("attrs") or {}).get("source") == REDRAW_SOURCE
              or (r.get("track"), str((r.get("s_sheet") or {}).get("page_id")),
                  str((r.get("a_sheet") or {}).get("page_id"))) not in bad_s]
    for k, d in spairs.items():
        if not d["why"]:
            b = basis.setdefault((k[0], k[2]), {"floors": d["floors"], "p": []})
            b["s"] = f"{d['s'].get('sheet_number')} {_title(d['s'], idx)!r}"
            b["s_basis"] = C.PAIR_BASIS_S

    # ── P pairs ───────────────────────────────────────────────────────────
    ppairs: Dict[Tuple, dict] = {}
    for r in plumbing:
        if r.get("record_type") not in ("pipe_segments", "stack") or r.get("level") == C.BELOW_SLAB_LEVEL:
            continue
        placed = (r.get("segments") is not None or r.get("curves") is not None
                  if r["record_type"] == "pipe_segments" else bool(r.get("footprint_arch")))
        if not placed:
            continue
        a = r.get("a_sheet") or {}
        k = (r.get("track"), str(r.get("plumbing_page_id")), str(a.get("page_id") or r.get("arch_page_id")))
        d = ppairs.setdefault(k, {"rows": [], "a": a, "p_sheet": r.get("plumbing_sheet"), "reg": r.get("registration")})
        d["rows"].append(r)
    for k, d in ppairs.items():
        a = d["a"]
        pp = idx.get(k[1]) or {}
        pf, af = floors_of(pp.get("sheet_title")), floors_of(_title(a, idx))
        why = None
        if not pp:
            why = f"{d['p_sheet']} is not in the track's index: its printed title cannot be read"
        elif not pf:
            why = f"{d['p_sheet']}'s printed title {pp.get('sheet_title')!r} does not name a floor"
        elif not af:
            why = f"{a.get('sheet_number')}'s printed title {_title(a, idx)!r} does not name a floor"
        elif not _same_floors(pf, af):
            why = (f"{d['p_sheet']} prints floor(s) {', '.join(pf)} and {a.get('sheet_number')} prints "
                   f"{', '.join(af)}: not the same floor(s), whatever the registration says")
        d.update(floors=pf, why=why, p_title=pp.get("sheet_title"))
    by_track_series = defaultdict(list)
    for k, d in ppairs.items():
        if d["why"] is None:
            pi, ai = _seq(d["p_sheet"]), _seq(d["a"].get("sheet_number"))
            d["off"] = (pi[2] - ai[2]) if pi and ai else None
            by_track_series[(k[0], pi[1] if pi else None)].append((k, d))
    for (track, ser), ok in by_track_series.items():
        maj = C._majority([d["off"] for _k, d in ok])
        for k, d in ok:
            if d["off"] is None:
                d["why"] = (f"{d['p_sheet']} or {d['a'].get('sheet_number')} is not a numbered plan sheet: "
                            "the series offset cannot be read")
            elif maj is None:
                d["why"] = "the track's P/A pairs state no one series offset"
            elif d["off"] != maj:
                d["why"] = (f"{d['p_sheet']} pairs with {d['a'].get('sheet_number')} at {d['off']:+d} in the "
                            f"series; the track's offset is {maj:+d}")
    for k, d in ppairs.items():
        if d["why"] is None:
            d["why"] = C._floors_problem(d["reg"])
        if d["why"]:
            refused.append(C._not_checked(
                "plumbing pair", f"{d['p_sheet']} on {d['a'].get('sheet_number')}", k[0], None, C._sheet(d["a"]),
                "the pair is not shown to be one floor: " + d["why"], rows_held_back=len(d["rows"]),
                plumbing_sheet=d["p_sheet"], basis="refused", material=CONCRETE))
    bad_p = {k for k, d in ppairs.items() if d["why"]}
    keep_p = []
    for r in plumbing:
        a = r.get("a_sheet") or {}
        k = (r.get("track"), str(r.get("plumbing_page_id")), str(a.get("page_id") or r.get("arch_page_id")))
        if k not in bad_p:
            keep_p.append(r)
    for k, d in ppairs.items():
        if not d["why"]:
            b = basis.setdefault((k[0], k[2]), {"floors": d["floors"], "p": []})
            b["p"].append(f"{d['p_sheet']} {d['p_title']!r}")
            b["p_basis"] = C.PAIR_BASIS_P

    # ── sleeves: the registration re-read (the pair itself is title-decided in plan_sleeves) ──
    keep_sl: List[dict] = []
    bad_sheet: Dict[Tuple, str] = {}
    for r in sleeves:
        sk = (r.get("track"), str((r.get("sheet") or {}).get("page_id")))
        if sk in bad_sheet:
            continue
        why = None
        a_title = _title(r.get("a_sheet"), idx)
        if str(r.get("floor")) not in floors_of(a_title):
            why = (f"the sleeve sheet is for floor {r.get('floor')} but {(r.get('a_sheet') or {}).get('sheet_number')} "
                   f"prints {', '.join(floors_of(a_title)) or 'no floor'}")
        elif r.get("footprint_arch") is None:
            why = str(r.get("placement_refused") or "not placed")
        else:
            why = C._floors_problem(r.get("registration"))
        if why:
            bad_sheet[sk] = why
        else:
            keep_sl.append(r)
    held: Dict[Tuple, int] = defaultdict(int)
    for r in sleeves:
        sk = (r.get("track"), str((r.get("sheet") or {}).get("page_id")))
        if sk in bad_sheet:
            held[sk] += 1
    for sk, why in bad_sheet.items():
        ex = next(r for r in sleeves if (r.get("track"), str((r.get("sheet") or {}).get("page_id"))) == sk)
        refused.append(C._not_checked(
            "sleeve sheet", f"{ex.get('floor')} floor sleeves", sk[0], level_name(ex.get("floor")),
            C._sheet(ex.get("a_sheet")), "the sleeves are not placed on the plan: " + why,
            rows_held_back=held[sk], basis="refused", material=CONCRETE))
    return {"structure": keep_s, "plumbing": keep_p, "sleeves": keep_sl, "refused": refused, "basis": basis}


# ══════════════════════════════════════════════════════════════════════════
# 3. One vertical thing, or one run, against one polygon
# ══════════════════════════════════════════════════════════════════════════

def _centre(poly) -> Tuple[float, float]:
    return sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)


def vertical_entry(thing: dict, poly, ppi: float, residual: Optional[dict]) -> Optional[dict]:
    """The entry for a riser / sleeve / opening against one polygon, or None when it neither lies in nor
    touches it. See the module docstring, THE SIZE."""
    fp = thing["footprint_arch"]
    confirmed = bool(fp.get("size_confirmed"))
    as_drawn = False
    if fp["type"] == "circle":
        cx, cy, r = fp["x"], fp["y"], fp["r"]
        inside = C.point_in_poly((cx, cy), poly)
        d = C.boundary_dist((cx, cy), poly)
        if confirmed:
            rel, gap = C.circle_relation(cx, cy, r, poly)
            if rel == "outside" and gap > DRAWN_LINE_PT:
                return None
            if rel == "outside":                 # a gap of under one drawn line: it touches as drawn
                overlap, relation, as_drawn = 0.0, "touches as drawn", True
            else:
                overlap = round(_in(C.circle_penetration(cx, cy, r, poly), ppi), 2)
                relation = "inside" if rel == "inside" else "crosses an edge"
            depth = round(_in(d, ppi), 2) if inside else 0.0
            touch_only = False
        else:
            if not inside and d > r:
                return None
            overlap = None
            depth = round(_in(d, ppi), 2) if inside else 0.0
            touch_only = not inside
            relation = ("centre inside" if inside else "touches by the drawn symbol only")
        out_gap = None if inside else round(_in(max(d - r, 0.0), ppi), 2)
    else:                                        # an opening: a drawn rectangle
        corners = fp["polygon"]
        cx, cy = fp["x"], fp["y"]
        inside = C.point_in_poly((cx, cy), poly)
        gap_pt = 0.0 if inside else min(C.seg_poly_dist(a, b, poly) for a, b in C._edges(corners))
        if gap_pt > DRAWN_LINE_PT or (gap_pt > 0 and not confirmed):
            return None
        as_drawn = gap_pt > 0
        overlap = (0.0 if as_drawn else round(_in(C.penetration_depth(corners, poly), ppi), 2)) if confirmed else None
        depth = round(_in(C.boundary_dist((cx, cy), poly), ppi), 2) if inside else 0.0
        touch_only = (not inside) and (not confirmed or overlap == 0)
        relation = ("inside" if confirmed and inside else "centre inside" if inside
                    else "touches as drawn" if as_drawn else "crosses an edge" if confirmed and overlap and overlap > 0 else "touches")
        out_gap = None if inside else round(_in(gap_pt, ppi), 2)
    # the number Roy's rule reads: the overlap when the size is confirmed, else how deep the CENTRE stands
    measure = overlap if overlap is not None else depth
    line_in = _in(DRAWN_LINE_PT, ppi)
    on_line = confirmed and (as_drawn or measure <= line_in)
    tol = (touch_only and not confirmed) or C.within_tolerance(measure, residual) or on_line
    return {"x": round(cx, 2), "y": round(cy, 2), "r_pt": round(fp["r"], 2) if fp["type"] == "circle" else None,
            "relation": relation, "centre_inside": bool(inside),
            "centre_depth_in": depth, "gap_in": out_gap, "overlap_in": overlap,
            "size_confirmed": confirmed, "within_tolerance": bool(tol),
            "tolerance_basis": ("touches by the drawn symbol only: the size is not confirmed, so no overlap is claimed"
                                if touch_only and not confirmed else
                                ("it touches the concrete as drawn, within the width of one drawn line: verify on site" if on_line else
                                 None if not tol else
                                 f"{'overlap' if overlap is not None else 'centre depth'} {measure:g} in is smaller than the "
                                 f"registration residual {residual['residual_in']:g} in"))}


def _pair_residual(t: dict, el: dict, s_view: Optional[dict], ppi: float) -> Optional[dict]:
    """The residual between a vertical thing and a structural element. A sleeve and an element redrawn on the SAME
    sleeve sheet share one registration: no registration error lies between them (residual 0), so Roy's tolerance
    rule never softens it. Anything else: the two registrations that place them, added."""
    if (el.get("attrs") or {}).get("source") == REDRAW_SOURCE and t.get("sheet_page_id") \
            and str((el.get("s_sheet") or {}).get("page_id")) == t["sheet_page_id"]:
        return {"rule": "same sheet: the thing and the element are drawn on one sleeve sheet and placed by one "
                        "registration", "residual_in": 0.0, "p_to_a_max_in": 0.0, "s_to_a_max_in": 0.0,
                "p_to_a_rms_in": None, "s_to_a_rms_in": None, "scale_note": None}
    return _scaled_residual(t.get("registration"), s_view, ppi)


def _thing_label(t: dict) -> dict:
    if t.get("source") == "riser":
        sysn = t.get("system")
        return {"what": "riser", "system": sysn, "tag": t.get("tag_id"), "size": None}
    sz = t.get("printed_size_in")
    return {"what": "opening" if t.get("kind") == "opening" else "sleeve", "system": t.get("system"),
            "tag": None, "size": sz}


# ══════════════════════════════════════════════════════════════════════════
# 4. The check
# ══════════════════════════════════════════════════════════════════════════

def _elements(structure: Sequence[dict]) -> Dict[Tuple, List[dict]]:
    out: Dict[Tuple, List[dict]] = defaultdict(list)
    for r in structure:
        if r.get("element") not in ELEMENTS or not r.get("polygon_a"):
            continue
        out[_a_key(r)].append(r)
    return out


def _element_name(r: dict) -> str:
    w = _STRUCT_WORD.get(r.get("element"), str(r.get("element")))
    tag = r.get("tag")
    return f"concrete {w} {tag}".strip() if tag else f"concrete {w}"


def _thing_systems(things: Sequence[dict]) -> str:
    seen = []
    for t in things:
        s = t.get("system") or "system not told"
        if s not in seen:
            seen.append(s)
    return ", ".join(seen)


def _risers(prows: Sequence[dict]) -> List[dict]:
    out = []
    for r in prows:
        if r.get("record_type") != "stack" or not r.get("footprint_arch"):
            continue
        sysl = r.get("pipe_systems") or r.get("group_systems")
        sysn = r.get("system") or (sysl[0] if isinstance(sysl, (list, tuple)) and len(sysl) == 1
                                   else (r.get("tag_system") if not sysl else None))
        out.append({"source": "riser", "footprint_arch": dict(r["footprint_arch"], size_confirmed=False),
                    "system": sysn, "systems": list(sysl) if isinstance(sysl, (list, tuple)) else ([sysn] if sysn else []),
                    "tag_id": r.get("tag_id"), "plumbing_sheet": r.get("plumbing_sheet"),
                    "registration": C._margin_view(r.get("registration")), "row": r})
    return out


def _sleeve_things(srows: Sequence[dict]) -> List[dict]:
    out = []
    for r in srows:
        fp = r.get("footprint_arch")
        if not fp:
            continue
        out.append({"source": "sleeve", "kind": r.get("kind"), "footprint_arch": fp, "system": r.get("system"),
                    "system_note": r.get("system_note"), "printed_size_in": r.get("printed_size_in"),
                    "printed_text": r.get("printed_text"), "sheet": (r.get("sheet") or {}).get("sheet_number"), "sheet_title": (r.get("sheet") or {}).get("sheet_title"),
                    "revision_dates": r.get("revision_dates") or [],
                    "registration": C._margin_view(r.get("registration")), "floor": r.get("floor"), "row": r,
                    "sheet_page_id": str((r.get("sheet") or {}).get("page_id"))})
    return out


def _flag_item(kind: str, el: dict, entries: List[dict], floor: str, typical: Sequence[str], a_sheet: dict,
               track: Any, source: str, residual: Optional[dict], ppi: float, sheet_label: str,
               structure_note: Optional[str], drawn_as: str, tolerance: bool, pair_basis=None) -> dict:
    name = _element_name(el)
    base_label = C.TOLERANCE_LABEL if tolerance else C.FLAG_LABEL
    fid = C._flag_id(*(["tolerance"] if tolerance else []), kind, track, (a_sheet or {}).get("page_id"), floor,
                     el.get("tag"), source, round(_centre(el["polygon_a"])[0], 1), round(_centre(el["polygon_a"])[1], 1))
    item = {"record_type": "clash_within_tolerance" if tolerance else "clash_flag", "emit_version": C.EMIT_VERSION,
            "label": base_label, "kind": C.KIND_TOLERANCE if tolerance else kind,
            "of_kind": kind if tolerance else None, "concrete": True, "source": source,
            "track": track, "level": level_name(floor), "floor": floor, "typical_floors": list(typical),
            "a_sheet": a_sheet,
            "frame": {"label": f"{(el.get('s_sheet') or {}).get('sheet_number') or 'structure'} {name}",
                      "name": name, "element": el.get("element"), "tag": el.get("tag"),
                      "polygon_a": el["polygon_a"], "s_sheet": el.get("s_sheet"), "drawn_as": drawn_as,
                      "material": CONCRETE, "registration": C._margin_view(el.get("registration")),
                      "structure_note": structure_note},
            "plumbing": {"sheet_number": sheet_label},
            "registration_margins": {"s_to_a": (el.get("registration") or {}).get("margin")},
            "structure_note": structure_note, "tolerance_in": 0.0, "system": None,
            "entries": entries, "flag_id": fid, "pair_basis": pair_basis,
            "counts": {"entries": len(entries), "runs": 0, "risers": 0},
            "scale_pt_per_in": ppi}
    item["overlap_in"] = max((e["overlap_in"] for e in entries if e.get("overlap_in") is not None), default=None)
    if tolerance and entries and all("as drawn" in str(e.get("tolerance_basis")) for e in entries):
        item["overlap_in"] = None            # it touches the face as drawn: no overlap amount is claimed
    item["centre_depth_in"] = max((e.get("centre_depth_in") or 0.0 for e in entries), default=0.0)
    item["residual"] = residual
    item["residual_in"] = None if residual is None else residual["residual_in"]
    item["residual_rule"] = C.RESIDUAL_RULE if residual is not None else (
        "not applied: the structure's or the sheet's registration carries no max_in")
    for e in entries:
        e.setdefault("residual_in", item["residual_in"])
    return item


def _coverage_row(track, a_sheet, floor, typical, checked: List[str], not_checked: List[str],
                  counts: dict) -> dict:
    return {"record_type": "clash_coverage", "emit_version": C.EMIT_VERSION, "track": track, "level": level_name(floor),
            "floor": floor, "typical_floors": list(typical), "a_sheet": a_sheet, "checked": checked,
            "not_checked": not_checked, "counts": counts}


def _riser_evidence(things: Sequence[dict], sleeves: Sequence[dict], floor: str, ppi: float, facts: Dict[str, Any]) -> dict:
    """What the two drawings show at a riser group that stands in or touches concrete: the plumbing sheet and its
    printed dates, the sleeve sheet and its printed dates, and, for each drawn pipe, the nearest sleeve of its
    systems (None when the floor has none). Nothing here says which drawing governs."""
    rows = [t.get("row") or {} for t in things]
    sheets = sorted({str(t.get("plumbing_sheet")) for t in things if t.get("plumbing_sheet")})
    pdates = sorted({d for r in rows for d in ((facts.get("dates") or {}).get(str(r.get("plumbing_page_id"))) or [])})
    sdates = sorted({d for sl in sleeves for d in (sl.get("revision_dates") or [])})
    rnd = [s_ for s_ in sleeves if s_.get("kind") == "round"]
    per = []
    for t in things:
        want = set()
        for sy in (t.get("systems") or ([t["system"]] if t.get("system") else [])):
            want.update(RISER_TO_SLEEVE.get(str(sy), ()))
        pool = [s_ for s_ in rnd if (not want) or (s_.get("system") in want)]
        best = min(pool, key=lambda s_: _dist(t, s_), default=None)
        per.append({"systems": t.get("systems") or [], "nearest_sleeve_in": None if best is None else round(_dist(t, best) / ppi, 1),
                    "nearest_sleeve_system": None if best is None else best.get("system")})
    notes = list(facts.get("notes") or [])
    if things:
        cx = sum(t["footprint_arch"]["x"] for t in things) / len(things)
        cy = sum(t["footprint_arch"]["y"] for t in things) / len(things)
        around = [{"x": round(s_["footprint_arch"]["x"], 1), "y": round(s_["footprint_arch"]["y"], 1),
                   "r": round(s_["footprint_arch"].get("r", 3.0), 2), "system": s_.get("system")}
                  for s_ in rnd if math.hypot(s_["footprint_arch"]["x"] - cx, s_["footprint_arch"]["y"] - cy) <= SPOT_RADIUS_IN * ppi]
    else:
        around = []
    return {"floor": floor, "plumbing_sheets": sheets, "plumbing_dates": pdates,
            "sleeve_sheets": sorted({str(s_.get("sheet_title") or s_.get("sheet")) for s_ in sleeves if s_.get("sheet_title") or s_.get("sheet")}),
            "sleeve_dates": sdates, "sleeves_on_floor": len(sleeves), "per_pipe": per, "match_in": MATCH_IN,
            "sleeves_around": around[:60], "none_within_match": all(x["nearest_sleeve_in"] is None or x["nearest_sleeve_in"] > MATCH_IN for x in per),
            "note": notes[0] if notes else None}


def check_concrete(structure: Sequence[dict], plumbing: Sequence[dict], sleeves: Sequence[dict],
                   pages: Iterable[dict], *, scales: Optional[Dict[str, float]] = None,
                   redraw: Sequence[dict] = (), facts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{"flags", "within_tolerance", "differences", "not_checked", "coverage", "refused_pairs"} for the concrete rows.
    `structure` are the concrete rows, `plumbing` the rows on the same plans, `sleeves` plan_sleeves' rows,
    `redraw` the structure read from the sleeve sheets (used only where no structural sheet is placed)."""
    scales = dict(scales or {})
    facts = facts or {}
    pages = list(pages)
    idx = C._index_by_page(pages)
    g = gate(list(structure) + list(redraw), plumbing, sleeves, pages)
    els = _elements(g["structure"])
    # a floor with a structural sheet uses it; the sleeve sheet's own redraw only fills floors with none
    real_keys = {k for k, v in _elements([r for r in g["structure"]
                                          if (r.get("attrs") or {}).get("source") != REDRAW_SOURCE]).items() if v}
    flags: List[dict] = []
    tol_items: List[dict] = []
    differences: List[dict] = []
    not_checked: List[dict] = list(g["refused"])
    coverage: List[dict] = []
    prow_by: Dict[Tuple, List[dict]] = defaultdict(list)
    for r in g["plumbing"]:
        if r.get("record_type") in ("pipe_segments", "stack"):
            if r.get("level") == C.BELOW_SLAB_LEVEL:
                continue
            prow_by[_a_key(r)].append(r)
    sl_by: Dict[Tuple, List[dict]] = defaultdict(list)
    for r in g["sleeves"]:
        sl_by[_a_key(r)].append(r)
    # rows that never reached a plan are not checked, by name (as plan_clash does for steel)
    for r in plumbing:
        rt = r.get("record_type")
        if rt == "stack" and not r.get("footprint_arch") and r.get("level") != C.BELOW_SLAB_LEVEL \
                and not C._below_slab_text(r.get("placement_refused"), r.get("reason")):
            not_checked.append(C._not_checked(
                "stack", f"{r.get('plumbing_sheet')} {r.get('tag_id') or 'tag unread'}", r.get("track"), None,
                C._sheet(r.get("a_sheet")), "the stack has no footprint on an architectural plan: "
                + str(r.get("placement_refused") or r.get("reason") or r.get("status")),
                plumbing_sheet=r.get("plumbing_sheet"), stack_status=r.get("status"), material=CONCRETE))
        elif rt == "pipe_segments" and r.get("segments") is None and r.get("curves") is None \
                and r.get("level") != C.BELOW_SLAB_LEVEL and not C._below_slab_text(r.get("placement_refused")):
            not_checked.append(C._not_checked(
                "pipes", f"{r.get('plumbing_sheet')} pipes", r.get("track"), None, C._sheet(r.get("a_sheet")),
                "the plumbing sheet's pipes are not placed on an architectural plan: "
                + str(r.get("placement_refused") or "no placement"), plumbing_sheet=r.get("plumbing_sheet"),
                material=CONCRETE))
    keys = sorted(set(els) | set(prow_by) | set(sl_by), key=lambda k: (str(k[0]), str(k[1])))
    for key in keys:
        track, a_pid = key
        a_ref = None
        for src in (els.get(key) or []) + (prow_by.get(key) or []) + (sl_by.get(key) or []):
            if src.get("a_sheet"):
                a_ref = C._sheet(src["a_sheet"])
                break
        a_title = (a_ref or {}).get("sheet_title") or (idx.get(str(a_pid)) or {}).get("sheet_title")
        floors = floors_of(a_title)
        ppi = _ppi(scales, a_pid)
        all_els = list(els.get(key) or [])
        real_els = [e for e in all_els if (e.get("attrs") or {}).get("source") != REDRAW_SOURCE]
        redraw_els = [e for e in all_els if (e.get("attrs") or {}).get("source") == REDRAW_SOURCE]
        if not floors:
            not_checked.append(C._not_checked(
                "plan", (a_ref or {}).get("sheet_number"), track, None, a_ref,
                f"the plan's printed title {a_title!r} does not name a floor: not checked", material=CONCRETE))
            continue
        if ppi is None:
            not_checked.append(C._not_checked(
                "plan", (a_ref or {}).get("sheet_number"), track, None, a_ref,
                "the plan's scale could not be read, so no distance in inches can be stated: not checked",
                material=CONCRETE))
            continue
        typical = floors if (len(floors) > 1 and all(f.isdigit() for f in floors)) else []
        risers = _risers(prow_by.get(key, []))
        pipe_rows = [r for r in prow_by.get(key, []) if r.get("record_type") == "pipe_segments"]
        for fl in floors:
            # a floor reads the structural sheets when one is placed on its plan; only otherwise the redraw ON THAT
            # FLOOR'S OWN sleeve sheet (a typical plan has one redraw per floor, each from its own sheet)
            floor_real = [e for e in real_els if e.get("level") is None or str(e.get("level")) == level_name(fl)]
            elements = floor_real if real_els else [e for e in redraw_els if str(e.get("level")) == fl]
            using_redraw = bool(elements) and not real_els
            in_struct: List[dict] = []
            my_sleeves = _sleeve_things([r for r in sl_by.get(key, []) if str(r.get("floor")) == fl])
            sheet_in = sorted({str(t["sheet"]) for t in my_sleeves if t.get("sheet")})
            ck: List[str] = []
            nc: List[str] = []
            cnt = {"risers": len(risers), "sleeves": len(my_sleeves), "columns": 0, "shear_walls": 0,
                   "beams": 0, "beams_below_not_used": 0, "run_pieces": 0, "flags": 0, "within_tolerance": 0}
            if not elements:
                nc.append("no concrete column, wall or beam is placed on this plan (no structural sheet paired with it "
                          "and none redrawn on a sleeve sheet): nothing is compared with structure")
            else:
                for e in elements:
                    if e["element"] == "column":
                        cnt["columns"] += 1
                    elif e["element"] == "shear_wall":
                        cnt["shear_walls"] += 1
                    elif e["element"] == "beam" and (e.get("attrs") or {}).get("drawn_as") != "below":
                        cnt["beams"] += 1
                    elif e["element"] == "beam":
                        cnt["beams_below_not_used"] += 1
                if using_redraw:
                    nc.append(REDRAW_NOTE)
                ck.append(f"{cnt['columns']} columns, {cnt['shear_walls']} concrete shear walls and {cnt['beams']} beams "
                          "placed on this plan" + (" (as redrawn on the sleeve sheet)" if using_redraw else ""))
                if not cnt["beams"] and not any(e["element"] == "beam" for e in elements):
                    nc.append("no beam is placed on this plan: pipes through beams are not checked")
                if cnt["beams_below_not_used"]:
                    nc.append(f"{cnt['beams_below_not_used']} beams drawn below are not used: they belong to the slab beneath")
                if typical:
                    ck.append("typical plan: drawn once and counted for floors " + ", ".join(typical))
            if risers:
                ck.append(f"{len(risers)} design risers against the columns and walls at and below this level "
                          "and the beams at this level")
            else:
                nc.append("no design riser is placed on this plan: risers are not checked")
            if my_sleeves:
                ck.append(f"{len(my_sleeves)} sleeves and openings from the sleeve sheet ({', '.join(sheet_in) or 'this floor'}) "
                          "against the same")
            else:
                nc.append("no sleeve sheet is placed for this floor: sleeves are not checked, and no riser is compared with a sleeve")
            if pipe_rows:
                ck.append("horizontal pipe runs against the columns and shear walls drawn at this level")
            else:
                nc.append("no horizontal pipe is placed on this plan: runs are not checked")
            nc.append("beam depth and pipe height are not drawn: a run across a beam is flagged by its plan position only"
                      if pipe_rows and cnt["beams"] else "pipe heights are not drawn: every flag is a plan-view flag")
            if any(r_.get("runs") for r_ in pipe_rows):
                nc.append("ceiling pipes hang under the slab above: the beams of the floor above, and how deep they are, are not checked against them")
            nc.append("ducts and sprinklers are not checked: they are on their own drawings, which are not read here")
            nc.append("rebar is not read")
            # ── the structure, drawn at or below ────────────────────────
            if elements:
                for e in sorted(elements, key=lambda r: (str(r.get("element")), _centre(r["polygon_a"])[1], _centre(r["polygon_a"])[0])):
                    elem = e["element"]
                    if elem == "slab_opening":
                        continue
                    drawn_as = (e.get("attrs") or {}).get("drawn_as") or "at_level"
                    if elem == "beam" and drawn_as == "below":
                        continue
                    kind = _KIND_FOR[elem]
                    note = e.get("structure_note") or (REDRAW_NOTE if using_redraw else None)
                    s_view = e.get("registration")
                    # vertical: risers, then sleeves
                    for source, things in (("riser", risers), ("sleeve", my_sleeves)):
                        keep, within = [], []
                        for t in things:
                            res = _pair_residual(t, e, s_view, ppi)
                            ent = vertical_entry(t, e["polygon_a"], ppi, res)
                            if ent is None:
                                continue
                            ent = dict(ent, **_thing_label(t), plumbing_sheet=t.get("plumbing_sheet") or t.get("sheet"),
                                       residual=res)
                            ent["_thing"] = t
                            if source == "riser":
                                in_struct.append(t)
                            if t.get("source") == "sleeve":
                                ent["printed_text"] = t.get("printed_text")
                                ent["system_note"] = t.get("system_note")
                            (within if ent["within_tolerance"] else keep).append(ent)
                        for part, out_list, tl in ((keep, flags, False), (within, tol_items, True)):
                            if not part:
                                continue
                            things_hit = [p_.pop("_thing") for p_ in part]
                            rs = [p_.get("residual") for p_ in part]
                            res0 = None if any(r_ is None for r_ in rs) else min(rs, key=lambda r_: r_["residual_in"])
                            for p_ in part:
                                p_["residual_in"] = None if p_.get("residual") is None else p_["residual"]["residual_in"]
                                p_.pop("residual", None)
                            sheet_label = ", ".join(sorted({str(p_["plumbing_sheet"]) for p_ in part if p_.get("plumbing_sheet")}))
                            out_list.append(_flag_item(kind, e, part, fl, typical, a_ref, track, source, res0, ppi,
                                                       sheet_label, note, drawn_as, tl,
                                                       g["basis"].get((track, a_pid))))
                            if source == "riser":
                                out_list[-1]["evidence"] = _riser_evidence(things_hit, my_sleeves, fl, ppi, facts)
                    # horizontal runs: only columns and shear walls at this level, and beams at this level
                    if drawn_as == "below" or not pipe_rows:
                        continue
                    for prow in pipe_rows:
                        if elem == "beam" and (prow.get("runs") or prow.get("ceiling")):
                            continue            # a ceiling pipe hangs under the slab above: the beams there are NOT checked
                        pieces = []
                        for kind_, i, ptsl, system in C._pieces(prow):
                            if C.path_poly_dist(ptsl, e["polygon_a"]) > 0:
                                continue
                            pieces.append({"piece": kind_, "index": i, "points": [[round(p[0], 2), round(p[1], 2)] for p in ptsl],
                                           "system": system or "unknown",
                                           "overlap_in": round(_in(C.penetration_depth(ptsl, e["polygon_a"]), ppi), 2)})
                        if not pieces:
                            continue
                        riser_ids = set()
                        for comp in C.components(pieces):
                            if C.is_riser(comp):
                                riser_ids.update(id(p_) for p_ in comp)
                        runs = [p_ for p_ in pieces if id(p_) not in riser_ids]
                        if not runs:
                            continue
                        cnt["run_pieces"] += len(runs)
                        res = _scaled_residual(prow.get("registration") and C._margin_view(prow["registration"]), s_view, ppi)
                        bysys: Dict[str, List[dict]] = defaultdict(list)
                        for p_ in runs:
                            bysys[p_["system"]].append(p_)
                        for system, ps in sorted(bysys.items()):
                            keep = [p_ for p_ in ps if not C.within_tolerance(p_["overlap_in"], res)]
                            tolp = [p_ for p_ in ps if C.within_tolerance(p_["overlap_in"], res)]
                            for part, out_list, tl in ((keep, flags, False), (tolp, tol_items, True)):
                                if not part:
                                    continue
                                ents = [dict(p_, what="pipe run", relation="drawn across it in plan", centre_inside=None,
                                             centre_depth_in=None, gap_in=None, size_confirmed=True,
                                             plumbing_sheet=prow.get("plumbing_sheet")) for p_ in part]
                                it = _flag_item(KIND_H, e, ents, fl, typical, a_ref, track, "pipe",
                                                res, ppi, str(prow.get("plumbing_sheet")), note, drawn_as, tl,
                                                g["basis"].get((track, a_pid)))
                                it["system"] = system
                                it["flag_id"] = C._flag_id(*(["tolerance"] if tl else []), "H", track, a_pid, fl, e.get("tag"),
                                                           round(_centre(e["polygon_a"])[0], 1), round(_centre(e["polygon_a"])[1], 1),
                                                           prow.get("plumbing_sheet"), system)
                                it["heights_note"] = ("pipe and beam heights are not drawn, so this says only that the pipe "
                                                      "crosses the beam in plan" if e["element"] == "beam" else None)
                                it["counts"] = {"pieces": len(ents), "runs": len(C.components([dict(x, points=x["points"]) for x in ents])),
                                                "risers": 0, "entries": len(ents)}
                                out_list.append(it)
            # ── design risers against sleeves: differences, never clashes ──
            if risers and my_sleeves:
                rd = riser_sleeve_differences(risers, my_sleeves, fl, typical, a_ref, track, ppi, in_structure=in_struct)
                differences += [rd["summary"]] + rd["groups"]
            coverage.append(_coverage_row(track, a_ref, fl, typical, ck, nc, cnt))
    # a plan with nothing near any structure is simply absent from the flags
    for it in flags + tol_items:
        pass
    # structure differences (the sleeve sheet's redraw against the structural sheets)
    differences += structure_differences(g["structure"], scales, idx)
    return {"flags": flags, "within_tolerance": tol_items, "differences": differences, "not_checked": not_checked,
            "coverage": coverage, "gate": g}


# ══════════════════════════════════════════════════════════════════════════
# 5. Drawing differences (never clashes)
# ══════════════════════════════════════════════════════════════════════════

def _dist(a: dict, b: dict) -> float:
    return math.hypot(a["footprint_arch"]["x"] - b["footprint_arch"]["x"], a["footprint_arch"]["y"] - b["footprint_arch"]["y"])


def _group_key(rz: dict) -> Tuple:
    r = rz.get("row") or {}
    return (rz.get("plumbing_sheet"), rz.get("tag_id") or tuple(r.get("tag_at") or ()) or id(rz))


def riser_sleeve_differences(risers: Sequence[dict], sleeves: Sequence[dict], floor: str, typical: Sequence[str],
                             a_ref: dict, track: Any, ppi: float, *, in_structure: Sequence[dict] = (),
                             dates: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Design risers against the sleeves of their systems: DRAWING DIFFERENCES to verify, never clashes.
    {"summary": one row for the floor, "groups": rows for riser groups with no sleeve near, "counts": {...}}.

    A riser circle is matched to a sleeve of one of its group's systems (the sleeve legend's names; a group whose
    systems are not told is matched to any pipe sleeve and says so) within MATCH_IN. WHY 12 IN, FROM THE DATA: on
    Baily the nearest same-system sleeve is within 12 in for 66% of the risers; the same risers moved 25-65 in in a
    random direction find one within 12 in only 11% of the time (45% at 30 in), so 12 in separates a drawn match
    from chance and 30 in does not.
    NOT LISTED ONE BY ONE: a riser within 12 in of a sleeve (matched); one 12 to 30 in away (counted on the floor's
    summary line); a riser in or touching a column or wall (its own flag item carries the sleeve evidence).
    LISTED: a riser GROUP (one tag, drawn as 1 to 5 circles) none of whose circles has a sleeve of its systems within
    12 in and none of which is in structure, one item per group. A sleeve with no riser is never listed: a floor has
    many fixture-drain sleeves with no riser tag."""
    rnd = [s for s in sleeves if s.get("kind") == "round"]
    in_ids = {id(x) for x in in_structure}
    groups: Dict[Tuple, List[dict]] = defaultdict(list)
    for rz in risers:
        groups[_group_key(rz)].append(rz)
    counts = {"risers": len(risers), "groups": len(groups), "matched": 0, "set_away_12_to_30": 0, "none_within_30": 0,
              "in_structure": 0, "groups_listed": 0, "systems_not_told": 0}
    listed: List[dict] = []
    for gk, g in groups.items():
        best_g = None
        any_struct = False
        for rz in g:
            want = set()
            for sy in (rz.get("systems") or ([rz["system"]] if rz.get("system") else [])):
                want.update(RISER_TO_SLEEVE.get(str(sy), ()))
            if not want:
                counts["systems_not_told"] += 1
            pool = [s for s in rnd if (not want) or (s.get("system") in want)]
            best = min(pool, key=lambda s: _dist(rz, s), default=None)
            d_in = None if best is None else _dist(rz, best) / ppi
            rz["_near_in"], rz["_near"] = d_in, best
            if id(rz) in in_ids:
                counts["in_structure"] += 1
                any_struct = True
            elif d_in is not None and d_in <= MATCH_IN:
                counts["matched"] += 1
            elif d_in is not None and d_in <= NEAR_MAX_IN:
                counts["set_away_12_to_30"] += 1
            else:
                counts["none_within_30"] += 1
            if d_in is not None and (best_g is None or d_in < best_g):
                best_g = d_in
        if any_struct or (best_g is not None and best_g <= MATCH_IN):
            continue
        counts["groups_listed"] += 1
        rz0 = g[0]
        tag = rz0.get("tag_id") or "a riser group with its tag unread"
        sysnames = sorted({str(x) for rz in g for x in (rz.get("systems") or [])})
        pts_ = [(rz["footprint_arch"]["x"], rz["footprint_arch"]["y"]) for rz in g]
        cx, cy = sum(p[0] for p in pts_) / len(pts_), sum(p[1] for p in pts_) / len(pts_)
        near = ("none within 30 in" if best_g is None or best_g > NEAR_MAX_IN else f"the nearest is {best_g:.0f} in away")
        listed.append({
            "record_type": "clash_inconsistency", "emit_version": C.EMIT_VERSION, "kind": KIND_DIFF_SLEEVE,
            "label": "drawings differ: verify", "concrete": True, "difference": "no_sleeve", "track": track,
            "level": level_name(floor), "floor": floor, "typical_floors": list(typical), "a_sheet": a_ref,
            "group_key": repr(gk),
            "flag_id": C._flag_id(KIND_DIFF_SLEEVE, track, (a_ref or {}).get("page_id"), floor, repr(gk), round(cx, 1), round(cy, 1)),
            "message": f"no sleeve at {len(g)} drawn pipe{'s' if len(g) != 1 else ''} ({', '.join(sysnames) or 'kind not told'}) on {floor_words(floor)}",
            "detail": (f"Plumbing drawing {rz0.get('plumbing_sheet')} draws {len(g)} pipe{'s' if len(g) != 1 else ''} "
                       f"({', '.join(sysnames) or 'kind not told'}) at one spot; the sleeve drawing shows no sleeve of those kinds "
                       f"within {MATCH_IN:g} in of any of them ({near}). The sleeve may be missing, or the pipe may not go through "
                       "this slab. Two drawings differ: confirm with the engineer"),
            "riser": {"tag_id": rz0.get("tag_id"), "x": cx, "y": cy, "circles": len(g), "plumbing_sheet": rz0.get("plumbing_sheet")},
            "frame": {"label": tag, "name": "design riser group"}, "plumbing": {"sheet_number": rz0.get("plumbing_sheet")}})
    for rz in risers:
        rz.pop("_near_in", None)
        rz.pop("_near", None)
    fw = floor_words(floor)
    summ = {"record_type": "clash_inconsistency", "emit_version": C.EMIT_VERSION, "kind": KIND_DIFF_SLEEVE,
            "label": "drawings differ: verify", "concrete": True, "difference": "summary", "track": track,
            "level": level_name(floor), "floor": floor, "typical_floors": list(typical), "a_sheet": a_ref, "counts": counts,
            "flag_id": C._flag_id(KIND_DIFF_SLEEVE, "summary", track, (a_ref or {}).get("page_id"), floor),
            "message": (f"{fw}: {counts['risers']} drawn pipes against the sleeve drawing: {counts['matched']} have a sleeve of "
                        f"their kind within {MATCH_IN:g} in, {counts['set_away_12_to_30']} are {MATCH_IN:g} to {NEAR_MAX_IN:g} in from the "
                        f"nearest, {counts['none_within_30']} have none within {NEAR_MAX_IN:g} in, {counts['in_structure']} are in or "
                        f"touching concrete (listed on their own); {counts['groups_listed']} groups listed one by one"),
            "detail": ("Not listed one by one, so the list stays short. A sleeve for a pipe is drawn near it, not on it, so a gap of "
                       f"{MATCH_IN:g} to {NEAR_MAX_IN:g} in is common and is only counted. Two drawings differ: nothing here is a clash"),
            "frame": {"label": "pipes against sleeves", "name": "sleeve drawing"}, "plumbing": {"sheet_number": None}}
    return {"summary": summ, "groups": listed, "counts": counts}


def structure_differences(structure: Sequence[dict], scales: Dict[str, float], idx: Dict[str, dict]) -> List[dict]:
    """Where the sleeve sheet's redraw and a structural sheet are BOTH placed on one plan: a column or a concrete
    wall drawn on one and not on the other (no element of the same kind with its centre within SAME_ELEMENT_IN).
    A difference between two drawings to verify. Dates are not compared here: the sleeve sheet's own revision date is
    on its row, and the structural sheets' dates are shown by the report."""
    by: Dict[Tuple, Dict[str, List[dict]]] = defaultdict(lambda: {"real": [], "redraw": []})
    for r in structure:
        if r.get("element") not in SOLID or not r.get("polygon_a"):
            continue
        by[_a_key(r)]["redraw" if (r.get("attrs") or {}).get("source") == REDRAW_SOURCE else "real"].append(r)
    out = []
    jobs = []
    for key, d in by.items():
        if not d["real"] or not d["redraw"]:
            continue
        for lv in sorted({str(r.get("level")) for r in d["redraw"]}):
            jobs.append((key, {"real": d["real"], "redraw": [r for r in d["redraw"] if str(r.get("level")) == lv]}, lv))
    for key, d, lv in jobs:
        ppi = _ppi(scales, key[1])
        if ppi is None:
            continue
        a_ref = C._sheet((d["real"][0].get("a_sheet")))
        floors = [lv]
        for elem in SOLID:
            R = [r for r in d["real"] if r["element"] == elem]
            W = [r for r in d["redraw"] if r["element"] == elem]
            if not R and not W:
                continue
            for src, other, tag_src, tag_other in ((W, R, "sleeve sheet", "structural sheet"),
                                                   (R, W, "structural sheet", "sleeve sheet")):
                for r in src:
                    c = _centre(r["polygon_a"])
                    near = min((math.hypot(c[0] - _centre(o["polygon_a"])[0], c[1] - _centre(o["polygon_a"])[1])
                                for o in other), default=None)
                    if near is not None and near / ppi <= SAME_ELEMENT_IN:
                        continue
                    msg = f"{_STRUCT_WORD[elem]} on the {tag_src} but not on the {tag_other}"
                    fl = floors[0] if len(floors) == 1 else None
                    out.append({"record_type": "clash_inconsistency", "emit_version": C.EMIT_VERSION,
                                "kind": KIND_DIFF_STRUCT, "label": "drawings differ: verify", "concrete": True,
                                "track": key[0], "level": level_name(fl) if fl else None, "floor": fl,
                                "typical_floors": floors if len(floors) > 1 else [], "a_sheet": a_ref,
                                "flag_id": C._flag_id(KIND_DIFF_STRUCT, key, lv, elem, tag_src, round(c[0], 1), round(c[1], 1)),
                                "message": msg,
                                "detail": (f"a {_STRUCT_WORD[elem]} is drawn on the {tag_src} at plan point ({c[0]:.0f}, {c[1]:.0f}) "
                                           + ("with no " + _STRUCT_WORD[elem] + f" within {SAME_ELEMENT_IN:g} in of it on the {tag_other}"
                                              if near is None or True else "")
                                           + ". The two sheets may differ in date: a difference to verify, not a clash"),
                                "frame": {"label": _element_name(r), "name": _element_name(r)},
                                "plumbing": {"sheet_number": None}})
    return _summarise_structure_differences(out)


def _summarise_structure_differences(items: List[dict]) -> List[dict]:
    """One line per floor, not one per column or wall: a floor where the two drawings differ in 20 places must not
    bury the list. The places stay in the row's `places` (kind, which sheet draws it, plan point)."""
    by: Dict[Tuple, List[dict]] = defaultdict(list)
    for it in items:
        by[(it["track"], it.get("level"), (it.get("a_sheet") or {}).get("page_id"))].append(it)
    out = []
    for (track, lv, _pid), grp in by.items():
        counts: Dict[str, int] = defaultdict(int)
        for it in grp:
            counts[it["message"]] += 1
        first = grp[0]
        fl = first.get("floor")
        parts = [f"{n} {m}" for m, n in sorted(counts.items())]
        out.append(dict(first,
                        message=f"{floor_words(fl) if fl else 'this floor'}: the structural sheet and the sleeve sheet draw the concrete differently ("
                                + "; ".join(parts) + ")",
                        detail=("Counted here, not listed one by one, so the list stays short. Where the two sheets draw a column or a wall "
                                f"and the other does not (nothing of the same kind within {SAME_ELEMENT_IN:g} in), it is a difference between "
                                "two drawings to verify, not a clash"),
                        difference="structure_summary", counts=dict(counts),
                        places=[{"message": it["message"], "detail": it["detail"]} for it in grp],
                        flag_id=C._flag_id(KIND_DIFF_STRUCT, "summary", track, lv)))
    return out


# ══════════════════════════════════════════════════════════════════════════
# 6. How an item reads
# ══════════════════════════════════════════════════════════════════════════

def _entry_text(e: dict) -> str:
    sz = e.get("size")
    if e["what"] == "riser":
        return f"{e.get('tag') or 'riser'} ({e.get('system') or 'system not told'})"
    if e["what"] == "pipe run":
        return f"{e.get('system') or 'pipe'} pipe"
    szt = (f" {sz[0]}x{sz[1]} in" if isinstance(sz, list) else f" printed {sz}" if sz else " (size not readable)")
    return f"{e.get('system') or 'system not told'}{szt}"


def _dates_text(d: Sequence[str]) -> str:
    return ("printed date " + ", ".join(d)) if d else "no date found on the sheet"


def _where_words(flag: dict) -> str:
    """Where on the drawing sheet the spot is, in feet from the sheet's top-left corner of the plan at the plan's own scale,
    and the sheet's number. No room is named unless the drawings name one."""
    ppi = flag.get("scale_pt_per_in")
    ents = flag.get("entries") or []
    if not ppi or not ents:
        return ""
    x = sum(e["x"] for e in ents) / len(ents) / ppi / 12.0
    y = sum(e["y"] for e in ents) / len(ents) / ppi / 12.0
    sh = (flag.get("a_sheet") or {}).get("sheet_number")
    return (f"Where: on the plan sheet {sh}, about {x:.0f} ft across and {y:.0f} ft down from the top-left corner of the sheet.")


def story(flag: dict) -> List[str]:
    """The item in a few plain sentences for somebody who does not read drawings. "{floors}" stands for the floor
    words (filled by the caller, which may have merged several floors). No jargon, no claim about which drawing is right."""
    fr = flag.get("frame") or {}
    kind = flag.get("of_kind") or flag.get("kind")
    ents = flag.get("entries") or []
    n = len(ents)
    thing = {"column": "a concrete column", "shear_wall": "a concrete wall", "beam": "a concrete beam"}.get(fr.get("element"), "concrete")
    within = flag.get("record_type") == "clash_within_tolerance"
    ev = flag.get("evidence")
    out: List[str] = []
    if kind == KIND_H:
        out.append(f"On {{floors}}, a pipe hung under the ceiling is drawn crossing {thing}.")
        out.append("A pipe cannot pass through concrete. It needs a hole made through it (a sleeve), or a different route." if fr.get("element") == "shear_wall"
                   else "A pipe cannot pass through a column. It must go around it, or the drawn position is not right.")
        out.append("Ask the engineer.")
        return out
    if flag.get("source") == "riser":
        pipes = f"{n} pipe{'s' if n != 1 else ''}"
        if within:
            out.append(f"On {{floors}}, the plumbing drawing draws {pipes} right against {thing}: the circle touches the concrete line as drawn.")
            out.append("This is probably fine, but check it on site.")
        else:
            out.append(f"On {{floors}}, the plumbing drawing puts {pipes} inside {thing}.")
            if ev and ev.get("sleeves_on_floor", 1) == 0:
                out.append("There is no sleeve drawing for this floor to compare with, so this rests on the plumbing drawing alone.")
            elif ev and ev.get("none_within_match"):
                out.append("The sleeve drawing (the engineer's drawing of the holes through the floors) shows no hole there.")
            elif ev:
                out.append("The sleeve drawing shows a hole nearby, but it is also in or against the concrete.")
            out.append("The two drawings do not agree, or the pipe is drawn in the wrong place. Ask the engineer which is right.")
            out.append("The plumbing notes say pipe positions are only approximate and can be adjusted in the field.")
        w = _where_words(flag)
        if w:
            out.append(w)
        return out
    what = "an opening for a duct" if all(e.get("what") == "opening" for e in ents) else "a pipe hole (a sleeve)"
    if within:
        out.append(f"On {{floors}}, the sleeve drawing puts {what} touching {thing} as drawn (a gap of less than an inch).")
        out.append("This is probably fine, but check it on site.")
    else:
        out.append(f"On {{floors}}, the sleeve drawing puts {what} inside {thing}.")
        out.append("Ask the engineer.")
    return out


def build_spot(flag: dict) -> Optional[dict]:
    """The picture of one spot, from the item's own geometry (no drawing is kept or shown): the concrete outline, the
    drawn pipes (or the sleeve, or the ceiling pipe run), and the sleeves the sleeve drawing puts around them, in real
    inches from the picture's corner.
    {"w_in", "h_in", "wall": [[x, y]], "pipes": [{x, y, r}], "sleeves": [{x, y, r, system}], "runs": [[[x, y]]],
     "source": "riser" | "sleeve" | "run", "sleeve_sheet": bool, "what": element}."""
    ppi = flag.get("scale_pt_per_in")
    fr = flag.get("frame") or {}
    poly = fr.get("polygon_a")
    ents = [e for e in flag.get("entries") or [] if "x" in e]
    runs_pt = [e["points"] for e in flag.get("entries") or [] if e.get("points")]
    if not ppi or not poly or not (ents or runs_pt):
        return None
    ev = flag.get("evidence") or {}
    around = ev.get("sleeves_around") or []
    xs = [e["x"] for e in ents] + [p_[0] for r in runs_pt for p_ in r]
    ys = [e["y"] for e in ents] + [p_[1] for r in runs_pt for p_ in r]
    pad = 30.0 * ppi
    x0, x1, y0, y1 = min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad
    for s_ in around:
        x0, x1, y0, y1 = min(x0, s_["x"] - s_["r"]), max(x1, s_["x"] + s_["r"]), min(y0, s_["y"] - s_["r"]), max(y1, s_["y"] + s_["r"])

    def tr(x, y):
        return [round((x - x0) / ppi, 1), round((y - y0) / ppi, 1)]
    src = "run" if runs_pt and not ents else ("sleeve" if flag.get("source") == "sleeve" else "riser")
    mine = [dict(zip(("x", "y"), tr(e["x"], e["y"])), r=round((e.get("r_pt") or 2.25) / ppi, 1), touches=e.get("relation"))
            for e in ents]
    return {"w_in": round((x1 - x0) / ppi, 1), "h_in": round((y1 - y0) / ppi, 1),
            "wall": [tr(px, py) for px, py in poly], "what": fr.get("element"), "source": src,
            "sleeve_sheet": bool(ev.get("sleeves_on_floor", 1)) if ev else src == "sleeve",
            "pipes": mine if src == "riser" else [],
            "runs": [[tr(px, py) for px, py in r] for r in runs_pt],
            "sleeves": (mine if src == "sleeve" else []) + [
                dict(zip(("x", "y"), tr(s_["x"], s_["y"])), r=round(s_["r"] / ppi, 1), system=s_.get("system"))
                for s_ in around if x0 <= s_["x"] <= x1 and y0 <= s_["y"] <= y1]}


def evidence_words(ev: dict, name: str, n: int) -> str:
    """The plain-words account of what the two drawings show at a riser group in concrete."""
    pl = ", ".join(ev.get("plumbing_sheets") or []) or "the plumbing drawing"
    sl = (", ".join(ev["sleeve_sheets"]) if ev.get("sleeve_sheets") else "")
    t = (f"the plumbing drawing {pl} ({_dates_text(ev.get('plumbing_dates') or [])}) draws {n} pipe{'s' if n != 1 else ''} "
         f"inside or touching the {name}; ")
    if ev.get("sleeves_on_floor", 1) == 0:
        t += ("no sleeve drawing was read for this floor, so nothing can be said about a hole here. This is a pipe drawn "
              "in the concrete on the plumbing drawing alone")
    elif ev.get("none_within_match"):
        near = [x["nearest_sleeve_in"] for x in ev.get("per_pipe") or [] if x.get("nearest_sleeve_in") is not None]
        t += (f"the sleeve drawing {sl} ({_dates_text(ev.get('sleeve_dates') or [])}) shows no sleeve of those kinds within "
              f"{ev.get('match_in', MATCH_IN):g} in of them" + (f" (the nearest is {min(near):.0f} in away)" if near else "")
              + ", so the two drawings disagree here")
    else:
        t += (f"the sleeve drawing {sl} ({_dates_text(ev.get('sleeve_dates') or [])}) does show a sleeve within "
              f"{ev.get('match_in', MATCH_IN):g} in, which is also in or against the concrete")
    t += ". Both are shown as printed; this does not say which one governs. Confirm with the engineer"
    note = ev.get("note")
    if note and note.get("text"):
        t += (f". The plumbing drawing's own general note ({note.get('sheet') or 'notes'}) says: \u201c{note['text']}\u201d, "
              "so a pipe's drawn position is as drawn, not as built")
    return t


def describe_concrete(flag: dict) -> Dict[str, Any]:
    """plan_clash.describe for a concrete item: (a, b, where, detail, sheets)."""
    fr = flag["frame"]
    ents = flag.get("entries") or []
    kind = flag.get("of_kind") or flag["kind"]
    n = len(ents)
    if kind == KIND_H:
        a = (f"{flag.get('system')} pipe run" if flag.get("system") not in (None, "unknown") else "Pipe run (kind not shown)")
    elif flag.get("source") == "riser":
        a = f"{n} pipe riser{'s' if n != 1 else ''} ({_thing_systems(ents)})"
    else:
        what = "opening" if all(e["what"] == "opening" for e in ents) else "pipe sleeve"
        a = f"{n} {what}{'s' if n != 1 else ''} ({_thing_systems(ents)})"
    where = f"{(flag.get('a_sheet') or {}).get('sheet_number')} ({flag.get('track')})"   # the floor is its own field
    if flag.get("typical_floors"):
        where += ", typical floor: drawn once, counted for floors " + ", ".join(flag["typical_floors"])
    if kind == KIND_H:
        sysn = flag.get("system")
        parts = [f"{C.FLAG_LABEL}: " + (f"a {sysn} pipe" if sysn and sysn != "unknown" else "a pipe (the drawing does not say which kind)")
                 + f" is drawn across the {fr['name']}"]
    else:
        parts = [f"{C.FLAG_LABEL}: " + (f"{n} things are" if n != 1 else "1 thing is") + f" inside or touching the {fr['name']}"]
    unconfirmed = [e for e in ents if e["what"] != "pipe run" and not e.get("size_confirmed")]
    if unconfirmed:
        parts.append(SIZE_NOT_CONFIRMED)
    deep = [e for e in ents if e.get("centre_depth_in")]
    if deep and any(not e.get("size_confirmed") for e in deep):
        parts.append("the middle of it is up to " + f"{max(e['centre_depth_in'] for e in deep):g} in inside the face")
    if flag.get("heights_note"):
        parts.append(flag["heights_note"])
    if fr.get("drawn_as") == "below":
        parts.append("the " + fr["name"].split(" ", 1)[-1] + " is drawn on the floor below and carries on down under this slab")
    if flag.get("structure_note"):
        parts.append(flag["structure_note"])
    ev = flag.get("evidence")
    if ev:
        parts.append(evidence_words(ev, fr["name"], n))
    if kind == KIND_H and fr.get("element") == "shear_wall":
        parts.append("a pipe hung at the ceiling that crosses a concrete wall needs a hole through the wall (a sleeve) or a different route: ask the engineer")
    elif kind == KIND_H and fr.get("element") == "column":
        parts.append("a pipe cannot run through a column: it has to go around it, or the drawn position is not right")
    parts.append("rebar is not read")
    sheets = [(fr.get("s_sheet") or {}).get("sheet_number"), (flag.get("a_sheet") or {}).get("sheet_number")]
    sheets += [s.strip() for s in str(flag["plumbing"].get("sheet_number") or "").split(",")]
    return {"a": a, "b": fr["name"][:1].upper() + fr["name"][1:], "where": where, "detail": "; ".join(parts),
            "sheets": [s for s in sheets if s]}


__all__ = ["CONCRETE", "ELEMENTS", "CONCRETE_KINDS", "KIND_V_COLUMN", "KIND_V_WALL", "KIND_V_BEAM", "KIND_H",
           "KIND_DIFF_SLEEVE", "KIND_DIFF_STRUCT", "CONCRETE_LIMITS", "REDRAW_SOURCE", "REDRAW_NOTE", "split_structure",
           "is_concrete_row", "gate", "check_concrete", "vertical_entry", "riser_sleeve_differences",
           "structure_differences", "describe_concrete", "build_spot", "story", "floors_of", "level_name", "floor_words"]
