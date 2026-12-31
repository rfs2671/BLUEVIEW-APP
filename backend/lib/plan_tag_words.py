"""WHICH PRINT ROUND A TAG, AND WHICH HEADS OF A SHEET, LEAVE A PRINTED TAG ONE THING ON THE PLAN.

A tag printed as text proves one piece of equipment on the plan only when nothing near it says otherwise ("x 2", "2 REQ'D",
"TO BE REMOVED", "BY OTHERS"), and only on a floor plan. What a drafter may write to say otherwise has no end, so the rule is
the other way round, with closed lists: the print that belongs to a tag is harmless when EVERY word of it is known to be (a
rating, a duct's size, a damper's letters, a room's or an apartment's name, another tag), and a head is a floor plan's when the
one reader of titles reads its floors and every other word of it is known. Anything else takes the proof. That costs a
question or an "at least", never a number.

Pure: words in, answers out.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Sequence, Tuple

Box = Tuple[float, float, float, float]

# ── a floor plan's title ───────────────────────────────────────────────────

_TITLE_WORDS = frozenset("""FLOOR FLOORS FLR FL LEVEL LEVELS PLAN PLANS ROOF CELLAR SUBCELLAR BASEMENT PENTHOUSE MEZZANINE BULKHEAD HVAC MECHANICAL
MECH PLUMBING DUCT DUCTS DUCTWORK PIPING VENTILATION HEATING COOLING EQUIPMENT PROPOSED NEW TYPICAL TYP AND TO THRU THROUGH FIRST SECOND THIRD
FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH ELEVENTH TWELFTH""".split())


def floor_title(title: Any) -> List[str]:
    """The floors of a title that is a whole floor's plan and says nothing else ("2ND FLOOR HVAC PLAN", "5TH, 6TH, 7TH FLOOR");
    [] for any other: a part or an enlarged plan, a demolition plan, a layout, a word nobody listed."""
    from lib.plan_sheet_roles import more_floors, not_a_plan, title_levels
    t = str(title or "").upper()
    try:
        levels = [str(x) for x in title_levels(t) or ()]
        if not levels or not_a_plan(t) or more_floors(t):
            return []
    except Exception:
        return []
    for w in re.findall(r"[A-Z0-9']+|[^\sA-Z0-9']", t):
        if w in _TITLE_WORDS or w in ",&-/.+:\u2013" or re.fullmatch(r"\d{1,2}(?:ST|ND|RD|TH)", w) or w.isdigit() and str(int(w)) in levels:
            continue
        return []
    return levels


#: a sheet, or a part of one, that lists things, explains signs or shows how something is made: a tag there is no more units
_LISTS = frozenset("""SCHEDULE SCHEDULES LEGEND LEGENDS SYMBOL SYMBOLS ABBREVIATION ABBREVIATIONS""".split())
_NO_PLAN = _LISTS | frozenset("""RISER RISERS DIAGRAM DIAGRAMS SCHEMATIC SCHEMATICS DETAIL DETAILS NOTE NOTES SPECIFICATION SPECIFICATIONS INDEX
COVER TITLE ELEVATION ELEVATIONS""".split())
#: ... and what else such a title may say. A word that is not here may name a part of the building ("MECHANICAL ROOM", "PART B")
_BESIDE = frozenset("""MECHANICAL MECH HVAC PLUMBING SPRINKLER STANDPIPE ELECTRICAL FIRE ALARM PROTECTION VENTILATION HEATING COOLING AND GENERAL
STANDARD TYPICAL TYP DRAWING DRAWINGS SHEET SHEETS LIST LISTS NO NUMBER OF CONT CONTINUED EQUIPMENT DUCT DUCTS DUCTWORK PIPE PIPES PIPING DOMESTIC
WATER SANITARY STORM GAS REFRIGERANT CONDENSATE CONTROL CONTROLS WIRING AIR SYSTEM SYSTEMS UNIT UNITS FAN FANS EXHAUST SUPPLY ELECTRIC HEAT HEATER
HEATERS PUMP PUMPS PTAC FIXTURE FIXTURES INSTALLATION HANGER HANGERS SUPPORT SUPPORTS SEISMIC ENERGY SPLIT GRILLE GRILLES REGISTER REGISTERS
DIFFUSER DIFFUSERS LOUVER LOUVERS TAG TAGS THE FOR VRF VRV VAV RTU ERV DOAS AHU""".split())
_TAKEN_OUT = frozenset("DEMOLITION DEMO REMOVAL REMOVALS".split())
#: ... beside which these leave it a plan like any other: the sheet shows new work too, or may
_WORK = frozenset("""HVAC MECHANICAL MECH PLUMBING DUCT DUCTS DUCTWORK PIPING VENTILATION HEATING COOLING EQUIPMENT PROPOSED NEW""".split())


def _all_known(title: Any, kind: frozenset, beside: Iterable[str] = ()) -> bool:
    ws = re.findall(r"[A-Z]+", re.sub(r"\bDRAWINGS? LISTS?\b|\bSHEETS? LISTS?\b|\bLISTS? OF (?:DRAWINGS|SHEETS)\b", "INDEX", str(title or "").upper()))
    beside = _BESIDE | set(beside)
    return any(w in kind for w in ws) and all(w in kind or w in beside or len(w) == 1 for w in ws)


def no_plan(title: Any) -> bool:
    """The sheet's title says that it is no plan: schedules, riser diagrams, details, a legend, notes, a list of drawings, or a floor as
    it is before things are taken out and nothing else. Every word of it is known, so a title with any other word may be a plan's."""
    ws = set(re.findall(r"[A-Z]+", str(title or "").upper()))
    if ws & _TAKEN_OUT:
        return not ws & _WORK and _all_known(re.sub(r"\b\d{1,2}(?:ST|ND|RD|TH)\b", " ", str(title).upper()), _TAKEN_OUT, _TITLE_WORDS)
    return _all_known(title, _NO_PLAN)


