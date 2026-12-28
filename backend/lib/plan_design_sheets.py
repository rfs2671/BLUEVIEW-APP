"""INTERIOR DESIGN DRAWINGS: whether a set has them, and what the takeoff says of the finishes that only they show.

Mirrors, wall tile and the like are drawn on the designer's sheets (interior elevations, finish plans and schedules), not on the architect's floor plans. A
takeoff without them is not "not read yet": the drawing they are on is not there, and that is what a person can act on. Where such sheets are in the set they
are named, and the line says that the finishes on them are not counted. No count is ever made here."""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Optional, Tuple

#: ID-301, AI-101, INT-2.01, I-101 (I is Interiors in the national sheet numbering)
_NUMBER = re.compile(r"^(?:(?:ID|AI|INT)[-.\s]?\d|I[-.]\d{3})", re.I)
_ROOM = r"(?:BATH(?:ROOM)?S?|KITCHENS?|POWDER\s+ROOMS?|LOBBY|LOBBIES|CORRIDORS?|HALLWAYS?|AMENIT(?:Y|IES)|APARTMENTS?|UNITS?|LAUNDRY|GYM)"
_TITLE = re.compile(
    r"\bINTERIOR\s+(?:DESIGN|ELEVATIONS?|FINISH(?:ES)?|DECORATION)\b"
    r"|\bFINISH(?:ES)?\s+(?:FLOOR\s+)?(?:PLANS?|SCHEDULES?|LEGENDS?|ELEVATIONS?|SPECIFICATIONS?)\b"
    r"|\b(?:TILE|MIRROR|MILLWORK)S?\s+(?:PLANS?|LAYOUTS?|ELEVATIONS?|SCHEDULES?|DETAILS?)\b"
    rf"|\b{_ROOM}\s+(?:INTERIOR\s+|WALL\s+)?ELEVATIONS?\b", re.I)
#: an accessibility sheet draws a sample bathroom, not the building's finishes
_SAMPLE = re.compile(r"\b(?:ADA|ACCESSIB\w*|ANSI|A117)\b", re.I)
_NAMED = 4


def is_design_sheet(number: Any, title: Any) -> bool:
    t = " ".join(str(title or "").split())
    if _SAMPLE.search(t):
        return False
    return bool(_NUMBER.match(str(number or "").strip()) or _TITLE.search(t))


def sheets(pages: Iterable[Mapping[str, Any]]) -> Tuple[str, ...]:
    """The set's interior design sheets, by number (by title where the number is not known), in order and once each."""
    got = {str(p.get("sheet_number") or "").strip() or " ".join(str(p.get("sheet_title") or "").split())
           for p in pages if is_design_sheet(p.get("sheet_number"), p.get("sheet_title"))}
    return tuple(sorted(x for x in got if x))


def _names(found: Tuple[str, ...]) -> str:
    more = len(found) - _NAMED
    return ", ".join(found[:_NAMED]) + (f" and {more} more" if more > 0 else "")


def said(found: Optional[Tuple[str, ...]], what: str = "Mirrors, wall tile and other finishes") -> str:
    """The sentence about `what`; "" when nobody looked (None)."""
    if found is None:
        return ""
    if not found:
        return f"{what} come from the interior design drawings. No interior design drawings were found in this project, so they are not counted."
    return f"{what} are on the interior design drawings ({_names(found)}). The app does not count them from there yet, so they are not in this list."


__all__ = ["is_design_sheet", "sheets", "said"]
