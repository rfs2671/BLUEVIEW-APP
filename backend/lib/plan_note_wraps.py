"""A NOTE LETTERED ON SEVERAL LINES, read as the lines it means: 4" STORM RISER / UP & DN names one pipe, and so does 4" S UP TO / ROOF.

A line is carried on by the next one when it cannot end where it does (it stops at "&", at TO, at FROM), when it names a pipe and no way and the next line begins
with a way, or when it says a way and the next line begins with FROM or TO. A line that says only what hangs on the pipe (W/ C.O.) or where more is drawn
(SEE RISER DIAGRAM) says nothing of the pipe's way and is left out; the words of such a line are a closed list, and any other line stays as it is. A line with a
character that was not read is joined to nothing.

Pure: lines in, lines out."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

from lib import plan_sleeve_sizes as Z

_FIGURE = r"(?:\d{1,2}(?:\s*-\s*\d{1,2}/\d{1,2}| \d{1,2}/\d{1,2})?|\d{1,2}/\d{1,2})\s*(?:\"|'')"
#: a line that names a pipe: its size, what it carries, or both, and nothing behind it
_HEAD = re.compile(r"^[-–\s]*(" + _FIGURE + r")?\s*([A-Z&.\s]*)$")
_WAY_FIRST = re.compile(r"^(?:&\s*)?(?:UP|DN|DOWN|RISE|DROP|VTR|(?:FROM|TO)\s+(?:THE\s+)?(?:(?:FLOOR|FLR|FL|LEVEL)\b\.?\s+)?(?:ABOVE|BELOW))\b")
_SAYS_WAY = re.compile(r"\b(?:UP|DN|DOWN|RISE|DROP)\b\.?$")
_PLACE_FIRST = re.compile(r"^(?:FROM|TO)\b")
#: a line that cannot end here
_OPEN = re.compile(r"(?:&|\b(?:TO|FROM|AND))$")
_NEW_PIPE = re.compile(r"^[-–\s]*" + _FIGURE)
#: what a line may say of a pipe that is no way and no size: what is fitted to it, and where more is drawn
_ON_IT = frozenset("A AN THE AND CO CLEANOUT CLEANOUTS VALVE VALVES GATE BALL CHECK SHUTOFF SHUT OFF SOV ACCESS PANEL DOOR CAP CAPPED PLUG INSULATION INSULATED UNION DRIP LEG ASSEMBLY".split())
_SEE = re.compile(r"^\(?\s*(?:SEE|REFER TO)\s+(?:THE\s+)?(?:(?:PLUMBING|RISER|GAS|WATER|SANITARY|STORM|SOIL|WASTE|VENT|DOMESTIC|TYPICAL|STACK)\s+)*(?:DIAGRAMS?|DWGS?\.?|DRAWINGS?|DETAILS?|SCHEDULES?|NOTES?)(?:\s+[A-Z]{0,3}-?\d[\d.\-]*)?\s*\.?\)?$")
_TYPICAL = re.compile(r"^\(?\s*TYP(?:ICAL)?\.?\s*\)?$")


def _aside(t: str) -> bool:
    m = re.match(r"^\(?\s*(?:W/|WITH\b)\s*(.+?)\)?$", t)
    if m:
        ws = re.findall(r"[A-Z]+", re.sub(r"\b([A-Z])\.\s?([A-Z])\b\.?", r"\1\2", m.group(1)))
        return bool(ws) and not re.search(r"\d|\?", m.group(1)) and all(w in _ON_IT for w in ws)
    return bool(_SEE.match(t) or _TYPICAL.match(t))


def names_a_pipe(line: str) -> bool:
    """A size, what the pipe carries, or both, and no way."""
    t = Z._plain(line)
    m = _HEAD.match(t)
    if not m or not t.strip("- "):
        return False
    what = Z._what(m.group(2))
    return bool(what is not None and (m.group(1) or what["service"]))


def carries_on(before: str, t: str) -> bool:
    """Whether the second of two lines carries on the first."""
    was, t = Z._plain(before), Z._plain(t)
    return "?" not in was + t and bool(was and t) and bool(
        _OPEN.search(was) and not _NEW_PIPE.match(t) or _WAY_FIRST.match(t) and names_a_pipe(was) or _PLACE_FIRST.match(t) and _SAYS_WAY.search(was))


def lines(ls: Sequence[Any]) -> List[str]:
    """The lines of a note, each with what carries it on, without those that say nothing of a pipe's way."""
    out: List[str] = []
    said = [Z._plain(x) for x in ls]
    keep = [(str(x).strip(), t) for x, t in zip(ls, said) if not _aside(t)]
    if not any(Z.parse_line(t) or names_a_pipe(t) for _x, t in keep):
        return [str(x) for x in ls]                                # nothing here speaks of a pipe: whatever it is, it is left as it stands
    for x, _t in keep:
        if out and carries_on(out[-1], x):
            out[-1] = f"{out[-1]} {x}"
        else:
            out.append(x)
    return out


def of_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """The stored row of a riser with its note's lines read together. The note of a riser GROUP names a pipe on every line, with or without a way: it stays."""
    if row.get("record_type") != "stack" or row.get("riser_group"):
        return row
    out = dict(row)
    if row.get("note_lines"):
        out["note_lines"] = got = lines(row["note_lines"])
        if row.get("row_index") is not None and int(row.get("row_size") or 0) == 1 and len(got) == 1:
            named = {p["service"] for p in Z.note_lines({"note_lines": got})} - {None}
            if len(named) > 1:                                     # two notes read as one line: it does not say which of its pipes the circle is
                out["system"] = None
            elif not row.get("system"):
                p = Z.parse_line(got[0])
                out["system"] = p["service"] if p else None
    if row.get("note_strokes"):
        out["note_strokes"] = {side: lines(v) if v else v for side, v in row["note_strokes"].items()}
    return row if out == row else out


__all__ = ["lines", "of_row", "names_a_pipe", "carries_on"]
