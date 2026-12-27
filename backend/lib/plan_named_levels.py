"""Floor heights from the plainest mark a section prints: a floor's NAME beside its ELEVATION, and nothing else.

lib.plan_floor_to_floor reads a mark that proves itself: a name, an elevation AND the height above the datum, or an
elevation whose every step the sheet dimensions. Many sets print less - 2ND FLOOR <83.25'>, ROOF over (116.25'), 3RD FL.
EL. +23'-6" - on one line or stacked, in any bracket. This module reads those, and is asked only when the forms above
found no section. One number beside a name proves nothing by itself, so nothing is stated unless it is PROVEN:

  A NAME IS A FLOOR ONLY WHEN EVERY WORD OF IT IS (`floor_of`, a closed vocabulary): 2ND FLOOR, FLOOR 2, CELLAR, ROOF
  LEVEL. The top of a parapet, a curb, a ceiling, a survey spot, a base plane is none, and neither is a name with one word
  more than the vocabulary holds. A level of the EXISTING building, or of the one next door, is never this building's.

  A PAIR IS PRINTED AS ONE: in one piece of text, or two pieces that stand on one baseline or one right over the other,
  each the other's nearest and no second one nearly as near.

  A SHEET MAY NOT CONTRADICT ITSELF: one elevation for a floor, and the floors in the order of the building.

  EVERY STEP IS PROVEN BY ITSELF: both its marks are printed again elsewhere (another sheet, or another place on this one)
  with the same name and value, or a dimension printed between the two marks, the way
  they are stacked, is their difference. A storey taller than
  TALL_IN, and elevations printed to a tenth of a foot only, need the dimension. A step with a floor missing in it, or with a
  level in it whose name was not understood, is not stated: only that one.

  THE SHEETS MAY NOT DISAGREE: another sheet that prints the same floor at another elevation withholds every figure, unless
  all it prints is shifted by one amount (another datum), or it contradicts itself and is no section or elevation (a riser
  diagram that repeats one figure at every floor)."""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib.plan_floor_to_floor import dimension_inches, feet_inches, level_label, level_token
from lib.plans.level_suggestion import floor_number

#: a storey of this set: from floor to floor at least and at most this, in inches ...
STOREY_IN = (Fraction(78), Fraction(288))
#: ... and one taller than this is stated only where a printed dimension says so (two storeys with the mark between
#: them not read are never taken for one)
TALL_IN = Fraction(180)
#: two places on one sheet are two printings of a mark when they are this far apart (points)
APART_PT = 72.0
#: a level whose name was not understood is another way of naming a floor that is read when it is this near it (feet)
SAME_FLOOR_FT = Fraction(2)

_ORD = (r"(?:\d{1,2}(?:ST|ND|RD|TH)|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH)")
_FL = r"(?:FLOOR|FLR\.?|FL\.?)"
_FLOOR_NAME = re.compile(
    r"(?:(?:NEW|PROPOSED)\s+)?(?:"
    rf"{_ORD}\s+{_FL}(?:\s+LEVEL)?|(?P<n>FLOOR\s+(?P<num>\d{{1,2}}))"
    r"|GROUND\s+(?:FLOOR|LEVEL)|(?:SUB[\s-]?)?(?:CELLAR|BASEMENT)(?:\s+(?:FLOOR|LEVEL))?"
    r"|MEZZANINE(?:\s+(?:FLOOR|LEVEL))?|(?:MAIN\s+)?ROOF(?:\s+LEVEL)?|BULKHEAD)")
#: another building's level, or this one's before the work
_NOT_OURS = re.compile(r"(?<![A-Z])(?:EXIST(?:ING|'G|G)?|EXG|EX|ADJ(?:ACENT|OINING)?|NEIGHBOU?R(?:ING|'S)?)(?![A-Z])|\(E\)|^E\.?\s")
#: words of a height that is no floor's: what it names stands on, under or over a floor
_NO_FLOOR = re.compile(r"(?<![A-Z])(?:T\.?\s?O\.?|B\.?\s?O\.?|TO[A-Z]|TOP|BOTTOM|UNDERSIDE|PARAPET|CURB|SLOPE|GRADE|SIDEWALK|CEILINGS?|CLG|SILL|HEAD|"
                       r"LINTEL|WINDOWS?|DOORS?|STEEL|BEAMS?|COPING|RAILING|PLANE|PIT|LANDING|FOOTING|WATER|FIN(?:ISHED|ISH|\.)?|SLAB|JOISTS?)(?![A-Z])")
