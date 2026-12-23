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
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_emit as emit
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
#: the opening-tag layers: NCS A-DOOR-IDEN / A-WINDOW-IDEN, xref-prefixed
IDEN_LAYER = re.compile(r"(?i)(?:^|\|)A-(DOOR|WINDOW|GLAZ)-IDEN$")
#: the opening-symbol layers: A-Door, A-Glaz (and A-GLAZ-SILL ...), never a
#: text/annotation layer (plan_symbols.is_text_layer)
SYMBOL_LAYER = re.compile(r"(?i)(?:^|\|)A-(DOOR|GLAZ)(?:-[A-Z0-9]+)*$")
#: a layer whose name says its ink is to be removed: TO REMOVE, or the CAD
#: status suffix -DEMO; never an EXISTING layer (ruling 38). ONE predicate,
#: lib.plan_space_layers.is_removal_layer, shared with every other reading.
REMOVAL_LAYER = _REMOVAL_LAYER
#: a tag as these schedules print it: A, F, D1, W3
TAG_SHAPE = re.compile(r"^[A-Z]{1,2}\d{0,2}$")
_PANEL_HEAD = re.compile(r"^(?:NUMBER\s+([A-Z]{1,2}\d{0,2})|([A-Z]{1,2}\d{0,2})\s+NUMBER)$")

#: the tag search and the symbol's size, as the equipment's (plan_takeoff)
LABEL_SEARCH_IN = 90.0
SYMBOL_SPAN_IN = 60.0
#: two outlines' paths this close are one outline
OUTLINE_LINK_PT = 1.0
#: a legend line: the key, then words ending in TAG, within this to its right
LEGEND_REACH_PT = 150.0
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
    lab = [m for m in read["marks"] if not psm.is_numeric(m) and psm.LABEL.match(m)]
    return {"tags": lab, "form": read["form"], "proof": True, "qty": read.get("qty") or {},
            "numeric": [m for m in read["marks"] if psm.is_numeric(m)],
            "why_not": None if lab or read["marks"] else read["why_not"]}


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


