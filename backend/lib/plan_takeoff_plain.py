"""The plain "What to order" list, from the takeoff's own lines (pure: no database, no PDF).

The reader is a contractor with no BIM or CAD background, possibly reading
English as a second language. This module changes WORDS, ORDER and LAYOUT only:
every quantity here is a quantity (or a per-set total) the detailed sheets of
the same file already carry; nothing is added, re-measured or re-rounded.

    plain(takeoff, height=...)   -> Plain(rows, not_checked, sets)
    which_set(label)             -> "filed" | "latest"
    SET_NAME                     {"filed": "City-filed drawings", "latest": "Latest drawings"}
    html(plain, project_name=..., generated=...)   the page the PDF is made from

Two drawing sets are never added together: every row names its set, and a file
can be cut to one set (`only_set`).
"""
from __future__ import annotations

import html as _html
import re
from collections import OrderedDict, defaultdict
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

SET_NAME = {"filed": "City-filed drawings", "latest": "Latest drawings"}
SET_ORDER = ("latest", "filed")

#: the old trade names -> the words on the plain page
TRADE_NAME = OrderedDict([
    ("Doors & windows", "Doors and windows"),
    ("Equipment", "Equipment"),
    ("Roof drains", "Roof drains"),
    ("Areas", "Room areas"),
    ("Walls", "Walls"),
    ("Plumbing", "Plumbing"),
    ("Plumbing stacks", "Plumbing pipes (stacks)"),
    ("Structure", "Structure"),
])

UNIT_NAME = {"ea": "each", "sq ft": "SF", "SF": "SF", "LF": "LF", "ids": "each", "Floor locations": "each"}

#: how a unit is WRITTEN on the page and the sheets; the stored unit stays LF / SF
SHOWN_UNIT = {"LF": "feet", "SF": "sq ft"}


def shown_unit(u: str) -> str:
    return SHOWN_UNIT.get(u, u)


INTRO = ("How many of each thing the drawings show, for the whole building. A row says Yes only when every floor "
         "of it could be counted; otherwise it says Not counted and names the floors left out. "
         "A red or yellow box means something needs your attention.")
CAVEAT_TITLE = "Check this line"

_WALL_BASIS = {
    "Gross LF (framing, plus headers)": "Wall length (doors included)",
    "Gross LF (measured wall runs)": "Wall length (doors included; some door headers not counted)",
    "Net LF (sheetrock)": "Wall length (doors taken out)",
    "Openings matched (LF)": "Door and window widths taken out",
    "Gross SF (framing, plus headers)": "Wall area (doors included)",
    "Gross SF (measured wall runs)": "Wall area (doors included; some door headers not counted)",
    "Net SF (sheetrock)": "Wall area (doors taken out)",
}
_STACK_ITEM = {
    "Distinct stack IDs located": "Pipe stacks found (each numbered stack once)",
    "Stack-floor locations (a riser counted once per floor)": "Pipe stack positions (every floor counted)",
}


FLOORS = ("1", "2", "3", "4", "Mezz", "Roof")      # the usual order; the columns come from the takeoff, not from this list

#: a count read from tag symbols on a plan that draws no door or window layers (lib.plan_takeoff_export.SYMBOL_COUNT_NOTE)
PLACEMENT_CAVEAT = "count confirmed from tag symbols; placement not proven"
_PERSON_SAYS = re.compile(r"counted by [^;:]+: confirmed by a person from the drawing(?: \(typical floor[^)]*\))?")
_COVERED_SAYS = re.compile(r"door type \S+ from the drawing's own text \(covered on the printed sheet\); door confirmed by [^;:()]*[^;:() ]")
NOT_COUNTED = "Not counted for the whole building"
NOT_COUNTED_CELL = "not counted"


ALL_TAGS = "(all)"
AT_LEAST_WHY = "At least this many - some tags on the drawing could not be read"
AT_LEAST_NAME = " (at least)"


class Item(NamedTuple):
    set_key: str            # "filed" | "latest"
    trade: str              # plain trade name
    what: str               # the item, in plain words
    qty: Optional[float]    # the whole building; None when the item is not checked
    unit: str               # each | LF | SF
    checked: bool
    why: str                # "" when checked
    floors: Tuple[Tuple[str, float], ...] = ()   # (floor, qty) the total is the sum of
    minimum: bool = False   # "at least": some tags on the drawing could not be read
    caveat: str = ""        # a checked number that still carries a plain warning
    not_counted: Tuple[str, ...] = ()   # floors the drawings refused for this item: "not counted", never a blank
    minimum_why: str = ""   # why it is "at least", per row; "" falls back to AT_LEAST_WHY (tags could not be read)

    @property
    def checked_text(self) -> str:
        if self.minimum:
            return self.minimum_why or AT_LEAST_WHY
        if self.checked:
            return f"Yes - {self.caveat}" if self.caveat else "Yes"
        return self.why if self.why.startswith(("Not checked", "Not given", NOT_COUNTED)) else f"No - {self.why}"


class NotChecked(NamedTuple):
    set_key: str
    trade: str
    what: str               # a short plain reason
    count: int
    kind: str = "gap"      # "gap": items left out of a total; "sf": the wall square feet line
    noun: Tuple[str, str] = ()   # what one counted entry IS when it is not a "line" (a sheet, a riser tag)


class PrintedRoom(NamedTuple):
    """A room area the drawing PRINTS that nothing measured: never in a total,
    never "checked" (lib.plan_areas.stated_text says how it is stated)."""
    set_key: str
    unit: str               # the apartment its table heading names, "" at floor level
    name: str
    kind: str               # twice | plan | table | refused
    sentence: str           # what a contractor reads, with the printed figure
    sheets: str
    detail: str             # the engineer's reason; never leads a line
    figure: Optional[float] = None


