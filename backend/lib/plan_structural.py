"""Structural elements of a set, as polygons in the ARCHITECTURAL plan's frame.

From the S-1xx framing plans of a set: shear walls (SW tags joined to the
shear wall schedule), braced frames, bearing walls, beams and headers,
joists (direction, spacing, size), posts, and the hold-down zone at each end
of a shear wall - each a polygon in the S sheet's display space AND, once the
S sheet is paired to an A plan and registered, in that A plan's display
space. That second polygon is what clash v1 joins against the other trades:
a plumbing stack footprint registered to the same A page is in the same frame.

Pure: no database, no network. The caller hands in the track's index rows
and a page opener (the contract plan_glyph_pass.run_pass takes).

── FLOOR IDENTITY IS THE TITLE, NEVER THE FIT (operator, 2026-10-26) ─────────

    "floor identity comes ONLY from sheet number + title level, NEVER from
    registration fit (matrix: no fit measure separates floors). P/S pairing
    is by parsed title level: both sheets' titles must parse to the same
    level AND the set-wide series offset (e.g. every S = A+1) must hold for
    every sheet in that series; a sheet that breaks the offset or whose
    title doesn't parse REFUSES rather than pairs."

Since 2026-12-25 the offset is no gate of its own: sets skip numbers, save
sheets with typical plans and slip in alternates. A sheet number refuses a pair
where it contradicts a title (plan_sheet_kind.number_contradicts).

Measured (bv-worktrees/pairing_matrix.json, 2026-10-26): every wrong-floor
S/A pair registers "usable", and A-103.00 holds MORE anchors against S-105
(271) than against its own floor's S-104 (209). So registration here is used
for ONE thing - the offset between two sheets already paired by title -
through the one rule every discipline pair uses (plan_sheet.register_offset:
the offset is the exact census' single best peak, >= MIN_ANCHORS; margin
reported, never thresholded), PLUS an S-only check that reads something else:
whether the structure's walls then stand on the architect's (`wall_check`).

── WHAT THE FRAMING PLANS DRAW (ST - 7.29.26, S-101..S-106; measured) ───────

  walls       closed rectangles on a WALL layer (X-REF|SET_CONCRETE_COLUMN_WALL);
              on the roof plan the walls are drawn DASHED on a ..._BELOW layer
  hatch       inside each wall, on a HATCH layer: diagonals both ways = a CFS
              BRACED FRAME (legend 5, "SEE S-301"); ticks across the wall = a
              STUD BEARING WALL (legend 6)
  SW n        real PDF text beside a braced frame; S-301's CFS SHEAR WALL
              SCHEDULE gives, per floor and per wall, end members, studs, top
              and bottom members and diagonals
  posts       6"x6" built-up post symbols (an H in a square), sized by a
              leader to "(2) 6J18 CFS BUILT UP POST", else (legend 7) by the
              shear wall schedule
  beams       double dash-dot lines (box beams, legend 4 "(2) 800S162-118 BOX
              BEAM U.O.N."), sized by a parallel label ("(2) 10SW10") where one
              is printed; a beam inside a wall is a HEADER
  joists      span symbols (a dash-dot line with a hook at each end) marked
              with the legend's mark ("1" = 8J12 @ 16" O.C.)
  hold-downs  NOT drawn on the plans. S-302 detail B: "S/HD8S HOLDOWN AT EACH
              END MEMBER" - so the zone is each end member of each shear wall
"""
from __future__ import annotations

import json
import logging
import math
import re
from collections import defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib.plan_derive import title_says_no_plan
from lib.plan_sheet_roles import classify_sheet
from lib.plan_isolation import FATAL, sheet_failed
from lib import plan_align as AL
from lib import plan_registration as reg
from lib import plan_sheet as PS
from lib import plan_unread
from lib.plan_derive import title_ordinal
from lib.plan_lineup import scale_of
from lib.plan_once import Once, page_key
from lib.plans.level_suggestion import tokens_in

log = logging.getLogger(__name__)

#: the stored rows' shape; bump when a row's meaning changes
#: 3: a joined wall is its legs; the proof of the pair's position is on every row
EMIT_VERSION = 3
#: where a pass would write them (designed, not written - see `rows_for_store`)
COLLECTION = "plan_structural"

# ══════════════════════════════════════════════════════════════════════════
# 1. Pairing: the printed title, and a number that does not contradict it
# ══════════════════════════════════════════════════════════════════════════

#: an NCS sheet number: discipline, type digit (1 = plans; plumbing draws its
#: sanitary plans as 2xx), sequence; the revision suffix is ignored
# letters, an optional separator, the type digit, the sequence, an optional revision: A-101, A101, A.101, A1.01, A-101.00
from lib import plan_sheet_kind as _K  # noqa: E402  (the one sheet-role module)
from lib import plan_sheet_roles as _R
from lib import plan_title_floors as _TF


PLAN_SERIES = _K.PLAN_NUMBER


def title_level(title: Optional[str]) -> Optional[str]:
    """The ONE level a sheet title names - FLOOR_<n>, MEZZANINE, ROOF, BULKHEAD - or None. Read by plan_sheet_kind.floors_of, the one
    grammar. Two levels ("ROOF AND BULKHEAD PLAN"), none ("FLOOR PLAN") or a below-grade title is None: this singular form refuses."""
    lv = _K.floors_of(title)
    return lv[0] if len(lv) == 1 else None


def title_levels(title: Optional[str]) -> Optional[Tuple[str, ...]]:
    """The levels a plan title names (plan_sheet_kind.floors_of), as a tuple, or None when it names none / ambiguously."""
    return _K.floors_of(title) or None


def level_text(levels: Sequence[str]) -> str:
    """"FLOOR_4" for one level, "FLOOR_5,FLOOR_6,FLOOR_7" for a typical plan."""
    return ",".join(levels)


def plan_index(sheet_number: Optional[str], series: str = "1") -> Optional[Tuple[str, int]]:
    """(discipline letters as printed, position) in the `series`xx sheets of a plan sheet number in any lettering ("S-104.00",
    "ST-104", "S1.04"); None when it is not one or is of another series."""
    pn = _K.plan_number(sheet_number)
    if not pn or pn[0] != series:
        return None
    m = PLAN_SERIES.match(str(sheet_number or "").strip().upper())
    return (m.group(1), pn[1])


def _sheet_letters_and_place(sheet_number: Optional[str]) -> Any:
    """("DM", "1", 1) of DM-101.01: two pages are one sheet drawn twice only when all of it is the same. The letters of one
    discipline in another lettering (ST-104 beside S-104) are the same letters."""
    said, pn = str(sheet_number or "").strip().upper(), _K.plan_number(sheet_number)
    m = PLAN_SERIES.match(said)
    if not pn or not m:
        return said
    return ({"ST": "S", "STR": "S", "AR": "A", "PL": "P"}.get(m.group(1), m.group(1)), *pn)


def plan_series(pages: Sequence[dict], disc: str) -> str:
    """The sheet-number series digit that carries `disc`'s PLAN sheets: the digit with the most
    sheets whose title names a level or a set of floors (`title_levels`), the lowest digit on a
    tie, "1" when none does. A set numbers its plans where its architect put them: the cold-formed
    set's framing plans are S-1xx, a concrete set's are S-2xx (Baily S-200..S-206; S-4xx are its
    schedules and name no floor). 588's S-1xx stay series 1."""
    count: Dict[str, int] = defaultdict(int)
    bars: Dict[str, int] = defaultdict(int)
    for p in pages:
        pn = _K.plan_number(p.get("sheet_number"))
        if (pn and _K.is_discipline(p, disc) and title_levels(p.get("sheet_title"))
                and not _K.not_whole_why(p.get("sheet_number"), p.get("sheet_title"))
                and not _K.other_purpose_why(p.get("sheet_number"), p.get("sheet_title"))):
            (bars if _K._words(p.get("sheet_title")) & _K._BARS else count)[pn[0]] += 1      # a demolition, partial or fire-separation plan does not make a series
    count = count or bars                    # nor do the plans of a slab's bars beside the framing plans
    return min(count, key=lambda d: (-count[d], d)) if count else "1"


def pair_by_level(pages: Sequence[dict], *, disc: str = "S", arch: str = "A",
                  series: str = "1", arch_series: str = "1", allow_compound: bool = True,
                  drawings_of: Optional[Callable[[dict], Any]] = None) -> Dict[str, Any]:
    """{"offset": k | None, "pairs": [{"s", "a", "level"}], "refused":
    [{"page", "reason"}]} for every `disc` plan in the track.

    THE RULE (operator 2026-10-26), applied as written:
      - a sheet's level is its title's (`title_level`); unparsed -> refused
      - its partner is THE architectural plan titled the same level; none,
        or more than one -> refused (never picked between)
      - the printed title names the floor; a sheet number refuses the pair only
        when it CONTRADICTS a title on either side (plan_sheet_kind
        .number_contradicts, crossed_pairs), never because the set skips numbers,
        saves sheets with typical plans or adds one (2026-12-25). "offset" is the
        one more than half of the pairs hold, or None: information, no gate.
    Two pages of one sheet number in the track (two revisions) -> refused.
    `series` is the `disc` sheets' type digit (T4 pairs plumbing's P-2xx sanitary plans with
    series="2"; a concrete set's S-2xx framing plans likewise) and `arch_series` the A side's.

    A TYPICAL PLAN (operator 2026-12-14: "counts once per floor its title names", and only those): which architectural plan
    stands for a floor is plan_sheet_kind.partners' answer, the one every step of the reading uses. A sheet whose title names
    several floors ("5TH-7TH FLOOR FRAMING PLAN") pairs, floor by floor, with the plan of each: one pair with the plan of the same
    floors (`levels` every floor, `typical` True), or one pair per plan it meets, each with its own `levels`. A framing sheet of
    one floor pairs with the typical plan that names its floor when no plan is titled for that floor alone, and its rows are
    that floor's. A floor of a typical sheet that finds no plan is refused by name, the others stand.

    A plan of several NAMED levels ("ROOF AND BULKHEAD PLAN") serves one of them under plan_sheet_kind.compound_refusal: where the
    sheet holds several drawings the pair carries `a_view`, the box of the one captioned for the level."""
    from lib.plan_sheet_ledger import not_its_floors_plan
    plans = defaultdict(list)
    refused: List[dict] = []
    at = lambda p: (lambda pn: int(pn[0]) * 100 + pn[1])(_K.plan_number(p.get("sheet_number")))                          # noqa: E731
    for code, one in ((disc, series), (arch, arch_series)) if disc != arch else ((disc, series),):
        if code in ("S", "A"):              # the floors another number series goes on with are this set's as well; plumbing draws each floor in two
            used, aside = _K.one_plan_a_floor(pages, code, one)
            refused += [{"page": p, "reason": aside[id(p)]} for p in pages if id(p) in aside and code == disc]
        else:
            used = [p for p in pages if _K.is_discipline(p, code) and (_K.plan_number(p.get("sheet_number")) or ("",))[0] == one]
        plans[code] = [(at(p), p) for p in used]
    for p in pages:                       # a plan of this discipline whose number the series rule cannot read is refused BY NAME
        if ((_K.is_discipline(p, disc) or _K.is_discipline(p, arch)) and _K.floor_plan_info(p)
                and not PLAN_SERIES.match(str(p.get("sheet_number") or "").strip().upper())):
            refused.append({"page": p, "reason": f"{p.get('sheet_number') or 'an unnumbered sheet'} ({p.get('sheet_title')}) is a plan of a level "
                                                 "but its number is not letters, a type digit and a two-digit sequence: it cannot be paired by series"})
    # THE FLOOR COMES FROM THE TITLE. Where the A plan series is not the floor plans (a schedule or a legend carries one of its numbers, or
    # none of them names a floor), the plan of a level is the one whose title says so, whatever its number, and the numbers cross nothing.
    # ONE grammar for the floors of a title (plan_sheet_kind): a title it does not read is refused, never read by a second parser.
    mine_a = [p for _i, p in plans.get(arch, [])]
    numbered_by_floor = not any(title_says_no_plan(p.get("sheet_title")) for p in mine_a) and any(title_levels(p.get("sheet_title")) for p in mine_a)
    if not numbered_by_floor:
        plans[arch] = [(None, p) for p in pages if _K.is_discipline(p, arch) and not title_says_no_plan(p.get("sheet_title"))]
    a_by_level: Dict[Tuple[str, ...], List[Tuple[int, dict]]] = defaultdict(list)
    whole_a: List[dict] = []              # the plans that may stand for a floor: of the whole floor, made for no other purpose
    for i, p in plans.get(arch, []):
        lv = title_levels(p.get("sheet_title"))
        if lv:
            a_by_level[lv].append((i, p))
            if _may_stand(p):
                whole_a.append(p)
    # the letters are part of the number: DM-101 is a demolition sheet, and no second page of S-101
    numbers = defaultdict(int)
    key = lambda p: _sheet_letters_and_place(p.get("sheet_number"))                          # noqa: E731
    for i, p in plans.get(disc, []):
        numbers[key(p)] += 1
    all_sheets = [p for _i, p in plans.get(disc, [])]
    wrong = {**_K.number_contradicts(whole_a, pages), **_K.number_contradicts(all_sheets, pages)}
    whole_a = _K.without_copies(whole_a, wrong)
    less = {id(p): _K.part_why(p) or (lambda w: w and f"it is {w}, not the floor's own plan")(not_its_floors_plan(p.get("sheet_title"))) for p in all_sheets}
    given_up = _K.one_sheet_a_floor(_K.without_copies([p for i, p in plans.get(disc, []) if numbers[key(p)] == 1 and not less[id(p)]], wrong), by_subject=False)
    matched: List[Tuple[dict, dict, Tuple[str, ...]]] = []        # (sheet, architectural plan, the levels it is read on there)
    views: Dict[int, tuple] = {}
    for i, p in sorted(plans.get(disc, []), key=lambda t: t[0]):
        sn, title = p.get("sheet_number"), p.get("sheet_title")
        if numbers[key(p)] > 1:
            refused.append({"page": p, "reason": f"{numbers[key(p)]} pages of {sn} in this track: "
                                                 "which one governs is not decided here"})
            continue
        if less[id(p)]:                   # part of its floor, or a demolition framing plan: the page list asks the same questions
            refused.append({"page": p, "reason": f"{sn} ({title}): {less[id(p)]}"})
            continue
        lvs = title_levels(title)
        if lvs is None:
            refused.append({"page": p, "reason": _K.not_plain_floor(sn, title)})
            continue
        if _K.is_typical_levels(lvs) or (len(lvs) == 1 and allow_compound):
            lost = given_up.get(id(p)) or {}
            got, left = _K.partners([lv for lv in lvs if lv not in lost], whole_a, all_sheets, _K.SAME_SLAB)
            got, left, apart = _K.on_its_drawing(got, [(lv, _own_of(p, rivals)) for lv, rivals in left], drawings_of)
            for lv, one in [(lv, rivals[0]) for lv, rivals in left if len(rivals) == 1]:
                got.append((one, [lv]))
            left = [(lv, rivals) for lv, rivals in left if len(rivals) != 1]
            matched += [(p, a, tuple(on)) for a, on in got]
            view = _K.view_of(lvs[0], got[0][0], drawings_of) if got and len(lvs) == 1 else None
            if view:
                views[id(p)] = view
            whys = [(lv, f"{sn} ({title!r}) is not read for {_K.level_words((lv,))}: {w}") for lv, w in lost.items()]
            whys += [(lv, f"{sn}: {w}") for lv, w in apart]
            whys += [(lv, wrong.get(id(p)) or _K.copy_why(lv, rivals, wrong) or (_no_plan_why(p, (lv,), a_by_level) if not rivals else _two_plans_why(lv, rivals)))
                     for lv, rivals in left]
            refused += [{"page": p, "reason": w, "levels": [lv for lv, v in whys if v == w]} if got else {"page": p, "reason": w}
                        for w in dict.fromkeys(w for _lv, w in whys)]
            continue
        cands = a_by_level.get(lvs, [])
        if not cands and allow_compound:  # a compound plan ("ROOF & MECHANICAL BULKHEAD PLAN") covers the single level it names
            cands = [c for alv, cs in a_by_level.items() if _K.same_floor(lvs, alv) for c in cs]
        if not cands:
            comp = [c[1] for alv, cs in a_by_level.items() if _K.same_floor(lvs, alv) for c in cs]
            if comp:
                refused.append({"page": p, "reason": f"{sn} ({level_text(lvs)}) has no architectural plan titled that one level; "
                                f"{comp[0].get('sheet_number')} ({comp[0].get('sheet_title')!r}) names it together with other levels, and a plan of "
                                "several levels is not paired by the one-level rule (the operator's 2026-10-26 rule); no partner is picked"})
                continue
        plain = [c[1] for c in cands if any(c[1] is a for a in whole_a)]
        if not plain:
            refused.append({"page": p, "reason": _no_plan_why(p, lvs, a_by_level)})
        elif len(plain) > 1:
            refused.append({"page": p, "reason": _K.copy_why("", plain, wrong) or _two_plans_why(level_text(lvs), plain)})
        else:
            matched.append((p, plain[0], lvs))
    offs, _in_floors = _K.series_offsets([(s.get("sheet_number"), s.get("sheet_title"), a.get("sheet_number"), a.get("sheet_title"), lvs[0])
                                          for s, a, lvs in matched], _K.saved_sheets(whole_a, arch), _K.saved_sheets(all_sheets, disc))
    offset, _n, _of = _K.majority([id(s) for s, _a, _l in matched], offs)
    crossed = (_K.crossed_pairs([(s.get("sheet_number"), s.get("sheet_title"), a.get("sheet_number"), a.get("sheet_title"), lvs) for s, a, lvs in matched])
               if numbered_by_floor else [None] * len(matched))
    was = _K.existing_beside(all_sheets)
    pairs = []
    for x, (s, a, lvs) in zip(crossed, matched):
        lv = level_text(lvs)
        why = was.get(id(s)) or wrong.get(id(s)) or wrong.get(id(a)) or x
        if why:
            refused.append({"page": s, "reason": f"{s.get('sheet_number')} ({lv}) would pair with {a.get('sheet_number')}, but {why}",
                            **({"levels": list(lvs)} if sum(1 for q, _a, _l in matched if q is s) > 1 else {})})
        else:
            pairs.append({"s": s, "a": a, "level": lv, "levels": list(lvs), "typical": _K.is_typical_levels(lvs),
                          "compared_with": _K.compared_with(s.get("sheet_number"), lvs, a.get("sheet_number"), title_levels(a.get("sheet_title")) or lvs),
                          **({"a_view": views[id(s)]} if id(s) in views else {})})
    return {"offset": offset, "pairs": pairs, "refused": refused}


def _may_stand(p: dict) -> bool:
    """Whether an architectural plan may stand for its floor. A word nobody knows hides no floor (plan_sheet_roles.floor_claims asks the same):
    only a plan known to be less, or known to be made for something else, is left out. One worded another way ("PARTITION PLAN") stands
    where nothing plainer does (plan_sheet_kind.plans_naming)."""
    num, title = p.get("sheet_number"), p.get("sheet_title")
    never = _K.never_the_floor_plan(title)
    return ((not _K.not_whole_why(num, title) or (_K.coverage_of(title) == "unknown" and not never))
            and (not _K.other_purpose_why(num, title) or not never))


def _own_of(sheet: dict, rivals: List[dict]) -> List[dict]:
    """Of several plans of one level, the one that is this sheet's: a floor drawn beside another drawing ("FIRST FLOOR & SITE PLAN") is no
    rival of the floor's own plan, and BULKHEAD PLAN and BULKHEAD ROOF PLAN are two levels of one bulkhead, each with its own."""
    if len(rivals) > 1:
        own = [a for a in rivals if classify_sheet(a)["plan"]]
        rivals = own if len(own) == 1 else rivals
    if len(rivals) > 1:
        top = "bulkhead_top" in _R.title_levels(sheet.get("sheet_title"))
        same = [a for a in rivals if ("bulkhead_top" in _R.title_levels(a.get("sheet_title"))) == top]
        rivals = same if len(same) == 1 else rivals
    return rivals


def _two_plans_why(level: str, plans: Sequence[dict]) -> str:
    if any(_K.is_typical(p.get("sheet_title")) for p in plans) and "," not in level:
        return _K.two_plans_why(level, plans)
    return f"{len(plans)} architectural plans are titled {level}: " + ", ".join(str(p.get("sheet_number")) for p in plans)


def _no_plan_why(sheet: dict, levels: Tuple[str, ...], a_by_level: Dict[Tuple[str, ...], List[Tuple[int, dict]]]) -> str:
    """Why no architectural plan stands for `levels` of this sheet: the plans of that level that are not of the whole floor, or are made
    for another purpose, each by name; else that none is titled for it."""
    sn, title, lv = sheet.get("sheet_number"), sheet.get("sheet_title"), level_text(levels)
    named = [c[1] for alv, cs in a_by_level.items() if alv == levels or _K.same_floor(levels, alv) or (len(levels) == 1 and levels[0] in alv) for c in cs]
    part = [w for w in (_K.not_whole_why(a.get("sheet_number"), a.get("sheet_title")) for a in named) if w]
    if part and len(part) == len(named):
        return "; ".join(part) + f"; {sn} ({lv}) is not paired"
    other = [w for w in (_K.other_purpose_why(a.get("sheet_number"), a.get("sheet_title")) for a in named) if w]
    if named:
        return "; ".join(part + other) + f"; no plain plan of {lv} exists, so {sn} is not paired"
    off = _K.offset_why(levels, a_by_level)
    if off:
        return f"{sn} ({title!r}) names {lv} and the architect's plans are named by the other numbering: {off}; no partner is picked"
    return f"no architectural plan in this track is titled {lv} ({sn} {title!r})"


# ══════════════════════════════════════════════════════════════════════════
# 2. Registration: only the offset, and a check that can fail
# ══════════════════════════════════════════════════════════════════════════

#: the census and the one offset rule live in plan_sheet (operator ruling
#: 2026-10-28: ONE function for every discipline pair); these names stay so
#: callers of this module read them here too
peak_census = PS.peak_census


def register_pair(arch: dict, struct: dict, *, coarse_pt: Optional[float] = None,
                  span_pt: float = 360.0, evidence_struct: Optional[dict] = None) -> dict:
    """plan_sheet.register_offset - the shared rule (R1 the offset is the
    exact census' best peak, R2 that peak is single, R3 MIN_ANCHORS), with
    the margin reported. The S-only wall check is `wall_check`, applied by
    run_track once the sheet's walls are read.

    A pair the shift-only rule cannot place (another scale, a quarter turn,
    too few corners for the census) goes to lib.plan_align, which decides on
    grid lines, columns and walls. `evidence_struct` is the whole S sheet
    when `struct` is only its underlay."""
    return AL.register_sheets(arch, evidence_struct or struct, census=PS.register_offset,
                              census_arch=arch, census_other=struct, walls_follow=True, coarse_pt=coarse_pt, span_pt=span_pt)


