"""WHAT A SET OF DRAWINGS HOLDS OF ELECTRIC, said without opening one: the sheets that show power and its risers, and the sheets that show lights alone.

A LIGHTING PLAN shows lights and switches, and no conduit and no riser. So a set can hold "E-100.00, LIGHTING PLAN" and still have no drawing that shows where the
electric goes up. The two are told apart by what the sheet prints: its title, and where the title is not known its legend and schedules.

    of_pages(pages)     {"sheets": [numbers of the power and riser sheets], "lighting": [numbers of the lighting plans]}

And the rooms the architect names for electric, for a question ("ELECTRIC CLOSET", "ELECTRIC METERS RM"):

    rooms_of(boxes)     [{"text", "at_pt"}] of the words of one plan

EN (energy) and FA (fire alarm) sheets are neither. Closed lists; a sheet lettered E whose title and legend say nothing known is named with the power sheets: it is not
read, and nobody may be told that it does not exist. Pure."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence

_E = ("E", "EL", "EP", "ELEC")
#: a title that is about something else, whatever it says of electric
_NOT = re.compile(r"\bENERGY\b|\bFIRE ALARM\b")
_LIGHT = re.compile(r"\bLIGHTING\b")
_POWER = re.compile(r"\bELECTRIC(?:AL)?\b|\bPOWER\b|\bPANEL (?:BOARD )?SCHEDULES?\b|\bPANELBOARDS?\b|\b(?:ONE|SINGLE)[- ]LINE\b|\bSWITCHGEAR\b|\bFEEDERS?\b")
#: headings that stand only on a sheet that shows power: words like PANEL, POWER or CIRCUIT stand in the notes of a lighting plan too
_POWER_TEXT = re.compile(r"\bPANEL (?:BOARD )?SCHEDULE\b|\b(?:ELECTRIC(?:AL)?|POWER) RISER\b|\b(?:ONE|SINGLE)[- ]LINE DIAGRAM\b|\bFEEDER SCHEDULE\b|\bPOWER PLAN\b|\bELECTRIC(?:AL)? (?:LEGEND|SYMBOLS)\b|\bCONDUIT\b.*\bFEEDERS?\b")
_LIGHT_TEXT = re.compile(r"\bLIGHTING (?:PLAN|LEGEND|SCHEDULE|FIXTURES?)\b")


def _flat(v: Any) -> str:
    return " ".join(str(v or "").upper().split())


def kind_of(page: dict) -> Optional[str]:
    """"power", "lighting" or None: what one sheet shows of electric."""
    number, title, text = _flat(page.get("sheet_number")), _flat(page.get("sheet_title")), _flat(page.get("raw_text"))
    m = re.match(r"([A-Z]+)(?=[^A-Z]|$)", number)
    pre = m.group(1) if m else ""
    if not pre and str(page.get("discipline") or "").upper() == "EL":      # the number was not read, and the index says whose sheet it is
        pre = "E"
    if pre in ("EN", "FA", "G", "T", "Z") or _NOT.search(title):
        return None
    if _LIGHT.search(title):                              # "LIGHTING AND POWER PLAN" shows both; a lighting plan that carries the riser diagram too
        return "power" if _POWER.search(title) or _POWER_TEXT.search(text) else "lighting"
    if _POWER.search(title) and (pre in _E or re.search(r"\bPLANS?\b|\bRISERS?\b|\bDIAGRAMS?\b|\bSCHEDULES?\b|\bLAYOUT\b|\bNOTES\b", title)) and not re.search(r"\bMETER|\bROOM\b|\bSECTIONS?\b|\bDETAILS?\b", title if pre not in _E else ""):
        return "power"
    if pre in _E:
        return "power" if _POWER_TEXT.search(text) or not _LIGHT_TEXT.search(text) else "lighting"
    # the title of an architect's sheet as its title block prints it: beside the sheet's own number
    if number and any(number in text[max(0, w.start() - 12):w.end() + 12] for w in re.finditer(r"\bLIGHTING PLAN\b", text)):
        return "lighting"
    return None


def of_pages(pages: Sequence[dict]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {"sheets": [], "lighting": []}
    for p in pages:
        k = kind_of(p)
        name = " ".join(str(p.get("sheet_number") or p.get("sheet_title") or "").split())
        if k and name and name not in out[key := "sheets" if k == "power" else "lighting"]:
            out[key].append(name)
    return {k: sorted(v) for k, v in out.items()}


# ── the rooms the architect names for electric ─────────────────────────────

_ELEC = {"ELECTRIC", "ELECTRICAL", "ELEC"}
_ROOM = {"CLOSET", "CLO", "CLOS", "CL", "ROOM", "RM"}
_METER = {"METER", "METERS"}
_MORE = {"SERVICE", "SWITCHGEAR", "PANEL", "MAIN", "SF", "NO"}


def rooms_of(boxes: Sequence[tuple]) -> List[Dict[str, Any]]:
    """The closets and rooms a plan prints for electric, by their own names. `boxes`: (word, x0, y0, x1, y1, direction) as the page gives them. Every word of the
    name's line, and of the line right under it when the first does not end the name, is one of a room for electric. "ELECTRIC CHARGING", "ELEC. W/D" and a
    note about electric raceways are none."""
    ws = [(re.sub(r"[.,:;#()]", "", str(b[0]).upper()), *map(float, b[1:5])) for b in boxes if b[5] == "ltr"]
    ws = [w for w in ws if w[0]]

    def line(w) -> List[tuple]:
        high, mid = w[4] - w[2], (w[2] + w[4]) / 2
        near = sorted((v for v in ws if abs((v[2] + v[4]) / 2 - mid) <= 0.4 * high), key=lambda v: v[1])
        a = b = near.index(w)
        while a and near[a][1] - near[a - 1][3] <= 1.2 * high:
            a -= 1
        while b + 1 < len(near) and near[b + 1][1] - near[b][3] <= 1.2 * high:
            b += 1
        return near[a:b + 1]

    def known(ln) -> bool:
        return all(v[0] in _ELEC | _ROOM | _METER | _MORE or re.fullmatch(r"\d{1,4}(?:SF)?", v[0]) for v in ln)
    out: List[Dict[str, Any]] = []
    for w in ws:
        if w[0] not in _ELEC or w[4] <= w[2]:
            continue
        ln = line(w)
        if not known(ln):
            continue
        if not any(v[0] in _ROOM for v in ln):               # "ELECTRIC / METERS RM" is one name on two lines
            high, x0, x1 = w[4] - w[2], ln[0][1], ln[-1][3]
            under = [v for v in ws if 0.5 * high <= (v[2] + v[4]) / 2 - (w[2] + w[4]) / 2 <= 2.2 * high and x0 - high <= (v[1] + v[3]) / 2 <= x1 + high]
            nxt = line(min(under, key=lambda v: (v[2], v[1]))) if under else []
            if nxt and known(nxt) and any(v[0] in _ROOM | _METER for v in nxt):
                ln = ln + nxt
        if not any(v[0] in _ROOM | _METER for v in ln):
            continue
        at = [(min(v[1] for v in ln) + max(v[3] for v in ln)) / 2, (min(v[2] for v in ln) + max(v[4] for v in ln)) / 2]
        if all(math.dist(at, r["at_pt"]) > 4 for r in out):
            out.append({"text": " ".join(v[0] for v in ln), "at_pt": [round(v, 2) for v in at]})
    return out


__all__ = ["kind_of", "of_pages", "rooms_of"]
