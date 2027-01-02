"""One sheet never sinks a pass (lib.plan_glyph_pass, lib.plan_structural).

A step that raises on one sheet becomes a named refusal for that sheet and the
rest of the set is read and written. Two things still stop a pass, because
writing its rows would replace good rows with refusals: the drawing file cannot
be fetched at all, and the process is out of memory."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Sequence

log = logging.getLogger(__name__)


class PlanFileUnavailable(FileNotFoundError):
    """The drawing file itself cannot be had: not a fault of any one sheet."""


#: what a person is told a step could not do
WHAT = {
    "door": "the door sizes on this sheet could not be read",
    "plan": "this plan could not be read",
    "rooms": "the rooms on this plan could not be outlined",
    "symbols": "the symbols on this sheet could not be read",
    "stairs": "its stairs could not be followed to the next floor",
    "voids": "its openings to the floor below could not be read",
    "tags": "the tag symbols on this plan could not be read",
    "schedule": "the shear wall schedule on this sheet could not be read",
    "framing": "this framing plan could not be read against its architectural plan",
    "floors": "the floors drawn on this sheet could not be told apart, so nothing on it is counted",
    "captions": "its drawings have no captions that say which is the roof and which the bulkhead, so nothing on it is counted",
    "level": "this plan could not be lined up with the floor below",
}
FATAL = (PlanFileUnavailable, MemoryError)
#: the step of a sheet that IS counted, and whose count is not settled: a floor is on it twice (lib.plan_sheet_roles.drawn_again)
TWICE = "again"
#: a sheet that is counted, and has a drawing on it that is not: it shows the same floor again
LEFT_OUT = "left_out"


def drawn_twice(floors: Sequence[str], on: str = "this sheet", parts: bool = False) -> str:
    """"part of the 1st floor is drawn twice on this sheet, so some of these may be counted twice". `parts`: the two drawings may as well be two
    parts of the floor, which nothing proves."""
    from lib.plan_floor_order import nth, words
    if parts:
        of = f"the {nth(floors[0])}" if len(floors) == 1 else words(floors) or "the floor"
        return f"{of} {'is' if len(floors) < 2 else 'are'} in two drawings on {on}, and it is not proven that they show different parts, so some of these may be counted twice"
    of = f"the {nth(floors[0])}" if len(floors) == 1 else words(floors) or "the floor"
    return f"part of {of} is drawn twice on {on}, so some of these may be counted twice"


def sheet_name(page: Dict[str, Any]) -> str:
    return str(page.get("sheet_number") or "").strip() or f"{page.get('file_name')} p{page.get('page_number')}"


def sheet_failed(failures: List[dict], page: Dict[str, Any], step: str, e: BaseException, fatal: tuple = FATAL) -> str:
    """Record one sheet's failed step and return the reason to show for it (`e.plain` when the error carries its own in plain
    words). Raises again what is not this sheet's fault."""
    if isinstance(e, fatal):
        raise e
    why = f"{sheet_name(page)}: {getattr(e, 'plain', None) or WHAT[step]}"
    log.warning("%s (%s: %s)", why, type(e).__name__, str(e)[:200], exc_info=e)
    failures.append({"sheet": page.get("sheet_number"), "file_name": page.get("file_name"),
                     "page_number": page.get("page_number"), "step": step, "why": why,
                     "error": type(e).__name__})
    return why