#: THE CHECK ON WHOLE WALLS (operator 2026-12-23). A structural wall or column counts only when its footprint lies inside an
#: architect's wall body, or the body inside it, within BODY_TOL_IN, and their thicknesses differ by no more than BODY_FIT_IN.
#: Half of BODY_FIT_IN plus BODY_TOL_IN is under the smallest rival shift, so a shift across a wall loses it.
BODY_TOL_IN = 1.5
BODY_FIT_IN = 4.0
#: the rivals every placement must beat: every whole-inch shift this far, each way, and the other peaks
RIVAL_SHIFTS_IN = tuple(range(4, 15))
#: the structure's length is sampled every this many inches
BODY_STEP_IN = 2.0
#: the least length the placement must hold that a rival does not (a shift loses the walls that run across it)
MIN_WON_IN = 48.0
#: THE WALLS ARE JUDGED BY THEMSELVES on a sheet with WALLS_ALONE_IN of them: columns stand on one grid on every floor and
#: on the building next door, so they cannot speak for walls that stand nowhere. This share of the walls must stand
WALLS_ALONE_IN = 2 * MIN_WON_IN
MIN_WALLS_HELD = 0.10
#: A DOUBT COSTS CERTAINTY, NOT THE FLOOR (ruling 2026-12-23). When the walls cannot choose between offsets that all lie
#: within half the thinnest member compared on the sheet (and never more than MAX_DOUBT_IN), the pair stays usable and the
#: farthest of them is added to its residual, so a smaller overlap says "check on site". Further apart is refused.
MAX_DOUBT_IN = 6.0
#: areas, not members: their width bounds no doubt
AREA_ELEMENTS = ("joist_bay", "slab_opening")
WALL_ELEMENTS = ("shear_wall", "bearing_wall", "wall", "braced_frame")
COLUMN_ELEMENTS = ("column",)
#: a body no longer than POST_LONG_IN and under POST_RATIO times its thickness is a column whatever layer it is drawn on: a set
#: that draws its 12x24 columns on the wall layer must not have them vouch for its shear walls
POST_LONG_IN, POST_RATIO = 60.0, 3.0
#: columns of the structure this far outside everything the architect's plan walls in, STANDS_OUT of them or more and this
#: share of all, belong to a longer building, or the plan shows a part of this one
OUTSIDE_IN, STANDS_OUT, STANDS_OUT_SHARE = 36.0, 4, 0.10
#: a lot around the building runs along its walls on a side within LOT_ALONG_IN and clear of them on another by LOT_CLEAR_IN
LOT_ALONG_IN, LOT_CLEAR_IN = 12.0, 36.0
#: the architect draws a wall with its finish, the engineer the bare one: their middles stand this far apart, each wall its own way
FINISH_IN = 4.0
#: ... so where the lot says the place, this share of the structure must still stand there (right sheets 0.69 and up, other concrete on
#: the same lot 0.52), and its walls must not stand off to one side: ONE_SIDED times as much as stands as drawn or to the other, within
#: COMMON_IN (_common_shift). Finish is on one side of a wall or on the other; a core that stands elsewhere is off as a whole
LOT_HELD, COMMON_IN, COMMON_REACH_IN, ONE_SIDED = 0.60, 1.5, 14.0, 3.0
#: a part of the structure that stands in no wall here, and in walls of its own size when moved as one by MOVED_REACH_IN at most, is
#: a core one of the two drawings has elsewhere (_moved_members); the walls of it agree within MOVED_LIKE_IN, a finish either way
#: - two of them at least that stand in nothing, MOVED_MEMBERS with those that run along the move
MOVED_REACH_IN, MOVED_LIKE_IN, MOVED_MEMBERS = 132.0, 2.5, 3
#: WALL BY WALL (_walls_apart). A wall stands when it lies in a wall of the plan up to FINISHED_IN thicker, for half its length. One that
#: does not, of APART_LEAST_IN or more, is drawn elsewhere by the way to the wall of its own size that nothing stands in: LONE_REACH_IN at
#: most straight across for one by itself, MOVED_REACH_IN, or MIRROR_REACH_IN in a mirror, where two or more go together
#: One that lies in its wall of the plan and stands out of its face by more than OUT_OF_IN is out by more than a finish: it is named (_out_of)
APART_LEAST_IN, APART_IN, LONE_REACH_IN, FINISHED_IN, MIRROR_REACH_IN, OUT_OF_IN = 48.0, 6.0, 60.0, 9.0, 480.0, 3.5
#: another building's framing on the same lot and core: the walls behind it are not the plan's (plan_parts.OF_THE_PLAN), and this many of
#: its walls inside the building, ROOM_WALL_IN long or more and this share of all there, stand in no wall of the plan. INSIDE_IN: inside
#: Where the walls behind it are shown to be another plan's, one is enough. BEHIND_IN: less wall face than this beside the structure's own is
#: no background; then what stands on the plan by itself, away from the core (LONE_GAP_IN), must outweigh what stands in its rooms, and
#: what stands in none or in a wall thinner than itself. A background that agrees by less than twice that beside the structure's own says no more
IN_ROOMS, ROOM_WALL_IN, IN_ROOMS_SHARE, INSIDE_IN = 2, 60.0, 0.15, 36.0
BEHIND_IN, LONE_GAP_IN = 240.0, 12.0
#: ... and where less than this share of the background agrees, that the structure stands in the plan's walls does not say whose it is (a core,
#: a corridor and a party wall lie alike in two buildings of one block): a floor next to it that stands by itself must vouch for the sheet
BEHIND_AGREES = 0.50
#: a wall is held along its length by a wall of the plan or, where the reader has none, by a wall drawn in lines: two lines of the plan of
#: HELD_LINE_IN or more on its two faces (ON_FACE_IN), closed across at an end of them (CLOSED_IN). Two loose lines beside it are no wall:
#: moved a few inches it would find two others. What stands between such lines only is said to be of no known place, neither right nor
#: wrong. NAMED_BARE_IN of it in nothing is said, whatever holds the rest
HELD_LINE_IN, NAMED_BARE_IN, ON_FACE_IN, CLOSED_IN = 12.0, 48.0, 2.0, 3.0
#: so many columns or walls are named in a sheet's line, and the rest counted
COLUMNS_SAID = 4
#: two walls of the plan on one line with no more than this between them (a post, a sleeve) may be the one wall of the structure
JOINED_IN = 12.0
#: along its own line a wall is where the plan's wall, or a line across it, ends with it (AT_END_IN); a copy moved by more than TOLD_IN, up
#: to SLID_IN, must not end as well. In a wall of the plan of its own length whose two ends are both off by the same, it is drawn elsewhere
AT_END_IN, TOLD_IN, SLID_IN = 1.5, 5, 24
#: where the structure is the same both ways, this many samples of the sheet's other lines say which (plan_align.seen_otherwise)
TWIN_LEAST = 30


def _oriented(poly) -> Optional[Tuple[np.ndarray, np.ndarray, float, float]]:
    """(centre, unit vector along, length, thickness) of a polygon's box, along its longest edge."""
    p = np.asarray(poly, dtype=float).reshape(-1, 2)
    if len(p) < 3:
        return None
    e = np.roll(p, -1, axis=0) - p
    n = np.linalg.norm(e, axis=1)
    if not n.max() > 0:
        return None
    u = e[int(n.argmax())] / n.max()
    R = np.stack([u, np.array([-u[1], u[0]])])
    q = p @ R.T
    lo, hi = q.min(0), q.max(0)
    size = hi - lo
    centre = ((lo + hi) / 2) @ R
    if size[1] > size[0]:
        u, size = np.array([-u[1], u[0]]), size[::-1]
    return centre, u, float(size[0]), float(size[1])


#: the wall and column bodies of the plans read last, by file content and the legend they were read with
_BODIES = Once(40)


def _bodies_key(page, legend: Dict[str, Any]) -> Optional[tuple]:
    key = page_key(page)
    return key and (key, repr(sorted(legend.items())))


def keep_bodies(page, legend: Dict[str, Any], got: Dict[str, Any]) -> None:
    """The pass' walls step has read this plan (`got`, floor_walls' answer, with the same `legend`): its bodies are what
    the structural sheets of the floor are checked against, so they are handed on and the plan is not read again."""
    key = _bodies_key(page, legend)
    if key:
        _BODIES.put(key, bodies_of(got))


def arch_bodies(page, set_legend: Sequence[Any] = (), sheet_title: str = "") -> Dict[str, Any]:
    """The architect's wall and column bodies of one plan, from the product's wall reader (lib.plan_walls.floor_walls,
    called as the glyph pass calls it): {"ppi", "walls": [polygon], "columns": [polygon], "why"}. Display pt."""
    from lib import plan_glyph_pass as GP
    from lib import plan_scale, plan_walls
    none = {"ppi": None, "walls": [], "columns": [], "why": None}
    legend = GP._set_legend_kwargs(set_legend, {"sheet_title": sheet_title})

    try:
        sheet = plan_scale.read_sheet(page)
        # one plan carries several structural sheets (a slab's two halves, a second track): its walls are read once
        out = _BODIES.get(_bodies_key(page, legend),
                          lambda: bodies_of(plan_walls.floor_walls(page, scale_sheet=sheet, **legend)))
        out["ppi"] = AL.ppi_of(sheet)
        if not out["why"] and not out["ppi"]:
            out["why"] = "the A plan's scale is not proven"
        return out
    except Exception as e:                      # one reader failing refuses the pair, never the track
        return dict(none, why=f"the wall reader failed on the A plan ({type(e).__name__})")


def bodies_of(got: Dict[str, Any]) -> Dict[str, Any]:
    """floor_walls' answer as bodies; the plan's scale is the caller's to add. A wall whose feet are refused because the drawing does not
    say whether it is one wall or two against each other stands where it is drawn all the same: it is a body here, and in no takeoff.
    Of a concrete wall drawn with its lining the body is the concrete, which is what the engineer draws."""
    def poly(r):
        a = np.asarray(r, dtype=float)
        if a.ndim == 1 and len(a) == 4:
            x0, y0, x1, y1 = a.tolist()
            return _rect_poly(x0, y0, x1, y1)
        return a.reshape(-1, 2).tolist()

    out = {"ppi": None, "walls": [], "columns": [], "why": None}
    for w in got.get("walls") or ():
        out["walls"] += [poly(r) for r in (w.get("concrete") or w.get("pieces") or ())]
    for m in got.get("not_measured") or ():
        if m.get("what") == "one wall or two":
            out["walls"] += [poly(r) for r in (m.get("places") or ())]
    for c in got.get("columns") or ():
        r = c.get("quad") or c.get("poly") or c.get("rect")
        if r is not None:
            out["columns"].append(poly(r))
    if not out["walls"] and not out["columns"]:
        out["why"] = got.get("refusal") or "the wall reader reads no wall on the A plan"
    return out


def _covered(samples: np.ndarray, thick: np.ndarray, along: np.ndarray, whole: np.ndarray, bodies: list,
             shifts: np.ndarray, tol: float = BODY_TOL_IN) -> np.ndarray:
    """[sample, shift] True where the sample (of thickness `thick`, running `along`), moved by -shift, lies inside a
    fitting body. A wall's sample is a point of its centre line (`whole` 0: it may lie anywhere along the body); a
    column's is its centre with its length in `whole`: the whole footprint must lie inside the body, or the body in it.
    All in inches."""
    out = np.zeros((len(samples), len(shifts)), dtype=bool)
    for (c, u, length, t) in bodies:
        reach = length / 2 + t / 2 + tol
        fits = np.abs(thick - t) <= BODY_FIT_IN
        # a body nearly as wide as long (a column, a pier) is matched either way round
        square = length < 1.5 * t
        fits &= (np.abs(along @ u) >= math.cos(math.radians(2.0))) | square
        if not fits.any():
            continue
        for j0 in range(0, len(shifts), 64):
            sh = shifts[j0:j0 + 64]
            lo, hi = sh.min(0), sh.max(0)
            idx = np.nonzero(fits & (samples[:, 0] - hi[0] <= c[0] + reach) & (samples[:, 0] - lo[0] >= c[0] - reach)
                             & (samples[:, 1] - hi[1] <= c[1] + reach) & (samples[:, 1] - lo[1] >= c[1] - reach))[0]
            if not len(idx):
                continue
            d = samples[idx][:, None, :] - sh[None, :, :] - c
            a = d @ u
            x = d @ np.array([-u[1], u[0]])
            w = whole[idx]
            room = np.where(w > 0, np.abs(length - w) / 2, length / 2)[:, None] + tol
            hit = (np.abs(a) <= room) & (np.abs(x) <= np.abs(t - thick[idx])[:, None] / 2 + tol)
            out[idx, j0:j0 + len(sh)] |= hit
    return out


#: a structural wall face lies ON an architectural wall line within this
#: (operator 2026-10-28: "within 2pt"): what walls_prove counts
WALL_ON_PT = 2.0
#: S wall faces are sampled every this many pt; the share is of LENGTH
FACE_STEP_PT = 1.0


def _arch_wall_points(arch_sheet: dict) -> np.ndarray:
    """Points every 0.5pt along the A plan's WALL-layer lines (plan_space_layers)."""
    from lib.plan_space_layers import role_of
    pts = []
    for (x1, y1, x2, y2), layer in arch_sheet.get("att") or ():
        if role_of(layer) != "wall":
            continue
        n = max(int(math.hypot(x2 - x1, y2 - y1) / 0.5), 1)
        t = np.linspace(0.0, 1.0, n + 1)
        pts.append(np.stack([x1 + t * (x2 - x1), y1 + t * (y2 - y1)], 1))
    if not pts and len(arch_sheet.get("ink_pts") if arch_sheet.get("ink_pts") is not None else ()):
        # a LAYERLESS architectural sheet names no wall layer: its dark linework stands in (the
        # check then asks whether the structure's walls stand on the architect's LINES; its
        # numbers are on the row and the runner-up peak must still do worse)
        return np.asarray(arch_sheet["ink_pts"], dtype=float)
    return np.vstack(pts) if pts else np.zeros((0, 2))


def _concrete_faces(poly) -> List[np.ndarray]:
    """The two long edges of a (possibly rotated) rectangle, sampled every FACE_STEP_PT."""
    if len(poly) != 4:
        return []
    edges = [(np.asarray(poly[i], float), np.asarray(poly[(i + 1) % 4], float)) for i in range(4)]
    edges.sort(key=lambda ab: -float(np.linalg.norm(ab[1] - ab[0])))
    out = []
    for a, b in edges[:2]:
        n = max(int(np.linalg.norm(b - a) / FACE_STEP_PT), 1)
        t = np.linspace(0.0, 1.0, n + 1)[:, None]
        out.append(a + t * (b - a))
    return out


def _wall_faces(elements: Sequence[dict]) -> np.ndarray:
    """Points every FACE_STEP_PT along the two long faces of every S shear
    and bearing wall (S display pt)."""
    pts = []
    for e in elements:
        if e["element"] not in ("shear_wall", "bearing_wall"):
            continue
        if (e.get("attrs") or {}).get("material") == "concrete":
            pts += _concrete_faces(e["polygon"])      # a rotated wall: its own long edges
            continue
        x0, y0, x1, y1 = _bbox(e["polygon"])
        if (y1 - y0) >= (x1 - x0):
            ys = np.arange(y0, y1 + 1e-9, FACE_STEP_PT)
            pts += [np.stack([np.full_like(ys, x), ys], 1) for x in (x0, x1)]
        else:
            xs = np.arange(x0, x1 + 1e-9, FACE_STEP_PT)
            pts += [np.stack([xs, np.full_like(xs, y)], 1) for y in (y0, y1)]
    return np.vstack(pts) if pts else np.zeros((0, 2))


#: a line-up the corners prove a little less than MIN_MARGIN is accepted when the walls prove it by themselves: the runner-up is beaten by at
#: least this much, this share of the walls stands on the architect's, this many times the runner-up's share, and no place anywhere fits them better
NEAR_MARGIN, WALLS_PROVE_SHARE, WALLS_PROVE_RATIO = 1.10, 0.40, 2.0
#: ... or, for a sheet that draws little of what the architect draws (a roof's framing), this share of its corners, with the full margin
NEAR_FRACTION = 0.05
#: the walls' own best place lies this near (pt), and no place farther than WALLS_AWAY_PT holds more than WALLS_AWAY_MAX of their share there
WALLS_SAME_PT, WALLS_AWAY_PT, WALLS_AWAY_MAX = 9.0, 24.0, 0.8


def walls_prove(elements: Sequence[dict], arch_sheet: dict, rg: dict) -> dict:
    """`rg`, or `rg` made usable by independent proof: refused for its margin alone or its share of corners alone, and the walls, looked for at every place the plans overlap,
    choose the same place by far. (Corners crowd together on a busy sheet; the walls are another reading of the same two drawings.) What the two
    readings differ by is added to the line-up error, so nothing smaller than that is ever told as a clash."""
    from lib.plan_registration_confidence import MIN_ANCHOR_FRACTION, MIN_MARGIN
    asked = rg
    if rg.get("corners_at"):               # the row speaks of the place the drawings came nearest to; the corner count is judged at its own
        rg = {k: v for k, v in {**rg, **rg["corners_at"]}.items() if k not in ("corners_at", "evidence_refused", "open", "parts", "lot", "remarks", "ratio_from", "drift")}
    m, f, n = rg.get("margin"), rg.get("anchor_fraction") or 0.0, rg.get("anchors") or 0
    said = str(rg.get("refused") or "").replace(rg.get("evidence_refused") or "\0", "")          # what the corners say, not what plan_align adds
    near_miss = all(re.match(r"registration not confident: |drawn at \d", w.strip()) or w.strip().endswith(AL.COLUMNS_APART) for w in said.split(";") if w.strip())
    if rg.get("usable") or rg.get("turned") or rg.get("dx") is None or m is None or not near_miss or n < 3 * PS.reg.MIN_ANCHORS or m < NEAR_MARGIN or f < NEAR_FRACTION \
            or (m < MIN_MARGIN and f < MIN_ANCHOR_FRACTION):
        return asked
    from lib import plan_lineup as LU
    solid = [dict(e, element="shear_wall") if e["element"] == "column" else e for e in elements]       # columns stand on both sheets too
    faces, aw = _wall_faces(solid) * scale_of(rg), _arch_wall_points(arch_sheet)
    if len(faces) * FACE_STEP_PT < 300 or not len(aw):
        return asked
    d = (rg["dx"], rg["dy"])
    best = LU.places(faces, aw, WALL_ON_PT, n=1, apart=3.0)
    if not best:
        return asked
    apart = math.dist(best[0][1], (-d[0], -d[1]))
    away = LU.places(faces, aw, WALL_ON_PT, n=1, skip=((-d[0], -d[1]), WALLS_AWAY_PT))
    here, there = wall_share(faces, aw, d), wall_share(faces, aw, rg["second_peak"])
    if apart > WALLS_SAME_PT or here < WALLS_PROVE_SHARE or here < WALLS_PROVE_RATIO * there or (away and away[0][0] > WALLS_AWAY_MAX * best[0][0]):
        return asked
    return dict(rg, usable=True, refused=None, confirmed_by="walls", corners_in=rg.get("max_in"), max_in=float(rg.get("max_in") or 0.0) + PS.inches(apart), walls_apart_pt=round(apart, 1),
                walls_here=round(here, 4), walls_there=round(there, 4))


def wall_share(faces: np.ndarray, arch_walls: np.ndarray, d) -> float:
    """Share of the S wall-face length that lies within WALL_ON_PT of an A
    wall line once moved into A by -d."""
    if not len(faces) or not len(arch_walls):
        return 0.0
    from scipy.spatial import cKDTree
    dist, _ = cKDTree(arch_walls).query(faces - np.asarray(d, dtype=float),
                                        distance_upper_bound=WALL_ON_PT)
    return float(np.isfinite(dist).mean())


def _is_post(size: Tuple[np.ndarray, np.ndarray, float, float]) -> bool:
    """A column by its shape (POST_LONG_IN); `size` is _oriented's, in inches."""
    return size[2] <= POST_LONG_IN and size[2] < POST_RATIO * max(size[3], 1e-6)


#: the ways a sheet can be laid over the same ground other than shifted: turned, and in a mirror (x', y' as signs of x, y)
_OTHER_WAYS = (("turned half round", ((-1, 0), (0, -1))), ("drawn opposite hand", ((-1, 0), (0, 1))),
               ("drawn opposite hand, top to bottom", ((1, 0), (0, -1))), ("turned a quarter", ((0, -1), (1, 0))),
               ("turned a quarter the other way", ((0, 1), (-1, 0))))


def _stands_better_otherwise(members: Sequence[tuple], S: Dict[str, np.ndarray], boxes: Sequence[tuple], mine: np.ndarray,
                             weights: Sequence[np.ndarray], tol: float = BODY_TOL_IN, lines: Optional[Sequence[Any]] = None) -> Optional[str]:
    """Why the walls do not say which way round the sheet goes: turned, or in a mirror, as many of them stand in the
    architect's. A frame that is the same both ways lies on itself; the wall on one side only says which is right.
    `members` [(centre, along, length, thickness)] and the samples `S` in inches on the plan, `mine` what stands here. `lines`:
    what the sheet's other linework says (plan_align.seen_otherwise), asked where the structure is the same both ways."""
    if not members or not boxes:
        return None
    C = np.array([m[0] for m in members])
    size = np.array([[m[2], m[3]] for m in members])
    B, b_size = np.array([b[0] for b in boxes]), np.array([[b[2], b[3]] for b in boxes])
    worst = None
    for way, M in _OTHER_WAYS:
        M = np.array(M, dtype=float)
        c = C @ M.T
        # where the most members come to stand on a body of their own size; and the two drawings centre on centre
        i, j = np.nonzero(np.abs(size[:, None, :] - b_size[None, :, :]).max(-1) <= BODY_FIT_IN)
        at = AL._peaks(c[i] - B[j], cell=3.0, n=3) if len(i) else []
        at.append((c.min(0) + c.max(0)) / 2 - (B.min(0) + B.max(0)) / 2)
        cov = _covered(S["pts"] @ M.T, S["thick"], S["along"] @ M.T, S["whole"], boxes, np.array(at), tol)
        for w in weights:
            for k in range(len(at)):
                only_so, only_here = float(w @ (cov[:, k] & ~mine)), float(w @ (mine & ~cov[:, k]))
                if (lines and way == lines[0] and only_here < MIN_WON_IN and lines[1] >= TWIN_LEAST and lines[1] >= AL.MIN_MARGIN * lines[2]
                        and float(w @ cov[:, k]) >= MIN_WON_IN):
                    return (f"the structure stands in the architect's walls as it is laid and {way}, and of the sheet's other lines "
                            f"{lines[1] * AL.SAMPLE_IN / 12:.0f} ft stand on the plan only if it is {way}, {lines[2] * AL.SAMPLE_IN / 12:.0f} ft only as it is laid")
                if only_so >= MIN_WON_IN and only_here < AL.MIN_MARGIN * only_so and (worst is None or only_so - only_here > worst[1] - worst[2]):
                    worst = (way, only_so, only_here)
    if worst is None:
        return None
    return (f"{worst[1] / 12:.0f} ft of the structure's walls and columns stand in the architect's only if the sheet is {worst[0]}, and "
            f"{worst[2] / 12:.0f} ft only as it is laid")


def _common_shift(members: Sequence[tuple], boxes: Sequence[tuple]) -> float:
    """How far the structure's walls stand from the architect's all one way, inches. A wall drawn bare beside one drawn with its
    finish is a little off, to its own side; walls that are off alike are off because what they belong to is."""
    out = []
    for i in (0, 1):
        # every wall across this direction, and how far off it the architect's walls of its thickness are that run along it
        want, weight = [], []
        for c, u, length, t in members:
            if _is_post((c, u, length, t)) or abs(u[i]) > 0.1:
                continue
            off = [c[i] - b[i] for b, v, b_len, b_t in boxes
                   if abs(v @ u) > 0.99 and abs(b_t - t) <= BODY_FIT_IN and abs(c[i] - b[i]) <= COMMON_REACH_IN
                   and min(length, b_len) >= 0.5 * length and abs((c - b) @ u) <= (length + b_len) / 2 - 0.5 * length]
            if off:
                want.append(np.array(off))
                weight.append(min(length, AL.WALL_SAYS_IN))
        if not want:
            out.append(0.0)
            continue
        w = np.array(weight)

        def there(s):
            return float(w @ np.array([np.abs(v - s).min() <= COMMON_IN for v in want]))
        at = sorted({round(float(x), 2) for v in want for x in v}, key=lambda s: (-there(s), abs(s)))[0]
        rival = max((there(float(x)) for v in want for x in v if abs(x - at) > 2 * COMMON_IN), default=0.0)
        if there(at) < ONE_SIDED * max(there(0.0), rival) or there(at) < MIN_WON_IN:
            out.append(0.0)
        else:
            out.append(float(np.median([v[np.abs(v - at).argmin()] for v in want if np.abs(v - at).min() <= COMMON_IN])))
    return float(np.hypot(*out))


def _moved_members(members: Sequence[tuple], stands: np.ndarray, boxes: Sequence[tuple]) -> Optional[Tuple[float, float]]:
    """(how far, inches of it) of a part of the structure that stands in none of the architect's walls here and, moved as one, wall
    for wall in walls of its own size that nothing stands in; None when there is none. `stands`: the share of each member that stands."""
    loose = [m for m, s in zip(members, stands) if s < 0.5 and not _is_post(m)]
    held = [m for m, s in zip(members, stands) if s >= 0.5]
    bare = [b for b in boxes if not _is_post(b) and not any(
        abs(b[1] @ m[1]) > 0.99 and abs((m[0] - b[0]) @ np.array([-b[1][1], b[1][0]])) <= (b[3] + m[3]) / 2
        and abs((m[0] - b[0]) @ b[1]) <= (b[2] + m[2]) / 2 for m in held)]
    votes = [(m[0] - b[0], m[2], k) for k, m in enumerate(loose) for b in bare
             if abs(b[1] @ m[1]) > 0.99 and abs(b[2] - m[2]) <= 2 * FINISH_IN and abs(b[3] - m[3]) <= 2 * FINISH_IN
             and 2 * BODY_TOL_IN < np.hypot(*(m[0] - b[0])) and np.abs(m[0] - b[0]).max() <= MOVED_REACH_IN]
    if not votes:
        return None
    V, w, who = np.array([v[0] for v in votes]), np.array([v[1] for v in votes]), np.array([v[2] for v in votes])
    tops = []
    for at in V:
        on = np.abs(V - at).max(1) <= MOVED_LIKE_IN
        _u, first = np.unique(who[on], return_index=True)
        tops.append((float(w[on][first].sum()), len(first), V[on].mean(0)))
    tops.sort(key=lambda g: -g[0])
    got, n, at = tops[0]
    other = max((g[0] for g in tops if np.abs(g[2] - at).max() > 2 * MOVED_LIKE_IN), default=0.0)
    # a wall that runs the way the part moved stands on the plan's own here too: it is counted where it lies end on end
    alike = sum(any(abs(b[1] @ m[1]) > 0.99 and abs(b[2] - m[2]) <= 2 * FINISH_IN and abs(b[3] - m[3]) <= 2 * FINISH_IN
                    and np.abs(m[0] - b[0] - at).max() <= MOVED_LIKE_IN for b in boxes if not _is_post(b))
                for m in members if not _is_post(m))
    if got < WALLS_ALONE_IN or n < 2 or alike < MOVED_MEMBERS or got < AL.MOVED_TIMES * other:
        return None
    return float(np.hypot(*at)), got


def _stand_in(m: tuple, b: tuple) -> bool:
    """Whether a wall lies in this wall of the plan, the plan's finish either way, for half its length."""
    if abs(m[1] @ b[1]) < 0.99 or not -BODY_FIT_IN <= b[3] - m[3] <= FINISHED_IN:
        return False
    d = m[0] - b[0]
    along, across = d @ b[1], d @ np.array([-b[1][1], b[1][0]])
    both = min(m[2] / 2, b[2] / 2 - along) - max(-m[2] / 2, -b[2] / 2 - along)
    return both >= 0.5 * m[2] and abs(across) <= max((b[3] - m[3]) / 2 + 2 * BODY_TOL_IN, FINISH_IN + 0.5)