_LEVEL_WORD = re.compile(r"(?<![A-Z])(?:FLOOR|FLR|FL|LEVEL|LVL|STOR(?:E?Y|IES)|CELLAR|BASEMENT|MEZZ[A-Z]*|PENTHOUSE|PH|ROOF|BULKHEAD|ATTIC|LOFT)(?![A-Z])")

_NUM = (r"(?:(?P<sg>[+\-\u00b1])\s*)?(?:(?P<ft>\d{1,3})\s*['\u2019\u2032]\s*-?\s*(?P<in>\d{1,2})(?:\s+(?P<fn>\d{1,2})/(?P<fd>\d{1,2}))?\s*[\"\u201d\u2033]"
        r"|(?P<e>\d{1,4}\.(?P<dec>\d{1,3}))\s*(?P<mark>['\u2019\u2032]|FT\.?|FEET)?)")
_ELEV = r"(?P<el>(?<![A-Z.])EL(?:EV(?:ATION)?)?\b\.?\s*[:=]?\s*)?(?P<open>[<(\[{])?\s*" + _NUM + r"\s*(?P<close>[>)\]}])?"
_HEIGHT_TAIL = r"(?:\s+[(]?[+\-\u00b1]?\s*\d{1,3}\s*'\s*-\s*\d{1,2}(?:\s+\d{1,2}/\d{1,2})?\s*\"[)]?)?"
_NAME = r"(?P<name>[A-Z0-9(][A-Z0-9.&/'\- ()]{0,38}?)"
_NAME_FIRST = re.compile(_NAME + r"\s*(?::\s*)?" + _ELEV + _HEIGHT_TAIL)
_ELEV_FIRST = re.compile(_ELEV + r"\s*" + _NAME)
_ELEV_ALONE = re.compile(_ELEV + _HEIGHT_TAIL)
_PAIRS = {"<": ">", "(": ")", "[": "]", "{": "}"}

#: Query text (Mongo) of a row that prints an elevation this module may read. The signs stand in it themselves: Mongo's own regular
#: expressions refuse the \u.... that Python's take ...
QUERY = (r"\d{1,4}\.\d{1,3}\s*(['" "\u2019\u2032" r">)\]}]|FT)|[+\-" "\u00b1" r"]\s*\d{1,3}\s*['" "\u2019\u2032" r"]\s*-?\s*\d{1,2}"
         r"|\bEL(EV(ATION)?)?\b\.?\s*[:=]?\s*[<(\[{]?\s*[+\-]?\s*\d")
#: ... and of the rows of such a page that name its floors and dimension its storeys
CONTEXT_QUERY = r"^\s*(-?\d{1,3}\s*'\s*-\s*\d{1,2}(\s+\d{1,2}/\d{1,2})?\s*\"|[A-Za-z0-9(][A-Za-z0-9 .&/'()\-]{0,38})\s*$"
_SECTION = re.compile(r"\bSECTIONS?\b", re.I)
#: a sheet of the building as it stood, or of what is taken down: its floors are not this building's
_OLD_BUILDING = re.compile(r"\b(?:EXIST(?:ING|'G|G)?|DEMO(?:LITION)?|REMOVALS?)\b", re.I)
_ELEVATION = re.compile(r"\bELEVATIONS?\b", re.I)


