"""A PRINTED NAME THAT IS NO ROOM'S, over a square-foot figure (lib.plan_areas):

  ROOF, MAIN ROOF         the roof itself. Its area is listed and never added to the rooms'. "ROOF DECK", "ROOF TERRACE" are places of
                          their own and stay
  SECTION 1208.3 ROOMS    a section of the code: the figure is what the code asks for
  ROOM                    a room, but which one is not said ("LAUNDRY" over it was not taken for a part of the name): asked, never guessed

Closed lists: a name with any other word in it is left as it was read."""
from __future__ import annotations

import re
from typing import Any, List, Optional, Sequence, Tuple

#: what may stand beside ROOF and still say only which roof
_WHICH_ROOF = frozenset("ROOF ROOFS MAIN UPPER LOWER HIGH LOW FLAT NEW EXISTING EXIST PROPOSED AREA THE OF OVER OPEN".split())
#: "1208.3", "BC1004.1.2", "27-2004": how a section of the code is written; and the words that begin one
_SECTION = re.compile(r"(?:BC|MC|FC|PC|MDL|HMC|ZR|IBC|\u00a7)?\d{2,4}(?:\.\d{1,2}){1,4}(?:\([A-Z0-9]\))*|(?:27|28)-\d{3,4}|\u00a7\S*")
_CODE = re.compile(r"\b(?:SECTION|SEC\.?|CODE|CHAPTER|TABLE|BC|MDL|HMC|ZR|IBC)\s*\u00a7?\s*(?:\d|$)")
_ONLY = frozenset(("ROOM", "RM"))


def _words(name: Any) -> List[str]:
    return [w for w in (w.strip("(),:;.#\"") for w in str(name or "").upper().split()) if w]


def no_room(name: Any) -> Optional[str]:
    """What the name says instead of a room ("the roof", "a section of the code"), or None."""
    ws = _words(name)
    if ws and {"ROOF", "ROOFS"} & set(ws) and all(w in _WHICH_ROOF for w in ws):
        return "the roof"
    if any(_SECTION.fullmatch(w) for w in ws) or _CODE.search(" ".join(ws)):
        return "a section of the code"
    return None


def why(name: Any, value: Any) -> str:
    """The reason a figure under such a name is no room's area, "" for any other name."""
    what = no_room(name)
    return f"{float(value):g} SF is printed under \"{str(name).strip()}\": {what}, which is no room" if what and isinstance(value, (int, float)) else ""


def settle(rooms: Sequence[Any], unread: Sequence[Any], left: Sequence[Any]) -> Tuple[List[Any], List[Any], List[Any]]:
    """(rooms, no name read, left out) of a sheet's figures (lib.plan_areas.PrintedArea), with the names above where they belong."""
    from lib.plan_areas import LEFT_HEADING
    keep, ask, out = [], list(unread), list(left)
    for p in rooms:
        w = why(p.name, p.value)
        if w:
            p.left, p.why = LEFT_HEADING, w
            out.append(p)
        elif _words(p.name) and set(_words(p.name)) <= _ONLY:
            p.unread = f"a figure of {p.value:g} SF whose label says only \"{p.name.strip()}\", not which room it is"
            ask.append(p)
        else:
            keep.append(p)
    return keep, ask, out


__all__ = ["no_room", "why", "settle"]