def _in_body(p: np.ndarray, b: tuple) -> bool:
    d = p - b[0]
    return abs(d @ b[1]) <= b[2] / 2 + BODY_TOL_IN and abs(d @ np.array([-b[1][1], b[1][0]])) <= b[3] / 2 + BODY_TOL_IN


def _steps(m: tuple) -> np.ndarray:
    n = max(int(m[2] / BODY_STEP_IN), 1)
    return ((np.arange(n) + 0.5) / n - 0.5) * m[2]


def _along_across(m: tuple, lines: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Both ends of every line of the plan ([x0, y0, x1, y1] in inches) along a wall from its middle, and across it."""
    u, n = m[1], np.array([-m[1][1], m[1][0]])
    P, Q = lines[:, :2] - m[0], lines[:, 2:] - m[0]
    return np.stack([P @ u, Q @ u], 1), np.stack([P @ n, Q @ n], 1)


def _held_along(m: tuple, boxes: Sequence[tuple], lines: Optional[np.ndarray] = None, loose: bool = False) -> np.ndarray:
    """Which steps of a wall lie in a wall of the plan, the plan's finish either way; or, where the plan's reader has no wall (one at a slant
    has a box, no body), in one drawn by two of its `lines` on the wall's faces and closed across at an end. `loose`: between any two that
    run along it, one beside each face: that is no wall, and says only that the plan is not bare there."""
    s, u = _steps(m), m[1]
    n = np.array([-u[1], u[0]])
    out = np.zeros(len(s), dtype=bool)
    for b in boxes:
        d = m[0] - b[0]
        if abs(u @ b[1]) < 0.99 or not -BODY_FIT_IN <= b[3] - m[3] <= FINISHED_IN or \
                abs(d @ np.array([-b[1][1], b[1][0]])) > max((b[3] - m[3]) / 2 + 2 * BODY_TOL_IN, FINISH_IN + 0.5):
            continue
        out |= np.abs(d @ b[1] + s * (u @ b[1])) <= b[2] / 2 + BODY_TOL_IN
    if out.all() or lines is None or not len(lines):
        return out
    a, c = _along_across(m, lines)
    over = (np.ptp(a, 1) <= 0.035 * np.ptp(c, 1) + 0.05) & (np.abs(c).min(1) <= m[3] / 2 + ON_FACE_IN) & (np.ptp(c, 1) >= m[3] / 2)
    over = np.c_[a[over].mean(1), c[over].min(1), c[over].max(1)]
    keep = (np.ptp(c, 1) <= 0.035 * np.ptp(a, 1)) & (np.ptp(a, 1) >= HELD_LINE_IN) & (a.min(1) <= m[2] / 2) & (a.max(1) >= -m[2] / 2)
    lo, hi, c = a[keep].min(1), a[keep].max(1), c[keep].mean(1)
    near = np.abs(c) <= m[3] / 2 + 60
    lo, hi, c = lo[near], hi[near], c[near]
    alone = ~AL.patterned(np.stack([c, lo, hi], 1))             # the treads of a stair are no wall
    lo, hi, c = lo[alone], hi[alone], c[alone]
    runs = (lo[:, None] - 1 <= s) & (hi[:, None] + 1 >= s)
    out_by = (-BODY_TOL_IN, FINISH_IN + 0.5) if loose else (-ON_FACE_IN, ON_FACE_IN)
    face = [np.flatnonzero((side * c - m[3] / 2 >= out_by[0]) & (side * c - m[3] / 2 <= out_by[1])) for side in (-1, 1)]
    for i in face[0]:
        for j in face[1]:
            gap = c[j] - c[i]
            both = np.array([max(lo[i], lo[j]), min(hi[i], hi[j])])
            if not loose and not (len(over) and ((np.abs(over[:, :1] - both).min(1) <= CLOSED_IN) & (over[:, 1] <= c[i] + BODY_TOL_IN)
                                                 & (over[:, 2] >= c[j] - BODY_TOL_IN)).any()):
                continue
            next_ = (np.abs(c - (c[i] - gap)) <= 0.5) | (np.abs(c - (c[j] + gap)) <= 0.5)        # ... nor is one step of a row
            out |= runs[i] & runs[j] & ~runs[next_].any(0)
    return out


def _own_line(m: tuple, boxes: Sequence[tuple], lines: Optional[np.ndarray]) -> Tuple[Optional[float], bool]:
    """A wall that stands on the plan, along its own line: (how far it is drawn from the plan's wall of its own length, or None;
    whether the plan shows where it begins and ends: a copy moved along by more than TOLD_IN would not end as well)."""
    n = np.array([-m[1][1], m[1][0]])
    ends, own = [], []
    for b in boxes:
        d = b[0] - m[0]
        if abs(m[1] @ b[1]) < 0.99 or not -BODY_FIT_IN <= b[3] - m[3] <= FINISHED_IN or abs(d @ m[1]) > (b[2] + m[2]) / 2 or \
                abs(d @ n) > max((b[3] - m[3]) / 2 + 2 * BODY_TOL_IN, FINISH_IN + 0.5):
            continue
        ends += [float(d @ m[1]) - b[2] / 2, float(d @ m[1]) + b[2] / 2]
        own += [float(d @ m[1])] if abs(b[2] - m[2]) <= 2 * BODY_TOL_IN else []
    body, cross = np.array(ends), np.zeros(0)
    if lines is not None and len(lines):
        a, c = _along_across(m, lines)
        on = ((np.ptp(a, 1) <= 0.035 * np.ptp(c, 1) + 0.05) & (np.ptp(c, 1) >= 0.8 * m[3]) & (c.min(1) <= m[3] / 2 - 1) & (c.max(1) >= 1 - m[3] / 2)
              & (np.abs(c).max(1) <= m[3] / 2 + 30))
        cross = a[on].mean(1)
    by = np.arange(-SLID_IN, SLID_IN + 1.0)
    fits, met = np.zeros(len(by)), np.zeros(len(by), dtype=int)
    for e in (-m[2] / 2, m[2] / 2):         # an end of the plan's own wall says more than a line that crosses it
        near = lambda at: (np.abs(at[:, None] - (e + by)).min(0) <= AT_END_IN if len(at) else np.zeros(len(by), dtype=bool))      # noqa: E731
        fits += np.where(near(body), 2, np.where(near(cross), 1, 0))
        met += near(body) | near(cross)
    here = np.where(met == 2, fits, 0)[np.abs(by) <= TOLD_IN].max()         # one end that meets something says little: any wall slid along does
    told = bool(here > 0 and here > fits[np.abs(by) > TOLD_IN].max())
    slid = -min(own, key=abs) if own else None
    return (slid if slid is not None and abs(slid) >= APART_IN else None), told


def _out_of(m: tuple, boxes: Sequence[tuple]) -> float:
    """How far a wall stands out of the face of the plan's wall that it lies in the most of its length (in); 0 where it lies inside it, or in none."""
    n, best = np.array([-m[1][1], m[1][0]]), (0.0, 0.0)
    for b in boxes:
        d = m[0] - b[0]
        over = min((b[2] + m[2]) / 2 - abs(d @ b[1]), m[2], b[2])
        if abs(m[1] @ b[1]) > 0.99 and -BODY_FIT_IN <= b[3] - m[3] <= FINISHED_IN and over > 0 and \
                abs(d @ n) <= max((b[3] - m[3]) / 2 + 2 * BODY_TOL_IN, FINISH_IN + 0.5):
            best = max(best, (float(over), -max(abs(float(d @ n)) - (b[3] - m[3]) / 2, 0.0)))
    return -best[1]


def _end_to_end(boxes: Sequence[tuple]) -> List[tuple]:
    """Every two walls of the plan on one line, as thick, with no more than JOINED_IN between them, as the one wall they make."""
    out = []
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            d = b[0] - a[0]
            s, gap = float(d @ a[1]), abs(d @ a[1]) - (a[2] + b[2]) / 2
            if abs(a[1] @ b[1]) > 0.99 and abs(d @ np.array([-a[1][1], a[1][0]])) <= BODY_TOL_IN and abs(a[3] - b[3]) <= BODY_TOL_IN \
                    and -BODY_TOL_IN <= gap <= JOINED_IN:
                lo, hi = min(-a[2] / 2, s - b[2] / 2), max(a[2] / 2, s + b[2] / 2)
                out.append((a[0] + (lo + hi) / 2 * a[1], a[1], hi - lo, max(a[3], b[3])))
    return out


def _walls_apart(members: Sequence[tuple], stands: np.ndarray, boxes: Sequence[tuple], lines: Optional[np.ndarray] = None) -> Dict[str, Any]:
    """The structure's walls held against the plan's one by one: {"apart": [{"at": member, "to": its box, "by": [x, y] in, "way"}] - drawn
    elsewhere, "bare": {member: inches of it in no wall of the plan} - all others of which the plan does not have that much, "rooms":
    [member] - inside the building and in no wall of the plan, "stand_in": inches of the walls inside that stand, "lone_in": of those that
    touch no other, "weak": [member] - of all that touch no other, those that stand in none or only in one thinner than they are,
    "untold": [member] - between loose lines of the plan only, "ends": [member] - in a wall of the plan that does not show where along
    it they begin and end, "out": {member: inches} - in a wall of the plan and out of its face by more than a finish, "bare_at": {member:
    [[from, to]]} - which parts of its length those are, as shares of it}."""
    walls = [k for k, m in enumerate(members) if not _is_post(m)]
    B = [b for b in boxes if not _is_post(b)]
    out: Dict[str, Any] = {"apart": [], "bare": {}, "rooms": [], "stand_in": 0.0, "lone_in": 0.0, "weak": [], "untold": [], "ends": [], "out": {}, "bare_at": {}}
    if not walls or not B:
        return out
    in_ = {k: [b for b in B if _stand_in(members[k], b)] for k in walls}
    held = {k: _held_along(members[k], B, lines) for k in walls}
    up = {k: stands[k] >= 0.5 or bool(in_[k]) or held[k].mean() >= 0.5 for k in walls}
    # one that only lines hold gives way to a wall the plan's reader has, straight across, that holds it as well and that nothing stands in
    free = [b for b in B if not any(up[q] and _stand_in(members[q], b) for q in walls)]
    for k in walls:
        if up[k] and stands[k] < 0.5 and not in_[k] and members[k][2] >= APART_LEAST_IN:
            c, u, long_, thick_ = members[k]
            n = np.array([-u[1], u[0]])
            if _held_along(members[k], B).mean() < 0.5 and any(
                    abs(b[1] @ u) > 0.99 and APART_IN <= abs((b[0] - c) @ n) <= SLID_IN
                    and _held_along((c + ((b[0] - c) @ n) * n, u, long_, thick_), [b]).mean() >= held[k].mean() for b in free):
                up[k] = False
    beside = {k: held[k] | _held_along(members[k], B, lines, loose=True) for k in walls}
    untold = {k for k in walls if not up[k] and beside[k].mean() >= 0.5}
    # one that lies in a thinner wall only may have its own beside it: a partition is no concrete wall
    thin = {k for k in walls if up[k] and in_[k] and all(b[3] < members[k][3] - BODY_TOL_IN for b in in_[k])}
    ends = np.array([b[0] + s * b[1] * b[2] / 2 for b in B for s in (-1, 1)])
    lo, hi = np.percentile(ends, 1, 0), np.percentile(ends, 99, 0)

    def inside(m):
        i = int(abs(m[1][1]) < abs(m[1][0]))            # across a wall that runs along x is y
        return min(m[0][i] - lo[i], hi[i] - m[0][i]) >= INSIDE_IN
    out["stand_in"] = float(sum(members[k][2] for k in walls if up[k] and inside(members[k])))
    end = np.array([np.r_[m[0] - np.abs(m[1]) * m[2] / 2, m[0] + np.abs(m[1]) * m[2] / 2] for m in (members[k] for k in walls)])
    apart = (np.maximum(end[:, None, :2], end[None, :, :2]) - np.minimum(end[:, None, 2:], end[None, :, 2:])).max(-1) - LONE_GAP_IN
    lone = [k for i, k in enumerate(walls) if inside(members[k]) and (np.delete(apart[i], i) > 0).all()]
    out["lone_in"] = float(sum(members[k][2] for k in lone if up[k]))
    out["weak"] = [k for k in lone if (not up[k] or k in thin) and k not in untold and members[k][2] >= ROOM_WALL_IN]
    loose = [k for k in walls if (not up[k] or k in thin) and members[k][2] >= APART_LEAST_IN]
    out["rooms"] = [k for k in loose if k not in thin and k not in untold and inside(members[k]) and members[k][2] >= ROOM_WALL_IN]
    # a wall of the plan is taken when the structure stands in half of it: a short piece does not take a long wall
    bare = [b for b in B if sum(members[k][2] for k in walls if up[k] and k not in thin and _stand_in(members[k], b)) < 0.5 * b[2]
            and not any(up[k] and k not in thin and _stand_in(b, members[k]) for k in walls)]

    def of_size(k, among):
        return [b for b in among if abs(b[1] @ members[k][1]) > 0.99 and abs(b[2] - members[k][2]) <= 2 * FINISH_IN
                and -(BODY_TOL_IN if k in thin else BODY_FIT_IN) <= b[3] - members[k][3] <= FINISHED_IN]
    like = {k: of_size(k, bare) for k in loose}
    # together: one way for two or more of them - moved, or in the opposite hand - and the way that has most of them
    ways = []
    for way, S in ((None, (1, 1)), ("mirrored left to right", (-1, 1)), ("mirrored top to bottom", (1, -1)), ("turned half round", (-1, -1))):
        S = np.array(S, dtype=float)
        for k in loose:
            for b in like[k]:
                at = b[0] - S * members[k][0]
                got = {}
                for q in loose:
                    near = [(float(np.abs(c[0] - S * members[q][0] - at).max()), i) for i, c in enumerate(like[q])]
                    if near and min(near)[0] <= 2 * MOVED_LIKE_IN and np.abs(like[q][min(near)[1]][0] - members[q][0]).max() <= (MIRROR_REACH_IN if way else MOVED_REACH_IN):
                        got[q] = like[q][min(near)[1]]
                if len(got) >= 2 and len({tuple(np.round(c[0], 1)) for c in got.values()}) == len(got):
                    ways.append((sum(members[q][2] for q in got), way is None, -float(np.hypot(*at)) if way is None else 0.0, way, got))
    taken: Dict[int, Tuple[Optional[str], tuple]] = {}
    if ways:
        _in, _s, _d, way, got = max(ways, key=lambda g: g[:3])
        taken = {q: (way, b) for q, b in got.items()}
        if way is None:                         # the rest of a part that moved goes the same way, whatever else of it stands in its walls now
            at = np.mean([members[q][0] - b[0] for q, b in got.items()], axis=0)
            for k in loose:
                near = [b for b in of_size(k, B) if k not in taken and np.abs(members[k][0] - b[0] - at).max() <= 2 * MOVED_LIKE_IN]
                if near:
                    taken[k] = (None, min(near, key=lambda b: float(np.abs(members[k][0] - b[0] - at).max())))
    whole = B + _end_to_end(free)
    for k in loose:
        if k in taken:
            continue
        c, u, _l, _t = members[k]
        n = np.array([-u[1], u[0]])
        # straight across, any free wall of the plan that would hold it whole may be it: only where that is one, of its own length, is it said
        near = [b for b in whole if abs(b[1] @ u) > 0.99 and -(BODY_TOL_IN if k in thin else BODY_FIT_IN) <= b[3] - _t <= FINISHED_IN
                and abs((c - b[0]) @ n) <= LONE_REACH_IN and abs((c - b[0]) @ b[1]) <= max((b[2] - _l) / 2, 0.0) + 2 * FINISH_IN
                and b[2] >= _l - 2 * FINISH_IN and not _stand_in(members[k], b) and not any(b is t for _w, t in taken.values())
                and not any(_stand_in(members[q], b) and abs((members[q][0] - (c - ((c - b[0]) @ n) * n)) @ u) < (members[q][2] + _l) / 2 - 2 * FINISH_IN
                            for q in walls if up[q] and q not in thin)]
        off = [float((c - b[0]) @ n) for b in near]
        b = near[int(np.argmin(np.abs(off)))] if near and max(off) - min(off) <= APART_IN else None
        if b is not None and any(                           # ... nor walls of the plan end to end, or one its reader has not read
                abs(d) >= APART_IN and min(abs(d - v) for v in off) > APART_IN and _held_along((c - d * n, u, _l, _t), free, lines).mean() >= 0.9
                for d in np.arange(-LONE_REACH_IN, LONE_REACH_IN + 1, 2 * BODY_TOL_IN)):
            b = None
        if b is not None and b[2] - _l <= 2 * FINISH_IN:
            taken[k] = (None, (c - ((c - b[0]) @ n) * n, b[1], _l, b[3]))
    for k, (way, b) in sorted(taken.items()):
        by = members[k][0] - b[0]
        if np.hypot(*by) >= APART_IN:
            out["apart"].append({"at": k, "to": b, "by": [round(float(v), 1) for v in by], "way": way})
    said = {g["at"] for g in out["apart"]}
    for k in walls:
        if k in said or members[k][2] < APART_LEAST_IN:
            continue
        if k in untold:
            out["untold"].append(k)
        elif up[k]:
            c, u, long_, _t = members[k]
            slid, told = _own_line(members[k], B, lines)
            if slid is not None:
                out["apart"].append({"at": k, "to": (c - slid * u, u, long_, _t), "by": [round(float(v), 1) for v in slid * u], "way": None})
                said.add(k)
            elif not told:
                out["ends"].append(k)
            if k not in said and _out_of(members[k], B) > OUT_OF_IN:
                out["out"][k] = _out_of(members[k], B)
    for k in walls:
        bare = members[k][2] * (1.0 - float(beside[k].mean()))          # where the plan has lines, it is not said to have no wall
        if k not in said and k not in untold and members[k][2] >= APART_LEAST_IN and bare >= (NAMED_BARE_IN if up[k] else 0.0):
            out["bare"][k] = bare
            at = np.flatnonzero(np.diff(np.r_[0, ~beside[k], 0].astype(int))).reshape(-1, 2) / len(beside[k])
            out["bare_at"][k] = [[round(float(v), 4) for v in q] for q in at]
    return out


def _corners(size: tuple, ppi: float) -> List[List[float]]:
    c, u, length, t = size
    n = np.array([-u[1], u[0]])
    return [[round(float(v) * ppi, 1) for v in c + a * u * length / 2 + b * n * t / 2] for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _lot_witness(registration: dict, members: Sequence[tuple]) -> Optional[str]:
    """What the lot says when both sheets draw it around the building and it lies on itself at this offset; None when it says
    nothing. The offset was read from the walls and the lot is no wall: it runs clear of them on a side by LOT_CLEAR_IN, and
    along them on another (a frame around a drawing keeps its distance all round). `members` are _oriented's, on the plan."""
    lot = registration.get("lot")
    if not lot or lot["off_in"] > BODY_TOL_IN or not members:
        return None
    ends = np.array([c + s * u * length / 2 for c, u, length, _t in members for s in (-1, 1)])
    room = np.concatenate([ends.min(0) - lot["box"][:2], lot["box"][2:] - ends.max(0)])
    if room.min() < -LOT_ALONG_IN or room.min() > LOT_ALONG_IN or room.max() < LOT_CLEAR_IN:
        return None
    size = np.subtract(lot["box"][2:], lot["box"][:2]) / 12
    return (f"both sheets draw the same lot of {size[0]:.1f} by {size[1]:.1f} ft around the building, and it comes to lie on itself "
            f"{lot['off_in']:.1f} in from the offset the walls give")


WITNESS_KEYS = ("witness", "witness_text")
#: at most this many neighbouring floors are asked for one sheet
NEIGHBOURS_ASKED = 2


def neighbour_position(i: int, staged: Sequence[tuple], checks: Sequence[dict], load: Callable[[dict], dict], *, sister: bool = False) -> Optional[dict]:
    """Where the floors next to pair `i` put its structural sheet, read without comparing that sheet with its own plan:
    the two structural sheets are laid on each other, the two plans are laid on each other, and the neighbour's own
    walls choose its place. {"at": (dx, dy), "text"}, or None.

    Every link must be proven by the drawings (plan_align.checked_shift). The neighbour must have passed its wall check by
    itself, with no doubt and MIN_MARGIN times the share of its best rival: a borrowed place is never lent on.
    `sister`: the place is only held against the one the sheet's own drawing names (plan_align.by_sisters), so the lender's own proof
    will do, whatever proved it but another floor."""
    _pr, s, a, _lv, _l, _t, rg, _g, asheet = staged[i]
    turn = lambda r: (scale_of(r), int(r.get("rotation") or 0))
    page = lambda p: (p.get("file_id") or p.get("file_name"), p.get("page_number"), p.get("page_id"))
    near = []
    for j, (_p, sj, aj, _lj, _ll, _tt, rj, _gj, _aj) in enumerate(staged):
        c = checks[j]
        if (j != i and c["ok"] and rj.get("usable") and (
                c.get("witness") not in (AL.NEIGHBOUR, AL.SISTER) and rj.get("witness") != AL.SISTER if sister else
                not c.get("doubt_in") and not c.get("witness") and c["wall_share_best"] >= AL.MIN_MARGIN * c["wall_share_second"])
                and turn(rj) == turn(rg) and page(sj) != page(s) and page(aj) != page(a)):
            near.append(j)
    mine = None
    for j in sorted(near, key=lambda j: (abs(j - i), j))[:NEIGHBOURS_ASKED]:
        _p, sj, aj, _lj, _ll, _tt, rj, _gj, aj_sheet = staged[j]
        plans = AL.checked_shift(asheet, aj_sheet, census=PS.register_offset, floors=True)
        if not plans.get("usable") or plans.get("independently_confirmed") is not True:
            continue
        mine = mine or load(s)
        frames = AL.checked_shift(mine, load(sj), census=PS.register_offset, floors=True)
        if not frames.get("usable") or frames.get("independently_confirmed") is not True:
            continue
        k, rot = turn(rg)
        fx, fy = AL.quarter(np.array([[frames["dx"], frames["dy"]]]), rot)[0] * k
        return {"at": (rj["dx"] + plans["dx"] - fx, rj["dy"] + plans["dy"] - fy), "name": str(sj.get("sheet_number")),
                "text": (f"{sj.get('sheet_number')} stands in the walls of {aj.get('sheet_number')}, and through it this "
                         "sheet comes to the same place")}
    return None


def by_sister(i: int, staged: Sequence[tuple], checks: Sequence[dict], load: Callable[[dict], dict]) -> Optional[Tuple[dict, dict]]:
    """(registration, where the sister puts it) of a sheet whose own drawing names a place and cannot tell it from one near it, when the
    sheet of the next floor, laid on this one and on its own plan, comes to the same (plan_align.by_sisters); None else. Its walls are
    checked after it as any sheet's are."""
    rg = staged[i][6]
    if rg.get("usable") or not rg.get("open"):
        return None
    at = neighbour_position(i, staged, checks, load, sister=True)
    if not at:
        return None
    out = AL.by_sisters(rg, [dict(rg, name=at["name"], dx=at["at"][0], dy=at["at"][1])], at["text"])
    return (out, at) if out.get("usable") else None


def with_wall_check(registration: dict, wc: dict) -> dict:
    """The S pair's verdict: the shared offset rule AND the wall check.
    A copy; the shared function's own fields are kept as they were."""
    from lib import plan_parts as PARTS
    rg = dict(registration, wall_share_best=wc["wall_share_best"],
              wall_share_second=wc["wall_share_second"], wall_length_pt=wc["wall_length_pt"],
              wall_check=wc["ok"], wall_check_kind=wc.get("wall_check_kind"), fit_kinds=wc.get("fit_kinds"),
              **{k: wc[k] for k in WITNESS_KEYS if wc.get(k) and registration.get("witness") != AL.SISTER})
    if wc["ok"] and wc.get("remarks"):
        rg["remarks"] = list(registration.get("remarks") or ()) + list(wc["remarks"])
    if wc["ok"] and wc.get("walls_of") is not None:         # counted for the reader's list (plan_clash_parts.structure_not_held)
        rg["structure_told"] = {"columns": len(wc.get("columns_apart") or ()), "columns_of": wc.get("columns_of"), "says": wc.get("counted") or [],
                                **{k: wc.get(k) for k in ("walls_of", "walls_untold", "walls_ends", "walls_out")}}
    if wc["ok"] and wc.get("columns_apart"):
        # the columns are said to agree by none that reads this pair: some of them stand in no column of the plan
        rg["columns_apart"] = wc["columns_apart"]
        n, m = len(wc["columns_apart"]), wc["columns_of"]
        for key in ("confirmation", "wall_check_kind"):
            rg[key] = re.sub(r"^(the )?column(s| bodies)|(?<=and )column(s| bodies)", f"{m - n} of {m} columns", rg[key]) if rg.get(key) else rg.get(key)
    if wc["ok"] and wc.get("walls_apart"):
        rg["walls_apart"] = wc["walls_apart"]
        rg["remarks"] = list(rg.get("remarks") or ()) + [
            f"the structure has {g['name']} {PARTS.wall_words(g)}" for g in wc["walls_apart"]]
    if wc["ok"] and wc.get("witness") == AL.LOT and rg.get("corners_in") is not None:
        # the lot, a third reading, comes to lie where the corners put it: what the walls differ by is their finish, and no error of the line-up
        rg["max_in"] = max(float(rg["corners_in"]), float(rg["lot"]["off_in"]))
    if wc["ok"] and wc.get("doubt_in"):
        doubt = wc["doubt_in"]
        rg.update(doubt_in=doubt, lined_up=f"lined up to within about {math.ceil(doubt - 0.05)} in")
        if rg.get("max_in") is not None:
            # the residual is counted in inches of a 1/4" sheet, the doubt in real ones
            rg["max_in"] = round(float(rg["max_in"]) + float(wc.get("doubt_paper_in") or doubt), 3)
    if not wc["ok"]:
        rg["refused"] = "; ".join(x for x in (rg.get("refused"), f"wall check: {wc['why']}") if x)
        rg["usable"] = False
    return rg


#: the columns say to the inch where a sheet lies when at least this many of them, and this share, stand on the architect's own; and this many
#: times as many stand only here as stand only at the rival
COLUMNS_SAY, COLUMNS_SAY_SHARE, COLUMNS_SAY_RATIO = 6, 0.6, 3.0


def _columns_rule_out(posts: Sequence[tuple], boxes: Sequence[tuple], rival) -> bool:
    """Whether the columns show that the sheet does not lie at `rival` (inches from the chosen offset), a few inches away. The walls say WHICH plan it
    is, and one long wall that the architect draws in another place fits the rival better: that is a difference between the two plans and no doubt
    about the line-up, when the columns stand on his to the inch here and not there. (Asked only about a place the walls have accepted.)"""
    his = [b for b in boxes if _is_post(b)]
    if len(posts) < COLUMNS_SAY or not his:
        return False
    C, T = np.array([m[0] for m in posts]), np.array([[m[2], m[3]] for m in posts])
    B, S = np.array([b[0] for b in his]), np.array([[b[2], b[3]] for b in his])
    alike = np.abs(T[:, None, :] - S[None, :, :]).max(-1) <= BODY_TOL_IN
    here = ((np.linalg.norm(C[:, None, :] - B[None, :, :], axis=-1) <= BODY_TOL_IN) & alike).any(1)
    there = ((np.linalg.norm(C[:, None, :] - np.asarray(rival, dtype=float) - B[None, :, :], axis=-1) <= BODY_TOL_IN) & alike).any(1)
    return bool(here.sum() >= max(COLUMNS_SAY, COLUMNS_SAY_SHARE * len(posts)) and (here & ~there).sum() >= max(COLUMNS_SAY, COLUMNS_SAY_RATIO * (there & ~here).sum()))


#: the columns ALONE prove the place of a sheet when at least this many of them, and this share, stand on columns of their size here, and no other way
#: to lay the sheet brings more than this share of those onto columns, of whatever size, to within this (inches): moved, and turned or in a mirror (two of
#: any three rows change places in a mirror)
COLUMNS_PROVE, COLUMNS_PROVE_SHARE, COLUMNS_MOVED, COLUMNS_TURNED, COLUMNS_NEAR_IN = 10, 0.8, 0.5, 0.7, 2.0 * BODY_TOL_IN
#: ... and this share of the structural walls stands in the architect's here all the same: a building next door on the same bays has other walls
COLUMNS_PROVE_WALLS = 0.4


def _columns_prove(posts: Sequence[tuple], boxes: Sequence[tuple]) -> Optional[str]:
    """What the columns say when they prove by themselves that the sheet lies here: each on one of the architect's, in a pattern that fits nowhere else.
    An even grid fits a bay further as well and proves nothing, and neither does one that is the same in a mirror. One wall that stands elsewhere on the
    architect's plan is then a difference between the two plans, and no other place for the sheet. None when they do not prove it."""
    from scipy.spatial import cKDTree
    his = [b for b in boxes if _is_post(b)]
    if len(posts) < COLUMNS_PROVE or len(his) < COLUMNS_PROVE:
        return None
    C, T = np.array([m[0] for m in posts]), np.array([[m[2], m[3]] for m in posts])
    B, S = np.array([b[0] for b in his]), np.array([[b[2], b[3]] for b in his])
    on = (np.linalg.norm(C[:, None, :] - B[None, :, :], axis=-1) <= BODY_TOL_IN) & (np.abs(T[:, None, :] - S[None, :, :]).max(-1) <= BODY_FIT_IN)
    here = min(int(on.any(1).sum()), int(on.any(0).sum()))
    if here < max(COLUMNS_PROVE, COLUMNS_PROVE_SHARE * len(posts)):
        return None
    other = 0
    as_laid = ((1, 0), (0, 1))
    for way in (as_laid, *(m for _w, m in _OTHER_WAYS), ((0, 1), (1, 0)), ((0, -1), (-1, 0))):
        d = (B[None, :, :] - (C @ np.array(way, dtype=float).T)[:, None, :]).reshape(-1, 2)
        at = d[np.linalg.norm(d, axis=1) > COLUMNS_NEAR_IN + BODY_TOL_IN] if way == as_laid else d
        n = int(cKDTree(d).query_ball_point(at, COLUMNS_NEAR_IN, return_length=True).max()) if len(at) else 0
        if n > (COLUMNS_MOVED if way == as_laid else COLUMNS_TURNED) * here:
            return None
        other = max(other, n)
    return f"{here} of the structure's {len(posts)} columns stand on the architect's here, and no other place for the sheet brings more than {other} of them onto any"


def wall_check(elements: Sequence[dict], arch_sheet: dict, registration: dict) -> dict:
    """THE S-ONLY INDEPENDENT CHECK (operator 2026-10-28, rebuilt 2026-12-23): do the STRUCTURE's walls and columns stand
    in the ARCHITECT's wall and column bodies at this offset, and clearly better than at any rival - the runner-up peak and
    every shift of 4 to 14 inches? Rivals it cannot beat that all lie within the doubt bound pass, with `doubt_in` the
    farthest of them. Shear and bearing walls are also judged without the columns (WALLS_ALONE_IN).

    It reads a kind of evidence the placement was not fitted on: the S walls when the fit holds without wall linework,
    the S columns when it holds without columns. With neither left it refuses and says so.
    `arch_sheet["bodies"]` is arch_bodies() (or a function returning it).
    The bodies are asked first; where they do not settle it and both sheets draw one lot (_lot_witness), the lot is asked too.
    {"wall_share_best", "wall_share_second", "wall_length_pt", "wall_check_kind", "fit_kinds", "doubt_in", "ok", "why"}."""
    out = _wall_check(elements, arch_sheet, registration, False)
    if not out["ok"] and not out.get("apart") and registration.get("lot") and not registration.get("frame_only"):
        by_lot = _wall_check(elements, arch_sheet, registration, True)
        if by_lot["ok"]:
            return by_lot
    if not out["ok"] and not out.get("apart"):
        # an architect who draws the concrete furred draws every wall of it thicker by the same: held as drawn so, by the same rivals
        clad = _wall_check(elements, arch_sheet, registration, False, True)
        if clad["ok"] or clad.get("apart") or (clad["wall_share_best"] or 0.0) > (out["wall_share_best"] or 0.0):
            return clad
    return out


def _cladding(walls: Sequence[tuple], boxes: Sequence[tuple]) -> float:
    """How much thicker than the structure's bare walls the architect draws them, inches: what most of those say that lie in a thicker
    wall of the plan, WALLS_ALONE_IN of them; 0 where they do not say one thing."""
    got = [(b[3] - m[3], m[2]) for m in walls for b in boxes if _stand_in(m, b) and b[3] - m[3] > BODY_TOL_IN]
    if not got:
        return 0.0
    v, w = np.array(got).T
    on = np.abs(v[:, None] - v[None]) <= BODY_TOL_IN
    k = int(np.argmax(on @ w))
    return float(np.average(v[on[k]], weights=w[on[k]])) if w[on[k]].sum() >= max(WALLS_ALONE_IN, 0.5 * w.sum()) else 0.0


def _wall_name(e: dict, size: tuple) -> str:
    """`SW 2, a 10 in wall 13 ft 7 in long`."""
    from lib import plan_parts as PARTS
    what = {"shear_wall": "shear wall", "bearing_wall": "bearing wall", "braced_frame": "braced frame"}.get(e.get("element"), "wall")
    return f"{e['tag'] + ', ' if e.get('tag') else ''}a {size[3]:.0f} in {what} {PARTS.length_words(size[2])} long"


def _wall_check(elements: Sequence[dict], arch_sheet: dict, registration: dict, ask_lot: bool, clad: bool = False) -> dict:
    from lib import plan_parts as PARTS
    out = {"wall_length_pt": 0.0, "wall_share_best": None, "wall_share_second": None, "wall_check_kind": None,
           "fit_kinds": None, "doubt_in": None, "ok": False, "why": None}
    if registration.get("dx") is None:
        out["why"] = "no registration to check"
        return out
    fit = (sorted((registration.get("evidence") or {}).get("kinds") or ()) if registration.get("proven_by") == "evidence"
           else ["corners"])            # the shift-only census votes on corners
    out["fit_kinds"] = fit
    # what a member is, its shape says: a column drawn on the wall layer is a column
    bodies = arch_sheet.get("bodies")
    bodies = bodies() if callable(bodies) else bodies
    read = bool(bodies) and not bodies.get("why") and bool(bodies.get("ppi"))
    unit = scale_of(registration) / float(bodies["ppi"]) if read else 1.0 / PS.PT_PER_INCH

    def post(e):
        got = _oriented(np.asarray(e["polygon"], dtype=float) * unit) if e["element"] in WALL_ELEMENTS else None
        return e["element"] in COLUMN_ELEMENTS or (got is not None and _is_post(got))
    members = [(e, post(e)) for e in elements if e["element"] in WALL_ELEMENTS + COLUMN_ELEMENTS]
    have = [("wall bodies", [e for e, p in members if not p], {"walls", "outline"}),
            ("column bodies", [e for e, p in members if p], {"columns"})]
    have = [g for g in have if g[1]]
    if not have:
        out["why"] = "the S sheet has no shear or bearing wall and no column to check"
        return out
    free = [(n, els) for n, els, used in have if set(fit) - used]
    if registration.get("frame_only"):      # laid by its columns and its outline: the walls inside are asked, and nothing else
        free = [(n, els) for n, els in free if n == "wall bodies"]
    k = scale_of(registration)
    rot = int(registration.get("rotation") or 0)
    lot = None
    if registration.get("lot") and ("walls" in fit or ask_lot or registration.get("witness") == AL.SISTER):
        # the walls that gave the offset cannot vouch for it: the lot can, and with it they may be compared with its rivals
        real = float(registration["lot"]["ppi"])
        d_in = np.array([registration["dx"], registration["dy"]], dtype=float) / real
        on_plan = [_oriented(AL.quarter(np.asarray(e["polygon"], dtype=float), rot) * k / real) for e, _p in members]
        lot = _lot_witness(registration, [(c - d_in, u, length, t) for c, u, length, t in filter(None, on_plan)])
        if lot:
            if not read:
                # the lot says where the sheet lies and nothing of what is drawn on it: another scheme's structure lies there as well
                out["why"] = (f"the structure is compared with nothing: {(bodies or {}).get('why') or 'the wall bodies of the plan were not read'}; "
                              "the lot both sheets draw says where the sheet lies, not that this structure is this plan's")
                return out
            if "wall bodies" in [n for n, _e in free] and not ask_lot:
                lot = None                          # the bodies can say it by themselves
            else:
                free = [(n, els) for n, els, _u in have]
    if not free:
        out["why"] = (f"nothing independent is left to check with: the fit used {', '.join(fit) or 'nothing'}, and the S "
                      f"sheet's structure ({' and '.join(n for n, _e, _u in have)}) is what that was read from")
        return out
    if all(n == "column bodies" for n, _e in free) and set(fit) <= {"corners"} and registration.get("independently_confirmed") is not True:
        out["why"] = ("only columns are left to check with: the same columns stand on every floor and on a building with the same "
                      "grid, and the offset was read from corners, the columns' own among them")
        return out
    if not read:
        out["why"] = (bodies or {}).get("why") or "the architect's wall bodies were not read"
        return out
    ppi = float(bodies["ppi"])
    d0 = np.array([registration["dx"], registration["dy"]], dtype=float) / ppi
    pts, thick, along, whole, weight, used_kinds, total = [], [], [], [], [], [], 0.0
    n_wall, wall_in = 0, 0.0             # the walls' samples come first (groups), and their length
    placed, owner, tags, whose = [], [], [], []     # every member on the plan: (centre, along, length, thickness); each sample's; its tag; it
    for name, els in free:
        n0 = len(pts)
        for e in els:
            got = _oriented(AL.quarter(np.asarray(e["polygon"], dtype=float), rot) * k / ppi)
            if got is None:
                continue
            c, u, length, t = got
            placed.append((c - d0, u, length, t))
            tags.append(e.get("tag"))
            whose.append(e)
            n = 1 if name == "column bodies" else max(int(length / BODY_STEP_IN), 1)
            s = (np.arange(n) + 0.5) / n - 0.5
            pts.extend(c - d0 + np.outer(s * length, u))
            thick.extend([t] * n)
            along.extend([u] * n)
            whole.extend([length if name == "column bodies" else 0.0] * n)
            owner.extend([len(placed) - 1] * n)
            weight.extend([length / n] * n)
            total += length
        if len(pts) > n0:
            used_kinds.append(name)
        if name == "wall bodies":
            n_wall, wall_in = len(pts), total
    out["wall_check_kind"] = " and ".join(used_kinds) or None
    out["wall_length_pt"] = round(total * ppi, 1)
    if not pts:
        out["why"] = "the S sheet's walls and columns have no size to check"
        return out
    boxes = [b for b in (_oriented(np.asarray(p, dtype=float) / ppi) for p in bodies["walls"] + bodies["columns"]) if b]
    shifts = [(0.0, 0.0)]
    for r in RIVAL_SHIFTS_IN:
        shifts += [(sx * r, sy * r) for sx in (-1, 0, 1) for sy in (-1, 0, 1) if sx or sy]
    second = registration.get("second_peak")
    if second is not None:
        other = np.asarray(second, dtype=float) / ppi - d0
        if np.abs(other).max() > BODY_TOL_IN:
            shifts.append((float(other[0]), float(other[1])))
    shifts = np.asarray(shifts, dtype=float)
    # where the lot says the place, the bodies are asked which plan it is and not which inch: a finished wall stands around a bare one
    tol = BODY_TOL_IN + (FINISH_IN if lot else 0.0)
    cov = _covered(np.asarray(pts), np.asarray(thick), np.asarray(along), np.asarray(whole), boxes, shifts, tol)
    if clad:
        more = _cladding([m for m in placed if not _is_post(m)], [b for b in boxes if not _is_post(b)])
        if not more or n_wall == 0:
            return out
        cov[:n_wall] |= _covered(np.asarray(pts[:n_wall]), np.asarray(thick[:n_wall]) + more, np.asarray(along[:n_wall]), np.asarray(whole[:n_wall]),
                                 boxes, shifts, tol)
    w = np.asarray(weight)
    mine = cov[:, 0]
    alone = np.where(np.arange(len(w)) < n_wall, w, 0.0)

    def against(v):
        """(inches that stand only here, only there) at every rival, by the weights `v`"""
        return v @ (mine[:, None] & ~cov[:, 1:]), v @ (~mine[:, None] & cov[:, 1:])
    won, lost = against(w)
    share = (w @ cov[:, 1:]) / w.sum()
    out.update(wall_share_best=round(float(w @ mine / w.sum()), 4), wall_share_second=round(float(share.max()), 4))
    unsure = (won < MIN_WON_IN) | (won < AL.MIN_MARGIN * lost)
    by_walls = wall_in >= WALLS_ALONE_IN and len(used_kinds) > 1
    if by_walls:
        won_w, lost_w = against(alone)
        weak = ((won_w < MIN_WON_IN) | (won_w < AL.MIN_MARGIN * lost_w)) & ~unsure
        won, lost, unsure = np.where(weak, won_w, won), np.where(weak, lost_w, lost), unsure | weak
    held = float(alone @ mine) if wall_in >= WALLS_ALONE_IN else None
    bad = np.nonzero(unsure)[0]
    # the thinnest member the clash compares on this sheet, in real inches
    sizes = [got[3] * k / ppi for got in (_oriented(e["polygon"]) for e in elements
                                          if e["element"] not in AREA_ELEMENTS) if got is not None]
    bound = min([MAX_DOUBT_IN] + [t / 2 for t in sizes if t >= 1.0])
    # A SECOND WITNESS: where the floor next to this one puts the sheet (neighbour_position). It speaks only for this offset
    at = arch_sheet.get("neighbour")
    if registration.get("frame_only") and wall_in < WALLS_ALONE_IN:
        out["why"] = (f"the sheet was laid by its columns and its outline, which another building has as well, and its {wall_in / 12:.0f} ft of "
                      "walls are too few to say that this is the one")
        return out
    vouched = None
    if at is not None:
        off = np.asarray(at["at"], dtype=float) / ppi - d0
        # ... and only between places the walls leave open: one they hold clearly better than this is not overruled
        clear = (lost[bad] >= MIN_WON_IN) & (lost[bad] >= AL.MIN_MARGIN * won[bad])
        if np.linalg.norm(off) <= BODY_TOL_IN and not clear.any():
            bad = bad[np.linalg.norm(shifts[bad + 1] - off, axis=1) <= BODY_TOL_IN]
            vouched = f"{at['text']}, {np.linalg.norm(off):.1f} in from this offset"
            if len(shifts) > 1 and unsure.any():
                out.update(witness=AL.NEIGHBOUR, witness_text=vouched)
    if lot:
        out.update(witness=AL.LOT, witness_text=lot)
        clear = (lost[bad] >= MIN_WON_IN) & (lost[bad] >= AL.MIN_MARGIN * won[bad])
        if not clear.any():
            bad = bad[np.linalg.norm(shifts[bad + 1], axis=1) <= BODY_TOL_IN]
    posts = np.array([m[0] for m in placed if _is_post(m)]).reshape(-1, 2)
    if len(posts) and boxes:
        # what the plan draws, not what it walls in: a roof's plan has walls round its bulkhead only
        ends = np.array([b[0] for b in boxes])
        drawn = AL._drawn(AL._features(arch_sheet, ppi, 0)) if arch_sheet.get("segs") else ends[:0]
        if len(drawn):
            ends = np.vstack([ends, np.percentile(drawn, (1, 99), 0)])
        beyond = ((posts < ends.min(0) - OUTSIDE_IN) | (posts > ends.max(0) + OUTSIDE_IN)).any(1)
        if beyond.sum() >= max(STANDS_OUT, STANDS_OUT_SHARE * len(posts)):
            out["why"] = (f"{int(beyond.sum())} of the structure's {len(posts)} columns stand outside everything the architect's plan "
                          "draws: the sheet is of a longer building, or the plan shows a part of this one")
            return out
    far = np.linalg.norm(shifts[1:], axis=1)
    # the rivals the walls cannot rule out: [x in, y in, ft that stand only at the chosen offset, ft only at the rival]
    out["unresolved"] = [[round(float(shifts[j + 1][0]), 1), round(float(shifts[j + 1][1]), 1), round(float(won[j]) / 12, 1),
                          round(float(lost[j]) / 12, 1)] for j in bad.tolist()]
    proof = None if registration.get("frame_only") else _columns_prove([m for m in placed if _is_post(m)], boxes)
    stand = float(alone @ mine)                                      # another building on the same bays has the columns, and none of these walls
    if proof and len(bad) and far[bad].max() > bound + 0.05 and stand >= max(MIN_WON_IN, COLUMNS_PROVE_WALLS * wall_in):
        out.update(ok=True, settled_by="columns", columns_text=proof)
    elif held is not None and held < max(MIN_WON_IN, MIN_WALLS_HELD * wall_in):
        out["why"] = (f"{held / 12:.0f} of {wall_in / 12:.0f} ft of the structure's walls stand in the architect's walls at this "
                      "offset" + ("; its columns do, but every floor and a building on the same grid has those" if len(used_kinds) > 1 else ""))
    elif len(bad) and far[bad].max() <= bound + 0.05 and w @ mine >= MIN_WON_IN:
        open_ = [j for j in bad.tolist() if not _columns_rule_out([m for m in placed if _is_post(m)], boxes, shifts[j + 1])]
        out.update(ok=True)
        if open_:
            out.update(doubt_in=round(float(far[open_].max()), 3), doubt_paper_in=round(float(far[open_].max()) * ppi / PS.PT_PER_INCH, 3))
        else:
            out["settled_by"] = "columns"
    elif len(bad):
        j = int(bad[np.argmax(lost[bad] - won[bad])])
        sx, sy = shifts[j + 1]
        out["why"] = (f"the {out['wall_check_kind']} do not choose this offset over one {sx:+.0f}in, {sy:+.0f}in from it "
                      f"({won[j] / 12:.0f} ft stand only here, {lost[j] / 12:.0f} ft only there)")
    elif w @ mine < MIN_WON_IN:
        out["why"] = f"almost none of the {out['wall_check_kind']} stands on the architect's at this offset"
    else:
        out["ok"] = True
    by_columns = bool(proof and out.get("columns_text"))
    # with the lot the bodies are read with room for a finish, and which walls really stand is read without it
    close = _covered(np.asarray(pts), np.asarray(thick), np.asarray(along), np.asarray(whole), boxes, shifts[:1])[:, 0] if lot else mine
    stands = np.bincount(owner, weights=close, minlength=len(placed)) / np.maximum(np.bincount(owner, minlength=len(placed)), 1)
    if out["ok"]:           # it stands here: does all of it, and as this plan has it?
        off = _moved_members(placed, stands, boxes)
        lines = np.asarray(arch_sheet.get("segs") or (), dtype=float).reshape(-1, 4) / ppi
        each = _walls_apart(placed, stands, boxes, lines)
        # a wall drawn as the storey's under this floor is not looked for on this floor's plan (plan_clash says that it is not compared)
        under = {k for k in range(len(placed)) if (whose[k].get("attrs") or {}).get("drawn_as") == "below"}
        each.update(rooms=[q for q in each["rooms"] if q not in under], weak=[q for q in each["weak"] if q not in under],
                    bare={k: v for k, v in each["bare"].items() if k not in under}, untold=[q for q in each["untold"] if q not in under])
        behind_it, agrees, own = registration.get("parts"), None, 2 * sum(m[2] for m in placed if not _is_post(m))
        faint = False
        if behind_it:
            agrees, (beamless, faces) = behind_it["agree"], behind_it.get("behind") or (None, None)
            if agrees < BEHIND_AGREES and faces is not None:
                agrees = beamless                               # ... its beams are no walls of a building
            if faces is not None and faces - own < BEHIND_IN:
                agrees = None                                   # what is there is the structure's own
            elif faces is not None:                             # ... and all that agrees may be, with a few other lines beside it
                faint = agrees >= BEHIND_AGREES and beamless * faces - own < max(BEHIND_AGREES * (faces - own), 2 * BEHIND_IN)
        ours = agrees >= BEHIND_AGREES if agrees is not None else None          # None: no wall behind the structure to say it by
        apart_in = sum(placed[g["at"]][2] for g in each["apart"])
        # what is elsewhere is said wall by wall where the rest says the place: the walls behind it, and as much of the structure
        # ... or where the columns prove it by themselves (_columns_prove): one core that stands elsewhere is a difference of the two plans
        said = by_columns or ours and each["apart"] and each["stand_in"] >= max(apart_in, WALLS_ALONE_IN)
        nothing = ("what the sheet draws beside its structure does not show the architect's walls" if faint else
                   "the sheet draws no walls of the architect's behind its structure")
        rooms = sum(placed[q][2] for q in each["rooms"])
        slip = _common_shift(placed, boxes) if lot else 0.0
        why = "; ".join(registration.get("against") or ()) or None
        if why:
            pass
        elif off and off[0] > AL.DISTINCT_IN and not said:
            why = (f"{off[1] / 12:.0f} ft of the structure's walls stand in no wall of the plan here and in walls of their own size "
                   f"{AL._length(off[0])} away: one of the two drawings has that core elsewhere, and one offset cannot place both")
        elif each["rooms"] and not vouched and (
                rooms > each["lone_in"] and len(each["rooms"]) > IN_ROOMS if ours and not faint else          # ... the walls every scheme of a block has agree
                ours is False or rooms > each["lone_in"] or len(each["rooms"]) >= IN_ROOMS and rooms >= IN_ROOMS_SHARE * (rooms + each["stand_in"])):
            behind = (f"no more than {each['lone_in'] / 12:.0f} ft of the structure's walls away from its core stand in walls of the plan" if ours and not faint else
                      f"only {agrees:.0%} of the parts of the building drawn behind the structure agree with the plan's" if ours is False else nothing)
            named = sorted({str(tags[q]) for q in each["rooms"] if tags[q]})
            one = len(each["rooms"]) == 1
            why = (f"{behind}, and {'one' if one else len(each['rooms'])} of its walls, {rooms / 12:.0f} ft{' (' + ', '.join(named[:8]) + ')' if named else ''}, "
                   f"stand{'s' if one else ''} in the plan's rooms, in no wall of it: it may be another building's framing on the same lot and core, or of "
                   "another plan of this one, and nothing on the two sheets says which")
        elif (ours is None or faint and len(each["weak"]) >= IN_ROOMS) and not vouched and each["weak"] and \
                sum(placed[q][2] for q in each["weak"]) > each["lone_in"] - sum(placed[q][2] for q in each["weak"] if q not in each["rooms"]):
            weak = sum(placed[q][2] for q in each["weak"]) / 12
            why = (f"{nothing}, and of its walls away from its core {weak:.0f} ft stand in no wall "
                   "of the plan, or only in one thinner than they are, and less in a wall that would hold them: it may be another building's framing on "
                   "the same lot and core, or of another plan of this one, and nothing on the two sheets says which")
        elif ours is False and not vouched:
            why = (f"only {agrees:.0%} of the parts of the building drawn behind the structure agree with the plan's: that its walls stand "
                   "in walls of the plan does not say that it is this building's framing, and no floor next to it says so")
        elif slip > bound + 0.05:
            why = (f"the structure's walls stand {slip:.0f} in from the architect's, all one way: that is no finish, the two drawings have "
                   "them in different places")
        elif lot and w @ mine < LOT_HELD * w.sum():
            why = (f"the lot puts the sheet here, and only {w @ mine / w.sum():.0%} of the structure stands in the plan's walls there: "
                   "nothing says that it is this plan's structure")
        if why:
            out.update(ok=False, why=why, doubt_in=None, apart=True, whose=ours is False and not vouched)
            out.pop("doubt_paper_in", None)
        else:
            if each["apart"] or each["bare"]:
                def named(k, by, way, to, **more):
                    return {"tag": tags[k], "name": _wall_name(whose[k], placed[k]), "by_in": by, "way": way,
                            "element": next(i for i, e in enumerate(elements) if e is whose[k]),
                            "drawn": _corners(placed[k], ppi), "plan": _corners(to, ppi) if to else [], **more}
                out["walls_apart"] = [named(g["at"], g["by"], g["way"], g["to"]) for g in each["apart"]] + [
                    named(k, None, None, None, bare_in=round(v), whole=v >= 0.9 * placed[k][2], bare_at=each["bare_at"].get(k) or []) for k, v in sorted(each["bare"].items())]
            doubt = max(out["doubt_in"] or 0.0, slip, off[0] if off and not said else 0.0)
            if doubt:
                out.update(doubt_in=round(doubt, 3), doubt_paper_in=round(doubt * ppi / PS.PT_PER_INCH, 3))
            if ours is False and vouched:
                out["whose"] = (f"only {agrees:.0%} of the parts of the building drawn behind the structure agree with the plan's; it stands "
                                f"in the plan's walls, and {vouched}")
            out["remarks"] = [out["whose"]] if out.get("whose") else []
            # a column stands in a column of the plan or it is named: in a wall, a partition or a room it is no agreement
            cols = [q for q, m in enumerate(placed) if _is_post(m) and q not in under]
            loose = [q for q in cols if not any(_in_body(placed[q][0], b) for b in boxes if _is_post(b))]
            if loose:
                lo = np.min([m[0] for m in placed] + [b[0] for b in boxes], axis=0)
                name = lambda q: (f"{tags[q]}, " if tags[q] else "") + (                                               # noqa: E731
                    f"{placed[q][2]:.0f} x {placed[q][3]:.0f} in at {PARTS.length_words(placed[q][0][0] - lo[0])} across and "
                    f"{PARTS.length_words(placed[q][0][1] - lo[1])} down")
                out["columns_apart"] = [{"tag": tags[q], "name": name(q),
                                         "drawn": _corners(placed[q], ppi)} for q in loose]
                out["columns_of"] = len(cols)
                more = len(loose) - COLUMNS_SAID
                out["remarks"] += [f"{len(loose)} of the structure's {len(cols)} columns stand{'s' if len(loose) == 1 else ''} in no column that the architect's "
                                   "plan draws (from the building's upper left corner): " + "; ".join(name(q) for q in loose[:COLUMNS_SAID]) + (f"; and {more} more" if more > 0 else "")]
            n = sum(1 for m in placed if not _is_post(m) and m[2] >= APART_LEAST_IN)
            out["walls_of"], out["walls_untold"], out["walls_ends"] = n, len(each["untold"]), len(each["ends"])
            out["walls_out"] = [f"{_wall_name(whose[q], placed[q])}, {v:.0f} in" for q, v in sorted(each["out"].items())]
            if each["out"]:
                out["remarks"] += [f"{len(each['out'])} of the structure's {n} walls stand{'s' if len(each['out']) == 1 else ''} out of the face of the "
                                   "architect's wall: " + "; ".join(out["walls_out"][:COLUMNS_SAID])]
            if each["untold"]:
                out["remarks"] += [f"the place of {len(each['untold'])} of the structure's {n} walls could not be told: the architect's plan draws only loose "
                                   "lines there (" + "; ".join(_wall_name(whose[q], placed[q]) for q in each["untold"][:COLUMNS_SAID]) + ")"]
            if each["ends"]:
                out["remarks"] += [f"where {len(each['ends'])} of the structure's {n} walls begin and end along their line could not be told: the "
                                   f"architect's plan does not show both ends, and a slide of {TOLD_IN + 1} in or more might not be seen"]
            out["counted"] = out["remarks"][1 if out.get("whose") else 0:]
    # does it stand better the other way round? (that may be why its walls stand in rooms; columns that prove the place were asked it already)
    if out["ok"] and not by_columns or out.get("apart"):
        why = _stands_better_otherwise(placed, {"pts": np.asarray(pts), "thick": np.asarray(thick), "along": np.asarray(along),
                                                "whole": np.asarray(whole)}, boxes, mine,
                                       [w] + ([alone] if by_walls else []), tol, registration.get("other_way"))
        if why:
            out.update(ok=False, why=why if out["ok"] else f"{why}; {out['why']}", doubt_in=None)
            out.pop("doubt_paper_in", None)
    return out


# ══════════════════════════════════════════════════════════════════════════
# 3. Elements, in the S sheet's display space
# ══════════════════════════════════════════════════════════════════════════

AXIS_TOL_PT = 0.2          # a segment is horizontal/vertical within this
DASH_GAP_PT = 20.0         # a dash-dot line's gap: 18pt dash to dash across its dot (measured)
POST_MIN_PT, POST_MAX_PT = 6.0, 12.0   # a 4"-8" post at 1/4" = 1'-0"
TAG_REACH_PT = 24.0        # an SW tag beside its frame: measured 8-10pt; 16in
LEADER_END_LABEL_PT = 8.0  # a traced leader's label end to the label's box
LEADER_TOUCH_PT = 0.8      # two leader strokes are one polyline when they touch within this
ARROW_APEX_POST_PT = 3.0   # an arrowhead's apex to the post it lands on (measured 0.0-1.8pt)
# HARDENING (every rule fails CLOSED: the size is unknown, never a guess). Boyland measures, ST p5-10:
ARROW_APEX_END_PT = 9.0    # a leader's free end to its arrowhead's apex (measured 6.7-6.8: base midpoint on the end)
ARROW_SIDES_EQUAL = 0.15   # an arrowhead's two long sides agree within this fraction (measured 0.0-0.01)
ARROW_BASE_RATIO = 0.6     # its base is at most this fraction of a long side (measured 0.32; equilateral 1.0)
ARROW_AXIS_COS = 0.95      # it points away along the leader: cos(leader direction, base->apex) (measured 1.00)
DECOY_NEAR_TIP_PT = 12.0   # a second post this near an apex that no arrow lands on is a decoy (a post's width;
                           # measured: the nearest such post is 17.6pt; adjacent posts 3.7 / 8.3pt each have
                           # their own arrowhead)
MULTIPLIER_NEAR_PT = 15.0  # a "(n)" word this near a size label or its leader makes the size unknown (the old
                           # rule kept a multiplier only within 8pt in line and dropped the rest; measured:
                           # the nearest unattached "(n)" is 19pt from a leader, 38.8pt from a label)


def _bare(layer: str) -> str:
    return str(layer or "").split("|")[-1].upper()


def _is_wall_layer(layer):
    return "WALL" in _bare(layer)


def _is_hatch_layer(layer):
    return "HATCH" in _bare(layer)


def _is_beam_layer(layer, xref_only=True):
    b = _bare(layer)
    return ("JOIST" in b or "BEAM" in b) and (not xref_only or "|" in str(layer))


def _rect_poly(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _bbox(poly):
    a = np.asarray(poly, dtype=float)
    return float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 0].max()), float(a[:, 1].max())


def _inside(r, x, y, pad=0.0):
    return r[0] - pad <= x <= r[2] + pad and r[1] - pad <= y <= r[3] + pad


def plan_extent(page) -> Optional[Tuple[float, float, float, float]]:
    """The framing plan's box: where its GRID LINES run - the MEDIAN start
    and end of the long grid lines each way - and above the view title
    printed under the plan ("4TH FLOOR FRAMING PLAN").

    The median, not the extreme: on S-106 one grid-layer line runs on down
    past the plan to a second, small view (the bulkhead's framing), and an
    extreme would take that view's beams and posts as the roof's. The
    legend's sample symbols (a wall rectangle on layer "Ext. Wall", a box
    beam, a hatch) sit below the view title."""
    segs = _axis_segments(page.drawings, lambda d: "GRID" in _bare(d["layer"]))
    lines = defaultdict(list)
    for o, c, lo, hi, _l in segs:
        lines[(o, round(c))].append((lo, hi))
    merged = {"h": [], "v": []}
    for (o, c), iv in lines.items():
        iv.sort()
        cur = list(iv[0])
        for lo, hi in iv[1:]:
            if lo <= cur[1] + DASH_GAP_PT:
                cur[1] = max(cur[1], hi)
            else:
                merged[o].append(tuple(cur))
                cur = [lo, hi]
        merged[o].append(tuple(cur))
    span = {}
    for o in ("h", "v"):
        if not merged[o]:
            return None
        top = max(hi - lo for lo, hi in merged[o])
        longs = [(lo, hi) for lo, hi in merged[o] if hi - lo >= 0.5 * top]
        span[o] = (float(np.median([lo for lo, _ in longs])), float(np.median([hi for _, hi in longs])))
    (x0, x1), (y0, y1) = span["h"], span["v"]
    from lib.plan_sheet_edge import of_page
    tb = of_page(page).box[2]                                                     # a long grid line is no edge of the plan
    under = [y for t, x, y, *_r in page.directed_words
             if t.upper() == "FRAMING" and x < tb and y > y0]
    if under:
        y1 = min(y1, min(under) - 10.0)
    return x0, y0, min(x1, tb), y1


def _axis_segments(drawings, keep):
    """[(orient, c, lo, hi, layer)] for every axis-aligned straight item."""
    out = []
    for d in drawings:
        if not keep(d):
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            if abs(y1 - y2) <= AXIS_TOL_PT and abs(x2 - x1) > AXIS_TOL_PT:
                out.append(("h", (y1 + y2) / 2, min(x1, x2), max(x1, x2), d["layer"]))
            elif abs(x1 - x2) <= AXIS_TOL_PT and abs(y2 - y1) > AXIS_TOL_PT:
                out.append(("v", (x1 + x2) / 2, min(y1, y2), max(y1, y2), d["layer"]))
    return out


def bands(segs, gap_pt: float, min_sep: float, max_sep: float):
    """Pairs of parallel lines -> rectangles. Collinear pieces (a dashed or
    dash-dot line) merge across gaps up to `gap_pt`; each merged line pairs
    with its NEAREST parallel line `min_sep`..`max_sep` away that overlaps
    it, over the overlap. [(x0, y0, x1, y1, orient)]."""
    lines = defaultdict(list)
    for o, c, lo, hi, _l in segs:
        lines[(o, round(c * 2) / 2)].append((lo, hi))
    merged = []
    for (o, c), iv in lines.items():
        iv.sort()
        cur = list(iv[0])
        for lo, hi in iv[1:]:
            if lo <= cur[1] + gap_pt:
                cur[1] = max(cur[1], hi)
            else:
                merged.append((o, c, cur[0], cur[1]))
                cur = [lo, hi]
        merged.append((o, c, cur[0], cur[1]))
    out, used = [], set()
    for i, (o, c, lo, hi) in enumerate(merged):
        if i in used:
            continue
        best = None
        for j, (o2, c2, lo2, hi2) in enumerate(merged):
            if j == i or j in used or o2 != o or not (min_sep <= c2 - c <= max_sep):
                continue
            ov = min(hi, hi2) - max(lo, lo2)
            if ov <= 0:
                continue
            if best is None or c2 - c < best[0]:
                best = (c2 - c, j, max(lo, lo2), min(hi, hi2))
        if best:
            _, j, a, b = best
            used |= {i, j}
            c2 = merged[j][1]
            out.append((a, c, b, c2, "h") if o == "h" else (c, a, c2, b, "v"))
    return out


#: a wall outline is this thick at most (in at the sheet's scale) and this many times longer than thick at least
WALL_THICK_MAX_IN, WALL_LONG_MIN = 30.0, 1.5
#: a layer of the architect's own drawing (the CAD standard's A- names), seen through on a structural sheet
_ARCH_LAYER = re.compile(r"^A-|^AR[-_ ]|ARCH")


def closed_outlines(drawings, keep, ext):
    """[(box, corners, layer)] of every closed outline of straight right-angled sides inside `ext`: a column, a wall, joined walls, a room."""
    from lib import plan_structural_concrete as SC
    out = []
    for d in drawings:
        if not keep(d) or len(d["items"]) < 4:
            continue
        x0, y0, x1, y1 = d["rect"]
        if x1 - x0 < 1 or y1 - y0 < 1:
            continue
        if ext and not (_inside(ext, x0, y0, 30) and _inside(ext, x1, y1, 30)):
            continue
        first, last = d["items"][0][1], d["items"][-1][-1]
        if math.dist(first, last) > 0.5:
            continue
        if all(it[0] == "l" and (abs(it[1][0] - it[2][0]) <= AXIS_TOL_PT
                                 or abs(it[1][1] - it[2][1]) <= AXIS_TOL_PT) for it in d["items"]):
            out.append(((x0, y0, x1, y1), SC.simplify([it[1] for it in d["items"]]), d["layer"]))
    return out


def legs_of(points) -> List[Tuple[float, float, float, float]]:
    """The straight legs of a closed right-angled outline [(x, y)], as rectangles that cover it once: a U around a shaft is
    three walls, never the box around them. The longest leg first; where two meet, the corner is the longer one's."""
    def ends(v):
        out: List[float] = []
        for q in sorted(v):
            if not out or q - out[-1] > 0.5:
                out.append(float(q))
        return out
    P = [(float(x), float(y)) for x, y in points]
    xs, ys = ends(p[0] for p in P), ends(p[1] for p in P)
    if len(xs) < 2 or len(ys) < 2:
        return []
    sides = [(a, b) for a, b in zip(P, P[1:] + P[:1])]
    left = set()
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if sum(1 for (x0, y0), (x1, y1) in sides if (y0 > cy) != (y1 > cy) and (x0 + x1) / 2 > cx) % 2:
                left.add((i, j))
    out = []
    while left:
        best = None
        for (i, j) in left:                     # the longest rectangle of free cells that starts here
            top = len(ys)
            for i1 in range(i, len(xs) - 1):
                if (i1, j) not in left:
                    break
                j1 = j
                while j1 < top - 1 and (i1, j1) in left:
                    j1 += 1
                top = min(top, j1 + 1)
                w, h = xs[i1 + 1] - xs[i], ys[top - 1] - ys[j]
                key = (max(w, h), min(w, h), -i, -j)
                if best is None or key > best[0]:
                    best = (key, i, j, i1, top - 1)
        _k, i, j, i1, j1 = best
        out.append((xs[i], ys[j], xs[i1 + 1], ys[j1]))
        left -= {(u, v) for u in range(i, i1 + 1) for v in range(j, j1)}
    return out


def _closed_walls(drawings, keep, ext, ppi: float = PS.PT_PER_INCH):
    """The walls every closed outline encloses: [(the box around them, [straight leg], layer)]. A plain long box is its own one leg, an L, a U
    or a stepped outline its limbs; an outline round a room or a building encloses no wall and gives none. Never the box as a wall."""
    out = []
    for box, pts, layer in closed_outlines(drawings, keep, ext):
        if len(pts) < 4 or len(pts) > 40:
            continue
        legs = []
        for x0, y0, x1, y1 in [box] if len(pts) == 4 else legs_of(pts):
            t, long_ = sorted((x1 - x0, y1 - y0))
            if t <= WALL_THICK_MAX_IN * ppi and long_ >= (WALL_LONG_MIN if len(pts) == 4 else 3.0) * t:
                legs.append((x0, y0, x1, y1))
        if legs:
            out.append(((min(q[0] for q in legs), min(q[1] for q in legs), max(q[2] for q in legs), max(q[3] for q in legs)), legs, layer))
    return out


def _hatch_kind(rect, hatch_segs):
    """'braced_frame' (diagonals both ways), 'bearing_wall' (ticks across the
    wall), or None (no hatch) - by the hatch strokes whose midpoint is inside."""
    x0, y0, x1, y1 = rect
    vertical = (y1 - y0) > (x1 - x0)
    diag = {45: 0, 135: 0}
    across = along = 0
    for (ax, ay, bx, by) in hatch_segs:
        mx, my = (ax + bx) / 2, (ay + by) / 2
        if not _inside(rect, mx, my, 0.3):
            continue
        ang = round(math.degrees(math.atan2(by - ay, bx - ax))) % 180
        if 30 <= ang <= 60:
            diag[45] += 1
        elif 120 <= ang <= 150:
            diag[135] += 1
        elif (ang <= 5 or ang >= 175):
            across += vertical
            along += not vertical
        elif 85 <= ang <= 95:
            across += not vertical
            along += vertical
    if diag[45] >= 2 and diag[135] >= 2 and diag[45] + diag[135] > across:
        return "braced_frame", diag[45] + diag[135]
    if across >= 2:
        return "bearing_wall", across
    return None, 0


#: a layer whose own name says it is the engineer's
_ENGINEER_LAYER = re.compile(r"^S[-_ ]|STRUC|CONCRETE|SHEAR|BEARING|BRACE|FRAM|BELOW")
#: a wall outline whose hatch stops this short of an end (in, and share of the length) is not filled end to end
HATCH_SHORT_IN, HATCH_SHORT_SHARE = 12.0, 0.1


def _architects_layer(layer: Any) -> bool:
    """Whether a layer is of the architect's plan seen through under the structure: its own name says so, or the drawing it was laid in from does."""
    b, whole = _bare(layer), str(layer or "").upper()
    if _ARCH_LAYER.search(b):
        return True
    return "|" in whole and bool(_ARCH_LAYER.search(whole.split("|")[0]) or re.search(r"(?:^|[-_ $])ARCH", whole.split("|")[0])) and not _ENGINEER_LAYER.search(b)


def _own_hatch(rects: Sequence[tuple], hatch: Sequence[tuple], ppi: float) -> List[dict]:
    """[{"rect", "layer", "strokes", "from_hatch", "of": its place in `rects`}]: each hatch stroke belongs to the SMALLEST outline that holds it, never to a longer or wider one
    round it. The architect's outline is not a member: where only it holds the strokes, the member is as long as its hatch, one for each run of
    strokes, and so is a member of the engineer's own whose hatch stops short of its outline."""
    size = [(x1 - x0) * (y1 - y0) * (1.1 if _architects_layer(L) else 1.0) for x0, y0, x1, y1, L in rects]
    mine: Dict[int, List[tuple]] = defaultdict(list)
    for s in hatch:
        mx, my = (s[0] + s[2]) / 2, (s[1] + s[3]) / 2
        held = [k for k, r in enumerate(rects) if _inside(r[:4], mx, my, 0.3)]
        if held:
            mine[min(held, key=lambda k: (size[k], k))].append(s)
    out = []
    for k, (x0, y0, x1, y1, L) in enumerate(rects):
        bg, strokes = _architects_layer(L), mine.get(k) or []
        if bg and not strokes:
            continue
        i = 0 if x1 - x0 >= y1 - y0 else 1
        lo, hi = ((x0, x1), (y0, y1))[i]
        runs: List[list] = []
        for s in sorted(strokes, key=lambda s: min(s[i], s[i + 2])):
            a, b = max(lo, min(s[i], s[i + 2])), min(hi, max(s[i], s[i + 2]))
            if runs and a <= runs[-1][1] + 24.0 * ppi:
                runs[-1][1] = max(runs[-1][1], b)
                runs[-1][2].append(s)
            else:
                runs.append([a, b, [s]])
        short = max(HATCH_SHORT_IN * ppi, HATCH_SHORT_SHARE * (hi - lo))
        ends = bool(runs) and runs[0][0] - lo <= short and hi - max(r[1] for r in runs) <= short
        if not runs or (ends and (not bg or len(runs) == 1)):
            out.append({"rect": (x0, y0, x1, y1), "layer": L, "strokes": strokes, "from_hatch": False, "of": k})
            continue
        cut = lambda a, b: (a, y0, b, y1) if i == 0 else (x0, a, x1, b)          # noqa: E731
        at = lo
        for a, b, ss in runs:
            r = cut(a, b)
            braced = _hatch_kind(r, ss)[0] == "braced_frame"
            if not braced and not bg:                      # ticks here and there along the engineer's own bearing wall: the outline is the wall
                out.append({"rect": (x0, y0, x1, y1), "layer": L, "strokes": strokes, "from_hatch": False, "of": k})
                at = hi
                break
            if braced:
                out.append({"rect": r, "layer": L, "strokes": ss, "from_hatch": True, "of": k})
            if not bg and a - at > short:
                out.append({"rect": cut(at, a), "layer": L, "strokes": [], "from_hatch": False, "of": k})
            at = max(at, b)
        if not bg and hi - at > short:
            out.append({"rect": cut(at, hi), "layer": L, "strokes": [], "from_hatch": False, "of": k})
    return out


def _words_near_line(words, rect, orient, reach):
    """Words beside a band, parallel to it: projected inside its length and
    within `reach` of it."""
    x0, y0, x1, y1 = rect
    out = []
    for t, x, y, *_ in words:
        if orient == "v" and y0 <= y <= y1 and (x0 - reach <= x <= x1 + reach):
            out.append((t, x, y))
        if orient == "h" and x0 <= x <= x1 and (y0 - reach <= y <= y1 + reach):
            out.append((t, x, y))
    return out


_SW = re.compile(r"^SW-?(\d+)$")


def sw_tags(directed_words, ext) -> List[Tuple[str, float, float]]:
    """[("SW 1", x, y)] - "SW 1" (two words) or "SW-1", inside the plan."""
    out, w = [], list(directed_words)
    for i, (t, x, y, *_r) in enumerate(w):
        if ext and not _inside(ext, x, y, 30):
            continue
        m = _SW.match(t.upper())
        if m and m.group(1):
            out.append((f"SW {m.group(1)}", x, y))
        elif t.upper() == "SW" and i + 1 < len(w) and re.fullmatch(r"\d+", w[i + 1][0]) \
                and math.dist((x, y), w[i + 1][1:3]) < 20:
            nx, ny = w[i + 1][1:3]
            out.append((f"SW {w[i + 1][0]}", (x + nx) / 2, (y + ny) / 2))
    return out


def _dist_to_rect(r, x, y):
    dx = max(r[0] - x, 0, x - r[2])
    dy = max(r[1] - y, 0, y - r[3])
    return math.hypot(dx, dy)


def legend_entries(directed_words) -> List[dict]:
    """The plan legend's numbered items: [{"n", "text", "mark", "x", "y"}].
    An item is "<n>. ... INDICATES <text>" on one line; its `mark` is a
    word printed in its sample symbol, between the number and INDICATES
    ("1" in the joist sample, "*" in the panel sample)."""
    w = list(directed_words)
    out = []
    for i, (t, x, y, *_r) in enumerate(w):
        if t.upper() != "INDICATES":
            continue
        line = [z for z in w if abs(z[2] - y) < 4.0 and z[1] < x and x - z[1] < 100]
        num = next((z for z in sorted(line, key=lambda z: z[1]) if re.fullmatch(r"\d+\.", z[0])), None)
        # a mark is a digit or a symbol ("1", "*"), never a word of a note
        # that runs past the sample ("TO")
        marks = [z[0] for z in w if num and num[1] < z[1] < x and abs(z[2] - y) < 14
                 and z[0] != num[0] and re.fullmatch(r"\d{1,2}|[^\w\s]", z[0])]
        txt = []
        for z in w[i + 1:i + 30]:
            if abs(z[2] - y) > 4.0 or z[1] < x:
                break
            if re.fullmatch(r"\d+\.", z[0]) and txt:
                break
            txt.append(z[0])
        out.append({"n": int(num[0][:-1]) if num else None, "text": " ".join(txt),
                    "mark": marks[0] if marks else None, "x": x, "y": y})
    return out


_POST_SIZE = re.compile(r"^\d+(?:J|SW)\d+$")
_BEAM_SIZE = re.compile(r"^\d+(?:J|SW|S)\d+(?:-\d+)?$")


def _posts(page, ext, exclude_layers):
    """Post symbols: clusters of small all-orthogonal paths whose union is a
    6"-8" square. [{"rect", "layer"}]."""
    small = []
    for d in page.drawings:
        L = d["layer"]
        if exclude_layers(L):
            continue
        x0, y0, x1, y1 = d["rect"]
        if x1 - x0 > POST_MAX_PT or y1 - y0 > POST_MAX_PT:
            continue
        if ext and not _inside(ext, (x0 + x1) / 2, (y0 + y1) / 2, 30):
            continue
        if not all(it[0] == "l" and (abs(it[1][0] - it[2][0]) <= AXIS_TOL_PT
                                     or abs(it[1][1] - it[2][1]) <= AXIS_TOL_PT)
                   for it in d["items"]):
            continue
        small.append([x0, y0, x1, y1, L, len(d["items"])])
    # union overlapping boxes per layer
    groups: List[list] = []
    for b in small:
        hit = [g for g in groups if g[4] == b[4] and not (b[0] > g[2] + 0.5 or b[2] < g[0] - 0.5
                                                          or b[1] > g[3] + 0.5 or b[3] < g[1] - 0.5)]
        if not hit:
            groups.append(list(b))
            continue
        g = hit[0]
        for o in hit[1:]:
            g[0], g[1], g[2], g[3] = min(g[0], o[0]), min(g[1], o[1]), max(g[2], o[2]), max(g[3], o[3])
            g[5] += o[5]
            groups.remove(o)
        g[0], g[1], g[2], g[3] = min(g[0], b[0]), min(g[1], b[1]), max(g[2], b[2]), max(g[3], b[3])
        g[5] += b[5]
    return [{"rect": tuple(g[:4]), "layer": g[4]} for g in groups
            if POST_MIN_PT <= g[2] - g[0] <= POST_MAX_PT and POST_MIN_PT <= g[3] - g[1] <= POST_MAX_PT
            and g[5] >= 10]


def _seg_dist(p, a, b):
    """Distance from point p to the segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _touch(a, b, tol=LEADER_TOUCH_PT):
    return any(_seg_dist(p, *b) <= tol for p in a) or any(_seg_dist(q, *a) <= tol for q in b)


def _is_arrowhead(apex, base):
    """A real arrowhead is a narrow isosceles triangle: the two sides that meet
    at the apex agree and the base (the shortest side) is well under their
    length. An equilateral or right triangle is a symbol, not an arrowhead."""
    s1, s2 = math.dist(apex, base[0]), math.dist(apex, base[1])
    longer = max(s1, s2)
    if longer <= 0:
        return False
    return (abs(s1 - s2) <= ARROW_SIDES_EQUAL * longer
            and 1.0 <= math.dist(base[0], base[1]) <= ARROW_BASE_RATIO * longer)   # base >= 1pt: not a needle


def _seg_rect_dist(a, b, r):
    """Distance from the segment a-b to the rectangle r (0 when they meet)."""
    if _dist_to_rect(r, *a) == 0 or _dist_to_rect(r, *b) == 0:
        return 0.0
    corners = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
    for i in range(4):          # a segment can cross a rectangle with both ends outside
        c, d = corners[i], corners[(i + 1) % 4]
        o = lambda p, q, z: (q[0] - p[0]) * (z[1] - p[1]) - (q[1] - p[1]) * (z[0] - p[0])   # noqa: E731
        if o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0:
            return 0.0
    return min(min(_dist_to_rect(r, *a), _dist_to_rect(r, *b)), *(_seg_dist(c, a, b) for c in corners))


def _leader_strokes(page, ext, layer_ok):
    """The leader strokes of a plan and its arrowheads: ([(a, b)], [{"apex",
    "base", "mid"}]). A leader is drawn from open line pieces on the
    annotation layer (the same stroke drawn twice counts once); an
    ARROWHEAD is a small closed triangle there, its apex the vertex opposite
    the shortest side. Strokes whose ends leave the plan view (+40pt) are
    dropped, as is the sheet frame."""
    segs, arrows = {}, {}
    for d in page.drawings:
        if not layer_ok(d["layer"]):
            continue
        items = d["items"]
        if not items or any(it[0] != "l" for it in items):
            continue
        r = d["rect"]
        w, h = r[2] - r[0], r[3] - r[1]
        if w > 1000 and h > 1000:
            continue
        if len(items) == 3 and max(w, h) <= 12 and math.dist(items[0][1], items[2][2]) < LEADER_TOUCH_PT:
            vs = [items[0][1], items[1][1], items[2][1]]
            k = min((math.dist(vs[(i + 1) % 3], vs[(i + 2) % 3]), i) for i in range(3))[1]
            base = [vs[(k + 1) % 3], vs[(k + 2) % 3]]
            if not _is_arrowhead(vs[k], base):
                continue          # a small triangle that is not an arrowhead (a symbol, a stray mark)
            arrows[(round(vs[k][0], 1), round(vs[k][1], 1))] = {
                "apex": tuple(vs[k]), "base": base,
                "mid": ((base[0][0] + base[1][0]) / 2, (base[0][1] + base[1][1]) / 2)}
            continue
        for it in items:
            a, b = tuple(it[1]), tuple(it[2])
            if math.dist(a, b) < 0.3:
                continue
            segs[tuple(sorted([(round(a[0], 1), round(a[1], 1)), (round(b[0], 1), round(b[1], 1))]))] = (a, b)
    if ext:
        def inb(p):
            return ext[0] - 40 <= p[0] <= ext[2] + 40 and ext[1] - 40 <= p[1] <= ext[3] + 40
        return [s for s in segs.values() if inb(s[0]) and inb(s[1])], list(arrows.values())
    return list(segs.values()), list(arrows.values())


def _leader_polylines(segs):
    """Strokes that touch are one polyline: [(indices, free ends)]. A free end
    is a stroke end that rests on no other stroke of its polyline."""
    n = len(segs)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    cells: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for i, (a, b) in enumerate(segs):
        for cx in range(int((min(a[0], b[0]) - 1) // 10), int((max(a[0], b[0]) + 1) // 10) + 1):
            for cy in range(int((min(a[1], b[1]) - 1) // 10), int((max(a[1], b[1]) + 1) // 10) + 1):
                cells[(cx, cy)].append(i)
    for members in cells.values():
        for x, i in enumerate(members):
            for j in members[x + 1:]:
                if find(i) != find(j) and _touch(segs[i], segs[j]):
                    parent[find(i)] = find(j)
    comps: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        comps[find(i)].append(i)
    out = []
    for idx in comps.values():
        free = [p for i in idx for p in segs[i]
                if not any(_seg_dist(p, *segs[j]) <= LEADER_TOUCH_PT for j in idx if j != i)]
        out.append((idx, free))
    return out


def _page_word_boxes(page):
    """[(text, x0, top, x1, bottom, direction)]: the page's own boxes, else a
    box around each word's centre (a stub page that only has `directed_words`)."""
    boxes = getattr(page, "directed_word_boxes", None)
    if boxes is not None:
        return list(boxes)
    return [(t, x - 2.8 * len(t), y - 4.0, x + 2.8 * len(t), y + 4.0, d)
            for t, x, y, d in page.directed_words]


def _size_labels(page, ext):
    """The post-size labels printed on the plan: [{"text", "box"}]. The text
    is the size word with its "(n)" multiplier when one stands right before it
    in the same reading direction (the word as printed, "(2) 6SW16"). Words
    printed twice at one place are one label."""
    seen, boxes = set(), []
    for b in _page_word_boxes(page):
        k = (b[0], round(b[1]), round(b[2]), round(b[3]), round(b[4]), b[5])
        if k not in seen:
            seen.add(k)
            boxes.append(b)
    out = []
    for t, x0, y0, x1, y1, d in boxes:
        if not _POST_SIZE.match(t):
            continue
        pref = None
        for u, a0, b0, a1, b1, dd in boxes:
            if dd != d or not re.fullmatch(r"\(\d+\)", u):
                continue
            if d == "ltr" and abs((b0 + b1) / 2 - (y0 + y1) / 2) < 3 and 0 <= x0 - a1 <= 8:
                pref = (u, a0, b0, a1, b1)
            elif d == "btt" and abs((a0 + a1) / 2 - (x0 + x1) / 2) < 3 and 0 <= b0 - y1 <= 8:
                pref = (u, a0, b0, a1, b1)
            elif d == "ttb" and abs((a0 + a1) / 2 - (x0 + x1) / 2) < 3 and 0 <= y0 - b1 <= 8:
                pref = (u, a0, b0, a1, b1)
            elif d == "rtl" and abs((b0 + b1) / 2 - (y0 + y1) / 2) < 3 and 0 <= a0 - x1 <= 8:
                pref = (u, a0, b0, a1, b1)
        box = [x0, y0, x1, y1]
        if pref:
            box = [min(x0, pref[1]), min(y0, pref[2]), max(x1, pref[3]), max(y1, pref[4])]
        if ext and not (ext[0] - 60 <= box[0] and box[2] <= ext[2] + 60
                        and ext[1] - 60 <= box[1] and box[3] <= ext[3] + 60):
            continue
        out.append({"text": f"{pref[0]} {t}" if pref else t, "box": tuple(box)})
    return out


def _multiplier_boxes(page):
    """The boxes of every "(n)" word on the page (printed twice at one place = once)."""
    seen, out = set(), []
    for t, x0, y0, x1, y1, d in _page_word_boxes(page):
        if not re.fullmatch(r"\(\d+[xX]?\)", t):
            continue
        k = (t, round(x0), round(y0), round(x1), round(y1), d)
        if k not in seen:
            seen.add(k)
            out.append((x0, y0, x1, y1))
    return out


def _traced_post_sizes(page, ext, posts, layer_ok):
    """TRACED LEADER (membersize/REPORT.md): {index into `posts`: size}.

    A label's leader is a polyline drawn from the label to the member. The
    polyline end that rests on the label's box (within 8pt) is the label end;
    every other free end carries an arrowhead, and the post is the ONE post
    rectangle within 3pt of that arrowhead's apex. A label may fan out into
    several branches (one trunk, three posts); each branch lands on one post.
    A post takes the label whose leader lands on it - when every leader that
    lands on it agrees; two different labels, an arrow with no arrowhead, an
    apex on no post or on two posts bind NOTHING. No word is ever picked by
    distance: a size printed near a post is not that post's size.

    Every doubt fails closed (the post's size is unknown): the arrowhead must
    be a narrow isosceles triangle (not a symbol), point away along the
    leader, and put its apex within ARROW_APEX_END_PT of the leader's free
    end; a second post within DECOY_NEAR_TIP_PT of the apex that no arrowhead
    lands on is a decoy; and any "(n)" word within MULTIPLIER_NEAR_PT of the
    label or its leader may be the size's multiplier, so the size is unknown."""
    segs, arrows = _leader_strokes(page, ext, layer_ok)
    if not segs or not posts:
        return {}
    lines = _leader_polylines(segs)
    mults = _multiplier_boxes(page)
    claims: Dict[int, List[Optional[str]]] = defaultdict(list)    # None = a claim that must refuse

    free_pts = [p for _i, fr in lines for p in fr]

    def landed(i):                      # an arrowhead on a leader's free end has its apex on post i
        return any(_dist_to_rect(posts[i]["rect"], *a["apex"]) <= ARROW_APEX_POST_PT
                   and any(min(math.dist(b, p) for b in a["base"]) <= 2.5 for p in free_pts) for a in arrows)

    for lab in _size_labels(page, ext):
        for idx, free in lines:
            ends = [p for p in free if _dist_to_rect(lab["box"], *p) <= LEADER_END_LABEL_PT]
            if not ends:
                continue
            lb = lab["box"]
            doubt = any(
                not (lb[0] - 0.5 <= m[0] and m[2] <= lb[2] + 0.5 and lb[1] - 0.5 <= m[1] and m[3] <= lb[3] + 0.5)
                and (math.hypot(max(lb[0] - m[2], 0, m[0] - lb[2]), max(lb[1] - m[3], 0, m[1] - lb[3]))
                     <= MULTIPLIER_NEAR_PT
                     or any(_seg_rect_dist(*segs[i], m) <= MULTIPLIER_NEAR_PT for i in idx))
                for m in mults)
            for p in free:
                if p in ends or any(math.dist(p, q) <= 2 for q in ends):
                    continue
                ar = [a for a in arrows if min(math.dist(b, p) for b in a["base"]) <= 2.5
                      or math.dist(a["mid"], p) <= 3.5]
                if not ar:
                    continue
                arrow = min(ar, key=lambda a: math.dist(a["mid"], p))
                apex = arrow["apex"]
                if math.dist(apex, p) > ARROW_APEX_END_PT or not _points_away(segs, idx, p, arrow):
                    continue
                hit = [i for i, e in enumerate(posts) if _dist_to_rect(e["rect"], *apex) <= ARROW_APEX_POST_PT]
                if len(hit) != 1:
                    continue
                decoy = [j for j, e in enumerate(posts) if j != hit[0]
                         and _dist_to_rect(e["rect"], *apex) <= DECOY_NEAR_TIP_PT and not landed(j)]
                claims[hit[0]].append(None if (doubt or decoy) else lab["text"])
    return {i: c[0] for i, c in claims.items() if None not in c and len(set(c)) == 1}


def _points_away(segs, idx, p, arrow):
    """The arrowhead at leader end `p` points away along the leader: the
    direction of the stroke that ends at p agrees with base-midpoint -> apex."""
    ad = (arrow["apex"][0] - arrow["mid"][0], arrow["apex"][1] - arrow["mid"][1])
    na = math.hypot(*ad)
    if na == 0:
        return False
    for i in idx:
        a, b = segs[i]
        for e, o in ((a, b), (b, a)):
            if math.dist(e, p) <= 1e-6:
                ld = (e[0] - o[0], e[1] - o[1])
                nl = math.hypot(*ld)
                if nl and (ld[0] * ad[0] + ld[1] * ad[1]) / (nl * na) >= ARROW_AXIS_COS:
                    return True
    return False


def _joist_symbols(page, ext):
    """Span symbols: two hooks (an axis stroke + a ~43deg stroke) on one
    line, joined by its dashes. [{"a", "b", "orient", "layer"}]."""
    hooks = []
    for d in page.drawings:
        if not _is_beam_layer(d["layer"], xref_only=False) or "|" in d["layer"]:
            continue
        its = [it for it in d["items"] if it[0] == "l"]
        if len(its) != 2:
            continue
        x0, y0, x1, y1 = d["rect"]
        if ext and not _inside(ext, (x0 + x1) / 2, (y0 + y1) / 2, 10):
            continue
        ax = [it for it in its if abs(it[1][0] - it[2][0]) <= AXIS_TOL_PT or abs(it[1][1] - it[2][1]) <= AXIS_TOL_PT]
        dg = [it for it in its if it not in ax]
        if len(ax) != 1 or len(dg) != 1:
            continue
        (p, q) = ax[0][1], ax[0][2]
        orient = "v" if abs(p[0] - q[0]) <= AXIS_TOL_PT else "h"
        # the hook's tip: the axis stroke's end the diagonal meets (a half
        # arrowhead); its other end runs on toward the symbol's middle
        tip = min((p, q), key=lambda e: min(math.dist(e, dg[0][1]), math.dist(e, dg[0][2])))
        inner = q if tip is p else p
        hooks.append({"orient": orient, "c": p[0] if orient == "v" else p[1], "tip": tip,
                      "inner": inner, "layer": d["layer"]})
    out, used = [], set()
    for i, h in enumerate(hooks):
        if i in used:
            continue
        for j, g in enumerate(hooks):
            if j <= i or j in used or g["orient"] != h["orient"] or abs(g["c"] - h["c"]) > 0.5:
                continue
            k = 1 if h["orient"] == "v" else 0
            if math.dist(h["tip"], g["tip"]) > 200:   # one bay; never 2 symbols chained
                continue
            # the two hooks face each other: the tips are the symbol's ends
            if abs(h["tip"][k] - g["tip"][k]) < abs(h["inner"][k] - g["inner"][k]):
                continue
            used |= {i, j}
            out.append({"a": h["tip"], "b": g["tip"], "orient": h["orient"], "layer": h["layer"]})
            break
    return out


def _ray_bay(mid, supports, ext):
    """The rectangle between the nearest supports left/right/up/down of
    `mid`. None when a side meets nothing inside the plan."""
    x, y = mid
    left = [r[2] for r in supports if r[2] <= x and r[1] <= y <= r[3]]
    right = [r[0] for r in supports if r[0] >= x and r[1] <= y <= r[3]]
    up = [r[3] for r in supports if r[3] <= y and r[0] <= x <= r[2]]
    down = [r[1] for r in supports if r[1] >= y and r[0] <= x <= r[2]]
    if not (left and right and up and down):
        return None
    return (max(left), max(up), min(right), min(down))


def read_elements(page, ppi: Optional[float] = None) -> Dict[str, Any]:
    """Every structural element on one framing plan, in ITS display space.
    `page` is a lib.plan_page.PlanPage; `ppi` the sheet's proven pt per real
    inch, for the sizes said (a 1/4" sheet is assumed without one). Returns {"elements": [...],
    "unassigned_tags": [...], "evidence": {...}} - an element is
    {"element", "polygon", "tag", "attrs", "evidence"}."""
    ext = plan_extent(page)
    inches = lambda pt: pt / ppi if ppi else PS.inches(pt)          # noqa: E731
    words = list(page.directed_words)
    els: List[dict] = []
    hatch = [(it[1][0], it[1][1], it[2][0], it[2][1]) for d in page.drawings
             if _is_hatch_layer(d["layer"]) and not _architects_layer(d["layer"]) for it in d["items"] if it[0] == "l"]
    # ── walls: closed outlines; else dashed (drawn below) bands ─────────
    walls = []
    from lib import plan_structural_concrete as SC
    ppi_ = ppi or SC.sheet_pt_per_in(page) or PS.PT_PER_INCH
    outlines = _closed_walls(page.drawings, lambda d: _is_wall_layer(d["layer"]), ext, ppi_)
    of = [k for k, (_box, legs, _L) in enumerate(outlines) for _q in legs]
    drawn: Dict[int, List[dict]] = defaultdict(list)
    for w in _own_hatch([(*q, L) for _box, legs, L in outlines for q in legs], hatch, ppi_):
        kind, n = _hatch_kind(w["rect"], w["strokes"])
        if kind is None and _architects_layer(w["layer"]):
            continue
        drawn[of[w["of"]]].append(dict(w, kind=kind, n=n))
    for k, got in sorted(drawn.items()):
        # the pieces of one straight outline are members of their own; the limbs of one L or U are one wall. Each limb is drawn its own way: the
        # wall they make is braced where one of them is, and bearing only when all are
        for ws in ([got] if len(outlines[k][1]) > 1 else [[w] for w in got]):
            kinds = {w["kind"] for w in ws}
            rs = [w["rect"] for w in ws]
            walls.append({"rect": (min(q[0] for q in rs), min(q[1] for q in rs), max(q[2] for q in rs), max(q[3] for q in rs)),
                          "legs": rs, "kinds": [w["kind"] for w in ws], "from_hatch": [w["from_hatch"] for w in ws], "layer": outlines[k][2],
                          "kind": "braced_frame" if "braced_frame" in kinds else kinds.pop() if len(kinds) == 1 else None,
                          "hatch": sum(w["n"] for w in ws),
                          "drawn_as": "below" if "BELOW" in _bare(outlines[k][2]) else "at_level"})
    dashed = [s for s in _axis_segments(page.drawings, lambda d: _is_wall_layer(d["layer"])
                                        and "BELOW" in _bare(d["layer"]))
              if not ext or _inside(ext, (s[2] + s[3]) / 2 if s[0] == "h" else s[1],
                                    s[1] if s[0] == "h" else (s[2] + s[3]) / 2, 30)]
    for x0, y0, x1, y1, o in bands(dashed, DASH_GAP_PT, 3.0, 15.0):
        if any(_inside(q, (x0 + x1) / 2, (y0 + y1) / 2) for w in walls for q in w.get("legs") or [w["rect"]]):
            continue
        walls.append({"rect": (x0, y0, x1, y1), "layer": dashed[0][4], "kind": None, "hatch": 0,
                      "drawn_as": "below"})
    # ── SW tags -> the nearest wall beside them ─────────────────────────
    # ONE TAG, ONE FRAME: a wall two tags reach is refused for both (the
    # roof plan draws the A-line walls below as one dashed run, and SW 4 and
    # SW 6 both sit beside it - where one ends is not drawn)
    tags = sw_tags(words, ext)
    theirs = {w["layer"] for w in walls if w["kind"]}      # a layer that holds a braced or a bearing wall is the engineer's, whatever its name
    unassigned = []
    claims: Dict[int, list] = defaultdict(list)
    for t, x, y in tags:
        cands = sorted(((min(_dist_to_rect(q, x, y) for q in w.get("legs") or [w["rect"]]), k) for k, w in enumerate(walls)))
        cands = [(d, k) for d, k in cands if d <= TAG_REACH_PT
                 and (walls[k]["kind"] in ("braced_frame", None))]
        # the architect's plan seen through under the structure is not the structure: a mark goes to it never. A plain outline takes one only
        # on a layer shown to be the engineer's
        cands = [(d, k) for d, k in cands if walls[k]["kind"] == "braced_frame" or walls[k]["layer"] in theirs or _ENGINEER_LAYER.search(_bare(walls[k]["layer"]))]
        # the wall drawn braced is the one a mark beside it means
        cands.sort(key=lambda c: (walls[c[1]]["kind"] != "braced_frame", c[0]))
        if not cands:
            unassigned.append({"tag": t, "x": x, "y": y, "why": "no braced frame within "
                                                                 f"{TAG_REACH_PT:.0f}pt"})
            continue
        claims[cands[0][1]].append((t, x, y))
    for k, got in claims.items():
        if len({t for t, *_ in got}) > 1:
            for t, x, y in got:
                unassigned.append({"tag": t, "x": x, "y": y, "why": "one wall, tags "
                                   + " and ".join(sorted({g[0] for g in got}))
                                   + ": where one ends is not drawn"})
            continue
        t, x, y = got[0]
        walls[k]["tag"], walls[k]["tag_xy"] = t, (x, y)
    for w in walls:
        legs = w.get("legs") or [w["rect"]]
        for k, r in enumerate(legs):
            drawn = (w.get("kinds") or [w["kind"]])[k]
            element = "shear_wall" if w.get("tag") else drawn if drawn in ("braced_frame", "bearing_wall") else "wall"
            els.append({"element": element, "polygon": _rect_poly(*r), "tag": w.get("tag"),
                        "attrs": {"system": "cfs_braced_frame" if drawn == "braced_frame" else drawn,
                                  "drawn_as": w["drawn_as"], **({"ends": "its hatch"} if (w.get("from_hatch") or [False] * len(legs))[k] else {}),
                                  "length_in": round(inches(max(r[2] - r[0], r[3] - r[1])), 1),
                                  "thickness_in": round(inches(min(r[2] - r[0], r[3] - r[1])), 1),
                                  **({"leg": k + 1, "legs": len(legs)} if len(legs) > 1 else {})},
                        "evidence": {"layer": w["layer"], "hatch_strokes": w["hatch"],
                                     "label_xy": list(w["tag_xy"]) if w.get("tag") else None}})
    # ── posts, sized by leader ──────────────────────────────────────────
    hatch_or_wall = lambda L: _is_hatch_layer(L) or _is_wall_layer(L) or "GRID" in _bare(L) \
        or "DIMENSION" in _bare(L) or "STAIR" in _bare(L)          # noqa: E731
    posts = _posts(page, ext, hatch_or_wall)
    sized = _traced_post_sizes(page, ext, posts, lambda L: "TEXT" in _bare(L) and "|" not in L)
    for k, p in enumerate(posts):
        r = p["rect"]
        els.append({"element": "post", "polygon": _rect_poly(*r), "tag": None,
                    "attrs": {"size": sized.get(k), "size_from": "leader" if k in sized else None},
                    "evidence": {"layer": p["layer"]}})
    # ── beams and headers ───────────────────────────────────────────────
    legend = legend_entries(words)
    beam_default = next((e["text"] for e in legend if "BEAM" in e["text"].upper()), None)
    bsegs = _axis_segments(page.drawings, lambda d: _is_beam_layer(d["layer"]))
    if ext:
        bsegs = [s for s in bsegs if _inside(ext, (s[2] + s[3]) / 2 if s[0] == "h" else s[1],
                                             s[1] if s[0] == "h" else (s[2] + s[3]) / 2, 30)]
    beams = bands(bsegs, DASH_GAP_PT, 3.0, 12.0)
    for x0, y0, x1, y1, o in beams:
        r = (x0, y0, x1, y1)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        # a HEADER lies along a wall, inside it end to end; a beam that only
        # ends in a wall bears on it
        host = next((w for w in walls if any(_inside(q, x0, y0, 0.5) and _inside(q, x1, y1, 0.5)
                                             for q in w.get("legs") or [w["rect"]])), None)
        near = [t for t, *_ in _words_near_line(words, r, o, 14.0) if _BEAM_SIZE.match(t)]
        size = near[0] if near else None
        els.append({"element": "header" if host else "beam", "polygon": _rect_poly(*r), "tag": None,
                    "attrs": {"size": size, "size_from": "label" if size else
                              ("legend U.O.N." if beam_default else None),
                              "default": beam_default, "orient": o,
                              "length_in": round(inches(max(x1 - x0, y1 - y0)), 1)},
                    "evidence": {"layer": bsegs[0][4] if bsegs else None}})
    # ── joists: span symbols, the legend's mark, the bay they span ──────
    supports = [q for w in walls for q in w.get("legs") or [w["rect"]]] + [b[:4] for b in beams]
    for s in _joist_symbols(page, ext):
        (ax, ay), (bx, by) = s["a"], s["b"]
        mid = ((ax + bx) / 2, (ay + by) / 2)
        mark = None
        for t, x, y, *_r in words:
            if len(t) <= 2 and math.dist((x, y), mid) < 30 and (
                    (s["orient"] == "v" and abs(x - ax) < 12) or (s["orient"] == "h" and abs(y - ay) < 12)):
                mark = t
                break
        spec = next((e for e in legend if mark and e["mark"] == mark), None)
        spec_txt = spec["text"] if spec else None
        m = re.search(r"(\d+J\d+(?:\([^)]*\))?)", spec_txt or "")
        sp = re.search(r"@\s*(\d+)\"?\s*O\.C\.", spec_txt or "")
        bay = _ray_bay(mid, supports, ext)
        poly = _rect_poly(*bay) if bay else [[ax, ay], [bx, by]]
        els.append({"element": "joist_bay" if bay else "joist_span",
                    "polygon": poly, "tag": mark,
                    "attrs": {"direction": "vertical" if s["orient"] == "v" else "horizontal",
                              "span_line": [list(s["a"]), list(s["b"])],
                              "size": m.group(1) if m else None,
                              "spacing_in": int(sp.group(1)) if sp else None,
                              "legend": spec_txt},
                    "evidence": {"layer": s["layer"], "bay": "supports either side" if bay else
                                 "no support found on every side: the span line only"}})
    return {"elements": els, "unassigned_tags": unassigned,
            "evidence": {"plan_extent": ext, "legend": legend}}


_STUD_MARK = re.compile(r"^(?:\(\d+\))?\d{1,4}(?:J|SW|S|T|U)\d{2,3}(?:-\d+)?$")
_STUD_WORD = re.compile(r"^(?:STUDS?|JOISTS?)[.,;:]?$")
_BAR_MARK = re.compile(r"(?:^\(?\d+\)?-?#\d+)|(?:#\d+@)|(?:^#\d+[TB](?:&[TB])?$)")


def sheet_material(page) -> Optional[str]:
    """What this framing plan's own printed marks say it is framed in: stud and joist marks (6J16, 10SW10, 600S162-54) are STEEL_STUDS, bar marks
    (#5@12, 4-#5) CONCRETE, both or neither None. A layer's name does not say: one office draws its steel stud walls on its "concrete wall" layer."""
    words = [str(w[0]).upper() for w in (getattr(page, "words", None) or getattr(page, "directed_words", None) or [])]
    studs = sum(bool(_STUD_MARK.match(w)) for w in words) >= 2 or sum(bool(_STUD_WORD.match(w)) for w in words) >= 3
    bars = sum(bool(_BAR_MARK.search(w)) for w in words) >= 3
    return None if studs == bars else STEEL_STUDS if studs else CONCRETE


def read_structure(page, said: Any = None, ppi: Optional[float] = None, beams: Any = None) -> Dict[str, Any]:
    """The elements of one framing plan: the layered reader (`read_elements`, cold-formed
    framing) when the drawing names layers, else the geometry reader for a concrete frame
    (lib.plan_structural_concrete) - a sheet with no layer names offers `read_elements` nothing
    to select by. A layered sheet is read as concrete when its own marks say so (`sheet_material`; `said`: what the
    other framing plans of the set say, for a sheet that prints none), or when it shows no stud framing and does draw
    textured concrete columns. Layers alone never say either."""
    from lib import plan_structural_concrete as SC
    if not any(d.get("layer") for d in page.drawings):
        return SC.read_concrete(page, of_set=beams)
    m = sheet_material(page) or (said() if callable(said) else said)
    if m == CONCRETE:
        return SC.read_concrete(page, of_set=beams)
    got = read_elements(page, ppi)
    if m == STEEL_STUDS:
        for e in got["elements"]:
            e["evidence"] = dict(e.get("evidence") or {}, framing=STEEL_STUDS)
    elif material_of(got["elements"]) is None and any(d.get("colour") for d in page.drawings):
        other = SC.read_concrete(page, by_layer=False, of_set=beams)
        if sum(e["element"] in ("column", "shear_wall") for e in other["elements"]) >= CONCRETE_MEMBERS_MIN:
            return other
    # what else is surely drawn as something solid, on a layer this reader does not go by. (A joist bay is a floor, no thing.)
    # A framing wall is no concrete: an empty outline counts only where it joins a shape with a fill
    named = [e["polygon"] for e in got["elements"] if not e["element"].startswith("joist")]
    got["ink_areas"] = plan_unread.areas(page, SC.sheet_pt_per_in(page), named, [])
    return got


#: a layered sheet is read as concrete on its texture alone only with this many textured columns and walls
CONCRETE_MEMBERS_MIN = 3
CONCRETE, STEEL_STUDS = "concrete", "steel studs"
#: a stud wall is this thin at most and this long at least (in): a hatched 12x24 is a column
STUD_WALL_IN = (9.0, 36.0)


def material_of(rows: Iterable[dict]) -> Optional[str]:
    """What the drawings show the columns and walls to be made of, from the members read: CONCRETE when one was read as concrete,
    STEEL_STUDS only on positive evidence (a thin wall drawn braced or with studs, a joist or stud size), None when neither shows."""
    rows = list(rows)
    if any((r.get("attrs") or {}).get("material") == CONCRETE for r in rows):
        return CONCRETE
    for r in rows:
        at = r.get("attrs") or {}
        studs_said = re.match(r"(?i)steel[ _]?stud|cfs|cold", str(at.get("material") or ""))
        if studs_said or (r.get("evidence") or {}).get("framing") == STEEL_STUDS:
            return STEEL_STUDS
        thin = (at.get("thickness_in") or 0) <= STUD_WALL_IN[0] and (at.get("length_in") or 1e9) >= STUD_WALL_IN[1]
        if (r.get("element") in ("braced_frame", "bearing_wall") or at.get("system") in ("cfs_braced_frame", "bearing_wall")) and thin or at.get("schedule"):
            return STEEL_STUDS
        if r.get("element") in ("post", "beam", "header", "joist_bay", "joist_span") and re.match(r"^\d+(?:J|SW|S)\d+", str(at.get("size") or "")):
            return STEEL_STUDS
    return None


def hold_down_zones(elements: List[dict], spec: Optional[List[dict]] = None) -> List[dict]:
    """One zone per END of every shear wall: the post drawn there (inside or
    touching the wall's end), else the wall's end square (its thickness by
    its thickness). Hold-downs are not drawn on the plans, so there is a zone
    only where the set's own hold-down note (`spec`) calls for them: none is
    assumed for a set that prints none."""
    if not spec:
        return []
    posts = [e for e in elements if e["element"] == "post"]
    out = []
    for w in elements:
        if w["element"] != "shear_wall" or (w.get("attrs") or {}).get("material") == "concrete":
            continue              # a concrete wall has no CFS hold-down: none is made up for it
        if (w.get("attrs") or {}).get("legs"):
            continue              # walls joined round a shaft in one outline: which ends hold an end member is not drawn
        x0, y0, x1, y1 = _bbox(w["polygon"])
        vertical = (y1 - y0) > (x1 - x0)
        t = min(x1 - x0, y1 - y0)
        ends = ([(x0, y0, x1, y0 + t), (x0, y1 - t, x1, y1)] if vertical
                else [(x0, y0, x0 + t, y1), (x1 - t, y0, x1, y1)])
        for k, e in enumerate(ends):
            ex, ey = (e[0] + e[2]) / 2, (e[1] + e[3]) / 2
            p = min(posts, key=lambda p: math.dist(((_bbox(p["polygon"])[0] + _bbox(p["polygon"])[2]) / 2,
                                                    (_bbox(p["polygon"])[1] + _bbox(p["polygon"])[3]) / 2),
                                                   (ex, ey)), default=None)
            use_post = p is not None and _dist_to_rect(_bbox(p["polygon"]), ex, ey) <= t
            poly = p["polygon"] if use_post else _rect_poly(*e)
            out.append({"element": "hold_down", "polygon": poly, "tag": w["tag"],
                        "attrs": {"end": ("top" if k == 0 else "bottom") if vertical else
                                  ("left" if k == 0 else "right"),
                                  "zone_from": "post at the end member" if use_post else "wall end square",
                                  "spec": spec or None},
                        "evidence": {"of": w["tag"], "rule": "a hold-down at each end member of the wall; check the set's hold-down detail"}})
    return out


# ══════════════════════════════════════════════════════════════════════════
# 4. The shear wall schedule (a ruled table) and the hold-down notes
# ══════════════════════════════════════════════════════════════════════════

def read_shear_wall_schedule(page) -> Dict[str, Any]:
    """{"rows": {(level, "SW n"): {field: text}}, "evidence"} from a ruled
    table headed FLOOR | SHEAR WALL n (END MEMBERS, STUDS, TOP AND BOTTOM
    MEMBERS, DIAGONALS). A merged cell (no rule between rows in its column)
    applies to every row it spans - the drawn rules decide, not the text."""
    words = list(page.directed_words)
    floor = next(((x, y) for t, x, y, *_r in words if t.upper() == "FLOOR"
                  and any(z[0].upper() == "SHEAR" and abs(z[2] - y) < 40 and z[1] > x for z in words)), None)
    if not floor:
        return {"rows": {}, "evidence": "no FLOOR | SHEAR WALL table"}
    H, V = [], []
    for d in page.drawings:
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            if abs(y1 - y2) <= AXIS_TOL_PT and abs(x2 - x1) > 5:
                H.append((y1, min(x1, x2), max(x1, x2)))
            elif abs(x1 - x2) <= AXIS_TOL_PT and abs(y2 - y1) > 5:
                V.append((x1, min(y1, y2), max(y1, y2)))
    fx, fy = floor
    # the table: vertical rules that cross the FLOOR header's row
    xs = sorted({round(x, 1) for x, lo, hi in V if lo - 2 <= fy <= hi + 2})
    left = max((x for x in xs if x < fx), default=None)
    if left is None:
        return {"rows": {}, "evidence": "no rule left of FLOOR"}
    top = min(lo for x, lo, hi in V if round(x, 1) == left)
    bottom = max(hi for x, lo, hi in V if round(x, 1) == left)
    # the table's own rules end where it ends; a title block's run on
    cols = sorted({round(x, 1) for x, lo, hi in V if x >= left - 0.1
                   and lo >= top - 2 and hi <= bottom + 2 and lo - 2 <= fy <= hi + 2})
    inside = lambda t: cols[0] - 1 <= t[1] <= cols[-1] + 1 and top - 1 <= t[2] <= bottom + 1  # noqa: E731
    tw = [w for w in words if inside(w)]

    def bands_at(xc):
        ys = sorted({round(y, 1) for y, lo, hi in H if lo - 1 <= xc <= hi + 1 and top - 1 <= y <= bottom + 1})
        return list(zip(ys, ys[1:]))

    def col_of(x):
        for i, (a, b) in enumerate(zip(cols, cols[1:])):
            if a <= x <= b:
                return i
        return None

    def cell_text(ci, band):
        a, b = cols[ci], cols[ci + 1]
        got = [w for w in tw if a <= w[1] <= b and band[0] <= w[2] <= band[1]]
        got.sort(key=lambda w: (round(w[2]), w[1]))
        return " ".join(w[0] for w in got)

    # row labels: column 0's bands below the header
    head = [z for z in tw if z[0].upper() == "SHEAR" and col_of(z[1]) is not None]
    # a group header spans its sub-columns: each sub-column takes the group to its left
    group_x = sorted(((z[1], f"SW {tw[tw.index(z) + 2][0]}") for z in head
                      if tw.index(z) + 2 < len(tw) and tw[tw.index(z) + 1][0].upper() == "WALL"
                      and re.fullmatch(r"\d+", tw[tw.index(z) + 2][0])))
    fields = {}
    rows_by_level = {}
    for band in bands_at((cols[0] + cols[1]) / 2):
        txt = cell_text(0, band)
        lv = title_level(txt) or (txt.upper() if txt.upper() in ("ROOF", "BULKHEAD", "MEZZANINE") else None)
        if lv:
            rows_by_level[lv] = band
    out: Dict[Tuple[str, str], Dict[str, str]] = defaultdict(dict)
    first_row = min((b[0] for b in rows_by_level.values()), default=None)
    for ci in range(1, len(cols) - 1):
        cx = (cols[ci] + cols[ci + 1]) / 2
        if not group_x or first_row is None:
            continue
        # a group header ("SHEAR WALL n") is centred over its sub-columns
        grp = min(group_x, key=lambda g: abs(g[0] - cx))[1]
        cb = bands_at(cx)
        hb = next((b for b in cb if abs(b[1] - first_row) <= 1.0), None)
        sub = cell_text(ci, hb) if hb else ""
        fields[ci] = sub
        for lv, (ry0, ry1) in rows_by_level.items():
            rc = (ry0 + ry1) / 2
            b = next((b for b in cb if b[0] <= rc <= b[1]), None)
            if b is None:
                continue
            t = cell_text(ci, b)
            if t:
                out[(lv, grp)][sub] = t
    return {"rows": dict(out), "evidence": {"columns": len(cols) - 1, "levels": list(rows_by_level),
                                            "walls": sorted({g for _x, g in group_x}),
                                            "fields": sorted(set(fields.values()))}}


def read_hold_down_notes(page) -> List[dict]:
    """The hold-down callouts a detail sheet prints: [{"text", "detail", "x",
    "y"}] - the whole callout block (the lines run on 11pt apart) around a
    line holding HOLD DOWN / HOLDOWN, and the detail title nearest below it
    ("DETAIL A"). S-302: "SIMPSON TENSION TIE S/HD8S HOLDOWN AT EACH END
    MEMBER" (detail B, at the footing) and "SIMPSON STORNGTIE SHDU 11
    TENSIONS HOLD DOWN TYP. CONNECT TO EACH STUD IN END MEMBER" (detail A,
    at a floor)."""
    w = list(page.directed_words)
    out = []
    for i, (t, x, y, *_r) in enumerate(w):
        if not (t.upper() in ("HOLDOWN", "HOLD-DOWN") or (t.upper() == "HOLD" and i + 1 < len(w)
                                                          and w[i + 1][0].upper().startswith("DOWN"))):
            continue
        near = [z for z in w if abs(z[1] - x) < 120]
        ys = sorted({round(z[2], 1) for z in near})
        block = [round(y, 1)]
        for step in (-1, 1):
            cur = round(y, 1)
            for _ in range(3):
                nxt = [v for v in ys if 0 < (v - cur) * step <= 13.0]
                if not nxt:
                    break
                cur = min(nxt, key=lambda v: abs(v - cur))
                block.append(cur)
        lines = []
        for v in sorted(block):
            lines += sorted((z for z in near if abs(z[2] - v) < 1.0), key=lambda z: z[1])
        det = [(z[2] - y, w[k + 1][0]) for k, z in enumerate(w[:-1]) if z[0].upper() == "DETAIL"
               and 0 < z[2] - y < 700 and abs(z[1] - x) < 400 and re.fullmatch(r"[A-Z]", w[k + 1][0])]
        out.append({"text": " ".join(z[0] for z in lines),
                    "detail": f"DETAIL {min(det)[1]}" if det else None, "x": x, "y": y})
    return out


# ══════════════════════════════════════════════════════════════════════════
# 5. A track: pair, register, read, move into the A frame, rows
# ══════════════════════════════════════════════════════════════════════════

#: S-301's END MEMBERS cell, as a designation: "(2) 6J14", "(3) 6J10"; a dash is no designation
_END_MEMBERS = re.compile(r"^\(\d+\)\s*\d+J\d+$")
END_POST_TOUCH_PT = 0.8    # a post touches its frame within this
END_POST_AT_END_PT = 1.0   # ... and is at the frame's END when its edge is this near the frame's end
TAG_MARGIN_PT = 3.0       # the printed tag is nearer its frame than the next frame by this much


def _end_post_frames(post_rect, frames):
    """[(frame, 'end' | 'mid-wall')] for every shear wall the post touches."""
    out = []
    for w in frames:
        wr = _bbox(w["polygon"])
        if _rect_gap(post_rect, wr) > END_POST_TOUCH_PT:
            continue
        if (wr[2] - wr[0]) > (wr[3] - wr[1]):
            lo, hi, p0, p1 = wr[0], wr[2], post_rect[0], post_rect[2]
        else:
            lo, hi, p0, p1 = wr[1], wr[3], post_rect[1], post_rect[3]
        out.append((w, "end" if (abs(p0 - lo) <= END_POST_AT_END_PT or abs(p1 - hi) <= END_POST_AT_END_PT)
                    else "mid-wall"))
    return out


def _rect_gap(a, b):
    return math.hypot(max(a[0] - b[2], 0, b[0] - a[2]), max(a[1] - b[3], 0, b[1] - a[3]))


def _tag_is_unambiguous(wall, frames):
    """The wall's printed SW tag stands nearer its own frame than any other
    frame by TAG_MARGIN_PT. A wall with no recorded tag position (a stub) is
    not second-guessed."""
    xy = (wall.get("evidence") or {}).get("label_xy")
    if not xy:
        return True
    mine = _dist_to_rect(_bbox(wall["polygon"]), *xy)
    nearest_other = min((_dist_to_rect(_bbox(o["polygon"]), *xy) for o in frames if o is not wall), default=None)
    return nearest_other is None or nearest_other - mine >= TAG_MARGIN_PT


def size_posts_from_schedule(els: List[dict]) -> None:
    """LEGEND 7: "BUILT UP POST, SEE SHEAR WALL SCHEDULE FOR SIZE, U.O.N. ON
    PLAN" - a post with no label of its own, standing in a shear wall, is
    that wall's scheduled END MEMBERS at this level. ONLY an END post of a
    frame: a post that touches the frame mid-wall (SW 3 has one inside each
    frame), or touches the ends of two frames, names no end member. The
    frame's SW tag must stand nearer its frame than any other (3pt), and the
    schedule must print ONE END MEMBERS cell holding a designation (S-301
    prints a dash for SW 1 and SW 2 at the ROOF): else the post is `unknown`,
    never a guess (membersize_rev2/REPORT.md: 72 bound, 12 refused). In place."""
    frames = [w for w in els if w["element"] == "shear_wall"]
    for e in els:
        if e["element"] != "post":
            continue
        cx = sum(x for x, _ in e["polygon"]) / len(e["polygon"])
        cy = sum(y for _, y in e["polygon"]) / len(e["polygon"])
        host = next((w for w in els if w["element"] == "shear_wall"
                     and _inside(_bbox(w["polygon"]), cx, cy, 0.5)), None)
        e["attrs"]["in_shear_wall"] = host["tag"] if host else None
        if e["attrs"].get("size") or not host:
            continue
        touching = _end_post_frames(_bbox(e["polygon"]), frames)
        ends = [w for w, k in touching if k == "end"]
        if len({w["tag"] for w in ends}) != 1 or not _tag_is_unambiguous(ends[0], frames):
            continue
        sched = ends[0]["attrs"].get("schedule") or {}
        cells = [v for k, v in sched.items() if k.upper().startswith("END")]
        if len(cells) == 1 and isinstance(cells[0], str) and _END_MEMBERS.match(cells[0].strip()):
            e["attrs"].update(size=cells[0], size_from=f"shear wall schedule, {ends[0]['tag']} end members")


def to_arch(polygon, registration) -> Optional[List[List[float]]]:
    """S display pt -> A display pt (A = ratio * turn(S) - d; for the common
    one-scale pair that is S - d), or None when the registration is not usable."""
    if not registration or not registration.get("usable"):
        return None
    return [[round(v, 2) for v in AL.to_arch_point(x, y, registration)] for x, y in polygon]


def _page_ref(p: dict) -> dict:
    return {k: p.get(k) for k in ("page_id", "file_id", "file_name", "page_number",
                                  "sheet_number", "sheet_title", "file_hash")}


def _is_shear_wall_schedule(p: dict) -> bool:
    title = str(p.get("sheet_title") or "").upper()
    return _K.is_discipline(p, "S") and "SHEAR WALL" in title and "SCHEDULE" in title


def takes_sheet(p: dict) -> bool:
    """A sheet run_track may open: the shear wall schedule, or a plan of either
    side pair_by_level may pair, whichever series the set numbers its plans in."""
    return _is_shear_wall_schedule(p) or bool(
        _K.plan_number(p.get("sheet_number")) and title_levels(p.get("sheet_title"))
        and (_K.is_discipline(p, "S") or _K.is_discipline(p, "A")))


def _floor_gets(e: dict, floor: str, levels: Sequence[str], typical: bool) -> bool:
    """Whether this member's row is written for this level of a plan. A plan that shows several levels (a typical set, or a compound
    "ROOF & BULKHEAD") draws its solid members on each, but a member it draws as stopping UNDER the slab belongs to the LOWEST level
    only (typical or not): it is corroborated against the floor beneath that one, and the levels above have their own solid floor beneath."""
    if len(levels) < 2 or (e.get("attrs") or {}).get("drawn_as") != "below":
        return True
    ranks = [(_level_rank(lv), lv) for lv in levels if _level_rank(lv) is not None]
    return floor == (min(ranks)[1] if ranks else sorted(levels)[0])


def _level_rank(level: str) -> Optional[int]:
    m = re.match(r"^FLOOR_(\d+)$", str(level))
    if m:
        return int(m.group(1))
    return {"ROOF": 10 ** 6, "BULKHEAD": 10 ** 6 + 1}.get(str(level))


#: a member drawn as stopping under a slab is kept only when the floor beneath draws it solid
#: with this much of its footprint in common (S sheets share one frame, so no registration)
BELOW_IOU_MIN = 0.6


def _iou(pa, pb, step: float = 0.5) -> float:
    lo = np.minimum(np.min(pa, axis=0), np.min(pb, axis=0))
    hi = np.maximum(np.max(pa, axis=0), np.max(pb, axis=0))
    nx = max(int((hi[0] - lo[0]) / step), 2)
    ny = max(int((hi[1] - lo[1]) / step), 2)
    if nx * ny > 400000:
        step = math.sqrt((hi[0] - lo[0]) * (hi[1] - lo[1]) / 400000.0)
        nx, ny = max(int((hi[0] - lo[0]) / step), 2), max(int((hi[1] - lo[1]) / step), 2)
    gx, gy = np.meshgrid(np.linspace(lo[0], hi[0], nx), np.linspace(lo[1], hi[1], ny))
    pts = np.stack([gx.ravel(), gy.ravel()], 1)
    from lib import plan_structural_concrete as SC
    ia = SC.inside([tuple(q) for q in pa], pts)
    ib = SC.inside([tuple(q) for q in pb], pts)
    u = int((ia | ib).sum())
    return float((ia & ib).sum()) / u if u else 0.0


def _corroborate_below(staged: List[tuple], drawn_for: Optional[Sequence[Sequence[str]]] = None) -> None:
    """(Only the concrete reader's rows: the layered reader's `below` walls are its own business.)
    A concrete member drawn DASHED (it stops under this slab) is real only when the floor
    beneath draws the same member solid. Without a floor beneath (the first floor's slab on
    grade) or without a match it is dropped and counted in the pair's `skipped`, never stored:
    a hatched dashed body along a property line is not proof of a wall.
    `drawn_for`: for each pair, every floor its structural sheet is read for (a typical sheet stands on several plans)."""
    by_rank: Dict[int, tuple] = {}
    for item in staged:
        for lv in item[4]:
            r = _level_rank(lv)
            if r is not None:
                by_rank[r] = item
    ranks = sorted(by_rank)
    for n, item in enumerate(staged):
        got = item[7]
        below = {id(e) for e in got["elements"]
                 if (e.get("attrs") or {}).get("material") == "concrete"
                 and (e.get("attrs") or {}).get("drawn_as") == "below"}
        if not below:
            continue
        mine = min((r for r in (_level_rank(lv) for lv in (drawn_for[n] if drawn_for else item[4])) if r is not None), default=None)
        beneath = None
        if mine is not None:
            lower = [r for r in ranks if r < mine]
            if lower:
                beneath = by_rank[max(lower)]
        keep, skipped = [], list(got.get("skipped") or [])
        _ppi = (got.get("evidence") or {}).get("ppi") or got.get("ppi")
        for e in got["elements"]:
            if id(e) not in below:
                keep.append(e)
                continue
            ok = False
            if beneath is not None:
                for f in beneath[7]["elements"]:
                    if (f["element"] == e["element"] and (f.get("attrs") or {}).get("material") == "concrete"
                            and (f.get("attrs") or {}).get("drawn_as") == "at_level"):
                        if _iou(e["polygon"], f["polygon"]) >= BELOW_IOU_MIN:
                            ok = True
                            break
            if ok:
                e["attrs"] = dict(e["attrs"], corroborated_by=beneath[1].get("sheet_number"))
                keep.append(e)
            else:
                xs = [p[0] for p in e["polygon"]]
                ys = [p[1] for p in e["polygon"]]
                skipped.append({"what": f"{e['element']} drawn as stopping under this slab",
                                "why": ("the floor beneath (%s) does not draw it solid" % beneath[1].get("sheet_number"))
                                if beneath is not None else "there is no floor beneath in this set to draw it solid",
                                "at": [round((min(xs) + max(xs)) / 2, 1), round((min(ys) + max(ys)) / 2, 1)],
                                "box": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)],
                                "size_in": ([round((max(xs) - min(xs)) / _ppi, 1), round((max(ys) - min(ys)) / _ppi, 1)] if _ppi else None)})
        got["elements"][:] = keep
        got["skipped"] = skipped