def lists_only(title: Any) -> bool:
    """The sheet is the schedules themselves, a legend or the list of drawings, and nothing else: no tag on it is a unit"""
    return _all_known(title, _LISTS | {"INDEX"})


def kind_of_sheet(title: Any) -> str:
    """what a sheet that is no plan (no_plan) is called"""
    ws = set(re.findall(r"[A-Z]+", str(title or "").upper()))
    return next((said for of, said in ((_TAKEN_OUT, "a demolition plan"), ({"RISER", "RISERS"}, "a riser diagram"), ({"DIAGRAM", "DIAGRAMS", "SCHEMATIC", "SCHEMATICS"}, "a diagram"),
                                       ({"DETAIL", "DETAILS"}, "a sheet of details"), ({"ELEVATION", "ELEVATIONS"}, "an elevation"), ({"NOTE", "NOTES", "SPECIFICATION", "SPECIFICATIONS"}, "a sheet of notes"),
                                       ({"COVER", "TITLE"}, "the cover sheet")) if ws & set(of)), "a sheet of schedules")


def drawn_again(title: Any) -> str:
    """What a sheet is called that shows the units of the plans once more: a riser diagram, a diagram, details or an elevation, by a title
    that has nothing else to be a plan of (no_plan); "" for any other sheet"""
    return {"a riser diagram": "riser diagram", "a diagram": "diagram", "a sheet of details": "detail sheet", "an elevation": "elevation"}.get(kind_of_sheet(title), "") if no_plan(title) else ""


def list_head(line: Any, tags: Iterable[str] = ()) -> bool:
    """a legend's or a schedule's head, of the things these tags are ("FAN SCHEDULE", and not "DOOR SCHEDULE")"""
    return _all_known(line, _LISTS, {m.group(0) for t in tags for m in [re.match(r"[A-Z]+", str(t).upper())] if m})


