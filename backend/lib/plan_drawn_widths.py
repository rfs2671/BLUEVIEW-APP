"""THE SIZE OF A DOOR IN WORDS, on every line that lists a door without a type.

    told(item)        the reason of one stored line of doors with no tag, with the width each is DRAWN
    printed(doors)    "36 x 84 in (3)": the full sizes printed at the doors of one line

A door nothing names was listed with its place and the reason, and the width it is drawn was kept beside the line
("sizes", lib.plan_plan_tags._sizes) and never said: a person sent to look for it had no size to look for. The words are
made from what is stored, so a reading made before this says them too.

The width is the length of the leaf or the panel on the drawing: it is never a size to order, never a type, and no count
rests on it. An elevator's door is not listed here (it is no door of the schedule). Pure."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Sequence, Tuple

#: the lines that list drawn doors no tag names
CLASSES = ("untagged", "unread_door")
#: what may be a cabinet's, an appliance's or a window's: a leaf's width said of it would call it a door
NOT_SAID_OF = ("perhaps a door", "perhaps a window", "perhaps a door or a window")
#: so many different widths are said one by one, narrowest first
MOST = 8
_PLACE = re.compile(r" \((?:\d+ )?at the [^()]* of the sheet\)$")


def _one(leaves: float, inches: float, reason: str) -> str:
    w = f'{round(inches)}"'
    if leaves == 2:
        return f"two leaves of {w}"
    if leaves == -1:                                        # a sliding panel, a folding door's, one of two unlike leaves
        return f"{w} wide each leaf or panel"
    if leaves == 0:                                         # (kept for a drawing whose leaves are not known: how far it reaches)
        return f"{w} wide each leaf or panel" if "end to end" in reason else f"{w} across"
    return f"{w} wide"


def drawn(sizes: Sequence[Sequence[Any]], reason: str = "") -> str:
    """How wide the doors of a line are drawn, `reason` being what the line says of them: '30" wide (2), two leaves of 18" (1)'. "" when nothing was measured."""
    by: Dict[Tuple[float, str], int] = defaultdict(int)
    for leaves, inches, many, *_more in sizes or []:
        # (of a door that slides into a pocket only a part of the leaf is seen: that is no width)
        if inches and inches > 0 and not (leaves == -1 and "pocket" in reason):
            by[(round(inches), _one(leaves, inches, reason))] += int(many)
    if not by:
        return ""
    said = sorted(by.items())
    if sum(by.values()) == 1:
        return said[0][0][1]
    return ", ".join(f"{words} ({k})" for (_w, words), k in said[:MOST]) + (
        f" and {sum(k for _x, k in said[MOST:])} of other widths" if len(said) > MOST else "")


def told(item: Dict[str, Any]) -> str:
    """The line's reason with the drawn widths, before the words that say where on the sheet to look."""
    detail, subject = str(item.get("detail") or ""), str(item.get("subject") or "")
    if item.get("class") not in CLASSES or item.get("counted") or subject in NOT_SAID_OF \
            or re.search(r"drawn about [^;:]*from the drawing", detail):
        return detail
    words = drawn(item.get("sizes") or [], detail)
    if not words:
        return detail
    at = _PLACE.search(detail) or re.search(r" \(\d+ at the [^()]*\)$", detail)
    head, tail = (detail[:at.start()], detail[at.start():]) if at else (detail, "")
    return f"{head.rstrip('.')}; drawn about {words}{tail}"


def printed(doors: Sequence[Dict[str, Any]]) -> str:
    """The full sizes printed at these doors, width by height, with how many print each; "" where none prints its height."""
    by: Dict[Tuple[float, float], int] = defaultdict(int)
    for o in doors:
        if o.get("prints_height") and o.get("width_in") is not None:
            by[(o["width_in"], o["prints_height"])] += 1
    return ", ".join(f"{w:g} x {h:g} in ({k})" for (w, h), k in sorted(by.items()))


def printed_note(doors: Sequence[Dict[str, Any]]) -> str:
    said = printed(doors)
    return f"; Size printed at the door: {said}" if said else ""


__all__: List[str] = ["told", "drawn", "printed", "printed_note"]
