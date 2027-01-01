"""A 3D model of a building, built from a project's own stored plan rows.

For ANY project, one GLB per DRAWING TRACK (the filed set and the owner's
post-CO set are never merged, summed or chosen between: each track's file
says its track). The rows it reads are the ones the glyph pass already
stores, nothing is re-read from a PDF here:

    plan_walls        walls (pieces, type, the viewport's printed scale)
    plan_structural   shear walls, braced frames, bearing walls, posts, beams,
                      headers, joist bays, hold-down zones (polygon_a: the A
                      plan's own display frame)
    plan_stacks       plumbing stacks (footprint_arch: a circle in that frame)
    plan_areas        apartment / room printed-area labels (the label box)
    plan_model3d      one registration row per level's architectural sheet
                      against the track's base level (this module's own
                      pass step, `registration_rows`)

and the LEVEL ELEVATIONS A SECTION PRINTS (plan_floor_to_floor's derived row:
"SECOND FLOOR 112.50' +12'-6\"" ...). Nothing here knows a project.

THE RULES (operator brief 2026-12-14: "accurate means every number shown as
confirmed is provably right from the drawing, and anything not provable is
REFUSED by name with the reason"):

  HEIGHTS  A level's elevation is a printed mark; an element on a level spans
           from that mark to the next printed mark above it. A WALL, POST,
           SHEAR WALL, BRACED FRAME, BEARING WALL AND STACK is drawn level to
           level and its node says "height not confirmed": no stored row
           carries the member's own height, and that drawn height is NEVER a
           quantity. A wall height printed as such on a sheet (a note that
           names the walls' height - `printed_wall_heights`) replaces it for
           walls only, and the node cites the sheet. BEAMS, HEADERS, JOIST
           BAYS, HOLD-DOWN ZONES AND AREA LABELS have no depth in any row
           (a box beam's "10SW10" is a label, not a depth): they are drawn as
           flat outlines at their level's line, never given a thickness,
           but for a beam whose schedule prints its depth.
           FLOOR SLABS (lib.plan_model3d_structure) are as thick as a person
           confirmed, else a thin plate that says so. PIPES, SPRINKLER LINES
           AND DUCTS (lib.plan_model3d_systems) hang as high as they can
           (lib.plan_model3d_heights) and say that no height is printed.
           A project that prints no level marks gets NO model: a named
           refusal.
  PLACEMENT Every element is in the frame of its own level's architectural
           plan. Levels are stacked by plan_sheet.register_offset (the one
           offset rule, with its confidence floors) between each level's
           plan and the track's base level plan. An element on a sheet whose
           registration is missing or refused is LEFT OUT and listed under
           "refused" with the reason; it is never placed approximately.
  SCALE    Feet come from the printed scale of the plan's viewport (a wall
           row's scale_text, 1/4" = 1'-0" is 18 pt per foot). A sheet with no
           single printed scale, or one that differs from the base sheet's,
           has its elements refused.

No database, no network, no PDF here except `registration_rows`, which the
glyph pass calls with its page opener while the PDFs are on disk.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import math
import re
import struct
from collections import defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_model3d_structure as FRAME
from lib import plan_model3d_systems as LINES
from lib import plan_model3d_views as VIEWS
from lib import plan_shafts as SHAFTS
from lib import plan_parts as PARTS
from lib import plan_riser_tags as RT
from lib import plan_scale
from lib import plan_stair_direction

log = logging.getLogger(__name__)

#: where the pass writes its registration rows
COLLECTION = "plan_model3d"
RECORD_REGISTRATION = "model3d_registration"
RECORD_UNAVAILABLE = "model3d_unavailable"
#: one row per sprinkler or mechanical sheet: the lines it draws, placed on the architect's plan (another step of the pass writes them)
RECORD_LINES = "model3d_lines"
#: one row per set of drawings: the ducts, sprinkler and plumbing risers its kept sleeve drawing proves (LINES.risers_of), and which kept reading they are `of`
RECORD_RISERS = "model3d_risers"
#: one row per architectural plan page: the doors and openings read off its drawn swings (`door_rows`, lib.plan_doors)
RECORD_DOORS = "model3d_doors"
#: 2 (2026-12-15): the file can hold STAIR shafts (kind "stair"), drawn only where two floors' stored
#: rows prove one stair at one registered position (stair_shafts). The model is built per request and
#: served no-store, so nothing cached has to rebuild; a file made before this simply has no stairs.
#: 3 (2026-12-16): a stair read from the drawing (lib.plan_stairs) is drawn as its real footprint, with its
#: tread lines as a second node of kind "stair treads"; a label-only stair keeps the thin marker.
#: 4 (2026-12-21): every wall row the app read is drawn, not only the ones whose length a printed room area proves:
#: an unproven wall keeps its own status ("unproven", material wall_read), a window band its own ("window"), and a
#: wall drawn off the axes is drawn as its true rotated shape. Walls are trimmed where they overlap. Doors (kind
#: "door") are drawn at a gap in the walls only where the plan draws a swing there; a gap with no swing and no
#: wall drawn across it is an "opening". Both come from the page's own drawing (`door_rows`), stored in this
#: collection; a project whose pass ran before this has walls drawn the new way and no doors until it runs again.
#: 5 (2026-12-24): a storey row records whether its position is proven, and so does every row drawn on it.
#: 6 (2026-12-29): the building's systems and its slabs: the runs of the plumbing sheets, sprinkler lines and ducts (lib.plan_model3d_systems), each riser's
#: system and size, beams as deep as the schedule prints them, a plate for each floor (lib.plan_model3d_structure). All but sprinkler lines and ducts come
#: from rows stored before this.
MODEL_VERSION = 6
#: a storey row from before this version says nothing of whether its position is proven
PROOF_VERSION = 5

TRACK_LABELS = {"filed": "Filed set", "post_co": "Owner's set after the CO"}

# ── what is drawn, and in what plain colour ────────────────────────────────

#: kind -> (r, g, b, a). Plain colours by kind, nothing else.
COLOURS: Dict[str, Tuple[float, float, float, float]] = {
    "wall": (0.62, 0.62, 0.66, 1.0),
    "shear_wall": (0.85, 0.15, 0.15, 1.0),
    "braced_frame": (0.95, 0.45, 0.10, 1.0),
    "bearing_wall": (0.55, 0.30, 0.65, 1.0),
    "post": (0.10, 0.25, 0.80, 1.0),
    "beam": (0.10, 0.55, 0.55, 1.0),
    "header": (0.10, 0.70, 0.45, 1.0),
    "joist_bay": (0.90, 0.80, 0.25, 0.55),
    "hold_down": (0.75, 0.10, 0.50, 1.0),
    "stack": (0.15, 0.65, 0.25, 1.0),
    "area": (0.55, 0.80, 0.95, 0.45),
    "stair": (0.50, 0.30, 0.12, 0.45),
    "stair_treads": (0.18, 0.10, 0.04, 1.0),
    # a wall read from the drawing whose length no printed room area confirms; a window band; a door leaf; an opening
    "wall_read": (0.92, 0.80, 0.62, 1.0),
    "window": (0.55, 0.75, 0.95, 0.55),
    "door": (0.55, 0.34, 0.14, 1.0),
    "opening": (0.30, 0.78, 0.45, 0.55),
    "column": (0.62, 0.62, 0.66, 1.0),
    "apartment": (0.30, 0.45, 0.80, 0.35),
    "floor_slab": (0.78, 0.78, 0.76, 1.0),
    # the systems: a pipe, a sprinkler line or a duct is coloured by what it carries; one whose system is not read keeps its kind's own colour
    "cold water": (0.13, 0.42, 0.90, 1.0), "hot water": (0.88, 0.16, 0.16, 1.0), "hot water return": (0.95, 0.50, 0.38, 1.0),
    "sanitary": (0.45, 0.29, 0.14, 1.0), "vent": (0.42, 0.68, 0.36, 1.0), "sanitary and vent": (0.52, 0.45, 0.20, 1.0),
    "storm": (0.08, 0.55, 0.58, 1.0), "gas": (0.95, 0.76, 0.10, 1.0), "drain": (0.35, 0.35, 0.30, 1.0),
    "sprinkler": (0.86, 0.10, 0.42, 1.0), "standpipe": (0.62, 0.05, 0.25, 1.0),
    "supply air": (0.35, 0.62, 0.86, 1.0), "return air": (0.56, 0.44, 0.80, 1.0), "exhaust air": (0.70, 0.62, 0.45, 1.0),
    "outside air": (0.30, 0.78, 0.72, 1.0),
    "pipe_run": (0.45, 0.50, 0.55, 1.0), "sprinkler_run": (0.86, 0.10, 0.42, 1.0), "duct_run": (0.60, 0.66, 0.72, 1.0),
    "sprinkler_riser": (0.86, 0.10, 0.42, 1.0), "duct_riser": (0.60, 0.66, 0.72, 1.0),
    "electric_riser": (0.76, 0.09, 0.56, 1.0), "pipe_riser": (0.45, 0.50, 0.55, 1.0), "other_riser": (0.40, 0.40, 0.44, 1.0),
}
#: A wall is coloured by its type, one plain hue per type (walls are grey,
#: untyped walls a lighter grey); the node keeps the type as text.
WALL_UNTYPED = (0.80, 0.80, 0.80, 1.0)

#: the structural elements this module draws as SOLIDS level to level
SOLID_STRUCTURE = ("shear_wall", "braced_frame", "bearing_wall", "post", "column")
#: and as FLAT outlines at the level line (no depth in any stored row)
FLAT_STRUCTURE = ("beam", "header", "joist_bay", "hold_down")

#: the names a person sees (node extras, element counts, the refused list)
PLAIN = {"wall": "wall", "shear_wall": "shear wall", "braced_frame": "braced frame",
         "bearing_wall": "bearing wall", "post": "structural post", "beam": "beam", "header": "header",
         "joist_bay": "joist bay", "hold_down": "hold-down zone", "stack": "plumbing stack",
         "area": "area label", "stack_tag": "stack tag", "stair": "stair",
         "stair_treads": "stair treads", "door": "door", "opening": "opening",
         "column": "column", "apartment": "apartment label", "floor_slab": "floor slab", **LINES.KINDS}


def plain(kind: str) -> str:
    return PLAIN.get(kind, str(kind).replace("_", " "))


HEIGHT_NOT_CONFIRMED = "height not confirmed"
LEVEL_TO_LEVEL = "drawn level to level - " + HEIGHT_NOT_CONFIRMED
FLOOR_TO_FLOOR = "drawn floor to floor, as confirmed - not a clear wall height"
FLOOR_TO_FLOOR_TOLERANCE_IN = 0.25


def read_floor_to_floor(doc: Any) -> Optional[dict]:
    """The project's confirmed floor-to-floor height from whatever settings
    document the caller found (the project row's `plan_settings`, or the
    settings row itself): {"inches", "confirmed_by", "confirmed_at"} or None.
    Read defensively - a missing, empty or non-numeric value is "unset"."""
    if not isinstance(doc, dict):
        return None
    node = doc.get("plan_settings") if isinstance(doc.get("plan_settings"), dict) else doc
    try:
        inches = float(node.get("floor_to_floor_in"))
    except (TypeError, ValueError):
        return None
    if not inches > 0:
        return None
    by = node.get("confirmed_by")
    if isinstance(by, dict):
        by = by.get("name") or by.get("email")
    return {"inches": inches, "confirmed_by": str(by) if by else None,
            "confirmed_at": str(node.get("confirmed_at")) if node.get("confirmed_at") else None}


def check_floor_to_floor(lv: dict, ftf: Optional[dict]) -> Dict[str, Any]:
    """{"state": "unset"|"agrees"|"disagrees", "reason"}: the confirmed value
    against the level-to-level spans the printed marks give. All must agree."""
    if not ftf:
        return {"state": "unset"}
    spans = {k: (v["top"] - v["bottom"]) * 12.0 for k, v in lv["levels"].items()}
    bad = {k: h for k, h in spans.items() if abs(h - ftf["inches"]) > FLOOR_TO_FLOOR_TOLERANCE_IN}
    if not bad:
        return {"state": "agrees"}
    return {"state": "disagrees",
            "reason": (f"the confirmed floor-to-floor height is {ftf['inches']:g} in, but the printed level marks "
                       f"({lv['basis']}) give " + ", ".join(f"{k} {h:g} in" for k, h in sorted(bad.items()))
                       + ": which is right is not decided here")}
FLAT_OUTLINE = "flat outline at the level line - no depth printed"


def _flat_words(s: dict) -> str:
    """What is said of the depth of a flat outline: the beam schedule's, where the row has it (lib.plan_scheduled_beams)."""
    at = s.get("attrs") or {}
    if at.get("schedule") and at.get("depth_in"):
        return f"flat outline at the level line - {float(at['depth_in']):g} in deep by the {at['schedule']}, how high it hangs is not drawn"
    if at.get("schedule") and at.get("depth_why"):
        return f"flat outline at the level line - {at['depth_why']}, so none is given here"
    named = FRAME.member_depth(at) if s.get("element") == "joist_bay" else None
    if named:
        return f"flat outline at the level line - {named[0]:g} in deep as its size {named[1]} says, how high it hangs is not drawn"
    return FLAT_OUTLINE


#: A STAIR SHAFT is drawn only when the stored rows prove it (see stair_shafts). Two floors' readings of
#: one stair agree when they sit within this many inches of each other on the registered plans: the
#: tolerance plan_clash uses for "two floors agree where one stack stands" (AGREE_IN), itself
#: plan_registration.TOL_WALL_SIDE_IN. Not a new number.
STAIR_NAME = re.compile(r"^\s*(?:STAIRS?|STAIRWAYS?|STAIRCASES?)\s*(?P<id>[A-Z0-9]{0,3})\s*$", re.I)
#: Two floors' OUTLINES of one stair agree when at least this fraction of the SMALLER one lies inside the other.
#: Not a centroid test: a floor that shows only part of a flight (the first floor's plan cuts a stair above it
#: short) has a centroid feet away from its neighbour's and is still the same stair, its outline lying wholly in
#: the other's; and a stair shifted by more than half its own size overlaps by less than this and is refused. The
#: registration tolerance above stays the rule for a stair that is only a position (a label, a point).
STAIR_OVERLAP_MIN = 0.5
STAIR_OUTLINE_BASIS = ("the footprint of the stair's drawn flights as read from the plan (first tread line to last, "
                       "across the tread length) - not the enclosure, and no landing or stair wall is read")
STAIR_OUTLINE_HEIGHT = ("a translucent shaft over the read outline from this floor's printed level mark to the next "
                        "floor's - no risers, landings or steps are drawn that the drawing does not show")
STAIR_TREADS_HEIGHT = "the tread lines as the plan draws them, at the lower floor line - no riser heights are drawn"
#: a drawn tread line, as a thin strip: half its width and its height, feet. Fixed: they say nothing about the stair.
STAIR_TREAD_HALF_FT = 0.04
STAIR_TREAD_H0_FT, STAIR_TREAD_H1_FT = 0.02, 0.08
STAIR_FOOTPRINT = ("a position marker at the printed stair label - where the drawings name the stair; "
                   "its size is not read, so the marker is a thin pole and a small disc at each floor, not the stair's outline")
STAIR_HEIGHT = ("a pole from this floor's printed level mark to the next floor's - not a stair run, "
                "no steps or landings are drawn")
#: the marker's own sizes, feet. Fixed on purpose: they say nothing about the stair.
STAIR_POLE_R_FT = 0.2
STAIR_DISC_R_FT = 1.0
STAIR_DISC_T_FT = 0.08


def _stair_agree_in() -> float:
    from lib import plan_registration as _reg
    return float(_reg.TOL_WALL_SIDE_IN)


STAIR_AGREE_IN = _stair_agree_in()

#: a registered offset can only be taken between plans at one scale
_PPF_TOL = 1e-6


# ══════════════════════════════════════════════════════════════════════════
# scale
# ══════════════════════════════════════════════════════════════════════════

_SCALE = re.compile(
    r"(?P<n>\d+)(?:\s*/\s*(?P<d>\d+))?\s*(?:\"|”|''|IN\.?)?\s*=\s*"
    r"(?P<ft>\d+)\s*'\s*(?:-?\s*(?P<in>\d+)\s*(?:\"|”|'')?)?", re.I)


def points_per_foot(scale_text: Optional[str]) -> Optional[float]:
    """Page points per real foot from a printed scale note: 1/4" = 1'-0" is
    18. None when the text is not a plain inches-to-feet scale."""
    m = _SCALE.search(str(scale_text or "").replace("″", '"').replace("′", "'"))
    if not m:
        return None
    paper_in = int(m.group("n")) / (int(m.group("d")) if m.group("d") else 1)
    real_ft = int(m.group("ft")) + (int(m.group("in")) / 12.0 if m.group("in") else 0.0)
    if paper_in <= 0 or real_ft <= 0:
        return None
    return 72.0 * paper_in / real_ft


def verified_stair_scales(stair_rows: Sequence[dict], plan_of: Callable[[dict], str] = lambda r: str(r.get("page_id"))) -> Dict[str, set]:
    """{plan: {points per foot}} from the stair rows whose scale plan_stairs VERIFIED against the drawing's
    own printed dimensions (scale_verified). A printed note alone is never taken, and a page whose verified
    stairs print two different scales gets two values (so it has no single scale and is refused)."""
    out: Dict[str, set] = defaultdict(set)
    for r in stair_rows:
        if r.get("record_type") != "stair":
            continue
        p = r.get("payload") or {}
        if p.get("kind") != "stair" or not p.get("scale_verified"):
            continue
        ppf = points_per_foot(p.get("scale_text"))
        if ppf:
            out[plan_of(r)].add(round(ppf, 6))
    return dict(out)


# ══════════════════════════════════════════════════════════════════════════
# levels: printed marks only
# ══════════════════════════════════════════════════════════════════════════

#: the floors under the ground, by the word a drawing prints. The rest of the app files a basement under CELLAR; here each is a floor of its own.
_UNDER = (("SUB_CELLAR", r"SUB[\s-]*CELLAR", "Sub-cellar"), ("SUB_BASEMENT", r"SUB[\s-]*BASEMENT", "Sub-basement"),
          ("CELLAR", r"(?<!SUB)(?<!SUB[\s-])CELLAR", "Cellar"), ("BASEMENT", r"(?<!SUB)(?<!SUB[\s-])BASEMENT", "Basement"))
_UNDER_LABEL = {tok: label for tok, _rx, label in _UNDER}
_TOP_LABEL = {"BULKHEAD_TOP": "Top of the bulkhead"}


def _under_name(text: Any) -> Optional[str]:
    """The ONE floor under the ground a name or a sheet's title names, by its own word; None when it names none, two, or a floor above as well."""
    t = str(text or "").upper()
    hit = [tok for tok, rx, _label in _UNDER if re.search(rx, t)]
    if len(hit) != 1:
        return None
    from lib.plans.level_suggestion import tokens_in
    return hit[0] if set(tokens_in(t)[0]) <= {"CELLAR", "SUB_CELLAR"} else None


def level_words(level: Any) -> str:
    """A level's name, as a person reads it: "1st Floor", "Level 2" of a sheet that says no floor, "Sub-cellar", "Basement"."""
    from lib.plan_floor_to_floor import level_label
    from lib.plans.level_suggestion import LABELS
    if re.fullmatch(r"LEVEL_\d+", str(level)):
        return f"Level {str(level)[6:]}"
    said = _UNDER_LABEL.get(str(level)) or _TOP_LABEL.get(str(level)) or level_label(level) or LABELS.get(level) or str(level)
    return said.replace("_", " ").capitalize() if said == str(level) else said


def resolve_levels(level_record: Optional[dict]) -> Dict[str, Any]:
    """{"ok": True, "levels": {token: {bottom, top, bottom_mark, top_mark,
    first_storey_from_datum}}, "marks": [...], "sheet": str, "basis": str} or
    {"ok": False, "reason": str}.

    `level_record` is plan_floor_to_floor's derived row (record_type
    "levels"): the marks a SECTION prints, already checked against every
    other page that prints the same names. A level's bottom is its own mark;
    its top is the next printed mark above. A first floor with no FIRST FLOOR
    mark is the storey from the lowest mark when that mark is a datum with no
    level of its own (ruling 48: "BASE PLANE to SECOND FLOOR", named as
    printed), and from nothing otherwise."""
    if not level_record:
        return {"ok": False, "reason": "no level marks with elevations could be read in the project's drawings (it takes a section that "
                                       "prints the elevation of two named floors; heights between floors alone are not enough)"}
    p = level_record.get("payload") or {}
    if p.get("why") and p.get("named_only"):        # floors with an elevation were found, and what is short of their proof is said
        return {"ok": False, "reason": "the elevations printed at the floors on " + str(level_record.get("sheet_number") or "the section")
                                       + " could not be proven, so they are not used: " + str(p["why"])}
    if p.get("why"):
        return {"ok": False, "reason": "the printed level marks do not agree: " + str(p["why"])}
    marks = [m for m in p.get("levels") or [] if m.get("elevation_ft") is not None]
    if len(marks) < 2:
        return {"ok": False, "reason": "fewer than two level marks are printed"}
    marks = sorted((dict(m) for m in marks), key=lambda m: float(m["elevation_ft"]))
    for i, m in enumerate(marks):
        own = _under_name(m.get("name"))
        # (a sub-cellar mark right under the 2nd floor is the lowest mark of a first storey, not a floor)
        if own and (m.get("token") or (i + 1 < len(marks) and marks[i + 1].get("token") != "FLOOR_2")):
            m["token"] = own
    sheet = str(level_record.get("sheet_number") or level_record.get("file_name") or "a section")
    out: Dict[str, Dict[str, Any]] = {}
    # a pair the section could not state (a printed level between them was not read): the lower level's
    # top is NOT the next mark we read, so it is not drawn, and it is named as missing
    cut = {u.get("from"): str(u.get("why") or "a level between could not be read") for u in p.get("unread_between") or []}
    gapped: Dict[str, Dict[str, Any]] = {}
    unplaced: List[Dict[str, Any]] = []
    for i, m in enumerate(marks):
        tok = m.get("token")
        if i + 1 >= len(marks):
            continue
        nxt = marks[i + 1]
        if not tok:
            if str(m.get("name") or "") not in NOT_A_STOREY:
                unplaced.append({"name": m.get("name"), "bottom": float(m["elevation_ft"]),
                                 "top": float(nxt["elevation_ft"])})
            continue
        if m.get("name") in cut:
            gapped[tok] = {"bottom": float(m["elevation_ft"]), "why": cut[m.get("name")]}
            continue
        out[tok] = {"bottom": float(m["elevation_ft"]), "top": float(nxt["elevation_ft"]),
                    **({"datum": True} if str(m.get("name") or "") in NOT_A_STOREY else {}),
                    "bottom_mark": _mark_text(m), "top_mark": _mark_text(nxt), "top_token": nxt.get("token"),
                    "first_storey_from_datum": False}
    first = marks[0]
    if (not first.get("token") and "FLOOR_1" not in out and len(marks) > 1
            and marks[1].get("token") == "FLOOR_2"):
        nxt = marks[1]
        out["FLOOR_1"] = {"bottom": float(first["elevation_ft"]), "top": float(nxt["elevation_ft"]),
                          "bottom_mark": _mark_text(first), "top_mark": _mark_text(nxt), "top_token": nxt.get("token"),
                          "first_storey_from_datum": True}
    basis = ("levels as printed on " + sheet + ": "
             + ", ".join(_mark_text(m) for m in marks))
    return {"ok": True, "levels": out, "marks": [_mark_text(m) for m in marks],
            "sheet": sheet, "basis": basis, "gapped": gapped, "unplaced": unplaced}


from lib.plan_isolation import sheet_failed
from lib.plan_floor_to_floor import NOT_A_STOREY  # noqa: E402


def _mark_text(m: dict) -> str:
    return f"{m.get('name')} {float(m['elevation_ft']):.2f}'"


_WALL_HEIGHT_NOTE = re.compile(
    r"(?:(?:WALLS?|PARTITIONS?)\s+(?:HEIGHT|HT\.?)|(?:HEIGHT|HT\.?)\s+OF\s+(?:ALL\s+)?(?:WALLS?|PARTITIONS?))"
    r"\s*(?:IS|ARE|=|:|-)?\s*(?P<tail>.{0,24})", re.I)