def _set_material(pairs: Sequence[dict], open_page: Callable[[dict], Any]) -> Optional[str]:
    """What every framing plan of the set that prints marks agrees on; None when they differ or none prints any."""
    got = set()
    for s in {str(pr["s"].get("page_id")): pr["s"] for pr in pairs}.values():
        pg = open_page(s)
        try:
            got.add(sheet_material(pg))
        finally:
            pg.close()
    got.discard(None)
    return got.pop() if len(got) == 1 else None


def run_track(pages: Sequence[dict], open_page: Callable[[dict], Any], *,
              track: Optional[str] = None, borrowed_from: Optional[str] = None,
              tick: Optional[Callable[[int, int], None]] = None) -> Dict[str, Any]:
    """Every structural element of one drawing track, as rows. `pages` are
    the track's index rows (sheet_number, sheet_title, page_id, ...) and
    `open_page(row)` a PlanPage - plan_glyph_pass.run_pass's contract.

    A PAIR IS USABLE when the shared offset rule holds (plan_sheet.
    register_offset) AND the S-only wall check does (`wall_check`).

    `borrowed_from` names the track the S sheets came from when this
    track has none of its own (`run_tracks`): every row then says so.

    THE ENTRY POINT. Nothing in the server calls it yet: it writes nothing,
    and a pass that stores its rows waits for the operator (see the PR)."""
    pairing = pairing_of(pages, _K.drawings_reader(open_page))
    rows: List[dict] = []
    schedule: Dict[Tuple[str, str], dict] = {}
    hold_notes: List[dict] = []
    failures: List[dict] = []
    unread: List[dict] = []
    for p in pages:
        sn = str(p.get("sheet_number") or "")
        if _is_shear_wall_schedule(p):
            try:
                pg = open_page(p)
                try:
                    got = read_shear_wall_schedule(pg)
                    for k, v in got["rows"].items():
                        schedule.setdefault(k, dict(v, _sheet=sn))
                    for h in read_hold_down_notes(pg):
                        hold_notes.append(dict(h, sheet=sn))
                finally:
                    pg.close()
            except Exception as e:
                unread.append({"sheet": sn, "reason": sheet_failed(failures, p, "schedule", e)})
    summary = {"track": track, "offset": pairing["offset"], "pairs": [], "refused": [],
               "schedule_rows": len(schedule), "sheet_failures": failures, "borrowed_from": borrowed_from}
    # refused for what its architectural plan DRAWS: the page list pairs by the titles alone and calls the sheet used, so it is
    # named here (a refusal its titles already give is the page list's to name)
    def which(p):
        return p.get("page_id"), p.get("file_name"), p.get("page_number"), p.get("sheet_number")
    by_title = {which(r["page"]) for r in pairing_of(pages)["refused"]}
    for r in pairing["refused"]:
        summary["refused"].append({"sheet": r["page"].get("sheet_number"), "reason": r["reason"]})
        if which(r["page"]) not in by_title:
            failures.append({"sheet": r["page"].get("sheet_number"), "file_name": r["page"].get("file_name"),
                             "page_number": r["page"].get("page_number"), "step": "framing",
                             "why": f"{r['reason']}: its framing is not counted", "error": None})
    summary["refused"] += unread
    # concrete columns by their schedule mark (None when no sheet prints a column schedule): counted per floor in the summary
    # whether or not the sheet pairs, and put among a paired sheet's elements below
    from lib import plan_columns_by_mark as CM
    # a plan read for its columns and a pair of plans laid on one another take about as long as each other, and are told as one run
    pairs_n, read_n = len(pairing["pairs"]), [0]

    def reading(done: int, total: int) -> None:
        read_n[0] = total
        tick(done, total + pairs_n)
    if tick:
        tick(0, len(_structural_pages(pages)) + pairs_n)
    try:
        columns = CM.read_set(pages, open_page, reading if tick else None)
        if columns:
            summary["columns_by_mark"] = CM.report(columns)
    except FATAL:                                                         # no file, no memory: not this reader's fault
        raise
    except Exception as e:                                                # noqa: BLE001 - recorded, and said by the takeoff
        # the columns alone are lost: the set's walls, beams and posts stand
        log.exception("columns by mark failed on the %s set", track)
        columns = None
        summary["columns_by_mark"] = {"failed": f"{type(e).__name__}: {e}"[:300]}
    staged: List[tuple] = []
    own: Dict[int, dict] = {}            # by its place in `staged`: what a sheet's own drawing said before the walls vouched for a near miss
    # the floors each structural sheet is read for, over every plan it stands on: a member it draws as stopping under its slab is
    # the lowest of THOSE floors', once, and is looked for on the floor beneath them
    drawn_for: Dict[int, List[str]] = defaultdict(list)
    for pr in pairing["pairs"]:
        drawn_for[id(pr["s"])] += pr.get("levels") or [pr["level"]]
    kept: List[Optional[str]] = []

    def said() -> Optional[str]:                 # asked only for a sheet that prints no mark of its own
        if not kept:
            kept.append(_set_material(pairing["pairs"], open_page))
        return kept[0]
    from lib.plan_scheduled_beams import of_pages
    beam_rows = of_pages(pages, open_page)
    _legend: List[Any] = []

    def set_legend():
        if not _legend:
            from lib import plan_wall_legend as WL
            _legend.append(WL.read_settled(pages, open_page))       # as the walls step reads it, or its walls are not these
        return _legend[0]

    for n, pr in enumerate(pairing["pairs"], 1):
        try:
            s, a, lv = pr["s"], pr["a"], pr["level"]
            levels = pr.get("levels") or [lv]
            typical = bool(pr.get("typical"))
            spg, apg = open_page(s), open_page(a)
            if pr.get("a_view"):                     # several drawings on the sheet: the one captioned for this level
                from lib.plan_sheet_roles import MaskedPage
                apg = MaskedPage(apg, *pr["a_view"])
            basis = None
            try:
                ssheet, asheet = PS.load_sheet(spg), PS.load_sheet(apg)
                reg_sheet = ssheet
                if not any(d.get("layer") for d in spg.drawings):
                    # a LAYERLESS S sheet (a concrete frame): register its underlay, and stand the
                    # A plan's dark linework in for a wall layer when the A plan names none
                    from lib import plan_structural_concrete as SC
                    under = SC.underlay_sheet(spg)
                    if under is not None:
                        reg_sheet, basis = under, SC.UNDERLAY_BASIS
                if not len(_arch_wall_points(asheet)):       # an A plan that names no wall layer: its dark lines stand in for one
                    from lib import plan_structural_concrete as SC
                    asheet["ink_pts"] = SC.dark_ink_points(apg)
                # what lib.plan_align reads when the shift-only rule cannot place the pair; the scales only if asked
                for sh, pg, row in ((asheet, apg, a), (ssheet, spg, s)):
                    AL.describe(sh, pg, row)
                rg = dict(register_pair(asheet, reg_sheet, evidence_struct=ssheet))
                own.pop(len(staged), None)

                def scaled_sheet(scaled, under=basis is not None):
                    from lib import plan_structural_concrete as SC
                    return SC.underlay_sheet(scaled) if under else PS.load_sheet(scaled)
                from lib.plan_lineup import at_one_scale
                rg = dict(at_one_scale(rg, apg, spg, AL.at_another_scale(asheet, ssheet, scaled_sheet, census=PS.register_offset)))
                got = read_structure(spg, said, AL._lazy(ssheet.get("pt_per_in")), beam_rows)
                if not rg.get("usable"):         # a near miss of the corners, proven by the walls: read against the drawings like any other
                    near = walls_prove([e for e in got["elements"] if (e.get("attrs") or {}).get("drawn_as") != "below"], asheet, rg)
                    if near.get("usable"):
                        own[len(staged)] = dict(rg, basis=basis) if basis else rg
                        rg = AL.rechecked(near, asheet, ssheet)
                if rg.get("usable") and not rg.get("lot"):            # whichever way the sheet was placed, the lot can speak for its place
                    rg["lot"] = AL.lot_at(asheet, ssheet, rg)
                if basis:
                    rg["basis"] = basis
                # the independent check reads the A plan's wall bodies: the wall reader is slow, so only for a placed pair
                asheet["bodies"] = (arch_bodies(apg, set_legend(), str(a.get("sheet_title") or "")) if rg.get("usable")
                                    else {"why": "the registration was refused, so the walls were not read"})
            finally:
                spg.close()
                apg.close()
            staged.append((pr, s, a, lv, levels, typical, rg, got, asheet))
        except Exception as e:                      # one framing plan never sinks the step
            summary["refused"].append({"sheet": pr["s"].get("sheet_number"),
                                       "reason": sheet_failed(summary["sheet_failures"], pr["s"], "framing", e)})
        if tick:
            tick(read_n[0] + n, read_n[0] + pairs_n)
    _corroborate_below(staged, [drawn_for[id(st[1])] for st in staged])
    checks = []
    for st in staged:
        try:
            checks.append(wall_check(st[7]["elements"], st[8], st[6]))
        except Exception as e:                      # said on this pair, and no other pair waits for it
            checks.append({"wall_share_best": None, "wall_share_second": None, "wall_length_pt": 0.0, "ok": False,
                           "why": f"the walls could not be compared ({type(e).__name__})"})

    def load(row):
        pg = open_page(row)
        try:
            return AL.describe(PS.load_sheet(pg), pg, row)
        finally:
            pg.close()

    def bodies_of(row):
        pg = open_page(row)
        try:
            return arch_bodies(pg, set_legend(), str(row.get("sheet_title") or ""))
        finally:
            pg.close()

    for i, st in enumerate(list(staged)):
        got = by_sister(i, staged, checks, load)
        if not got and i in own and not checks[i]["ok"] and not checks[i].get("apart"):
            # the corners' near miss the walls had vouched for, and the wall check did not hold: the question the sheet itself left open is
            # still open, and the sister is asked it like that of any other sheet
            got = by_sister(i, [*staged[:i], (*st[:6], own[i], *st[7:]), *staged[i + 1:]], checks, load)
        if got:
            staged[i] = (*st[:6], got[0], st[7], dict(st[8], bodies=bodies_of(st[2])), *st[9:])
            checks[i] = wall_check(st[7]["elements"], dict(staged[i][8], neighbour=got[1]), got[0])
    asked = {}
    for part in ("whose", "unresolved"):
        # first the sheets that know their place and not whose they are: once a floor beside it has said that, such a sheet may vouch as well
        for i, c in enumerate(checks):
            if not c["ok"] and c.get(part) and i not in asked and staged[i][6].get("usable"):
                try:
                    at = neighbour_position(i, staged, checks, load)
                    if at:
                        asked[i] = wall_check(staged[i][7]["elements"], dict(staged[i][8], neighbour=at), staged[i][6])
                except Exception:                   # the floor beside it could not be asked: this pair's own answer stands
                    log.warning("plan_structural: the floor beside a sheet could not be asked", exc_info=True)
        if part == "whose":
            checks = [asked[i] if i in asked and asked[i]["ok"] else c for i, c in enumerate(checks)]
    for i, (pr, s, a, lv, levels, typical, rg, got, asheet) in enumerate(staged):
        try:
            rg = with_wall_check(rg, asked.get(i) or checks[i])
            for g in rg.get("walls_apart") or ():       # by its place among the elements the check read: before the columns are put among them
                got["elements"][g["element"]]["attrs"] = dict(got["elements"][g["element"]].get("attrs") or {}, drawn_elsewhere={
                    k: g[k] for k in ("by_in", "way", "bare_in", "whole", "bare_at") if k in g})
            els = CM.merge(got["elements"], columns, s)
            els += hold_down_zones(els, [{"text": h["text"], "detail": h["detail"], "sheet": h["sheet"]}
                                         for h in hold_notes])
            for e in els:
                if e["element"] == "shear_wall" and (e.get("attrs") or {}).get("material") != "concrete":
                    e["attrs"]["schedule"] = schedule.get((lv, e["tag"]))
            size_posts_from_schedule(els)
            pair_summary = {"s": s.get("sheet_number"), "a": a.get("sheet_number"), "level": lv,
                            # the pair's identity is the PAGE (file id + page number), not the
                            # sheet name: a name is re-read between passes (A-100.01 became
                            # A-100.00) and two files can carry the same name
                            "s_sheet": _page_ref(s), "a_sheet": _page_ref(a),
                            "registration": rg, "elements": len(els),
                            "unassigned_tags": got["unassigned_tags"]}
            if pr.get("compared_with"):
                pair_summary["compared_with"] = pr["compared_with"]      # a plan that shows more levels than the one compared: said, not silent
            if typical:
                pair_summary.update(typical=True, levels=levels)
            if got.get("skipped") is not None:
                pair_summary["skipped"] = got["skipped"]
            pair_summary.update(ink_looked=got.get("ink_areas") is not None, unread_areas=got.get("ink_areas") or [])
            if got.get("texture_pieces") is not None:
                # settled on the members as they STAND: after a member drawn below was corroborated or dropped
                from lib import plan_structural_concrete as SC
                around = got.get("around_areas") or []
                pair_summary["unread_areas"] = SC.unread_concrete(
                    got["texture_pieces"], (got.get("evidence") or {}).get("ppi"), els) + around + (got.get("fill_areas") or []) \
                    + SC.ink_left(got, els)
                pair_summary["reader"] = "concrete"
                pair_summary["note_symbols"] = got.get("note_symbols") or 0
                pair_summary["untied_marks"] = got.get("untied_marks") or []
                pair_summary["beams_refused"] = [{k: b[k] for k in ("mark", "why", "as_drawn") if k in b} for b in got.get("beams_refused") or []]
                pair_summary.update(marks_checked=bool(got.get("marks_checked")), ppi=(got.get("evidence") or {}).get("ppi"),
                                    viewport=got.get("viewport"),
                                    members=[[e["element"], [[round(float(x), 1), round(float(y), 1)] for x, y in e["polygon"]]]
                                             for e in els if e.get("element") != "slab_opening" and e.get("polygon")])
                if not (got.get("evidence") or {}).get("ppi"):
                    pair_summary["unreadable"] = ("prints two scales" if got.get("printed_scales", 0) > 1
                                                  else "prints no scale")
            pair_rows: List[dict] = []
            for floor in levels:
                for e in els:
                    if not _floor_gets(e, floor, drawn_for[id(s)], typical):
                        continue
                    attrs = CM.for_floor(e, e["attrs"], columns, floor)
                    if attrs is None:                       # its mark is contradicted here: the outline as it was read, or nothing
                        e = CM.outline_on(e, floor)
                        if e is None:
                            continue
                        attrs = e["attrs"]
                    if typical:
                        attrs = dict(attrs, typical=True, typical_levels=list(levels))
                    pa = to_arch(e["polygon"], rg)
                    reg_row = {k: rg.get(k) for k in (
                        "dx", "dy", "anchors", "best_peak_anchors", "second_peak_anchors", "margin",
                        "wall_share_best", "wall_share_second", "usable",
                        "corners_arch", "corners_other", "anchor_fraction")}
                    reg_row.update({k: rg[k] for k in ("basis", "scale", "confirmed_by", "walls_here", "walls_there", "turned") if rg.get(k) is not None})
                    reg_row.update({k: rg[k] for k in ("wall_check", "wall_check_kind", "frame_only", "independently_confirmed", "doubt_in", "lined_up",
                                                       "remarks", "walls_apart", "columns_apart", "structure_told", *WITNESS_KEYS)
                                    if rg.get(k) is not None})
                    if rg.get("proven_by"):
                        reg_row.update({k: rg.get(k) for k in AL.ROW_KEYS if k != "parts"})      # the background's, not the structure's: its remarks say it
                    # the residual of THIS pair's registration, the A page it was registered to, and its verdict; None
                    # (never 0) when the pair did not register or the registration gave no residual
                    _reg_ok = rg.get("dx") is not None and rg.get("dy") is not None
                    reg_row.update(rms_in=rg.get("rms_in") if _reg_ok else None,
                                   max_in=rg.get("max_in") if _reg_ok else None,
                                   a_sheet=_page_ref(a),
                                   verdict=("usable" if rg.get("usable") else
                                            (rg.get("refused") or "not registered")))
                    pair_rows.append({"emit_version": EMIT_VERSION, "track": track, "level": floor,
                                 "element": e["element"], "tag": e["tag"],
                                 "label": f"{s.get('sheet_number')} {e['tag'] or e['element']}"
                                          + (f" ({e['element'].replace('_', ' ')})" if e["tag"] else ""),
                                 "s_sheet": _page_ref(s), "a_sheet": _page_ref(a),
                                 "polygon_s": [[round(x, 2), round(y, 2)] for x, y in e["polygon"]],
                                 "polygon_a": pa,
                                 "placement": "placed" if pa is not None else "refused",
                                 "refused": None if pa is not None else (rg.get("refused") or "not registered"),
                                 "registration": reg_row,
                                 "structure_note": row_note(structure_note(s, track, borrowed_from), rg),
                                 "attrs": attrs, "evidence": e["evidence"]})
            summary["pairs"].append(pair_summary)
            rows.extend(pair_rows)
        except Exception as e:                      # one framing plan never sinks the step
            summary["refused"].append({"sheet": s.get("sheet_number"),
                                       "reason": sheet_failed(summary["sheet_failures"], s, "framing", e)})
    return {"rows": rows, "summary": summary, "schedule": {f"{k[0]}|{k[1]}": v for k, v in schedule.items()},
            "hold_down_notes": hold_notes}


