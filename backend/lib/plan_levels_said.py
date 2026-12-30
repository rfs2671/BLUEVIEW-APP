"""A SET THAT COUNTS IN LEVELS IS TOLD IN LEVELS. Pure: a result of the clash check in, the same result with LEVEL n where the check said floor n.

The check compares two sheets that both print LEVEL 2: they mean one storey, whichever it is. It counts them as floors to do so
(lib.plan_sheet_kind.one_numbering). Nothing shows that LEVEL 2 is the 2nd floor: LEVEL 1 may be the cellar, and where the set does show it the
titles say the floor already (lib.plan_floors_by_the_set). So on the way out every floor of such a result is a level again: its stored tokens
and keys, and every sentence. Words between double quotes, in brackets and quotes, or all in capitals are a drawing's own and stay."""
from __future__ import annotations

import re
from typing import Any

_KEY = re.compile(r"(?:^|_)floors?$|^read_on$")                      # a bare number under one of these is a floor
_TOKEN = re.compile(r"\bFLOOR(S?)_(?=\d)")
#: "floor 2", "floors 2 to 7", never "on this floor 3 pipes"
_WORD = re.compile(r"(?<!\bthis )(?<!\bthat )(?<!\bone )(?<!\bsame )(?<!\beach )(?<!\bevery )(?<!\bper )\b([Ff])loor(s?|\(s\)) (?=\d)")
#: "2nd floor" is "level 2"; "the 2nd floor" loses its article
_NTH = re.compile(r"\b((?:[Tt]he |a )?)(\d{1,3})(?:st|nd|rd|th) floor(?!s?\w)")
#: a title as the check itself words it: "4TH FLOOR", "4TH-6TH FLOOR"
_TITLE = re.compile(r"\b(\d{1,3})(?:ST|ND|RD|TH)(?:(-)(\d{1,3})(?:ST|ND|RD|TH))? FLOOR\b")
_QUOTED = re.compile(r"\((['\"]).*?\1\)|\"[^\"]*\"")


def _said(t: str) -> str:
    t = _WORD.sub(lambda m: ("L" if m.group(1) == "F" else "l") + f"evel{m.group(2)} ", t)
    t = _NTH.sub(lambda m: ("Level " if m.group(1) == "The " or not m.group(1) and not m.string[:m.start()].strip() else "level ") + m.group(2), t)
    return _TITLE.sub(lambda m: f"LEVEL {m.group(1)}" + (f"-{m.group(3)}" if m.group(2) else ""), t)


def text(key: Any, v: str) -> str:
    """One text of the result, kept under `key`."""
    if v.isdigit():
        return f"level_{v}" if isinstance(key, str) and _KEY.search(key) else v
    v = _TOKEN.sub(r"LEVEL\1_", v)
    if v.isupper() or "loor" not in v and " FLOOR" not in v:
        return v
    out, at = [], 0
    for m in _QUOTED.finditer(v):
        out += [_said(v[at:m.start()]), m.group(0)]
        at = m.end()
    return "".join(out) + _said(v[at:])
