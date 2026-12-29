"""LIGHT FIXTURES AND CEILING FANS: what the takeoff says of them while it does not count them.

A set with a ceiling plan shows its lights there, and the takeoff had no word about them: a reader took the list for whole. The count
by tag (lib.plan_light_fixtures) is not run on a job's drawings until it is measured against real quantities, and most ceiling plans
print no tag beside a fixture. So the sheets they are on are named, and that they are to be counted by hand. No count is made here."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Mapping

TRADE = "Light fixtures"
ITEM = "Light fixtures and ceiling fans"
#: a plan of the ceiling or its lights by its title
_TITLE = re.compile(r"\bREFLECTED\s+CEILING\b|\bRCP\b|\bCEILING\b.*\bPLANS?\b|\b(?:LIGHTING|LIGHT\s+FIXTURES?)\b.*\bPLANS?\b", re.I)
#: the lights of the street, and a sheet that only draws details or lists them
_OUTSIDE = re.compile(r"\b(?:SITE|STREET|SIDEWALK)\b", re.I)
_NO_PLAN = re.compile(r"\b(?:DETAILS?|SCHEDULES?|NOTES)\b", re.I)
_NAMED = 4


def ceiling_plans(pages: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    out = []
    for p in pages:
        t = " ".join(str(p.get("sheet_title") or "").split())
        if _TITLE.search(t) and not _OUTSIDE.search(t) and (re.search(r"\bPLANS?\b|\bRCP\b", t, re.I) or not _NO_PLAN.search(t)):
            out.append(p)
    return out


def is_own(reason: Any) -> bool:
    return str(reason or "").startswith(ITEM + " are on ")


def add(takeoff: Any, plans: Iterable[Mapping[str, Any]], sources: Mapping[str, Dict[str, Any]], counted: Iterable[Any] = ()) -> Any:
    """The takeoff with one line a drawing set that names its ceiling plans. `counted`: stored counts by tag; with any, nothing is added."""
    if any(True for _ in counted):
        return takeoff
    from lib.plan_takeoff_export import BUILDING, Line
    per: Dict[str, List[str]] = {}
    for p in plans:
        label = str((sources.get(str(p.get("file_id") or "")) or {}).get("set_name") or "")
        per.setdefault(label, []).append(str(p.get("sheet_number") or "").strip() or " ".join(str(p.get("sheet_title")).split()))
    new = []
    for label, names in sorted(per.items()):
        names = sorted(set(names))
        more = len(names) - _NAMED
        where = ", ".join(names[:_NAMED]) + (f" and {more} more" if more > 0 else "")
        new.append(Line(TRADE, ITEM, "", BUILDING, "", None, "ea", label, ", ".join(names), "", "", "",
                        f"{ITEM} are on the ceiling plans ({where}). The app does not count them yet: count them by hand"))
    return takeoff._replace(refused=list(takeoff.refused) + new) if new else takeoff