#: what a thing is, by the words schedules use for it: two marks with no such word in common are two things
_WHAT = {w: k for k, ws in {
    "drain": "DRAIN DRAINS", "grille": "GRILLE GRILLES", "register": "REGISTER REGISTERS", "diffuser": "DIFFUSER DIFFUSERS", "louver": "LOUVER LOUVERS",
    "fan": "FAN FANS BLOWER BLOWERS VENTILATOR VENTILATORS EXHAUSTER EXHAUSTERS", "pump": "PUMP PUMPS", "heater": "HEATER HEATERS BOILER BOILERS FURNACE FURNACES",
    "conditioner": "CONDITIONER CONDITIONERS CONDITIONING AIRCONDITIONING PTAC PTACS PTHP CONDENSER CONDENSERS CONDENSING EVAPORATOR EVAPORATORS",
    "damper": "DAMPER DAMPERS", "tank": "TANK TANKS", "valve": "VALVE VALVES", "sprinkler": "SPRINKLER SPRINKLERS", "receptacle": "RECEPTACLE RECEPTACLES",
    "luminaire": "LUMINAIRE LUMINAIRES LIGHTING", "detector": "DETECTOR DETECTORS", "lavatory": "LAVATORY LAVATORIES", "sink": "SINK SINKS", "closet": "CLOSET CLOSETS",
    "tub": "TUB TUBS BATHTUB BATHTUBS", "shower": "SHOWER SHOWERS"}.items() for w in ws.split()}
#: these blow, take or let through air, and stand on no plan of pipes
_OF_AIR = {"grille", "register", "diffuser"}


def what_it_is(*said: Any) -> frozenset:
    got = {_WHAT[w] for t in said for w in re.findall(r"[A-Z]+", str(t or "").upper()) if w in _WHAT}
    return frozenset(got | ({"pump", "conditioner"} if "pump" in got and any(re.search(r"\bHEAT PUMP", str(t or ""), re.I) for t in said) else set()))


def scheduled_as(name: Any, row: Any) -> frozenset:
    """What a schedule says the item of a row is: what the schedule is of ("ROOF DRAIN SCHEDULE"), or else the row's own description, its
    first cell with words. A schedule of connections, motors or loads lists other trades' items and says of none what it is."""
    if re.search(r"\b(?:EQUIP|CONNECT|DISCONNECT|MOTOR|LOAD|POWER|PANEL|CIRCUIT|WIRING|FEEDER|CONTROL)", str(name or ""), re.I):
        return frozenset()
    said = next((c for c in map(str, row[1:]) if re.search(r"[A-Za-z]{3}", c)), "")
    own, there = what_it_is(name), what_it_is(*row[1:])
    return own | there if own else what_it_is(said) and there


#: said of the thing itself, and all that is said: it is there already, comes out, or is another's
_OF_ITSELF = re.compile(r"(?:E\.?T\.?R|EXIST(?:'G|G|ING)?\.?|NOT NEW)(?: TO REMAIN| TO BE REMOVED)?|(?:TO BE )?REMOVED?(?: BY OTHERS)?|BY OTHERS")


def not_a_new_one(line: Any, tag: str) -> bool:
    """The whole line, with the tag's own name taken out of it, says of the thing that it is existing, removed or by others. A line
    with any other word is about something else, or may be ("CONNECT TO EXISTING DUCT", "POWER BY OTHERS")."""
    t = re.sub(rf"(?<![A-Z0-9-]){re.escape(tag.upper())}(?![A-Z0-9-])", " ", re.sub(r"\(E\)", " EXISTING ", str(line or "").upper()))
    return bool(_OF_ITSELF.fullmatch(re.sub(r"[()\s]+", " ", t).strip(" .,:;-*")))


_SYSTEMS = {"DUCT": "duct", "DUCTS": "duct", "DUCTWORK": "duct", "PIPING": "piping"}


def system_of(title: Any) -> str:
    """The one system a whole floor's plan is titled for ("duct", "piping"), or "": the title names none, or both, or is no
    whole floor's. Only two plans of one floor for two systems are known to show the same floor twice; two alike titles may be
    two wings or two buildings."""
    got = {_SYSTEMS[w] for w in re.findall(r"[A-Z]+", str(title or "").upper()) if w in _SYSTEMS}
    return got.pop() if len(got) == 1 and floor_title(title) else ""


# ── print that says nothing about how many ─────────────────────────────────