class Plain(NamedTuple):
    rows: List[Item]
    not_checked: List[NotChecked]
    height: Optional[dict]
    printed: Tuple[PrintedRoom, ...] = ()

    def floors_used(self) -> List[str]:
        """Every level any row has a number for OR was refused for, from the takeoff itself."""
        used = {f for r in self.rows for f, _q in r.floors} | {f for r in self.rows for f in r.not_counted}
        return sorted(used, key=_floor_order)


def which_set(label: str) -> str:
    return "filed" if "filed" in str(label or "").lower() and "owner" not in str(label or "").lower() else "latest"


def _title(s: str) -> str:
    s = re.sub(r"\s+SCHEDULE\b", "", str(s or ""), flags=re.I).strip()
    return s[:1].upper() + s[1:].lower() if s else s


def _unit(u: str) -> str:
    return UNIT_NAME.get(u, u)


def _num(q):
    if q is None:
        return None
    return int(q) if float(q).is_integer() else q


_SUFFIX = {1: "st", 2: "nd", 3: "rd"}


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else _SUFFIX.get(n % 10, 'th')}"


def _range(nums: Sequence[int]) -> str:
    nums = sorted(nums)
    return f"{nums[0]}-{nums[-1]}" if len(nums) > 2 and nums[-1] - nums[0] == len(nums) - 1 else ", ".join(map(str, nums))


def _named_levels(reason: str) -> List[int]:
    m = re.search(r"names \d+ levels \(([\d, ]+)\)", reason)
    return [int(x) for x in re.findall(r"\d+", m.group(1))] if m else []


def short_reason(trade: str, reason: str, level: str = "") -> str:
    """A refused line's reason in the words a contractor reads. `level` (the line's floor title) lets a short
    count say which floor. Every wording here is true of the line it is for; none says "a tag could not be read"
    of a sheet that holds three floors or of a mark no plan prints."""
    raw = str(reason or "")
    if trade == "Plumbing":
        return raw          # lib.plan_plumbing_fixtures writes each reason whole, naming its mark and its numbers
    m = re.search(r"\((DOOR|WINDOW) SCHEDULE\): in the schedule, but not counted - .*no plan prints it", raw)
    if m:
        noun = m.group(1).lower()
        return f"In the {noun} schedule, but no {noun} tag for it is drawn on any floor plan, so there is nothing to count."
    m = re.search(r"prints it \d+ more time\(s\) than a tag symbol was read for \((\d+) tag symbol\(s\) read, (\d+) printed", raw)
    if m:
        who = re.match(r"(\S+) on (\S+)", raw)
        fk = floor_keys(level) if level else ["Other"]
        n = fk[0]
        if len(fk) > 1 and all(k.isdigit() for k in fk):
            # one sheet drawn once for several floors: the refusal is for each of them
            nm = [_ordinal(int(k)) for k in fk]
            where = f"each of the {', '.join(nm[:-1])} and {nm[-1]} floors (drawn once)"
            where = "on " + where if not who else where
        else:
            where = (f"the {_ordinal(int(n))} floor" if n.isdigit() else f"sheet {who.group(2)}") if who else "this floor"
        return (f"{who.group(1) + ' on ' if who else ''}{where}: the plan shows {m.group(2)} tags but we could only read "
                f"{m.group(1)} of them, so no number is given. Count them by hand.")
    if re.search(r"one plan drawn for|not separated with proof", raw) and raw.startswith("a sheet on this floor could not be read"):
        sheet = re.search(r"(A-\d+)\.\d+ \(", raw)
        nums = _named_levels(raw)
        if sheet and nums:
            lst = ", ".join(map(str, nums[:-1])) + f" and {nums[-1]}"
            words = {3: "three", 2: "two", 4: "four"}.get(len(nums), str(len(nums)))
            return (f"Sheet {sheet.group(1)} is one plan drawn for floors {lst} together. We cannot tell the {words} floors "
                    f"apart on it, so doors and windows on floors {nums[0]} to {nums[-1]} are not counted.")
    m = re.match(r"(\S+) is drawn on the plans \(sheets [^)]*\) but is not in the (door|window|door or window) schedule", raw)
    if m:
        return f"{m.group(1)}: drawn on the plans but not in the {m.group(2)} schedule, so it is not counted"
    if raw.startswith("sheets that could carry these symbols could not be read") and trade != "Doors & windows":
        sheets = list(dict.fromkeys(re.findall(r"(?:^|: |, )([A-Z]{1,3}-\d{3})\.\d+", raw)))
        if sheets:
            kind = {"M": "mechanical ", "P": "plumbing ", "E": "electrical "}.get(sheets[0][0], "") if len({x[0] for x in sheets}) == 1 else ""
            nums = [int(x.split("-")[1]) for x in sheets]
            seq = len(sheets) > 3 and sorted(nums) == list(range(min(nums), max(nums) + 1))
            names = f"{sheets[0]} to {sheets[-1]}" if seq else (", ".join(sheets[:-1]) + f" and {sheets[-1]}" if len(sheets) > 1 else sheets[0])
            several = len(re.findall(r"\(names \d+ floors", raw)) == len(sheets)
            if several:
                return (f"the {kind}plans ({names}) each show several floors on one sheet, and the floors cannot be told "
                        f"apart with proof, so these were not counted" if len(sheets) > 1
                        else f"the {kind}plan {names} shows several floors on one sheet, and the floors cannot be told "
                             f"apart with proof, so these were not counted")
            return (f"the {kind}floor plans ({names}) could not be read, so these were not counted" if len(sheets) > 1
                    else f"the {kind}plan {names} could not be read, so these were not counted")
    if raw.startswith("sheets that could carry these symbols could not be read") or "a building total would be short" in raw:
        nums = _named_levels(raw)
        return ("not totalled for the building because floors " + _range(nums) + " could not be counted") if nums else \
               "not totalled for the building because some floors could not be counted"
    if raw.startswith("a sheet on this floor could not be read"):
        return "a sheet for this floor could not be read, so nothing on it is counted"
    m = re.match(r"(\d+) located against the schedule's qty (\d+): they disagree", raw, re.I)
    if m:
        return (f"we found {m.group(1)} on the plans but the schedule says {m.group(2)}, "
                f"so no number is given")
    if re.search(r"nothing located; the schedule prints qty see plan", raw, re.I):
        return "the schedule only says the quantity is on the plans, and none was found there, so no number is given"
    r = raw.lower()
    rules = (
        (r"^not stated: the (plan|apartment table)", "the plan's labels and the apartment table print different areas for the same room"),
        (r"^not stated: a figure", "the room name printed with the figure could not be read whole"),
        (r"^printed (on|in) the", "the area is printed on the drawing and was not measured (listed under the printed room areas)"),
        (r"no wall-type tag|tag names no wall|leader reaches no wall", "the wall type is not marked on the drawing"),
        (r"scale was assumed|scale not verified|no verified scale|scale not recorded", "the drawing scale is not confirmed"),
        (r"registration|offset .* holds|best peak|margin", "the drawing sheets could not be lined up with each other"),
        (r"no width and height printed|no width and height", "door or window size is not printed in a schedule"),
        (r"tag or symbol .* could not be read", "a tag on the drawing could not be read"),
        (r"on no riser|cross-check", "the pipe is not on the riser drawing"),
        (r"tag and the pipe disagree|points at a", "the pipe tag and the pipe drawing disagree"),
        (r"leader line runs into too many", "pipe riser tags were found but the line to the pipe could not be followed, so no riser is placed"),
        (r"not located|no pipe circle", "pipe riser tags were found but none could be matched to a pipe, so no riser is placed"),
        (r"printed room areas|printed .* sq ft|no area is printed", "the printed room area and the drawn room do not agree"),
        (r"no identifier column|cannot be counted", "the schedule has no item numbers, so items cannot be counted"),
        (r"no located symbols", "no symbol was found on the drawing"),
        (r"legend symbol count", "symbol counts are not yet checked against a benchmark"),
        (r"light fixture", "fixture counts are not yet checked against a benchmark"),
        (r"no length on the row", "a wall run has no length on the drawing"),
        (r"sheet refused", "the drawing sheet could not be used"),
        (r"no wall layer", "these drawings have no wall layers, so walls are not measured"),
        (r"no wall type", "the wall type is not marked on the drawing"),
        (r"could not classify", "a wall could not be told apart as braced frame or bearing wall"),
        (r"no row in the shear wall schedule", "the shear wall is not in the shear wall schedule"),
        (r"shear wall .* is not verified", "its shear wall is not confirmed"),
        (r"not placed|no placement|placement", "the item could not be placed on the plan"),
    )
    for rx, txt in rules:
        if re.search(rx, r):
            return txt
    return "it could not be confirmed from the drawings"


