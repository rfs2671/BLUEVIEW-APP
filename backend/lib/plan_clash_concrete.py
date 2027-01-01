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
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_clash as C
from lib import plan_clash_hung
from lib import plan_clash_match
from lib import plan_fill_styles
from lib import plan_member_marks
from lib import plan_riser_tags as RT
from lib import plan_clash_beam_floor
from lib.plan_drops_told import proven as proven_drop
from lib import plan_scheduled_beams
from lib import plan_clash_more
from lib.plan_align import position_basis
from lib.plan_parts import whose_words
from lib.plan_sheet import PT_PER_INCH

CONCRETE = "concrete"
ELEMENTS = ("column", "shear_wall", "beam", "slab_opening")
SOLID = ("column", "shear_wall")
TINTED = ("column", "shear_wall", "beam")   # concrete in the picture; a stair or elevator shaft is a slab opening, not concrete

KIND_V_COLUMN = "vertical_at_column"
KIND_V_WALL = "vertical_in_concrete_wall"
KIND_V_BEAM = "vertical_through_beam"
KIND_H = "horizontal_pipe_in_concrete"
KIND_DIFF_SLEEVE = "riser_sleeve_difference"
KIND_DIFF_STRUCT = "structure_difference"
CONCRETE_KINDS = (KIND_V_COLUMN, KIND_V_WALL, KIND_V_BEAM, KIND_H)
_KIND_FOR = {"column": KIND_V_COLUMN, "shear_wall": KIND_V_WALL, "beam": KIND_V_BEAM}

#: a riser and a sleeve of one system are the same penetration when their centres are within this (in)
MATCH_IN = plan_clash_match.MATCH_IN
#: the picture of a spot shows the sleeves drawn within this of the pipes (in)
SPOT_RADIUS_IN = 60.0
#: a sleeve within this of a riser (further than MATCH_IN) is "set away from its riser"; past it, no sleeve near
NEAR_MAX_IN = plan_clash_match.NEAR_MAX_IN
#: a column on one sheet and the other are the same column when their centres are within this (in)
SAME_ELEMENT_IN = 12.0
#: an overlap no deeper than one drawn line (paper points) is a symbol sitting on the face, not a hole through it
DRAWN_LINE_PT = 1.0

RISER_TO_SLEEVE = plan_clash_match.RISER_TO_SLEEVE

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
    {"what": "stud rails", "why": "the stud rails or extra shear bars an engineer puts in the slab round a column are not read from the plans or their "
     "schedules: a sleeve or a pipe that stands between them, clear of the column itself, is not listed"},
    {"what": "ducts through shear walls", "why": "duct runs are not read; a duct opening is read only where the sleeve "
     "sheet draws one"},
    {"what": "pipes close beside concrete under a ceiling", "why": "a pipe hung under a ceiling is compared by the line drawn for it; how thick it "
     "is is not read, so one that passes close beside a column or a wall is not listed"},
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
    from lib import plan_sheet_kind as K
    return K.floor_keys(title)


def level_name(floor: str) -> str:
    f = str(floor)
    return f"FLOOR_{f}" if f.isdigit() else f.upper()


def floor_of_level(level: str) -> str:
    m = re.fullmatch(r"FLOOR_(\d+)", str(level))
    return m.group(1) if m else str(level).lower()


def floor_words(floor: str) -> str:
    from lib import plan_floor_order as FO
    return FO.nth(floor)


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

def _title(ref: Optional[dict], idx: Dict[str, dict]) -> Optional[str]:
    t = (ref or {}).get("sheet_title")
    return t if t else (idx.get(str((ref or {}).get("page_id"))) or {}).get("sheet_title")


def _pw(sheet, title):
    from lib import plan_sheet_kind as K
    return K.not_whole_why(sheet, title) or K.other_purpose_why(sheet, title)


def _nf(sheet, title) -> str:
    from lib import plan_sheet_kind as K
    return K.not_plain_floor(sheet, title)


def _fw(title) -> str:
    """": <why>" when the title parser says why a title that names a level yields no floors (unparsed / not modelled), else ""."""
    from lib import plan_sheet_kind as K
    w = K.floors_why(title)
    return f": {w}" if w else ""


def _tokens(floors: Sequence[str]) -> Tuple[str, ...]:
    return tuple(level_name(f) for f in floors)


def _sleeve_key(r: dict) -> Tuple:
    """One sleeve sheet read for one floor: a sheet drawn for several floors is judged on each floor's plan."""
    return (r.get("track"), str((r.get("sheet") or {}).get("page_id")), str(r.get("floor")))


def gate(structure: Sequence[dict], plumbing: Sequence[dict], sleeves: Sequence[dict],
         pages: Iterable[dict]) -> Dict[str, Any]:
    """{"structure", "plumbing", "sleeves", "refused", "basis"}: the concrete rows whose pair is shown by the
    printed floors of its titles, where no sheet number contradicts them, plus a not_checked entry for every pair that is not.

    THE RULE is plan_clash.pair_gate's, floors and all (meeting_levels: two sheets meet on the floors both titles name, a plan of one
    floor before a typical one), The registration must
    meet the shared confidence floors (re-read from the row); an S pair must also pass its wall check. A sleeve
    sheet's pair is decided in plan_sleeves (title floor, one plan); here its registration is re-read."""
    idx = C._index_by_page(pages)
    contradicts, plans_of = C._contradicts(idx), C._plans_of(idx)
    refused: List[dict] = []
    basis: Dict[Tuple, dict] = {}

    # ── S pairs ───────────────────────────────────────────────────────────
    spairs: Dict[Tuple, dict] = {}
    wrong_level: List[dict] = []
    for r in structure:
        lv = r.get("level")
        if lv is not None and (r.get("attrs") or {}).get("source") != REDRAW_SOURCE:
            fl_ = _tokens(floors_of(_title(r.get("a_sheet"), idx)))
            sl_ = _tokens(floors_of(_title(r.get("s_sheet"), idx)))
            if C._K.is_typical_levels(fl_) and sl_ and str(lv) in fl_ and str(lv) not in sl_:
                fl_ = sl_                      # floor 5's framing sheet on the plan of floors 4 to 6 has no member of floor 4
            if fl_ and str(lv) not in fl_:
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
        why, on, less = None, (), None
        if not sf:
            why = _nf(s.get('sheet_number'), _title(s, idx))
        elif not af:
            why = _nf(a.get('sheet_number'), _title(a, idx))
        elif _pw(a.get("sheet_number"), _title(a, idx)) or _pw(s.get("sheet_number"), _title(s, idx)):
            why = _pw(a.get("sheet_number"), _title(a, idx)) or _pw(s.get("sheet_number"), _title(s, idx))
        else:
            on, less = C.meeting_levels(_tokens(sf), _tokens(af), a, lambda: plans_of(k[0], a))
            why = less if less and not on else None
        if why is None and not on:
            why = (f"{s.get('sheet_number')} prints floor(s) {', '.join(sf)} ({_title(s, idx)!r}) and "
                   f"{a.get('sheet_number')} prints {', '.join(af)} ({_title(a, idx)!r}): not the same floor(s), "
                   "whatever the registration says")
        d.update(floors=sf, why=why, on=on, less=less, al=_tokens(af))
    for track in {k[0] for k in spairs}:
        ok = [(k, d) for k, d in spairs.items() if k[0] == track and d["why"] is None]
        for (k, d), w in zip(ok, contradicts(track, "S", [(k[1], d["s"].get("sheet_number"), _title(d["s"], idx), k[2], d["a"].get("sheet_number"),
                                                           _title(d["a"], idx), d["on"]) for k, d in ok])):
            d["why"] = w
    for k, d in spairs.items():
        if d["why"] is None:
            d["why"] = C._floors_problem(d["reg"]) or C._wall_problem(d["reg"])
        if d["why"]:
            refused.append(C._not_checked(
                "structure pair", f"{d['s'].get('sheet_number')} on {d['a'].get('sheet_number')}", k[0],
                None, C._sheet(d["a"]), "the pair is not shown to be one floor: " + d["why"],
                rows_held_back=len(d["rows"]), basis="refused", material=CONCRETE))
    # a floor of a good pair the plan does not stand for (it has a plan of its own): its rows are held back by name
    for k, d in spairs.items():
        off = [r for r in d["rows"] if not d["why"] and d["less"] and r.get("level") is not None and str(r["level"]) not in d["on"]]
        if off:
            wrong_level += off
            refused.append(C._not_checked(
                "structure pair", f"{d['s'].get('sheet_number')} on {d['a'].get('sheet_number')}", k[0], None, C._sheet(d["a"]),
                "the pair is not shown to be one floor: " + d["less"], rows_held_back=len(off), basis="refused", material=CONCRETE))
    unnamed = [r for r in wrong_level if not any(r is x for d in spairs.values() for x in d["rows"])]
    if unnamed:
        refused.append(C._not_checked(
            "structure rows", f"{len(unnamed)} rows", unnamed[0].get("track"), None, C._sheet(unnamed[0].get("a_sheet")),
            "the pair is not shown to be one floor: these rows are labelled for a floor the plan's printed title does not name",
            rows_held_back=len(unnamed), basis="refused", material=CONCRETE))
    bad_s = {k for k, d in spairs.items() if d["why"]}
    # a row labelled for a floor its plan does not name is NEVER kept; of the rest, a redraw row stays, and so does a row whose pair is good
    keep_s = [r for r in structure
              if not any(r is w for w in wrong_level)
              and ((r.get("attrs") or {}).get("source") == REDRAW_SOURCE
                   or (r.get("track"), str((r.get("s_sheet") or {}).get("page_id")),
                       str((r.get("a_sheet") or {}).get("page_id"))) not in bad_s)]
    for k, d in spairs.items():
        if not d["why"]:
            for key in C.basis_keys(k, d["on"], d["al"]):
                b = basis.setdefault(key, {"floors": d["floors"], "p": []})
                b["s"] = f"{d['s'].get('sheet_number')} {_title(d['s'], idx)!r}"
                b["s_basis"] = position_basis(d["reg"])
                b.setdefault("said", []).append(C.lies_on(d["s"].get("sheet_number"), d["a"], d["reg"]))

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
        why, on, less = None, (), None
        if not pp:
            why = f"{d['p_sheet']} is not in the track's index: its printed title cannot be read"
        elif not pf:
            why = _nf(d['p_sheet'], pp.get('sheet_title'))
        elif not af:
            why = _nf(a.get('sheet_number'), _title(a, idx))
        elif _pw(a.get("sheet_number"), _title(a, idx)) or _pw(d["p_sheet"], pp.get("sheet_title")):
            why = _pw(a.get("sheet_number"), _title(a, idx)) or _pw(d["p_sheet"], pp.get("sheet_title"))
        else:
            on, less = C.meeting_levels(_tokens(pf), _tokens(af), a, lambda: plans_of(k[0], a))
            why = less if less and not on else None
        if why is None and not on:
            why = (f"{d['p_sheet']} prints floor(s) {', '.join(pf)} and {a.get('sheet_number')} prints "
                   f"{', '.join(af)}: not the same floor(s), whatever the registration says")
        several = C._K.is_typical_levels(_tokens(pf)) or C._K.is_typical_levels(_tokens(af))
        d.update(floors=pf, why=why, p_title=pp.get("sheet_title"), on=on, less=less, al=_tokens(af), several=several)
    for track in {k[0] for k in ppairs}:
        ok = [(k, d) for k, d in ppairs.items() if k[0] == track and d["why"] is None]
        for (k, d), w in zip(ok, contradicts(track, "P", [(k[1], d["p_sheet"], d["p_title"], k[2], d["a"].get("sheet_number"), _title(d["a"], idx), d["on"])
                                                          for k, d in ok])):
            d["why"] = w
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
        if k in bad_p:
            continue
        r = C.with_floors(r, ppairs.get(k))
        if r.get("floors") != []:
            keep_p.append(r)
    for k, d in ppairs.items():
        if d["why"]:
            continue
        off = sum(1 for r in d["rows"] if C.with_floors(r, d).get("floors") == [])
        if off or (d["several"] and d["less"]):
            refused.append(C._not_checked(
                "plumbing pair", f"{d['p_sheet']} on {d['a'].get('sheet_number')}", k[0], None, C._sheet(d["a"]),
                "the pair is not shown to be one floor: " + (d["less"] or "its rows are for a floor the two titles do not share"),
                rows_held_back=off, plumbing_sheet=d["p_sheet"], basis="refused", material=CONCRETE))
        for key in C.basis_keys(k, d["on"], d["al"]):
            b = basis.setdefault(key, {"floors": d["floors"], "p": []})
            b["p"].append(f"{d['p_sheet']} {d['p_title']!r}")
            b["p_basis"] = position_basis(d["reg"])
            b.setdefault("said", []).append(C.lies_on(d["p_sheet"], d["a"], d["reg"]))

    # ── sleeves: the registration re-read (the pair itself is title-decided in plan_sleeves) ──
    keep_sl: List[dict] = []
    bad_sheet: Dict[Tuple, str] = {}
    for r in sleeves:
        sk = _sleeve_key(r)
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
        sk = _sleeve_key(r)
        if sk in bad_sheet:
            held[sk] += 1
    for sk, why in bad_sheet.items():
        ex = next(r for r in sleeves if _sleeve_key(r) == sk)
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


#: the drawn symbol of a printed size may be this much SMALLER than the printed size before the two are said to disagree (a ring drawn
#: to the pixel, a rounded number), and this much LARGER (the usual drawn clearance: a ring one nominal size up from the pipe, a duct
#: opening drawn with clearance round the duct). Inches, per dimension. The convention is stated in the sentence that uses it.
DRAWN_SMALLER_IN = 0.5
DRAWN_CLEARANCE_IN = 2.0


def _g(v: float) -> str:
    """A size in inches as printed, to the tenth, no rounding away of a real difference (4 and 4.4 stay 4 and 4.4)."""
    return f"{v:.1f}".rstrip("0").rstrip(".")


def _printed_dims(printed: Any, circle: bool) -> Optional[Tuple[float, float]]:
    """(a, b) the printed size's two dimensions in inches, a <= b; a ring's printed number is its diameter. None when it reads as no size."""
    try:
        vals = [float(v) for v in printed] if isinstance(printed, (list, tuple)) else [float(printed)]
    except (TypeError, ValueError):
        return None
    vals = [v for v in vals if v > 0]
    if not vals:
        return None
    if circle:
        return (vals[0], vals[0])
    return (min(vals), max(vals)) if len(vals) >= 2 else (vals[0], vals[0])


def _drawn_dims(fp: dict, ppi: float) -> Tuple[float, float]:
    if fp["type"] == "circle":
        return (2 * fp["r"] / ppi, 2 * fp["r"] / ppi)
    cs_ = fp.get("polygon") or []
    wh_ = (fp.get("w"), fp.get("h")) if fp.get("w") and fp.get("h") else (
        (math.dist(cs_[0], cs_[1]), math.dist(cs_[1], cs_[2])) if len(cs_) >= 3 else (0.0, 0.0))
    return (min(wh_) / ppi, max(wh_) / ppi)


def _printed_footprint(fp: dict, dims: Tuple[float, float], ppi: float) -> Optional[dict]:
    """The PRINTED size drawn at the drawn symbol's centre, turned as the drawn symbol is turned (the larger printed side on the larger
    drawn side)."""
    if fp["type"] == "circle":
        return dict(fp, r=dims[0] / 2 * ppi, size_confirmed=False)
    cs_ = fp.get("polygon") or []
    if len(cs_) < 4:
        return None
    cx, cy = fp["x"], fp["y"]
    e0 = (cs_[1][0] - cs_[0][0], cs_[1][1] - cs_[0][1])
    e1 = (cs_[2][0] - cs_[1][0], cs_[2][1] - cs_[1][1])
    l0, l1 = math.hypot(*e0), math.hypot(*e1)
    if l0 <= 0 or l1 <= 0:
        return None
    u0, u1 = (e0[0] / l0, e0[1] / l0), (e1[0] / l1, e1[1] / l1)
    big0 = l0 >= l1
    h0 = (dims[1] if big0 else dims[0]) * ppi / 2
    h1 = (dims[0] if big0 else dims[1]) * ppi / 2
    poly = [[cx - u0[0] * h0 - u1[0] * h1, cy - u0[1] * h0 - u1[1] * h1], [cx + u0[0] * h0 - u1[0] * h1, cy + u0[1] * h0 - u1[1] * h1],
            [cx + u0[0] * h0 + u1[0] * h1, cy + u0[1] * h0 + u1[1] * h1], [cx - u0[0] * h0 + u1[0] * h1, cy - u0[1] * h0 + u1[1] * h1]]
    return dict(fp, polygon=poly, w=2 * h0 if big0 else 2 * h1, h=2 * h1 if big0 else 2 * h0, size_confirmed=False)


def _measure(fp: dict, poly, ppi: float, drawn: bool, confirmed: bool) -> Optional[dict]:
    """How one footprint (a ring or a rectangle) lies against one member polygon, or None when it neither lies in nor touches it."""
    as_drawn = False
    sym_overlap = None
    centre_gap = None
    if fp["type"] == "circle":
        cx, cy, r = fp["x"], fp["y"], fp["r"]
        inside = C.point_in_poly((cx, cy), poly)
        d = C.boundary_dist((cx, cy), poly)
        if drawn:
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
            if not inside and d > r + DRAWN_LINE_PT:                 # (clear by under one drawn line: as for a sleeve, not a clearance)
                return None
            overlap = None
            depth = round(_in(d, ppi), 2) if inside else 0.0
            touch_only = not inside
            relation = ("centre inside" if inside else "touches by the drawn symbol only")
            if not inside:                       # the symbol's real overlap, measured: the circle reaches this far into the member
                sym_overlap = round(_in(max(r - d, 0.0), ppi), 2)
                centre_gap = round(_in(d, ppi), 2)
        out_gap = None if inside else round(_in(max(d - r, 0.0), ppi), 2)
    else:                                        # an opening: a drawn rectangle
        corners = fp["polygon"]
        cx, cy = fp["x"], fp["y"]
        inside = C.point_in_poly((cx, cy), poly)
        gap_pt = 0.0 if inside else C.poly_poly_dist(corners, poly)       # a member wholly inside the opening overlaps it too
        # an opening IS its drawn rectangle: where that rectangle crosses the member is measured from the rectangle whether or not the printed
        # size could be read (a font or a layout the reader does not know must never turn a real crossing into "touches"); the read size only
        # refines it, and the item says so (size_confirmed)
        if gap_pt > DRAWN_LINE_PT:
            return None
        as_drawn = gap_pt > 0
        overlap = 0.0 if as_drawn else round(_in(C.penetration_depth(corners, poly), ppi), 2)
        depth = round(_in(C.boundary_dist((cx, cy), poly), ppi), 2) if inside else 0.0
        touch_only = (not inside) and overlap == 0
        relation = ("inside" if confirmed and inside else "centre inside" if inside
                    else "touches as drawn" if as_drawn else "crosses an edge" if overlap and overlap > 0 else "touches")
        out_gap = None if inside else round(_in(gap_pt, ppi), 2)
    return {"cx": cx, "cy": cy, "inside": inside, "overlap": overlap, "depth": depth, "relation": relation, "as_drawn": as_drawn,
            "touch_only": touch_only, "out_gap": out_gap, "symbol_overlap_in": sym_overlap, "centre_gap_in": centre_gap}


#: the outside diameter (in) of a pipe by the size it is called by (iron and plastic pipe; copper is a little less)
PIPE_OD_IN = {0.5: 0.84, 0.75: 1.05, 1.0: 1.315, 1.25: 1.66, 1.5: 1.9, 2.0: 2.375, 2.5: 2.875, 3.0: 3.5, 4.0: 4.5, 5.0: 5.563, 6.0: 6.625, 8.0: 8.625, 10.0: 10.75, 12.0: 12.75}
#: the largest size (in, by name) a pipe of a kind usually has where it goes up through a building's floors
_LARGEST = ((r"storm|leader|roof|rain", 8.0), (r"vent", 4.0), (r"water|return|^[chd]w", 4.0), (r"gas", 4.0))
LARGEST_OTHER = 6.0
#: a line-up error over this (in) is no measure of "beside the concrete" any more
NEAR_ERR_MAX_IN = 3.0


def largest_usual(thing: dict) -> float:
    """The largest usual size (in, by name) of this pipe's kind; of a tag that serves several kinds, the largest of them."""
    names = [str(s).lower() for s in (thing.get("systems") or [thing.get("system")]) if s]
    return max((next((v for rx, v in _LARGEST if re.search(rx, n)), LARGEST_OTHER) for n in names), default=LARGEST_OTHER)


def _nominal(text: Any) -> Optional[float]:
    """4.0 of '4"', 1.5 of '1-1/2"' or '1 1/2"'; None for what is no pipe size."""
    m = re.fullmatch(r"\s*(?:(\d+)(?:[-\s]+(?=\d+/))?)?(?:(\d)/(\d))?\s*\"?\s*", str(text or ""))
    if not m or not (m.group(1) or m.group(2)):
        return None
    v = float(m.group(1) or 0) + (float(m.group(2)) / float(m.group(3)) if m.group(2) and float(m.group(3)) else 0.0)
    return v if v in PIPE_OD_IN else None


def pipe_radius_in(thing: dict) -> Tuple[Optional[float], bool]:
    """(outside radius in inches, whether it is this pipe's own): from the size lettered for it, else of the largest usual pipe of its kind. The
    circle on the drawing is a symbol and tells neither. (None, False) for what is no pipe."""
    if not thing.get("pipe"):
        return None, False
    own = _nominal(thing.get("lettered_size"))
    return PIPE_OD_IN[own or largest_usual(thing)] / 2.0, own is not None


def reach_of(thing: dict, ppi: float) -> float:
    """How far (display pt) from its centre `vertical_entry` can find this thing in a member, whichever of its shapes it measures: a little too
    far, never too near."""
    fp = thing["footprint_arch"]
    far = [float(fp.get("r") or 0.0)] + [math.dist((fp["x"], fp["y"]), (q[0], q[1])) for q in fp.get("polygon") or []]
    far += [math.hypot(float(v or 0), float(w or 0)) / 2 * ppi for v in (fp.get("w"),) for w in (fp.get("h"),)] if fp["type"] != "circle" else []
    far += [sum(d) * ppi for d in (_printed_dims(thing.get("printed_size_in"), circle) for circle in (True, False)) if d] if thing.get("printed_size_in") else []
    far += [((pipe_radius_in(thing)[0] or 0.0) + NEAR_ERR_MAX_IN) * ppi] if thing.get("pipe") else []
    return max(far) + DRAWN_LINE_PT + 1.0


def out_of_reach(thing: dict, reach: float, box: Sequence[float]) -> bool:
    """The member's box (x0, y0, x1, y1) is further away than the thing reaches: `vertical_entry` gives None, without its measuring."""
    fp = thing["footprint_arch"]
    return fp["x"] < box[0] - reach or fp["x"] > box[2] + reach or fp["y"] < box[1] - reach or fp["y"] > box[3] + reach


def _severity(m: Optional[dict]) -> float:
    """How far a measure reaches into the member: its overlap when it has one, else how deep its centre stands; -1 for none."""
    if m is None:
        return -1.0
    return float(m["overlap"] if m["overlap"] is not None else m["depth"] or 0.0) + (0.0 if m["inside"] else 0.0)


def vertical_entry(thing: dict, poly, ppi: float, residual: Optional[dict]) -> Optional[dict]:
    """The entry for a riser / sleeve / opening against one polygon, or None when it neither lies in nor
    touches it. See the module docstring, THE SIZE.

    A sleeve or opening that prints a size is measured TWICE: as the drawn symbol, and as the printed size placed at the drawn centre
    (turned as the symbol is). The entry takes the worse of the two (the one that reaches further into the member), and says which."""
    fp = thing["footprint_arch"]
    confirmed = bool(fp.get("size_confirmed"))
    # ONE rule for every drawn opening shape (ring, rectangle, polygon): a sleeve or opening IS the shape drawn on the sleeve sheet, so where
    # it crosses the member is measured from that shape whether or not its printed size could be read, was tagged to a schedule, or
    # disagrees with the box. The read size only adds the check that the box is the printed size (size_confirmed). A riser is not that:
    # its circle is a pipe symbol, and it is placed by its centre.
    drawn = confirmed or thing.get("source") == "sleeve"
    m = _measure(fp, poly, ppi, drawn, confirmed)
    if thing.get("pipe") and fp["type"] == "circle" and not drawn:
        real, own = pipe_radius_in(thing)
        if own:                                            # the size is lettered: the pipe itself, at the drawn centre, and the symbol says nothing
            m = _measure(dict(fp, r=real * ppi), poly, ppi, True, True)
            if m is not None and m["as_drawn"]:
                m = None                                   # it stands clear of the concrete, by however little
            if m is None:
                return None
            return _entry_of(m, dict(fp, r=real * ppi), ppi, residual, drawn=True, confirmed=True, geometry="lettered pipe size at the drawn centre", disagree=None)
        if m is None or m["touch_only"]:
            cx, cy = fp["x"], fp["y"]
            gap = C.boundary_dist((cx, cy), poly)
            err = min(float((residual or {}).get("residual_in") or 0.0), NEAR_ERR_MAX_IN)
            if m is None and gap > (real + err) * ppi:
                return None
            if m is None:
                m = {"cx": cx, "cy": cy, "inside": False, "overlap": None, "depth": 0.0, "relation": "beside it, its size not read", "as_drawn": False, "touch_only": True,
                     "out_gap": round(_in(max(gap - fp["r"], 0.0), ppi), 2), "symbol_overlap_in": None, "centre_gap_in": round(_in(gap, ppi), 2)}
            got = _entry_of(m, fp, ppi, residual, drawn=False, confirmed=False, geometry="drawn symbol", disagree=None)
            return dict(got, size_unread=True, usual_size_in=largest_usual(thing), tolerance_basis=(
                f"the middle of the pipe is drawn {m['centre_gap_in']:g} in from the concrete and its size could not be read: the largest usual pipe of its kind "
                f"({largest_usual(thing):g} in) would reach into it"))
    disagree = None
    geometry = "drawn symbol"
    printed = thing.get("printed_size_in")
    if thing.get("source") == "sleeve" and printed and not confirmed and ppi:
        pd_ = _printed_dims(printed, fp["type"] == "circle")
        if pd_:
            dd_ = _drawn_dims(fp, ppi)
            fpp = _printed_footprint(fp, pd_, ppi)
            mp = _measure(fpp, poly, ppi, True, False) if fpp else None
            if _severity(mp) > _severity(m):
                m, geometry = mp, "printed size placed at the drawn centre"
            off = [(a_ - d_) for a_, d_ in zip(pd_, dd_)]           # printed minus drawn, per side (both sorted small to large)
            if any(o > DRAWN_SMALLER_IN or o < -DRAWN_CLEARANCE_IN for o in off):
                pr = "x".join(f'{_g(v)}"' for v in pd_) if fp["type"] != "circle" else f'{_g(pd_[0])}"'
                dr = "x".join(f'{_g(v)}"' for v in dd_) if fp["type"] != "circle" else f'{_g(dd_[0])}" across'
                disagree = (f"the printed size {pr} and the drawn symbol ({dr}) disagree by more than the usual drawn clearance "
                            f"(a symbol up to {_g(DRAWN_CLEARANCE_IN)} in larger than the printed size, or {_g(DRAWN_SMALLER_IN)} in smaller, "
                            f"is read as the same size): where it reaches the {{member}} is measured from the "
                            + ("printed size placed at the drawn centre, the worse of the two" if geometry != "drawn symbol"
                               else "drawn symbol, which reaches further than the printed size would")
                            + "; check which is right")
    if m is None:
        return None
    if disagree and "{member}" in disagree:
        disagree = disagree.replace("{member}", "member")
    return _entry_of(m, fp, ppi, residual, drawn=drawn, confirmed=confirmed, geometry=geometry, disagree=disagree)


def _entry_of(m: dict, fp: dict, ppi: float, residual: Optional[dict], *, drawn: bool, confirmed: bool, geometry: str, disagree: Optional[str]) -> dict:
    """The entry of one measure: what it is held to, and whether it is under the line-up error."""
    cx, cy = m["cx"], m["cy"]
    inside, overlap, depth, relation, as_drawn = m["inside"], m["overlap"], m["depth"], m["relation"], m["as_drawn"]
    touch_only, out_gap = m["touch_only"], m["out_gap"]
    # the number Roy's rule reads: the overlap when the size is confirmed, else how deep the CENTRE stands
    measure = overlap if overlap is not None else depth
    line_in = _in(DRAWN_LINE_PT, ppi)
    on_line = drawn and (as_drawn or measure <= line_in)
    tol = (touch_only and not drawn) or C.within_tolerance(measure, residual) or on_line
    sym = m.get("symbol_overlap_in")
    if touch_only and not drawn:
        basis = ("the centre is outside the " + "member" + (f" by {m['centre_gap_in']:g} in" if m.get("centre_gap_in") is not None else "")
                 + (f" and the drawn circle reaches {sym:g} in into it" if sym
                    else f" and the drawn circle is clear of it by {out_gap:g} in, less than one drawn line" if out_gap else "")
                 + ": a pipe symbol is not the pipe, so no overlap of the pipe is claimed")
    elif on_line:
        basis = (f"it touches the concrete as drawn: the gap is under one drawn line, which is {line_in:.1f} in at this scale: "
                 "verify on site")
    else:
        basis = None if not tol else (f"{'overlap' if overlap is not None else 'centre depth'} {measure:g} in is smaller than the "
                                      f"registration residual {residual['residual_in']:g} in")
    return {"x": round(cx, 2), "y": round(cy, 2), "r_pt": round(fp["r"], 2) if fp["type"] == "circle" else None,
            "polygon": [[round(q[0], 1), round(q[1], 1)] for q in fp["polygon"]] if fp["type"] != "circle" and fp.get("polygon") else None,
            "relation": relation, "centre_inside": bool(inside),
            "centre_depth_in": depth, "gap_in": out_gap, "overlap_in": overlap,
            "symbol_overlap_in": sym, "centre_gap_in": m.get("centre_gap_in"), "line_in": round(line_in, 2),
            "measured_from": geometry,
            "size_confirmed": confirmed, "size_disagreement": disagree, "within_tolerance": bool(tol),
            "tolerance_basis": basis}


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
# 3b. Concrete the reader saw and could not read: never silent
# ══════════════════════════════════════════════════════════════════════════

UNREAD_WHAT = "concrete not read"
UNREAD_WHY = "Concrete here the app could not read. Check on site."
AROUND_WHY = "Check on site: concrete around a round column."


def _plain_sheet_no(ref: Optional[dict]) -> str:
    return re.sub(r"\.00$", "", str((ref or {}).get("sheet_number") or "")) or "a structural sheet"


def unread_areas(skips: Sequence[dict]) -> Tuple[Dict[Tuple, List[dict]], List[dict]]:
    """(by (track, architect page), sheet counts) of the concrete the structural reader could not read. `skips` is one entry
    per plan pair: {"track", "s_sheet", "a_sheet", "levels", "registration", "areas"}, the areas in the STRUCTURAL sheet's
    points (plan_structural_concrete.unread_concrete). An area is placed on the architect plan only when the pair
    registered; its sheet counts it either way."""
    from lib import plan_structural as S
    by: Dict[Tuple, List[dict]] = defaultdict(list)
    counts: Dict[Tuple, set] = defaultdict(set)
    for pr in skips or ():
        track = pr.get("track")
        a_pid = _pid(pr.get("a_sheet"))
        sheet = _plain_sheet_no(pr.get("s_sheet"))
        reg = pr.get("registration") or {}
        for k in pr.get("areas") or []:
            if not (k.get("round") or k.get("style") or k.get("ink")):
                counts[(track, sheet)].add(tuple(k["box"]))
            if not a_pid:
                continue
            polys = [S.to_arch([[c[0], c[1]], [c[2], c[1]], [c[2], c[3]], [c[0], c[3]]], reg) for c in k.get("cells") or []] \
                or [S.to_arch(p, reg) for p in k.get("polys") or []]
            if k.get("poly"):
                polys = [S.to_arch(k["poly"], reg)]                  # a band drawn at its own angle
            if not polys or polys[0] is None:
                continue
            b = k["box"]
            shape = S.to_arch([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]], reg)
            ring = None
            if k.get("round"):
                cx_, cy_, r_ = k["round"]
                c_ = S.to_arch([[cx_, cy_]], reg)[0]
                ring = (c_[0], c_[1], r_)
                polys = [S.to_arch(k["square"], reg)]
                shape = polys[0]
            by[(track, a_pid)].append({"polys": polys, "shape": shape, "ring": ring, "style": k.get("style"), "ink": k.get("ink"),
                                       "ink_shape": " ".join(f"{v:.0f}" for v in b) if k.get("ink") or k.get("style") else None, "levels": set(pr.get("levels") or []),
                                       "lay": {q: reg.get(q) for q in LAY}, "s_view": C._margin_view(reg), "s_sheet": pr.get("s_sheet"), "a_sheet": pr.get("a_sheet")})
    rows = [{"track": t, "sheet": sh, "count": len(v)} for (t, sh), v in sorted(counts.items(), key=lambda kv: (str(kv[0][0]), kv[0][1]))]
    return by, rows


INK_WHAT = "Check on site"
#: this many places are listed one by one on one structural sheet; the rest share one line and one picture
INK_MOST = 3
INK_KIND = {"fill": "a filled shape", "outline": "an empty outline", "hatched": "a hatched shape"}
INK_LOOK = "The app does not know this drawing style: look at it on the structural plan"


def ink_words(sheet: str, kind: str, crosses: Sequence[str]) -> str:
    """The sentence of a place where something crosses a solid shape in a style the reader does not know."""
    who = "A pipe" if any("pipe" in c or "riser" in c for c in crosses) or not crosses else ("An opening" if any("opening" in c for c in crosses) else "A sleeve")
    return f"{who} goes through what looks like {INK_KIND.get(kind, 'a filled shape')} on {sheet}. {INK_LOOK}, {sheet}."


def _ink_once(items: List[dict]) -> List[dict]:
    """One shape on a structural sheet is one place, over all the architect's plans it is laid on. The picture is the one with the
    most crossings."""
    by: Dict[Tuple, List[dict]] = defaultdict(list)
    for it in items:
        if it.get("ink_shape"):
            by[(it.get("track"), it.get("structural_sheet"), it["ink_shape"])].append(it)
    gone = set()
    for its in by.values():
        if len(its) > 1:
            best = min(its, key=lambda it: (-it["ink_place"], str(it["id"])))
            floors = _floor_order({f for it in its for f in it["floors"]})
            best.update(floors=floors, floors_text=C.floors_words(floors), level=level_name(floors[0]), crosses=sorted({c for it in its for c in it["crosses"]}))
            gone |= {id(it) for it in its if it is not best}
    return [it for it in items if id(it) not in gone]


def _floor_order(floors) -> List[str]:
    return sorted(floors, key=lambda v: (not str(v).isdigit(), int(v) if str(v).isdigit() else 0, str(v)))