_NUM = r"\d+(?:[.,]\d+)?"
_UNIT = r"(?:CFM|KW|VAC|HZ|PH|BTUH?|MBH|GPM|GPH|LBS|HP|KVA|MCA|MOCP|AMPS?|TONS?)"
_RATING = re.compile(rf"^(?:{_NUM}{_UNIT}|\d{{2,}}[AVW]|\d{{3}}/\d/60)$")
_RATED = re.compile(rf"^{_UNIT}$")
_INCH = "[\"\u201d\u2033]"
_SIZE = re.compile(rf"^(?:([1-9]\d{{0,2}}){_INCH}?[X\u00d7]([1-9]\d{{0,2}}){_INCH}?|\d{{1,2}}{_INCH}?[\u00d8\u00f8\u2300]|[\u00d8\u00f8\u2300]\d{{1,2}}{_INCH}?|"
                   rf"\d{{1,3}}{_INCH}|\d{{1,3}}'-?\d{{0,2}}{_INCH}?)$")
#: said of a duct whose size stands in the same line: the way it runs, and the floors it comes from
_RUNS = re.compile(r"^(?:UP|DN|DOWN|\d{1,2}FL)$")
_DAMPERS = frozenset("GD MD FD SD VD FSD".split())
_ROOM_SHORT = frozenset("CL CLO CLOS WIC W.I.C KIT".split())
_APT = re.compile(r"^#?\d{1,2}[A-WYZ]$")                    # ("2X" is a number of them)
#: a room whose name may end in a bare number
_NUMBERED = frozenset("BEDROOM BATHROOM BATH STAIR ELEVATOR".split())
_SCALE = re.compile(rf"^SCALE\s*:?\s*[\d/ ]+{_INCH}\s*=\s*\d+'\s*-?\s*\d*{_INCH}?$")
#: what stands in a circle: a drawing's number, a grid line's name
_BUBBLE = re.compile(r"^(?:[A-Z]{1,2}|[A-Z]?\.?\d{1,2}(?:\.\d)?)$")


def _is_size(w: str) -> bool:
    m = _SIZE.match(w)
    return bool(m) and (m.group(1) is None or min(int(m.group(1)), int(m.group(2))) >= 4)        # ("1X2" may be a number of them)


def harmless(line: Any, tags: Iterable[str] = (), big: bool = False) -> bool:
    """Every word of this line of print is known to say nothing about how many a tag stands for, or whether it is there.
    `tags`: the sheet's own tags; `big`: the line is lettered larger than the tags (an apartment's name)."""
    from lib.plan_areas import _NAME_ROOM_WORDS
    ws = [w for w in (x.strip(",;:").rstrip(".") for x in str(line or "").upper().split()) if w]
    tags, sized, before = set(tags), any(_is_size(w) for w in ws), ""
    if not big and sum(len(_APT.findall(w)) for w in ws) > 1:
        return False                                        # ("APT 2A 3A 4A" in small letters: one tag for three apartments)
    for i, w in enumerate(ws):
        room = [p for p in re.split(r"[/&-]", w) if p]
        ok = (w in tags or w in _DAMPERS or _RATING.match(w) or _is_size(w)
              or bool(_RATED.match(w)) and bool(re.fullmatch(_NUM, before))
              or bool(re.fullmatch(_NUM, w)) and i + 1 < len(ws) and bool(_RATED.match(ws[i + 1]))
              or sized and _RUNS.match(w)
              or w in _ROOM_SHORT or bool(room) and all(p in _NAME_ROOM_WORDS and p != "WORK" for p in room)
              or before in _NUMBERED and re.fullmatch(r"\d", w) or before == "room" and re.fullmatch(r"#\d{1,2}|[&/]", w)
              or before in _NUMBERED and re.fullmatch(r"#\d{1,2}|[&/]", w)
              or w == "APT" or w == "#" and before == "APT"
              or _APT.match(w) and before in ("APT", "#", "apt")
              or big and all(_APT.match(p) for p in w.split(",") if p))
        if not ok:
            return False
        before = w if w in _NUMBERED else "room" if room and room[0] in _NAME_ROOM_WORDS else "apt" if _APT.match(w) or "," in w else w
    return True


def head_ok(line: Any, tags: Iterable[str] = ()) -> bool:
    """A line in large letters that is no title of a drawing: a room's or an apartment's name, a scale, a number in a circle"""
    t = re.sub(r"\s+", " ", str(line or "").upper()).strip()
    return bool(_SCALE.match(t) or _BUBBLE.match(t)) or t in ("UP", "DN", "DOWN") or harmless(t, tags, big=True)


