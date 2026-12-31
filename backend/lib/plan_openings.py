"""Doors and windows: the tags an ARCHITECTURAL plan prints, counted and
placed by the equipment machinery (lib.plan_glyph_pass, lib.plan_emit,
plan_search's located-symbol gate).

    families(schedules)                      the door/window schedules' closed sets
    read_tags(page)                          the opening tags a plan prints
    run_openings(floors, open_page, fams, track=..., refused=...)
                                             -> {"rows", "summary", "health"}

MEASURED ON 588 BOYLAND, 2026-10-26 (bv-worktrees/L2_doors_measure.md):

  THE TAG IS TEXT, INSIDE AN OUTLINE ON AN IDEN LAYER. Door tags sit in a
  circle on `*|A-DOOR-IDEN`, window tags in a hexagon on `*|A-WINDOW-IDEN`.
  A word whose centre lies inside such an outline is a tag; nothing is OCR'd.
  The layer says only "an opening tag": the exterior doors D1/D2 are tagged
  on the WINDOW-IDEN layer. WHICH family is the schedule's closed set's
  answer, matched exactly - the text is the text layer's, not a reading.
  Wall tags (W1..W6 on WALL TAGS) are never read, though A-500's wall types
  share the window's name W1.

  THE SCHEDULE IS ELEVATION-STYLE. A-400.00 draws one panel per type, headed
  "NUMBER <tag>", with no row grid and no QTY column; its records carry no
  identifier column, so the closed set is the panels' heads (panel_tags).

  A LEGEND KEY IS NOT AN OPENING. Every plan's legend prints "W1 WINDOW TAG"
  with the key on the WINDOW-IDEN layer and no window beside it.

  THE SYMBOL IS NOT THE TAG (plan_symbols.symbol_at_label), searched only
  among A-Door / A-Glaz objects: a door's leaf and swing lie in the room it
  opens into - the apartment entrance's tag sits in the doorway, on the
  corridor side, and its door swings into the apartment. A window's glazing
  is in the exterior wall, and the host-wall probe (plan_takeoff.Units)
  carries it inside, as it carries a PTAC.

  ONE SYMBOL, ONE TAG. The owner's set draws its post-CO additions on a
  layer named TO REMOVE: 1A's new bedroom door and closet have tags but no
  A-Door symbol, and the nearest A-Door object was the bath door - E's. A
  symbol whose nearest tag is another tag's is CONTESTED: the tag still
  counts on its floor (it is read, and names its type), its placement is
  refused.

  DRAWN ON A LAYER NAMED TO REMOVE (queue item 25, ruling 2026-10-28). The
  owner's A-100.00 draws 1A's post-CO bedroom door F, closet G and lower W1
  on `XR FLOOR PLANS|TO REMOVE`: offered that layer's ink beside A-Door /
  A-Glaz, symbol_at_label picks the removal ink for exactly those three tags
  (measured on every sheet of both tracks: TO REMOVE is on the owner's
  A-100.00 - A-102.00 and A-104.00 only; on A-101/A-102 it is a bedroom
  partition no tag reaches, and the mezzanine's carries no tag at all). Such
  a tag is a SET-HEALTH FLAG (removal_layer_health), never a binding: the
  rows are what they were.

  REMOVAL-LAYER FOLLOW-UPS (rulings 37-40, 2026-10-28). A removal layer is
  TO REMOVE or a CAD -DEMO layer, never an EXISTING one - one predicate,
  plan_space_layers.is_removal_layer. Ink on it that no tag names is a
  SHEET-level item (removal_layer_ink_health): on the owner's set, A-104.00
  80 objects, A-101.00 and A-102.00 12 each, A-100.00 13 beside the three
  tagged openings. Both items are written for the plans read under a set
  question too. Neither refuses an answer.

  A DOOR ON A REMOVAL LAYER IS NOT A DOOR (ruling 109, 2026-10-29). Ink on
  A-DOOR-DEMO / A-GLAZ-DEMO (plan_space_layers.is_removal_layer) is never
  offered to floor_records as a door or window symbol. No Boyland plan
  carries such a layer: 0 rows change there.

  A SYMBOL NO TAG NAMES makes its floor incomplete. The owner's mezzanine
  draws four bath doors with no tag; a door of unknown type there may be any
  door type. Each is one UNREAD row of every door family (a window, of every
  window family), and the gate refuses that family's floor and building
  figures on that track (plan_search, an opening book).

Pure of the database and of R2, like plan_glyph_pass.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_emit as emit
from lib import plan_layer_words as plw
from lib import plan_picture_tags
from lib import plan_schedule_marks as psm
from lib import plan_symbols as psym
from lib import plan_tally as ptal
from lib.plan_records import schedule_proven, schedule_rank
from lib.plan_space_layers import REMOVAL_LAYER as _REMOVAL_LAYER, is_removal_layer

log = logging.getLogger(__name__)

#: rows of this pass carry payload.kind = KIND; the gate keeps them apart
#: from the mechanical symbols' (plan_search.opening_books)
KIND = "opening"
#: payload.opening_version: what an opening row records. 1 (2026-10-26).
#: 2 (2026-10-27, ruling 21): a plan whose membership of the set is not
#: decided is READ, its rows marked with its question (lib.plan_set_questions).
OPENING_VERSION = 2

#: ROY'S RULING 2026-12-14 ("1 yes"): on plans with no door/window layers, a
#: count of proven tag symbols is CONFIRMED for the takeoff - the number is
#: proven from the drawing - while PLACEMENT stays refused (which apartment, and
#: where, is not proven). One flag so a later ruling can flip it: False makes the
#: rows read "counted, not confirmed" and the takeoff must not total them.
LAYERLESS_COUNT_CONFIRMED = True
#: ON since the Baily 25-count eye check agreed on the final code (schedules_work/eyecheck.tsv,
#: ship/out/schedules/eyecheck_baily.png).
COUNT_CONFIRMED_NOTE = "count confirmed; placement not proven"

#: a schedule of doors or windows, by its printed name
SCHEDULE_NAME = re.compile(r"\b(DOOR|WINDOW)S?\b.*\bSCHEDULE\b", re.I)
#: the opening-tag layers: NCS A-DOOR-IDEN / A-WINDOW-IDEN, or A-DOOR-TAG / A-DOOR-NUMB, xref-prefixed
IDEN_LAYER = re.compile(r"(?i)(?:^|\||\$\d+\$)A-(DOOR|WINDOW|GLAZ)-(?:IDEN|TAGS?|NUMB)$")
#: the opening-symbol layers: A-Door, A-Glaz (and A-GLAZ-SILL ...), never a
#: text/annotation layer (plan_symbols.is_text_layer)
SYMBOL_LAYER = re.compile(r"(?i)(?:^|\||\$\d+\$)A-(DOOR|GLAZ)(?:-[A-Z0-9]+)*$")
#: a layer whose name says its ink is to be removed: TO REMOVE, or the CAD
#: status suffix -DEMO; never an EXISTING layer (ruling 38). ONE predicate,
#: lib.plan_space_layers.is_removal_layer, shared with every other reading.
REMOVAL_LAYER = _REMOVAL_LAYER
#: a tag as these schedules print it: A, F, D1, W3
TAG_SHAPE = re.compile(r"^[A-Z]{1,2}\d{0,2}$")
#: a mark written otherwise beside marks of that shape in one identifier column: "D2A", "SD-1", "D100"
ODD_MARK = re.compile(r"^[A-Z]{1,4}-?\d{1,3}[A-Z]?$")
_PANEL_HEAD = re.compile(r"^(?:NUMBER\s+([A-Z]{1,2}\d{0,2})|([A-Z]{1,2}\d{0,2})\s+NUMBER)$")

#: the tag search and the symbol's size, as the equipment's (plan_takeoff)
LABEL_SEARCH_IN = 90.0
SYMBOL_SPAN_IN = 60.0
#: two outlines' paths this close are one outline
OUTLINE_LINK_PT = 1.0
#: A-Glaz geometry this close is one window (its glazing and frame lines)
WINDOW_LINK_PT = 10.0
DOOR_LINK_PT = 1.0
#: geometry smaller than this in both directions is dust, not an opening
MIN_OPENING_PT = 6.0


_DW_SCHEDULE_NAME = re.compile(r"(?i)(door|window)s?\b.*\bschedule")
_LOUVER_NAME = re.compile(r"(?i)\bLOUV(?:ER|RE)S?\b")
_DW_MARK = re.compile(r"(?i)^\s*[DW]-?\d{1,3}[A-Z]?\s*$")
#: letters plan_text does not list that are another trade's too
_OTHER_TRADE = frozenset({"C", "CV", "L", "H", "HV", "HVAC", "FPS", "FS", "FO", "SOE", "MEP"})


def other_trade_sheet(sheet_number: Any) -> bool:
    """A sheet numbered as structural, mechanical, electrical, plumbing, sprinkler, fire alarm, safety or civil. An
    architectural or general number, one with no letters, and letters nobody else claims (ID, I) are not."""
    head = re.match(r"\s*([A-Za-z]*)", str(sheet_number or "")).group(1).upper()
    from lib.plan_text import discipline_from_sheet_number
    return head in _OTHER_TRADE or discipline_from_sheet_number(sheet_number) not in (None, "AR", "GN")


def says_doors_or_windows(name: str, columns: Sequence[Any], rows: Sequence[Sequence[Any]]) -> bool:
    """A table that calls itself a door or window schedule outright, or carries D or W marks under such a name."""
    n = re.sub(r"\s+", " ", str(name or "")).strip()
    if not _DW_SCHEDULE_NAME.search(n):
        return False
    cells = [str((c.get("header") if isinstance(c, dict) else c) or "") for c in columns or []]
    cells += [str(c or "") for r in rows or [] for c in r or []]
    return bool(re.match(r"(?i)(door|window)", n)) or any(_DW_MARK.match(c) for c in cells)


def may_belong(name: str, columns: Sequence[Any], rows: Sequence[Sequence[Any]]) -> bool:
    """A stored table families() has to see: a door or window schedule, a louver schedule (named, not counted), or a
    table with no heading that carries D or W marks and sizes (a continuation sheet, or a heading turned sideways)."""
    n = re.sub(r"\s+", " ", str(name or "")).strip()
    if _DW_SCHEDULE_NAME.search(n) or _LOUVER_NAME.search(n):
        return True
    if n.upper() not in ("", "TABLE"):
        return False
    heads = [str((c.get("header") if isinstance(c, dict) else c) or "") for c in columns or []]
    cells = heads + [str(c or "") for r in rows or [] for c in r or []]
    marks = {c.strip().upper() for c in cells if _DW_MARK.match(c)}
    # a size heading, or figures that can be sizes: 3'-0", 36", 36, 3-0, 3068
    sized = any(re.search(r"(?i)\b(?:size|width|height)\b|\d\s*['\u2019]\s*-?\s*\d|^\s*(?:\d{2,5}(?:\.\d+)?(?:\s*\")?|\d-\d{1,2})\s*$|^\s*\d-\d{1,2}\s*[x\u00d7]|\d\s*\"\s*[x\u00d7]", c)
                for c in cells)
    # ...or every line of it, "heading" included, starts with a mark: a sheet of the schedule whose sizes are notes
    first = [r[0] for r in [heads] + [[str(c or "") for c in r] for r in rows or []] if r]
    listing = len(first) > 1 and all(c.strip().upper() in marks for c in first)
    return bool(marks) and (sized or listing)


def schedule_kind(name: str) -> Optional[str]:
    m = SCHEDULE_NAME.search(name or "")
    return m.group(1).lower() if m else None


def panel_tags(columns: Sequence[Any], rows: Sequence[Sequence[Any]]) -> List[str]:
    """The closed set of an ELEVATION-STYLE schedule: every printed panel head
    "NUMBER <tag>" (or "<tag> NUMBER", as a transposed read gives it), in the
    order printed. A cell that says anything else is not a head."""
    cells = [(c.get("header") if isinstance(c, dict) else c) for c in columns or []]
    for row in rows or []:
        cells += list(row or [])
    out: List[str] = []
    for c in cells:
        m = _PANEL_HEAD.match(re.sub(r"\s+", " ", str(c or "")).strip().upper())
        if m:
            t = m.group(1) or m.group(2)
            if t not in out:
                out.append(t)
    return out


def _other_forms(name: str, s: Dict[str, Any], tags: List[str]) -> Dict[str, Any]:
    """{"tags", "form", "proof", "qty", "numeric", "why_not"} - `tags` kept
    when the original reading found any; else the forms of
    lib.plan_schedule_marks. `proof` is True when the marks still have to be
    proven on the plans (prove_marks): every mark of a form the original
    reading did not take. Letter-and-digit marks only; bare numbers are listed
    in `numeric`, never counted without their own proof."""
    if tags:
        return {"tags": tags, "form": s.get("form") or "header", "proof": bool(s.get("form")),
                "qty": s.get("qty") or {}, "numeric": [], "why_not": None,
                **({"shapes": dict(s.get("shapes") or {})} if s.get("shapes") else {}),
                **({"sizes": dict(s.get("sizes") or {})} if s.get("sizes") else {})}
    if s.get("form"):                                   # read off the sheet's own text
        marks = [m for m in (s.get("marks") or []) if psm.LABEL.match(m) and any(c.isdigit() for c in m)]
        return {"tags": marks, "form": s["form"], "proof": True, "qty": s.get("qty") or {},
                "numeric": [], "why_not": None if marks else "no mark on the sheet",
                "shapes": dict(s.get("shapes") or {}), "sizes": dict(s.get("sizes") or {})}
    why_no = psm.may_infer(name, s.get("tier"))
    if why_no:
        return {"tags": [], "form": None, "proof": False, "qty": {}, "numeric": [], "why_not": why_no}
    read = psm.read_table(name, s.get("columns") or [], s.get("rows") or [], numeric_ok=True)
    if not read["marks"]:
        return {"tags": [], "form": None, "proof": False, "qty": {}, "numeric": [],
                "why_not": read["why_not"]}
    lab = [m for m in read["marks"] if not psm.is_numeric(m) and (psm.LABEL.match(m) or psm.is_composite(m))]
    return {"tags": lab, "form": read["form"], "proof": True, "qty": read.get("qty") or {},
            "numeric": [m for m in read["marks"] if psm.is_numeric(m)],
            "why_not": None if lab or read["marks"] else read["why_not"]}


def numbered_beside_types(psa, s: Dict[str, Any]) -> bool:
    """A schedule that numbers every door in one column (DOOR NO.: 101, 102) and says its type in another (TYPE: D1, D1, D2): the
    numbers are its marks, and the types, printed on row after row, name no door."""
    heads = [str((c.get("header") if isinstance(c, dict) else c) or "").strip() for c in s.get("columns") or []]
    types = [i for i, h in enumerate(heads) if re.fullmatch(r"(?i)(?:door |window )?type\.?", h)]
    if len(types) != 1:
        return False
    cells = [str(r[types[0]] or "").strip() for r in s.get("rows") or [] if types[0] < len(r)]
    cells = [c for c in cells if c]
    if len(set(cells)) >= sum(1 for r in s.get("rows") or [] if any(str(c or "").strip() for c in r)):
        return False                                # a type of its own on every row may be the mark
    cands = psa.mark_columns(s.get("columns") or [], s.get("rows") or [])
    if len(cands) != 1 or cands[0]["column"] == types[0] or not psm._MARK_HEADER.match(re.sub(r"[:*]+$", "", heads[cands[0]["column"]])):
        return False
    marks = cands[0]["marks"]
    return len(marks) >= 3 and len(set(marks)) == len(marks) and 2 * sum(1 for m in marks if str(m).isdigit()) > len(marks)


def _reads(psa, s: Dict[str, Any]) -> bool:
    return bool(psa.read_entries(s.get("name") or "", s.get("columns") or [], s.get("rows") or [])["entries"])


def _unheaded_table(psa, out: Dict[str, Dict[str, Any]], s: Dict[str, Any]) -> None:
    """A table with more of a schedule's marks in it and no heading that was understood is named."""
    if not may_belong(s.get("name") or "", s.get("columns") or [], s.get("rows") or []):
        return
    head = [str((c.get("header") if isinstance(c, dict) else c) or "") for c in s.get("columns") or []]
    codes = psa.cell_codes(dict(s, rows=[head] + list(s.get("rows") or [])))
    for f in out.values():
        letters = {re.match(r"[A-Z]*", t).group() for t in f.get("tags") or []} - {""}
        if f.get("kind") not in ("door", "window") or len(letters) != 1:
            continue
        more = sorted(c for c in codes - set(f["tags"]) if re.match(r"[A-Z]+", c)
                      and re.match(r"[A-Z]+", c).group() in letters and any(x.isdigit() for x in c))
        if more:
            f.setdefault("unread_tables", []).append((s.get("sheet_number") or s.get("sheet"), more))


def _witnessed(psa, out: Dict[str, Dict[str, Any]], schedules: Sequence[Dict[str, Any]]) -> None:
    """A table that cannot be read whole still says what it lists. A mark another table gives a size, printed in one
    that could not be read, is not confirmed: its size and QTY are not given, and it is named."""
    for s in schedules:
        name = (s.get("name") or "").strip().upper()
        kind = schedule_kind(name)
        if name in ("", "TABLE") and schedule_proven(s.get("tier")):
            _unheaded_table(psa, out, s)
        if (not kind and name not in ("", "TABLE")) or psa.is_hardware(name) or s.get("form") \
                or not schedule_proven(s.get("tier")) or _reads(psa, s):
            continue
        if not kind and not any(re.search(r"(?i)\b(?:size|width|height)\b", str(c.get("header") if isinstance(c, dict) else c))
                                for c in s.get("columns") or []):
            continue
        codes = psa.cell_codes(s)
        where = s.get("sheet_number") or s.get("sheet") or "of the schedule"
        for f in out.values():
            if f.get("kind") not in ((kind,) if kind else ("door", "window")) or not schedule_proven(f.get("tier")):
                continue
            for m in sorted(codes & set(list(f.get("tags") or []) + list(f.get("numeric") or []))):
                figures = [str((f.get("widths") or {}).get(m) or "")]
                if not any(figures) and not (f.get("printed_qty") or {}).get(m) and not (f.get("qty") or {}).get(m):
                    continue
                f.setdefault("two_rows", {})[m] = (f"another table on sheet {where} lists it and could not be read, "
                                                   f"so which row is right is not known")
                for key in ("widths", "qty", "printed_qty", "no_size"):
                    if m in (f.get(key) or {}):
                        f[key] = {k: v for k, v in f[key].items() if k != m}


def widest_door(fams: Dict[str, Dict[str, Any]], none: Dict[str, Any]) -> Dict[str, Any]:
    """{"inches", "doors", "why", "sheet"}: the widest door the set's DOOR SCHEDULES state, in whatever form an office draws
    them (a doorway up to that wide joins the wall on its two sides). A width read off a picture of a schedule is no proof, nor
    is one no door has. `none` is returned as it is when no schedule states a width."""
    doors: Dict[str, float] = {}
    sheet = None
    for f in fams.values():
        if f.get("kind") != "door" or f.get("picture"):
            continue
        for mark, w in (f.get("widths") or {}).items():
            if isinstance(w, (int, float)) and 18.0 <= w <= 144.0 and mark not in (f.get("picture_marks") or []):
                if not doors or w > max(doors.values()):
                    sheet = f.get("sheet")
                doors[mark] = max(float(w), doors.get(mark, 0.0))
    return {"inches": max(doors.values()), "doors": doors, "why": None, "sheet": sheet} if doors else none