def _ink_over(items: List[dict]) -> List[dict]:
    """At most INK_MOST places one by one on one structural sheet, the ones with the most pipes; the rest are one line for the sheet, with
    the true count and one picture. Nothing is left out without being counted. The rest in one hatching is a line of its own, which keeps the
    hatching's name: where one question asks what that hatching is (lib.plan_hatch_meaning), those places are asked there and not a second time."""
    by: Dict[Tuple, List[dict]] = defaultdict(list)
    for it in items:
        if it.get("ink_shape"):
            by[(it.get("track"), it.get("structural_sheet"))].append(it)
    gone, more, over = set(), [], []
    for (track, sheet), its in by.items():
        if len(its) > INK_MOST:
            left: Dict[Any, List[dict]] = defaultdict(list)
            for it in sorted(its, key=lambda it: (-it["ink_place"], str(it["id"])))[INK_MOST:]:
                left[it["fill_style"] if "hatching" in str(it.get("fill_style") or "") else None].append(it)
            over += [(track, sheet, its, style, rest, sum(map(len, left.values())) - len(rest)) for style, rest in left.items()]
    for track, sheet, its, style, rest, beside in over:
        gone |= {id(it) for it in rest}
        page = max(sorted({it["crop"]["page_id"] for it in rest}), key=lambda v: sum(it["crop"]["page_id"] == v for it in rest))
        shown = [it for it in rest if it["crop"]["page_id"] == page]
        first = shown[0]
        P = [q for it in shown for q in ([(m[0], m[1]) for m in it["crop"]["marks"]] + [((it["crop"]["box"][0] + it["crop"]["box"][2]) / 2,
                                                                                       (it["crop"]["box"][1] + it["crop"]["box"][3]) / 2)])]
        xs, ys = [q[0] for q in P], [q[1] for q in P]
        cx, cy, hw, hh = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (max(xs) - min(xs)) / 2 + 60.0, (max(ys) - min(ys)) / 2 + 60.0
        hw, hh = max(hw, CROP_HALF_PT[0]), max(hh, CROP_HALF_PT[1])
        crop = {"page_id": page, "sheet": first["crop"]["sheet"], "box": [round(cx - hw, 1), round(cy - hh, 1), round(cx + hw, 1), round(cy + hh, 1)],
                "member": [], "hits": [], **({"drawn_on": first["crop"]["drawn_on"]} if first["crop"].get("drawn_on") else {})}
        for k in ("tint", "marks", "runs"):
            crop[k] = [v for it in shown for v in it["crop"][k]]
        floors = _floor_order({f for it in rest for f in it["floors"]})
        n, k = len(rest), len(shown)
        why = (f"Pipes or sleeves go through {len(its)} shapes on {sheet} that look solid. {INK_MOST} are listed on their own, {n} more {'is' if n == 1 else 'are'} "
               f"counted here{f' and {beside} on another line' if beside else ''}. {'It is' if n == 1 else f'All {n} are' if k == n else f'{k} of them are'} marked on the picture. "
               f"The app does not know their drawing style: look at them on the structural plan, {sheet}.")
        more.append(dict(first, reason=why, floors=floors, floors_text=C.floors_words(floors), level=level_name(floors[0]),
                         place=f"plan {first['crop']['sheet']}", crosses=sorted({c for it in rest for c in it["crosses"]}), crop=crop,
                         places=n, ink_place=sum(it["ink_place"] for it in rest), id=C._flag_id("unread more", track, sheet, *([style] if style else [])), fill_style=style))
    return [it for it in items if id(it) not in gone] + more


def style_notes(skips: Sequence[dict]) -> List[dict]:
    """What the search for solid shapes looks for (lib.plan_unread), said for every structural sheet it went over, and which sheets it did not finish."""
    out = []
    for track in dict.fromkeys(pr.get("track") for pr in skips or ()):
        mine = [pr for pr in skips if pr.get("track") == track and pr.get("ink_looked") is not None]
        names = lambda looked: list(dict.fromkeys(_plain_sheet_no(pr.get("s_sheet")) for pr in mine if bool(pr["ink_looked"]) == looked))
        for style, sheets, why in (("kinds", names(True), STYLES_LOOKED_FOR), ("not looked", names(False), STYLES_NOT_LOOKED)):
            if sheets:
                who = sheets[0] if len(sheets) == 1 else f"{', '.join(sheets[:-1])} and {sheets[-1]}"
                out.append(C._not_checked("Shapes in another drawing style", None, track, None, None, f"{who}: {why}", style_note=style))
    return out


STYLES_LOOKED_FOR = ("the app looks for concrete in the styles it knows, for painted, hatched and dotted shapes up to about 10 feet wide, and for "
                     "plain outlines that join such concrete. A shape in any other style, or one the app cannot tell for sure, is not listed: "
                     "look for it on the structural plan.")
STYLES_NOT_LOOKED = ("the app could not go through everything drawn here, so shapes in a style it does not know are not listed. Look for them on "
                     "the structural plan.")


def unread_line(row: dict) -> str:
    n = row["count"]
    return f"{row['sheet']}: {n} concrete area{'s' if n != 1 else ''} could not be read"


#: further than this from an area's box nothing can cross it (an area's cells reach a pad past its pieces, a riser has a radius)
_FAR_PT = 72.0


def _boxed(polys) -> List[Tuple[Any, Tuple[float, float, float, float]]]:
    """Every polygon with its box: one whose box is out of reach is not measured."""
    return [(p, (min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p))) for p in polys if p]


def _within(boxed, x0: float, y0: float, x1: float, y1: float, reach: float) -> list:
    """The polygons whose box comes within `reach` of the box x0..y1 (a hair more, never less)."""
    reach += 0.01
    return [p for p, b in boxed if b[0] <= x1 + reach and b[2] >= x0 - reach and b[1] <= y1 + reach and b[3] >= y0 - reach]


def _crosses(pt, r: float, boxed) -> bool:
    return any(C.point_in_poly(pt, p) or C.boundary_dist(pt, p) <= r for p in _within(boxed, pt[0], pt[1], pt[0], pt[1], r))


#: of a shape with a pipe through it, the picture is tinted this far round the pipe (display points)
_TINT_PT = 40.0


def _tint_near(polys, marks, runs) -> List[List[List[float]]]:
    """What the picture tints of a shape: the part round its pipes, as few points as draw it. A band can run across the whole
    sheet, and its thousands of points would only make the page slow to open."""
    from lib import plan_unread
    from shapely import LineString, Point, Polygon
    from shapely.ops import unary_union
    whole = unary_union([g if (g := Polygon(p)).is_valid else g.buffer(0) for p in polys if len(p) >= 3])
    by = [Point(m[0], m[1]).buffer((m[2] if len(m) > 2 else 0.0) + _TINT_PT, 2) for m in marks] \
        + [LineString(r).buffer(_TINT_PT, 2) for r in runs if len(r) > 1]
    part = whole.intersection(unary_union(by)) if by else whole
    out = [[[round(x, 1), round(y, 1)] for x, y in p] for p in plan_unread.pieces(part.simplify(0.4))]
    return out or [[[round(q[0], 1), round(q[1], 1)] for q in p] for p in polys]


def _along(points: Sequence[Sequence[float]], step: float = 1.0):
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        n = max(int(math.hypot(bx - ax, by - ay) / step), 1)
        for i in range(n + 1):
            yield (ax + (bx - ax) * i / n, ay + (by - ay) * i / n)


def unread_hits(areas: Sequence[dict], floor: str, things: Sequence[dict], pipe_rows: Sequence[dict], elements: Sequence[dict],
                ppi: float) -> List[Tuple[dict, dict]]:
    """[(area, hit)] for every riser, sleeve and pipe run that crosses concrete the app could not read. A hit is
    {"label", "marks": [[x, y, r]], "run": [points] or None}.

    Each is tested on its own, whatever else is listed about it, with the same geometry as against a member that was read
    (vertical_entry: a riser's symbol, an opening's whole drawn shape; a run along its whole drawn length)."""
    # the members a run is compared with (one drawn below is not: a run over it was never looked at)
    solid = [e["polygon_a"] for e in elements if e.get("element") in ("column", "shear_wall")
             and (e.get("attrs") or {}).get("drawn_as") != "below"]
    out: List[Tuple[dict, dict]] = []
    for z in areas:
        if level_name(floor) not in z["levels"]:
            continue
        bx0, by0 = min(q[0] for q in z["shape"]) - _FAR_PT, min(q[1] for q in z["shape"]) - _FAR_PT
        bx1, by1 = max(q[0] for q in z["shape"]) + _FAR_PT, max(q[1] for q in z["shape"]) + _FAR_PT
        ring, boxed = z.get("ring"), _boxed(z["polys"])
        for t in things:
            fp = t.get("footprint_arch") or {}
            if fp.get("x") is None:
                continue
            res = _scaled_residual(t.get("registration"), z["s_view"], ppi)
            tol = ((res or {}).get("residual_in") or 0.0) * ppi
            circle = fp.get("type") == "circle" or not fp.get("polygon")
            if circle:
                r = float(fp.get("r") or 0.0)
                fp = {"type": "circle", "x": fp["x"], "y": fp["y"], "r": r}
                reach = r + tol
            else:
                reach = tol + max(math.hypot(q[0] - fp["x"], q[1] - fp["y"]) for q in fp["polygon"])
            if not (bx0 <= fp["x"] + reach and fp["x"] - reach <= bx1 and by0 <= fp["y"] + reach and fp["y"] - reach <= by1):
                continue
            # a circle in a square: what touches the round column is that column's flag, only the rest of the square is asked here
            if ring and math.hypot(fp["x"] - ring[0], fp["y"] - ring[1]) <= ring[2] + (fp.get("r") or 0.0):
                continue

            def touches(p, fp=fp):
                if vertical_entry(dict(t, footprint_arch=fp), p, ppi, res) is not None:
                    return True
                if fp["type"] == "circle":
                    return C.boundary_dist((fp["x"], fp["y"]), p) <= fp["r"] + tol
                return C.poly_poly_dist(fp["polygon"], p) <= tol
            if not any(touches(p) for p in _within(boxed, fp["x"], fp["y"], fp["x"], fp["y"], reach + _FAR_PT)):
                continue
            what = "riser" if t.get("source") == "riser" else ("opening" if t.get("kind") == "opening" else "sleeve")
            sheet = t.get("plumbing_sheet") or t.get("sheet")
            name = " ".join(str(v) for v in (t.get("system"), what, t.get("tag_id")) if v and v != "unknown")
            mark = [fp["x"], fp["y"], (fp.get("r") or min(max(q[0] for q in fp["polygon"]) - min(q[0] for q in fp["polygon"]),
                                                            max(q[1] for q in fp["polygon"]) - min(q[1] for q in fp["polygon"])) / 2
                                      if fp.get("polygon") else fp.get("r")) or 2.25]
            out.append((z, {"label": f"{name} ({sheet})" if sheet else name, "marks": [mark], "run": None}))
        for prow in pipe_rows:
            res = _scaled_residual(prow.get("registration") and C._margin_view(prow["registration"]), z["s_view"], ppi)
            tol = ((res or {}).get("residual_in") or 0.0) * ppi
            for _kind, _i, pts, system in C._pieces(prow):
                if (max(q[0] for q in pts) < bx0 or min(q[0] for q in pts) > bx1
                        or max(q[1] for q in pts) < by0 or min(q[1] for q in pts) > by1):
                    continue
                hit = _within(boxed, min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts), tol)
                if min((C.path_poly_dist(pts, p) for p in hit), default=math.inf) > tol:
                    continue
                if ring and any(math.hypot(q[0] - ring[0], q[1] - ring[1]) <= ring[2] for q in _along(pts, 0.5)):
                    continue
                # what lies inside a column or wall that was read is that member's business (flagged above, or a riser there)
                inside_ = [q for q in _along(pts, 0.5) if _crosses(q, tol, boxed)]
                if inside_ and all(any(C.point_in_poly(q, m) for m in solid) for q in inside_):
                    continue
                name = f"{system} pipe" if system and system != "unknown" else "pipe"
                out.append((z, {"label": f"{name} ({prow.get('plumbing_sheet')})", "marks": [],
                                "run": [[round(q[0], 2), round(q[1], 2)] for q in pts]}))
    return out


def unread_items(found: Dict[Tuple, dict], labels: Dict[str, List[dict]], scales: Dict[str, float], floors_words) -> List[dict]:
    """One "not checked" item per place, over all the floors it stands on."""
    out = []
    for (track, a_pid, cx, cy), f in sorted(found.items(), key=lambda kv: tuple(str(v) for v in kv[0])):
        z, floors = f["z"], _floor_order(f["floors"])
        ppi = _ppi(scales, a_pid) or PT_PER_INCH
        x = sum(q[0] for q in z["shape"]) / len(z["shape"])
        y = sum(q[1] for q in z["shape"]) / len(z["shape"])
        marks, runs = f["marks"], f["runs"]
        pts = [(m[0], m[1]) for m in marks]
        boxed = _boxed(z["polys"])
        for run_ in runs:
            pts += [q for q in _along(run_, 4.0) if _crosses(q, 24.0 * ppi, boxed)]
        if pts:                                  # the picture is cut where the crossing is, not at the middle of a big slab
            x, y = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        near = sorted(((math.hypot(l["x"] - x, l["y"] - y) / ppi, l["text"]) for l in (labels.get(str(a_pid)) or [])
                       if not l["text"].startswith(("APT", "UNIT"))))
        a_ref = z["a_sheet"] or {}
        place = (f"near {near[0][1]}, " if near and near[0][0] <= 192.0 else "") + f"plan {_plain_sheet_no(a_ref)}"
        hw, hh = CROP_HALF_PT
        crop = {"page_id": str(a_pid), "sheet": _plain_sheet_no(a_ref),
                "box": [round(x - hw, 1), round(y - hh, 1), round(x + hw, 1), round(y + hh, 1)],
                "member": [], "hits": [],
                "tint_of": "unread", "tint": _tint_near(z["polys"], marks, runs) if z.get("ink") else [[[round(q[0], 1), round(q[1], 1)] for q in p_] for p_ in z["polys"]],
                "marks": [[round(v, 2) for v in m] for m in marks], "runs": [[[round(q[0], 1), round(q[1], 1)] for q in r] for r in runs]}
        if (z.get("ink") or z.get("style")) and _pid(z["s_sheet"]) and (z.get("lay") or {}).get("dx") is not None:
            # the hatching or fill is drawn on the engineer's sheet, not on the architect's: the picture shows that sheet too
            crop["drawn_on"] = {"page_id": _pid(z["s_sheet"]), "sheet": _plain_sheet_no(z["s_sheet"]), **z["lay"]}
        crosses = sorted(f["labels"])
        what, why = UNREAD_WHAT, AROUND_WHY if z.get("ring") else UNREAD_WHY
        style = z.get("style")
        kind = z.get("ink") or (crosses and style and ("hatched" if "hatching" in style else "fill"))
        if style and not crosses:
            what = f"{style[0].upper()}{style[1:]} not checked as concrete"
            why = f"{style[0].upper()}{style[1:]} ({f.get('n', 1)} area{'s' if f.get('n', 1) != 1 else ''}) " \
                  "was not checked as concrete."
        if kind:
            what, why = INK_WHAT, ink_words(_plain_sheet_no(z["s_sheet"]), kind, crosses)
        if kind and pts:                 # one picture holds every mark of the place
            x0, x1, y0, y1 = min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts)
            hw, hh = max(hw, (x1 - x0) / 2 + 40.0), max(hh, (y1 - y0) / 2 + 40.0)
            crop["box"] = [round((x0 + x1) / 2 - hw, 1), round((y0 + y1) / 2 - hh, 1), round((x0 + x1) / 2 + hw, 1), round((y0 + y1) / 2 + hh, 1)]
        if z.get("ink") or style:                # (only the pieces in the picture: a large area can be thousands)
            b_ = crop["box"]
            crop["tint"] = [t for t in crop["tint"] if max(q[0] for q in t) >= b_[0] and min(q[0] for q in t) <= b_[2]
                            and max(q[1] for q in t) >= b_[1] and min(q[1] for q in t) <= b_[3]]
        item = C._not_checked(what, floors_words(floors), track, level_name(floors[0]), C._sheet(a_ref), why,
                              material=CONCRETE, floors=floors, floors_text=floors_words(floors), place=place,
                              crosses=crosses, crop=crop, structural_sheet=_plain_sheet_no(z["s_sheet"]))
        item["id"] = C._flag_id("unread", track, a_pid, cx, cy)
        if style:
            item["fill_style"] = style
        if kind:
            item.update(ink_place=len(f["marks"]) + len(f["runs"]), ink_shape=z["ink_shape"])
        out.append(item)
    return _ink_over(_ink_once(out))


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


#: one pipe drawn on two plumbing plans of a floor: the same tag, the circles this close (in)
SAME_PIPE_IN = 3.0
#: circles of one tag further apart than this (in, along the chain of them) are two places that share a tag
ONE_GROUP_IN = 48.0


def _once(risers: List[dict], ppi: Optional[float]) -> List[dict]:
    """A riser drawn on two plumbing plans of one floor (a drain plan and a water plan, each with the same tag at the same place) is one pipe: the first
    one stays, with the kinds of both."""
    if not ppi or len({str((r["row"] or {}).get("plumbing_page_id")) for r in risers}) < 2:
        return risers
    out: List[dict] = []
    by: Dict[Any, List[dict]] = defaultdict(list)
    for r in risers:
        pg = str((r["row"] or {}).get("plumbing_page_id"))
        x, y = r["footprint_arch"]["x"], r["footprint_arch"]["y"]
        same = next((q for q in by[RT.number(r.get("tag_id"))] if str((q["row"] or {}).get("plumbing_page_id")) != pg
                     and math.hypot(q["footprint_arch"]["x"] - x, q["footprint_arch"]["y"] - y) <= SAME_PIPE_IN * ppi), None) if r.get("tag_id") else None
        if same is None:
            by[RT.number(r.get("tag_id"))].append(r)
            out.append(r)
        elif set(r["systems"]) - set(same["systems"]):
            same["systems"] = list(same["systems"]) + [s for s in r["systems"] if s not in same["systems"]]
            same["system"] = same["systems"][0] if len(same["systems"]) == 1 else None
    return out


def _loose_uprights(pipe_rows: Sequence[dict], risers: Sequence[dict], plumbing: Sequence[dict], ppi: float) -> List[dict]:
    """The upright pipes drawn on the pipe lines (a circle made of separate strokes) that no other reading has: neither a tagged pipe nor one of the
    symbols without a tag, which have their own places. Each is a pipe like any other to the concrete."""
    out: List[dict] = []
    for row in pipe_rows:
        rounds = [p for p in C._pieces(row) if p[0] == "upright"]
        if not rounds:
            continue
        pid = str(row.get("plumbing_page_id"))
        have = [(t["footprint_arch"]["x"], t["footprint_arch"]["y"]) for t in risers]
        have += [tuple(s["at_arch"][:2]) for r in plumbing if r.get("record_type") == "pipe_symbols" and str(r.get("plumbing_page_id")) == pid
                 for k in ("symbols", "unread", "unproven", "other") if isinstance(r.get(k), list) for s in r[k] if isinstance(s, dict) and s.get("at_arch")]
        for _k, _i, pts, system in rounds:
            x, y = sum(q[0] for q in pts[:-1]) / (len(pts) - 1), sum(q[1] for q in pts[:-1]) / (len(pts) - 1)
            r_ = math.dist((x, y), pts[0])
            if any(math.dist((x, y), h) <= max(r_, 2.0 * ppi) for h in have):
                continue
            have.append((x, y))
            out.append({"source": "riser", "footprint_arch": {"type": "circle", "x": x, "y": y, "r": r_, "frame": "arch_page_pt", "size_confirmed": False}, "system": system,
                        "systems": [system] if system else [], "tag_id": None, "plumbing_sheet": row.get("plumbing_sheet"), "pipe": True, "lettered_size": None,
                        "registration": C._margin_view(row.get("registration")), "row": row})
    return out


def _risers(prows: Sequence[dict], ppi: Optional[float] = None, floor: Optional[str] = None) -> List[dict]:
    """`floor`: only what is drawn for that floor (a level). It is asked before `_once`: on one plan of several floors each floor has a
    plumbing sheet of its own, and the pipe of floor 5 is not a second drawing of floor 4's."""
    out = []
    for r in prows:
        if r.get("record_type") != "stack" or not r.get("footprint_arch") or (floor is not None and not C.on_floor(r, floor)):
            continue
        sysl = r.get("pipe_systems") or r.get("group_systems")
        sysn = r.get("system") or (sysl[0] if isinstance(sysl, (list, tuple)) and len(sysl) == 1
                                   else (r.get("tag_system") if not sysl else None))
        out.append({"source": "riser", "footprint_arch": dict(r["footprint_arch"], size_confirmed=False),
                    "system": sysn, "systems": list(sysl) if isinstance(sysl, (list, tuple)) else ([sysn] if sysn else []),
                    "tag_id": r.get("tag_id"), "plumbing_sheet": r.get("plumbing_sheet"), "pipe": True,
                    "lettered_size": r.get("printed_size") if r.get("radius_kind") == "printed_size" else None,
                    "registration": C._margin_view(r.get("registration")), "row": r})
    return _once(out, ppi)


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
                    "sheet_page_id": str((r.get("sheet") or {}).get("page_id")), "one_version": bool(r.get("one_version")), "versions": r.get("versions") or 2})
    return out


def _flag_item(kind: str, el: dict, entries: List[dict], floor: str, typical: Sequence[str], a_sheet: dict,
               track: Any, source: str, residual: Optional[dict], ppi: float, sheet_label: str,
               structure_note: Optional[str], drawn_as: str, tolerance: bool, pair_basis=None) -> dict:
    name = _element_name(el)
    item = {"record_type": None, "emit_version": C.EMIT_VERSION,
            "label": None, "kind": None, "of_kind": None, "concrete": True, "source": source,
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
            "entries": entries, "flag_id": None, "pair_basis": pair_basis,
            "counts": {"entries": len(entries), "runs": 0, "risers": 0},
            "scale_pt_per_in": ppi}
    item["residual"] = residual
    item["residual_in"] = None if residual is None else residual["residual_in"]
    item["residual_rule"] = C.RESIDUAL_RULE if residual is not None else (
        "not applied: the structure's or the sheet's registration carries no max_in")
    for e in entries:
        e.setdefault("residual_in", item["residual_in"])
    return _as_class(item, kind, tolerance)


def _as_class(item: dict, kind: str, tolerance: bool) -> dict:
    """`item` as a finding, or as a place to check on site: what its name, its mark and its numbers are then, from its entries."""
    fr, entries = item["frame"], item["entries"]
    at = _centre(fr["polygon_a"])
    item.update(record_type="clash_within_tolerance" if tolerance else "clash_flag", label=C.TOLERANCE_LABEL if tolerance else C.FLAG_LABEL, kind=C.KIND_TOLERANCE if tolerance else kind,
                of_kind=kind if tolerance else None,
                flag_id=C._flag_id(*(["tolerance"] if tolerance else []), kind, item["track"], (item.get("a_sheet") or {}).get("page_id"), item["floor"], fr.get("tag"), item["source"],
                                   round(at[0], 1), round(at[1], 1)))
    item["overlap_in"] = max((e["overlap_in"] for e in entries if e.get("overlap_in") is not None), default=None)
    if tolerance and entries and all("as drawn" in str(e.get("tolerance_basis")) for e in entries):
        item["overlap_in"] = None            # it touches the face as drawn: no overlap amount is claimed
    item["centre_depth_in"] = max((e.get("centre_depth_in") or 0.0 for e in entries), default=0.0)
    return item


def classed_again(rows: Sequence[dict]) -> List[dict]:
    """The stored places of one member on one floor, findings and places to check on site, after the class of some of their pipes became another one (plan_clash_beam_floor.class_of):
    each pipe stands in the one of the two that it is now. What nothing changed in is as it was stored."""
    if all(bool(e["within_tolerance"]) == (r["record_type"] == "clash_within_tolerance") for r in rows for e in r["entries"]):
        return list(rows)
    out = []
    for tolerance in (False, True):
        mine = [(r, i, e) for r in rows for i, e in enumerate(r["entries"]) if bool(e["within_tolerance"]) == tolerance]
        if not mine:
            continue
        base = next((r for r in rows if (r["record_type"] == "clash_within_tolerance") == tolerance), mine[0][0])
        item = dict(base, entries=[e for _r, _i, e in mine], counts=dict(base["counts"], entries=len(mine)), plumbing=dict(
            base["plumbing"], sheet_number=", ".join(sorted({str(e["plumbing_sheet"]) for _r, _i, e in mine if e.get("plumbing_sheet")})) or base["plumbing"].get("sheet_number")))
        known = [e["residual_in"] for _r, _i, e in mine]
        item["residual_in"] = None if None in known else min(known)
        item["residual"] = next((r["residual"] for r, _i, _e in mine if r.get("residual") and r["residual"]["residual_in"] == item["residual_in"]), base.get("residual")) if None not in known else None
        ev = base.get("evidence")
        if ev and all(len((r.get("evidence") or {}).get("per_pipe") or ()) == len(r["entries"]) for r in rows):
            per, of = [r["evidence"]["per_pipe"][i] for r, i, _e in mine], list({id(r): r for r, _i, _e in mine}.values())
            holes = [s for k, r in enumerate(of) for s in r["evidence"].get("holes") or () if not any(s in (q["evidence"].get("holes") or ()) for q in of[:k])]
            item["evidence"] = dict(ev, per_pipe=per, holes=holes, none_within_match=_no_hole_near(per, holes), plumbing_sheets=sorted({s for r in of for s in r["evidence"].get("plumbing_sheets") or ()}))
        out.append(_as_class(item, base.get("of_kind") or base["kind"], tolerance))
    return out


def _no_hole_near(per: Sequence[dict], holes: Sequence[dict]) -> bool:
    """No sleeve within reach of any of these pipes. A mark in their colour that could not be read may be their hole: then it is not said."""
    return all(x["nearest_sleeve_in"] is None or x["nearest_sleeve_in"] > MATCH_IN for x in per) and not any(sl.get("state") == "left_out" for sl in holes)


def _coverage_row(track, a_sheet, floor, typical, checked: List[str], not_checked: List[str],
                  counts: dict) -> dict:
    return {"record_type": "clash_coverage", "emit_version": C.EMIT_VERSION, "track": track, "level": level_name(floor),
            "floor": floor, "typical_floors": list(typical), "a_sheet": a_sheet, "checked": checked,
            "not_checked": not_checked, "counts": counts}


def _pages_met(a_pid: Any, elements: Sequence[dict], risers: Sequence[dict], sideways: Sequence[dict], sleeves: Sequence[dict]) -> List[str]:
    """The pages whose things were really laid against things of another drawing on a floor this check FINISHED: the ones that may be called
    "compared". Drawn floor openings and the beams of the slab beneath are read and not compared, so they are no evidence."""
    concrete = [e for e in elements if e.get("element") != "slab_opening"
                and not (e.get("element") == "beam" and (e.get("attrs") or {}).get("drawn_as") == "below")]
    s_ = {str((e.get("s_sheet") or {}).get("page_id")) for e in concrete}
    p_ = {str((t.get("row") or {}).get("plumbing_page_id")) for t in risers} | {str(r.get("plumbing_page_id")) for r in sideways}
    h_ = {str(t.get("sheet_page_id")) for t in sleeves}
    met: set = set()
    if s_ and (p_ or h_):
        met |= s_ | p_ | h_
    if risers and h_:
        met |= {str((t.get("row") or {}).get("plumbing_page_id")) for t in risers} | h_
    return sorted((met | {str(a_pid)}) - {"None", ""}) if met else []


def _says_approximate(note: Optional[dict]) -> bool:
    """True when this note's own words say pipe positions are only approximate (what the screen quotes it for)."""
    t = " ".join(str((note or {}).get("text") or "").upper().split())
    return "APPROXIMATE LOCATION" in t and "PIPING" in t


def opening_for(facts: Optional[Dict[str, Any]], track: Any) -> dict:
    """The structural opening facts ({"notes", "approval_note", "small_opening"}) of ONE track; {} when that track has none."""
    return ((facts or {}).get("openings") or {}).get(track) or {}


def hole_book(risers: Sequence[dict], sleeves: Sequence[dict], openings: Sequence[Any], ppi: float,
              drawn: Optional[Iterable[str]] = None, other_sizes: Optional[Dict[str, List[float]]] = None, left_out: Sequence[dict] = (),
              marks_unread: Iterable[Optional[str]] = ()) -> Dict[str, Any]:
    """The floor's pipes against its holes (plan_clash_match), once, for everything that is said about them:
    {"groups": {group key: {"pipes": [...], "slots": [...], "empty_in"}}, "of": {id(riser): group key}, "drawn", "line_up", "other_sizes"}.
    `other_sizes`: hole sizes that look like they serve something else than these pipes (plan_clash_match.sizes_for_other_things): never counted
    as a pipe's own, always named where they stand near one. `empty_in`: how far the nearest hole of ANY kind is from the group.
    A pipe that stands inside a drawn structural opening needs no hole of its own: IT has a slot "opening", and the pipes of its group outside are
    matched without it (what kind of opening it is, a shaft or an elevator, is asked by plan_clash_boxes). A rectangular opening of the sleeve
    drawing whose use is not told is a hole of an unread kind for a pipe in it that has no other; a duct or cable opening never is. A group whose kinds are not told
    is never "matched": its slots say "none" when no pipe hole is near, "too_few" for each pipe more than there are pipe holes within
    NEAR_MAX_IN (true whatever kinds they are), "not_told" for the rest. `left_out`: round marks in the colour of a pipe system that were not
    read as holes ({"system", "at_arch"}): "no hole" is never said of a pipe with one of its kind near, its slot says "left_out". `marks_unread`: the
    legend names in whose colour any sleeve drawing of the set has a mark that was not read; None: a whole sheet, or a mark of no known kind."""
    marks_unread = set(marks_unread)
    every = [h for h in sleeves if h.get("kind") == "round"]
    rnd = [h for h in every if not h.get("one_version")]
    drawn = {str(h.get("system")) for h in every} if drawn is None else set(drawn)
    boxes = [h["footprint_arch"]["polygon"] for h in sleeves if h.get("kind") != "round" and (h.get("footprint_arch") or {}).get("polygon")]
    free = list(openings)
    blank_rows = [h for h in sleeves if h.get("kind") != "round" and (h.get("footprint_arch") or {}).get("polygon") and plan_clash_match.kind_unread(h.get("system"))]
    blank = [h["footprint_arch"]["polygon"] for h in blank_rows]
    everyone = _pipe_groups(risers, ppi)
    within = {k: [rz for rz in g if any(C.point_in_poly(plan_clash_match._xy(rz), p) for p in free)] for k, g in everyone.items()}
    groups = {k: [rz for rz in g if not any(rz is q for q in within[k])] for k, g in everyone.items()}
    told = {k: g for k, g in groups.items() if any(plan_clash_match._systems(rz) for rz in g)}
    slots = plan_clash_match.match(told, rnd, ppi, drawn, other_sizes)
    inch = lambda t: tuple(v / ppi for v in plan_clash_match._xy(t))
    for_pipes = {h for hs in plan_clash_match.RISER_TO_SLEEVE.values() for h in hs} | {"unknown", "None"}
    grid = plan_clash_match._Grid([(*inch(h), j) for j, h in enumerate(rnd)], NEAR_MAX_IN)
    pipe_grid = plan_clash_match._Grid([(*inch(h), j) for j, h in enumerate(rnd) if str(h.get("system")) in for_pipes], NEAR_MAX_IN)
    empty = {k: min([d for rz in g for d in [grid.nearest(*inch(rz))] if d is not None]
                    + [0.0 if C.point_in_poly(plan_clash_match._xy(rz), p) else C.boundary_dist(plan_clash_match._xy(rz), p) / ppi for rz in g for p in boxes],
                    default=None) for k, g in everyone.items()}
    for k, g in groups.items():
        slots.setdefault(k, [])
        if g and k not in told:
            near = {j for rz in g for _d, j in pipe_grid.within(*inch(rz), NEAR_MAX_IN)}
            d = min((d for rz in g for d in [pipe_grid.nearest(*inch(rz))] if d is not None), default=None)
            slots[k] = [{"kind": None, "kinds": [], "nearest_in": None if d is None else round(d, 1), "hole": None, "near_holes": len(near),
                         "state": "none" if not near else "too_few" if n >= len(near) else "not_told"} for n in range(len(g))]
        for sl in slots[k]:                                  # a hole only one of the floor's two sleeve drawings shows: neither there nor missing
            if len(rnd) < len(every) and sl["state"] in NO_HOLE + ("not_drawn",):
                want = {h for kd in sl["kinds"] for h in plan_clash_match.holes_for(kd, drawn)}
                d, nv = min(((_dist(rz, h) / ppi, h.get("versions") or 2) for rz in g for h in every if h.get("one_version") and str(h.get("system")) in want), default=(None, 2))
                if d is not None and d <= NEAR_MAX_IN:
                    sl.update(state="one_version", version_in=round(d, 1), versions=nv)
            if left_out and sl["state"] in NO_HOLE + ("not_drawn",) and sl["state"] != "one_version":
                want = {h for kd in sl["kinds"] for h in plan_clash_match.holes_for(kd, drawn)} | {h for kd in sl["kinds"] for h in plan_clash_match.RISER_TO_SLEEVE.get(kd, ())}
                d = min((math.dist(plan_clash_match._xy(rz), o["at_arch"]) / ppi for rz in g for o in left_out if not sl["kinds"] or o["system"] is None or o["system"] in want),
                        default=None)
                if d is not None and d <= NEAR_MAX_IN:
                    sl.update(state="left_out", left_in=round(d, 1))
        if blank and any(sl["state"] in NO_HOLE + ("not_drawn",) for sl in slots[k]):
            n = sum(any(C.point_in_poly(plan_clash_match._xy(rz), p) for p in blank) for rz in g)
            for sl in [sl for sl in slots[k] if sl["state"] in NO_HOLE + ("not_drawn",)][:n]:
                sl.update(state="unread", unread_in=0.0)
            # ... and for a pipe beside it: it may be its hole, so "there is no hole" is never said over it
            near = min(((C.boundary_dist(plan_clash_match._xy(rz), h["footprint_arch"]["polygon"]) / ppi, j) for rz in g for j, h in enumerate(blank_rows)
                        if not C.point_in_poly(plan_clash_match._xy(rz), h["footprint_arch"]["polygon"])), default=None)
            if near is not None and near[0] <= NEAR_MAX_IN:
                for sl in slots[k]:
                    if sl["state"] in NO_HOLE + ("not_drawn",) and (sl.get("unread_in") is None or near[0] < sl["unread_in"]):
                        sl.update(unread_in=round(near[0], 1), unread_what=opening_words(blank_rows[near[1]], ppi))
                        if sl["state"] in ("none", "taken", "not_drawn"):
                            sl["state"] = "unread_away"
        for sl in slots[k]:                                  # "draws no hole of that kind" is only true of sheets with no unread mark of that kind
            if sl["state"] == "not_drawn" and marks_unread & ({None} | {h for kd in sl["kinds"] for h in plan_clash_match.RISER_TO_SLEEVE.get(kd, ())}):
                sl["marks_unread"] = True
        for rz in within[k]:
            sy = plan_clash_match._systems(rz)
            slots[k].append({"kind": sy[0] if len(sy) == 1 else None, "kinds": sy, "nearest_in": None, "hole": None, "state": "opening"})
    return {"groups": {k: {"pipes": g, "slots": slots[k], "empty_in": empty[k]} for k, g in everyone.items()}, "drawn": drawn, "other_sizes": dict(other_sizes or {}),
            "of": {id(rz): k for k, g in everyone.items() for rz in g}, "line_up": plan_clash_match.line_up(told, rnd, ppi, drawn)}