def only_set(takeoff, which: Optional[str]):
    """The takeoff cut to one drawing set ("filed" or "latest"); None keeps both."""
    if which not in ("filed", "latest"):
        return takeoff
    keep = lambda lab: which_set(lab) == which  # noqa: E731
    tr = takeoff.trades
    if tr is not None:
        tr = type(tr)([l for l in tr.lines if keep(l.track)], [l for l in tr.refused if keep(l.track)],
                      [t for t in tr.totals if keep(t.track)], [o for o in tr.openings if keep(o.track)])
    return takeoff._replace(lines=[l for l in takeoff.lines if keep(l.set_label)],
                            refused=[l for l in takeoff.refused if keep(l.set_label)], trades=tr)


# ── names ──────────────────────────────────────────────────────────────────

_NOUN = {"ROOMS PTAC UNITS": "room AC unit", "EXHAUST FAN": "exhaust fan", "WALL ELECTRIC UNIT HEATER": "wall electric heater",
         "WINDOW": "window", "INTERIOR DOOR": "interior door", "EXTERIOR DOOR": "exterior door"}


def item_name(item: str, tag: str) -> str:
    """'INTERIOR DOOR SCHEDULE' + 'type F' -> 'Type F interior door'; 'EXHAUST FAN SCHEDULE' + 'EF-1' -> 'EF-1 exhaust fan'."""
    item, tag = str(item or "").strip(), str(tag or "").strip()
    m = re.fullmatch(r"Apartment (NET|GROSS)", item, re.I)
    if m:
        return f"Apartment {tag} {m.group(1).lower()} area"
    key = re.sub(r"\s+SCHEDULE\b", "", item, flags=re.I).strip().upper()
    if key in _NOUN or item.upper().endswith("SCHEDULE"):
        noun = _NOUN.get(key, key.lower())
        t = tag[:1].upper() + tag[1:] if tag else ""
        return f"{t} {noun}".strip()
    if tag and tag.lower() != item.lower():
        return f"{_title(item)} {tag}"
    return _title(item) or tag


_ORDINAL_WORDS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
                  "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12}
_ORDINAL_RX = re.compile(r"\b(?:(\d{1,2})(?:st|nd|rd|th)|(" + "|".join(_ORDINAL_WORDS) + r"))\b")


