"""THE NUMBER OF A FLOOR THE SET GIVES A NAME ("GROUND FLOOR", "LEVEL 2"). Pure: the pages of a set in, the same pages out, a title
the SET itself numbers written with that number.

One title alone cannot number them, and lib.plan_floor_phrase says so: GROUND may stand under a 1ST FLOOR, and LEVEL 1 may be the
cellar. The titles of the whole set can, by a closed list of facts; short of one of them the title stays as printed, and the sheet is
named as one whose floor is not placed. A wrong floor is worse than none.

  LEVEL n is the nth floor     - no sheet of the set names a floor any other way (no 2ND FLOOR, no GROUND under LEVEL 1): it is the
                                 only numbering there is; or
                               - a title of the set prints both, and they agree ("LEVEL 02 - SECOND FLOOR PLAN"),
                               and no title of the set prints two that do not agree
  GROUND is the 1st floor      - a title of the set prints both ("GROUND FLOOR (1ST FLOOR) PLAN"); or
                               - the set has a 2nd floor, and nothing in it is a 1st floor by any name: not 1ST, not LEVEL 1, not a
                                 street, main, garden or parlor floor, and no title of a sheet beside it is missing or unreadable

LOWER LEVEL, UPPER LEVEL, MAIN, GARDEN, PARLOR and STREET are never numbered: each is as often a floor of its own.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_floor_phrase as PHRASE
from lib.plan_title_floors import floors_read, readable

GROUND = "ground floor"
_LEVEL = re.compile(r"level (\d+)(?:-(\d+))?$")
#: names beside GROUND that say nothing of the 1st floor
_ELSEWHERE = re.compile(r"(?:.* )?roof(?: terrace)?$|attic$|lower level$")
_MAY_BE = re.compile(r"\b(?:GROUND|GRADE|LEVELS?|LVLS?|L\.?\s?-?\s?\d)", re.I)
_A_FIRST = re.compile(r"\b(?:0?1\s*ST|FIRST|ONE)\b|\b(?:LEVELS?|LVLS?|L|FLOORS?|FLR?S?)\.?\s*-?\s*0?1\b", re.I)
_GROUND = re.compile(r"\bGROUND(?:\s+(?:FLOOR|FLR|FL|LEVEL|LVL)\b\.?)?", re.I)
_ONE_LEVEL = re.compile(r"\b(?:LEVEL|LVL|L)\.?\s?-?\s?0?(\d{1,2})\b(?:\s+(?:FLOOR|FLR|FL)\b\.?)?", re.I)
_LEVELS = re.compile(r"\b(?:LEVELS?|LVLS?)\b\.?", re.I)
_FLOOR_BEHIND = re.compile(r"(\d)\s+(?:FLOORS?|FLRS?|FLS?)\b\.?", re.I)


def _numbers_of(name: str) -> Tuple[int, ...]:
    m = _LEVEL.match(name)
    return () if not m else tuple(range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1))


def _pairs(title: str, said: "PHRASE.Read") -> Tuple[bool, bool]:
    """(the title prints LEVEL n beside a floor's number and they agree, GROUND beside the 1st floor)."""
    if not said.numbers or said.names:
        return False, False
    t = readable(title)
    return bool(re.search(r"\b(?:LEVELS?|LVLS?)\b\.?\s*0?\d", t, re.I) and re.search(r"\b(?:FLOOR|FLR|FL)\b", t, re.I)
                and floors_read(_LEVELS.sub("LEVEL", re.sub(r"\S+\s+(?:FLOOR|FLR|FL)\b", " ", t, flags=re.I))).names), \
        said.numbers == (1,) and bool(_GROUND.search(t))


def facts(titles: Sequence[Any]) -> Dict[str, bool]:
    """{"level": is LEVEL n the nth floor in this set, "ground": is GROUND its 1st floor}."""
    said = [(str(t or ""), floors_read(t)) for t in dict.fromkeys(titles)]
    names = {n for _t, r in said for n in r.names}
    levels = {k for n in names for k in _numbers_of(n)}
    floors = {k for _t, r in said for k in r.numbers or ()}
    others = {n for n in names if not _LEVEL.match(n)}
    unread = [t for t, r in said if r.numbers is None]
    clash = any("do not agree" in (r.why or "") for _t, r in said)
    pairs = [_pairs(t, r) for t, r in said]
    level = not clash and bool(levels) and (any(p[0] for p in pairs) or (
        not floors and not unread and all(_ELSEWHERE.match(n) or (n == GROUND and 1 not in levels) for n in others)))
    one = 1 in floors or 1 in levels or any(_A_FIRST.search(t) for t in unread)
    ground = not clash and (any(p[1] for p in pairs) or (
        not one and (2 in floors or (level and 2 in levels)) and all(n == GROUND or _ELSEWHERE.match(n) for n in others)))
    return {"level": level, "ground": ground}


def _written(title: str, know: Dict[str, bool]) -> Optional[str]:
    """The title with its floor's number, or None: read back, it must say that number and nothing else."""
    said = floors_read(title)
    if said.numbers != () or len(said.names) != 1:
        return None
    name = said.names[0]
    if name == GROUND and know["ground"]:
        want, new = (1,), _GROUND.sub("1ST FLOOR", title, count=1)
    elif _LEVEL.match(name) and know["level"]:
        want = _numbers_of(name)
        new = _ONE_LEVEL.sub(lambda m: f"{PHRASE.nth(int(m.group(1)))} FLOOR", title, count=1) if len(want) == 1 else \
            _LEVELS.sub("FLOORS", _FLOOR_BEHIND.sub(r"\1", title), count=1)
    else:
        return None
    from lib.plan_sheet_roles import title_levels
    got = floors_read(new)
    if got.numbers is None or got.names or got.drop or not got.numbers or (got.numbers[0], got.numbers[-1]) != (want[0], want[-1]) \
            or list(title_levels(new)) != [str(n) for n in got.numbers]:
        return None
    return new


def numbered(tracks: Sequence[Tuple[str, List[dict]]]) -> List[Tuple[str, List[dict]]]:
    """[(drawing track, its pages)] with the titles this set numbers written so; every other page is the same object."""
    pages = [p for _t, ps in tracks for p in ps]
    if not any(_MAY_BE.search(str(p.get("sheet_title") or "")) for p in pages):
        return list(tracks)
    know = facts([p.get("sheet_title") for p in pages])
    if know["ground"]:                                  # a sheet with no title may be the 1st floor's
        bare = {p.get("file_id") for p in pages if not str(p.get("sheet_title") or "").strip()}
        know["ground"] = not any(p.get("file_id") in bare and GROUND in floors_read(p.get("sheet_title")).names for p in pages)
    if not any(know.values()):
        return list(tracks)

    def one(p: dict) -> dict:
        new = _written(str(p.get("sheet_title") or ""), know)
        return p if new is None else dict(p, sheet_title=new)
    return [(t, [one(p) for p in ps]) for t, ps in tracks]
