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

WALLS_TITLE = "Walls, floor by floor"
WALLS_INTRO = ("Wall length measured along the wall, doors not taken out. A floor has a length only when all of it is "
               "read from the drawings or confirmed by a person. Pieces left out and still open are listed with their length.")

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
    ("Concrete", "Concrete"),
    ("Masonry", "Masonry"),
    ("Sheetrock", "Sheetrock"),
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
#: a column line's basis (lib.plan_takeoff_trades.column_lines) in plain words
_COLUMN_BASIS = {
    "Count": "how many",
    "Around (LF, formwork length)": "length around (formwork)",
    "Formwork SF (around x height)": "formwork area",
    "Faces left exposed (LF)": "faces left exposed (not in a wall)",
    "Wrap SF (faces shown wrapped x height)": "board wrap area",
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
    unfinished: Tuple[str, ...] = ()   # floors whose walls are not finished: their cell is "at least"
    total: bool = False     # the sum of the rows above it (or a part of them by another name): not a type of its own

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
    level: str = ""         # the floor title the line carries, "" when it carries none


class AreaRow(NamedTuple):
    """The room areas the drawing PRINTS for one floor and one kind of room, added up. Never measured: the figure
    is the architect's, as printed (a room counts once, however many places print the same figure)."""
    set_key: str
    floor: str              # "1", "2", ... "Roof", "Other"
    group: str              # one of AREA_GROUPS
    rooms: int
    sf: float
    typical_rooms: int = 0  # of `rooms`: drawn once on a plan titled for several floors, counted once per named floor
    typical_sf: float = 0.0


class Plain(NamedTuple):
    rows: List[Item]
    not_checked: List[NotChecked]
    height: Optional[dict]
    printed: Tuple[PrintedRoom, ...] = ()
    areas: Tuple[AreaRow, ...] = ()
    area_left: Tuple[Tuple[str, str, int], ...] = ()    # (set, "unread" | "refused", rooms): printed but NOT usable
    type_gaps: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = ()   # (set, trade, marks): types with no row of their own
    typical: Tuple[Tuple[str, str], ...] = ()      # (floor, sheet): floors one typical plan is counted for, e.g. ("5", "A-105")
    all_walls: bool = False    # the wall rows are the wall result: every wall, typed or not, with the building's length

    def floor_heading(self, f: str) -> str:
        """The column heading of floor f: "Floor 5 - typical (A-105)" when the figures on it are one plan counted per named floor."""
        sh = dict(self.typical).get(f)
        return floor_label(f) + (f" - typical ({sh})" if sh else "")

    def floors_used(self) -> List[str]:
        """Every level any row has a number for OR was refused for, from the takeoff itself."""
        used = {f for r in self.rows for f, _q in r.floors} | {f for r in self.rows for f in r.not_counted + r.unfinished}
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


def wall_floors(takeoff, only: Optional[str] = None) -> List[Tuple[str, dict]]:
    """[(label, floor)] of the wall result (lib.plan_wall_confirm.takeoff) for the set(s) asked for."""
    floors = list((getattr(takeoff, "walls", None) or {}).get("floors") or [])
    keys = [("filed" if f["track"] == "filed" else "latest") for f in floors]
    two = len(set(keys)) > 1
    return [((f"{SET_NAME[k]}: " if two else "") + f["name"][:1].upper() + f["name"][1:], f)
            for k, f in zip(keys, floors) if only in (None, k)]


def wall_words(f: dict) -> str:
    """One floor's line with what was left out: the words the screen says."""
    from lib import plan_wall_confirm as wc
    return " ".join(x for x in (wc.floor_line(f), wc.left_out_line(f), wc.check_line(f)) if x)


def _walls_html(takeoff_walls: Sequence[Tuple[str, dict]]) -> str:
    e = _html.escape
    out = [f"<h2>{e(WALLS_TITLE)}</h2><p class='intro'>{e(WALLS_INTRO)}</p><ul>"]
    out += [f"<li>{e(wall_words(f))}</li>" for _label, f in takeoff_walls]
    out.append("</ul>")
    rows = [(label, what, x) for label, f in takeoff_walls
            for what, entries in (("Left out", f["excluded"]), ("Still open", f["open"])) for x in entries]
    if rows:
        out.append("<table><tr><th>Floor</th><th></th><th class='n'>Feet</th><th>Why</th></tr>"
                   + "".join(f"<tr><td>{e(label)}</td><td>{what}</td><td class='n'>{x['lf']:,.2f}</td><td>{e(x['why'])}</td></tr>"
                             for label, what, x in rows) + "</table>")
    return "".join(out)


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


# ── room areas the drawing prints ──────────────────────────────────────────

#: a room area the drawing prints is a number the drawing itself states, so it is a quantity: counted here, and said
#: to be "as printed on the drawing (not measured)". A printed figure that cannot be tied to one room (the name
#: could not be read whole) or that the plan's label and the apartment table disagree on is NOT counted.
AREA_PRINTED_KINDS = ("twice", "plan", "table")
AREA_GROUPS = ("Apartment rooms", "Corridors", "Stairs", "Lobbies and shared rooms",
               "Mechanical, refuse and storage rooms", "Roof", "Other rooms")
AREA_AS_PRINTED = "area as printed on the drawing (not measured)"
_SHEET_RX = re.compile(r"[A-Z]{1,3}-\d{3}(?:\.\d+)?")
_AREA_RULES = (
    ("Stairs", re.compile(r"\bstairs?\b|\bstairwell|\bstr\b", re.I)),
    ("Corridors", re.compile(r"corridor|\bhall(way)?\b|vestibule", re.I)),
    ("Roof", re.compile(r"\broof|terrace|bulkhead|\bdeck\b", re.I)),
    ("Mechanical, refuse and storage rooms", re.compile(r"mech|elev|elv\b|electric|\belec|refuse|trash|storage|boiler|meter|pump|utility|machine|janitor|\bsprinkler|\bgas\b", re.I)),
    ("Lobbies and shared rooms", re.compile(r"lobby|office|lounge|bicycle|\bbike|laundry|package|mail|community|fitness|gym|amenit|reception|super|recreation|play|parking", re.I)),
    ("Apartment rooms", re.compile(r"bed|living|kitchen|bath|dining|closet|foyer|\bbr\b|toilet|powder|studio|\bwc\b|\bliv|\bkit|lr/|entry|\bden\b|\bdr\b|dwelling", re.I)),
)


def area_group(name: str, unit: str = "") -> str:
    """The kind of room, from its printed name; a room of a named apartment is an apartment room."""
    if unit:
        return "Apartment rooms"
    for g, rx in _AREA_RULES:
        if rx.search(str(name or "")):
            return g
    return "Other rooms"


def typical_floors_of(takeoff) -> Tuple[Tuple[str, str], ...]:
    """(floor, sheet) of every floor a TYPICAL-FLOOR sheet is counted for: the doors and windows lines say so in their check
    ("typical floor - drawn once, counted for floors 5, 6, 7"), the wall lines carry `typical` (plan_search.typical_levels)."""
    out: Dict[str, str] = {}
    for f in (getattr(takeoff, "walls", None) or {}).get("floors") or []:
        if f["typical"]:
            for n in f["floors"]:
                out.setdefault(str(n), str(f["sheet"]).split(".")[0])
    for l in takeoff.lines:
        if str(getattr(l, "check", "") or "").startswith("typical floor") and l.scope == "Floor":
            for sh in _SHEET_RX.findall(str(l.sheets or ""))[:1]:
                out.setdefault(floor_key(l.level), sh.split(".")[0])
    tr = takeoff.trades
    if tr is not None:
        for l in list(tr.lines) + list(tr.refused):
            for sh in _SHEET_RX.findall(str(l.sheet or ""))[:1]:
                for f in getattr(l, "typical", ()):
                    out.setdefault(str(f), sh.split(".")[0])
    return tuple(sorted(out.items(), key=lambda kv: _floor_order(kv[0])))


def _sheet_floors(takeoff) -> Dict[str, List[str]]:
    """Each sheet's floors, from the floor titles the takeoff's own other lines carry for it (never from a fixed list)."""
    out: Dict[str, set] = defaultdict(set)

    def see(sheets: Any, level: Any) -> None:
        if not level:
            return
        ks = floor_keys(level)
        if ks == ["Other"]:
            return
        for sh in _SHEET_RX.findall(str(sheets or "")):
            out[sh].update(ks)
    for l in list(takeoff.lines) + list(takeoff.refused):
        if not getattr(l, "stated", ""):
            see(l.sheets, l.level)
    tr = takeoff.trades
    if tr is not None:
        for l in list(tr.lines) + list(tr.refused):
            see(l.sheet, l.level)
    return {k: sorted(v, key=_floor_order) for k, v in out.items()}


def _room_floors(q: "PrintedRoom", sheet_floors: Dict[str, List[str]]) -> Tuple[List[str], bool]:
    """(the floors this printed room is counted on, whether it is a typical-floor copy). A room whose own line names its
    floor counts there; an apartment's room counts on the floor its sheet draws that apartment on; one plan titled for
    several floors counts once for each floor it names, labelled typical (ruling 2026-12-17); a room that names no floor
    on a sheet that draws several is counted on "Other" (floor not shown), never spread over the floors."""
    sheet = next(iter(_SHEET_RX.findall(q.sheets or "")), "")
    sf = sheet_floors.get(sheet, [])
    typical = not q.unit and len(sf) > 1
    if q.level:
        ks = floor_keys(q.level)
        if ks != ["Other"]:
            return ks, typical or len(ks) > 1
    m = re.match(r"(\d+)[A-Za-z]", q.unit or "")
    if m and (not sf or m.group(1) in sf):
        return [m.group(1)], False
    if len(sf) == 1:
        return list(sf), False
    # a sheet that draws several floors, and a room that says none of them: the floor is NOT guessed. (A plan that
    # IS titled for several floors carries each floor on its own lines, above.)
    return ["Other"], False


def area_rows(printed: Sequence["PrintedRoom"], sheet_floors: Dict[str, List[str]]) -> Tuple[List[AreaRow], List[Tuple[str, str, int]]]:
    acc: Dict[tuple, list] = {}
    left: Dict[Tuple[str, str], int] = defaultdict(int)
    for q in printed:
        if q.kind in ("unread", "refused"):
            left[(q.set_key, q.kind)] += 1
            continue
        if q.kind not in AREA_PRINTED_KINDS or q.figure is None:
            continue
        floors, typical = _room_floors(q, sheet_floors)
        g = area_group(q.name, q.unit)
        for f in floors:
            a = acc.setdefault((q.set_key, f, g), [0, 0.0, 0, 0.0])
            a[0] += 1
            a[1] += float(q.figure)
            if typical:
                a[2] += 1
                a[3] += float(q.figure)
    rank = {k: i for i, k in enumerate(SET_ORDER)}
    rows = [AreaRow(sk, f, g, a[0], round(a[1], 2), a[2], round(a[3], 2)) for (sk, f, g), a in acc.items()]
    rows.sort(key=lambda r: (rank[r.set_key], _floor_order(r.floor), AREA_GROUPS.index(r.group)))
    return rows, sorted((k[0], k[1], n) for k, n in left.items())


def area_totals(p: "Plain", k: str) -> Dict[str, Any]:
    """One set's room areas as printed: rooms counted, their square feet, rooms printed but not usable."""
    rs = [r for r in p.areas if r.set_key == k]
    un = sum(n for s, kind, n in p.area_left if s == k and kind == "unread")
    rf = sum(n for s, kind, n in p.area_left if s == k and kind == "refused")
    return {"rooms": sum(r.rooms for r in rs), "sf": round(sum(r.sf for r in rs), 2), "unread": un, "disagree": rf,
            "typical_rooms": sum(r.typical_rooms for r in rs)}


def _type_gaps_of(takeoff, rows: Sequence[Item]) -> Tuple[Tuple[str, str, Tuple[str, ...]], ...]:
    """The door, window and equipment TYPES (a mark: D30, PTAC-7) the takeoff refused outright and so printed no row
    for, per set. Each is one type, the unit the rows are in, so "11 of 18 types" can count it. A mark that has a
    row, or whose refusal is for a whole schedule (no mark), is not here."""
    out: Dict[Tuple[str, str], List[str]] = OrderedDict()
    names: Dict[Tuple[str, str], List[str]] = defaultdict(list)
    for r in rows:
        names[(r.set_key, r.trade)].append(r.what.lower())

    def has_row(key, tag: str) -> bool:
        rx = re.compile(r"(?<![a-z0-9])" + re.escape(tag.lower()) + r"(?![a-z0-9])")
        return any(rx.search(n) for n in names.get(key, ()))
    for l in takeoff.refused:
        if getattr(l, "stated", "") or l.trade not in ("Doors & windows", "Equipment"):
            continue
        tag = str(l.tag or "").strip()
        key = (which_set(l.set_label), TRADE_NAME.get(l.trade, l.trade))
        if not tag or tag == ALL_TAGS or has_row(key, tag) or tag in out.get(key, []):
            continue
        out.setdefault(key, []).append(tag)
    return tuple((k[0], k[1], tuple(v)) for k, v in out.items())


TYPE_NOT_SHOWN = "type not shown"
TYPES_OPEN_WHY = "walls with no tag are still to be answered"
DISAGREE_WHY = "some walls are drawn one way and tagged another: ask the architect"
#: the framed walls whose type the drawings or a person say. Walls with no type, concrete walls and walls the drawings
#: disagree about are lines of their own, never inside this one (ruling 2026-12-23)
WALL_TOTAL = "Framed walls (length)"
NONE_YET = ": none counted yet"
WALL_FURRING = "Furring on concrete walls (length)"


def _wall_set(track: str) -> str:
    return "filed" if str(track) == "filed" else "latest"


def _wall_keys(f: dict) -> List[str]:
    """The By floor columns one drawing of the wall result is counted in: every floor it is for (none when its title
    and the reading of the sheet name no floor in common: it counts nothing until somebody says which)."""
    if f.get("floors_none"):
        return []
    return [str(n) for n in f["floors"]] or floor_keys(f.get("sheet_title") or f.get("name"))


def _feet(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def _type_names(items: Sequence[str]) -> str:
    """{"Wall type W1", "Wall type P2"} -> "P2, W1": the types a "not given" line means."""
    return ", ".join(sorted(str(x)[len("Wall type "):] if str(x).startswith("Wall type ") else
                            ("type not shown" if str(x) == "Wall, no type" else str(x)) for x in items))


def _wall_area_rows(takeoff, sk: str, fs: Sequence[dict]) -> Tuple[List[Item], set]:
    """WALL SQUARE FEET ON THE ORDER, from the same wall result: for each wall type the drawings run from slab to deck,
    every named floor's length x that floor's height (lib.plan_deck_height: a slab the structural plans settle or a
    person confirmed). -> (rows, {(set, "Wall type X")} they speak for). A floor with no height yet, or whose walls are
    not finished, makes the figure "at least"."""
    from lib import plan_deck_height as dh
    from lib import plan_wall_confirm as wc
    deck = getattr(takeoff, "deck", None) or {}
    types = deck.get("types") or []
    full = {str(tag) for t in types for tag in t.get("tags") or []}
    tr = takeoff.trades
    rows: List[Item] = []
    spoken: set = set()
    for typ in sorted({t for f in fs for t in f.get("now_by_type") or {}} & full):
        got: Dict[str, Dict[str, float]] = OrderedDict()          # basis -> floor column -> SF
        heights: "OrderedDict[str, str]" = OrderedDict()
        no_height: List[str] = []
        walls_open: List[str] = []
        said: List[str] = []
        for f in fs:
            if f["status"] == wc.NOT_FINISHED:
                walls_open += [k for k in _wall_keys(f) if k not in walls_open]
                said.append(f"{f['name']} ({f['why_not']})")
            lf = (f.get("now_by_type") or {}).get(typ)
            if not lf or f.get("floors_none"):
                continue
            for fl in (f["floors"] or [None]):
                key = str(fl) if fl else _wall_keys(f)[0]
                made = dh.wall_square_feet(
                    [{"item": f"Wall type {typ}", "wall_type": typ, "level": wc._level_title(fl, f), "track": f["track"],
                      "sheet": f["sheet"], "gross_lf": lf, "net_lf": lf}],
                    deck.get("questions") or [], deck.get("answers") or {}, types)
                if not made:
                    no_height.append(key)
                for g in made:
                    if g.get("qty") is None:
                        continue
                    d = got.setdefault("sheetrock board" if g["basis"].startswith("Sheetrock") else "framing wall area", OrderedDict())
                    d[key] = round(d.get(key, 0.0) + g["qty"], 2)
                    heights[key] = g["height_text"]
        if not got:
            continue                                            # nothing picked anywhere: the "not given" line stands
        spoken.add((sk, f"Wall type {typ}"))
        types_open = bool((getattr(takeoff, "walls", None) or {}).get("types_open"))
        short = sorted(set(walls_open) | set(no_height) | ({k for d in got.values() for k in d} if types_open else set()),
                       key=_floor_order)
        picked = [p["text"] for p in (getattr(takeoff, "walls", None) or {}).get("type_picks") or []
                  if p["type"] == typ and _wall_set(p["track"]) == sk]
        why_parts = (["not finished: " + "; ".join(said)] if said else []) + \
                    ([f"no wall height yet for {floors_phrase(no_height)}"] if no_height else []) + \
                    ([TYPES_OPEN_WHY] if types_open else [])
        for basis, fl in got.items():
            qty = round(sum(fl.values()), 2)
            note = ". ".join(["Wall length x wall height (" + ", ".join(f"floor {k} {h}" for k, h in heights.items())
                              + "), door and window openings not taken out"] + picked)
            keys = sorted(set(fl) | set(short), key=_floor_order)
            least = bool(why_parts)
            short = short or (sorted(fl, key=_floor_order) if least else [])
            rows.append(Item(sk, TRADE_NAME["Walls"], f"Wall type {typ} {basis}", _r(qty), "SF", not least, "",
                             tuple((k, _r(fl.get(k, 0.0))) for k in keys), minimum=least, caveat=note,
                             minimum_why=f"No, at least {_feet(qty)} SF - " + "; ".join(why_parts) if least else "",
                             unfinished=tuple(short), total=True))
    return rows, spoken


def _wall_rows(takeoff) -> Tuple[List[Item], set, set]:
    """WHAT TO ORDER AND BY FLOOR READ THE ONE WALL RESULT (lib.plan_wall_confirm.takeoff): for each set it holds, one
    row per wall type, one for the walls whose type is not shown, and one for all of them, every floor counted once per
    floor it is for. -> (rows, the sheets they cover as (set, sheet)). A sheet with CAD layers is not in the result;
    its trade lines are added to the same rows."""
    from lib import plan_wall_confirm as wc
    result = getattr(takeoff, "walls", None) or {}
    floors = result.get("floors") or []
    tr = takeoff.trades
    covered = {(_wall_set(f["track"]), str(f["sheet"])) for f in floors}
    rows: List[Item] = []
    area_types: set = set()
    for sk in [k for k in SET_ORDER if any(_wall_set(f["track"]) == k for f in floors)]:
        fs = [f for f in floors if _wall_set(f["track"]) == sk]
        acc: Dict[str, Dict[str, float]] = OrderedDict()       # type -> floor column -> feet (framing)
        conc: Dict[int, Dict[str, float]] = OrderedDict()      # concrete: drawn thickness -> floor column -> feet
        block: Dict[int, Dict[str, float]] = OrderedDict()     # block (CMU): drawn thickness -> floor column -> feet
        bad: Dict[str, Dict[str, float]] = OrderedDict()       # the drawing and the legend disagree: type -> floor -> feet
        keys: List[str] = []
        unfinished: List[str] = []
        said: List[str] = []
        for f in fs:
            ks = _wall_keys(f)
            keys += [k for k in ks if k not in keys]
            if f["status"] == wc.NOT_FINISHED:
                unfinished += [k for k in ks if k not in unfinished]
                said.append(f"{f['name']} ({f['why_not']})")
            for into, field, as_ in ((acc, "now_by_type", str), (conc, "now_concrete", int), (bad, "now_conflict", str),
                                     (block, "now_block", int)):
                for typ, v in (f.get(field) or {}).items():
                    for k in ks:
                        d = into.setdefault(as_(typ), OrderedDict())
                        d[k] = d.get(k, 0.0) + v
        lines = [l for l in (tr.lines if tr is not None else []) if l.trade == "Walls" and l.basis.startswith("Gross LF")
                 and which_set(l.track) == sk and "thin to be a wall" not in l.item]
        layered = [l for l in lines if (sk, str(l.sheet)) not in covered]
        for l in layered:                                       # walls of a sheet with CAD layers
            typ = l.item[len("Wall type "):] if l.item.startswith("Wall type ") else l.item
            for k in ([str(x) for x in l.typical] or [floor_key(l.level)]):
                keys += [k] if k not in keys else []
                d = acc.setdefault(typ, OrderedDict())
                d[k] = d.get(k, 0.0) + float(l.qty or 0)
        keys.sort(key=_floor_order)
        unfinished.sort(key=_floor_order)

        types_open = bool(result.get("types_open"))
        said_of: "OrderedDict[int, OrderedDict]" = OrderedDict()           # concrete thickness -> the notes on it
        for f in fs:
            for c in f.get("concrete") or []:
                if c.get("note"):
                    said_of.setdefault(int(c["thickness_in"]), OrderedDict())[c["note"]] = None

        def total_of(types: Sequence[str]) -> Dict[str, float]:
            out: Dict[str, float] = OrderedDict()
            for k in keys:
                vals = [acc[t][k] for t in types if k in acc[t]]
                if vals:
                    out[k] = round(sum(vals), 2)
            return out

        def row(what: str, fl: Dict[str, float], cav: str = "", total: bool = False, open_: Sequence[str] = (),
                trade: str = "Walls") -> Item:
            qty = round(sum(fl.values()), 2)
            reasons = (["not finished: " + "; ".join(said)] if said else []) + list(open_)
            short_on = list(unfinished) if not open_ else sorted(set(unfinished) | set(fl), key=_floor_order)
            why = f"No, at least {_feet(qty)} feet - " + "; ".join(reasons) if reasons else ""
            short_on = short_on or (list(fl) if reasons else [])     # a plan that counts nothing is on no floor: all say it
            return Item(sk, TRADE_NAME[trade], what, _r(qty), "LF", not reasons, "",
                        tuple((k, _r(round(v, 2))) for k, v in fl.items()), minimum=bool(reasons), caveat=cav,
                        minimum_why=why, unfinished=tuple(short_on), total=total)
        unanswered = [TYPES_OPEN_WHY] if types_open else []
        disagreed = [DISAGREE_WHY] if bad else []

        kinds = sorted(t for t in acc if t not in (TYPE_NOT_SHOWN, "furring"))
        type_notes = list(dict.fromkeys(x for f in fs for x in f.get("type_notes") or []))
        picks = [p for p in result.get("type_picks") or [] if _wall_set(p["track"]) == sk]
        for t in kinds:
            rows.append(row(f"Wall type {t} (length)", total_of([t]), open_=unanswered,
                            cav=". ".join([p["text"] for p in picks if p["type"] == t]
                                          + [x for x in type_notes if f" type {t} " in x + " "])))
        if TYPE_NOT_SHOWN in acc:
            rows.append(row("Type not shown (length)", total_of([TYPE_NOT_SHOWN]), total=True,
                            open_=unanswered + disagreed, cav=". ".join(type_notes)))
        both = total_of(kinds + ([TYPE_NOT_SHOWN] if TYPE_NOT_SHOWN in acc else []))
        framed = total_of(kinds)
        length = OrderedDict((k, framed.get(k, 0.0)) for k in keys)     # every floor has its line, finished or not
        building = round(sum(both.values()), 2)                          # (what the Details wall sheets list)

        # ── everything that makes another number in this download differ from this one, in feet
        notes: List[str] = []
        check = [(f, e) for f in fs for e in f["counted"] if e.get("check")]
        if check:
            feet = sum(e["lf"] * wc.floor_count(f) for f, e in check)
            on = ", ".join(dict.fromkeys(f["name"] for f, _e in check))
            notes.append(f"Please check {_feet(feet)} feet of this ({on}): counted because the drawings prove it, though it "
                         "looks like it could be something else (under a room label, or on a column)")
        if tr is not None:
            mult = lambda l: len(l.typical) or 1  # noqa: E731
            wall_lines = [l for l in lines if l.item != "Wall type furring"]
            detail = round(sum(float(l.qty or 0) * mult(l) for l in wall_lines), 2)
            header = round(sum(float(getattr(l, "header_lf", 0.0) or 0.0) * mult(l) for l in wall_lines), 2)
            if abs(detail - building) > 0.05:
                unlisted = round(building + header - detail, 2)
                parts = ([f"they add {_feet(header)} feet of header over doorways"] if header > 0.05 else []) +                         ([f"they leave out {_feet(unlisted)} feet of wall they list in no type"] if unlisted > 0.05 else []) +                         ([f"{_feet(-unlisted)} feet more is in them for another reason"] if unlisted < -0.05 else [])
                notes.append(f"The Details wall sheets add up to {_feet(detail)} feet, not {_feet(building)}: "
                             + " and ".join(parts))
        typical = [f for f in fs if f["typical"] and (f.get("now_lf") or 0) > 0]
        for f in typical:
            notes.append(f"{f['name'][:1].upper() + f['name'][1:]}: {_feet(f['now_lf'])} feet on the drawing, counted {wc.floor_count(f)} times "
                         f"({_feet(f['now_lf'] * wc.floor_count(f))} feet); Walls by floor shows the drawing once")
        for key, words in (("excluded_lf", "left out of the length"), ("open_lf", "still open and not in this number")):
            feet = sum(f[key] * wc.floor_count(f) for f in fs)
            if feet > 0.05:
                notes.append(f"{_feet(feet)} feet {words} (listed on Walls by floor)")
        first = len(rows)
        rows.append(row(WALL_TOTAL, length, cav=". ".join(notes), total=True, open_=unanswered + disagreed))
        for t_ in sorted(conc, reverse=True):
            rows.append(row(f"Concrete walls, {t_} in (length)", conc[t_], cav=". ".join(said_of.get(t_) or []),
                            total=True, open_=disagreed, trade="Concrete"))
        for t_ in sorted(block, reverse=True):
            rows.append(row(f"Block walls (CMU), {t_} in (length)", block[t_], total=True, trade="Masonry"))
        for t in sorted(bad):
            rows.append(row(f"{t}: the drawing and the legend disagree (length)", bad[t], total=True,
                            cav=". ".join(["in neither the framed walls nor the concrete walls until the architect says which"]
                                          + list(dict.fromkeys(e["note"] for f in fs for e in f["counted"]
                                                               if e.get("material") == wc.CONFLICT and e["type"] == t
                                                               and "structural plan" in str(e.get("note"))))),
                            open_=[DISAGREE_WHY]))
        areas, spoken = _wall_area_rows(takeoff, sk, fs)
        rows += areas
        area_types |= spoken
        if "furring" in acc:
            rows.append(row(WALL_FURRING, total_of(["furring"]), total=True,
                            cav="painted on a concrete wall already counted; not added to any wall length"))
        # A LINE WITH NOTHING FOUND is left out; where it could still find something, it says none yet and why - never
        # "at least 0 feet"
        rows[first:] = [r if not (r.total and r.unit == "LF" and not r.qty) else
                        r._replace(what=r.what.replace(" (length)", "") + NONE_YET, qty=None, minimum=False, caveat="",
                                   floors=tuple((k, 0.0) for k in keys), unfinished=tuple(keys), minimum_why="",
                                   why=r.minimum_why.split(" - ", 1)[-1])
                        for r in rows[first:] if r.qty or r.minimum or not (r.total and r.unit == "LF")]
    return rows, covered, area_types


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
            cav = "; ".join(dict.fromkeys(seg for ln in lns if ln.check for seg in str(ln.check).split("; ") if seg)) or cav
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
    result_rows, covered, area_types = _wall_rows(takeoff)
    rows += result_rows
    by_result = {r.set_key for r in result_rows}
    #: (set) -> why a wall figure of it is only "at least"
    short = {r.set_key: (r.unfinished, r.minimum_why) for r in result_rows
             if r.minimum and r.unit == "LF" and "not finished: " in r.minimum_why}
    if tr is not None:
        wall: "OrderedDict[tuple, dict]" = OrderedDict()
        for l in tr.lines:
            if l.trade != "Walls" or not l.basis.startswith("Gross"):
                continue
            kind = "area" if l.basis.startswith("Gross SF") else "length"
            if kind == "length" and which_set(l.track) in by_result:
                continue                                        # the wall result's rows say the lengths
            d = wall.setdefault((which_set(l.track), l.item, kind), {"fl": OrderedDict(), "conf": False, "unit": l.unit, "meas": []})
            # ONE PLAN TITLED FOR FLOORS 5, 6, 7 counts once per named floor (ruling 2026-12-17), as the doors do
            for f in ([str(x) for x in getattr(l, "typical", ())] or [floor_key(l.level)]):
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
        # concrete walls of a set the wall result does not hold: their own lines, under Concrete
        made: "OrderedDict[tuple, Dict[str, float]]" = OrderedDict()
        for l in tr.lines:
            if l.trade == "Concrete" and l.item.startswith("Concrete walls, ") and which_set(l.track) not in by_result:
                d = made.setdefault((which_set(l.track), l.item), OrderedDict())
                for f in ([str(x) for x in getattr(l, "typical", ())] or [floor_key(l.level)]):
                    d[f] = d.get(f, 0.0) + float(l.qty or 0)
        for (sk, item), fl in made.items():
            rows.append(Item(sk, TRADE_NAME["Concrete"], f"{item} (length)", _r(sum(fl.values())), "LF", True, "",
                             tuple((f, _r(v)) for f, v in fl.items())))
        for t in tr.totals:
            if t.trade == "Walls":
                continue
            sk = which_set(t.track)
            if t.trade == "Plumbing stacks":
                what = _STACK_ITEM.get(t.item, t.item)
            elif t.trade in ("Concrete", "Sheetrock"):
                what = f"{t.item}: {_COLUMN_BASIS.get(t.basis, t.basis)}"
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
    # a room area the drawing PRINTS is a counted quantity (Plain.areas), not a line left out of the totals
    refused = [(which_set(l.set_label), l.trade, l.reason, l.level, _mark_of(l), str(l.sheets or "")) for l in takeoff.refused
               if not (l.scope == "Building" and "a building total would be short" in str(l.reason)
                       and (which_set(l.set_label), l.trade, l.item, l.tag) in floor_refused)
               and getattr(l, "stated", "") not in AREA_PRINTED_KINDS]
    if tr is not None:
        # (on a sheet the wall result covers, a wall with no type is its own "type not shown" row and a wall nobody has
        # settled is named with its floor: neither is a line "left out" here)
        refused += [(which_set(l.track), l.trade, l.reason, l.level, "", str(l.sheet or "")) for l in tr.refused
                    if not (l.trade == "Walls" and (which_set(l.track), str(l.sheet)) in covered
                            and (l.item == "Wall, no type" or l.item.startswith("Wall type "))
                            and not is_sf_refusal(l.reason))]
    marks: Dict[Tuple[str, str, str], List[str]] = defaultdict(list)
    sf_types: Dict[str, set] = defaultdict(set)
    sf_lines = [(which_set(l.track), l.item) for l in (tr.refused if tr is not None else []) if is_sf_refusal(l.reason)
                and (which_set(l.track), l.item) not in area_types]      # (those have their square-foot row from the result)
    for sk, item in sf_lines:
        sf_types[sk].add(item)
    printed: List[PrintedRoom] = []
    for l in takeoff.refused:
        if getattr(l, "stated", ""):
            sent, _, det = l.reason.partition(" Detail: ")
            who = str(l.tag or "")
            unit = who if who and who != l.item else ""
            printed.append(PrintedRoom(which_set(l.set_label), unit, str(l.item or ""), l.stated, sent, l.sheets,
                                       det, l.stated_sf, str(l.level or "")))
    for sk, trade, reason, level, mark, sheet in refused:
        if is_sf_refusal(reason):
            continue            # square-foot refusals are not walls left out of the length totals
        tn = TRADE_NAME.get(trade, trade)
        why = short_reason(trade, reason, level)
        riser = "leader line runs into too many" in str(reason) or (
            re.search(r"not located|no pipe circle", str(reason).lower()) and trade == "Plumbing stacks")
        if riser and sheet:
            # ONE PLAIN LINE PER SHEET: which sheet, which floor, and what is missing - not one entry per tag
            where = floors_phrase(floor_keys(level)) if level and floor_keys(level) != ["Other"] else ""
            why = f"sheet {sheet.split('.')[0]}{' (' + where + ')' if where else ''}: {why}. Count the risers on this sheet by hand"
        key = (sk, tn, why)
        nc[key] += 1
        if mark and trade == "Equipment" and mark not in marks[key]:
            marks[key].append(mark)
        if reason is not None and ("no wall layer" in str(reason).lower()):
            nouns[key] = ("sheet", "sheets")
        elif riser:
            nouns[key] = ("riser tag", "riser tags")
    for sk in sf_types:
        why_ = f"{WALL_HEIGHT_WHY} ({_type_names(sf_types[sk])})"
        rows = [r._replace(why=why_) if r.set_key == sk and r.what == WALL_AREA_ITEM else r for r in rows]
        if not any(r.set_key == sk and r.what == WALL_AREA_ITEM for r in rows):
            rows.append(Item(sk, TRADE_NAME["Walls"], WALL_AREA_ITEM, None, "SF", False, why_))
    rows.sort(key=lambda r: (rank[r.set_key], order.get(r.trade, 99)))
    # any other wall figure of a set with an unfinished floor (square feet from a picked height) is "at least" too
    rows = [r._replace(checked=False, minimum=True, unfinished=short[r.set_key][0],
                       minimum_why=f"No, at least {_fmt(r.qty)} - not finished: " + short[r.set_key][1].split("not finished: ", 1)[-1])
            if r.trade == TRADE_NAME["Walls"] and r.set_key in short and r.qty is not None and not r.minimum else r
            for r in rows]
    notc = [NotChecked(sk, t, (", ".join(marks[(sk, t, w)]) + ": " + w) if marks.get((sk, t, w)) else w, n, "gap",
                       nouns.get((sk, t, w), ())) for (sk, t, w), n in sorted(
        nc.items(), key=lambda kv: (rank[kv[0][0]], order.get(kv[0][1], 99), -kv[1]))]
    # a floor nothing gives the slab of says so by name, with its reason
    from lib.plan_deck_height import NO_SLAB_MARK
    said = dict.fromkeys((which_set(l.track), str(l.reason)) for l in (tr.refused if tr is not None else [])
                         if is_sf_refusal(l.reason) and NO_SLAB_MARK in str(l.reason))
    for sk, why in said:
        notc.append(NotChecked(sk, TRADE_NAME["Walls"], "Wall square feet: " + why.replace("Square feet not given: ", ""), 1, "sf"))
    for sk in sorted(sf_types, key=lambda k: rank[k]):
        n = len(sf_types[sk])
        notc.append(NotChecked(sk, TRADE_NAME["Walls"], f"Wall square feet: {WALL_HEIGHT_WHY[0].lower() + WALL_HEIGHT_WHY[1:]} ({_type_names(sf_types[sk])})", n, "sf"))
    notc.sort(key=lambda n: (rank[n.set_key], order.get(n.trade, 99), n.kind == "sf"))
    printed.sort(key=lambda q: (rank[q.set_key], q.unit == "", q.unit, q.name, q.figure or 0.0))
    arows, aleft = area_rows(printed, _sheet_floors(takeoff))
    return Plain(rows, notc, height, tuple(printed), tuple(arows), tuple(aleft), _type_gaps_of(takeoff, rows),
                 typical_floors_of(takeoff), bool(result_rows))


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
PRINTED_INTRO = ("These areas are printed on the drawings. Nobody measured them. Each one is counted in the Room "
                 "areas table above, as printed, and is NOT in any other total. Where a plan label and the apartment table "
                 "print the same figure it says so.")
AREA_TITLE = "Room areas, as printed on the drawings (not measured)"
AREA_INTRO = ("Each figure is an area the drawing itself prints for a room. Nobody measured it. A room counts once. "
              "A room whose name could not be read whole, or where the plan and the apartment table print "
              "different areas, is left out and listed below.")


def area_table(p: "Plain", k: str) -> Tuple[List[str], List[List[Any]], List[Any], List[str]]:
    """(the column names, one row per floor, the building row, the typical-floor notes) of one set's room areas.
    A cell is "rooms / sq ft"; the last two columns are the whole floor."""
    rs = [r for r in p.areas if r.set_key == k]
    groups = [g for g in AREA_GROUPS if any(r.group == g for r in rs)]
    floors = sorted({r.floor for r in rs}, key=_floor_order)
    cols = ["Floor"] + groups + ["Rooms on the floor", "Sq ft on the floor"]
    rows: List[List[Any]] = []
    for f in floors:
        by = {r.group: r for r in rs if r.floor == f}
        typ = any(r.typical_rooms for r in by.values())
        rows.append([("Floor not shown on the plan" if f == "Other" else floor_label(f)) + (" (typical)" if typ else "")]
                    + [(f"{by[g].rooms} / {_fmt(_r(by[g].sf))}" if g in by else "") for g in groups]
                    + [sum(r.rooms for r in by.values()), _r(round(sum(r.sf for r in by.values()), 2))])
    tot = ["Whole building"] + [
        (f"{sum(r.rooms for r in rs if r.group == g)} / {_fmt(_r(round(sum(r.sf for r in rs if r.group == g), 2)))}") for g in groups] + [
        sum(r.rooms for r in rs), _r(round(sum(r.sf for r in rs), 2))]
    tf = sorted({r.floor for r in rs if r.typical_rooms}, key=_floor_order)
    notes = []
    if tf:
        notes.append(f"Typical: {floors_phrase(tf)} share one plan that is drawn once and titled for all of them. Its rooms are "
                     "counted once for each floor it names, so each of those floors shows them.")
    t = area_totals(p, k)
    if t["unread"] or t["disagree"]:
        notes.append("Left out of the figures above: " + area_words(t).split(". Left out: ", 1)[-1]
                     + ". They are listed below, with both numbers where the plan and the table disagree.")
    return cols, rows, tot, notes


def printed_who(q: "PrintedRoom") -> str:
    return f"Apartment {q.unit}" if q.unit else "Floor level"

def _counted_words(n: int) -> str:
    return "No items are counted" if n == 0 else f"{n} item{'s are' if n != 1 else ' is'} counted"


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _names(names: Sequence[str], limit: int = 6) -> str:
    names = list(names)
    return ", ".join(names[:limit]) + (f" and {len(names) - limit} more" if len(names) > limit else "")


def area_words(t: Dict[str, Any]) -> str:
    """The Room areas line: rooms and square feet in the same unit on both sides, said to be as printed."""
    total = t["rooms"] + t["unread"] + t["disagree"]
    out = f"{t['rooms']:,} of {total:,} printed areas counted, {round(t['sf']):,} sq ft in all, as printed on the drawings (not measured)"
    gone = []
    if t["unread"]:
        gone.append(f"{t['unread']} whose room name could not be read whole")
    if t["disagree"]:
        gone.append(f"{t['disagree']} where the plan and the apartment table print different areas")
    return out + (f". Left out: {' and '.join(gone)}" if gone else "")


def _not_counted_name(r: "Item") -> str:
    """A row's name in "Not counted: ...": wall square feet says which wall types it means."""
    m = re.search(r"\(([^()]*)\)\s*$", str(r.why or "")) if r.what == WALL_AREA_ITEM else None
    return f"{r.what} for {m.group(1)}" if m else r.what


def tallies(p: Plain, heights: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    """One plain line per trade, each comparing like with like: a trade's TYPES counted of its types, rooms of rooms,
    riser tags of riser tags. Never one ratio across different units. Read only; every number is counted from the
    same rows and left-out entries the PDF prints."""
    sets = [k for k in SET_ORDER if any(r.set_key == k for r in p.rows) or any(n.set_key == k for n in p.not_checked)
            or any(a.set_key == k for a in p.areas) or any(s == k for s, _kind, _n in p.area_left)]
    out: List[Dict[str, Any]] = []
    for k in sets:
        pre = f"{SET_NAME[k]}: " if len(sets) > 1 else ""
        for tname in trades_for(p, k):
            rows = [r for r in p.rows if r.set_key == k and r.trade == tname]
            gaps = [n for n in p.not_checked if n.set_key == k and n.trade == tname and n.kind == "gap"]
            if tname == TRADE_NAME["Areas"]:
                # the printed areas are said once, below; what is left here is the areas the program itself checked
                if not rows:
                    continue
                gaps = []
                label = "Room areas checked on the plans"
            else:
                label = tname
            tgaps = sum(len(m) for sk2, t2, m in p.type_gaps if sk2 == k and t2 == tname)
            other = list(gaps)
            pl_refused: List[str] = []
            if tname == TRADE_NAME["Plumbing"]:
                # each refused plumbing mark is a fixture TYPE that was not counted (KS, a drain, a heater): it
                # belongs in the types the line counts of, named by its mark, never in the sheets/lines unit
                pl_refused = list(OrderedDict.fromkeys(
                    (lambda nm: nm if len(nm) <= 40 else "the plumbing fixtures")(str(n.what).split(":")[0].split(" on ")[0].strip())
                    for n in gaps))
                tgaps += len(pl_refused)
                other = []
            all_rows = rows
            summed = [r for r in rows if r.total and r.qty is not None]      # walls counted by the foot: no "types" among them
            rows = [r for r in rows if not r.total]
            exact = [r for r in rows if r.checked]
            least = [r for r in rows if r.minimum]
            none = [r for r in rows if not r.checked and not r.minimum]
            total = len(rows) + tgaps
            if total:
                line = f"{label}: {len(exact)} of {_plural(total, 'type', 'types')} counted"
                if least:
                    line += f" exactly; {len(least)} more {'is' if len(least) == 1 else 'are'} \"at least\" counts"
                if none:
                    line += f". Not counted: {_names([_not_counted_name(r) for r in none])}"
                if pl_refused:
                    line += f"{'. ' if not none else '; '}Not counted: {_names(pl_refused)} (the reason is under \"What was left out\")"
                elif tgaps and rows:
                    line += f"{'. ' if not none else '; '}{_plural(tgaps, 'more type', 'more types')} could not be matched to the drawings"
            elif summed:
                line = f"{label}: counted " + "; ".join(
                    f"{r.what.replace(' (length)', '')}, {'at least ' if r.minimum else ''}{_fmt(r.qty)} "
                    f"{'feet' if r.unit == 'LF' else r.unit}" for r in summed)
            else:
                line = "; ".join(r.what for r in all_rows if r.what.endswith(NONE_YET)) or f"{label}: nothing could be counted"
            # entries that are not types (riser tags, sheets) are said in their own unit, beside the count, never in it
            left = _left_words(other, bool(rows) or tgaps > 0)
            if left:
                line += f". Left out: {left}"
            if tname == TRADE_NAME["Walls"] and heights and heights.get("floors"):
                # lib.plan_deck_height: the full-height wall heights a person picked from the drawings' options
                n_set, n_wait = heights.get("settled", 0), heights.get("waiting", 0)
                if n_set or n_wait:
                    # the structural plans settle the slab on some floors; others are picked by a person or still wait for one
                    line += (f"; heights known for {heights.get('picked', 0) + n_set} of {_plural(heights['floors'], 'floor', 'floors')}"
                             f" ({n_set} from the structural plans, {heights.get('picked', 0)} picked)"
                             + (f"; {n_wait} still need an answer" if n_wait else ""))
                else:
                    line += f"; heights picked for {heights.get('picked', 0)} of {_plural(heights['floors'], 'floor', 'floors')}"
            out.append({"trade": tname, "set": k, "text": pre + line + ".", "counted": len(exact), "of": total,
                        "unit": "types", "at_least": len(least)})
        t = area_totals(p, k)
        if t["rooms"] or t["unread"] or t["disagree"]:
            out.append({"trade": TRADE_NAME["Areas"], "set": k, "text": pre + TRADE_NAME["Areas"] + ": " + area_words(t) + ".",
                        "counted": t["rooms"], "of": t["rooms"] + t["unread"] + t["disagree"], "unit": "printed areas", "sf": t["sf"]})
    order = {v: i for i, v in enumerate(TRADE_NAME.values())}
    out.sort(key=lambda d: (SET_ORDER.index(d["set"]), order.get(d["trade"], 99)))
    return out


def _left_words(ns: Sequence["NotChecked"], has_rows: bool) -> str:
    """What a trade left out that is NOT one of its types, in its own unit (riser tags, sheets). One entry says why;
    several (one per sheet) say how many sheets. A trade with rows says nothing for plain per-floor lines: its rows
    already say "not counted" for them."""
    by: Dict[Tuple[str, str], List["NotChecked"]] = OrderedDict()
    for n in ns:
        if n.noun:
            by.setdefault(tuple(n.noun), []).append(n)
        elif not has_rows:
            by.setdefault(("line", "lines"), []).append(n)
    parts = []
    for (one, many), g in by.items():
        c = sum(n.count for n in g)
        head = f"{c} {one if c == 1 else many}"
        if len(g) == 1:
            head += f" ({g[0].what.rstrip('.')})"
        elif g[0].what.startswith("sheet "):
            head += f" on {len(g)} sheets (the list below says which)"
        parts.append(head)
    return "; ".join(parts)


def summary(p: Plain, heights: Optional[Dict[str, int]] = None) -> dict:
    """The numbers the screen's Quantities card says, counted from the SAME Plain the PDF and the workbook's first
    sheet are printed from: `checked` = rows whose number is shown as checked ("Yes"), `not_checked` = the PDF's
    "Not checked (N)" total. `by_trade` is the headline: one line per trade, like with like. Read only; nothing here
    is a new measurement."""
    sets = [k for k in SET_ORDER if any(a.set_key == k for a in p.areas)]
    areas = [dict(zip(("set", "rooms", "sf", "unread", "disagree"), (k, t["rooms"], t["sf"], t["unread"], t["disagree"])))
             for k in sets for t in [area_totals(p, k)]]
    return {"checked": sum(1 for r in p.rows if r.checked), "not_checked": sum(n.count for n in p.not_checked),
            # one entry per Not-checked entry, in the page's own plain words (the counts add up to `not_checked`)
            "left_out": [{"trade": n.trade, "what": n.what, "count": n.count} for n in p.not_checked],
            "by_trade": [{"trade": t["trade"], "text": t["text"], "counted": t["counted"], "of": t["of"], "unit": t["unit"]}
                         for t in tallies(p, heights)],
            "room_areas": areas}


def floor_label(f: str) -> str:
    return f"Floor {f}" if f.isdigit() else f


def trades_for(p: Plain, k: str) -> List[str]:
    """Every trade that has a row or a not-checked item in set k, in page order."""
    have = {r.trade for r in p.rows if r.set_key == k} | {n.trade for n in p.not_checked if n.set_key == k}
    order = list(TRADE_NAME.values())
    return sorted(have, key=lambda t: order.index(t) if t in order else 99)


def trade_heading(trade: str, all_walls: bool = False) -> str:
    return "Walls (typed walls only)" if trade == TRADE_NAME["Walls"] and not all_walls else trade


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
    return [k for k in SET_ORDER if (any(r.set_key == k for r in p.rows) or any(a.set_key == k for a in p.areas)) and only in (None, k)]


FOOTNOTE = ("Counts are for the whole building where a row says Yes. A row marked Not counted has no building number because "
            "part of it was not counted (the By floor page shows which floors). Wall lengths do not include the "
            "header over a door that could not be matched on the drawing.")
BY_FLOOR_INTRO = ("The same numbers, split by floor. The last column is the whole building. \"not counted\" means the "
                  "drawings did not let us count that floor; an empty box means there are none on that floor.")


def floor_name_cell(r: "Item") -> str:
    """A by-floor row's first cell: the unit is said where the name does not."""
    plain_name = r.unit == "each" or r.what.endswith("(length)") or r.what.endswith(NONE_YET)
    return r.what if plain_name else f"{r.what} ({shown_unit(r.unit)})"


def footnote(p: "Plain") -> str:
    """The order page's footnote. With no floor to show, it does not send anyone to the By floor page."""
    return FOOTNOTE if p.floors_used() else FOOTNOTE.replace(" (the By floor page shows which floors)", "")


def no_floors(p: "Plain") -> str:
    """Why the By floor page has no floor columns."""
    why = list(dict.fromkeys(r.minimum_why or r.why for r in p.rows if r.minimum_why or r.why))
    return "No floor is shown yet: nothing on a known floor has been counted" + (". " + why[0] if why else "") + "."


def floor_cells(r: "Item", floors: Sequence[str]) -> List[Any]:
    """One by-floor row: the number, "not counted" for a refused floor, None (blank) for none on that floor,
    then the whole building (a number only when the row is checked)."""
    d = dict(r.floors)

    def cell(f):
        if f in r.not_counted:
            return NOT_COUNTED_CELL
        if f in r.unfinished:
            return f"at least {_fmt(d[f])}" if d.get(f) else "not finished"
        return d.get(f)
    whole = "none counted yet" if r.what.endswith(NONE_YET) else NOT_COUNTED_CELL if r.qty is None else f"at least {_fmt(r.qty)}" if r.unfinished else r.qty
    return [cell(f) for f in floors] + [whole]


def floor_notes(p: Plain, k: str) -> List[str]:
    """The yellow "Check this line" sentence under a by-floor table: the rows whose per-floor numbers are counts
    from tag symbols, grouped by what is said of them."""
    by: Dict[str, List[str]] = OrderedDict()
    for r in p.rows:
        if r.set_key == k and (r.floors or r.not_counted) and r.caveat and r.floors:
            by.setdefault(r.caveat, []).append(r.what)
    return [f"{CAVEAT_TITLE}: {', '.join(names)} - {cav}." for cav, names in by.items()]


def html(p: Plain, *, project_name: str = "", generated: str = "", only: Optional[str] = None,
         walls: Sequence[Tuple[str, dict]] = ()) -> str:
    e = _html.escape
    sets = _sets(p, only)
    floors = p.floors_used()
    out = [f"<!doctype html><html><head><meta charset='utf-8'><style>{_CSS}</style></head><body>",
           "<h1>What to order</h1>",
           f"<p class='meta'><b>Project:</b> {e(project_name or '-')} &nbsp;&nbsp; <b>Date:</b> {e(generated or '-')}<br>"
           f"<b>Drawings:</b> {e(' and '.join(SET_NAME[k] for k in sets) or '-')}</p>"
           f"<p class='intro'>{e(INTRO)}</p>"]
    tl = [t for t in tallies(p) if only in (None, t["set"])]
    if tl:
        out.append("<h2>What was counted, trade by trade</h2><ul>" + "".join(f"<li>{e(t['text'])}</li>" for t in tl) + "</ul>")
    for si, k in enumerate(sets):
        out.append(f"<h2>{e(SET_NAME[k])}</h2>")
        for tname in trades_for(p, k):
            trs = [r for r in p.rows if r.set_key == k and r.trade == tname]

            def chk(r):
                return (f"<span class='warn'>Yes, see note below</span>" if r.caveat else "<span class='yes'>Yes</span>") if r.checked else f"<span class='no'>{e(r.checked_text)}</span>"
            if not trs:
                out.append(f"<h3>{e(trade_heading(tname, p.all_walls))}</h3>")
            elif len(trs) > 5 and not any(r.caveat or r.why.startswith(NOT_COUNTED) for r in trs):   # long lists go two side by side to keep the page short
                half = (len(trs) + 1) // 2
                out.append(f"<h3>{e(trade_heading(tname, p.all_walls))}</h3><table><colgroup><col style='width:31%'><col style='width:12%'><col style='width:7%'>"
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
                out.append(f"<h3>{e(trade_heading(tname, p.all_walls))}</h3><table><colgroup><col style='width:52%'><col style='width:11%'><col style='width:7%'>"
                           "<col style='width:30%'></colgroup><tr><th width='52%'>Item</th><th width='11%' class='n'>How many</th><th width='7%'>Unit</th><th width='30%'>Count sure?</th></tr>")
                for r in trs:
                    out.append(f"<tr><td class='i'>{e(r.what)}</td><td class='n'>{_fmt(r.qty)}</td><td>{e(shown_unit(r.unit))}</td><td>{chk(r)}</td></tr>")
                    if r.caveat:
                        out.append(f"<tr><td colspan='4'><div class='hdrnote'><b>{CAVEAT_TITLE}:</b> {e(r.what)} - {e(r.caveat)}.</div></td></tr>")
            if trs:
                out.append("</table>")
            nit = not_in_totals(p, k, tname)
            if nit:
                out.append(f"<p class='gap'>{e(nit[1])}</p>")
    out.append(f"<p class='small'>{e(footnote(p))}</p>")
    if walls:
        out.append(_walls_html(walls))
    for k in [k for k in sets if any(a.set_key == k for a in p.areas)]:
        cols, arows, atot, notes = area_table(p, k)
        out.append(f"<h2>{e(AREA_TITLE)}{(' - ' + e(SET_NAME[k])) if len(sets) > 1 else ''}</h2><p class='intro'>{e(AREA_INTRO)}</p>"
                   "<p class='small'>Each box is: rooms / square feet.</p><table><tr>"
                   + "".join(f"<th class='{'n' if i else ''}'>{e(c)}</th>" for i, c in enumerate(cols)) + "</tr>")
        for r in arows + [atot]:
            b = "<b>" if r is atot else ""
            bb = "</b>" if r is atot else ""
            out.append("<tr>" + "".join(f"<td class='{'n' if i else ''}'>{b}{e(_fmt(c) if isinstance(c, (int, float)) else str(c))}{bb}</td>" for i, c in enumerate(r)) + "</tr>")
        out.append("</table>" + "".join(f"<p class='hdrnote'>{e(n)}</p>" for n in notes))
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
    if not floors:
        out.append(f"<p>{e(no_floors(p))}</p>")
    for k in [k for k in sets if floors and any(r.set_key == k for r in p.rows)]:
        out.append((f"<h2>{e(SET_NAME[k])}</h2>" if len(sets) > 1 else "") + "<table><tr><th>Item</th>"
                   + "".join(f"<th class='n'>{e(p.floor_heading(f))}</th>" for f in floors) + "<th class='n'>Whole building</th></tr>")
        for r in p.rows:
            if r.set_key == k and (r.floors or r.not_counted):
                cells = floor_cells(r, floors)

                def cell(v, last=False):
                    t = (f"<span class='no'>{e(v)}</span>" if isinstance(v, str) else _fmt(v))
                    return f"<td class='n'>{'<b>' + t + '</b>' if last and v != NOT_COUNTED_CELL else t}</td>"
                out.append(f"<tr><td>{e(floor_name_cell(r))}</td>"
                           + "".join(cell(v) for v in cells[:-1]) + cell(cells[-1], True) + "</tr>")
        out.append("</table>")
        for note in floor_notes(p, k):
            out.append(f"<div class='hdrnote'>{e(note)}</div>")
    nc = [n for n in p.not_checked if only in (None, n.set_key)]
    out.append(f"<h2>Not checked ({sum(n.count for n in nc)})</h2><p class='intro'>{_counted_words(sum(1 for r in p.rows if r.checked))} above. The entries below (a count of rooms, riser tags or sheets, then why) are NOT in the numbers above. Please check them by hand on the drawings.</p><ul>")
    for n in nc:
        out.append(f"<li><b>{(e(SET_NAME[n.set_key]) + ' - ') if len(sets) > 1 else ''}{e(n.trade)}:</b> {(((left_out_words(n.trade, n.count, n.noun) + ' - ') if n.noun else (str(n.count) + ' x ')) if n.kind == 'gap' else '')}{e(n.what)}</li>")
    out.append("</ul></body></html>")
    return "".join(out)