def printed_wall_heights(records: Iterable[dict]) -> Dict[str, Any]:
    """A wall height the drawings PRINT AS A WALL HEIGHT: a note that names
    "WALL HEIGHT" / "PARTITION HT." / "HEIGHT OF WALLS" with a dimension
    after it. {"inches": float, "sheets": [...], "text": ...} when every such
    note on every record agrees on one figure; {"inches": None, "why": ...}
    otherwise (none printed, or the notes differ - then none is used).
    Dimension parsing is plan_dimensions'. A ceiling height, a floor-to-floor
    or any other height is not a wall height and is never read here."""
    from lib import plan_dimensions as dims
    found: Dict[float, List[str]] = defaultdict(list)
    texts: Dict[float, str] = {}
    for r in records or []:
        q = str((r or {}).get("quote") or "")
        for m in _WALL_HEIGHT_NOTE.finditer(q):
            f = dims.find(m.group("tail"))
            if not f or not f[0].dims or f[0].dims[0].unit != "in":
                continue
            inches = float(f[0].dims[0].value)
            found[inches].append(str(r.get("sheet_number") or r.get("file_name") or "?"))
            texts.setdefault(inches, m.group(0).strip())
    if not found:
        return {"inches": None, "why": "no sheet prints a wall height"}
    if len(found) > 1:
        return {"inches": None, "why": "the sheets print different wall heights: " +
                "; ".join(f"{k:g} in on {', '.join(sorted(set(v)))}" for k, v in sorted(found.items()))}
    (inches, sheets), = found.items()
    return {"inches": inches, "sheets": sorted(set(sheets)), "text": texts[inches]}


# ══════════════════════════════════════════════════════════════════════════
# geometry -> meshes
# ══════════════════════════════════════════════════════════════════════════

def _facing(p, q, r, n) -> float:
    """(q - p) x (r - p) . n: above 0 when the triangle p, q, r faces along `n`. Plain arithmetic: numpy on three
    numbers at a time was most of the time a real model took to build."""
    ux, uy, uz = q[0] - p[0], q[1] - p[1], q[2] - p[2]
    vx, vy, vz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
    return (uy * vz - uz * vy) * n[0] + (uz * vx - ux * vz) * n[1] + (ux * vy - uy * vx) * n[2]


class Mesh:
    """Triangles of one element: positions (n,3) float32, normals, indices.

    Most elements are one box or one cylinder, and in its own box every one of those is the same shape (`shape_of`). Such a mesh keeps what it is
    (`one`: the shape's name, its two corners, how it is made) and its triangles are only worked out when somebody asks for them."""
    __slots__ = ("_pos", "_nrm", "_idx", "one")

    def __init__(self):
        self._pos: List[Tuple[float, float, float]] = []
        self._nrm: List[Tuple[float, float, float]] = []
        self._idx: List[int] = []
        self.one: Optional[tuple] = None

    def _made(self) -> "Mesh":
        if self.one and not self._pos:
            getattr(self, self.one[3])(*self.one[4])
        return self

    pos = property(lambda self: self._made()._pos, lambda self, v: self._put("_pos", v))
    nrm = property(lambda self: self._made()._nrm, lambda self, v: self._put("_nrm", v))
    idx = property(lambda self: self._made()._idx, lambda self, v: self._put("_idx", v))

    def _put(self, name: str, v: list) -> None:
        self._begin()
        setattr(self, name, v)

    def _begin(self) -> None:
        """Another piece comes to the mesh: it is no longer one simple shape."""
        self._made()
        self.one = None

    def bounds(self) -> Tuple[Sequence[float], Sequence[float]]:
        if self.one:
            return self.one[1], self.one[2]
        return tuple(min(p[k] for p in self._pos) for k in range(3)), tuple(max(p[k] for p in self._pos) for k in range(3))

    def quad(self, a, b, c, d, n):
        """A quad whose triangles face along `n` (winding fixed to it)."""
        self._begin()
        self._quad(a, b, c, d, n)

    def _quad(self, a, b, c, d, n):
        if _facing(a, b, c, n) < 0:
            a, b, c, d = d, c, b, a
        k = len(self._pos)
        for p in (a, b, c, d):
            self._pos.append(tuple(float(x) for x in p))
            self._nrm.append(tuple(float(x) for x in n))
        self._idx += [k, k + 1, k + 2, k, k + 2, k + 3]

    def box(self, x0, x1, y0, y1, z0, z1, bottom: bool = True):
        """glTF axes: x east, y up, z south."""
        if not self._pos and not self.one and x0 < x1 and y0 < y1 and z0 < z1:
            self.one = (("box", bottom), (float(x0), float(y0), float(z0)), (float(x1), float(y1), float(z1)), "_box", (x0, x1, y0, y1, z0, z1, bottom))
            return
        self._begin()
        self._box(x0, x1, y0, y1, z0, z1, bottom)

    def _box(self, x0, x1, y0, y1, z0, z1, bottom):
        P = lambda x, y, z: (x, y, z)  # noqa: E731
        self._quad(P(x1, y0, z0), P(x1, y0, z1), P(x1, y1, z1), P(x1, y1, z0), (1, 0, 0))
        self._quad(P(x0, y0, z0), P(x0, y0, z1), P(x0, y1, z1), P(x0, y1, z0), (-1, 0, 0))
        self._quad(P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1), (0, 1, 0))
        if bottom:      # a wall's underside rests on the floor below: never seen, so a wall leaves it out
            self._quad(P(x0, y0, z0), P(x1, y0, z0), P(x1, y0, z1), P(x0, y0, z1), (0, -1, 0))
        self._quad(P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1), (0, 0, 1))
        self._quad(P(x0, y0, z0), P(x1, y0, z0), P(x1, y1, z0), P(x0, y1, z0), (0, 0, -1))

    def cylinder(self, cx, cz, r, y0, y1, sides: int = 16):
        if not self._pos and not self.one and r > 0 and y0 < y1 and sides % 4 == 0:      # (its ring then touches all four sides of its box)
            self.one = (("cylinder", sides), (cx - r, float(y0), cz - r), (cx + r, float(y1), cz + r), "_cylinder", (cx, cz, r, y0, y1, sides))
            return
        self._begin()
        self._cylinder(cx, cz, r, y0, y1, sides)

    def _cylinder(self, cx, cz, r, y0, y1, sides):
        ring = [(cx + r * math.cos(2 * math.pi * i / sides), cz + r * math.sin(2 * math.pi * i / sides))
                for i in range(sides)]
        for i in range(sides):
            (xa, za), (xb, zb) = ring[i], ring[(i + 1) % sides]
            mx, mz = (xa + xb) / 2 - cx, (za + zb) / 2 - cz
            ln = math.hypot(mx, mz) or 1.0
            self._quad((xa, y0, za), (xb, y0, zb), (xb, y1, zb), (xa, y1, za), (mx / ln, 0, mz / ln))
        for y, ny in ((y1, 1), (y0, -1)):
            c = len(self._pos)
            self._pos.append((cx, y, cz))
            self._nrm.append((0, ny, 0))
            for x, z in ring:
                self._pos.append((x, y, z))
                self._nrm.append((0, ny, 0))
            for i in range(sides):
                a, b = c + 1 + i, c + 1 + (i + 1) % sides
                tri = (c, a, b)
                if _facing(self._pos[tri[0]], self._pos[tri[1]], self._pos[tri[2]], (0, ny, 0)) < 0:
                    tri = (c, b, a)
                self._idx += list(tri)

    def flat(self, pts_xz: Sequence[Tuple[float, float]], y: float):
        """A zero-thickness convex polygon at height y, visible from both sides."""
        self._begin()
        n = len(pts_xz)
        for ny in (1, -1):
            k = len(self.pos)
            for x, z in pts_xz:
                self.pos.append((x, y, z))
                self.nrm.append((0, ny, 0))
            for i in range(1, n - 1):
                tri = (k, k + i, k + i + 1)
                if _facing(self.pos[tri[0]], self.pos[tri[1]], self.pos[tri[2]], (0, ny, 0)) < 0:
                    tri = (k, k + i + 1, k + i)
                self.idx += list(tri)


def _is_convex(pts: Sequence[Tuple[float, float]]) -> bool:
    n, sign = len(pts), 0
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        cx, cy = pts[(i + 2) % n]
        cr = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cr) < 1e-9:
            continue
        s = 1 if cr > 0 else -1
        if sign and s != sign:
            return False
        sign = s
    return n >= 3 and sign != 0


def _signed_volume(m: Mesh) -> float:
    p = np.array(m.pos, dtype=float)
    t = np.array(m.idx, dtype=int).reshape(-1, 3)
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


# ══════════════════════════════════════════════════════════════════════════
# the GLB file (standard library + numpy)
# ══════════════════════════════════════════════════════════════════════════

#: A shape is stored in its own box, 0 to 1 a side, on a grid of this many steps: on a 100 ft long part a step is
#: 0.03 mm, so the most a point moves is half that (test_plan_model3d_small_file measures it on every part).
SHAPE_GRID = 1 << 20
#: decimals (feet) of a part's place and size in the file: 0.0002 mm at most
PLACE_DECIMALS = 6
#: two parts are one shape when no point of either would move by more than this (feet: 0.03 mm). Two pipes of one kind
#: differ by the last digits of their arithmetic, never by more
SAME_SHAPE_FT = 1e-4


def shape_of(m: Mesh) -> Tuple[np.ndarray, np.ndarray, np.ndarray, List[float], List[float]]:
    """(positions, normals, indices, place, size): the mesh in its own box, so that place + positions * size is the
    mesh again. Two walls of any length are then the SAME shape, stored once, each node carrying its place and size
    (plain glTF translation and scale: every viewer reads it, and positions stay 32-bit floats because the app's own
    viewer moves them into feet in place, which whole-number positions would not survive). An axis the mesh is flat
    on keeps size 1: a size of 0 would leave the part without a facing."""
    pos = np.array(m.pos, dtype=float)
    lo = np.round(pos.min(0), PLACE_DECIMALS)
    size = np.round(pos.max(0) - lo, PLACE_DECIMALS)
    size[size <= 0] = 1.0
    q = np.round((pos - lo) / size * SHAPE_GRID) / SHAPE_GRID
    # a viewer divides a normal by the size: multiplied here, so that it comes back the way it was
    n = np.array(m.nrm, dtype=float) * size
    n /= np.maximum(np.sqrt((n * n).sum(1, keepdims=True)), 1e-12)
    n = np.round(n * SHAPE_GRID) / SHAPE_GRID
    idx = np.array(m.idx, dtype="<u2" if len(m.pos) < 65536 else "<u4")
    return (q + 0.0).astype("<f4"), (n + 0.0).astype("<f4"), idx, [float(v) for v in lo], [float(v) for v in size]


def write_glb(elements: Sequence[dict], meshes: Sequence[Mesh], *, name: str,
              extras: Dict[str, Any]) -> bytes:
    """glTF 2.0 binary: one node per element (name and extras say what it is),
    grouped under one "LAYER <kind>" node per kind, one material per kind.
    Units feet; X east, Y up (the printed elevation), Z south. A shape that repeats is stored once (`shape_of`)."""
    # three shared buffer views (positions, normals, indices); every mesh's accessor is an offset into one of them.
    # (One view per accessor tripled the file's JSON: with a node for every wall read, that was most of its size.)
    parts = {34962: bytearray(), 34963: bytearray(), 1: bytearray()}     # positions+normals share one; indices another
    accessors: List[dict] = []

    def add(arr: np.ndarray, target: int, ctype: int, typ: str, with_bounds: bool) -> int:
        part = parts[34963] if target == 34963 else parts[34962]
        while len(part) % 4:
            part.append(0)
        acc = {"bufferView": 0 if target == 34962 else 1, "byteOffset": len(part), "componentType": ctype,
               "count": int(len(arr)), "type": typ}
        part.extend(arr.tobytes())
        if with_bounds:
            acc["min"] = [float(x) for x in arr.min(0)]
            acc["max"] = [float(x) for x in arr.max(0)]
        accessors.append(acc)
        return len(accessors) - 1

    def mat_key(e) -> str:
        """The material a node is drawn in: by kind; a wall by what the app can say of it - a window band, a
        wall whose length is not confirmed, a typed wall, an untyped one."""
        if e["kind"] != "wall":
            system = (e.get("extra") or {}).get("system")
            return system if system in LINES.SYSTEMS else e["kind"]
        if e.get("status") == "window":
            return "window"
        if e.get("status") == "unproven":
            return "wall_read"
        return "wall" if e.get("wall_type") else "wall_untyped"

    kinds = sorted({mat_key(e) for e in elements} - {"wall_untyped"})
    materials = []
    for k in kinds:
        r, g, b, a = COLOURS.get(k, (0.7, 0.7, 0.7, 1.0))
        mat: Dict[str, Any] = {"name": k, "pbrMetallicRoughness": {
            "baseColorFactor": [r, g, b, a], "metallicFactor": 0.0, "roughnessFactor": 0.9},
            "doubleSided": True}
        if a < 1.0:
            mat["alphaMode"] = "BLEND"
        materials.append(mat)
    mat_of = {k: i for i, k in enumerate(kinds)}
    untyped_mat = len(materials)
    materials.append({"name": "wall_untyped", "pbrMetallicRoughness": {
        "baseColorFactor": list(WALL_UNTYPED), "metallicFactor": 0.0, "roughnessFactor": 0.9},
        "doubleSided": True})
    mat_of["wall_untyped"] = untyped_mat

    nodes: List[dict] = []
    meshes_j: List[dict] = []
    groups: Dict[str, List[int]] = {}
    stored: Dict[tuple, int] = {}          # the bytes of an array -> its accessor: an array is in the file once
    shapes: Dict[tuple, List[tuple]] = {}  # about what a shape looks like -> the stored shapes that look like that
    mesh_of: Dict[tuple, int] = {}         # (positions, normals, indices, material) -> its mesh

    simple: Dict[tuple, Tuple[int, int, int]] = {}        # the plain box and the plain cylinder, once they are in the file

    def once(arr: np.ndarray, *spec) -> int:
        key = (spec[2], arr.tobytes())
        if key not in stored:
            stored[key] = add(arr, *spec)
        return stored[key]

    def shape_ids(m: Mesh) -> Tuple[Tuple[int, int, int], List[float], List[float]]:
        """((positions, normals, indices), place, size): a shape already in the file when it IS this one at this size
        (SAME_SHAPE_FT, and facing the same way), else this one, added."""
        if m.one:
            if m.one[0] not in simple:          # it goes in as one foot each way: the same shape at any size is then exact
                unit = Mesh()
                unit.box(0.0, 1.0, 0.0, 1.0, 0.0, 1.0, bottom=m.one[0][1]) if m.one[0][0] == "box" else unit.cylinder(0.5, 0.5, 0.5, 0.0, 1.0, sides=m.one[0][1])
                simple[m.one[0]] = added(unit)[0]
            lo = [round(v, PLACE_DECIMALS) for v in m.one[1]]
            size = [round(b - a, PLACE_DECIMALS) for a, b in zip(lo, m.one[2])]
            if min(size) > 0:
                return simple[m.one[0]], lo, size
        return added(m)

    def added(m: Mesh) -> Tuple[Tuple[int, int, int], List[float], List[float]]:
        pos, nrm, idx, place, size = shape_of(m)
        by = np.array(size)
        like = shapes.setdefault((idx.tobytes(), np.round(pos * 4096).astype("<i4").tobytes()), [])
        for p, n, ids in like:
            if float((np.abs(p - pos) * by).max()) <= SAME_SHAPE_FT:
                facing = n / by
                facing /= np.maximum(np.sqrt((facing * facing).sum(1, keepdims=True)), 1e-12)
                if float((facing * np.array(m.nrm)).sum(1).min()) > 1 - 1e-7:
                    return ids, place, size
        ids = (once(pos, 34962, 5126, "VEC3", True), once(nrm, 34962, 5126, "VEC3", False),
               once(idx, 34963, 5123 if idx.dtype.itemsize == 2 else 5125, "SCALAR", False))
        like.append((pos, nrm.astype(float), ids))
        return ids, place, size

    for e, m in zip(elements, meshes):
        ids, place, size = shape_ids(m)
        key = (*ids, mat_of[mat_key(e)])
        if key not in mesh_of:
            mesh_of[key] = len(meshes_j)
            meshes_j.append({"name": f"shape {len(meshes_j) + 1}", "primitives": [{
                "attributes": {"POSITION": key[0], "NORMAL": key[1]}, "indices": key[2], "material": key[3]}]})
        nodes.append({"name": e["name"], "mesh": mesh_of[key], "translation": place, "scale": size,
                      "extras": e["extras"]})
        groups.setdefault(e["extras"]["kind"], []).append(len(nodes) - 1)
    layer_ids = []
    for k in sorted(groups):
        nodes.append({"name": f"LAYER {k}", "children": groups[k],
                      "extras": {"layer": "kind", "kind": k, "count": len(groups[k])}})
        layer_ids.append(len(nodes) - 1)
    nodes.append({"name": name, "children": layer_ids, "extras": extras})
    root = len(nodes) - 1
    blob = bytearray(parts[34962])
    while len(blob) % 4:
        blob.append(0)
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(parts[34962]), "target": 34962},
             {"buffer": 0, "byteOffset": len(blob), "byteLength": len(parts[34963]), "target": 34963}]
    blob.extend(parts[34963])
    js = {"asset": {"version": "2.0", "generator": f"lib.plan_model3d v{MODEL_VERSION}", "extras": extras},
          "scene": 0, "scenes": [{"name": name, "nodes": [root]}], "nodes": nodes, "meshes": meshes_j,
          "materials": materials, "accessors": accessors, "bufferViews": views,
          "buffers": [{"byteLength": len(blob)}]}
    jb = json.dumps(js, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")          # (no browser opens a file with a NaN in it)
    jb += b" " * (-len(jb) % 4)
    while len(blob) % 4:
        blob.append(0)
    total = 12 + 8 + len(jb) + 8 + len(blob)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(jb), b"JSON") + jb
            + struct.pack("<I4s", len(blob), b"BIN\x00") + bytes(blob))


def read_glb(data: bytes) -> Tuple[dict, bytes]:
    """(json, bin) of a GLB - the independent reader the checks use."""
    magic, ver, total = struct.unpack("<4sII", data[:12])
    if magic != b"glTF" or ver != 2 or total != len(data):
        raise ValueError("not a glTF 2.0 binary of its stated length")
    n, t = struct.unpack("<I4s", data[12:20])
    js = json.loads(data[20:20 + n])
    off = 20 + n
    bn, bt = struct.unpack("<I4s", data[off:off + 8])
    return js, data[off + 8:off + 8 + bn]


def element_nodes(js: dict) -> List[dict]:
    """The element nodes (those carrying a mesh) of a parsed GLB."""
    return [n for n in js["nodes"] if "mesh" in n]