#: what every row borrowed into the owner's set says (operator, 2026-10-28,
#: verbatim but for the sheet number): "structure per filed set S-1xx; the
#: owner's set has no structural sheets"
OWNER_SET_NOTE = "structure per filed set {sheet}; the owner's set has no structural sheets"


def row_note(borrowed: Optional[str], registration: dict) -> Optional[str]:
    """What a row says about itself: the borrowed-structure label, and how closely its sheets were lined up when that
    is in doubt. None when there is nothing to say."""
    return "; ".join(x for x in (borrowed, registration.get("lined_up")) if x) or None


def structure_note(s_page: dict, track: Optional[str], borrowed_from: Optional[str]) -> Optional[str]:
    """None for a track's own structure; the borrowed-structure label else."""
    if not borrowed_from:
        return None
    sheet = s_page.get("sheet_number")
    if track == "post_co" and borrowed_from == "filed":
        return OWNER_SET_NOTE.format(sheet=sheet)
    return (f"structure per {borrowed_from} set {sheet}; the {track} set has no "
            f"structural sheets")


def _structural_pages(pages: Sequence[dict]) -> List[dict]:
    return [p for p in pages if _K.is_discipline(p, "S")]


def pages_per_track(tracks: Sequence[Tuple[str, List[dict]]], source: str = "filed") -> List[Tuple[str, List[dict], Optional[str]]]:
    """[(track, the pages its structure is read from, the track they are borrowed from or None)]: see run_tracks. The ledger of
    sheets asks the same pairing of the same pages."""
    tracks = [(t, _TF.without_set_count(ps)) for t, ps in tracks]
    by = {t: list(ps) for t, ps in tracks}
    out = []
    for t, ps in tracks:
        if _structural_pages(ps) or t == source or source not in by:
            out.append((t, list(ps), None))
        else:
            from lib.plan_floors_by_the_set import lent
            mine, theirs = {str(q.get("page_id")) for q in ps}, {str(q.get("page_id")) for q in by[source]}
            borrowed = [p for p in _structural_pages(by[source]) if str(p.get("page_id")) not in mine]
            # its floors named as THIS set names them: what the filed set proves of its LEVEL 1 is not said of this one's
            out.append((t, list(ps) + lent(borrowed, [q for q in ps if str(q.get("page_id")) not in theirs]), source))
    return out


