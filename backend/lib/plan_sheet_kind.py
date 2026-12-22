"""Which sheet is which, for the clash path: discipline from the sheet number, a floor plan from its title, notes pages from theirs.

Real titles combine things: "PLUMBING & HVAC", "FIRST FLOOR & SITE PLAN", "ROOF & MECHANICAL BULKHEAD PLAN", "CELLAR &
FOUNDATION PLAN". So:

  discipline   the sheet number's letters first, in any separator style (P-101, P101, P.101, P1.01); the title decides only when
               the number has no known prefix (then the index's discipline). A title word that names another discipline never
               takes a discipline away: plan_sheet_roles.classify_sheet does that on purpose for its own readers, and is left alone.
  floor plan   a sheet of that discipline whose title names a floor, level, roof, cellar ... AND says PLAN. Extra words (SITE,
               MECHANICAL, FOUNDATION) do not remove it. Sheets that are plainly not a plan of a level stay out (elevation, section,
               detail, schedule, diagram, riser, notes, legend, reflected ceiling, key plan, enlarged plan, furniture, finish).
  two plans of one floor
               kept together only when both are plain plans of it. A plan that is a fire-separation, life-safety, egress, demolition
               or zoning plan of the floor is set aside for the plain plan, and the choice is returned (never silent).
  notes pages  a structural sheet whose title says NOTES, DETAILS, TYPICAL, SECTIONS, SCHEDULE, LEGEND, ABBREVIATIONS or CRITERIA,
               or that has no title at all.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_sheet_roles as R

_PLAN_WORD = re.compile(r"\bPLANS?\b", re.I)
#: sheets that are no plan of a level whatever else the title says
_NOT_A_PLAN = re.compile(
    r"\b(ELEVATIONS?|SECTIONS?|DETAILS?|SCHEDULES?|DIAGRAMS?|RISERS?|NOTES?|SYMBOLS?|LEGENDS?|REFLECTED|CEILINGS?|RCP|LIGHTING|"
    r"SLEEVES?|KEY\s+PLANS?|ENLARGED|UNIT\s+PLANS?|FURNITURE|FINISH(ES)?|COVER|INDEX|ISOMETRIC|RENDERS?)\b", re.I)
#: plans OF a floor made for one purpose: the plain floor plan is preferred to them
_SECONDARY = re.compile(r"\b(FIRE\s+SEPARATION|FIRE[-\s]?RATED|LIFE\s+SAFETY|EGRESS|DEMOLITION|DEMO|ZONING|ACCESSIBILITY|ADA|"
                        r"SMOKE|OCCUPANCY)\b", re.I)
_NOTES_TITLE = re.compile(r"\b(NOTES?|DETAILS?|TYPICAL|TYP|SECTIONS?|SCHEDULES?|LEGENDS?|ABBREVIATIONS?|CRITERIA)\b", re.I)


def discipline_of(page: Dict[str, Any]) -> Optional[str]:
    """The discipline code of a sheet: its number's prefix, else a title word, else the index's. Never None because two disagree."""
    num = str(page.get("sheet_number") or "").strip()
    d = R._prefix(num) if num else None
    if d:
        return d
    title = str(page.get("sheet_title") or "")
    d = next((dd for rx, dd in R._TITLE_DISC if rx.search(title)), None)
    if d:
        return d
    return R._INDEX_DISC.get(str(page.get("discipline") or "").strip().upper())


def is_discipline(page: Dict[str, Any], code: str) -> bool:
    return discipline_of(page) == code


def floor_plan_info(page: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """{"levels", "typical", "secondary"} when the title is a plan of one or more levels, else None."""
    title = str(page.get("sheet_title") or "").strip()
    if not title or _NOT_A_PLAN.search(title):
        return None
    levels = R.title_levels(title)
    if not levels:
        return None
    word = _PLAN_WORD.search(title)
    bare = re.search(r"\b(FLOORS?|FLRS?|LEVELS?|ROOF|MEZZANINE|PENTHOUSE|BULKHEAD)\b", title, re.I)
    if not (word or bare):
        return None
    return {"levels": levels, "typical": bool(R._TYPICAL.search(title)), "secondary": bool(_SECONDARY.search(title))}


def floor_plans_by_floor(pages: Sequence[dict], code: str = "A") -> Tuple[Dict[str, List[dict]], List[Dict[str, Any]]]:
    """({floor: [plan pages]}, picks): the plans of discipline `code` by the floors their titles name (a typical plan is under each
    floor it names). `picks` names each floor where a plan was set aside for another: {"floor", "kept", "set_aside", "why"}."""
    by: Dict[str, List[Tuple[dict, Dict[str, Any]]]] = defaultdict(list)
    for p in pages:
        if discipline_of(p) != code:
            continue
        info = floor_plan_info(p)
        if info:
            for fl in info["levels"]:
                by[fl].append((p, info))
    out: Dict[str, List[dict]] = {}
    picks: List[Dict[str, Any]] = []
    for fl, items in by.items():
        plain = [(p, i) for p, i in items if not i["secondary"]]
        keep = plain if plain else items
        out[fl] = [p for p, _ in keep]
        aside = [p for p, i in items if (p, i) not in keep]
        if aside and plain:
            picks.append({"floor": fl, "kept": [str(p.get("sheet_number")) for p, _ in keep],
                          "set_aside": [str(p.get("sheet_number")) for p in aside],
                          "why": "the plain floor plan is used; " + ", ".join(
                              f"{p.get('sheet_number')} ({p.get('sheet_title')})" for p in aside)
                          + " is a plan of the floor made for another purpose (fire separation, life safety, egress, demolition, zoning)"})
    return out, picks


def structural_notes_pages(pages: Sequence[dict]) -> List[dict]:
    """The structural sheets that may print the engineer's notes, schedules and wall sections: one page per sheet number."""
    out, seen = [], set()
    for p in pages:
        if discipline_of(p) != "S":
            continue
        t = str(p.get("sheet_title") or "").strip()
        sn = str(p.get("sheet_number") or "")
        if sn in seen or not (not t or _NOTES_TITLE.search(t)):
            continue
        seen.add(sn)
        out.append(p)
    return out
