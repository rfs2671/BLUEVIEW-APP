"""WHICH FLOORS A SHEET'S TITLE NAMES, for the sleeve drawing. The words are read by the one title parser (lib.plan_title_floors) and by nothing else: this
module only puts a floor's ordinary other names (GROUND FLOOR, LOBBY, PENTHOUSE, LEVEL B1, TWENTIETH FLOOR, LEVEL 3 THRU LEVEL 15) into a form that parser
reads, and gives the floor back under its own name. Every other word of the title is judged by the parser as before: one word it does not know, and the title
names no floor.

A ground floor keeps its name. It is not made the 1st floor here: some sets have a GROUND FLOOR and a 1ST FLOOR.

Pure: a title in, floor keys out."""
from __future__ import annotations

import functools
import re
from typing import Any, List, Optional, Sequence, Tuple

from lib import plan_clash_holes as H
from lib import plan_sheet_kind as K
from lib.plan_text import SHEET_LEAD

_TENS = {"TWENTIETH": 20, "THIRTIETH": 30, "FORTIETH": 40, "FIFTIETH": 50, "SIXTEENTH": 16, "SEVENTEENTH": 17, "EIGHTEENTH": 18, "NINETEENTH": 19}
_TEN = {"TWENTY": 20, "THIRTY": 30, "FORTY": 40, "FIFTY": 50}
_ONE = {"FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4, "FIFTH": 5, "SIXTH": 6, "SEVENTH": 7, "EIGHTH": 8, "NINTH": 9}
#: a level's own names -> its key. Each is one whole name, with FLOOR or LEVEL behind it where that is how it is written
_OWN = ((r"GROUND (?:FLOOR|LEVEL|FLR|FL)", "ground"), (r"(?:MAIN|ENTRY|STREET) (?:FLOOR|LEVEL)", "main_floor"), (r"LOBBY(?: (?:FLOOR|LEVEL))?", "lobby"), (r"CONCOURSE(?: (?:FLOOR|LEVEL))?", "concourse"),
        (r"LOWER LEVEL", "lower_level"), (r"SUB-?BASEMENT(?: (?:FLOOR|LEVEL))?", "sub_basement"), (r"PENTHOUSE(?: (?:FLOOR|LEVEL))?(?! ROOF)", "penthouse"), (r"PH (?:FLOOR|LEVEL)", "penthouse"),
        (r"ATTIC(?: (?:FLOOR|LEVEL))?", "attic"), (r"UPPER ROOF", "upper_roof"), (r"MAIN ROOF", "roof"))
_BASEMENT = re.compile(r"\bLEVEL B-?([1-9])\b|\bB-?([1-9]) LEVEL\b")
_LEVELS = re.compile(r"\bLEVELS? (\d{1,2})\s*(-|TO|THRU|THROUGH|&|AND)\s*(?:LEVEL )?(\d{1,2})\b")
_ITEM, _SEP = r"\d{1,2}(?:ST|ND|RD|TH)?", r"\s*(?:,\s*(?:AND|&)|,|-|&|\b(?:TO|THRU|THROUGH|AND)\b)\s*"
_END = r"(?![\d/\"'.])"
#: LEVELS 3, 4 AND 5 / FLOORS 3-6: the word before the numbers, which a plain title writes behind them
_RUN = re.compile(rf"\b(LEVEL|FLOOR|FLR|FL)S\b\.? ({_ITEM}(?:{_SEP}{_ITEM})+)\b{_END}")
_ORDINALS = r"\d{1,2}(?:ST|ND|RD|TH)(?:" + _SEP + r"\d{1,2}(?:ST|ND|RD|TH))*"
#: 3RD TO 6TH FL
_SHORT = re.compile(rf"\b({_ORDINALS}) (?:FLRS?|FLS?)\b\.?")
#: TYPICAL FLOOR PLUMBING PLAN (3RD-6TH): the bracket says which floors the typical one is
_TYPICAL = re.compile(rf"\bTYP(?:ICAL|\.)? (?:FLOOR|LEVEL)S?\b(.*?)\s*\((?:(LEVEL|FLOOR)S? )?({_ITEM}(?:{_SEP}{_ITEM})*)(?: (FLOOR|LEVEL|FLR|FL)S?\.?)?\)")
#: where a floor stands among the others, for the names plan_clash_holes does not order
RANKS = {"subbasement": -5.0, "sub_basement": -5.0, "lower_level": -1.0, "concourse": -0.5, "main_floor": 0.4, "lobby": 0.5, "penthouse": 901.0}
_SAID = {"ground": "ground floor", "main_floor": "main floor", "lobby": "lobby level", "concourse": "concourse level"}
#: the names of the floor at the street: with one of them and no 1st floor, the next number up is the 2nd
STREET = ("ground", "main_floor", "lobby")


def _plain(title: Any) -> str:
    t = re.sub(r"[\u2013\u2014\u2212]", "-", str(title or "").upper())
    t = re.sub(r"\b(" + "|".join(_TEN) + r")[- ](" + "|".join(_ONE) + r")\b", lambda m: _nth(_TEN[m.group(1)] + _ONE[m.group(2)]), t)
    t = re.sub(r"\b(" + "|".join(_TENS) + r")\b", lambda m: _nth(_TENS[m.group(1)]), t)
    return re.sub(r"\s+", " ", t).strip()


def _nth(n: int) -> str:
    return f"{n}" + ("TH" if 10 <= n % 100 <= 20 else {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH"))


def _in_order(t: str) -> Optional[Tuple[str, bool]]:
    """(the title with its run of floors written as the one parser reads it, whether it speaks of LEVELS): 3RD, 4TH & 5TH FLOOR SANITARY PLAN. None when it has
    no such run. Every other word stays, and is judged by the parser."""
    def run(words):
        out = re.sub(r"\s*(?:,\s*(?:AND|&)|&|\bAND\b)\s*", " & ", words)
        out = re.sub(r"\s*(?:-|\b(?:TO|THRU|THROUGH)\b)\s*", " THRU ", re.sub(r"\s*,\s*", ", ", out))
        return re.sub(r"\d{1,2}(?:ST|ND|RD|TH)?", lambda m: _nth(int(re.match(r"\d+", m.group(0)).group(0))), out)
    m = _TYPICAL.search(t)
    if m:
        return t[:m.start()] + f"{run(m.group(3))} FLOOR{m.group(1)}" + t[m.end():], "LEVEL" in (m.group(2), m.group(4))
    m = _RUN.search(t)
    if m:
        return t[:m.start()] + f"{run(m.group(2))} FLOOR" + t[m.end():], m.group(1) == "LEVEL"
    m = _SHORT.search(t)
    return (t[:m.start()] + f"{run(m.group(1))} FLOOR" + t[m.end():], False) if m else None


@functools.lru_cache(maxsize=4096)
def _keys(title: str) -> Tuple[str, ...]:
    got = K.floor_keys(title)
    if got:
        return tuple(got)
    t = _plain(title)
    got = K.floor_keys(t)
    if got:
        return tuple(got)
    put = _in_order(t)
    if put:
        run = K.floor_keys(put[0])
        return tuple(f"level_{k}" if put[1] else k for k in run) if run and all(k.isdigit() for k in run) else ()
    # a run of levels: read as the same run of floors, which the parser knows, and named levels again
    m = _LEVELS.search(t)
    if m:
        a, how, b = int(m.group(1)), m.group(2), int(m.group(3))
        run = K.floor_keys(t[:m.start()] + f"{_nth(a)} {'&' if how in ('&', 'AND') else 'THRU'} {_nth(b)} FLOOR" + t[m.end():])
        return tuple(f"level_{k}" for k in run) if run and all(k.isdigit() for k in run) else ()
    m = _BASEMENT.search(t)
    if m:
        return (f"b{m.group(1) or m.group(2)}",) if K.floor_keys(t[:m.start()] + "CELLAR" + t[m.end():]) == ["cellar"] else ()
    for words, key in _OWN:
        m = re.search(r"\b" + words + r"\b", t)
        # in the place of one level's name stands one the parser knows: then every other word is judged by it. A title that names a second floor names no one of them
        if m and K.floor_keys(t[:m.start()] + "CELLAR" + t[m.end():]) == ["cellar"]:
            return (key,)
    return ()


def floor_keys(title: Any) -> List[str]:
    """The floors a title names, as the sleeve drawing keys them: "5", "roof", "level_3", "ground", "b1"; [] when it names none that can be read."""
    return list(_keys(str(title or "")))


def in_known_words(title: Any) -> Optional[str]:
    """The title with a floor's own name (GROUND FLOOR) replaced by a level's name the one parser knows, so that every other rule of a title can be asked of it;
    None when it has no such name or names more than one floor."""
    t = _plain(title)
    for words, _key in _OWN:
        m = re.search(r"\b" + words + r"\b", t)
        if m and K.floor_keys(t[:m.start()] + "CELLAR" + t[m.end():]) == ["cellar"]:
            return t[:m.start()] + "CELLAR" + t[m.end():]
    return None


def rank(f: Any) -> Optional[float]:
    m = re.fullmatch(r"b([1-9])", str(f))
    return -1.0 - int(m.group(1)) / 10 if m else RANKS.get(str(f))


def said(f: Any) -> str:
    """How a floor is written: 3rd floor, level 3, ground floor, level B1, roof."""
    f = str(f)
    return _SAID.get(f) or (f"level {f.upper()}" if re.fullmatch(r"b[1-9]", f) else H.ordinal(f))


#: the refusal of a sheet for its title as lib.plan_sheet_kind.not_plain_floor words it
_REFUSED = re.compile(r"(?:" + SHEET_LEAD + r"[A-Z]{1,3}-?\d+(?:\.\d+)?: )?the title of (?:an unnumbered sheet|\S+) \((['\"])((?:(?!\1\)).)*)\1\) does not say plainly which floor it is \(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)")


def title_refused(why: Any) -> str:
    """What was said of a sheet, with the refusal for its title said for somebody who builds: with the title as it is printed, and nothing else of it changed."""
    return _REFUSED.sub(lambda m: f"the app could not tell from its title, \"{m.group(2)}\", which floor it shows", str(why or ""))


def first_number(with_plan: Sequence[str], named: Sequence[str], numbers: Sequence[int], low_floor: bool) -> int:
    """The number a set's floors are counted from: 1 when a floor lies under the first numbered one, 2 when that floor is the one at the street and no sheet
    names a 1st; else the lowest number there is."""
    if not low_floor:
        return min(numbers)
    street = any(f in STREET for f in with_plan)
    return 2 if street and not {"1", "level_1"} & (set(with_plan) | set(named)) else 1


__all__ = ["floor_keys", "in_known_words", "rank", "said", "first_number", "title_refused", "RANKS", "STREET"]