def floor_keys(level: str) -> List[str]:
    """Every floor a level title names: "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN" -> ["5", "6", "7"]; a title that
    names none is Mezz, Roof or Other. The floors are read from the title, not from a fixed list."""
    l = str(level or "").lower()
    nums = sorted({int(m.group(1)) if m.group(1) else _ORDINAL_WORDS[m.group(2)] for m in _ORDINAL_RX.finditer(l)})
    if nums:
        return [str(n) for n in nums]
    if re.search(r"\bmezz", l):
        return ["Mezz"]
    if re.search(r"\b(roof|bulk ?head|bulkead)\b", l):
        return ["Roof"]
    if re.search(r"\bpent ?house\b", l):
        return ["Penthouse"]
    return ["Other"]


def floor_key(level: str) -> str:
    return floor_keys(level)[0]


def _floor_order(f: str):
    return (0, int(f), "") if f.isdigit() else (1, 0, {"Mezz": "a", "Roof": "b"}.get(f, "c" + f))


def floors_phrase(keys: Iterable[str]) -> str:
    """"floors 5, 6, 7" / "floor 3" / "the roof"."""
    ks = sorted(set(keys), key=_floor_order)
    nums = [k for k in ks if k.isdigit()]
    out = [("floor " if len(nums) == 1 else "floors ") + ", ".join(nums)] if nums else []
    out += ["the mezzanine" if k == "Mezz" else "the roof" if k == "Roof" else "the penthouse" if k == "Penthouse" else "another level" for k in ks if not k.isdigit()]
    return " and ".join(out)


def _r(q):
    return None if q is None else (int(q) if float(q).is_integer() else round(float(q), 2))


WALL_AREA_ITEM = "Wall square feet"
WALL_HEIGHT_WHY = "Not given – the ceiling height is not on the drawings"


def is_sf_refusal(reason: str) -> bool:
    return str(reason or "").startswith("Square feet not given")

_PLURAL = {"Post": "Posts", "Beam": "Beams", "Header": "Headers", "Hold-down": "Hold-downs", "Joist bay": "Joist bays",
           "Shear wall": "Shear walls", "Bearing wall": "Bearing walls"}


def _mark_of(l) -> str:
    """The equipment a left-out line is about, as printed on the drawing: its mark, or for a schedule that has
    no marks the schedule's own name (cut before its "BASIS OF DESIGN" note)."""
    if getattr(l, "trade", "") != "Equipment":
        return ""
    tag = str(getattr(l, "tag", "") or "").strip()
    if tag and tag != "(all)":
        return tag
    return re.split(r"\s+BASIS OF DESIGN", str(getattr(l, "item", "") or ""), flags=re.I)[0].strip()


def _at_least_why(lns) -> str:
    """The reason a row is "at least", chosen from what its own lines say. Only a row with a symbol count that
    rests on OCR-read tags says tags could not be read; a count the schedule just does not confirm says so."""
    checks = [str(getattr(ln, "check", "") or "") for ln in lns if getattr(ln, "minimum", False)]
    if any("some tags on this floor could not be read" in c for c in checks):
        return AT_LEAST_WHY
    parts = []
    for c in checks:
        for marker, text in (("only says to see the plans", "the schedule only says to see the plans, so it gives no number to check this count against"),
                             ("prints no readable number", "the schedule prints no readable number for it, so this count cannot be checked"),
                             ("gives no number to check", "the schedule gives no number to check this count against")):
            if marker in c:
                parts.append(text)
                break
    parts = list(dict.fromkeys(parts))
    return "At least this many - " + "; ".join(parts) if parts else AT_LEAST_WHY


