"""A PRINTED NAME THAT IS NO ROOM'S, over a square-foot figure (lib.plan_areas):

  ROOF, MAIN ROOF         the roof itself. Its area is listed and never added to the rooms'. "ROOF DECK", "ROOF TERRACE" are places of
                          their own and stay
  SECTION 1208.3 ROOMS    a section of the code: the figure is what the code asks for. Only when the print says so ("SECTION", "BC", a section
                          sign): "BEDROOM 301.2" and "OFFICE 101.1" are rooms with a number, and with a room's name at it no number is a section
  ROOM                    a room, but which one is not said ("LAUNDRY" over it was not taken for a part of the name): asked, never guessed

Closed lists: a name with any other word in it is left as it was read."""
from __future__ import annotations

import re
from typing import Any, List, Optional, Sequence, Tuple

#: what may stand beside ROOF and still say only which roof
_WHICH_ROOF = frozenset("ROOF ROOFS MAIN UPPER LOWER HIGH LOW FLAT NEW EXISTING EXIST PROPOSED AREA THE OF OVER OPEN".split())
#: a section's number with the code's sign on it: "BC1004.1.2", "\u00a71208.3"; and the city's housing code, "27-2004"
_SECTION = re.compile(r"(?:BC|MC|FC|PC|MDL|HMC|ZR|IBC)\d{2,4}(?:\.\d{1,2})+(?:\([A-Z0-9]\))*|(?:27|28)-\d{3,4}|\u00a7\S*")
#: the words that say that the number after them is one: "SECTION 1208.3", "BC 1208.1", "TABLE 1004.1.2"
_CODE = re.compile(r"\b(?:SECTIONS?|SECT?\.?|CODE|CHAPTER|ARTICLE|TABLE|BC|MC|FC|PC|MDL|HMC|ZR|IBC)\s*\u00a7?\s*(?:\d|$)")
#: a number with a dot in it and nothing that says what it is
_DOTTED = re.compile(r"\d{1,4}(?:\.\d{1,2})+")
#: words that name no one room
_ANY_ROOM = frozenset("ROOM RM ROOMS AREA AREAS SPACE SPACES FLOOR UNIT APARTMENT".split())
_ONLY = frozenset(("ROOM", "RM"))


def _words(name: Any) -> List[str]:
    return [w for w in (w.strip("(),:;.#\"") for w in str(name or "").upper().split()) if w]


def no_room(name: Any) -> Optional[str]:
    """What the name says instead of a room ("the roof", "a section of the code"), or None."""
    ws = _words(name)
    if ws and {"ROOF", "ROOFS"} & set(ws) and all(w in _WHICH_ROOF for w in ws):
        return "the roof"
    if _codes(ws) and not _rooms(ws):
        return "a section of the code"
    return None


def _codes(ws: Sequence[str]) -> bool:
    return any(_SECTION.fullmatch(w) for w in ws) or bool(_CODE.search(" ".join(ws)))


def _rooms(ws: Sequence[str]) -> bool:
    """whether a word of it is the name of a room, not only "room" """
    from lib.plan_areas import _NAME_ROOM_WORDS
    return bool({p for w in ws for p in re.split(r"[/&\-]", w)} & (_NAME_ROOM_WORDS - _ANY_ROOM))


def _unclear(name: Any) -> str:
    """What cannot be told from the print: a room with a number, or a section of the code. "" when it can."""
    ws = _words(name)
    numbers = [w for w in ws if _DOTTED.fullmatch(w)]
    if _codes(ws):
        said = [w for w in ws if not re.fullmatch(r"(?:27|28)-\d{3,4}", w)]                                  # ("STUDIO 27-201" says no code)
        return "which names a room and a section of the code" if _rooms(ws) and _codes(said) else ""
    if numbers and not _rooms(ws) and (any(w.count(".") > 1 for w in numbers) or set(ws) & {"ROOMS", "AREA", "AREAS"} and set(ws) - set(numbers) <= _ANY_ROOM):
        return "whose number may be a section of the code"
    return ""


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
        elif _unclear(p.name):
            p.unread = f"a figure of {p.value:g} SF under \"{p.name.strip()}\", {_unclear(p.name)}"
            ask.append(p)
        elif _words(p.name) and set(_words(p.name)) <= _ONLY:
            p.unread = f"a figure of {p.value:g} SF whose label says only \"{p.name.strip()}\", not which room it is"
            ask.append(p)
        else:
            keep.append(p)
    return keep, ask, out


__all__ = ["no_room", "why", "settle"]