def opening_words(row: dict, ppi: float) -> str:
    """"24 x 24 in opening": an opening of the sleeve drawing by its size, printed or drawn."""
    d = _printed_dims(row.get("printed_size_in"), False) if row.get("printed_size_in") else None
    a, b = d or _drawn_dims(row["footprint_arch"], ppi)
    return f"{a:.0f} x {b:.0f} in opening"


def _unread_words(slots: Sequence[dict]) -> str:
    """"a hole 16 in away does not say what kind of pipe it is for" of the slots that have one near; '' when none has."""
    got = [(sl["unread_in"], sl.get("unread_what") or "hole") for sl in slots if sl.get("unread_in") is not None]
    if not got:
        return ""
    what = _list_words(list(dict.fromkeys(w for _d, w in sorted(got))))
    lo, hi = round(min(d for d, _w in got)), round(max(d for d, _w in got))
    return f"{'an' if what[0] in 'aeiou8' else 'a'} {what} {lo if lo == hi else f'{lo} to {hi}'} in away does not say what {'kind of pipe ' if what == 'hole' else ''}it is for"


def _pipe_groups(risers: Sequence[dict], ppi: Optional[float] = None) -> Dict[Tuple, List[dict]]:
    """{(sheet, tag): its circles}. A tag used at two places of a sheet is two groups: circles further than ONE_GROUP_IN from all the others
    of the tag are not the same stack."""
    groups: Dict[Tuple, List[dict]] = defaultdict(list)
    for rz in risers:
        groups[_group_key(rz)].append(rz)
    if not ppi:
        return dict(groups)
    out: Dict[Tuple, List[dict]] = {}
    for k, g in groups.items():
        parts: List[List[dict]] = []
        for rz in g:
            near = [p for p in parts if any(_dist(rz, q) <= ONE_GROUP_IN * ppi for q in p)]
            parts = [p for p in parts if not any(p is n for n in near)] + [[q for n in near for q in n] + [rz]]
        parts.sort(key=lambda p: (min(q["footprint_arch"]["x"] for q in p), min(q["footprint_arch"]["y"] for q in p)))
        for n, p in enumerate(parts):
            out[k + ((n,) if len(parts) > 1 else ())] = [q for q in g if any(q is z for z in p)]
    return out


#: the states of a pipe that has no hole of its own near it: each makes its group a place to settle
NO_HOLE = ("taken", "away", "none", "other_size", "too_few", "unread_away", "one_version", "left_out")


def left_out_label(sheet: dict, floors_words) -> str:
    n = len(sheet["left_out"])
    word = "round mark" if all(r.get("shape", "round") == "round" for r in sheet["left_out"]) else "mark"
    return f"{n} {word}{'s' if n != 1 else ''} on the sleeve drawing" + (f" of {floors_words([str(sheet['floor'])])}" if sheet.get("floor") else "")


def left_out_why(rows: Sequence[dict]) -> str:
    """"not read as holes, though they are drawn in the colour of vent pipes: too small ... (4)": every mark left out, by reason, with its place on the sheet."""
    kinds = sorted({plan_clash_match.hole_word(r["system"]) if r.get("system") else "a pipe" for r in rows})
    by: Dict[str, int] = defaultdict(int)
    for r in rows:
        by[r["why"]] += 1
    said = [f"{r['at_sheet'][0] / 72:.0f} in across and {r['at_sheet'][1] / 72:.0f} in down" for r in rows]
    where = list(dict.fromkeys(said))
    return (f"drawn in the colour of {_list_words(kinds)} but not read as {'holes' if len(rows) != 1 else 'a hole'}: "
            + "; ".join(f"{w} ({n})" if len(by) > 1 else w for w, n in sorted(by.items(), key=lambda t: (-t[1], t[0])))
            + f". Where on the paper, from its top left corner: {'; '.join(where[:4])}" + (f" and {len(where) - 4} more places" if len(where) > 4 else ""))
_FIXTURE = "a tub, a toilet or another fixture"


def _kinds_of(slot: dict) -> str:
    return plan_clash_match.kind_word(slot["kind"]) if slot.get("kind") else (
        "another of these pipes" if slot.get("kinds") else "a pipe whose kind is not told")


def _some(n: int) -> str:
    return ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")[n] if 0 <= n <= 10 else str(n)


def _beside_words(rows: Sequence[dict]) -> Tuple[str, int]:
    """("two 10 in holes about 10 in away", 2): the holes near a pipe that are of a size not counted for pipes."""
    out, total = [], 0
    for b in rows:
        lo, hi = f"{b['nearest_in']:.0f}", f"{b['furthest_in']:.0f}"
        size = f"{b['size_in']:g} in " if b.get("size_in") is not None else ""
        out.append(f"{_some(b['n'])} {size}hole{'s' if b['n'] != 1 else ''} about {lo if lo == hi else f'{lo} to {hi}'} in away")
        total += b["n"]
    return _list_words(out), total


def _look_like(n: int) -> str:
    return f"look like they are for {_FIXTURE}" if n != 1 else f"looks like it is for {_FIXTURE}"


def _far_words(d: float) -> str:
    return f"{d:.0f} in away" if d < 36 else f"about {d / 12:.0f} ft away"


def missing_words(slots: Sequence[dict]) -> List[str]:
    """["cold water (the nearest is about 2 ft away)", ...]: each kind of a group that has no hole of its own near it. A hole that stands
    near but is of a size not counted for pipes is always named: it is on the drawing."""
    out = []
    for sl in slots:
        st = sl.get("state")
        if st not in NO_HOLE and st != "not_drawn" or st == "too_few":
            continue
        d = sl.get("nearest_in")
        beside, n = _beside_words(sl.get("beside") or [])
        if st == "other_size":
            how = f"only {beside}, which {_look_like(n)}" + (f"; the nearest other one is {_far_words(d)}" if d is not None else "")
        else:
            how = (f"a mark in its colour {sl['left_in']:.0f} in away could not be read as a hole" if st == "left_out"
                   else ("no hole of that kind could be read on any sleeve drawing of this set, and not every mark on them was read" if sl.get("marks_unread") else
                         "the sleeve drawings of this set draw no hole of that kind anywhere") if st == "not_drawn"
                   else "no hole of that kind on this drawing" if d is None and st not in ("unread_away", "one_version") else "what is near serves other pipes" if st == "taken"
                   else "no hole of that kind near could be read" if st == "unread_away"
                   else (f"one of the two sleeve drawings of this floor draws it, {sl['version_in']:.0f} in away, and the other does not" if (sl.get("versions") or 2) == 2 else
                         f"it is drawn {sl['version_in']:.0f} in away, but not on every one of the {sl['versions']} sleeve drawings of this floor") if st == "one_version"
                   else f"one is drawn {d:.0f} in away" if st == "away" else f"the nearest is {_far_words(d)}")
            if beside:
                how += f"; {beside} {_look_like(n)}"
            if sl.get("unread_in") is not None:
                how += "; " + _unread_words([sl])
        out.append(f"{_kinds_of(sl)} ({how})")
    few = [sl for sl in slots if sl.get("state") == "too_few"]
    if few:
        out.append(f"{_some(len(few))} of these {len(slots)} pipes (their tag does not say what kind they are, and there {'are' if few[0]['near_holes'] != 1 else 'is'} "
                   f"only {_some(few[0]['near_holes'])} pipe hole{'s' if few[0]['near_holes'] != 1 else ''} within {NEAR_MAX_IN:g} in)")
    return out


def holes_words(slots: Sequence[dict]) -> str:
    """What the sleeve drawing has for one group, kind by kind."""
    have: List[str] = []
    for sl in slots:
        if sl.get("state") == "matched":
            w = _kinds_of(sl)
            have.append(w)
    miss = missing_words(slots)
    odd = sum(1 for sl in slots if sl.get("state") == "unread")
    bits = []
    if have:
        n = {w: have.count(w) for w in have}
        bits.append(f"It draws a hole within {MATCH_IN:g} in for " + _list_words([w if c == 1 else f"{w} (x{c})" for w, c in n.items()]) + ".")
    if miss:
        bits.append(f"{'No' if not have else 'But no'} hole within {MATCH_IN:g} in for: " + "; ".join(miss) + ".")
    if have and not miss and any(sl.get("state") == "not_told" for sl in slots):
        bits.append("For the others the drawings do not say which hole is theirs.")
    if odd:
        bits.append(f"{odd} hole{'s' if odd != 1 else ''} near {'do' if odd != 1 else 'does'} not say what kind of pipe {'they are' if odd != 1 else 'it is'} for.")
    return " ".join(bits)


def _riser_evidence(things: Sequence[dict], sleeves: Sequence[dict], floor: str, ppi: float, facts: Dict[str, Any],
                    book: Optional[Dict[str, Any]] = None) -> dict:
    """What the two drawings show at a riser group that stands in or touches concrete: the plumbing sheet and its
    printed dates, the sleeve sheet and its printed dates, and, for each drawn pipe, the nearest sleeve of its
    systems (None when the floor has none). Nothing here says which drawing governs."""
    rows = [t.get("row") or {} for t in things]
    sheets = sorted({str(t.get("plumbing_sheet")) for t in things if t.get("plumbing_sheet")})
    pdates = sorted({d for r in rows for d in ((facts.get("dates") or {}).get(str(r.get("plumbing_page_id"))) or [])})
    sdates = sorted({d for sl in sleeves for d in (sl.get("revision_dates") or [])})
    rnd = [s_ for s_ in sleeves if s_.get("kind") == "round"]
    drawn = (book or {}).get("drawn") or {str(s_.get("system")) for s_ in rnd}
    per = []
    for t in things:
        want = set()
        for sy in plan_clash_match._systems(t):
            want.update(plan_clash_match.holes_for(sy, drawn))
        pool = [s_ for s_ in rnd if (not want) or (s_.get("system") in want)]
        best = min(pool, key=lambda s_: _dist(t, s_), default=None)
        per.append({"systems": t.get("systems") or [], "nearest_sleeve_in": None if best is None else round(_dist(t, best) / ppi, 1),
                    "nearest_sleeve_system": None if best is None else best.get("system")})
    # the plumbing set's general note, of THIS group's track, and only one that says what the screen will quote it for: the facts' `notes`
    # are plumbing notes (the structural sheets' opening notes live under `openings`, per track)
    trk = next((r.get("track") for r in rows if r.get("track") is not None), None)
    notes = [n_ for n_ in (facts.get("notes") or []) if (n_.get("track") is None or trk is None or n_.get("track") == trk)
             and _says_approximate(n_)]
    holes = [sl for k in dict.fromkeys((book or {}).get("of", {}).get(id(t)) for t in things) if k is not None for sl in book["groups"][k]["slots"]]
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
            "sleeves_around": around[:60],
            "none_within_match": _no_hole_near(per, holes),
            "note": notes[0] if notes else None, "holes": holes}


def _attach_surroundings(item: dict, elements: Sequence[dict], labels: Sequence[dict], ppi: float) -> None:
    """What stands around the spot, for the picture and for the words: the other concrete within ~10 ft (outlines) and the
    room names printed within ~16 ft on the architectural plan. Geometry only; no drawing is kept."""
    ents = [e for e in item.get("entries") or []]
    pts = [(e["x"], e["y"]) for e in ents if "x" in e] + [p_ for e in ents for p_ in (e.get("points") or [])]
    if not pts:
        return
    cx = sum(p_[0] for p_ in pts) / len(pts)
    cy = sum(p_[1] for p_ in pts) / len(pts)
    R = 120.0 * ppi
    own = (item.get("frame") or {}).get("polygon_a")
    ctx = []
    for e in elements:
        pa = e.get("polygon_a")
        if not pa or pa == own:
            continue
        xs_, ys_ = [q[0] for q in pa], [q[1] for q in pa]
        if min(xs_) <= cx + R and max(xs_) >= cx - R and min(ys_) <= cy + R and max(ys_) >= cy - R:
            ctx.append({"element": e.get("element"), "polygon": [[round(q[0], 1), round(q[1], 1)] for q in pa]})
    item["context"] = ctx[:10]
    near = sorted(({"text": l["text"], "x": l["x"], "y": l["y"], "d_ft": math.hypot(l["x"] - cx, l["y"] - cy) / ppi / 12.0}
                   for l in labels), key=lambda l: l["d_ft"])
    item["labels"] = ([l for l in near if l["d_ft"] <= 16.0 and not l["text"].startswith(("APT", "UNIT"))][:8]
                      + [l for l in near if l["text"].startswith(("APT", "UNIT")) and l["d_ft"] <= 40.0][:1])
    item["apts"] = [{"text": l["text"], "x": l["x"], "y": l["y"]} for l in near
                    if l["text"].startswith(("APT", "UNIT")) and l["d_ft"] <= 60.0][:8]
    item["centre_pt"] = [round(cx, 1), round(cy, 1)]


def _drawn_once(plan_floors: Sequence[str], prows: Sequence[dict], elements: Sequence[dict]) -> bool:
    """Is everything on this typical plan drawn once for all its floors? Not when a plumbing or framing sheet on it is for some of them
    only: then each floor is said by itself."""
    want = set(_tokens(plan_floors))
    if any(r.get("floors") and set(r["floors"]) != want for r in prows):
        return False
    by: Dict[Any, set] = defaultdict(set)
    for e in elements:
        if e.get("level") is not None and (e.get("attrs") or {}).get("drawn_as") != "below":
            by[str((e.get("s_sheet") or {}).get("page_id"))].add(str(e["level"]))
    return bool(want) and all(v >= want for v in by.values())


def check_concrete(structure: Sequence[dict], plumbing: Sequence[dict], sleeves: Sequence[dict],
                   pages: Iterable[dict], *, scales: Optional[Dict[str, float]] = None,
                   redraw: Sequence[dict] = (), facts: Optional[Dict[str, Any]] = None,
                   skips: Sequence[dict] = ()) -> Dict[str, Any]:
    """{"flags", "within_tolerance", "differences", "not_checked", "coverage", "refused_pairs"} for the concrete rows.
    `skips` are the shapes the structural reader could not read, per plan pair (unread_areas): every riser, sleeve and run is
    also tested against them, and a crossing is a "not checked" item, never a flag.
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
                "stack", f"{r.get('plumbing_sheet')} {r.get('tag_id') or 'tag unread'}", r.get("track"), C._level_of_row(r),
                C._sheet(r.get("a_sheet")), "the stack has no footprint on an architectural plan: "
                + str(r.get("placement_refused") or r.get("reason") or r.get("status")),
                plumbing_sheet=r.get("plumbing_sheet"), stack_status=r.get("status"), material=CONCRETE))
        elif rt == "pipe_segments" and r.get("segments") is None and r.get("curves") is None \
                and r.get("level") != C.BELOW_SLAB_LEVEL and not C._below_slab_text(r.get("placement_refused")):
            not_checked.append(C._not_checked(
                "pipes", f"{r.get('plumbing_sheet')} pipes", r.get("track"), C._level_of_row(r), C._sheet(r.get("a_sheet")),
                "the plumbing sheet's pipes are not placed on an architectural plan: "
                + str(r.get("placement_refused") or "no placement"), plumbing_sheet=r.get("plumbing_sheet"),
                material=CONCRETE))
    kinds_drawn: Dict[Any, set] = defaultdict(set)          # every kind of hole the set's sleeve drawings draw, on any floor
    for r in g["sleeves"]:
        if r.get("kind") == "round" and r.get("footprint_arch"):
            kinds_drawn[r.get("track")].add(str(r.get("system")))
    on_floor: Dict[Any, List[Tuple]] = defaultdict(list)
    for (t_, a_), rows_ in sl_by.items():
        ppi_ = _ppi(scales, a_)
        if ppi_:
            for f_ in {str(r.get("floor")) for r in rows_}:
                pipes_ = _pipe_groups(_risers(prow_by.get((t_, a_), []), ppi_, level_name(f_)), ppi_)
                on_floor[t_].append((pipes_, [h for h in _sleeve_things([r for r in rows_ if str(r.get("floor")) == f_]) if h.get("kind") == "round"], ppi_))
    other_sizes = {t_: plan_clash_match.sizes_for_other_things(fl_, kinds_drawn.get(t_) or ()) for t_, fl_ in on_floor.items()}
    unread_by, unread_sheets = unread_areas(skips)
    found: Dict[Tuple, dict] = {}
    keys = sorted(set(els) | set(prow_by) | set(sl_by) | set(unread_by), key=lambda k: (str(k[0]), str(k[1])))
    title_of = lambda k: next((C._sheet(q["a_sheet"]).get("sheet_title") for q in (els.get(k) or []) + (prow_by.get(k) or []) if q.get("a_sheet")), None) or (idx.get(str(k[1])) or {}).get("sheet_title")      # noqa: E731
    by_slab = plan_clash_beam_floor.Floors([(k[0], k[1], floors_of(title_of(k)), _ppi(scales, k[1])) for k in keys],
                                           lambda t_, a_, f_: _risers(prow_by.get((t_, a_), []), _ppi(scales, a_), level_name(f_)),
                                           lambda t_, a_, f_: [e for e in els.get((t_, a_)) or [] if e.get("level") is None or str(e.get("level")) in (level_name(f_), f_)])
    for key in keys:
        track, a_pid = key
        a_ref = None
        for src in (els.get(key) or []) + (prow_by.get(key) or []) + (sl_by.get(key) or []) + (unread_by.get(key) or []):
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
        plan_floors = floors if (len(floors) > 1 and all(f.isdigit() for f in floors)) else []
        all_risers = _risers(prow_by.get(key, []))
        all_pipes = [r for r in prow_by.get(key, []) if r.get("record_type") == "pipe_segments"]
        plan_words = C._K.typical_words(_tokens(floors))
        for fl in floors:
            # what is drawn for THIS floor: a typical plan may carry one plumbing or framing sheet per floor
            risers = _risers(prow_by.get(key, []), ppi, level_name(fl))
            pipe_rows = [r for r in all_pipes if C.on_floor(r, level_name(fl))]
            loose = _loose_uprights(pipe_rows, risers, plumbing, ppi)
            typical = plan_floors if _drawn_once(plan_floors, prow_by.get(key, []), real_els) else []
            # a floor reads the structural sheets when one is placed on its plan; only otherwise the redraw ON THAT
            # FLOOR'S OWN sleeve sheet (a typical plan has one redraw per floor, each from its own sheet)
            floor_real = [e for e in real_els if e.get("level") is None or str(e.get("level")) == level_name(fl)]
            elements = floor_real or [e for e in redraw_els if str(e.get("level")) == fl]
            using_redraw = bool(elements) and not floor_real
            in_struct: List[dict] = []
            passing = [r for r in risers if not proven_drop(r.get("row"))]        # a drop that is shown to end at its fixture needs no hole; what it is drawn in is said all the same (one that is only called a drop: lib.plan_drops_told)
            n0f, n0t = len(flags), len(tol_items)
            my_sleeves = _sleeve_things([r for r in sl_by.get(key, []) if str(r.get("floor")) == fl])
            sheet_in = sorted({str(t["sheet"]) for t in my_sleeves if t.get("sheet")})
            book = hole_book(passing, my_sleeves, [e["polygon_a"] for e in elements if e["element"] == "slab_opening"], ppi,
                             kinds_drawn.get(track), other_sizes.get(track),
                             [o for o in facts.get("holes_left_out") or [] if (o["track"], o["floor"], o["a_pid"]) == (track, str(fl), str(a_pid))],
                             (facts.get("hole_marks_unread") or {}).get(track) or ()) if my_sleeves else None
            ck: List[str] = []
            nc: List[str] = []
            cnt = {"risers": len(risers), "sleeves": sum(1 for t in my_sleeves if t.get("kind") == "round"),
                   "openings": sum(1 for t in my_sleeves if t.get("kind") != "round"), "columns": 0, "shear_walls": 0,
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
                # how closely the sheets behind these members were lined up, when that is in doubt
                ck.extend(sorted({(e.get("registration") or {}).get("lined_up") for e in elements} - {None}))
                if not cnt["beams"] and not any(e["element"] == "beam" for e in elements):
                    nc.append("no beam is placed on this plan: pipes through beams are not checked")
                if cnt["beams_below_not_used"]:
                    nc.append(f"{cnt['beams_below_not_used']} beams drawn below are not used: they belong to the slab beneath")
                if typical:
                    ck.append("typical plan: drawn once and counted for floors " + ", ".join(typical))
                elif plan_floors:
                    ck.append(f"{plan_words}, with the sheets of {C._K.level_words((level_name(fl),))}")
            if risers:
                ck.append(f"{len(risers)} design risers against the columns and walls at and below this level "
                          "and the beams at this level")
            else:
                nc.append("no design riser is placed on this plan" + (f" for {C._K.level_words((level_name(fl),))}" if all_risers else "")
                          + ": risers are not checked")
            if my_sleeves:
                ck.append(f"{len(my_sleeves)} sleeves and openings from the sleeve sheet ({', '.join(sheet_in) or 'this floor'}) "
                          "against the same")
            else:
                nc.append("no sleeve sheet is placed for this floor: sleeves are not checked, and no riser is compared with a sleeve")
            sideways = [r_ for r_ in pipe_rows if r_.get("segments") or r_.get("curves") or r_.get("runs")]
            here_ = lambda el_: any(e["element"] == el_ and (e.get("attrs") or {}).get("drawn_as") != "below" for e in elements)
            cnt["sideways_against"] = [w_ for w_, el_ in (("columns", "column"), ("walls", "shear_wall")) if sideways and here_(el_)]
            if sideways:
                ck.append("horizontal pipe runs against the columns and shear walls drawn at this level")
            elif pipe_rows:
                nc.append("no sideways pipe could be read on " + ", ".join(sorted({str(r_.get("plumbing_sheet")).replace(".00", "") for r_ in pipe_rows}))
                          + ": it draws none, or draws them in a way that was not read, so none was checked")
            else:
                nc.append("no horizontal pipe is placed on this plan" + (f" for {C._K.level_words((level_name(fl),))}" if all_pipes else "")
                          + ": runs are not checked")
            nc.append("pipe heights are not drawn: every flag is a plan-view flag")
            if any(r_.get("runs") for r_ in pipe_rows):
                nc.append("ceiling pipes hang under the slab above: the beams of the floor above, and how deep they are, are not checked against them")
            nc.append("ducts and sprinklers are not checked: they are on their own drawings, which are not read here")
            nc.append("rebar is not read")
            # ── the structure, drawn at or below ────────────────────────
            reach: Dict[int, float] = {}                       # of the risers and holes of this floor
            over_beams: set = set()
            in_beams = by_slab.for_beams(track, a_pid, fl, risers + loose, ppi) if cnt["beams"] else []      # (a beam hangs under the slab: what passes it)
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
                    e_box = [f_(q[a_] for q in e["polygon_a"]) for f_ in (min, max) for a_ in (0, 1)]
                    # vertical: risers, then sleeves
                    for source, things in (("riser", in_beams if elem == "beam" else risers + loose), ("sleeve", my_sleeves)):
                        keep, within = [], []
                        for t in things:
                            if id(t) not in reach:
                                reach[id(t)] = reach_of(t, ppi)
                            if out_of_reach(t, reach[id(t)], e_box):
                                continue
                            res = _pair_residual(t, e, s_view, ppi)
                            ent = vertical_entry(t, e["polygon_a"], ppi, res)
                            if ent is None:
                                continue
                            ent = dict(ent, **_thing_label(t), plumbing_sheet=t.get("plumbing_sheet") or t.get("sheet"),
                                       residual=res)
                            if source == "riser" and elem == "beam":
                                ent["measured"] = {k: ent[k] for k in ("within_tolerance", "tolerance_basis")}
                                ent = plan_clash_beam_floor.class_of(dict(ent, **({"from_below": True} if t.get("from_below") else {})), t.get("passes"))
                            if proven_drop(t.get("row")):
                                ent["called_drop"] = f"{t['row']['drop']['line']} on {_plain_sheet_no({'sheet_number': t.get('plumbing_sheet')})}"
                            ent["_thing"] = t
                            # only a pipe drawn in or on the concrete is told there; one that merely stands near it still needs its hole
                            if source == "riser" and not (ent.get("size_unread") and not ent.get("symbol_overlap_in") and not ent.get("centre_inside")):
                                in_struct.append(t)
                            if t.get("source") == "sleeve":
                                ent["printed_text"] = t.get("printed_text")
                                ent["system_note"] = t.get("system_note")
                            (within if ent["within_tolerance"] else keep).append(ent)
                        # a duct opening is not a pipe hole: each kind of thing is a place of its own
                        kinds_ = list(dict.fromkeys(p_["what"] for p_ in keep + within)) if source == "sleeve" else [None]
                        for part, out_list, tl, what_ in [([p_ for p_ in lst if w_ in (None, p_["what"])], o_, tl_, w_)
                                                          for w_ in kinds_ for lst, o_, tl_ in ((keep, flags, False), (within, tol_items, True))]:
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
                                                       C.basis_of(g["basis"], track, a_pid, level_name(fl))))
                            if what_ == "opening":           # beside pipe holes in the same member: an id of its own
                                out_list[-1]["flag_id"] = C._flag_id(out_list[-1]["flag_id"], "opening")
                            if source == "riser":
                                out_list[-1]["evidence"] = _riser_evidence(things_hit, my_sleeves, fl, ppi, facts, book)
                    # horizontal runs: only columns and shear walls at this level, and beams at this level
                    if drawn_as == "below" or not pipe_rows:
                        continue
                    for prow in pipe_rows:
                        if elem == "beam":       # it passes no slab, so it is in no beam of this floor: said, and the beams above it are NOT checked
                            if plan_clash_beam_floor.crosses(prow, e["polygon_a"]):
                                over_beams.add(_plain_sheet_no({"sheet_number": prow.get("plumbing_sheet")}))
                            continue
                        pieces = []
                        for kind_, i, ptsl, system in C._pieces(prow):
                            if not C.path_near_poly(ptsl, e["polygon_a"]) or C.path_poly_dist(ptsl, e["polygon_a"]) > 0:
                                continue
                            pieces.append({"piece": kind_, "index": i, "points": [[round(p[0], 2), round(p[1], 2)] for p in ptsl],
                                           "system": system or "unknown",
                                           "overlap_in": round(_in(C.penetration_depth(ptsl, e["polygon_a"]), ppi), 2)})
                        if not pieces:
                            continue
                        riser_ids = set()
                        riser_ids.update(id(p_) for p_ in pieces if p_["piece"] == "upright")          # whatever line touches it, it is no ceiling pipe
                        for comp in C.components([p_ for p_ in pieces if p_["piece"] != "upright"]):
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
                            deep_ = None
                            if keep:                       # only just deeper than the line-up error: the plumbing plan itself says it (lib.plan_clash_hung)
                                sure, deep_ = plan_clash_hung.stands(keep, res, prow, e["polygon_a"], ppi, facts.get("own_sheet"))
                                keep, tolp = (keep, tolp) if sure else ([], ps)
                            # ALL the pieces of the run at this member are ONE item, and its deepest true overlap says what it is: a dash of it that
                            # only just reaches the concrete is not a second place, and never a milder one
                            for part, out_list, tl in ((keep + tolp, flags, False),) if keep else ((tolp, tol_items, True),):
                                if not part:
                                    continue
                                ents = [dict(p_, what="pipe run", relation="drawn across it in plan", centre_inside=None,
                                             centre_depth_in=None, gap_in=None, size_confirmed=True,
                                             within=bool(keep) and any(p_ is q_ for q_ in tolp), plumbing_sheet=prow.get("plumbing_sheet")) for p_ in part]
                                it = _flag_item(KIND_H, e, ents, fl, typical, a_ref, track, "pipe",
                                                res, ppi, str(prow.get("plumbing_sheet")), note, drawn_as, tl,
                                                C.basis_of(g["basis"], track, a_pid, level_name(fl)))
                                it["system"] = system
                                if deep_ and not tl:
                                    it.update(own_sheet_in=round(deep_, 1), own_sheet=_sheet_plain(prow.get("plumbing_sheet")))
                                it["flag_id"] = C._flag_id(*(["tolerance"] if tl else []), "H", track, a_pid, fl, e.get("tag"),
                                                           round(_centre(e["polygon_a"])[0], 1), round(_centre(e["polygon_a"])[1], 1),
                                                           prow.get("plumbing_sheet"), system)
                                it["heights_note"] = ("pipe and beam heights are not drawn, so this says only that the pipe "
                                                      "crosses the beam in plan" if e["element"] == "beam" else None)
                                it["counts"] = {"pieces": len(ents), "runs": len(C.components([dict(x, points=x["points"]) for x in ents])),
                                                "risers": 0, "entries": len(ents)}
                                out_list.append(it)
            if over_beams:
                nc.append(plan_clash_beam_floor.over_words(over_beams))
            # ── design risers against sleeves: differences, never clashes ──
            if passing and my_sleeves:
                rd = riser_sleeve_differences(passing, my_sleeves, fl, typical, a_ref, track, ppi, in_structure=in_struct, book=book)
                for row_ in rd["groups"]:
                    _attach_surroundings(row_, elements, (facts.get("labels") or {}).get(str(a_pid)) or [], ppi)
                    row_.pop("context", None)
                    row_["dates"] = {"plumbing": sorted({d for r_ in risers if r_.get("plumbing_sheet") == row_["riser"]["plumbing_sheet"]
                                                         for d in ((facts.get("dates") or {}).get(str((r_.get("row") or {}).get("plumbing_page_id"))) or [])}),
                                     "sleeve": sorted({d for h_ in my_sleeves for d in (h_.get("revision_dates") or [])})}
                differences += [rd["summary"]] + rd["groups"]
            # ── concrete the reader could not read: what crosses it is not checked, by name ──
            areas = unread_by.get(key) or []
            for z, hit in unread_hits(areas, fl, list(risers) + my_sleeves, pipe_rows, elements, ppi):
                xs_, ys_ = [q[0] for q in z["shape"]], [q[1] for q in z["shape"]]
                at_ = ("ink " + _plain_sheet_no(z["s_sheet"]), " ".join(f"{v:.1f}" for v in (min(xs_), min(ys_), max(xs_), max(ys_)))) \
                    if z.get("ink") else (round((min(xs_) + max(xs_)) / 8), round((min(ys_) + max(ys_)) / 8))
                f = found.setdefault((track, a_pid, *at_), {"z": z, "floors": set(), "labels": set(), "marks": [], "runs": []})
                f["floors"].add(fl)
                f["labels"].add(hit["label"])
                f["marks"] += [m for m in hit["marks"] if m not in f["marks"]]
                if hit["run"] and hit["run"] not in f["runs"]:
                    f["runs"].append(hit["run"])
            here: Dict[str, int] = defaultdict(int)
            for z in areas:
                if level_name(fl) in z["levels"] and not (z.get("ring") or z.get("style") or z.get("ink")):
                    here[_plain_sheet_no(z["s_sheet"])] += 1
            for row_ in unread_sheets:
                if row_["track"] == track and row_["sheet"] in here:
                    nc.insert(0, unread_line(row_) + ": a pipe or sleeve crossing one is listed to check on site")
            for sk_ in skips or ():
                if sk_.get("marks_checked") is False and sk_.get("track") == track and _pid(sk_.get("a_sheet")) == a_pid \
                        and level_name(fl) in (sk_.get("levels") or []):
                    nc.append(f"{_plain_sheet_no(sk_.get('s_sheet'))}: {plan_member_marks.NOT_CROSS_CHECKED}")
                if sk_.get("beams_refused") and sk_.get("track") == track and _pid(sk_.get("a_sheet")) == a_pid and level_name(fl) in (sk_.get("levels") or []):
                    nc += plan_scheduled_beams.lines(sk_["beams_refused"], _plain_sheet_no(sk_.get("s_sheet")))
                if sk_.get("untied_marks") and sk_.get("track") == track and _pid(sk_.get("a_sheet")) == a_pid \
                        and level_name(fl) in (sk_.get("levels") or []):
                    for m_ in sk_["untied_marks"]:
                        nc.insert(0, f"{_plain_sheet_no(sk_.get('s_sheet'))}: {m_['kind']} {m_['mark']} could not be read")
                if sk_.get("note_symbols") and sk_.get("track") == track and _pid(sk_.get("a_sheet")) == a_pid \
                        and level_name(fl) in (sk_.get("levels") or []):
                    n_ = sk_["note_symbols"]
                    nc.append(f"{_plain_sheet_no(sk_.get('s_sheet'))}: {n_} note symbol{'s' if n_ != 1 else ''}, "
                              "not checked as concrete")
            styles: Dict[Tuple, int] = defaultdict(int)
            for z in areas:
                if z.get("style") and level_name(fl) in z["levels"]:
                    styles[(_plain_sheet_no(z["s_sheet"]), z["style"])] += 1
            for (sheet_, style_), n_ in sorted(styles.items()):
                nc.append(plan_fill_styles.line(sheet_, style_, n_))
            labels_here = (facts.get("labels") or {}).get(str(a_pid)) or []
            for it_ in flags[n0f:] + tol_items[n0t:]:
                _attach_surroundings(it_, elements, labels_here, ppi)
                if plan_floors and not typical:
                    it_["typical_plan"] = plan_words
            coverage.append(dict(_coverage_row(track, a_ref, fl, typical, ck, nc, cnt),
                                 page_ids=_pages_met(a_pid, elements, risers, sideways, my_sleeves)))
            if plan_floors and not typical:
                coverage[-1]["typical_plan"] = plan_words
    # a plan with nothing near any structure is simply absent from the flags
    for it in flags + tol_items:
        it["approval"] = opening_for(facts, it.get("track")).get("approval_note")
    # every unread area is listed with its place and picture, crossed or not
    for (track, a_pid), areas in unread_by.items():
        # a fill style gets ONE listed place per sheet, its areas tinted together, never one per area
        by_style: Dict[Tuple, List[dict]] = defaultdict(list)
        for z in areas:
            if z.get("style") and z["levels"]:
                by_style[(_plain_sheet_no(z["s_sheet"]), z["style"])].append(z)
        for (sheet_, style_), zs in sorted(by_style.items()):
            z = dict(zs[0], polys=[p for one in zs for p in one["polys"]])
            found[(track, a_pid, sheet_, style_)] = {
                "z": z, "floors": {floor_of_level(v) for v in z["levels"]}, "labels": set(), "marks": [], "runs": [], "n": len(zs)}
        for z in areas:
            if z.get("ring") or z.get("style") or z.get("ink") or not z["levels"]:      # (a thing no pipe crosses is no place to check)
                continue
            xs_, ys_ = [q[0] for q in z["shape"]], [q[1] for q in z["shape"]]
            f = found.setdefault((track, a_pid, round((min(xs_) + max(xs_)) / 8), round((min(ys_) + max(ys_)) / 8)),
                                 {"z": z, "floors": set(), "labels": set(), "marks": [], "runs": []})
            f["floors"].update(floor_of_level(v) for v in z["levels"])
    # structure differences (the sleeve sheet's redraw against the structural sheets)
    differences += structure_differences(g["structure"], scales, idx, facts.get("labels") or {})
    not_checked += style_notes(skips)
    not_checked += unread_items(found, facts.get("labels") or {}, scales, C.floors_words)
    return {"flags": flags, "within_tolerance": tol_items, "differences": differences, "not_checked": not_checked,
            "coverage": coverage, "gate": g, "unread_sheets": unread_sheets}


# ══════════════════════════════════════════════════════════════════════════
# 5. Drawing differences (never clashes)
# ══════════════════════════════════════════════════════════════════════════

def _dist(a: dict, b: dict) -> float:
    return math.hypot(a["footprint_arch"]["x"] - b["footprint_arch"]["x"], a["footprint_arch"]["y"] - b["footprint_arch"]["y"])


def _group_key(rz: dict) -> Tuple:
    r = rz.get("row") or {}
    return (rz.get("plumbing_sheet"), RT.number(rz.get("tag_id")) or tuple(r.get("tag_at") or ()) or id(rz))


#: under what riser_sleeve_differences counts a pipe whose slot is in this state
COUNTED_AS = {"matched": "matched", "taken": "taken", "away": "set_away_12_to_30", "other_size": "only_other_size", "none": "none_within_30",
              "not_drawn": "kind_never_drawn", "unread": "hole_kind_unread", "unread_away": "hole_kind_unread", "one_version": "one_version", "left_out": "hole_not_read", "opening": "in_opening", "too_few": "fewer_holes_than_pipes",
              "not_told": "kind_not_told"}


def riser_sleeve_differences(risers: Sequence[dict], sleeves: Sequence[dict], floor: str, typical: Sequence[str],
                             a_ref: dict, track: Any, ppi: float, *, in_structure: Sequence[dict] = (),
                             dates: Optional[Dict[str, Any]] = None, book: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Design risers against the holes of their kinds (plan_clash_match): DRAWING DIFFERENCES to settle, never clashes.
    {"summary": one row for the floor, "groups": one row per pipe group that lacks a hole, "counts": {...}}.

    Every drawn pipe is counted once: "matched" (a hole of its own, of a kind its tag names, within MATCH_IN), "taken" (the only holes
    that near serve other pipes), "set_away_12_to_30", "none_within_30", "hole_kind_unread", "in_opening" (it stands in a drawn opening),
    "kind_not_told". "in_structure" are some of the same pipes, counted beside. `line_up` is whether the pipes prove the shift of the
    two drawings (at PROOF_IN, against every other shift), which is not the same question as how many pipes have a hole.
    LISTED (`listed`): every group with at least one pipe that has no hole of its own near it, unless the group is in or against concrete (its
    own item says what the sleeve drawing has for it). Two more kinds of row are not places by themselves: a group whose kinds are not told
    (`untold`: it stands for this floor at the place other floors have there), and one that lacks only a kind the whole set never draws (said
    once for the set). Groups that stand together where the sleeve drawing has no hole at all share an `area`: one place, not one each.
    A hole with no pipe is not this check's: a floor has many fixture holes with no riser tag."""
    book = book or hole_book(risers, sleeves, (), ppi)
    in_ids = {id(x) for x in in_structure}
    name = COUNTED_AS
    counts = dict({"risers": len(risers), "groups": len(book["groups"]), "groups_matched": 0, "groups_in_structure": 0, "groups_listed": 0,
                   "in_structure": sum(1 for r in risers if id(r) in in_ids)}, **{v: 0 for v in name.values()})
    stand_in = any(k in plan_clash_match.STAND_IN and plan_clash_match.holes_for(k, book["drawn"]) == plan_clash_match.STAND_IN[k]
                   for r in risers for k in plan_clash_match._systems(r))
    listed: List[dict] = []
    not_told: List[List[Optional[str]]] = []                   # [tag, plumbing sheet, kind as printed] of every pipe whose hole could not be judged
    rnd = [h for h in sleeves if h.get("kind") == "round"]
    grid = plan_clash_match._Grid([(*plan_clash_match._xy(h), j) for j, h in enumerate(rnd)], SPOT_RADIUS_IN * ppi)
    fp = lambda t: [round(t["footprint_arch"]["x"], 1), round(t["footprint_arch"]["y"], 1), round(float(t["footprint_arch"].get("r") or 2.25), 2)]
    sheet_ = next((str(h.get("sheet_title") or h.get("sheet")) for h in rnd if h.get("sheet_title") or h.get("sheet")), None)
    for gk, rec in book["groups"].items():
        g, slots = rec["pipes"], rec["slots"]
        for sl in slots:
            counts[name[sl["state"]]] += 1
            if sl["state"] == "not_told":
                not_told.append([g[0].get("tag_id"), re.sub(r"\.00$", "", str(g[0].get("plumbing_sheet") or "")) or None, ", ".join(sl.get("kinds") or []) or None])
        counts["groups_matched"] += all(sl["state"] in ("matched", "opening") for sl in slots)
        missing = [sl for sl in slots if sl["state"] in NO_HOLE]
        in_concrete = any(id(rz) in in_ids for rz in g)
        counts["groups_in_structure"] += in_concrete
        never = [sl for sl in slots if sl["state"] == "not_drawn"]
        untold = not any(plan_clash_match._systems(rz) for rz in g) and any(sl["state"] != "opening" for sl in slots)
        if not never and (in_concrete or not (missing or untold)):
            continue
        is_place = bool(missing) and not in_concrete
        counts["groups_listed"] += is_place
        rz0 = g[0]
        tag = rz0.get("tag_id") or "a pipe group whose tag could not be read"
        sysnames = sorted({x for rz in g for x in plan_clash_match._systems(rz)})
        pts_ = [plan_clash_match._xy(rz) for rz in g]
        cx, cy = sum(p[0] for p in pts_) / len(pts_), sum(p[1] for p in pts_) / len(pts_)
        hw, hh = CROP_HALF_PT
        listed.append({
            "record_type": "clash_inconsistency", "emit_version": C.EMIT_VERSION, "kind": KIND_DIFF_SLEEVE,
            "label": "drawings differ: verify", "concrete": True, "difference": "no_sleeve", "track": track,
            "level": level_name(floor), "floor": floor, "typical_floors": list(typical), "a_sheet": a_ref,
            "listed": is_place, "in_concrete": in_concrete, "untold": untold and not in_concrete, "empty_in": rec.get("empty_in"),
            "group_key": repr(gk), "centre_pt": [round(cx, 1), round(cy, 1)], "systems": sysnames, "pipes": len(g), "slots": slots,
            "tag_id": rz0.get("tag_id"), "scale_pt_per_in": ppi, "entries": [{"x": p[0], "y": p[1]} for p in pts_],
            "nearest_in": min((sl["nearest_in"] for sl in missing if sl.get("nearest_in") is not None), default=None),
            "proven": bool(book["line_up"]["proven"]), "sleeve_sheet": sheet_,
            "crop": {"page_id": str((a_ref or {}).get("page_id")), "sheet": re.sub(r"\.00$", "", str((a_ref or {}).get("sheet_number") or "")),
                     "box": [round(cx - hw, 1), round(cy - hh, 1), round(cx + hw, 1), round(cy + hh, 1)], "member": [], "tint": [], "hits": [],
                     "runs": [], "marks": [fp(rz) for rz in g],
                     "holes": [fp(rnd[j]) for j in sorted(j for _d, j in grid.within(cx, cy, SPOT_RADIUS_IN * ppi))]},
            "flag_id": C._flag_id(KIND_DIFF_SLEEVE, track, (a_ref or {}).get("page_id"), floor, repr(gk), round(cx, 1), round(cy, 1)),
            **_no_hole_words(slots, len(g), sysnames, floor, rz0.get("plumbing_sheet")),
            "other_sizes": book.get("other_sizes") or {},
            "riser": {"tag_id": rz0.get("tag_id"), "x": cx, "y": cy, "circles": len(g), "plumbing_sheet": rz0.get("plumbing_sheet")},
            "frame": {"label": tag, "name": "design riser group"}, "plumbing": {"sheet_number": rz0.get("plumbing_sheet")}})
    _mark_empty_areas(listed, ppi)
    summ = {"record_type": "clash_inconsistency", "emit_version": C.EMIT_VERSION, "kind": KIND_DIFF_SLEEVE,
            "label": "drawings differ: verify", "concrete": True, "difference": "summary", "track": track,
            "level": level_name(floor), "floor": floor, "typical_floors": list(typical), "a_sheet": a_ref, "counts": counts,
            "not_told": not_told, "line_up": book["line_up"], "hot_water_on_water_holes": stand_in, "other_sizes": book.get("other_sizes") or {},
            "flag_id": C._flag_id(KIND_DIFF_SLEEVE, "summary", track, (a_ref or {}).get("page_id"), floor),
            "message": _summary_words(floor, counts),
            "detail": "Each hole is counted for one pipe only. Two drawings differ: nothing here is a clash",
            "frame": {"label": "pipes against sleeves", "name": "sleeve drawing"}, "plumbing": {"sheet_number": None}}
    return {"summary": summ, "groups": listed, "counts": counts}