def pairing_of(pages: Sequence[dict], drawings_of: Optional[Callable] = None) -> Dict[str, Any]:
    """The framing plans of one track's pages and the floor plans they stand on: `pair_by_level` in the series the set uses.
    `drawings_of`: how the drawings on a plan of several levels are counted; the page list, which opens no drawing, has none."""
    pages = _TF.without_set_count(pages)
    return pair_by_level(pages, series=plan_series(pages, "S"), arch_series=plan_series(pages, "A"), drawings_of=drawings_of)


def run_tracks(tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable[[dict], Any],
               *, source: str = "filed", tick: Optional[Callable[[int, int], None]] = None) -> Dict[str, Dict[str, Any]]:
    """run_track per drawing track (server._glyph_pages' (track, pages)).

    A TRACK WITH NO STRUCTURAL SHEETS USES `source`'S (operator 2026-10-28):
    the owner's post-CO set prints no S sheet, so its plans are read against
    the filed set's S-1xx - and every row says "structure per filed set
    S-1xx; the owner's set has no structural sheets". `tick(sheets read, sheets in all)` runs over every track."""
    out = {}
    todo = pages_per_track(tracks, source)
    sheets = [len(_structural_pages(ps)) for _t, ps, _b in todo]
    before = [0]

    def told(i: int) -> Callable[[int, int], None]:
        start = before[0]

        def one(done: int, total: int) -> None:
            before[0] = start + done
            tick(start + done, start + total + sum(sheets[i + 1:]))
        return one
    for i, (t, ps, borrowed) in enumerate(todo):
        out[t] = run_track(ps, open_page, track=t, **({"borrowed_from": borrowed} if borrowed else {}), **({"tick": told(i)} if tick else {}))
    return out


