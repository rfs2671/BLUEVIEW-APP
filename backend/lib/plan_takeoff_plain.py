"""The plain takeoff list, from the takeoff's own lines (pure: no database, no PDF).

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

from lib import plan_count_questions as _pcq
from lib.plan_printed_count import AGAIN as _DRAWN_AGAIN, SAID as _SAID
from lib import plan_floor_order as FO
from lib import plan_light_said as _pls
from lib import plan_takeoff_pipes as _pipes, plan_words as _W
from lib.plan_isolation import LEFT_OUT, TWICE
from lib.plan_text import SHEET_LEAD

SET_NAME = {"filed": "City-filed drawings", "latest": "Latest drawings"}
SET_ORDER = ("latest", "filed")

WALLS_TITLE = "Walls, floor by floor"
WALLS_INTRO = ("Wall length measured along the wall, doors not taken out. A floor has a length only when all of it is "
               "read from the drawings or checked by a person. Pieces left out and still open are listed with their length.")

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


INTRO = ("How many of each thing the drawings show, for the whole building. A line says it was read from the drawings, "
         "or checked by a person, only when every floor of it could be counted; otherwise it says Not finished and names "
         "what is left out. A red or yellow box means something needs your attention.")
CAVEAT_TITLE = "Check this line"

_WALL_BASIS = {
    "Gross LF (framing, plus headers)": "Wall length (doors included)",
    "Gross LF (measured wall runs)": "Wall length (doors included; some door headers not counted)",
    "Gross LF (concrete)": "Concrete or block wall length (doors included)",
    "Gross LF (furring)": "Furring length (doors included)",
    "Gross LF (wall length)": "Wall length (doors included); what it is built of is not known",
    "Framing LF (plus headers)": "Framing on the concrete, length (doors included)",
    "Furring LF": "Furring length (doors included)",
    "Net LF (sheetrock)": "Wall length (doors taken out)",
    "Net LF (openings taken out)": "Wall length (doors taken out)",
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
#: a scheduled mark not found on some floors (lib.plan_takeoff_export._not_found_lines): the app's own sentences, said whole
_NOT_FOUND = re.compile(r"(?:type )?\S+ is in the (?:door|window) schedule, but no (?:type )?\S+ (?:door|window) tag was found on [^;]+?\."
                        r"(?: A person checked the places where it is printed on [^;]+?: none is a tag\.)?")
_NOT_FOUND_OF = re.compile(r"((?:type )?\S+) is in the (door|window) schedule, but no \1 \2 tag was found on ([^;]+)\Z")
_ZERO = re.compile(r"0 on [^;]+?, checked by [^;]+")
NOT_COUNTED = "Not counted for the whole building"
NOT_COUNTED_CELL = "not counted"
NOT_FINISHED_CELL = "not finished"


ALL_TAGS = "(all)"
AT_LEAST_WHY = "At least this many - some tags on the drawing could not be read"
AT_LEAST_NAME = " (at least)"
_SHORT = re.compile(r"at least this many: ((?:\d+ (?:more|of them)|the (?:doors|windows) on) [^;]+)")
_MORE = re.compile(r"(\d+) more doors? on (.+?) may be this wide and (?:is|are) not counted")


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
    least_floors: Tuple[str, ...] = ()   # the floors whose own number is "at least"; the others stand proven
    unfinished: Tuple[str, ...] = ()   # floors whose walls are not finished: their cell is "at least"
    so_far: Tuple[str, ...] = ()   # floors where a person said that walls are missing or wrong: the number can be too high as well as too low,
    #                                so it is "counted so far, not settled" (lib.plan_wall_confirm.SO_FAR) and never "at least"
    open_why: Optional[str] = None   # of a row with `so_far` floors: why its other floors are open as well, "" when they are settled, None when nobody said
    total: bool = False     # the sum of the rows above it (or a part of them by another name): not a type of its own

    checked_by: Tuple[str, ...] = ()        # the people who confirmed EVERY line of this row from the drawing
    part_checked_by: Tuple[str, ...] = ()   # ... only some of it
    exact: str = ""         # why the number is exact, in plain words: a schedule on another sheet says the same number
    sizes: str = ""         # one line for every numbered door of a type: how many of each size
    numbers: str = ""       # ... and the doors' own numbers

    @property
    def how(self) -> str:
        """Read from the drawings, or checked by a person: the words for a finished row."""
        return _W.read_words(self.checked_by, self.part_checked_by)

    @property
    def how_exact(self) -> str:
        """... with why the number is exact, where a schedule on another sheet says the same."""
        return f"{self.how}: {self.exact}" if self.exact else self.how

    @property
    def checked_text(self) -> str:
        if self.minimum:
            return _W.not_finished(self.minimum_why or AT_LEAST_WHY)
        if self.checked:
            return f"{self.how_exact} - {self.caveat}" if self.caveat else self.how_exact
        return _W.not_finished(self.why)


def _person_names(said: str) -> List[str]:
    """The names in a person's sentence: "counted by Ann Lee, Project Manager, 17 Dec 2026 and ...: confirmed ..." or
    "... door confirmed by Ann Lee, Project Manager, 17 Dec 2026"."""
    m = re.search(r"(?:counted by|door confirmed by) ([^:;(]+)", said)
    return [w.split(",")[0].strip() for w in m.group(1).split(" and ") if w.split(",")[0].strip()] if m else []


def _checked_by(shares: Iterable[Sequence[str]]) -> Dict[str, Tuple[str, ...]]:
    """What a row says of who checked it, from the people behind each part of its number (nobody: the app alone read that
    part). Every part a person's: checked by them; only some: partly checked."""
    shares = [[n for n in names_ if n] for names_ in shares]
    who = tuple(dict.fromkeys(n for names_ in shares for n in names_))
    return {} if not who else {"checked_by": who} if all(shares) else {"part_checked_by": who}


def _names_only(who: Any) -> List[str]:
    """"Ann Lee (Project Manager) and Bo Ray (Admin)" -> ["Ann Lee", "Bo Ray"]."""
    return [w.strip() for w in re.sub(r"\s*\([^)]*\)", "", str(who or "")).split(" and ") if w.strip()]


def _height_people(note: Any) -> List[str]:
    """Who chose the height a line was made with, from its own note (lib.plan_deck_height.provenance)."""
    m = re.search(r"height picked by ([^,;(]+),|(?:^|; )([^;(]+?) (?:entered|kept the) ", str(note or ""))
    return [(m.group(1) or m.group(2)).strip()] if m else []


class NotChecked(NamedTuple):
    set_key: str
    trade: str
    what: str               # a short plain reason
    count: int
    kind: str = "gap"      # "gap": items left out of a total; "sf": the wall square feet line; "named": a sheet that leaves no total short;
                           # "check": counted, worth a look; "more": about a floor whose number is in the total, and may be larger;
                           # "settled": shown to be something else, in no number and no question
    noun: Tuple[str, str] = ()   # what one counted entry IS when it is not a "line" (a sheet, a riser tag)
    places: Tuple[Tuple[str, str], ...] = ()   # every (set, trade) it is left out of, when more than its own: one entry, said once

    def of(self) -> Tuple[Tuple[str, str], ...]:
        return self.places or ((self.set_key, self.trade),)

    def in_set(self, k: Optional[str]) -> bool:
        return k is None or any(s == k for s, _t in self.of())

    def sets_said(self) -> str:
        return " and ".join(SET_NAME[k] for k in SET_ORDER if self.in_set(k))


class PrintedRoom(NamedTuple):
    """A room area the drawing PRINTS that nothing measured: never in a total,
    never "checked" (lib.plan_areas.stated_text says how it is stated)."""
    set_key: str
    unit: str               # the apartment its table heading names, "" at floor level
    name: str
    kind: str               # twice | plan | table | refused | unread | no_area (closets with none) | not_room (a figure that is no room of its own)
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
    area_left: Tuple[Tuple[str, str, int], ...] = ()    # (set, "unread" | "refused" | "not_room", figures): printed, NOT counted
    type_gaps: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = ()   # (set, trade, marks): types with no row of their own
    to_check: Tuple[NotChecked, ...] = ()   # what IS in the numbers and a person should look at
    passed_over: Tuple[NotChecked, ...] = ()   # looked at and shown to be something else: in no number and no question
    more: Tuple[NotChecked, ...] = ()       # what IS in the numbers as "at least", and may be larger
    typical: Tuple[Tuple[str, str], ...] = ()      # (floor, sheet): floors one typical plan is counted for, e.g. ("5", "A-105")
    design: Any = None                      # the set's interior design sheets (lib.plan_design_sheets), None: nobody looked

    @property
    def finishes(self) -> str:
        """What is said of the mirrors, wall tile and other finishes no floor plan shows."""
        from lib import plan_design_sheets as D
        return D.said(self.design)

    def floor_heading(self, f: str) -> str:
        """The column heading of floor f: "Floor 5 - typical (A-105)" when the figures on it are one plan counted per named floor."""
        sh = dict(self.typical).get(f)
        return floor_label(f) + (f" - typical ({sh})" if sh else "")

    def left_out(self) -> List[NotChecked]:
        """What is NOT in the numbers."""
        return list(self.not_checked)

    def may_be_more(self) -> List[NotChecked]:
        """What IS in the numbers as "at least", and what may be added to it."""
        return list(self.more)

    def please_check(self) -> List[NotChecked]:
        """What IS in the numbers and worth a person's look."""
        return list(self.to_check)

    def settled(self) -> List[NotChecked]:
        """What was looked at and is something else: shown at the very end, never among what is open."""
        return list(self.passed_over)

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


#: a door named with its number, the reason, and the sheet it is on (lib.plan_plan_tags)
_DOOR_LINE = re.compile(
    r"(?s)(?:(?:\S+ or )*\S+ \(\d+\): (?:no doors? (?:is|are) drawn at|no door could be read at|the doors? drawn at|a door is drawn at"
    r"|the tag says|this door is drawn|these doors are drawn|a leaf of another width is drawn|a mark stands between|a mark that no door was read at|(?:this door stands|these doors stand) in one doorway|the width printed at|(?:this door is|these doors are) drawn the same|this door has no swing|these doors have no swing|(?:this mark|these marks) (?:is|are) (?:the second|drawn in another)|nothing is drawn like a door"
    r"|the door at (?:this tag|each of these tags) is|this one stands (?:in|outside) the plans?|these stand (?:in|outside) the plans?|these numbers stand|this number stands|whether this number is|(?:this mark|these marks) stands?|this mark is printed on the plan|these marks are printed on the plan|the line drawn from|the door nearest to|the mark \S+ stands at the same door),? .*"
    r"|\d+ doors? (?:is|are) drawn on a layer named .*"
    r"|\d+ door swings? (?:is|are) drawn at no wall opening and .*|\d+ drawn openings? may be .*"
    r"|\d+ drawings? in a legend .*"
    r"|\d+ doors? (?:is|are) marked both .*|.* stand in one doorway: whether .*"
    r"|(?:\d+ doors? (?:has|have)|\d+ drawings? on the door layer (?:has|have)) no tag and (?:is|are) not in this count.*"
    r"|\d+ doors? (?:has|have) a tag that could not be read and .*"
    r"|(?:A door symbol at this place may|\d+ door symbols on this sheet may each) hold another door\. .*"
    r"|(?:\S+: at least \d+\. )?\d+ (?:doors? drawn with no tag may be of this type|tags? of this schedule stands? at no door"
    r"|doors? with this tag (?:is|are) drawn on a layer named) .*"
    r"|doors with no tag were not counted here: (?:this drawing's lines|this sheet has|the sheet prints|the (?:door )?tags on this sheet|most of this sheet) .*"
    r"|An opening with no tag, no door leaf and no swing drawn .*)")


from lib.plan_takeoff_trades import (ALL_COLUMNS, CHECK, COLUMN_ITEM, FURRING_ITEM, MAY_BE_MORE, NO_NUMBER, NOT_IN_FIGURE,  # noqa: E402
                                      SETTLED, UNPROVEN_BESIDE_ITEM)


def _said_once(notes: Sequence[str]) -> str:
    """Notes that say one thing of several floors, said once with the floors named."""
    by: "OrderedDict[str, List[str]]" = OrderedDict()
    for n in dict.fromkeys(notes):
        m = re.match(r"([A-Z0-9][\w ]*?): (.+)", n)
        by.setdefault(m.group(2) if m else n, []).extend([m.group(1)] if m else [])
    return "; ".join((", ".join(f) + ": " if f else "") + n for n, f in by.items())


def _column_row(sk: str, t, lines, refused=()) -> "Item":
    """One size of concrete column, floor by floor, or all of them; "at least" when a floor has an unfinished item."""
    every = t.item == ALL_COLUMNS
    mine = [l for l in lines if l.trade == "Structure" and l.track == t.track
            and (l.item == t.item or every and l.item.startswith(COLUMN_ITEM))]
    floors: Dict[str, float] = OrderedDict()

    def column(level: str) -> str:
        k = floor_key(level)
        return level if k == "Other" or "ulkhead" in level else k            # a bulkhead's columns are not the roof's
    for l in sorted(mine, key=lambda l: _floor_order(floor_key(l.level))) if every else mine:
        k = column(l.level)
        floors[k] = floors.get(k, 0.0) + float(l.qty or 0)
    short = tuple(dict.fromkeys(column(l.level) for l in mine if str(l.note or "").startswith("at least") or not every and NOT_IN_FIGURE in str(l.note)))
    none = tuple(dict.fromkeys(k for l in refused if l.trade == "Structure" and l.track == t.track and l.note == NO_NUMBER
                               for k in (column(l.level),) if k not in floors))
    what = ALL_COLUMNS + " (every size together)" if every else "Concrete columns " + t.item[len(COLUMN_ITEM):].strip()
    if "structure per the filed set" in t.track:
        what += " (from the city-filed drawings)"
    least = bool(t.missing)
    if t.qty is None:
        return Item(sk, TRADE_NAME.get(t.trade, t.trade), what, None, _unit(t.unit), False,
                    f"{NOT_COUNTED} - " + t.missing.replace("at least this many: ", ""), not_counted=none)
    # what the count lines say beside their number: sizes not checked, a typical plan
    cav = _said_once([x for l in mine for x in str(l.note or "").split("; ")
                      if x and not x.startswith("at least") and NOT_IN_FIGURE not in x])
    why = ". Also: ".join(x for x in (t.missing[:1].upper() + t.missing[1:], cav) if x) if least else ""    # a remark is no reason of it
    return Item(sk, TRADE_NAME.get(t.trade, t.trade), what + (AT_LEAST_NAME if least else ""), _r(t.qty), _unit(t.unit),
                not least, "", tuple((f, _r(v)) for f, v in floors.items()), minimum=least, caveat=cav, minimum_why=why,
                not_counted=none, least_floors=short)


def is_sum_row(r: "Item") -> bool:
    """A row that adds up the rows beside it: never one more thing counted."""
    return r.what.startswith(ALL_COLUMNS)