def _no_hole_words(slots: Sequence[dict], n: int, systems: Sequence[str], floor: Any, sheet: Any) -> Dict[str, str]:
    kinds, s, missing = ", ".join(systems) or "kind not told", "s" if n != 1 else "", sum(1 for sl in slots if sl["state"] in NO_HOLE)
    return {"message": f"no hole for {missing} of {n} drawn pipe{s} ({kinds}) on {floor_words(floor)}",
            "detail": f"Plumbing drawing {sheet} draws {n} pipe{s} ({kinds}) at one spot. " + holes_words(slots) + " The hole may be missing, or the pipe may not go through this slab. Two drawings differ: settle it before the pour"}


def _summary_words(floor: Any, counts: Dict[str, int]) -> str:
    return f"{floor_words(floor)}: {counts['risers']} drawn pipes against the sleeve drawing: " + _count_sentence(counts)


def without_pipes(row: dict, gone: Sequence[int], slots_gone: Sequence[int]) -> Optional[dict]:
    """A stored place without a hole, without the pipes `gone` (of its entries) and what they needed (`slots_gone`), which need none after all; None when nothing of it is left."""
    slots, left = [s for i, s in enumerate(row["slots"]) if i not in slots_gone], [e for i, e in enumerate(row["entries"]) if i not in gone]
    never, missing = any(s["state"] == "not_drawn" for s in slots), any(s["state"] in NO_HOLE for s in slots)
    if not left or not never and (row.get("in_concrete") or not (missing or row.get("untold"))):
        return None
    systems = [k for k in row.get("systems") or () if any(k in (s.get("kinds") or (s.get("kind"),)) for s in slots)]
    crop = row.get("crop")
    if crop and len(crop.get("marks") or ()) == len(row["entries"]):
        crop = dict(crop, marks=[m for i, m in enumerate(crop["marks"]) if i not in gone])
    return dict(row, slots=slots, entries=left, pipes=len(left), systems=systems, listed=missing and not row.get("in_concrete"), **({"crop": crop} if crop else {}),
                nearest_in=min((s["nearest_in"] for s in slots if s["state"] in NO_HOLE and s.get("nearest_in") is not None), default=None),
                **_no_hole_words(slots, len(left), systems, row.get("floor"), (row.get("riser") or {}).get("plumbing_sheet")))


def recounted(summary: dict, states: Sequence[str], ended: Sequence[str] = ()) -> dict:
    """The stored counts of a floor without the pipes whose slots were in these states. `ended`: why each of those pipes needs no hole: a place that is gone from the list says so here."""
    c = dict(summary["counts"])
    for st in states:
        c["risers"] -= 1
        c[COUNTED_AS[st]] = max(0, c.get(COUNTED_AS[st], 0) - 1)
    return dict(summary, counts=c, message=_summary_words(summary.get("floor"), c), **({"drops_end": list(ended)} if ended else {}))


def _ended_plain(ended: Sequence[str]) -> str:
    n, words = len(ended), list(dict.fromkeys(ended))
    return (f" {n} more {'are' if n != 1 else 'is'} called a drop and need{'' if n != 1 else 's'} no hole, because {'they end' if n != 1 else 'it ends'} at {'their fixtures' if n != 1 else 'its fixture'} ("
            + "; ".join(words[:12]) + (f"; and {len(words) - 12} more" if len(words) > 12 else "") + ").") if n else ""


def _is_bare(slots: Sequence[dict]) -> bool:
    """No hole near for any pipe of the group (a kind the set never draws is said for the set, and does not make a group bare alone). A hole
    near whose kind could not be read may be theirs: then the group is not bare."""
    return any(sl["state"] == "none" for sl in slots) and all(sl["state"] in ("none", "not_drawn") and sl.get("unread_in") is None for sl in slots)


#: this many bare groups standing together with no hole between them are one empty part of the sleeve drawing, not one missing hole each
AREA_MIN = 3


def _mark_empty_areas(rows: Sequence[dict], ppi: float) -> None:
    """Sets `area` (a number on this floor) on the bare groups that stand together where the sleeve drawing has nothing at all: two groups are
    together when one stands nearer to the other than to any hole of any kind: then no hole lies between them. AREA_MIN of them make an area."""
    bare = [r for r in rows if r.get("listed") and _is_bare(r["slots"]) and r.get("empty_in") is not None]
    if len(bare) < AREA_MIN:
        return
    owner = {(n, k): n for n, r in enumerate(bare) for k in range(len(r["entries"]))}
    grid = plan_clash_match._Grid([(r["entries"][k]["x"] / ppi, r["entries"][k]["y"] / ppi, i) for i, ((n, k), r) in
                                   enumerate((nk, bare[nk[0]]) for nk in owner)], max(NEAR_MAX_IN, max(float(r["empty_in"]) for r in bare) / 8))
    of = [n for n, _k in owner]
    top = list(range(len(bare)))

    def root(i):
        while top[i] != i:
            top[i] = top[top[i]]
            i = top[i]
        return i
    for n, r in enumerate(bare):
        for e in r["entries"]:
            for d, i in grid.within(e["x"] / ppi, e["y"] / ppi, float(r["empty_in"])):
                if of[i] != n:
                    top[root(n)] = root(of[i])
    size: Dict[int, int] = defaultdict(int)
    for n in range(len(bare)):
        size[root(n)] += 1
    for n, r in enumerate(bare):
        if size[root(n)] >= AREA_MIN:
            r["area"] = root(n)


def other_sizes_words(other: Optional[Dict[str, List[float]]]) -> str:
    """Which holes were not counted for a pipe, and why. '' when all were."""
    word = {h: plan_clash_match.kind_word(k) for k, hs in plan_clash_match.RISER_TO_SLEEVE.items() for h in hs}
    bits = [f"{word.get(k, k)} holes of {_list_words([f'{d:g} in' for d in ds])}" for k, ds in sorted((other or {}).items()) if ds]
    if not bits:
        return ""
    return (_list_words(bits) + ": no drawn pipe of this set stands on a hole of that size, so they look like they are for toilets, tubs or other "
            "fixtures. They are named where one stands near a pipe, and never counted as its hole")


def _count_sentence(n: Dict[str, int]) -> str:
    """The counts of riser_sleeve_differences in words; every pipe is in exactly one of them."""
    bits = [f"{n.get('matched', 0)} have a hole of their own within {MATCH_IN:g} in, of a kind their tag names"]
    for k, w in (("taken", "have only holes near that serve other pipes"),
                 ("set_away_12_to_30", f"have the nearest one {MATCH_IN:g} to {NEAR_MAX_IN:g} in away"),
                 ("only_other_size", f"have only a hole within {NEAR_MAX_IN:g} in of a size that looks like it is for a tub, a toilet or another fixture"),
                 ("none_within_30", f"have none within {NEAR_MAX_IN:g} in"),
                 ("kind_never_drawn", "are of a kind for which no hole was read on any sleeve drawing of this set"),
                 ("in_opening", "stand in a drawn floor opening"),
                 ("hole_kind_unread", f"have a hole within {NEAR_MAX_IN:g} in whose kind could not be read"),
                 ("hole_not_read", f"have a mark of their colour within {NEAR_MAX_IN:g} in that could not be read as a hole"),
                 ("one_version", "have a hole that is not on every one of the sleeve drawings of their floor"),
                 ("fewer_holes_than_pipes", f"carry a tag that does not say what kind they are, and there are fewer pipe holes than pipes within {NEAR_MAX_IN:g} in"),
                 ("kind_not_told", "carry a tag that does not say which kind of hole they need, so their hole could not be judged")):
        if n.get(k):
            bits.append(f"{n[k]} {w}")
    return "; ".join(bits)


def structure_differences(structure: Sequence[dict], scales: Dict[str, float], idx: Dict[str, dict], labels: Optional[Dict[str, List[dict]]] = None) -> List[dict]:
    """Where the sleeve sheet's redraw and a structural sheet are BOTH placed on one plan: a column or a concrete wall the two draw differently.

    MEMBERS FIRST, ONE ROW EACH: a member on one sheet is paired with the member of the same kind it lies on, or that stands nearest within
    SAME_ELEMENT_IN when neither sheet has anything at the other's place; a pair is one row, whichever sheet it is seen from. What differs is a
    DISTANCE (how far the concrete of one reaches past the other's, in), so a small column and a long wall are held to the same measure, and it
    is compared with the line-up error of these two sheets: inside it the row is `within` (check on site), never an engineer's place. The union
    of the other sheet's concrete is what a member is measured against: a core drawn as six limbs or as two boxes is the same concrete. Dates
    are not compared here: the sleeve sheet's own revision date is on its row."""
    by: Dict[Tuple, Dict[str, List[dict]]] = defaultdict(lambda: {"real": [], "redraw": []})
    for r in structure:
        if r.get("element") not in SOLID or not r.get("polygon_a"):
            continue
        if (r.get("attrs") or {}).get("drawn_as") == "below":
            continue                      # a column drawn dashed from the floor beneath is not this floor's concrete
        by[_a_key(r)]["redraw" if (r.get("attrs") or {}).get("source") == REDRAW_SOURCE else "real"].append(r)
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    def poly(r):
        try:
            g = Polygon(r["polygon_a"])
            return g if g.is_valid else g.buffer(0)
        except Exception:
            return None

    def reach(g, other) -> float:
        """How far g's concrete stands out of the other sheet's (pt); inf with none there at all."""
        if other is None or not g.intersects(other):
            return math.inf
        out_ = g.difference(other)
        geoms = [q for q in getattr(out_, "geoms", [out_]) if q.geom_type == "Polygon" and q.area > 0]
        return max((Point(p).distance(other) for q in geoms for p in q.exterior.coords), default=0.0)

    out: List[dict] = []
    for key, d in by.items():
        ppi = _ppi(scales, key[1])
        if ppi is None or not d["real"] or not d["redraw"]:
            continue
        redrawn = sorted({str(r.get("level")) for r in d["redraw"]})
        for lv in redrawn:
            named = [r for r in d["real"] if r.get("level") is None or str(r["level"]) == level_name(lv)]
            if not named and len(redrawn) > 1:
                continue                      # no structural sheet of this floor stands on the typical plan: nothing to set against
            for elem in SOLID:
                S, L = (list({tuple(round(v) for v in g.bounds): (r, g) for r in rows for g in [poly(r)]         # one plan of three floors draws a member once
                              if r["element"] == elem and g is not None and g.area > 0}.values())
                        for rows in (named or d["real"], [r for r in d["redraw"] if str(r.get("level")) == lv]))
                uS, uL = (unary_union([g for _r, g in v]) if v else None for v in (S, L))
                err = _sheets_err_in(S, L, ppi)
                odd = [("structural sheet", r, g, reach(g, uL)) for r, g in S] + [("sleeve sheet", r, g, reach(g, uS)) for r, g in L]
                odd = [o for o in odd if o[3] / ppi > DRAWN_SMALLER_IN]
                used: set = set()

                def partner(n, o):
                    """The other sheet's member this one is: the one it shares most concrete with, else the nearest one that stands alone too."""
                    rest = [(m, q) for m, q in enumerate(odd) if m not in used and m != n and q[0] != o[0]]
                    on = [(o[2].intersection(q[2]).area, m) for m, q in rest if o[2].intersects(q[2])]
                    if on:
                        return max(on)[1]
                    if o[3] != math.inf:
                        return None
                    near = [(math.dist(_centre(o[1]["polygon_a"]), _centre(q[1]["polygon_a"])), m) for m, q in rest if q[3] == math.inf]
                    return min(near)[1] if near and min(near)[0] <= SAME_ELEMENT_IN * ppi else None
                for n, o in enumerate(odd):
                    if n in used:
                        continue
                    used.add(n)
                    m = partner(n, o)
                    pair = {o[0]: o}
                    if m is not None:
                        used.add(m)
                        pair[odd[m][0]] = odd[m]
                    else:                # the other sheet's member lies wholly in this one: the two are one member when each meets no other
                        mine, theirs, name = (S, L, "sleeve sheet") if o[0] == "structural sheet" else (L, S, "structural sheet")
                        on = [(r2, g2) for r2, g2 in theirs if g2.intersects(o[2])]
                        if len(on) == 1 and sum(g1.intersects(on[0][1]) for _r1, g1 in mine) == 1:
                            pair[name] = (name, *on[0], 0.0)
                    out.append(_member_difference(key, d, lv, elem, pair, uS, uL, err, ppi, labels))
    return _summarise_structure_differences(out)


def _sheets_err_in(S, L, ppi: float) -> float:
    """How far two sheets of one plan can seem apart by the way they are laid on it (real in): each one's largest measured residual."""
    from lib.plan_structure_vs_arch import REG_PT_PER_IN
    v = [max((float((r.get("registration") or {}).get("max_in") or 1.0) for r, _g in rows), default=0.0) for rows in (S, L)]
    return max(sum(v) * REG_PT_PER_IN / ppi, DRAWN_SMALLER_IN)


def _size_words(g, ppi: float) -> str:
    x0, y0, x1, y1 = g.bounds
    return f"{(x1 - x0) / ppi:.0f} x {(y1 - y0) / ppi:.0f} in"


def _member_difference(key, d, lv, elem, pair, uS, uL, err, ppi, labels) -> dict:
    """One member of two sheets and what differs: {"how": "missing" | "moved" | "size" | "partly", "off_in", "line_up_in", "within"}."""
    word = _STRUCT_WORD[elem]
    src = "structural sheet" if "structural sheet" in pair else "sleeve sheet"
    other = "sleeve sheet" if src == "structural sheet" else "structural sheet"
    _s, r, g, far = pair[src]
    c = _centre(r["polygon_a"])
    a_ref = C._sheet(d["real"][0].get("a_sheet"))
    #: a wall that turns a corner has no two sides to compare: it and a pair that is not one box against one box are measured by how far one reaches past the other
    both = other in pair and all(v[2].area >= 0.85 * v[2].envelope.area for v in pair.values())
    if other in pair and not both:
        src, other = (other, src) if far < pair[other][3] < math.inf else (src, other)
        _s, r, g, far = pair[src]
        pair = {src: pair[src]}
    off = far / ppi
    if both:
        h = pair[other][2]
        (x0, y0, x1, y1), (u0, v0, u1, v1) = g.bounds, h.bounds
        moved = math.hypot((x0 + x1 - u0 - u1) / 2, (y0 + y1 - v0 - v1) / 2) / ppi
        size = max(abs((x1 - x0) - (u1 - u0)), abs((y1 - y0) - (v1 - v0))) / ppi
        how = "size" if size > moved else "moved"
        off = max(moved, size)
        what = (f"about {_size_words(g, ppi)} on the {src} and {_size_words(h, ppi)} on the {other}" if how == "size" else f"{off:.1f} in apart on the {src} and the {other}")
    elif far == math.inf:
        how, off = "missing", None
        what = f"drawn on the {src}, and the {other} draws no {word} there: it does not cover it"
    else:
        how, what = "partly", f"drawn on the {src} up to {off:.1f} in past the concrete of the {other}"
    within = off is not None and off <= err
    item = {"record_type": "clash_inconsistency", "emit_version": C.EMIT_VERSION, "kind": KIND_DIFF_STRUCT, "label": "drawings differ: verify", "concrete": True,
            "track": key[0], "level": level_name(lv), "floor": lv, "typical_floors": [], "a_sheet": a_ref,
            "flag_id": C._flag_id(KIND_DIFF_STRUCT, key, lv, elem, src, round(c[0], 1), round(c[1], 1)),
            "message": f"{word} {what}",
            "detail": (f"a {word} about {_size_words(g, ppi)}, {what}. "
                       + ("" if off is None else f"The two sheets are laid on the plan to about {err:.1f} in, so this is " + ("no more than that error: check on site. " if within else "more than that error. "))
                       + "All the columns and walls of a sheet are compared together, so a wall drawn in several pieces on one and whole on the other is not a difference. "
                       "The two sheets may differ in date"),
            "centre": [round(c[0], 1), round(c[1], 1)], "dims": _size_words(g, ppi), "element": elem, "drawn_on": "both" if both else src, "scale_pt_per_in": ppi,
            "how": how, "off_in": None if off is None else round(off, 1), "line_up_in": round(err, 1), "within": within,
            "sizes": {k: _size_words(v[2], ppi) for k, v in pair.items()},
            "frame": {"label": _element_name(r), "name": _element_name(r)}, "plumbing": {"sheet_number": None}}
    near = dict(item, frame={"polygon_a": r["polygon_a"]}, entries=[{"x": c[0], "y": c[1]}])
    _attach_surroundings(near, [], (labels or {}).get(key[1]) or [], ppi)
    by = _sides_of(near)
    rooms = list(dict.fromkeys(([by["kind"].split()[0].lower()] if by.get("kind") else []) + [_said_once(b["text"]).lower() for b in by["by"]]))[:2]
    item["place"] = (f"by {_list_words(rooms)}" if rooms else f"about {c[0] / ppi / 12:.0f} ft across and {c[1] / ppi / 12:.0f} ft down from the top left corner of "
                     + re.sub(r"\.00$", "", str((a_ref or {}).get("sheet_number") or "the plan")))
    return item


def _summarise_structure_differences(items: List[dict]) -> List[dict]:
    """One line per MEMBER, not per floor: the same column or wall missing or short on several floors (same place within
    30 pt) is one row with its floors. The places stay in the row's `places`."""
    clusters: List[List[dict]] = []
    for it in items:
        for cl in clusters:
            f = cl[0]
            # the same member on another floor is on another PAGE, so the page is not compared; the TRACK is (the filed and post-C/O
            # sets are listed separately and the screen filters by track)
            if f["track"] == it["track"]:
                # the DIRECTION is part of the key: a column the structural sheet draws and the sleeve sheet does not, and one the sleeve sheet
                # draws and the structural sheet does not, are two things (a column moved between the sheets), never one line; the distance is
                # real inches (30 pt at 3/16 in = 1 ft), so the same two spots are the same distance apart at every drawing scale
                ppi_ = f.get("scale_pt_per_in") or it.get("scale_pt_per_in")
                d_ = math.hypot(f["centre"][0] - it["centre"][0], f["centre"][1] - it["centre"][1])
                if f["element"] == it["element"] and f.get("drawn_on") == it.get("drawn_on") and f.get("within") == it.get("within") \
                        and (d_ / ppi_ <= SAME_SPOT_IN if ppi_ else d_ <= 30):
                    cl.append(it)
                    break
        else:
            clusters.append([it])
    out = []
    for cl in clusters:
        first = max(cl, key=lambda x: x.get("off_in") or 0.0)
        fls = list(dict.fromkeys(str(x.get("floor")) for x in cl))
        out.append(dict(first, message=first["message"] + (f" ({floor_words_list(fls)})"),
                        floors=fls, places=[{"floor": x.get("floor"), "detail": x["detail"]} for x in cl],
                        flag_id=C._flag_id(KIND_DIFF_STRUCT, "member", first["track"], first["element"], round(first["centre"][0] / 30), round(first["centre"][1] / 30), first.get("drawn_on"))))
    return out


def floor_words_list(fls: Sequence[str]) -> str:
    from lib import plan_floor_order as FO
    return FO.words(fls)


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
            out.append("Check on site.")
        else:
            out.append(f"On {{floors}}, the plumbing drawing puts {pipes} inside {thing}.")
            if ev and ev.get("sleeves_on_floor", 1) == 0:
                out.append("There is no sleeve drawing for this floor to compare with, so this rests on the plumbing drawing alone.")
            elif ev and ev.get("none_within_match"):
                out.append("The sleeve drawing (the engineer's drawing of the holes through the floors) shows no hole there.")
            elif ev:
                out.append("The sleeve drawing shows a hole for one of these pipes nearby.")
            out.append("The two drawings do not agree, or the pipe is drawn in the wrong place. Ask the engineer which is right.")
            out.append("The plumbing notes say pipe positions are only approximate and can be adjusted in the field.")
        w = _where_words(flag)
        if w:
            out.append(w)
        return out
    what = "an opening for a duct" if all(e.get("what") == "opening" for e in ents) else "a pipe hole (a sleeve)"
    if within:
        out.append(f"On {{floors}}, the sleeve drawing puts {what} touching {thing} as drawn (a gap of less than an inch).")
        out.append("Check on site.")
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
    pad = 55.0 * ppi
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
            "context": [{"element": c_.get("element"), "polygon": [tr(px, py) for px, py in c_["polygon"]]} for c_ in (flag.get("context") or [])],
            "labels": [dict(zip(("x", "y"), tr(l_["x"], l_["y"])), text=l_["text"]) for l_ in (flag.get("labels") or [])
                       if x0 <= l_["x"] <= x1 and y0 <= l_["y"] <= y1],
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
        near = [x["nearest_sleeve_in"] for x in ev.get("per_pipe") or [] if x.get("nearest_sleeve_in") is not None]
        t += (f"the sleeve drawing {sl} ({_dates_text(ev.get('sleeve_dates') or [])}) does show a hole of one of these kinds "
              + (f"{min(near):.0f} in away" if near else "near them"))
    if ev.get("holes") and ev.get("sleeves_on_floor", 1):
        t += ". For the whole pipe group: " + holes_words(ev["holes"]).rstrip(".")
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
        from lib import plan_floor_order as FO
        where += ", typical floor: drawn once, counted for " + FO.listed(flag["typical_floors"])
    elif flag.get("typical_plan"):
        where += ", " + flag["typical_plan"]
    if kind == KIND_H:
        sysn = flag.get("system")
        parts = [f"{C.FLAG_LABEL}: " + (f"a {sysn} pipe" if sysn and sysn != "unknown" else "a pipe (the drawing does not say which kind)")
                 + f" is drawn across the {fr['name']}"]
    else:
        parts = [f"{C.FLAG_LABEL}: " + (f"{n} things are" if n != 1 else "1 thing is") + f" inside or touching the {fr['name']}"]
    unconfirmed = [e for e in ents if e["what"] != "pipe run" and not e.get("size_confirmed")]
    if unconfirmed:
        parts.append(SIZE_NOT_CONFIRMED)
    for e in ents:
        if e.get("size_disagreement"):
            parts.append(e["size_disagreement"])
            break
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


# ══════════════════════════════════════════════════════════════════════════
# 7. Places: one spot, one item (the reader's list)
# ══════════════════════════════════════════════════════════════════════════

PLACE_MERGE_PT = 60.0          # centres of the same group on two sheets differ by registration: a few points to a few tens
PLACE_MERGE_IN = 53.0          # the same distance in real inches (60 pt at 3/16 in = 1 ft); used whenever the sheet's scale is known
SAME_SPOT_IN = 27.0            # the same column or wall on another floor stands within this of its place here (30 pt at 3/16 in = 1 ft)
SAME_MEMBER_IN = 8.0           # two items on ONE floor are on the same member when their member outlines' centres are this close
RUN_END_IN = 12.5              # a run starts at its riser group: its end is this close to a riser circle (14 pt at 3/16 in = 1 ft)


def _real_dist(f: dict, g: dict, a, b) -> float:
    """Distance between two points of two items in REAL inches when either item's scale is known (display pt otherwise, in pt units kept
    comparable by the *_PT limits): the same two walls are the same distance apart at every drawing scale."""
    u, w = f.get("laid"), g.get("laid")
    if u and w and u[2] == w[2] and f.get("ppi") and g.get("ppi"):     # two sheets laid over each other: the distance in the building, not on the paper
        return math.hypot(*(a[k] / f["ppi"] + u[k] - b[k] / g["ppi"] - w[k] for k in (0, 1)))
    d = math.hypot(a[0] - b[0], a[1] - b[1])
    ppi = f.get("ppi") or g.get("ppi")
    return d / ppi if ppi else d * (PLACE_MERGE_IN / PLACE_MERGE_PT)


def _same_member(f: dict, g: dict, limit_in: float = SAME_MEMBER_IN) -> bool:
    """The two items stand on one structural member: their member outlines' centres coincide (or neither item names one)."""
    a, b = f.get("member_c"), g.get("member_c")
    if not a or not b:
        return True
    return _real_dist(f, g, a, b) <= limit_in
_THING = {"shear_wall": "a concrete wall", "column": "a concrete column", "beam": "a concrete beam"}


def _floor_rank(f: Any) -> float:
    from lib import plan_floor_order as FO
    return FO.rank(f)


def _geo_of(it: dict) -> dict:
    fr = it.get("frame") or {}
    ents = [e for e in it.get("entries") or []]
    what = sorted({str(e.get("what")) for e in ents if e.get("what") not in (None, "pipe run")})
    kinds = sorted({str(x) for x in ((it.get("evidence") or {}).get("per_pipe") and
                                     [s_ for pp in it["evidence"]["per_pipe"] for s_ in (pp.get("systems") or [])]) or []})
    src = "run" if any(e.get("points") for e in ents) and not any("x" in e for e in ents) else \
        ("sleeve" if it.get("source") == "sleeve" else "riser")
    return {"source": src, "element": fr.get("element"), "whats": what, "c": it.get("centre_pt"), "n": len(ents),
            "kinds": kinds, "systems": plan_clash_hung.systems(ents), "run_pts": [p_ for e in ents for p_ in (e.get("points") or [])[:1] + (e.get("points") or [])[-1:]],
            "riser_pts": [(e["x"], e["y"]) for e in ents if "x" in e], "labels": it.get("labels") or [],
            "sleeve_sizes": sorted({str(e.get("size") or e.get("printed_text") or "") for e in ents if e.get("what") == "sleeve"} - {""}),
            "tag": fr.get("label"), "tags": sorted({str(e["tag"]) for e in ents if e.get("what") == "riser" and e.get("tag")}), "sides": _sides_of(it), "ppi": it.get("scale_pt_per_in"), "laid": it.get("laid"),
            "measures": [{k: e.get(k) for k in ("what", "overlap_in", "centre_depth_in", "gap_in", "symbol_overlap_in", "centre_gap_in", "line_in", "within", "size_unread", "usual_size_in", "site_why", "called_drop", "goes_on")}
                         for e in ents],
            "member_c": _centre(fr["polygon_a"]) if fr.get("polygon_a") else None}


