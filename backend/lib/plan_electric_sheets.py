"""WHAT A SET OF DRAWINGS HOLDS OF ELECTRIC, said without opening one: the sheets that surely show the electric work, those that show lights alone, and those of
which nobody can say it by their names.

A LIGHTING PLAN shows lights and switches, and no conduit and no riser. So a set can hold "E-100.00, LIGHTING PLAN" and still have no drawing that shows where the
electric goes up. And a sheet lettered E may be the architect's ("ES-101, EXISTING SITE PLAN"). So there are three answers. A sure one is only given when EVERY word of
a title is one this file knows; one word more, and the answer is "maybe": that is said as such, never as a drawing the set has, and never as none.

    kind_of(page)       "power" (surely electrical) | "lighting" (surely lights alone) | "maybe" (not sure) | None (surely not, or nothing speaks for it)

    of_pages(pages)     {"sheets": [numbers of the electrical sheets], "lighting": [of the lighting plans], "maybe": [of those that are not sure]}

    not_read(files, rows)   the files and pages whose sheets are not known, in words: while there is one, nobody may say that the set has no electrical drawing

And the rooms the architect names for electric, for a question ("ELECTRIC CLOSET", "ELECTRIC METERS RM"):

    rooms_of(boxes)     [{"text", "at_pt"}] of the words of one plan

A word that is not in the lists below is no mistake: it makes "maybe". They need no new words for a new set. Pure."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence

#: a number that begins with E is the electrical engineer's, or the architect's (existing, elevations, enlarged ..), but for these two: energy, existing
_NOT_E = ("EN", "EX")
_NAMES = {"ELECTRIC", "ELECTRICAL", "ELEC", "ELECT"}
_MEP = {"MEP", "MEPS", "MEPFP"}
_TRADES = {"PLUMBING", "MECHANICAL", "HVAC", "SPRINKLER", "FIREALARM"}
#: every word a title may have beside ELECTRICAL or POWER and still be surely an electrical drawing: what a sheet is, which part of the building, and the parts of the work
_KNOWN_WORDS = _NAMES | _MEP | _TRADES | set("""PLAN PLANS RISER RISERS DIAGRAM DIAGRAMS SCHEDULE SCHEDULES NOTES NOTE LAYOUT LAYOUTS DETAIL DETAILS LEGEND LEGENDS SYMBOLS SHEET DRAWING DRAWINGS
    SPECIFICATION SPECIFICATIONS SPECS ABBREVIATIONS GENERAL AND TO THRU THROUGH CELLAR SUBCELLAR BASEMENT GROUND FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH TYPICAL TYP ROOF BULKHEAD
    PENTHOUSE MEZZANINE FLOOR FLOORS LEVEL LEVELS SITE PART ENLARGED DEMOLITION POWER LIGHTING DISTRIBUTION SYSTEM SYSTEMS SERVICE SIGNAL DATA COMMUNICATION COMMUNICATIONS TELECOM LOAD LOADS PANEL PANELS BOARD
    PANELBOARD PANELBOARDS SWITCHGEAR SWITCHBOARD SWITCHBOARDS FEEDER FEEDERS ONE SINGLE LINE REFLECTED CEILING""".split())
#: .. and beside LIGHTING, and still be surely lights alone
_LIGHT_WORDS = (_KNOWN_WORDS - _NAMES - _MEP - {"POWER"}) | {"FIXTURE", "FIXTURES", "FACADE", "EXTERIOR", "INTERIOR", "EMERGENCY", "APPLIANCES"}
#: an energy sheet speaks of the lights and the power of others
_ENERGY = {"ENERGY", "COMPLIANCE", "DENSITY", "ALLOWANCE", "ALLOWANCES", "CALCULATION", "CALCULATIONS", "ANALYSIS", "EFFICIENCY", "EFFICACY", "CODE"}
_ENERGY_WORDS = _NAMES | _MEP | _TRADES | _ENERGY | {"LIGHTING", "POWER", "SHEET", "SHEETS", "STATEMENT", "NOTES", "GENERAL", "AND"}
#: a sheet numbered EL-, ES-, EP- .. whose title has one of the first and no word but these is surely about that ("EL-1 BUILDING ELEVATIONS", "ES-1 EROSION CONTROL")
_ELSE = {"ELEVATION", "ELEVATIONS", "EROSION", "SEDIMENT", "EXCAVATION", "EGRESS"}
_ELSE_WORDS = _ELSE | {"NORTH", "SOUTH", "EAST", "WEST", "FRONT", "REAR", "SIDE", "STREET", "YARD", "COURT", "BUILDING", "EXTERIOR", "INTERIOR", "CONTROL", "SECTION", "SECTIONS", "PLAN", "PLANS", "DETAILS", "NOTES", "AND"}
#: words of electric that alone make nothing sure
_HINTS = {"CONDUIT", "CONDUITS", "GROUNDING", "PANELBOARD", "PANELBOARDS", "SWITCHGEAR", "SWITCHBOARD", "SWITCHBOARDS"}
_HINT = re.compile(r"\bLOW[- ]VOLTAGE\b|\bSERVICE ENTRANCE\b")
#: a line in the street on a survey or a site plan
_WIRE = re.compile(r"\b(?:POWER|ELEC(?:T|TRIC|TRICAL)?\.?) LINE\b")
#: these stand on the drawings of other trades too: there they are none of electric
_SHARED = re.compile(r"\bFEEDERS?\b|\b(?:ONE|SINGLE)[- ]+LINE\b|\bPANEL(?: BOARD)? SCHEDULES?\b")
_BUILT_PANEL = re.compile(r"\b(?:ACCESS|WALL|METAL|GLASS|ACOUSTIC|ACOUSTICAL|PRECAST|CONCRETE|WOOD|CEILING|FACADE|CLADDING|STONE|GWB|CURTAIN|INFILL|SPANDREL|SHEAR) PANEL SCHEDULES?\b")
_OTHER_TRADE = {"P", "PL", "SP", "FP", "M", "MH", "H", "S", "ST", "FA"}
#: headings that stand only on a sheet that shows power: words like PANEL, POWER or CIRCUIT stand in the notes of a lighting plan too
_POWER_TEXT = re.compile(r"\bPANEL (?:BOARD )?SCHEDULE\b|\b(?:ELECTRIC(?:AL)?|POWER) RISER\b|\b(?:ONE|SINGLE)[- ]LINE DIAGRAM\b|\bFEEDER SCHEDULE\b|\bPOWER PLAN\b|\bELECTRIC(?:AL)? (?:LEGEND|SYMBOLS)\b")
_ELECTRIC_TEXT = re.compile(r"\bELECTRIC(?:AL)? (?:RISER|PLAN|LEGEND|SYMBOLS)\b|\bPOWER (?:RISER|PLAN)\b")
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


def _words(title: str) -> List[str]:
    """The words of a title. Numbers, single letters of a part ("PART A") and "1 OF 2" say nothing of what it shows."""
    for a, b in ((r"\bM\.E\.P\b\.?|\bM/E/P\b", "MEP"), (r"\bFIRE[- ]+ALARM\b", "FIREALARM"), (r"\bLIGHT FIXTURE", "LIGHTING FIXTURE"), (r"\b\d+ OF \d+\b", " "), (r"\bPART [A-Z]\b", "PART")):
        title = re.sub(a, b, title)
    return [w for w in re.findall(r"[^\W_]+", title) if not re.fullmatch(r"\d+(?:ST|ND|RD|TH)?", w)]


def _letters(number: str) -> str:
    m = re.match(r"([A-Z]+)(?=[^A-Z]|$)", number)
    return m.group(1) if m else ""


def kind_of(page: dict) -> Optional[str]:
    """"power", "lighting", "maybe" or None: what one sheet shows of electric."""
    number, title, text = _flat(page.get("sheet_number")), _flat(page.get("sheet_title")), _flat(page.get("raw_text"))
    pre, ws = _letters(number), _words(title)
    has, all_of = set(ws), lambda known: all(w in known for w in ws)                                    # noqa: E731
    if not pre and str(page.get("discipline") or "").upper() == "EL":      # the number was not read, and the index says whose sheet it is
        pre = "E"
    his = pre[:1] == "E" and pre not in _NOT_E            # the electrical engineer's letter, or the architect's
    named = bool(has & _NAMES) or pre in _NAMES
    theirs = named or has & _MEP or "POWER" in has and "LIGHTING POWER" not in title                    # on a sheet that is no energy sheet by its number
    if has & _ENERGY and not (his or theirs) and (pre == "EN" or all_of(_ENERGY_WORDS)) or has & _ENERGY and pre == "EN" and all_of(_ENERGY_WORDS):
        return None
    shared = bool(_SHARED.search(title)) and not _BUILT_PANEL.search(title)
    power = "POWER" in has and "LIGHTING POWER" not in title and not has & _TRADES
    if all_of(_KNOWN_WORDS) and not _WIRE.search(title) and (named or power or his and (shared or has & _HINTS)):
        return "power"
    if "LIGHTING" in has and all_of(_LIGHT_WORDS):        # a lighting plan may carry the riser diagram too
        return "lighting" if not _power_text(text) else "power" if his else "maybe"
    if any(w.startswith("ELEC") for w in has) or has & (_MEP | _HINTS | {"POWER", "LIGHTING"}) or _HINT.search(title):
        return "maybe"
    if shared and not (pre in _OTHER_TRADE or has & _TRADES) or shared and his:
        return "maybe"
    if his:
        if has & _ELSE and all_of(_ELSE_WORDS) and pre != "E":
            return None
        if all_of(_KNOWN_WORDS) and _power_text(text):    # nothing in the title is of another, and its headings are of electric
            return "power"
        return "lighting" if all_of(_LIGHT_WORDS) and _LIGHT_TEXT.search(text) else "maybe"
    if pre in _MEP:                                       # a sheet of the three trades, and nothing says that it is of another one alone
        return None if has & _TRADES and all_of(_KNOWN_WORDS) else "maybe"
    # the title of an architect's sheet as its title block prints it: beside the sheet's own number
    beside = lambda what: bool(number) and any(number in text[max(0, w.start() - 12):w.end() + 12] for w in re.finditer(what, text))      # noqa: E731
    if not title and beside(r"\bELECTRICAL (?:RISER DIAGRAM|PLAN)\b|\bPOWER PLAN\b"):
        return "power"
    if beside(r"\bLIGHTING PLAN\b"):
        return "lighting"
    # nobody knows whose sheet it is, and its words have a heading of electric
    return "maybe" if not pre and title and str(page.get("discipline") or "").upper() not in _KNOWN and _ELECTRIC_TEXT.search(text) else None


#: the list of `of_pages` for each answer of `kind_of`
_LIST = {"power": "sheets", "lighting": "lighting", "maybe": "maybe"}


def of_pages(pages: Sequence[dict]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {"sheets": [], "lighting": [], "maybe": []}
    for p in pages:
        k = kind_of(p)
        name = " ".join(str(p.get("sheet_number") or p.get("sheet_title") or "").split())
        if k and name and name not in out[_LIST[k]]:
            out[_LIST[k]].append(name)
    return {k: sorted(v) for k, v in out.items()}


#: why none of it is drawn
NOT_YET = "the app does not read electrical plans yet"


def maybe_words(names: Sequence[str]) -> str:
    """"ES-101 may show electric": said of the sheets that are not sure, in the sleeve drawing and in the 3D, each time with NOT_YET."""
    v = list(names)
    return f"{', '.join(v[:5]) + f' and {len(v) - 5} more' if len(v) > 6 else v[0] if len(v) == 1 else ', '.join(v[:-1]) + ' and ' + v[-1]} may show electric"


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


__all__ = ["kind_of", "of_pages", "maybe_words", "NOT_YET", "not_read", "rooms_of"]