def short_reason(trade: str, reason: str, level: str = "") -> str:
    """A refused line's reason in the words a contractor reads. `level` (the line's floor title) lets a short
    count say which floor. Every wording here is true of the line it is for; none says "a tag could not be read"
    of a sheet that holds three floors or of a mark no plan prints."""
    raw = str(reason or "")
    if raw.startswith(("Column ", "Columns ", "Columns, ", "Concrete ", "The structure was not checked")):
        return raw          # lib.plan_takeoff_trades.column_lines writes each whole, naming the column and both sheets
    if _pls.is_own(raw):
        return raw          # lib.plan_light_said writes it whole: where the lights are, and that they are not counted
    also = None if _pcq.is_own(raw) else _AND_PRINTED.search(raw)
    if also:                # the printed tags that are not counted stand behind any reason, and the sheets are named there
        head = short_reason(trade, raw[:also.start()], level)
        names = re.findall(r"\b[A-Z]{1,3}-\d{1,3}\b", head)
        if names and all(re.search(rf"\b{n}\b", also.group(1)) for n in names):
            head = re.sub(rf" \({_NAMES}\)", "", re.sub(rf"^the ((?:\w+ )*plan) {names[0]}\b", r"one \1", head))
        return f"{head.rstrip('.')}. {also.group(1)}"
    if _pcq.is_own(raw):
        return raw          # lib.plan_count_questions writes each whole: what was found, what the schedule says, what is asked
    if m := re.match(r"((?:type )?\S+ is drawn on the plans \(sheets [^)]*\) like a .+ tag and .+, so it is not counted: .+)", raw, re.S):
        return m.group(1)[:1].upper() + m.group(1)[1:]      # a mark that may be another thing's (lib.plan_mark_questions): why, and who is asked or said so
    if re.search(r" said \S+ on sheets? .+ is (?:not )?a (?:door|window) tag; now .+, please look again$|^(?:type )?\S+ is drawn on the plans .+ said .+; it is not counted: ", raw, re.I) or " in a tag that this set's doors and windows share, " in raw:
        return raw          # an answer whose places are gone, one that could not be added up, and a mark of no known kind (lib.plan_mark_questions, plan_openings): each is whole
    if trade == "Plumbing":
        return raw          # lib.plan_plumbing_fixtures writes each reason whole, naming its mark and its numbers
    if re.match(r"\d+ (door|window)s? (is|are) drawn on sheet \S+ with no tag the app can read", raw):
        return raw             # lib.plan_takeoff_export._no_tag_lines writes it whole, with its number and sheet
    said = re.search(r"This page is too dense to read\. Its doors, windows and walls are not counted", raw)
    if said:
        return said.group(0)
    said = _NOT_FOUND.search(raw)
    if said:
        return said.group(0)
    said = _DOOR_LINE.match(raw)
    if said:                        # lib.plan_plan_tags writes these whole: how many, why, where on which sheet
        return said.group(0)
    said = re.match(r"\S+ is in the [^;]* schedule and in the [^;]* schedule(?:: |, )[^;]+", raw)
    if said:                        # a mark two schedules share (lib.plan_openings): said whole
        return said.group(0)
    said = re.search(r"Doors with no tag were not looked for on this set: (?:(?! \(sheet)[^;])+", raw)
    if said:
        return said.group(0)
    said = re.search(r"doors with no tag are not read on this sheet|doors with no tag were not counted here", raw)
    if said:
        return said.group(0) + (f" ({where.group(1)})" if (where := re.search(r"\((sheet [^()]+)\)$", raw)) else "")
    m = re.search(r"\(([^()]*SCHEDULE[^()]*)\): in the schedule, but not counted - .*no plan prints it", raw)
    from lib import plan_openings as popen
    noun = m and popen.schedule_kind(m.group(1))
    if noun:
        why = f" T{m.group(1)}." if (m := re.search(r"t(he tags on [^:,;]* are part of a picture)", raw)) else ""
        return f"In the {noun} schedule, but no {noun} tag for it could be read on any floor plan, so nothing is counted for it.{why}"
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
        away = _ELSEWHERE.search(raw)
        if away:
            k = int(m.group(2))
            return (f"{who.group(1) + ' on ' if who else ''}{where}: these letters are printed {k} time{'s' if k > 1 else ''}, and "
                    f"not in one of its tags ({away.group(1)}), so nothing is counted there.")
        return (f"{who.group(1) + ' on ' if who else ''}{where}: the plan shows {m.group(2)} tag{'' if m.group(2) == '1' else 's'} but we could "
                f"{'not read any' if m.group(1) == '0' else 'only read ' + m.group(1)} of them, so no number is given. Count them by hand." if m.group(2) != "1" else
                f"{who.group(1) + ' on ' if who else ''}{where}: the plan shows 1 tag that we could not read, so no number is given. "
                f"Count it by hand.")
    if re.search(r"one plan drawn for|not separated with proof", raw) and raw.startswith("a sheet on this floor could not be read"):
        sheet = re.search(r"(A-\d+)\.\d+ \(", raw)
        nums = _named_levels(raw)
        if sheet and nums:
            lst = ", ".join(map(str, nums[:-1])) + f" and {nums[-1]}"
            words = {3: "three", 2: "two", 4: "four"}.get(len(nums), str(len(nums)))
            return (f"Sheet {sheet.group(1)} is one plan drawn for floors {lst} together. We cannot tell the {words} floors "
                    f"apart on it, so doors and windows on floors {nums[0]} to {nums[-1]} are not counted.")
    m = re.match(r"((?:type )?\S+) is drawn on the plans \(sheets [^)]*\) but is not in the (door|window|door or window) schedule", raw)
    if m:
        return f"{m.group(1)}: drawn on the plans but not in the {m.group(2)} schedule, so it is not counted"
    m = re.match(r"((?:type )?\S+) is drawn on the plans \(sheets [^)]*\), and the app could not read the marks of the (.+), so it is not counted$", raw)
    if m:
        return f"{m.group(1)[:1].upper()}{m.group(1)[1:]}: drawn on the plans, but the app could not read the marks of the {m.group(2).lower()}, so it is not counted"
    m = re.match(r"((?:type )?\S+) is drawn on the plans \(sheets ([^)]*)\), and a row of the (.+) on sheet (\S+) that was not read may list it, so it is not counted$", raw)
    if m:
        return (f"{m.group(1)[:1].upper()}{m.group(1)[1:]}: drawn on the plans (sheets {m.group(2)}), but a row of the {m.group(3).lower()} on sheet "
                f"{m.group(4)} that was not read may list it, so it is not counted")
    m = re.match(r'((?:type )?\S+) is drawn on the plans \(sheets [^)]*\), and the (.+) lists it only together with others \("(.+)"\), so it is not counted$', raw)
    if m:
        return (f'{m.group(1)[:1].upper()}{m.group(1)[1:]}: drawn on the plans, and the {m.group(2).lower()} lists it only together with '
                f'others ("{m.group(3)}"), so it is not counted')
    m = re.match(r"(\S+) \((.+)\): in the schedule, but not counted - its mark is written another way", raw)
    if m:
        return f"{m.group(1)}: in the {m.group(2).lower()}, but its mark is written another way than the others there, so it is not counted"
    if raw.startswith("sheets that could carry these symbols could not be read") and trade != "Doors & windows":
        sheets = list(dict.fromkeys(re.findall(r"(?:^|: |, )(" + SHEET_LEAD + r"[A-Z]{1,3}-\d{3})\.\d+", raw)))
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
    if trade == "Doors & windows" and "no located symbols" in r:
        return "no tag of it could be read on the floor plans, so nothing is counted for it"
    if trade == "Doors & windows" and re.search(r"no identifier column", r):
        return "no column of marks could be read in this schedule, so its items are not counted by it"
    rules = (
        (r"^not stated: the (plan|apartment table)", "the plan's labels and the apartment table print different areas for the same room"),
        (r"^not stated: a figure", "the room name printed with the figure could not be read"),
        (r"^not counted as a room: ", re.sub(r"^not counted as a room: ", "", raw, flags=re.I).rstrip(".")),
        (r"^no area is printed for \d+ closet", re.sub(r"\. In no total\.$", "", raw[:1].lower() + raw[1:])),
        (r"^printed (on|in) the", "the area is printed on the drawing and was not measured (listed under the printed room areas)"),
        (r"tag names no wall|leader reaches no wall", "a wall-type tag on the drawing names no wall that was measured"),
        (r"^the note names no wall", "a parapet note on the drawing names no wall that was measured"),
        (r"no wall-type tag", "the wall type is not marked on the drawing"),
        (r"is a raster image", "the walls on this plan are a picture, not drawn lines, so they cannot be measured"),
        (r"scale was assumed|scale not verified|no verified scale|scale not recorded", "the drawing scale is not confirmed"),
        (r"registration|offset .* holds|best peak|margin", "the drawing sheets could not be lined up with each other"),
        (r"no width and height printed|no width and height", "door or window size is not printed in a schedule"),
        (r"tag or symbol .* could not be read", "a tag on the drawing could not be read"),
        (r"on no riser|cross-check", "the pipe is not on the riser drawing"),
        (r"tag and the pipe disagree|points at a", "the pipe tag and the pipe drawing disagree"),
        (r"leader line runs into too many", "pipe riser tags were found but the line to the pipe could not be followed, so no riser is placed"),
        (r"not located|no pipe circle", "pipe riser tags were found but none could be matched to a pipe, so no riser is placed"),
        (r"printed room areas|printed .* sq ft|no area is printed", "the printed room area and the drawn room do not agree"),
        (r"could each hold the marks", "two columns of the schedule could be the door or window numbers, so which one has to be asked"),
        (r"printed on a plan as text, in no tag", "this mark is printed on the floor plans as plain text, and not in a tag that could be read, so its "
                                                  "doors are not counted by it: count them by hand"),
        (r"drawn as outlines cannot be read", "the schedule's lettering is drawn as lines and cannot be read"),
        (r"are doors or windows", "the schedule does not say which of its numbers are doors and which are windows"),
        (r"which floor the sheet", "which floor this plan is for is not read, so its tags are not added up"),
        (r"a bare number is also a dimension", "its mark is a plain number, and its tags could not be told from room numbers and dimensions, "
                                               "so it is not counted: count it by hand"),
        (r": in the schedule, but not counted - drawn in .* symbols", "the plans draw this mark in two different outlines, and which of them "
                                                                      "is this type is not shown, so it is not counted: count it by hand"),
        (r"are printed in more than one outline, and no door", "the marks of this schedule are printed in more than one outline, "
         "and no door of its width stands at this one, so it is not counted: count it by hand"),
        (r"the door marks on the plans stand in a", "it is only printed in another outline than the door marks on the plans, so "
                                                   "it is another thing's mark there: no door with it was found"),
        (r"not read as a tag|drawn in different shapes", "not every place this tag is printed could be read as a tag"),
        (r"no identifier column|cannot be counted", "the app could not read item numbers in the schedule, so its items cannot be counted"),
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
    pairs = re.search(r'(\d+) tags read (\S+) and (\d+) of them stand side by side', reason or "")
    if pairs:
        return (f"{pairs[2]} ({pairs[1]}): {pairs[3]} of these tags stand side by side, and whether two such tags are one door "
                "or two is not shown, so they are not in the count")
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
    more = {"pipes": tuple(p for p in takeoff.pipes if keep(p["label"]))} if getattr(takeoff, "pipes", ()) else {}
    return takeoff._replace(**more, lines=[l for l in takeoff.lines if keep(l.set_label)],
                            refused=[l for l in takeoff.refused if keep(l.set_label)], trades=tr,
                            # a ledger line of no one set is true of every set
                            not_read=tuple(u for u in takeoff.not_read
                                           if (u.get("note") and not u.get("track")) or keep(u.get("track") or "filed")))


def wall_floors(takeoff, only: Optional[str] = None, on: Sequence[str] = ()) -> List[Tuple[str, dict]]:
    """[(label, floor)] of the wall result (lib.plan_wall_confirm.takeoff) for the set(s) and the floors (`on`: every one) asked for."""
    floors = [f for f in (getattr(takeoff, "walls", None) or {}).get("floors") or [] if not on or {floor_label_key(x) for x in f.get("floors") or ()} & set(on)]
    keys = [("filed" if f["track"] == "filed" else "latest") for f in floors]
    two = len(set(keys)) > 1
    return [((f"{SET_NAME[k]}: " if two else "") + f["name"][:1].upper() + f["name"][1:], f)
            for k, f in zip(keys, floors) if only in (None, k)]


def floor_label_key(f: Any) -> str:
    """A wall floor's own key ("3", "roof") as the takeoff's rows write it ("3", "Roof")."""
    return str(f) if str(f).isdigit() else str(f).replace("_", " ").capitalize()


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


_UNIT_SAYS = re.compile(r"The (?:door|window|equipment) list was read from a picture of the schedule\. Check it against the drawing\.|"
                        r"The schedule gives two widths for .*?Check it against the drawing\.|"
                        r"[\w.\-]+: two rows under this heading disagree: .*?Its size is not given|"
                        r"(?:The picture of the schedule (?:reads|also lists) |[\w.\-]+ was read from a picture of the schedule\.)"
                        r"(?:.*?Check it against the drawing\.|)|(?:Size as scheduled|Schedule type|Schedule and plan disagree|Check on the plan|Sizes by (?:door|window)|Size chosen|Size printed at the door|Ask the architect|V\.I\.F\.): [^;]+|[^;]+: size not read, [^;]+")


def item_name(item: str, tag: str) -> str:
    """'INTERIOR DOOR SCHEDULE' + 'type F' -> 'Type F interior door'; 'EXHAUST FAN SCHEDULE' + 'EF-1' -> 'EF-1 exhaust fan'."""
    item, tag = str(item or "").strip(), str(tag or "").strip()
    m = re.fullmatch(r"Apartment (NET|GROSS)", item, re.I)
    if m:
        return f"Apartment {tag} {m.group(1).lower()} area"
    m = re.fullmatch(r"(Door|Window) tags with no readable schedule", item)
    if m:
        return f"{m.group(1)} type {tag}"
    key = re.sub(r"\s+SCHEDULE\b", "", item, flags=re.I).strip().upper()
    if key in _NOUN or item.upper().endswith("SCHEDULE"):
        noun = _NOUN.get(key, key.lower())
        t = tag[:1].upper() + tag[1:] if tag else ""
        return f"{t} {noun}".strip()
    if tag.startswith("sliding door"):
        return tag[:1].upper() + tag[1:]            # 'sliding door, two 36" panels' says what it is
    if tag and tag.lower() != item.lower():
        return f"{_title(item)} {tag}"
    return _title(item) or tag


def floor_keys(level: str) -> List[str]:
    """Every floor a level title names: "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN" -> ["5", "6", "7"]; a title that
    names none is Mezz, Roof or Other. The floors are read from the title, not from a fixed list, by the one reader
    every other step uses (plan_title_floors.floors_read): a floor that cannot be told is Other."""
    from lib.plan_title_floors import floors_read, readable
    said = floors_read(level)
    if said.numbers is None:
        return ["Other"]
    l = readable(level, digits=True).lower()
    if said.numbers:
        return [str(n) for n in said.numbers]
    if re.search(r"\bmezz", l):
        return ["Mezz"]
    if "roof" not in said.drop and re.search(r"\b(roof|bulk ?head|bulkead)\b", l):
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
#: a type the drawings run from slab to slab has its height the moment somebody says how thick the slab is
WALL_SLAB_WHY = "Not given – nobody has said yet how thick the slab is, which gives the height of these walls"


def _no_area_why(items: Iterable[str], full: set) -> str:
    """Why these wall types have no square feet, each kind with its own types named: "Wall type 3" stops at a ceiling the
    drawings give no height for; "Wall type 2" runs from slab to slab and waits for the slab."""
    wait = {x for x in items if str(x).removeprefix("Wall type ") in full}
    rest = set(items) - wait
    said = [f"{why} ({_type_names(who)})" for why, who in ((WALL_HEIGHT_WHY, rest), (WALL_SLAB_WHY, wait)) if who]
    return "; ".join([said[0], *(s.replace("Not given – ", "") for s in said[1:])])


def is_sf_refusal(reason: str) -> bool:
    return str(reason or "").startswith("Square feet not given")

_PLURAL = {"Post": "Posts", "Beam": "Beams", "Header": "Headers", "Hold-down": "Hold-downs", "Joist bay": "Joist bays",
           "Shear wall": "Shear walls", "Bearing wall": "Bearing walls"}


#: a reason that is said of a door or window type without its mark
_NAMELESS = re.compile(r"In the \S+ schedule, but no|not every place this|no tag of it|no column of marks|this mark is|its mark is|the plans draw this|"
                       r"the marks of this schedule|it is only printed in")


def _mark_of(l) -> str:
    """The equipment, the door or the window a left-out line is about, as printed on the drawing: its mark, or for a
    schedule that has no marks the schedule's own name (cut before its "BASIS OF DESIGN" note)."""
    if getattr(l, "trade", "") not in ("Equipment", "Doors & windows"):
        return ""
    tag = str(getattr(l, "tag", "") or "").strip()
    if tag and tag != "(all)":
        return tag
    return re.split(r"\s+BASIS OF DESIGN", str(getattr(l, "item", "") or ""), flags=re.I)[0].strip()


_SAME = re.compile(r"the (?:door|window) schedule (?:lists (?:this one|the same \d+) (?:doors?|windows?) (?:for the floor|of this type|of the type), (?:each )?read once on "
                   r"(?:its|its floor's) plan|gives the same quantity: \d+(?: in the whole building)?)")
_DRAWN_MORE = re.compile(r"\d+ more (?:is|are) drawn with no tag the app can read and (?:is|are) not in this number")


_LOST = re.compile(r"\d+ more of this type (?:is|are) in the (?:door|window) schedule and (?:was|were) not (?:found on the plans|counted): [^;]+")


def _exact_why(lns) -> str:
    """Why a row's number is exact, when a schedule says the same: from the whole building's line, else its one floor's. And what
    is known to be drawn beside it with no tag."""
    if not lns or any(getattr(ln, "minimum", False) for ln in lns):
        return ""
    own = [ln for ln in lns if getattr(ln, "scope", "") == "Building"] or (lns if len(lns) == 1 else [])
    said = [m.group(0) for ln in own for m in [_SAME.search(str(getattr(ln, "check", "") or ""))] if m]
    also = [m.group(0) for ln in own for m in [_DRAWN_MORE.search(str(getattr(ln, "check", "") or ""))] if m]
    return "; ".join(said[:1] + (also[:1] if said else []))


_ELSEWHERE = re.compile(r"not one of them stands in its tag: ([^;]+)")


#: printed tags that are in no number: which sheet has them, and why not (lib.plan_printed_count)
_PRINTED_TOO = re.compile(rf"at least this many: ({_SAID}.*)")


#: ... and the sheets that draw the units of the plans again, which is said behind any reason for "at least"
_AND_AGAIN = re.compile(rf"[.] ((?i:{_DRAWN_AGAIN}).*)$", re.S)
_AND_PRINTED = re.compile(rf"[.] ((?i:{_SAID}).*)$", re.S)
_NAMES = r"[A-Z]{1,3}-\d{1,3}(?:(?:, | and | to )[A-Z]{1,3}-\d{1,3})*"


def _at_least_why(lns) -> str:
    """why a row is "at least", and behind it the riser diagrams that print the mark too"""
    said = _why_at_least(lns)
    again = next((m.group(1) for ln in lns if getattr(ln, "minimum", False) for m in [_AND_AGAIN.search(str(getattr(ln, "check", "") or ""))] if m), "")
    return f"{said.rstrip('.')}. {again}" if again and again not in said else said


def _why_at_least(lns) -> str:
    """The reason a row is "at least", chosen from what its own lines say. Only a row with a symbol count that
    rests on OCR-read tags says tags could not be read; a count the schedule just does not confirm says so."""
    checks = [str(getattr(ln, "check", "") or "") for ln in lns if getattr(ln, "minimum", False)]
    # the building's line, which is last, names every sheet; a floor's its own
    printed = [m.group(1) for c in checks[::-1] for m in [_PRINTED_TOO.search(c)] if m]
    tail = f". {printed[0][:1].upper()}{printed[0][1:]}" if printed else ""
    if any("some tags on this floor could not be read" in c for c in checks):
        return AT_LEAST_WHY.rstrip(".") + tail if tail else AT_LEAST_WHY
    lost = next((m.group(0) for c in checks for m in [_LOST.search(c)] if m), "")
    if lost:
        return f"At least this many - {lost}{tail}"
    fewer = next((m.group(1) for c in checks[::-1] for m in [re.search(r"at least this many: (the schedule says \d+|no schedule lists it[.] Ask the engineer what it is)", c)] if m), "")
    if fewer:                       # (fewer than the schedule's are counted: lib.plan_count_questions.number_said)
        return f"At least this many - {fewer}"
    if printed:
        return f"At least this many - {printed[0]}"
    several = sum(1 for ln in lns if getattr(ln, "scope", "") == "Floor") > 1        # ("on this sheet" is one floor's; the building's is "on the plans")
    blind = next((m.group(1) for c in (checks[::-1] if several else checks) for m in [re.search(r"at least this many: (the app could not check for tags it missed on [^;(]+)", c)] if m), "")
    if blind:
        return f"At least this many - {blind}"
    # the whole building's line says every sheet; a floor's says its own
    drawn = [m.group(0) for c in checks[::-1] for m in [re.search(r"\d+ (?:is|are) drawn in this set with no tag the app can read(?: \(sheets? [^)]*\))?", c)] if m]
    if drawn:
        return f"At least this many - {drawn[0]}"
    named = [m.group(1) for c in checks[::-1] for m in [re.search(r"at least this many: (tags? .*|a tag .*|.* is printed on the plan(?: and is not in the schedule|, and the app could not read the marks of the .*?): .*)", c)] if m]
    if named:
        return f"At least this many - {named[0]}"
    once = [m.group(1) for c in checks for m in [re.search(r"at least this many: (sheet \S+ is drawn for .*? and each one on it is counted once)", c)] if m]
    if once:
        return f"At least this many - {'; '.join(dict.fromkeys(once))}"
    twice = [m.group(1) for c in checks[::-1] for m in [re.search(r"at least this many, (unless some are (?:drawn twice|not on every floor of the sheet): .*)", c)] if m]
    if twice:
        return f"At least this many, {twice[0]}"
    parts = [m for c in checks for m in _SHORT.findall(c)]
    # (a sheet drawn for several floors leaves its doors out on each: a line of the building has them all, else the floors'
    # own lines are added up)
    of_sheet: Dict[str, List[int]] = {}
    whole = any(getattr(ln, "scope", "") == "Building" for ln in lns if getattr(ln, "minimum", False))
    for ln in lns:
        if getattr(ln, "minimum", False) and (not whole or getattr(ln, "scope", "") == "Building"):
            for m in {m.groups() for p in _SHORT.findall(str(ln.check or "")) if (m := _MORE.fullmatch(p.strip()))}:
                of_sheet.setdefault(m[1], []).append(int(m[0]))
    more = [(sum(ks), s) for s, ks in of_sheet.items()]
    if more:                                                # one reason for all the sheets, each with its number
        n = sum(int(k) for k, _s in more)
        parts = [p for p in parts if not _MORE.fullmatch(p.strip())]
        parts.append(f"{n} more door{'s' if n > 1 else ''} may be this wide and {'are' if n > 1 else 'is'} not counted ("
                     + (more[0][1] if len(more) == 1 else ", ".join(f"{k} on {s}" for k, s in more))
                     + "). See the Not checked list")
    for c in checks:
        for marker, text in (("only says to see the plans", "the schedule only says to see the plans, so it gives no number to check this count against"),
                             ("prints no readable number", "the schedule prints no readable number for it, so this count cannot be checked"),
                             ("gives no number to check", "the schedule gives no number to check this count against")):
            if marker in c:
                parts.append(text)
                break
    alone = "only the plans say it, no second drawing gives the number"             # (said where the number itself says it, and nothing else is)
    parts = list(dict.fromkeys(parts)) or [alone for c in checks[-1:] if alone in c]
    return "At least this many - " + "; ".join(parts) if parts else AT_LEAST_WHY


# ── room areas the drawing prints ──────────────────────────────────────────

#: a room area the drawing prints is a number the drawing itself states, so it is a quantity: counted here, and said
#: to be "as printed on the drawing (not measured)". A printed figure that cannot be tied to one room (the name
#: could not be read whole) or that the plan's label and the apartment table disagree on is NOT counted.
AREA_PRINTED_KINDS = ("twice", "plan", "table")
AREA_GROUPS = ("Apartment rooms", "Corridors", "Stairs", "Lobbies and shared rooms",
               "Mechanical, refuse and storage rooms", "Roof", "Other rooms")
AREA_AS_PRINTED = "area as printed on the drawing (not measured)"
_SHEET_RX = re.compile(SHEET_LEAD + r"[A-Z]{1,3}-\d{3}(?:\.\d+)?")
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
    name = re.sub(r"^(closet) of .*", r"\1", str(name or ""), flags=re.I)      # (lib.plan_closets: a closet stays one, whosever it is)
    for g, rx in _AREA_RULES:
        if rx.search(name):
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
            if l.trade == "Plumbing stacks":        # a typical PIPE sheet does not make the floor's own plan a typical one
                continue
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
            if l.basis not in _pipes.BASES:                     # (a riser's line names every sheet it stands on: its plans say their floors)
                see(l.sheet, l.level)
    for sh, f in _pipes.sheet_floors(getattr(takeoff, "pipes", ())):
        out[sh].add(f)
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
        if q.kind in ("unread", "refused", "not_room"):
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
            "not_room": sum(n for s, kind, n in p.area_left if s == k and kind == "not_room"),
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


def _row_floor(level: str) -> str:
    """A ledger floor as a takeoff row names it."""
    return level if level.isdigit() else {"roof": "Roof", "mezzanine": "Mezz", "penthouse": "Penthouse"}.get(level, "Other")


#: the trade of drawing each total is taken from
_TAKEN_FROM = {"Doors & windows": "A", "Walls": "A", "Masonry": "A", "Equipment": "M", "Roof drains": "P", "Plumbing": "P",
               "Plumbing stacks": "P", "Structure": "S", "Concrete": "AS", "Sheetrock": "AS"}


#: a page that is of no trade (a letter, a permit) is said under this, never under a trade
NO_TRADE = "Other pages"


def _trades_of_step(sheet: Any, step: str, trades: Sequence[str], code: Dict[str, str]) -> List[str]:
    """The trades a sheet that a step failed to read may leave short: a framing or schedule sheet the structure, a framing sheet
    the columns laid on the architect's plan too; a mechanical
    or plumbing sheet its own trade only; an architectural plan (the others are placed on it) or a sheet of no known trade
    every trade but the structure."""
    from lib import plan_sheet_kind as K
    structure = TRADE_NAME["Structure"]
    own = set(K.disciplines_of({"sheet_number": str(sheet or "").split(" [level")[0]})) & {"A", "M", "P"}
    if step in ("framing", "schedule"):
        return [structure] + [t for t in trades if step == "framing" and code[t] == "AS"]
    return [t for t in trades if t != structure and (not own or "A" in own or own & set(code[t]))]


#: a sheet that was read, and its drawings not told apart
_NOT_APART = {"floors": ": the floors drawn on it could not be told apart",
              "captions": ": its drawings have no captions that say which is the roof and which the bulkhead"}


def _sheets_said(sheets: Sequence[str]) -> str:
    """"sheet A-1", "sheets A-1 and A-2"."""
    its = list(dict.fromkeys(str(s) for s in sheets))
    return f"sheet {its[0]}" if len(its) == 1 else f"sheets {', '.join(its[:-1])} and {its[-1]}"


def _twice_hits(u: dict, trade: str, sheets: Optional[Sequence[str]], sk: str) -> bool:
    """Is what `trade` counted on `sheets` (None: anywhere in the set) counted on a sheet `u` that has part of its floor on it twice? The sheet's own
    trade, and a trade that has no sheet of its own among them."""
    from lib import plan_sheet_kind as K
    code = {TRADE_NAME[k]: set(v) for k, v in _TAKEN_FROM.items()}.get(TRADE_NAME.get(trade, trade), set())
    of = lambda sheet: set(K.disciplines_of({"sheet_number": str(sheet or "").split(" [level")[0]}))      # noqa: E731
    own = of(u["sheet"])
    if which_set(u.get("track") or "filed") != sk or sheets is not None and str(u["sheet"]) not in sheets:
        return False
    return not own & {"A", "M", "P", "S"} or bool(own & code) or sheets is not None and not any(of(x) & code for x in sheets)


def _twice_words(us: Sequence[dict], on: Any) -> List[str]:
    """What is said of these sheets, one sentence for those that have a part twice and one for those whose two drawings may be two parts."""
    from lib.plan_isolation import drawn_twice
    out = []
    for parts in (False, True):
        mine = [u for u in us if bool(u.get("parts")) == parts]
        if mine:
            out.append(on(mine, lambda where: drawn_twice(list(dict.fromkeys(f for u in mine for f in u.get("floors") or [])), where, parts)))
    return out


def twice_said(not_read: Sequence[dict], trade: str, sheets: Optional[str], track: str) -> str:
    """For a line of the detailed sheets: why its number is not settled, "" when no sheet it was counted on has part of a floor on it twice."""
    from lib.plan_isolation import TWICE
    on = None if sheets is None else [x.strip() for x in str(sheets or "").split(",")]
    us = [u for u in not_read or () if u.get("step") == TWICE and _twice_hits(u, trade, on, which_set(track or "filed"))]
    return "counted so far, not settled: " + "; ".join(_twice_words(us, lambda mine, say: say(_sheets_said([u["sheet"] for u in mine])))) if us else ""


def _left_out_drawings(rows: Sequence["Item"], not_read: Sequence[dict]) -> List["NotChecked"]:
    """A drawing that is not used because its floor is counted from another one on the same sheet is named in the list, and leaves no total short."""
    out = []
    for u in not_read:
        sk = which_set(u.get("track") or "filed")
        its = [TRADE_NAME[k] for k in _TAKEN_FROM if _twice_hits(u, k, None, sk)]
        its = list(dict.fromkeys(t for t in its if any(r.set_key == sk and r.trade == t for r in rows))) or its[:1] or [NO_TRADE]
        out.append(NotChecked(sk, ", ".join(its), f"sheet {u['why']}", 1, kind="named", noun=("drawing", "drawings"), places=tuple((sk, t) for t in its)))
    return out


def _drawn_twice(rows: List["Item"], not_read: Sequence[dict], lines: Sequence[Any] = ()) -> Tuple[List["Item"], List["NotChecked"]]:
    """A SHEET WITH PART OF A FLOOR ON IT TWICE IS COUNTED, AND NOTHING COUNTED ON IT IS SETTLED: the number stays, can be too high, and says
    why (lib.plan_sheet_roles.drawn_again). The sheet's own trade, and what another trade counted on this sheet without a sheet of its own."""
    from lib.plan_isolation import drawn_twice
    rows, out = list(rows), []
    on_row: Dict[int, List[dict]] = defaultdict(list)
    for u in not_read:
        sk, floors = which_set(u.get("track") or "filed"), u.get("floors") or []
        here = {_row_floor(f) for f in floors}
        hit = {TRADE_NAME[k] for k in _TAKEN_FROM if _twice_hits(u, k, None, sk)}
        hit |= {TRADE_NAME.get(ln.trade, ln.trade) for ln in lines if which_set(getattr(ln, "track", None) or ln.set_label) == sk
                and _twice_hits(u, ln.trade, [x.strip() for x in str(getattr(ln, "sheets", "") or "").split(",")], sk)}
        touched = []
        for i, r in enumerate(rows):
            at = [f for f, _q in r.floors if f in here]
            if r.set_key != sk or r.trade not in hit or (not at if r.floors and here else r.qty is None):
                continue
            on_row[i].append(dict(u, at=at or sorted(here)))
            touched.append(r.trade)
        places = tuple((sk, t) for t in dict.fromkeys(touched)) or ((sk, next((t for t in TRADE_NAME.values() if t in hit), NO_TRADE)),)
        out.append(NotChecked(sk, ", ".join(t for _s, t in places), f"sheet {u['sheet']}: {drawn_twice(floors, parts=bool(u.get('parts')))}", 1, kind="named", noun=("sheet", "sheets"), places=places))
    for i, us in on_row.items():
        r, at = rows[i], [f for u in us for f in u["at"]]
        said = "; ".join(w[:1].upper() + w[1:] for w in _twice_words(us, lambda mine, say: f"{say('this sheet' if len(mine) == 1 else 'these sheets')} "
                                                                                           f"({_sheets_said([u['sheet'] for u in mine])})"))
        before = (_open_reason(r) if r.so_far or " - " in r.minimum_why else r.minimum_why or AT_LEAST_WHY.split(" - ", 1)[1]) if r.minimum else "" if r.checked else r.why
        why = "; ".join(x.rstrip(".") for x in (said, before) if x)
        if r.qty is None:                       # (no number for the building already, for a reason of its own: the floor's number is held)
            rows[i] = r._replace(so_far=tuple(dict.fromkeys([*r.so_far, *at])), unfinished=tuple(dict.fromkeys([*r.unfinished, *at])),
                                 why="; ".join(x.rstrip(".") for x in (r.why, said) if x), minimum_why=f"Counted so far, not settled: {said}")
            continue
        # (as where a person says that walls are wrong: it can be too high as well as too low, so it is never "at least")
        rows[i] = r._replace(checked=False, minimum=True, exact="", why="", what=r.what.removesuffix(AT_LEAST_NAME), so_far=tuple(dict.fromkeys([*r.so_far, *at])),
                             unfinished=tuple(dict.fromkeys([*r.unfinished, *(f for f in at if f in dict(r.floors))])),
                             open_why=r.open_why if r.so_far else "" if r.checked else r.minimum_why or r.why or AT_LEAST_WHY,
                             minimum_why=f"No, {_fmt(r.qty)} {'' if r.unit == 'each' else r.unit + ' '}counted so far, not settled: {why}")
    return rows, out


def _with_unread(rows: List["Item"], not_read: Sequence[dict]) -> Tuple[List["Item"], List["NotChecked"]]:
    """A SHEET NOT READ IS NAMED WHERE THE TOTAL IS: every number it could have added to is "at least", and the trade's
    left-out list names it. The ledger's sheets (lib.plan_sheet_ledger) say which trades they may leave short, and their
    lines are grouped. A sheet a step failed to read: _trades_of_step. A line is ONE entry, however many trades and sets it
    leaves short (NotChecked.places)."""
    from lib.plan_set_health import grouped
    out, rows = [], list(rows)
    trades = [t for t in TRADE_NAME.values() if t != TRADE_NAME["Areas"]]
    code = {TRADE_NAME[k]: v for k, v in _TAKEN_FROM.items()}
    short: Dict[int, Dict[str, list]] = defaultdict(dict)     # row -> {what was wrong: the sheets}
    floored: Dict[int, Dict[str, set]] = defaultdict(dict)    # row -> {what was wrong: the floors named that way}
    for u in grouped(not_read):
        note, sheets = u.get("note"), u["sheets"]
        # a title problem of no one track is said of every set shown
        every = sorted({r.set_key for r in rows}) if note and not u.get("track") else []
        short_of = u.get("quantity", True)
        places: List[Tuple[str, str]] = []
        for sk in every or [which_set(u.get("track") or "filed")]:
            have = [t for t in trades if any(r.set_key == sk and r.trade == t for r in rows)]
            if note:
                of = u.get("trades") if short_of else u.get("own")
                only = u.get("only") or ()        # the one quantity the sheet is about, when it is not the whole trade
                hit = [t for t in have if set(code[t]) & set(of or ()) and (not only or t in only)] \
                    or [t for t in trades if set(code[t]) & set(of or ()) and (not only or t in only)][:1] \
                    or [NO_TRADE]
            else:
                may = _trades_of_step(u["sheet"], u["step"], trades, code)
                hit = [t for t in may if t in have] or ([TRADE_NAME["Equipment"]] if TRADE_NAME["Equipment"] in may else may[:1])
            # a sheet with a reason of its own says it; "not read" and "from a caption" are one sentence for many sheets
            # and a sheet that leaves no total short is named without shortening any
            tail = ". So a total is at least what it says" if short_of else ""
            if len(sheets) == 1 and u["step"] in ("conflict", "cut", "failed", "unused", "callouts", "later"):
                said = f"sheet {u['why'].rstrip('.')}" + tail
            elif note and (len(sheets) > 1 or u["step"] in ("paper", "second", "gap", "twice")):
                said = u["why"].rstrip(".?") + ("?" if u["why"].endswith("?") else "") + tail
            else:
                read = _NOT_APART.get(u["step"], " could not be read")
                said = f"sheet {u['sheet']}{': ' + note if note else read}" \
                       + (", so a total is at least what it says" if short_of else "")
            places += [(sk, t) for t in hit]
            if not short_of and u["step"] == "caption":       # where the floor's name came from is said on the floor, whatever the total
                for i, r in enumerate(rows):
                    named = {f for f, _q in r.floors} & {_row_floor(f) for f in u.get("floors") or ()}
                    if r.set_key == sk and r.trade in hit and r.qty is not None and named:
                        floored[i].setdefault(note, set()).update(named)
            if not short_of:
                continue
            for i, r in enumerate(rows):
                if r.set_key == sk and r.trade in hit and r.qty is not None:
                    why = u["why"] if u["step"] in ("gap", "second") else note or ""
                    short[i].setdefault(why, []).extend(sheets)
                    named = {f for f, _q in r.floors} & {_row_floor(f) for f in u.get("floors") or ()}
                    if named and u["step"] != "gap":
                        floored[i].setdefault(note, set()).update(named)
        names = list(OrderedDict.fromkeys(t for _sk, t in places))
        # a floor with no plan is not a sheet, and is counted as what it is
        gap = u["step"] == "gap"
        out.append(NotChecked(places[0][0], ", ".join(names), said, len(u.get("floors") or sheets) if gap else len(sheets),
                              kind="named" if note and not short_of else "gap",
                              noun=("page", "pages") if u["step"] == "paper" else ("floor without a plan", "floors without a plan") if gap
                              else ("sheet", "sheets"), places=tuple(places)))
    for i, why in short.items():
        said = [note.rstrip(".") if note.startswith(("No ", "no ", "A second set of floor plans ("))
                else f"{note} ({_sheets_said(sheets)})" if note else f"{_sheets_said(sheets)} could not be read"
                for note, sheets in why.items()]
        cav = [f"{floors_phrase(sorted(f, key=_floor_order))}: {note}" for note, f in floored.get(i, {}).items()]
        # what already made the row "at least" stays said, in whichever words the row said it
        before = (rows[i].minimum_why or AT_LEAST_WHY) if rows[i].minimum else ""
        whole = (before.rstrip(".") + "; " if before else "At least this many - ") + "; ".join(said)
        rows[i] = rows[i]._replace(checked=False, minimum=True, minimum_why=whole,
                                   caveat="; ".join(x for x in [rows[i].caveat] + cav if x))
    for i in set(floored) - set(short):
        cav = [f"{floors_phrase(sorted(f, key=_floor_order))}: {note}" for note, f in floored[i].items()]
        rows[i] = rows[i]._replace(caveat="; ".join(x for x in [rows[i].caveat] + cav if x))
    return rows, out


def _with_title_only(rows: List["Item"], title_only: Sequence[tuple]) -> List["Item"]:
    """A FLOOR ONE SOURCE NAMES SAYS SO on its lines. It changes no number and blocks nothing."""
    from lib.plan_title_block import TITLE_ONLY
    single = {f for f, _sheet in title_only}
    out = []
    for r in rows:
        floors = sorted({f for f, _q in r.floors if f in single}, key=_floor_order)
        if floors:
            said = f"{floors_phrase(floors)}: {TITLE_ONLY}"
            r = r._replace(caveat="; ".join(x for x in (r.caveat, said) if x))
        out.append(r)
    return out


def _risers_missing(trades: Any, t: Any) -> str:
    """WHICH riser tags a stack total lacks, how many, and on which sheets: the other tags on those sheets ARE in it. A total of
    distinct stacks lacks only a tag that is placed on no floor."""
    placed = {x.item for x in trades.lines if x.trade == t.trade and x.track == t.track} if "Distinct" in t.item else set()
    by: Dict[str, List[str]] = defaultdict(list)
    for x in trades.refused:
        if x.trade == t.trade and x.track == t.track and x.item not in placed:
            by[str(x.item).replace("Stack ", "", 1)].append(re.sub(r"\.0\d$", "", str(x.sheet)))
    n = sum(map(len, by.values()))
    bits = [f"{tag} on {_names(sorted(set(on)))}" for tag, on in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    return (f"At least this many - {_plural(n, 'riser tag', 'riser tags')} not counted: " + "; ".join(bits[:6])
            + (f"; and {len(bits) - 6} more" if len(bits) > 6 else ""))


TYPE_NOT_SHOWN = "type not shown"
#: a layered set's walls whose two legend sheets name two materials (lib.plan_takeoff_trades): a row of their own, in no trade
TWO_MATERIALS = "Drawings disagree"
LAYERED_NOT_SHOWN = "Walls, type not shown"
TYPES_OPEN_WHY = "walls with no tag are still to be answered"
#: ... and where nobody is asked: a set is asked eight wall questions at most (lib.plan_wall_confirm.MAX_WALL_QUESTIONS)
TYPES_NOT_KNOWN_WHY = "the type of some walls with no tag is not known"


def _types_why(result: Optional[dict]) -> str:
    """Why a set's wall types are not the whole of them, or ""."""
    n, gone = int((result or {}).get("types_open") or 0), int((result or {}).get("types_not_asked") or 0)
    return "" if not n else TYPES_NOT_KNOWN_WHY if gone >= n else TYPES_OPEN_WHY


DISAGREE_WHY = "some walls are drawn one way and tagged another: ask the architect"
#: the framed walls whose type the drawings or a person say. Walls with no type, concrete walls and walls the drawings
#: disagree about are lines of their own, never inside this one (ruling 2026-12-23)
WALL_TOTAL = "Framed walls (length)"
NONE_YET = ": none counted yet"
WALL_FURRING = "Furring on concrete walls (length)"


def _ft(x: float) -> str:
    return f"{_r(x):,g} ft"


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


def short_on_sheet(l) -> str:
    """Why a layered sheet's wall line is only "at least": a layer nobody has answered (lib.plan_takeoff_trades.at_least_note), or
    rows read before a plan titled for several floors was counted on each. "" when it is whole."""
    from lib.plan_stacks import typical_floors_of as floors_in_title
    note = str(getattr(l, "note", "") or "")
    many = () if getattr(l, "typical", ()) else floors_in_title(l.level)
    if many:
        return f"sheet {l.sheet} is for {FO.listed(many)} and its walls are counted once: read the drawings again"
    return f"sheet {l.sheet}: {note.split(';')[1].strip() if ';' in note else 'part of it waits for an answer'}" if note.startswith("at least:") else ""


def _walls_not_whole(qty: float, unit: str, reasons: Sequence[str], so_far: Sequence[str]) -> str:
    """Why a wall figure is not the whole of it: "No, at least 177 feet - not finished: ...", or, where it can be too high as well,
    "No, 177 feet counted so far, not settled: ..."."""
    from lib import plan_wall_confirm as wc
    said = "; ".join(reasons)
    if so_far:
        return f"No, {_feet(qty)} {unit} {wc.SO_FAR}: " + re.sub(r"^not finished: ", "", said)
    return f"No, at least {_feet(qty)} {unit} - " + said


def _open_reason(r: "Item") -> str:
    """The reason of such a figure, without its number."""
    return (r.minimum_why or r.why).split(": " if r.so_far else " - ", 1)[-1]


def _doubted(fs: Sequence[dict]) -> List[str]:
    """The By floor columns of the drawings where a person's No can mean a wall too many as well as one too few."""
    return list(dict.fromkeys(k for f in fs if f.get("doubt") for k in (_wall_keys(f) or [f["name"]])))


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
        chose: List[str] = []                                     # who said how thick the slabs are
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
                    chose += [str(g.get("answered_by_name") or "")]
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
                    ([_types_why(getattr(takeoff, "walls", None))] if types_open else [])
        for basis, fl in got.items():
            qty = round(sum(fl.values()), 2)
            note = ". ".join(["Wall length x wall height (" + ", ".join(f"floor {k} {h}" for k, h in heights.items())
                              + "), door and window openings not taken out"] + picked)
            keys = sorted(set(fl) | set(short), key=_floor_order)
            least = bool(why_parts)
            short = short or (sorted(fl, key=_floor_order) if least else [])
            rows.append(Item(sk, TRADE_NAME["Walls"], f"Wall type {typ} {basis}", _r(qty), "SF", not least, "",
                             tuple((k, _r(fl.get(k, 0.0))) for k in keys), minimum=least, caveat=note,
                             minimum_why=_walls_not_whole(qty, "SF", why_parts, _doubted(fs)) if least else "", so_far=tuple(_doubted(fs)),
                             unfinished=tuple(short), total=True, **_checked_by([chose, []])))
    return rows, spoken


def _floor_area_rows(takeoff, spoken: set, rows: Sequence[Item]) -> Tuple[List[Item], set]:
    """WALL SQUARE FEET OF THE SHEETS THE WALL RESULT DOES NOT HOLD (a sheet with CAD layers): the lines lib.plan_takeoff_trades made
    from the wall's length and the height a person's slab answer gave (_deck_lines), added up like every other figure. -> (rows,
    {(set, "Wall type X")} they speak for). A floor with no height, or a length that is itself "at least", makes them so."""
    tr = takeoff.trades
    got: "OrderedDict[tuple, dict]" = OrderedDict()
    for l in tr.lines if tr is not None else ():
        name = next((n for n in ("Framing wall area", "Sheetrock") if l.basis.startswith(n)), None)
        if l.trade != "Walls" or l.unit != "SF" or l.qty is None or not name or (which_set(l.track), l.item) in spoken:
            continue
        d = got.setdefault((which_set(l.track), l.item, "sheetrock board" if name == "Sheetrock" else "framing wall area"),
                           {"fl": OrderedDict(), "who": [], "notes": OrderedDict()})
        for f in [str(x) for x in getattr(l, "typical", ())] or [floor_key(l.level)]:
            d["fl"][f] = round(d["fl"].get(f, 0.0) + float(l.qty), 2)
            d["notes"][f"floor {f}: {l.note}"] = None
        d["who"].append(_height_people(l.note))
    made: List[Item] = []
    for (sk, item, basis), d in got.items():
        none = sorted({f for l in tr.refused if l.trade == "Walls" and l.unit == "SF" and (which_set(l.track), l.item) == (sk, item)
                       and is_sf_refusal(l.reason) and (l.basis.startswith("Net SF") == (basis == "sheetrock board"))
                       for f in floor_keys(l.level) if f not in d["fl"]}, key=_floor_order)
        length = next((r for r in rows if r.set_key == sk and r.what.startswith(f"{item} (length") and r.minimum), None)
        why = ([f"no wall height yet for {floors_phrase(none)}"] if none else []) + \
              ([f"the length of these walls is {'not settled' if length.so_far else 'at least what it says'}: {_open_reason(length)}"] if length else [])
        qty = round(sum(d["fl"].values()), 2)
        made.append(Item(sk, TRADE_NAME["Walls"], f"{item} {basis}" + (AT_LEAST_NAME if why and not (length and length.so_far) else ""), _r(qty), "SF", not why, "",
                         tuple((f, _r(v)) for f, v in d["fl"].items()), minimum=bool(why), total=True, not_counted=tuple(none),
                         caveat="Wall length x wall height" + (" x layers of board" if basis == "sheetrock board" else "")
                                + f" ({'; '.join(d['notes'])}), door and window openings " + ("taken out" if basis == "sheetrock board" else "not taken out"),
                         so_far=length.so_far if length else (),
                         minimum_why=(f"No, {_feet(qty)} SF counted so far, not settled: " if length and length.so_far else "At least this many - ") + "; ".join(why)
                         if why else "", **_checked_by([*d["who"], []])))
    return made, {k[:2] for k in got}


#: two walls drawn within an inch of each other can be of one type (a finish drawn or not)
SAME_THICK_IN = 1.0


def may_be_of(its: Iterable[float], loose: Iterable[Tuple[float, float]]) -> float:
    """OF THE WALLS THE DRAWING GIVES NO TYPE, the feet that can be of a type whose own walls are drawn `its` inches thick. A
    type's number is not the whole of it while there are any: a floor drawn with no tag at all has that type's walls too. A
    thickness that was not read rules nothing out."""
    own = [t for t in its if t]
    return round(sum(lf for t, lf in loose if not t or not own or any(abs(t - x) <= SAME_THICK_IN + 0.05 for x in own)), 2)


def _loose_words(feet: float) -> str:
    return f"{_ft(feet)} more has no type on the drawing and may be of this type"


def _loose_line(l) -> bool:
    return l.trade == "Walls" and l.basis == "Gross LF (type not shown)" and not l.item.endswith("not in the legend")


def _thick_feet(l) -> List[Tuple[float, float]]:
    """(inches, feet) of a line's walls, on every floor the line is for."""
    n = len(getattr(l, "typical", ()) or ()) or 1
    return [(t, lf * n) for t, lf in getattr(l, "thicks", ())] or [(0.0, float(l.qty or 0) * n)]


def _held_lines(tr, covered: set) -> list:
    """The lines of wall feet held back (lib.plan_takeoff_trades held_lf) a list says itself. A wall of a sheet the wall result
    covers is in that result, under the tag it carries: it is not said twice."""
    return [l for l in (tr.refused if tr is not None else []) if l.trade == "Walls" and getattr(l, "held_lf", None) is not None
            and l.item != "Lines that are not walls"
            and not ((_wall_set(l.track), str(l.sheet)) in covered and (l.item == "Wall, no type" or l.item.startswith("Wall type ")))]


def _held_words(l) -> str:
    tags = [t for t in str(l.held_tag or "").split(", ") if t]
    lead = f"tagged {' or '.join(tags)}, "
    why = l.held_why[len(lead):] if l.held_why.startswith(lead) else l.held_why
    return f"{_ft(l.held_lf)} more on sheet {l.sheet} is " + (lead[:-2] + " and " if tags else "") + f"not counted: {why}"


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
        # who stands behind each piece in these feet: a person said the wall is there, or which type it is; nobody: the app read it
        behind: Dict[tuple, List[List[str]]] = defaultdict(list)
        for f in fs:
            for e_ in f.get("counted") or [] if not f.get("floors_none") else ():
                m_, t_ = e_.get("material"), wc.thickness_group(e_["thick_in"])
                behind[("block", t_) if m_ == wc.BLOCK else ("concrete", t_) if m_ == wc.CONCRETE else ("conflict", e_["type"])
                       if m_ == wc.CONFLICT else ("framed", "furring" if e_.get("furring") else e_["type"])].append(
                    _names_only(e_.get("by")) + [n for n in _names_only(e_.get("type_said_by")) if n not in _names_only(e_.get("by"))])
        lines = [l for l in (tr.lines if tr is not None else []) if l.trade == "Walls" and l.basis.startswith("Gross LF")
                 and which_set(l.track) == sk and "thin to be a wall" not in l.item]
        layered = [l for l in lines if (sk, str(l.sheet)) not in covered]
        two = [l for l in layered if l.item.startswith(TWO_MATERIALS)]      # their own rows (plain), in no total here
        # A LINE THAT IS NO FRAMED WALL OF A KNOWN TYPE keeps its own row: a type the legend builds of concrete, a parapet, walls whose
        # tag the legend does not list, framing beside a column
        other: Dict[str, Dict[str, float]] = OrderedDict()
        by_column = [l for l in lines if l.item in (FURRING_ITEM, UNPROVEN_BESIDE_ITEM)]
        held_here = [l for l in _held_lines(tr, covered) if _wall_set(l.track) == sk]
        for l in layered + [l for l in by_column if l not in layered]:     # walls of a sheet with CAD layers
            if l in two:
                continue
            typ = l.item[len("Wall type "):] if l.item.startswith("Wall type ") else \
                TYPE_NOT_SHOWN if l.item == LAYERED_NOT_SHOWN else l.item
            own = not l.item.startswith("Wall type ") and typ != TYPE_NOT_SHOWN or l.basis == "Gross LF (concrete)"
            why = short_on_sheet(l)
            for k in ([str(x) for x in l.typical] or [floor_key(l.level)]):
                keys += [k] if k not in keys else []
                if why:
                    unfinished += [k] if k not in unfinished else []
                    said += [why] if why not in said else []
                d = (other.setdefault(l.item, OrderedDict()) if own else acc.setdefault(typ, OrderedDict()))
                if not own:
                    behind[("framed", typ)] += [_names_only(" and ".join(w)) for w in l.typed_who] or [[]]
                # solid wall is what is ordered: a window, a door or a wide opening is in no length of wall
                d[k] = d.get(k, 0.0) + float(l.qty or 0) - float(getattr(l, "openings_lf", None) or 0.0)
        keys.sort(key=_floor_order)
        unfinished.sort(key=_floor_order)

        types_open, doubted = bool(result.get("types_open")), _doubted(fs)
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
                trade: str = "Walls", of: Sequence[tuple] = ()) -> Item:
            qty = round(sum(fl.values()), 2)
            reasons = (["not finished: " + "; ".join(said)] if said else []) + list(open_)
            short_on = list(unfinished) if not open_ else sorted(set(unfinished) | set(fl), key=_floor_order)
            why = _walls_not_whole(qty, "feet", reasons, doubted) if reasons else ""
            short_on = short_on or (list(fl) if reasons else [])     # a plan that counts nothing is on no floor: all say it
            return Item(sk, TRADE_NAME[trade], what, _r(qty), "LF", not reasons, "",
                        tuple((k, _r(round(v, 2))) for k, v in fl.items()), minimum=bool(reasons), caveat=cav,
                        minimum_why=why, unfinished=tuple(short_on), total=total, so_far=tuple(doubted) if reasons else (),
                        **_checked_by([x for k in of for x in behind.get(k) or []]))
        unanswered = [_types_why(result)] if types_open else []
        disagreed = [DISAGREE_WHY] if bad or two else []

        # (a wall whose tag is not settled is of no type yet: a row of its own, lib.plan_wall_confirm.TAGGED)
        tagged = sorted(t for t in acc if t.startswith(wc.TAGGED))
        kinds = sorted(t for t in acc if t not in (TYPE_NOT_SHOWN, "furring") and t not in tagged)

        entries = [(f, e) for f in fs if not f.get("floors_none") for e in f.get("counted") or [] if e.get("material") not in
                   (wc.BLOCK, wc.CONCRETE, wc.CONFLICT) and not e.get("furring")]
        loose = [(float(e.get("thick_in") or 0), float(e.get("lf") or 0) * wc.floor_count(f)) for f, e in entries if e["type"] == TYPE_NOT_SHOWN] \
            + [x for l in layered if _loose_line(l) for x in _thick_feet(l)]

        def waits(t: str) -> List[str]:
            """Why type `t`'s row is not all of it: feet that carry its tag and are not counted as it, and walls with no type
            that are drawn as thick as it is."""
            feet = may_be_of([float(e.get("thick_in") or 0) for _f, e in entries if e["type"] == t]
                             + [x for l in layered if l.item == f"Wall type {t}" for x, _lf in getattr(l, "thicks", ())], loose)
            return ([_loose_words(feet)] if feet > 0.05 else []) + [f"{_ft(sum(acc[x].values()))} more is {x}" for x in tagged if x[len(wc.TAGGED):].rsplit(", ", 1)[0] == t] \
                + [_held_words(l) for l in held_here if t in str(l.held_tag or "").split(", ")]
        type_notes = list(dict.fromkeys(x for f in fs for x in f.get("type_notes") or []))
        picks = [p for p in result.get("type_picks") or [] if _wall_set(p["track"]) == sk]
        for t in kinds:
            rows.append(row(f"Wall type {t} (length)", total_of([t]), open_=unanswered + waits(t), of=[("framed", t)],
                            cav=". ".join([p["text"] for p in picks if p["type"] == t]
                                          + [x for x in type_notes if f" type {t} " in x + " "])))
        if TYPE_NOT_SHOWN in acc:
            rows.append(row("Type not shown (length)", total_of([TYPE_NOT_SHOWN]), total=True, of=[("framed", TYPE_NOT_SHOWN)],
                            open_=unanswered + disagreed, cav=". ".join(type_notes)))
        for t in tagged:
            rows.append(row(f"{t[:1].upper()}{t[1:]} (length)", total_of([t]), total=True, of=[("framed", t)],
                            cav=". ".join(dict.fromkeys(x["why"] for f in fs for x in f.get("lf_tagged") or [] if x["text"] == t and x.get("why")))))
        for t, fl in other.items():
            rows.append(row(f"{t} (length)", OrderedDict((k, round(fl[k], 2)) for k in keys if k in fl), total=True))
        both = total_of(kinds + tagged + ([TYPE_NOT_SHOWN] if TYPE_NOT_SHOWN in acc else []))
        framed = total_of(kinds)
        length = OrderedDict((k, framed.get(k, 0.0)) for k in keys)     # every floor has its line, finished or not
        building = round(sum(both.values()) + sum(sum(fl.values()) for fl in other.values()), 2)                          # (what the Details wall sheets list)

        # ── everything that makes another number in this download differ from this one, in feet
        notes: List[str] = []
        check = [(f, e) for f in fs for e in f["counted"] if e.get("check")]
        if check:
            feet = sum(e["lf"] * wc.floor_count(f) for f, e in check)
            on = ", ".join(dict.fromkeys(f["name"] for f, _e in check))
            notes.append(f"Please check {_feet(feet)} feet of this ({on}): counted because the drawings prove it, though it "
                         "looks like it could be something else (under a room label, or on a column)")
        marked = [(f, e) for f in fs for e in f["counted"] if e.get("marked")]
        if marked:
            feet = sum(e["lf"] * wc.floor_count(f) for f, e in marked)
            on = ", ".join(dict.fromkeys(f["name"] for f, _e in marked))
            notes.append(f"Please check {_feet(feet)} feet of this ({on}): a person marked a place at these walls and nobody knows whether one is "
                         "missing there or one of them isn't a wall (listed on Walls by floor)")
        if tr is not None:
            mult = lambda l: len(l.typical) or 1  # noqa: E731
            wall_lines = [l for l in lines if l.item != "Wall type furring"]
            detail = round(sum(float(l.qty or 0) * mult(l) for l in wall_lines), 2)
            is_layered = lambda l: (sk, str(l.sheet)) not in covered  # noqa: E731
            header = round(sum(float(getattr(l, "header_lf", 0.0) or 0.0) * mult(l) for l in wall_lines if not is_layered(l)), 2)
            opens = round(sum(float(getattr(l, "openings_lf", None) or 0.0) * mult(l) for l in wall_lines if is_layered(l)), 2)
            if abs(detail - building) > 0.05:
                unlisted = round(building + header + opens - detail, 2)
                parts = ([f"they add {_feet(header)} feet of header over doorways"] if header > 0.05 else []) + \
                        ([f"they add {_feet(opens)} feet of openings in the walls"] if opens > 0.05 else []) +                         ([f"they leave out {_feet(unlisted)} feet of wall they list in no type"] if unlisted > 0.05 else []) +                         ([f"{_feet(-unlisted)} feet more is in them for another reason"] if unlisted < -0.05 else [])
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
        rows.append(row(WALL_TOTAL, length, cav=". ".join(notes), total=True, of=[("framed", t) for t in kinds], open_=unanswered + disagreed + [
            f"{_ft(sum(acc[x].values()))} more is {x}" for x in tagged] + [_held_words(l) for l in held_here]))
        for t_ in sorted(conc, reverse=True):
            rows.append(row(f"Concrete walls, {t_} in (length)", conc[t_], cav=". ".join(said_of.get(t_) or []),
                            total=True, open_=disagreed, trade="Concrete", of=[("concrete", t_)]))
        for t_ in sorted(block, reverse=True):
            rows.append(row(f"Block walls (CMU), {t_} in (length)", block[t_], total=True, trade="Masonry", of=[("block", t_)]))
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
            rows.append(row(WALL_FURRING, total_of(["furring"]), total=True, of=[("framed", "furring")],
                            cav="painted on a concrete wall already counted; not added to any wall length"))
        # A LINE WITH NOTHING FOUND is left out; where it could still find something, it says none yet and why - never
        # "at least 0 feet"
        rows[first:] = [r if not (r.total and r.unit == "LF" and not r.qty) else
                        r._replace(what=r.what.replace(" (length)", "") + NONE_YET, qty=None, minimum=False, caveat="",
                                   floors=tuple((k, 0.0) for k in keys), unfinished=tuple(keys), minimum_why="",
                                   why=_open_reason(r), so_far=())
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
        # (a sheet whose every print of the mark stands in no tag of it has none of them: that is said, and holds no total)
        rl = [r for r in rl if not _ELSEWHERE.search(str(r.reason or ""))]
        # (a line about things that ARE in the number is listed beside it, whatever its words are, and holds nothing back)
        rl = [r for r in rl if not getattr(r, "counted", False)]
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
        numbered = next((ln for ln in lns if ln.scope == "Building" and getattr(ln, "numbers", "")), None) or next(
            (ln for ln in lns if getattr(ln, "numbers", "")), None)
        if numbered is not None and numbered.size:
            name = f"{name}, {numbered.size}"
        more = {"sizes": numbered.sizes, "numbers": numbered.numbers} if numbered is not None else {}
        why_exact = _exact_why(lns)
        if why_exact:
            more["exact"] = why_exact
        tname = TRADE_NAME.get(trade, trade)
        mn = any(getattr(ln, "minimum", False) for ln in lns)
        cav = PLACEMENT_CAVEAT if any("placement not proven" in str(getattr(ln, "check", "") or "") for ln in lns) else ""
        # A COUNT A PERSON MADE FROM THE DRAWING says so, with who (lib.plan_spot_questions)
        said = list(dict.fromkeys(m for ln in lns for m in (
            _PERSON_SAYS.findall(str(getattr(ln, "check", "") or "")) + _COVERED_SAYS.findall(str(getattr(ln, "check", "") or "")))))
        said += list(dict.fromkeys(m.rstrip(".") for ln in lns for rx in (_NOT_FOUND, _ZERO)
                                   for m in rx.findall(str(getattr(ln, "check", "") or ""))))
        # WHAT THE SCHEDULE SAYS OF THE UNIT: a count without a size cannot be ordered
        said += list(dict.fromkeys(m for ln in lns for m in _UNIT_SAYS.findall(str(getattr(ln, "check", "") or ""))))
        if said:
            cav = "; ".join(x for x in [cav] + said if x)
        who = tuple(dict.fromkeys(n for m in said for n in _person_names(m)))
        every = bool(who) and all(_PERSON_SAYS.search(str(getattr(ln, "check", "") or "")) for ln in lns)
        by = {"checked_by": who} if every else {"part_checked_by": who} if who else {}
        said = list(dict.fromkeys(m for ln in lns for m in re.findall(
            r"size not shown(?: in a schedule; the plan prints widths: [^;]+)?", str(getattr(ln, "check", "") or ""))))
        if said and str(item).endswith("with no readable schedule"):
            cav = "; ".join(x for x in [cav] + said if x)
        # A TAG THE SCHEDULE DOES NOT LIST, counted from the plans (lib.plan_takeoff_export._unlisted_counted)
        unl = list(dict.fromkeys(m[:1].lower() + m[1:] for ln in lns for m in re.findall(
            r"Not in the (?:door|window) schedule: ask the architect for the type\.|The app could not read the marks of the [^:;]+: look there for the type\."
            r'|Listed in the [^;(]+ only together with others \("[^;]+"\): see that row for the type\.', str(getattr(ln, "check", "") or ""))))
        if unl:
            cav = "; ".join(x for x in [cav] + [u.rstrip(".") for u in unl] if x)
        # ... by a person's answer, on the sheets they were shown and on the ones it holds for too (lib.plan_mark_questions)
        yes = list(dict.fromkeys(m for ln in lns if ln.scope == "Building" for m in re.findall(
            r"(?:^|; )((?:(?:also )?(?:at a new place )?on sheet [^;]+, counted because )?[^;]+ said [^;]+ (?:is a|are) (?:door|window) tags?(?:, and [^;]+ is the same kind of mark)?"
            r"|now [^;]+, please look again|at least this many: [^;]+ the floor of which is not known)(?=;|$)",
            str(getattr(ln, "check", "") or ""))))
        if yes:
            cav = "; ".join(x for x in [cav] + yes if x)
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
        if building and floors and not any(floors.values()):
            floors = OrderedDict()      # only the floors a person found none on are said by floor: the caveat says so, the building has the number
        if floors:
            tot = sum(floors.values())
            if building is not None and abs(building - tot) > 1e-6:
                rows.append(Item(sk, tname, name, None, _unit(unit), False, "Not checked – floors and total disagree"))
                continue
            # (a floor that counts none of it and left some out has no number, and is not an empty box)
            none = tuple(f for f, v in floors.items() if not v and any(getattr(ln, "minimum", False) and floor_key(ln.level) == f for ln in lns))
            short = tuple(f for f in floors if any(floor_key(ln.level) == f and _PRINTED_TOO.search(str(getattr(ln, "check", "") or "")) for ln in lns
                                                   if getattr(ln, "minimum", False) and ln.scope == "Floor"))
            if short:
                more["least_floors"] = short
            rows.append(Item(sk, tname, name + (AT_LEAST_NAME if mn else ""), _r(tot), _unit(unit), not mn, "",
                             tuple((f, _r(v)) for f, v in floors.items() if f not in none), minimum=mn, caveat=cav, not_counted=none,
                             minimum_why=_at_least_why(lns) if mn else "", **by, **more))
        else:
            rows.append(Item(sk, tname, name + (AT_LEAST_NAME if mn else ""), _r((building or 0.0) + other),
                             _unit(unit), not mn, "", (), minimum=mn, caveat=cav,
                             minimum_why=_at_least_why(lns) if mn else "", **by, **more))
    tr = takeoff.trades
    result_rows, covered, area_types = _wall_rows(takeoff)
    rows += result_rows
    by_result = {r.set_key for r in result_rows}
    #: (set) -> why a wall figure of it is only "at least"
    short_walls = {r.set_key: (r.unfinished, _open_reason(r) if r.so_far else r.minimum_why.split("not finished: ", 1)[-1], r.so_far) for r in result_rows
             if r.minimum and r.unit == "LF" and ("not finished: " in r.minimum_why or r.so_far)}
    held: "OrderedDict[tuple, Dict[str, float]]" = OrderedDict()
    only_held: "OrderedDict[tuple, list]" = OrderedDict()
    if tr is not None:
        from lib.plan_stacks import typical_floors_of as floors_in_title
        wall: "OrderedDict[tuple, dict]" = OrderedDict()
        for l in tr.lines:
            if l.trade != "Walls" or not l.basis.startswith("Gross"):
                continue
            kind = "area" if l.basis.startswith("Gross SF") else "length"
            if kind == "length" and which_set(l.track) in by_result and not l.item.startswith(TWO_MATERIALS):
                continue                                        # the wall result's rows say the lengths
            d = wall.setdefault((which_set(l.track), l.item, kind), {"fl": OrderedDict(), "conf": False, "unit": l.unit, "meas": [],
                                                                     "least": [], "open": 0.0, "who": []})
            d["who"] += [_names_only(" and ".join(w)) for w in getattr(l, "typed_who", ())] or [[]]
            many = () if getattr(l, "typical", ()) else floors_in_title(l.level)
            if many:      # rows read before a typical plan was counted once per floor: short, and said to be
                d.setdefault("once", OrderedDict())[l.sheet] = many
            # SOLID WALL IS WHAT IS ORDERED (2026-12-25): a window, a door or a wide opening is never in a length of wall; its
            # feet are said beside it
            gone = float(getattr(l, "openings_lf", None) or 0.0) if kind == "length" else 0.0
            # A FLOOR WITH AN OPEN LAYER (lib.plan_takeoff_trades.AT_LEAST): its proven walls, at least
            note = str(getattr(l, "note", "") or "")
            if note.startswith("at least:"):
                d["least"].append(note.split(";")[1].strip() if ";" in note else "")
            # ONE PLAN TITLED FOR FLOORS 5, 6, 7 counts once per named floor (ruling 2026-12-17), as the doors do
            for f in ([str(x) for x in getattr(l, "typical", ())] or [floor_key(l.level)]):
                d["fl"][f] = d["fl"].get(f, 0.0) + float(l.qty or 0) - gone
                d["open"] += gone
                d["conf"] = d["conf"] or l.status != "Verified"
                if "measured wall runs" in l.basis and f not in d["meas"]:
                    d["meas"].append(f)
        # WALL FEET HELD BACK (2026-12-24): one line per tag and reason, with the feet; a type whose tag they carry is "at
        # least", and a type with nothing else is on the list as not counted
        for l in _held_lines(tr, covered):
            h = held.setdefault((which_set(l.track), l.item, l.held_tag, l.held_why), OrderedDict())
            for f in ([str(x) for x in getattr(l, "typical", ())] or [floor_key(l.level)]):
                h[f] = h.get(f, 0.0) + float(l.held_lf)
        for (sk, item, tag, why), h in held.items():
            # EVERY ROW OF A TAG SAYS WHAT CARRIES IT (2026-12-25): "Yes" beside a type with hundreds of feet of its tag not measured
            # was no yes; feet that carry two tags are said beside both
            tags = [t for t in str(tag or "").split(", ") if t]
            w_ = why[len(f"tagged {' or '.join(tags)}, "):] if why.startswith(f"tagged {' or '.join(tags)}, ") else why
            for t in tags:
                also = "".join(f" or {x}" for x in tags if x != t)
                if sk in by_result and any(r.set_key == sk and r.what == f"Wall type {t} (length)" for r in rows):
                    continue                                    # (its row, made above, says it)
                if (sk, f"Wall type {t}", "length") in wall:
                    wall[(sk, f"Wall type {t}", "length")]["least"].append(
                        f"{_ft(sum(h.values()))} more is {'' if item == 'Wall, no type' else f'tagged {t}{also} and '}not counted: {w_}")
                else:
                    only_held.setdefault((sk, f"Wall type {t}"), []).append((t + also, w_, h))
        for (sk, item), hs in only_held.items():
            rows.append(Item(sk, TRADE_NAME["Walls"], f"{item} (length)", None, "LF", False, f"{NOT_COUNTED} - " + "; ".join(
                f"tagged {tag}, {_ft(sum(h.values()))}: {why}" for tag, why, h in hs),
                not_counted=tuple(sorted({f for _t, _w, h in hs for f in h}, key=_floor_order))))
        # WALLS WITH NO TYPE THAT MAY BE OF THIS ONE (2026-12-26): a type's number is no whole number while there are any
        for sk, item, kind in [k for k in wall if k[2] == "length" and k[1].startswith("Wall type ") and k[1] != "Wall type furring"]:
            own_ = [l for l in tr.lines if l.trade == "Walls" and which_set(l.track) == sk]
            feet = may_be_of([t for l in own_ if l.item == item and l.basis.startswith("Gross LF") for t, _lf in getattr(l, "thicks", ())],
                             [x for l in own_ if _loose_line(l) for x in _thick_feet(l)])
            if feet > 0.05:
                wall[(sk, item, kind)]["least"].append(_loose_words(feet))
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
            if d["open"] > 0.05:
                what = f"{item} (length, {_ft(d['open'])} of openings left out)"
            once = [f"sheet {s} is for {FO.listed(m)} and its walls are counted once: read the drawings again"
                    for s, m in (d.get("once") or {}).items()]
            least = list(dict.fromkeys([x for x in d["least"] if x] + once))
            some = bool(d["least"] or once)
            rows.append(Item(sk, TRADE_NAME["Walls"], what + (AT_LEAST_NAME if d["least"] else ""), _r(tot), _unit(d["unit"]),
                             not d["conf"] and not some, "", tuple((f, _r(v)) for f, v in d["fl"].items()), caveat=cav,
                             minimum=some, minimum_why=("At least this many - " + "; ".join(least)) if least else "", **_checked_by(d["who"])))
        more, its = _floor_area_rows(takeoff, area_types, rows)
        rows += more
        area_types |= its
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
            if t.trade == "Walls" or t.basis in _pipes.BASES:       # (the risers have rows of their own, below)
                continue
            sk = which_set(t.track)
            if t.trade == "Structure" and (t.item == ALL_COLUMNS or t.item.startswith(COLUMN_ITEM)):
                rows.append(_column_row(sk, t, tr.lines, tr.refused))
                continue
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
            if t.missing and t.trade == "Structure" and t.item == "Columns" and t.qty:
                # the columns of the floors that could be said: "at least" those, with what is not in it
                its = [l for l in tr.lines if (l.trade, l.track, l.item, l.basis) == (t.trade, t.track, t.item, t.basis)]
                fl: Dict[str, float] = OrderedDict()
                for l in its:
                    for f in [str(x) for x in getattr(l, "typical", ())] or [floor_key(l.level)]:
                        fl[f] = fl.get(f, 0.0) + float(l.qty or 0)
                rows.append(Item(sk, TRADE_NAME[t.trade], what + AT_LEAST_NAME, _r(t.qty), _unit(t.unit), False, "",
                                 tuple((f, _r(v)) for f, v in fl.items()), minimum=True, minimum_why=f"At least this many - {t.missing}",
                                 least_floors=tuple(dict.fromkeys(floor_key(l.level) for l in its if str(l.note or "").startswith("at least")))))
                continue
            if t.missing and t.trade == "Structure":
                rows.append(Item(sk, TRADE_NAME.get(t.trade, t.trade), what, None, _unit(t.unit), False,
                                 f"{NOT_COUNTED} - part of it could not be counted (see the Not checked list)"))
                continue
            # a column figure of the Concrete and Sheetrock trades holds only the floors that are proven: with one missing it is "at least"
            columns = t.trade in ("Concrete", "Sheetrock")
            short = bool(t.missing) and (columns or t.trade == "Plumbing stacks")
            own_ = [l for l in tr.lines if (l.trade, l.track, l.item, l.basis) == (t.trade, t.track, t.item, t.basis)]
            by = _checked_by([["a person"]] * len(own_)) if t.item == "Columns, size not measured" else \
                _checked_by([_height_people(l.note) for l in own_] + [[]])       # (the length round a column is the app's)
            rows.append(Item(sk, TRADE_NAME.get(t.trade, t.trade), what + (AT_LEAST_NAME if short and columns else ""), _r(t.qty),
                             _unit(t.unit), not short, "", minimum=short,
                             minimum_why=("" if not short else f"At least this much - {t.missing}" if columns else _risers_missing(tr, t)), **by))
    riser_rows, riser_left, riser_look = _pipes.items(getattr(takeoff, "pipes", ()), which_set)
    rows += riser_rows
    of_step = lambda *steps: [u for u in getattr(takeoff, "not_read", ()) or () if u.get("step") in steps]      # noqa: E731
    rows, unread = _with_unread(rows, [u for u in getattr(takeoff, "not_read", ()) or () if u.get("step") not in (TWICE, LEFT_OUT)])
    rows, again = _drawn_twice(rows, of_step(TWICE), takeoff.lines)
    unread += again + _left_out_drawings(rows, of_step(LEFT_OUT))
    rows = _with_title_only(rows, getattr(takeoff, "title_only", ()) or ())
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
               and getattr(l, "stated", "") not in AREA_PRINTED_KINDS and not getattr(l, "counted", False)]
    look: Dict[Tuple[str, str, str], int] = OrderedDict()
    for l in takeoff.refused:
        if getattr(l, "counted", False):
            key = (which_set(l.set_label), TRADE_NAME.get(l.trade, l.trade), short_reason(l.trade, l.reason, l.level))
            look[key] = look.get(key, 0) + 1
    if tr is not None:
        # (on a sheet the wall result covers, a wall with no type is its own "type not shown" row and a wall nobody has
        # settled is named with its floor: neither is a line "left out" here)
        refused += [(which_set(l.track), l.trade, l.reason, l.level, "", str(l.sheet or "")) for l in tr.refused
                    if l.status not in (CHECK, SETTLED) and l.note != MAY_BE_MORE and l.basis not in _pipes.BASES
                    and getattr(l, "held_lf", None) is None       # held feet have lines of their own, with the feet
                    and not (l.trade == "Walls" and (which_set(l.track), str(l.sheet)) in covered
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
        no_room = trade == "Areas" and re.match(r"not counted as a room: |no area is printed for \d+ closet", str(reason), re.I) is not None
        if no_room and sheet:
            why = f"sheet {sheet}: {why}"
        riser = "leader line runs into too many" in str(reason) or (
            re.search(r"not located|no pipe circle", str(reason).lower()) and trade == "Plumbing stacks")
        if riser and sheet:
            # ONE PLAIN LINE PER SHEET: which sheet, which floor, and what is missing - not one entry per tag
            where = floors_phrase(floor_keys(level)) if level and floor_keys(level) != ["Other"] else ""
            why = f"sheet {sheet.split('.')[0]}{' (' + where + ')' if where else ''}: {why}. Count the risers on this sheet by hand"
        key = (sk, tn, why)
        nc[key] += 1
        if re.match(r"\d+ (?:door|window)s? (?:is|are) drawn on sheet \S+ with no tag|\d+ doors? (?:has|have) no tag and (?:is|are) not in", why):
            nouns[key] = ("sheet", "sheets")               # one entry is one sheet; its own words say how many are on it
        if mark and trade == "Equipment" and mark not in marks[key]:
            marks[key].append(mark)
        if trade == "Doors & windows" and mark and _NAMELESS.match(why):
            # (which type, and on which sheet: the reader is sent to look for it)
            where = f"{mark} on sheet {sheet}" if level and sheet and "," not in sheet else mark
            if where not in marks[key]:
                marks[key].append(where)
        if reason is not None and ("no wall layer" in str(reason).lower()):
            nouns[key] = ("sheet", "sheets")
        elif no_room:
            nouns[key] = ("printed figure", "printed figures")
        elif riser:
            nouns[key] = ("riser tag", "riser tags")
    # MARKS NOT FOUND ON THE SAME FLOORS are one sentence, every mark in it
    alike: Dict[Tuple[str, str, str, str], List[Tuple[str, Tuple[str, str, str]]]] = OrderedDict()
    for key in list(nc):
        if m := _NOT_FOUND_OF.match(key[2]):
            alike.setdefault((key[0], key[1], m.group(2), m.group(3)), []).append((m.group(1), key))
    for (sk, tn, noun, floors_), who in alike.items():
        if len(who) > 1:
            names = [w for w, _k in who]
            nc[(sk, tn, f"{', '.join(names[:-1])} and {names[-1]} are in the {noun} schedule, but no {noun} tag of any of them was "
                        f"found on {floors_}")] = sum(nc.pop(k) for _w, k in who)
    # and so is a reason that is the same on several sheets: the tags on them are part of a picture
    pictures: Dict[Tuple[str, str, str], List[Tuple[str, Tuple[str, str, str]]]] = OrderedDict()
    for key in list(nc):
        if m := re.match(r"(.*: the (?:door )?tags on )this sheet( are part of a picture.*) on the plan \(sheet ([^()]+)\)$", key[2]):
            pictures.setdefault((key[0], key[1], f"{m.group(1)}{{}}{m.group(2)} on the plans"), []).append((m.group(3), key))
    for (sk, tn, why), on in pictures.items():
        if len(on) > 1:
            names = sorted(w for w, _k in on)
            key = (sk, tn, why.format(f"sheets {', '.join(names[:-1])} and {names[-1]}").replace("Count this sheet's", "Count these sheets'"))
            nc[key] = sum(nc.pop(k) for _w, k in on)
    full = {str(tag) for t in (getattr(takeoff, "deck", None) or {}).get("types") or [] for tag in t.get("tags") or []}
    for sk in sf_types:
        why_ = _no_area_why(sf_types[sk], full)
        rows = [r._replace(why=why_) if r.set_key == sk and r.what == WALL_AREA_ITEM else r for r in rows]
        if not any(r.set_key == sk and r.what == WALL_AREA_ITEM for r in rows):
            rows.append(Item(sk, TRADE_NAME["Walls"], WALL_AREA_ITEM, None, "SF", False, why_))
    rows.sort(key=lambda r: (rank[r.set_key], order.get(r.trade, 99)))
    # any other wall figure of a set with an unfinished floor (square feet from a picked height) is "at least" too
    rows = [r._replace(checked=False, minimum=True, unfinished=short_walls[r.set_key][0],
                       so_far=short_walls[r.set_key][2],
                       minimum_why=(f"No, {_fmt(r.qty)} counted so far, not settled: " if short_walls[r.set_key][2] else
                                    f"No, at least {_fmt(r.qty)} - not finished: ") + short_walls[r.set_key][1])
            if r.trade == TRADE_NAME["Walls"] and r.set_key in short_walls and r.qty is not None and not r.minimum else r
            for r in rows]
    notc = [NotChecked(sk, t, (", ".join(marks[(sk, t, w)]) + ": " + w) if marks.get((sk, t, w)) and not w.startswith("The app found ") else w, n, "gap",
                       nouns.get((sk, t, w), ())) for (sk, t, w), n in sorted(
        nc.items(), key=lambda kv: (rank[kv[0][0]], order.get(kv[0][1], 99), -kv[1]))]
    for (sk, item, tag, why), h in held.items():
        fl = floors_phrase(sorted(h, key=_floor_order))
        what = (f"Tagged {tag}, {_ft(sum(h.values()))} ({fl}): not counted, {why}" if item == f"Wall type {tag}" else
                f"Walls with no type, {_ft(sum(h.values()))} ({fl}): not counted, {why}" if item == "Wall, no type" else
                f"{_ft(sum(h.values()))} of wall lines not measured ({fl}), wall total not complete: {why}")
        notc.append(NotChecked(sk, TRADE_NAME["Walls"], what, 1, "gap", ("group of walls", "groups of walls")))
    notc += riser_left
    for n in [x for x in riser_look if x.kind == "check"]:
        look[(n.set_key, n.trade, n.what)] = 1
    # a floor nothing gives the slab of says so by name, with its reason
    from lib.plan_deck_height import NO_SLAB_MARK
    said = dict.fromkeys((which_set(l.track), str(l.reason)) for l in (tr.refused if tr is not None else [])
                         if is_sf_refusal(l.reason) and NO_SLAB_MARK in str(l.reason))
    for sk, why in said:
        notc.append(NotChecked(sk, TRADE_NAME["Walls"], "Wall square feet: " + why.replace("Square feet not given: ", ""), 1, "sf"))
    for sk in sorted(sf_types, key=lambda k: rank[k]):
        n = len(sf_types[sk])
        notc.append(NotChecked(sk, TRADE_NAME["Walls"], "Wall square feet: " + (lambda w: w[0].lower() + w[1:])(_no_area_why(sf_types[sk], full)), n, "sf"))
    # what IS in the numbers and worth a look stands apart from what is not, and so does what was settled as something else
    apart = {s: tuple(dict.fromkeys((which_set(l.track), TRADE_NAME.get(l.trade, l.trade), str(l.reason))
                                    for l in (tr.refused if tr is not None else []) if l.status == s)) for s in (CHECK, SETTLED)}
    for key in apart[CHECK]:
        look[key] = look.get(key, 0) + 1
    more = dict.fromkeys((which_set(l.track), TRADE_NAME.get(l.trade, l.trade), str(l.reason)) for l in (tr.refused if tr is not None else [])
                         if l.status not in (CHECK, SETTLED) and l.note == MAY_BE_MORE)
    notc.sort(key=lambda n: (rank[n.set_key], order.get(n.trade, 99), n.kind == "sf"))
    printed.sort(key=lambda q: (rank[q.set_key], q.unit == "", q.unit, q.name, q.figure or 0.0))
    arows, aleft = area_rows(printed, _sheet_floors(takeoff))
    # A NUMBER THAT CAN BE TOO HIGH IS NOT "AT LEAST", for whoever reads the mark and not the words
    rows = [r._replace(minimum=False, why=r.minimum_why or r.why, minimum_why="") if r.so_far and r.minimum else r for r in rows]
    figures = [n for n in notc if something_else(n)]
    notc = [n for n in notc if not something_else(n)]
    return Plain(rows, unread + list(notc), height, tuple(printed), tuple(arows), tuple(aleft), _type_gaps_of(takeoff, rows),
                 tuple(NotChecked(sk, t, w, n, "check") for (sk, t, w), n in look.items()),
                 tuple(NotChecked(sk, t, w, 1, "settled") for sk, t, w in apart[SETTLED]) + tuple(n._replace(kind="settled") for n in figures),
                 tuple(NotChecked(sk, t, w, 1, "more") for sk, t, w in more) + tuple(x for x in riser_look if x.kind == "more"), typical_floors_of(takeoff), getattr(takeoff, "design", None))


# ── the page ───────────────────────────────────────────────────────────────

_CSS = """
@page { size: A4; margin: 8mm 10mm; @bottom-right { content: counter(page) " / " counter(pages); font-size: 10pt; color: #444; } }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 10pt; color: #111; }
h1 { font-size: 18pt; margin: 0 0 1mm 0; }
.meta { font-size: 11pt; margin: 0 0 1.5mm 0; line-height: 1.45; }
.intro { font-size: 10pt; margin: 0 0 2mm 0; color: #333; }
h2 { font-size: 12.5pt; margin: 2.5mm 0 1mm 0; background: #e8eef5; padding: 1.2mm 2.5mm; break-after: avoid; }
h4 { font-size: 10.5pt; margin: 1.5mm 0 0 0; break-after: avoid; }
h3 { font-size: 11.5pt; margin: 1.8mm 0 0.3mm 0; break-after: avoid; }
table { width: 100%; border-collapse: collapse; }
td.i { overflow-wrap: break-word; }
.beta { font-size: 11pt; font-weight: bold; color: #5c3900; background: #fdf3dc; border: 1pt solid #c98a00; margin: 0 0 1.5mm 0; padding: 1mm 2.5mm; }
td.g, th.g { border-left: 1.2pt solid #888; }
th { text-align: left; font-size: 10pt; border-bottom: 1.2pt solid #333; padding: 0.6mm 1.6mm; }
td { padding: 0.35mm 1.6mm; border-bottom: 0.4pt solid #ccc; vertical-align: top; }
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
                 "areas table above, as printed, unless its line says it is not, and is NOT in any other total. Where a plan label and the apartment table "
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
    if t.get("not_room"):
        notes.append(not_rooms_words(t["not_room"])[2:] + ".")
    if t["unread"] or t["disagree"]:
        notes.append("Left out of the figures above: " + area_words(dict(t, not_room=0)).split(". Left out: ", 1)[-1]
                     + ". They are listed below, with both numbers where the plan and the table disagree.")
    return cols, rows, tot, notes


def printed_who(q: "PrintedRoom") -> str:
    return f"Apartment {q.unit}" if q.unit else "Floor level"

def _counted_words(rows: Sequence[Item]) -> str:
    """How many rows of these show a number, those that are sure and those that are "at least" apart."""
    rows = [r for r in rows if not is_sum_row(r)]
    sure, open_ = sum(1 for r in rows if r.checked), [r for r in rows if not r.checked and (r.minimum or r.so_far) and r.qty is not None]
    parts = [(sum(1 for r in open_ if not r.so_far), "\"at least\""), (sum(1 for r in open_ if r.so_far), "not settled")]
    if not sure:
        return "No count is final yet: " + " and ".join(f"{n} {'is' if n == 1 else 'are'} {w}" for n, w in parts if n) if open_ else "No items are counted"
    return f"{sure} item{'s are' if sure != 1 else ' is'} counted" + "".join(
        f", and {n} more {'is' if n == 1 else 'are'} counted {'as ' if w.startswith(chr(34)) else 'so far, '}{w}" for n, w in parts if n)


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
        gone.append(f"{t['unread']} whose room name could not be read")
    if t["disagree"]:
        gone.append(f"{t['disagree']} where the plan and the apartment table print different areas")
    return out + (f". Left out: {' and '.join(gone)}" if gone else "") + not_rooms_words(t.get("not_room", 0))


def not_rooms_words(n: int) -> str:
    """The figures left out because they are no room of their own (lib.plan_areas.LEFT_*): never in "of N printed areas"."""
    if not n:
        return ""
    return (f". {n} more printed figure{' is' if n == 1 else 's are'} not {'a room of its' if n == 1 else 'rooms of their'} own (a number in a "
            f"calculation, a limit or a line of text, a whole apartment or floor, a roof, or a room printed again) and {'is' if n == 1 else 'are'} listed, not counted")


#: a printed figure whose own words say what else it is (lib.plan_areas.LEFT_WHOLE, LEFT_CALC, LEFT_LIMIT). A figure in a line of
#: text, one printed again and one a person spoke about are not here: they stay in the list of what is left out.
_FIGURE_OF_SOMETHING_ELSE = re.compile(r"^(?:sheet \S+: )?[\d.,]+ SF is (?:the \w+ area printed for an apartment or a floor, not for one room$|"
                                       r"a number in a calculation \(|a limit the drawing sets \(|"
                                       r"printed under \".*\": (?:the roof|a section of the code), which is no room$)|"
                                       # a note that says the limit right before the figure: "NO AREAS EXCEEDING 50000 SF IN FLOOR AREA"
                                       r"^(?:sheet \S+: )?[\d.,]+ SF stands in a line of text \(\"(?:[^\"]*\s)?(?:EXCEED(?:ING|S)?|MAX(?:IMUM|\.)?(?: OF)?|MIN(?:IMUM|\.)?(?: OF)?|"
                                       r"(?:LESS|MORE|GREATER|LARGER|SMALLER) THAN|AT LEAST|UP TO) [\d.,]+ SF\b", re.I)


def something_else(n: "NotChecked") -> bool:
    """An apartment's or a floor's own total, a number in a calculation, a limit: no room is missing for it, so it is not "left out".
    It is listed at the end of the PDF with what was looked at and is something else."""
    return n.kind == "gap" and n.trade == TRADE_NAME["Areas"] and bool(_FIGURE_OF_SOMETHING_ELSE.match(n.what))


def _not_counted_name(r: "Item") -> str:
    """A row's name in "Not counted: ...": wall square feet says which wall types it means."""
    named = re.findall(r"\(([^()]*)\)(?=;|\s*$)", str(r.why or "")) if r.what == WALL_AREA_ITEM else []
    return f"{r.what} for {', '.join(sorted(', '.join(named).split(', ')))}" if named else r.what


def tallies(p: Plain, heights: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    """One plain line per trade, each comparing like with like: a trade's TYPES counted of its types, rooms of rooms,
    riser tags of riser tags. Never one ratio across different units. Read only; every number is counted from the
    same rows and left-out entries the PDF prints."""
    sets = [k for k in SET_ORDER if any(r.set_key == k for r in p.rows) or any(n.in_set(k) for n in p.not_checked)
            or any(a.set_key == k for a in p.areas) or any(s == k for s, _kind, _n in p.area_left)]
    out: List[Dict[str, Any]] = []
    for k in sets:
        pre = f"{SET_NAME[k]}: " if len(sets) > 1 else ""
        for tname in trades_for(p, k):
            rows = [r for r in p.rows if r.set_key == k and r.trade == tname and not is_sum_row(r)]
            gaps = [n for n in p.not_checked if (k, tname) in n.of() and n.kind == "gap"]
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
                    for n in gaps if not n.noun))
                tgaps += len(pl_refused)
                other = [n for n in gaps if n.noun]        # a sheet is not a fixture type: it is said in its own unit
            all_rows = rows
            summed = [r for r in rows if r.total and r.qty is not None]      # walls counted by the foot: no "types" among them
            rows = [r for r in rows if not r.total]
            exact = [r for r in rows if r.checked]
            least, so_far = [r for r in rows if r.minimum and not r.so_far], [r for r in rows if r.so_far and r.qty is not None]
            none = [r for r in rows if not r.checked and not r.minimum and not any(r is x for x in so_far)]
            total = len(rows) + tgaps
            if total:
                line = f"{label}: {len(exact)} of {_plural(total, 'type', 'types')} counted"
                line += " exactly" if least or so_far else ""
                if least:
                    line += f"; {len(least)} more " + ("is an \"at least\" count" if len(least) == 1 else "are \"at least\" counts")
                if so_far:
                    line += f"; {len(so_far)} more {'is' if len(so_far) == 1 else 'are'} counted so far, not settled"
                if none:
                    line += f". Not counted: {_names([_not_counted_name(r) for r in none])}"
                if pl_refused:
                    line += f"{'. ' if not none else '; '}Not counted: {_names(pl_refused)} (the reason is under \"What was left out\")"
                elif tgaps and rows:
                    line += f"{'. ' if not none else '; '}{_plural(tgaps, 'more type', 'more types')} could not be matched to the drawings"
            elif summed:
                line = f"{label}: counted " + "; ".join(
                    f"{r.what.replace(' (length)', '')}, {'at least ' if r.minimum and not r.so_far else ''}{_fmt(r.qty)} "
                    f"{'feet' if r.unit == 'LF' else r.unit}{' so far, not settled' if r.so_far else ''}" for r in summed)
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
            look = to_check(p, k, tname)
            if look:
                line += f". {_plural(len(look), 'counted item needs', 'counted items need')} a look (\"{CHECK_TITLE}\" in the PDF)"
            out.append({"trade": tname, "set": k, "text": pre + line + ".", "counted": len(exact), "of": total,
                        "unit": "types", "at_least": len(least), "so_far": len(so_far)})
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
        elif g[0].what.startswith("sheet ") and many != "sheets":
            head += f" on {len(g)} sheets (the list below says which)"
        elif all(n.what.startswith("sheet ") for n in g):
            names = list(dict.fromkeys(re.split(r": | could not be read|, so ", n.what[len("sheet "):])[0] for n in g))
            head += (f" on {len(names)} sheets" if (one, many) != ("sheet", "sheets") else "") + f" ({', '.join(names[:8])}{f' and {len(names) - 8} more, listed below' if len(names) > 8 else ''})"
        elif many == "sheets":      # some lines are of a floor with no plan, not of a sheet
            names = list(dict.fromkeys(re.split(r": | could not be read|, so ", n.what[len("sheet "):])[0] for n in g if n.what.startswith("sheet ")))
            head += f" ({', '.join(names[:8])}{'; ' if names else ''}the list below says {'the rest' if names else 'which'})"
        parts.append(head)
    return "; ".join(parts)


#: over the pages that are named and leave nothing out (a letter, a used sheet with a note)
NAMED_TITLE = "Pages that leave no number above short"


def left_out_count(entries: Iterable["NotChecked"]) -> int:
    """How much is left out of the numbers: a page only named (kind "named") leaves nothing out, and a complete set is Ready with it."""
    return sum(n.count for n in entries if n.kind != "named")


def summary(p: Plain, heights: Optional[Dict[str, int]] = None) -> dict:
    """The numbers the screen's Quantities card says, counted from the SAME Plain the PDF and the workbook's first
    sheet are printed from: `checked` = rows whose number is shown as checked ("Yes"), `not_checked` = the PDF's
    "Not checked (N)" total. `by_trade` is the headline: one line per trade, like with like. Read only; nothing here
    is a new measurement."""
    sets = [k for k in SET_ORDER if any(a.set_key == k for a in p.areas)]
    areas = [dict(zip(("set", "rooms", "sf", "unread", "disagree"), (k, t["rooms"], t["sf"], t["unread"], t["disagree"])))
             for k in sets for t in [area_totals(p, k)]]
    return {"checked": sum(1 for r in p.rows if r.checked and not is_sum_row(r)), "not_checked": left_out_count(p.not_checked),
            # of `checked`, the rows a person confirmed from the drawing (every line of the row)
            "checked_by_person": sum(1 for r in p.rows if r.checked and r.checked_by and not is_sum_row(r)),
            # one entry per Not-checked entry, in the page's own plain words (those that leave something out add up to `not_checked`)
            "left_out": [{"trade": n.trade, "what": n.what, "count": n.count} for n in p.not_checked],
            # in the numbers, and worth a look: never among what was left out
            "to_check": [{"trade": n.trade, "what": n.what, "count": n.count} for n in p.please_check() + p.may_be_more()],
            "by_trade": [{"trade": t["trade"], "text": t["text"], "counted": t["counted"], "of": t["of"], "unit": t["unit"],
                          "at_least": t.get("at_least", 0), **({"so_far": t["so_far"]} if t.get("so_far") else {})}
                         for t in tallies(p, heights)],
            "room_areas": areas, "finishes": p.finishes}


def floor_label(f: str) -> str:
    return f"Floor {f}" if f.isdigit() else f


def trades_for(p: Plain, k: str) -> List[str]:
    """Every trade that has a row or a not-checked item in set k, in page order."""
    have = {r.trade for r in p.rows if r.set_key == k} | {t for n in p.not_checked for s, t in n.of() if s == k and t != NO_TRADE and n.kind != "named"}
    order = list(TRADE_NAME.values())
    return sorted(have, key=lambda t: order.index(t) if t in order else 99)


def trade_heading(trade: str) -> str:
    # (2026-12-23) no longer "Walls (typed walls only)": a wall no tag reaches is counted, on its own line "Walls, type
    # not shown"; what is left out is on the red "Not in these totals" line under the heading
    return trade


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
    ns = [n for n in p.not_checked if (k, trade) in n.of() and n.kind == "gap"]
    if not ns:
        return None
    return sum(n.count for n in ns), "Not in these totals: " + "; ".join(f"{left_out_words(trade, n.count, n.noun)} \u2013 {n.what.rstrip('.')}" for n in ns)


def to_check(p: Plain, k: str, trade: str) -> List[NotChecked]:
    """What one trade's numbers hold and a person should look at."""
    return _of(p.to_check, k, trade)


def _of(entries: Iterable[NotChecked], k: str, trade: str) -> List[NotChecked]:
    """The entries of one trade in one set."""
    return [n for n in entries if n.set_key == k and n.trade == trade]


#: a longer list is no paragraph: each of its entries stands on a line of its own
ONE_PARAGRAPH = 600


def not_in_totals_lines(p: Plain, k: str, trade: str) -> List[str]:
    """What `not_in_totals` says, as the lines it is printed in: one, or a heading and a line for every entry."""
    got = not_in_totals(p, k, trade)
    if not got:
        return []
    if len(got[1]) <= ONE_PARAGRAPH:
        return [got[1]]
    ns = [n for n in p.not_checked if (k, trade) in n.of() and n.kind == "gap"]
    return [f"Not in these totals: {_plural(len(ns), 'entry', 'entries')}, one on each line."] + [
        f"{left_out_words(trade, n.count, n.noun)} \u2013 {n.what}" for n in ns]


def more_lines(p: Plain, k: str, trade: str) -> List[str]:
    """The entries of one trade in one set that are in its numbers as "at least": a heading and a line for each."""
    ns = _of(p.may_be_more(), k, trade)
    return [f"{MORE_TITLE}: {_plural(len(ns), 'entry', 'entries')}, one on each line."] + [n.what for n in ns] if ns else []


def _fmt(q) -> str:
    if q is None:
        return ""
    return f"{q:,}" if isinstance(q, int) else f"{q:,.2f}"


def _sets(p: Plain, only: Optional[str]) -> List[str]:
    return [k for k in SET_ORDER if (any(r.set_key == k for r in p.rows) or any(a.set_key == k for a in p.areas)) and only in (None, k)]


CHECK_TITLE = "Counted, but check"
CHECK_INTRO = "These are in the numbers above. Look at the drawings named here before you order."
MORE_TITLE = "In the numbers, but there may be more"
MORE_INTRO = ("The floors below ARE in the numbers above, as \"at least\". Each line says what was seen and not counted, or what could not be "
              "proven, on that floor. Please look at it on the drawings.")
SETTLED_TITLE = "Appendix: looked at and left out"
SETTLED_INTRO = ("Each of these was read as something else, for the reasons given. They are in no number above and nothing here is waiting "
                 "for an answer; the list is for whoever wants to see what was passed over.")
FOOTNOTE = ("Counts are for the whole building where a line was read from the drawings or checked by a person. A line marked "
            "Not finished has no full building number because part of it was not counted (the By floor page shows which "
            "floors). Wall lengths do not include the "
            "header over a door that could not be matched on the drawing.")
BY_FLOOR_INTRO = ("The same numbers, split by floor. The last column is the whole building. \"not counted\" means the "
                  "drawings did not let us count that floor, \"at least\" that there may be more on it; an empty box means none were "
                  "counted there. Doors and windows drawn with no tag are on the Not checked list.")


def by_floor_intro(rows: Sequence["Item"]) -> str:
    """... with the word for a floor whose walls a person said are missing or wrong, where there is one."""
    return BY_FLOOR_INTRO + (" \"So far, not settled\" means a person said walls are missing or wrong there, or the floor is drawn twice: the number can still go up or down."
                             if any(r.so_far for r in rows) else "")


def floor_name_cell(r: "Item") -> str:
    """A by-floor row's first cell: the unit is said where the name does not."""
    plain_name = r.unit == "each" or "(length" in r.what or r.what.endswith(NONE_YET)
    return r.what if plain_name else f"{r.what} ({shown_unit(r.unit)})"


def footnote(p: "Plain") -> str:
    """The order page's footnote. With no floor to show, it does not send anyone to the By floor page."""
    return FOOTNOTE if p.floors_used() else FOOTNOTE.replace(" (the By floor page shows which floors)", "")


def no_floors(p: "Plain") -> str:
    """Why the By floor page has no floor columns."""
    why = list(dict.fromkeys(r.minimum_why or r.why for r in p.rows if r.minimum_why or r.why))
    return "No floor is shown yet: nothing on a known floor has been counted" + (". " + why[0] if why else "") + "."


def floor_cells(r: "Item", floors: Sequence[str]) -> List[Any]:
    """One by-floor row: the number ("at least 11" where that floor's own is not proven whole, "not finished" where nothing on it is
    settled yet), "not counted" for a refused floor, None (blank) for none on that floor, then the whole building (a number only
    when the row is checked)."""
    d = dict(r.floors)

    def cell(f):
        if f in r.not_counted:
            return NOT_COUNTED_CELL
        if f in r.unfinished:
            return NOT_FINISHED_CELL if not d.get(f) else f"{_fmt(d[f])} so far, not settled" if f in r.so_far else f"at least {_fmt(d[f])}"
        return f"at least {_fmt(d[f])}" if f in r.least_floors and f in d else d.get(f)
    whole = "none counted yet" if r.what.endswith(NONE_YET) else NOT_COUNTED_CELL if r.qty is None else \
        f"{_fmt(r.qty)} so far, not settled" if r.so_far else f"at least {_fmt(r.qty)}" if r.unfinished else r.qty
    return [cell(f) for f in floors] + [whole]


def numbers_said(r: "Item") -> str:
    """Under a type's line: how many of each size, and the numbers the schedule gives its doors."""
    word = ("Window" if "window" in r.what.lower() else "Door") + ("s" if "," in r.numbers else "")
    return (f"{r.sizes[:1].upper()}{r.sizes[1:]}. " if r.sizes else "") + f"{word} {r.numbers}."


def caveat_said(caveat: str) -> str:
    """A caveat as sentences: one stop at the end of each, whatever the parts it was put together from ended in."""
    return re.sub(r"\.; (?=\S)", ". ", caveat).rstrip(". ") + "."


def floor_notes(p: Plain, k: str) -> List[str]:
    """The yellow "Check this line" sentence under a by-floor table: the rows whose per-floor numbers are counts
    from tag symbols, grouped by what is said of them."""
    by: Dict[str, List[str]] = OrderedDict()
    for r in p.rows:
        if r.set_key == k and (r.floors or r.not_counted) and r.caveat and r.floors:
            by.setdefault(r.caveat, []).append(r.what)
    return [f"{CAVEAT_TITLE}: {', '.join(names)} - {caveat_said(cav)}" for cav, names in by.items()]


def html(p: Plain, *, project_name: str = "", generated: str = "", only: Optional[str] = None,
         walls: Sequence[Tuple[str, dict]] = (), code_sha: str = "", picked=None) -> str:
    """`picked` (lib.plan_takeoff_pick): `p` is already cut to some trades and floors, and the page says which."""
    e = _html.escape
    sets = _sets(p, only)
    floors = p.floors_used()
    build = f"<meta name='keywords' content='build {e(code_sha[:12])}'>" if code_sha else ""
    out = [f"<!doctype html><html><head><meta charset='utf-8'>{build}<style>{_CSS}</style></head><body>",
           f"<h1>{e(_W.LABELS['takeoffTitle'])}</h1>",
           (f"<p class='beta'>{e(_W.BETA_LINE)}</p>" if _W.BETA_LINE else ""),
           f"<p class='meta'><b>Project:</b> {e(project_name or '-')} &nbsp;&nbsp; <b>Date:</b> {e(generated or '-')}<br>"
           f"<b>Drawings:</b> {e(' and '.join(SET_NAME[k] for k in sets) or '-')}</p>"
           + (f"<p class='meta'><b>Only:</b> {e(picked.title)} &nbsp;&nbsp; <b>Where:</b> {e(picked.where)}</p>" if picked else "")
           + f"<p class='intro'>{e(INTRO)}</p>" + "".join(f"<p class='intro'><b>{e(t)}</b></p>" for t in (picked.notes if picked else (p.finishes,) if p.finishes else ()))]
    tl = [] if picked else [t for t in tallies(p) if only in (None, t["set"])]
    if tl:
        out.append("<h2>What was counted, trade by trade</h2><ul>" + "".join(f"<li>{e(t['text'])}</li>" for t in tl) + "</ul>")
    for si, k in enumerate(sets):
        out.append(f"<h2>{e(SET_NAME[k])}</h2>")
        for tname in trades_for(p, k):
            trs = [r for r in p.rows if r.set_key == k and r.trade == tname]

            def chk(r):
                if not r.checked:
                    return f"<span class='no'>{e(r.checked_text)}</span>"
                return f"<span class='warn'>{e(r.how_exact)}, see note below</span>" if r.caveat else f"<span class='yes'>{e(r.checked_text)}</span>"
            if not trs:
                out.append(f"<h3>{e(trade_heading(tname))}</h3>")
            elif len(trs) > 5 and not any(r.caveat or r.numbers or r.why.startswith(NOT_COUNTED) for r in trs):   # long lists go two side by side to keep the page short
                half = (len(trs) + 1) // 2
                how = e(_W.LABELS["howWeKnow"])
                out.append(f"<h3>{e(trade_heading(tname))}</h3><table><colgroup><col style='width:24%'><col style='width:10%'><col style='width:16%'>"
                           "<col style='width:24%'><col style='width:10%'><col style='width:16%'></colgroup>"
                           f"<tr><th width='24%'>Item</th><th width='10%' class='n'>How many</th><th width='16%'>{how}</th>"
                           f"<th width='24%' class='g'>Item</th><th width='10%' class='n'>How many</th><th width='16%'>{how}</th></tr>")
                for i in range(half):
                    cells = ""
                    for j, r in enumerate((trs[i], trs[i + half] if i + half < len(trs) else None)):
                        g = " g" if j else ""
                        cells += (f"<td class='i{g}'>{e(r.what)}</td><td class='n'>{_fmt(r.qty)} {e(shown_unit(r.unit))}</td><td>{chk(r)}</td>"
                                  if r else f"<td class='{g.strip()}'></td><td></td><td></td>")
                    out.append(f"<tr>{cells}</tr>")
            else:
                out.append(f"<h3>{e(trade_heading(tname))}</h3><table><colgroup><col style='width:37%'><col style='width:10%'><col style='width:7%'>"
                           f"<col style='width:46%'></colgroup><tr><th width='37%'>Item</th><th width='10%' class='n'>How many</th><th width='7%'>Unit</th><th width='46%'>{e(_W.LABELS['howWeKnow'])}</th></tr>")
                for r in trs:
                    out.append(f"<tr><td class='i'>{e(r.what)}</td><td class='n'>{_fmt(r.qty)}</td><td>{e(shown_unit(r.unit))}</td><td>{chk(r)}</td></tr>")
                    if r.numbers:
                        out.append(f"<tr><td colspan='4' class='small'>{e(numbers_said(r))}</td></tr>")
                    if r.caveat:
                        out.append(f"<tr><td colspan='4'><div class='hdrnote'><b>{CAVEAT_TITLE}:</b> {e(r.what)} - {e(caveat_said(r.caveat))}</div></td></tr>")
            if trs:
                out.append("</table>")
            for line in not_in_totals_lines(p, k, tname):
                out.append(f"<p class='gap'>{e(line)}</p>")
            look = to_check(p, k, tname)
            if look:
                out.append(f"<h4>{e(CHECK_TITLE)} ({len(look)})</h4><p class='small'>{e(CHECK_INTRO)}</p><ul>"
                           + "".join(f"<li>{e(n.what)}</li>" for n in look) + "</ul>")
            more = _of(p.may_be_more(), k, tname)
            if more:
                out.append(f"<h4>{e(MORE_TITLE)} ({len(more)})</h4><p class='small'>{e(MORE_INTRO)}</p><ul>"
                           + "".join(f"<li>{e(n.what)}</li>" for n in more) + "</ul>")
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
                    cls = "no" if q.kind in ("refused", "unread", "not_room") else ""
                    out.append(f"<tr><td>{e(printed_who(q))}</td><td>{e(q.name.title())}</td>"
                               f"<td class='{cls}'>{e(q.sentence)}</td><td>{e(q.sheets)}</td></tr>")
            out.append("</table>")
    out.append(f"<h1 class='pb'>By floor</h1><p class='intro'>{e(by_floor_intro(p.rows))}</p>")
    if not floors:
        out.append(f"<p>{e(no_floors(p))}</p>")
    for k in [k for k in sets if floors and any(r.set_key == k for r in p.rows)]:
        out.append((f"<h2>{e(SET_NAME[k])}</h2>" if len(sets) > 1 else "") + "<table><tr><th>Item</th>"
                   + "".join(f"<th class='n'>{e(p.floor_heading(f))}</th>" for f in floors) + "<th class='n'>Whole building</th></tr>")
        for r in p.rows:
            if r.set_key == k and (r.floors or r.not_counted):
                cells = floor_cells(r, floors)

                def cell(v, last=False):
                    t = (f"<span class='no'>{e(v)}</span>" if v in (NOT_COUNTED_CELL, NOT_FINISHED_CELL) else
                         e(v) if isinstance(v, str) else _fmt(v))
                    return f"<td class='n'>{'<b>' + t + '</b>' if last and v != NOT_COUNTED_CELL else t}</td>"
                out.append(f"<tr><td>{e(floor_name_cell(r))}</td>"
                           + "".join(cell(v) for v in cells[:-1]) + cell(cells[-1], True) + "</tr>")
        out.append("</table>")
        for note in floor_notes(p, k):
            out.append(f"<div class='hdrnote'>{e(note)}</div>")
    nc = [n for n in p.not_checked if n.in_set(only)]
    below = ("The entries below (a count of rooms, riser tags or sheets, then why) are NOT in the numbers above. Please check them by hand on the drawings."
             if left_out_count(nc) or not nc else "Nothing below is missing from them.")
    out.append(f"<h2>Not checked ({left_out_count(nc)})</h2><p class='intro'>{_counted_words([r for r in p.rows if only in (None, r.set_key)])} above. {below}</p><ul>")
    left, named = [n for n in nc if n.kind != "named"], [n for n in nc if n.kind == "named"]
    for n in left + [None] * bool(named) + named:
        if n is None:
            out.append(f"</ul><h3>{e(NAMED_TITLE)}</h3><ul>")
            continue
        out.append(f"<li><b>{(e(n.sets_said()) + ' - ') if len(sets) > 1 else ''}{e(n.trade)}:</b> {(((left_out_words(n.trade, n.count, n.noun) + ' - ') if n.noun else (str(n.count) + ' x ')) if n.kind == 'gap' else '')}{e(n.what)}</li>")
    out.append("</ul>")
    done = [n for n in p.settled() if only in (None, n.set_key)]
    if done:
        out.append(f"<h1 class='pb'>{e(SETTLED_TITLE)} ({len(done)})</h1><p class='intro'>{e(SETTLED_INTRO)}</p><ul class='small'>" + "".join(
            f"<li>{(e(SET_NAME[n.set_key]) + ' - ') if len(sets) > 1 else ''}{e(n.what)}</li>" for n in done) + "</ul>")
    out.append("</body></html>")
    head, body = "".join(out).split("<body>", 1)
    keep = [e(project_name)]
    return head + "<body>" + re.sub(r">([^<]+)<", lambda m: ">" + _W.plain_keeping(m.group(1), keep) + "<", body)