def families(schedules: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """name -> {"tags", "corroborations", "tier", "sheet", "kind"} for every
    door or window schedule, read at its BEST tier (as
    plan_glyph_pass.families). The closed set is the identifier column when
    the schedule has one, else its panel heads. A tag two schedules both
    list belongs to neither (`ambiguous`): which family it counts in cannot
    be said."""
    from lib import plan_schedule_any as psa
    foreign = [s for s in schedules if s.get("other_trade")]
    as_stored = [s for s in schedules if not s.get("other_trade")]
    schedules = psa.expand_schedules([s for s in schedules if not s.get("other_trade")])
    best: Dict[str, Dict[str, Any]] = {}
    for s in schedules:
        name = (s.get("name") or "").strip().upper()
        if not name or not schedule_kind(name):
            continue
        cur = best.get(name)
        if cur is None or (schedule_rank(s), not _reads(psa, s)) < (schedule_rank(cur), not _reads(psa, cur)):
            best[name] = s
    out: Dict[str, Dict[str, Any]] = {}
    louvers = {(s.get("name") or "").strip().upper(): s for s in schedules
               if _LOUVER_NAME.search(s.get("name") or "") and not schedule_kind(s.get("name") or "")}
    for name, s in sorted(dict(best, **louvers).items()):
        if name in louvers:
            listed = sorted(c for c in psa.cell_codes(s) if any(x.isdigit() for x in c))
            out[name] = {"tags": [], "listed": listed, "corroborations": {}, "tier": s.get("tier"), "kind": "louver",
                         "sheet": s.get("sheet_number") or s.get("sheet"), "qty": {}, "numeric": [], "proof": False,
                         "form": None, "why_not": "it lists louvers, which are not counted"}
            continue
        if psa.is_hardware(name):               # named as not read, never a door family
            out[name] = {"tags": [], "corroborations": {}, "tier": s.get("tier"), "kind": "hardware",
                         "sheet": s.get("sheet_number") or s.get("sheet"), "qty": {}, "numeric": [], "proof": False,
                         "form": None, "why_not": "it lists hardware, not doors"}
            continue
        tags, _corr = psym.closed_set_from_schedule(s.get("columns") or [], s.get("rows") or [])
        if tags and numbered_beside_types(psa, s):
            tags = []                               # (read by the numbers' column, below)
        elif not tags:
            tags = panel_tags(s.get("columns") or [], s.get("rows") or [])
        cells = tags
        every, tags = tags, [t for t in tags if TAG_SHAPE.match(t)]
        if tags:
            # ONE SCHEDULE, MARKS OF MORE THAN ONE SPELLING ("D1, D2, D2A, SD-1"): the column that says which are its marks says
            # it of all of them. What is no mark the app can count ("101" beside "C01") is named as left out, never as unlisted.
            tags = [t for t in every if TAG_SHAPE.match(t) or ODD_MARK.match(t)]
            every = [t for t in every if t not in tags and re.fullmatch(r"(?=.*\d)[A-Z0-9][A-Z0-9./-]{0,7}", t)]
        else:
            every = []
        # THE FORMS OTHER OFFICES DRAW (lib.plan_schedule_marks), tried only
        # when the original reading finds nothing, so no schedule read before
        # reads differently. A mark read this way is PROVEN against the plans'
        # tag symbols (prove_marks) before a count uses it.
        more = _other_forms(name, s, tags)
        tags = more["tags"]
        out[name] = {"tags": tags, "corroborations": {}, "tier": s.get("tier"),
                     "sheet": s.get("sheet_number") or s.get("sheet"),
                     "kind": schedule_kind(name)}
        out[name].update({k: v for k, v in more.items() if k != "tags"})
        out[name].update(psa.sizes(name, s))       # each mark's width, and the marks whose size is not read
        mine = [o for o in as_stored if psa._CONTINUED.sub("", re.sub(r"\s+", " ", str(o.get("name") or "")).strip().upper()) == name]
        odd = list(s.get("odd_rows") or []) + [r for o in mine for r in o.get("unread_rows") or []]
        if odd:
            out[name]["odd_rows"] = list(dict.fromkeys(odd))
        grilles = dict(out[name].get("types") or {})
        read = psa.read_entries(name, s.get("columns") or [], s.get("rows") or [])["entries"]
        if read and out[name].get("qty"):        # the QTY of the row whose MARK cell says the mark, or none
            out[name]["qty"] = {e["mark"]: int(e["qty"]) for e in read
                                if str(e.get("qty") or "").isdigit() and e["mark"] not in (out[name].get("two_rows") or {})}
        short = psa.total_disagrees(mine, len(every) + len(tags) + len(out[name].get("numeric") or []), read)
        if short:
            out[name]["total_disagrees"] = short
        by_type = psa.types_disagree(mine)
        if by_type:
            out[name]["types_disagree"] = by_type
        for key, put in (("units", "units"), ("types", "types"), ("size_not_read", "no_size")):
            if s.get(key):                          # a captioned panel: its unit size and its type
                out[name][put] = {**(grilles if put == "types" else {}), **s[key]}
        unproven = not schedule_proven(s.get("tier"))
        partly = [t for t in s.get("picture_marks") or [] if t in tags]
        for key in ("widths", "no_size", "no_unit", "sizes_not_read", "sizes_unread", "sizes_none", "two_rows", "units", "types", "sizes"):
            if unproven:
                out[name].pop(key, None)
            elif partly and isinstance(out[name].get(key), dict):
                out[name][key] = {t: v for t, v in out[name][key].items() if t not in partly}
        if unproven:
            out[name].update(picture=True, qty={})
        elif partly:
            out[name]["picture_marks"] = partly
        psa.picture_copies(out[name], s, [o for o in schedules if (o.get("name") or "").strip().upper() == name],
                           lambda o: [t for t in psym.closed_set_from_schedule(o.get("columns") or [],
                                                                               o.get("rows") or [])[0]
                                      if psm.LABEL.match(t) and any(c.isdigit() for c in t)])
        if every:
            out[name]["left"] = every
        written = {_spelled(m): c for c in cells if c not in tags for m in marks_written(c) if m not in tags}
        if written:
            out[name]["written"] = written
    _witnessed(psa, out, schedules)
    for s in foreign:                                # another trade's sheet: named, never read
        where = s.get("sheet_number") or s.get("sheet")
        name = re.sub(r"\s+", " ", str(s.get("name") or "")).strip().upper()
        out[f"{name} (SHEET {where})"] = {
            "tags": [], "corroborations": {}, "tier": s.get("tier"), "kind": schedule_kind(name) or "door",
            "sheet": where, "qty": {}, "numeric": [], "proof": False, "form": None,
            "why_not": "it is on another trade's sheet"}
    drawn: Dict[str, str] = {}
    for s in schedules:
        drawn.update(s.get("outlines") or {})
    for f in out.values():
        mine = {t: drawn[t] for t in f["tags"] if t in drawn}
        if mine:
            f["outlines"] = mine
    owners: Dict[str, List[str]] = {}
    for name, f in out.items():
        for t in f["tags"]:
            owners.setdefault(t, []).append(name)
    shared = {t for t, ns in owners.items() if len(ns) > 1}
    for name, f in out.items():
        f["ambiguous"] = sorted(set(f["tags"]) & shared)
        # (a mark one door schedule and a window schedule list: its doors can still be told by the drawing)
        f["shared"] = {t: sorted(n for n in owners[t] if n != name) for t in f["ambiguous"]}
        f["tags"] = [t for t in f["tags"] if t not in shared]
    return out


def unit_health(fams: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What the schedules say of each mark's unit, as set health: its size, a size that is not read, and a type
    that is a grille or louver (not a window) or is not understood (printed as it is)."""
    from lib import plan_schedule_any as psa
    out: List[Dict[str, Any]] = []
    for name, f in sorted(fams.items()):
        at = f'{" on sheet " + str(f.get("sheet")) if f.get("sheet") else ""}'

        def item(kind: str, t: str, detail: str) -> None:
            out.append({"kind": kind, "sheet": f.get("sheet"), "subject": t, "family": name, "detail": detail})
        for t, unit in sorted((f.get("units") or {}).items()):
            item("schedule_unit_size", t, f"Size as scheduled: {unit['text']}")
        for t, said in sorted((f.get("types") or {}).items()):
            cls = psa.type_class(said)
            if cls != "window":
                item("schedule_unit_type", t, f"grille: the schedule's TYPE reads {said}" if cls == "grille"
                     else f"Schedule type: {said}")
        for t, rows in sorted((f.get("two_rows") or {}).items()):
            item("schedule_two_rows", t, f"{t}: {rows}. Its size is not given" if rows.startswith("another table")
                 else f"{t}: two rows under this heading disagree: {rows}. Its size is not given")
        def unread(detail: str) -> None:
            item("schedule_table_not_read", name, detail)
            out[-1]["kind_of"] = f.get("kind")
        if f.get("kind") == "louver":
            said = f" It lists {', '.join(f['listed'])}." if f.get("listed") else ""
            unread(f"{name}: louvers are not counted; see the schedule{at}.{said}")
        if f.get("total_disagrees"):
            total, counted, what = f["total_disagrees"]
            unread(f"{name}{at} contradicts what was read from it: it prints a total of {total}, and {what} {counted}. "
                   f"Check the schedule against the list of marks")
        for t, total, counted in f.get("types_disagree") or []:
            unread(f"{name}{at} contradicts its own count by type: the count prints {total} for type {t}, and the schedule lists "
                   f"{counted}. Check the schedule against its count")
        for cell in f.get("odd_rows") or []:
            unread(f'{name}: a row reading "{cell}" was not read as a mark{at}')
        for sheet, marks in f.get("unread_tables") or []:
            unread(f"A table on sheet {sheet} may continue the {name.lower()}. It was not read. It lists "
                   f"{', '.join(marks)}.")
        if f.get("kind") in ("door", "window") and not f.get("tags") and not f.get("numeric") and f.get("why_not"):
            unread(f"{name}{at}: it was not read ({f['why_not']})")
        if f.get("sizes_unread") and f.get("tags"):
            item("schedule_sizes_not_read", name, psa.sizes_unread_says(name, f.get("sheet")) + ".")
        if f.get("sizes_not_read"):
            item("schedule_sizes_not_read", name, f"{name}: its sizes were not read: {f['sizes_not_read']}")
        for t, cell in sorted((f.get("no_size") or {}).items()):
            says = f'its schedule cell reads "{cell}"' if cell else "its schedule row states none"
            if t in (f.get("no_unit") or ()):
                says += " (unit not stated)"
            item("schedule_size_not_read", t, f"{t}: size not read, {says}; see the {name}{at}")
    return out


def two_width_health(pages: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any],
                     fams: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Set health for each door type a schedule sheet gives two widths for (plan_schedule_any.two_widths)."""
    from lib import plan_schedule_any as psa
    from lib import plan_tag_symbols as pts
    doors = sorted(n for n, f in fams.items() if f.get("kind") == "door")
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for p in pages:
        if not SCHEDULE_PAGE_TITLE.search(str(p.get("sheet_title") or "")):
            continue
        try:
            boxes, _note = pts.word_frame(open_page(p))
            found = psa.two_widths(boxes or [])
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("schedule sheet %s not checked for two widths: %r", p.get("sheet_number"), e)
            continue
        for mark, wide, drawn in found:
            listed = [n for n in doors if mark in (fams[n].get("tags") or []) + (fams[n].get("numeric") or [])]
            family = (listed or doors or ["DOOR SCHEDULE"])[0]
            if (family, mark) in seen:
                continue
            seen.add((family, mark))
            named = f"type {mark}" if mark.isdigit() else mark
            feet = [f"{int(v // 12)}'-{v % 12:g}\"" for v in (wide, drawn)]
            out.append({"kind": "schedule_two_widths", "sheet": p.get("sheet_number"), "subject": mark,
                        "family": family, "width_in": wide,
                        "detail": f"The schedule gives two widths for {named}: {feet[0]} in its size row and "
                                  f"{feet[1]} over its elevation. Check it against the drawing."})
    return out


# ── the tags a plan prints ─────────────────────────────────────────────────

def _touch(a, b, pad) -> bool:
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def _clusters(boxes: Sequence[Sequence[float]], pad: float) -> List[List[float]]:
    out: List[List[float]] = []
    for b in boxes:
        b = list(b)
        merged = True
        while merged:
            merged = False
            for o in out:
                if _touch(b, o, pad):
                    out.remove(o)
                    b = [min(b[0], o[0]), min(b[1], o[1]), max(b[2], o[2]), max(b[3], o[3])]
                    merged = True
                    break
        out.append(b)
    return out


def _without_leaders(draws: Sequence[Dict[str, Any]], box: Sequence[float]) -> List[List[float]]:
    """The box of the OUTLINE of one cluster of tag ink. A leader drawn on the tags' layer touches the outline and runs
    to the door: every line with a loose end is taken off, one after another, until only closed shapes are left. A
    cluster with no loose end, or with nothing closed in it, is `box` as it was."""
    edges: List[List[Any]] = []
    for d in draws:
        for it in d.get("items") or []:
            if it[0] == "l":
                edges.append([it[1], it[2], (it[1], it[2])])
            elif it[0] == "c":
                edges.append([it[1], it[4], tuple(it[1:5])])
            elif it[0] == "re":
                r = it[1]
                edges.append([(r[0], r[1]), (r[0], r[1]), ((r[0], r[1]), (r[2], r[3]))])
            else:
                return [list(box)]
    if len(edges) > 200:
        return [list(box)]

    def meet(p, q) -> bool:
        return abs(p[0] - q[0]) <= OUTLINE_LINK_PT and abs(p[1] - q[1]) <= OUTLINE_LINK_PT
    left = list(range(len(edges)))
    while True:
        loose = [k for k in left if not meet(edges[k][0], edges[k][1])
                 and any(not any(meet(p, q) for m in left if m != k for q in edges[m][:2]) for p in edges[k][:2])]
        if not loose:
            break
        left = [k for k in left if k not in loose]
    if edges and not left and len(edges) <= 3:
        return []                                   # a leader that stops short of its tag: a line, and no outline
    if not left or len(left) == len(edges):
        return [list(box)]
    parts = _clusters([(min(p[0] for p in edges[k][2]), min(p[1] for p in edges[k][2]),
                        max(p[0] for p in edges[k][2]), max(p[1] for p in edges[k][2])) for k in left], OUTLINE_LINK_PT)
    whole = [b for b in parts if max(b[2] - b[0], b[3] - b[1]) >= 8.0]          # an arrow's head is no outline
    return whole or ([] if len(edges) - len(left) <= 3 else [list(box)])


def outline_boxes(draws: Sequence[Dict[str, Any]]) -> List[List[float]]:
    """The boxes of the tag outlines drawn by `draws`, their leaders left out."""
    out: List[List[float]] = []
    for c in _clusters([d["rect"] for d in draws], OUTLINE_LINK_PT):
        out += _without_leaders([d for d in draws if _touch(d["rect"], c, 0.0)], c)
    return out


#: a mark that is whole by itself, a size of a door, a bare number
_WHOLE_MARK = re.compile(r"[A-Z]{1,3}-?\d{1,3}[A-Z]?")
_SIZE_WORD = re.compile(r"""(?:\(\d\))?(?:\d{1,2}["\u201d]|\d'-?\d{1,2}["\u201d]?)""")
#: two words of one outline further apart than this are two tags' (points)
TWO_TAGS_PT = 5.0


def tags_in(c: Sequence[float], words: Sequence[Tuple[str, float, float]]) -> Optional[List[Dict[str, Any]]]:
    """SEVERAL WORDS IN ONE OUTLINE THAT ARE NOT ONE MARK, each with its place: [{"text", "x", "y", "box"}], or None when the
    words are to be read as one. A whole mark over a size, or with a number of another symbol drawn over it, is that mark;
    one mark twice, apart from each other, is two tags whose outlines touch."""
    said = [(str(t).strip().upper(), x, y) for t, x, y in words if str(t).strip()]
    marks = [w for w in said if _WHOLE_MARK.fullmatch(w[0])]
    rest = [w for w in said if not _WHOLE_MARK.fullmatch(w[0])]
    if not marks or len(said) < 2 or not all(_SIZE_WORD.fullmatch(w[0]) or w[0].isdigit() for w in rest):
        return None
    if len({w[0] for w in marks}) > 1 or not rest and len(marks) < 2:
        return None                                         # (two of the set's marks: split_stacked_tags knows them)
    if rest and len(marks) == 1 and marks[0][1] < min(w[1] for w in rest) and any(
            w[0].isdigit() and abs(w[2] - marks[0][2]) < 1.0 for w in rest):
        return None                                         # "D1" and "0" on one line, in that order: may be D10
    if any(math.hypot(a[1] - b[1], a[2] - b[2]) < TWO_TAGS_PT for i, a in enumerate(marks) for b in marks[i + 1:]):
        return None                                         # one text drawn twice
    out = []
    for m in marks:
        box = list(c)
        for o in marks:
            if o is not m:                                  # half the way to the other tag
                k = 0 if abs(o[1] - m[1]) >= abs(o[2] - m[2]) else 1
                half = (o[1 + k] + m[1 + k]) / 2
                if o[1 + k] > m[1 + k]:
                    box[2 + k] = min(box[2 + k], half)
                else:
                    box[k] = max(box[k], half)
        one = len(marks) == 1
        out.append({"text": m[0], "x": (c[0] + c[2]) / 2 if one else m[1], "y": (c[1] + c[3]) / 2 if one else m[2],
                    "box": tuple(box)})
    return out


def read_tags(page) -> List[Dict[str, Any]]:
    """[{"text", "x", "y", "box", "legend"}] - every outline drawn on an
    opening-tag layer, and the words inside it (joined, left to right; ""
    when none; a word printed twice on one spot for a bold look is one word).
    `legend` marks a legend's sample (is_legend_sample)."""
    words = getattr(page, "words", None) or []
    out = []
    from lib import plan_tag_symbols as pts
    whole = (pts.word_frame(page)[0] or []) if _has_word_boxes(page) else []
    for c in outline_boxes([d for d in page.drawings if IDEN_LAYER.search(d.get("layer") or "")]):
        inside = sorted((w for w in words
                         if c[0] - 0.5 <= w[1] <= c[2] + 0.5 and c[1] - 0.5 <= w[2] <= c[3] + 0.5),
                        key=lambda w: w[1])
        inside = once(inside)
        text = "".join(w[0] for w in inside).strip().upper()
        cx, cy = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
        many = tags_in(c, inside)
        lines = pts.two_lines(once([w for w in whole if c[0] <= (w[1] + w[3]) / 2 <= c[2] and c[1] <= (w[2] + w[4]) / 2 <= c[3]])) \
            if len(inside) > 1 and len(many or ()) < 2 else None
        out += [dict(t, legend=is_legend_sample(page, t["x"], t["y"], t["box"]), lines=lines) for t in many] if many else [
            {"text": text, "x": cx, "y": cy, "box": tuple(c), "legend": is_legend_sample(page, cx, cy, c), "lines": lines}]
    return out


#: two prints of one word this close are one word drawn twice (a bold look), never two tags
TWICE_PT = 2.0


def once(words) -> List[Any]:
    """`words` without the second print of a word that stands on the first: the same text, its place within TWICE_PT."""
    out: List[Any] = []
    at: Dict[Any, List[Any]] = {}
    for w in words:
        x, y = ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2) if len(w) > 4 else (w[1], w[2])
        cx, cy = int(x // TWICE_PT), int(y // TWICE_PT)
        near = (p for i in (-1, 0, 1) for j in (-1, 0, 1) for p in at.get((str(w[0]), cx + i, cy + j), ()))
        if any(math.hypot(p[0] - x, p[1] - y) < TWICE_PT for p in near):
            continue
        at.setdefault((str(w[0]), cx, cy), []).append((x, y))
        out.append(w)
    return out


def is_legend_sample(page, x: float, y: float, box=None) -> bool:
    """A legend's own sample of a tag, which is no door: its line says so at once ("D3  DOOR TAG", "D3 = DOOR TYPE") AND no door
    or window is drawn by it. With one drawn there it is a real tag that happens to stand beside those words, and it counts."""
    if not _is_legend_key(page, x, y) and not _explained(page, x, y) and not _in_a_key(page, x, y):
        return False
    from lib import plan_drawn_openings as pdo
    from lib import plan_lookalikes as la
    if is_layered(page):
        return la.no_opening(la.openings_drawn(page) or [], x, y, LEGEND_CLEAR_PT, box)
    return not any(min(pdo.dist(x, y, (s["x"], s["y"]), p) for p in s["arc"]) <= LEGEND_CLEAR_PT for s in pdo.swings(page))


#: nothing drawn like a door or window stands this near a legend's sample
LEGEND_CLEAR_PT = 60.0


def _symbol_kind(layer: str) -> Optional[str]:
    m = SYMBOL_LAYER.search(layer or "")
    if not m or psym.is_text_layer(plw.own_name(layer)) or IDEN_LAYER.search(layer):        # the linked file's name says nothing of the ink
        return None
    return "door" if m.group(1).upper() == "DOOR" else "window"


def _dist_to_box(x, y, b) -> float:
    dx = max(b[0] - x, 0.0, x - b[2])
    dy = max(b[1] - y, 0.0, y - b[3])
    return (dx * dx + dy * dy) ** 0.5


# ── schedules read off a sheet's own text, and marks proven on the plans ─────

#: a sheet title that says the sheet is a door/window schedule
SCHEDULE_PAGE_TITLE = re.compile(
    r"(?i)(?:DOOR|WINDOW|FENESTRATION|OPENING)S?\b.*\bSCHEDULES?\b|\bSCHEDULES?\b.*(?:DOOR|WINDOW)")


def _has_word_boxes(page) -> bool:
    """True when the page can give its words as boxes (every plan_page.PlanPage
    can). A page object that cannot has no tag symbols to read: it takes the
    layer path as before, and never fails the whole sheet's openings."""
    try:
        page.directed_word_boxes
        return True
    except AttributeError:
        return False


def tag_symbols_of(page) -> Dict[str, Any]:
    """lib.plan_tag_symbols.tag_symbols, read once per page object."""
    from lib import plan_tag_symbols as pts
    from lib.plan_tag_legend import shared
    got = getattr(page, "_tag_symbols_cache", None)
    if got is None:
        got = shared(page)[1] or pts.tag_symbols(page)
        try:
            page._tag_symbols_cache = got
        except Exception:
            pass
    return got


#: LEGION'S OCR TAG LANE (2026-12-14 ruling, item 2): on a plan with no door/
#: window layers, the label of a tag symbol whose text is not in the PDF is read
#: from the picture (lib.plan_tag_ocr, fail closed). One flag so it can be
#: switched off; False restores the text-layer-only behaviour exactly.
TAG_OCR_ENABLED = True


def all_marks(fams: Dict[str, Dict[str, Any]]) -> List[str]:
    """Every letter-and-digit mark of the families, proven or not (an OCR
    reading is judged against the whole set, so a look-alike that prove_marks
    later drops still makes the reading ambiguous)."""
    out: List[str] = []
    for f in fams.values():
        for t in list(f.get("tags") or []) + [u[0] for u in f.get("unproven") or []]:
            if t not in out:
                out.append(t)
    return out


def ocr_symbols_of(page, fams: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """{"symbols": [...], "unread": [...], "other": [...]} - the hexagon and
    rounded-box tag outlines PICTURED on this page that have no word of the PDF
    inside them, read by lib.plan_tag_ocr and settled against the schedules'
    marks. The read is cached per page object (the picture is read once); only
    the matching is redone. Nothing is rendered unless some schedule mark is
    still to be proven, and a tag whose label is text is never read twice."""
    none = {"symbols": [], "unread": [], "other": [], "blank": []}
    if not TAG_OCR_ENABLED:
        return none
    marks = all_marks(fams)
    if not marks:
        return none
    from lib import plan_tag_ocr as pto
    from lib import plan_tag_symbols as pts
    reads = getattr(page, "_tag_ocr_cache", None)
    shared = getattr(page, "_tag_ocr_shared", None)     # (the pass's dict, this page's key) - see plan_glyph_pass.masked
    if reads is None and shared is not None:
        reads = shared[0].get((shared[1], pto.RENDER_DPI))
    if reads is None:
        boxes, _note = pts.word_frame(page)
        if boxes is None:                       # words and drawings not in one frame: nothing is read
            return none
        reads = pto.read_page_tags(page, [(b[1], b[2], b[3], b[4]) for b in boxes])
        if shared is not None:
            shared[0][(shared[1], pto.RENDER_DPI)] = reads
    if getattr(page, "_tag_ocr_cache", None) is None:
        try:
            page._tag_ocr_cache = reads
        except Exception:
            pass
    return pto.ocr_symbols(reads, marks)


#: Where the pass keeps the schedules it READ OFF A SHEET (page_schedules): an
#: elevation-style schedule has no stored schedule record, so without this the
#: takeoff and the count gate - which build the families from stored records
#: at question time - would never see the door and window families the pass
#: counted. One set a project, replaced whole by each pass (like set health).
SCHEDULE_COLLECTION = "plan_opening_schedules"


def page_schedules(pages: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any]
                   ) -> Tuple[List[Dict[str, Any]], List[str]]:
    """(schedule records, notes) from ELEVATION-STYLE schedule sheets: sheets
    titled as a door/window schedule whose text carries one mark per panel
    (lib.plan_schedule_marks.read_panels). One record per kind, in the shape
    families() takes (`form` set, `marks` given), each with the shape its own
    plan tag is drawn in (`shapes`, from the sheet: the non-table bubble that
    prints the mark). A sheet that cannot be read is said in `notes`, and
    writes nothing: the stored schedule records stay what they are."""
    from lib import plan_tag_symbols as pts
    from lib.plan_extract import TIER_OCR_FREEFORM, TIER_TEXT_LAYER

    marks: Dict[str, Dict[str, List[str]]] = {}
    shapes: Dict[str, Dict[str, str]] = {"door": {}, "window": {}}
    sizes: Dict[str, Dict[str, Any]] = {"door": {}, "window": {}}
    by_ocr: set = set()
    facts: Dict[str, Dict[str, Any]] = {}        # what each captioned panel says of its unit
    sheets: Dict[str, str] = {}
    notes: List[str] = []
    seen: Dict[str, str] = {}
    for p in pages:
        title = str(p.get("sheet_title") or "")
        if not SCHEDULE_PAGE_TITLE.search(title):
            continue
        where = p.get("sheet_number") or f"{p.get('file_name')} p{p.get('page_number')}"
        try:
            pg = open_page(p)
            boxes, note = pts.word_frame(pg)
            if boxes is None:
                notes.append(f"{where}: {note}")
                continue
            read = psm.read_panels(boxes)
            if not read["marks"] and TAG_OCR_ENABLED:
                # a schedule whose type bubbles are a PICTURE (109 Legion's A-402): read
                # by OCR, fail closed, and proven against the plans' tags like any other
                from lib import plan_tag_ocr as pto
                got = pto.read_schedule_bubbles(pg, boxes)
                if got["marks"]:
                    read = {"marks": got["marks"], "kinds": got["kinds"], "why_not": None}
                    by_ocr.add(where)
                    if got["unread"]:
                        notes.append(f"{where} ({title}): {len(got['unread'])} type bubble(s) drawn as a "
                                     f"picture could not be read and are not used")
            if not read["marks"]:
                notes.append(f"{where} ({title}): {read['why_not']}")
                continue
            syms = pts.tag_symbols(pg, boxes=boxes)["symbols"]
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("schedule sheet %s failed: %r", where, e)
            notes.append(f"{where}: not read ({type(e).__name__})")
            continue
        # (circles in a row head the panels of an elevation sheet: a mark drawn in another outline too has its tag's there)
        heads = {id(s) for _axis, row in pts.circles_in_rows(syms) for s in row}
        votes = {**pts.shape_votes(syms, read["marks"]),
                 **pts.shape_votes([s for s in syms if id(s) not in heads], read["marks"])}
        try:
            from lib import plan_covered_tags as pcov
            sz = pcov.schedule_sizes(boxes, syms, read["marks"])
        except Exception as e:                      # a size is only ever extra proof
            log.exception("schedule sizes on %s not read: %r", where, e)
            sz = {}
        for m in read["marks"]:
            kind = read["kinds"].get(m)
            if kind is None:
                notes.append(f"{where}: {m} is a panel mark but the sheet does not say "
                             f"whether it is a door or a window: not used")
                continue
            if m in seen:
                notes.append(f"{m} is printed on both {seen[m]} and {where}: not used")
                seen[m] = None
                continue
            seen[m] = where
            facts.update({e["mark"]: e for e in read.get("entries") or [] if e["mark"] == m and "unit" in e})
            marks.setdefault(kind, {}).setdefault(where, []).append(m)
            v = votes.get(m) or {}
            if len(v) == 1:
                shapes[kind][m] = next(iter(v))
            if m in sz:
                sizes[kind][m] = list(sz[m])
            sheets.setdefault(kind, p.get("sheet_number") or title)
    out = []
    for kind, by_sheet in marks.items():
        ms = [m for ms_ in by_sheet.values() for m in ms_ if seen.get(m)]
        if ms:
            out.append({"name": f"{kind.upper()} SCHEDULE", "columns": [], "rows": [],
                        "tier": TIER_OCR_FREEFORM if set(by_sheet) <= by_ocr else TIER_TEXT_LAYER,
                        "sheet_number": sheets[kind],
                        "form": "panels_ocr" if set(by_sheet) <= by_ocr else "panels_text",
                        "marks": ms, "qty": {},
                        "shapes": {m: shapes[kind][m] for m in ms if m in shapes[kind]},
                        "sizes": {m: sizes[kind][m] for m in ms if m in sizes[kind]},
                        "read_from": sorted(by_sheet)})
            for key, got in (("units", {m: facts[m]["unit"] for m in ms if m in facts and facts[m]["unit"]}),
                             ("types", {m: facts[m]["type"] for m in ms if m in facts and facts[m]["type"]}),
                             ("size_not_read", {m: facts[m]["unit_said"] for m in ms
                                                if m in facts and not facts[m]["unit"]})):
                if got:                     # only a captioned panel says these
                    out[-1][key] = got
            from_picture = [m for w in by_sheet if w in by_ocr for m in by_sheet[w] if seen.get(m)]
            if from_picture and not set(by_sheet) <= by_ocr:     # text sheets and picture sheets: row by row
                out[-1]["picture_marks"] = from_picture
    drawn = schedule_outlines(pages, open_page)
    if drawn:
        out.append(drawn)
    return out, notes


def schedule_outlines(pages: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any]) -> Optional[Dict[str, Any]]:
    """The outline each mark's tag is DRAWN in on the set's own door/window schedule sheets (whatever the schedule's form: a
    table's bubbles too), as a record families() reads; None when no sheet shows one. A mark drawn two ways has none. It is
    used to ASK more carefully and to prove an outline side, never to count."""
    from lib import plan_tag_symbols as pts
    from lib.plan_extract import TIER_TEXT_LAYER
    seen: Dict[str, set] = {}
    for p in pages:
        if not SCHEDULE_PAGE_TITLE.search(str(p.get("sheet_title") or "")):
            continue
        try:
            pg = open_page(p)
            for s in tag_symbols_of(pg)["symbols"]:
                if s.get("table"):
                    continue
                geom, _layer = outline_look(pg, s["x"], s["y"])
                if geom:
                    seen.setdefault(str(s["text"]).upper(), set()).add(geom)
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("schedule sheet outlines not read: %r", e)
    one = {m: next(iter(v)) for m, v in seen.items() if len(v) == 1}
    if not one:
        return None
    return {"name": "TAG OUTLINES", "outlines": one, "marks": [], "columns": [], "rows": [], "qty": {}, "form": "outlines",
            "tier": TIER_TEXT_LAYER, "sheet_number": None}


#: this much of an outline's marks stand at doors drawn as their schedule says, and this much more than any other's
OUTLINE_AT_DOORS, OUTLINE_LEAD = 0.6, 0.2


def _outline_at_doors(by_page: Sequence[Tuple[Any, Sequence[Dict[str, Any]]]], marks: set,
                      widths: Dict[str, float]) -> Tuple[Optional[str], set]:
    """(the outline whose `marks` stand at the drawn doors, each the nearest mark of a door that is drawn as wide as the
    schedule says that mark is (`widths`), None when no door is read or two outlines do as well; the outlines whose marks
    stand at no such door, on plans whose doors are all read)."""
    from lib import plan_door_leaves as dl, plan_plan_tags as ppt, plan_tag_symbols as pts
    says: Counter = Counter()
    clear: Counter = Counter()                              # the marks on the plans whose doors are read, an outline each
    all_: Counter = Counter()
    for pg, symbols in by_page:
        mine = [s for s in symbols if s["text"] in marks and not s.get("table") and not s.get("grid")]
        try:
            boxes = pts.word_frame(pg)[0] or []
            ppi = dl.page_scale(pg, boxes)
            found = dl.openings(pg, boxes, ppi) if mine and ppi else []
        except Exception as e:                      # the doors are one more witness: without them the mark stays refused
            log.exception("doors not read for the marks' outline: %r", e)
            continue
        if not found:
            continue
        all_.update(s["shape"] for s in mine)
        read = ppt.read_doors(pg, mine, sorted(marks))["found"]
        if read and ppt.understood(read):
            clear.update(s["shape"] for s in mine)
        at: Dict[int, List[int]] = defaultdict(list)            # each mark at its nearest door
        for k, s in enumerate(mine):
            d, i = min((dl._reach(o, (s["x"], s["y"]), ppi), i) for i, o in enumerate(found))
            if d <= dl.TAG_REACH_IN * ppi:
                at[i].append(k)
        for i, ks in at.items():
            fit = [k for k in ks if (w := widths.get(mine[k]["text"])) is None
                   or dl.drawn_as(found[i], w) and not dl.other_size(found[i], w, ppi)]
            if fit:
                s = mine[min(fit, key=lambda k: dl._reach(found[i], (mine[k]["x"], mine[k]["y"]), ppi))]
                says[s["shape"]] += 1
    share = sorted(((says[z] / n, says[z], z) for z, n in all_.items()), reverse=True)
    away = {z for z, n in clear.items() if n == all_[z] and not says[z]}
    if not share or share[0][0] < OUTLINE_AT_DOORS or share[0][1] < 2:
        return None, away
    return (share[0][2] if len(share) == 1 or share[0][0] - share[1][0] >= OUTLINE_LEAD else None), away


def included_pages(refused: Sequence[Tuple[Dict[str, Any], str]], track: str, answers: Optional[Dict[str, str]]
                   ) -> List[Dict[str, Any]]:
    """The plans in no drawing set that a person said to count (`run_openings` reads them): a mark is proven on them as on
    any other plan of the set."""
    from lib import plan_set_questions as psq
    project_id = next((p.get("project_id") for p, _w in refused if p.get("project_id")), None)
    ids = {str(pg.get("page_id")) for q in psq.detect(project_id, track, refused)
           if (answers or {}).get(q["id"]) == psq.INCLUDE for pg in q["pages"]}
    return [p for p, _why in refused if str(p.get("page_id")) in ids]


def prove_marks(fams: Dict[str, Dict[str, Any]], plans: Sequence[Any], legends: Sequence[Any] = ()) -> List[Dict[str, Any]]:
    """Prove each family's marks against the tag symbols the PLANS draw, and
    settle each mark's symbol shape. Changes `fams` (tags removed, `shapes`
    set, `unproven` listed) and returns set-health items.

    A mark is proven when its label is printed in a tag symbol on a plan. Its
    SHAPE is the one the schedule sheet draws it in (`shapes`, from
    page_schedules) or, when the schedule shows none, the one shape the plans
    draw it in. Two shapes with no schedule bubble to choose between them
    refuse the mark (588's W1 is a wall type in a diamond and a window type in
    a hexagon). A bare-number mark is accepted only when the schedule drew its
    symbol, or the set's legend does (lib.plan_tag_legend, on the plans and on
    `legends`): a number alone is also a dimension and a room number.

    Only LAYERLESS plans are read for symbols, and only families that need the
    proof (a form the original reading did not take, or any family on a
    layerless plan): a plan with door/window layers is read by its layers, as
    before."""
    from lib import plan_tag_symbols as pts

    health: List[Dict[str, Any]] = []
    layerless = []
    from lib.plan_legend_samples import without_samples
    for pg in plans:
        try:
            pg = without_samples(pg)
            if not any(IDEN_LAYER.search(d.get("layer") or "") or _symbol_kind(d.get("layer") or "")
                       for d in pg.drawings):
                layerless.append(pg)
        except Exception as e:
            log.exception("plan not read for tag symbols: %r", e)
    if not layerless:
        return health
    from lib import plan_mark_outlines as pmo
    from lib import plan_tag_legend as ptl
    try:
        ptl.read_by_legend(layerless, legends, fams)
    except Exception as e:                          # the legend is one more proof: without it a mark stays as it was
        log.exception("tag legend not used: %r", e)
    pmo.extend(layerless, fams)     # a mark in its family's own outline is a tag, however the outline was drawn
    ptl.without_samples(layerless)
    ptl.share(layerless)
    allsyms: List[Dict[str, Any]] = []
    listed = {str(t) for f in fams.values() for t in [*(f.get("tags") or []), *(f.get("numeric") or [])]}
    by_page: List[Tuple[Any, List[Dict[str, Any]]]] = []
    why: List[str] = []
    empty = 0
    ocr_read = ocr_unread = 0
    ocr_ran = False
    for pg in layerless:
        got = tag_symbols_of(pg)
        if got["why"]:
            why.append(got["why"])
        syms = [pts.as_marked(s, listed) for s in got["symbols"]]
        allsyms += syms
        by_page.append((pg, syms))
        empty += got.get("empty") or 0
        if not got["why"]:
            try:
                o = ocr_symbols_of(pg, fams)
            except Exception as e:                  # the OCR lane never sinks the proof
                log.exception("tag OCR failed: %r", e)
                o = {"symbols": [], "unread": [], "other": []}
            allsyms += o["symbols"]
            ocr_read += len(o["symbols"])
            ocr_unread += len(o["unread"])
            ocr_ran = ocr_ran or bool(o["symbols"] or o["unread"] or o["other"])
    # a mark printed on a LAYERED plan's opening-tag layer is a tag already (one roof plan drawn without
    # layers must not unprove every mark of a set whose floors have them)
    layered = {pts.as_marked(t, listed)["text"] for pg in plans if pg not in layerless for t in read_tags(pg) if not t["legend"]}
    for name, f in sorted(fams.items()):
        if not f["tags"] and not f.get("numeric"):
            continue
        votes = pts.shape_votes(allsyms, list(f["tags"]) + list(f.get("numeric") or []))
        have = dict(f.get("shapes") or {})
        keep, unproven, shapes = [], [], {}
        # (a mark of letters and digits that a plan does print, as text in no tag: it is not said to be on no plan)
        bare = [t for t in f["tags"] if not votes.get(t) and re.search(r"[A-Z]", t) and re.search(r"\d", t)]
        printed: set = set()
        for pg in layerless if bare else ():
            regions = pts.proven_schedule_regions(pg)
            printed |= {t for t, ps in pts.printed_places(pg, bare).items() if any(
                not pts.in_proven_region((t, x - 1, y - 1, x + 1, y + 1, "ltr"), regions) for x, y in ps)}
        # THE FAMILY'S OWN OUTLINE: a schedule's marks are drawn in one. Where a wall type or a note prints one of them in
        # another, the outline that stands at the drawn doors is the doors' mark
        main, away = _outline_at_doors(by_page, set(votes), f.get("widths") or {}) if schedule_kind(name) == "door" \
            and not have and len({sh for v in votes.values() for sh in v}) > 1 else (None, set())
        for t in list(f["tags"]) + list(f.get("numeric") or []):
            v = votes.get(t) or {}
            numeric = t in (f.get("numeric") or [])
            exp = have.get(t)
            by_legend = (f.get("by_legend") or {}).get(t)
            in_a_row = not v and exp in (None, "circle") and re.fullmatch(r"[A-Z]+-?\d+[A-Z]?", t) and any(
                s["text"] == t and s.get("grid") for s in allsyms)
            if t in layered and not numeric:
                keep.append(t)
                if exp is not None or len(v) == 1 or in_a_row:
                    shapes[t] = exp if exp is not None else next(iter(v)) if v else "circle"
            elif in_a_row:
                # ITS ONLY TAGS STAND IN A ROW OF CIRCLES, as gridline bubbles do. A letter with a number is seldom a gridline:
                # the places stay in the census and a person is asked. A letter or a number alone is not taken.
                keep.append(t)
                shapes[t] = "circle"
            elif exp is not None:
                if v.get(exp):
                    keep.append(t)
                    shapes[t] = exp
                else:
                    unproven.append((t, by_legend or f"the schedule draws it as a {exp} but no plan prints it in one"))
            elif by_legend and (numeric or v):
                unproven.append((t, by_legend))
            elif numeric:
                unproven.append((t, "a bare number is also a dimension and a room number, and the "
                                    "schedule does not draw its tag symbol, so a plan tag cannot "
                                    "be told from either"))
            elif main and not v.get(main) and v:
                unproven.append((t, f"the door marks on the plans stand in a {main} at the drawn doors, and this one is only "
                                    f"printed in a {next(iter(v))}"))
            elif main and v.get(main):
                keep.append(t)
                shapes[t] = main
            elif len(v) == 1 and next(iter(v)) in away:
                unproven.append((t, f"the marks of this schedule are printed in more than one outline, and no door of its "
                                    f"width stands at any that is in a {next(iter(v))}"))
            elif len(v) == 1:
                keep.append(t)
                shapes[t] = next(iter(v))
            elif len(v) > 1:
                unproven.append((t, "drawn in " + " and ".join(f"{n} {sh}" for sh, n in sorted(v.items()))
                                 + " symbols, and the schedule shows none of them"))
            elif t in printed:
                unproven.append((t, "it is printed on a plan as text, in no tag that could be read"))
            else:
                unproven.append((t, plan_picture_tags.unread_mark(layerless, t) or "no plan prints it in a tag symbol" + (
                    f" (OCR read {ocr_read} tag labels on the plans and left {ocr_unread} unread; "
                    f"none of them is {t})" if ocr_ran else
                    f" ({empty} tag-shaped outlines on the plans hold no text in the PDF's text "
                    f"layer: their labels are drawn as outlines and cannot be read without OCR)"
                    if empty >= 5 else "")))
        f["tags"] = keep
        f["shapes"] = shapes
        f["unproven"] = unproven
        f["proof"] = True
        for t, why_ in unproven:
            health.append({"kind": "schedule_tag_not_proven", "sheet": f.get("sheet"), "subject": t,
                           "family": name,
                           "detail": f"{t} ({name}): in the schedule, but not counted - {why_}"})
    if ocr_ran:
        health.append({"kind": "tag_labels_read_by_ocr", "sheet": None, "subject": "plans",
                       "detail": f"{ocr_read} tag label(s) drawn as outlines were read by OCR "
                                 f"(two renders agreeing, spelled as a schedule mark) and "
                                 f"{ocr_unread} tag outline(s) were left UNREAD, not counted as any type"})
    for w in sorted(set(why)):
        health.append({"kind": "tag_symbols_not_read", "sheet": None, "subject": "plans",
                       "detail": f"tag symbols on a plan could not be read: {w}"})
    return health


def with_covered_tags(page, got: Dict[str, Any], fams: Dict[str, Dict[str, Any]],
                      family_of: Dict[str, str]) -> Dict[str, Any]:
    """`got` with the covered tags of lib.plan_covered_tags proven and added to its symbols (a new dict: the page's cached
    read is left as it is). A place is tried when the text layer prints a mark of a schedule that gave it a size and NO
    symbol that would be counted stands there (none at all, a symbol in a shape the schedule does not draw it in, or one
    that read as a table row). A proven place replaces the uncounted symbol it stood on. Nothing is added otherwise."""
    sizes = {t: tuple(v) for f in fams.values() for t, v in (f.get("sizes") or {}).items() if t in family_of}
    if not sizes or got.get("why"):
        return got
    try:
        from lib import plan_covered_tags as pcov
        from lib import plan_spot_questions as psq
        from lib import plan_tag_symbols as pts
        mine = {t: f.get("shapes", {}).get(t) for f in fams.values() for t in f["tags"]}
        good = [s for s in got["symbols"] if not s.get("table") and not s.get("grid") and s["shape"] == mine.get(s["text"])]
        places: Dict[str, List[Tuple[float, float]]] = {}
        for t, ws in pts.printed_places(page, sorted(sizes), tables=True).items():
            for x, y in ws:
                if not any(s["text"] == t and s["box"][0] - 3 <= x <= s["box"][2] + 3
                           and s["box"][1] - 3 <= y <= s["box"][3] + 3 for s in good):
                    places.setdefault(t, []).append((x, y))
        if not places:
            return got
        proven = pcov.prove(page, good, places, sizes, cover_of=psq.cover_of)
        # A TEXT-LAYER WORD ALONE IS A TAG (ruling 2026-12-21, every mark): a standalone word that is exactly the mark, its
        # own schedule-size label beside it, in no table, no competing claimant. Tried on every place; the door proof above
        # stays for the places with no such word.
        try:
            from lib import plan_doors as PD
            from lib import plan_unlisted_tags as pun
            wboxes, _n = pts.word_frame(page)
            wppi = pcov.page_ppi(wboxes) if wboxes else None
            if wppi:
                wlabels = PD.opening_size_labels(wboxes)
                words = pun.word_tags(page, wboxes, wppi, wlabels, places, got["symbols"], set(sizes),
                                      lambda x, y: pun.label_size_at(wlabels, wppi, x, y), sizes)
                have_ = {(s["text"], round(s["x"], 1), round(s["y"], 1)) for s in proven["symbols"]}
                for k_, w_ in words.items():
                    if k_ not in have_:
                        w_["covered"] = True
                        w_["how"] = (f"its mark is printed as a standalone word with its own size label "
                                     f"({w_['printed_size'][0]:g}\" x {w_['printed_size'][1]:g}\") beside it; no outline read")
                        w_["box"] = tuple(w_["box"])
                        proven["symbols"].append(w_)
        except Exception as e:                      # a failure leaves the place to the door proof alone
            log.exception("text-layer word tags not proven: %r", e)
        if not proven["symbols"]:
            return got
        for s in proven["symbols"]:
            s["shape"] = mine.get(s["text"]) or s["shape"]
        gone = [s for s in got["symbols"] if any(
            s["text"] == p["text"] and s["box"][0] - 3 <= p["x"] <= s["box"][2] + 3
            and s["box"][1] - 3 <= p["y"] <= s["box"][3] + 3 for p in proven["symbols"])]
        return dict(got, symbols=[s for s in got["symbols"] if not any(s is g for g in gone)] + proven["symbols"])
    except Exception as e:                          # extra proof only: a failure leaves the place refused, as before
        log.exception("covered tags not proven: %r", e)
        return got


def _listed(fams: Dict[str, Dict[str, Any]], family_of: Dict[str, str]) -> set:
    """Every mark the schedules list, those that are bare numbers and those not proven on a plan too."""
    return {*family_of, *(str(t) for f in fams.values() for t in [
        *(f.get("listed") or []), *(f.get("numeric") or []), *(u[0] for u in f.get("unproven") or [])])}


def with_listed(run: Dict[str, Dict[str, Any]], fams: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The families that are read off a plan, each knowing ("listed") the marks of the schedules that are not: a mark over a
    hardware set is known by its schedule, whichever that is."""
    every = sorted(_listed(fams, {str(t): n for n, f in fams.items() for t in f.get("tags") or []}))
    return {n: dict(f, listed=every) for n, f in run.items()}


def layerless_records(page, fams: Dict[str, Dict[str, Any]], family_of: Dict[str, str], units,
                      unplaced_reason: Optional[str]) -> Dict[str, Any]:
    """floor_records for a plan with no door/window layers: one RESOLVED row
    for each tag symbol that prints a proven mark in the shape the schedule
    (or the plans) give it - a label in a table row, a gridline bubble and a
    different shape of the same label are not it. PLACEMENT IS ALWAYS REFUSED:
    a tag stands beside its opening, not on it, and which apartment a tag
    belongs to is not proven.

    WHAT THIS DOES NOT PROVE: an opening that has no tag. The row says it
    counts a tag, and the pass records the limit as set health."""
    from lib import plan_tag_symbols as pts
    got = tag_symbols_of(page)
    got = dict(got, symbols=[pts.as_marked(s, _listed(fams, family_of)) for s in got["symbols"]])
    got = with_covered_tags(page, got, fams, family_of)
    recs: Dict[str, List[Dict[str, Any]]] = {n: [] for n in fams}
    orphans: List[Dict[str, Any]] = []
    if got["why"]:
        return {"records": recs, "orphans": [], "legend": [], "untagged": [], "unreadable": [],
                "refused_reason": got["why"]}
    why = unplaced_reason or "refused: no membership map"
    mine = {t: f.get("shapes", {}).get(t) for f in fams.values() for t in f["tags"]}
    prefixes = {}
    for t, sh in mine.items():
        m = re.match(r"^([A-Z]+)(-?)\d", t)
        if m and sh:
            prefixes.setdefault((m.group(1), m.group(2), sh), t)
    try:
        ocr = ocr_symbols_of(page, fams)
    except Exception as e:                          # the OCR lane never sinks the floor
        log.exception("tag OCR failed: %r", e)
        ocr = {"symbols": [], "unread": [], "other": []}
    for s in sorted(list(got["symbols"]) + ocr["symbols"], key=lambda s: (s["y"], s["x"])):
        t = s["text"]
        if s.get("table") or s.get("grid"):
            continue
        fam = family_of.get(t)
        if fam is None:
            if s.get("door_number"):
                orphans.append({"text": t, "x": s["x"], "y": s["y"], "box": s["box"]})
                continue
            for u in unlisted_in(t, family_of) or [t]:
                m = re.match(r"^([A-Z]+)(-?)\d+[A-Z]?$", u)
                if m and ((m.group(1), m.group(2), s["shape"]) in prefixes or any(mine.get(r) == s["shape"] for r in relatives_of(u, family_of))) \
                        and not compound_marks(t, family_of):
                    orphans.append({"text": u, "x": s["x"], "y": s["y"], "box": s["box"]})
            continue
        if mine.get(t) != s["shape"]:
            continue
        if is_legend_sample(page, s["x"], s["y"], s["box"]):
            continue                                    # the census keeps its place: a person is asked
        how = (f"{COUNT_CONFIRMED_NOTE if LAYERLESS_COUNT_CONFIRMED else 'counted, not confirmed; placement not proven'}: counted from its {s['shape']} tag symbol (this PDF draws "
               f"no door/window layers, so the opening itself is not drawn separately)")
        if s.get("covered"):
            how = (f"{COUNT_CONFIRMED_NOTE if LAYERLESS_COUNT_CONFIRMED else 'counted, not confirmed; placement not proven'}: "
                   f"{s['how']}")
        if s.get("ocr"):
            how += (f"; its label is drawn as outlines, not text, and was read by OCR "
                    f"('{s['ocr_read']}', several renderings agreeing); some tags on the sheet may be unread, so this is a minimum")
        recs[fam].append({"label_at": (s["x"], s["y"]), "label_box": tuple(s["box"]),
                          "label_text": t, "symbol_at": (s["x"], s["y"]),
                          "symbol_bbox": tuple(s["box"]), "at_arch": None, "tag": t, "unit": None,
                          "glyph_status": (ptal.RESOLVED if LAYERLESS_COUNT_CONFIRMED else ptal.UNREAD),
                          "placement": "refused", "count_confirmed": LAYERLESS_COUNT_CONFIRMED, "count_basis": "tag_symbol_ocr" if s.get("ocr") else "tag_symbol_covered" if s.get("covered") else "tag_symbol",
                          "how": how, "reason": f"{why}; {how}"})
    # EVERY PRINTED PLACE IS COUNTED OR THE MARK IS REFUSED AND ASKED (the same census guard as the layered path). A tag
    # drawn under a dimension or half under another symbol, a row the table test set aside, a different shape of the label,
    # a gridline bubble: each is a place a person settles, never one the app excuses.
    census = layered_census(page, fams, family_of, recs, [])
    from lib import plan_mark_outlines as pmo
    pmo.fold_pairs(page, recs, fams, census["table"])        # a double door tagged over each leaf is one door
    unlisted = unlisted_marks(page, got, fams, orphans)
    return {"records": recs, "orphans": orphans, "legend": [], "untagged": [], "unreadable": [],
            "tag_symbols": True, "count_refused": census["refused"], "count_numbers": census["numbers"],
            "census": census["table"], "unlisted": unlisted,
            "also_in": _named_with_others(page, {o["text"] for o in orphans}, family_of),
            "ocr_read": len(ocr["symbols"]), "ocr_unread": ocr["unread"],
            "ocr_other": sorted({o["text"] for o in ocr["other"] if o.get("text")})}


def unlisted_marks(page, got: Dict[str, Any], fams: Dict[str, Dict[str, Any]], orphans: Sequence[Dict[str, Any]]
                   ) -> Dict[str, Dict[str, Any]]:
    """{mark: proof} for each tag the plans print in a schedule tag's shape that NO schedule lists (the orphans), proven
    by lib.plan_unlisted_tags (every printed place has its tag outline, ONE drawn door and the size printed beside it).
    Read only: the orphans, the refusals and the counts of the listed tags are untouched; a mark not proven carries its
    reason and keeps today's wording downstream."""
    marks = sorted({o["text"] for o in orphans})
    if not marks or got.get("why"):
        return {}
    try:
        from lib import plan_spot_questions as psq
        from lib import plan_unlisted_tags as pun
        sizes = {t: tuple(v) for f in fams.values() for t, v in (f.get("sizes") or {}).items() if t in f["tags"]}
        syms = [s for s in got["symbols"] if not s.get("table") and not s.get("grid")]
        return pun.prove_page(page, syms, marks, sizes, cover_of=psq.cover_of)
    except Exception as e:                          # extra proof only: a failure leaves the mark uncounted, as before
        log.exception("unlisted tags not proven: %r", e)
        return {}


def unlisted_layered(page, orphans: Sequence[Dict[str, Any]], named: Sequence[Dict[str, Any]],
                     fams: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """unlisted_marks for a plan with door/window layers: only the proof that needs no drawn opening (every printed place is a
    read tag; the printed sizes beside them, when there are any, must be one size). A read tag here is a closed outline round the word in a shape the set draws its listed tags in."""
    marks = sorted({o["text"] for o in orphans})
    if not marks or not _has_word_boxes(page):
        return {}
    try:
        from lib import plan_tag_symbols as pts
        from lib import plan_unlisted_tags as pun
        shapes = {g for f in fams.values() for g in (f.get("outlines") or {}).values() if g}
        shapes |= {outline_look(page, t["x"], t["y"])[0] for t in named}
        shapes.discard("")
        symbols = []
        for o in orphans:
            geom = outline_look(page, o["x"], o["y"])[0]
            if geom in shapes:
                symbols.append({"text": o["text"], "box": tuple(o["box"]), "shape": geom, "table": False})
        printed = pts.printed_places(page, marks, tables=True)
        from lib import plan_covered_tags as pcov
        from lib import plan_doors as PD
        boxes = pts.word_frame(page)[0]
        ppi = pcov.page_ppi(boxes)
        labels = PD.opening_size_labels(boxes) if ppi else []
        out = {}
        for m in marks:
            got = pun._read_tags_only(page, symbols, m, printed.get(m) or [],
                                      lambda x, y: pun.label_size_at(labels, ppi, x, y) if ppi else None)
            if got:
                out[m] = got
        return out
    except Exception as e:                          # extra proof only: a failure leaves the mark uncounted, as before
        log.exception("unlisted tags not proven: %r", e)
        return {}


def _unlisted_fields(got: Dict[str, Any], mark: str, page: Dict[str, Any], fams: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """What the plan_tag_not_in_schedule item carries when its mark is proven: the count on this sheet, the size the
    drawing prints, and where each one is (so a picture can be made)."""
    u = (got.get("unlisted") or {}).get(mark)
    if not u or u.get("why") or not u.get("proven"):
        return {"unlisted_why": (u or {}).get("why")} if u else {}
    size = [u["size"][0], u["size"][1]] if u.get("size") else None
    also = sorted(set((got.get("also_in") or {}).get(mark) or []))
    return {"family": sibling_family(mark, fams or {}), **({"also_in": also} if also else {}),
            "proven": {"count": u["proven"], "size": size,
                       "basis": ("counted from the plans: each tag proven by its drawn door and the size printed beside it"
                                 if size else "counted from the plans: every printed place is a read tag; size not shown"),
                       "places": [{"x": round(x, 1), "y": round(y, 1), "box": [round(b, 1) for b in bx]} for x, y, bx in u["places"]],
                       "file_id": str(page.get("file_id")), "file_hash": page.get("file_hash"),
                       "page_number": page.get("page_number")}}


def _more(got, c_) -> int:
    """How many more times the plan prints the tag than a symbol was read for: printed - read, so the figures in the
    same sentence add up."""
    n = (got.get("count_numbers") or {}).get(c_["tag"]) or {}
    if n.get("printed") is not None and n.get("symbols_read") is not None:
        return int(n["printed"]) - int(n["symbols_read"])
    return c_["printed_unseated"]


def known_marks(fams: Dict[str, Dict[str, Any]]) -> set:
    """Every mark a door or window schedule lists, however far its count got: none of them is "not in the schedule"."""
    return {str(t) for f in fams.values() for t in [*(f.get("tags") or []), *(f.get("numeric") or []), *(f.get("ambiguous") or []),
                                                    *(u[0] for u in f.get("unproven") or []), *(f.get("widths") or {})]}


def _two_schedules(fams: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Set health for the marks two schedules both list: what is counted of them, and what is not."""
    out = []
    for name, f in sorted(fams.items()):
        for t in f.get("ambiguous") or []:
            others = (f.get("shared") or {}).get(t) or []
            kinds = {(fams.get(n) or {}).get("kind") for n in others}
            if len(others) == 1 and f.get("kind") == "window" and kinds == {"door"}:
                said = (f"{t} is in the {others[0].lower()} and in the {name.lower()}: its doors are told by the doors drawn at "
                        f"them, and its windows are not counted - count the windows marked {t} by hand")
            elif len(others) == 1 and f.get("kind") == "door" and kinds == {"window"}:
                said = (f"{t} is in the {name.lower()} and in the {others[0].lower()}, and no door tag proven to be its own was "
                        f"read, so it is not counted - count the doors marked {t} by hand")
            else:
                said = (f"{t} is listed by more than one door/window schedule; it is counted in none - state no count of {t}")
            out.append({"kind": "tag_in_two_schedules", "sheet": f.get("sheet"), "subject": t, "family": name, "detail": said})
    return out


def _numbered_windows(fams: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A window schedule whose marks are bare numbers, on plans prove_marks does not read: each mark is said, as it says
    them. (A door's number is told by the doors drawn: lib.plan_plan_tags.)"""
    return [{"kind": "schedule_tag_not_proven", "sheet": f.get("sheet"), "subject": t, "family": name,
             "detail": f"{t} ({name}): in the schedule, but not counted - a bare number is also a dimension and a room number, "
                       f"so a window tag cannot be told from either"}
            for name, f in sorted(fams.items()) if f.get("kind") == "window"
            for t in f.get("numeric") or [] if t not in {u[0] for u in f.get("unproven") or []} | set(f.get("tags") or [])]


def _plans_not_read(refused: Sequence[Tuple[Dict[str, Any], str]], track: str) -> List[Dict[str, Any]]:
    """The floor plans that were refused, of a set with no door or window schedule: no line of a schedule says so there."""
    from lib import plan_plan_tags
    return [{"kind": plan_plan_tags.KIND, "sheet": str(p.get("sheet_number") or f"{p.get('file_name')} p{p.get('page_number')}"),
             "page_id": p.get("page_id"), "subject": "(all)", "track": track, "class": "untagged", "kind_of": "door", "count": 0,
             "counted": False, "mark": None, "floor": str(p.get("sheet_title") or ""), "levels": [], "why": str(why),
             "detail": "doors with no tag were not counted here: this sheet has a floor plan that was not read, so its doors are in "
                       "no number. Count this sheet's doors by hand"} for p, why in refused]


def _count_refused_health(got, sheet, track) -> List[Dict[str, Any]]:
    return [{"kind": "tag_count_refused", "sheet": sheet, "subject": c_["tag"], "track": track,
             "counted": int((got.get("count_numbers") or {}).get(c_["tag"], {}).get("symbols_read") or 0),
             "detail": f"{c_['tag']} on {sheet} ({track} set): not confirmed - the text layer prints it "
                       f"{_more(got, c_)} more time(s) than a tag symbol was read for "
                       f"({(got.get('count_numbers') or {}).get(c_['tag'], {}).get('symbols_read', 0)} tag "
                       f"symbol(s) read, "
                       f"{(got.get('count_numbers') or {}).get(c_['tag'], {}).get('printed')} printed "
                       f"outside tables; a tag under a dimension, under "
                       f"another symbol, or in a shape not read); a short count is not shown as confirmed"
                       + (f"; not one of them stands in its tag: {said}" if (said := (got.get("count_numbers") or {})
                                                                            .get(c_["tag"], {}).get("elsewhere")) else "")}
            for c_ in got.get("count_refused") or []]


# ── one floor ──────────────────────────────────────────────────────────────

def floor_records(page, fams: Dict[str, Dict[str, Any]], units=None,
                  unplaced_reason: Optional[str] = None) -> Dict[str, Any]:
    """Every opening on one plan: {"records": {family: [record]}, "orphans",
    "legend", "untagged", "unreadable"}. A record is plan_takeoff.run_takeoff's
    shape, so plan_emit.glyph_rows writes it. `units` is the floor's
    plan_takeoff.Units, or None - then placement is refused with
    `unplaced_reason` (the floor is counted at sheet scope)."""
    from lib.plan_legend_samples import without_samples
    from lib.plan_sheet import _pts, symbol_objects

    page = without_samples(page)                # the door a legend draws to explain itself is no door
    family_of = {t: n for n, f in fams.items() for t in f["tags"]}
    objs = []
    for o in symbol_objects(page):
        k = _symbol_kind(o.get("layer"))
        # A DOOR ON A REMOVAL LAYER IS NOT A DOOR (ruling 109, 2026-10-29):
        # A-DOOR-DEMO / A-GLAZ-DEMO ink is work to be removed. Offered as a
        # symbol, a demolished door with no tag was an UNREAD row that
        # refused its family's floor figures, and one beside a tag could be
        # that tag's door. It is removal ink (removal_layer_tags) only.
        if k and o.get("points") and not is_removal_layer(o.get("layer")):
            objs.append(dict(o, kind=k))
    if not objs and not any(IDEN_LAYER.search(d.get("layer") or "") for d in page.drawings) \
            and _has_word_boxes(page):
        # A PDF WITH NO DOOR/WINDOW LAYERS (most offices'): the tag symbols
        # are read from the text and outlines (lib.plan_tag_symbols)
        return layerless_records(page, fams, family_of, units, unplaced_reason)
    tags = read_tags(page)
    legend = [t for t in tags if t["legend"]]
    from lib import plan_tag_symbols as pts
    tags = [pts.as_marked(t, _listed(fams, family_of)) for t in tags if not t["legend"]]
    tags = split_stacked_tags(page, tags, family_of)
    unreadable = [t for t in tags if not t["text"]]
    orphans = [dict(t, text=u) for t in tags if t["text"] and t["text"] not in family_of and not compound_marks(t["text"], family_of)
               and not lettered_marks(t["text"], family_of) and not letters_in(t["text"], family_of) and not any(_says_several(t["text"], m) for m in family_of)
               and not _beside_a_word(page, t, family_of)
               for u in unlisted_in(t["text"], family_of) or [t["text"]]]        # "(2)D9" is a D9 tag, not a type of its own
    unlisted_tags = _not_widths(page, orphans)
    named = [t for t in tags if t["text"] in family_of]
    # the symbol beside each tag
    for t in named:
        rep: Dict[str, Any] = {}
        pos, n = psym.symbol_at_label((t["x"], t["y"]), objs, _pts(LABEL_SEARCH_IN),
                                      _pts(SYMBOL_SPAN_IN), label_boxes=[t["box"]],
                                      report=rep)
        t["symbol_at"] = tuple(pos) if pos is not None else None
        t["symbol_bbox"] = tuple(rep["bbox"]) if pos is not None and rep.get("bbox") else None
        t["symbol_pts"] = n
    # ONE SYMBOL, ONE TAG: the tag strictly nearest a symbol is its tag; a
    # tie names no owner, and every tag in it is contested
    every = [t for t in tags if t["text"]]
    for t in named:
        b = t.get("symbol_bbox")
        if b is None:
            t["owner"] = None
            continue
        ds = sorted(((_dist_to_box(u["x"], u["y"], b), i) for i, u in enumerate(every)))
        near = every[ds[0][1]]
        tie = len(ds) > 1 and ds[1][0] - ds[0][0] < 1e-6
        t["owner"] = t if (near is t and not tie) else (near if near is not t else
                                                         every[ds[1][1]])
    doors_ = [t for t, n in family_of.items() if fams[n]["kind"] == "door"]
    _at_leaders_end(page, named, doors_)
    # symbols no tag names: A-Door objects grown by touch, A-Glaz by 10 pt
    # a door whose tag no schedule lists has a tag all the same, when that mark is counted from the plans
    unlisted = unlisted_layered(page, unlisted_tags, named, fams)
    theirs: List[Any] = []
    for t in unlisted_tags:
        if not (unlisted.get(t["text"]) or {}).get("proven"):
            continue
        rep = {}
        pos, _n = psym.symbol_at_label((t["x"], t["y"]), objs, _pts(LABEL_SEARCH_IN), _pts(SYMBOL_SPAN_IN), label_boxes=[t["box"]], report=rep)
        if pos is not None and rep.get("bbox") and not any(
                _dist_to_box(u["x"], u["y"], rep["bbox"]) <= _dist_to_box(t["x"], t["y"], rep["bbox"]) for u in every
                if abs(u["x"] - t["x"]) > 0.5 or abs(u["y"] - t["y"]) > 0.5):
            theirs.append(tuple(rep["bbox"]))

    def no_tag_names():
        claimed = [t["symbol_bbox"] for t in named if t.get("symbol_bbox")] + theirs
        out = []
        for kind, pad in (("door", DOOR_LINK_PT), ("window", WINDOW_LINK_PT)):
            boxes = [psym._bbox(o["points"]) for o in objs if o["kind"] == kind]
            for c in _clusters(boxes, pad):
                if max(c[2] - c[0], c[3] - c[1]) < MIN_OPENING_PT:
                    continue
                if not any(_touch(c, b, 1.0) for b in claimed):
                    out.append({"kind": kind, "box": [round(v, 1) for v in c]})
        return out

    kinds = {t: fams[n]["kind"] for t, n in family_of.items()}
    while give_missed_symbols(named, no_tag_names(), objs, kinds, _pts(LABEL_SEARCH_IN)):
        pass                            # a tag that moves to its own opening frees the one it had picked up
    _doors_far_off(page, named, doors_)
    # EACH DOOR IS ONE LINE: a door lib.plan_plan_tags counts, by its tag or by the width printed at it, is not also a
    # symbol no tag names, and a symbol drawn round several doors with no tag is a line for each
    untagged = _symbols_left(page, no_tag_names(), tags, doors_)
    recs: Dict[str, List[Dict[str, Any]]] = {n: [] for n in fams}
    for t in sorted(named, key=lambda t: (t["y"], t["x"])):
        fam = family_of[t["text"]]
        base = {"label_at": (t["x"], t["y"]), "label_box": t["box"], "label_text": t["text"],
                "symbol_at": t.get("symbol_at"), "symbol_bbox": t.get("symbol_bbox"),
                "at_arch": t.get("symbol_at")}
        if t.get("symbol_at") is None:
            # A TAG WITH NO SYMBOL BESIDE IT is not an opening the plan draws
            # (plan_takeoff's rule): unread, and its floor's figures refuse.
            recs[fam].append(dict(base, tag=None, unit=None, glyph_status=ptal.UNREAD,
                                  placement=None, how=f"no door or window symbol ({t['symbol_pts']} pts)",
                                  reason=(f"its door is drawn on a layer named {t['removal']}" if t.get("removal")
                                          else "no door or window symbol beside the tag"),
                                  at_arch=None))
            continue
        if t["owner"] is not t:
            o = t["owner"]
            why = (f"refused: its nearest door/window symbol is {o['text']}'s at "
                   f"({round(o['x'])}, {round(o['y'])})")
            recs[fam].append(dict(base, tag=t["text"], unit=None, glyph_status=ptal.RESOLVED,
                                  placement="refused", how=why, reason=why))
            continue
        if units is None:
            unit, how = None, unplaced_reason or "refused: no membership map"
        else:
            unit, how = units.unit_of_normal(*t["symbol_at"])
        recs[fam].append(dict(base, tag=t["text"], unit=unit, glyph_status=ptal.RESOLVED,
                              placement=("refused" if not unit else "placed-non-unit"
                                         if unit.startswith("non-unit:") else "placed"),
                              how=how, reason=None if unit else how))
    # AN UNTAGGED SYMBOL: one unread row in every family of its kind
    for u in untagged:
        for n, f in fams.items():
            if f["kind"] == u["kind"] and f["tags"]:
                recs[n].append({"tag": None, "unit": None, "glyph_status": ptal.UNREAD,
                                "placement": None,
                                "how": f"a {u['kind']} symbol no tag names",
                                "reason": f"a {u['kind']} symbol no tag names{_at(page, u['box'])}: its type is unknown"
                                          + u.get("drawn", ""),
                                "label_at": None, "label_box": None, "label_text": "",
                                "symbol_at": ((u["box"][0] + u["box"][2]) / 2,
                                              (u["box"][1] + u["box"][3]) / 2),
                                "symbol_bbox": tuple(u["box"]), "at_arch": None})
    census = layered_census(page, fams, family_of, recs, legend)
    return {"records": recs, "orphans": unlisted_tags, "legend": legend,
            "untagged": untagged, "unreadable": unreadable, "unlisted": unlisted,
            "also_in": _named_with_others(page, {o["text"] for o in unlisted_tags}, family_of),
            "count_refused": census["refused"], "count_numbers": census["numbers"], "census": census["table"]}


def _at(page, box: Sequence[float]) -> str:
    """" (at the top left of the sheet)": where a door no tag names is, for the person who has to look."""
    from lib import plan_plan_tags as ppt

    said = ppt.where_words([box], getattr(page, "width", 0), getattr(page, "height", 0))
    return f" ({said})" if said else ""


def _not_widths(page, orphans: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The tags no schedule lists, less those that hold a door's WIDTH on a door tag layer: lib.plan_plan_tags counts or
    names those, and they are never also a mark left out of the list. Matched by place: a dimension crossing the tag
    spoils the text read here (32"4")."""
    from lib import plan_plan_tags as ppt

    if not orphans or not _has_word_boxes(page):
        return list(orphans)
    widths = [u for u in ppt.page_tags(page)[0] if u["layer_kind"] == "door" and ppt.width_of(u["text"]) is not None]
    return [t for t in orphans if not any(abs(u["x"] - t["x"]) <= 2 and abs(u["y"] - t["y"]) <= 2 for u in widths)]


def _doors_of(page, marks: Sequence[str]) -> Dict[str, Any]:
    """The doors drawn on a page with tag layers, each with its tags (lib.plan_plan_tags.read_doors)."""
    from lib import plan_plan_tags as ppt

    from lib import plan_tag_symbols as pts
    here = [dict(t, shape=None) for t in (pts.as_marked(t, marks) for t in ppt.page_tags(page)[0])
            if t["layer_kind"] == "door" or t["text"] in marks]
    return ppt.read_doors(page, here, marks)


def _at_leaders_end(page, named: Sequence[Dict[str, Any]], marks: Sequence[str]) -> None:
    """THE DOOR A TAG'S LEADER ENDS AT IS ITS DOOR, whatever symbol stands nearer (lib.plan_door_leaves.led)."""
    from lib import plan_door_leaves as dl
    from lib import plan_plan_tags as ppt

    mine = [t for t in named if t["text"] in marks]
    if not mine or not _has_word_boxes(page):
        return
    from lib import plan_tag_symbols as pts
    ppi = dl.page_scale(page, pts.word_frame(page)[0] or [])
    if not ppi or not dl.has_leader(page, [u for u in (pts.as_marked(u, marks) for u in ppt.page_tags(page)[0]) if u["text"] in marks], ppi):
        return
    for o in _doors_of(page, marks)["found"] or []:
        for u in o["tags"]:
            t = next((t for t in mine if u.get("led") and t["text"] == u["text"] and abs(t["x"] - u["x"]) <= 3
                      and abs(t["y"] - u["y"]) <= 3), None)
            if t is not None and not o.get("removal"):
                b = o["box"]
                t.update(symbol_bbox=tuple(b), symbol_at=((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), owner=t)


def _doors_far_off(page, named: Sequence[Dict[str, Any]], marks: Sequence[str]) -> None:
    """A tag with no symbol beside it may stand off at the end of its leader: the door the leader runs to is its
    symbol. A tag whose door is drawn on a layer to be removed says so ("removal")."""
    bare = [t for t in named if t.get("symbol_at") is None and t["text"] in marks]
    if not bare or not _has_word_boxes(page):
        return
    for o in _doors_of(page, marks)["found"] or []:
        for u in o["tags"][:1]:
            t = next((t for t in bare if t["text"] == u["text"] and abs(t["x"] - u["x"]) <= 3
                      and abs(t["y"] - u["y"]) <= 3), None)
            if t is None:
                continue
            if o.get("removal"):
                t["removal"] = o["removal"]
            else:
                b = o["box"]
                t.update(symbol_bbox=tuple(b), symbol_at=((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), owner=t)


def _symbols_left(page, symbols: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]],
                  marks: Sequence[str]) -> List[Dict[str, Any]]:
    """The symbols no tag names, less the doors that have a line elsewhere: a door a tag takes (a width, or a mark no
    schedule lists), and a door counted by the width printed at it. A symbol with several doors left is one line for
    each of them; one no door is read in stays as it is."""
    from lib import plan_door_leaves as dl
    from lib import plan_plan_tags as ppt

    doors = [u for u in symbols if u["kind"] == "door"]
    if not doors or not _has_word_boxes(page):
        return list(symbols)
    read = _doors_of(page, marks)
    found = read["found"]
    if found is None:
        return list(symbols)
    # a piece of a frame stands at an end of a doorway, whether or not its door is read
    ways = [(w, ppt.WALL_IN * read["ppi"]) for o in found for w in o.get("doorways") or []]
    ways += [((f["a"], f["b"]), 3.0) for f in getattr(dl._walls_of(page, read["ppi"]), "frames", ())]
    # (a door that slides or folds has no doorway of its own read: its far jamb stands within a leaf of it)
    ways += [((lf["a"], lf["b"]), lf["len"] + ppt.WALL_IN / 2 * read["ppi"]) for o in found
             if not o.get("doorways") and (o["sliding"] or o.get("kind")) for lf in o["leaves"]]
    def own(u) -> bool:
        """A PIECE OF A READ DOOR'S OWN INK, a dash of its swing or of its leaf: that door's, and no door by itself."""
        x0, y0, x1, y1 = u["box"]
        long = math.hypot(x1 - x0, y1 - y0) or 1.0
        at = ((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / long, (y1 - y0) / long)
        return max(x1 - x0, y1 - y0) < ppt.LEFT_OVER_IN * read["ppi"] and any(
            ppt._own_ink(at, o, read["ppi"]) for o in found if not o.get("removal"))
    ppi = read["ppi"]

    def sill(u) -> bool:
        """THE LINE OF A READ DOOR'S THRESHOLD: a thin symbol lying along its doorway, or along the line where its leaves
        shut, and no longer than that."""
        x0, y0, x1, y1 = u["box"]
        if min(x1 - x0, y1 - y0) > dl.THICK_IN[1] * ppi:
            return False
        flat = x1 - x0 >= y1 - y0
        a, b = ((x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)) if flat else (((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1))
        line = {"a": a, "b": b, "len": math.dist(a, b) or 1.0}
        return any(dl._is_threshold(line, [*(o.get("doorways") or []), *([o["hinges"]] if o.get("hinges") else []),
                                           *filter(None, map(dl._closed_line, o["leaves"]))], ppi)
                   for o in found if not o.get("removal") and not o["sliding"])

    def narrow_leaf(u) -> bool:
        """THE NARROW LEAF OF A PAIR whose wide one is known by its swing: it meets that swing where the door shuts."""
        size = max(u["box"][2] - u["box"][0], u["box"][3] - u["box"][1])
        return size < dl.SWING_IN[0] * 1.5 * ppi and not any(_touch(o["box"], u["box"], -1.0) for o in found) and any(
            _dist_to_box(e[0], e[1], u["box"]) <= 2.0 * ppi
            for o in found if o.get("unread") and not o.get("removal") for _h, _r, ends in o.get("arcs") or [] for e in ends)
    out, used = [], set()
    for u in symbols:
        if u["kind"] == "door" and (sill(u) or narrow_leaf(u)):
            continue
        inside = [i for i, o in enumerate(found) if _touch(o["box"], u["box"], 1.0) and i not in used] \
            if u["kind"] == "door" else []
        if not inside:
            if u["kind"] == "door" and own(u):
                continue
            # a door-sized symbol with no door in it is another door's own ink: its threshold, its track
            size = max(u["box"][2] - u["box"][0], u["box"][3] - u["box"][1])
            if u["kind"] != "door" or size < ppt.LEFT_OVER_IN * read["ppi"] \
                    and not any(dl._seg_dist(((u["box"][0] + u["box"][2]) / 2, (u["box"][1] + u["box"][3]) / 2), *w) <= r
                                for w, r in ways) \
                    and not any(_touch(o["box"], u["box"], 1.0) or o.get("unread") and not o.get("arcs")
                                and _touch(o["box"], u["box"], ppt.LEFT_OVER_IN * ppi) for o in found):
                # (a piece beside a door that was only half read is a piece of that door)
                out.append(u)
            continue
        used |= set(inside)
        open_ = [i for i in inside if not found[i]["tags"] and found[i]["width_in"] is None
                 and not found[i].get("elevator")]
        drawn = {i: {"drawn": f"; drawn about {dl.drawn_words(found[i], ppi)} wide"} for i in open_
                 if found[i].get("drawn_in") and not found[i].get("kind")
                 and (found[i].get("arcs") or not found[i].get("unread"))}
        if len(open_) == 1 and len(inside) == 1:
            out.append(dict(u, **drawn.get(open_[0], {})))
        else:
            out += [{"kind": "door", "box": [round(v, 1) for v in found[i]["box"]], **drawn.get(i, {})} for i in open_]
    return out


def give_missed_symbols(named: Sequence[Dict[str, Any]], spare: Sequence[Dict[str, Any]], objs, kinds: Dict[str, str],
                        reach: float) -> bool:
    """ONE DRAWN OPENING IS ONE LINE. A tag is counted whether or not the right symbol was picked up beside it (a wide
    window is larger than a symbol is looked for), so a tag left with no symbol of its own, or with one of the other
    kind, takes the nearest opening of its kind that no tag holds: otherwise that opening is listed a second time as
    one no tag names. One opening to a tag, nearest first. True when any tag took one."""
    def holds(t) -> bool:
        b = t.get("symbol_bbox")
        return b is not None and t.get("owner") is t and any(
            o["kind"] == kinds[t["text"]] and _touch(psym._bbox(o["points"]), b, 0.5) for o in objs)

    near = []
    for i, t in enumerate(named):
        if holds(t):
            continue
        near += [(d, i, j) for j, u in enumerate(spare) if u["kind"] == kinds[t["text"]]
                 and (d := _dist_to_box(t["x"], t["y"], u["box"])) <= reach]
    tags_, took = set(), set()
    for _d, i, j in sorted(near):
        if i not in tags_ and j not in took:
            tags_.add(i)
            took.add(j)
            b = spare[j]["box"]
            named[i].update(symbol_bbox=tuple(b), symbol_at=((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), owner=named[i])
    return bool(took)


#: tag layers of things that are NOT doors or windows (a CLOSED vocabulary: a layer outside it never excuses a place)
OTHER_TAG_LAYER = re.compile(r"(?i)\b(?:WALL|ROOM|KEY ?NOTE|KEYNOTE|FINISH|PARTITION|SECTION|ELEV(?:ATION)?|DETAIL|GRID|EQUIP(?:MENT)?|FIXTURE|REVISION|CLOUD)S?[ _-]*TAGS?\b")


def is_layered(page) -> bool:
    """The page floor_records reads from the door/window tag layers (the same test as floor_records's own branch)."""
    from lib.plan_sheet import symbol_objects
    if not _has_word_boxes(page):
        return False
    objs = [o for o in symbol_objects(page) if _symbol_kind(o.get("layer")) and o.get("points") and not is_removal_layer(o.get("layer"))]
    return bool(objs) or any(IDEN_LAYER.search(d.get("layer") or "") for d in page.drawings)


def layered_places(page, fams: Dict[str, Dict[str, Any]], shapes=None, reach=None, tagged=(), doubted=()) -> Dict[str, Dict[str, Any]]:
    """{mark: census row} of a layered page, as layered_census sees it (counted / census / credited / uncounted_at / read_at): the
    question flow reads the page the pass's way, so the numbers it is shown agree with the refusal."""
    family_of = {t: n for n, f in fams.items() for t in f["tags"]}
    got = floor_records(page, fams, None, "x")
    for d in doubted or ():                          # what the pass, knowing every sheet, took for another shape
        row = (got.get("census") or {}).get(d["mark"])
        at = next((r for r in (row or {}).get("read_at") or [] if abs(r["x"] - d["x"]) < 1 and abs(r["y"] - d["y"]) < 1), None)
        if at:
            _leave_open(got, d["mark"], (at["x"], at["y"]))
    if shapes:                                       # the places the pass excused are excused here too
        from lib import plan_lookalikes as la
        la.excuse(page, got, family_of, shapes, reach or {}, tagged or ())
    return got.get("census") or {}


def _words_of(page):
    from lib import plan_tag_symbols as pts
    got = getattr(page, "_layered_words", None)
    if got is None:
        got = once(pts.word_frame(page)[0] or [])
        try:
            page._layered_words = got
        except Exception:
            pass
    return got


#: the words a legend row's key may be followed by: "<kind of thing> TAG" (DOOR TAG, WALL TAGS, DOOR TYPE) or just TAG
LEGEND_KINDS = frozenset({"DOOR", "DOORS", "WINDOW", "WINDOWS", "WALL", "WALLS", "ROOM", "ROOMS", "KEYNOTE", "KEYNOTES", "FINISH",
                          "PARTITION", "EQUIPMENT", "FIXTURE", "FIXTURES", "SECTION", "DETAIL", "REVISION"})
LEGEND_NAMES = frozenset({"TAG", "TAGS", "TYPE", "TYPES", "NUMBER", "NUMBERS", "NO", "MARK", "MARKS", "SYMBOL", "SYMBOLS", "DESIGNATION",
                          "IDENTIFICATION", "ID"})
#: what a legend writes between its sample and the thing's name ("D3 = TYPICAL DOOR TAG", "D3 REFER TO DOOR SCHEDULE")
LEGEND_JOINS = frozenset({"TYPICAL", "TYP", "INDICATES", "INDICATE", "DENOTES", "DESIGNATES", "REPRESENTS", "MEANS", "IS", "REFER", "REFERS", "SEE",
                          "TO", "THE", "A", "FOR"})
LEGEND_GAP_PT = 40.0     # the word after a legend key starts within this far of it, on its line


def _is_legend_key(page, x: float, y: float) -> bool:
    """A printed place that is a LEGEND KEY, proven by the row it stands in: the very next word on its text line is TAG or TAGS,
    or a kind of thing and then what names it ("W1  WALL TAG", "D3  DOOR TYPE"), with nothing between and no gap wider than
    LEGEND_GAP_PT. A sentence that merely ends in TAG, or a legend line further along the line, proves nothing."""
    def plain(w):
        return re.sub(r"[^A-Z]", "", str(w[0]).upper())
    if _has_word_boxes(page):
        words = _words_of(page)
    else:                                            # only each word's middle is known: its ends from its length
        words = [(w[0], w[1] - 3.0 * len(str(w[0])), w[2], w[1] + 3.0 * len(str(w[0])), w[2]) for w in page.words]
    row = sorted((w for w in words if abs((w[2] + w[4]) / 2 - y) <= 4 and w[1] > x + 5.0), key=lambda w: w[1])
    if not row or row[0][1] - x > LEGEND_GAP_PT + 12.0:
        return False
    if plain(row[0]) in ("TAG", "TAGS"):
        return True
    return (plain(row[0]) in LEGEND_KINDS and len(row) > 1 and plain(row[1]) in LEGEND_NAMES
            and row[1][1] - row[0][3] <= LEGEND_GAP_PT)


def _explained(page, x: float, y: float) -> bool:
    """The words on the line of this printed place explain it as a kind of tag, in any of a legend's ways: a dash or an equals
    sign first, "INDICATES", "TYPICAL", "REFER TO ... SCHEDULE", or the words before the sample ("DOOR TAG:  D3"). Looser than
    _is_legend_key, so it excuses nothing (lib.plan_lookalikes): such a sample is not counted as a door, and a person is asked."""
    words = _words_of(page) if _has_word_boxes(page) else []
    row = sorted((w for w in words if abs((w[2] + w[4]) / 2 - y) <= 4), key=lambda w: w[1])
    at = next((i for i, w in enumerate(row) if w[1] - 2 <= x <= w[3] + 2), None)
    if at is None:
        return False

    def said(ws, edge):
        out = []
        for w in ws:                                 # nothing between, and no gap wider than a legend leaves
            if (w[1] - edge if w[1] >= edge else edge - w[3]) > LEGEND_GAP_PT:
                break
            edge = w[3] if w[1] >= edge else w[1]
            t = re.sub(r"[^A-Z]", "", str(w[0]).upper())
            if t:
                out.append(t)
        return out
    after = said(row[at + 1:], row[at][3])
    while after and after[0] in LEGEND_JOINS:
        after = after[1:]
    before = said(row[:at][::-1], row[at][1])[:2][::-1]
    return (len(after) > 1 and after[0] in LEGEND_KINDS and after[1] in LEGEND_NAMES | {"SCHEDULE", "SCHEDULES"}
            or len(before) == 2 and before[0] in LEGEND_KINDS and before[1] in LEGEND_NAMES)


#: the words of a heading that says what stands under it is a key to the drawing's symbols
KEY_HEADS = frozenset({"LEGEND", "LEGENDS", "SYMBOLS", "KEY"})
_HEAD_NOT = frozenset({"SEE", "REFER", "PER", "TO", "ON", "IN", "OF", "FOR", "AS", "SHOWN", "THIS"})
_HEAD_WORDS = KEY_HEADS | {"SYMBOL", "DRAWING", "GRAPHIC", "ARCHITECTURAL", "GENERAL", "DOOR", "WINDOW", "TAG", "TAGS", "AND", ""}
KEY_REACH_PT = 400.0
KEY_COLUMN_PT = 150.0     # a key that writes its words first sets its samples in a column this near them


def _in_a_key(page, x: float, y: float) -> bool:
    """A sample in a key to the symbols: it stands under a heading of a key ("LEGEND", "FLOOR PLAN LEGEND", "SYMBOLS LIST", "KEY"), and
    the words beside it, after it or before it, name a door or a window ("NEW DOOR - SEE SCHEDULE", "FIRE RATED DOOR", "DOOR TAG
    [D1]"). Like _explained it excuses nothing: the place is asked about."""
    from lib import plan_lookalikes as la
    if not _has_word_boxes(page):
        return False
    words = _words_of(page)
    plain = lambda w: re.sub(r"[^A-Z]", "", str(w[0]).upper())  # noqa: E731
    row = [w for w in sorted((w for w in words if abs((w[2] + w[4]) / 2 - y) <= 4), key=lambda w: w[1]) if plain(w)]
    after, at = [], x
    for w in row:
        if w[1] > x and w[1] - at <= LEGEND_GAP_PT + 12.0 and len(after) < 6:
            after.append(w)
            at = w[3]
    before = [w for w in row if w[3] < x][-1:]
    before = la._line(words, (before[0][1] + before[0][3]) / 2, (before[0][2] + before[0][4]) / 2) \
        if before and x - before[0][3] <= KEY_COLUMN_PT else []
    said = next((ws for ws in (after, before) if any(plain(w) in ("DOOR", "DOORS", "WINDOW", "WINDOWS") for w in ws)), None)
    if not said:
        return False
    x0, x1 = min(x, said[0][1]), max(x, said[0][1])
    for w in words:
        if plain(w) in KEY_HEADS and 0 < y - w[4] <= KEY_REACH_PT:
            line = la._line(words, (w[1] + w[3]) / 2, (w[2] + w[4]) / 2)
            its_own = all(plain(v) in _HEAD_WORDS for v in line) or plain(w) != "KEY" and len(line) <= 5 and not any(plain(v) in _HEAD_NOT for v in line)
            if line and its_own and line[0][1] - 60 <= x0 and x1 <= line[-1][3] + 160:
                return True
    return False


def _closed_segments(d) -> Optional[List[Tuple[Tuple[float, float], Tuple[float, float]]]]:
    """The segments of a CLOSED outline (a polygon, a circle, a diamond drawn as two triangles), or None: every corner of the path
    is met by two or more of its segments (no dangling end: a leader, a tail, an open path or a single line is never closed)."""
    items = d.get("items") or []
    if not items or len(items) > 240:
        return None
    segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for it in items:
        if not it:
            return None
        if it[0] == "re" and len(it) > 1:
            r = it[1]
            c = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
            segs += [(c[k], c[(k + 1) % 4]) for k in range(4)]
        elif it[0] == "qu" and len(it) > 1 and len(it[1]) >= 4:
            c = [tuple(it[1][k]) for k in range(4)]
            segs += [(c[k], c[(k + 1) % 4]) for k in range(4)]
        elif it[0] == "l":
            segs.append((tuple(it[1]), tuple(it[2])))
        elif it[0] == "c":
            p0, c1, c2, p1 = (tuple(v) for v in it[1:5])
            prev = p0
            for k in range(1, 9):
                t = k / 8.0
                u = 1 - t
                q = (u ** 3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * p1[0],
                     u ** 3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * p1[1])
                segs.append((prev, q))
                prev = q
        else:
            return None
    if len(segs) < 3:
        return None
    verts: List[List[Any]] = []             # [x, y, how many segment ends meet here]

    def meet(pt):
        for v in verts:
            if abs(v[0] - pt[0]) <= 0.75 and abs(v[1] - pt[1]) <= 0.75:
                v[2] += 1
                return
        verts.append([pt[0], pt[1], 1])
    for a, b in segs:
        meet(a)
        meet(b)
    return segs if all(v[2] >= 2 for v in verts) else None


def _in_outline(px: float, py: float, segs) -> bool:
    """even-odd: is the point inside the closed segments (an edge drawn twice cancels, as the two triangles of a diamond do)"""
    inside = False
    for (x0, y0), (x1, y1) in segs:
        if (y0 > py) != (y1 > py) and px < (x1 - x0) * (py - y0) / (y1 - y0) + x0:
            inside = not inside
    return inside


def _word_box_at(page, x: float, y: float) -> Tuple[float, float, float, float]:
    """the box of the printed word(s) whose centre is the place (x, y): the place's own words, else a mark-sized box"""
    near = [w for w in _words_of(page) if abs((w[1] + w[3]) / 2 - x) <= 8 and abs((w[2] + w[4]) / 2 - y) <= 6]
    if near:
        return (min(w[1] for w in near), min(w[2] for w in near), max(w[3] for w in near), max(w[4] for w in near))
    return (x - 5.0, y - 3.0, x + 5.0, y + 3.0)


def _on_another_kind_of_tag_layer(page, x: float, y: float) -> bool:
    """The core of the place's word box lies INSIDE a small CLOSED outline (a polygon, a circle, a diamond) drawn on a tag layer of another kind of
    thing (WALL TAGS, ROOM TAGS ...). Lines, leaders and open paths never credit, and a bounding box proves nothing."""
    bx = _word_box_at(page, x, y)
    cx_, cy_ = (bx[0] + bx[2]) / 2.0, (bx[1] + bx[3]) / 2.0
    hw, hh = (bx[2] - bx[0]) / 4.0, (bx[3] - bx[1]) / 4.0        # the CORE of the word box (a tag's outline may be a diamond)
    corners = [(cx_ - hw, cy_ - hh), (cx_ + hw, cy_ - hh), (cx_ + hw, cy_ + hh), (cx_ - hw, cy_ + hh), (cx_, cy_)]
    for d in page.drawings:
        r = d.get("rect")
        lay = d.get("layer") or ""
        if not r or not lay or not OTHER_TAG_LAYER.search(lay) or IDEN_LAYER.search(lay):
            continue
        if max(r[2] - r[0], r[3] - r[1]) > 60 or not (r[0] <= cx_ - hw and cx_ + hw <= r[2] and r[1] <= cy_ - hh and cy_ + hh <= r[3]):
            continue
        segs = _closed_segments(d)
        if segs and all(_in_outline(px_, py_, segs) for px_, py_ in corners):
            return True
    return False


def reads_as_one_mark(text: str, family_of: Dict[str, str]) -> bool:
    """The text reads as ONE mark of the set's own pattern: a letter prefix some mark of the set uses, then what that mark's
    kind of mark carries (digits, a hyphen, an optional trailing letter). "W1A" in a set of W1 W2 reads as one; "WW12" does not."""
    t = str(text).strip().upper()
    prefixes = {re.match(r"[A-Z]*", m.upper()).group(0) for m in family_of if m}
    for pre in prefixes:
        if pre and t.startswith(pre) and re.fullmatch(r"-?\d{1,3}[A-Z]?", t[len(pre):] or "x"):
            return True
        if not pre and re.fullmatch(r"\d{1,3}[A-Z]?", t):
            return True
    return False


def _outline_hull(d) -> Optional[List[Tuple[float, float]]]:
    """The corners of a CLOSED path of tag size: the convex hull of its corners, so an outline stroked and filled (every edge
    twice) or filled as triangles reads as the one shape a person sees. None when the path is not closed or not tag sized."""
    r = d.get("rect")
    if not r or not (6.0 <= max(r[2] - r[0], r[3] - r[1]) <= 60.0):
        return None
    segs = _closed_segments(d)
    if not segs:
        return None
    pts_ = sorted({(round(p[0], 2), round(p[1], 2)) for s_ in segs for p in s_})

    def half(seq):
        out: List[Tuple[float, float]] = []
        for p in seq:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                     - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]
    hull = half(pts_) + half(pts_[::-1])
    return hull if len(hull) >= 3 else None


def _sides(hull) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    return [(hull[i], hull[(i + 1) % len(hull)]) for i in range(len(hull))]


def outline_geometry(d) -> str:
    """What a CLOSED outline looks like as drawn: the directions of its sides (to 15 degrees; a tag turned a quarter reads the
    same). "" when the path is not closed or is not the size of a tag."""
    hull = _outline_hull(d)
    if not hull:
        return ""
    sides = _sides(hull)
    long_ = max(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in sides)
    angles = {int(round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) / 15.0) * 15) % 180
              for a, b in sides if math.hypot(b[0] - a[0], b[1] - a[1]) >= 0.2 * long_}
    if len(angles) > 6:
        return "round"
    turned = sorted((v + 90) % 180 for v in angles)
    return ".".join(str(v) for v in min(sorted(angles), turned))


def outline_look(page, x: float, y: float) -> Tuple[str, str]:
    """(geometry, layer) of the smallest closed outline drawn ROUND the printed word at (x, y) - at least as large as the word,
    so a letter's own stroke is never taken for a tag's outline. ("", "") when there is none."""
    bx = _word_box_at(page, x, y)
    w, h = bx[2] - bx[0], bx[3] - bx[1]
    cx, cy = (bx[0] + bx[2]) / 2.0, (bx[1] + bx[3]) / 2.0
    best = None
    for d in page.drawings:
        r = d.get("rect")
        if not r or not (r[0] <= cx <= r[2] and r[1] <= cy <= r[3]) or max(r[2] - r[0], r[3] - r[1]) < 0.95 * max(w, h):
            continue
        geom = outline_geometry(d)
        if not geom or not _in_outline(cx, cy, _sides(_outline_hull(d))):
            continue
        area = (r[2] - r[0]) * (r[3] - r[1])
        if best is None or area < best[0]:
            best = (area, geom, str(d.get("layer") or ""))
    return (best[1], best[2]) if best else ("", "")


_JOIN_PT = 0.75


def _curve_points(it, n: int = 6) -> List[Tuple[float, float]]:
    """points along one drawn curve, its ends included"""
    p0, c1, c2, p1 = (tuple(v) for v in it[1:5])
    out = [p0]
    for k in range(1, n):
        t = k / float(n)
        u = 1 - t
        out.append(tuple(u ** 3 * p0[i] + 3 * u * u * t * c1[i] + 3 * u * t * t * c2[i] + t ** 3 * p1[i] for i in (0, 1)))
    return out + [p1]


def _comes_back(d) -> bool:
    """the path ends where it starts. A tag's rounded end drawn as many tiny lines meets itself at every corner within
    the joining distance and still does not come back: it is half an outline."""
    items = d.get("items") or []
    if not items or items[0][0] not in ("l", "c") or items[-1][0] not in ("l", "c"):
        return True
    a, b = items[0][1], items[-1][2] if items[-1][0] == "l" else items[-1][4]
    return math.hypot(b[0] - a[0], b[1] - a[1]) <= _JOIN_PT


def _faces(core, left, pts_, tag: float) -> List[List[int]]:
    """The small regions a joined drawing encloses, of a tag's size: a tag whose outline other linework runs up to (a
    hidden-line cut stair tread ending on it) is joined to all of it, and is still the one region round its mark."""
    ring = {n: sorted(left[n], key=lambda m: math.atan2(pts_[m][1] - pts_[n][1], pts_[m][0] - pts_[n][0])) for n in core}
    at = {n: {m: i for i, m in enumerate(ring[n])} for n in ring}
    done: set = set()
    out = []
    for u in core:
        for v in ring[u]:
            if (u, v) in done:
                continue
            face, a, b = [], u, v
            while (a, b) not in done:
                done.add((a, b))
                face.append(a)
                a, b = b, ring[b][at[b][a] - 1]
            if not 3 <= len(face) <= 400:
                continue
            xs, ys = [pts_[n][0] for n in face], [pts_[n][1] for n in face]
            if not 0.7 * tag <= max(max(xs) - min(xs), max(ys) - min(ys)) <= 1.5 * tag:
                continue
            area = sum(xs[i - 1] * ys[i] - xs[i] * ys[i - 1] for i in range(len(face))) / 2.0
            if area > 0.2 * tag * tag:                 # the inside of a region (the way round it is the other sign)
                out.append(face)
    return out


def _stroked_outlines(page, layers, tag: float, faces: bool = False) -> Tuple[List[Dict[str, Any]], bool]:
    """Outlines of a tag's size DRAWN AS SEPARATE STROKES, and whether a stroke cluster of a tag's size could not be
    joined. Strokes of paths that are not closed on their own, on the layers in `layers`, are joined where their ends
    meet (any order, any direction, a stroke drawn twice once); stubs (leaders) are trimmed off and what is left closed
    is an outline. -> ([drawing-like dicts], unjoinable)."""
    nodes: Dict[Tuple[int, int], List[Tuple[float, float, int]]] = {}
    pts_: List[Tuple[float, float]] = []

    def node(p) -> int:
        cx, cy = int(p[0] // _JOIN_PT), int(p[1] // _JOIN_PT)
        for i in (cx - 1, cx, cx + 1):
            for j in (cy - 1, cy, cy + 1):
                for x, y, n in nodes.get((i, j), ()):
                    if abs(x - p[0]) <= _JOIN_PT and abs(y - p[1]) <= _JOIN_PT:
                        return n
        nodes.setdefault((cx, cy), []).append((float(p[0]), float(p[1]), len(pts_)))
        pts_.append((float(p[0]), float(p[1])))
        return len(pts_) - 1

    found: List[Dict[str, Any]] = []
    unjoinable = False
    on: Dict[Tuple[str, Any], List[Dict[str, Any]]] = {}
    for d in page.drawings:
        # one pen's colour at a time when regions are wanted: a dimension line across a tag does not cut it in two
        on.setdefault((str(d.get("layer") or ""), tuple(d.get("colour") or ()) if faces else ()), []).append(d)
    for key in [k for l_ in layers for k in on if k[0] == l_]:
        layer = key[0]
        edges: Dict[Tuple[int, int], None] = {}
        for d in on[key]:
            if _closed_segments(d) and _comes_back(d):
                continue
            for it in d.get("items") or []:
                if not it or it[0] not in ("l", "c"):
                    continue
                a, b = tuple(it[1]), tuple(it[-1] if it[0] == "l" else it[4])
                if math.hypot(b[0] - a[0], b[1] - a[1]) > 1.4 * tag:
                    continue
                path = [a, b] if it[0] == "l" else _curve_points(it)
                for p_, q_ in zip(path, path[1:]):
                    i, j = node(p_), node(q_)
                    if i != j:
                        edges[(min(i, j), max(i, j))] = None
        if not edges:
            continue
        links: Dict[int, set] = {}
        for i, j in edges:
            links.setdefault(i, set()).add(j)
            links.setdefault(j, set()).add(i)
        seen_: set = set()
        parts: List[List[int]] = []
        for start in links:
            if start in seen_:
                continue
            seen_.add(start)
            stack, part = [start], []
            while stack:
                n = stack.pop()
                part.append(n)
                for m in links[n]:
                    if m not in seen_:
                        seen_.add(m)
                        stack.append(m)
            parts.append(part)
        out_layer: List[Dict[str, Any]] = []
        bad = False
        for part in parts:
            left = {n: set(links[n]) for n in part}
            stubs = [n for n in part if len(left[n]) < 2]
            while stubs:
                n = stubs.pop()
                for m in left.pop(n, ()):
                    if m in left:
                        left[m].discard(n)
                        if len(left[m]) == 1:
                            stubs.append(m)
            core = [n for n in left if left[n]]
            of = core or part
            xs, ys = [pts_[n][0] for n in of], [pts_[n][1] for n in of]
            size = max(max(xs) - min(xs), max(ys) - min(ys))
            if faces and core and size > 1.4 * tag:
                for face in _faces(core, left, pts_, tag):
                    xs, ys = [pts_[n][0] for n in face], [pts_[n][1] for n in face]
                    out_layer.append({"layer": layer, "rect": (min(xs), min(ys), max(xs), max(ys)),
                                      "items": [("l", pts_[face[i - 1]], pts_[n]) for i, n in enumerate(face)]})
            if not 0.7 * tag <= size <= 1.4 * tag:
                continue
            if core:
                out_layer.append({"layer": layer, "rect": (min(xs), min(ys), max(xs), max(ys)),
                                  "items": [("l", pts_[n], pts_[m]) for n in core for m in left[n] if n < m]})
            elif min(max(xs) - min(xs), max(ys) - min(ys)) > _JOIN_PT and len(part) >= 3:
                bad = True               # not a straight line, and it closes nowhere
        unjoinable = unjoinable or bad
        found.extend(out_layer)
        nodes.clear()
        pts_.clear()
    return found, unjoinable


def outlines_reconciled(page, mark: str, read_at: Sequence[Dict[str, Any]], outline: Optional[str],
                        family_of: Dict[str, str]) -> bool:
    """THE OUTLINE SIDE of "is every tag on this floor circled?": True only when it is PROVEN that no tag of this mark is drawn
    that the text could not give. The schedule draws the mark in one outline (`outline`); every tag read stands in an outline of
    that geometry; on this sheet a mark of the same schedule stands in such an outline; and every outline of that geometry and
    tag size holds a printed mark (none empty, none holding letters drawn as strokes). False whenever any of it cannot be
    shown: the question is then asked."""
    if not outline or not _has_word_boxes(page):
        return False
    words = _words_of(page)
    if not words or any(outline_look(page, float(r["x"]), float(r["y"]))[0] != outline for r in read_at):
        return False
    seen = getattr(page, "_outlines_by_geometry", None)
    if seen is None:
        seen = {}
        for d in page.drawings:
            geom = outline_geometry(d)
            if geom:
                seen.setdefault(geom, []).append(d)
        try:
            page._outlines_by_geometry = seen
        except Exception:
            pass
    held: List[Tuple[float, str, List[str]]] = []     # (size, layer, the marks printed inside)
    for d in seen.get(outline) or []:
        r = d["rect"]
        sides = _sides(_outline_hull(d))
        inside = [str(w[0]).upper() for w in words
                  if r[0] <= (w[1] + w[3]) / 2 <= r[2] and r[1] <= (w[2] + w[4]) / 2 <= r[3]
                  and _in_outline((w[1] + w[3]) / 2, (w[2] + w[4]) / 2, sides)]
        held.append((max(r[2] - r[0], r[3] - r[1]), str(d.get("layer") or ""),
                     [t for t in inside if t in family_of or reads_as_one_mark(t, family_of)]))
    if not any(family_of.get(t) == family_of.get(mark) for _size, _layer, ms in held for t in ms):
        return False
    with_mark = sorted(size for size, _layer, ms in held if ms)
    tag = with_mark[len(with_mark) // 2]
    # only where this sheet draws tags: the layers its marked outlines stand on, and any layer named for tags (a title block's
    # letter shapes are on neither)
    layers = {layer for _size, layer, ms in held if ms}
    if not all(ms for size, layer, ms in held
               if 0.7 * tag <= size <= 1.4 * tag and (layer in layers or re.search(r"IDEN|TAG", layer, re.I))):
        return False
    # THE SAME FOR AN OUTLINE DRAWN AS SEPARATE STROKES: join them, then hold it to the same test
    drawn_on = layers | {str(d.get("layer") or "") for d in page.drawings
                         if re.search(r"IDEN|TAG", str(d.get("layer") or ""), re.I)}
    cache = getattr(page, "_stroked_cache", None)
    if cache is None:
        cache = {}
        try:
            page._stroked_cache = cache
        except Exception:
            pass
    key = (tuple(sorted(drawn_on)), round(tag, 1))        # one read of a sheet's strokes, however many marks ask
    if key not in cache:
        cache[key] = _stroked_outlines(page, key[0], tag)
    stroked, unjoinable = cache[key]
    if unjoinable:
        return False
    for d in stroked:
        if outline_geometry(d) != outline:
            continue
        r, sides = d["rect"], _sides(_outline_hull(d))
        inside = [str(w[0]).upper() for w in words
                  if r[0] <= (w[1] + w[3]) / 2 <= r[2] and r[1] <= (w[2] + w[4]) / 2 <= r[3]
                  and _in_outline((w[1] + w[3]) / 2, (w[2] + w[4]) / 2, sides)]
        if not any(t in family_of or reads_as_one_mark(t, family_of) for t in inside):
            return False
    return True


def _title_levels(group: Dict[str, Any]) -> List[str]:
    """The floors one sheet's group stands for, in the words plan_search uses: its typical floors, else the floor its title
    names, else the sheet itself."""
    typ = [str(x) for x in group.get("typical_levels") or []]
    if len(typ) > 1:
        return typ
    from lib import plan_search as S
    lv = S._title_level(group.get("sheet_title"))
    return [str(lv)] if lv is not None else [str(group.get("sheet_title") or group.get("sheet_number") or "")]


def set_aside_of(page, t: str, x: float, y: float, schedule_shape: Optional[str], legend: Sequence[Dict[str, Any]],
                 syms: Sequence[Dict[str, Any]], marks, sheet_outline: Optional[str] = None) -> Optional[Dict[str, str]]:
    """WHY THE APP THINKS A PRINTED PLACE MAY NOT BE A TAG - a reason to ASK a person about it together with the places that
    look the same, NEVER a reason to leave it out of the census. None: ask it on its own. A place whose outline has the shape
    the schedule draws this mark in is never set aside.
    {"reason": legend|other_kind|grid|other_shape|word_piece, "shape", "layer"}"""
    from lib import plan_tag_symbols as pts
    at = [s_ for s_ in syms if s_.get("text") == t and s_["box"][0] - 3 <= x <= s_["box"][2] + 3
          and s_["box"][1] - 3 <= y <= s_["box"][3] + 3]
    geom, layer = outline_look(page, x, y)
    name = str(min(at, key=lambda s_: (s_["box"][2] - s_["box"][0]) * (s_["box"][3] - s_["box"][1]))["shape"]) if at else ""
    by_drawing = bool(sheet_outline and geom)          # the drawn outline decides; the shape's name only when there is none
    if any(l.get("text") == t and l["box"][0] - 3 <= x <= l["box"][2] + 3 and l["box"][1] - 3 <= y <= l["box"][3] + 3
           for l in legend) or _is_legend_key(page, x, y) or _in_a_key(page, x, y):
        # a legend's entry is one, whatever its outline (the key to the window tags is drawn as a window tag)
        return {"reason": "legend", "shape": geom or name or "none", "layer": layer}
    if by_drawing and geom == sheet_outline:
        return None
    if not by_drawing and schedule_shape and any(s_["shape"] == schedule_shape for s_ in at):
        return None
    shape = geom or name or "none"

    def out(reason):
        return {"reason": reason, "shape": shape, "layer": layer}
    if len(t) == 1:
        words = _words_of(page)
        here = [w for w in words if str(w[0]) == t and abs((w[1] + w[3]) / 2 - x) < 2 and abs((w[2] + w[4]) / 2 - y) < 2]
        if here and not pts._whole_word(here[0], words, marks):
            return {"reason": "word_piece", "shape": "none", "layer": ""}
    if _on_another_kind_of_tag_layer(page, x, y):
        return out("other_kind")
    if (by_drawing and geom != sheet_outline) or (not by_drawing and schedule_shape
                                                  and any(s_["shape"] != schedule_shape for s_ in at)):
        return out("other_shape")
    return None


def split_stacked_tags(page, tags: List[Dict[str, Any]], family_of: Dict[str, str]) -> List[Dict[str, Any]]:
    """TWO OR MORE OF THE SET'S OWN MARKS PRINTED IN ONE TAG OUTLINE (W1 and W2 overlapped: the outline's joined text reads
    "WW12"). A CLOSED RULE: the outline's text is EXACTLY the characters of two or more DISTINCT marks of ONE schedule family,
    each printed once inside the outline (the census places there), the joined text is not itself a single mark of the set's
    pattern (W1A), and nothing else is in it. Each mark then counts one place at that outline. Anything else stays as it was
    (not a scheduled tag: asked, never guessed)."""
    odd = [t for t in tags if t["text"] and t["text"] not in family_of and len(t["text"]) >= 2]
    if not odd or not _has_word_boxes(page):
        return tags
    try:
        from collections import Counter
        from lib import plan_tag_symbols as pts
        printed = pts.printed_places(page, sorted(family_of))
    except Exception as e:                           # a failure leaves the text as it was: not counted, asked
        log.exception("stacked tags not split: %r", e)
        return tags
    out: List[Dict[str, Any]] = []
    for t in tags:
        if t not in odd or reads_as_one_mark(t["text"], family_of):
            out.append(t)
            continue
        b = t["box"]
        here = [(m, x, y) for m, ws in printed.items() for x, y in ws
                if b[0] - 0.5 <= x <= b[2] + 0.5 and b[1] - 0.5 <= y <= b[3] + 0.5]
        names = [m for m, _x, _y in here]
        if (len(here) >= 2 and len(set(names)) == len(names) and len({family_of[m] for m in names}) == 1
                and Counter(t["text"]) == Counter("".join(names))):
            for m, x, y in sorted(here, key=lambda r: (r[1], r[2])):
                out.append(dict(t, text=m, x=x, y=y, stacked=True))
        else:
            out.append(t)
    return out


# ── ONE TAG THAT NAMES A SCHEDULED MARK WITH SOMETHING ELSE ──
#: a hand, or "existing", written with the mark: it is that mark's door ("D3-R", "EX-D3"). "D3A" is a mark of its own.
_HAND = r"(?:RHR|LHR|RH|LH|R|L)"
_PIECE = re.compile(rf"(?:\((?P<n1>\d{{1,2}})\)|(?P<n2>\d{{1,2}})\s?[-X]\s?|(?:EX|EXIST|EXISTING|NEW|E|N)[-.])?(?P<mark>.+?)"
                    rf"(?:[-.]{_HAND}|\({_HAND}\)|\s?X\s?(?P<n3>\d{{1,2}})|\s?\((?P<n4>\d{{1,2}})\))?")


def compound_marks(text: Any, family_of: Dict[str, str]) -> List[Tuple[str, int]]:
    """[(mark, how many of it the text says)] when ONE printed text names scheduled marks and more ("D3/D4", "(2)D3", "D3-R",
    "D3X2"), or is one in another spelling ("D-3" and "D03" in a set of D3); [] when it is a mark by itself, or names none.
    A text in none of the known forms that still HOLDS a scheduled mark ("D3;D4", "D3D4", "2D3", "D3.1") names it too: what
    else it says is not known, so the mark is asked there and never quietly short."""
    t = re.sub(r"\s+", " ", str(text or "").strip().upper())
    if not t or len(t) > 24 or t in family_of or not re.search(r"\d", t):
        return []
    known = _known_form(t, family_of)
    if known:
        return known
    hand = re.fullmatch(rf"([A-Z]+-?\d+)\s?{_HAND}", t)          # "D3L", "D3 RH": the hand written with no dash
    if hand and hand.group(1) in family_of:
        return [(hand.group(1), 1)]
    same = [m for m in family_of if re.search(r"[A-Z]", m) and re.search(r"\d", m) and _spelled(m) == _spelled(t)]
    if len(same) == 1:
        return [(same[0], 1)]
    if reads_as_one_mark(t, family_of):
        return []
    out, rest = [], t
    for m in sorted(family_of, key=lambda m: (-len(m), m)):
        if not re.fullmatch(r"[A-Z]+-?\d+[A-Z]?", m):          # a mark that is only a letter or only a number is in any text
            continue
        many = re.fullmatch(rf"(\d{{1,2}}){re.escape(m)}", t)       # "2D3": it may say two of them
        rest, n = re.subn(rf"(?<![A-Z]){re.escape(m)}(?![\d'\"])", " ", rest)      # D 3'-0" is a size beside a letter
        if n:
            out.append((m, max(n, int(many.group(1))) if many else n))
    return sorted(out)


def lettered_marks(text: Any, family_of: Dict[str, str]) -> List[Tuple[str, int]]:
    """[(mark, 1)] when one text is two or more scheduled marks that are only letters, joined ("A/B", "A&B", "A,B"), or one of them
    said to be new or existing ("(E)C"); [] otherwise.
    Letters alone are in many words ("A/C"), so it is asked only of a text that stands in a tag's outline."""
    said, state = re.subn(r"^\((?:E|N|EX|EXIST|NEW)\)\s?|\s?\((?:E|N|EX|EXIST|NEW)\)$", "", str(text or "").strip().upper())
    pieces = re.split(r"\s?[/&+,]\s?", said)
    return [(m, 1) for m in pieces] if (len(pieces) > 1 or state) and all(re.fullmatch(r"[A-Z]{1,2}", m) and m in family_of for m in pieces) else []


def letters_in(text: Any, family_of: Dict[str, str]) -> List[str]:
    """the scheduled marks that are only letters and that a tag's text holds beside something else ("B-LH", "BR", "EX-B", "B/90",
    "B.1"): one of them as likely as not. A text that is one mark of a numbered kind the set has ("D3" where D1 is listed) is
    that mark. Asked only of a text that stands in a door or window tag's own outline."""
    t = re.sub(r"\s+", " ", str(text or "").strip().upper())
    if not t or t in family_of or reads_as_one_mark(t, {m: f for m, f in family_of.items() if re.search(r"\d", m)}):
        return []
    runs = [r for r in re.findall(r"[A-Z]+", t) if r in family_of or r not in ("EX", "EXIST", "EXISTING", "NEW", "TYP", "ETR", "LH", "RH", "LHR", "RHR", "OH")]
    alone = bool(re.fullmatch(r"[A-Z]+\d+[A-Z]?", t))                 # "B12" is a mark of its own, which no schedule lists
    return [m for m in sorted(family_of) if re.fullmatch(r"[A-Z]{1,2}", m) and not alone and any(
        r == m or len(m) < len(r) <= 3 and (r.startswith(m) or r.endswith(m)) for r in runs)]


def unlisted_in(text: Any, family_of: Dict[str, str]) -> List[str]:
    """the marks of the set's pattern that NO schedule lists and that one printed text names beside something else ("D9" in "D3/D9"
    and "(2)D9"); [] when the text is one mark by itself"""
    t = re.sub(r"\s+", " ", str(text or "").strip().upper())
    if not t or len(t) > 24 or t in family_of or reads_as_one_mark(t, family_of):
        return []
    got = re.findall(r"(?<![A-Z])([A-Z]+-?\d{1,3}(?:[A-Z](?![A-Z0-9]))?)(?![\d'\"])", t)
    return sorted({m for m in got if m not in family_of and reads_as_one_mark(m, family_of)})


def _beside_a_word(page, tag: Dict[str, Any], family_of: Dict[str, str]) -> bool:
    """"BATH" and "D5" printed as two words inside one outline (a room, a door's swing) are a room name and a D5, never a type
    "BATHD5": the D5 is a printed place of its own, counted or asked about by the census"""
    b, t = tag["box"], re.sub(r"\s+", "", str(tag["text"]).upper())
    for w in _words_of(page):
        m = str(w[0]).strip().upper()
        if m in family_of and b[0] <= (w[1] + w[3]) / 2 <= b[2] and b[1] <= (w[2] + w[4]) / 2 <= b[3] and (
                t.startswith(m) or t.endswith(m)):
            rest = t[len(m):] if t.startswith(m) else t[:-len(m)]
            if re.fullmatch(r"[A-Z]{3,}", rest):
                return True
    return False


_OWN_LETTER = re.compile(r"([A-Z]{0,4}[-. ]?\d{1,3})\s?[-/.]?\s?[A-Z]")
#: an existing, a removed or a new one, said in front of the mark ("ED05", "XD05", "ND05", "EXD05"): a closed list, "SD" is a type of its own
_STATE_LETTER = re.compile(r"(?:EX|E|X|N)([A-Z]{1,4}[-. ]?\d{1,3})")


def relatives_of(text: Any, family_of: Dict[str, str]) -> List[str]:
    """RULING 2026-12-24: the scheduled marks an UNLISTED tag may be one of, a single letter apart: "D05E" where the schedule has
    D05 (an existing D05, or a type of its own: the drawing does not say), and "D05" where it has D05E. The same with the letter in
    front ("ED05"), unless the schedule has marks of those letters ("ED1"), and with the letter O typed for a nought ("DO5")."""
    t = re.sub(r"\s+", " ", str(text or "").strip().upper())
    if t in family_of:
        return []
    letters = lambda m: re.match(r"[A-Z]*", m).group(0)  # noqa: E731
    own = any(letters(m) == letters(t) for m in family_of)

    def bases(m, front=True):
        got = [_OWN_LETTER.fullmatch(m), _STATE_LETTER.fullmatch(m) if front else None]
        return {_spelled(g.group(1)) for g in got if g}
    typed = re.sub(r"(?<=\d)O(?=\d|$)" if own else r"(?<=[A-Z\d])O(?=\d|$)", "0", t) if re.search(r"\d", t) else t
    return [m for m in sorted(family_of) if _spelled(m) in bases(t, not own) or _spelled(t) in bases(m, not own)
            or typed != t and _spelled(typed) == _spelled(m)]


#: letters one is taken for the other, by whoever draws and by whoever reads
_LOOK_ALIKE = ("ODQCG0", "VUYW", "PRB8", "EF", "MNHW", "S5", "IL1T", "Z2")


def look_alikes_of(text: Any, family_of: Dict[str, str]) -> List[str]:
    """The scheduled marks an unlisted tag may be, its letter written or read as one that looks like it: "O3" where the schedule has a D3.
    The number is the same, and the schedule has no mark of the tag's own letter."""
    m = re.fullmatch(r"([A-Z0-9])([-. ]?\d{1,3})", re.sub(r"\s+", " ", str(text or "").strip().upper()))
    if not m or any(t[:1] == m.group(1) for t in family_of):
        return []
    return [t for t in sorted(family_of) if t[:1] != m.group(1) and t[:1].isalpha() and _spelled(t[1:]) == _spelled(m.group(2))
            and any(m.group(1) in s and t[:1] in s for s in _LOOK_ALIKE)]


def _at_an_opening(page, tag: Dict[str, Any]) -> bool:
    """A door or a window is drawn beside this tag, on a layer of theirs."""
    b = tag.get("box") or (tag["x"], tag["y"], tag["x"], tag["y"])
    x, y, near = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, 3 * max(b[2] - b[0], b[3] - b[1], 8.0)
    return any(d.get("rect") and _symbol_kind(d.get("layer") or "") and _dist_to_box(x, y, d["rect"]) <= near for d in page.drawings)


def marks_written(cell: Any) -> List[str]:
    """the marks one schedule cell names together: "D08/D05E", "D1, D2 & D3", "D05A-D05F", "D1 THRU D5"; [] when it names none so"""
    out: List[str] = []
    for piece in re.split(r"\s*(?:[/,&;+]|\bAND\b)\s*", re.sub(r"\s+", " ", str(cell or "").strip().upper())[:80]):
        r = re.fullmatch(r"([A-Z]+[-.]?)(\d{1,3})([A-Z]?)\s*(?:-|\u2013|\bTO\b|\bTHRU\b|\bTHROUGH\b)\s*(?:\1)?(\d{1,3})?([A-Z]?)", piece)
        if r and r.group(3) and r.group(5) and r.group(4) in (None, r.group(2)) and r.group(3) < r.group(5):
            out += [f"{r.group(1)}{r.group(2)}{chr(c)}" for c in range(ord(r.group(3)), ord(r.group(5)) + 1)]
        elif r and r.group(4) and not r.group(3) and not r.group(5) and 0 < int(r.group(4)) - int(r.group(2)) < 100:
            out += [f"{r.group(1)}{n:0{len(r.group(2))}d}" for n in range(int(r.group(2)), int(r.group(4)) + 1)]
        elif re.fullmatch(r"[A-Z]+[-. ]?\d{1,3}[A-Z]?", piece):
            out.append(piece)
    return list(dict.fromkeys(out))


def in_a_schedule(fams: Dict[str, Dict[str, Any]]) -> set:
    """every mark some door or window schedule lists, alone or with others in one cell, whether or not the app can count it, in one
    spelling (_spelled)"""
    return {_spelled(t) for f in fams.values() for t in [*(f.get("tags") or []), *(f.get("left") or []), *(f.get("ambiguous") or []),
                                                         *(t for t, _why in f.get("unproven") or []), *(f.get("written") or {})]}


def unread_schedules(fams: Dict[str, Dict[str, Any]]) -> List[str]:
    """the names of the door and window schedules none of whose marks could be read (a louver or hardware schedule is named and never
    read: it lists no door or window mark)"""
    return [n for n, f in sorted(fams.items()) if not f["tags"] and not f.get("numeric") and not f.get("unproven")
            and f.get("kind") not in ("louver", "hardware")]


def _unread_like(unread: Sequence[str], family: Optional[str]) -> str:
    """the unread schedule that may list a tag like this family's marks (never a window schedule for a door tag), "" when none may"""
    from lib.plan_sheet_check import kinds_counted
    mine = kinds_counted([family])
    return next((n for n in unread if not mine or not kinds_counted([n]) or mine & kinds_counted([n])), "")


def _not_listed(mark: str, fams: Dict[str, Dict[str, Any]], family: Optional[str] = None) -> Tuple[str, Dict[str, Any]]:
    """(what the schedules say of a printed mark none of them lists by itself, the same as fields of its health item). `family`: the
    schedule its tag is drawn like, where that is known; else the one with marks spelled like it"""
    at = next(((n, f["written"][_spelled(mark)]) for n, f in sorted(fams.items()) if _spelled(mark) in (f.get("written") or {})), None)
    if at:
        return f"the {at[0]} lists it only together with others (\"{at[1]}\")", {"written_in": at[0], "written_as": at[1]}
    unread = _unread_like(unread_schedules(fams), family or sibling_family(mark, fams))
    if unread:
        return f"the app could not read the marks of the {unread}", {"unread_schedule": unread}
    return "no door or window schedule lists it", {}


def relative_doubts(tags: Sequence[Tuple[str, float, float]], family_of: Dict[str, str], unread: Sequence[str] = (), of=relatives_of) -> List[Dict[str, Any]]:
    """what the unlisted tags (text, x, y) leave in doubt about the marks they may be one of (doubts_of). `unread`: the schedules
    whose marks could not be read: one may list the tag, so nobody says it does not"""
    from lib.plan_spot_questions import article

    def said(m):
        n = _unread_like(unread, family_of[m])
        return f", and the app could not read the marks of the {n}" if n else " and is not in the schedule"
    return [{"mark": m, "x": round(float(x), 2), "y": round(float(y), 2), "tag": t,
             "why": f": {t} is printed on the plan{said(m)}: it may be {article(m)} {m}"}
            for t, x, y in tags for m in of(t, family_of)]


def stray_relatives(page, got: Dict[str, Any], family_of: Dict[str, str], listed: Sequence[str], drawn: Dict[str, List[Dict[str, Any]]],
                    tagged: Sequence[Dict[str, Any]] = ()) -> List[Tuple[str, float, float]]:
    """[(text, x, y)] - the unlisted tags one letter from a scheduled mark (relatives_of) that were not read as tags: printed with no
    outline, by themselves, or in another outline than the family's. Not one in a table, a legend or a line of words, nor one of a
    series of its own: W3A beside W7A in an outline of their own, where no window is a W7, is a wall type."""
    if not _has_word_boxes(page) or not family_of:
        return []
    from lib import plan_lookalikes as la
    from lib import plan_tag_symbols as pts
    words = _words_of(page)
    marks = [(re.sub(r"\s+", " ", str(w[0] or "").strip().upper()), (w[1] + w[3]) / 2, (w[2] + w[4]) / 2, w) for w in words]
    marks = [m for m in marks if re.fullmatch(r"[A-Z]{1,5}[-.]?[O\d]{1,3}[A-Z]?", m[0]) and re.search(r"\d", m[0])
             and m[0] not in family_of and _spelled(m[0]) not in listed]
    known = {t: relatives_of(t, family_of) for t in {m[0] for m in marks}}
    had = [(o["x"], o["y"]) for o in got.get("orphans") or [] if "x" in o]
    if not any(known.values()):
        return []
    regions = pts.proven_schedule_regions(page)
    symbols = [s for s in tag_symbols_of(page).get("symbols") or [] if s.get("grid") or s.get("table")]

    def look(t, x, y, w):
        """the outline of a mark that stands by itself, "none" with no outline, None for a word of something else"""
        if pts.in_proven_region(("", x, y, x, y, "ltr"), regions) or any(s["text"] == t and abs(s["x"] - x) < 3 and abs(s["y"] - y) < 3 for s in symbols):
            return None
        if la._legend(page, words, x, y) or _explained(page, x, y) or _in_a_key(page, x, y) or _on_another_kind_of_tag_layer(page, x, y):
            return None
        o = outline_round(page, x, y, t)
        if o is None:
            return "none" if len(la._line(words, x, y)) == 1 else None
        return o if holds_only(words_inside(words, o), t) and not la.another_kind(o, tagged) else None
    out = []
    looks = None
    for t, x, y, w in marks:
        if not known[t] or compound_marks(t, family_of) or any(math.hypot(x - a, y - b) < 8 for a, b in had):
            continue
        mine = look(t, x, y, w)
        if mine is None:
            continue
        ours = mine != "none" and any(_scaled_shape(mine["shape"], d["shape"]) for m in known[t] for d in drawn.get(family_of[m], []))
        if not ours:
            if looks is None:
                looks = [(u, look(u, a, b, v)) for u, a, b, v in marks if not known[u]]
            letters = re.match(r"[A-Z]*", t).group(0)
            if any(re.match(r"[A-Z]*", u).group(0) == letters and o is not None and (
                    o == mine if "none" in (o, mine) else _scaled_shape(o["shape"], mine["shape"])) for u, o in looks):
                continue
        out.append((t, x, y))
    return out


def sibling_family(mark: str, fams: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """the schedule whose marks start with the same letters: what an unlisted mark is one of"""
    pre = re.match(r"[A-Z]*", str(mark)).group(0)
    return next((n for n, f in sorted(fams.items()) if any(re.match(r"[A-Z]*", t).group(0) == pre for t in f.get("tags") or [])), None)


def _named_with_others(page, marks, family_of) -> Dict[str, List[str]]:
    """{unlisted mark: the printed texts that name it with something else}: tags its count does not hold"""
    out: Dict[str, List[str]] = {}
    for w in _words_of(page) if marks and _has_word_boxes(page) else []:
        for m in unlisted_in(w[0], family_of):
            if m in marks:
                out.setdefault(m, []).append(str(w[0]))
    return out


def _spelled(t: str) -> str:
    """a mark without what offices add to it: the dash or dot after its letters, and leading noughts ("D-3", "D03", "D3")"""
    return re.sub(r"^([A-Z]+)[-. ]?0*(?=\d)", r"\1", t)


def _known_form(t: str, family_of: Dict[str, str]) -> List[Tuple[str, int]]:
    if not re.search(r"[^A-Z0-9]|\dX\d|^\d", t):
        return []
    out: List[Tuple[str, int]] = []
    for piece in re.split(r"\s?[/&+,]\s?", t):
        m = None if piece in family_of else _PIECE.fullmatch(piece)
        mark = piece if m is None else m.group("mark")
        if mark not in family_of and not reads_as_one_mark(mark, family_of) or not re.search(r"\d", mark):
            return []
        n = next((int(m.group(k)) for k in ("n1", "n2", "n3", "n4") if m.group(k)), 1) if m else 1
        out.append((mark, max(1, n)))
    return [(m, n) for m, n in out if m in family_of]


def another_series(page, family_of: Dict[str, str], printed: Dict[str, List[Tuple[float, float]]]) -> set:
    """THE TEXTS THAT ARE MARKS OF ANOTHER THING'S OWN SERIES, spelled like ours but for a dash or a nought: a plan whose windows are
    W1, W2 and whose wall types are W-1, W-2, W-3. Two facts say so: they are written the other way as a rule (three or more on the
    sheet, or a number no schedule of ours has), and not one of them stands in an outline shaped like our tags of those letters.
    Where our tags show no outline on this sheet, the number no schedule has is needed. Anything else is a slip of spelling: asked."""
    groups: Dict[Tuple[str, str], List[Any]] = {}
    for w in _words_of(page):
        t = re.sub(r"\s+", " ", str(w[0] or "").strip().upper())
        m = re.fullmatch(r"([A-Z]+)([-. ]?0*)[1-9]\d{0,2}[A-Z]?", t)
        if m and t not in family_of:
            groups.setdefault((m.group(1), m.group(2)), []).append((t, (w[1] + w[3]) / 2, (w[2] + w[4]) / 2))
    out: set = set()
    of = {_spelled(m): m for m in family_of}
    for (letters, _way), ws in groups.items():
        if not any(_spelled(t) in of for t, _x, _y in ws):
            continue
        strange = any(_spelled(t) not in of for t, _x, _y in ws)
        ours = [(m, x, y) for m, ps in sorted(printed.items()) if re.match(r"[A-Z]*", m).group(0) == letters for x, y in ps]
        if not ours or not (strange or len(ws) >= 3):
            continue
        shapes = [o["shape"] for o in (outline_round(page, x, y, m) for m, x, y in ours[:8]) if o]
        theirs = [o["shape"] for o in (outline_round(page, x, y, t) for t, x, y in ws) if o]
        if any(_scaled_shape(a, b) for a in theirs for b in shapes) or not shapes and not strange:
            continue
        out |= {t for t, _x, _y in ws}
    return out


def _word_of_a_sentence(page, w, mark: str) -> bool:
    """a text spelled another way than our mark, inside a line of words and with no outline round it ("GROUP F-1 OR S-1 STORAGE"):
    two facts that it is another thing's name. The first word of a line is a tag with a remark, and is asked."""
    from lib import plan_lookalikes as la
    t = re.sub(r"\s+", " ", str(w[0] or "").strip().upper())
    if _spelled(t) != _spelled(mark):
        return False
    x, y = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
    line = la._line(_words_of(page), x, y)
    return la.longer_line(line, x) and not line[0][1] - 2 <= x <= line[0][3] + 2 and outline_round(page, x, y, t) is None


def compound_places(page, family_of: Dict[str, str], printed: Dict[str, List[Tuple[float, float]]]
                    ) -> Dict[str, List[Tuple[float, float, str, int]]]:
    """{mark: [(x, y, the text, how many)]} - the printed texts that name a scheduled mark with something else (compound_marks)
    and are no printed place of that mark yet. Each is a door the count does not hold: the mark is asked, never left short."""
    out: Dict[str, List[Tuple[float, float, str, int]]] = {}
    series = another_series(page, family_of, printed)
    for w in _words_of(page):
        if re.sub(r"\s+", " ", str(w[0] or "").strip().upper()) in series:
            continue
        x, y = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
        letters = lettered_marks(w[0], family_of)
        if len(letters) > 1 and outline_round(page, x, y, str(w[0])) is None:
            letters = []
        for mark, n in compound_marks(w[0], family_of) or letters:
            if any(abs(x - q[0]) < 6 and abs(y - q[1]) < 6 for q in list(printed.get(mark, [])) + out.get(mark, [])):
                continue
            if _word_of_a_sentence(page, w, mark):
                continue
            out.setdefault(mark, []).append((x, y, str(w[0]), n))
    return out


def layered_census(page, fams: Dict[str, Dict[str, Any]], family_of: Dict[str, str], recs: Dict[str, List[Dict[str, Any]]],
                   legend: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """THE CENSUS GUARD, on every path (no silent undercount, no silent credit). The census of a scheduled mark is EVERY printed
    place of it on the sheet (pts.printed_places: nothing is left out). Each place is COUNTED (it stands inside the outline of a
    record) or UNCOUNTED. NOTHING IS EXCUSED BY A HEURISTIC: a legend row, another kind's mark, a gridline bubble, another
    shape or a piece of a word only says what to ASK (set_aside_of). A mark with an uncounted place is REFUSED (its records are
    taken out of the sheet) until a person has answered; so is a record with no printed place under it. A page that cannot give
    its words (a test double) is not censused. Returns {"refused", "numbers", "table"}: table is {mark: {counted, census,
    uncounted, uncounted_at, aside: [[x, y, {reason, shape, layer}]], read_at, ...}}."""
    empty = {"refused": [], "numbers": {}, "table": {}}
    if not _has_word_boxes(page) or not family_of:
        return empty
    try:
        from lib import plan_tag_symbols as pts
        marks = sorted(family_of)
        printed = pts.printed_places(page, marks)
        from lib.plan_tag_legend import another_kinds       # (the legend says whose outline each place stands in)
        printed = {t: [p for p in ps if not another_kinds(page, t, p[0], p[1])] for t, ps in printed.items()}
        printed = {t: ps for t, ps in printed.items() if ps}
        joined = compound_places(page, family_of, printed)
        for t, ws in joined.items():
            printed[t] = list(printed.get(t, [])) + [(x, y) for x, y, _w, _n in ws]
        if not printed and not any(r.get("tag") for rs in recs.values() for r in rs):
            return empty

        def inside(x, y, b, pad=3.0):
            return b and b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad
        mine = {t: f.get("shapes", {}).get(t) for f in fams.values() for t in f["tags"]}
        drawn = {t: (f.get("outlines") or {}).get(t) for f in fams.values() for t in f["tags"]}
        looks_of = {n: {v for v in (f.get("outlines") or {}).values() if v} for n, f in fams.items()}
        syms = None
        table: Dict[str, Dict[str, int]] = {}
        refused: List[Dict[str, Any]] = []
        numbers: Dict[str, Dict[str, Any]] = {}
        for t in marks:
            rs = [r for rl in recs.values() for r in rl if r.get("tag") == t]
            places = printed.get(t, [])
            counted = 0
            left: List[Tuple[float, float]] = []
            aside: List[List[Any]] = []
            boxes = [r.get("label_box") for r in rs]
            used = set()
            for x, y in places:
                hit = next((i for i, b in enumerate(boxes) if i not in used and inside(x, y, b)), None)
                if hit is not None:
                    used.add(hit)
                    counted += 1
                    continue
                if syms is None:
                    syms = tag_symbols_of(page).get("symbols", [])
                why = set_aside_of(page, t, x, y, mine.get(t), legend, syms, set(marks), drawn.get(t))
                if why:
                    aside.append([x, y, why])
                left.append((x, y))
            # a record whose outline holds no printed place of the mark (an OCR read has no printed word: not one)
            orphan_recs = len([i for i, r in enumerate(rs) if i not in used and r.get("count_basis") != "tag_symbol_ocr"])
            if places or rs:
                table[t] = {"counted": len(rs), "census": len(places), "uncounted": len(left),
                            "records_without_a_printed_place": orphan_recs, "refused": int(bool(left or orphan_recs)),
                            "uncounted_at": left, "aside": aside,
                            "compound": [[x, y, w, n] for x, y, w, n in joined.get(t, [])],
                            "reconciled": outlines_reconciled(page, t, [{"x": b["label_at"][0], "y": b["label_at"][1]}
                                                                    for b in rs if b.get("label_at")], drawn.get(t), family_of),
                            "read_at": [{"x": float(r["label_at"][0]), "y": float(r["label_at"][1]),
                                         "box": [float(v) for v in r["label_box"]], "shape": mine.get(t) or "rect", "text": t}
                                        for r in rs if r.get("label_at") and r.get("label_box")]}
            if left or orphan_recs:
                refused.append({"tag": t, "printed_unseated": len(left) + orphan_recs})
                numbers[t] = {"symbols_read": len(rs), "printed": len(rs) + len(left)}
                if not rs and left:
                    looks = looks_of.get(family_of[t]) or _read_looks(
                        page, [r for n, rl in recs.items() for r in rl if r.get("tag")
                               and (fams.get(n) or {}).get("kind") == fams[family_of[t]].get("kind")])
                    table[t]["looks"] = sorted(looks)       # (asked again when some of the places are settled: plan_lookalikes)
                    if said := _stand_elsewhere(page, left, looks):
                        numbers[t]["elsewhere"] = said
        # A TAG THAT WAS READ IS ALWAYS COUNTED AND STORED, whatever else prints the same letters: while a place is open
        # its count is "at least N" wherever it is said (mark_open).
        short = {r["tag"] for r in refused}
        for name in recs:
            for r in recs[name]:
                if r.get("tag") in short:
                    r["count_confirmed"] = False
        return {"refused": sorted(refused, key=lambda c: c["tag"]), "numbers": numbers, "table": table}
    except Exception as e:                          # never silently count without the check
        log.exception("census guard failed: %r", e)
        bad = sorted({r["tag"] for rl in recs.values() for r in rl if r.get("tag")})
        for name in recs:
            recs[name] = [r for r in recs[name] if r.get("tag") not in bad]
        return {"refused": [{"tag": t, "printed_unseated": -1} for t in bad], "numbers": {}, "table": {}}


#: a layer that identifies things of another kind than doors and windows (areas, rooms, equipment ...)
OTHER_IDEN_LAYER = re.compile(r"(?i)-IDEN$")


def _read_looks(page, records: Sequence[Dict[str, Any]]) -> set:
    """The outlines of the tags of one kind (doors, windows) that are read on this sheet."""
    return {look for r in records[:12] if r.get("label_at") and (look := outline_look(page, *map(float, r["label_at"][:2]))[0])}


def _stand_elsewhere(page, places: Sequence[Tuple[float, float]], looks: set) -> str:
    """Where the letters of a mark stand when NONE of them stands in a tag of its schedule: in a table, in the legend (its
    own row "W1 WINDOW TAG", or a sample drawn there), in an outline
    that none of that schedule's tags has or that is drawn on the tag layer of another kind of thing, or as plain text with
    no door and no window drawn near it. "" when one of them may be a tag. The words change, the refusal stays."""
    from lib import plan_tag_symbols as pts
    from lib.plan_sheet import _pts
    from lib.plan_legend_samples import samples
    regions, table, other, plain, legend = pts.proven_schedule_regions(page), 0, 0, 0, 0
    key = samples(page)
    drawn = [d["rect"] for d in page.drawings if d.get("rect") and _symbol_kind(d.get("layer") or "")]

    def others(x, y, look, layer) -> bool:
        return bool(looks and look and look not in looks or _on_another_kind_of_tag_layer(page, x, y)
                    or look and OTHER_IDEN_LAYER.search(layer) and not IDEN_LAYER.search(layer))
    for x, y in places:
        here = [w for w in _words_of(page) if w[1] <= x <= w[3] and w[2] <= y <= w[4]]
        if here and pts.table_place(here[0], regions):
            table += 1
        elif _is_legend_key(page, x, y) or any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in key):
            legend += 1
        elif others(x, y, *(at := outline_look(page, x, y))):
            other += 1
        elif not at[0] and drawn and not any(math.hypot(max(b[0] - x, 0, x - b[2]), max(b[1] - y, 0, y - b[3])) <= _pts(LABEL_SEARCH_IN)
                                             for b in drawn):
            plain += 1
        else:
            return ""
    return " and ".join(s for s in (f"{table} in a table" if table else "",
                                    f"{legend} in the legend" if legend else "",
                                    f"{other} in an outline that no tag of its schedule has" if other else "",
                                    f"{plain} as text away from every door and window" if plain else "") if s)


def removal_layer_tags(page, fams: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """[{"text", "at", "box", "layer", "drawn_at"}] - each schedule tag whose
    drawn opening is on a REMOVAL_LAYER: symbol_at_label, offered that
    layer's ink beside the door/window layers' (the same search floor_records
    runs), seeds on the removal ink. A tag the removal ink merely sits near
    - a partition, the swing of a door that is its own - is not one: the
    nearest drawn object decides. Reads the page; changes nothing."""
    from lib.plan_sheet import _pts, symbol_objects

    family_of = {t for f in fams.values() for t in f.get("tags") or []}
    objs = symbol_objects(page)
    rm = [o for o in objs if o.get("points") and is_removal_layer(o.get("layer"))]
    if not rm:
        return []
    # A-DOOR-DEMO is a door layer by name and a removal layer by status: its
    # ink is offered as removal ink, never as an opening's own symbol
    sym = [o for o in objs if o.get("points") and _symbol_kind(o.get("layer"))
           and not is_removal_layer(o.get("layer"))]
    rm_boxes = {tuple(psym._bbox(o["points"])): o["layer"] for o in rm}
    sym_boxes = {tuple(psym._bbox(o["points"])) for o in sym}
    out = []
    for t in read_tags(page):
        if t["legend"] or t["text"] not in family_of:
            continue
        rep: Dict[str, Any] = {}
        pos, _n = psym.symbol_at_label((t["x"], t["y"]), sym + rm, _pts(LABEL_SEARCH_IN),
                                       _pts(SYMBOL_SPAN_IN), label_boxes=[t["box"]],
                                       report=rep)
        seed = tuple(rep["seed"]) if rep.get("seed") is not None else None
        if pos is None or seed not in rm_boxes or seed in sym_boxes:
            continue
        out.append({"text": t["text"], "at": (t["x"], t["y"]), "box": t["box"],
                    "layer": rm_boxes[seed], "drawn_at": tuple(pos),
                    "drawn_box": tuple(rep["bbox"]) if rep.get("bbox") else None})
    return out


#: a removal path wholly inside a named tag's drawn opening (its box, this
#: much slack for the stroke) is that tag's ink
DRAWN_BOX_SLACK_PT = 1.0


def removal_layer_ink(page, hits: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{layer: {"objects", "tagged", "untagged", "box"}} - every path drawn on a
    removal layer of one page (an object is one path as the PDF draws it,
    plan_page's drawings), split by whether it is a NAMED TAG'S INK: wholly
    inside the drawn opening (`drawn_box`) of a removal_layer_tags hit on the
    same layer. "box" is the untagged paths' extent. Reads only."""
    out: Dict[str, Dict[str, Any]] = {}
    boxes: Dict[str, List[Tuple[float, ...]]] = {}
    for h in hits or ():
        if h.get("drawn_box"):
            b = h["drawn_box"]
            boxes.setdefault(h["layer"], []).append(
                (b[0] - DRAWN_BOX_SLACK_PT, b[1] - DRAWN_BOX_SLACK_PT,
                 b[2] + DRAWN_BOX_SLACK_PT, b[3] + DRAWN_BOX_SLACK_PT))
    for d in page.drawings:
        layer = d.get("layer") or ""
        if not is_removal_layer(layer):
            continue
        r = d.get("rect") or (0.0, 0.0, 0.0, 0.0)
        mine = any(b[0] <= r[0] and b[1] <= r[1] and r[2] <= b[2] and r[3] <= b[3]
                   for b in boxes.get(layer, ()))
        e = out.setdefault(layer, {"objects": 0, "tagged": 0, "untagged": 0, "box": None})
        e["objects"] += 1
        if mine:
            e["tagged"] += 1
            continue
        e["untagged"] += 1
        bx = e["box"]
        e["box"] = tuple(r) if bx is None else (min(bx[0], r[0]), min(bx[1], r[1]),
                                                 max(bx[2], r[2]), max(bx[3], r[3]))
    return out


def removal_layer_health(page, sheet: str, fams: Dict[str, Dict[str, Any]], *,
                         track: str, label: Optional[str] = None, units=None,
                         records: Optional[Dict[str, List[Dict[str, Any]]]] = None,
                         hits: Optional[List[Dict[str, Any]]] = None,
                         question: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """One set-health item (lib.plan_set_health.DRAWN_ON_REMOVAL_LAYER) per
    removal layer of one plan whose ink is the drawn opening of a tag:

      "A-100.00 (the owner's post-CO set, 6/9/26): 1A's F, G and a W1 are
       drawn on layer TO REMOVE; their symbols are not on the door/window
       layers"

    The unit is the membership map's for the removal ink (`units`, a
    plan_takeoff.Units, when the floor has one). "a W1" when the unit has
    more of that tag than the removal layer draws (`records`, floor_records'
    rows for the plan: the unit's placed tags). A flag only: it is appended
    to the track's set health, and no row is read or written by it."""
    from lib.plan_set_health import DRAWN_ON_REMOVAL_LAYER

    hits = [dict(h) for h in (removal_layer_tags(page, fams) if hits is None else hits)]
    if not hits:
        return []
    for h in hits:
        unit = None
        if units is not None:
            unit, _how = units.unit_of_normal(*h["drawn_at"])
        h["unit"] = unit if unit and not unit.startswith("non-unit:") else None
    placed: Dict[Tuple[Any, str], int] = {}
    hit_at = {(round(h["at"][0], 1), round(h["at"][1], 1)) for h in hits}
    for recs in (records or {}).values():
        for r in recs:
            at = r.get("label_at")
            if not r.get("tag") or not r.get("unit") or (
                    at and (round(at[0], 1), round(at[1], 1)) in hit_at):
                continue
            placed[(r["unit"], r["tag"])] = placed.get((r["unit"], r["tag"]), 0) + 1
    where = _where(sheet, track, label, question)
    out = []
    for layer in sorted({h["layer"] for h in hits}):
        mine = sorted((h for h in hits if h["layer"] == layer),
                      key=lambda h: (h["unit"] or "~", h["text"], h["at"][1], h["at"][0]))
        groups: List[str] = []
        for unit in sorted({h["unit"] for h in mine}, key=lambda u: u or "~"):
            texts = [h["text"] for h in mine if h["unit"] == unit]
            words = []
            for tx in sorted(set(texts), key=texts.index):
                k = texts.count(tx)
                n = k + placed.get((unit, tx), 0)
                words.append(tx if k == n == 1 else f"a {tx}" if k == 1
                             else f"{k} {tx}" if k == n else f"{k} of its {n} {tx}")
            phrase = words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]
            groups.append(f"{unit}'s {phrase}" if unit else f"tag {phrase}" if len(texts) == 1
                          else f"tags {phrase}")
        one = len(mine) == 1
        leaf = layer.split("|")[-1]
        out.append({"kind": DRAWN_ON_REMOVAL_LAYER, "sheet": sheet, "subject": leaf,
                    "track": track, "layer": layer,
                    "tags": [{"tag": h["text"], "unit": h["unit"],
                              "at": [round(h["at"][0], 1), round(h["at"][1], 1)],
                              "drawn_at": [round(h["drawn_at"][0], 1), round(h["drawn_at"][1], 1)]}
                             for h in mine],
                    "detail": f"{where}: {'; '.join(groups)} {'is' if one else 'are'} drawn on "
                              f"layer {leaf}; {'its symbol is' if one else 'their symbols are'} "
                              f"not on the door/window layers"})
        _mark(out[-1], question)
    return out


def _where(sheet: str, track: str, label: Optional[str],
           question: Optional[Dict[str, Any]]) -> str:
    """'A-100.00 (the owner's post-CO set, 6/9/26)'; a plan read under an open
    set question says so: 'A.1.3 (filed set; the A.1.x plans, an open set
    question)'."""
    q = f"; {question['short']}, an open set question" if question else ""
    return f"{sheet} ({label or (track + ' set')}{q})"


def _mark(item: Dict[str, Any], question: Optional[Dict[str, Any]]) -> None:
    """An item of a plan read under an open set question carries the
    question, as that plan's rows do (lib.plan_set_questions.ROW_KEY)."""
    if question:
        from lib import plan_set_questions as psq
        item.update({psq.ROW_KEY: question["id"], psq.ROW_LABEL: question["short"]})


def removal_layer_ink_health(page, sheet: str, *, track: str, label: Optional[str] = None,
                             hits: Sequence[Dict[str, Any]] = (),
                             question: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """One SHEET-level set-health item (lib.plan_set_health.REMOVAL_LAYER_INK,
    ruling 37) per removal layer of one plan that draws ink no door/window
    tag names - every path on the layer that is not a named tag's drawn
    opening (removal_layer_ink, over `hits`, removal_layer_tags' for the
    same page):

      "A-104.00 (the owner's post-CO set, 6/9/26): 80 objects are drawn on
       layer TO REMOVE and no door or window tag names them"

    "more objects" when the same layer also draws a named tag's opening
    (that tag is drawn_on_removal_layer's item). `question` is the open set
    question the plan is read under (lib.plan_set_questions), named in the
    item. A flag only: it refuses nothing (ruling 40)."""
    from lib.plan_set_health import REMOVAL_LAYER_INK

    where = _where(sheet, track, label, question)
    out = []
    for layer, e in sorted(removal_layer_ink(page, hits).items()):
        n = e["untagged"]
        if not n:
            continue
        leaf = layer.split("|")[-1]
        more = "more " if e["tagged"] else ""
        what = (f"1 {more}object is drawn on layer {leaf} and no door or window tag names it"
                if n == 1 else
                f"{n} {more}objects are drawn on layer {leaf} and no door or window tag "
                f"names them")
        item = {"kind": REMOVAL_LAYER_INK, "sheet": sheet, "subject": leaf, "track": track,
                "layer": layer, "objects": n, "tagged_objects": e["tagged"],
                "box": [round(v, 1) for v in e["box"]], "detail": f"{where}: {what}"}
        _mark(item, question)
        out.append(item)
    return out


def removal_layer_items(page, sheet: str, fams: Dict[str, Dict[str, Any]], *, track: str,
                        label: Optional[str] = None, units=None,
                        records: Optional[Dict[str, List[Dict[str, Any]]]] = None,
                        question: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Every removal-layer item of one plan: the tags drawn on a removal layer
    (removal_layer_health) and the ink no tag names (removal_layer_ink_health),
    the page's removal ink read once. Called for every floor of the pass AND
    every plan read under a set question (ruling 39). Flags only."""
    hits = removal_layer_tags(page, fams)
    out = removal_layer_health(page, sheet, fams, track=track, label=label, units=units,
                               records=records, hits=hits, question=question)
    return out + removal_layer_ink_health(page, sheet, track=track, label=label, hits=hits,
                                          question=question)


def _refused_tags(space: Optional[Dict[str, Any]]) -> List[str]:
    """Units whose region the map refused or left incomplete (run_takeoff's)."""
    if not space:
        return []
    return sorted(({t for r in space.get("refused") or []
                    for t in (r[1] if isinstance(r, (list, tuple)) and len(r) > 1 else [])}
                   | set(space.get("incomplete") or {})) - {"UNKNOWN"})


def _unlisted_unproven_sheets(floors, open_page, health, track) -> List[Dict[str, Any]]:
    """A BUILDING TOTAL FOR A TAG NO SCHEDULE LISTS IS CONFIRMED ONLY IF EVERY PLAN SHEET THAT PRINTS IT IS PROVEN. A sheet where
    the text layer prints the mark but no tag outline was read has no orphan, so it wrote no item at all and the total
    silently left it out (S18: 49 of a real 56). Every plan sheet of the track that prints a mark some other sheet reported as
    unlisted, and has no item for it, gets one that carries no proof: the takeoff refuses the building figure for the mark."""
    have = {(h.get("sheet"), h.get("subject")) for h in health if h.get("kind") == "plan_tag_not_in_schedule"}
    marks = sorted({m for _s, m in have})
    out: List[Dict[str, Any]] = []
    if not marks:
        return out
    from lib import plan_tag_symbols as pts
    for f in floors:
        sheet = f["a_sheet"]
        want = [m for m in marks if (sheet, m) not in have]
        if not want:
            continue
        try:
            pg = open_page(f["arch_p"])
            got = pts.printed_places(pg, want)
        except Exception as e:                      # a sheet that cannot be read is a sheet that is not proven
            log.exception("openings %s unlisted census failed: %r", sheet, e)
            got = {m: [(0.0, 0.0)] for m in want}
        for m, ws in sorted(got.items()):
            if ws:
                out.append({"kind": "plan_tag_not_in_schedule", "sheet": sheet, "subject": m, "track": track,
                            "detail": f"{m} is printed {len(ws)} time(s) on {sheet} ({track} set) but no door or window schedule "
                                      f"lists it, and no tag outline was read there: not counted",
                            "printed_at": [[round(float(x), 2), round(float(y), 2)] for x, y in ws],
                            "unlisted_why": f"printed {len(ws)} time(s) with no tag outline read"})
    return out


def drawing_print(page) -> str:
    """EVERY LINE OF THE DRAWING, to the point, and nothing of its words: two plans with the same one are one drawing
    (a typical floor), and one look covers both. "" when it cannot be told."""
    try:
        boxes = sorted(tuple(int(round(v)) for v in d["rect"]) for d in page.drawings if d.get("rect"))
    except Exception:
        return ""
    return hashlib.sha1(repr(boxes).encode()).hexdigest() if boxes else ""


#: how many read tags of one family on a sheet may stand outside its shape without unproving it there
COVERED_FEW = 2


def _alike(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """One tag shape at any size, as loosely as a person would say it: the same proportions and the same filled share. The
    sharp corners of a rounded outline come and go with how finely it was drawn, so only a count far off tells two apart."""
    if not a["short"] or not b["short"]:
        return False
    return (abs(math.log((a["long"] / a["short"]) / (b["long"] / b["short"]))) <= math.log(1.25)
            and abs(a["fill"] - b["fill"]) <= 0.06 and abs(len(a["corners"]) - len(b["corners"])) <= 4)


def _another_shape(o: Dict[str, Any], known: Sequence[Dict[str, Any]]) -> bool:
    """drawn whole, about as large as this family's tags, and in none of their shapes. An outline joined to a door jamb (its two
    sides are not alike) or a long thin box is not the tag's own, and says nothing about it."""
    a = o["shape"]
    return (not any(_alike(a, k) for k in known)
            and all(a["short"] >= 0.6 * k["short"] and a["long"] <= 2.0 * k["long"] for k in known) and _evenly_drawn(o))


def _unread_outlines(sheets, marks) -> List[Dict[str, Any]]:
    """the outlines round the printed marks of a family that no tag was read for, on the plans with no layers"""
    out = []
    for _s, _t, pg, got in sheets:
        if not got.get("tag_symbols"):
            continue
        for t, row in (got.get("census") or {}).items():
            for x, y in (row.get("uncounted_at") or []) if t in marks else []:
                o = outline_round(pg, float(x), float(y), t) or outline_round(pg, float(x), float(y), t, 2 * STROKE_TAG_PT)
                if o and holds_only(words_inside(_words_of(pg), o), t):
                    out.append(o)
    return out


def doubt_odd_shapes(sheets, reads_on, shapes: Dict[str, List[Dict[str, Any]]], family_of: Dict[str, str]
                     ) -> Dict[int, List[Dict[str, Any]]]:
    """ON A PLAN WITH NO DOOR AND WINDOW LAYERS a tag is known by its outline alone, so a mark drawn cleanly in ANOTHER shape
    than its family's tags (a D3 in a triangle where every door tag is a diamond) is not known to be one. It is taken out of
    the read tags and left open in the census: asked, and the count is "at least N" without it.

    The family's shape is the learned one, or, while too few tags were read to learn it, the one more than half of its
    printed marks stand in - the ones the app could not read as tags too: where five W1s are printed in triangles and none was
    read, the one W1 read in a diamond is the odd one. A tag whose outline is not clean (joined to other lines, a word over it) is not in another shape: it counts.
    Changes the reads in place; returns {sheet index: [the records taken out]}."""
    mine: Dict[str, List[Tuple[int, Dict[str, Any]]]] = {}
    for i, ((_s, _t, pg, got), here) in enumerate(zip(sheets, reads_on)):
        if not got.get("tag_symbols"):
            continue
        for r in here:
            if r["outline"] and holds_only(words_inside(_words_of(pg), r["outline"]), r["mark"]):
                mine.setdefault(r["family"], []).append((i, r))
    out: Dict[int, List[Dict[str, Any]]] = {}
    for fam, rs in mine.items():
        known = [s["shape"] for s in shapes.get(fam) or []]
        printed = [r["outline"]["shape"] for _i, r in rs]
        if not known:
            of = {t for t, f in family_of.items() if f == fam}
            unread = [o["shape"] for o in _unread_outlines(sheets, of) if _evenly_drawn(o)]
            for votes in ([printed + unread] if unread else []) + [printed]:
                alike = max(([q for q in votes if _alike(q, sh)] for sh in votes), key=len)
                known = [alike[0]] if 2 * len(alike) > len(votes) else []
                if known:
                    printed = votes
                    break
        for i, r in rs:
            if len(printed) > 1 and _another_shape(r["outline"], known):
                got = sheets[i][3]
                for name, recs in got["records"].items():
                    gone = [q for q in recs if q.get("tag") == r["mark"] and q.get("label_at")
                            and abs(q["label_at"][0] - r["x"]) < 0.5 and abs(q["label_at"][1] - r["y"]) < 0.5]
                    if gone:
                        got["records"][name] = [q for q in recs if not any(q is g for g in gone)]
                        out.setdefault(i, []).extend(gone)
                        _leave_open(got, r["mark"], (float(r["x"]), float(r["y"])))
        reads = {id(r) for i, r in rs if any(q.get("label_at") and abs(q["label_at"][0] - r["x"]) < 0.5
                                             and abs(q["label_at"][1] - r["y"]) < 0.5 for q in out.get(i, []))}
        for here in reads_on:
            here[:] = [r for r in here if id(r) not in reads]
    return out


def _leave_open(got: Dict[str, Any], mark: str, at: Tuple[float, float]) -> None:
    """One read place of the census becomes an open one, with the numbers the refusal says."""
    row = got["census"][mark]
    row["read_at"] = [r for r in row["read_at"] if abs(r["x"] - at[0]) >= 0.5 or abs(r["y"] - at[1]) >= 0.5]
    row["uncounted_at"] = list(row["uncounted_at"]) + [at]
    row.update(counted=row["counted"] - 1, uncounted=len(row["uncounted_at"]), refused=1, reconciled=False)
    got["count_refused"] = sorted([c for c in got.get("count_refused") or [] if c["tag"] != mark] + [
        {"tag": mark, "printed_unseated": len(row["uncounted_at"]) + row["records_without_a_printed_place"]}], key=lambda c: c["tag"])
    got["count_numbers"] = dict(got.get("count_numbers") or {}, **{
        mark: {"symbols_read": row["counted"], "printed": row["counted"] + len(row["uncounted_at"])}})
    for recs in got["records"].values():
        for r in recs:
            if r.get("tag") == mark:
                r["count_confirmed"] = False


def _says_several(text: Any, mark: str) -> bool:
    """the text is this mark with a number of its own: "(2) W1", "(2)-W1", "2-W1", "W1 X2", "W1 (2)", "W1 (x2)", "W1 TYP (2)" """
    m, n = re.escape(mark), r"(?:[2-9]|[1-9]\d)"
    return bool(re.fullmatch(rf"(?:\({n}X?\)\s?-?|{n}\s?[-X])\s?{m}|{m}\s?(?:TYP\.?\s?)?(?:X\s?{n}|\(X?\s?{n}\s?X?\))", re.sub(r"\s+", " ", str(text)).strip().upper()))


def _more_than_one(text: Any, mark: str) -> bool:
    """what is printed in this mark's own outline, or as one word with it, says the mark twice or a small number beside it
    ("D5 (x2)", "2 D5", "D5-2", "D5 TYP (2)", "D5,D5"): it may stand for several. A size or another mark's number is not that."""
    t = re.sub(r"\s+", " ", str(text or "")).strip().upper()
    own = rf"(?<![A-Z0-9]){re.escape(mark)}(?![A-Z0-9])" if not re.search(r"\d", mark) else rf"(?<![A-Z]){re.escape(mark)}(?!\d)"
    rest, n = re.subn(own, " ", t)
    rest = re.sub(r"[A-Z]+-?\d+[A-Z]?", lambda m: m.group(0) if re.fullmatch(r"X\d+", m.group(0)) else " ", rest)
    return n > 1 or n == 1 and bool(re.search(r"(?<![\d.'\"/#])[2-9](?![\d.'\"/A-WYZ]|\s?-?\s?\d)", rest))


_N = r"(?:[2-9]|[1-9]\d)"
#: a note that says a tag stands for several ("(2)", "X2", "TYP. OF 2", "(PAIR)", "QTY: 2", "2 REQ'D"), the whole of it: a closed list
_SEVERAL_NOTE = re.compile(rf"\(\s?{_N}\s?\)(?:\s?TYP\.?)?|\(?(?:X\s?{_N}|{_N}\s?X|(?:TYP\.?\s?)?OF\s{_N}|TYP\.?\s?\(\s?{_N}\s?\)?|PAIR|PR\.?|QTY\.?\s?:?\s?{_N}"
                           rf"|{_N}\s?(?:REQ'?D\.?|REQUIRED|TYP\.?|THUS|PLACES))\)?")
_FLOOR = r"(?:\d{1,2}(?:ST|ND|RD|TH)|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)"
#: a note that names the floors a tag is on ("3RD FL. ONLY", "(2ND FLR)", "@ 2ND & 3RD FLOOR"), the whole of it
_FLOOR_NOTE = re.compile(rf"\(?(?:(?:@|AT|ON)\s?)?{_FLOOR}(?:\s?(?:,|&|AND|TO|THRU|-)\s?{_FLOOR})*\s?(?:FLOORS?|FLRS?|FL)\.?(?:\s?ONLY)?\)?")
#: a note this near a tag's outline is that tag's (or a letter and a half of its own size, when that is more)
NOTE_REACH_PT = 9.0


def notes_beside(page, got: Dict[str, Any], family_of: Dict[str, str], title: str = ""
                 ) -> Tuple[List[Tuple[str, float, float, str]], List[Tuple[str, float, float, str]]]:
    """([(mark, x, y, the note)] of the tags with a note right beside, over or under them that says they stand for several, and the
    same of those whose note names a floor, on a sheet drawn for several floors). A note belongs to the tag nearest to it."""
    from lib import plan_lookalikes as la
    from lib.plan_sheet_roles import title_levels
    if not _has_word_boxes(page):
        return [], []
    words, typical = once(_words_of(page)), len(title_levels(title)) > 1
    notes: Dict[Any, Tuple[str, bool, Tuple[float, ...]]] = {}
    for w in words:
        if not re.match(rf"\(?(?:{_N}(?!\d)|X\s?\d|TYP|OF$|PAIR|PR\b|QTY|@|AT$|ON$|{_FLOOR})", str(w[0]).upper()):
            continue
        line = la._line(words, (w[1] + w[3]) / 2, (w[2] + w[4]) / 2)
        while line and str(line[0][0]).strip().upper() in family_of:
            line = line[1:]
        while line and str(line[-1][0]).strip().upper() in family_of:
            line = line[:-1]
        text = " ".join(str(v[0]) for v in line).strip().upper().replace("\u2019", "'")
        several = bool(_SEVERAL_NOTE.fullmatch(text))
        if several or typical and _FLOOR_NOTE.fullmatch(text):
            notes[(round(line[0][1]), round(line[0][2]))] = (text, several, (
                min(v[1] for v in line), min(v[2] for v in line), max(v[3] for v in line), max(v[4] for v in line)))
    if not notes:
        return [], []
    tags = [(t, float(x), float(y)) for t, row in sorted((got.get("census") or {}).items())
            for x, y in list(row.get("uncounted_at") or []) + [(r["x"], r["y"]) for r in row.get("read_at") or []]]
    tags += [("", float(o["x"]), float(o["y"])) for o in got.get("orphans") or [] if "x" in o]
    boxes = []
    for t, x, y in tags:
        b = _word_box_at(page, x, y)
        o = outline_round(page, x, y, t) if min(math.hypot(max(n[2][0] - x, 0, x - n[2][2]), max(n[2][1] - y, 0, y - n[2][3])) for n in notes.values()) < 60 else None
        g = b[3] - b[1]                                    # an outline drawn in pieces, or none: a letter's height round the mark
        boxes.append(tuple(o["rect"]) if o else (b[0] - g, b[1] - g, b[2] + g, b[3] + g))
    several, floors = [], []
    for text, many, n in notes.values():
        off = [math.hypot(max(b[0] - n[2], 0, n[0] - b[2]), max(b[1] - n[3], 0, n[1] - b[3])) for b in boxes]
        if off and min(off) <= max(NOTE_REACH_PT, 1.5 * (n[3] - n[1])):
            for (t, x, y), d in zip(tags, off):
                if t and d <= min(off) + 0.5:
                    (several if many else floors).append((t, x, y, text))
    return several, floors


def lettered_doubts(page, reads: Sequence[Dict[str, Any]], places: Sequence[Tuple[str, float, float]], family_of: Dict[str, str],
                    drawn: Dict[str, List[Dict[str, Any]]]) -> List[Tuple[str, float, float, str]]:
    """[(mark, x, y, the text)] - the outlines drawn like a family's read tags whose text holds one of its lettered marks and
    something more (letters_in), where that mark is neither read nor asked about (`places`)."""
    lettered = {family_of[m] for m in family_of if re.fullmatch(r"[A-Z]{1,2}", m)} & set(drawn)
    if not lettered or not _has_word_boxes(page):
        return []
    from lib import plan_tag_symbols as pts
    words, out = _words_of(page), []
    regions = pts.proven_schedule_regions(page)
    for o in drawn_outlines(page, sorted({d["layer"] for f in lettered for d in drawn[f]})):
        fams_ = {f for f in lettered if any(_scaled_shape(o["shape"], d["shape"]) for d in drawn[f])}
        inside = words_inside(words, o) if fams_ else []
        if not inside or is_other_text(inside) or pts.in_proven_region(("", o["x"], o["y"], o["x"], o["y"], "ltr"), regions):
            continue
        r, text = o["rect"], texts_of(inside)[0]
        here = {m for m, x, y in places if r[0] - 1 <= x <= r[2] + 1 and r[1] - 1 <= y <= r[3] + 1}
        out += [(m, o["x"], o["y"], text) for m in letters_in(text, family_of) if family_of[m] in fams_ and m not in here]
    return out


def doubts_of(page, sheet: str, got: Dict[str, Any], reads: Sequence[Dict[str, Any]], family_of: Optional[Dict[str, str]] = None,
              drawn: Optional[Dict[str, List[Dict[str, Any]]]] = None, listed: Sequence[str] = (), title: str = "", unread: Sequence[str] = (),
              tagged: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """[{"mark", "x", "y", "why"}] - what on this sheet no answer settles, so the mark's count is never exact: a tag printed with a
    number of its own ("(2) W1"), and a second drawing on the sheet that may show the same doors and windows again."""
    from lib import plan_lookalikes as la
    several = [(t, x, y, w) for t, row in sorted((got.get("census") or {}).items()) for x, y, w, n in row.get("compound") or [] if n > 1 or _more_than_one(w, t)]
    try:
        for t, row in sorted((got.get("census") or {}).items()):       # "(2)" and "W1" as two words of one outline
            for x, y in list(row.get("uncounted_at") or []) + [(r["x"], r["y"]) for r in row.get("read_at") or []]:
                o = outline_round(page, float(x), float(y), t) or _round_word(_closed_outlines(page), float(x), float(y), 10.0, 10.0, 6.0)
                beside = " ".join(str(w[0]) for w in once(la._line(_words_of(page), float(x), float(y))))
                for w, its_own in [(w, True) for w in (texts_of(words_inside(_words_of(page), o)) if o else [])] + [(beside, False)]:
                    if (_says_several(w, t) or its_own and _more_than_one(w, t)) and not any(q[0] == t and math.hypot(q[1] - x, q[2] - y) < 6 for q in several):
                        several.append((t, x, y, w))
    except Exception as e:
        log.exception("numbers beside tags on %s not read: %r", sheet, e)
    floors: List[Tuple[str, float, float, str]] = []
    try:
        near, floors = notes_beside(page, got, family_of or {}, title)
        several += [n for n in near if not any(q[0] == n[0] and math.hypot(q[1] - n[1], q[2] - n[2]) < 6 for q in several)]
    except Exception as e:
        log.exception("notes beside tags on %s not read: %r", sheet, e)
    out = [{"mark": t, "x": round(float(x), 2), "y": round(float(y), 2),
            "why": f", unless some are not on every floor of the sheet: sheet {sheet} also prints \"{w}\" beside a tag"} for t, x, y, w in floors]
    out += [{"mark": t, "x": round(float(x), 2), "y": round(float(y), 2),
            "why": f": a tag that reads \"{re.sub(r'[^ -~]', '', str(w))[:24]}\" may stand for more than one"} for t, x, y, w in several]
    try:
        places = [(t, float(x), float(y)) for t, row in (got.get("census") or {}).items() for x, y in list(row.get("uncounted_at") or []) + [
            (r["x"], r["y"]) for r in row.get("read_at") or []]]
        for t, x, y, w in lettered_doubts(page, reads, places, family_of or {}, drawn or {}):
            # `one`: a person who names this very place the mark has settled it (plan_sheet_check.apply)
            out.append({"mark": t, "x": round(float(x), 2), "y": round(float(y), 2), "one": not re.search(r"(?<!\d)[2-9](?!\d)", str(w)),
                        "why": f": a tag that reads \"{re.sub(r'[^ -~]', '', str(w))[:24]}\" may be one more"})
    except Exception as e:
        log.exception("lettered tags of %s not read: %r", sheet, e)
    # A TAG NO SCHEDULE LISTS, ONE LETTER FROM A MARK ONE DOES (relatives_of): it keeps its own row, and that mark is "at least".
    # `tag`: whatever a person says this very tag is settles it (plan_sheet_check.apply)
    relatives = [(o["text"], o["x"], o["y"]) for o in got.get("orphans") or [] if "x" in o and _spelled(o["text"]) not in listed]
    try:
        relatives += stray_relatives(page, got, family_of or {}, listed, drawn or {}, tagged)
    except Exception as e:
        log.exception("unlisted tags of %s not looked for: %r", sheet, e)
    out += relative_doubts(relatives, family_of or {}, unread)
    out += relative_doubts([(o["text"], o["x"], o["y"]) for o in got.get("orphans") or [] if "x" in o and _spelled(o["text"]) not in listed
                            and look_alikes_of(o["text"], family_of or {}) and _at_an_opening(page, o)], family_of or {}, unread, look_alikes_of)
    try:
        tags = list(reads) + [{"mark": m, "x": x, "y": y} for m, u in (got.get("unlisted") or {}).items()
                              if u.get("proven") for x, y, _b in u.get("places") or []]
        for r, title in la.in_second_drawings(page, tags):
            out.append({"mark": r["mark"], "x": round(float(r["x"]), 2), "y": round(float(r["y"]), 2),
                        "why": f", unless some are drawn twice: sheet {sheet} also holds \"{title}\""})
    except Exception as e:
        log.exception("second drawings of %s not read: %r", sheet, e)
    return out


def sheet_checks(sheets: Sequence[Tuple[str, str, Any, Dict[str, Any]]], fams: Dict[str, Dict[str, Any]],
                 track: str, doubted: Optional[Dict[str, List[Dict[str, Any]]]] = None,
                 every: Optional[Dict[str, Dict[str, Any]]] = None,     # all the schedules, those with no proven mark too
                 printed: Optional[Dict[str, List[Dict[str, Any]]]] = None
                 ) -> Tuple[List[Dict[str, Any]], List[Tuple[str, Dict[str, Any]]]]:
    """EVERY PLAN SHEET, asked about or not: the tag shapes are learned from all of them together, then each is checked
    for an outline of such a shape that holds no tag. One `tag_sheet_check` item a sheet. A sheet that cannot be checked
    says no shape was learned (its floor is then asked about), never that it is clean.

    With the shapes and the reach learned, the printed places proven not to be tags are excused (lib.plan_lookalikes):
    returns (the items, [(sheet, its read)] of the sheets where a refusal changed). `doubted` is filled with {sheet: the
    records doubt_odd_shapes took out}, `printed` {sheet: the places that print a mark no schedule lists (printed_mark)}: what
    stands there can be read, so nobody is asked."""
    from lib import plan_sheet_check as sc
    from lib import plan_lookalikes as la
    family_of = {t: n for n, f in fams.items() for t in f["tags"]}
    # the symbol each mark was proven in on the plans (prove_marks): a new read of one page cannot prove it again
    mark_shapes = {t: sh for f in fams.values() for t, sh in (f.get("shapes") or {}).items() if sh}
    noun = {n: ("door" if f.get("kind") == "door" or "DOOR" in n.upper() else "window") for n, f in fams.items()}
    reads_on: List[List[Dict[str, Any]]] = []
    learn: List[Tuple[str, str, Dict[str, Any], Sequence[Any]]] = []
    for sheet, _title, pg, got in sheets:
        here: List[Dict[str, Any]] = []
        reads_on.append(here)
        try:
            for t, row in (got.get("census") or {}).items():
                for r in row.get("read_at") or []:
                    o = outline_round(pg, float(r["x"]), float(r["y"]), t)
                    here.append({"x": r["x"], "y": r["y"], "mark": t, "noun": noun[family_of[t]],
                                 "family": family_of[t], "outline": o})
                    if o:
                        learn.append((family_of[t], t, o, words_inside(_words_of(pg), o)))
        except Exception as e:
            log.exception("tag shapes of %s not read: %r", sheet, e)
    # a mark a schedule lists that was not proven has its own line in the takeoff: an outline that holds it was read
    listed = dict({t: n for n, f in (every or fams).items() for t in [t for t, _why in f.get("unproven") or []] + list(f.get("left") or [])}, **family_of)
    scheduled = in_a_schedule(every or fams) | {_spelled(t) for t in listed}
    unread = unread_schedules(every or fams)
    shapes = learned_shapes(learn)
    first = set(shapes)
    shapes.update(shared_shapes(reads_on, learn, shapes))
    if larger_outlines(sheets, reads_on, learn, shapes):
        shapes = learned_shapes(learn)
        shapes.update(shared_shapes(reads_on, learn, shapes))
    odd_on = doubt_odd_shapes(sheets, reads_on, shapes, family_of)
    for i, gone in odd_on.items():
        if doubted is not None:
            doubted.setdefault(sheets[i][0], []).extend(gone)
    reach = la.reaches([got for _s, _t, _p, got in sheets], [pg for _s, _t, pg, _g in sheets])
    tagged: List[Dict[str, Any]] = []                # the set's tag legend, wherever it is printed
    for sheet, _title, pg, _got in sheets:
        try:
            tagged += [t for t in la.legend_tags(pg) if t not in tagged]
        except Exception as e:
            log.exception("tag legend of %s not read: %r", sheet, e)
    # the marks no schedule lists that are counted from the plans: a person may name an outline one of them
    unlisted = {m: sibling_family(m, fams) for _s, _t, _p, got in sheets for m, u in (got.get("unlisted") or {}).items()
                if u.get("proven") and not u.get("why") and sibling_family(m, fams) and m not in listed}
    out, changed = [], []
    # A KIND OF TAG WHOSE SHAPE COULD NOT BE LEARNED is looked for on every plan, the ones where none was read too: a tag the app
    # cannot read would be missed there and nothing would say so
    unknown = {r["family"] for here in reads_on for r in here} - set(shapes)
    drawn: Dict[str, List[Dict[str, Any]]] = {}      # every outline a tag was read in, by family
    for r in (r for here in reads_on for r in here if r["outline"]):
        if not any(same_shape(r["outline"]["shape"], d["shape"]) and r["outline"]["layer"] == d["layer"] for d in drawn.get(r["family"], [])):
            drawn.setdefault(r["family"], []).append(r["outline"])
    for i, ((sheet, title, pg, got), here) in enumerate(zip(sheets, reads_on)):
        try:
            excused = la.excuse(pg, got, family_of, shapes, reach, tagged)
        except Exception as e:                      # not proven: every place stays in the census and is asked
            log.exception("look-alikes of %s not proven: %r", sheet, e)
            excused = []
        if excused or i in odd_on:
            changed.append((sheet, got))
        present = {r["family"] for r in here}
        try:
            places = unaccounted_outlines(pg, shapes, listed, got.get("legend") or [], known=[
                (float(r["x"]), float(r["y"])) for r in here] + [
                (float(x), float(y)) for row in (got.get("census") or {}).values() for x, y in row.get("uncounted_at") or []] + [
                (float(e["x"]), float(e["y"])) for e in excused], reach=reach)
            if unread:
                # A SCHEDULE WHOSE MARKS COULD NOT BE READ says so itself. An outline that plainly reads a letter or a number is one of
                # its marks as likely as not: no mark offered would be a true answer, so nobody is asked.
                places = [p for p in places if not re.fullmatch(r"[A-Z]{1,2}|\d{1,3}[A-Z]?", " ".join(p["words"]).strip().upper())]
            # a mark that was not proven and is printed twice in its outline ("AA" for A, a heavy type): it has its own line too
            places = [p for p in places if not (lambda w: len(w) > 1 and w[:len(w) // 2] * 2 == w and w[:len(w) // 2] in listed
                                                and w[:len(w) // 2] not in family_of)("".join(p["words"]).upper())]
            named = [p for p in places if printed is not None and printed_mark(p, listed, family_of, fams)]
            if named:
                places = [p for p in places if p not in named]
                printed[sheet] = _counted_tags(pg, [dict(p, text=printed_mark(p, listed, family_of, fams)) for p in named], places + [
                    {"x": float(r["x"]), "y": float(r["y"]), "rect": (r["outline"] or {}).get("rect")} for r in here], reach)
            for p in places:
                p.pop("known_shape", None)
                p.pop("shape", None)
        except Exception as e:
            log.exception("tag outlines of %s not checked: %r", sheet, e)
            places, present_ok = [], set()
        else:
            # reconciled: the family's shape is learned and the tags read on the sheet stand in it. A FEW that do not
            # (a tag partly under another symbol or a dimension line) do not unprove the shape for the floor, and nobody is
            # asked about them: they were read; more than a few, and the shape is not proven here
            present_ok = set()
            for f in present:
                if f not in shapes:
                    continue
                mine = [r for r in here if r["family"] == f]
                odd = [r for r in mine if not (r["outline"] and f in shapes_of(r["outline"], shapes))]
                if len(odd) <= max(COVERED_FEW, len(mine) // 10) and len(odd) < len(mine):
                    present_ok.add(f)
        unlearned = (present - present_ok) | (unknown - present)
        out.append(sc.health_item(sheet, track, title, places, here, family_of, unlearned, shapes, present_ok,
                                  excused=excused, reach=reach, doubted=odd_on.get(i) or (), mark_shapes=mark_shapes if got.get("tag_symbols") else None,
                                  drawing=drawing_print(pg) if unlearned else "", tagged=tagged, unlisted=unlisted,
                                  doubts=doubts_of(pg, sheet, got, here, family_of, drawn, scheduled, title, unread, tagged),
                                  not_counted=sc.kinds_with_no_marks(every or fams), alone=set(shapes) - first,
                                  named=[p for ps in (printed or {}).get(sheet, {}).values() for p in ps["places"]]))
    return out, changed


def _without_doubted(rows: List[Dict[str, Any]], doubted: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """the rows without those of the records doubt_odd_shapes took out, each sheet's and family's own number with them"""
    out, less = [], {}
    for r in rows:
        px, sheet = r["payload"], str(r.get("sheet_number"))
        at = px.get("label_at")
        if at and any(q["tag"] == r.get("label") and abs(q["label_at"][0] - at[0]) < 0.5 and abs(q["label_at"][1] - at[1]) < 0.5
                      for q in doubted.get(sheet, ())):
            less[(sheet, px.get("family"))] = less.get((sheet, px.get("family")), 0) + 1
            continue
        out.append(r)
    for r in out:
        px = r["payload"]
        n = less.get((str(r.get("sheet_number")), px.get("family")))
        if n and px.get("mech_count") is not None:
            px["mech_count"] = int(px["mech_count"]) - n
    return out


def _read_twice(floors: Sequence[Dict[str, Any]], sheets: Sequence[Tuple[str, str, Any, Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
    """{sheet: its records to leave out}: A SHEET THAT DRAWS TWO FLOORS is read once for each, and what stands outside both drawings'
    boxes is seen by both reads. One tag is one door: it stays with the drawing it is nearest to."""
    box = {str(f["a_sheet"]): f["arch_p"].get("viewport_bbox") for f in floors}
    page = {str(f["a_sheet"]): f["arch_p"].get("page_id") for f in floors}

    def off(sheet, at):
        b = box[sheet]
        return math.hypot(max(b[0] - at[0], 0.0, at[0] - b[2]), max(b[1] - at[1], 0.0, at[1] - b[3]))
    seen: Dict[Any, Tuple[str, Dict[str, Any]]] = {}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for sheet, _title, _pg, got in sheets:
        if not box.get(sheet):
            continue
        for r in (r for recs in got["records"].values() for r in recs if r.get("tag") and r.get("label_at")):
            key = (page[sheet], r["tag"], round(r["label_at"][0], 1), round(r["label_at"][1], 1))
            was = seen.get(key)
            if was is None or was[0] == sheet:
                seen[key] = (sheet, r)
            elif off(sheet, r["label_at"]) < off(was[0], r["label_at"]):
                out.setdefault(was[0], []).append(was[1])
                seen[key] = (sheet, r)
            else:
                out.setdefault(sheet, []).append(r)
    return out


def may_be_listed(health: List[Dict[str, Any]]) -> None:
    """No tag is said to be in no schedule while a door or window table was not read: it is said which one may list it."""
    sheets = [str(h.get("sheet")) for h in health
              if h.get("kind") == "schedule_table_not_read" and h.get("kind_of") in ("door", "window") and h.get("sheet")]
    if not sheets:
        return
    where = ", ".join(dict.fromkeys(sheets))
    for h in health:
        if h.get("kind") == "plan_tag_not_in_schedule":
            h["detail"] = re.sub(r"(?: but)? (?:is not in the .*?schedule|no door or window schedule lists it)",
                                 f"; a table on sheet {where} may list it and was not read", str(h.get("detail")), count=1)


def run_openings(floors: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any],
                 fams: Dict[str, Dict[str, Any]], *, track: str = "filed",
                 refused: Sequence[Tuple[Dict[str, Any], str]] = (),
                 widest_door: Optional[Dict[str, Any]] = None,
                 answers: Optional[Dict[str, str]] = None,
                 progress: Optional[Callable[[str, Dict[str, Any]], Any]] = None) -> Dict[str, Any]:
    """Every opening row of one drawing track.

    `floors` are plan_glyph_pass's floors (each architectural plan with its
    units, membership map, stair links and voids, already read). `refused`
    are the plan-titled architectural pages the pairing refused, with why.

    THE SYSTEM NEVER DECIDES WHICH DRAWINGS BELONG TO A SET (ruling 21,
    lib.plan_set_questions). A refused plan whose number is not in the plan
    series (A.1.1 ... A.1.7, an unnumbered roof plan) is a question, one per
    file, and `answers` ({question id: include | exclude | replaces}, the
    stored answers) decides it on this pass:
      exclude   its pages are left out: no row;
      include   they are read at sheet scope, ordinary rows of the track;
      open      they are read at sheet scope, every row (and the refusal of
                a page that could not be read) marked with the question, so
                the gate counts the set with them and without them.
    Any other refused plan (two current A-101s; an A-1xx with no mechanical
    partner) carries tags this pass did not read: a refusal row that blocks
    its track's building figures (and its floor's, when it has one).
    A track with no door or window schedule reconciled writes nothing.
    `progress` is plan_glyph_pass.run_pass's (one "openings" step a floor;
    the set-question pages before them are the stage "set_questions")."""
    from lib import plan_set_questions as psq
    from lib.plan_pass_progress import tell
    from lib.plan_takeoff import Units

    run = with_listed({n: f for n, f in fams.items() if f["tags"]}, fams)
    rows: List[Dict[str, Any]] = []
    left = {t: n for n, f in run.items() for t in f.get("left") or []}      # in a schedule, and no mark the app can count
    summary: Dict[str, Any] = {"track": track, "families": {n: f["tags"] for n, f in run.items()},
                               "floors": [], "refused": [], "set_questions": []}
    health: List[Dict[str, Any]] = []
    if not run:                                  # nothing to count: what was not read is still said
        return {"rows": rows, "summary": summary, "questions": [],
                "health": _two_schedules(fams) + _numbered_windows(fams) + unit_health(fams) + _plans_not_read(refused, track)}
    door = widest_door or {"inches": None}
    answers = answers or {}

    def tagged(rs):
        for r in rs:
            r["payload"]["kind"] = KIND
            r["payload"]["opening_version"] = OPENING_VERSION
            r["payload"]["track"] = track
        return rs

    sheets: List[Tuple[str, str, Any, Dict[str, Any]]] = []      # (sheet, title, page, its read)
    plans: List[Tuple[str, Dict[str, Any]]] = []                 # (sheet, the index's page) of the same
    project_id = next((p.get("project_id") for p, _w in refused if p.get("project_id")), None)
    questions = psq.detect(project_id, track, refused)
    q_of = {str(pg.get("page_id")): q for q in questions for pg in q["pages"]}
    for page, why in refused:
        sheet = page.get("sheet_number") or f"{page.get('file_name')} p{page.get('page_number')}"
        if str(page.get("page_id")) in q_of:
            continue
        rows += tagged([emit.sheet_refusal(page, f"doors and windows not read: {why}",
                                           pass_key=f"openings|{sheet}", role=KIND)])
        summary["refused"].append([sheet, why])
    if questions:
        tell(progress, "stage", stage="set_questions")
    also_read: List[Dict[str, Any]] = []
    for q in questions:
        ans = answers.get(q["id"])
        # A REPLACEMENT is applied to the track's pages before this runs
        # (server._glyph_pages): a question still RAISED here has its pages
        # unreplaced - the answer could not be applied - so they stay open.
        unapplied = ans == psq.REPLACES
        if ans not in (psq.INCLUDE, psq.EXCLUDE):
            ans = None
        summary["set_questions"].append({"id": q["id"], "label": q["label"],
                                         "applied": ans or ("open (the replacement was not "
                                                            "applied)" if unapplied else "open")})
        if ans == psq.EXCLUDE:
            continue
        mark = {} if ans == psq.INCLUDE else {psq.ROW_KEY: q["id"], psq.ROW_LABEL: q["short"]}
        for page, why in refused:
            if q_of.get(str(page.get("page_id"))) is not q:
                continue
            sheet = page.get("sheet_number") or f"{page.get('file_name')} p{page.get('page_number')}"
            out: List[Dict[str, Any]] = []
            try:
                pg = open_page(page)
                got = floor_records(pg, run, None,
                                    f"refused: {sheet}: {why}: counted at sheet scope, not placed")
            except Exception as e:                  # one page never sinks the pass
                log.exception("openings %s failed: %r", sheet, e)
                got = None
                out = [emit.sheet_refusal(page, f"doors and windows not read: "
                                                f"{type(e).__name__}",
                                          pass_key=f"openings|{sheet}", role=KIND)]
            if got is not None and got.get("refused_reason"):
                out = [emit.sheet_refusal(
                    page, f"doors and windows not read: {got['refused_reason']}",
                    pass_key=f"openings|{sheet}", role=KIND)]
            elif got is not None and got["unreadable"]:
                out = [emit.sheet_refusal(
                    page, f"doors and windows not read: {len(got['unreadable'])} tag "
                          f"outline(s) with no readable tag", pass_key=f"openings|{sheet}",
                    role=KIND)]
            elif got is not None:
                sheets.append((sheet, str(page.get("sheet_title") or ""), pg, got))
                plans.append((sheet, page))
                # its doors are held to the drawing as every counted plan's are (lib.plan_plan_tags.census)
                try:
                    pg._openings_read = got
                except AttributeError:                      # (a page that keeps nothing is read again there)
                    pass
                also_read.append({"arch_p": page, "sheet": sheet, "ledger_only": bool(mark)})
                # DRAWN ON A REMOVAL LAYER, on a plan under a set question
                # too (ruling 39): flags, marked with the question when open
                try:
                    health += removal_layer_items(
                        pg, sheet, run, track=track, label=page.get("drawing_track_label"),
                        records=got["records"], question=None if mark == {} else q)
                except Exception as e:
                    log.exception("openings %s removal layer not read: %r", sheet, e)
                health += _count_refused_health(got, sheet, track)
                for t in [t for t in got["orphans"] if t["text"] not in left]:
                    health.append({"kind": "plan_tag_not_in_schedule", "sheet": sheet,
                                   "subject": t["text"], "track": track,
                                   "detail": f"{t['text']} is printed in a door/window tag on "
                                             f"{sheet} ({track} set) but {_not_listed(t['text'], fams)[0]}", **_not_listed(t["text"], fams)[1],
                                   "printed_at": [[round(float(t["x"]), 2), round(float(t["y"]), 2)]] if "x" in t else [],
                                   **_unlisted_fields(got, t["text"], page, run)})
                for name, recs in got["records"].items():
                    if not recs:
                        continue
                    res = {"records": recs, "method": "sheet_scope", "fallback_reason": None,
                           "registration": {"dx": 0.0, "dy": 0.0, "usable": True,
                                            "anchors": None, "refused": None},
                           "refused_tags": []}
                    out += emit.glyph_rows(res, mech=page, arch=page, family=name,
                                           pass_key=f"{sheet}|openings|{name}",
                                           units={"tags": [], "method": "sheet_scope",
                                                  "zero_units": False, "multi_level": {}},
                                           widest_door=door, mech_count=len(recs))
            for r in tagged(out):
                r["payload"].update(mark)
            rows += out
    located: set = set()
    for t, n in sorted(left.items()):
        health.append({"kind": "schedule_tag_not_proven", "sheet": run[n].get("sheet"), "subject": t, "family": n, "track": track,
                       "detail": f"{t} ({n}): in the schedule, but not counted - its mark is written another way than the schedule's "
                                 f"other marks, and the app cannot tell it from other numbers on the plans"})
    listed_marks = known_marks(fams)
    for i, f in enumerate(floors, 1):
        arch_p, a_sheet = f["arch_p"], f["a_sheet"]
        tell(progress, "sheet", stage="openings", sheet=a_sheet, i=i, n=len(floors))
        units_ = f.get("units") or {}
        space = f.get("space")
        floor = {"arch": a_sheet, "families": {}}
        member = None
        summary["floors"].append(floor)
        try:
            pg = open_page(arch_p)
            if space is not None and units_.get("tags") is not None:
                member = Units(space["units"], space["lo"], space["cell_pt"],
                               space["refused"], space, space["tags"])
                got = floor_records(pg, run, member)
                units_row, refused_tags = units_, _refused_tags(space)
                method, fallback = space.get("method"), space.get("fallback_reason")
            else:
                why = units_.get("why") or "no units derivable"
                got = floor_records(pg, run, None,
                                    f"refused: {a_sheet}: {why}: counted at sheet scope, not placed")
                units_row = {"tags": [], "method": "sheet_scope", "zero_units": False,
                             "multi_level": {}}
                refused_tags, method, fallback = [], "sheet_scope", None
        except Exception as e:                      # one floor never sinks the pass
            log.exception("openings %s failed: %r", a_sheet, e)
            rows += tagged([emit.sheet_refusal(arch_p, f"doors and windows not read: "
                                               f"{type(e).__name__}",
                                               pass_key=f"openings|{a_sheet}", role=KIND)])
            floor["refused"] = type(e).__name__
            continue
        if got.get("refused_reason"):
            rows += tagged([emit.sheet_refusal(
                arch_p, f"doors and windows not read: {got['refused_reason']}",
                pass_key=f"openings|{a_sheet}", role=KIND)])
            floor["refused"] = got["refused_reason"]
            continue
        # (a mark a schedule lists is never "not in the schedule", whether or not it could be proven)
        got["orphans"] = [t for t in got["orphans"] if t["text"] not in listed_marks]
        got["unlisted"] = {m: u for m, u in (got.get("unlisted") or {}).items() if m not in listed_marks}
        sheets.append((a_sheet, str(arch_p.get("sheet_title") or ""), pg, got))
        plans.append((a_sheet, arch_p))
        if got.get("tag_symbols"):
            try:
                pg._openings_read = got             # (the ledger of the doors reads the same records)
            except Exception:
                pass
            floor["counted_from"] = "tag symbols"
            health.append({"kind": "openings_counted_from_tags", "sheet": a_sheet, "subject": a_sheet,
                           "track": track,
                           "detail": f"{a_sheet} ({track} set): doors and windows are counted from "
                                     f"their tag symbols - this PDF draws no door/window layers. "
                                     + (f"{COUNT_CONFIRMED_NOTE}. " if not got.get("count_refused") else
                                        "Count confirmed ONLY for the tags not refused on this sheet "
                                        f"({', '.join(c_['tag'] for c_ in got['count_refused'])} "
                                        "refused: printed more often than symbols were read); "
                                        "placement not proven. ")
                                     + "An opening with no tag, no door leaf and no swing drawn is not "
                                     f"seen, and no row is placed in an apartment"})
        health += _count_refused_health(got, a_sheet, track)
        floor.update(legend=len(got["legend"]), untagged=got["untagged"],
                     orphans=[t["text"] for t in got["orphans"]])
        if got.get("ocr_read") or got.get("ocr_unread") or got.get("ocr_other"):
            floor.update(ocr_read=got.get("ocr_read") or 0, ocr_unread=len(got.get("ocr_unread") or []),
                         ocr_other=got.get("ocr_other") or [])
            health.append({"kind": "tag_labels_read_by_ocr_floor", "sheet": a_sheet, "subject": a_sheet,
                           "track": track,
                           "detail": f"{a_sheet} ({track} set): {got.get('ocr_read') or 0} door/window tag "
                                     f"label(s) drawn as a picture were read by OCR (the same label from "
                                     f"several renderings, spelled as a schedule mark). A tag whose label "
                                     f"is too small or too unclear to read is NOT counted, so the per-type "
                                     f"counts on this sheet are minimums"
                                     + (f"; tags read but not in the schedule: {', '.join(got['ocr_other'])}"
                                        if got.get("ocr_other") else "")})
            if got.get("ocr_unread"):
                health.append({"kind": "tag_outline_unread", "sheet": a_sheet, "subject": a_sheet,
                               "track": track,
                               "detail": f"{a_sheet} ({track} set): {got.get('ocr_read') or 0} tag label(s) "
                                         f"drawn as outlines were read by OCR; "
                                         f"{len(got['ocr_unread'])} tag outline(s) could not be read "
                                         f"({'; '.join(sorted({u['why'] for u in got['ocr_unread']})[:3])}) "
                                         f"and are counted as no type - the per-type counts on this "
                                         f"sheet are minimums"})
        # AN OUTLINE WITH NO READABLE TAG is a place of the sheet's check (below): a person is asked, and until then every count on
        # the sheet is "at least". The tags that ARE read count; the floor is not refused for the one that is not.
        # DRAWN ON A REMOVAL LAYER (queue item 25): a flag, after the rows
        # are read - it never changes one, and never sinks the floor.
        try:
            health += removal_layer_items(
                pg, a_sheet, run, track=track, label=arch_p.get("drawing_track_label"),
                units=member, records=got["records"])
        except Exception as e:
            log.exception("openings %s removal layer not read: %r", a_sheet, e)
        for t in [t for t in got["orphans"] if t["text"] not in left]:
            health.append({"kind": "plan_tag_not_in_schedule", "sheet": a_sheet,
                           "subject": t["text"], "track": track,
                           "detail": f"{t['text']} is printed in a door/window tag on {a_sheet} "
                                     f"({track} set) but {_not_listed(t['text'], fams)[0]}", **_not_listed(t["text"], fams)[1],
                           "printed_at": [[round(float(t["x"]), 2), round(float(t["y"]), 2)]] if "x" in t else [],
                           **_unlisted_fields(got, t["text"], arch_p, run)})
        for name, recs in got["records"].items():
            located |= {r["tag"] for r in recs if r.get("tag")}
            result = {"records": recs, "method": method, "fallback_reason": fallback,
                      "registration": {"dx": 0.0, "dy": 0.0, "usable": True,
                                       "anchors": None, "refused": None},
                      "refused_tags": refused_tags if recs else []}
            out = emit.glyph_rows(result, mech=arch_p, arch=arch_p, family=name,
                                  pass_key=f"{a_sheet}|openings|{name}", units=units_row,
                                  widest_door=door, mech_count=len(recs))
            rows += tagged(out)
            floor["families"][name] = {
                "rows": len(out),
                "by_tag": {t: sum(1 for r in recs if r.get("tag") == t) for t in run[name]["tags"]},
                "unread": sum(1 for r in recs if r.get("glyph_status") == ptal.UNREAD),
                "unplaced": sum(1 for r in recs if r.get("tag") and not r.get("unit"))}
    unread_on = _unlisted_unproven_sheets(floors, open_page, health, track)
    health += unread_on
    doubted: Dict[str, List[Dict[str, Any]]] = {}
    printed_there: Dict[str, List[Dict[str, Any]]] = {}
    checks, excused = sheet_checks(sheets, run, track, doubted, fams, printed_there)
    arch_of = {str(f["a_sheet"]): f["arch_p"] for f in floors}
    for sheet, marks in sorted(printed_there.items()):
        for mark, found in sorted(marks.items()):
            health.append({"kind": "plan_tag_not_in_schedule", "sheet": sheet, "subject": mark, "track": track, FOUND_BY_SHAPE: True,
                           "detail": f"{mark} is printed in a door/window tag on {sheet} ({track} set) but "
                                     f"{_not_listed(mark, fams, found['family'])[0]}",
                           **_not_listed(mark, fams, found["family"])[1],
                           "printed_at": [[round(float(x), 2), round(float(y), 2)] for x, y, _b in found["places"]],
                           **_by_shape(mark, found, arch_of.get(sheet) or {}, run), "family": found["family"]})     # (on_its_schedule looks at the whole set)
    if doubted:
        rows = _without_doubted(rows, doubted)
    twice = _read_twice(floors, sheets)
    if twice:
        rows = _without_doubted(rows, twice)
    family_of = {t: n for n, f in run.items() for t in f["tags"]}
    for h in unread_on:                                  # such a tag printed where no outline was read: that floor is in doubt too
        for c in checks if _spelled(h["subject"]) not in in_a_schedule(fams) else []:
            if c["sheet"] == h["sheet"]:
                c["doubts"] += relative_doubts([(h["subject"], x, y) for x, y in h["printed_at"]], family_of, unread_schedules(fams))
    health += checks
    asked = {h["sheet"]: list(h["places"]) + list(h["excused"]) + list(h.get("covered") or []) for h in checks}
    for f in floors:                                     # ... unless the check does not hold that outline: then nothing says it, and the floor refuses
        got = next((g for s, _t, _p, g in sheets if s == f["a_sheet"]), None)
        left = [t for t in (got or {}).get("unreadable") or [] if not any(
            abs(t["x"] - p["x"]) < 6 and abs(t["y"] - p["y"]) < 6 for p in asked.get(f["a_sheet"], []))]
        if left:
            rows += tagged([emit.sheet_refusal(
                f["arch_p"], f"doors and windows not read: {len(left)} tag outline(s) "
                             f"with no readable tag", pass_key=f"openings|{f['a_sheet']}", role=KIND)])
    for sheet, got in excused:
        # places proven not to be tags: this sheet's refusals are said again from what is left, and a mark with none
        # left open is confirmed
        health = [h for h in health if not (h.get("kind") == "tag_count_refused" and h.get("sheet") == sheet)]
        health += _count_refused_health(got, sheet, track)
        short = {c["tag"] for c in got.get("count_refused") or []}
        for r in rows:
            if str(r.get("sheet_number")) == sheet and r.get("label") in short and r["payload"].get("count_confirmed"):
                r["payload"]["count_confirmed"] = False
            if (str(r.get("sheet_number")) == sheet and r.get("label") not in short
                    and r["payload"].get("count_confirmed") is False):
                r["payload"]["count_confirmed"] = True
    for name, f in sorted(run.items()):
        for t in f["tags"]:
            if t not in located:
                health.append({"kind": "schedule_tag_not_located", "sheet": f.get("sheet"),
                               "subject": t, "family": name, "track": track,
                               "detail": f"{t} ({name}): the schedule lists it; no {track} "
                                         f"plan prints its tag"})
    # THE SCHEDULE'S OWN QTY BESIDE THE PLANS' TAG COUNT: a cross-check only;
    # a disagreement is reported and neither number replaces the other
    for name, f in sorted(run.items()):
        if f.get("qty"):
            counted: Dict[str, int] = {}
            for r in rows:
                p_ = r.get("payload") or {}
                if p_.get("family") == name and r.get("label") and r.get("glyph_status") == ptal.RESOLVED:
                    # a typical-floor sheet's tag is counted once per floor its title names
                    counted[r["label"]] = counted.get(r["label"], 0) + len(p_.get("typical_levels") or [None])
            chk = psm.qty_crosscheck({m: q for m, q in f["qty"].items() if m in f["tags"]}, counted)
            summary.setdefault("qty_check", {})[name] = chk
            for d in chk["disagree"]:
                health.append({"kind": "schedule_qty_disagrees", "sheet": f.get("sheet"),
                               "subject": d["mark"], "family": name, "track": track,
                               "detail": f"{d['mark']} ({name}): the schedule's QTY says "
                                         f"{d['schedule']}; the plans' tags count {d['plans']} on "
                                         f"the {track} set. Both are shown; neither is settled"})
    health += unit_health(fams)
    may_be_listed(health)
    health += _two_schedules(fams) + _numbered_windows(fams)
    return {"rows": rows, "summary": summary, "health": health, "questions": questions, "also_read": also_read,
            "read": plans}


# ── EVERY OUTLINE OF A TAG'S SHAPE HOLDS A TAG ─────────────────────────────
#: how many tags read in one shape make it a shape this architect draws tags in
SHAPE_PROOF = 3


def shape_of_hull(hull) -> Dict[str, Any]:
    """WHAT AN OUTLINE'S SHAPE IS, at any rotation and any size: its sharp corners (how much the edge turns at each), and
    the long side, short side and filled share of the tightest rectangle round it. A pill and a circle have no sharp
    corner; a rectangle has four of 90 degrees and fills its rectangle; a hexagon has six."""
    ring: List[Tuple[float, float]] = []
    for p in hull:                                   # a corner drawn twice (stroked and filled) is one corner
        if not ring or math.hypot(p[0] - ring[-1][0], p[1] - ring[-1][1]) > 0.6:
            ring.append(p)
    if len(ring) > 1 and math.hypot(ring[0][0] - ring[-1][0], ring[0][1] - ring[-1][1]) <= 0.6:
        ring.pop()
    n = len(ring)
    corners, area = [], 0.0
    for i in range(n):
        a, b, c = ring[i - 1], ring[i], ring[(i + 1) % n]
        turn = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]))
        turn = abs((turn + 180.0) % 360.0 - 180.0)
        if turn >= SHARP_DEG:
            corners.append(turn)
        area += b[0] * c[1] - c[0] * b[1]
    rects = []
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        if d <= 0:
            continue
        ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
        along = [p[0] * ux + p[1] * uy for p in ring]
        across = [p[1] * ux - p[0] * uy for p in ring]
        w, h = max(along) - min(along), max(across) - min(across)
        rects.append((w * h, max(w, h), min(w, h)))
    # two rectangles can tie for tightest (a hexagon's side and its slant): the longer one, whichever way it is turned
    least = min((r[0] for r in rects), default=0.0)
    box, long_, short_ = max((r for r in rects if r[0] <= 1.02 * least), key=lambda r: r[1], default=(0.0, 0.0, 0.0))
    return {"corners": tuple(sorted(corners)), "long": long_, "short": short_,
            "fill": abs(area) / 2.0 / box if box else 0.0, "sym": _symmetry(ring)}


SHARP_DEG = 30.0


def _symmetry(ring, axis: Optional[Tuple[float, float]] = None) -> float:
    """the share of the outline that has a twin across the centre, or, with `axis`, across the line through the centre along
    it. A tag's outline has (a pill has BOTH rounded ends, a triangle its two like sides); a door jamb traced with one
    slanted end has not."""
    if len(ring) < 3:
        return 0.0
    if axis:                                        # turned so the axis lies flat
        ux, uy = axis
        ring = [(p[0] * ux + p[1] * uy, p[1] * ux - p[0] * uy) for p in ring]
    cx = (min(p[0] for p in ring) + max(p[0] for p in ring)) / 2.0
    cy = (min(p[1] for p in ring) + max(p[1] for p in ring)) / 2.0
    edges = [(ring[i], ring[(i + 1) % len(ring)]) for i in range(len(ring))]
    samples = []
    for a, b in edges:
        n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1])))
        samples += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n)]

    def near(x, y):
        for a, b in edges:
            dx, dy = b[0] - a[0], b[1] - a[1]
            d = dx * dx + dy * dy
            k = 0.0 if not d else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / d))
            if math.hypot(x - a[0] - k * dx, y - a[1] - k * dy) <= 1.2:
                return True
        return False
    return round(sum(near(x if axis else 2 * cx - x, 2 * cy - y) for x, y in samples) / len(samples), 3)


def _evenly_drawn(o: Dict[str, Any]) -> bool:
    """is this outline a symbol somebody drew whole: the same on both sides of its centre, or of one line through it?"""
    if o["shape"].get("sym", 1.0) >= 0.9:
        return True
    ring = [p for i, p in enumerate(o["hull"]) if not i or math.dist(p, o["hull"][i - 1]) > 0.6]
    sides = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(ring, ring[1:] + ring[:1])]
    ways = {(round(x / math.hypot(x, y), 3), round(y / math.hypot(x, y), 3)) for x, y in sides if math.hypot(x, y) > 2.0}
    return any(_symmetry(ring, w) >= 0.9 or _symmetry(ring, (-w[1], w[0])) >= 0.9 for w in ways)


def same_shape(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """the same outline drawn: as many sharp corners turning as much, the same proportions and filled share, and the same
    size (one architect's tags are drawn at one size)"""
    return (len(a["corners"]) == len(b["corners"]) and all(abs(x - y) <= 18.0 for x, y in zip(a["corners"], b["corners"]))
            and a["short"] > 0 and b["short"] > 0
            and abs(math.log((a["long"] / a["short"]) / (b["long"] / b["short"]))) <= math.log(1.2)
            and abs(a["fill"] - b["fill"]) <= 0.08
            and 0.8 * b["long"] <= a["long"] <= 1.25 * b["long"] and 0.8 * b["short"] <= a["short"] <= 1.25 * b["short"]
            and abs(a.get("sym", 1.0) - b.get("sym", 1.0)) <= 0.15)


def is_plain_shape(sh: Dict[str, Any]) -> bool:
    """a plain rectangle or circle: what half the things on a drawing are"""
    c = sh["corners"]
    return ((len(c) == 4 and all(72.0 <= x <= 108.0 for x in c) and sh["fill"] >= 0.93)
            or (not c and sh["short"] > 0 and sh["long"] / sh["short"] <= 1.15))


def _unseen(d) -> bool:
    """drawn in white: the blank mask behind a dimension's text, not an outline anyone sees"""
    c = d.get("colour")
    return bool(c) and tuple(c)[:3] == (255, 255, 255)


def _outline_of(d) -> Optional[Dict[str, Any]]:
    if _unseen(d):
        return None
    geom = outline_geometry(d)
    if not geom:
        return None
    r = d["rect"]
    hull = _outline_hull(d)
    return {"geometry": geom, "x": (r[0] + r[2]) / 2.0, "y": (r[1] + r[3]) / 2.0, "w": r[2] - r[0], "h": r[3] - r[1],
            "layer": str(d.get("layer") or ""), "rect": tuple(r), "hull": hull, "shape": shape_of_hull(hull)}


def _closed_outlines(page) -> List[Dict[str, Any]]:
    got = getattr(page, "_closed_outlines", None)
    if got is None:
        got = [o for o in (_outline_of(d) for d in page.drawings) if o]
        try:
            page._closed_outlines = got
        except Exception:
            pass
    return got


#: the stroke length two arcs or sides of a tag are joined at: tags stand between 0.7 and 1.4 of it
STROKE_TAG_PT = 14.0


def _stroke_outlines_on(page, layer: str, size: float = STROKE_TAG_PT) -> List[Dict[str, Any]]:
    """the tag-sized outlines one layer draws as separate strokes"""
    cache = getattr(page, "_stroke_outlines", None)
    if cache is None:
        cache = {}
        try:
            page._stroke_outlines = cache
        except Exception:
            pass
    if (layer, size) not in cache:
        cache[layer, size] = [o for o in (_outline_of(d) for d in _stroked_outlines(page, (layer,), size, faces=True)[0]) if o]
    return cache[layer, size]


def drawn_outlines(page, layers: Sequence[str] = (), larger: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """[{"geometry", "x", "y", "w", "h", "layer"}] - every outline of a tag's size on the sheet, one per place (a shape
    stroked and filled is one): the closed paths, and the outlines drawn as separate strokes on a layer named for tags or
    one of `layers` (those the plan's read tags are drawn on). `larger`: the layers that draw tags of twice the size too."""
    named = {str(d.get("layer") or "") for d in page.drawings if re.search(r"IDEN|TAG", str(d.get("layer") or ""), re.I)}
    got, seen = [], {}
    every = list(_closed_outlines(page))
    for layer in sorted(named | set(layers)):
        every += _stroke_outlines_on(page, layer)
    for layer in sorted(set(larger)):
        every += _stroke_outlines_on(page, layer, 2 * STROKE_TAG_PT)
    for o in every:
        x, y = o["x"], o["y"]
        cell = (int(x // 4), int(y // 4))
        near = [p for i in (-1, 0, 1) for j in (-1, 0, 1) for p in seen.get((cell[0] + i, cell[1] + j), ())]
        if any(abs(p["x"] - x) < 2 and abs(p["y"] - y) < 2 and abs(p["w"] - o["w"]) < 3 and abs(p["h"] - o["h"]) < 3
               for p in near):
            continue
        seen.setdefault(cell, []).append(o)
        got.append(o)
    return got


def _round_word(outlines, cx: float, cy: float, w: float, h: float, most: float = 4.0) -> Optional[Dict[str, Any]]:
    best = None
    for o in outlines:
        r = o["rect"]
        if (r[0] <= cx <= r[2] and r[1] <= cy <= r[3] and max(o["w"], o["h"]) >= 0.95 * max(w, h)
                and max(o["w"], o["h"]) <= most * max(w, h) and _in_outline(cx, cy, _sides(o["hull"]))
                and (best is None or o["w"] * o["h"] < best["w"] * best["h"])):
            best = o
    return best


def outline_round(page, x: float, y: float, mark: str = "", size: float = STROKE_TAG_PT) -> Optional[Dict[str, Any]]:
    """the smallest outline drawn round the printed word at (x, y), at least as large as the word: a closed path, or one
    joined from the strokes drawn about it. `size`: how large the tags drawn stroke by stroke are"""
    bx = _word_box_at(page, x, y)
    if mark:
        # the mark's own words only: a size written beside the tag is not part of it
        from lib import plan_tag_symbols as pts
        own = [w_ for w_ in _words_of(page) if abs((w_[1] + w_[3]) / 2 - x) <= 8 and abs((w_[2] + w_[4]) / 2 - y) <= 8
               and not re.search(r"[\"']", str(w_[0])) and pts.normal_mark(w_[0]) and pts.normal_mark(w_[0]) in mark]
        if own:
            bx = (min(w_[1] for w_ in own), min(w_[2] for w_ in own), max(w_[3] for w_ in own), max(w_[4] for w_ in own))
    w, h = bx[2] - bx[0], bx[3] - bx[1]
    cx, cy = (bx[0] + bx[2]) / 2.0, (bx[1] + bx[3]) / 2.0
    best = _round_word(_closed_outlines(page), cx, cy, w, h)
    if best:
        return best
    reach = size
    layers = {str(d.get("layer") or "") for d in page.drawings
              if d.get("rect") and d["rect"][0] >= cx - reach and d["rect"][2] <= cx + reach
              and d["rect"][1] >= cy - reach and d["rect"][3] <= cy + reach}
    for layer in sorted(layers):
        o = _round_word(_stroke_outlines_on(page, layer, size), cx, cy, w, h, 4.0 if size <= STROKE_TAG_PT else 6.0)
        if o and (best is None or o["w"] * o["h"] < best["w"] * best["h"]):
            best = o
    return best


def tag_outline_at(page, x: float, y: float, miss: float = 6.0) -> Optional[Tuple[float, float, float, float]]:
    """the box of the tag a finger landed on at (x, y): the smallest outline of a tag's size there that holds letters (printed
    or drawn), else the nearest one a finger's `miss` away; None when no outline there holds any"""
    if not getattr(page, "drawings", None):
        return None
    words = _words_of(page)
    layers = {str(d.get("layer") or "") for d in page.drawings
              if d.get("rect") and d["rect"][0] <= x + 30 and d["rect"][2] >= x - 30 and d["rect"][1] <= y + 30 and d["rect"][3] >= y - 30}
    every = list(_closed_outlines(page))
    for layer in sorted(layers):
        every += _stroke_outlines_on(page, layer)
    got = []
    # THE TEXT UNDER THE FINGER IS THE ONE MEANT: an outline beside it that does not hold it (a sign's box) is another thing's
    on = [w for w in words if w[1] - 1 <= x <= w[3] + 1 and w[2] - 1 <= y <= w[4] + 1 and str(w[0]).strip()]
    for o in every:
        r = o["rect"]
        off = max(r[0] - x, x - r[2], r[1] - y, y - r[3], 0.0)
        if off <= miss and min(o["w"], o["h"]) >= 6.0 and max(o["w"], o["h"]) <= 60.0:
            got.append((off, o["w"] * o["h"], o))
    for _off, _area, o in sorted(got, key=lambda t: t[:2]):
        if words_inside(words, o) or drawn_letters(page, o):
            if _off > 0 and on and not any(w in on for w in words_inside(words, o)):
                b = (min(w[1] for w in on) - 3, min(w[2] for w in on) - 3, max(w[3] for w in on) + 3, max(w[4] for w in on) + 3)
                return b if max(b[2] - b[0], b[3] - b[1]) <= 60.0 else None
            return tuple(o["rect"])
    return None


def words_inside(words, o: Dict[str, Any]) -> List[Any]:
    r, sides = o["rect"], _sides(o["hull"])
    return [w for w in words if r[0] <= (w[1] + w[3]) / 2 <= r[2] and r[1] <= (w[2] + w[4]) / 2 <= r[3]
            and _in_outline((w[1] + w[3]) / 2, (w[2] + w[4]) / 2, sides)]


def texts_of(words) -> List[str]:
    """the whole text of these words, read either way (text turned a quarter or half is listed backwards)"""
    words = once(words)
    got = [str(w[0]).strip() for w in sorted(words, key=lambda w: (round(w[2]), w[1]))]
    across = [str(w[0]).strip() for w in sorted(words, key=lambda w: (round(w[1]), -w[2]))]
    return list(dict.fromkeys(" ".join(x) for x in (got, got[::-1], across, across[::-1]) if x))


def holds_only(words, mark: str) -> bool:
    """the outline's text is exactly this mark (one word, or the mark stacked in two)"""
    from lib import plan_tag_symbols as pts
    return any(pts.normal_mark(t.replace(" ", "")) == mark for t in texts_of(words))


_FT_IN = r"""\d+'\s?-?\s?(?:\d+(?:\s\d+/\d+)?")?"""
_IN = r'\d+(?:\s\d+/\d+|\.\d+)?"'
_LEN = rf"(?:{_FT_IN}|{_IN})"
#: TEXT THAT IS SOMETHING ELSE, by its whole form (a closed list: a room name is not on it)
OTHER_TEXT = tuple(re.compile(p, re.I) for p in (
    rf"{_LEN}\s?[xX]\s?{_LEN}",                          # a size
    _LEN,                                                 # one dimension
    r"\d[\d,]*(?:\.\d+)?\s?(?:SF|SQ\.?\s?FT\.?)",          # an area
    r"(?:APT|UNIT)\.?\s?#?\s?[A-Z0-9][A-Z0-9-]{0,4}",        # an apartment's name
))


def is_other_text(words) -> bool:
    return any(p.fullmatch(t) for t in texts_of(words) for p in OTHER_TEXT)


def learned_shapes(reads: Sequence[Tuple[str, str, Dict[str, Any], Sequence[Any]]]) -> Dict[str, List[Dict[str, Any]]]:
    """[(family, mark, the outline round a read tag, the words in it)] over every plan of the set -> {family: the shapes it
    draws tags in}. A shape is learned only from outlines that hold nothing but the tag's own mark, at least SHAPE_PROOF of
    them alike. A shape ANOTHER family draws more of its tags in is not learned by a family that has a shape of its own
    with more tags: those few are that family's tags put in the other's shape."""
    by: Dict[str, List[List[Dict[str, Any]]]] = {}
    for fam, mark, o, words in reads:
        if not holds_only(words, mark):
            continue
        groups = by.setdefault(fam, [])
        for g in groups:
            if same_shape(o["shape"], g[0]["shape"]):
                g.append(o)
                break
        else:
            groups.append([o])
    found = {fam: [_learned(g) for g in gs if len(g) >= SHAPE_PROOF] for fam, gs in by.items()}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for fam, shapes in found.items():
        for sh in shapes:
            theirs = any(f != fam and t["tags"] > sh["tags"] and same_shape(sh["shape"], t["shape"])
                         for f, ts in found.items() for t in ts)
            if not (theirs and any(t["tags"] > sh["tags"] for t in shapes)):
                out.setdefault(fam, []).append(sh)
    return out


def larger_outlines(sheets, reads_on: Sequence[Sequence[Dict[str, Any]]], learn: List[Tuple[str, str, Dict[str, Any], Sequence[Any]]],
                    shapes: Dict[str, List[Dict[str, Any]]]) -> bool:
    """THE TAGS OF A SCHEDULE WHOSE SHAPE IS NOT KNOWN MAY BE DRAWN LARGER, stroke by stroke, than the strokes were joined for: their
    outlines are looked for at twice the size (_unread_outlines looks as far). Only for a tag no outline was found round. Adds to
    `reads_on` and `learn`; True when it found any."""
    found = False
    for (sheet, _title, pg, _got), here in zip(sheets, reads_on):
        try:
            for r in here:
                if r["family"] in shapes or r["outline"]:
                    continue
                o = outline_round(pg, float(r["x"]), float(r["y"]), r["mark"], 2 * STROKE_TAG_PT)
                if o:
                    r["outline"], found = dict(o, larger=True), True
                    learn.append((r["family"], r["mark"], r["outline"], words_inside(_words_of(pg), o)))
        except Exception as e:
            log.exception("larger tag shapes of %s not read: %r", sheet, e)
    return found


def shared_shapes(reads_on: Sequence[Sequence[Dict[str, Any]]], learn: Sequence[Tuple[str, str, Dict[str, Any], Sequence[Any]]],
                  shapes: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
    """A SCHEDULE WITH TOO FEW TAGS ON THE PLANS TO PROVE A SHAPE (one door type, drawn twice) whose every tag stands, alone, in the
    shape another schedule of the set proved: its tags are drawn in that shape, and the app looks for the ones it missed itself.
    One tag of it with no outline, with more in its outline, or in any other shape: nothing is said."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for fam in {r["family"] for here in reads_on for r in here} - set(shapes):
        mine = [(o, mark, words) for f, mark, o, words in learn if f == fam]
        if len(mine) != sum(1 for here in reads_on for r in here if r["family"] == fam):
            continue
        for sh in (sh for ss in shapes.values() for sh in ss):
            if all(holds_only(words, mark) and same_shape(o["shape"], sh["shape"]) for o, mark, words in mine):
                out[fam] = [dict(sh, layers=sorted(set(sh["layers"]) | {o["layer"] for o, _m, _w in mine}))]
                break
    return out


def _learned(outlines: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    mid = sorted(outlines, key=lambda o: o["shape"]["long"])[len(outlines) // 2]
    return {"shape": mid["shape"], "tags": len(outlines), "layers": sorted({o["layer"] for o in outlines}),
            "plain": is_plain_shape(mid["shape"]), **({"larger": True} if any(o.get("larger") for o in outlines) else {})}


def shapes_of(o: Dict[str, Any], shapes: Dict[str, List[Dict[str, Any]]]) -> List[str]:
    """the families one of whose tag shapes this outline is"""
    return sorted(f for f, ss in shapes.items() if any(same_shape(o["shape"], s["shape"]) for s in ss))


def _small_ink(page) -> Dict[Tuple[int, int], List[Tuple[Tuple[float, float], ...]]]:
    """every stroke no longer than a letter is tall (its points), by 20 pt square"""
    got = getattr(page, "_small_ink_at", None)
    if got is None:
        got = {}
        for d in page.drawings:
            if _unseen(d):
                continue
            for it in d.get("items") or []:
                pts_ = _curve_points(it, 3) if it[0] == "c" else [tuple(p) for p in it[1:3]] if it[0] == "l" else []
                if not pts_:
                    continue
                b = _box_of(pts_)
                if 0.2 < max(b[2] - b[0], b[3] - b[1]) <= 14.0:
                    got.setdefault((int((b[0] + b[2]) // 40), int((b[1] + b[3]) // 40)), []).append(tuple(pts_))
        try:
            page._small_ink_at = got
        except Exception:
            pass
    return got


def _box_of(pts_) -> Tuple[float, float, float, float]:
    return (min(p[0] for p in pts_), min(p[1] for p in pts_), max(p[0] for p in pts_), max(p[1] for p in pts_))


#: the letters of a mark drawn as strokes: two of them or more ("D3" ... "FE12A")
DRAWN_LETTERS = (2, 5)


def drawn_letters(page, o: Dict[str, Any]) -> bool:
    """does this outline hold a mark drawn as strokes, and nothing else? Two to five letters: each one made of strokes that
    touch, all as tall as each other, side by side on one line (or one above the other in a turned tag), clear of the outline and
    about its middle. A burner, a grille, a fan, hatching or an exit sign is not that."""
    r = o["rect"]
    w, h = r[2] - r[0], r[3] - r[1]
    grid = _small_ink(page)
    # the outline's own strokes lie on it; a letter's stay a little inside
    px, py = max(0.8, 0.08 * w), max(0.8, 0.08 * h)
    inside = []
    for i in range(int(r[0] // 20), int(r[2] // 20) + 1):
        for j in range(int(r[1] // 20), int(r[3] // 20) + 1):
            for s in grid.get((i, j), ()):
                b = _box_of(s)
                if b[0] >= r[0] + px and b[1] >= r[1] + py and b[2] <= r[2] - px and b[3] <= r[3] - py:
                    inside.append(s)
    if not 3 <= len(inside) <= 150:
        return False
    letters: List[List[Any]] = []                       # strokes that touch are one letter
    for s in inside:
        here = [g for g in letters if any(math.dist(p, q) <= 0.45 for t in g for q in t for p in s)]
        letters = [g for g in letters if not any(g is k for k in here)] + [[s] + [t for g in here for t in g]]
    boxes = [_box_of([p for s in g for p in s]) for g in letters]
    if not DRAWN_LETTERS[0] <= len(boxes) <= DRAWN_LETTERS[1]:
        return False
    b = _box_of([p for q in boxes for p in (q[:2], q[2:])])
    if abs((b[0] + b[2]) / 2 - (r[0] + r[2]) / 2) > 0.2 * w or abs((b[1] + b[3]) / 2 - (r[1] + r[3]) / 2) > 0.2 * h:
        return False
    for along in (0, 1):                                # level writing, then writing turned a quarter
        up = 1 - along
        row = sorted(boxes, key=lambda q: q[along])
        tall = max(q[up + 2] - q[up] for q in row)
        if (tall >= 0.2 * min(w, h, o["shape"]["short"] or w) and all(q[up + 2] - q[up] >= 0.8 * tall and q[along + 2] - q[along] <= 1.1 * tall for q in row)
                and max(q[up] for q in row) - min(q[up] for q in row) <= 0.15 * tall
                and all(-0.1 * tall <= n[along] - q[along + 2] <= 0.8 * tall for q, n in zip(row, row[1:]))):
            return True
    return False


#: how much smaller or larger than its family's tags one more tag of it may be drawn
TAG_SIZES = (0.6, 2.0)


def _scaled_shape(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """the same outline at another size"""
    k = a["long"] / b["long"] if b.get("long") else 0.0
    return TAG_SIZES[0] <= k <= TAG_SIZES[1] and same_shape(a, dict(b, long=b["long"] * k, short=b["short"] * k))


def unreadable(words) -> bool:
    """words that say nothing: a font whose letters come out of the PDF as signs ("&%")"""
    return bool(words) and not any(re.search(r"[A-Za-z0-9]", str(w[0])) for w in words)


def _written_unlike(page, o: Dict[str, Any], shapes: Dict[str, List[Dict[str, Any]]], reach: Dict[str, float], inside: Sequence[Any],
                    known: Sequence[Tuple[float, float]], family_of: Dict[str, str]) -> List[str]:
    """the families this outline may be a tag of although it is not drawn as theirs are, about as large as their tags: holding
    letters nobody could read (drawn as strokes, or in a font that comes out as signs) or a mark set in pieces too far apart to
    be read as one; or in the family's own shape at another size, when no other thing on a plan has that shape; or empty on a
    tag layer. All but the family's own shape only where a door or window is drawn within the reach their tags have to theirs -
    an empty one only at an opening no read tag stands by."""
    from lib import plan_drawn_openings as pdo
    from lib import plan_tag_symbols as pts
    a = o["shape"]
    fit = [f for f, ss in shapes.items() if all(a["short"] >= TAG_SIZES[0] * s["shape"]["short"]
                                                and a["long"] <= TAG_SIZES[1] * s["shape"]["long"] for s in ss) and _evenly_drawn(o)]
    if not fit or pdo.holds_other_things(o.get("layer")):
        return []
    pieces = [family_of.get(pts.normal_mark(t.replace(" ", ""))) for t in texts_of(inside)] if len(inside) > 1 else []
    if any(pieces):
        return sorted({f for f in pieces if f in fit})
    if inside and not unreadable(inside):
        return []
    letters = bool(inside) or drawn_letters(page, o)
    own = [f for f in fit if any(not s["plain"] and _scaled_shape(a, s["shape"]) for s in shapes[f])]
    if own:
        return sorted(own)
    empty = not letters
    if empty and not (pdo.layer_says(o.get("layer")) == "other" and TAG_LAYER_WORD.search(str(o.get("layer")))):
        return []
    drawn = [q for q in pdo.ink(page) if q[2]]
    out = []
    for f in fit:
        r = max(24.0, float(reach.get(f) or 0))
        near = [q for q in drawn if pdo.dist(o["x"], o["y"], q[0], q[1]) <= r]
        if empty:                                      # an opening with a tag of its own explains nothing about an empty box
            near = [q for q in near if not any(pdo.dist(x, y, q[0], q[1]) <= 2 * r for x, y in known)]
        if pdo.drawn_within(near, o["x"], o["y"], r, o["rect"]):
            out.append(f)
    return sorted(out)


#: a layer that holds tags
TAG_LAYER_WORD = re.compile(r"(?i)(?<![A-Z])(?:TAGS?|IDEN|IDENT)(?![A-Z])")


def printed_mark(place: Dict[str, Any], listed: Any, family_of: Dict[str, str], fams: Dict[str, Dict[str, Any]]) -> str:
    """The mark a tag prints that no schedule lists and that starts with letters no listed mark has ("C01", a cellar door, where the
    door schedule was read from D1 on); "" when a person has to look: a shape that is common (a rectangle, a circle), a tag drawn
    otherwise than the set's, more than one word in it, or a mark one letter from a listed one."""
    word = str(place["words"][0]).strip().upper() if len(place.get("words") or []) == 1 else ""
    if not place.get("known_shape") or place.get("plain") or not re.fullmatch(r"[A-Z]{1,5}-?\d{1,3}[A-Z]?", word):
        return ""
    kinds = {(fams.get(f) or {}).get("kind") for f in place.get("families") or []}
    known = {_spelled(t) for t in [*listed, *family_of]}
    return word if len(kinds) == 1 and _spelled(word) not in known and not relatives_of(word, family_of) else ""


#: on a plan_tag_not_in_schedule item: the tag was found by the shape the set's tags are drawn in (printed_mark)
FOUND_BY_SHAPE = "found_by_shape"


def _counted_tags(page, tags: Sequence[Dict[str, Any]], others: Sequence[Dict[str, Any]] = (), reach: Optional[Dict[str, float]] = None
                  ) -> Dict[str, Dict[str, Any]]:
    """{mark: its tags on this sheet, the outlines they are drawn in, which of them have a door or window of their own (`others`: the
    sheet's other tags), and what speaks against a door} for the tags printed_mark named. None of it counts one: a person does."""
    from lib import plan_mark_questions as pmq
    from lib import plan_tag_symbols as pts
    try:
        drawn = pmq.drawn_at(page, tags, others, reach or {})
    except Exception as e:                              # not proven: a person is asked
        log.exception("the doors at the unlisted tags were not looked for: %r", e)
        drawn = [False] * len(tags)
    has = {id(t) for t, ok in zip(tags, drawn) if ok}
    words = _words_of(page)
    out: Dict[str, Dict[str, Any]] = {}
    places = pts.printed_places(page, sorted({t["text"] for t in tags}), tables=True)
    for mark in sorted({t["text"] for t in tags}):
        mine = [t for t in tags if t["text"] == mark]
        inside = [[t for t in mine if t["rect"][0] - 1 <= x <= t["rect"][2] + 1 and t["rect"][1] - 1 <= y <= t["rect"][3] + 1]
                  for x, y in places.get(mark) or []]
        whole = len(inside) == len(mine) and all(len(i) == 1 for i in inside)
        without = sum(id(t) not in has for t in mine)
        why = "it is printed outside such a tag too" if not whole else (
            "no door or window of its own is drawn at " + ("it" if len(mine) == 1 else f"{without} of its {len(mine)} places" if without < len(mine) else "any of them")
            if without else "a room's name stands at it" if any(pmq.room_at(words, t["rect"]) for t in mine) else None)
        shapes: List[Dict[str, Any]] = []
        which: List[Optional[int]] = []                 # which of them each place stands in
        for t in mine:
            at = next((i for i, s in enumerate(shapes) if same_shape(t["shape"], s)), None) if t.get("shape") else None
            if at is None and t.get("shape"):
                at = len(shapes)
                shapes.append(t["shape"])
            which.append(at)
        out[mark] = {"family": sorted(mine[0]["families"])[0], "proven": 0, "size": None, "shapes": shapes, "at_a_door": [id(t) in has for t in mine],
                     "which": which, "in_a_room": [pmq.room_at(words, t["rect"]) for t in mine],
                     "places": [(float(t["x"]), float(t["y"]), tuple(t["rect"])) for t in mine], "why": why, "outside": not whole}
    return out


def _by_shape(mark: str, found: Dict[str, Any], page: Dict[str, Any], fams: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """What the item of a mark found by its tags' shape carries: the count a person's yes gives it, its outlines, whether each of its
    places has a door, and what speaks against one (lib.plan_mark_questions). The app never counts it by itself."""
    from lib import plan_mark_questions as pmq
    got = _unlisted_fields({"unlisted": {mark: dict(found, why=None, proven=len(found["places"]))}}, mark, page, fams)
    held = got.pop("proven")
    held["places"] = [dict(p, **({"door": True} if door else {}), **({pmq.ROOM: True} if room else {}), **({pmq.WHICH: at} if len(found["shapes"]) > 1 and at is not None else {}))
                      for p, door, room, at in zip(held["places"], found["at_a_door"], found["in_a_room"], found["which"])]
    return dict(got, **{pmq.HELD: held, pmq.ASK: True, "unlisted_why": found["why"], pmq.DRAWN: all(found["at_a_door"]),
                        pmq.SHAPES: [{"corners": list(s["corners"]), **{k: round(float(s[k]), 3) for k in ("long", "short", "fill", "sym") if k in s}}
                                     for s in found["shapes"]]}, **({"outside": True} if found["outside"] else {}))


def _of_the_other_kind(health: List[Dict[str, Any]], fams: Dict[str, Dict[str, Any]]) -> None:
    """THE OUTLINE OF THE WINDOWS' TAGS SAYS NOTHING OF A DOOR'S where no door schedule was read, nor the other way round: one office
    draws both in one outline (review, 2026-12-31: D-1 to D-11 in the windows' box). A mark that is told, and counted, as the other
    kind's by its own tag ON THAT SHEET OF THAT SET (lib.plan_plan_tags: "no door schedule was read") is no mark a schedule leaves out: its
    item goes. Any other mark in an outline the two kinds are seen to share is said, and nobody is asked: which kind it is of is not known."""
    from lib import plan_mark_questions as pmq
    from lib.plan_plan_tags import KIND as COUNTED
    read = {f.get("kind") for f in fams.values() if any(f.get(k) for k in ("tags", "numeric", "unproven", "ambiguous"))}
    at = lambda h: (str(h.get("track") or "filed"), str(h.get("sheet")), _spelled(str(h.get("subject"))))           # noqa: E731
    told = {at(h): str(h.get("kind_of")) for h in health if h.get("kind") == COUNTED and h.get("class") not in ("untagged", "width")
            and h.get("kind_of") in ("door", "window") and h.get("kind_of") not in read}
    mine = [h for h in health if told and h.get("kind") == "plan_tag_not_in_schedule" and h.get(FOUND_BY_SHAPE)]
    other = lambda h: told.get(at(h)) not in (None, pmq.noun(h))                      # noqa: E731
    gone = [h for h in mine if other(h)]
    health[:] = [h for h in health if not any(h is g for g in gone)]
    for h in mine:
        tag = pmq.noun(h)
        both = {"door": "window", "window": "door"}[tag]
        if any(h is g for g in gone) or both in read or not any(pmq.noun(g) == tag and any(
                same_shape(a, b) for a in g.get(pmq.SHAPES) or [] for b in h.get(pmq.SHAPES) or []) for g in gone):
            continue
        for k in (pmq.HELD, pmq.ASK, "unlisted_why", "outside", pmq.DRAWN, pmq.SHAPES):
            h.pop(k, None)
        h.update(no_schedule_read=both, detail=f"{h['subject']} is printed on {h['sheet']} ({h['track']} set) in a tag that this set's doors and "
                                               f"windows share, and no {both} schedule was read, so it is not known what it is")


def on_its_schedule(health: List[Dict[str, Any]], fams: Dict[str, Dict[str, Any]], pages: Sequence[Dict[str, Any]],
                    open_page: Callable[[Dict[str, Any]], Any], schedules: Sequence[Dict[str, Any]] = (),
                    other_sets: Sequence[Dict[str, Any]] = ()) -> None:
    """NO TAG IS SAID TO BE IN NO SCHEDULE WHEN THE SCHEDULE'S OWN SHEET PRINTS IT: a row the app did not read lists it. The item says
    so and counts nothing. A sheet that cannot be opened is said the same way: whether it lists the mark is not known.

    WHERE ELSE THE SET HAS THE MARK (lib.plan_mark_questions): with `schedules`, what was read of every trade's, and `other_sets`, the
    pages of the project's other drawing sets, looked through as well. It is said beside the question; where the mark is plainly
    another trade's thing nobody is asked, and the item names where that is."""
    from lib import plan_mark_questions as pmq
    _of_the_other_kind(health, fams)
    asked = [h for h in health if h.get("kind") == "plan_tag_not_in_schedule" and h.get(FOUND_BY_SHAPE) and h.get(pmq.HELD)]
    sheets = {str(f.get("sheet")): n for n, f in sorted(fams.items()) if f.get("sheet") and f.get("kind") in ("door", "window")}
    for p in [p for p in pages if asked and str(p.get("sheet_number")) in sheets]:
        try:
            words = {_spelled(str(w[0])) for w in _words_of(open_page(p))}
        except Exception as e:
            log.exception("the schedule sheet %s was not looked at: %r", p.get("sheet_number"), e)
            words = None
        for h in asked:
            if words is None or _spelled(str(h["subject"])) in words:
                for k in (pmq.HELD, pmq.ASK, "unlisted_why", "outside", pmq.DRAWN, pmq.SHAPES):
                    h.pop(k, None)
                h.update(row_not_read=sheets[str(p["sheet_number"])], row_on=str(p["sheet_number"]))
                h["detail"] = (f"{h['subject']} is printed in a door/window tag on {h['sheet']} ({h['track']} set); a row of the "
                               f"{h['row_not_read']} on {h['row_on']} that was not read may list it")
    asked = [h for h in asked if h.get(pmq.HELD)]
    if not asked:
        return
    boxes: Dict[Any, List[Any]] = {}
    for h in asked:
        boxes.setdefault(pmq.page_key(h[pmq.HELD]), []).extend(p["box"] for p in h[pmq.HELD]["places"])
    # (another set's own copy of a plan prints the same tags again)
    own, on = {pmq.page_key(p) for p in pages}, {str(h["sheet"]) for h in asked}
    more = [p for p in other_sets if pmq.page_key(p) not in own and str(p.get("sheet_number")) not in on]
    where = pmq.elsewhere(sorted({str(h["subject"]) for h in asked}), boxes, [*pages, *more], lambda p: _words_of(open_page(p)), schedules,
                          [t for f in fams.values() if f.get("kind") in ("door", "window") for t in f.get("tags") or []])
    # one mark is one thing on every floor: what speaks against a door on one of its sheets is said on all of them
    why = {str(h["subject"]): f"{h['unlisted_why']} on sheet {h['sheet']}" for h in reversed(asked) if h["unlisted_why"]}
    for h in asked:
        mark = str(h["subject"])
        said, anothers = where.get(mark) or (None, False)
        h["unlisted_why"], h[pmq.ELSEWHERE] = h["unlisted_why"] or said or why.get(mark), said
        tables = sorted({str(q["sheet"]) for q in health if q.get("kind") == "schedule_table_not_read" and q.get("sheet") and str(q.get("kind_of")) == pmq.noun(h)})
        if tables and not h.get("written_in") and not h.get("unread_schedule"):
            h["unread_schedule"] = f"table on sheet {', '.join(tables)}"
        if anothers and not h.get("written_in"):        # (a door schedule lists that one together with others)
            h[pmq.ANOTHER] = said
            del h[pmq.ASK]
        h["detail"] = (f"{h['subject']} on {h['sheet']} ({h['track']} set) is drawn like a door/window tag and {pmq.listed_words(h)}: "
                       f"{h.get(pmq.ANOTHER) or h['unlisted_why'] or 'only a person can say what it is'}, so it is not counted")


def unaccounted_outlines(page, shapes: Dict[str, List[Dict[str, Any]]], family_of: Dict[str, str],
                         legend: Sequence[Dict[str, Any]] = (), known: Sequence[Tuple[float, float]] = (),
                         reach: Optional[Dict[str, float]] = None) -> List[Dict[str, Any]]:
    """Every outline of a known tag shape that holds no mark the app accounts for: empty, letters drawn as strokes, or
    words that are neither a mark nor plainly something else (OTHER_TEXT). A mark of the schedule inside it is a printed
    place the census counts or asks about; a mark-like word no schedule lists is reported as not in the schedule. Legend
    entries and schedule tables are not plan tags. `known`: where the tags the app read, or already asks about, stand: an
    outline drawn round one of those is that tag, whatever else is written in it. [{"x", "y", "rect", "families", "words", "plain"}]"""
    from lib import plan_tag_symbols as pts
    words = _words_of(page) if _has_word_boxes(page) else []
    regions = pts.proven_schedule_regions(page) if words else []
    out = []
    for o in drawn_outlines(page, sorted({l for ss in shapes.values() for s in ss for l in s["layers"]}),
                            sorted({l for ss in shapes.values() for s in ss if s.get("larger") for l in s["layers"]})):
        if any(o["rect"][0] - 1 <= x <= o["rect"][2] + 1 and o["rect"][1] - 1 <= y <= o["rect"][3] + 1 for x, y in known):
            continue
        fams_, inside = shapes_of(o, shapes), words_inside(words, o)
        if not fams_ and reach is not None:             # a tag drawn otherwise than the others, or written so nobody could read it
            fams_ = _written_unlike(page, o, shapes, reach, inside, known, family_of)
        if not fams_:
            continue
        texts = [pts.normal_mark(w[0]) for w in inside]
        joined = [pts.normal_mark(t.replace(" ", "")) for t in texts_of(inside)]
        # a mark in ONE word is a printed place the census has; a mark in pieces it could not join is known to nobody else
        if any(t in family_of or reads_as_one_mark(t, family_of) for t in texts if t) or is_other_text(inside) or any(
                t not in family_of and reads_as_one_mark(t, family_of) for t in joined if t):
            continue
        if pts.in_proven_region(("", o["x"], o["y"], o["x"], o["y"], "ltr"), regions) or any(
                l["box"][0] - 3 <= o["x"] <= l["box"][2] + 3 and l["box"][1] - 3 <= o["y"] <= l["box"][3] + 3
                for l in legend) or _is_legend_key(page, o["x"], o["y"]):
            continue
        out.append({"x": o["x"], "y": o["y"], "rect": o["rect"], "shape": o["shape"], "families": fams_, "words": [str(w[0]) for w in inside],
                    "known_shape": bool(shapes_of(o, shapes)), "plain": bool(shapes_of(o, shapes)) and all(s["plain"] for f in fams_ for s in shapes[f]
                                                                if same_shape(o["shape"], s["shape"]))})
    return out