def plain(takeoff, height: Optional[dict] = None) -> Plain:
    """One row per item for the whole building. An old line set for one item is its floor rows
    (summed) and, where the source states one, a building total: the two must agree, and
    only one number is printed."""
    rows: List[Item] = []
    groups: "OrderedDict[tuple, list]" = OrderedDict()
    for ln in takeoff.lines:
        groups.setdefault((which_set(ln.set_label), ln.trade, ln.item, ln.tag, ln.unit), []).append(ln)
    # every refused line, by the item and tag it is for; a refusal for "(all)" is for every tag of that schedule
    refused_for: Dict[tuple, list] = defaultdict(list)
    for ln in takeoff.refused:
        refused_for[(which_set(ln.set_label), ln.trade, ln.item, ln.tag)].append(ln)
    for (sk, trade, item, tag, unit), lns in groups.items():
        rl = refused_for.get((sk, trade, item, tag), []) + (refused_for.get((sk, trade, item, ALL_TAGS), []) if tag != ALL_TAGS else [])
        floors: Dict[str, float] = OrderedDict()
        building = None
        other = 0.0
        for ln in lns:
            q = float(ln.qty or 0)
            if ln.scope == "Floor":
                f = floor_key(ln.level)
                floors[f] = floors.get(f, 0.0) + q
            elif ln.scope == "Building":
                building = (building or 0.0) + q
            else:
                other += q
        name = item_name(item, tag)
        tname = TRADE_NAME.get(trade, trade)
        mn = any(getattr(ln, "minimum", False) for ln in lns)
        cav = PLACEMENT_CAVEAT if any("placement not proven" in str(getattr(ln, "check", "") or "") for ln in lns) else ""
        # A COUNT A PERSON MADE FROM THE DRAWING says so, with who (lib.plan_spot_questions)
        said = list(dict.fromkeys(m for ln in lns for m in (
            _PERSON_SAYS.findall(str(getattr(ln, "check", "") or "")) + _COVERED_SAYS.findall(str(getattr(ln, "check", "") or "")))))
        if said:
            cav = "; ".join(x for x in [cav] + said if x)
        if trade == "Plumbing":      # the basis and the cross-check, in the line's own words (lib.plan_plumbing_fixtures)
            cav = "; ".join(dict.fromkeys(str(ln.check) for ln in lns if ln.check)) or cav
        if rl:
            # A TOTAL OVER A REFUSED PART IS A PARTIAL SUM: no number, and the floors named
            gone = sorted({k for r in rl for k in (floor_keys(r.level) if r.scope == "Floor" else [])}, key=_floor_order)
            not_read = sorted({k for r in rl if r.tag == ALL_TAGS and r.scope == "Floor" for k in floor_keys(r.level)}, key=_floor_order)
            unsure = [k for k in gone if k not in not_read]
            parts = ([f"{floors_phrase(not_read)} not read"] if not_read else []) + \
                    ([f"{floors_phrase(unsure)} could not be confirmed"] if unsure else [])
            if not parts:
                parts = list(dict.fromkeys(short_reason(trade, r.reason, r.level) for r in rl))
            rows.append(Item(sk, tname, name, None, _unit(unit), False, f"{NOT_COUNTED} - " + "; ".join(parts),
                             tuple((f, _r(v)) for f, v in floors.items() if f not in gone), caveat=cav,
                             not_counted=tuple(gone)))
            continue
        if floors:
            tot = sum(floors.values())
            if building is not None and abs(building - tot) > 1e-6:
                rows.append(Item(sk, tname, name, None, _unit(unit), False, "Not checked – floors and total disagree"))
                continue
            rows.append(Item(sk, tname, name + (AT_LEAST_NAME if mn else ""), _r(tot), _unit(unit), not mn, "",
                             tuple((f, _r(v)) for f, v in floors.items()), minimum=mn, caveat=cav,
                             minimum_why=_at_least_why(lns) if mn else ""))
        else:
            rows.append(Item(sk, tname, name + (AT_LEAST_NAME if mn else ""), _r((building or 0.0) + other),
                             _unit(unit), not mn, "", (), minimum=mn, caveat=cav,
                             minimum_why=_at_least_why(lns) if mn else ""))
    tr = takeoff.trades
    if tr is not None:
        wall: "OrderedDict[tuple, dict]" = OrderedDict()
        for l in tr.lines:
            if l.trade != "Walls" or not l.basis.startswith("Gross"):
                continue
            kind = "area" if l.basis.startswith("Gross SF") else "length"
            d = wall.setdefault((which_set(l.track), l.item, kind), {"fl": OrderedDict(), "conf": False, "unit": l.unit, "meas": []})
            f = floor_key(l.level)
            d["fl"][f] = d["fl"].get(f, 0.0) + float(l.qty or 0)
            d["conf"] = d["conf"] or l.status != "Verified"
            if "measured wall runs" in l.basis and f not in d["meas"]:
                d["meas"].append(f)
        for (sk, item, kind), d in wall.items():
            tot = sum(d["fl"].values())
            if kind == "area":
                if not any(r.set_key == sk and r.what == WALL_AREA_ITEM for r in rows):
                    rows.append(Item(sk, TRADE_NAME["Walls"], WALL_AREA_ITEM, None, _unit(d["unit"]), False, WALL_HEIGHT_WHY))
                continue
            what = f"{item} (length)"
            cav = ""
            if d["meas"] and not d["conf"]:
                where = ", ".join(d["meas"])
                cav = (f"some door headers are not counted (floor{'s' if len(d['meas']) > 1 else ''} {where}); "
                       "a framer must add those headers")
            rows.append(Item(sk, TRADE_NAME["Walls"], what, _r(tot), _unit(d["unit"]), not d["conf"],
                             "", tuple((f, _r(v)) for f, v in d["fl"].items()), caveat=cav))
        for t in tr.totals:
            if t.trade == "Walls":
                continue
            sk = which_set(t.track)
            if t.trade == "Plumbing stacks":
                what = _STACK_ITEM.get(t.item, t.item)
            else:
                what = _PLURAL.get(t.item, t.item)
            if t.trade == "Structure" and "structure per the filed set" in t.track:
                what += " (from the city-filed drawings)"
            # a member count the trade sheet says is missing a refused part is a partial sum. (A stack total is
            # labelled "located": it says what it holds, and the stacks not located are named beside it.)
            if t.missing and t.trade == "Structure":
                rows.append(Item(sk, TRADE_NAME.get(t.trade, t.trade), what, None, _unit(t.unit), False,
                                 f"{NOT_COUNTED} - part of it could not be counted (see the Not checked list)"))
                continue
            rows.append(Item(sk, TRADE_NAME.get(t.trade, t.trade), what, _r(t.qty), _unit(t.unit), True, ""))
    order = {v: i for i, v in enumerate(TRADE_NAME.values())}
    rank = {k: i for i, k in enumerate(SET_ORDER)}
    rows.sort(key=lambda r: (rank[r.set_key], order.get(r.trade, 99)))
    nc: Dict[Tuple[str, str, str], int] = defaultdict(int)
    nouns: Dict[Tuple[str, str, str], Tuple[str, str]] = {}
    # A BUILDING LINE THAT ONLY SAYS "a floor was left out" IS THAT FLOOR'S OWN LINE AGAIN: one entry per refused
    # floor, naming the tag and the floor (the row above already says the building total is not given)
    floor_refused = {(which_set(l.set_label), l.trade, l.item, l.tag) for l in takeoff.refused if l.scope == "Floor"}
    refused = [(which_set(l.set_label), l.trade, l.reason, l.level, _mark_of(l)) for l in takeoff.refused
               if not (l.scope == "Building" and "a building total would be short" in str(l.reason)
                       and (which_set(l.set_label), l.trade, l.item, l.tag) in floor_refused)]
    if tr is not None:
        refused += [(which_set(l.track), l.trade, l.reason, l.level, "") for l in tr.refused]
    marks: Dict[Tuple[str, str, str], List[str]] = defaultdict(list)
    sf_types: Dict[str, set] = defaultdict(set)
    sf_lines = [(which_set(l.track), l.item) for l in (tr.refused if tr is not None else []) if is_sf_refusal(l.reason)]
    for sk, item in sf_lines:
        sf_types[sk].add(item)
    printed: List[PrintedRoom] = []
    for l in takeoff.refused:
        if getattr(l, "stated", ""):
            sent, _, det = l.reason.partition(" Detail: ")
            who = str(l.tag or "")
            unit = who if who and who != l.item else ""
            printed.append(PrintedRoom(which_set(l.set_label), unit, str(l.item or ""), l.stated, sent, l.sheets,
                                       det, l.stated_sf))
    for sk, trade, reason, level, mark in refused:
        if is_sf_refusal(reason):
            continue            # square-foot refusals are not walls left out of the length totals
        nc[(sk, TRADE_NAME.get(trade, trade), short_reason(trade, reason, level))] += 1
        if mark and trade == "Equipment" and mark not in marks[(sk, TRADE_NAME.get(trade, trade), short_reason(trade, reason, level))]:
            marks[(sk, TRADE_NAME.get(trade, trade), short_reason(trade, reason, level))].append(mark)
        if reason is not None and ("no wall layer" in str(reason).lower()):
            nouns[(sk, TRADE_NAME.get(trade, trade), short_reason(trade, reason, level))] = ("sheet", "sheets")
        elif "leader line runs into too many" in str(reason) or re.search(r"not located|no pipe circle", str(reason).lower()) and trade == "Plumbing stacks":
            nouns[(sk, TRADE_NAME.get(trade, trade), short_reason(trade, reason, level))] = ("riser tag", "riser tags")
    for sk in sf_types:
        if not any(r.set_key == sk and r.what == WALL_AREA_ITEM for r in rows):
            rows.append(Item(sk, TRADE_NAME["Walls"], WALL_AREA_ITEM, None, "SF", False, WALL_HEIGHT_WHY))
    rows.sort(key=lambda r: (rank[r.set_key], order.get(r.trade, 99)))
    notc = [NotChecked(sk, t, (", ".join(marks[(sk, t, w)]) + ": " + w) if marks.get((sk, t, w)) else w, n, "gap",
                       nouns.get((sk, t, w), ())) for (sk, t, w), n in sorted(
        nc.items(), key=lambda kv: (rank[kv[0][0]], order.get(kv[0][1], 99), -kv[1]))]
    for sk in sorted(sf_types, key=lambda k: rank[k]):
        n = len(sf_types[sk])
        notc.append(NotChecked(sk, TRADE_NAME["Walls"], f"Wall square feet: {WALL_HEIGHT_WHY[0].lower() + WALL_HEIGHT_WHY[1:]} ({n} wall type{'s' if n != 1 else ''})", n, "sf"))
    notc.sort(key=lambda n: (rank[n.set_key], order.get(n.trade, 99), n.kind == "sf"))
    printed.sort(key=lambda q: (rank[q.set_key], q.unit == "", q.unit, q.name, q.figure or 0.0))
    return Plain(rows, notc, height, tuple(printed))