def _plain(v):
    """A row as BSON takes it: numpy scalars and tuples become Python ones."""
    return json.loads(json.dumps(v, default=lambda o: o.item() if hasattr(o, "item") else str(o)))


def rows_for_store(rows: Iterable[dict], *, project_id: str, company_id: Optional[str]) -> List[dict]:
    """The stored shape (collection COLLECTION, one document per element):
    {record_type: "structure", project_id, company_id, ...row}. The join key
    for clash is (track, a_sheet.page_id) and polygon_a's frame is that A
    page's display space - the frame every other trade's registered rows
    use."""
    return [_plain(dict(r, record_type=RECORD_STRUCTURE, project_id=str(project_id),
                        company_id=company_id)) for r in rows]


#: one stored row per structural element, one per track saying what the
#: track's pairing and registrations were (never silent: a track with no
#: pair says why), and one marker when the step failed
RECORD_STRUCTURE = "structure"
RECORD_TRACK = "structure_track"
RECORD_UNAVAILABLE = "structure_unavailable"


def track_row(track: str, result: Dict[str, Any], *, project_id: str,
              company_id: Optional[str]) -> dict:
    """What one track's structure step did: its pairs (registration with the
    margin and the wall check), its refusals, its row count, and - for a
    track that borrowed its structure - the label every row carries."""
    s = result.get("summary") or {}
    notes = sorted({r.get("structure_note") for r in result.get("rows") or [] if r.get("structure_note")})
    return _plain({"record_type": RECORD_TRACK, "project_id": str(project_id), "company_id": company_id,
                   "emit_version": EMIT_VERSION, "track": track, "offset": s.get("offset"),
                   "pairs": [{"s": p["s"], "a": p["a"], "level": p["level"],
                              "s_sheet": p.get("s_sheet"), "a_sheet": p.get("a_sheet"),
                              "elements": p["elements"], "unassigned_tags": p["unassigned_tags"],
                              **({"typical": True, "levels": p["levels"]} if p.get("typical") else {}),
                              **({"compared_with": p["compared_with"]} if p.get("compared_with") else {}),
                              **({"skipped": p["skipped"]} if p.get("skipped") is not None else {}),
                              "registration": {k: (p["registration"] or {}).get(k) for k in (
                                  "dx", "dy", "anchors", "best_peak_anchors", "second_peak_anchors",
                                  "margin", "wall_share_best", "wall_share_second", "usable", "refused",
                                  "corners_arch", "corners_other", "anchor_fraction")}
                              | {k: p["registration"][k] for k in (*WITNESS_KEYS, "scale", "ratio", "rotation") if (p["registration"] or {}).get(k)},
                              **({"registration_basis": p["registration"]["basis"]}
                                 if (p.get("registration") or {}).get("basis") else {})}
                             for p in s.get("pairs") or []],
                   "refused": s.get("refused") or [], "rows": len(result.get("rows") or []),
                   "structure_notes": notes,
                   # whose structural sheets these are, said even when none of them paired and no row carries the note
                   **({"borrowed_from": s["borrowed_from"]} if s.get("borrowed_from") else {}),
                   # concrete columns counted per floor from the structural plans (lib.plan_columns_by_mark): a count needs
                   # no registration, so it stands whether or not a sheet paired
                   **({"columns_by_mark": s["columns_by_mark"]} if s.get("columns_by_mark") else {})})


