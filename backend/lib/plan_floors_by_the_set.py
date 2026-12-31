"""THE NUMBER OF A FLOOR THE SET GIVES A NAME ("GROUND FLOOR", "LEVEL 2"). Pure: the pages of a set in, the same pages out, a title
the SET itself numbers written with that number. A SET is one drawing track: the filed set proves nothing of the post-CO set.

One title alone cannot number them, and lib.plan_floor_phrase says so: GROUND may stand under a 1ST FLOOR, and LEVEL 1 may be the
cellar. The sheets of the whole set can, by a closed list of proofs; short of one of them the title stays as printed, and the sheet is
named as one whose floor is not placed. A wrong floor is worse than none. That a set counts in levels and in nothing else is no
proof: its LEVEL 1 may be the cellar.

  LEVEL n is the nth floor     - a title of the set prints both and they agree ("LEVEL 02 - SECOND FLOOR PLAN"). In a set with a
                                 mezzanine this holds from the lowest to the highest such title and no further, and a floor over
                                 the 12th needs such a title at or over it (a 13th may be left out); or
                               - no sheet of the set names a floor any other way, and one of these:
                                   a title ties LEVEL 1 to the street ("LEVEL 1 - GROUND FLOOR PLAN")
                                   one drafter's sheets have a plan of the cellar and, apart from it, one of LEVEL 1
                                   there is no LEVEL 1, and LEVEL 2 follows the GROUND floor with no sheet number missing between
  GROUND is the 1st floor      - a title of the set prints both ("GROUND FLOOR (1ST FLOOR) PLAN"); or
                               - a 2nd floor follows it with no sheet number missing between, and nothing in the set is a 1st floor
                                 by any name: not 1ST, not LEVEL 1, not a street, main, garden or parlor floor
  and none of it               - when a title of the set prints two that do not agree, or says of a level that it is the cellar, a
                                 mezzanine or, when it is not LEVEL 1, the ground floor

LOWER LEVEL, UPPER LEVEL, MAIN, GARDEN, PARLOR and STREET are never numbered: each is as often a floor of its own.
"""
from __future__ import annotations

import re
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple

from lib import plan_floor_phrase as PHRASE
from lib.plan_text import one_trade
from lib.plan_title_floors import floors_read, readable

GROUND = "ground floor"
#: where a page keeps the title its sheet prints, when the set gave it another
PRINTED = "title_printed"
_LEVEL = re.compile(r"level (\d+)(?:-(\d+))?$")
#: names beside GROUND that say nothing of the 1st floor
_ELSEWHERE = re.compile(r"(?:.* )?roof(?: terrace)?$|attic$|lower level$")
_MAY_BE = re.compile(r"\b(?:GROUND|GRADE|LEVELS?|LVLS?|L\.?\s?-?\s?\d)", re.I)
_A_FIRST = re.compile(r"\b(?:0?1\s*ST|FIRST|ONE)\b|\b(?:LEVELS?|LVLS?|L|FLOORS?|FLR?S?)\.?\s*-?\s*0?1\b", re.I)
_GROUND = re.compile(r"\bGROUND(?:\s+(?:FLOOR|FLR|FL|LEVEL|LVL)\b\.?)?", re.I)
_ONE_LEVEL = re.compile(r"\b(?:LEVEL|LVL|L)\.?\s?-?\s?0?(\d{1,2})\b(?:\s+(?:FLOOR|FLR|FL)\b\.?)?", re.I)
_A_LEVEL = re.compile(r"\b(?:LEVELS?|LVLS?)\b\.?\s*-?\s*0?\d|\bL\.?-?\d", re.I)
_LEVELS = re.compile(r"\b(?:LEVELS?|LVLS?)\b\.?", re.I)
#: a level under the street, or between two floors: LEVEL n beside one of these is no floor counted from the street
_UNDER = re.compile(r"\b(?:SUB\W?)?(?:CELLAR|BASEMENT)S?\b|\bLOWER\b|\bUNDERGROUND\b", re.I)
_HALF = re.compile(r"\bMEZZ|\bMEZ\b|\bINTERMEDIATE\b|\bINTERSTITIAL\b|\bENTRESOL\b|\bLOFTS?\b|\bSPLIT\b", re.I)
_A_PLAN = re.compile(r"\b(?:PLANS?|RCP|FRAMING|LAYOUT)\b", re.I)
_SHEET = re.compile(r"\s*([A-Z]+)\s*-?\s*(\d+)(?:\.(\d+))?\s*$", re.I)
#: a floor over this one may be counted past a 13th that is left out
_NO_13 = 12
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