# ── the page ───────────────────────────────────────────────────────────────

_CSS = """
@page { size: A4; margin: 8mm 10mm; @bottom-right { content: counter(page) " / " counter(pages); font-size: 10pt; color: #444; } }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 10pt; color: #111; }
h1 { font-size: 18pt; margin: 0 0 1mm 0; }
.meta { font-size: 11pt; margin: 0 0 1.5mm 0; line-height: 1.45; }
.intro { font-size: 10pt; margin: 0 0 2mm 0; color: #333; }
h2 { font-size: 12.5pt; margin: 2.5mm 0 1mm 0; background: #e8eef5; padding: 1.2mm 2.5mm; break-after: avoid; }
h3 { font-size: 11.5pt; margin: 2.2mm 0 0.3mm 0; break-after: avoid; }
table { width: 100%; border-collapse: collapse; }
td.i { white-space: nowrap; }
td.g, th.g { border-left: 1.2pt solid #888; }
th { text-align: left; font-size: 10pt; border-bottom: 1.2pt solid #333; padding: 0.8mm 1.6mm; }
td { padding: 0.5mm 1.6mm; border-bottom: 0.4pt solid #ccc; vertical-align: top; }
tr { break-inside: avoid; }
td.n, th.n { text-align: right; white-space: nowrap; }
.no { color: #8a1c1c; font-weight: bold; }
.yes { color: #1d5e2a; }
.warn { color: #7a4a00; font-weight: bold; }
.gap { color: #7a1818; background: #fbecec; border-left: 1.6mm solid #b03030; font-weight: bold; margin: 0.8mm 0 0 0; padding: 1mm 2.5mm; font-size: 10pt; }
.hdrnote { color: #5c3900; background: #fdf3dc; border-left: 1.6mm solid #c98a00; margin: 0.8mm 0 0 0; padding: 1mm 2.5mm; font-size: 10pt; }
.small { font-size: 10pt; color: #333; margin: 1.5mm 0 0 0; }
.pb { break-before: page; }
ul { margin: 1mm 0 0 5mm; padding: 0; } li { margin: 0 0 0.4mm 0; }
"""