def families(schedules: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """name -> {"tags", "corroborations", "tier", "sheet", "kind"} for every
    door or window schedule, read at its BEST tier (as
    plan_glyph_pass.families). The closed set is the identifier column when
    the schedule has one, else its panel heads. A tag two schedules both
    list belongs to neither (`ambiguous`): which family it counts in cannot
    be said."""
    from lib import plan_schedule_any as psa
    foreign = [s for s in schedules if s.get("other_trade")]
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
        if not tags:
            tags = panel_tags(s.get("columns") or [], s.get("rows") or [])
        tags = [t for t in tags if TAG_SHAPE.match(t)]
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
        if s.get("odd_rows"):
            out[name]["odd_rows"] = list(s["odd_rows"])
        grilles = dict(out[name].get("types") or {})
        read = psa.read_entries(name, s.get("columns") or [], s.get("rows") or [])["entries"]
        if read and out[name].get("qty"):        # the QTY of the row whose MARK cell says the mark, or none
            out[name]["qty"] = {e["mark"]: int(e["qty"]) for e in read
                                if str(e.get("qty") or "").isdigit() and e["mark"] not in (out[name].get("two_rows") or {})}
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


def read_tags(page) -> List[Dict[str, Any]]:
    """[{"text", "x", "y", "box", "legend"}] - every outline drawn on an
    opening-tag layer, and the words inside it (joined, left to right; ""
    when none). `legend` marks a legend key: the line continues, within
    LEGEND_REACH_PT to the right, with a word TAG ("W1  WINDOW TAG")."""
    boxes = [d["rect"] for d in page.drawings if IDEN_LAYER.search(d.get("layer") or "")]
    words = page.words
    out = []
    for c in _clusters(boxes, OUTLINE_LINK_PT):
        inside = sorted((w for w in words
                         if c[0] - 0.5 <= w[1] <= c[2] + 0.5 and c[1] - 0.5 <= w[2] <= c[3] + 0.5),
                        key=lambda w: w[1])
        text = "".join(w[0] for w in inside).strip().upper()
        cy = (c[1] + c[3]) / 2
        right = [w for w in words if abs(w[2] - cy) <= 4 and c[2] < w[1] <= c[2] + LEGEND_REACH_PT]
        legend = any(re.sub(r"[^A-Z]", "", w[0].upper()) == "TAG" for w in right)
        out.append({"text": text, "x": (c[0] + c[2]) / 2, "y": cy, "box": tuple(c),
                    "legend": legend})
    return out


def _symbol_kind(layer: str) -> Optional[str]:
    m = SYMBOL_LAYER.search(layer or "")
    if not m or psym.is_text_layer(layer):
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
    got = getattr(page, "_tag_symbols_cache", None)
    if got is None:
        got = pts.tag_symbols(page)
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
        votes = pts.shape_votes(syms, read["marks"])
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


def prove_marks(fams: Dict[str, Dict[str, Any]], plans: Sequence[Any]) -> List[Dict[str, Any]]:
    """Prove each family's marks against the tag symbols the PLANS draw, and
    settle each mark's symbol shape. Changes `fams` (tags removed, `shapes`
    set, `unproven` listed) and returns set-health items.

    A mark is proven when its label is printed in a tag symbol on a plan. Its
    SHAPE is the one the schedule sheet draws it in (`shapes`, from
    page_schedules) or, when the schedule shows none, the one shape the plans
    draw it in. Two shapes with no schedule bubble to choose between them
    refuse the mark (588's W1 is a wall type in a diamond and a window type in
    a hexagon). A bare-number mark is accepted only when the schedule drew its
    symbol: a number alone is also a dimension and a room number.

    Only LAYERLESS plans are read for symbols, and only families that need the
    proof (a form the original reading did not take, or any family on a
    layerless plan): a plan with door/window layers is read by its layers, as
    before."""
    from lib import plan_tag_symbols as pts

    health: List[Dict[str, Any]] = []
    layerless = []
    for pg in plans:
        try:
            if not any(IDEN_LAYER.search(d.get("layer") or "") or _symbol_kind(d.get("layer") or "")
                       for d in pg.drawings):
                layerless.append(pg)
        except Exception as e:
            log.exception("plan not read for tag symbols: %r", e)
    if not layerless:
        return health
    from lib import plan_mark_outlines as pmo
    pmo.extend(layerless, fams)     # a mark in its family's own outline is a tag, however the outline was drawn
    allsyms: List[Dict[str, Any]] = []
    why: List[str] = []
    empty = 0
    ocr_read = ocr_unread = 0
    ocr_ran = False
    for pg in layerless:
        got = tag_symbols_of(pg)
        if got["why"]:
            why.append(got["why"])
        allsyms += got["symbols"]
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
    layered = {t["text"] for pg in plans if pg not in layerless for t in read_tags(pg) if not t["legend"]}
    for name, f in sorted(fams.items()):
        if not f["tags"] and not f.get("numeric"):
            continue
        votes = pts.shape_votes(allsyms, list(f["tags"]) + list(f.get("numeric") or []))
        have = dict(f.get("shapes") or {})
        keep, unproven, shapes = [], [], {}
        for t in list(f["tags"]) + list(f.get("numeric") or []):
            v = votes.get(t) or {}
            numeric = t in (f.get("numeric") or [])
            exp = have.get(t)
            if t in layered and not numeric:
                keep.append(t)
                if exp is not None or len(v) == 1:
                    shapes[t] = exp if exp is not None else next(iter(v))
            elif exp is not None:
                if v.get(exp):
                    keep.append(t)
                    shapes[t] = exp
                else:
                    unproven.append((t, f"the schedule draws it as a {exp} but no plan prints it in one"))
            elif numeric:
                unproven.append((t, "a bare number is also a dimension and a room number, and the "
                                    "schedule does not draw its tag symbol, so a plan tag cannot "
                                    "be told from either"))
            elif len(v) == 1:
                keep.append(t)
                shapes[t] = next(iter(v))
            elif len(v) > 1:
                unproven.append((t, "drawn in " + " and ".join(f"{n} {sh}" for sh, n in sorted(v.items()))
                                 + " symbols, and the schedule shows none of them"))
            else:
                unproven.append((t, "no plan prints it in a tag symbol" + (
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
    got = tag_symbols_of(page)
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
            m = re.match(r"^([A-Z]+)(-?)\d+[A-Z]?$", t)
            if m and (m.group(1), m.group(2), s["shape"]) in prefixes:
                orphans.append({"text": t, "x": s["x"], "y": s["y"], "box": s["box"]})
            continue
        if mine.get(t) != s["shape"]:
            continue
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


def _unlisted_fields(got: Dict[str, Any], mark: str, page: Dict[str, Any]) -> Dict[str, Any]:
    """What the plan_tag_not_in_schedule item carries when its mark is proven: the count on this sheet, the size the
    drawing prints, and where each one is (so a picture can be made)."""
    u = (got.get("unlisted") or {}).get(mark)
    if not u or u.get("why") or not u.get("proven"):
        return {"unlisted_why": (u or {}).get("why")} if u else {}
    size = [u["size"][0], u["size"][1]] if u.get("size") else None
    return {"proven": {"count": u["proven"], "size": size,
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


def _count_refused_health(got, sheet, track) -> List[Dict[str, Any]]:
    return [{"kind": "tag_count_refused", "sheet": sheet, "subject": c_["tag"], "track": track,
             "counted": int((got.get("count_numbers") or {}).get(c_["tag"], {}).get("symbols_read") or 0),
             "detail": f"{c_['tag']} on {sheet} ({track} set): not confirmed - the text layer prints it "
                       f"{_more(got, c_)} more time(s) than a tag symbol was read for "
                       f"({(got.get('count_numbers') or {}).get(c_['tag'], {}).get('symbols_read', 0)} tag "
                       f"symbol(s) read, "
                       f"{(got.get('count_numbers') or {}).get(c_['tag'], {}).get('printed')} printed "
                       f"outside tables; a tag under a dimension, under "
                       f"another symbol, or in a shape not read); a short count is not shown as confirmed"}
            for c_ in got.get("count_refused") or []]


# ── one floor ──────────────────────────────────────────────────────────────

def floor_records(page, fams: Dict[str, Dict[str, Any]], units=None,
                  unplaced_reason: Optional[str] = None) -> Dict[str, Any]:
    """Every opening on one plan: {"records": {family: [record]}, "orphans",
    "legend", "untagged", "unreadable"}. A record is plan_takeoff.run_takeoff's
    shape, so plan_emit.glyph_rows writes it. `units` is the floor's
    plan_takeoff.Units, or None - then placement is refused with
    `unplaced_reason` (the floor is counted at sheet scope)."""
    from lib.plan_sheet import _pts, symbol_objects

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
    tags = [t for t in tags if not t["legend"]]
    tags = split_stacked_tags(page, tags, family_of)
    unreadable = [t for t in tags if not t["text"]]
    orphans = [t for t in tags if t["text"] and t["text"] not in family_of]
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
    # symbols no tag names: A-Door objects grown by touch, A-Glaz by 10 pt
    claimed = [t["symbol_bbox"] for t in named if t.get("symbol_bbox")]
    untagged = []
    for kind, pad in (("door", DOOR_LINK_PT), ("window", WINDOW_LINK_PT)):
        boxes = [psym._bbox(o["points"]) for o in objs if o["kind"] == kind]
        for c in _clusters(boxes, pad):
            if max(c[2] - c[0], c[3] - c[1]) < MIN_OPENING_PT:
                continue
            if not any(_touch(c, b, 1.0) for b in claimed):
                untagged.append({"kind": kind, "box": [round(v, 1) for v in c]})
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
                                  reason="no door or window symbol beside the tag",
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
                                "reason": f"a {u['kind']} symbol no tag names: its type is unknown",
                                "label_at": None, "label_box": None, "label_text": "",
                                "symbol_at": ((u["box"][0] + u["box"][2]) / 2,
                                              (u["box"][1] + u["box"][3]) / 2),
                                "symbol_bbox": tuple(u["box"]), "at_arch": None})
    census = layered_census(page, fams, family_of, recs, legend)
    return {"records": recs, "orphans": orphans, "legend": legend,
            "untagged": untagged, "unreadable": unreadable, "unlisted": unlisted_layered(page, orphans, named, fams),
            "count_refused": census["refused"], "count_numbers": census["numbers"], "census": census["table"]}


#: tag layers of things that are NOT doors or windows (a CLOSED vocabulary: a layer outside it never excuses a place)
OTHER_TAG_LAYER = re.compile(r"(?i)\b(?:WALL|ROOM|KEY ?NOTE|KEYNOTE|FINISH|PARTITION|SECTION|ELEV(?:ATION)?|DETAIL|GRID|EQUIP(?:MENT)?|FIXTURE|REVISION|CLOUD)S?[ _-]*TAGS?\b")


def is_layered(page) -> bool:
    """The page floor_records reads from the door/window tag layers (the same test as floor_records's own branch)."""
    from lib.plan_sheet import symbol_objects
    if not _has_word_boxes(page):
        return False
    objs = [o for o in symbol_objects(page) if _symbol_kind(o.get("layer")) and o.get("points") and not is_removal_layer(o.get("layer"))]
    return bool(objs) or any(IDEN_LAYER.search(d.get("layer") or "") for d in page.drawings)


def layered_places(page, fams: Dict[str, Dict[str, Any]], shapes=None, reach=None) -> Dict[str, Dict[str, Any]]:
    """{mark: census row} of a layered page, as layered_census sees it (counted / census / credited / uncounted_at / read_at): the
    question flow reads the page the pass's way, so the numbers it is shown agree with the refusal."""
    family_of = {t: n for n, f in fams.items() for t in f["tags"]}
    got = floor_records(page, fams, None, "x")
    if shapes:                                       # the places the pass excused are excused here too
        from lib import plan_lookalikes as la
        la.excuse(page, got, family_of, shapes, reach or {})
    return got.get("census") or {}


def _words_of(page):
    from lib import plan_tag_symbols as pts
    got = getattr(page, "_layered_words", None)
    if got is None:
        got = pts.word_frame(page)[0] or []
        try:
            page._layered_words = got
        except Exception:
            pass
    return got


#: the words a legend row's key may be followed by: "<kind of thing> TAG" (DOOR TAG, WALL TAGS) or just TAG
LEGEND_KINDS = frozenset({"DOOR", "DOORS", "WINDOW", "WINDOWS", "WALL", "WALLS", "ROOM", "ROOMS", "KEYNOTE", "KEYNOTES", "FINISH",
                          "PARTITION", "EQUIPMENT", "FIXTURE", "FIXTURES", "SECTION", "DETAIL", "REVISION"})
LEGEND_GAP_PT = 40.0     # the word after a legend key starts within this far of it, on its line


def _is_legend_key(page, x: float, y: float) -> bool:
    """A printed place that is a LEGEND KEY, proven by the row it stands in: the very next word on its text line is TAG or TAGS,
    or a kind of thing and then TAG(S) ("W1  WALL TAG"), with nothing between and no gap wider than LEGEND_GAP_PT. A sentence that
    merely ends in TAG, or a legend line further along the line, proves nothing: the place stays in the census and is asked."""
    row = sorted((w for w in _words_of(page) if abs((w[2] + w[4]) / 2 - y) <= 4 and w[1] > x + 5.0), key=lambda w: w[1])
    if not row or row[0][1] - x > LEGEND_GAP_PT + 12.0:
        return False
    first = str(row[0][0]).upper()
    if first in ("TAG", "TAGS"):
        return True
    if first in LEGEND_KINDS and len(row) > 1 and str(row[1][0]).upper() in ("TAG", "TAGS") and row[1][1] - row[0][3] <= LEGEND_GAP_PT:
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
           for l in legend) or _is_legend_key(page, x, y):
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
        if not printed and not any(r.get("tag") for rs in recs.values() for r in rs):
            return empty

        def inside(x, y, b, pad=3.0):
            return b and b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad
        mine = {t: f.get("shapes", {}).get(t) for f in fams.values() for t in f["tags"]}
        drawn = {t: (f.get("outlines") or {}).get(t) for f in fams.values() for t in f["tags"]}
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
                            "reconciled": outlines_reconciled(page, t, [{"x": b["label_at"][0], "y": b["label_at"][1]}
                                                                    for b in rs if b.get("label_at")], drawn.get(t), family_of),
                            "read_at": [{"x": float(r["label_at"][0]), "y": float(r["label_at"][1]),
                                         "box": [float(v) for v in r["label_box"]], "shape": mine.get(t) or "rect", "text": t}
                                        for r in rs if r.get("label_at") and r.get("label_box")]}
            if left or orphan_recs:
                refused.append({"tag": t, "printed_unseated": len(left) + orphan_recs})
                numbers[t] = {"symbols_read": len(rs), "printed": len(rs) + len(left)}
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


#: how many read tags of one family on a sheet may stand outside its shape and still be asked about one by one
COVERED_FEW = 2


def sheet_checks(sheets: Sequence[Tuple[str, str, Any, Dict[str, Any]]], fams: Dict[str, Dict[str, Any]],
                 track: str) -> Tuple[List[Dict[str, Any]], List[Tuple[str, Dict[str, Any]]]]:
    """EVERY PLAN SHEET, asked about or not: the tag shapes are learned from all of them together, then each is checked
    for an outline of such a shape that holds no tag. One `tag_sheet_check` item a sheet. A sheet that cannot be checked
    says no shape was learned (its floor is then asked about), never that it is clean.

    With the shapes and the reach learned, the printed places proven not to be tags are excused (lib.plan_lookalikes):
    returns (the items, [(sheet, its read)] of the sheets where some were)."""
    from lib import plan_sheet_check as sc
    from lib import plan_lookalikes as la
    family_of = {t: n for n, f in fams.items() for t in f["tags"]}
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
    shapes = learned_shapes(learn)
    reach = la.reaches([got for _s, _t, _p, got in sheets])
    out, changed = [], []
    for (sheet, title, pg, got), here in zip(sheets, reads_on):
        try:
            excused = la.excuse(pg, got, family_of, shapes, reach)
        except Exception as e:                      # not proven: every place stays in the census and is asked
            log.exception("look-alikes of %s not proven: %r", sheet, e)
            excused = []
        if excused:
            changed.append((sheet, got))
        present = {r["family"] for r in here}
        try:
            places = unaccounted_outlines(pg, shapes, family_of, got.get("legend") or [])
        except Exception as e:
            log.exception("tag outlines of %s not checked: %r", sheet, e)
            places, present_ok, covered = [], set(), []
        else:
            # reconciled: the family's shape is learned and the tags read on the sheet stand in it. A FEW that do not
            # (a tag partly under another symbol or a dimension line) are each a doubtful place of their own and do
            # not unprove the shape for the floor; more than a few, and the shape is not proven here
            present_ok, covered = set(), []
            for f in present:
                if f not in shapes:
                    continue
                mine = [r for r in here if r["family"] == f]
                odd = [r for r in mine if not (r["outline"] and f in shapes_of(r["outline"], shapes))]
                if len(odd) <= max(COVERED_FEW, len(mine) // 10) and len(odd) < len(mine):
                    present_ok.add(f)
                    covered += odd
        out.append(sc.health_item(sheet, track, title, places, here, family_of, present - present_ok, shapes, present_ok,
                                  excused=excused, reach=reach, covered=covered,
                                  drawing=drawing_print(pg) if present - present_ok else ""))
    return out, changed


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

    run = {n: f for n, f in fams.items() if f["tags"]}
    rows: List[Dict[str, Any]] = []
    summary: Dict[str, Any] = {"track": track, "families": {n: f["tags"] for n, f in run.items()},
                               "floors": [], "refused": [], "set_questions": []}
    health: List[Dict[str, Any]] = []
    if not run:                                  # nothing to count: what was not read is still said
        return {"rows": rows, "summary": summary, "health": unit_health(fams), "questions": []}
    door = widest_door or {"inches": None}
    answers = answers or {}

    def tagged(rs):
        for r in rs:
            r["payload"]["kind"] = KIND
            r["payload"]["opening_version"] = OPENING_VERSION
            r["payload"]["track"] = track
        return rs

    sheets: List[Tuple[str, str, Any, Dict[str, Any]]] = []      # (sheet, title, page, its read)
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
                # DRAWN ON A REMOVAL LAYER, on a plan under a set question
                # too (ruling 39): flags, marked with the question when open
                try:
                    health += removal_layer_items(
                        pg, sheet, run, track=track, label=page.get("drawing_track_label"),
                        records=got["records"], question=None if mark == {} else q)
                except Exception as e:
                    log.exception("openings %s removal layer not read: %r", sheet, e)
                health += _count_refused_health(got, sheet, track)
                for t in got["orphans"]:
                    health.append({"kind": "plan_tag_not_in_schedule", "sheet": sheet,
                                   "subject": t["text"], "track": track,
                                   "detail": f"{t['text']} is printed in a door/window tag on "
                                             f"{sheet} ({track} set) but no door or window "
                                             f"schedule lists it", **_unlisted_fields(got, t["text"], page)})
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
        sheets.append((a_sheet, str(arch_p.get("sheet_title") or ""), pg, got))
        if got.get("tag_symbols"):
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
                                     + "An opening with no tag is not "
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
        if got["unreadable"]:
            # AN OUTLINE WITH NO READABLE TAG is an opening of no known type:
            # the floor's opening figures refuse, every family.
            rows += tagged([emit.sheet_refusal(
                arch_p, f"doors and windows not read: {len(got['unreadable'])} tag outline(s) "
                        f"with no readable tag", pass_key=f"openings|{a_sheet}", role=KIND)])
            floor["refused"] = "unreadable tag outline"
            continue
        # DRAWN ON A REMOVAL LAYER (queue item 25): a flag, after the rows
        # are read - it never changes one, and never sinks the floor.
        try:
            health += removal_layer_items(
                pg, a_sheet, run, track=track, label=arch_p.get("drawing_track_label"),
                units=member, records=got["records"])
        except Exception as e:
            log.exception("openings %s removal layer not read: %r", a_sheet, e)
        for t in got["orphans"]:
            health.append({"kind": "plan_tag_not_in_schedule", "sheet": a_sheet,
                           "subject": t["text"], "track": track,
                           "detail": f"{t['text']} is printed in a door/window tag on {a_sheet} "
                                     f"({track} set) but no door or window schedule lists it",
                           **_unlisted_fields(got, t["text"], arch_p)})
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
    health += _unlisted_unproven_sheets(floors, open_page, health, track)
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
    for name, f in sorted(fams.items()):
        for t in f.get("ambiguous") or []:
            health.append({"kind": "tag_in_two_schedules", "sheet": f.get("sheet"),
                           "subject": t, "family": name,
                           "detail": f"{t} is listed by more than one door/window schedule; "
                                     f"it is counted in none - state no count of {t}"})
    checks, excused = sheet_checks(sheets, run, track)
    health += checks
    for sheet, got in excused:
        # places proven not to be tags: this sheet's refusals are said again from what is left, and a mark with none
        # left open is confirmed
        health = [h for h in health if not (h.get("kind") == "tag_count_refused" and h.get("sheet") == sheet)]
        health += _count_refused_health(got, sheet, track)
        short = {c["tag"] for c in got.get("count_refused") or []}
        for r in rows:
            if (str(r.get("sheet_number")) == sheet and r.get("label") not in short
                    and r["payload"].get("count_confirmed") is False):
                r["payload"]["count_confirmed"] = True
    return {"rows": rows, "summary": summary, "health": health, "questions": questions}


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


def _symmetry(ring) -> float:
    """the share of the outline that has a twin across the centre. A tag's outline has (a pill has BOTH rounded ends);
    a door jamb traced with one slanted end has not."""
    if len(ring) < 3:
        return 0.0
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
    return round(sum(near(2 * cx - x, 2 * cy - y) for x, y in samples) / len(samples), 3)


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


def _stroke_outlines_on(page, layer: str) -> List[Dict[str, Any]]:
    """the tag-sized outlines one layer draws as separate strokes"""
    cache = getattr(page, "_stroke_outlines", None)
    if cache is None:
        cache = {}
        try:
            page._stroke_outlines = cache
        except Exception:
            pass
    if layer not in cache:
        cache[layer] = [o for o in (_outline_of(d) for d in _stroked_outlines(page, (layer,), STROKE_TAG_PT, faces=True)[0]) if o]
    return cache[layer]


def drawn_outlines(page, layers: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """[{"geometry", "x", "y", "w", "h", "layer"}] - every outline of a tag's size on the sheet, one per place (a shape
    stroked and filled is one): the closed paths, and the outlines drawn as separate strokes on a layer named for tags or
    one of `layers` (those the plan's read tags are drawn on)."""
    named = {str(d.get("layer") or "") for d in page.drawings if re.search(r"IDEN|TAG", str(d.get("layer") or ""), re.I)}
    got, seen = [], {}
    every = list(_closed_outlines(page))
    for layer in sorted(named | set(layers)):
        every += _stroke_outlines_on(page, layer)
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


def _round_word(outlines, cx: float, cy: float, w: float, h: float) -> Optional[Dict[str, Any]]:
    best = None
    for o in outlines:
        r = o["rect"]
        if (r[0] <= cx <= r[2] and r[1] <= cy <= r[3] and max(o["w"], o["h"]) >= 0.95 * max(w, h)
                and max(o["w"], o["h"]) <= 4 * max(w, h) and _in_outline(cx, cy, _sides(o["hull"]))
                and (best is None or o["w"] * o["h"] < best["w"] * best["h"])):
            best = o
    return best


def outline_round(page, x: float, y: float, mark: str = "") -> Optional[Dict[str, Any]]:
    """the smallest outline drawn round the printed word at (x, y), at least as large as the word: a closed path, or one
    joined from the strokes drawn about it"""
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
    reach = STROKE_TAG_PT
    layers = {str(d.get("layer") or "") for d in page.drawings
              if d.get("rect") and d["rect"][0] >= cx - reach and d["rect"][2] <= cx + reach
              and d["rect"][1] >= cy - reach and d["rect"][3] <= cy + reach}
    for layer in sorted(layers):
        o = _round_word(_stroke_outlines_on(page, layer), cx, cy, w, h)
        if o and (best is None or o["w"] * o["h"] < best["w"] * best["h"]):
            best = o
    return best


def words_inside(words, o: Dict[str, Any]) -> List[Any]:
    r, sides = o["rect"], _sides(o["hull"])
    return [w for w in words if r[0] <= (w[1] + w[3]) / 2 <= r[2] and r[1] <= (w[2] + w[4]) / 2 <= r[3]
            and _in_outline((w[1] + w[3]) / 2, (w[2] + w[4]) / 2, sides)]


def texts_of(words) -> List[str]:
    """the whole text of these words, read either way (text turned a quarter or half is listed backwards)"""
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


def _learned(outlines: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    mid = sorted(outlines, key=lambda o: o["shape"]["long"])[len(outlines) // 2]
    return {"shape": mid["shape"], "tags": len(outlines), "layers": sorted({o["layer"] for o in outlines}),
            "plain": is_plain_shape(mid["shape"])}


def shapes_of(o: Dict[str, Any], shapes: Dict[str, List[Dict[str, Any]]]) -> List[str]:
    """the families one of whose tag shapes this outline is"""
    return sorted(f for f, ss in shapes.items() if any(same_shape(o["shape"], s["shape"]) for s in ss))


def unaccounted_outlines(page, shapes: Dict[str, List[Dict[str, Any]]], family_of: Dict[str, str],
                         legend: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """Every outline of a known tag shape that holds no mark the app accounts for: empty, letters drawn as strokes, or
    words that are neither a mark nor plainly something else (OTHER_TEXT). A mark of the schedule inside it is a printed
    place the census counts or asks about; a mark-like word no schedule lists is reported as not in the schedule. Legend
    entries and schedule tables are not plan tags. [{"x", "y", "rect", "families", "words", "plain"}]"""
    from lib import plan_tag_symbols as pts
    words = _words_of(page) if _has_word_boxes(page) else []
    regions = pts.proven_schedule_regions(page) if words else []
    out = []
    for o in drawn_outlines(page, sorted({l for ss in shapes.values() for s in ss for l in s["layers"]})):
        fams_ = shapes_of(o, shapes)
        if not fams_:
            continue
        inside = words_inside(words, o)
        texts = [pts.normal_mark(w[0]) for w in inside]
        joined = [pts.normal_mark(t.replace(" ", "")) for t in texts_of(inside)]
        if any(t in family_of or reads_as_one_mark(t, family_of) for t in texts + joined if t) or is_other_text(inside):
            continue
        if pts.in_proven_region(("", o["x"], o["y"], o["x"], o["y"], "ltr"), regions) or any(
                l["box"][0] - 3 <= o["x"] <= l["box"][2] + 3 and l["box"][1] - 3 <= o["y"] <= l["box"][3] + 3
                for l in legend) or _is_legend_key(page, o["x"], o["y"]):
            continue
        out.append({"x": o["x"], "y": o["y"], "rect": o["rect"], "families": fams_, "words": [str(w[0]) for w in inside],
                    "plain": all(s["plain"] for f in fams_ for s in shapes[f] if same_shape(o["shape"], s["shape"]))})
    return out