def pass_rows(tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable[[dict], Any], *,
              project_id: str, company_id: Optional[str] = None) -> Dict[str, Any]:
    """THE GLYPH PASS'S STRUCTURE STEP (server._plan_glyph_pass): every
    track's rows as stored, plus one track row each. Pure; the server
    replaces the project's COLLECTION with them."""
    out = run_tracks(tracks, open_page)
    rows: List[dict] = []
    for t, _pages in tracks:
        res = out.get(t) or {}
        rows += rows_for_store(res.get("rows") or [], project_id=project_id, company_id=company_id)
        rows.append(track_row(t, res, project_id=project_id, company_id=company_id))
    return {"rows": rows, "by_track": {t: len((out.get(t) or {}).get("rows") or []) for t, _ in tracks}}


def unavailable(error: BaseException, when, *, project_id: str) -> dict:
    """The one row a failed structure step writes: the pass's other rows
    stand, and the collection says the structure was not read - an empty
    collection only ever means "not yet run"."""
    return {"record_type": RECORD_UNAVAILABLE, "project_id": str(project_id),
            "emit_version": EMIT_VERSION, "error": f"{type(error).__name__}: {error}"[:500],
            "at": when}


__all__ = [
    "EMIT_VERSION", "COLLECTION", "title_level", "title_levels", "level_text", "plan_series", "plan_index",
    "pair_by_level", "read_structure",
    "peak_census", "register_pair", "read_elements", "hold_down_zones",
    "read_shear_wall_schedule", "read_hold_down_notes", "size_posts_from_schedule",
    "to_arch", "run_track", "run_tracks", "plan_extent", "wall_check", "arch_bodies", "bodies_of", "with_wall_check",
    "structure_note", "OWNER_SET_NOTE", "pass_rows", "track_row", "unavailable",
    "RECORD_STRUCTURE", "RECORD_TRACK", "RECORD_UNAVAILABLE",
    "rows_for_store", "bands", "legend_entries", "sw_tags",
]