PRINTED_TITLE = "Room areas printed on the drawings (not measured)"
PRINTED_INTRO = ("These areas are printed on the drawings. Nobody measured them, and they are NOT in any "
                 "total above. Where a plan label and the apartment table print the same figure it says so.")


def printed_who(q: "PrintedRoom") -> str:
    return f"Apartment {q.unit}" if q.unit else "Floor level"

def _counted_words(n: int) -> str:
    return "No items are counted" if n == 0 else f"{n} item{'s are' if n != 1 else ' is'} counted"


def summary(p: Plain) -> dict:
    """The two numbers the screen's Quantities card says, counted from the SAME Plain the PDF and the workbook's first
    sheet are printed from: `checked` = rows whose number is shown as checked ("Yes"), `not_checked` = the PDF's
    "Not checked (N)" total. Read only; nothing here is a new measurement."""
    return {"checked": sum(1 for r in p.rows if r.checked), "not_checked": sum(n.count for n in p.not_checked),
            # one entry per Not-checked entry, in the page's own plain words (the counts add up to `not_checked`)
            "left_out": [{"trade": n.trade, "what": n.what, "count": n.count} for n in p.not_checked]}


def floor_label(f: str) -> str:
    return f"Floor {f}" if f.isdigit() else f


def trades_for(p: Plain, k: str) -> List[str]:
    """Every trade that has a row or a not-checked item in set k, in page order."""
    have = {r.trade for r in p.rows if r.set_key == k} | {n.trade for n in p.not_checked if n.set_key == k}
    order = list(TRADE_NAME.values())
    return sorted(have, key=lambda t: order.index(t) if t in order else 99)


def trade_heading(trade: str) -> str:
    return "Walls (typed walls only)" if trade == TRADE_NAME["Walls"] else trade


#: what one left-out item IS, by trade: (one, many); anything else is "item(s)"
#: a left-out entry is a takeoff LINE (a tag on a floor, a tag for the building, a sheet), not a door or a unit:
#: only a room area is one line per room
_LEFT_OUT = {"Room areas": ("room", "rooms")}


def left_out_words(trade: str, count: int, noun: Sequence[str] = ()) -> str:
    one, many = tuple(noun) if noun else _LEFT_OUT.get(trade, ("line", "lines"))
    return f"{count} {one if count == 1 else many}"


def not_in_totals(p: Plain, k: str, trade: str):
    """(N, the red line) for the not-checked items of one trade in one set, or None. The counts
    are the ones in the Not checked list, grouped the same way."""
    ns = [n for n in p.not_checked if n.set_key == k and n.trade == trade and n.kind == "gap"]
    if not ns:
        return None
    return sum(n.count for n in ns), "Not in these totals: " + "; ".join(f"{left_out_words(n.trade, n.count, n.noun)} \u2013 {n.what.rstrip('.')}" for n in ns)


def _fmt(q) -> str:
    if q is None:
        return ""
    return f"{q:,}" if isinstance(q, int) else f"{q:,.2f}"


def _sets(p: Plain, only: Optional[str]) -> List[str]:
    return [k for k in SET_ORDER if any(r.set_key == k for r in p.rows) and only in (None, k)]


FOOTNOTE = ("Counts are for the whole building where a row says Yes. A row marked Not counted has no building number because "
            "part of it was not counted (the By floor page shows which floors). Wall lengths do not include the "
            "header over a door that could not be matched on the drawing.")
BY_FLOOR_INTRO = ("The same numbers, split by floor. The last column is the whole building. \"not counted\" means the "
                  "drawings did not let us count that floor; an empty box means there are none on that floor.")


def floor_cells(r: "Item", floors: Sequence[str]) -> List[Any]:
    """One by-floor row: the number, "not counted" for a refused floor, None (blank) for none on that floor,
    then the whole building (a number only when the row is checked)."""
    d = dict(r.floors)
    cells = [NOT_COUNTED_CELL if f in r.not_counted else d.get(f) for f in floors]
    return cells + [r.qty if r.qty is not None else NOT_COUNTED_CELL]


def floor_notes(p: Plain, k: str) -> List[str]:
    """The yellow "Check this line" sentence under a by-floor table: the rows whose per-floor numbers are counts
    from tag symbols, grouped by what is said of them."""
    by: Dict[str, List[str]] = OrderedDict()
    for r in p.rows:
        if r.set_key == k and (r.floors or r.not_counted) and r.caveat and r.floors:
            by.setdefault(r.caveat, []).append(r.what)
    return [f"{CAVEAT_TITLE}: {', '.join(names)} - {cav}." for cav, names in by.items()]


