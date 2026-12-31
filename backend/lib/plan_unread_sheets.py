"""WHICH SHEETS OF A DRAWING SET MAY SHOW DOORS AND WINDOWS NOBODY READ (ruling 2026-12-31).

A count that says how many there are needs every sheet that may show more of them to have been read. What the pairing of the sheets refused
is only what it recognised as a plan: a sheet with no title, one titled with the job's address, a plan numbered "103" are refused nowhere.
So the question is asked of every page of the current set: IT IS UNREAD UNLESS it was read as a plan, or it is KNOWN to be something else:

  - another trade's sheet: by the letters of its own number, by its own title, or because the list of drawings its own file prints names
    that trade's sheets and no other;
  - a schedule, detail, elevation, section, notes, diagram, cover or index sheet, or a plan made for another purpose (a ceiling, finish,
    demolition, site, life-safety or enlarged plan), by its title. A title of several parts is that only when every part is;
  - a page of running text, or the title sheet the set's own list of drawings names.

Everything else may be a plan. The floor its title names is the floor it may add to; one that names none may add to any. Pure."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: sheets of a floor's own walls and doors are never numbered with these letters (lib.plan_sheet_roles._NUMBER_PREFIX has the trades)
_OTHER_LETTERS = {"RCP": "a ceiling plan", "SSP": "a site safety sheet", "SOE": "a shoring sheet", "FO": "a foundation sheet"}
#: words that make a title another trade's, wherever they stand in it
_TRADE = re.compile(r"\b(?:HVAC|PLUMBING|SPRINKLERS?|STANDPIPES?|FIRE\s+(?:ALARM|PROTECTION|SUPPRESSION)|ELECTRICAL|FRAMING|STRUCTURAL|FOUNDATIONS?|FOOTINGS?|SANITARY|"
                    r"STORM|DOMESTIC|WATER\s+SERVICE|SEWER|BACKFLOW|RPZ|DCDA|DUCTWORK|REINFORC\w+|REBAR|SHORING|EXCAVATION|LANDSCAP\w+|PLANTING|IRRIGATION|SIDEWALK|CURB)\b")
#: ... and those that also name a room or a floor ("MECHANICAL BULKHEAD PLAN"): only right before the PLAN, or before the floor's name
_TRADE_HERE = re.compile(r"\b(?:MECHANICAL|VENTILATION|GAS|WATER|DRAINAGE)\s+(?:PLANS?|LAYOUTS?|DIAGRAMS?)\b|^\W*(?:MECHANICAL|VENTILATION)\W+(?:\d|FIRST|SECOND|THIRD)")
#: an architect's sheets that draw no floor and say so in words the ledger of sheets does not list
_NO_PLAN = re.compile(r"\b(?:PARTITIONS?|WALL\s+(?:TYPES?|ASSEMBL\w+)|ASSEMBLIES|ANALYSIS|CHARTS?|STANDARDS?|REQUIREMENTS?|COMPLIANCE|STATEMENT|CERTIFI\w+|SURVEY|MAPS?)\b")
_PLANISH = re.compile(r"\bPL(?:AN|N)S?\b|\bLAYOUTS?\b|\bFLOORS?\b|\bFLRS?\b|\bFL\b|\bLEVELS?\b|\bROOF\b|\bCELLAR\b|\bBASEMENT\b|\bBULKHEADS?\b|\bMEZZ\w*|\bPENTHOUSE\b|\bGROUND\b|\bSTOR(?:Y|EY|IES)\b|"
                      r"\b\d{1,2}(?:ST|ND|RD|TH)\b|\b(?:FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)\b")
#: "1ST & 2ND FLOOR", "ROOF & BULKHEAD": several floors of one plan are one part of a title
_LEVEL = r"(?:(?:\d{1,2}(?:ST|ND|RD|TH)|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)(?:\s+(?:FLOORS?|FLRS?|FL)\b\.?)?|ROOF|CELLAR|BASEMENT|BULKHEAD|MEZZANINE|PENTHOUSE)"
_LEVELS = re.compile(rf"\b{_LEVEL}(?:\s*(?:&|\bAND\b|,|/|-|\bTO\b|\bTHRU\b|\bTHROUGH\b)\s*{_LEVEL})+")
_JOIN = re.compile(r"&|\bAND\b|[,/;+]|\bWITH\b|\bW/|\s[-\u2013]\s|(?<=[A-Z])-\s")
_LIST = re.compile(r"\b(?:TABLE\s+OF\s+CONTENTS|(?:LIST|INDEX)\s+OF\s+(?:DRAWINGS|SHEETS)|(?:DRAWING|SHEET)\s+(?:LIST|INDEX))\b")
_LISTED = re.compile(r"(?m)^\s*([A-Z]{1,3})[-.](\d{1,3}(?:\.\d{1,2})?)(?=\s|$)")


def _whole(p: Dict[str, Any]) -> Dict[str, Any]:
    """A page as its stored row says it: the reading of the plans hands its pages on without their words, and keeps those in `as_read`."""
    return {**p, **p["as_read"]} if p.get("as_read") else p


def key(p: Dict[str, Any]) -> str:
    return str(p.get("page_id") or p.get("_id") or [p.get(k) for k in ("file_id", "file_name", "page_number", "sheet_number")])


def name(p: Dict[str, Any]) -> str:
    """What the sheet is called in a sentence: its number, else where it is."""
    num = str(p.get("printed_sheet_number") or p.get("sheet_number") or "").strip()
    return num or f"page {p.get('page_number')} of {p.get('file_name') or 'a file'}"


def said(sheet: str) -> str:
    """... and that name in the sentence itself"""
    return sheet if re.match(r"page \S+ of ", sheet) else f"sheet {sheet}"


def _number_says(p: Dict[str, Any]) -> str:
    """The other trade the letters of a sheet's own number say, "general" for a sheet of the set's front matter, "" for neither."""
    from lib import plan_sheet_ledger as ledger
    from lib import plan_sheet_roles as roles
    num = str(p.get("sheet_number") or "").strip().upper()
    if not num or p.get("sheet_number_doubt") or p.get("sheet_number_sure") is False:
        return ""
    m = re.match(r"([A-Z]{1,4})\s*[-.]?\s*\d", num)
    if m and m.group(1) in _OTHER_LETTERS:
        return _OTHER_LETTERS[m.group(1)]
    trade = roles._prefix(num)
    if trade in (None, "A"):
        return ""
    return "general" if trade in ledger._NO_FLOOR_PREFIX else trade


def _part_is_other(part: str) -> bool:
    from lib import plan_sheet_ledger as ledger
    if _TRADE.search(part) or _TRADE_HERE.search(part):
        return True
    if any(re.search(rx, part) for rx, _said in ledger._PURPOSE):
        return True
    if re.search(r"\bPLANS?\s+(?:DETAIL|SECTION|ELEVATION|SCHEDULE|NOTE|DIAGRAM)S?\b", part):
        return True
    plan = re.search(r"\bPL(?:AN|N)S?\b|\bLAYOUTS?\b", part)
    return not plan and bool(_NO_PLAN.search(part) or any(re.search(rx, part) for rx, _said in ledger._DOCUMENT))


def title_says_other(title: Any) -> bool:
    """Every part of a printed title names something that is no floor's own plan."""
    from lib import plan_title_floors as tf
    if tf.TITLE_CUT in str(title or ""):
        return False
    t = re.sub(r"\s+", " ", tf.without_pointer(tf.readable(title)).upper()).strip()
    if not t:
        return False
    parts = [x.strip() for x in _JOIN.split(_LEVELS.sub(lambda m: re.split(r"&|\bAND\b|,|/|-|\bTO\b|\bTHRU\b|\bTHROUGH\b", m.group(0))[-1], t)) if x.strip()]
    other = [x for x in parts if _part_is_other(x)]
    return bool(other) and not any(_PLANISH.search(x) for x in parts if x not in other)


