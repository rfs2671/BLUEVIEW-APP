"""WHAT A SET OF DRAWINGS HOLDS OF ELECTRIC, said without opening one: the sheets that show power and its risers, and the sheets that show lights alone.

A LIGHTING PLAN shows lights and switches, and no conduit and no riser. So a set can hold "E-100.00, LIGHTING PLAN" and still have no drawing that shows where the
electric goes up. The two are told apart by what the sheet prints: its title, and where the title is not known its legend and schedules.

    of_pages(pages)     {"sheets": [numbers of the power and riser sheets], "lighting": [numbers of the lighting plans]}

    not_read(files, rows)   the files and pages whose sheets are not known, in words: while there is one, nobody may say that the set has no electrical drawing

And the rooms the architect names for electric, for a question ("ELECTRIC CLOSET", "ELECTRIC METERS RM"):

    rooms_of(boxes)     [{"text", "at_pt"}] of the words of one plan

Energy and fire alarm sheets are neither, unless their number or title says electric, power or lighting too ("ELECTRICAL AND FIRE ALARM PLAN"). What ELECTRIC and POWER
stand before decides: a closet, a meter room or a water heater is no drawing of the electric. A sheet lettered E whose title and legend say nothing known is named with
the power sheets: it is not read, and nobody may be told that it does not exist. Pure."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence

#: the letters of an electrical sheet (the second letter: site, demolition, power, lighting ..)
_E = ("E", "EL", "EP", "ELEC", "ELE", "EE", "ED", "ES", "ER", "ET", "EY")
#: after the letters that may stand for something else too, a title with one of these is about that ("ES-1 EROSION CONTROL", "EL-1 ELEVATIONS")
_ELSE = {"ELEVATION", "ELEVATIONS", "EROSION", "SEDIMENT", "EXCAVATION", "ENVIRONMENTAL", "EGRESS", "ENERGY", "STRUCTURAL"}
_NAMES = {"ELECTRIC", "ELECTRICAL", "ELEC", "ELECT", "MEP", "MEPS", "MEPFP"}
#: what a sheet is; the words between ELECTRIC and the first of these say what the sheet is of
_NOUN = {"PLAN", "PLANS", "RISER", "RISERS", "DIAGRAM", "DIAGRAMS", "SCHEDULE", "SCHEDULES", "NOTES", "NOTE", "LAYOUT", "LAYOUTS", "DETAIL", "DETAILS", "LEGEND", "LEGENDS", "SYMBOLS", "SHEET", "DRAWING", "DRAWINGS",
         "SPECIFICATION", "SPECIFICATIONS", "SPECS"}
#: a room or a thing that is only called electric, and what others draw
_THING = {"ROOM", "ROOMS", "RM", "RMS", "CLOSET", "CLOSETS", "CLO", "CLOS", "CL", "METER", "METERS", "VAULT", "SHAFT", "SHAFTS", "ENCLOSURE", "HEATER", "HEATERS", "HEAT", "HEATING", "BASEBOARD", "BASEBOARDS", "RADIATOR", "RADIATORS",
          "BOILER", "BOILERS", "FURNACE", "STRIKE", "STRIKES", "LOCK", "LOCKS", "HARDWARE", "DOOR", "DOORS", "GATE", "GATES", "VEHICLE", "VEHICLES", "CAR", "CARS", "EV", "BIKE", "BIKES", "BICYCLE", "BICYCLES", "CHARGING", "CHARGER",
          "CHARGERS", "RANGE", "RANGES", "STOVE", "STOVES", "OVEN", "OVENS", "COOKTOP", "COOKTOPS", "DRYER", "DRYERS", "APPLIANCE", "APPLIANCES", "FIREPLACE", "FIREPLACES", "ELEVATOR", "ELEVATORS", "DUMBWAITER", "LIFT", "HAND",
          "BY", "UNDER", "SEPARATE", "SEPARATELY", "OTHERS"}
_FLOORS = {"CELLAR", "BASEMENT", "GROUND", "FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH", "EIGHTH", "NINTH", "TENTH", "TYPICAL", "TYP", "ROOF", "BULKHEAD", "MEZZANINE", "FLOOR", "FLOORS", "LEVEL", "SITE", "PART", "ENLARGED"}
#: POWER is a drawing of the electric at the end of a title, before "and", and before these; "POWER WASHER" and "LIGHTING POWER DENSITY" are none
_AFTER_POWER = _NOUN | {"&", "DISTRIBUTION", "PANEL", "PANELS", "PANELBOARD", "PANELBOARDS", "SYSTEM", "SYSTEMS", "SIGNAL", "DATA", "COMMUNICATION", "COMMUNICATIONS", "TELECOM", "LIGHTING", "ONE", "SINGLE", "SERVICE", "FEEDER",
                                  "FEEDERS", "DEMOLITION", "LOAD", "LOADS"}
_NOT_LIGHTS = {"COMPLIANCE", "DENSITY", "ALLOWANCE", "ALLOWANCES", "CALCULATION", "CALCULATIONS", "ANALYSIS", "EFFICIENCY", "EFFICACY", "CODE"}
#: words that the drawings of other trades have too: they count where no other trade is named
_WEAK = {"PANELBOARD", "PANELBOARDS", "SWITCHGEAR", "SWITCHBOARD", "SWITCHBOARDS", "FEEDER", "FEEDERS"}
_TRADES = {"PLUMBING", "SANITARY", "STORM", "GAS", "WATER", "SPRINKLER", "STANDPIPE", "MECHANICAL", "HVAC", "DUCT", "DUCTWORK", "ALARM", "FIRE"}
_PANELS = {"ACCESS", "WALL", "METAL", "GLASS", "ACOUSTIC", "ACOUSTICAL", "PRECAST", "CONCRETE", "WOOD", "CEILING", "FACADE", "CLADDING", "STONE", "GWB", "CURTAIN", "INFILL", "SPANDREL", "SHEAR", "SOLAR", "CONTROL"}
#: headings that stand only on a sheet that shows power: words like PANEL, POWER or CIRCUIT stand in the notes of a lighting plan too
_POWER_TEXT = re.compile(r"\bPANEL (?:BOARD )?SCHEDULE\b|\b(?:ELECTRIC(?:AL)?|POWER) RISER\b|\b(?:ONE|SINGLE)[- ]LINE DIAGRAM\b|\bFEEDER SCHEDULE\b|\bPOWER PLAN\b|\bELECTRIC(?:AL)? (?:LEGEND|SYMBOLS)\b")
_CONDUIT, _FEEDER = re.compile(r"\bCONDUIT\b"), re.compile(r"\bFEEDERS?\b")
_LIGHT_TEXT = re.compile(r"\bLIGHTING (?:PLAN|LEGEND|SCHEDULE|FIXTURES?)\b")
#: a page without a name whose words have none of these is no electrical sheet
_ANY = re.compile(r"\bELEC|\bPOWER\b|\bLIGHTING\b|\bPANEL|\bFEEDER|\bCONDUIT\b|\bCIRCUIT")


def _flat(v: Any) -> str:
    return " ".join(str(v or "").upper().split())


def _power_text(text: str) -> bool:
    if _POWER_TEXT.search(text):
        return True
    a = _CONDUIT.search(text)                            # one look for each word: a sheet may print either a thousand times
    return bool(a and _FEEDER.search(text, a.end()))


def _says(title: str) -> set:
    """What the words of a title say: "power", "lighting", and "drawn" when what is said to be electric is a plan, a riser, a schedule .."""
    ws = ["&" if w in ("AND", "&", ",", "/", "+") else w for w in re.findall(r"[A-Z0-9]+|[&,/+]", title.replace("M.E.P.", "MEP").replace("M/E/P", "MEP"))]
    out, others = set(), any(w in _TRADES for w in ws)
    for i, w in enumerate(ws):
        nxt = ws[i + 1] if i + 1 < len(ws) else None
        if w in _NAMES:
            run = []
            for v in ws[i + 1:]:
                run.append(v)
                if v in _NOUN:
                    break
            if any(v in _THING for v in run) and run[-1] not in ("RISER", "RISERS"):      # "ELECTRIC CLOSET PLAN"; "ELECTRIC METER RISER" is a riser
                continue
            out |= {"power", "drawn"} if run and run[-1] in _NOUN else {"power"}
        elif w == "POWER" and ((then := next((v for v in ws[i + 1:] if v not in _FLOORS and not v[0].isdigit()), None)) is None or then in _AFTER_POWER):      # past the floor: "POWER 1ST FLOOR PLAN"
            out |= {"power", "drawn"} if then in _NOUN else {"power"}
        elif w == "LIGHTING" and nxt not in _NOT_LIGHTS and not (nxt == "POWER" and ws[i + 2:i + 3] and ws[i + 2] in _NOT_LIGHTS):
            out.add("lighting")
        elif not others and (w in _WEAK or w in ("ONE", "SINGLE") and nxt == "LINE"):
            out.add("power")
        elif not others and w == "PANEL" and (nxt in ("SCHEDULE", "SCHEDULES") or ws[i + 1:i + 2] == ["BOARD"] and ws[i + 2:i + 3] in (["SCHEDULE"], ["SCHEDULES"])) and not (i and ws[i - 1] in _PANELS):
            out.add("power")
    return out


def _letters(number: str) -> str:
    m = re.match(r"([A-Z]+)(?=[^A-Z]|$)", number)
    return m.group(1) if m else ""


def kind_of(page: dict) -> Optional[str]:
    """"power", "lighting" or None: what one sheet shows of electric."""
    number, title, text = _flat(page.get("sheet_number")), _flat(page.get("sheet_title")), _flat(page.get("raw_text"))
    pre, says = _letters(number), _says(title)
    if not pre and str(page.get("discipline") or "").upper() == "EL":      # the number was not read, and the index says whose sheet it is
        pre = "E"
    if pre == "EN":                                       # an energy sheet speaks of the lights and the power of others; one that is an electrical plan too says that
        return "power" if "drawn" in says else None
    if "power" in says:                                   # "LIGHTING AND POWER PLAN" shows both
        return "power"
    if "lighting" in says:                                # a lighting plan that carries the riser diagram too
        return "power" if _power_text(text) else "lighting"
    words = set(re.findall(r"[A-Z]+", title))
    if pre in _E and not (pre not in ("E", "ELEC") and words & _ELSE):
        return "power" if _power_text(text) or not _LIGHT_TEXT.search(text) else "lighting"
    if pre == "MEP" and not words & _TRADES and not words & _NAMES:      # a sheet of the three trades, and nothing says that it is of another one alone
        return "power"
    # the title of an architect's sheet as its title block prints it: beside the sheet's own number
    beside = lambda what: bool(number) and any(number in text[max(0, w.start() - 12):w.end() + 12] for w in re.finditer(what, text))      # noqa: E731
    if not title and beside(r"\bELECTRICAL (?:RISER DIAGRAM|PLAN)\b|\bPOWER PLAN\b"):
        return "power"
    return "lighting" if beside(r"\bLIGHTING PLAN\b") else None


def of_pages(pages: Sequence[dict]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {"sheets": [], "lighting": []}
    for p in pages:
        k = kind_of(p)
        name = " ".join(str(p.get("sheet_number") or p.get("sheet_title") or "").split())
        if k and name and name not in out[key := "sheets" if k == "power" else "lighting"]:
            out[key].append(name)
    return {k: sorted(v) for k, v in out.items()}


#: the index's own letters for the trade of a page ("GN" and "other" say none)
_KNOWN = {"AR", "ST", "PL", "ME", "SP", "FA", "EN", "EL"}


def _nameless(row: dict) -> bool:
    """Whether nobody can say what sheet this page is: no title and no letter of its trade, and either no words or words of electric."""
    if _flat(row.get("sheet_title")) or _letters(_flat(row.get("sheet_number"))) not in ("", "T", "G", "Z") or str(row.get("discipline") or "").upper() in _KNOWN:
        return False
    text = _flat(row.get("raw_text"))
    return not text or bool(_ANY.search(text))


def not_read(files: Sequence[dict], rows: Sequence[dict]) -> List[str]:
    """What of the job's drawing files was not read far enough to know its sheets: ["Owners set.pdf", "page 4 of AR.pdf", "12 pages of ST.pdf"]. `files`: {"_id", "name",
    "page_count"} of those in use; `rows`: every page the index has of them."""
    have: Dict[str, Dict[Any, bool]] = {}
    for r in rows:
        mine = have.setdefault(str(r.get("file_id")), {})
        n = r.get("page_number")
        mine[n] = mine.get(n, True) and not r.get("superseded_by") and _nameless(r)      # (a page that stands in another file is known there)
    out = []
    for f in sorted(files, key=lambda f: str(f.get("name") or "")):
        name, mine = str(f.get("name") or "a file"), have.get(str(f.get("_id"))) or {}
        lost = [n for n, bad in mine.items() if bad]
        more = max(0, int(f.get("page_count") or 0) - len(mine))
        if not mine or len(lost) == len(mine):
            out.append(name)
        elif more or lost:
            out.append(f"page {lost[0]} of {name}" if not more and len(lost) == 1 and lost[0] else f"{more + len(lost)} page{'s' if more + len(lost) > 1 else ''} of {name}")
    return out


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


__all__ = ["kind_of", "of_pages", "not_read", "rooms_of"]