def html(p: Plain, *, project_name: str = "", generated: str = "", only: Optional[str] = None) -> str:
    e = _html.escape
    sets = _sets(p, only)
    floors = p.floors_used()
    out = [f"<!doctype html><html><head><meta charset='utf-8'><style>{_CSS}</style></head><body>",
           "<h1>What to order</h1>",
           f"<p class='meta'><b>Project:</b> {e(project_name or '-')} &nbsp;&nbsp; <b>Date:</b> {e(generated or '-')}<br>"
           f"<b>Drawings:</b> {e(' and '.join(SET_NAME[k] for k in sets) or '-')}</p>"
           f"<p class='intro'>{e(INTRO)}</p>"]
    for si, k in enumerate(sets):
        out.append(f"<h2>{e(SET_NAME[k])}</h2>")
        for tname in trades_for(p, k):
            trs = [r for r in p.rows if r.set_key == k and r.trade == tname]

            def chk(r):
                return (f"<span class='warn'>Yes, see note below</span>" if r.caveat else "<span class='yes'>Yes</span>") if r.checked else f"<span class='no'>{e(r.checked_text)}</span>"
            if not trs:
                out.append(f"<h3>{e(trade_heading(tname))}</h3>")
            elif len(trs) > 5 and not any(r.caveat or r.why.startswith(NOT_COUNTED) for r in trs):   # long lists go two side by side to keep the page short
                half = (len(trs) + 1) // 2
                out.append(f"<h3>{e(trade_heading(tname))}</h3><table><colgroup><col style='width:31%'><col style='width:12%'><col style='width:7%'>"
                           "<col style='width:31%'><col style='width:12%'><col style='width:7%'></colgroup>"
                           "<tr><th width='31%'>Item</th><th width='12%' class='n'>How many</th><th width='7%'>Count sure?</th>"
                           "<th width='31%' class='g'>Item</th><th width='12%' class='n'>How many</th><th width='7%'>Count sure?</th></tr>")
                for i in range(half):
                    cells = ""
                    for j, r in enumerate((trs[i], trs[i + half] if i + half < len(trs) else None)):
                        g = " g" if j else ""
                        cells += (f"<td class='i{g}'>{e(r.what)}</td><td class='n'>{_fmt(r.qty)} {e(shown_unit(r.unit))}</td><td>{chk(r)}</td>"
                                  if r else f"<td class='{g.strip()}'></td><td></td><td></td>")
                    out.append(f"<tr>{cells}</tr>")
            else:
                out.append(f"<h3>{e(trade_heading(tname))}</h3><table><colgroup><col style='width:52%'><col style='width:11%'><col style='width:7%'>"
                           "<col style='width:30%'></colgroup><tr><th width='52%'>Item</th><th width='11%' class='n'>How many</th><th width='7%'>Unit</th><th width='30%'>Count sure?</th></tr>")
                for r in trs:
                    out.append(f"<tr><td class='i'>{e(r.what)}</td><td class='n'>{_fmt(r.qty)}</td><td>{e(shown_unit(r.unit))}</td><td>{chk(r)}</td></tr>")
                    if r.caveat and r.checked:
                        out.append(f"<tr><td colspan='4'><div class='hdrnote'><b>{CAVEAT_TITLE}:</b> {e(r.what)} - {e(r.caveat)}.</div></td></tr>")
            if trs:
                out.append("</table>")
            nit = not_in_totals(p, k, tname)
            if nit:
                out.append(f"<p class='gap'>{e(nit[1])}</p>")
    out.append(f"<p class='small'>{e(FOOTNOTE)}</p>")
    pk = [k for k in SET_ORDER if any(q.set_key == k for q in p.printed) and only in (None, k)]
    if pk:
        out.append(f"<h2>{e(PRINTED_TITLE)}</h2><p class='intro'>{e(PRINTED_INTRO)}</p>")
        for k in pk:
            out.append((f"<h3>{e(SET_NAME[k])}</h3>" if len(pk) > 1 else "")
                       + "<table><tr><th>Apartment</th><th>Room</th><th>What the drawing prints</th><th>Sheet</th></tr>")
            for q in p.printed:
                if q.set_key == k:
                    cls = "no" if q.kind in ("refused", "unread") else ""
                    out.append(f"<tr><td>{e(printed_who(q))}</td><td>{e(q.name.title())}</td>"
                               f"<td class='{cls}'>{e(q.sentence)}</td><td>{e(q.sheets)}</td></tr>")
            out.append("</table>")
    out.append(f"<h1 class='pb'>By floor</h1><p class='intro'>{e(BY_FLOOR_INTRO)}</p>")
    for k in sets:
        out.append((f"<h2>{e(SET_NAME[k])}</h2>" if len(sets) > 1 else "") + "<table><tr><th>Item</th>"
                   + "".join(f"<th class='n'>{e(floor_label(f))}</th>" for f in floors) + "<th class='n'>Whole building</th></tr>")
        for r in p.rows:
            if r.set_key == k and (r.floors or r.not_counted):
                cells = floor_cells(r, floors)

                def cell(v, last=False):
                    t = f"<span class='no'>{NOT_COUNTED_CELL}</span>" if v == NOT_COUNTED_CELL else _fmt(v)
                    return f"<td class='n'>{'<b>' + t + '</b>' if last and v != NOT_COUNTED_CELL else t}</td>"
                out.append(f"<tr><td>{e(r.what)}{'' if r.unit == 'each' or r.what.endswith('(length)') else ' (' + e(shown_unit(r.unit)) + ')'}</td>"
                           + "".join(cell(v) for v in cells[:-1]) + cell(cells[-1], True) + "</tr>")
        out.append("</table>")
        for note in floor_notes(p, k):
            out.append(f"<div class='hdrnote'>{e(note)}</div>")
    nc = [n for n in p.not_checked if only in (None, n.set_key)]
    out.append(f"<h2>Not checked ({sum(n.count for n in nc)})</h2><p class='intro'>{_counted_words(sum(1 for r in p.rows if r.checked))} above. The entries below (rooms, tags and sheets, listed one by one) are NOT in the numbers above. Please check them by hand on the drawings.</p><ul>")
    for n in nc:
        out.append(f"<li><b>{(e(SET_NAME[n.set_key]) + ' - ') if len(sets) > 1 else ''}{e(n.trade)}:</b> {(((left_out_words(n.trade, n.count, n.noun) + ' - ') if n.noun else (str(n.count) + ' x ')) if n.kind == 'gap' else '')}{e(n.what)}</li>")
    out.append("</ul></body></html>")
    return "".join(out)