def node_bounds(js: dict, node: dict) -> Tuple[np.ndarray, np.ndarray]:
    """(min, max) of one element node's positions in feet: its shape's box, at the node's own place and size."""
    acc = js["accessors"][js["meshes"][node["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
    at, by = np.array(node.get("translation") or [0.0] * 3), np.array(node.get("scale") or [1.0] * 3)
    return at + np.array(acc["min"]) * by, at + np.array(acc["max"]) * by


def node_mesh(js: dict, blob: bytes, node: dict) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(positions in feet, facing of each point, triangles) of one element node, as a viewer reads them: the way the
    checks compare two files part by part, whatever way each one stores its shapes."""
    prim = js["meshes"][node["mesh"]]["primitives"][0]

    def read(i: int) -> np.ndarray:
        a = js["accessors"][i]
        v = js["bufferViews"][a["bufferView"]]
        wide = 3 if a["type"] == "VEC3" else 1
        out = np.frombuffer(blob, {5126: "<f4", 5123: "<u2", 5125: "<u4"}[a["componentType"]], a["count"] * wide,
                            v.get("byteOffset", 0) + a.get("byteOffset", 0))
        return out.reshape(-1, 3)
    at, by = np.array(node.get("translation") or [0.0] * 3), np.array(node.get("scale") or [1.0] * 3)
    nrm = read(prim["attributes"]["NORMAL"]).astype(float) / by
    nrm = nrm / np.maximum(np.sqrt((nrm * nrm).sum(1, keepdims=True)), 1e-12)
    return at + read(prim["attributes"]["POSITION"]).astype(float) * by, nrm, read(prim["indices"])


# ══════════════════════════════════════════════════════════════════════════
# the model
# ══════════════════════════════════════════════════════════════════════════

def _walls(rows):
    return [r for r in rows if (r.get("record_type") == "wall" and (r.get("payload") or {}).get("kind") == "wall")]


#: rows read on another trade's sheet and put on the architect's plan that is stored with them
_ON_ARCH = ("stack", "pipe_segments", RECORD_LINES)


def _page_of(row: dict) -> Optional[str]:
    rt = row.get("record_type")
    if rt == "structure":
        return str((row.get("a_sheet") or {}).get("page_id") or "") or None
    if rt in _ON_ARCH:
        return str(row.get("arch_page_id") or (row.get("a_sheet") or {}).get("page_id") or "") or None
    return str(row.get("page_id") or "") or None


def _read_sheet_of(row: dict) -> Optional[str]:
    """The drawing a part was READ from when it is not the plan it stands on: the structural sheet of a beam, the plumbing sheet
    of a pipe. It is the one a person opens to check the part."""
    got = (row.get("s_sheet") or {}).get("sheet_number") if row.get("record_type") == "structure" else \
        row.get("plumbing_sheet") or row.get("sheet") if row.get("record_type") in _ON_ARCH else None
    return str(got) if got and str(got) != _sheet_of(row) else None


def _sheet_of(row: dict) -> str:
    rt = row.get("record_type")
    if rt == "structure":
        return str((row.get("a_sheet") or {}).get("sheet_number") or row.get("s_sheet", {}).get("sheet_number") or "")
    if rt in _ON_ARCH:
        return str(row.get("arch_sheet") or (row.get("a_sheet") or {}).get("sheet_number") or "")
    return str(row.get("sheet_number") or "")


def _typical_of(row: dict) -> List[str]:
    """The numbered floors a row read off ONE drawing titled for several stands on, wherever its writer put them (a wall's
    or stair's payload.typical_levels, a door row's typical_levels, a stack row's typical_floors); [] for any other row."""
    tl = (row.get("payload") or {}).get("typical_levels") or row.get("typical_levels") or row.get("typical_floors") or []
    tl = [str(n).strip() for n in tl]
    return [str(int(n)) for n in tl] if len(tl) > 1 and all(n.isdigit() for n in tl) else []


def _level_of(row: dict) -> Optional[str]:
    """The level a row stands on: its own, else the first of the floors its one drawing is titled for."""
    many = _typical_of(row)
    return _own_level_of(row) or (f"FLOOR_{many[0]}" if many else None)


def _own_level_of(row: dict) -> Optional[str]:
    """The floor a row stands on. A floor under the ground is the one its sheet's own title names: a basement is not the cellar."""
    got = _stored_level(row)
    if got in (None, "CELLAR", "SUB_CELLAR"):
        return _under_name((row.get("a_sheet") or {}).get("sheet_title") or row.get("sheet_title")) or got
    return got


def _stored_level(row: dict) -> Optional[str]:
    from lib import plan_walls
    from lib.plan_sheet_roles import title_levels
    rt = row.get("record_type")
    if rt == RECORD_DOORS:
        return row.get("level")
    if rt == "structure":
        return row.get("level")
    if rt in _ON_ARCH:
        if row.get("level"):
            return row.get("level")
        if row.get("floors"):
            return row["floors"][0]
        return plan_walls.floor_of((row.get("a_sheet") or {}).get("sheet_title"))
    if rt in ("wall", "stair"):
        pl = row.get("payload") or {}          # what the pass wrote knows the set's other plans; a row without it is read by its title
        top = "floor" in pl and title_levels(row.get("sheet_title")) == ["bulkhead_top"]
        return pl.get("floor") or (None if top else plan_walls.floor_of(row.get("sheet_title")))
    return plan_walls.floor_of(row.get("sheet_title"))


TYPICAL_NOTE = "floors {names} share one drawing"


def _names(xs: Sequence[Any]) -> str:
    """5, 6 and 7."""
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _levels_of(row: dict) -> List[Optional[str]]:
    """The model levels a row stands on. A row read off a typical-floor sheet (_typical_of, one plan
    titled for several floors) stands on EVERY floor the title names - one tag per floor, in the file's own
    level words; every other row stands on the one level its sheet names. A typical list that is not all plain
    floor numbers is not expanded (the title's own level is kept). A stack read against a typical plan carries the
    floors of ITS OWN sheet (plan_stacks.floor_marks): the 5th floor's stacks stand on floor 5 alone."""
    if row.get("record_type") in _ON_ARCH and row.get("floors") and not row.get("level"):
        return list(row["floors"])
    if row.get("record_type") == RECORD_LINES and row.get("levels"):
        return list(dict.fromkeys(row["levels"]))
    tl = _typical_of(row)
    return [f"FLOOR_{n}" for n in tl] if tl else [_level_of(row)]


def _typical_note(row: dict) -> Optional[str]:
    if row.get("record_type") in _ON_ARCH and row.get("floors") and not row.get("level"):
        return TYPICAL_NOTE.format(names=_names([f[6:] for f in row["floors"]])) if len(row["floors"]) > 1 else None
    if row.get("record_type") == RECORD_LINES:
        names = [f[6:] if f.startswith("FLOOR_") else level_words(f).lower() for f in _levels_of(row) if f]
        return TYPICAL_NOTE.format(names=_names(names)) if len(names) > 1 else None
    tl = _typical_of(row)
    return TYPICAL_NOTE.format(names=_names(tl)) if tl else None


_COLLECTION_OF = {"wall": "plan_walls", "structure": "plan_structural", "stack": "plan_stacks",
                  "area": "plan_areas", "stair": "plan_stairs", "pipe_segments": "plan_stacks", RECORD_LINES: COLLECTION}


def _rid(row: dict) -> str:
    """The stored row's id, prefixed with its collection: plan_walls:<oid>."""
    oid = row.get("_id") or row.get("id")
    if oid is None:
        oid = f"ordinal{row.get('ordinal')}"
    return f"{_COLLECTION_OF.get(row.get('record_type'), 'row')}:{oid}"


class _Refusals:
    """Refusals, grouped by (kind, why); the per-element detail is kept. `drawn`: the row makes no part of its own because the very same thing
    IS drawn (a wall read twice, or an architect's wall where the strong wall stands), or it is no part of a building. It is in the
    detail, never among what is missing. `n`: how many parts one row holds (a sheet's doors are one row)."""

    def __init__(self):
        self.items: List[Dict[str, Any]] = []

    def add(self, kind: str, row_id: str, sheet: str, level: Optional[str], why: str, what: str = "", drawn: bool = False,
            n: int = 1):
        self.items.append({"kind": kind, "id": row_id, "sheet": sheet, "level": level,
                           "what": what or kind, "why": why, **({"drawn": True} if drawn else {}), **({"n": n} if n != 1 else {})})

    def grouped(self) -> List[Dict[str, str]]:
        g: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        for it in self.items:
            if not it.get("drawn"):
                g[(it["kind"], it["why"])].append(it)
        out = []
        for (kind, why), its in sorted(g.items()):
            sheets = sorted({str(i["sheet"]) for i in its if i["sheet"]})
            out.append({"what": f"{sum(i.get('n', 1) for i in its)} {plain(kind)}"
                                + (f" on {', '.join(sheets)}" if sheets else ""),
                        "why": why})
        return out



#: what a node says about a wall whose length is not confirmed, in plain words
WALL_STATUS_NOTE = {
    "unproven": "wall read from the drawing - length not confirmed",
    "window": "a window band read from the drawing - not a wall",
}
#: walls are placed in this order; where two overlap, the one placed first keeps the overlap
_WALL_ORDER = {"typed": 0, "untyped": 1, "unproven": 2, "window": 3}
#: a leftover strip of a trimmed wall narrower than this (points) is a sliver and is dropped
_SLIVER_PT = 0.35


def _rect_minus(r, b):
    """The pieces of rectangle `r` outside rectangle `b` (up to four, no overlap between them)."""
    x0, y0, x1, y1 = r
    bx0, by0, bx1, by1 = b
    if bx0 >= x1 or bx1 <= x0 or by0 >= y1 or by1 <= y0:
        return [r]
    out = []
    if bx0 > x0:
        out.append((x0, y0, bx0, y1))
    if bx1 < x1:
        out.append((bx1, y0, x1, y1))
    mx0, mx1 = max(x0, bx0), min(x1, bx1)
    if by0 > y0:
        out.append((mx0, y0, mx1, by0))
    if by1 < y1:
        out.append((mx0, by1, mx1, y1))
    return out


#: how far a column that stands in a wall is drawn proud of it: about a sixteenth of an inch, never seen, never measured
_PROUD_PT, _PROUD_FT = 0.08, 0.005


def _one_column_each(elements: List[dict], refused: "_Refusals") -> None:
    """A column the structural plan and the architect's plan both draw is ONE column: the structural one is drawn, the architect's
    sheet is its second source, and what the two say differently is said on it. The architect's row is listed as that, not lost."""
    def box(e):
        pts = [p for sh in e["shapes"] for p in (((sh[1], sh[2]), (sh[3], sh[4])) if sh[0] == "rect" else sh[1] if sh[0] == "prism" else ())]
        return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)) if pts else None

    def is_struct(e):
        return e["row"].get("record_type") == "structure"
    cols = [(e, box(e)) for e in elements if e["kind"] == "column"]
    cols = [(e, b) for e, b in cols if b]
    drop = set()
    for e, b in cols:
        if is_struct(e):
            continue
        best, share = None, 0.0
        for s, c in cols:
            if not is_struct(s) or s["level"] != e["level"]:
                continue
            both = max(0.0, min(b[2], c[2]) - max(b[0], c[0])) * max(0.0, min(b[3], c[3]) - max(b[1], c[1]))
            got = both / max(min((b[2] - b[0]) * (b[3] - b[1]), (c[2] - c[0]) * (c[3] - c[1])), 1e-9)
            if got > share:
                best, share, at = s, got, c
        if best is None or share < 0.5:
            continue
        said = f"also drawn on {e['sheet']}"
        sides = [sorted((q[2] - q[0], q[3] - q[1])) for q in (b, at)]
        inch = 12.0 / best["ppf"] if best.get("ppf") else None
        if inch and any(abs(p - q) * inch > 1.0 for p, q in zip(*sides)):
            said += " at {:.0f}x{:.0f} in, not {:.0f}x{:.0f} in".format(*(v * inch for v in sides[0] + sides[1]))
        extra = best.setdefault("extra", {})
        extra["read_text"] = "; ".join(x for x in (extra.get("read_text"), said) if x)
        drop.add(id(e))
        refused.add("wall", _rid(e["row"]), e["sheet"], e["level"],
                    "the same column as the structural plan's: drawn once, from the structural plan", "column")
    elements[:] = [e for e in elements if id(e) not in drop]


def _columns_proud(elements: List[dict]) -> None:
    """A column standing in a wall or another solid shares its faces (the floor and the top at least), and two faces in one
    place flicker. The column is drawn whole and nothing is cut: it is only drawn a hair proud on every side."""
    def box(sh):
        if sh[0] == "rect":
            return (min(sh[1], sh[3]), min(sh[2], sh[4]), max(sh[1], sh[3]), max(sh[2], sh[4]))
        if sh[0] == "prism":
            return (min(x for x, _y in sh[1]), min(y for _x, y in sh[1]), max(x for x, _y in sh[1]), max(y for _x, y in sh[1]))
        return None
    solid = [(e, box(sh)) for e in elements if e["kind"] in ("wall", "shear_wall", "braced_frame", "bearing_wall")
             for sh in e["shapes"] if box(sh)]
    for e in elements:
        if e["kind"] != "column":
            continue
        mine = [box(sh) for sh in e["shapes"] if box(sh)]
        if not any(o["level"] == e["level"] and a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]
                   for a in mine for o, b in solid):
            continue
        out = []
        for sh in e["shapes"]:
            if sh[0] == "rect":
                x0, y0, x1, y1 = box(sh)
                out.append(("rect", x0 - _PROUD_PT, y0 - _PROUD_PT, x1 + _PROUD_PT, y1 + _PROUD_PT))
            elif sh[0] == "prism":
                cx = sum(x for x, _y in sh[1]) / len(sh[1])
                cy = sum(y for _x, y in sh[1]) / len(sh[1])
                out.append(("prism", [(x + math.copysign(_PROUD_PT, x - cx), y + math.copysign(_PROUD_PT, y - cy))
                                      for x, y in sh[1]]))
            else:
                out.append(sh)
        e["shapes"], e["z0"], e["z1"] = out, e["z0"] - _PROUD_FT, e["z1"] + _PROUD_FT


def _trim_walls(elements: List[dict], refused: "_Refusals") -> None:
    """Walls overlap where they meet (a corner is two pieces that both cover it, a run is read in pieces): drawn
    as they are, two boxes share the same faces and flicker. Each level's walls are placed in the order typed,
    untyped, unproven, window; a wall keeps what the walls placed before it do not already cover. Only ever
    TAKES AWAY overlap: nothing is extended, nothing is added, no wall is moved. A wall wholly covered by earlier
    ones is not drawn and is listed under what was left out, naming why. Walls drawn off the axes keep their
    own shape."""
    by_level: Dict[Any, List[dict]] = defaultdict(list)
    for i, e in enumerate(elements):
        if e["kind"] == "wall":
            by_level[(e["level"], e["z0"])].append((i, e))
    drop = set()
    for _k, items in by_level.items():
        placed: List[Tuple[float, float, float, float]] = []
        for i, e in sorted(items, key=lambda t: (_WALL_ORDER.get(t[1].get("status"), 1.5), t[0])):
            kept: List[tuple] = []
            for sh in e["shapes"]:
                if sh[0] != "rect":
                    kept.append(sh)
                    continue
                r = (min(sh[1], sh[3]), min(sh[2], sh[4]), max(sh[1], sh[3]), max(sh[2], sh[4]))
                pieces = [r]
                for b in placed:
                    if not any(b[0] < q[2] and b[2] > q[0] and b[1] < q[3] and b[3] > q[1] for q in pieces):
                        continue
                    nxt = []
                    for q in pieces:
                        nxt += _rect_minus(q, b)
                    pieces = [q for q in nxt if q[2] - q[0] >= _SLIVER_PT and q[3] - q[1] >= _SLIVER_PT]
                    if not pieces:
                        break
                for q in pieces:
                    kept.append(("rect",) + q)
                    placed.append(q)
            if not kept:
                drop.add(i)
                refused.add("wall", _rid(e["row"]), e["sheet"], e["level"],
                            "wholly covered by other walls read at the same place: not drawn twice", "wall", drawn=True)
                continue
            e["shapes"] = kept
    if drop:
        elements[:] = [e for i, e in enumerate(elements) if i not in drop]


#: a row of small equal pieces, evenly spaced: how many make one, how long a piece may be, how far apart they may stand, how even it is
_ROW_OF, _ROW_PIECE_FT, _ROW_STEP_FT, _ROW_EVEN = 5, 1.0, 2.0, 0.1


def _drop_rows_of_fittings(elements: List[dict], refused: "_Refusals", ppf: float) -> None:
    """Mailboxes, lockers and shelves are drawn as small equal pieces side by side, and each one reads as a scrap of wall. Nobody can
    stand between two walls a foot and a half apart: five or more pieces under a foot, in one line, evenly spaced and with no wall type
    beside them, are no walls."""
    lines: Dict[tuple, List[tuple]] = defaultdict(list)
    for e in elements:
        if e["kind"] != "wall" or e.get("status") != "untyped" or e.get("wall_type") or len(e["shapes"]) != 1 or e["shapes"][0][0] != "rect":
            continue
        _, xa, ya, xb, yb = e["shapes"][0]
        lo, hi = (min(xa, xb) / ppf, min(ya, yb) / ppf), (max(xa, xb) / ppf, max(ya, yb) / ppf)
        for along in (0, 1):
            if max(hi[0] - lo[0], hi[1] - lo[1]) <= _ROW_PIECE_FT:
                lines[(e["level"], e["z0"], along, round(lo[1 - along], 1), round(hi[1 - along], 1))].append(((lo[along] + hi[along]) / 2.0, e))
    gone = set()
    for line in lines.values():
        line.sort(key=lambda q: q[0])
        i = 0
        while i + 1 < len(line):
            step, j = line[i + 1][0] - line[i][0], i + 1
            while j + 1 < len(line) and abs(line[j + 1][0] - line[j][0] - step) <= _ROW_EVEN * step:
                j += 1
            if j - i + 1 >= _ROW_OF and 0 < step <= _ROW_STEP_FT:
                gone |= {id(e) for _at, e in line[i:j + 1]}
            i = j
    for e in elements:
        if id(e) in gone:
            refused.add("wall", _rid(e["row"]), e["sheet"], e["level"],
                        "a row of small equal pieces, evenly spaced: a fitting such as mailboxes or shelves, not walls", "wall", drawn=True)
    if gone:
        elements[:] = [e for e in elements if id(e) not in gone]


def floors_problem(rg: Optional[dict]) -> Optional[str]:
    """Why a registration stored on a row does not meet the shared confidence
    floors (plan_registration_confidence), or None. Re-reads the floors on the
    row's own numbers; an unmeasurable fraction or margin fails closed, and a
    row written before the corner counts were stored is refused."""
    from lib import plan_registration_confidence as conf
    if not rg:
        return "no registration is stored on the row"
    if rg.get("usable") is not True:
        return "its source sheet does not register to the architectural plan: " + str(
            rg.get("refused") or rg.get("why_not") or "not usable")
    c = conf.confidence(rg, rg.get("corners_arch") or 0, rg.get("corners_other") or 0)
    if not c["confident"]:
        return ("its source sheet's registration does not meet the confidence floors: " + "; ".join(c["reasons"])
                + " (a row written before the floors stored no corner counts: run the pass again)")
    from lib.plan_align import not_proven
    return not_proven(rg)


#: the parts that stand on a floor plan as drawn lines: a floor's drawing must fit under them (lib/plan_floor_picture.lines_up)
_STANDS = frozenset(("wall", "shear wall", "bearing wall", "braced frame", "column"))


def _no_rooms_label(p: Dict[str, Any]) -> str:
    from lib.plan_room_names import why
    return why(p.get("name"), p.get("printed_sf"))


#: words that only say that a figure is an area ("UNIT AREA:"): no room is called that
_AREA_HEADING = re.compile(r"\s*(?:(?:UNIT|ROOM|FLOOR|APARTMENT|APT\.?|NET|GROSS|TOTAL|USABLE)\s+)*AREA\s*[:=]?\s*", re.I)


def build_track(track: str, *, wall_rows: Sequence[dict], structure_rows: Sequence[dict],
                stack_rows: Sequence[dict], area_rows: Sequence[dict],
                level_record: Optional[dict], registrations: Sequence[dict],
                wall_height: Optional[dict] = None, label: Optional[str] = None,
                floor_to_floor: Optional[dict] = None, stair_rows: Sequence[dict] = (),
                door_rows: Sequence[dict] = (), opening_rows: Sequence[dict] = (), opening_schedules: Sequence[dict] = (),
                layer_answers: Optional[Dict[str, dict]] = None, line_rows: Sequence[dict] = (),
                slab_answers: Sequence[dict] = (), riser_rows: Sequence[dict] = (), risers_why: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """One track's model: {"track", "label", "status": "ready"|"refused",
    "reason", "elements": [...], "refused": [...] (grouped), "refused_detail":
    [...], "counts": {kind: n}, "rows": {...}, "heights_basis", "glb": bytes}.

    Every row handed in ends in exactly one of two places - a node in the
    file, or a refusal that names it - and `rows` counts both."""
    label = label or TRACK_LABELS.get(track) or track
    res: Dict[str, Any] = {"track": track, "label": label, "status": "refused", "reason": None,
                           "elements": [], "refused": [], "refused_detail": [], "counts": {},
                           "rows": {}, "heights_basis": "", "glb": None, "levels": {},
                           "registrations": [],
                           "stairs": {"candidates": 0, "shafts": 0, "refused": 0, "tread_nodes": 0}}
    # EVERY wall the app read is drawn. A wall read from a layerless drawing whose length no printed room area
    # proves keeps its own status ("unproven"): it is on the drawing, only its LENGTH is not confirmed, and it is
    # drawn in its own material and says so. A window band keeps "window". A wall drawn off the axes is drawn as
    # its own rotated shape (never the box round it). Nothing here is a quantity: no takeoff reads this file.
    walls = [r for r in wall_rows if (r.get("payload") or {}).get("kind") == "wall"] + one_or_two(wall_rows)
    # ITS TYPE IS WORKED OUT IN ONE PLACE (2026-12-24, lib.plan_wall_type): the model states what the takeoff states, and a
    # wall whose question is open says so
    from lib import plan_wall_type
    typed_by = plan_wall_type.Read(wall_rows, layer_answers)
    # wall rows the door step read as free-standing concrete columns: the stored row is a wall and stays one; only
    # the model's node says "column"
    col_keys = {(str(r.get("page_id")), tuple(round(float(v), 1) for v in c))
                for r in door_rows if r.get("record_type") == RECORD_DOORS for c in (r.get("columns") or [])}
    structure = [r for r in structure_rows if r.get("record_type") == "structure"]
    drawn_open = PARTS.openings_drawn([r for r in door_rows if r.get("record_type") == RECORD_DOORS])
    stacks = [r for r in stack_rows if r.get("record_type") == "stack"]
    areas = [r for r in area_rows if r.get("record_type") == "area"]
    if not (walls or structure or stacks or areas):
        res["reason"] = "no plan rows are stored for this track: the glyph pass has not read it"
        return res
    lv = resolve_levels(level_record)
    if not lv["ok"]:
        res["reason"] = lv["reason"]
        return res
    ftf_check = check_floor_to_floor(lv, floor_to_floor)
    if ftf_check["state"] == "disagrees":
        res["reason"] = ftf_check["reason"]
        return res
    ftf_ok = ftf_check["state"] == "agrees"
    ltl = FLOOR_TO_FLOOR if ftf_ok else LEVEL_TO_LEVEL
    res["levels"] = lv["levels"]
    # A section that prints one floor under the ground and a sheet that uses the other word mean the same floor.
    under = [k for k in ("CELLAR", "BASEMENT") if k in lv["levels"] or k in (lv.get("gapped") or {})]
    same_floor = {k: under[0] for k in ("CELLAR", "BASEMENT")} if len(under) == 1 else {}
    # {plan: its line-up}: a page is one plan, or several where a sheet draws the plans of several floors (lib.plan_model3d_views)
    places = VIEWS.Places([r for r in registrations if r.get("record_type") == RECORD_REGISTRATION and r.get("track") == track], same_floor)
    places.missing([*walls, *areas], _level_of)
    places.strangers([(_page_of(r), _sheet_of(r), _level_of(r), [pc for pc in r["payload"].get("pieces") or [r["payload"].get("rect")] if pc]) for r in walls],
                     [(_page_of(r), _levels_of(r)) for r in line_rows if r.get("arch_box") and r.get("track") == track])
    regs = places.regs
    plan_of = lambda row, level=None: places.at(_page_of(row), _sheet_of(row), level or _level_of(row)) or str(_page_of(row))      # noqa: E731
    base = next((r for r in regs.values() if r.get("is_base")), None)
    if not regs or base is None:
        res["reason"] = ("no level-to-level registration is stored for this track: the model step "
                         "of the glyph pass has not run (it registers each level's plan to the base plan)")
        return res
    base_key = VIEWS.key(base.get("page_id"), base.get("sheet_number"))

    def not_confirmed(row) -> bool:
        """The one thing that is wrong with a sheet's registration is that nothing else confirms it: its lines can be of an earlier plan."""
        rg = row.get("registration") or {}
        return rg.get("independently_confirmed") is False and floors_problem(rg) is not None and floors_problem(dict(rg, independently_confirmed=True)) is None

    def pair_problem(row) -> Optional[str]:
        """Why the S->A (or P->A) registration stored ON this row is not
        trusted, or None. The structure and stack steps already registered
        the pair and wrote the numbers on the row; the model step does not
        register it again, it applies the shared confidence floors to them
        (plan_registration_confidence) and fails closed."""
        return floors_problem(row.get("registration"))

    refused = _Refusals()
    # ── the scale each A page prints (a verified wall viewport's note) ───
    page_ppf: Dict[str, set] = defaultdict(set)
    for w in walls:
        ppf = points_per_foot((w.get("payload") or {}).get("scale_text"))
        if ppf:
            page_ppf[plan_of(w)].add(round(ppf, 6))
    # a page with no wall row (a layerless set) takes the scale its stairs were MEASURED at: plan_stairs sets
    # scale_verified only when the viewport's printed note agrees with the drawing's own dimension strings
    stair_ppf = verified_stair_scales(stair_rows, plan_of)
    scale_from: Dict[str, str] = {}
    for pid_, ppfs in stair_ppf.items():
        if pid_ not in page_ppf:
            page_ppf[pid_] = ppfs
            scale_from[pid_] = "stairs"
    # and a page with neither (walls drawn as open lines, no stair on it) the scale its own dimensions prove, when the
    # sheet draws that one plan (plan_scale.one_plan_scale, stored with its registration)
    for pid_, r in regs.items():
        if pid_ not in page_ppf and r.get("proven_pt_per_in"):
            page_ppf[pid_] = {round(float(r["proven_pt_per_in"]) * 12.0, 6)}
            scale_from[pid_] = "dimensions"
    base_ppf_set = page_ppf.get(base_key, set())
    base_ppf = next(iter(base_ppf_set)) if len(base_ppf_set) == 1 else None
    if base_ppf is None:
        from lib import plan_empty
        res["reason"] = plan_empty.picture_model(wall_rows) or (f"the base plan {base.get('sheet_number')} has no single scale proven against the drawing: "
                         "no wall is read on it, no stair read on it was checked against the drawing's own "
                         "dimensions at one printed scale, and it is not one plan whose own dimensions prove a scale, so no length can be stated in feet")
        return res
    scale_src = scale_from.get(base_key) or "walls"
    scale_text = next((str((r.get("payload") or {}).get("scale_text")) for r in stair_rows
                       if plan_of(r) == base_key and (r.get("payload") or {}).get("scale_verified")), None) \
        if scale_src == "stairs" else plan_scale.scale_text_of(base_ppf / 12.0) if scale_src == "dimensions" else next((str((w.get("payload") or {}).get("scale_text")) for w in walls
                                           if plan_of(w) == base_key), None)
    res["scale"] = {"sheet": base.get("sheet_number"), "pt_per_ft": base_ppf, "source": scale_src, "text": scale_text}
    if scale_src == "dimensions":
        res["scale"]["printed"] = str(regs[base_key].get("proven_scale_from") or "").startswith("title")

    wall_h = wall_height or {}
    printed_h_in = wall_h.get("inches")

    elements: List[Dict[str, Any]] = []     # in BASE-frame points, before the origin shift
    alone: Dict[str, dict] = {}              # {level: the plan of a shared sheet that nothing lays over the other floors}: it stands beside the building
    if places.shared:
        read_on: Dict[str, List[Sequence[float]]] = defaultdict(list)
        for r in walls:
            read_on[plan_of(r)] += [pc for pc in r["payload"].get("pieces") or [r["payload"].get("rect")] if pc]
        for r in areas:
            if (r.get("payload") or {}).get("printed_box"):
                read_on[plan_of(r)].append(r["payload"]["printed_box"])
        alone = VIEWS.beside(places, read_on, base_ppf, _level_key)

    def place(row, kind, ppf_override=None, level=None):
        """(dx, dy, ppf, level_info) for a row, or None after recording why."""
        sheet, level = _sheet_of(row), level or _level_of(row)
        pid = places.at(_page_of(row), sheet, level)
        level = same_floor.get(level, level)
        what = kind
        if level is None:
            refused.add(kind, _rid(row), sheet, None, "the sheet's title names no level", what)
            return None
        if level not in lv["levels"]:
            refused.add(kind, _rid(row), sheet, level,
                        f"no height was read on the drawings for the {level_words(level).lower()} and the level above it", what)
            return None
        reg = regs.get(pid or "")
        if reg is None:
            refused.add(kind, _rid(row), sheet, level,
                        "this sheet has no stored registration to the base plan", what)
            return None
        if not reg.get("usable"):
            refused.add(kind, _rid(row), sheet, level,
                        "the sheet does not register to the base plan: " + str(reg.get("refused") or "refused"), what)
            return None
        s = page_ppf.get(pid or "", set())
        ppf = ppf_override if ppf_override else (next(iter(s)) if len(s) == 1 else None)
        if ppf is None:
            refused.add(kind, _rid(row), sheet, level, "the sheet prints no single scale", what)
            return None
        if abs(ppf - base_ppf) > _PPF_TOL:
            refused.add(kind, _rid(row), sheet, level,
                        f"the sheet's scale ({ppf:g} pt/ft) is not the base plan's ({base_ppf:g})", what)
            return None
        return (float(reg.get("dx") or 0.0), float(reg.get("dy") or 0.0), ppf, lv["levels"][level], level)

    def rect_pts(x0, y0, x1, y1, dx, dy):
        return (x0 - dx, y0 - dy, x1 - dx, y1 - dy)

    # walls ----------------------------------------------------------------
    for w in walls:
        p = w["payload"]
        ppf = points_per_foot(p.get("scale_text"))
        if ppf is None:
            refused.add("wall", _rid(w), _sheet_of(w), _level_of(w), "the wall's viewport prints no scale", "wall")
            continue
        got = place(w, "wall", ppf_override=ppf)
        if not got:
            continue
        dx, dy, _ppf, li, level = got
        if p.get("quads"):
            shapes = []
            for qd in p["quads"]:
                poly = [(x - dx, y - dy) for x, y in qd]
                if len(poly) >= 3 and _is_convex(poly):
                    shapes.append(("prism", poly))
        else:
            shapes = [("rect",) + rect_pts(*pc, dx, dy) for pc in p.get("pieces") or [p.get("rect")] if pc]
        if not shapes:
            refused.add("wall", _rid(w), _sheet_of(w), level, "the row stores no geometry", "wall")
            continue
        if printed_h_in:
            z0, z1 = li["bottom"], li["bottom"] + printed_h_in / 12.0
            hs = f"printed wall height {printed_h_in:g} in ({', '.join(wall_h.get('sheets') or [])})"
        else:
            z0, z1, hs = li["bottom"], li["top"], ltl
        # A PARAPET stands its own printed height (lib.plan_walls.name_parapets), never a full floor (ruled 2026-12-23)
        par = p.get("parapet") if w.get("status") == "parapet" else None
        if par and par.get("height_in"):
            z0, z1 = li["bottom"], li["bottom"] + float(par["height_in"]) / 12.0
            hs = f"printed wall height {float(par['height_in']):g} in: a parapet, its note {par.get('note')!r}"
        elif par:
            hs = "a parapet whose note prints no height - drawn level to level, height not confirmed"
        _pcs = p.get("pieces") or [p.get("rect")]
        is_col = len(_pcs) == 1 and bool(_pcs[0]) and not p.get("quads") and (
            str(w.get("page_id")), tuple(round(float(v), 1) for v in _pcs[0])) in col_keys
        said = typed_by.of(w)
        # stated only while nothing about it is open; a parapet and an unproven wall keep their own status
        stated = said.type if said.status == "typed" and not said.why else None
        if (p.get("source") == "unlayered" and not p.get("tag_conflict")) or w.get("status") not in ("typed", "untyped", "ambiguous"):
            stated = p.get("wall_type")
        tagged = str(said.type) if said.why and said.type else ""
        st = said.status if said.status != "typed" or stated else "untyped"
        wall_el = {"row": w, "kind": "column" if is_col else "wall", "shapes": shapes, "z0": z0, "z1": z1,
                   "level": level, "sheet": _sheet_of(w), "status": st,
                   "height_status": hs, "wall_type": stated,
                   "label": "column" if is_col else "concrete wall" if p.get("material") == "concrete" else f"wall tagged {tagged}, not settled" if tagged
                   else f"{stated or 'untyped'} wall", "ppf": ppf}
        note = WALL_STATUS_NOTE.get(st)
        extra = {"read_text": note} if note else {}
        if tagged:
            held = said.held or {}
            extra["type_note"] = (f"tagged {tagged}, " + ("being asked" if held.get("open") else "not settled")
                                  + (f": {held['say']}" if held.get("say") else ""))
            extra["read_text"] = extra["type_note"]
        elif said.by_answer:
            extra["type_note"] = extra["read_text"] = said.by_answer
        elif p.get("one_or_two"):
            extra["type_note"] = extra["read_text"] = "the plan does not say if this is one wall or two side by side, so its feet are not counted"
        if p.get("confirmed_by"):
            extra["read_text"] = f"wall confirmed by {p['confirmed_by']} from the drawing"
        if is_col:
            extra["read_text"] = ("free-standing concrete column: a closed rectangle drawn with concrete hatch, "
                                  "standing clear of other walls")
        if p.get("quads"):
            extra["shape"] = "drawn off the axes: its own rotated shape"
        if extra:
            wall_el["extra"] = extra
        elements.append(wall_el)
    _drop_rows_of_fittings(elements, refused, base_ppf)
    _trim_walls(elements, refused)
    # structure ------------------------------------------------------------
    slabs_said = FRAME.thicknesses(slab_answers, level_record)
    holes: Dict[str, List[list]] = defaultdict(list)          # {level: the openings a framing plan draws in that floor's slab}
    for s in structure:
        kind = s.get("element")
        if kind == "slab_opening" and s.get("placement") == "placed" and len(s.get("polygon_a") or ()) >= 3:
            got = place(s, kind)
            pp = pair_problem(s) if got else None
            if pp:
                refused.add(kind, _rid(s), _sheet_of(s), got[4], pp, kind)
            elif got:
                holes[got[4]].append([(x - got[0], y - got[1]) for x, y in s["polygon_a"]])
                refused.add(kind, _rid(s), _sheet_of(s), got[4], "it is cut out of the floor's slab", kind, drawn=True)
            continue
        if kind not in SOLID_STRUCTURE + FLAT_STRUCTURE:
            # a wall or a column of a structural drawing that does not fit the plans is left out for that, whatever is drawn of its kind
            fits = s.get("placement") in (None, "placed") or not s.get("refused")
            refused.add(str(kind), _rid(s), _sheet_of(s), s.get("level"), "no model of this kind of element exists" if fits
                        else "not placed on the architectural plan: " + (PARTS.whose_words(s["refused"]) or str(s["refused"])), str(kind))
            continue
        if kind == "column" and (s.get("attrs") or {}).get("drawn_as") == "below":
            refused.add(kind, _rid(s), _sheet_of(s), s.get("level"),
                        "drawn broken: it ends below this floor's slab and is not drawn above it", kind)
            continue
        if s.get("placement") != "placed" or not s.get("polygon_a"):
            refused.add(kind, _rid(s), _sheet_of(s), s.get("level"),
                        "not placed on the architectural plan: " + (PARTS.whose_words(s.get("refused")) or str(s.get("refused") or "no registered polygon")), kind)
            continue
        got = place(s, kind)
        if not got:
            continue
        pp = pair_problem(s)
        if pp:
            refused.add(kind, _rid(s), _sheet_of(s), got[4], pp, kind)
            continue
        dx, dy, ppf, li, level = got
        poly = [(x - dx, y - dy) for x, y in s["polygon_a"]]
        if len(poly) < 3:
            refused.add(kind, _rid(s), _sheet_of(s), level, "a line, not an outline", kind)
            continue
        if kind in SOLID_STRUCTURE:
            z0, z1, hs = li["bottom"], li["top"], ltl
            if len(poly) == 4 and _axis_rect(poly):
                shapes = [("rect",) + _bbox(poly)]
            elif _is_convex(poly):
                shapes = [("prism", poly)]
            else:
                refused.add(kind, _rid(s), _sheet_of(s), level, "the outline is not convex", kind)
                continue
        else:
            if not _is_convex(poly):
                refused.add(kind, _rid(s), _sheet_of(s), level, "the outline is not convex", kind)
                continue
            z0, z1, hs = li["bottom"], None, _flat_words(s)
            shapes = [("flat", poly)]
            hung = FRAME.hung(s.get("attrs"), li["bottom"], slabs_said[level]["in"] / 12.0 if level in slabs_said else FRAME.THIN_FT) if kind == "beam" else None
            if hung:                # it carries this floor's slab: it hangs under this floor's line
                (z0, z1, hs), shapes = hung, [("prism", poly)]
        elements.append({"row": s, "kind": kind, "shapes": shapes, "z0": z0, "z1": z1,
                         "level": level, "sheet": _sheet_of(s), "status": s.get("placement"),
                         "height_status": hs, "tag": s.get("tag"), "size": (s.get("attrs") or {}).get("size"),
                         **({"extra": {"typical_note": f"{_sheet_of(s)} draws this wall {PARTS.wall_words(PARTS.with_openings(dict(s['attrs']['drawn_elsewhere'], drawn=s['polygon_a']), drawn_open.get(str((s.get('a_sheet') or {}).get('page_id'))) or ()))}. Ask which is right."}}
                            if (s.get("attrs") or {}).get("drawn_elsewhere") else {}),
                         "label": s.get("label") or kind, "ppf": ppf})
    # stacks ---------------------------------------------------------------
    from lib.plan_drops_told import Told
    drops = Told(f for r in riser_rows if r.get("record_type") == RECORD_RISERS for f in r.get("floors") or ())
    stood: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)          # {(sheet, level, tag): the upright pipes drawn from it}
    for s in stacks:
        if s.get("status") != "located":
            refused.add("stack_tag", _rid(s), _sheet_of(s), None,
                        "no pipe circle was found for the tag: " + str(s.get("reason") or s.get("status")), "stack tag")
            continue
        if s.get("level") == "BELOW_SLAB":
            refused.add("stack", _rid(s), _sheet_of(s), "BELOW_SLAB",
                        "below the slab: no level elevation is printed for it", "stack")
            continue
        fp = s.get("footprint_arch")
        if not fp:
            refused.add("stack", _rid(s), _sheet_of(s), _level_of(s),
                        "not placed on the architectural plan: " + str(s.get("placement_refused") or "no footprint"), "stack")
            continue
        if s.get("drawn_elsewhere"):
            refused.add("stack", _rid(s), _sheet_of(s), _level_of(s), str(s["drawn_elsewhere"]), "stack")
            continue
        whole = s
        for lvl in _levels_of(whole):
            s = drops.row(whole, lvl)                        # a pipe marked DROP: as the sleeve drawing has it on this floor
            got = place(s, "stack", level=lvl)
            if not got:
                continue
            pp = pair_problem(s)
            if pp:
                refused.add("stack", _rid(s), _sheet_of(s), got[4], pp, "stack")
                break
            dx, dy, ppf, li, level = got
            note = _typical_note(s)
            system, why_none = LINES.riser_system(s)
            size = LINES.riser_size(s, system)
            # one circle of a sheet that two notes point at is one pipe: the same middle, the same tag, and no two systems. The note that names its system is kept
            here = (fp["x"] - dx, fp["y"] - dy)
            twin = next((e for e in stood[(_read_sheet_of(s) or _sheet_of(s), level, RT.number(s.get("tag_id")))] if math.dist(e["shapes"][0][1:3], here) <= SAME_RISER_FT * ppf
                         and (e["extra"]["system"] == system or None in (e["extra"]["system"], system)) and (e["size"] == size or None in (e["size"], size))), None)
            if twin is not None:
                refused.add("stack", _rid(s), _sheet_of(s), level, f"the same pipe is on {_read_sheet_of(s) or _sheet_of(s)} once more at this place", "stack", drawn=True)
                if twin["extra"]["system"] is None and system or twin["extra"]["system"] == system and twin["size"] is None and size:
                    twin["extra"].pop("system_note", None)
                    twin["extra"].update(system=system, size_said=size is not None)
                    twin["size"] = size
                continue
            said = {"system": system, "size_said": size is not None, **({"system_note": why_none} if why_none else {}),
                    **({"typical_note": note} if note else {})}
            foot = li["bottom"]
            if s.get("drop"):                                # it comes down from the ceiling and ends at the fixture (lib.plan_drops): the floor is not reached
                foot = min(li["bottom"] + LINES.DROP_ENDS_FT, li["top"])
                said["height_said"] = f"{s['drop']['why']}. How high the fixture takes it is not drawn: it is shown ending {LINES.DROP_ENDS_FT:g} ft over the floor."
            elif s.get("drop_open") or s.get("drop_goes_on"):
                said["height_said"] = f"{s.get('drop_open') or s['drop_goes_on']}. It is shown going on through the floor."
            elements.append({"row": s, "kind": "stack", "shapes": [("circle", fp["x"] - dx, fp["y"] - dy, float(fp["r"]))],
                             "z0": foot, "z1": li["top"], "level": level, "sheet": _sheet_of(s),
                             "status": s.get("status"), "height_status": ltl, "tag": s.get("tag_id"),
                             "label": f"stack {s.get('tag_id')}", "ppf": ppf, "size": size, "extra": said,
                             **({"rid": f"{_rid(s)}@{level}"} if note else {})})
            stood[(_read_sheet_of(s) or _sheet_of(s), level, RT.number(s.get("tag_id")))].append(elements[-1])
    # areas ----------------------------------------------------------------
    for a in areas:
        box = (a.get("payload") or {}).get("printed_box")
        if (a.get("payload") or {}).get("left_out") or _no_rooms_label(a.get("payload") or {}):
            refused.add("area", _rid(a), _sheet_of(a), _levels_of(a)[0],
                        f"it is no room's label: {_no_rooms_label(a['payload']) or a['payload'].get('why')}", "area")
            continue
        if "Light & Air table" in ((a.get("payload") or {}).get("stated_by") or ()):
            # a figure read from the apartment table: its box is the table row, not the room - never drawn there
            refused.add("area", _rid(a), _sheet_of(a), _levels_of(a)[0],
                        "the figure is printed in the apartment table, which has no position in the room: not drawn", "area")
            continue
        if not box:
            refused.add("area", _rid(a), _sheet_of(a), _levels_of(a)[0],
                        "the sheet prints no area for it: there is no label position", "area")
            continue
        if not a.get("unit") and _AREA_HEADING.fullmatch(str((a.get("payload") or {}).get("name") or "")):
            refused.add("area", _rid(a), _sheet_of(a), _levels_of(a)[0], "it is the heading of a figure, not a room's name", "area", drawn=True)
            continue
        for lvl in _levels_of(a):
            got = place(a, "area", level=lvl)
            if not got:
                continue
            dx, dy, ppf, li, level = got
            x0, y0, x1, y1 = rect_pts(*box, dx, dy)
            note = _typical_note(a)
            elements.append({"row": a, "kind": "area", "shapes": [("flat", [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])],
                             "z0": li["bottom"], "z1": None, "level": level, "sheet": _sheet_of(a),
                             "status": a.get("status"),
                             "height_status": "the printed label's box at the floor line - not the room's outline",
                             "tag": a.get("unit"), "label": f"area {a.get('unit') or (a.get('payload') or {}).get('name') or ''}".strip(),
                             "ppf": ppf, **({"rid": f"{_rid(a)}@{level}", "extra": {"typical_note": note}} if note else {})})

    # doors and openings: read off each plan's drawn swings (door_rows), drawn where the walls have a gap --------------
    marks_on = _opening_marks([r for r in opening_rows if ((r.get("payload") or {}).get("track") or track) == track])
    _door_elements(elements, door_rows, refused, place, lv, printed_h_in, ltl, wall_h, marks_on, _printed_sizes(opening_schedules))
    _spread_typical(elements, lv)
    _one_column_each(elements, refused)
    _open_strong_walls(elements)
    _strong_walls_win(elements, refused)
    _columns_proud(elements)              # (last: a column is drawn over what is left of the walls)
    if not elements:
        res.update(reason="no element could be placed: " + "; ".join(
            f"{g['what']}: {g['why']}" for g in refused.grouped()[:3]),
            refused=refused.grouped(), refused_detail=refused.items)
        res["rows"] = _row_counts(walls, structure, stacks, areas, [], refused.items)
        return res

    # stairs: a shaft only where two floors' rows prove one stair (stair_shafts) --------------
    stair_rs = [r for r in stair_rows if r.get("record_type") == "stair"]
    cands: List[Dict[str, Any]] = []
    stair_row_used: set = set()

    def read_stair_cands():
        """The stairs plan_stairs read off the drawing (outline and tread lines, or a printed name alone)."""
        for r in stair_rs:
            p = r.get("payload") or {}
            kind = p.get("kind")
            if kind in ("stair_refused", "stair_refused_sheet"):
                refused.add("stair", _rid(r), _sheet_of(r), _levels_of(r)[0], str(p.get("why") or "refused"), "stair")
                continue
            if kind != "stair":
                continue
            if p.get("id_conflict"):
                refused.add("stair", _rid(r), _sheet_of(r), _levels_of(r)[0], str(p["id_conflict"]) +
                            ": which stair this is is not read, so it is not joined to any other floor", "stair")
                continue
            outline = p.get("outline")
            ppf_row = None
            if outline and not p.get("scale_verified"):
                refused.add("stair", _rid(r), _sheet_of(r), _levels_of(r)[0],
                            "the stair's size rests on the printed scale note alone - the drawing's own dimensions do not "
                            "verify it - so its outline is not placed in feet", "stair")
                continue
            if outline:
                ppf_row = points_per_foot(p.get("scale_text"))
                if ppf_row is None:
                    refused.add("stair", _rid(r), _sheet_of(r), _levels_of(r)[0],
                                "the stair's drawing prints no scale, so its outline has no size in feet", "stair")
                    continue
            for lvl in _levels_of(r):
                got = place(r, "stair", ppf_override=ppf_row, level=lvl)
                if not got:
                    continue
                dx, dy, ppf, li, level = got
                ident = p.get("stair_id")
                tnote = _typical_note(r)
                base_c = {"level": level, "row": r, "sheet": _sheet_of(r), "name": p.get("id_text") or "stair",
                          "id": ident, "ppf": ppf, "source": "plan_stairs",
                          "rkey": f"{_rid(r)}@{level}" if tnote else _rid(r), "typical_note": tnote}
                if outline:
                    rects = []
                    for poly in outline:
                        xs_ = [q[0] - dx for q in poly]
                        ys_ = [q[1] - dy for q in poly]
                        rects.append((min(xs_), min(ys_), max(xs_), max(ys_)))
                    treads = [(t[0] - dx, t[1] - dy, t[2] - dx, t[3] - dy) for t in p.get("treads") or []]
                    cands.append(dict(base_c, rect=(min(q[0] for q in rects), min(q[1] for q in rects),
                                                    max(q[2] for q in rects), max(q[3] for q in rects)),
                                      outline=rects, treads=treads, n_lines=len(treads),
                                      spacing_in=[f.get("spacing_in") for f in p.get("flights") or []],
                                      direction=p.get("direction"), labels=plan_stair_direction.placed(p.get("labels"), dx, dy)))
                else:
                    at = p.get("at") or [0.0, 0.0]
                    x, y = at[0] - dx, at[1] - dy
                    cands.append(dict(base_c, rect=(x, y, x, y), outline=None, treads=[], n_lines=0))

    def area_stair_cands():
        out = []
        for e in elements:
            nm = str(((e["row"].get("payload") or {}).get("name")) or "")
            m_ = STAIR_NAME.match(nm)
            if e["kind"] != "area" or not m_:
                continue
            pts = [p for sh in e["shapes"] for p in sh[1]]
            xs_, ys_ = [p[0] for p in pts], [p[1] for p in pts]
            out.append({"level": e["level"], "rect": (min(xs_), min(ys_), max(xs_), max(ys_)),
                        "row": e["row"], "sheet": e["sheet"], "name": nm, "ppf": e["ppf"], "outline": None,
                        "treads": [], "n_lines": 0, "id": (m_.group("id") or "").upper() or None,
                        "source": "plan_areas", "rkey": e.get("rid"),
                        "typical_note": (e.get("extra") or {}).get("typical_note")})
        return out
    read_stair_cands()
    # the areas path is the secondary source, under the same rule: a stair named by an area row where the drawing
    # reader found no stair there (a label box inside a read outline is the same stair, not a second one)
    for ac in area_stair_cands():
        cx, cy = (ac["rect"][0] + ac["rect"][2]) / 2.0, (ac["rect"][1] + ac["rect"][3]) / 2.0
        slack = 3.0 * (ac["ppf"] or base_ppf)
        inside = [c for c in cands if c["level"] == ac["level"] and c.get("outline")
                  and any(q[0] - slack <= cx <= q[2] + slack and q[1] - slack <= cy <= q[3] + slack for q in c["outline"])]
        if inside:
            if not inside[0].get("id") and ac.get("id"):
                inside[0]["id"] = ac["id"]
            continue
        cands.append(ac)
    for c in cands:
        if c["level"] in alone:
            refused.add("stair", _rid(c["row"]), c["sheet"], c["level"], "its floor stands beside the building, so it is not joined to the stairs of the other floors", "stair")
    cands = [c for c in cands if c["level"] not in alone]
    stair_made, stair_no = stair_shafts(cands, lv["levels"], base_ppf)
    for c, why in stair_no:
        refused.add("stair", _rid(c["row"]), c["sheet"], c["level"], why, "stair")
    # the top of a run: a stair proved up to a floor that is the last one with a plan has a flight above it that
    # the model cannot draw when the next printed level has no plan in the model. Said, never silent.
    drawn_levels = {e["level"] for e in elements if e.get("level")}
    order_lv = sorted(lv["levels"], key=lambda k: lv["levels"][k]["bottom"])
    above = {x: y for x, y in zip(order_lv, order_lv[1:]) if abs(lv["levels"][x]["top"] - lv["levels"][y]["bottom"]) < 1e-6}
    top_of: Dict[int, int] = {}
    run_open = set()                # the stairs drawn no higher only because the next floor has no plan in the model
    for q in stair_made:
        cur = top_of.get(q["col"])
        if cur is None or lv["levels"][cands[q["hi"]]["level"]]["bottom"] > lv["levels"][cands[cur]["level"]]["bottom"]:
            top_of[q["col"]] = q["hi"]
    for col, i in sorted(top_of.items()):
        c = cands[i]
        nxt = above.get(c["level"])
        if nxt and nxt not in drawn_levels:
            run_open.add(col)
            refused.add("stair", _rid(c["row"]), c["sheet"], c["level"],
                        f"{_floor_words(c['level'])} is the highest floor of this stair that has a plan in the model; "
                        f"{_floor_words(nxt)} has no plan in the model, so nothing above {_floor_words(c['level'])} is drawn", "stair")

    # ── the origin: the base level's wall outline, SW corner ──────────────
    on_base = lambda e: plan_of(e["row"], e["level"]) == base_key          # noqa: E731
    bw = [e for e in elements if e["kind"] == "wall" and on_base(e)]
    pool = bw or [e for e in elements if on_base(e)] or elements
    built = [e for e in elements if e["level"] not in alone]              # (a floor that stands beside the building says nothing about where it ends)
    # a part read far away from everything else says nothing about where the building ends
    away = stray([_el_box(e) for e in built], base_ppf, [id(e["row"]) for e in built])
    lost = {id(built[i]) for i in away}
    pool = [e for e in pool if id(e) not in lost] or pool
    xs = [v for e in pool for sh in e["shapes"] for v in _xs(sh)]
    ys = [v for e in pool for sh in e["shapes"] for v in _ys(sh)]
    x_min, x_max, y_min, y_max = min(xs), max(xs), min(ys), max(ys)
    ppf = base_ppf
    outline = {"x0": 0.0, "x1": (x_max - x_min) / ppf, "z0": (y_min - y_max) / ppf, "z1": 0.0,
               "from": "the base level's walls" if bw else "the base level's elements"}
    # The ground the plan pictures cover: every floor's walls, columns and doors, for an upper floor can reach past the base floor.
    all_of = [_el_box(e) for e in built if id(e) not in lost and e["kind"] in ("wall", "shear_wall", "bearing_wall", "braced_frame", "column", "door", "opening")] \
        or [_el_box(e) for e in built if id(e) not in lost]           # no wall anywhere: the rooms and stairs of every floor say it
    plan_ft = {"x0": min([0.0] + [(b[0] - x_min) / ppf for b in all_of]), "x1": max([outline["x1"]] + [(b[2] - x_min) / ppf for b in all_of]),
               "z0": min([outline["z0"]] + [(b[1] - y_max) / ppf for b in all_of]), "z1": max([0.0] + [(b[3] - y_max) / ppf for b in all_of])}

    def _col_key(col):      # stairs are numbered from the lowest floor, west to east, then north to south
        c = min((cands[q["lo"]] for q in stair_made if q["col"] == col),
                key=lambda c: lv["levels"][c["level"]]["bottom"])
        return (lv["levels"][c["level"]]["bottom"], (c["rect"][0] + c["rect"][2]) / 2, (c["rect"][1] + c["rect"][3]) / 2)
    cols = sorted({sh["col"] for sh in stair_made}, key=_col_key)
    tread_nodes = 0
    col_members: Dict[int, set] = defaultdict(set)
    col_levels: Dict[int, set] = defaultdict(set)
    for sh in stair_made:
        col_members[sh["col"]] |= {sh["lo"], sh["hi"]}
        col_levels[sh["col"]] |= {cands[sh["lo"]]["level"], cands[sh["hi"]]["level"]}
    for sh in sorted(stair_made, key=lambda q: (cols.index(q["col"]), lv["levels"][cands[q["lo"]]["level"]]["bottom"])):
        lo_c, hi_c = cands[sh["lo"]], cands[sh["hi"]]
        lo_l, hi_l = lv["levels"][lo_c["level"]], lv["levels"][hi_c["level"]]
        x0, y0, x1, y1 = lo_c["rect"]
        no = cols.index(sh["col"]) + 1
        with_outline = [c for c in (lo_c, hi_c) if c.get("outline")]
        src = max(with_outline, key=lambda c: _union_area(c["outline"])) if with_outline else None
        order = sorted(col_levels[sh["col"]], key=lambda k: lv["levels"][k]["bottom"])
        run_sheets = sorted({cands[i]["sheet"] for i in col_members[sh["col"]]})
        ident = next((c["id"] for c in (lo_c, hi_c) if c.get("id")), None)
        shaft_rid = f"stair:{lo_c.get('rkey') or _rid(lo_c['row'])}+{hi_c.get('rkey') or _rid(hi_c['row'])}"
        extra = {"level_to": hi_c["level"], "stair_no": no, "printed_name": lo_c["name"], "stair_id": ident,
                 "run_from": order[0], "run_to": order[-1], "run_sheets": run_sheets, "proven_by": sh["basis"]}
        if sh["col"] in run_open:
            extra["run_open"] = True
        tn = next((c["typical_note"] for c in (lo_c, hi_c) if c.get("typical_note")), None)
        if tn:
            extra["typical_note"] = tn
        if src is not None:
            other = hi_c if src is lo_c else lo_c
            n_ln = src["n_lines"]
            extra.update(
                footprint_basis=STAIR_OUTLINE_BASIS, outline_read=True, outline_sheet=src["sheet"],
                tread_lines=n_ln, read_text=(
                    f"outline" + (f" and {n_ln} tread lines" if n_ln else "") + f" read on {src['sheet']}"
                    + (f"; same stair on {other['sheet']}" if other["sheet"] != src["sheet"] else "")))
            up = plan_stair_direction.goes_up(lo_c, hi_c)
            extra["way_up_from"] = up["why"]
            if up["up"]:        # where on the stair, which way it climbs there (feet, as the file has them), and 0 the first flight, 1 the last
                extra["way_up"] = [[round((q["x"] - x_min) / ppf, 2), round((q["y"] - y_max) / ppf, 2), q["dx"], q["dy"], q["end"]] for q in up["up"]]
            elements.append({
                "row": lo_c["row"], "kind": "stair",
                "shapes": [("prism", [(q[0], q[1]), (q[2], q[1]), (q[2], q[3]), (q[0], q[3])]) for q in src["outline"]],
                "z0": lo_l["bottom"], "z1": hi_l["bottom"], "level": lo_c["level"], "sheet": lo_c["sheet"],
                "status": "proven", "height_status": STAIR_OUTLINE_HEIGHT, "label": f"stair {no}",
                "ppf": base_ppf, "derived": True, "rid": shaft_rid, "extra": extra, "rows_used": [lo_c["row"], hi_c["row"]]})
            if src["treads"]:
                t = STAIR_TREAD_HALF_FT * base_ppf
                strips = []
                for (ax, ay, bx, by) in src["treads"]:
                    if abs(by - ay) <= abs(bx - ax):
                        strips.append(("rect", min(ax, bx), (ay + by) / 2 - t, max(ax, bx), (ay + by) / 2 + t))
                    else:
                        strips.append(("rect", (ax + bx) / 2 - t, min(ay, by), (ax + bx) / 2 + t, max(ay, by)))
                elements.append({
                    "row": src["row"], "kind": "stair_treads", "shapes": strips,
                    "z0": lo_l["bottom"] + STAIR_TREAD_H0_FT, "z1": lo_l["bottom"] + STAIR_TREAD_H1_FT,
                    "level": lo_c["level"], "sheet": src["sheet"], "status": "proven",
                    "height_status": STAIR_TREADS_HEIGHT, "label": f"stair {no} treads", "ppf": base_ppf,
                    "derived": True, "rid": f"stair_treads:{shaft_rid}",
                    "extra": {"level_to": hi_c["level"], "stair_no": no, "stair_id": ident, "tread_lines": n_ln,
                              "outline_sheet": src["sheet"], "footprint_basis": STAIR_TREADS_HEIGHT}})
                tread_nodes += 1
        else:
            extra.update(footprint_basis=STAIR_FOOTPRINT, outline_read=False,
                         read_text=f"named on {lo_c['sheet']} and on {hi_c['sheet']}; its outline is not read")
            elements.append({
                "row": lo_c["row"], "kind": "stair", "shapes": [("marker", (x0 + x1) / 2.0, (y0 + y1) / 2.0, STAIR_DISC_R_FT * base_ppf)],
                "z0": lo_l["bottom"], "z1": hi_l["bottom"], "level": lo_c["level"], "sheet": lo_c["sheet"], "status": "proven",
                "height_status": STAIR_HEIGHT, "label": f"stair {no}", "ppf": base_ppf, "derived": True,
                "rid": shaft_rid, "extra": extra, "rows_used": [lo_c["row"], hi_c["row"]]})

    # the slabs and the lines of the trades stand in a building whose place is settled: they come last and move nothing
    def offset_of(page_id):
        reg = regs.get(str(page_id)) or {}
        same = page_ppf.get(str(page_id)) or {base_ppf}
        return (float(reg.get("dx") or 0.0), float(reg.get("dy") or 0.0)) if reg.get("usable") and not reg.get("alone") and all(abs(v - base_ppf) <= _PPF_TOL for v in same) else None
    upright: Dict[str, List[Tuple[str, List[float]]]] = defaultdict(list)          # {level: the shafts and stairs its plan draws}, also of a floor with no height
    for r in [*door_rows, *stair_rs]:
        p = r.get("payload") or {}
        got = [(s["what"], s["box"]) for s in r.get("shafts") or ()] if r.get("record_type") == RECORD_DOORS else \
            [("stair", [f(q[k] for q in ring) for f in (min, max) for k in (0, 1)]) for ring in p.get("outline") or ()] if p.get("kind") == "stair" and p.get("scale_verified") and not p.get("id_conflict") else []
        off = offset_of(plan_of(r)) if got else None
        for lvl in _levels_of(r) if off else ():
            upright[same_floor.get(lvl, lvl)] += [(what, [b[0] - off[0], b[1] - off[1], b[2] - off[0], b[3] - off[1]]) for what, b in got if lvl]
    parts_only: List[Dict[str, Any]] = []
    wells = FRAME.wells(upright, lv["levels"])
    apart = [[e for e in elements if e["level"] not in alone], *([e for e in elements if e["level"] == lvl] for lvl in alone)] if alone else [elements]
    for p in [q for part in apart for q in FRAME.slabs(part, lv["levels"], holes, slabs_said, base_ppf, wells)]:
        if p["part"]:
            parts_only.append({"kind": "floor slab", "what": "A part of the floor slab" + _on_floors([p["level"]]), "levels": [p["level"]],
                               "why": f"the walls read on this floor close round about {p['part'][0]:,.0f} sq ft only, and the floor over it stands on about {p['part'][1]:,.0f} sq ft"})
        at = next(e for e in elements if e["level"] == p["level"] and e["kind"] in FRAME.OUTLINE_KINDS)
        elements.append({"row": at["row"], "kind": "floor_slab", "shapes": [("plate", p["outer"], p["holes"])], "z0": p["z0"], "z1": p["z1"], "level": p["level"],
                         "sheet": at["sheet"], "status": "confirmed" if p["confirmed"] else "thin", "height_status": "its top is this floor's printed line", "size": p["size"],
                         "label": f"floor slab, {_floor_words(p['level'])}", "ppf": base_ppf, "derived": True, "rid": f"floor_slab:{track}:{p['level']}", "light": True,
                         "extra": {"system": None, "size_said": p["confirmed"] is not None, "height_said": p["said"], "openings": p["openings"]}})
    circles: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for e in elements:
        if e["kind"] == "stack":
            _c, x, y, r = e["shapes"][0]
            circles[(str(e["row"].get("plumbing_sheet") or ""), e["level"])].append({"x": x, "y": y, "r": r, "tag": e.get("tag"), "size": e.get("size"), "system": (e.get("extra") or {}).get("system")})
    slab_over = {k: slabs_said[u]["in"] / 12.0 for k in lv["levels"] for u in lv["levels"]
                 if u in slabs_said and abs(lv["levels"][k]["top"] - lv["levels"][u]["bottom"]) < 1e-6}
    passing = [f for r in riser_rows if r.get("record_type") == RECORD_RISERS for f in r.get("floors") or ()]
    passing, lost_risers = LINES.sound(passing)
    if places.shared:                                    # a riser stands by the plan of its own floor
        passing = [dict(f, page_id=places.at(f["page_id"], None, LINES.level_token(f["floor"])) or f["page_id"]) for f in passing]
    known = [str(r.get("level")) for r in regs.values() if r.get("level")]
    sheet_names = {k: VIEWS.bare(r.get("sheet_number")) for k, r in regs.items()}
    LINES.settle_pipes([e for e in elements if e["kind"] == "stack"], passing, offset_of, base_ppf)
    row_of = {e["level"]: e["row"] for e in reversed(elements)}
    elements += [dict(p, row=row_of.get(p["level"]) or elements[0]["row"]) for p in LINES.riser_parts(
        passing, levels=lv["levels"], offset_of=offset_of, refused=refused, slab_ft=slab_over, ppf=base_ppf, sheets=sheet_names, known=known)]
    by_people, people_no = LINES.placed_parts(passing, _on_floors, levels=lv["levels"], offset_of=offset_of, slab_ft=slab_over, ppf=base_ppf, sheets=sheet_names, known=known)
    elements += [dict(p, row=row_of.get(p["level"]) or elements[0]["row"]) for p in by_people]
    all_of += [_el_box(e) for e in elements if e["level"] in alone and e["kind"] != "floor_slab"]
    # without a wall or a frame nothing says where the building ends: room labels and a stair do not, and no line is left out for lying beyond them
    ground = (min(b[0] for b in all_of), min(b[1] for b in all_of), max(b[2] for b in all_of), max(b[3] for b in all_of)) if any(
        e["kind"] in FRAME.OUTLINE_KINDS for e in elements) else (-math.inf, -math.inf, math.inf, math.inf)
    line_rows = [r for r in stack_rows if r.get("record_type") == "pipe_segments"] + [r for r in line_rows if r.get("record_type") == RECORD_LINES]
    runs, run_feet, no_lines = LINES.line_parts(line_rows, place=place, problem=pair_problem, unsure=not_confirmed, refused=refused, risers=circles, box=ground, ppf=base_ppf,
                                      rid_of=_rid, sheet_of=lambda r: _sheet_of(r) or places.number(_page_of(r)), read_sheet_of=_read_sheet_of, levels_of=_levels_of, note_of=_typical_note)
    no_room, ceiling, passes, not_crossed = LINES.hang_parts(runs, elements, lv["levels"], slab_over, base_ppf, (x_min, y_max), _on_floors)
    elements += runs

    meshes: List[Mesh] = []
    outs: List[Dict[str, Any]] = []
    solids: Dict[str, List[List[float]]] = {}
    for e in elements:
        m = Mesh()
        fx = lambda x: (x - x_min) / ppf          # noqa: E731
        fz = lambda y: (y - y_max) / ppf          # noqa: E731
        y0, y1 = e["z0"], e["z1"]
        for sh in e["shapes"]:
            if sh[0] == "rect":
                _, a, b, c, d = sh
                m.box(fx(min(a, c)), fx(max(a, c)), y0, y1, fz(min(b, d)), fz(max(b, d)), bottom=e["kind"] != "wall")
            elif sh[0] == "circle":
                _, cx, cy, r = sh
                m.cylinder(fx(cx), fz(cy), r / ppf, y0, y1)
            elif sh[0] == "marker":
                _, cx, cy, _r = sh        # a pole floor mark to floor mark, a small disc at each floor
                m.cylinder(fx(cx), fz(cy), STAIR_POLE_R_FT, y0, y1, sides=12)
                m.cylinder(fx(cx), fz(cy), STAIR_DISC_R_FT, y0, y0 + STAIR_DISC_T_FT, sides=20)
                m.cylinder(fx(cx), fz(cy), STAIR_DISC_R_FT, y1 - STAIR_DISC_T_FT, y1, sides=20)
            elif sh[0] == "prism":
                pts = [(fx(x), fz(y)) for x, y in sh[1]]
                m.flat(pts, y0)
                m.flat(pts, y1)
                for i in range(len(pts)):
                    (xa, za), (xb, zb) = pts[i], pts[(i + 1) % len(pts)]
                    nx, nz = (zb - za), -(xb - xa)
                    ln = math.hypot(nx, nz) or 1.0
                    m.quad((xa, y0, za), (xb, y0, zb), (xb, y1, zb), (xa, y1, za), (nx / ln, 0, nz / ln))
            elif sh[0] == "flat":
                m.flat([(fx(x), fz(y)) for x, y in sh[1]], y0)
            elif sh[0] == "plate":
                FRAME.draw_plate(m, *([[(fx(x), fz(y)) for x, y in ring] for ring in rings] for rings in sh[1:3]), y0, y1)
            elif sh[0] == "tube":
                LINES.tube(m, [(fx(x), z, fz(y)) for x, y, z in sh[1]], sh[2])
            elif sh[0] == "duct":
                LINES.box_duct(m, [(fx(x), z, fz(y)) for x, y, z in sh[1]], sh[2], sh[3])
        meshes.append(m)
        if plain(e["kind"]) in _STANDS and e["status"] != "window" and not (e.get("extra") or {}).get("above_opening"):
            lo, hi = m.bounds()
            solids.setdefault(e["level"], []).append([round(v, 2) for v in (lo[0], lo[2], hi[0], hi[2])])
        row = e["row"]
        rid = e.get("rid") or _rid(row)
        status = e["status"] or ""
        name = f"{plain(e['kind'])} | {e['level']}"            # (its sheet, state and row are in the words beside it, once)
        ex = {"id": rid, "kind": plain(e["kind"]), "track": track, "sheet": e["sheet"],
              "level": e["level"], "status": status, "height_status": e["height_status"],
              "label": e.get("label"), "tag": e.get("tag"), "size": e.get("size"),
              "wall_type": e.get("wall_type"),
              "z_bottom_ft": round(e["z0"], 4), "z_top_ft": None if e["z1"] is None else round(e["z1"], 4),
              "height_confirmed": e["height_status"].startswith("printed wall height")}
        if e.get("light"):          # there are many of these: what says nothing about them is left out
            ex = {k: v for k, v in ex.items() if v is not None and k not in ("height_confirmed", "height_status")}
        read_on = e.get("read_sheet") or (None if e.get("light") and e.get("derived") else _read_sheet_of(row))
        if read_on:
            ex["read_sheet"] = read_on
        ex.update(e.get("extra") or {})
        if e["level"] in alone:
            ex["alone"] = True                                # it stands beside the building: its place over the others is not proven
        e["name"], e["extras"] = name, ex
        outs.append(e)

    # (a set whose walls cannot be read still has its floors: whatever stands on one makes it a floor, but a unit on the roof makes no storey of the roof)
    floors_drawn = sorted({e["level"] for e in outs if e["kind"] in FRAME.OUTLINE_KINDS or not LINES.HIGH.is_roof(e["level"])}, key=_level_key)
    slabs = LINES.slabs_over(passing, floors_drawn, levels=lv["levels"], known=known)
    counts: Dict[str, int] = defaultdict(int)
    for e in outs:
        counts[IN_DOUBT if _in_doubt(e["row"]) else plain(e["kind"])] += 1
    manifest = []
    for e in outs:
        manifest.append({k: e["extras"][k] for k in ("id", "kind", "sheet", "level", "status", "height_status",
                                                      "label", "tag", "z_bottom_ft", "z_top_ft", "height_confirmed",
                                                      "level_to", "stair_no", "stair_id", "tread_lines", "run_from", "run_to", "run_open",
                                                      "run_sheets", "outline_read", "read_text", "proven_by", "typical_note",
                                                      "width_in", "gap_in", "size_w_in", "size_h_in", "size_from", "size_sheet", "size_other_w_in",
                                                      "size_other_h_in", "size_other_sheet", "door_type", "window_type", "swing", "swing_side", "hinge", "open_deg", "leaves",
                                                      "above_opening", "shape", "type_note", "wall_type", "system", "size", "size_said", "height_said",
                                                      "system_note", "size_note", "feet", "openings", "pitch", "too_long", "placed_by", "place_note") if k in e["extras"]})
    gmeta = {"track": track, "track_label": label, "units": "feet (1 scene unit = 1 ft)",
             "axes": "glTF X=east, Y=up (printed elevation, ft), Z=south; origin at the base level's south-west corner",
             "tracks_never_summed": True, "model_version": MODEL_VERSION,
             "heights_basis": _heights_basis(lv, printed_h_in, wall_h, floor_to_floor if ftf_ok else None),
             "outline_ft": outline, "base_sheet": base.get("sheet_number")}
    glb = write_glb(outs, meshes, name=f"model_{track}", extras=gmeta)
    res.update({"status": "ready", "reason": None, "elements": manifest, "counts": dict(counts),
                "refused": refused.grouped(), "refused_detail": refused.items,
                "level_coverage": level_coverage(lv, manifest, refused.items, list(regs.values())),
                "not_drawn": not_drawn(counts, wall_rows, structure_rows, stack_rows) + doubts_left_out(wall_rows, same_floor) + no_stairs(counts, stair_rs, floors_drawn) + parts_only + people_no + lost_risers
                + LINES.not_drawn([i for i in refused.items if i["kind"] not in ("duct_riser", "sprinkler_riser") or i["level"] not in slabs] + no_lines, outs, line_rows, _on_floors, "" if passing else (risers_why or {}).get(track, ""), floors_drawn)
                + LINES.riser_gaps(passing, outs, floors_drawn, _on_floors, levels=lv["levels"], known=known) + LINES.pipe_gaps(passing, floors_drawn, _on_floors),
                "systems": LINES.totals(outs, plain), "run_feet": run_feet, "drops": LINES.drops(runs, elements, lv["levels"], slab_over), "no_room_to_fall": no_room, "ceiling": ceiling, "passes_through": passes, "not_crossed": not_crossed,
                "typical": typical_sentences(outs) + position_sentences(regs.values()) + LINES.work_sentences(outs, _on_floors),
                "door_marks": door_marks(marks_on, outs, list(regs.values()), list(door_rows) + list(walls) + list(areas), same_floor),
                "rows": _row_counts(walls, structure, stacks, areas, outs, refused.items, stair_rs),
                "stairs": {"candidates": len(cands), "shafts": len(stair_made), "refused": len(stair_no),
                           "tread_nodes": tread_nodes, "columns": len(cols)},
                "writing": _writing(door_rows), "alone": VIEWS.said(alone, level_words),
                "heights_basis": gmeta["heights_basis"], "glb": glb, "outline_ft": outline, "plan_ft": plan_ft, "solids": solids,
                "origin_pt": {"x": x_min, "y": y_max, "pt_per_ft": ppf, "frame": f"{base.get('sheet_number')} display points"},
                "registrations": [{k: r.get(k) for k in ("page_id", "created_at", "sheet_number", "level", "is_base", "usable", "dx", "dy",
                                                         "anchors", "margin", "anchor_fraction", "refused",
                                                         "position_not_proven", "alone") if k in r or k not in ("position_not_proven", "alone")}
                                  for r in regs.values()]})
    return res


def _writing(door_rows: Sequence[dict]) -> Dict[str, str]:
    """{page: where its words stand}, of all the plans it draws."""
    out: Dict[str, List[str]] = defaultdict(list)
    for r in door_rows:
        if r.get("record_type") == RECORD_DOORS and r.get("writing"):
            out[str(r.get("page_id"))].append(r["writing"])
    return {k: v[-1] if len(v) == 1 else " ".join(v) for k, v in out.items()}


def typical_sentences(drawn: Sequence[dict]) -> List[str]:
    """One plain sentence per typical-floor sheet that is in the model: it is one drawing, shown on each floor it names."""
    from lib.plan_sheet_roles import title_levels
    seen: Dict[str, List[str]] = {}
    for e in drawn:
        note = (e.get("extra") or {}).get("typical_note") or (e.get("extras") or {}).get("typical_note")
        if note and e.get("sheet") and e["sheet"] not in seen:
            named = _typical_of(e["row"])
            # (a stack's note names its pipe sheet's floors, which may be fewer than the plan's)
            if named and (e["row"].get("record_type") not in _ON_ARCH
                          or named == title_levels((e["row"].get("a_sheet") or {}).get("sheet_title"))):
                seen[e["sheet"]] = named
    return [f"Floors {_names(lv)} share one drawing, {sh}. It is shown on each of them." for sh, lv in seen.items() if lv]


def position_sentences(regs: Iterable[dict]) -> List[str]:
    """One plain sentence per storey whose plan was set over the base plan with no second reading to prove where it goes,
    and per storey stored before that was asked."""
    out = []
    for r in regs:
        if not r.get("usable") or r.get("is_base") or r.get("alone"):
            continue
        if r.get("position_not_proven"):
            out.append(f"{r.get('sheet_number')} is set over {r['through']}, and that one over {r.get('base_sheet')} by its own linework only: nothing proves "
                       "that position, so do not measure between these floors and the ones under them in this model." if r.get("through") else
                       f"{r.get('sheet_number')} is set over {r.get('base_sheet')} by its own linework only: nothing else on the two "
                       "sheets proves that position, so do not measure between these floors in this model.")
        elif int(r.get("model_version") or 0) < PROOF_VERSION:
            out.append(f"{r.get('sheet_number')} was set over {r.get('base_sheet')} before that position was proven by a second "
                       "reading: read the plans again before measuring between these floors in this model.")
    return out


def scale_sentence(scale: Optional[dict]) -> str:
    """One plain sentence on what every length in the model rests on ('' when it is not known)."""
    sc = scale or {}
    if not sc.get("text"):
        return ""
    if sc.get("source") == "dimensions" and not sc.get("printed"):
        return f"Sizes follow a scale of {sc['text']}: {sc.get('sheet')} prints no scale with its plan, and the plan's own dimensions prove this one."
    how = ("the drawing's own dimensions agree with it" if sc.get("source") in ("stairs", "dimensions")
           else "it is the scale printed with the walls")
    return f"Sizes follow the {sc['text']} scale printed on {sc.get('sheet')}: {how}."


def not_drawn(counts: Dict[str, int], wall_rows: Sequence[dict], structure_rows: Sequence[dict],
              stack_rows: Sequence[dict] = ()) -> List[Dict[str, str]]:
    """The kinds of part the model holds NONE of, each with the plain reason, so a model of stairs and room
    labels alone is never taken for a whole building: [{"kind", "what", "why"}]. The strong walls of the structure are
    not the walls of the rooms: a model with only those says the rooms' are missing, and the doors and windows that
    stand in them. The reason is the one the stored rows give, never a guess."""
    out: List[Dict[str, str]] = []
    if "wall" not in counts and IN_DOUBT not in counts:
        # the refusals only: a layer asked about or a legend question is no reason a wall is missing, and what was read and is no wall (a column, a fixture, an
        # opening) is one only where no sheet says why it has none
        said = [r.get("payload") or {} for r in wall_rows if (r.get("payload") or {}).get("kind") not in ("wall", "unlisted_layer", "legend_issue", "legend_full_height")]
        whys = sorted({"the plan is a picture" if q.get("picture") else str(q.get("why") or "") for q in [q for q in said if q.get("kind") == "refused_sheet"] or said} - {""})
        if not any((r.get("payload") or {}).get("kind") == "wall" for r in wall_rows) and whys \
                and all("no wall layer" in w for w in whys):
            why = "these drawings do not tell walls from other lines, so we could not read them"
        elif whys:
            why = "no wall could be read: " + "; ".join(whys)
        else:
            why = "no wall could be read from these drawings"
        strong = any(k in counts for k in ("shear wall", "bearing wall", "braced frame"))
        out.append({"kind": "wall", "what": "Room walls" if strong else "Walls", "why": why})
        if "door" not in counts and "window" not in counts:
            out.append({"kind": "door", "what": "Doors and windows",
                        "why": "we place each one in its wall, and the room walls could not be read"})
    if not any(k in counts for k in ("structural post", "post", "beam", "header", "joist bay", "hold-down zone")) \
            and not structure_rows:
        out.append({"kind": "structure", "what": "Posts, beams and braces",
                    "why": "we have no drawing of them in this set"})
    if "plumbing stack" not in counts and "pipe run" not in counts:
        out.append({"kind": "stack", "what": "Pipes",
                    "why": "none of them could be placed on the floor plans" if stack_rows
                    else "we have no plumbing drawing in this set"})
    return out


def no_stairs(counts: Dict[str, int], stair_rows: Sequence[dict], floors: Sequence[str]) -> List[Dict[str, str]]:
    """What is said of a building of several floors that has no stair in the model."""
    if "stair" in counts or len(floors) < 2:
        return []
    return [{"kind": "stair", "kinds": ["stair"], "what": "Stairs", "levels": [], "why": "stairs were found on the plans, and none could be proven to go from one floor to the next" if any(
        (r.get("payload") or {}).get("kind") == "stair" for r in stair_rows) else "no stair was read on these plans"}]


def level_coverage(lv: Dict[str, Any], elements: Sequence[dict], refused_items: Sequence[dict],
                   regs: Sequence[dict]) -> Dict[str, Any]:
    """Which of the levels the drawings print a mark for are IN the model, and
    for each that is not, why - in plain words. A building the marks say has
    seven floors and a roof must never be shown as "the whole building" when
    only four floors were read.

    {"shown": [{"level", "label"}], "missing": [{"level", "label", "why"}],
     "note": str | None}. Levels bottom to top, as the marks print them. A
    level with no element and no row that names it is missing because no plan
    of it was read; one whose rows were all refused says the refusal of most of
    them. A floor whose plan WAS read and whose height was not is missing too: a
    building shown from its 2nd floor up says where its first floor is."""
    drawn = {e.get("level") for e in elements if e.get("level")}
    items = [(tok, info["bottom"], None, level_words(tok)) for tok, info in lv["levels"].items()
             if tok in drawn or not info.get("datum")]            # a mark that is only a height is no missing floor
    items += [(tok, g["bottom"], g["why"], level_words(tok)) for tok, g in (lv.get("gapped") or {}).items()]
    items += [(u["name"], u["bottom"], "no plan of this level was read: the drawings print its height, "
                                       "but no sheet for it has been read into the model",
               str(u["name"]).title()) for u in lv.get("unplaced") or []]
    known = {it[0] for it in items} | drawn
    low = min((_level_key(t) for t in lv["levels"]), default=(9, 0))
    for tok in sorted({i["level"] for i in refused_items if i.get("level") and not i.get("drawn")} - known, key=_level_key):
        if _level_key(tok)[0] == 8:                             # no floor of a building: the pipes under the slab
            continue
        items.append((tok, (-1e6 if _level_key(tok) < low else 1e6) + 100 * _level_key(tok)[0] + _level_key(tok)[1], None, level_words(tok)))
    ordered = sorted(items, key=lambda it: it[1])
    shown, missing = [], []
    for tok, _bottom, fixed_why, lab in ordered:
        if fixed_why is None and tok in drawn:
            shown.append({"level": tok, "label": lab})
            continue
        if fixed_why is not None:
            missing.append({"level": tok, "label": lab, "why": fixed_why})
            continue
        whys: Dict[str, int] = defaultdict(int)
        for i in refused_items:
            if i.get("level") == tok and i.get("why") and not i.get("drawn"):
                whys[str(i["why"])] += int(i.get("n") or 1)
        bad = [r for r in regs if r.get("level") == tok and not r.get("usable") and not r.get("is_base")]
        if whys:
            why = min(whys, key=lambda w: (-whys[w], w))
        elif bad:
            why = "the sheet does not register to the base plan: " + str(bad[0].get("refused") or "refused")
        else:
            why = ("no plan of this level was read: the drawings print its height, but no sheet for it "
                   "has been read into the model")
        missing.append({"level": tok, "label": lab, "why": why})
    note = None
    if missing:
        names = [m["label"] for m in missing]
        lst = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        note = (f"The drawings show {'these floors, but they are' if len(names) > 1 else 'this floor, but it is'} not in this model: {lst}. "
                "Only the floors shown could be drawn from the plans.")
    return {"shown": shown, "missing": missing, "note": note}


def _on_floors(levels: Sequence[str]) -> str:
    """" on the 2nd floor" / " on floors 2, 4 and 5" / " on floors 2 and 4 and the roof" / " under the lowest slab"."""
    from lib.plan_deck_height import floors_phrase
    under = " under the lowest slab" if "BELOW_SLAB" in levels else ""
    numbered = sorted((x for x in levels if re.fullmatch(r"FLOOR_\d+", x)), key=lambda x: int(x[6:]))
    said = (["the " + level_words(numbered[0]).lower()] if len(numbered) == 1 else [floors_phrase([{"level_token": x} for x in numbered])] if numbered else []) \
        + [("" if x.startswith("LEVEL_") else "the ") + level_words(x).lower() for x in sorted(levels, key=_level_key) if x not in numbered and x != "BELOW_SLAB"]
    under_ground = [x.endswith(("cellar", "basement")) for x in said]
    if said and under_ground[0] and False in under_ground:                         # "in the cellar and on the roof"
        i = under_ground.index(False)
        said = [*said[:i], "on " + said[i], *said[i + 1:]]
    return ((" in " if under_ground[0] else " on ") + _names(said) if said else "") + (" and" if said and under else "") + under


def _floor_words(level: str) -> str:
    return str(level).replace("_", " ").lower()


def _union_area(rects: Sequence[Tuple[float, float, float, float]]) -> float:
    """Area of a union of axis-aligned rectangles (x0, y0, x1, y1)."""
    rs = [r for r in rects if r[2] > r[0] and r[3] > r[1]]
    if not rs:
        return 0.0
    xs = sorted({v for r in rs for v in (r[0], r[2])})
    total = 0.0
    for xa, xb in zip(xs, xs[1:]):
        spans = sorted((r[1], r[3]) for r in rs if r[0] <= xa and r[2] >= xb)
        cur, end = 0.0, None
        for lo, hi in spans:
            if end is None or lo > end:
                cur += hi - lo
                end = hi
            elif hi > end:
                cur += hi - end
                end = hi
        total += cur * (xb - xa)
    return total


def outline_overlap(a: Sequence[tuple], b: Sequence[tuple]) -> float:
    """The fraction of the SMALLER of two outlines (lists of rectangles) that lies inside the other."""
    ua, ub = _union_area(a), _union_area(b)
    small = min(ua, ub)
    if small <= 0:
        return 0.0
    inter = ua + ub - _union_area(list(a) + list(b))
    return max(0.0, min(1.0, inter / small))


def _point_in_outline(x: float, y: float, rects: Sequence[tuple], slack: float) -> bool:
    return any(r[0] - slack <= x <= r[2] + slack and r[1] - slack <= y <= r[3] + slack for r in rects)


def stair_shafts(cands: Sequence[dict], levels: Dict[str, dict], ppf: float,
                 agree_in: Optional[float] = None,
                 min_overlap: Optional[float] = None) -> Tuple[List[dict], List[Tuple[dict, str]]]:
    """THE STAIR RULE. A shaft between two floors is drawn only when the stored rows PROVE all of:
      (a) the stair exists on both floors - a candidate on each of two ADJACENT levels;
      (b) it is the same stair at the same REGISTERED place: two read OUTLINES overlap by at least
          `min_overlap` (STAIR_OVERLAP_MIN, half) of the smaller; a stair that is only a position (a printed
          name, an area label) sits within `agree_in` inches (STAIR_AGREE_IN = plan_registration.TOL_WALL_SIDE_IN,
          the tolerance two floors' readings of one stack must agree within) of the other, or inside its outline;
      (c) where BOTH floors print an id ("STAIR A" ...) the ids are the same: a different id is a refusal.
    `cands`: {"level", "rect": (x0, y0, x1, y1) in the base plan's frame, points, "row", "sheet", "id",
    "outline": [rect, ...] | None}, already placed by the model's own registration. Returns (shafts, refusals):
    a shaft is {"lo", "hi", "col", "basis"} (candidates, lower and upper) and a refusal is (candidate, plain
    reason). Two stairs on one floor both agreeing with one on the next are not picked between. A stair that
    proves a shaft with a neighbouring floor is never refused for lacking the other neighbour (the top and the
    bottom of a run). Nothing here invents geometry."""
    tol_in = _stair_agree_in() if agree_in is None else float(agree_in)
    need = STAIR_OVERLAP_MIN if min_overlap is None else float(min_overlap)
    tol_pt = tol_in / 12.0 * ppf
    order = sorted(levels, key=lambda k: levels[k]["bottom"])
    up_of: Dict[str, str] = {}
    for a, b in zip(order, order[1:]):
        if abs(levels[a]["top"] - levels[b]["bottom"]) < 1e-6:      # a printed mark between them: not adjacent
            up_of[a] = b
    down_of = {b: a for a, b in up_of.items()}
    by_level: Dict[str, List[int]] = defaultdict(list)
    for i, c in enumerate(cands):
        by_level[c["level"]].append(i)

    def centre(i):
        x0, y0, x1, y1 = cands[i]["rect"]
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)

    def relate(i, j) -> dict:
        """{"ok", "why", "score", "basis"}: do candidates i and j show one stair?"""
        ci, cj = cands[i], cands[j]
        ia, ib = ci.get("id"), cj.get("id")
        oi, oj = ci.get("outline"), cj.get("outline")
        if oi and oj:
            frac = outline_overlap(oi, oj)
            geo, score = frac >= need, frac
            basis = f"the two read outlines overlap by {frac:.0%} of the smaller one (at least {need:.0%} is needed)"
            if frac < 0.05:
                gwhy = ("the drawings show this stair on only one floor: {lv} shows no stair where this one stands (the "
                        "nearest outline read there does not overlap it once the plans are registered): no shaft is drawn")
            else:
                gwhy = (f"its outline overlaps the nearest stair on {{lv}} by only {frac:.0%} of the smaller one once the "
                        f"plans are registered; at least {need:.0%} must coincide")
        elif oi or oj:
            outl, pt = (oi, centre(j)) if oi else (oj, centre(i))
            inside = _point_in_outline(pt[0], pt[1], outl, tol_pt)
            geo = inside
            d = min(math.hypot(pt[0] - (r[0] + r[2]) / 2.0, pt[1] - (r[1] + r[3]) / 2.0) for r in outl)
            score = 1.0 if inside else 0.0 - d / ppf
            basis = "the printed name on one floor lies inside the other floor's read outline"
            gwhy = ("its printed name lies outside the nearest read outline on {lv} once the plans are registered: "
                    "the drawings do not show it is the same stair")
        else:
            (ax, ay), (bx, by) = centre(i), centre(j)
            d = math.hypot(ax - bx, ay - by)
            geo, score = d <= tol_pt, -d
            basis = (f"a stair is named on {ci['sheet']} and on {cj['sheet']} at the same registered position, "
                     f"within {tol_in:g} in")
            gwhy = (f"the nearest stair on {{lv}} is {d / ppf * 12.0:.1f} in away; the same stair must sit within "
                    f"{tol_in:g} in once the plans are registered: no shaft is drawn")
        if ia and ib and ia != ib:
            return {"ok": False, "id_clash": True, "score": score if geo else score - 100.0, "basis": basis,
                    "why": (f"it is named {ci['name']!r} here and {cj['name']!r} on {{lv}}: two different stairs, "
                            "so no shaft joins them")}
        if geo:
            if ia and ib:
                basis += f"; both print the id {ia}"
            return {"ok": True, "score": score, "basis": basis, "why": ""}
        return {"ok": False, "score": score, "basis": basis, "why": gwhy}

    matched = [False] * len(cands)
    ambiguous: Dict[int, str] = {}
    nearest: Dict[int, Tuple[float, str, dict]] = {}
    pairs: List[Tuple[int, int, str]] = []
    for lo_lv, hi_lv in up_of.items():
        A, B = by_level.get(lo_lv, []), by_level.get(hi_lv, [])
        rel = {(a, b): relate(a, b) for a in A for b in B}
        near_a = {a: [b for b in B if rel[(a, b)]["ok"]] for a in A}
        near_b = {b: [a for a in A if rel[(a, b)]["ok"]] for b in B}
        for (a, b), r in rel.items():
            for me, other, lv_o in ((a, b, hi_lv), (b, a, lo_lv)):
                if me not in nearest or r["score"] > nearest[me][0]:
                    nearest[me] = (r["score"], lv_o, r)
        for a in A:
            if len(near_a[a]) == 1 and len(near_b[near_a[a][0]]) == 1:
                b = near_a[a][0]
                pairs.append((a, b, rel[(a, b)]["basis"]))
                matched[a] = matched[b] = True
            elif len(near_a[a]) > 1 or any(len(near_b[b]) > 1 for b in near_a[a]):
                ambiguous[a] = hi_lv
                for b in near_a[a]:
                    ambiguous[b] = lo_lv
    # one column per chain of pairs (a stair that runs up several floors is one stair)
    parent = list(range(len(cands)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for a, b, _basis in pairs:
        parent[find(a)] = find(b)
    shafts = [{"lo": a, "hi": b, "col": find(a), "basis": basis} for a, b, basis in pairs]
    refusals: List[Tuple[dict, str]] = []
    for i, c in enumerate(cands):
        if matched[i]:
            continue
        if i in ambiguous:
            why = (f"more than one stair on {_floor_words(ambiguous[i])} agrees with it once the plans are "
                   "registered, and the drawing does not say which is the same stair: none is drawn")
        elif i in nearest:
            _score, lv_o, r = nearest[i]
            why = r["why"].replace("{lv}", _floor_words(lv_o))
        else:
            nb = [x for x in (up_of.get(c["level"]), down_of.get(c["level"])) if x]
            where = c["sheet"]
            why = (f"the drawings show this stair on only one floor, {_floor_words(c['level'])} (read on {where})"
                   + (f"; {_floor_words(' or '.join(nb))} shows none" if nb else "; no floor next to it is modelled")
                   + ": no shaft is drawn")
        refusals.append((c, why))
    return shafts, refusals


def _row_counts(walls, structure, stacks, areas, drawn, refusals, stairs=()) -> Dict[str, Dict[str, int]]:
    out = {}
    drawn_by = defaultdict(int)
    seen_rows: set = set()
    for e in drawn:
        if _in_doubt(e["row"]):         # its feet are in no figure, and it is in no count of walls
            continue
        if e.get("derived"):            # a stair shaft stands on an area row that is already counted as a label
            continue
        if id(e["row"]) in seen_rows:   # a typical-floor row is drawn once per floor it names: it is still one row
            continue
        seen_rows.add(id(e["row"]))
        drawn_by[e["row"].get("record_type")] += 1
    ref_by = defaultdict(int)
    for r in refusals:
        ref_by[r["kind"]] += 1
    for name, rt, rows in (("walls", "wall", [w for w in walls if not _in_doubt(w)]), ("structure", "structure", structure),
                           ("stacks", "stack", stacks), ("areas", "area", areas)):
        out[name] = {"rows": len(rows), "drawn": drawn_by.get(rt, 0), "refused": len(rows) - drawn_by.get(rt, 0)}
    if stairs:      # only a project that has stair rows says so: the other counts are what they were
        used = {id(r) for e in drawn if e.get("derived") and e["kind"] == "stair" for r in e.get("rows_used", [])}
        n_drawn = sum(1 for r in stairs if id(r) in used)
        out["stairs"] = {"rows": len(stairs), "drawn": n_drawn, "refused": len(stairs) - n_drawn}
    return out


def _heights_basis(lv: dict, printed_in, wall_h, ftf=None) -> str:
    s = lv["basis"] + ". "
    first = [k for k, v in lv["levels"].items() if v.get("first_storey_from_datum")]
    if first:
        s += "The first storey runs from the lowest printed mark, as printed. "
    if printed_in:
        s += (f"Walls are {printed_in:g} in high as printed ({', '.join(wall_h.get('sheets') or [])}). ")
    elif ftf:
        who = ftf.get("confirmed_by") or "the project's operator"
        when = f" on {ftf['confirmed_at']}" if ftf.get("confirmed_at") else ""
        s = (f"Floor to floor, printed on {lv['sheet']} ({ftf['inches']:g} in between every pair of marks) and "
             f"confirmed by {who}{when}. " + s +
             "Walls, posts, shear walls, braced frames, bearing walls and stacks are drawn the full floor to floor: "
             "that is not a clear wall height and is never a quantity. ")
    else:
        s += (("The printed wall heights could not be read just now" if (wall_h or {}).get("unread") else
               "No sheet prints a wall height") + ": walls are drawn level to level and marked 'height not confirmed'; "
              "that drawn height is a full floor to floor, not a clear wall height, and is never a quantity. ")
    if not ftf:
        s += ("Posts, shear walls, braced frames, bearing walls and stacks are also drawn level to level, "
              "height not confirmed. ")
    s += ("Beams, headers, joist bays, hold-down zones and area labels are flat outlines at "
          "the level line: how high they hang is not printed. A beam whose schedule prints its depth is drawn that deep, under the line of the floor it carries. "
          "Pipes, sprinkler lines and ducts are drawn as high as they can go under the slab: their heights are not printed either.")
    return s


def _axis_rect(poly) -> bool:
    xs = sorted({round(p[0], 3) for p in poly})
    ys = sorted({round(p[1], 3) for p in poly})
    return len(xs) == 2 and len(ys) == 2


def _bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (min(xs), min(ys), max(xs), max(ys))


def _xs(sh):
    if sh[0] == "rect":
        return (sh[1], sh[3])
    if sh[0] in ("circle", "marker"):
        return (sh[1] - sh[3], sh[1] + sh[3])
    return tuple(p[0] for p in sh[1])


def _ys(sh):
    if sh[0] == "rect":
        return (sh[2], sh[4])
    if sh[0] in ("circle", "marker"):
        return (sh[2] - sh[3], sh[2] + sh[3])
    return tuple(p[1] for p in sh[1])


def build_all(*, wall_rows: Sequence[dict], structure_rows: Sequence[dict], stack_rows: Sequence[dict],
              area_rows: Sequence[dict], level_records: Dict[str, Optional[dict]],
              registrations: Sequence[dict], wall_heights: Optional[Dict[str, dict]] = None,
              labels: Optional[Dict[str, str]] = None, floor_to_floor: Optional[dict] = None,
              stair_rows: Sequence[dict] = (), door_rows: Sequence[dict] = (), opening_rows: Sequence[dict] = (),
              opening_schedules: Any = (),
              layer_answers: Optional[Dict[str, dict]] = None, line_rows: Sequence[dict] = (),
              slab_answers: Sequence[dict] = (), riser_rows: Sequence[dict] = (),
              risers_why: Optional[Dict[str, str]] = None) -> Dict[str, Dict[str, Any]]:
    """{track: build_track(...)} for every track that has a stored row. The
    tracks are built from their own rows only: a row is never read for a
    track that does not carry it. `level_records` / `wall_heights`: by track."""
    def track_of(r):
        return r.get("track") or (r.get("payload") or {}).get("track")

    tracks = sorted({track_of(r) for rows in (wall_rows, structure_rows, stack_rows, area_rows)
                     for r in rows if track_of(r) in ("filed", "post_co")})
    out = {}
    for t in tracks:
        mine = {k: [r for r in rows if track_of(r) == t] for k, rows in (
            ("wall_rows", wall_rows), ("structure_rows", structure_rows), ("stack_rows", stack_rows), ("area_rows", area_rows), ("stair_rows", stair_rows),
            ("door_rows", door_rows), ("opening_rows", opening_rows), ("line_rows", line_rows), ("riser_rows", riser_rows))}
        mine["registrations"] = list(registrations)

        def built(rows):
            return build_track(
                t, level_record=(level_records or {}).get(t), wall_height=(wall_heights or {}).get(t), label=(labels or {}).get(t), floor_to_floor=floor_to_floor,
                # {track: schedules}, or one list for all: a set's doors are sized by its own schedules
                opening_schedules=opening_schedules.get(t, ()) if isinstance(opening_schedules, dict) else opening_schedules,
                layer_answers=layer_answers, slab_answers=slab_answers, risers_why=risers_why, **rows)
        try:
            out[t] = built(mine)
        except (ValueError, TypeError, LookupError, AttributeError, ArithmeticError):
            fit, lost = _without_bad_rows(mine)         # one row with a number that is none does not keep the building from being drawn
            if not lost:
                raise
            out[t] = built(fit)
            out[t]["not_drawn"] = lost + list(out[t].get("not_drawn") or [])
        out[t]["unfit"] = unfit_framing(mine["structure_rows"])
    return out


#: what a stored row of each kind is, in words
_ROW_WORDS = {"wall_rows": "walls", "structure_rows": "parts of the structure", "stack_rows": "plumbing", "area_rows": "rooms", "stair_rows": "stairs",
              "door_rows": "doors and windows", "opening_rows": "door and window marks", "registrations": "the place of a sheet", "line_rows": "ducts and sprinkler lines",
              "riser_rows": "ducts and pipes that go up"}


def _without_bad_rows(rows: Dict[str, List[dict]]) -> Tuple[Dict[str, List[dict]], List[Dict[str, Any]]]:
    """(the rows without those that hold a number that is none, or an infinite one; what is said of the others, one line for each kind)."""
    def fits(r):
        try:
            json.dumps(r, default=str, allow_nan=False)
            return True
        except (ValueError, TypeError):
            return False
    out, lost = {}, []
    for k, some in rows.items():
        out[k] = [r for r in some if fits(r)]
        bad = [r for r in some if not fits(r)] if len(out[k]) < len(some) else []
        if bad:
            sheets = sorted({str(_sheet_of(r) or r.get("sheet_number") or r.get("sheet") or "") for r in bad} - {""})
            lost.append({"kind": "unread", "what": f"Some {_ROW_WORDS[k]}" if k != "registrations" else "The place of a sheet", "levels": [],
                         "why": f"what is stored of {'it' if k == 'registrations' else 'them'}{' from ' + ', '.join(sheets[:6]) if sheets else ''} could not be used; read the plans again"})
    return out, lost


def unfit_framing(structure_rows: Sequence[dict]) -> List[str]:
    """One sentence for each framing sheet that is read and not used because nothing says that it is of the architect's plan: a building
    that cannot be drawn yet has no list of what is left out of it, and says it in its reason."""
    why = {}
    for s in structure_rows:
        words = PARTS.whose_words(s.get("refused")) if not s.get("polygon_a") else None
        if words:
            why.setdefault((str((s.get("s_sheet") or {}).get("sheet_number") or "A structural drawing"), _floor_words(s.get("level"))), words)
    return [f"{sheet}: the structure of {floor} is not used, because {words}" for (sheet, floor), words in sorted(why.items())]


def file_name(model: Dict[str, Any]) -> str:
    """A short name for exactly this model file."""
    if not model.get("sha"):
        model["sha"] = hashlib.sha256(model.get("glb") or b"").hexdigest()[:16]
    return model["sha"]


def floor_plans(model: Dict[str, Any], project_id: str) -> List[Dict[str, Any]]:
    from lib.plan_floor_picture import address, placements
    # `searched`: the picture reaches past the building and the viewer trims it to its plan; `known_ft` is the ground of what was read
    return [{"level": p["level"], "sheet": p["sheet"], "box_ft": p["box_ft"], "url": address(project_id, p), "searched": True, "known_ft": p["core_ft"]}
            for p in placements(model)]


def summary(models: Dict[str, Dict[str, Any]], project_id: str) -> Dict[str, Any]:
    """The route's JSON (GET .../plan-model3d). The contract:
    {"status": "ready"|"not_ready", "reason", "tracks": [{"track", "label",
    "url", "elements": {kind: n}, "refused": [{"what", "why"}],
    "heights_basis"}]}. A track that could not be built is not in `tracks`;
    when none could, the status is not_ready and the reasons are named.
    Every reason is said in the plain words of lib.plan_model3d_plain; what the
    reading wrote stays in the model."""
    from lib import plan_model3d_plain as PLAIN
    tracks = []
    why = []
    for t, m in models.items():
        if m["status"] != "ready":
            said = PLAIN.whole(m["reason"])
            # already a whole sentence for the reader: shown as it is where it is the only thing to say (planTools.js ALREADY_PLAIN)
            alone = len(models) == 1 and not m.get("unfit") and said.startswith("Nothing could be built")
            why.append(said if alone else f"{m['label']}: {said}")
            why += [PLAIN.whole(u) for u in m.get("unfit") or []]
            continue
        levels = m.get("level_coverage") or {"shown": [], "missing": [], "note": None}
        tracks.append({"track": t, "label": m["label"],
                       # named after what is in the file, so a browser may keep it: another model has another name
                       "url": f"/api/projects/{project_id}/plan-model3d/{t}.glb?v={file_name(m)}",
                       "elements": m["counts"], "refused": PLAIN.refused(m["refused"]),
                       "heights_basis": m["heights_basis"],
                       "levels": dict(levels, missing=PLAIN.rows(levels.get("missing") or [])),
                       "not_drawn": PLAIN.rows(m.get("not_drawn") or []), "scale": scale_sentence(m.get("scale")),
                       "typical": [PLAIN.note(s) for s in m.get("typical") or []],
                       # the floors that stand beside the building, because no drawing proves where they lie over the others: [{"level", "label", "sheet", "why"}]
                       "alone": PLAIN.rows(m.get("alone") or []),
                       # how many doors the drawing marks on each floor and how many of them are drawn here
                       "door_marks": m.get("door_marks") or [],
                       # what is drawn of the pipes, sprinkler lines and ducts: [{"kind", "system", "level", "count", "feet"}]
                       "systems": m.get("systems") or [],
                       "drops": m.get("drops") or [], "no_room_to_fall": PLAIN.rows(m.get("no_room_to_fall") or []), "ceiling": m.get("ceiling") or [],
                       "passes_through": m.get("passes_through") or [],
                       # the floors of which `ceiling` and `passes_through` say nothing, because it was not worked out: [{"level", "said"}]
                       "not_crossed": m.get("not_crossed") or [],
                       # the file's size, so a page can show honest progress while the file comes down squeezed
                       "bytes": len(m.get("glb") or b""),
                       # each floor's own plan drawing, for the floors whose sheet is proven to line up (lib/plan_floor_picture.py)
                       "floor_plans": floor_plans(m, project_id)})
    if not tracks:
        return {"status": "not_ready", "reason": "; ".join(why) or PLAIN.NOT_READ,
                "tracks": []}
    return {"status": "ready", "reason": ("; ".join(why) or None), "tracks": tracks}


# ══════════════════════════════════════════════════════════════════════════
# the glyph pass's step: register every level's plan to the base plan
# ══════════════════════════════════════════════════════════════════════════

def _level_key(level: Optional[str]) -> Tuple[int, int]:
    from lib.plans.level_suggestion import floor_number
    if not level:
        return (9, 0)
    n = floor_number(level)
    if n is not None:
        return (1, n)
    return {"SUB_BASEMENT": (-1, 0), "SUB_CELLAR": (-1, 1), "CELLAR": (0, 0), "BASEMENT": (0, 1), "GROUND": (0, 2), "MEZZANINE": (2, 0), "ROOF": (3, 0),
            "BULKHEAD": (4, 0), "STAIR_BULKHEAD": (4, 1), "ELEVATOR_BULKHEAD": (4, 2)}.get(level, (8, 0))


def level_pages(rows: Iterable[dict]) -> Dict[Tuple[str, str], dict]:
    """{(track, plan): page dict} - the architectural plans the stored rows
    stand on, with the level their title names. A plan is a page, or one of the
    several a sheet draws (lib.plan_model3d_views.key)."""
    from lib import plan_sheet_kind as K
    out: Dict[Tuple[str, str], dict] = {}
    for r in rows:
        rt = r.get("record_type")
        track = r.get("track") or (r.get("payload") or {}).get("track")
        if rt == "wall" and (r.get("payload") or {}).get("kind") != "wall":
            continue
        if rt == "structure":
            pg = dict(r.get("a_sheet") or {})
        elif rt == "stack":
            pg = dict(r.get("a_sheet") or {})
        elif rt in ("wall", "area"):
            pg = {k: r.get(k) for k in ("page_id", "file_id", "file_name", "page_number", "sheet_number",
                                        "sheet_title", "file_hash")}
        else:
            continue
        if not (track and pg.get("page_id") and pg.get("file_id") and pg.get("page_number")):
            continue
        # a typical plan is ONE page, whichever of its floors the first row read on it is for: its lowest floor
        shared = [f for f in K.floors_of(pg.get("sheet_title")) if f.startswith("FLOOR_")] if rt in ("structure", "stack") else []
        pg["level"] = min(shared, key=_level_key) if len(shared) > 1 else _levels_of(r)[0]
        pg["track"] = track
        if len(shared) > 1:
            pg["shared"] = True                         # its title names several floors: one typical plan, or a plan for each
        k = (track, VIEWS.key(pg["page_id"], pg.get("sheet_number")))
        if k in out and rt in ("wall", "area"):
            out[k].pop("shared", None)                  # the reading took it whole
        out.setdefault(k, pg)
    split = {(t, str(p["page_id"])) for (t, _k), p in out.items() if VIEWS.view_of(p.get("sheet_number"))}
    return {k: p for k, p in out.items() if k not in split}       # an engineer's part names the sheet, not which of its plans


def _through_a_floor(r: dict, page: dict, held: Sequence[Tuple[dict, dict]], lay: Callable[[dict, dict], dict], ppi: Optional[float]) -> dict:
    """The registration again where the base plan holds too little of this floor to say its place by itself (a cellar filled with
    hatching under ten floors of apartments): the floor is laid on the nearest floor that is proven on the base plan. Used only when that
    one is proven too and both lead to the place this sheet's own count on the base plan came to (plan_align.SISTER_IN); else as it was. A
    sheet that is drawn another way round is never settled so."""
    from lib import plan_align as AL
    if r.get("turned") or r.get("dx") is None or not held or not ppi:
        return r
    floor, on_base = held[-1]
    got = lay(floor, page)
    if not (got.get("usable") and got.get("independently_confirmed") is True):
        return r
    dx, dy = on_base["dx"] + got["dx"], on_base["dy"] + got["dy"]
    if max(abs(dx - r["dx"]), abs(dy - r["dy"])) > AL.SISTER_IN * ppi:
        return r
    return dict(got, dx=dx, dy=dy, through=floor.get("sheet_number"))


#: what plan_align.not_proven goes by
PROOFS = ("independently_confirmed", "confirmation", "wall_check", "proven_by", "frame_only")


def _on_a_drawn_floor(r: dict, page: dict, drawn: Sequence[Tuple[dict, dict]], lay: Callable[[dict, dict], dict]) -> dict:
    """The registration of a floor whose place on the base plan cannot be told, over the nearest floor that is drawn: proven on that one, it goes where that one
    goes. That one stands on the base plan by its linework alone, and so does this one: it is said of both (`position_not_proven`)."""
    from lib.plan_align import not_proven
    if r.get("turned") or not drawn:
        return r
    floor, on_base = drawn[-1]
    got = lay(floor, page)
    if not (got.get("usable") and got.get("independently_confirmed") is True) or got.get("turned") or on_base.get("turned"):
        return r
    stands = {k: v for k, v in got.items() if k not in PROOFS}               # (its proof is of its place on that floor, not on the base plan)
    return dict(stands, dx=on_base["dx"] + got["dx"], dy=on_base["dy"] + got["dy"], through=floor.get("sheet_number"),
                **{k: on_base[k] for k in PROOFS if k in on_base}) if not_proven(on_base) else r


def registration_rows(rows: Sequence[dict], open_page: Callable[[dict], Any], *,
                      project_id: str, company_id: Optional[str]) -> List[dict]:
    """THE PASS STEP: for each track, load each level's architectural plan
    and register it to the track's base plan (the lowest numbered floor) with
    plan_sheet.register_offset - the one offset rule, its confidence floors
    unchanged. One stored row per plan, usable or refused with the reason;
    the base plan's row is `is_base` with a zero offset. Heavy (it reads the
    PDFs); the glyph pass holds the pages open.

    Each offset goes through the checked door (plan_align.checked_shift): one the
    drawings contradict is refused; one no second reading proves is used to set
    the storeys on each other in the picture, and the row and the model say so
    (`position_not_proven`, position_sentences) - no quantity stands on it."""
    from lib import plan_align as AL
    from lib import plan_sheet as PS
    from lib import plan_walls
    look = VIEWS.Views(open_page)
    pages = look.apart(level_pages(rows), plan_walls.floor_of)
    by_track: Dict[str, List[dict]] = defaultdict(list)
    for (t, _pid), pg in pages.items():
        by_track[t].append(pg)
    out: List[dict] = []
    loaded: Dict[str, dict] = {}
    proven: Dict[str, Optional[tuple]] = {}

    def sheet_of(pg: dict) -> dict:
        """One plan, read once however many registrations use it."""
        key = VIEWS.key(pg.get("page_id"), pg.get("sheet_number"))
        if key not in loaded:
            op = look(pg)
            try:
                loaded[key] = AL.describe(PS.load_sheet(VIEWS.own_ink(op)), op, pg)
                AL._lazy(loaded[key]["pt_per_in"])          # read now: the page is closed below
                proven[key] = AL.one_plan_scale(op)
            finally:
                op.close()
        return loaded[key]

    for t in sorted(by_track):
        pgs = sorted((p for p in by_track[t] if p.get("level")), key=lambda p: (_level_key(p["level"]), str(p.get("sheet_number"))))
        for p in by_track[t]:
            if not p.get("level"):
                out.append(_reg_row(t, p, None, False, refused="the sheet's title names no level",
                                    project_id=project_id, company_id=company_id))
        if not pgs:
            continue
        base = pgs[0]
        try:
            sheet_of(base)
        except Exception as e:
            why = sheet_failed([], base, "level", e)
            out.extend(_reg_row(t, p, None, False, refused=why, project_id=project_id,
                                company_id=company_id) for p in pgs)
            continue
        out.append(_reg_row(t, base, base, True, usable=True, dx=0.0, dy=0.0,
                            project_id=project_id, company_id=company_id))
        lay = lambda a, b: AL.checked_shift(sheet_of(a), sheet_of(b), census=PS.register_offset, keep_arch=True, floors=True, picture=True)  # noqa: E731
        held: List[Tuple[dict, dict]] = []                      # the floors proven on the base plan itself, lowest first
        drawn: List[Tuple[dict, dict]] = []                     # and those set over it by their linework only
        for p in pgs[1:]:
            try:
                r = lay(base, p)                                # the base is read once
                if r.get("usable") and r.get("independently_confirmed") is True:
                    held.append((p, r))
                elif not r.get("usable"):
                    r = _through_a_floor(r, p, held, lay, AL._lazy(sheet_of(p)["pt_per_in"]))
                    if not r.get("usable") and not held:
                        r = _on_a_drawn_floor(r, p, drawn, lay)
                if r.get("usable") and r.get("independently_confirmed") is not True:
                    drawn.append((p, r))
            except Exception as e:                  # one plan never sinks the step
                out.append(_reg_row(t, p, base, False, refused=sheet_failed([], p, "level", e),
                                    project_id=project_id, company_id=company_id))
                continue
            out.append(_reg_row(t, p, base, False, usable=bool(r.get("usable")), dx=r.get("dx"), dy=r.get("dy"),
                                reg=r, refused=r.get("refused"), project_id=project_id, company_id=company_id))
    for r in out:                                               # the scale each plan's own drawing proves (build_track reads it)
        if got := proven.get(VIEWS.key(r["page_id"], r["sheet_number"])):
            r["proven_pt_per_in"], r["proven_scale_from"] = got
    return out



# ══════════════════════════════════════════════════════════════════════════
# doors and openings
# ══════════════════════════════════════════════════════════════════════════

#: a door leaf is drawn this thick (feet): 1 3/4 in
DOOR_LEAF_THICK_FT = 1.75 / 12.0
#: an opening is marked on the floor by a strip this high (feet)
OPENING_MARK_FT = 0.05
DOOR_HEIGHT_PRINTED = "door height {h:g} in, as printed beside the door ({sheet})"
DOOR_HEIGHT_SCHEDULE = "door height {h:g} in, as printed in the door schedule ({sheet})"
DOOR_HEIGHT_NOMINAL = "nominal door height {h:g} in - " + HEIGHT_NOT_CONFIRMED
OPENING_HEIGHT_NOMINAL = "nominal opening height {h:g} in - " + HEIGHT_NOT_CONFIRMED
_SIDE_WORDS = {"h": {1: "south", -1: "north"}, "v": {1: "east", -1: "west"}}


def _clean(v, nd=2):
    if isinstance(v, float):
        return round(v, nd)
    if isinstance(v, (list, tuple)):
        return [_clean(x, nd) for x in v]
    if isinstance(v, dict):
        return {k: _clean(x, nd) for k, x in v.items()}
    return v


def _words_round(boxes, rects, quads) -> str:
    from lib.plan_floor_picture import pack_words
    xs = [v for r in rects for v in (r[0], r[2])] + [p[0] for q in quads for p in q]
    ys = [v for r in rects for v in (r[1], r[3])] + [p[1] for q in quads for p in q]
    if not xs:
        return ""
    x0, y0, x1, y1 = min(xs) - 60, min(ys) - 60, max(xs) + 60, max(ys) + 60
    return pack_words([b[1:5] for b in boxes if b[1] < x1 and b[3] > x0 and b[2] < y1 and b[4] > y0])


def door_rows(rows: Sequence[dict], open_page: Callable[[dict], Any], *, project_id: str,
              company_id: Optional[str], openings: Sequence[dict] = ()) -> List[dict]:
    """THE PASS STEP FOR DOORS: for each architectural plan that has wall rows (a sheet can draw several), read the doors and openings
    the page DRAWS (lib.plan_doors) against the walls that were read from it, and store one row per page. Reads
    the wall rows, never writes them: no wall status, length or quantity changes here. A page whose scale is not
    one printed scale, or that cannot be read, stores a row that says so and no door.
    `openings`: the glyph rows of the window and door marks the plans print (the proof of a window or door that only the
    reader of whole wall runs finds, lib.plan_wall_runs).
    Heavy (it reads the PDFs); the glyph pass holds the pages open."""
    from lib import plan_doors as PD, plan_wall_runs as WR
    marks = _opening_marks(openings)
    # where the reader of the walls saw one stop at a window's glass and frame: its rows that are no wall say so
    glazed: Dict[Tuple[str, str], List[Sequence[float]]] = defaultdict(list)
    for r in rows:
        p = r.get("payload") or {}
        if r.get("record_type") == "wall" and p.get("kind") == "not_counted" and p.get("rect") and str(p.get("why") or "").startswith("window"):
            glazed[(str(r.get("track") or p.get("track")), VIEWS.key(r.get("page_id"), r.get("sheet_number")))].append(p["rect"])
    by_page: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for r in rows:
        if r.get("record_type") == "wall" and (r.get("payload") or {}).get("kind") == "wall":
            track = r.get("track") or (r.get("payload") or {}).get("track")
            if track and r.get("page_id"):
                by_page[(str(track), VIEWS.key(r["page_id"], r.get("sheet_number")))].append(r)
    pages, look = level_pages(rows), VIEWS.Views(open_page)
    out: List[dict] = []
    for (track, plan), wrs in sorted(by_page.items(), key=lambda kv: (kv[0][0], str(kv[1][0].get("sheet_number")))):
        pg = pages.get((track, plan))
        first = wrs[0]
        pid = str(first["page_id"])
        base = {"record_type": RECORD_DOORS, "model_version": MODEL_VERSION, "project_id": str(project_id),
                "company_id": company_id, "track": track, "page_id": pid, "sheet_number": first.get("sheet_number"),
                "sheet_title": first.get("sheet_title"), "file_name": first.get("file_name"),
                "level": _level_of(first), "doors": [], "openings": [], "refused": None}
        tl = (first.get("payload") or {}).get("typical_levels")
        if tl:
            base["typical_levels"] = list(tl)
        scales = {round(points_per_foot((w.get("payload") or {}).get("scale_text")) or 0.0, 6) for w in wrs} - {0.0}
        if pg is None or len(scales) != 1:
            base["refused"] = "the page's walls print no single scale" if pg is not None else "the page is not an openable plan page"
            out.append(base)
            continue
        ppf = next(iter(scales))
        ppi = ppf / 12.0
        rects = [tuple(pc) for w in wrs if not (w["payload"].get("quads")) for pc in (w["payload"].get("pieces") or [w["payload"].get("rect")]) if pc]
        quads = [q for w in wrs for q in (w["payload"].get("quads") or [])]
        try:
            op = look(pg)
            try:
                boxes = op.directed_word_boxes
                labels = PD.opening_size_labels(boxes)
                drawings = op.drawings
                got = PD.find_doors(drawings, rects, ppi, labels, PD.skew_frames(quads))
                said = marks.get(pid) or ()
                try:
                    got = WR.complete(copy.deepcopy(got), op, rects, PD.skew_frames(quads, 1), ppi, boxes, labels, [(m["x"], m["y"]) for m in said if m["kind"] == "window"],
                                      [(m["x"], m["y"]) for m in said if m["kind"] == "door"], glazed.get((track, plan)) or ())
                except Exception as e:      # the doors and windows found before it stand
                    log.exception("plan doors %s: the walls made of windows were not read: %r", pid, e)
                pieces = [(k, [tuple(pc) for pc in (w["payload"].get("pieces") or [w["payload"].get("rect")]) if pc])
                          for k, w in enumerate(wrs) if not w["payload"].get("quads")]
                # a column is named by its rectangle (the rows have no ids yet at this point of the pass)
                by_k = dict(pieces)
                got["columns"] = [[round(v, 2) for v in by_k[k][0]] for k in PD.free_columns(pieces, drawings, ppi)]
                got["apartments"] = PD.apartment_boxes(boxes)
                # where the page's own words stand, on and round its walls: the plan printed under the 3D floor is cleaned of them
                got["writing"] = _words_round(boxes, rects, quads)
                try:                        # elevators and trash chutes: the 3D's slabs are open there
                    got["shafts"] = SHAFTS.shafts(boxes, rects, ppf)
                except Exception as e:      # the doors do not wait for them
                    log.exception("plan doors %s: the shafts were not read: %r", pid, e)
                    got["shafts"] = []
            finally:
                op.close()
        except Exception as e:      # a page that cannot be read says so; it never sinks the pass
            log.exception("plan doors %s failed: %r", pid, e)
            base["refused"] = f"the page's drawing could not be read: {type(e).__name__}"
            out.append(base)
            continue
        base.update(pt_per_ft=ppf, doors=_clean(got["doors"]), openings=_clean(got["openings"]),
                    windows=_clean(got.get("windows") or []), columns=list(got.get("columns") or []),
                    apartments=_clean(got.get("apartments") or []), leaf_panels=got["leaves"], writing=got["writing"], shafts=got["shafts"])
        out.append(base)
    return out


#: two upright pipes of one sheet and tag whose middles are this near to one another are one pipe (an inch)
SAME_RISER_FT = 1.0 / 12.0
_SPREAD_KINDS = ("wall", "column", "door", "opening", "apartment", "stack")


def _spread_typical(elements: List[dict], lv: dict) -> None:
    """One plan titled for several floors is shown on EVERY floor its title names (the same rule the area labels
    follow): each wall, header, window, column, door, opening, pipe stack and apartment label read off it is drawn again on
    each named floor, raised to that floor's level, with the same note. Floors the title does not name get
    nothing. A row drawn on three floors is still one row (the row counts see it once). An apartment box that
    lists one name per floor in order ("5M,6M,7M") gives each floor its own name."""
    out: List[dict] = []
    for e in elements:
        row = e["row"]
        tl = _typical_of(row)
        if e["kind"] not in _SPREAD_KINDS or not tl:
            continue
        floors = [f"FLOOR_{n}" for n in tl]
        note = TYPICAL_NOTE.format(names=_names(tl))
        base_level = e["level"]
        rid = e.get("rid") or _rid(row)
        if rid.endswith(f"@{e['level']}"):          # it was put on each of its floors when it was read (a pipe of a sheet that names its floors)
            continue
        names = None
        if e["kind"] == "apartment":
            parts = [x.strip() for x in str(e.get("label") or "").split(",")]
            if len(parts) == len(floors) and all(x[:1].isdigit() and int(re.match(r"\d+", x).group()) == int(f.split("_")[1])
                                                 for x, f in zip(parts, floors)):
                names = dict(zip(floors, parts))
        e["extra"] = dict(e.get("extra") or {}, typical_note=note)
        e["rid"] = f"{rid}@{base_level}"
        if names and base_level in names:
            e["label"] = names[base_level]
        for f in floors:
            if f == base_level or f not in lv["levels"] or base_level not in lv["levels"]:
                continue
            dz = lv["levels"][f]["bottom"] - lv["levels"][base_level]["bottom"]
            c = dict(e)
            c["level"] = f
            c["z0"] = e["z0"] + dz
            c["z1"] = None if e.get("z1") is None else e["z1"] + dz
            c["rid"] = f"{rid}@{f}"
            c["extra"] = dict(e["extra"])
            if names:
                c["label"] = names[f]
            out.append(c)
    elements.extend(out)


def _opening_marks(opening_rows: Sequence[dict]) -> Dict[str, List[Dict[str, Any]]]:
    """{page_id: [{"label", "kind": "door"|"window", "x", "y"}]}: the door and window marks a plan prints, each once, where it stands."""
    out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    seen = set()
    for r in opening_rows:
        p = r.get("payload") or {}
        at = p.get("symbol_at") or p.get("label_at")
        if p.get("kind") != "opening" or not at or len(at) != 2:
            continue
        kind = "window" if re.search(r"WINDOW", str(p.get("family") or ""), re.I) else "door"
        key = (str(r.get("page_id")), kind, r.get("label"), round(float(at[0])), round(float(at[1])))
        if key in seen:
            continue
        seen.add(key)
        out[key[0]].append({"label": r.get("label"), "kind": kind, "x": float(at[0]), "y": float(at[1]), **({"on": on} if (on := VIEWS.view_of(r.get("sheet_number"))) else {})})
    return out


def _printed_sizes(schedules: Sequence[dict]) -> Dict[Tuple[str, str], Tuple[float, float, str]]:
    """{(kind, mark): (width in, height in, sheet)} from the door and window schedules, ONLY where the page's own text prints both figures
    in the mark's row. A mark two schedules size differently has none here."""
    from lib.plan_takeoff_trades import opening_sizes
    found: Dict[Tuple[str, str], Dict[Tuple[float, float], str]] = defaultdict(dict)
    for sc in schedules or ():
        pl = sc.get("payload") if isinstance(sc.get("payload"), dict) else sc
        name = str(pl.get("name") or "")
        kind = "window" if re.search(r"WINDOW", name, re.I) else "door" if re.search(r"DOOR", name, re.I) else None
        if kind is None:
            continue
        own = pl.get("sizes") if (sc.get("tier") or pl.get("tier")) == "text_layer" else None
        got = dict(opening_sizes([sc]), **{k: v for k, v in (own or {}).items() if isinstance(v, (list, tuple)) and len(v) == 2})
        for mark, (w, h) in got.items():
            found[(kind, str(mark))].setdefault((float(w), float(h)), str(sc.get("sheet_number") or pl.get("sheet_number") or ""))
    return {k: (*next(iter(v)), next(iter(v.values()))) for k, v in found.items() if len(v) == 1}


#: a mark belongs to a door it stands within this many feet of, when no other door is nearer and no other mark is about as near (feet)
_MARK_REACH_FT, _MARK_CLEAR_FT = 3.0, 0.5


def _marks_of(items: Sequence[dict], marks: Sequence[dict], ppf: float) -> List[Optional[str]]:
    """The mark that names each door (or window) of one page, or None."""
    from lib import plan_doors as PD

    def far(d, m):
        x, y = PD._frame_fns(float(d.get("frame_deg") or 0.0))[0]((m["x"], m["y"]))
        a, c = (x, y) if d["axis"] == "h" else (y, x)
        return math.hypot(max(float(d["a0"]) - a, a - float(d["a1"]), 0.0), c - float(d["c"]))
    dist = [[far(d, m) for m in marks] for d in items]
    out: List[Optional[str]] = []
    for i, row in enumerate(dist):
        order = sorted(range(len(marks)), key=lambda k: row[k])
        if not order or row[order[0]] > _MARK_REACH_FT * ppf:
            out.append(None)
            continue
        k = order[0]
        mine = [n for n, m in enumerate(marks) if m["label"] != marks[k]["label"] and row[n] - row[k] < _MARK_CLEAR_FT * ppf]
        nearer = any(dist[j][k] < row[k] or (dist[j][k] == row[k] and j != i) for j in range(len(items)))
        out.append(None if mine or nearer else marks[k]["label"])
    return out


def _size_said(d: dict, mark: Optional[str], kind: str, sheet: str, sizes: Dict[Tuple[str, str], Tuple[float, float, str]]) -> Dict[str, Any]:
    """The size the DRAWINGS PRINT for a door or window, and where: beside it, or in the schedule's row of its mark. What the gap measures is
    never one of them. When the two are printed and differ, both are here."""
    out: Dict[str, Any] = {"door_type": mark} if mark and kind == "door" else {"window_type": mark} if mark else {}
    row = sizes.get((kind, str(mark))) if mark else None
    if d.get("width_label_in"):
        out.update(size_w_in=float(d["width_label_in"]), size_from="beside", size_sheet=sheet)
        if d.get("height_in"):
            out["size_h_in"] = float(d["height_in"])
        if row and (abs(row[0] - out["size_w_in"]) > 0.5 or ("size_h_in" in out and abs(row[1] - out["size_h_in"]) > 0.5)):
            out.update(size_other_w_in=row[0], size_other_h_in=row[1], size_other_sheet=row[2])
    elif row:
        out.update(size_w_in=row[0], size_h_in=row[1], size_from="schedule", size_sheet=row[2])
    return out


def door_marks(marks_on: Dict[str, List[dict]], drawn: Sequence[dict], regs: Sequence[dict], rows: Sequence[dict],
               same_floor: Dict[str, str]) -> List[Dict[str, Any]]:
    """[{"level", "marked", "drawn"}]: how many doors the plan of a floor marks, and how many are drawn in the model. Only a floor whose
    plan prints door marks is here: with none, nothing is known."""
    typical = {str(r.get("page_id")): r for r in rows if (r.get("payload") or {}).get("typical_levels") or r.get("typical_levels")}
    out: Dict[str, int] = defaultdict(int)
    for reg in regs:
        pid = str(reg.get("page_id"))
        n = sum(1 for m in marks_on.get(pid, ()) if m["kind"] == "door" and m.get("on") in (None, VIEWS.view_of(reg.get("sheet_number"))))
        if not n:
            continue
        row = typical.get(pid)
        tl = ((row.get("payload") or {}).get("typical_levels") or row.get("typical_levels")) if row else None
        for lvl in ([f"FLOOR_{int(str(q))}" for q in tl] if tl and all(str(q).strip().isdigit() for q in tl) else [reg.get("level")]):
            out[same_floor.get(lvl, lvl)] += n
    have = {e["level"] for e in drawn}
    return [{"level": lvl, "marked": n, "drawn": sum(1 for e in drawn if e["kind"] == "door" and e["level"] == lvl)}
            for lvl, n in out.items() if lvl in have]


def _door_elements(elements: List[dict], door_rows: Sequence[dict], refused: "_Refusals", place, lv: dict,
                   printed_h_in, ltl: str, wall_h: dict, marks_on: Optional[Dict[str, List[dict]]] = None,
                   sizes: Optional[Dict[Tuple[str, str], Tuple[float, float, str]]] = None) -> None:
    """Add the door, opening and header elements (in the base frame's points, like every element) for each stored
    door row whose page is placed. A door is its leaf, drawn open at the angle the plan draws it, hinged on the
    end the plan hinges it on, opening to the side the plan opens it to; above it the wall is drawn up to the
    wall's top so a doorway reads as a doorway. Height: the printed one when a size label beside the door gives
    it, otherwise one nominal height, said to be not confirmed."""
    from lib import plan_doors as PD
    for row in door_rows:
        if row.get("record_type") != RECORD_DOORS or not (row.get("doors") or row.get("openings") or row.get("windows")
                                                          or row.get("apartments")):
            continue
        before = len(refused.items)
        got = place(row, "door")
        if not got:           # one row holds every door, window and gap of its sheet: each is counted, not the sheet as one door
            why = refused.items[before:]
            del refused.items[before:]
            for it in why:
                for kind, held in (("door", "doors"), ("window", "windows"), ("opening", "openings"), ("apartment", "apartments")):
                    if row.get(held):
                        refused.add(kind, it["id"], it["sheet"], it["level"], it["why"], n=len(row[held]))
            continue
        dx, dy, ppf, li, level = got
        sheet = _sheet_of(row)
        here = (marks_on or {}).get(str(row.get("page_id"))) or []
        said = {k: [_size_said(d, m, k, sheet, sizes or {}) for d, m in zip(row.get(k + "s") or [], _marks_of(
            row.get(k + "s") or [], [q for q in here if q["kind"] == k], ppf))] for k in ("door", "window")}
        if printed_h_in:
            wall_top = li["bottom"] + printed_h_in / 12.0
        else:
            wall_top = li["top"]
        # apartment names printed in boxes (not where the area rows already label the same name on this level)
        have = {str(e.get("tag")) for e in elements if e["kind"] == "area" and e.get("level") == level}
        for n, a in enumerate(row.get("apartments") or []):
            if a["name"] in have:
                continue
            x0, y0, x1, y1 = (a["x0"] - dx, a["y0"] - dy, a["x1"] - dx, a["y1"] - dy)
            elements.append({"row": row, "kind": "apartment", "shapes": [("flat", [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])],
                             "z0": li["bottom"], "z1": None, "level": level, "sheet": sheet, "ppf": ppf, "derived": True,
                             "status": "printed", "rid": f"apt:{row.get('page_id')}:{n}", "label": a["name"],
                             "height_status": "the printed box's position at the floor line",
                             "extra": {"read_text": "apartment name as printed in its box on the plan"}})
        for n, d in enumerate(row.get("windows") or []):
            a0, a1, c, t = float(d["a0"]), float(d["a1"]), float(d["c"]), float(d["t"])
            ax = d["axis"]
            xa, ya, xb, yb = ((a0, c - t / 2, a1, c + t / 2) if ax == "h" else (c - t / 2, a0, c + t / 2, a1))
            th = float(d.get("frame_deg") or 0.0)
            if th:
                _f, back = PD._frame_fns(th)
                wshape = ("prism", [(back(q)[0] - dx, back(q)[1] - dy) for q in ((xa, ya), (xb, ya), (xb, yb), (xa, yb))])
            else:
                wshape = ("rect", xa - dx, ya - dy, xb - dx, yb - dy)
            elements.append({"row": row, "kind": "wall", "shapes": [wshape],
                             "z0": li["bottom"], "z1": wall_top, "level": level, "sheet": sheet, "ppf": ppf,
                             "derived": True, "status": "window", "wall_type": None, "rid": f"win:{row.get('page_id')}:{n}",
                             "height_status": ltl, "label": "window",
                             "extra": {**said["window"][n], "above_opening": False,
                                       "read_text": "window read where sash lines are drawn across a gap in the wall - display only"}})
        for kind, items in (("door", row.get("doors") or []), ("opening", row.get("openings") or [])):
            for n, d in enumerate(items):
                th = float(d.get("frame_deg") or 0.0)
                _f, back = PD._frame_fns(th)
                ax = d["axis"]
                a0, a1, c, t = float(d["a0"]), float(d["a1"]), float(d["c"]), float(d["t"])

                def pos(a, cc):
                    x, y = back((a, cc) if ax == "h" else (cc, a))
                    return (x - dx, y - dy)

                def box(aa0, aa1, cc0, cc1):
                    pts = [pos(aa0, cc0), pos(aa1, cc0), pos(aa1, cc1), pos(aa0, cc1)]
                    if th == 0.0:
                        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
                        return ("rect", min(xs), min(ys), max(xs), max(ys))
                    return ("prism", pts)

                rid = f"{kind}:{row.get('page_id')}:{n}"
                width_in = float(d.get("width_in") or (a1 - a0) / ppf * 12.0)
                if kind == "door":
                    size = said["door"][n]
                    if size.get("size_h_in") or d.get("height_in"):
                        h_in = float(size.get("size_h_in") or d["height_in"])
                        hs = DOOR_HEIGHT_PRINTED.format(h=h_in, sheet=sheet) if size.get("size_from") != "schedule" else \
                            DOOR_HEIGHT_SCHEDULE.format(h=h_in, sheet=size["size_sheet"])
                    else:
                        h_in, hs = PD.NOMINAL_DOOR_IN, DOOR_HEIGHT_NOMINAL.format(h=PD.NOMINAL_DOOR_IN)
                else:
                    h_in, hs = PD.NOMINAL_DOOR_IN, OPENING_HEIGHT_NOMINAL.format(h=PD.NOMINAL_DOOR_IN)
                top = min(li["bottom"] + h_in / 12.0, wall_top)
                base_el = {"row": row, "level": level, "sheet": sheet, "ppf": ppf, "derived": True}
                if kind == "door":
                    leaves = int(d.get("leaves") or 1)
                    hinges = ["a0", "a1"] if d.get("hinge") == "both" else [d.get("hinge") or "a0"]
                    L = (a1 - a0) / max(len(hinges), 1)
                    phi = math.radians(min(max(float(d.get("open_deg") or 0.0), 8.0), 85.0))
                    side = 1 if int(d.get("swing_side") or 1) > 0 else -1
                    ht = DOOR_LEAF_THICK_FT * ppf / 2.0
                    shapes = []
                    for hg in hinges:
                        ha, sg = (a0, 1) if hg == "a0" else (a1, -1)
                        ea, ec = ha + sg * L * math.cos(phi), c + side * L * math.sin(phi)
                        ux, uy = ea - ha, ec - c
                        ln = math.hypot(ux, uy) or 1.0
                        nx, ny = -uy / ln * ht, ux / ln * ht
                        shapes.append(("prism", [pos(ha + nx, c + ny), pos(ea + nx, ec + ny),
                                                 pos(ea - nx, ec - ny), pos(ha - nx, c - ny)]))
                    hinge_word = {"a0": "low end of the gap", "a1": "high end of the gap", "both": "both ends (a pair)"}[d.get("hinge") or "a0"]
                    elements.append({**base_el, "kind": "door", "gap": _bbox([pos(a_, c_) for a_ in (a0, a1) for c_ in (c - t / 2, c + t / 2)]),
                                     "gap_axis": ax if abs(th) <= 8.0 else None, "shapes": shapes, "z0": li["bottom"], "z1": top,
                                     "status": "swing drawn", "height_status": hs, "rid": rid, "label": "door",
                                     # gap_in: what the gap between the wall ends measures. It is not the door's size and is never said as one.
                                     "extra": {"gap_in": round(width_in, 1), **size, "swing": "drawn",
                                               "swing_side": _SIDE_WORDS[ax][side], "open_deg": d.get("open_deg"),
                                               "hinge": d.get("hinge"), "hinge_text": hinge_word, "leaves": leaves,
                                               "arc_drawn": bool(d.get("arc")),
                                               "read_text": ("door read from the drawn swing; " + hs)}})
                else:
                    elements.append({**base_el, "kind": "opening", "shapes": [box(a0, a1, c - t / 2, c + t / 2)],
                                     "z0": li["bottom"], "z1": li["bottom"] + OPENING_MARK_FT, "status": "gap read",
                                     "height_status": hs, "rid": rid, "label": "opening",
                                     "extra": {"width_in": round(width_in, 1),
                                               "read_text": "a gap between two wall ends with no swing drawn: an opening, not a door"}})
                if top < wall_top - 0.05:
                    elements.append({**base_el, "kind": "wall", "shapes": [box(a0, a1, c - t / 2, c + t / 2)],
                                     "z0": top, "z1": wall_top, "status": "unproven", "wall_type": None,
                                     "height_status": ltl if not printed_h_in else
                                     f"printed wall height {printed_h_in:g} in ({', '.join(wall_h.get('sheets') or [])})",
                                     "rid": "head:" + rid, "label": f"wall above a {kind}",
                                     "extra": {"above_opening": True,
                                               "read_text": f"wall above a {kind}: drawn over the gap between the wall ends - length not confirmed"}})


def _open_strong_walls(elements: List[dict]) -> None:
    """A shear wall or a bearing wall is one long outline on the structural drawing, and runs straight through the doorways the plan draws in
    it. Where a drawn door stands IN such a wall (the whole doorway within its length, its middle line within the wall's thickness or on its face) the wall is opened there,
    and the piece over the door stays. A door beside the wall, across it or past its end opens nothing; no wall is moved or made longer."""
    doors: Dict[Any, List[dict]] = defaultdict(list)
    for e in elements:
        if e["kind"] == "door" and e.get("gap_axis"):        # drawn along the wall, or a few degrees off it as a leaf's arc reads
            doors[e["level"]].append(e)
    over: List[dict] = []
    for e in elements:
        if e["kind"] not in ("shear_wall", "bearing_wall") or not doors.get(e["level"]):
            continue
        shapes: List[tuple] = []
        for sh in e["shapes"]:
            if sh[0] != "rect":
                shapes.append(sh)
                continue
            pieces = [(min(sh[1], sh[3]), min(sh[2], sh[4]), max(sh[1], sh[3]), max(sh[2], sh[4]))]
            for d in doors[e["level"]]:
                gap = d["gap"]
                k = 0 if d["gap_axis"] == "h" else 1
                nxt: List[tuple] = []
                for r in pieces:
                    thick, mid, near = r[3 - k] - r[1 - k], (gap[1 - k] + gap[3 - k]) / 2, e["ppf"] / 6.0      # two inches
                    if (r[k + 2] - r[k] <= thick or not r[1 - k] - near <= mid <= r[3 - k] + near
                            or gap[k] < r[k] - 0.5 or gap[k + 2] > r[k + 2] + 0.5):
                        nxt.append(r)
                        continue
                    cut = list(r)
                    cut[k], cut[k + 2] = max(r[k], gap[k]), min(r[k + 2], gap[k + 2])
                    nxt += [q for q in _rect_minus(r, tuple(cut)) if q[2] - q[0] >= _SLIVER_PT and q[3] - q[1] >= _SLIVER_PT]
                    if e["z1"] - d["z1"] > 0.05:
                        rid = e.get("rid") or _rid(e["row"])
                        over.append({**e, "shapes": [("rect",) + tuple(cut)], "z0": d["z1"], "derived": True,
                                     "rid": f"over:{rid}:{d.get('rid')}",
                                     "extra": dict(e.get("extra") or {}, above_opening=True)})
                pieces = nxt
            shapes += [("rect",) + r for r in pieces]
        if shapes:
            e["shapes"] = shapes
    elements.extend(over)


#: what is left of a plain wall on the face of a strong one, thinner than this, is the strong wall's own finish and no wall
_SKIN_FT = 1.0 / 3.0


def _clip(poly: Sequence[Tuple[float, float]], k: int, at: float, above: bool) -> List[Tuple[float, float]]:
    """The part of a convex shape on one side of the line where coordinate `k` is `at`."""
    out: List[Tuple[float, float]] = []
    inside = lambda q: q[k] >= at if above else q[k] <= at       # noqa: E731
    for a, b in zip(poly, list(poly[1:]) + [poly[0]]):
        if inside(a):
            out.append(a)
        if inside(a) != inside(b):
            t = (at - a[k]) / (b[k] - a[k])
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
    return out


def _span(poly, k):
    return (min(q[k] for q in poly), max(q[k] for q in poly)) if poly else (0.0, 0.0)


#: how the wall reading words the thickness of a wall it cannot tell from two (plan_walls.OneOrTwo)
_ONE_WALL = re.compile(r"one wall (\d+)'-(\d+)\" thick")


#: the walls that can be one or two side by side are counted under this name, never with the walls
IN_DOUBT = "one wall or two"


def _in_doubt(row: Any) -> bool:
    return bool(((row or {}).get("payload") or {}).get("one_or_two"))


def _doubts(wall_rows: Sequence[dict]) -> Iterable[Tuple[dict, List[Sequence[float]], List[Sequence[float]]]]:
    """(row, the places as thick as the reading says the wall is, the others) of each wall that can be one or two."""
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "not_measured" or p.get("what") != IN_DOUBT:
            continue
        m, ppf = _ONE_WALL.search(str(p.get("why") or "")), points_per_foot(p.get("scale_text"))
        thick = (int(m.group(1)) + int(m.group(2)) / 12.0) * ppf if m and ppf else None
        at: List[Sequence[float]] = []
        rest: List[Sequence[float]] = []
        for q in p.get("places") or ():
            (at if thick is not None and len(q) == 4 and abs(min(q[2] - q[0], q[3] - q[1]) - thick) <= ppf / 12.0 else rest).append(q)
        yield r, at, rest


def one_or_two(wall_rows: Sequence[dict]) -> List[dict]:
    """The walls whose feet are in no figure because the drawing does not say if each is one wall or two against each other, as walls to
    draw: they stand where they are drawn all the same (as plan_structural.bodies_of takes them). A place that is not as thick as the
    reading says the wall is (one drawn at an angle: only the box round it is stored) is not where the wall stands, and is left out
    (doubts_left_out says so)."""
    return [dict(r, _id=f"{r.get('_id')}:{n}", status="untyped", payload={**{k: v for k, v in r["payload"].items() if k not in ("places", "what", "lf", "n")},
                 "kind": "wall", "rect": list(q), "pieces": [list(q)], "one_or_two": True}) for r, at, _rest in _doubts(wall_rows) for n, q in enumerate(at)]


def doubts_left_out(wall_rows: Sequence[dict], same_floor: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """One line for each floor whose plan draws such walls at a place that is not known closely enough to draw them."""
    n: Dict[Tuple[str, ...], int] = defaultdict(int)
    for r, at, rest in _doubts(wall_rows):
        n[tuple((same_floor or {}).get(lv, lv) for lv in _levels_of(r) if lv)] += len(rest) or (0 if at else 1)
    return [{"kind": "wall", "kinds": ["wall"], "what": f"{k} wall{'s' if k > 1 else ''}" + _on_floors(lvs), "levels": list(lvs),
             "why": "the plan does not say if this is one wall or two side by side, and its place could not be read closely enough to draw it (a wall drawn at an angle, for example)"}
            for lvs, k in sorted(n.items(), key=lambda t: [_level_key(lv) for lv in t[0]]) if k]


def _uncovered(poly: List[Tuple[float, float]], strong: Sequence[Tuple[float, float]], skin: float) -> Optional[List[List[Tuple[float, float]]]]:
    """What is left of a plain wall's shape where a strong wall's outline stands, or None when the two are not in one place. Everything is
    looked at along the strong wall: first past its two ends, then to either side of it."""
    ends = list(zip(strong, list(strong[1:]) + [strong[0]]))
    (ax, ay), (bx, by) = max(ends, key=lambda e: math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]))
    ln = math.hypot(bx - ax, by - ay) or 1.0
    ux, uy = (bx - ax) / ln, (by - ay) / ln
    turn = lambda q: (q[0] * ux + q[1] * uy, -q[0] * uy + q[1] * ux)            # noqa: E731
    back = lambda q: (q[0] * ux - q[1] * uy, q[0] * uy + q[1] * ux)             # noqa: E731
    p, s_ = [turn(q) for q in poly], [turn(q) for q in strong]
    (s0, s1), (t0, t1), (u0, u1), (v0, v1) = _span(s_, 0), _span(s_, 1), _span(p, 0), _span(p, 1)
    if min(s1, u1) - max(s0, u0) <= _SLIVER_PT or min(t1, v1) - max(t0, v0) <= _SLIVER_PT:
        return None
    mid = _clip(_clip(p, 0, s0, True), 0, s1, False) if len(p) > 2 else []
    if len(mid) < 3:
        return None
    m0, m1 = _span(mid, 1)
    along = u1 - u0 > v1 - v0
    if along and min(t1, m1) - max(t0, m0) < 0.5 * (m1 - m0):                   # it runs beside the strong wall, not in it
        return None
    left = [_clip(p, 0, s0, False), _clip(p, 0, s1, True)]
    left += [q for q in (_clip(mid, 1, t0, False), _clip(mid, 1, t1, True)) if len(q) > 2 and _span(q, 1)[1] - _span(q, 1)[0] >= skin]
    return [[back(q) for q in part] for part in left
            if len(part) > 2 and _span(part, 0)[1] - _span(part, 0)[0] >= 1.0 and _span(part, 1)[1] - _span(part, 1)[0] >= _SLIVER_PT]


def _strong_walls_win(elements: List[dict], refused: "_Refusals") -> None:
    """The architect draws a plain wall where the engineer draws a strong one: it is ONE wall, and it is the strong one. The plain wall is
    taken away where a shear or bearing wall of the same floor covers it from bottom to top, and kept where it does not."""
    strong: Dict[Any, List[dict]] = defaultdict(list)
    for e in elements:
        if e["kind"] in ("shear_wall", "bearing_wall"):
            strong[e["level"]].append(e)
    as_poly = lambda sh: [(sh[1], sh[2]), (sh[3], sh[2]), (sh[3], sh[4]), (sh[1], sh[4])] if sh[0] == "rect" else list(sh[1])      # noqa: E731
    gone: List[dict] = []
    for e in elements:
        if e["kind"] != "wall" or e.get("status") == "window" or not strong.get(e["level"]):
            continue
        shapes, cut = list(e["shapes"]), False
        for st in strong[e["level"]]:
            if st["z0"] > e["z0"] + 0.1 or st["z1"] < e["z1"] - 0.1:
                continue
            for sh in st["shapes"]:
                if sh[0] not in ("rect", "prism"):
                    continue
                nxt: List[tuple] = []
                for q in shapes:
                    left = _uncovered(as_poly(q), as_poly(sh), _SKIN_FT * e["ppf"]) if q[0] in ("rect", "prism") else None
                    if left is None:
                        nxt.append(q)
                        continue
                    cut = True
                    nxt += [("rect",) + _bbox(w) if q[0] == "rect" and len(w) == 4 and _axis_rect(w) else ("prism", w) for w in left]
                shapes = nxt
        if cut:
            e["shapes"] = shapes
        if not shapes:
            gone.append(e)
    if gone:
        lost = {id(e) for e in gone}
        elements[:] = [e for e in elements if id(e) not in lost]
        kept = {id(e["row"]) for e in elements if not e.get("derived")}
        for e in gone:
            if not e.get("derived") and id(e["row"]) not in kept:
                refused.add("wall", _rid(e["row"]), e["sheet"], e["level"],
                            "the same wall is on the engineer's drawing as a strong wall: it is drawn once, as the strong wall", "wall", drawn=True)


def _el_box(e: dict) -> Tuple[float, float, float, float]:
    xs = [v for sh in e["shapes"] for v in _xs(sh)]
    ys = [v for sh in e["shapes"] for v in _ys(sh)]
    return (min(xs), min(ys), max(xs), max(ys))


def stray(boxes: Sequence[Tuple[float, float, float, float]], ppf: float = 1.0, rows: Optional[Sequence[Any]] = None) -> set:
    """Which of many boxes stand far away from all the rest: at most two of them (or one in a hundred) together, across an empty strip wider
    than 25 feet and a third of everything else. A second building on the plan is many boxes: it is none of these. `rows` says which boxes
    are one drawn thing shown on several floors: it counts once."""
    of = list(rows) if rows is not None else list(range(len(boxes)))
    left = set(range(len(boxes)))
    away: set = set()
    if len(set(of)) < 8:
        return away
    few = max(2, len(set(of)) // 100)
    more = True
    while more:
        more = False
        for k in (0, 1):
            order = sorted(left, key=lambda i: boxes[i][k])
            groups, end = [[order[0]]], boxes[order[0]][k + 2]
            for i in order[1:]:
                if boxes[i][k] - end > 25.0 * ppf:
                    groups.append([])
                groups[-1].append(i)
                end = max(end, boxes[i][k + 2])
            if len(groups) < 2:
                continue
            big = max(groups, key=lambda g: len({of[i] for i in g}))
            lo, hi = min(boxes[i][k] for i in big), max(boxes[i][k + 2] for i in big)
            for g in groups:
                gap = max(lo - max(boxes[i][k + 2] for i in g), min(boxes[i][k] for i in g) - hi)
                if g is not big and len({of[i] for i in g}) <= few and gap > (hi - lo) / 3.0:
                    away |= set(g)
                    left -= set(g)
                    more = True
    return away


def _reg_row(track, page, base, is_base, *, usable=False, dx=None, dy=None, reg=None, refused=None,
             project_id, company_id) -> dict:
    from lib.plan_align import not_proven
    reg = reg or {}
    return {"record_type": RECORD_REGISTRATION, "model_version": MODEL_VERSION,
            "project_id": str(project_id), "company_id": company_id, "track": track,
            "page_id": str(page.get("page_id")), "sheet_number": page.get("sheet_number"),
            "sheet_title": page.get("sheet_title"), "file_name": page.get("file_name"),
            "level": page.get("level"), "is_base": bool(is_base),
            "base_page_id": str((base or {}).get("page_id")) if base else None,
            "base_sheet": (base or {}).get("sheet_number"),
            "usable": bool(usable), "dx": None if dx is None else float(dx), "dy": None if dy is None else float(dy),
            "anchors": reg.get("anchors"), "best_peak_anchors": reg.get("best_peak_anchors"),
            "second_peak_anchors": reg.get("second_peak_anchors"), "margin": reg.get("margin"),
            "anchor_fraction": reg.get("anchor_fraction"), "rms_in": reg.get("rms_in"),
            **({"through": reg["through"]} if reg.get("through") else {}),        # the floor it was laid on, itself proven on the base plan
            **({"position_not_proven": not_proven(reg)} if usable and not is_base and not_proven(reg) else {}),
            "refused": refused}


def unavailable(error: BaseException, when, *, project_id: str) -> dict:
    """The one row a failed step writes: an empty collection only ever means
    "not yet run"."""
    return {"record_type": RECORD_UNAVAILABLE, "project_id": str(project_id), "model_version": MODEL_VERSION,
            "error": f"{type(error).__name__}: {error}"[:500], "at": when}


__all__ = ["COLLECTION", "RECORD_REGISTRATION", "RECORD_DOORS", "door_rows", "floors_problem", "RECORD_UNAVAILABLE", "points_per_foot", "resolve_levels",
           "printed_wall_heights", "read_floor_to_floor", "check_floor_to_floor", "build_track", "build_all", "summary", "registration_rows", "write_glb",
           "read_glb", "element_nodes", "node_bounds", "node_mesh", "shape_of", "level_pages", "unavailable"]