def _names(p: Dict[str, Any]) -> List[str]:
    from lib import plan_sheet_ledger as ledger
    if str(p.get("sheet_title") or "").strip():
        return [str(p["sheet_title"])]
    return ledger._candidates(p)


def _by_its_list(pages: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """{page: what it is} of the pages the list of drawings printed in their own file settles: every page of a file whose list names
    another trade's sheets only, one at least for each page; and the one sheet without a number where the list names a title sheet that no
    page of the file carries."""
    from lib import plan_sheet_ledger as ledger
    from lib import plan_sheet_roles as roles
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for p in pages:
        by[str(p.get("file_id") or p.get("file_name"))].append(p)
    out: Dict[str, str] = {}
    for mine in by.values():
        for p in mine:
            text = str(p.get("raw_text") or "").upper()
            if not _LIST.search(text):
                continue
            listed = {(a, b) for a, b in _LISTED.findall(text)}
            trades = {roles._prefix(f"{a}-{b}") for a, b in listed}
            printed = [str(q.get("sheet_number") or "").strip().upper() for q in mine]
            if len(listed) >= 3 and len(listed) >= len(mine) and not trades & {None, "A", *ledger._NO_FLOOR_PREFIX} \
                    and all(roles._prefix(n) in trades for n in printed if n):
                out.update({key(q): "another trade's file" for q in mine})
            title = {f"{a}-{b}" for a, b in listed if roles._prefix(f"{a}-{b}") == "G"}
            carried = {m.group(1) for n in printed for m in [re.match(r"([A-Z]+-\d+)", n)] if m}
            if len(listed) >= 10 and not printed[mine.index(p)] and printed.count("") == 1 and re.search(r"\b(?:TITLE|COVER)\s+SHEET\b", text) \
                    and len({re.match(r"([A-Z]+-\d+)", t).group(1) for t in title} - carried) == 1:
                out[key(p)] = "the title sheet"
    return out


def something_else(p: Dict[str, Any]) -> bool:
    """The sheet is known, by its own number, title or text, to be no floor's own plan."""
    from lib import plan_sheet_ledger as ledger
    p = _whole(p)
    trade = _number_says(p)
    names = _names(p)
    if trade and trade != "general":
        return True
    if trade == "general" and not any(re.search(ledger._FLOOR_PLAN, n.upper()) for n in names):
        return True
    if names and all(title_says_other(n) for n in names):
        return True
    return ledger._paper(p)


def floors(p: Dict[str, Any]) -> List[str]:
    """The floors a sheet's own title names, [] when it may show any: it names none, or says there are more than it names."""
    from lib import plan_sheet_roles as roles
    from lib.plan_schedule_exact import levels_of
    title = str(p.get("sheet_title") or "")
    if roles._ROOF_OF_BULKHEAD.search(title) or re.search(r"\bTOP\s+OF\s+(?:THE\s+)?BULKHEAD\b", title, re.I):
        return ["bulkhead"]
    return [] if roles.more_floors(title) else levels_of(p)


def unread(pages: Sequence[Dict[str, Any]], read: Sequence[Dict[str, Any]], refused: Sequence[Dict[str, Any]] = ()) -> List[Tuple[str, List[str]]]:
    """[(what the sheet is called, the floors it may show)] of the current set's `pages` that may show doors and windows and were not `read`
    as plans; `refused`: the plans the reading itself set aside, a part of a sheet that was read among them."""
    done, listed = {key(p) for p in read}, _by_its_list([_whole(p) for p in pages])
    out: List[Tuple[str, List[str]]] = []
    for p in [*[q for q in refused if key(q) not in listed], *[q for q in pages if key(q) not in done and key(q) not in listed]]:
        if not something_else(p) and (name(p), floors(p)) not in out:
            out.append((name(p), floors(p)))
    return out