def _said(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().upper()


def floor_of(name: str) -> Optional[str]:
    """The level token of a name that is a floor's and nothing more: 2ND FLOOR, FLOOR 2, CELLAR. None otherwise."""
    m = _FLOOR_NAME.fullmatch(_said(name))
    if not m:
        return None
    if m.group("num"):
        n = int(m.group("num"))
        return f"FLOOR_{n}" if 1 <= n <= 60 else None
    return level_token(re.sub(r"^(?:NEW|PROPOSED)\s+|^MAIN\s+(?=ROOF)", "", _said(name)))


def kind_of(name: str) -> str:
    """"floor", "not ours", "no floor" (a height of something else), "unread" (it names a level in words not known here) or
    "none"."""
    n = _said(name)
    if not n:
        return "none"
    if _NOT_OURS.search(n):
        return "not ours"
    if floor_of(n):
        return "floor"
    if _NO_FLOOR.search(n):
        return "no floor"
    return "unread" if _LEVEL_WORD.search(n) else "none"


def _elevation(m) -> Optional[Tuple[Fraction, Fraction]]:
    """(feet, the step it is printed to in feet), or None when the figure is not plainly an elevation: a decimal needs its foot
    mark, a bracket or EL.; feet and inches need a sign or EL. (without one they are a dimension)."""
    if bool(m.group("open")) != bool(m.group("close")) or (m.group("open") and _PAIRS[m.group("open")] != m.group("close")):
        return None
    sign = -1 if m.group("sg") == "-" else 1
    if m.group("e"):
        if not (m.group("mark") or m.group("open") or m.group("el")):
            return None
        return sign * Fraction(m.group("e")), Fraction(1, 10 ** len(m.group("dec")))
    if not (m.group("sg") or m.group("el")) or int(m.group("in")) > 11:
        return None
    part = Fraction(0)
    if m.group("fd"):
        if not 0 < int(m.group("fn")) < int(m.group("fd")):
            return None
        part = Fraction(int(m.group("fn")), int(m.group("fd")))
    return sign * (int(m.group("ft")) + (int(m.group("in")) + part) / 12), Fraction(1, 200)


def read_mark(text: Any) -> Optional[Tuple[str, Optional[Tuple[Fraction, Fraction]]]]:
    """(name, (feet, step)) of ONE piece of text that is a mark and nothing else; the name is "" for an elevation alone. None
    for any other text."""
    t = _said(text)
    m = _ELEV_ALONE.fullmatch(t)
    if m:
        e = _elevation(m)
        return ("", e) if e else None
    for rx in (_NAME_FIRST, _ELEV_FIRST):
        m = rx.fullmatch(t)
        if m:
            e = _elevation(m)
            if e and re.search(r"[A-Z]", m.group("name")):
                return m.group("name").strip(" :-"), e
    return None


def _box(r: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    b = r.get("bbox")
    return tuple(float(v) for v in b) if b and len(b) == 4 else None


def _apart(name: Sequence[float], elev: Sequence[float]) -> Optional[Tuple[int, float]]:
    """(0 on one baseline | 1 one over the other, the gap) between a name and an elevation, or None when they are not
    printed as a pair. The first lines are compared: an elevation may carry its height above the datum under it."""
    h = name[3] - name[1]
    if h <= 0 or name[2] - name[0] < h:                    # text up the sheet: its place beside another is not read here
        return None
    if abs(name[1] - elev[1]) <= 0.35 * h:
        gap = max(elev[0] - name[2], name[0] - elev[2])
        return (0, max(gap, 0.0)) if -0.5 * h <= gap <= 2.5 * h else None
    if min(name[2], elev[2]) - max(name[0], elev[0]) > 0:
        gap = max(elev[1] - name[3], name[1] - elev[3])
        return (1, max(gap, 0.0)) if -0.35 * h <= gap <= 0.8 * h else None
    return None


def _qualifies(word: Sequence[float], name: Sequence[float]) -> bool:
    """Whether a word printed by itself is the first part of a name: right before it on its line, or on the line over it."""
    h = min(name[3] - name[1], word[3] - word[1])
    if h <= 0:
        return False
    if abs(word[1] - name[1]) <= 0.35 * h:
        return -0.5 * h <= name[0] - word[2] <= 1.5 * h
    return min(name[2], word[2]) - max(name[0], word[0]) > 0 and -0.35 * h <= name[1] - word[3] <= 0.8 * h


def read_page(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """{"marks": {token: {name, token, ft, step, at: [(x, y, printed across the sheet)]}}, "unread": [(ft, name)], "dims": [(inches, x, y, printed up the sheet)], "seen":
    {token of every floor it names, with an elevation or not}, "why"} of
    ONE page's records. `why`: the page contradicts itself, and none of its marks is one."""
    got: List[Tuple[str, Tuple[Fraction, Fraction]]] = []
    names, elevs, dims, apart = [], [], [], []
    places: List[Optional[Tuple[float, float, float, float]]] = []
    for r in rows or []:
        q, b = r.get("quote"), _box(r)
        if str(q or "").startswith("TABLE"):
            continue
        inches = dimension_inches(q)
        if inches is not None:
            if b:
                dims.append((inches, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[3] - b[1] > b[2] - b[0]))
            continue
        m = read_mark(q)
        if m and m[0]:
            got.append((m[0], m[1]))
            places.append(b)
        elif m and b:
            elevs.append((m[1], b))
        elif b and len(_said(q)) <= 40 and re.search(r"[A-Z]", _said(q)):
            names.append((_said(q), b))                    # any words: an elevation stands beside what it is the height of
            if kind_of(q) in ("not ours", "no floor") and not _LEVEL_WORD.search(_said(q)):
                apart.append(b)
    near: Dict[Tuple[str, int], List[Tuple[Tuple[int, float], int]]] = {}
    for i, (_n, nb) in enumerate(names):
        for j, (_e, eb) in enumerate(elevs):
            d = _apart(nb, eb)
            if d is not None:
                near.setdefault(("n", i), []).append((d, j))
                near.setdefault(("e", j), []).append((d, i))

    def nearest(key) -> Optional[int]:
        c = sorted(near.get(key) or [])
        if len(c) > 1 and c[1][0][0] == c[0][0][0] and c[1][0][1] < 2 * c[0][0][1] + 2.0:
            return None                                    # two as near as each other: which is meant is not printed
        return c[0][1] if c else None

    for i, (n, nb) in enumerate(names):
        j = nearest(("n", i))
        if j is not None and nearest(("e", j)) == i:
            got.append((n, elevs[j][0]))
            places.append(nb)
    marks: Dict[str, Dict[str, Any]] = {}
    unread: List[Tuple[Fraction, str]] = []
    why = None
    for (name, (ft, step)), box in zip(got, places):
        kind = kind_of(name)
        if kind == "floor" and box and any(_qualifies(a, box) for a in apart):
            continue                                       # EXIST or T.O. printed as a line of its own before the name
        if kind == "unread":
            unread.append((ft, name))
        if kind != "floor":
            continue
        token = floor_of(name)
        have = marks.setdefault(token, {"name": _said(name), "token": token, "ft": ft, "step": step, "at": []})
        if not _same(have["ft"] - ft, have["step"], step) and why is None:
            why = f"{have['name']} is marked at {_feet(have)} and at {_feet({'ft': ft, 'step': step})}"
        if box:                                            # (a row stored with no place is no second printing)
            have["at"].append(((box[0] + box[2]) / 2, box[1], box[2] - box[0] > box[3] - box[1]))
    order = sorted(marks.values(), key=lambda m: m["ft"])
    if why is None:
        for lo, hi in zip(order, order[1:]):
            a, b = _rank(lo["token"]), _rank(hi["token"])
            if lo["ft"] == hi["ft"] or (a is not None and b is not None and a >= b):
                why = f"{lo['name']} is marked at {_feet(lo)} and {hi['name']} at {_feet(hi)}"
                break
        ranked = [r for r in (_rank(m["token"]) for m in order) if r is not None]
        if why is None and ranked != sorted(ranked):
            why = "its floors are not marked in the order of the building"
    seen = {floor_of(n) for n, _b in names} | set(marks)
    return {"marks": marks, "unread": sorted(set(unread)), "dims": dims, "why": why, "seen": seen - {None}}


def _same(off: Fraction, *steps: Fraction) -> bool:
    """Whether two printings this far apart are one figure: exactly, or, printed to different decimals, as one rounds the other."""
    return off == 0 or (len(set(steps)) > 1 and abs(off) < max(steps))


def _feet(m: Dict[str, Any]) -> str:
    digits = {Fraction(1, 10): 1, Fraction(1, 100): 2, Fraction(1, 1000): 3}.get(m["step"])
    return f"{float(m['ft']):.{digits}f}'" if digits else feet_inches(m["ft"] * 12)


_LOW = {"SUB_CELLAR": -2, "CELLAR": -1}


def _rank(token: str) -> Optional[int]:
    """Where a level stands among the floors: None for a mezzanine, which may stand over any of them."""
    n = floor_number(token)
    return n if n is not None else {**_LOW, "GROUND": 0, "ROOF": 1000, "BULKHEAD": 1001}.get(token)


def _missing_between(lo: str, hi: str, seen=()) -> bool:
    """Whether the names say a floor stands between the two: their own, or that of a floor the sections name (`seen`)."""
    a, b = _rank(lo), _rank(hi)
    if a is not None and b is not None and any(a < r < b for r in map(_rank, seen) if r is not None):
        return True
    a, b = floor_number(lo), floor_number(hi)
    if b is None:
        return lo in _LOW and hi in ("ROOF", "BULKHEAD") or (lo not in ("ROOF", "MEZZANINE") and hi == "BULKHEAD") or (lo == "SUB_CELLAR" and hi == "GROUND")
    if a is not None:
        return b != a + 1
    if lo == "GROUND":
        return b not in (1, 2)
    return lo == "SUB_CELLAR" or (lo == "CELLAR" and b != 1)


def _step(lo: Dict[str, Any], hi: Dict[str, Any], page: Dict[str, Any], again) -> Tuple[Optional[Fraction], str]:
    """(inches from floor to floor, "") when the step is proven, or (None, why not)."""
    by = (hi["ft"] - lo["ft"]) * 12
    tol = max(lo["step"], hi["step"]) * 12
    pair = f"{lo['name']} {_feet(lo)} to {hi['name']} {_feet(hi)}"
    printed = set()
    for inches, x, y, upright in page["dims"]:
        for ax, ay, across in lo["at"]:
            for bx, by_, across_ in hi["at"]:
                # between the two marks and printed the way the levels are stacked, which is square to their names (a
                # room's width is printed along them)
                a, b, c = (ay, by_, y) if across else (ax, bx, x)
                if across == across_ == upright and min(a, b) <= c <= max(a, b) and abs(inches - by) <= tol:
                    printed.add(inches)
    if len(printed) == 1:
        return printed.pop(), ""
    if tol >= 1:
        return None, f"{pair} is printed to a tenth of a foot, and no dimension between them says the height"
    if by > TALL_IN:
        return None, f"{pair} is {feet_inches(Fraction(round(by * 8), 8))}, and no dimension between them says one floor is that tall"
    if again(lo) and again(hi):
        half = Fraction(round(by * 2), 2)
        return (half if abs(half - by) <= tol else Fraction(round(by * 8), 8)), ""
    return None, f"{pair} is printed once, and no dimension between them says the same height"


def _title(p: Dict[str, Any]) -> int:
    t = str(p.get("sheet_title") or "")
    return 0 if _SECTION.search(t) else 1 if _ELEVATION.search(t) else 2


def _where(p: Dict[str, Any]) -> str:
    return str(p.get("sheet_number") or p.get("file_name") or "?")


def levels(pages: Dict[str, Sequence[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """{"section": the page's first record, "derived": as plan_floor_to_floor.derive gives it, "conflicting", "agreeing"} from the
    records of the current pages, {page id: rows}; or None when no section or elevation prints two floors with an elevation.
    `derived["why"]` says why marks that were found are not used."""
    read = {k: dict(read_page(rs), first=rs[0]) for k, rs in pages.items() if rs and not _OLD_BUILDING.search(str(rs[0].get("sheet_title") or ""))}
    drawn = [(k, p) for k, p in read.items() if _title(p["first"]) < 2 and len(p["marks"]) >= 2]
    if not drawn:
        return None
    k, page = min(drawn, key=lambda kp: (bool(kp[1]["why"]), -len(kp[1]["marks"]), _title(kp[1]["first"]), _where(kp[1]["first"]), kp[0]))
    marks = sorted(page["marks"].values(), key=lambda m: m["ft"])
    out = {"section": page["first"], "conflicting": [], "agreeing": [],
           "derived": {"levels": [], "intervals": [], "unread": [], "why": None}}

    def refuse(why: str) -> Dict[str, Any]:
        out["derived"].update(levels=[_level(m, Fraction(round((m["ft"] - marks[0]["ft"]) * 96), 8)) for m in marks], intervals=[], unread=[], why=why)
        return out
    if page["why"]:
        return refuse(page["why"])
    others = {j: p for j, p in read.items() if j != k and p["marks"]}
    witnesses, between = {}, []
    for j, p in sorted(others.items()):
        where = _where(p["first"])
        if p["why"]:
            if _title(p["first"]) < 2:
                out["conflicting"].append(f"{where}: {p['why']}")
            continue
        shared = [(m, page["marks"][t]) for t, m in p["marks"].items() if t in page["marks"]]
        differ = [(m, own) for m, own in shared if not _same(m["ft"] - own["ft"], m["step"], own["step"])]
        shift = shared[0][0]["ft"] - shared[0][1]["ft"] if shared else 0
        if differ and not (len(differ) == len(shared) >= 2 and all(_same(m["ft"] - own["ft"] - shift, m["step"], own["step"]) for m, own in shared)):
            m, own = differ[0]
            out["conflicting"].append(f"{where} prints {m['name']} at {_feet(m)}, {_where(page['first'])} at {_feet(own)}")
            continue
        if shared and not differ:
            if where != _where(page["first"]):             # (the same sheet issued twice is printed once)
                witnesses[j] = p
            out["agreeing"].append(where)
            between += [(m["ft"], m["name"]) for t, m in p["marks"].items() if t not in page["marks"]]
    out["agreeing"] = sorted(set(out["agreeing"]))
    if out["conflicting"]:
        return refuse(", and ".join(out["conflicting"][:3]))

    def again(m: Dict[str, Any]) -> bool:
        if any(m["token"] in p["marks"] for p in witnesses.values()):
            return True
        return any(abs(a[0] - b[0]) >= APART_PT for a in m["at"] for b in m["at"])
    seen = set().union(*(p["seen"] for p in [page, *witnesses.values(), *(p for _k, p in drawn)]))
    adrift = "MEZZANINE" in seen and "MEZZANINE" not in page["marks"]         # it stands over some floor, and which is not read
    height, steps, open_ = Fraction(0), [], []
    lv = [_level(marks[0], height)]
    for lo, hi in zip(marks, marks[1:]):
        by = (hi["ft"] - lo["ft"]) * 12
        if not STOREY_IN[0] <= by <= STOREY_IN[1] and not _missing_between(lo["token"], hi["token"], seen):
            return refuse(f"{lo['name']} {_feet(lo)} to {hi['name']} {_feet(hi)} is {feet_inches(Fraction(round(by * 8), 8))}, which is no storey's height")
        stray = [(e, n) for e, n in page["unread"] + between if lo["ft"] + SAME_FLOOR_FT < e < hi["ft"] - SAME_FLOOR_FT]
        inches, why = None, ""
        if _missing_between(lo["token"], hi["token"], seen):
            why = f"no elevation was read for the floors between {lo['name']} and {hi['name']}"
        elif adrift and by > TALL_IN:
            why = f"no elevation was read for the mezzanine, and {lo['name']} to {hi['name']} is taller than one floor"
        elif stray:
            why = f"a level between them ({stray[0][1]} {float(stray[0][0]):.2f}') could not be read as a floor"
        else:
            inches, why = _step(lo, hi, page, again)
        height += inches if inches is not None else Fraction(round(by * 8), 8)
        lv.append(_level(hi, height))
        if inches is None:
            open_.append({"from": lo["name"], "to": hi["name"], "why": why})
        else:
            steps.append({"from": lo["name"], "to": hi["name"], "inches": inches, "from_token": lo["token"], "to_token": hi["token"],
                          "text": feet_inches(inches)})
    if not steps:
        return refuse(open_[0]["why"])
    out["derived"].update(levels=lv, intervals=steps, unread=open_)
    return out


def _level(m: Dict[str, Any], height: Fraction) -> Dict[str, Any]:
    return {"name": m["name"], "token": m["token"], "elevation_ft": m["ft"], "height_in": height, "text": f"{m['name']} {_feet(m)}"}


def page_marks(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The marks one page prints, as plan_floor_to_floor.page_marks gives them (no height above a datum: none is printed)."""
    p = read_page(rows)
    return [] if p["why"] else [dict(_level(m, Fraction(0)), height_in=None) for m in p["marks"].values()]


def may_hold(rows: Sequence[Dict[str, Any]]) -> bool:
    """Whether a page of these elevation rows may state a height or witness one: a section, an elevation, or a sheet that prints
    a floor's name with its elevation in one piece, or two elevations by themselves."""
    if rows and _title(rows[0]) < 2:
        return True
    got = [read_mark(r.get("quote")) for r in rows]
    return any(m and m[0] and kind_of(m[0]) == "floor" for m in got) or sum(1 for m in got if m and not m[0]) >= 2


__all__ = ["QUERY", "CONTEXT_QUERY", "floor_of", "kind_of", "read_mark", "read_page", "levels", "page_marks", "may_hold", "level_label"]