# ── the lines of a sheet, and the ones that belong to a tag ────────────────

class Near:
    """Which of many boxes stand near one: a sheet has a thousand pieces of print and a hundred tags"""

    def __init__(self, boxes: Iterable[Sequence[float]], cell: float = 60.0):
        self.cell, self.at = cell, {}
        for i, b in enumerate(boxes):
            for k in self._cells(b, 0.0):
                self.at.setdefault(k, []).append(i)

    def _cells(self, b: Sequence[float], reach: float) -> Iterable[Tuple[int, int]]:
        x0, y0, x1, y1 = (int((v + d) // self.cell) for v, d in zip(b[:4], (-reach, -reach, reach, reach)))
        return ((x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))

    def __call__(self, b: Sequence[float], reach: float) -> List[int]:
        """the numbers, in their order, of every box no further than `reach` from `b` (and of some that are)"""
        return sorted({i for k in self._cells(b, reach) for i in self.at.get(k, ())})


def lines(words: Iterable[Sequence[Any]]) -> List[Tuple[str, float, Box]]:
    """[(text, letter height, box)] of the sheet's words, as rows_of() puts them together"""
    return [r[:3] for r in rows_of(words)]


def rows_of(words: Iterable[Sequence[Any]]) -> List[Tuple[str, float, Box, List[Tuple[str, Box]]]]:
    """[(text, letter height, box, its words)] of the sheet's words ((text, x0, top, x1, bottom, direction)), each way they are written:
    a word is on another's line when it is lettered at its size, stands level with it and no further than a space or two off."""
    turn = {"btt": lambda b: (-b[3], b[0], -b[1], b[2]), "ttb": lambda b: (b[1], -b[2], b[3], -b[0])}
    by: dict = {}
    for w in words:
        b = tuple(float(v) for v in w[1:5])
        d = str(w[5]) if len(w) > 5 else "ltr"
        by.setdefault(d, []).append((turn[d](b) if d in turn else b, str(w[0]), b))
    out: List[Tuple[str, float, Box, List[Tuple[str, Box]]]] = []
    for ws in by.values():
        rows: List[List[Any]] = []
        level: Dict[int, List[int]] = {}                    # the rows by where the top of their last word is
        for v, t, b in sorted(ws, key=lambda x: (x[0][0], x[0][1])):
            h = max(v[3] - v[1], 0.1)
            near = sorted({i for k in range(int((v[1] - 0.6 * h) // 4), int((v[1] + 0.6 * h) // 4) + 1) for i in level.get(k, ()) if i >= len(rows) - 400}, reverse=True)
            i = next((i for i in near for r in [rows[i]] if -h <= v[0] - r[2][2] <= 1.2 * max(h, r[1]) and max(h, r[1]) <= 1.2 * min(h, r[1])
                      and abs(v[1] - r[2][1]) + abs(v[3] - r[2][3]) <= 0.6 * h), None)
            level.setdefault(int(v[1] // 4), []).append(len(rows) if i is None else i)
            if i is None:
                rows.append([t, h, v, b, [(t, b)]])
            else:
                r = rows[i]
                r[0], r[2] = f"{r[0]} {t}", v
                r[4].append((t, b))
                r[3] = (min(r[3][0], b[0]), min(r[3][1], b[1]), max(r[3][2], b[2]), max(r[3][3], b[3]))
        out += [(r[0], r[1], r[3], r[4]) for r in rows]
    return out


#: print this near a tag (in the tag's text heights) belongs to it: level with it, or on the lines over and under it
LEVEL_REACH, REACH = 3.0, 1.5
#: ... and so does the next line under or over one that does
NEXT_LINE = 0.9


def _gaps(a: Box, b: Box, across: bool) -> Tuple[float, float]:
    dx, dy = max(a[0] - b[2], b[0] - a[2]), max(a[1] - b[3], b[1] - a[3])
    return (dx, dy) if across else (dy, dx)


def belongs(tag: Box, others: Sequence[Tuple[str, float, Box]]) -> List[Tuple[str, float, Box]]:
    """the lines of print that belong to the tag at `tag`; `others`: the sheet's lines, the tags left out"""
    across = tag[2] - tag[0] >= tag[3] - tag[1]
    h = max(0.1, min(tag[2] - tag[0], tag[3] - tag[1]))
    near = [ln for ln in others if max(_gaps(tag, ln[2], True)) <= 12 * h]
    got = []
    for ln in near:
        along, off = _gaps(tag, ln[2], across)
        if along <= REACH * h and off <= REACH * h or along <= LEVEL_REACH * h and off <= -0.3 * h:
            got.append(ln)
    i, has = 0, {id(ln) for ln in got}
    near = [ln for ln in near if ln[1] <= 1.2 * h]
    while i < len(got):
        for ln in near:
            if id(ln) in has:
                continue
            along, off = _gaps(got[i][2], ln[2], across)
            if along <= 0 and off <= NEXT_LINE * min(ln[1], got[i][1]):
                got.append(ln)
                has.add(id(ln))
        i += 1
    return got


# ── what a sheet's notes say of its equipment ──────────────────────────────

#: things a tag may stand for, as a note calls them
_THINGS = re.compile(r"\b(?:UNITS?|HEATERS?|EQUIPMENT|FANS?|CONDENSERS?|CONDITIONERS?|HANDLERS?|PUMPS?|BOILERS?|FURNACES?)\b")
#: said of them, their tags are not one new thing each
_NOT_ONE = re.compile(r"\bEXISTING\b|\bEXIST\b|\(E\)|\bNOT NEW\b|\bRE-?USED?\b|\bREMOVED?\b|\bRELOCATED?\b|\bFUTURE\b|\bBY OTHERS\b|\bNOT IN CONTRACT\b|"
                      r"\bTYP(?:ICAL)? (?:OF|FOR)\b|\bREPRESENTS?\b")


def _sentences(rows: Sequence[Tuple[str, float, Box]]) -> List[str]:
    """the sentences of a sheet's print, a note that goes on over several lines read as one"""
    left = sorted((r for r in rows if r[2][2] - r[2][0] >= r[2][3] - r[2][1]), key=lambda r: (r[2][1], r[2][0]))
    notes: List[List[Any]] = []
    at: Dict[int, List[int]] = {}                           # the notes by where their last line begins
    for t, h, b in left:
        near = () if re.match(r"\s*\(?(?:\d{1,2}|[A-Z])[.)]", t) else sorted(
            {i for k in range(int((b[0] - 4 * h) // 40), int((b[0] + 4 * h) // 40) + 1) for i in at.get(k, ()) if i >= len(notes) - 200}, reverse=True)
        i = next((i for i in near for n in [notes[i]] if -0.5 * h <= b[1] - n[2][3] <= 1.2 * h and abs(b[0] - n[2][0]) <= 4 * h
                  and max(h, n[1]) <= 1.2 * min(h, n[1])), None)
        at.setdefault(int(b[0] // 40), []).append(len(notes) if i is None else i)
        if i is None:
            notes.append([t, h, b])
        else:
            notes[i][0], notes[i][2] = f"{notes[i][0]} {t}", b
    return [x for n in notes for x in re.split(r"[.;]\s+", re.sub(r"\bTYP\.", "TYP", re.sub(r"\s+", " ", n[0].upper()))) if x]


def note_against(rows: Sequence[Tuple[str, float, Box]], tags: Iterable[str]) -> str:
    """The sentence of the sheet's notes that says its equipment is existing, not new, by others or typical of several, "" for
    none: a word of the closed list in one sentence with one of the sheet's tags, a tag's letters, or what such things are called"""
    kinds = {re.match(r"[A-Z]+", t).group(0) for t in tags if re.match(r"[A-Z]{2,}", t)}
    named = re.compile(r"(?<![A-Z0-9])(?:" + "|".join(sorted(map(re.escape, set(tags) | kinds | {k + "S" for k in kinds}), key=len, reverse=True))
                       + r")(?![A-Z0-9])") if kinds else None
    return next((x for x in _sentences(rows) if _NOT_ONE.search(x) and (_THINGS.search(x) or named and named.search(x))), "")