def _place(p: dict) -> Tuple[Any, str, Tuple[int, int]]:
    """(whose sheet it is, its place among them): the file and the letters of its number, and the number."""
    m = _SHEET.match(one_trade(p.get("sheet_number")))
    return (p.get("file_id"), m.group(1).upper() if m else "", (int(m.group(2)), int(m.group(3) or 0)) if m else (0, 0))


def _next(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
    return a == b or (a[0] == b[0] and b[1] == a[1] + 1) or (b[0] == a[0] + 1 and a[1] == b[1] == 0)


def _follows(rows: Sequence[Tuple[dict, str, "PHRASE.Read"]], low, high) -> bool:
    """A sheet `high` is true of comes after one `low` is true of, in one drafter's run of numbers with none missing between them, and every
    sheet between has a title that is read."""
    by: Dict[Any, List[tuple]] = {}
    for p, t, r in rows:
        f, letters, at = _place(p)
        if letters:
            by.setdefault((f, letters), []).append((at, t, r))
    for run in by.values():
        run.sort(key=lambda x: x[0])
        start = None
        for i, (at, t, r) in enumerate(run):
            if i and not _next(run[i - 1][0], at) or not t.strip() or r.numbers is None:
                start = None
            if low(r):
                start = i
            elif start is not None and high(r):
                return True
    return False


def facts(pages: Sequence[dict]) -> Dict[str, Any]:
    """{"levels": (lowest, highest) n for which LEVEL n is proven to be the nth floor in this set, or None, "ground": is GROUND its 1st floor}."""
    from lib.plan_sheet_roles import title_levels
    read: Dict[str, Any] = {}
    rows = []
    for p in pages:
        t = str(p.get("sheet_title") or "")
        read[t] = read.get(t) or floors_read(t)
        rows.append((p, t, read[t]))
    said = list(read.items())
    names = {n for _t, r in said for n in r.names}
    levels = {k for n in names for k in _numbers_of(n)}
    floors = {k for _t, r in said for k in r.numbers or ()}
    others = {n for n in names if not _LEVEL.match(n)}
    unread = [t for t, r in said if r.numbers is None]
    clash = any("do not agree" in (r.why or "") for _t, r in said)
    pairs = [(r, _pairs(t, r)) for t, r in said]
    half = any(_HALF.search(t) for t, _r in said)
    street = {"ground floor", "street floor"}
    beside = [(set().union(*map(_numbers_of, r.names)), t, r) for t, r in said if any(_LEVEL.match(n) for n in r.names)]
    # a level the set itself says is no floor counted from the street
    wrong = clash or any(_UNDER.search(t) or _HALF.search(t) or (street & set(r.names) and n != {1}) for n, t, r in beside) \
        or any(_UNDER.search(t) and _A_LEVEL.search(t) for t, _r in said)
    both = [k for r, p in pairs if p[0] for k in r.numbers]
    tied = any(n == {1} and len(r.names) == 2 and street & set(r.names) for n, _t, r in beside)
    names_of_ties = {x for n, _t, r in beside for x in r.names if x in street} if tied else set()
    only = not floors and not unread and not half and all(_ELSEWHERE.match(n) or n in names_of_ties or (n == GROUND and 1 not in levels) for n in others)
    is_ground = lambda r: r.names == (GROUND,)
    level: Optional[Tuple[int, int]] = None
    over = False
    if not wrong and both:
        level = (min(both), max(both)) if half else (1, max(max(both), _NO_13))
    elif not wrong and only and levels:
        under: FrozenSet = frozenset(_place(p)[:2] for p, t, r in rows if r.numbers == () and not r.names and title_levels(t) == ["cellar"] and _A_PLAN.search(t))
        first = {_place(p)[:2] for p, t, r in rows if r.names == ("level 1",) and _A_PLAN.search(t)}
        over = 1 not in levels and _follows(rows, is_ground, lambda r: any(_numbers_of(n)[:1] == (2,) for n in r.names))
        one_word = len({m.group(0).upper() for t, _r in said for m in re.finditer(r"\b(?:CELLAR|BASEMENT)", t, re.I)}) == 1 and "lower level" not in names
        if tied or over or (one_word and any(w[1] for w in under & first)):
            level = (1, 99)
    one = 1 in floors or 1 in levels or any(_A_FIRST.search(t) for t in unread)
    ground = not clash and (any(p[1] for _r, p in pairs) or over or (
        not one and 2 in floors and all(n == GROUND or _ELSEWHERE.match(n) for n in others)
        and _follows(rows, is_ground, lambda r: (r.numbers or ())[:1] == (2,))))
    return {"levels": level, "ground": ground}


def _written(title: str, know: Dict[str, Any]) -> Optional[str]:
    """The title with its floor's number, or None: read back, it must say that number and nothing else."""
    said = floors_read(title)
    if said.numbers != () or len(said.names) != 1:
        return None
    name = said.names[0]
    if name == GROUND and know["ground"]:
        want, new = (1,), _GROUND.sub("1ST FLOOR", title, count=1)
    elif _LEVEL.match(name) and know["levels"]:
        want = _numbers_of(name)
        if not know["levels"][0] <= want[0] <= want[-1] <= know["levels"][1]:
            return None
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


def _key(p: dict) -> str:
    return str(p.get("page_id") or p.get("_id") or "")


def _know(pages: Sequence[dict]) -> Dict[str, Any]:
    """What the titles of ONE drawing set prove (`facts`), nothing when they print no such name."""
    if not any(_MAY_BE.search(str(p.get("sheet_title") or "")) for p in pages):
        return {"levels": None, "ground": False}
    know = facts(pages)
    if know["ground"]:                                  # a sheet with no title may be the 1st floor's
        bare = {p.get("file_id") for p in pages if not str(p.get("sheet_title") or "").strip()}
        know["ground"] = not any(p.get("file_id") in bare and GROUND in floors_read(p.get("sheet_title")).names for p in pages)
    return know


def _one(p: dict, know: Dict[str, Any]) -> dict:
    new = _written(str(p.get("sheet_title") or ""), know) if any(know.values()) else None
    return p if new is None else dict(p, sheet_title=new, **{PRINTED: p.get("sheet_title")})


def _as_the_sheet_prints(p: dict) -> dict:
    return {**{k: v for k, v in p.items() if k != PRINTED}, "sheet_title": p[PRINTED]} if PRINTED in p else p


def _names(title: Any) -> set:
    t = str(title or "")
    return {"level" if _LEVEL.match(n) else n for n in floors_read(t).names if n == GROUND or _LEVEL.match(n)} if _MAY_BE.search(t) else set()


def lent(pages: Sequence[dict], own: Sequence[dict]) -> List[dict]:
    """Sheets of another drawing set, with their floors named as the set they are laid beside names its own. `own`: that set's own sheets.

    What the one set proves of LEVEL 1 is not said of the other's. So a sheet that prints LEVEL 2, laid beside a set whose LEVEL 2 is not shown to be a
    numbered floor, is LEVEL 2 there too: the two are put together by the name both print, and never by a number one of them only has. Beside a
    set that proves its own levels it gets their numbers, and beside one that prints no such name it keeps what its own set proves."""
    printed = [_as_the_sheet_prints(p) for p in own]
    know = _know(printed)
    unproven = {n for p in printed for n in _names(_one(p, know).get("sheet_title"))}
    out = []
    for p in pages:
        bare = _as_the_sheet_prints(p)
        here = _one(bare, know)
        out.append(here if here is not bare else bare if _names(bare.get("sheet_title")) & unproven else p)
    return out


def numbered(tracks: Sequence[Tuple[str, List[dict]]]) -> List[Tuple[str, List[dict]]]:
    """[(drawing track, its pages)] with the titles each set numbers written so, the printed one kept beside it (PRINTED); every other page is
    the same object. Each set proves its own floors and no other's: a post-CO set of LEVEL 1 and LEVEL 2 may count its cellar, whatever
    the filed set prints. A sheet of an earlier track that a later one is read with is no proof there (`lent`)."""
    out: List[Tuple[str, List[dict]]] = []
    theirs: Dict[str, dict] = {}
    for t, ps in tracks:
        own = [p for p in ps if _key(p) not in theirs]
        know = _know(own)
        got = {id(p): _one(p, know) for p in own}
        others = [p for p in ps if id(p) not in got]
        got.update({id(p): q for p, q in zip(others, lent([theirs[_key(p)] for p in others], own))} if others else {})
        out.append((t, [got[id(p)] for p in ps]))
        for p in own:
            if _key(p):
                theirs[_key(p)] = got[id(p)]
    return out


def spelled_for(tracks: Sequence[Tuple[str, List[dict]]]) -> Dict[str, List[dict]]:
    """{track: every page of the job, each once, its floors named as this track names them}: its own as they are, another set's as `lent`."""
    out, seen = {}, set()
    for t, ps in tracks:
        own = [p for p in ps if _key(p) not in seen]
        mine = {_key(p) for p in ps}
        others = {_key(p): p for t2, qs in tracks if t2 != t for p in qs if _key(p) not in mine}
        out[t] = list(ps) + lent(list(others.values()), own)
        seen |= {_key(p) for p in own}
    return out