# ── what stands on either side of a member (words for the place line) ────────────────────────────────────────
SIDE_REACH_FT = 16.0           # a printed room name this near a member (to its outline) is named as beside it
# An apartment letter is NOT printed. Naming one needs proof that the "APT #" label is in the same room as the room named, or in a room
# open to it without a wall between; this module holds room NAMES (text points), not room outlines, so the proof is not available and a
# wrong letter is worse than none. Rooms and their SF figures only. (The nearest-label rule below stays for the day room outlines arrive.)
NAME_APARTMENTS = False
APT_LABEL_PT = 80.0            # an "APT # 4M" printed this close to a room's own name is printed IN that room
# A wall is called a stair or an elevator wall only when that room's printed name is within KIND_REACH_FT of its outline. A corridor is
# never used to name a wall (a corridor name is printed within reach of half the walls on a floor and says nothing about this one).
# 14 ft is read from Baily: the stair wall (item 1) has its STAIRS name 13.0 ft away, a shaft wall whose stair is NOT beside it 14.6 ft.
KIND_REACH_FT = 14.0
_WALL_KINDS = ((re.compile(r"STAIR"), "stair wall"), (re.compile(r"ELEV"), "elevator wall"))
# only the room an apartment prints its "APT #" in (its living room, kitchen or studio): a bedroom or a bathroom is NOT named for an
# apartment from a label printed somewhere else (a door, not a distance, says whose it is)
_APT_ROOM_RE = re.compile(r"KITCHEN|LIVING|STUDIO")


def pretty_room(text: str) -> str:
    from lib.plan_sleeves import ROOM_WORDS
    keep = [w for w in str(text or "").upper().split() if w in ROOM_WORDS or w in ("ROOM", "RM") or re.fullmatch(r"\d+\s?SF", w)]
    t = " ".join(keep or str(text or "").upper().split()[:1]).title()
    t = re.sub(r"(\d+)\s*Sf\b", r"\1 SF", t)
    return t.replace("Living Kitchen", "Living room and kitchen")


def _sides_of(it: dict) -> dict:
    """The words for where a member stands, from the printed room names near its outline: {"kind": "stair wall" | ... | None,
    "by": [{"text", "apt"}]}. An apartment is named ONLY for a room that has its "APT #" printed in it (within APT_LABEL_PT of the
    room's own name, and no other APT label as near): the nearest APT label across a corridor or a wall is never taken. Nothing
    is invented: with no room name near, `by` is empty."""
    poly = (it.get("frame") or {}).get("polygon_a")
    ppi = it.get("scale_pt_per_in")
    labs = [l for l in (it.get("labels") or []) if not str(l.get("text", "")).startswith(("APT", "UNIT"))]
    if not poly or not ppi or not labs:
        return {"kind": None, "by": []}
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)

    def dist(l):
        return math.hypot(max(x0 - l["x"], 0.0, l["x"] - x1), max(y0 - l["y"], 0.0, l["y"] - y1)) / ppi / 12.0
    # a printed "LIVING RM / KITCHEN" is read as two labels on one line: the second word is not another room
    labs = [l for l in labs if not any(o is not l and abs(o["y"] - l["y"]) <= 3 and 0 < l["x"] - o["x"] <= 70 for o in labs)]
    ranked = [l for l in sorted(labs, key=dist) if dist(l) <= SIDE_REACH_FT]
    kind, used = None, None
    for rx, name in _WALL_KINDS:
        hit = next((l for l in ranked if rx.search(str(l["text"]).upper()) and dist(l) <= KIND_REACH_FT), None)
        if hit:
            kind, used = name, hit
            break
    apts = it.get("apts") or []
    by = []
    for l in ranked:
        if l is used or (kind and any(rx.search(str(l["text"]).upper()) for rx, nm in _WALL_KINDS if nm == kind)):
            continue
        apt = None
        if NAME_APARTMENTS and _APT_ROOM_RE.search(str(l["text"]).upper()):
            near = [a_ for a_ in apts if math.hypot(a_["x"] - l["x"], a_["y"] - l["y"]) <= APT_LABEL_PT]
            if len(near) == 1:
                apt = near[0]["text"].split()[-1]
        entry = {"text": pretty_room(l["text"]), "apt": apt}
        if any(b_["text"] == entry["text"] or b_["text"].lower().split()[:1] == entry["text"].lower().split()[:1] for b_ in by):
            continue                                  # the same room named twice ("Living Room", "Living room and kitchen")
        by.append(entry)
        if len(by) == 3:
            break
    return {"kind": kind, "by": by}


def build_crop(it: dict) -> Optional[dict]:
    """Where to cut the real architectural plan for the picture, in the plan's own points: the sheet's page id, the box, the member's
    outline, the concrete round it (to tint), and the circles to mark. The picture itself is made from the project's own drawing when it is
    asked for; nothing of the drawing is stored here."""
    fr = it.get("frame") or {}
    poly = fr.get("polygon_a")
    pid = (it.get("a_sheet") or {}).get("page_id")
    ents = [e for e in it.get("entries") or [] if "x" in e]
    runs = [e["points"] for e in it.get("entries") or [] if e.get("points")]
    if not poly or not pid or not (ents or runs):
        return None
    pts = [(e["x"], e["y"]) for e in ents] + [p_ for r in runs for p_ in r]
    cx = sum(p_[0] for p_ in pts) / len(pts)
    cy = sum(p_[1] for p_ in pts) / len(pts)
    hw, hh = CROP_HALF_PT
    box = [round(cx - hw, 1), round(cy - hh, 1), round(cx + hw, 1), round(cy + hh, 1)]
    tint = [[[round(q[0], 1), round(q[1], 1)] for q in c_["polygon"]] for c_ in (it.get("context") or [])
            if c_.get("element") in TINTED and c_.get("polygon") and any(box[0] <= q[0] <= box[2] and box[1] <= q[1] <= box[3] for q in c_["polygon"])]
    return {"page_id": str(pid), "sheet": re.sub(r"\.00$", "", str((it.get("a_sheet") or {}).get("sheet_number") or "")),
            "box": box, "member": [[round(q[0], 1), round(q[1], 1)] for q in poly], "tint": tint[:12],
            # a ring is marked where it is; an opening is outlined as drawn (its centre alone says nothing about where its edge is)
            "marks": [[round(e["x"], 1), round(e["y"], 1), round(float(e.get("r_pt") or 2.25), 2)] for e in ents if not e.get("polygon")],
            "hits": [e["polygon"] for e in ents if e.get("polygon")],
            "runs": [[[round(q[0], 1), round(q[1], 1)] for q in r] for r in runs]}


CROP_HALF_PT = (190.0, 140.0)


def clamp_box(box: Sequence[float], width: float, height: float) -> List[float]:
    """The part of the box that lies on the page: the region lib.plan_page.PlanPage.render really cuts (it clamps each side)."""
    return [max(float(box[0]), 0.0), max(float(box[1]), 0.0), min(float(box[2]), float(width)), min(float(box[3]), float(height))]


#: ONE MEANING FOR EACH COLOUR, over all the pictures of a list: red is always the structural plan, orange always the architect's, yellow what could not
#: be read, pink the pipe, the hole or the thing at issue, blue a pipe drawn sideways or a width, green the holes of the sleeve drawing
STRUCTURAL_RED, ARCHITECT_ORANGE, UNREAD_YELLOW = (214, 40, 40), (255, 140, 0), (240, 215, 0)


def tint_of(crop: dict) -> str:
    """Whose concrete the picture tints: "architect", "structure", or "unread" for an area no drawing says the meaning of."""
    return str(crop.get("tint_of") or ("structure" if "member" in crop else "architect"))


def crop_key(project_id: str, item_id: str, crop: dict) -> tuple:
    """The cache key of one rendered crop: the project, the item and a fingerprint of the WHOLE crop (page, box, outlines, marks, tints). A
    rerun that moves one outline but leaves the item id and the box where they were is a different key, never the old picture."""
    import hashlib
    import json
    h = hashlib.sha1(json.dumps(crop, sort_keys=True, default=str).encode("utf-8")).hexdigest()
    return (str(project_id), str(item_id), h)


def render_crop(page, crop: dict, dpi: float):
    """The picture of a crop: the page cut to the box CLAMPED to the page, with the overlay drawn in that same box's coordinates (a
    box that starts off the page would otherwise shift every outline and ring). None when no part of the box lies on the page."""
    box = clamp_box(crop["box"], page.width, page.height)
    if box[2] - box[0] < 1.0 or box[3] - box[1] < 1.0:
        return None
    img = page.render(tuple(box), dpi)
    return draw_crop(img, dict(crop, box=box), dpi)


#: all that says how a sheet is laid on the architect's (lib.plan_align.to_sheet_point): its size against his is `scale` or `ratio` (lib.plan_lineup.scale_of)
LAY = ("dx", "dy", "scale", "ratio", "rotation")
#: a stored outline carried back to its own sheet lands this near (pt) where the sheet draws it, or the sheet is not shown
LANDS_PT = 1.0


def _lands(a: Sequence, s: Sequence, lay: dict) -> bool:
    from lib.plan_align import to_sheet_point
    return bool(a) and len(a) == len(s) and all(math.dist(to_sheet_point(float(p[0]), float(p[1]), lay), q[:2]) <= LANDS_PT for p, q in zip(a, s))


def engineers_sheet(crop: dict, rows: Sequence[dict]) -> Optional[dict]:
    """Where the structural plan of a picture's place lies: {"page_id", "sheet", and how the sheet is laid on the architect's}, from the stored
    structural rows of that architect's page. A place where the two plans are compared is shown on both, each as it is drawn: one plan with the
    other's outline laid over it cannot be compared by eye. None when nothing of the structural plan is in the picture, when its sheet is not
    known, when two sheets could be it, or when its place on the architect's plan is not proven."""
    if tint_of(crop) == "unread" or not (crop.get("member") or crop.get("members") or crop.get("plans")):
        return None
    named = str((crop.get("plans") or [""])[0]).split(",")[0].strip()
    found = {}
    for r in rows:
        s, on = r.get("s_sheet") or {}, r.get("registration") or {}
        if str((r.get("a_sheet") or {}).get("page_id")) != str(crop.get("page_id")) or not s.get("page_id") or on.get("usable") is not True \
                or on.get("dx") is None or on.get("dy") is None or named and _sheet_plain(s.get("sheet_number")) != named:
            continue
        lay = {k: on[k] for k in LAY if on.get(k) is not None}
        if not _lands(r.get("polygon_a") or [], r.get("polygon_s") or [], lay):
            continue
        found.setdefault((str(s["page_id"]), repr(sorted(lay.items()))), {"page_id": str(s["page_id"]), "sheet": _sheet_plain(s.get("sheet_number")), **lay})
    return next(iter(found.values())) if len(found) == 1 else None


def size_against(on: dict) -> float:
    """How many of the architect's points one point of the sheet is."""
    from lib.plan_lineup import scale_of
    return scale_of(on)


def drawn_on(crop: dict) -> Optional[dict]:
    """The same place on the structural sheet the thing is drawn on, as a crop of that sheet, or None."""
    from lib.plan_align import to_sheet_point
    on = crop.get("drawn_on")
    if not on:
        return None
    to = lambda q: list(to_sheet_point(float(q[0]), float(q[1]), on))      # noqa: E731
    b = crop["box"]
    P = [to(q) for q in ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]))]
    k = math.dist(P[0], P[1]) / max(math.dist((b[0], b[1]), (b[2], b[1])), 1e-9)
    if crop.get("tint_of") != "unread":                       # two plans compared: the structural one with its own outline
        mems = ([crop["member"]] if crop.get("member") else []) + list(crop.get("members") or [])
        both = {"members": [[to(q) for q in m] for m in mems], "tint": [] if mems else [[to(q) for q in p] for p in crop.get("tint") or []]}
    else:
        both = {}
    return {"page_id": on["page_id"], "sheet": on["sheet"], "tint_of": crop.get("tint_of"), "member": [], "hits": [],
            "box": [min(q[0] for q in P), min(q[1] for q in P), max(q[0] for q in P), max(q[1] for q in P)],
            "tint": [[to(q) for q in p] for p in crop.get("tint") or []], "runs": [[to(q) for q in r] for r in crop.get("runs") or []],
            "marks": [[*to(m), *[float(v) * k for v in m[2:]]] for m in crop.get("marks") or []], **both}


def one_picture(tiles: Sequence[Tuple[Any, str]]):
    """Pictures one under the other (side by side is too small on a phone), each with the sheet it is cut from over it."""
    from PIL import Image, ImageDraw, ImageFont
    w = max(t.width for t, _s in tiles)
    size = max(16, w // 40)
    try:
        font = ImageFont.load_default(size)
    except TypeError:                                    # an older Pillow has one size
        font = ImageFont.load_default()
    bar = int(size * 1.7)
    out = Image.new("RGB", (w, sum(t.height + bar for t, _s in tiles)), (255, 255, 255))
    y = 0
    for t, said in tiles:
        ImageDraw.Draw(out).text((8, y + size * 0.3), said, fill=(20, 20, 20), font=font)
        out.paste(t.convert("RGB"), (0, y + bar))
        y += bar + t.height
    return out


def what_it_is_about(crop: dict) -> Optional[List[float]]:
    """[x0, y0, x1, y1] of all the picture marks at its place, as shares of the picture (0 to 1), or None. The concrete round it (tint) is not
    the thing where an outline or a ring says what is."""
    x0, y0, x1, y1 = (float(v) for v in crop["box"])
    pts = [q for m in ([crop["member"]] if crop.get("member") else []) + list(crop.get("members") or []) + list(crop.get("hits") or []) for q in m]
    pts += [q for m in crop.get("marks") or [] for q in ((m[0] - m[2], m[1] - m[2]), (m[0] + m[2], m[1] + m[2]))]
    pts = pts or [q for p in crop.get("tint") or [] for q in p]
    if not pts or x1 <= x0 or y1 <= y0:
        return None
    xs, ys = [min(max((float(q[0]) - x0) / (x1 - x0), 0.0), 1.0) for q in pts], [min(max((float(q[1]) - y0) / (y1 - y0), 0.0), 1.0) for q in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


#: the place has to fit in this share of its half of a pair, or the pair is not cut down
PAIR_FILLS = 0.8


def pair_picture(tiles: Sequence[Tuple[Any, str]], abouts: Sequence[Optional[Sequence[float]]]):
    """Two plans of one place in the room of ONE picture, so that a phone shows them and the answers together: each cut to the half round the
    place, side by side, or one over the other when the place is wide. `abouts`: where the place is in each (what_it_is_about of its own crop: a
    sheet drawn the other way up has it at the other end). None when it does not fit in a half, or the two are not of one shape."""
    from PIL import Image, ImageDraw, ImageFont
    (a, _sa), (b, _sb) = tiles
    if len(abouts) != 2 or not all(abouts) or abs(a.width - b.width) > 0.03 * a.width or abs(a.height - b.height) > 0.03 * a.height:
        return None
    w, h = min(a.width, b.width), min(a.height, b.height)
    if max(q[2] - q[0] for q in abouts) <= PAIR_FILLS / 2:
        tw, th, beside = w // 2, h, True
    elif max(q[3] - q[1] for q in abouts) <= PAIR_FILLS / 2:
        tw, th, beside = w, h // 2, False
    else:
        return None
    gap = max(4, w // 120)
    size, d = max(12, w // 24), ImageDraw.Draw(a)
    while True:                                          # the names are as large as both of them fit
        try:
            font = ImageFont.load_default(size)
        except TypeError:                                # an older Pillow has one size
            font = ImageFont.load_default()
            break
        if size <= 12 or max(d.textlength(s, font=font) for _t, s in tiles) <= tw - 12:
            break
        size -= 1
    bar = int(size * 1.6)
    out = Image.new("RGB", (w + gap, th + bar) if beside else (w, 2 * (th + bar)), (120, 120, 120))
    for n, (t, said) in enumerate(tiles):
        px, py = (n * (tw + gap), 0) if beside else (0, n * (th + bar))
        q = abouts[n]
        x = int(min(max((q[0] + q[2]) / 2 * w - tw / 2, 0), w - tw))
        y = int(min(max((q[1] + q[3]) / 2 * h - th / 2, 0), h - th))
        out.paste((255, 255, 255), (px, py, px + tw, py + bar + th))
        ImageDraw.Draw(out).text((px + 6, py + size * 0.25), said, fill=(20, 20, 20), font=font)
        out.paste(t.convert("RGB").crop((x, y, x + tw, y + th)), (px, py + bar))
    return out


#: a drawn piece shorter than this share of the picture is lost on a phone: it gets a ring round it, of at least RING_SHARE of the picture (radius)
SEEN_SHARE, RING_SHARE = 0.09, 0.045


def small_pieces(crop: dict) -> List[List[float]]:
    """[[x, y, r]] (plan points): a ring round every pipe or opening the picture draws too small to find. Pieces that stand together are one
    thing to look at (a pipe is drawn as many short lines), and a marked circle has a ring already. A size is what is seen inside the picture,
    never what its edge cut off."""
    x0, y0, x1, y1 = (float(v) for v in crop["box"])
    side = min(x1 - x0, y1 - y0)
    boxes: List[List[float]] = []
    for pts in list(crop.get("runs") or []) + list(crop.get("hits") or []):
        inside = [(min(max(float(q[0]), x0), x1), min(max(float(q[1]), y0), y1)) for q in pts]
        if not inside:
            continue
        new = [min(q[0] for q in inside), min(q[1] for q in inside), max(q[0] for q in inside), max(q[1] for q in inside)]
        gap = SEEN_SHARE * side / 4
        while True:
            near = [k for k in boxes if k[0] - gap <= new[2] and new[0] <= k[2] + gap and k[1] - gap <= new[3] and new[1] <= k[3] + gap]
            if not near:
                break
            boxes = [k for k in boxes if not any(k is n for n in near)]
            new = [min(new[0], *(k[0] for k in near)), min(new[1], *(k[1] for k in near)), max(new[2], *(k[2] for k in near)), max(new[3], *(k[3] for k in near))]
        boxes.append(new)
    out = []
    for a, b, c, d in boxes:
        far, mid = math.hypot(c - a, d - b), ((a + c) / 2, (b + d) / 2)
        r = max(RING_SHARE * side, 0.75 * far)
        if far < SEEN_SHARE * side and not any(math.dist(mid, m[:2]) <= r for m in crop.get("marks") or []):
            out.append([*mid, r])
    return out


def picture_words(crop: Optional[dict]) -> Optional[str]:
    n = len(small_pieces(crop)) if crop and crop.get("box") else 0
    return None if not n else ("The pink ring is" if n == 1 else "The pink rings are") + " drawn round the place because the pipe or opening itself is very small in the picture."


def picture_key(it: dict) -> Optional[str]:
    """What each colour of a place's picture is, in words for the line under it: a mark nobody names is a guess for the reader. Only the
    colours that are in the picture are named; a check that says it itself ("In the picture") is quoted."""
    crop = it.get("crop") or {}
    own = next((str(d.get("value")) for d in it.get("detail") or [] if d.get("label") == "In the picture"), None)
    ring = picture_words(crop)
    if own:
        own = own[:1].upper() + own[1:].rstrip(". ") + "."
        return f"{own} {ring}" if ring else own
    kind, about = str(it.get("kind") or ""), str(it.get("title") or it.get("what") or "").lower()
    out = []
    if not kind:                                                   # an area the app could not read
        if crop.get("tint") or crop.get("member"):
            out.append("Yellow: the area the app could not read")
        if crop.get("marks"):
            out.append("Pink rings: the pipes or holes drawn at it")
        if crop.get("runs"):
            out.append("Blue: the pipes drawn across it")
    else:
        thing = next((w for w in ("wall", "beam", "column", "door", "stair") if re.search(rf"\b{w}s?\b", about)), None)
        steel = "steel" in kind or "steel" in about
        body = ("steel " if steel else "concrete ") + (thing if thing in ("wall", "beam", "column") else "member" if steel else "column or wall")
        if crop.get("member") or crop.get("members"):
            out.append(f"Red outline: the {body} of the structural plan")
        if crop.get("tint"):
            out.append("Orange: concrete of the architect's plan" if tint_of(crop) == "architect" else "Light red: concrete of the structural plan")
        pipes = re.search(r"\bpipes?\b(?! hole)", about)
        holes = not pipes and ("hole" in about or "sleeve" in about)
        if crop.get("marks"):
            out.append(("Pink ring" if len(crop["marks"]) == 1 else "Pink rings") + ": the " + (("circle" if "circle" in about else "hole" if holes else "pipe") + ("" if len(crop["marks"]) == 1 else "s")))
            told = re.match(r"(\d+) pipes?\b", about)
            if told and int(told.group(1)) > len(crop["marks"]):      # the others are drawn on the other plumbing sheet
                out[-1] += f" that this drawing shows ({len(crop['marks'])} of {told.group(1)})"
        if crop.get("hits"):
            what = "the bathtub" if "bathtub" in about else "the door" if "door" in about and kind == "pipes_in_open_floor" else "the window or door" if kind == "steel_openings" \
                else "the opening" if "opening" in about or "opening" in kind else "the thing it meets"
            out.append(f"Pink outline: {what}")
        if crop.get("holes"):
            out.append("Green: the holes of the sleeve drawing")
        if crop.get("runs"):
            out.append("Blue line: the clear width that is left" if kind == "exit_width" else f"Blue: {it.get('runs_are') or 'the pipes drawn sideways'}")
    said = ". ".join(out) + "." if out else ""
    return " ".join(x for x in (said, ring) if x) or None


def draw_crop(img, crop: dict, dpi: float):
    """The cut of the plan with the concrete tinted in the colour of the plan that draws it (tint_of), the member outlined (red), the pipes or holes ringed (magenta) and any ceiling
    pipe drawn as a blue line. `img` is the rendered box (RGB PIL image); returns an RGB image. Never raises on a short geometry."""
    from PIL import Image, ImageDraw
    sc = dpi / 72.0
    x0, y0 = crop["box"][0], crop["box"][1]

    def px(q):
        return ((q[0] - x0) * sc, (q[1] - y0) * sc)
    base = img.convert("RGBA")
    lay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for poly in crop.get("tint") or []:
        if len(poly) >= 3:
            d.polygon([px(q) for q in poly], fill={"architect": (*ARCHITECT_ORANGE, 90), "unread": (*UNREAD_YELLOW, 110)}.get(tint_of(crop), (*STRUCTURAL_RED, 55)))
    mems = [m_ for m_ in ([crop["member"]] if crop.get("member") else []) + list(crop.get("members") or []) if len(m_) >= 3]
    if crop.get("member"):
        for m_ in mems[:1]:
            d.polygon([px(q) for q in m_], fill=(*UNREAD_YELLOW, 110) if tint_of(crop) == "unread" else (*STRUCTURAL_RED, 70))
    out = Image.alpha_composite(base, lay)
    d = ImageDraw.Draw(out)
    if crop.get("plans"):                              # two plans of one thing: the other plan's outline is drawn too, and each is named
        for poly in crop.get("tint") or []:
            if len(poly) >= 3:
                pts_ = [px(q) for q in poly]
                d.line(pts_ + [pts_[0]], fill=(225, 110, 0, 255), width=max(3, int(sc * 1.6)))
    for m_ in mems:
        pts_ = [px(q) for q in m_]
        d.line(pts_ + [pts_[0]], fill=(214, 40, 40, 255), width=max(3, int(sc * 1.6)))
    for h_ in crop.get("hits") or []:
        if len(h_) >= 3:
            pts_ = [px(q) for q in h_]
            d.line(pts_ + [pts_[0]], fill=(230, 0, 230, 255), width=max(2, int(sc * 1.2)))
    for r in crop.get("runs") or []:
        if len(r) >= 2:
            d.line([px(q) for q in r], fill=(20, 90, 220, 255), width=max(3, int(sc * 1.6)))
    for m in crop.get("holes") or []:                  # the holes of another drawing, laid on this one: green
        cx, cy = px(m)
        rr = max(float(m[2]) * sc, 4.0)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(0, 140, 60, 255), width=max(2, int(sc)))
    for m in crop.get("marks") or []:
        cx, cy = px(m)
        rr = max(float(m[2]) * sc * 1.6, 7.0)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(230, 0, 230, 255), width=max(3, int(sc * 1.5)))
    for x, y, r in small_pieces(crop):
        cx, cy = px((x, y))
        rr = r * sc
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(230, 0, 230, 255), width=max(3, int(sc * 1.5)))
    if crop.get("plans") and not crop.get("drawn_on"):   # (shown beside the structural plan, each picture has its plan's name over it)
        _name_plans(d, crop["plans"], sc)
    return out.convert("RGB")


def _name_plans(d, plans: Sequence[str], sc: float) -> None:
    """In the corner of the picture: the red outline and the orange one, each with the plan that draws it."""
    from PIL import ImageFont
    size = max(11, int(6.5 * sc))
    try:
        font = ImageFont.load_default(size)
    except TypeError:                                  # an older Pillow has one size only
        font = ImageFont.load_default()
    rows = list(zip([(214, 40, 40, 255), (225, 110, 0, 255)], [str(p) for p in plans]))
    wide = max(d.textlength(t, font=font) for _c, t in rows)
    d.rectangle([0, 0, wide + 3.2 * size, (1.5 * len(rows) + 0.5) * size], fill=(255, 255, 255, 255), outline=(120, 120, 120, 255))
    for n, (colour, text) in enumerate(rows):
        y = (0.4 + 1.5 * n) * size
        d.rectangle([0.6 * size, y + 0.15 * size, 1.9 * size, y + 1.05 * size], outline=colour, width=max(2, size // 6))
        d.text((2.5 * size, y), text, fill=(20, 20, 20, 255), font=font)


def _list_words(xs: Sequence[str]) -> str:
    xs = [x for x in xs if x]
    return xs[0] if len(xs) == 1 else (", ".join(xs[:-1]) + " and " + xs[-1] if xs else "")


_PLURAL = {"pipe hole (sleeve)": "pipe holes (sleeves)", "opening for a duct": "openings for a duct", "duct opening": "duct openings"}


def _count_words(lo: int, hi: int, noun: str) -> str:
    pl = _PLURAL.get(noun, noun + "s")
    return f"{lo} {noun}" if lo == hi == 1 else (f"{lo} {pl}" if lo == hi else f"{lo} to {hi} {pl}")


SITE_TAIL = "Measure before drilling or pouring."


def site_sentence(members: Sequence[dict]) -> str:
    """The first sentence of a 'check on site' item, built from the measured numbers of its members (never a fixed figure): how far the
    drawn shape overlaps the concrete (a sleeve, opening or run), how deep a riser circle's middle stands inside its face, or how far from
    the concrete it is drawn when it does not reach it. A wording that says "less than an inch" while the overlap is 1.8 in is the defect
    this prevents: the number in the sentence IS the number on the entry, to one decimal."""
    ents = [e for m in members for e in (m.get("entries") or (m.get("_geo") or {}).get("measures") or []) if isinstance(e, dict)]
    told = list(dict.fromkeys(e["site_why"] for e in ents if e.get("site_why")))
    if told:                                                 # nobody knows whether these pass the slab: no number is said of them, only of the others
        rest = [e for e in ents if not e.get("site_why")]
        return " ".join(told + [site_sentence([{"entries": rest, "residual_in": line_up_error(members)}]) if rest else SITE_TAIL])
    ov = max((float(e.get("overlap_in") or 0) for e in ents), default=0.0)
    dp = max((float(e.get("centre_depth_in") or 0) for e in ents if e.get("what") == "riser"), default=0.0)
    deep = max(ov, dp)
    if deep >= 0.05:
        what = "overlapping the concrete" if ov >= dp else "with the middle of the circle inside the concrete"
        err = line_up_error(members)
        if err is not None and ov >= dp and round(deep, 1) > round(err, 1):
            return f"Drawn {what} by up to {deep:.1f} in, which is {plan_clash_hung.NOT_CLEAR.format(err)}. {SITE_TAIL}"
        return (f"Drawn {what} by up to {deep:.1f} in, which is within the drawing's own placement error{f' ({err:.1f} in)' if err is not None else ''}. {SITE_TAIL}")
    touching, away, sym = gap_summary(ents)
    line = max((float(e["line_in"]) for e in ents if e.get("line_in") is not None), default=None)
    if any(e.get("size_unread") for e in ents):
        return size_unread_words([e for e in ents if e.get("size_unread")], line_up_error(members)) + " " + SITE_TAIL
    if away is not None:
        if touching:
            return (f"Drawn touching the concrete in some places and about {away:.1f} in from it at the nearest of the others, which is "
                    f"closer than the drawing can place it. {SITE_TAIL}")
        return f"Drawn about {away:.1f} in from the concrete, which is closer than the drawing can place it. {SITE_TAIL}"
    if sym is not None and sym >= 0.05:
        cg = [float(e["centre_gap_in"]) for e in ents if e.get("centre_gap_in") is not None]
        return (f"Drawn with the middle of the circle {min(cg):.1f} in outside the concrete and the drawn circle reaching up to {sym:.1f} in into it "
                f"(a pipe symbol, not the pipe). {SITE_TAIL}" if cg else
                f"Drawn with the pipe circle reaching up to {sym:.1f} in into the concrete (a pipe symbol, not the pipe). {SITE_TAIL}")
    return ("Drawn touching the concrete" + (f": any gap between them is less than the thickness of a drawn line ({line:.1f} in at this scale)" if line else "")
            + f". {SITE_TAIL}")


def size_unread_words(ents: Sequence[dict], err: Optional[float]) -> str:
    """"The middle of the pipe is drawn 2.1 in from the concrete and its size could not be read: a 6 in pipe there would reach into it." """
    gaps = sorted(float(e["centre_gap_in"]) for e in ents if e.get("centre_gap_in") is not None)
    size = max((float(e.get("usual_size_in") or 0) for e in ents), default=0.0) or LARGEST_OTHER
    near = gaps[0] if gaps else 0.0
    one = len(gaps) <= 1
    sure = near < PIPE_OD_IN[size] / 2.0
    return (f"The middle of the {'pipe is' if one else 'nearest pipe is'} drawn {near:.1f} in from the concrete and its size could not be read. {'An' if size in (8, 11, 18) else 'A'} {size:g} in pipe there would "
            + ("reach into the concrete." if sure else f"reach into the concrete when the drawings are off by their line-up error{f' ({err:.1f} in)' if err else ''}."))


def line_up_error(members: Sequence[dict]) -> Optional[float]:
    """The line-up error (in) of the two drawings at these members: the largest, None when none is known."""
    return max((float(m["residual_in"]) for m in members if m.get("residual_in") is not None), default=None)


def engineer_numbers(members: Sequence[dict], noun: str) -> str:
    """"Up to 7.7 in into the column on floor 3; the two drawings line up within 2.0 in there. On floors 9 and 10 it is up to 0.1 in, within that error (1.9 in): check
    on site there." Only the floors whose OWN overlap is more than their line-up error are the engineer's; the two numbers always stand together."""
    by: Dict[str, List[dict]] = defaultdict(list)
    for m in members:
        by[str(m.get("floor"))].append(m)
    sure = {f: [m for m in ms if m["status"] != "within_tolerance"] for f, ms in by.items()}
    up = sorted((f for f, ms in sure.items() if ms), key=_floor_rank)
    less = sorted((f for f in by if f not in up), key=_floor_rank)
    ents = lambda ms: [e for m in ms for e in (m.get("_geo") or {}).get("measures") or []]
    top = [m for f in up for m in sure[f]]
    deep, err = _deepest(ents(top)), line_up_error(top)
    out = []
    on = f" on {C.floors_words(up)}" if less else ""
    if deep >= 0.05:
        mid = _by_middle(ents(top)) and max(_circles(ents(sure[f])) for f in up)      # one pipe on two floors is one pipe
        out.append((f"The middle of the {'pipe' if mid == 1 else 'deepest pipe'} is drawn {deep:.1f} in inside the {noun}{on}" if mid else f"Up to {deep:.1f} in into the {noun}{on}") + (f"; the two drawings line up within {err:.1f} in" if err is not None else "") + ".")
    if less:
        low = [m for f in less for m in by[f]]
        d, e2 = _deepest(ents(low)), line_up_error(low)
        out.append(f"On {C.floors_words(less)} " + (f"it is up to {d:.1f} in, within the line-up error{f' ({e2:.1f} in)' if e2 is not None else ''}" if d >= 0.05 else "it only touches as drawn") + ": check on site there.")
    return " ".join(out)


def _touch_words(ents: Sequence[dict], noun: str) -> str:
    """"touching the wall, any gap being less than the thickness of a drawn line (0.9 in at this scale)" or "about 0.3 in from the wall": from the measured entries."""
    touching, away, _sym = gap_summary(ents)
    if away is not None:
        return f"{'touching, or about ' if touching else 'about '}{away:.1f} in from the {noun}"
    line = max((float(e["line_in"]) for e in ents if e.get("line_in") is not None), default=None)
    return f"touching the {noun}" + (f", any gap being less than the thickness of a drawn line ({line:.1f} in at this scale)" if line else "")


def _deepest(ents: Sequence[dict]) -> float:
    """How far (in) the worst of these is drawn into the concrete: 0 when none is."""
    return max((max(float(e.get("overlap_in") or 0), float(e.get("centre_depth_in") or 0)) for e in ents), default=0.0)


def _by_middle(ents: Sequence[dict]) -> int:
    """How many circles there are when the worst depth is that of a circle's middle (a pipe whose size could not be read reaches farther than that), else 0."""
    d = _deepest(ents)
    middle = max((float(e.get("centre_depth_in") or 0) for e in ents), default=0.0) >= d - 1e-9 and max((float(e.get("overlap_in") or 0) for e in ents), default=0.0) < d
    return _circles(ents) if d and middle else 0


def _circles(ents: Sequence[dict]) -> int:
    return sum(1 for e in ents if e.get("what") == "riser" or e.get("centre_depth_in")) or 1


def _up_to(ents: Sequence[dict]) -> str:
    d = _deepest(ents)
    return f", up to {d:.1f} in into it" if d >= 0.05 else ""


def _into_words(ents: Sequence[dict], noun: str) -> str:
    """"up to 2.0 in into the beam" when it is drawn into it at all; else how it touches (`_touch_words`)."""
    d = _deepest(ents)
    return f"up to {d:.1f} in into the {noun}" if d >= 0.05 else _touch_words(ents, noun)


def gap_summary(ents: Sequence[dict]) -> Tuple[int, Optional[float], Optional[float]]:
    """(how many entries touch, the SMALLEST gap of those that stand off, the largest circle-symbol overlap) from entry measures. The smallest
    gap, never the largest: a place's closest approach is the number that matters on site."""
    gaps = [float(e["gap_in"]) for e in ents if e.get("gap_in") is not None and not e.get("overlap_in") and not e.get("centre_depth_in")]
    touching = sum(1 for g in gaps if g < 0.05)
    away = [g for g in gaps if g >= 0.05]
    syms = [float(e["symbol_overlap_in"]) for e in ents if e.get("symbol_overlap_in")]
    return touching, (min(away) if away else None), (max(syms) if syms else None)


def _noun_of(element: Any) -> str:
    return {"shear_wall": "wall", "column": "column", "beam": "beam"}.get(element, "concrete")


def side_phrase(sd: Optional[dict], noun: str) -> str:
    """"Stair wall, by Bedroom 117 SF and Corridor" - what the printed room names say stands beside the member."""
    sd = sd or {}
    kind = sd.get("kind") or ""
    lead = (kind if kind and noun.lower() == "wall" else noun).capitalize()          # only a wall is "the stair wall": a column stands BY the stair
    parts = [b["text"] + (f" of apartment {b['apt']}" if b.get("apt") else "") for b in sd.get("by") or []]
    if kind and noun.lower() != "wall":
        near = "the " + kind.replace(" wall", "")
        parts = [near] + [p for p in parts if p.lower() not in (near[4:], near[4:] + "s")]
    if not parts:
        return f"{lead}; no {'other ' if kind else ''}room name is printed within {SIDE_REACH_FT:.0f} ft of it"
    return f"{lead}, by {_list_words(parts)}"


def _by_number(place: str, near: Optional[dict]) -> str:
    """"Column 14, by the stair"; "Stair wall, by Corridor, about 5 ft from column 14": the number printed at the column is what a person looks for."""
    from lib import plan_clash_marks as MK
    if not near:
        return place
    if near.get("own"):
        return re.sub(r"^Column\b", f"Column {near['tag']}", place) if place.startswith("Column") else place
    return f"{place}, {MK.words(near)}"


def _by_mark(place: str, marks: Sequence[Optional[str]]) -> str:
    """"Wall SW1, by Bath": the mark printed at the wall, when every floor of the place prints that one or none."""
    got = {m for m in marks if m}
    return re.sub(r"^((?:[A-Z][a-z]+ )?[Ww]all)\b", lambda m: f"{m.group(1)} {next(iter(got))}", place) if len(got) == 1 else place


def _signature(sd: Optional[dict]) -> Tuple:
    sd = sd or {}
    return (sd.get("kind"), tuple(sorted(re.sub(r"\s*\d+ SF", "", b["text"]) for b in sd.get("by") or [])))


def _typical_first(members: Sequence[dict]) -> List[dict]:
    """The members of the typical floors (2 and up) first, lowest first: the ground floor and the roof name rooms that
    belong to those floors only (a lobby), so they speak for a place that runs through the building last."""
    ranked = sorted(members, key=lambda m: _floor_rank(m.get("floor")))
    typ = [m for m in ranked if str(m.get("floor")).isdigit() and int(m["floor"]) >= 2]
    return typ + [m for m in ranked if m not in typ]


#: along one wall, a pipe this near another (in) stands at the same place of it
ONE_PLACE_IN = 36.0


def _near_on_member(f: dict, g: dict) -> bool:
    """Two items of ONE member at one place of it: anywhere at a column or a beam's crossing, within ONE_PLACE_IN of each other along a wall."""
    if not f.get("member_c") or not g.get("member_c"):
        return False                                       # neither says which member it is: nothing shows that it is one
    if f["element"] == "column":
        return True
    P, Q = [list(x["riser_pts"]) + list(x["run_pts"]) for x in (f, g)]
    if not P or not Q:
        return bool(f["c"] and g["c"]) and _real_dist(f, g, f["c"], g["c"]) <= ONE_PLACE_IN

    def span(v):
        return min(q[0] for q in v), min(q[1] for q in v), max(q[0] for q in v), max(q[1] for q in v)
    u, w = span(P), span(Q)
    return _real_dist(f, g, (0.0, 0.0), (max(u[0] - w[2], w[0] - u[2], 0.0), max(u[1] - w[3], w[1] - u[3], 0.0))) <= ONE_PLACE_IN


def _one_member_once(clusters: List[List[dict]]) -> List[List[dict]]:
    """Clusters of ONE member at one place of it, on a floor they share, are one place whatever is drawn there (a pipe that goes up, a pipe hung under
    the ceiling, of one drawing or two): the worst status leads (`_one_place`). Holes of the sleeve drawing stay a place of their own here."""
    out: List[List[dict]] = []
    for cl in clusters:
        home = None
        if cl[0]["_geo"]["source"] != "sleeve":
            for o in out:
                if o[0]["_geo"]["source"] == "sleeve" or o[0]["_geo"]["element"] != cl[0]["_geo"]["element"] or o[0].get("track") != cl[0].get("track"):
                    continue
                # along a wall a pipe group and a pipe group are two things to settle; at one column they are one, and so is a run beside either
                if o[0]["_geo"]["element"] != "column" and any(a["_geo"]["source"] != "run" for a in o) and any(b["_geo"]["source"] != "run" for b in cl):
                    continue
                if any(str(a.get("floor")) == str(b.get("floor")) and a["_geo"].get("member_c") and _same_member(a["_geo"], b["_geo"]) and _near_on_member(a["_geo"], b["_geo"])
                       for a in o for b in cl):
                    home = o
                    break
        if home is None:
            out.append(list(cl))
        else:
            home.extend(cl)
    return out


def merge_places(items: List[dict], floors_words) -> List[dict]:
    """Concrete items of the same place (same structural member in plan, same group, within PLACE_MERGE_PT) over all
    floors become ONE item; per-floor facts go to `per_floor`. Any floor a flag makes the item a flag; the detail says which
    floors are less certain. A ceiling run that starts at the same circles belongs to that item."""
    keep, conc = [], []
    for it in items:
        (conc if it.get("_geo") else keep).append(it)
    clusters: List[List[dict]] = []
    for it in sorted(conc, key=lambda i: (i["_geo"]["source"] == "run", i["status"] == "within_tolerance", _floor_rank(i.get("floor")))):
        g = it["_geo"]
        home = None
        for cl in clusters:
            f = cl[0]["_geo"]
            # a place is ONE member seen on several floors: a cluster that already has an item on this floor holds a different member
            # (two risers or two runs on one floor are two things, whatever the distance between them); only a ceiling run joining its
            # own riser group below is allowed on the group's floor
            same_floor = any(str(m.get("floor")) == str(it.get("floor")) for m in cl)
            if same_floor and not (g["source"] == "run" and f["source"] != "run"):
                continue
            if f["source"] == "run" or g["source"] == "run":
                # a run joins a riser group only on a floor the group has: with the same result there, or when the run is the milder one
                # (a run that only touches, at the end of a riser that is flagged on that floor, is a line of the flagged item and is never
                # listed as fine on its own); a flagged run beside a riser that is within tolerance stays its own item
                if g["source"] == "run" and f["source"] != "run" and f["element"] == g["element"] and cl[0].get("track") == it.get("track") \
                        and any(str(m.get("floor")) == str(it.get("floor"))
                                and ((m["status"] == "within_tolerance") == (it["status"] == "within_tolerance")
                                     or (it["status"] == "within_tolerance" and m["status"] != "within_tolerance"))
                                for m in cl if m["_geo"]["source"] != "run") \
                        and _same_member(f, g) \
                        and any(_real_dist(f, g, a, p_) <= RUN_END_IN for a in f["riser_pts"] for p_ in g["run_pts"]):
                    cl.append(it); home = cl; break
                if g["source"] == "run" and f["source"] == "run" and f["element"] == g["element"] and f["c"] and g["c"] \
                        and _real_dist(f, g, f["c"], g["c"]) <= PLACE_MERGE_IN and _same_member(f, g, PLACE_MERGE_IN) and cl[0].get("track") == it.get("track"):
                    cl.append(it); home = cl; break
                continue
            if (f["source"], f["element"], tuple(f["whats"]), cl[0].get("track")) == (g["source"], g["element"], tuple(g["whats"]), it.get("track")) \
                    and f["c"] and g["c"] and _real_dist(f, g, f["c"], g["c"]) <= PLACE_MERGE_IN and _same_member(f, g, PLACE_MERGE_IN):
                cl.append(it); home = cl; break
        if home is None:
            clusters.append([it])
    out = list(keep)
    for cl, also in _one_thing_once(_one_member_once(clusters)):
        it = _one_place(cl, floors_words)
        if also:
            it["detail"].append({"label": "Also", "value": also})
            it["note"] += " Also: " + also
        out.append(it)
    return out


def _one_thing_once(clusters: List[List[dict]]) -> List[Tuple[List[dict], str]]:
    """[(cluster, "what else its things stand in")]: a hole (or a pipe) that stands in two members is ONE thing to settle. It stays in
    the worst place it has (an engineer's before a site check, the deeper before the shallower); the other place loses it, and is gone
    when it has nothing else. What it lost is said in the place that keeps it."""
    def things(m):
        g = m["_geo"]
        return [(g["source"], w.get("what"), str(m.get("track")), str(m.get("floor")), round(p[0]), round(p[1]))
                for w, p in zip(g.get("measures") or [], g["riser_pts"])] if len(g.get("measures") or []) == len(g["riser_pts"]) else []

    def deep(w):
        return max(float(w.get("overlap_in") or 0), float(w.get("centre_depth_in") or 0))
    order = sorted(range(len(clusters)), key=lambda i: (
        not any(m["status"] != "within_tolerance" for m in clusters[i]),
        -max((deep(w) for m in clusters[i] for w in m["_geo"].get("measures") or []), default=0.0), i))
    owner: Dict[Tuple, int] = {}
    also: Dict[int, List[str]] = defaultdict(list)
    left: Dict[int, List[dict]] = {}
    for i in order:
        kept = []
        for m in clusters[i]:
            ks = things(m)
            lost = [n for n, k in enumerate(ks) if owner.get(k, i) != i]
            for n, k in enumerate(ks):
                owner.setdefault(k, i)
            if not lost:
                kept.append(m)
                continue
            g = m["_geo"]
            for n in lost:
                d = deep(g["measures"][n])
                w = f"{'drawn ' + format(d, '.1f') + ' in into' if d >= 0.05 else 'drawn against'} {_THING.get(g['element'], 'concrete')}"
                also[owner[ks[n]]].append((w, str(m.get("floor")), g["source"]))
            stay = [n for n in range(len(ks)) if n not in lost]
            if stay:
                pick = lambda xs: [xs[n] for n in stay]
                g2 = dict(g, measures=pick(g["measures"]), riser_pts=pick(g["riser_pts"]), n=len(stay))
                m2 = dict(m, _geo=g2)
                pts = {(round(p[0], 1), round(p[1], 1)) for p in g2["riser_pts"]}
                if m.get("crop"):
                    m2["crop"] = dict(m["crop"], marks=[q for q in m["crop"].get("marks") or [] if (q[0], q[1]) in pts])
                if m2["_geo"].get("measures"):
                    kept.append(m2)
        left[i] = kept
    out = []
    for i, cl in enumerate(clusters):
        if not left[i]:
            continue
        words: Dict[str, List[str]] = {}
        src = None
        for w, fl, src_ in also.get(i) or []:
            src = src_
            k = re.sub(r"\d+\.\d", "{}", w)
            words.setdefault(k, []).append((w, fl))
        bits = []
        for k, v in words.items():
            deeps = sorted({float(x) for w, _f in v for x in re.findall(r"\d+\.\d", w)})
            w = k.replace("{}", f"{deeps[0]:.1f}" if len(deeps) == 1 else f"{deeps[0]:.1f} to {deeps[-1]:.1f}") if deeps else k
            bits.append(w + " on " + C.floors_words(sorted({f for _w, f in v}, key=_floor_rank)))
        out.append((left[i], (("The same hole is also " if src == "sleeve" else "The same pipe is also ") + "; and ".join(bits) + ".") if bits else ""))
    return out


_SYS_WORD = (("gas", "gas"), ("water", "water"), ("sanitary", "drain"), ("vent", "vent"), ("storm", "storm"))


def pipes_title_words(kinds: Sequence[str]) -> str:
    """"Gas and water pipes": the kinds of one riser group in plain words, gas always named."""
    ks = [str(k).lower() for k in kinds]
    words = [w for key, w in _SYS_WORD if any(key in k for k in ks)]
    if any(not any(key in k for key, _w in _SYS_WORD) for k in ks):
        words.append("other")
    if not words or words == ["other"]:
        return "Pipes"
    return (_list_words([words[0].capitalize()] + words[1:]) if len(words) > 1 else words[0].capitalize()) + " pipes"


def _floor_name(f: str) -> str:
    f = str(f)
    if f == "roof":
        return "the roof"
    if f.isdigit():
        from lib import plan_floor_order as FO
        return "the " + FO.nth(f)
    from lib import plan_floor_order as FO
    return FO.one(f)


def _pipe_count_words(base: Sequence[dict]) -> Tuple[str, str]:
    """("3 pipes (2 on the 1st floor)", the sentence for the floors that draw more): the count most floors draw, the fewer
    ones in brackets, the extra ones for More detail."""
    counts = {str(m.get("floor")): m["_geo"]["n"] for m in base}
    freq: Dict[int, int] = {}
    for n in counts.values():
        freq[n] = freq.get(n, 0) + 1
    main = max(freq, key=lambda n: (freq[n], -n))
    fewer = sorted((f for f, n in counts.items() if n < main), key=_floor_rank)
    more = sorted((f for f, n in counts.items() if n > main), key=_floor_rank)
    w = f"{main} pipe" + ("" if main == 1 else "s")
    if fewer:
        by_n: Dict[int, List[str]] = {}
        for f in fewer:
            by_n.setdefault(counts[f], []).append(f)
        w += " (" + "; ".join(f"only {n} on {C.floors_words(sorted(fs, key=_floor_rank))}" for n, fs in by_n.items()) + ")"
    extra = ""
    if more:
        extra = (f"On {_list_words([_floor_name(f) for f in more])}, {_list_words([str(counts[f]) for f in more])} circles are drawn "
                 f"where the other floors draw {main}; the drawing does not say what the extra circles are.")
    return w, extra


def _one_place(cl: List[dict], floors_words) -> dict:
    base = [m for m in cl if m["_geo"]["source"] != "run"] or cl
    runs = [m for m in cl if m["_geo"]["source"] == "run"] if base is not cl else []
    base = sorted(base, key=lambda m: _floor_rank(m.get("floor")))
    flag_m = [m for m in base if m["status"] != "within_tolerance"]
    rep = (flag_m or base)[0]
    g = rep["_geo"]
    # the item's result is the worst over ALL its members (risers and runs); its floors are the union
    status = "flag" if (flag_m or any(m["status"] != "within_tolerance" for m in runs)) else "within_tolerance"
    floors = sorted({str(m.get("floor")) for m in base + runs}, key=_floor_rank)
    ft = floors_words(floors)
    thing = _THING.get(g["element"], "concrete")
    noun = _noun_of(g["element"])
    n_lo = min(m["_geo"]["n"] for m in base)
    n_hi = max(m["_geo"]["n"] for m in base)
    kinds = sorted({k for m in base for k in m["_geo"]["kinds"]})
    inside = bool(flag_m)
    per_floor = []

    def drawn(m):                                          # the pieces that are really in it, and those that only just reach it
        ms = m["_geo"].get("measures") or []
        return [e for e in ms if not e.get("within")] or ms, [e for e in ms if e.get("within")]
    for m in base:
        mf = m["status"] != "within_tolerance"
        per_floor.append({"floor": str(m.get("floor")), "sheet": re.sub(r"\.00$", "", str(m.get("a_sheet_no") or "")),
                          "text": (f"{m['_geo']['n']} drawn with the middle of the circle inside the {noun}" if mf else
                                   f"{m['_geo']['n']} drawn {_into_words(m['_geo'].get('measures') or [], noun)}, within drawing tolerance") if g["source"] == "riser" else
                          (f"{len(drawn(m)[0]) or m['_geo']['n']} drawn inside the {noun}" + _up_to(m["_geo"].get("measures") or [])
                           + (f"; {len(drawn(m)[1])} more {_into_words(drawn(m)[1], noun)}" if drawn(m)[1] and len(drawn(m)[1]) < m["_geo"]["n"] else "") if mf else
                           f"{m['_geo']['n']} drawn {_into_words((m.get('_geo') or {}).get('measures') or [], noun)}")})
    sure_on = {str(m.get("floor")) for m in base + runs if m["status"] != "within_tolerance"}
    less = [f for f in floors if f not in sure_on] if sure_on else []
    ev = dict(rep.get("evidence") or {})
    ev["sleeve_dates"] = sorted({d for m in base for d in ((m.get("evidence") or {}).get("sleeve_dates") or [])})
    ev["plumbing_dates"] = sorted({d for m in base for d in ((m.get("evidence") or {}).get("plumbing_dates") or [])})
    if not ev.get("note"):
        ev["note"] = next(((m.get("evidence") or {}).get("note") for m in base if (m.get("evidence") or {}).get("note")), None)
    story: List[str] = []            # the first level: at most two short sentences
    detail: List[dict] = []          # behind "More detail"
    detail.append({"label": "Floors", "value": ft[:1].upper() + ft[1:] + "."})
    hung_: Optional[Tuple[str, bool]] = None           # the pipe hung under the ceiling that the title names, and whether its kind is told
    if g["source"] == "riser":
        # a tag serving several kinds marks several circles and the drawing does not say which is which: with fewer circles
        # here than kinds, what is at this spot is not all of them
        some = n_hi < len(kinds)
        who = pipes_title_words(kinds)
        tg = sorted({t for m in base for t in m["_geo"].get("tags") or []})
        tags_ = f"Pipe tag{'s' if len(tg) != 1 else ''} {_list_words(tg)}. " if tg else ""
        if n_hi == 1 and len(kinds) <= 1:                  # one circle is one pipe, on every floor
            who = "A pipe" if who in ("Pipes", "Other pipes") else f"A {who[0].lower()}{who[1:-1]}"
        if some:
            who = ("A pipe" if n_hi == 1 else "Pipes") + (", possibly gas," if any("gas" in str(k).lower() for k in kinds) else "")
        in_ = _deepest([e for m in base for e in (m["_geo"].get("measures") or [])])
        title = f"{who} drawn " + ("inside" if inside else f"up to {in_:.1f} in into" if in_ >= 0.05 else "close beside" if all(
            e.get("size_unread") and e.get("gap_in") for m in base for e in m["_geo"].get("measures") or [{}]) else "right against") + f" {thing}"
        count, extra = _pipe_count_words(base)
        have = [m for m in base if (m.get("evidence") or {}).get("sleeves_on_floor", 1) and (m.get("evidence") or {}).get("none_within_match")]
        nosheet = [str(m.get("floor")) for m in base if not (m.get("evidence") or {}).get("sleeves_on_floor", 1)]
        if inside:
            story = [f"{count}; the sleeve drawing shows no hole here." if have else f"{count} drawn inside the concrete.",
                     "Ask the engineer and the plumber which drawing is right."]
        else:
            story = [site_sentence(base)]
            detail.append({"label": "Pipes", "value": count + "."})
        if kinds:
            detail.append({"label": "Which pipes", "value": (tags_ + (
                f"The tag here is for {_list_words(kinds)} pipes; the drawing does not say which of these "
                f"{'this one is' if n_hi == 1 else 'these are'}." if some else
                f"{_list_words(kinds).capitalize()}. The drawing does not say which circle is which."))})
        elif tags_:
            detail.append({"label": "Which pipes", "value": tags_.strip()})
        dropped: Dict[str, List[str]] = defaultdict(list)
        for m in base:
            for e in m["_geo"].get("measures") or []:
                if e.get("called_drop") and not e.get("site_why") and str(m.get("floor")) not in dropped[e["called_drop"]]:
                    dropped[e["called_drop"]].append(str(m.get("floor")))
        for said_drop, f_ in dropped.items():
            is_ = "is taken" if said_drop.endswith("; to be checked") else "is shown" if "; " not in said_drop else "is said"
            story.append(on_floors(f"{'One of these pipes' if n_hi > 1 else 'This pipe'} is called a drop on the plan ({said_drop}): it {is_} to end at its fixture and may not reach the concrete.", f_, floors, floors_words))
        on_: Dict[str, List[str]] = defaultdict(list)
        for m in base:
            for e in m["_geo"].get("measures") or []:
                if e.get("goes_on") and str(m.get("floor")) not in on_[e["goes_on"]]:
                    on_[e["goes_on"]].append(str(m.get("floor")))
        for why_, f_ in on_.items():                       # why it counts: its own note does not say that it passes the slab
            detail.append({"label": "Through the floor", "value": on_floors(why_, f_, floors, floors_words)})
        if extra:
            detail.append({"label": "Extra circles", "value": extra})
        if inside and have:
            hf = floors_words(sorted({str(m.get("floor")) for m in have}, key=_floor_rank))
            detail.append({"label": "Sleeve drawing", "value": f"On {hf} it shows no hole there ({_dates_text((ev.get('sleeve_dates') or []))}). "
                           f"The plumbing drawing is dated {' and '.join(ev.get('plumbing_dates') or ['(no date found)'])} (it varies by sheet). "
                           "Both dates are as printed; this does not say which one governs."})
        said_ = {}
        for m in base:
            w = holes_words((m.get("evidence") or {}).get("holes") or [])
            if w:
                said_.setdefault(w, []).append(str(m.get("floor")))
        for w, f_ in said_.items():
            detail.append({"label": "Holes for this pipe group", "value": f"On {floors_words(sorted(set(f_), key=_floor_rank))}: {w}"})
        if nosheet:
            detail.append({"label": "No sleeve drawing", "value": f"There is none for {floors_words(nosheet)} to compare with."})
        if inside and _says_approximate(ev.get("note")):
            detail.append({"label": "Positions are approximate", "value": "The plumbing notes say pipe positions are only approximate "
                           "(\"the general arrangement and the approximate location of equipment, fixtures, piping\") and may be adjusted in the field."})
        if less:
            detail.append({"label": "Less certain", "value": f"On {floors_words(less)} the circles only touch the wall as drawn, within the drawing's tolerance."})
        hung: Dict[str, List[Tuple[str, float]]] = {}               # one line for what is the same on several floors
        for rm in runs:
            rflag = rm["status"] != "within_tolerance"
            ments = rm.get("entries") or (rm.get("_geo") or {}).get("measures") or []
            into = max((float(e.get("overlap_in") or 0) for e in ments), default=0.0)
            key_ = "through" if rflag else "into" if into >= 0.05 else "is " + _touch_words(ments, noun) + "."
            hung.setdefault(key_, []).append((str(rm.get("floor")), into))
        for key_, on_ in hung.items():
            detail.append({"label": "Pipe under the ceiling", "value": f"On {floors_words(sorted({f for f, _v in on_}, key=_floor_rank))} a pipe hung under the ceiling "
                           + ("starts at these same pipes and " if any(_real_dist(m["_geo"], rm["_geo"], a, p_) <= RUN_END_IN for rm in runs for m in base for a in m["_geo"]["riser_pts"]
                                                                          for p_ in rm["_geo"]["run_pts"]) else "at the same place ") + (f"is drawn through the {noun} too" + (f", up to {max(v for _f, v in on_):.1f} in into it." if max(v for _f, v in on_) >= 0.05 else ".") if key_ == "through" else
                                                                f"is drawn {max(v for _f, v in on_):.1f} in into the {noun}, within the drawing's own placement error." if key_ == "into" else key_)})
        for rm in runs:
            rflag = rm["status"] != "within_tolerance"
            per_floor.append({"floor": str(rm.get("floor")), "sheet": re.sub(r"\.00$", "", str(rm.get("a_sheet_no") or "")),
                              "text": "a pipe hung under the ceiling, drawn " + ("inside" if rflag else "touching") + f" the {noun}"})
    elif g["source"] == "sleeve":
        opening = g["whats"] == ["opening"]
        what = "duct openings" if opening else "pipe holes (sleeves)"
        one = "duct opening" if opening else "pipe hole (sleeve)"
        cnt = _count_words(n_lo, n_hi, "duct opening" if opening else "pipe hole (sleeve)")
        ms_ = [e for m in base for e in ((m.get("_geo") or {}).get("measures") or [])]
        n_touch, near_gap, _sym = gap_summary(ms_)
        in_ = _deepest(ms_)
        near = f"up to {in_:.1f} in into" if in_ >= 0.05 else ("touching, or about " + f"{near_gap:.1f} in from" if n_touch else f"about {near_gap:.1f} in from") \
            if (not inside and near_gap is not None and not any(e.get("overlap_in") for e in ms_)) else "touching"
        title = f"{cnt[:1].upper() + cnt[1:]} drawn {'inside' if inside else near} {thing}"
        if inside:
            story = [f"The sleeve drawing puts {cnt} through {thing}" +
                     (" that it does not draw itself." if g["element"] == "beam" else "."),
                     "Ask the engineer if the " + noun + " can take " + ("it." if n_hi == 1 else "them.")]
        else:
            story = [site_sentence(base)]
        if g["element"] == "beam":
            detail.append({"label": "The beam", "value": "The sleeve drawing does not draw this beam; it is on the structural plan. "
                           "A hole through a beam needs the engineer's approval."})
        if less:
            detail.append({"label": "Less certain", "value": f"On {floors_words(less)} it only touches as drawn."})
    else:     # a ceiling run on its own
        hung_ = plan_clash_hung.who(flag_m or base)
        title = f"{hung_[0]} hung under the ceiling drawn {'across' if inside else 'right at'} {thing}"
        story = ["A pipe cannot pass through concrete without a hole made through it (a sleeve) or a different route. Ask the engineer."] if inside \
            else [site_sentence(cl)]
    for says in dict.fromkeys(x for m in cl for x in m.get("riser_says") or ()):
        detail.append({"label": "Riser drawn in two places", "value": says})
    for says in dict.fromkeys(x for m in cl for x in m.get("part_says") or ()):
        detail.append({"label": "This part of the sheet", "value": says[:1].upper() + says[1:] + "."})
    if status == "flag" and not inside:                    # the pipe that goes up is within the error, the ceiling pipe at the same place is not
        hung_ = plan_clash_hung.who([m for m in runs if m["status"] != "within_tolerance"])
        title = f"{hung_[0]} hung under the ceiling drawn across {thing}"
        story = ["A pipe cannot pass through concrete without a hole made through it (a sleeve) or a different route. Ask the engineer."]
        detail.append({"label": "Also here", "value": site_sentence(base)})
    if status == "flag":
        said = engineer_numbers(base + runs, noun)
        if said:
            story = [f"{story[0]} {said}".strip()] + story[1:]
    if hung_ and not hung_[1]:
        story = [f"{plan_clash_hung.NOT_READ} {story[0]}"] + story[1:]
    own_ = plan_clash_hung.own_words(base + runs, noun)
    if own_:
        detail.append({"label": "On the plumbing plan", "value": own_})
    for w, f_ in _differ_floors(base + runs).items():
        detail.append({"label": "The two plans", "value": on_floors(w, f_, floors, floors_words)})
    ap = rep.get("approval")
    if inside and ap and approval_sentence(ap):
        # the engineer's own printed rule is the second sentence; the old "ask" line moves behind More detail
        ask = story[1:] if len(story) > 1 else []
        story = [story[0], approval_sentence(ap)]
        if ask:
            detail.append({"label": "What to do", "value": " ".join(ask)})
        detail.append(approval_detail(ap))
    said_ = _differ_floors(base + runs)
    if said_:                                              # which plan is right about the concrete itself comes before the pipe in it
        w, f_ = next(iter(said_.items()))
        story = story[:-1] + [f"{story[-1]} {on_floors(w, f_, floors, floors_words)}".strip()]
    # where: the typical floors speak for the place (the ground floor names rooms that only it has)
    first = _typical_first(base)
    sd = first[0]["_geo"].get("sides")
    place = f"{_by_number(_by_mark(side_phrase(sd, noun), [m.get('wall_mark') for m in base]), first[0].get('near_column'))}. {ft[:1].upper() + ft[1:]}."
    sigs = {_signature(m["_geo"].get("sides")) for m in base}
    if len(sigs) > 1:
        seen_sheets = set()
        for m in _typical_first(base):
            sh = m.get("a_sheet_no") or ""
            if sh in seen_sheets:
                continue
            seen_sheets.add(sh)
            fl = [str(x.get("floor")) for x in base if x.get("a_sheet_no") == sh]
            detail.append({"label": f"Around it on {floors_words(sorted(fl, key=_floor_rank))}",
                           "value": side_phrase(m["_geo"].get("sides"), noun) + "."})
    # the picture shows the evidence that makes the item what it is: a flagged member's own crop first (the representative, then any other
    # flagged riser or run), and only when none has a picture, one of the within-tolerance floors'
    flagged = _typical_first(flag_m) + [m for m in runs if m["status"] != "within_tolerance"]
    crop = next((m.get("crop") for m in (flagged if status == "flag" else []) if m.get("crop")), None) \
        or next((m.get("crop") for m in first if m.get("crop")), None)
    shows = next((m for m in cl if crop is not None and m.get("crop") is crop), None)
    it = dict(rep)
    if shows and crop.get("runs"):
        it["runs_are"] = plan_clash_hung.under_picture([shows])
    # an overlap that is small beside the line-up error of the two drawings is most likely no overlap at all: it comes last
    err = line_up_error(base) or 0.0
    slight = status != "flag" and _deepest([e for m in base for e in (m["_geo"].get("measures") or [])]) <= err / 2
    it.update({"rank": plan_clash_more.OTHER if slight else plan_clash_more.STRUCTURE, "status": status, "floors": floors, "floors_text": ft, "title": title, "place": place, "story": story,
               "detail": detail, "per_floor": per_floor, "less_certain_floors": less, "crop": crop,
               "level": re.sub(r"[^A-Z0-9]+", "_", ft.upper()).strip("_"), "ids": [m["id"] for m in cl],
               "spot": next((m.get("spot") for m in ([m for m in flag_m] + base) if m.get("spot")), None)})
    it["a"], it["b"] = title, place
    it["where"] = place
    it["note"] = " ".join(story + [d_["label"] + ": " + d_["value"] for d_ in detail])
    for k in ("_geo",):
        it.pop(k, None)
    return it


def on_floors(said: str, on: Sequence[Any], floors: Sequence[Any], floors_words) -> str:
    """A sentence about some of a place's floors names them; one about all of them does not have to."""
    return said if {str(f) for f in floors} <= {str(f) for f in on} else f"On {floors_words(list(on))}: {said[:1].lower() + said[1:]}"


def _differ_floors(members: Sequence[dict]) -> Dict[str, List[str]]:
    """{what the two plans say of the concrete of a place: its floors}, the most floors first."""
    by: Dict[str, List[str]] = defaultdict(list)
    for m in members:
        if m.get("plans_differ") and str(m.get("floor")) not in by[m["plans_differ"]]:
            by[m["plans_differ"]].append(str(m.get("floor")))
    return {w: sorted(f, key=_floor_rank) for w, f in sorted(by.items(), key=lambda kv: -len(kv[1])) if f}


# ══════════════════════════════════════════════════════════════════════════
# 8. The engineer's notes about openings, and the plan differences (structure against the architect)
# ══════════════════════════════════════════════════════════════════════════

def member_approval_note(notes: Sequence[dict]) -> Optional[dict]:
    """The note that says no opening may be made in any structural member without the engineer's written approval (found by its
    words: STRUCTURAL MEMBER, APPROVAL, ENGINEER). None when the set prints none: then nothing is said about approval."""
    for n in notes or []:
        t = str(n.get("text") or "").upper()
        if n.get("note") and all(w in t for w in ("STRUCTURAL MEMBER", "APPROV", "ENGINEER")):
            return {"sheet": n.get("sheet"), "note": n.get("note"), "text": n.get("text"), "source": n.get("source")}
    return None


# "OPENING 1'-4" AND LESS ON A SIDE ARE GENERALLY NOT SHOWN ON THE STRUCTURAL DRAWINGS": the foot and inch marks come out of the
# picture reader as stray symbols, so the two numbers are taken as feet and inches whatever stands between them
_SMALL_RX = re.compile(r"OPENINGS?\s+(\d+)[^\dA-Za-z\s]{1,4}\s*(\d{1,2})[^\dA-Za-z\s]{0,3}\s+AND\s+LESS\s+ON\s+A\s+SIDE[^.]*?NOT\s+SHOWN", re.I)


def small_opening_limit(index_rows: Sequence[dict]) -> Optional[dict]:
    """The size (inches on a side) at or under which the engineer says openings are generally NOT shown on the structural drawings,
    read from that note's own words in the sheets' stored notes: {"limit_in", "sheet", "note", "text"}. None when no such note is found:
    then nothing at all is said about small openings."""
    for row in index_rows or []:
        raw = row.get("notes")
        from lib import plan_sheet_kind as K
        if not isinstance(raw, str) or not K.is_discipline(row, "S"):
            continue
        for part in re.split(r"\n(?=\d{1,2}\.)", raw):
            m = re.match(r"^(\d{1,2})\.+\s*(.*)$", part.strip(), re.S)
            if not m:
                continue
            body = " ".join(m.group(2).split())
            mm = _SMALL_RX.search(body)
            if mm and int(mm.group(2)) < 12:
                body = re.sub(r"(\d+)[^\dA-Za-z\s]{1,4}\s*(\d{1,2})[^\dA-Za-z\s]{0,3}(?=\s+AND\s+LESS)", lambda x: f"{x.group(1)}'-{x.group(2)}\"", body)
                return {"limit_in": int(mm.group(1)) * 12 + int(mm.group(2)), "sheet": row.get("sheet_number"), "note": m.group(1), "text": body}
    return None


def structure_silence(size_in: float, limit: Optional[dict]) -> Optional[str]:
    """What it means that the structural plan does not show an opening of this size (inches on its longest side): "differs" above the
    note's limit (the structural plan should show it), "says nothing" at or under it (the note says such openings are generally not
    shown there), None when no such note was found (then nothing is stated)."""
    if not limit:
        return None
    return "says nothing" if float(size_in) <= float(limit["limit_in"]) else "differs"


def floors_text_plain(fl: Sequence[str]) -> str:
    """"floors 1 and 3" / "floors 2 to 7" for floor names like "1", "FLOOR_3", "roof"."""
    from lib.plan_clash import floors_words
    return floors_words([s if s.isdigit() else s.lower() for s in (str(f).replace("FLOOR_", "") for f in fl)])


def _sheet_plain(sn: Any) -> str:
    return re.sub(r"\.00\b", "", str(sn or ""))


def approval_sentence(note: Optional[dict]) -> Optional[str]:
    return f"Needs the engineer's written approval ({_sheet_plain(note['sheet'])} note {note['note']})." if note else None


def approval_detail(note: Optional[dict]) -> Optional[dict]:
    if not note:
        return None
    return {"label": "Engineer's note", "value": f"{_sheet_plain(note['sheet'])} note {note['note']}: \"{note['text']}\" ({note.get('source') or 'printed text of the sheet'})"}


def _plain_json(x: Any) -> Any:
    if isinstance(x, dict):
        return {str(k): _plain_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain_json(v) for v in x]
    if hasattr(x, "item") and not isinstance(x, (str, bytes)):
        try:
            return x.item()
        except Exception:
            return str(x)
    return x


def _crop_of_picture(pic: Optional[dict]) -> Optional[dict]:
    if not pic or not (pic.get("a_sheet") or {}).get("page_id"):
        return None
    pl = pic.get("polygons") or {}

    def polys(v):
        if not v:
            return []
        return [v] if isinstance(v[0][0], (int, float)) else list(v)
    x0, y0, x1, y1 = [float(v) for v in pic["box"]]
    for lo, hi, need in ((0, 2, 300.0), (1, 3, 220.0)):          # a place needs the rooms round it to be found: at least ~22 x 16 ft
        b_ = [x0, y0, x1, y1]
        if b_[hi] - b_[lo] < need:
            mid = (b_[hi] + b_[lo]) / 2
            b_[lo], b_[hi] = max(mid - need / 2, 0.0), mid + need / 2
        x0, y0, x1, y1 = b_
    return _plain_json({"page_id": str(pic["a_sheet"]["page_id"]), "sheet": _sheet_plain(pic["a_sheet"].get("sheet_number")),
                        "box": [round(v, 1) for v in (x0, y0, x1, y1)], "members": polys(pl.get("structural_a")),
                        "tint_of": "architect", "tint": polys(pl.get("architect_a")), "hits": polys(pl.get("hits_a")), "marks": [], "runs": []})


_ASK_BOTH = "The two plans differ: ask the engineer and the architect."


def _fold_lone_columns(items: List[dict]) -> List[dict]:
    """A column that is only drawn a different size, with no room or door beside it to name its place, is one more column of the
    "more columns drawn bigger" group when there is one: its sizes go in the group's detail. Nothing is dropped."""
    from lib import plan_structure_vs_arch as V
    def page_of(i):
        pic = i.get("picture") or (i.get("pictures") or [{}])[0] or {}
        return str((pic.get("a_sheet") or {}).get("page_id"))
    # a column folds only into the "larger" group drawn on ITS OWN architectural page: the group's picture is that page's
    groups = {page_of(i): k for k, i in reversed(list(enumerate(items))) if i.get("element") == "column_group" and i.get("kind_text") == "larger"}
    if not groups:
        return items
    copies = {k: dict(items[k], members=list(items[k]["members"]), detail=list(items[k].get("detail") or [])) for k in groups.values()}
    out = []
    for k, i in enumerate(items):
        if k in copies:
            out.append(copies[k])
        elif i.get("element") == "column" and i.get("differences") == ["different_size"] and not i.get("hits") and i.get("rank", 9) >= 6 \
                and "marked on the picture" in (i.get("place") or "") and i.get("struct_in") and i.get("arch_in") and page_of(i) in groups:
            grp = copies[groups[page_of(i)]]
            grp["members"].append({"struct_in": i["struct_in"], "arch_in": i["arch_in"], "floors": i["floors"][:1], "differences": ["larger"],
                                   "shift_in": i.get("shift_in"), "place": "marked on the picture", "hits": []})
            grp["detail"].append(f"{V._floors_text(i['floors'][:1]).capitalize()}, marked on the picture: structural {V._fmt(i['struct_in'])}, "
                                 f"architect {V._fmt(i['arch_in'])}, {i.get('shift_in') or 0:g} in apart")
            grp["floors"] = sorted(set(grp["floors"]) | set(i["floors"]))
        else:
            out.append(i)
    return out


#: what a column or core can stand in for an engineer to look at: a door (exit or not) or any other opening. Decided from the evidence, not from
#: plan_structure_vs_arch's `rank`, which is an ordering number (a column's is its worst hit's plus one) and shifts when that module changes
_FLAG_HITS = ("exit door", "door", "opening")


def _plan_status(it: dict) -> str:
    """"flag" (for an engineer) for a door drawn through solid concrete walls, or a column that stands in a door or an opening; every other
    difference (window, room, parking, size, place) is a "plan_difference"."""
    # the SAME evidence for a column and a core: a door or an opening the structural concrete stands in (drawn geometry, tagged or not),
    # or, for a core, a door size label printed beside the stretch (a set that prints sizes rather than tags)
    if any(h.get("what") in _FLAG_HITS for h in it.get("hits") or []):
        return "flag"
    if it.get("element") == "not_shown":                             # a part of the structure the architect has not planned for
        return "flag"
    if it.get("element") == "shear_wall_core":
        doors = [d for x in it.get("stretches") or [] if x.get("side") == "structural_only" for d in x.get("door_labels") or []]
        return "flag" if doors else "plan_difference"
    return "plan_difference"


def _plan_rank(it: dict, place: str) -> int:
    """By consequence: a door or an exit first, then the concrete itself, then parking."""
    if any("exit" in str(h.get("what")) for h in it.get("hits") or []) or (_plan_status(it) == "flag" and it.get("element") == "shear_wall_core") \
            or (_plan_status(it) == "flag" and re.search(r"stair|exit|corridor", place, re.I)):
        return plan_clash_more.EXIT
    return plan_clash_more.OTHER if it.get("element") == "parking" else plan_clash_more.STRUCTURE


#: the comparison's own reasons that only its writer understands, in plain words
_CONCRETE_NOT_SHOWN = "the architect's sheet does not show which of its walls are concrete in a way that could be read"
_PLAIN_VS = (("no legend shows which fill", "no legend shows which fill is concrete, and no one fill matches the structural columns and walls"), ("legend has too few swatches", _CONCRETE_NOT_SHOWN), ("no wall legend", _CONCRETE_NOT_SHOWN), ("no legend row describes", _CONCRETE_NOT_SHOWN),
             ("no paint is in every concrete legend row", _CONCRETE_NOT_SHOWN), ("prints no single scale", "the architect's sheet prints no one scale, so sizes could not be compared"))


def plan_compared(out: Dict[str, Any], rows: Sequence[dict], track: Optional[str]) -> List[dict]:
    """One row naming the pages the structure-against-architect check really compared ([] when none). A page with a column or a wall that nothing
    accounts for (plan_member_ledger) is not one of them."""
    done = {str(s) for s in ((out or {}).get("limits") or {})} - {str(s) for s in (out or {}).get("ledger_missing") or []}
    ids = {str((r.get(k) or {}).get("page_id")) for r in rows if str((r.get("a_sheet") or {}).get("sheet_number")) in done for k in ("a_sheet", "s_sheet")}
    ids -= {"None", ""}
    return [{"status": "plan_compared", "track": track, "page_ids": sorted(ids)}] if ids else []


def _too_small_to_show(limits: Dict[str, dict], compared: Sequence[dict]) -> str:
    """What "alike" cannot exclude, in inches: the limits of the sheets whose members were compared, each rounded up to a half inch."""
    from lib.plan_concrete_left_over import LEFT_MIN_IN
    sheets = {str(e.get("a_sheet")) for e in compared}
    mine = [v for k, v in limits.items() if re.sub(r"\.00$", "", str(k)) in sheets and v.get("shift_in") and v.get("size_in")]
    if not mine:
        return ""

    def span(k, more=0.0):
        v = sorted({math.ceil(2 * (float(m[k]) + more) - 0.05) / 2 for m in mine})
        return f"{v[0]:g} in" if len(v) == 1 else f"{v[0]:g} to {v[-1]:g} in, by the sheet"
    return f". Alike means to within what the drawings can show: a difference in place under about {span('shift_in')}, or in size under about {span('size_in')} (2 in where a column is drawn against other concrete), " \
           f"or a piece of wall shorter or narrower than about {span('shift_in', LEFT_MIN_IN)} that one plan alone draws, is not seen"


def plan_ledger(out: Dict[str, Any], track: Optional[str]) -> List[dict]:
    """The ledger of the structural columns and walls (lib.plan_member_ledger) as one row to store: its counts, its line, and every member that is not
    drawn alike on the two plans. [] when the structural plans draw none."""
    from lib import plan_member_ledger as ML
    es = (out or {}).get("ledger") or []
    line = ML.words(es)
    if not line:
        return []
    from lib import plan_structure_vs_arch as V
    line += _too_small_to_show((out or {}).get("limits") or {}, [e for e in es if e["state"] not in (ML.UNTOLD, ML.ONLY_ARCH)])
    # what could not be told, one line for each reason (those told sheet by sheet already are not said twice)
    by: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for e in es:
        if e["state"] == ML.UNTOLD and e["reason"] not in (ML.INSIDE, ML.HIDDEN_WALL, ML.DOTTED, ML.LEFT_OUT):
            by[(e["reason"], e["do"])].append(e)
    gaps = [_plain_json({"status": "plan_not_checked", "track": track, "kind": V.KIND, "sheet": None, "levels": sorted({e["level"] for e in g}, key=V._lv_key),
                         "what": "structural columns and walls that were not compared with the architect's plan", "why": why,
                         "line": f"{ML.how_many(g)} on {_list_words(sorted({e['s_sheet'] for e in g if e['s_sheet']})) or 'the structural plans'}, counted on each floor, "
                                 f"{'was' if len(g) == 1 else 'were'} not compared with the architect's plan: {why}. {do}"}) for (why, do), g in by.items()]
    return gaps + [_plain_json({"status": "plan_ledger", "track": track, "counts": ML.counts(es), "drawn": sum(1 for e in es if e["state"] != ML.ONLY_ARCH),
                         "only_architect": sum(1 for e in es if e["state"] == ML.ONLY_ARCH), "line": line,
                         "entries": [{k: v for k, v in e.items() if v not in (None, "", [])} for e in es if e["state"] != ML.SAME]})]


def plans_differ(ledger: Sequence[dict]) -> Dict[Tuple[str, str], List[dict]]:
    """{(architect's page, floor): the columns and walls the two plans put in different places, or draw another size, turned or not at all}"""
    from lib import plan_member_ledger as ML
    out: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for e in ledger or ():
        # a wall that only ends sooner on one plan says nothing about the pipe in it: that is a line of its own
        if (e.get("state") in (ML.OFF, ML.TURNED, ML.NONE, ML.SIZE) or e.get("reason") == ML.DOTTED) and e.get("polygon_a") and (e["state"] != ML.SIZE or e.get("arch_in")):
            out[(str(e.get("a_page_id")), str(e.get("level") or "").replace("FLOOR_", "").lower())].append(e)
    return out


def differs_here(where: Dict[Tuple[str, str], List[dict]], page: Any, floor: Any, polys: Sequence[Sequence[Sequence[float]]], ppi: Optional[float]) -> Optional[dict]:
    """The entry of the ledger for the member a place shows, when the two plans do not agree on it."""
    mid = lambda p: ((min(q[0] for q in p) + max(q[0] for q in p)) / 2, (min(q[1] for q in p) + max(q[1] for q in p)) / 2)
    for e in where.get((str(page), str(floor or "").replace("FLOOR_", "").lower())) or []:
        if any(len(p) >= 3 and math.dist(mid(p), mid(e["polygon_a"])) <= 2.0 * (ppi or 1.0) for p in polys):
            return e
    return None


def differ_words(e: dict) -> str:
    """"The two plans put this column in different places: S-103 draws it about 8.6 in to the left of where A-004 does. Ask the engineer which is right first." """
    from lib import plan_member_ledger as ML
    what, s_, a_ = e["element"], e.get("s_sheet") or "the structural plan", e.get("a_sheet") or "the architect's plan"
    off = f"about {float(e['off_in']):g} in" if e.get("off_in") else ""
    way = {"up": "above", "down": "below", "to the left": "to the left of", "to the right": "to the right of"}.get(str(e.get("way")), "away from")
    if e["state"] == ML.OFF and "reaches out" in str(e.get("reason")):
        said = f"{s_} draws it reaching {off} out of the concrete that {a_} draws there"
    elif e["state"] == ML.OFF and "one face" in str(e.get("reason")):
        return f"The two plans do not draw this {what} alike: one face of it stands {off} from where {a_} draws it. The engineer has to say first which is right."
    elif e["state"] == ML.OFF:
        said = f"{s_} draws it {off} {way} where {a_} draws it"
    elif e["state"] == ML.TURNED:
        said = f"{s_} draws it turned another way than {a_}" + (f", {off} away" if off else "")
    elif e.get("reason") == ML.DOTTED:
        return f"{a_} draws concrete there with a dotted pattern the app cannot measure, so look first whether both plans draw this {what} alike."
    elif e["state"] == ML.NONE and e.get("reason") == ML.NOT_SHOWN:
        return f"Only {s_} draws this {what}; {a_} shows no column or wall of that shape there. The engineer has to say first whether it stands there."
    elif e["state"] == ML.NONE:
        return f"Only {s_} draws this {what}; {a_} draws no concrete there. The engineer has to say first whether it stands there."
    else:
        size = lambda q: "x".join(f"{float(v):g}" for v in q)                                                   # noqa: E731
        how = (f"{s_} draws it {round(e['size_in'][0])} in thick and {a_} about {e['arch_in'][0]} in" if what == "wall" and e.get("size_in") and e.get("arch_in") else
               f"{s_} draws it {size([round(v) for v in e['size_in']])} in and {a_} {size(e['arch_in'])} in" if what == "column" and e.get("size_in") and e.get("arch_in")
               else f"{e.get('reason')} ({s_} and {a_})")
        return f"The two plans do not draw this {what} alike: {how}. The engineer has to say first which is right."
    return f"The two plans put this {what} in different places: {said}. The engineer has to say first which is right."


def plan_difference_gaps(out: Dict[str, Any], track: Optional[str]) -> List[dict]:
    """What the structure-against-architect check could NOT compare (plan_structure_vs_arch's own `not_checked`), one row each for the
    reader's "not checked" list. Nothing it refuses stays in the log."""
    from lib import plan_structure_vs_arch as V
    rows: List[dict] = []
    for n in (out or {}).get("not_checked") or []:
        n = n if isinstance(n, dict) else {"why": str(n)}
        why = str(n.get("why") or n.get("reason") or "no reason given").strip().rstrip(".")
        why, bare, more = why.partition("; the architect's plan draws no outline")
        why = next((w for k, w in _PLAIN_VS if k in why), why) + bare + more
        sheet = re.sub(r"\.00$", "", str(n.get("sheet") or ""))
        lv = [str(x) for x in n.get("levels") or []]
        head = " ".join(x for x in (sheet and f"{sheet}", lv and "(" + V._floors_text(lv) + ")") if x)
        if n.get("extra"):
            c = n["count"]
            rows.append(_plain_json({"status": "plan_not_checked", "track": track, "kind": V.KIND, "sheet": sheet or None, "levels": lv, "extra": True,
                                     "what": f"concrete only the architect draws {sheet}", "why": why,
                                     "line": f"Concrete that only the architect's plan {head} draws: {c} piece{'' if c == 1 else 's'} not compared, because {why}."}))
            continue
        rows.append(_plain_json({"status": "plan_not_checked", "track": track, "kind": V.KIND, "sheet": sheet or None, "levels": lv,
                                 "what": "structure against the architect" + (f" {sheet}" if sheet else ""), "why": why,
                                 "line": f"Structural plan against the architect's plan{', ' + head if head else ''}: columns and concrete walls not "
                                         + ("all compared (" + str(n["count"]) + " left out)" if n.get("count") else "compared") + f", because {why}."
                                         + (f" {n['do']}" if n.get("do") else ""),
                                 **({"members": n["members"]} if n.get("members") else {})}))
    return rows


def plan_difference_views(out: Dict[str, Any], track: Optional[str], limit: Optional[dict] = None) -> List[dict]:
    """The structure-against-architect items (plan_structure_vs_arch.check's output) as items for the reader's list: title, place,
    at most two sentences, More detail, and the picture's cut. A door through a solid wall and a column that would stand in a door
    are for an engineer (status flag); the rest are "plan_difference". [] for a set that is not cast-in-place concrete."""
    from lib import plan_structure_vs_arch as V
    if not out or not out.get("applicable"):
        return []
    views: List[dict] = []
    items_ = _fold_lone_columns(list(out.get("items") or []))
    for n, it in enumerate(items_):
        fl = [str(f).replace("FLOOR_", "") for f in it.get("floors") or []]
        ft = V._floors_text(it["floors"]) if len(fl) < 2 else floors_text_plain(fl)
        cap = ft[:1].upper() + ft[1:]
        el = it["element"]
        status = _plan_status(it)
        story: List[str] = []
        detail: List[dict] = []
        place_core = (it.get("place") or "").strip()
        if el == "shear_wall_core":
            st = [x for x in it["stretches"] if x["side"] == "structural_only"]
            doors = [d for x in st for d in x.get("door_labels", [])]
            note = it.get("note_text")
            if doors:
                sizes = {(d["size_in"][0], d["size_in"][1]) for d in doors}
                tags = sorted({d["tag"] for d in doors if d["tag"]})
                num = {1: "a", 2: "two", 3: "three"}.get(len(doors), str(len(doors)))
                sz = f"{list(sizes)[0][0]} x {list(sizes)[0][1]}" if len(sizes) == 1 else "different-size"
                title = "Doors drawn through solid concrete walls" if len(doors) > 1 else "A door drawn through a solid concrete wall"
                story = [f"The architect draws {num} {sz} door{'s' if len(doors) > 1 else ''}" + (f" ({', '.join(tags)})" if tags else "") +
                         f" where the structural plan draws solid walls."]
                if it.get("by_floor"):          # the same wall on several floors: another door on each, and each on its own sheet
                    story = [f"The structural plan draws solid walls where the architect draws openings: {it['by_floor']}."]
                story.append(f"The engineer must approve these openings before the walls are poured ({_sheet_plain(note['sheet'])} note {note['note']})."
                             if note else _ASK_BOTH)
                big = max(max(s_) for s_ in sizes)
                if limit and structure_silence(big, limit) == "differs":
                    detail.append({"label": "Why the structural plan should show them", "value":
                                   f"{_sheet_plain(limit['sheet'])} note {limit['note']}: \"{limit['text']}\" These doors are bigger than that limit ({limit['limit_in']} in)."})
            elif [h for h in it.get("hits") or [] if h.get("what") in _FLAG_HITS]:
                dh = [h for h in it["hits"] if h.get("what") in _FLAG_HITS]
                tags = sorted({str(h["label"]) for h in dh if h.get("label") and h["label"] not in ("door", "opening")})
                kind_ = "opening" if all(h["what"] == "opening" for h in dh) else "door"
                title = (f"{'Doors' if len(dh) > 1 else 'A door'} drawn through a solid concrete wall" if kind_ == "door"
                         else f"{'Openings' if len(dh) > 1 else 'An opening'} drawn through a solid concrete wall")
                story = [f"The architect draws {('an' if kind_ == 'opening' else 'a') if len(dh) == 1 else len(dh)} {kind_}{'s' if len(dh) > 1 else ''}"
                         + (f" ({', '.join(tags)})" if tags else "") + " where the structural plan draws solid walls."]
                story.append(f"The engineer must approve these openings before the walls are poured ({_sheet_plain(note['sheet'])} note {note['note']})."
                             if note else _ASK_BOTH)
            else:
                title = "Concrete walls drawn where the architect's concrete stops"
                bare = [f"{round(x['long_in']) // 12} ft {round(x['long_in']) % 12} in" if x["long_in"] >= 36 else f"{round(x['long_in'])} in" for x in st if x.get("long_in")]
                over = f"over about {_list_words(list(dict.fromkeys(bare)))} " if bare else ""
                story = [f"The structural plan draws concrete walls {over}where the architect draws none.", _ASK_BOTH]
            core_where = "Core wall" if it.get("marks") or len((it.get("polygons") or {}).get("structural_a") or [0, 0]) > 1 else "Concrete wall"
            if it.get("wall_marks"):                                 # a mark is printed at one wall of the core: that is where the core stands
                core_where += (" " if core_where == "Concrete wall" else " at ") + _list_words(it["wall_marks"])
        elif el == "column":
            core_where = "Column"
            door = next((h for h in it["hits"] if h["what"] in ("exit door", "door", "opening", "window")), None)
            first = V._col_first(it)
            body = first.split(": ", 1)[-1].replace(" " + _ASK_BOTH, "")
            body = body[:1].upper() + body[1:]
            sents = re.split(r"(?<=\.)\s+", body)
            who_ = f"Column {it['mark']}" if it.get("mark") else "Column"
            if door and not V.MOVED & set(it["differences"]):
                nm = door["what"] if door.get("label") in (None, door["what"]) else f"{door['what']} {door['label']}"
                title = f"Column drawn bigger than the architect shows, at {nm}"
            elif "shifted" in it["differences"] or "stands_out" in it["differences"]:
                title = f"{who_} drawn in another place than the architect shows" if "shifted" in it["differences"] else f"{who_} drawn reaching out of the architect's concrete"
            elif "one_face" in it["differences"]:
                title = f"{who_} with one face in another place than the architect shows"
            elif "turned" in it["differences"]:
                title = f"{who_} drawn turned another way than the architect shows"
            elif "not_drawn" in it["differences"]:
                title = f"{who_} is not on the architect's plan" if it.get("mark") else "Column the architect does not draw"
            elif it["differences"] == ["joined"]:
                title = "Column the architect's plan shows only in part: not compared"
            else:
                title = "Column drawn a different size"
            story = [it["said"], _ASK_BOTH] if it.get("said") else (sents[:2] if len(sents) >= 2 else sents + [_ASK_BOTH])[:2]
        elif el == "wall":
            core_where = "Concrete wall"
            d_ = it["differences"]
            title = ("Concrete wall drawn differently from floor to floor" if it.get("said") else "Concrete wall drawn in another place than the architect shows" if "shifted" in d_ else "Concrete wall the architect does not draw" if "not_drawn" in d_ else
                     "Concrete wall drawn another thickness" if "thickness" in d_ else "Concrete wall longer than the architect shows")
            body = V._wall_first(it).split(": ", 1)[-1].replace(" " + _ASK_BOTH, "")
            core_where += f" {it['mark']}" if it.get("mark") else ""
            story = [it.get("said") or body[:1].upper() + body[1:], _ASK_BOTH]
        elif el in ("architect_column", "architect_wall"):
            core_where = "Column" if el == "architect_column" else "Concrete wall"
            if el == "architect_wall" and len(it.get("wall_marks") or []) == 1:      # the wall of the structural plan it runs on from
                core_where += f" at {it['wall_marks'][0]}"
            title = ("Column the structural plan does not draw" if el == "architect_column" else
                     {("runs on",): "Concrete wall longer on the architect's plan", ("closes",): "Opening in a concrete wall that the architect draws solid",
                      ("thicker",): "Concrete wall thicker on the architect's plan over part of its length"}.get(tuple(it["kinds"]), "Concrete wall the structural plan does not draw"))
            story = [it["said"], _ASK_BOTH]
        elif el == "not_shown":
            c_, w_ = it["count"]
            what_ = " and ".join(x for x in ("columns" if c_ > 1 else "a column" if c_ else "", "concrete walls" if w_ > 1 else "a concrete wall" if w_ else "") if x)
            core_where = " and ".join(x for x in ("Columns" if c_ > 1 else "Column" if c_ else "", ("Concrete walls" if w_ > 1 else "Concrete wall") if w_ and not c_ else "concrete walls" if w_ > 1 else "a concrete wall" if w_ else "") if x)
            title = f"{what_[:1].upper() + what_[1:]} that the architect's plan does not show as the structural plan draws {'it' if it['one'] else 'them'}"
            story = [it["said"], _ASK_BOTH]
            detail.append({"label": "What was not read", "value": "Which walls of the architect's plan are concrete could not be read, so what he draws in " + ("that place" if it["one"] else "those places")
                           + " instead is not said" + (f", and the other {it['rest']} of the floor were not compared with his plan" if it["rest"] else "") + "."})
        elif el == "column_group":
            core_where = "Columns"
            first = V._group_first(it).replace(" " + _ASK_BOTH, "")
            n_ = len(it["members"])
            title = (f"{n_} more columns drawn bigger than the architect shows" if it["kind_text"] == "larger"
                     else f"{n_} columns drawn in another place than the architect shows")
            story = [first[:1].upper() + first[1:], _ASK_BOTH]
        elif el == "parking":
            sp = it["spaces"]
            title = f"Parking, {V._floors_text(it['floors'])}: bigger columns take room from {len(sp)} spaces"
            big = sorted({q["number"] for q in sp if q["loss_in"] >= 6.0 and q["number"]}, key=int)
            rest = [q for q in sp if q["loss_in"] < 6.0]
            sentences = []
            if big:
                avg = sum(q["loss_in"] for q in sp if q["loss_in"] >= 6.0 and q["number"]) / max(1, sum(1 for q in sp if q["loss_in"] >= 6.0 and q["number"]))
                sentences.append(f"Space{'s' if len(big) > 1 else ''} {_list_words(big)} lose{'' if len(big) > 1 else 's'} about {round(avg):g} inches of width.")
            if rest:
                lo, hi = min(q["loss_in"] for q in rest), max(q["loss_in"] for q in rest)
                sentences.append(("The others lose " if big else "They lose ") + (f"{round(lo):g} to {round(hi):g}" if round(lo) != round(hi) else f"about {round(lo):g}") + " inches.")
            story = sentences[:2]
            core_where = "Parking spaces"
            place_core = ""
            detail.append({"label": "Space by space", "value": "; ".join(
                f"space {q['number'] or '(number not read)'}: {q['arch_clear_in']:g} in on the architect's plan, {q['struct_clear_in']:g} in on the structural plan" for q in
                sorted(sp, key=lambda q: (q["polygon"][0][1], q["polygon"][0][0])))})
            cols_ = [d_[len("column "):] for d_ in it["detail"] if d_.startswith("column ")]
            if cols_:
                detail.append({"label": "Bigger columns", "value": "; ".join(cols_)})
            if any("number not read" in d_ for d_ in it["detail"]):
                detail.append({"label": "Number not read", "value": "One space loses width but the number printed there could not be read."})
        else:
            core_where = "Column"
            title, story = "Plans differ", [V._col_first(it), _ASK_BOTH][:2]
        detail.append({"label": "Floors", "value": cap + "."})
        if el in ("column", "wall", "column_group", "shear_wall_core", "architect_column", "architect_wall", "not_shown"):
            if it.get("detail"):
                detail.append({"label": "Plans", "value": "; ".join(it["detail"][:12])})
        elif el == "parking":
            detail.append({"label": "Plans differ", "value": _ASK_BOTH})
        pic = it.get("picture") or (it.get("pictures") or [None])[0]
        crop = _crop_of_picture(pic)
        s_no, a_no = (it.get("sheets") or {}).get("structural"), ((pic or {}).get("a_sheet") or {}).get("sheet_number") or (it.get("sheets") or {}).get("architectural")
        only_s, only_a = it.get("differences") == ["not_drawn"], el in ("architect_column", "architect_wall")
        beside = only_a and bool((it.get("polygons") or {}).get("structural_a"))      # the wall both plans draw, that his runs on from
        if crop and s_no and a_no and el in ("column", "wall", "architect_column", "architect_wall"):
            crop["plans"] = [f"{_sheet_plain(s_no)}, the structural plan" + (": none here" if only_a and not beside else ""), f"{_sheet_plain(a_no)}, the architect's plan" + (": none here" if only_s else "")]
        s_said, a_said = f"the structural plan{' ' + _sheet_plain(s_no) if s_no else ''} draws", f"the architect's plan{' ' + _sheet_plain(a_no) if a_no else ''} draws"
        said = f"{a_said} the concrete tinted orange; {s_said} " + ("only the red outline." if beside else "none here.") if only_a else f"{s_said} the red outline; {a_said} " + ("no concrete there." if only_s else "no column or wall of that shape there." if el == "not_shown" else "the concrete tinted orange.")
        detail.append({"label": "In the picture", "value": said[:1].upper() + said[1:]})
        moved = V.MOVED & set(it.get("differences") or []) and el in ("column", "wall")
        place = (f"{core_where} {place_core}" if place_core and place_core not in ("parking", "marked on the picture") else
                 (core_where if not place_core else f"{core_where}, marked on the picture")) + f". {cap}."
        place = re.sub(r"\b[A-Z]{4,}\b", lambda m_: m_.group(0).capitalize(), place)
        views.append(_plain_json({"rank": _plan_rank(it, place), "id": f"plandiff-{track}-{n}", "level": None, "track": track, "a": title, "b": place, "where": place,
                                  "status": status, "kind": V.KIND, "element": el, "note": " ".join(story + [d_["value"] for d_ in detail]),
                                  "title": title, "place": place, "story": story[:2], "detail": detail, "per_floor": [], "less_certain_floors": [],
                                  "floors": fl, "floors_text": ft, "crop": crop,
                                  **({"bare_at": [{"centre": x["centre"], "long_in": x["long_in"]} for x in it["stretches"]]} if el == "shear_wall_core" and it.get("stretches") and all(x.get("centre") for x in it["stretches"]) and not doors and not it.get("hits") else {}),
                                  **({"openings_at": [dict(o, told=o["told"] and status == "flag") for o in it["openings_at"]]} if it.get("openings_at") else {}),
                                  "sheets": it.get("sheets_all") or [s for s in ((it["sheets"].get("structural") if moved else None), it["sheets"]["architectural"]) if s],
                                  **({"sort": "moved", "off_in": it.get("shift_in") or it.get("out_in") or (it.get("one_face") or {}).get("in")} if moved else
                                     {"sort": "walls", "off_in": it.get("bare_in") or (abs(it["arch_in"][0] - it["struct_in"][0]) if it.get("arch_in") else 0)} if el == "wall" else
                                     {"sort": "walls", "off_in": it.get("over_in") or 0} if el == "architect_wall" else {}),
                                  "label": None, "overlap_in": None, "residual_in": None, "counts": {}, "pair_basis": "structure against architect"}))
    for n_, m in enumerate(out.get("minor") or []):
        ft = V._floors_text(m["floors"])
        sent = m["sentence"].split(": ", 1)[-1].replace(" " + _ASK_BOTH, "")
        joined = "not compared" in m["sentence"]
        if m.get("mark"):
            sent = f"Column {m['mark']}: {sent}"
        ttl = "Column the architect's plan shows only in part: not compared" if joined else "Column drawn a little differently on the two plans"
        views.append(_plain_json({"id": f"plandiff-{track}-minor" + (f"-{n_ + 1}" if n_ else ""), "level": None, "track": track, "status": "plan_note", "kind": V.KIND,
                                  "title": ttl, "a": ttl, "joined": joined,
                                  "place": f"Column. {ft[:1].upper() + ft[1:]}.", "where": f"Column. {ft}", "b": "",
                                  "story": [sent[:1].upper() + sent[1:], _ASK_BOTH],
                                  "detail": ([{"label": "Plans", "value": "; ".join(m.get("detail", [])[:8])}] if m.get("detail") else []) +
                                            [{"label": "In the picture", "value": "The structural plan's concrete is outlined in red; the architect's concrete is tinted orange."}],
                                  "per_floor": [], "less_certain_floors": [], "floors": [str(f).replace("FLOOR_", "") for f in m["floors"]],
                                  "floors_text": ft, "crop": _crop_of_picture(m.get("picture")), "note": sent, "sheets": [], "label": None,
                                  "overlap_in": None, "residual_in": None, "counts": {}, "pair_basis": "structure against architect"}))
    return views


_PLAIN_NC = (
    ("the roof", "The roof", "is checked only where the list says so, floor by floor."),
    ("rebar", "Reinforcing steel", "is not read from the drawings."),
    ("slab penetrations", "Openings through the floors", "are not checked: whether a hole or opening is approved is not read."),
    ("stud rails", "Stud rails round a column", "are not read, so a sleeve or a pipe that stands between them, clear of the column itself, is not listed. "
     "Look for them on the structural plan before drilling or pouring near a column."),
    ("ducts through shear walls", "Ducts", "are not checked, except the duct openings the sleeve drawing shows."),
    ("pipes close beside concrete under a ceiling", "Pipes hung under a ceiling", "are compared by the line drawn for them; one that passes close "
     "beside a column or a wall is not listed."),
    ("anything with unproven height", "Heights", "are not known from the drawings: a pipe drawn across a beam may pass above or below it."),
)


def _level_plain(level: Any) -> str:
    s = str(level or "")
    if s.upper() == "ROOF":
        return "the roof"
    m = re.search(r"(\d+)", s)
    return f"{'level' if s.lower().startswith('level') else 'floor'} {m.group(1)}" if m else "one floor"


#: what a pair is refused for when its two drawings are of one floor and only their place on each other is not proven
_LINE_UP_WHY = ("position of this sheet over the plan is not proven", "registration is not usable", "registration does not meet", "no registration stored",
                "position of a sheet was proven", "wall check")
_NOT_LINED = "the drawing could not be lined up with the architect's plan with enough certainty"


def _plain_line(what: str, why: str, level: Any) -> Optional[str]:
    """One whole sentence with the real reason, for the entries this knows; None keeps what and why as they are."""
    if what.startswith("sleeve sheet"):
        who = _level_plain(level)
        who = f"{who[0].upper()}{who[1:]}'s sleeve drawing"
        if "only PART" in why:
            return f"{who} shows only part of the floor, so its holes were not compared."
        if any(k in why for k in ("plans are titled", "register", "scale of the plan", "not placed")):
            return f"{who} doesn't match a floor plan, so its holes were not compared."
        return f"{who} could not be read, so its holes were not compared."
    if what.startswith(C.UNDERGROUND):
        return f"{why[:1].upper()}{why[1:]}."
    if what.startswith("structure pair"):
        sheet = what[len("structure pair"):].strip().replace(".00", "")
        m = re.search(r"is titled ([A-Z0-9 ]+?) \(", why)
        reason = (f"no architect's floor plan is titled {m.group(1).lower()}" if m else whose_words(why) or _NOT_LINED if whose_words(why) or any(w in why for w in _LINE_UP_WHY)
                  else "it could not be matched to an architect's floor plan")
        return f"Structural drawing {sheet} was not compared: {reason}."
    if what.startswith("plumbing pair"):
        sheet = what[len("plumbing pair"):].strip().replace(".00", "")
        reason = _NOT_LINED if any(w in why for w in _LINE_UP_WHY) else "it could not be matched to an architect's floor plan"
        return f"The pipes of plumbing plan {sheet} were not compared with the structural plans and the sleeve drawings: {reason}."
    return {"the roof": "The roof is checked only where this list says so, floor by floor.",
            "pipes close beside concrete under a ceiling": "Pipes hung under a ceiling are compared by the line drawn for them. How thick they are is not read, "
                                                           "so one that passes close beside a column or a wall is not listed.",
            "stud rails": "Stud rails in the slab round a column are not read, so a sleeve or a pipe that stands between them, clear of the column itself, is "
                          "not listed. Look for them on the structural plan before drilling or pouring near a column.",
            "slab penetrations": "Whether each opening through a floor is approved is not checked."}.get(what)


def plain_not_checked(entries: Sequence[Any]) -> List[dict]:
    """The reader's "not checked" list: short plain sentences, no sheet titles or page words. Entries it does not know are kept
    as they are (never dropped); a sleeve sheet that was not read says which floor."""
    out: List[dict] = []
    seen = set()
    for e in entries:
        e = e if isinstance(e, dict) else {"what": str(e), "why": ""}
        w = str(e.get("what") or "")
        if e.get("id") and e.get("crop"):
            out.append(dict(e))                                    # one place each, with its own picture: never merged
            continue
        if e.get("line"):                                          # already whole words
            k = (e["line"], e.get("track"))
            if k not in seen:
                seen.add(k)
                out.append(dict(e))
            continue
        row = None
        if w.startswith("sleeve sheet"):
            row = {"what": f"The sleeve drawing for {_level_plain(e.get('level'))}",
                   "why": "was not used: no plan for that floor matched it, so its holes are not compared."}
        else:
            for key, what, why in _PLAIN_NC:
                if w == key:
                    row = {"what": what, "why": why}
                    break
        if w.startswith(C.UNDERGROUND):
            row = {"what": "Underground plumbing" + re.sub(r"\.00$", "", w[len(C.UNDERGROUND):]), "why": str(e.get("why") or "")}
        row = row or {"what": w, "why": str(e.get("why") or "")}
        line = _plain_line(w, str(e.get("why") or ""), e.get("level"))
        if line:
            row = dict(row, line=line)
        if e.get("track"):
            row["track"] = e["track"]                       # a line of one set is never merged into, or shown for, the other
        if e.get("style_note"):
            row["style_note"] = e["style_note"]
        k = (row["what"], row["why"], row.get("track"))
        if k not in seen:
            seen.add(k)
            out.append(row)
    return out


def _dates_text_plain(d):  # pragma: no cover
    return ", ".join(d) if d else "no date found"


def merge_inconsistencies(inc: Sequence[dict], floors_words) -> List[dict]:
    """One set of "drawings disagree" lines PER TRACK (the screen filters by track): the counts of the filed set are never added to
    the post-C/O set's, and groups of the two tracks are never clustered together."""
    tracks: List[Any] = []
    for r in inc:
        if r.get("track") not in tracks:
            tracks.append(r.get("track"))
    if len(tracks) <= 1:
        return _merge_inconsistencies_one(inc, floors_words)
    out: List[dict] = []
    for t in tracks:
        for line in _merge_inconsistencies_one([r for r in inc if r.get("track") == t], floors_words):
            if line.get("id") == "riser-sleeve-summary":
                line = dict(line, id=f"riser-sleeve-summary-{t}")
            out.append(line)
    return out


def _riser_plain(tot: Dict[str, int], floors: str, not_told: Sequence[Sequence[Optional[str]]] = ()) -> str:
    """The building in one or two sentences, from the counts of riser_sleeve_differences: "compared" is said only of the pipes that were judged."""
    if "taken" not in tot:
        # a list stored before pipes were matched to holes one by one: its "have a hole" count is not repeated
        n = tot.get("none_within_30", 0)
        return (f"{n} pipe{'s' if n != 1 else ''} on {floors} {'have' if n != 1 else 'has'} no sleeve near {'them' if n != 1 else 'it'} on the sleeve drawing." if n
                else f"The pipes and the sleeve drawing were compared on {floors}.")
    n = sum(tot.get(k, 0) for k in ("taken", "set_away_12_to_30", "none_within_30", "only_other_size", "kind_never_drawn"))
    untold, blank = tot.get("kind_not_told", 0), tot.get("hole_kind_unread", 0)
    marks = tot.get("hole_not_read", 0)
    more = ""
    if untold:
        by: Dict[str, List[str]] = defaultdict(list)
        for q in not_told:
            w = (str(q[0]) if q[0] else "tag not read") + (f", {q[2]}" if q[2] else "")
            if w not in by[str(q[1] or "the plumbing plan")]:
                by[str(q[1] or "the plumbing plan")].append(w)
        where = "; ".join(f"{', '.join(v[:12])}{f' and {len(v) - 12} more' if len(v) > 12 else ''} on {k}" for k, v in by.items())
        more += (f" {untold} more could not be judged, because the drawings do not say which kind of hole {'they need' if untold != 1 else 'it needs'}"
                 + (f": {where}" if where else "") + ".")
    if blank:
        more += f" {blank} {'stand' if blank != 1 else 'stands'} near a hole whose kind could not be read, so whether it is theirs is not known."
    inside = tot.get("in_opening", 0)
    if inside:
        more += f" {inside} {'stand' if inside != 1 else 'stands'} in a floor opening of the structural plan, where a pipe needs no hole of its own."
    if marks:
        more += f" {marks} {'have' if marks != 1 else 'has'} a mark of its colour near that could not be read as a hole, so whether {'they have' if marks != 1 else 'it has'} one is not known."
    judged = tot["risers"] - untold - blank - inside - marks
    if more and not n:
        return (f"{judged} of the {tot['risers']} pipe circles drawn on {floors} were compared with the sleeve drawing, each hole counted for one pipe only."
                if judged else f"None of the {tot['risers']} pipe circles drawn on {floors} could be compared with the holes of the sleeve drawing.") + more
    if n:
        return (f"{n} of the {tot['risers']} pipe circles drawn on {floors} have no hole of their own kind within {MATCH_IN:g} in on the sleeve drawing "
                f"(each floor counted; {tot['matched']} have one)." + more)
    return f"The {tot['risers']} pipe circles drawn on {floors} were compared with the sleeve drawing, each hole counted for one pipe only."


def _said_once(text: str) -> str:
    """Two labels printed side by side are read as one text: "Bathroom Bathroom" is said once."""
    w = str(text).split()
    h = len(w) // 2
    return " ".join(w[:h]) if h and len(w) == 2 * h and [x.lower() for x in w[:h]] == [x.lower() for x in w[h:]] else str(text)


def _same_spot(a: dict, b: dict) -> bool:
    """Whether two pipe groups of two floors are one place: the same set, standing within SAME_SPOT_IN, and no two different tags."""
    return a.get("track") == b.get("track") and str(a.get("floor")) != str(b.get("floor")) \
        and _real_dist({"ppi": a.get("scale_pt_per_in")}, {"ppi": b.get("scale_pt_per_in")}, a["centre_pt"], b["centre_pt"]) <= SAME_SPOT_IN \
        and (not a.get("tag_id") or not b.get("tag_id") or RT.relation(a["tag_id"], b["tag_id"]) not in (None, RT.MAYBE))


def _over_floors(rows: Sequence[dict]) -> List[List[dict]]:
    out: List[List[dict]] = []
    for r in sorted(rows, key=lambda r: _floor_rank(r.get("floor"))):
        for cl in out:
            if not any(str(m.get("floor")) == str(r.get("floor")) for m in cl) and _same_spot(cl[0], r):
                cl.append(r)
                break
        else:
            out.append([r])
    return out


def _tags_words(tags: Sequence[str], most: int = 8) -> str:
    tags = sorted(set(tags), key=lambda t: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", str(t))][1:] or [0])
    return _list_words(tags) if len(tags) <= most else ", ".join(tags[:most]) + f" and {len(tags) - most} more"


def _which_groups(spots: Sequence[Sequence[dict]]) -> Tuple[str, str]:
    """The detail line that names every group of a place that stands for many: the short list of tags says "and 4 more"."""
    tags = sorted({str(m["tag_id"]) for cl in spots for m in cl if m.get("tag_id")})
    bare = sum(1 for cl in spots if not any(m.get("tag_id") for m in cl))
    return ("Which pipe groups", _list_words([_tags_words(tags, most=len(tags))] * bool(tags)
                                             + [f"{bare} whose tag could not be read"] * bool(bare)) + ".")


def _no_hole_item(cl: Sequence[dict], floors_words, *, kind: str, key: Tuple, title: str, place: str, story: Sequence[str], flag: bool,
                  detail: Sequence[Tuple[str, str]], crop: dict, tags: Sequence[str], aside: bool = False) -> dict:
    """The parts every place about missing holes shares: sheets, dates, line-up and how to read the picture."""
    detail = list(detail)
    dates = [", ".join(sorted({d for m in cl for d in (m.get("dates") or {}).get(k, [])})) for k in ("plumbing", "sleeve")]
    if any(dates):
        detail.append(("Printed dates", f"plumbing drawing {dates[0] or 'not found'}; sleeve drawing {dates[1] or 'not found'}. This does not say which one governs."))
    if not all(m.get("proven") for m in cl):
        detail.append(("Line-up", "The plumbing and sleeve drawings are not proven to line up on every one of these floors, so this is only to be checked on site."))
    if not tags:
        detail.append(("Pipe tag", "not read, so this place is named by the rooms round it"))
    detail.append(("In the picture", "The pipes of the plumbing drawing are ringed in pink. The holes of the sleeve drawing are drawn in green on the architect's plan."))
    return plan_clash_more.item(
        kind=kind, key=key, track=cl[0].get("track"), floors=sorted({str(m["floor"]) for m in cl}, key=_floor_rank),
        sheets=list(dict.fromkeys([m["riser"].get("plumbing_sheet") for m in cl] + [m.get("sleeve_sheet") for m in cl]
                                  + [(m.get("a_sheet") or {}).get("sheet_number") for m in cl])),
        title=title, place=place, story=story, status=plan_clash_more.FLAG if flag else plan_clash_more.SITE,
        # a hole that is not there is cut later through a poured slab; one that is drawn off to the side is there
        rank=plan_clash_more.OTHER if aside else plan_clash_more.FIXTURE,
        crop=crop, detail=detail, tag=_tags_words(tags) if tags else None)


def _crop_of_all(rows: Sequence[dict]) -> dict:
    """One picture of several groups of ONE floor: the box that holds them all."""
    c = rows[0]["crop"]
    marks = [m for r in rows for m in r["crop"]["marks"]]
    xs, ys = [m[0] for m in marks], [m[1] for m in marks]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    hw, hh = max(CROP_HALF_PT[0], (max(xs) - min(xs)) / 2 + 60.0), max(CROP_HALF_PT[1], (max(ys) - min(ys)) / 2 + 60.0)
    holes = list(dict.fromkeys(tuple(h) for r in rows for h in r["crop"]["holes"]))
    return dict(c, box=[round(cx - hw, 1), round(cy - hh, 1), round(cx + hw, 1), round(cy + hh, 1)], marks=marks, holes=[list(h) for h in holes])


def _never_drawn_places(rows: Sequence[dict], floors_words) -> Tuple[List[dict], List[dict]]:
    """(places, rows): a kind of pipe the whole set draws no hole for is ONE place for the set, however many groups carry it. Carried by one group
    only it is that group's own missing hole, and its row says so."""
    out: List[dict] = []
    rows = list(rows)
    for t in dict.fromkeys(r.get("track") for r in rows):
        mine = [r for r in rows if r.get("track") == t and any(sl["state"] == "not_drawn" for sl in r["slots"])]
        if not mine:
            continue
        if len(_over_floors(mine)) < 2:
            for r in mine:
                rows[next(n for n, q in enumerate(rows) if q is r)] = dict(
                    r, listed=not r.get("in_concrete"), slots=[dict(sl, state="none") if sl["state"] == "not_drawn" else sl for sl in r["slots"]])
            continue
        slots = [sl for r in mine for sl in r["slots"] if sl["state"] == "not_drawn"]
        what = _list_words(list(dict.fromkeys(_kinds_of(sl) for sl in slots)))
        spots = _over_floors(mine)
        first = _typical_first(mine)[0]
        here = [r for r in mine if str(r["floor"]) == str(first["floor"]) and r["crop"]["page_id"] == first["crop"]["page_id"]]
        n = len(spots)
        blind = any(sl.get("marks_unread") for sl in slots)
        out.append(_no_hole_item(
            mine, floors_words, kind="hole_kind_never_drawn", key=("never", what), flag=False,
            title=f"{'Some pipes have no hole that' if all(not sl.get('kind') for sl in slots) else f'No {what} holes' if all(sl.get('kind') for sl in slots) else f'No hole for {what}'} {'could be read ' if blind else 'is drawn ' if all(not sl.get('kind') for sl in slots) else ''}on any sleeve drawing of this set",
            place=f"{n} pipe group{'s' if n != 1 else ''} with {what} pipes, marked on the picture",
            story=[f"The plumbing drawings draw {n} pipe group{'s' if n != 1 else ''} with {what} pipes; " + (
                f"no {what} hole could be read on the sleeve drawings, and not every mark or sheet of them was read." if blind else
                f"the sleeve drawings of this set draw no {what} hole on any floor."),
                   "Check on site with the plumber before the pour: these holes may be missing, or shown on another drawing."],
            detail=[_which_groups(spots), ("Said once", f"This is one fact about the sleeve drawings, so it is not repeated at each of the {n} place{'s' if n != 1 else ''}.")],
            crop=_crop_of_all(here), tags=[str(m["tag_id"]) for m in mine if m.get("tag_id")]))
    return out, rows


def _empty_area_places(rows: Sequence[dict], floors_words) -> List[dict]:
    """Where the sleeve drawing has no hole at all round several pipe groups: ONE place for that part of the floor, over its floors."""
    by: Dict[Tuple, List[dict]] = defaultdict(list)
    for r in rows:
        by[(r.get("track"), str(r.get("floor")), str((r.get("a_sheet") or {}).get("page_id")), r["area"])].append(r)
    clusters: List[List[List[dict]]] = []
    for k in sorted(by, key=lambda k: (str(k[0]), _floor_rank(k[1]), k[3])):
        for cl in clusters:
            if not any(str(a[0]["floor"]) == k[1] for a in cl) and any(_same_spot(p, q) for p in cl[0] for q in by[k]):
                cl.append(by[k])
                break
        else:
            clusters.append([by[k]])
    out = []
    for cl in clusters:
        every = [r for a in cl for r in a]
        ns = [len(a) for a in cl]
        n = f"{min(ns)}" if min(ns) == max(ns) else f"{min(ns)} to {max(ns)}"
        flag = all(r.get("proven") for r in every)
        first = _typical_first([a[0] for a in cl])[0]
        here = next(a for a in cl if a[0] is first)
        tags = [str(r["tag_id"]) for r in every if r.get("tag_id")]
        ppi = first.get("scale_pt_per_in") or 1.0
        mid = [sum(r["centre_pt"][i] for r in here) / len(here) / ppi for i in (0, 1)]
        out.append(_no_hole_item(
            every, floors_words, kind="no_holes_in_area", key=("area", round(mid[0] / 24), round(mid[1] / 24)), flag=flag,
            title=f"No holes drawn in this part of the floor, where {n} pipe groups stand",
            place=(f"Pipes {_tags_words(tags)}" if tags else "Pipes") + ", marked on the picture",
            story=[f"The sleeve drawing has no hole and no opening of any kind within {NEAR_MAX_IN:g} in of {n} pipe groups that stand together here, and none between them.",
                   "Flag for engineer review before the pour: the holes may be missing, or the sleeve drawing does not cover this part of the floor." if flag else
                   "Check on site with the plumber before the pour: the holes may be missing, or the sleeve drawing does not cover this part of the floor."],
            detail=[_which_groups(_over_floors(every))] + [(f"On {floors_words([str(a[0]['floor'])])}", f"{len(a)} pipe groups, {sum(int(r['pipes']) for r in a)} pipes; the nearest hole of any kind is "
                     + _far_words(min(float(r["empty_in"]) for r in a)) + ".") for a in cl],
            crop=_crop_of_all(here), tags=tags))
    return out


def no_hole_places(inc: Sequence[dict], floors_words) -> List[dict]:
    """The pipe groups with a hole missing, ONE place over all its floors: which tag, which kinds, how far the nearest hole is, and the
    picture (the pipes ringed, the holes of the sleeve drawing in green). A group with no hole at all, on drawings proven to line up,
    is for the engineer; a group that lacks some of its holes is to be settled on site with the plumber. One cause is one place: a kind the
    set never draws, and a part of a floor with no holes at all, are each said once. A floor where the tag of the same pipes could not be
    read belongs to the place too, and is said to be less certain."""
    rows = [r for r in inc if r.get("difference") == "no_sleeve" and r.get("crop")]
    out, rows = _never_drawn_places(rows, floors_words)
    out += _empty_area_places([r for r in rows if r.get("area") is not None], floors_words)
    rows = [r for r in rows if r.get("area") is None]
    clusters = _over_floors([r for r in rows if r.get("listed", True) and not r.get("untold")])
    unsure: Dict[int, List[dict]] = defaultdict(list)
    alone: List[dict] = []
    for r in (r for r in rows if r.get("untold")):
        n = next((n for n, cl in enumerate(clusters) if not any(str(m["floor"]) == str(r["floor"]) for m in cl + unsure[n]) and _same_spot(cl[0], r)), None)
        if n is not None:
            unsure[n].append(r)
        elif r.get("listed"):
            alone.append(r)
    clusters += _over_floors(alone)
    for n_cl, cl in enumerate(clusters):
        first = _typical_first(cl)[0]
        by_state = lambda *st: {str(m["floor"]): [_kinds_of(sl) for sl in m["slots"] if sl["state"] in st] for m in cl}
        lacks, doubt, unk, ver = by_state("none", "taken"), by_state("other_size"), by_state("unread_away"), by_state("one_version")
        mark = by_state("left_out")
        unread_near = _unread_words([sl for m in cl for sl in m["slots"] if sl["state"] in NO_HOLE])
        untold = bool(first.get("untold"))
        aside = not any(lacks.values()) and not any(doubt.values()) and not any(unk.values()) and not any(ver.values()) and not any(mark.values()) and not untold      # every hole is there, but drawn off to the side
        missing = by_state("away") if aside else lacks if any(lacks.values()) else mark if any(mark.values()) else ver if any(ver.values()) else unk if any(unk.values()) else doubt
        common = [w for w in dict.fromkeys(missing[str(first["floor"])]) if all(w in v for v in missing.values())]
        every = list(dict.fromkeys(w for v in missing.values() for w in v))
        bare = all(_is_bare(m["slots"]) for m in cl)
        tags = sorted({str(m["tag_id"]) for m in cl + unsure[n_cl] if m.get("tag_id")})
        kinds = sorted({plan_clash_match.kind_word(k) for m in cl for k in m.get("systems") or []})
        n = max(int(m["pipes"]) for m in cl)
        pipes = f"{n} pipe{'s' if n != 1 else ''}"
        flag = bare and all(m.get("proven") for m in cl)
        what = _list_words(common or every)
        ask = ("Flag for engineer review before the pour: a hole may be missing." if flag else
               "Check on site with the plumber before the pour: a hole may be missing, or meant further away.")
        if bare:
            title = f"{'A pipe' if n == 1 else 'Pipes'} with no hole near on the sleeve drawing"
            one = (f"The plumbing drawing draws {pipes} here ({_list_words(kinds) or 'the tag does not say what kind'}); the sleeve drawing has no "
                   + ("hole for any pipe" if untold else f"hole of {'that kind' if len(kinds) == 1 else 'those kinds'}") + f" within {NEAR_MAX_IN:g} in.")
        elif untold:
            few = sorted({m["slots"][0]["near_holes"] for m in cl})
            got = f"{few[0]}" if len(few) == 1 else f"{few[0]} to {few[-1]}"
            title = "Fewer holes than pipes near"
            one = (f"The plumbing drawing draws {pipes} here, and the tag does not say what kind they are; the sleeve drawing has {'only ' + got if few[-1] else 'no'} pipe "
                   f"hole{'s' if few[-1] != 1 else ''} within {NEAR_MAX_IN:g} in.")
        elif aside:
            ds = [sl["nearest_in"] for m in cl for sl in m["slots"] if sl["state"] == "away" and _kinds_of(sl) in (common or every)]
            lo, hi = f"{min(ds):.0f}", f"{max(ds):.0f}"
            off = f"{lo} in" if lo == hi else f"{lo} to {hi} in"
            title = f"Hole for {what} drawn {off} from the pipes" + ("" if common else " on some floors")
            one = f"The plumbing drawing draws {pipes} here ({_list_words(kinds)}); the sleeve drawing draws the hole for {what} {off} away from them."
            ask = "Check on site with the plumber before the pour: which of the two places is right."
        elif not any(lacks.values()) and any(mark.values()):
            title = f"Mark near the pipes for {what} could not be read as a hole" + ("" if common else ", on some floors")
            one = (f"The plumbing drawing draws {pipes} here ({_list_words(kinds) or 'the tag does not say what kind'}); the sleeve drawing has a mark in the colour of these pipes "
                   f"within {NEAR_MAX_IN:g} in, and it could not be read as a hole.")
            ask = "Check on site with the plumber before the pour whether that mark is the hole for these pipes."
        elif not any(lacks.values()) and any(ver.values()):
            nv = max(sl.get("versions") or 2 for m in cl for sl in m["slots"] if sl["state"] == "one_version")
            title = f"Hole for {what} is " + ("on only one of the two sleeve drawings" if nv == 2 else "not on every sleeve drawing of the floor") + ("" if common else ", on some floors")
            one = (f"The plumbing drawing draws {pipes} here ({_list_words(kinds)}). The set holds {'two' if nv == 2 else nv} sleeve drawings of this floor, and "
                   + (f"only one of them has the hole for {what} here." if nv == 2 else f"not all of them have the hole for {what} here."))
            ask = "Ask which sleeve drawing is current before the pour."
        elif not any(lacks.values()) and any(unk.values()):
            title = f"No hole that says it is for {what}" + ("" if common else ", on some floors")
            one = f"The plumbing drawing draws {pipes} here ({_list_words(kinds)}); the sleeve drawing has no hole for {what} within {NEAR_MAX_IN:g} in that says so."
            ask = "Check on site with the plumber before the pour which pipe that hole is for."
        elif not any(lacks.values()):
            title = f"The only hole near the pipes for {what} may be for a fixture" + ("" if common else ", on some floors")
            one = f"The plumbing drawing draws {pipes} here ({_list_words(kinds)})." + _doubt_words(cl)
            ask = "Check on site with the plumber before the pour whether these pipes still need a hole of their own."
        else:
            short = any(sl["state"] == "taken" and _kinds_of(sl) in (common or every) for m in cl for sl in m["slots"])
            title = f"{'Not enough holes' if short else 'No hole'} drawn near the pipes for {what}" + ("" if common else " on some floors")
            one = (f"The plumbing drawing draws {pipes} here ({_list_words(kinds)}); within {NEAR_MAX_IN:g} in of them the sleeve drawing has "
                   + (f"fewer holes than pipes for {what}" if short else f"no hole for {what}") + ("." if common else ", not the same on every floor.")
                   + _doubt_words(cl))
        if unread_near and not aside:
            one += f" {unread_near[0].upper()}{unread_near[1:]}: it may be meant for {'this pipe' if n == 1 else 'these pipes'}."
        said: Dict[str, List[str]] = {}
        for m in cl:
            said.setdefault(holes_words(m["slots"]), []).append(str(m["floor"]))
        detail = [(f"Sleeve drawing, {floors_words(sorted(f, key=_floor_rank))}", w) for w, f in said.items()]
        maybe = sorted({w for m in cl for w in m.get("drops_open") or ()})
        if maybe:
            detail.append(("Called a drop on the plan", f"{_list_words(maybe)}. Such a pipe may end at its fixture here and need no hole: the sleeve drawing keeps its hole until that is confirmed."))
        lacking = {h for m in cl for sl in m["slots"] if sl["state"] in NO_HOLE for k in sl["kinds"] for h in plan_clash_match.RISER_TO_SLEEVE.get(k, ())}
        for w in dict.fromkeys(other_sizes_words({k: v for k, v in (m.get("other_sizes") or {}).items() if k in lacking}) for m in cl):
            if w:
                detail.append(("Holes not counted", w[:1].upper() + w[1:] + "."))
        extra = sorted(unsure[n_cl], key=lambda m: _floor_rank(m["floor"]))
        if extra:
            on = floors_words([str(m["floor"]) for m in extra])
            ask += f" On {on} the same pipes are drawn but their tag could not be read: look there too."
            for m in extra:
                near = max((sl.get("near_holes") or 0 for sl in m["slots"]), default=0)
                detail.append((f"Less certain, {floors_words([str(m['floor'])])}", f"{m['pipes']} pipe{'s are' if m['pipes'] != 1 else ' is'} drawn at this place, with a tag that does "
                               f"not say what kind they are; the sleeve drawing has {_some(near)} pipe hole{'s' if near != 1 else ''} within {NEAR_MAX_IN:g} in."))
        by = _sides_of(dict(first, frame={"polygon_a": [[e["x"], e["y"]] for e in first["entries"]]}))
        rooms = list(dict.fromkeys(([by["kind"].split()[0].capitalize()] if by.get("kind") else []) + [_said_once(b_["text"]) for b_ in by["by"]]))
        c = first["centre_pt"]
        ppi = first.get("scale_pt_per_in") or 1.0
        it = _no_hole_item(
            cl + extra, floors_words, kind="pipes_without_hole", key=(tags or "", round(c[0] / ppi / 24), round(c[1] / ppi / 24)), title=title,
            place=f"Pipes{' ' + ', '.join(tags) if tags else ''}" + (f", by {_list_words(rooms)}" if rooms else ", marked on the picture"),
            story=[one, ask], flag=flag, detail=detail, crop=first["crop"], tags=tags, aside=aside)
        it["less_certain_floors"] = [str(m["floor"]) for m in extra]
        out.append(it)
    return out


def _doubt_words(cl: Sequence[dict]) -> str:
    """" The only drain holes near are two 10 in holes about 10 in away, which look like they are for a tub ...": the holes near these pipes
    that are of a size not counted for pipes, where they are the only ones of their kind. '' when there are none."""
    by: Dict[str, Dict[Any, List[dict]]] = {}
    floors: Dict[str, set] = defaultdict(set)
    for m in cl:
        for sl in m["slots"]:
            if sl["state"] == "other_size":
                floors[_kinds_of(sl)].add(str(m["floor"]))
                for b in sl.get("beside") or []:
                    by.setdefault(_kinds_of(sl), {}).setdefault(b["size_in"], []).append(b)
    out = ""
    for kind, sizes in by.items():
        words, n = _beside_words([{"size_in": k, "n": max(b["n"] for b in bs), "nearest_in": min(b["nearest_in"] for b in bs),
                                   "furthest_in": max(b["furthest_in"] for b in bs)} for k, bs in sizes.items()])
        where = "" if len(floors[kind]) == len({str(m["floor"]) for m in cl}) else " on some floors"
        out += f" The only {kind} hole{'s' if n != 1 else ''} near{where} {'are' if n != 1 else 'is'} {words}, which {_look_like(n)}."
    return out


def _difference_plain(r: dict, floors_words) -> str:
    thing = _STRUCT_WORD.get(r.get("element"), "part").replace("concrete ", "")
    names = {"structural sheet": "structural plan", "sleeve sheet": "sleeve drawing"}
    on = r.get("drawn_on") or "structural sheet"
    other = "sleeve sheet" if on == "structural sheet" else "structural sheet"
    fls = sorted({str(f).replace("FLOOR_", "") for f in r.get("floors") or [r.get("floor")] if f}, key=_floor_rank)
    where = f" ({floors_words(fls)})" if fls else ""
    if r.get("together"):
        return r["together"]
    if r.get("how"):
        at = f"A {thing}" + (f" {r['place']}" if r.get("place") else "") + where
        far, sizes = r.get("off_in"), r.get("sizes") or {}
        if r["how"] == "missing":
            return f"{at} is on the {names[on]} and not on the {names[other]}."
        said = (f"{at} is {sizes.get('structural sheet')} on the structural plan and {sizes.get('sleeve sheet')} on the sleeve drawing" if r["how"] == "size" else
                f"{at} is drawn about {far:.0f} in to the side on one of the two drawings, the structural plan and the sleeve drawing" if r["how"] == "moved" else
                f"{at}: the {names[on]} draws it up to {far:.0f} in past the concrete of the {names[other]}")
        return said + (f". The two drawings can be laid on each other to about {r['line_up_in']:.0f} in, so this may be no difference at all." if r.get("within") else ".")
    how = "not on" if "does not cover" in str(r.get("message")) else "only partly on"
    return f"A {thing} on the {names[on]} is {how} the {names[other]}{where}."


def _within_line_up(rows: Sequence[dict], floors_words) -> dict:
    """Several columns and walls that two sheets draw no further apart than the sheets can be laid on each other: one line for the drawing. A whole
    sheet that lies an inch off would else make a line of every member."""
    from collections import Counter
    n = Counter(_STRUCT_WORD.get(r.get("element"), "part").replace("concrete ", "") for r in rows)
    fls = sorted({str(f).replace("FLOOR_", "") for r in rows for f in r.get("floors") or [r.get("floor")] if f}, key=_floor_rank)
    at = list(dict.fromkeys(str(r["place"]) for r in rows if r.get("place")))
    words = _list_words([f"{c} {w}{'s' if c != 1 else ''}" for w, c in n.items()])
    return dict(rows[0], place=None, floors=fls, together=(
        f"{words} on {floors_words(fls)} are drawn up to {max(r['off_in'] for r in rows):.0f} in apart on the structural plan and the sleeve drawing: "
        f"{'; '.join(at[:6])}{f'; and {len(at) - 6} more places' if len(at) > 6 else ''}. The two drawings can be laid on each other to about "
        f"{max(r['line_up_in'] for r in rows):.0f} in, so this may be no difference at all."),
        detail=". ".join(dict.fromkeys(str(r.get("detail")) for r in rows)))


def _merge_inconsistencies_one(inc: Sequence[dict], floors_words) -> List[dict]:
    """The "drawings disagree" lines for the reader: ONE summary line for the building (riser against sleeve counts added
    over the floors); riser groups with no sleeve within 30 in merged over floors by place and kinds; structure members as
    stored (already one per member). Returns [{"id", "level", "track", "where", "note"}]."""
    out: List[dict] = []
    near: Dict[Tuple, List[dict]] = defaultdict(list)
    for r in inc:
        if r.get("how") and r.get("within"):
            near[tuple(r.get("floors") or [r.get("floor")])].append(r)
    put = {id(r): (_within_line_up(v, floors_words) if n == 0 else None) for v in near.values() if len(v) > 1 for n, r in enumerate(v)}
    inc = [q for r in inc for q in [put.get(id(r), r)] if q is not None]
    summ = [r for r in inc if r.get("difference") == "summary"]
    if summ:
        new = all("taken" in (r.get("counts") or {}) for r in summ)
        keys = sorted({k for r in summ for k in (r.get("counts") or {})})
        tot = {k: sum((r.get("counts") or {}).get(k, 0) for r in summ) for k in keys}
        fl = floors_words(sorted({str(r.get("floor")).replace("FLOOR_", "") for r in summ}, key=_floor_rank))
        note = f"Pipes against the sleeve drawing, {fl}, counted over all floors: {tot.get('risers', 0)} drawn pipes"
        if new:
            note += (f" in {tot['groups']} groups; {_count_sentence(tot)}. {tot['groups_matched']} of the {tot['groups']} groups have a hole for every pipe. "
                     "Each hole is counted for one pipe only")
            if any(r.get("hot_water_on_water_holes") for r in summ):
                note += (". The sleeve drawings draw no hole for hot water anywhere, so a hot water pipe is compared with the water holes, "
                         "each still with a hole of its own")
            for w in dict.fromkeys(other_sizes_words(r.get("other_sizes")) for r in summ):
                note += f". Not counted: {w}" if w else ""
            if tot.get("in_structure"):
                note += f". {tot['in_structure']} of these pipes are in or touching concrete and are listed above"
            if tot.get("groups_listed"):
                note += ". The places where a hole is missing are listed with their pictures"
        else:
            note += (f"; {tot.get('none_within_30', 0)} have none within {NEAR_MAX_IN:g} in. How many have a hole of their own is not said: "
                     "this list is from an older check, run it again")
        out.append({"id": "riser-sleeve-summary", "level": None, "track": summ[0].get("track"), "where": fl,
                    "plain": _riser_plain(tot, fl, [q for r in summ for q in r.get("not_told") or []]) + _ended_plain([w for r in summ for w in r.get("drops_end") or ()]),
                    "action": "The places where a hole is missing are in the list above." if tot.get("groups_listed") else "", "note": note + ". Two drawings differ: nothing here is a clash"})
    groups = [r for r in inc if r.get("difference") == "no_sleeve" and not r.get("crop")]      # with a picture they are places (no_hole_places)
    cl: List[List[dict]] = []
    for r in groups:
        for c in cl:
            f = c[0]
            # one place over several floors: two groups on the SAME floor are two places, whatever the distance
            if f.get("systems") == r.get("systems") and not any(str(x.get("floor")) == str(r.get("floor")) for x in c) \
                    and math.hypot(f["centre_pt"][0] - r["centre_pt"][0], f["centre_pt"][1] - r["centre_pt"][1]) <= PLACE_MERGE_PT:
                c.append(r)
                break
        else:
            cl.append([r])
    # a riser group with no sleeve near it is a line in the building summary, not a place of its own: the sleeve may be in the
    # next chase, and the plumbing notes say pipe places are approximate
    if cl and out:
        bits = []
        for c in cl:
            f = c[0]
            fls = sorted({str(x.get("floor")).replace("FLOOR_", "") for x in c}, key=_floor_rank)
            ns = [x["nearest_in"] for x in c if x.get("nearest_in") is not None]
            how = (f"the nearest sleeve of those kinds is about {min(ns) / 12:.0f} ft away" if ns else "no sleeve of those kinds is drawn")
            bits.append(f"{max(x.get('pipes', 0) for x in c)} pipes ({_list_words(f.get('systems') or []) or 'kind not told'}) on {floors_words(fls)}, {how}")
        out[0]["note"] += ". Groups with no sleeve within " + f"{NEAR_MAX_IN:g} in: " + "; ".join(bits) + \
            ". The sleeve may be in the next chase or missing; confirm with the engineer"
    elif cl:
        for c in cl:
            f = c[0]
            fls = sorted({str(x.get("floor")).replace("FLOOR_", "") for x in c}, key=_floor_rank)
            out.append({"id": f.get("flag_id"), "level": None, "track": f.get("track"), "where": f"{floors_words(fls)}",
                        "plain": f"{max(x.get('pipes', 0) for x in c)} pipes on {floors_words(fls)} have no sleeve near them on the sleeve drawing.",
                        "note": f"{max(x.get('pipes', 0) for x in c)} drawn pipes on {floors_words(fls)} have no sleeve within {NEAR_MAX_IN:g} in on the sleeve drawing"})
    for r in inc:
        if r.get("difference") in ("summary", "no_sleeve"):
            continue
        out.append({"id": r.get("flag_id"), "level": r.get("level"), "track": r.get("track"),
                    "where": f"{(r.get('a_sheet') or {}).get('sheet_number')}", "note": (r.get("message") or "") + ": " + (r.get("detail") or ""),
                    **({"plain": _difference_plain(r, floors_words),
                        "action": "Check on site." if r.get("within") else "Ask the engineer which drawing is right."} if r.get("element") else {})})
    return out
