"""An apartment's or a room's area, checked against the area the plan prints.

Operator's rule (Roy, 2026-10-26): "apartment/room areas, checked against
printed areas on the plans (agree binds, disagree withholds both, like QTY)."

THE TWO FIGURES
  computed  the region the plan reader closes for the apartment
            (plan_space: its rooms, joined through its own doorways), with
            the walls BETWEEN its own rooms, measured in cells and scaled by
            the VERIFIED scale of the viewport whose walls bound it
            (plan_scale). A room is its closed region (doorways sealed).
  printed   the figure the sheet prints INSIDE that region: "NET: 482 SQ.
            FT." in the box beside an APT tag; "<n> SQ. FT." under a room's
            name ("BIKE ROOM / 113 SQ. FT."). Assigned by where it sits,
            never by the nearest tag.

THE RULE (like the schedule's QTY, plan_search._qty_in_clause)
  agrees      within AREA_TOL: both figures bind.
  disagrees   NEITHER binds - the printed figure is withheld too - and the
              disagreement is said.
  no_printed  the sheet prints no area for it: nothing binds; the computed
              figure is never stated on its own.
  refused     no computed figure: the region is not on a viewport whose
              scale verified, spans two drawings, holds two printed figures,
              or was closed at a scale its viewport does not have. Nothing
              is added and nothing withheld: the printed figure binds only as
              it did before this check, through a returned record that
              prints it (an open question to the operator, 2026-10-26: QTY
              ruling (a) would let it stand from the area row alone).
  GROSS       printed in the NET's box, never measured: withheld with its
              NET when the NET disagrees; otherwise untouched.

WHICH PRINTED AREA IS WHICH, MEASURED ON 588 BOYLAND (2026-10-26,
C:/Users/asddd/bv-worktrees/L5_areas_measure.md), 14 A plans, three sets:
  NET    = the floor inside the apartment's perimeter walls, its interior
           partitions included. Every one of the 30 apartments whose region
           is the apartment the NET box describes agrees within 0.21%
           (2A: 482 printed, 481.8 measured). The unit's rooms alone, without
           their partitions, read 2-7% low on every one: that is the walls.
  GROSS  = NOT measured here (a gross line runs to the exterior face and
           the demising centreline; no wall-centreline model exists). It is
           carried, unchecked, and never compared.
  room   = the closed room under the name. BIKE ROOM 113, HWH ROOM 78 and the
           roof's PASSIVE RECREATION 2112 / 1970 agree within 0.3%. A
           BEDROOM 96 is the designer's 12'-0" x 8'-0" rectangle; its closed
           region also holds the strip in front of its closet and measures
           104.5 (+8.9%): disagrees. A closed region holding two printed room
           areas (LIVING AREA + KITCHENETTE, one open space) is no one
           room's: refused.

AREA_TOL is from that measurement and from what the error is made of: see
the constant.
"""
from __future__ import annotations

import bisect
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# ── constants ──────────────────────────────────────────────────────────────

#: A computed area agrees with a printed one when it is within this fraction
#: of it. FROM THE ERROR BUDGET AND THE MEASUREMENT, NOT FROM A PASS RATE:
#:   - the printed figure is a whole square foot: +-0.5 sf, which is 0.64% of
#:     the smallest printed area on Boyland (HWH ROOM, 78 sf) and 0.2% of the
#:     smallest apartment (1D, 256 sf);
#:   - the region is 2" cells; each straight wall's face lies somewhere in
#:     its cell, half a cell (1") either way of where the edge correction
#:     puts it: about 1% of a 78 sf room's area at one standard deviation,
#:     far less on an apartment (its interior walls are filled, only its
#:     perimeter counts);
#:   - measured: every agreement on Boyland is within 0.27% (34 figures,
#:     apartments and rooms); the nearest disagreement is +8.9% (a BEDROOM
#:     region that includes its closet front), the next +33%.
#: 2% is about seven times the largest measured agreement and under a
#: quarter of the nearest disagreement. Sensitivity, not tuning: every
#: Boyland verdict is the same for any tolerance from 0.3% to 8.8%.
AREA_TOL = 0.02

RECORD_TYPE = "area"
#: Its own collection, like set health: an area row is no plan record, so
#: search never ranks it and the eval's record baseline does not move.
COLLECTION = "plan_areas"
#: 1 (2026-10-26): first version.
AREA_VERSION = 1

AGREES, DISAGREES, NO_PRINTED, REFUSED = "agrees", "disagrees", "no_printed", "refused"
NO_INK = "no ink bounds the region"
NO_DRAWING = "its walls belong to no titled drawing"
APARTMENT, ROOM = "apartment", "room"

_NUM = re.compile(r"^\d[\d,]*(?:\.\d+)?$")
#: A room's name: purely alphabetic words (no "FT.", no "NET:").
_NAME_WORD = re.compile(r"^[A-Z][A-Z/&\-]*$")


# ── what the sheet prints ──────────────────────────────────────────────────

@dataclass
class PrintedArea:
    kind: str                                   # "net" | "gross" | "room"
    value: float                                # square feet
    text: str                                   # as printed: "NET: 482 SQ. FT."
    box: Tuple[float, float, float, float]      # the number's box
    name: str = ""                              # a room's name
    unread: str = ""                            # why a name printed above the figure could not be read whole
    left: str = ""                              # "" | LEFT_*: a figure that is no room of its own
    why: str = ""                               # ... and the reason, said to the reader
    near: Sequence[str] = ()                    # names printed round an unread figure (lib.plan_enclosed_names)

    @property
    def at(self) -> Tuple[float, float]:
        return ((self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2)


# ── a figure that is no room of its own ────────────────────────────────────
#
# An occupancy box prints "RECREATION ROOM:" over "300 SF /50 = 6.0" and "APT #1:" over "700 SF /200 = 3.5": the
# room is on the plan already, and an apartment is the sum of its rooms. Such a figure is never added; it is
# handed back with its reason, so nothing leaves the count without being said.

#: why a figure is no room of its own
LEFT_CALC, LEFT_WHOLE, LEFT_LIMIT, LEFT_TWICE = "calculation", "whole", "limit", "twice"

_OPERATOR = r"(?:[/\u00f7xX\u00d7*=+<>\u2264\u2265]=?)"
#: what follows the figure, its words joined by spaces: an operator, then a number
_CALC_AFTER = re.compile(r"^(" + _OPERATOR + r")\s*\(?\s*(\d[\d,]*(?:\.\d+)?|\.\d+)(?![\dA-Za-z])\s*(.*)$")
_CALC_AFTER_SF = re.compile(r"^" + _OPERATOR + r"\s*\(?\s*\d[\d,]*(?:\.\d+)?\s*(?:S\.?F|SQ\.?\s*F)", re.I)
#: "120 SF / 11.1 SM": the same area in metric, not a division
_METRIC = re.compile(r"^(?:SM|S\.M\.?|SQM|SQ\.?\s*M|M2|M\u00b2)(?![A-Za-z])", re.I)
#: "<200'": a length printed beside the figure, not a number it is compared with
_LENGTH = re.compile(r"^\s*(?:['\u2019\"\u201d\u2033\u2032]|-\s*\d)")
#: "50 x" before the figure (never "=": "10' x 12' = 120 SF" is the room's own area)
_CALC_BEFORE = re.compile(r"\d[\d,.]*['\"\u2019\u201d%)]*\s*[xX\u00d7*]$")
#: "1064SF X 9.5% =" before the figure: a share of another area
_SHARE_BEFORE = re.compile(r"(?:\d\s*%|\d\s*S\.?F\.?\s*[xX\u00d7*]\s*[\d.]+)\s*=$", re.I)
_LIMIT_AFTER = re.compile(r"^(?:MAX|MAXIMUM|MIN|MINIMUM|PER|REQ'?D|REQUIRED|ALLOWED|PERMITTED)(?![A-Za-z])", re.I)


def _printed_once(words: Sequence[tuple]) -> List[tuple]:
    """The words, one printed twice at one place (a drawing's way to make it bold) kept once."""
    out: List[tuple] = []
    at: Dict[str, List[tuple]] = {}
    for b in words:
        t = 0.25 * max(min(b[4] - b[2], b[3] - b[1]), 0.0)
        if any(all(abs(p - q) <= t for p, q in zip(o[1:5], b[1:5])) for o in at.get(b[0], ())):
            continue
        at.setdefault(b[0], []).append(b)
        out.append(b)
    return out


def _beside(ltr: Sequence[tuple], b: tuple, h: float, step: int, n: int = 4) -> List[str]:
    """The next `n` words of b's own line after it (step 1) or before it (-1), while a word space apart."""
    cy = (b[2] + b[4]) / 2
    line = [c for c in ltr if c is not b and abs((c[2] + c[4]) / 2 - cy) <= 0.4 * h and c[0].strip()]
    out: List[str] = []
    edge = b
    while len(out) < n:
        near = [c for c in line if 0 <= (c[1] - edge[3] if step > 0 else edge[1] - c[3]) <= 1.2 * h]
        if not near:
            break
        edge = min(near, key=lambda c: c[1]) if step > 0 else max(near, key=lambda c: c[3])
        line.remove(edge)
        out.append(edge[0])
    return out if step > 0 else out[::-1]


def _reads_on(ltr: Sequence[tuple], last: tuple, h: float) -> bool:
    """A word follows the unit on its line: "SEE NOTE FOR 70 SF OF GLASS" is a sentence, not a room's name and figure."""
    after = _beside(ltr, last, h, 1, 1)
    return bool(after and re.match(r"^[A-Za-z]{2}", after[0]) and not _LIMIT_AFTER.match(after[0]))


def _is_calculation(after: str) -> bool:
    if _CALC_AFTER_SF.match(after):
        return True
    m = _CALC_AFTER.match(after)
    if not m:
        return False
    op, rest = m.group(1), m.group(3)
    if op[0] == "/" and _METRIC.match(rest):
        return False
    return op[0] in "xX\u00d7*" or not _LENGTH.match(rest)


def _in_a_calculation(ltr: Sequence[tuple], b: tuple, last: tuple, h: float) -> Tuple[str, str]:
    """(LEFT_CALC | LEFT_LIMIT | "", the words that say so) for the figure `b` whose unit ends with word `last`."""
    after = " ".join(_beside(ltr, last, h, 1))
    if _is_calculation(after):
        return LEFT_CALC, after
    if _LIMIT_AFTER.match(after):
        return LEFT_LIMIT, after
    before = " ".join(_beside(ltr, b, h, -1))
    if _CALC_BEFORE.search(before) or _SHARE_BEFORE.search(before):
        return LEFT_CALC, before
    # the division printed on the line under the figure: a line that STARTS with it
    under = [c for c in ltr if last[4] - 0.2 * h <= c[2] <= last[4] + 0.9 * h and c[3] > b[1] - h and c[1] < last[3]
             and c[0][:1] in ("/", "\u00f7", "=")]
    for c in under:
        if not _beside(ltr, c, h, -1, 1) and _is_calculation(" ".join([c[0]] + _beside(ltr, c, h, 1))):
            return LEFT_CALC, " ".join([c[0]] + _beside(ltr, c, h, 1))
    return "", ""


#: words that name a whole apartment, floor or building
_WHOLE_WORDS = frozenset("""APT APTS APARTMENT APARTMENTS UNIT UNITS DWELLING DWELLINGS DU FLOOR FLOORS FL FLR STORY STORIES
LEVEL BUILDING BLDG PENTHOUSE PH CELLAR BASEMENT TOTAL SUBTOTAL""".split())
#: ... and the words that may stand beside them without making it a room
_WHOLE_BESIDE = frozenset("""THE ENTIRE WHOLE GRAND AREA GROSS NET UPPER LOWER TYP TYPICAL PROPOSED PROP EXISTING NEW DUPLEX SIMPLEX
TRIPLEX TYPE LAYOUT RESIDENTIAL COMMERCIAL OF AND & - / FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH""".split())
_COUNTS = frozenset("ONE TWO THREE FOUR FIVE SIX".split())
_AN_ID = re.compile(r"^#?\d{0,3}-?[A-Z]?\d{0,2}$|^\d{1,2}(?:ST|ND|RD|TH)$")


def is_a_whole(name: str) -> bool:
    """The name is of a whole apartment, floor or building ("APT #1:", "2 BEDROOM UNIT", "2ND FLOOR", "PENTHOUSE"),
    not of a room: EVERY word of it is one of the closed lists. One other word ("APT 2B BEDROOM", "UNIT STORAGE",
    "CELLAR STAIR", "STUDIO APT") and it is a room's name."""
    ws = [w.strip(".,:;()") for w in str(name or "").upper().split()]
    ws = [w for w in ws if w]
    said = False
    for i, w in enumerate(ws):
        if w in _WHOLE_WORDS:
            said = True
        elif w.rstrip("S") in ("BEDROOM", "BR", "BED"):
            # a COUNT of bedrooms ("2 BEDROOM"), never an apartment's number before the room ("APT 2 BEDROOM")
            n = ws[i - 1] if i else ""
            if not (re.fullmatch(r"\d", n) or n in _COUNTS) or (i > 1 and ws[i - 2] in _WHOLE_WORDS):
                return False
            said = True
        elif w not in _WHOLE_BESIDE and w not in _COUNTS and not _AN_ID.match(w):
            return False
    return said


def _why_left(left: str, name: str, value: float, said: str) -> str:
    fig = f"{value:g} SF"
    if left == LEFT_CALC:
        return f"{fig} is a number in a calculation (\"{fig} {said}\"), not a room's own label"
    if left == LEFT_LIMIT and not said:
        return f"{fig} is printed under \"{name}\", so much per something, not a room's area"
    if left == LEFT_LIMIT:
        return f"{fig} is a limit the drawing sets (\"{fig} {said}\"), not a room's area"
    return f"{fig} is printed for {name.rstrip(':')}, a whole apartment, floor or building, not for one room"


def _is_sq_ft(words: Sequence[tuple]) -> int:
    """How many of `words` (left to right) spell SQ. FT. / SF (0 if they do
    not). SQ. IN. is not an area of floor."""
    if not words:
        return 0
    w0 = words[0][0].upper()
    if w0 in ("SF", "SF.", "S.F.", "SQFT", "SQFT.", "SQ.FT."):
        return 1
    if w0 in ("SQ.", "SQ") and len(words) > 1 and words[1][0].upper() in ("FT.", "FT"):
        return 2
    return 0


def _keep(out: List[PrintedArea], left: Optional[List[PrintedArea]], p: PrintedArea, ltr, b, last, h) -> None:
    """Put one named figure with the rooms, or with what is left out and why."""
    kind, said = _in_a_calculation(ltr, b, last, h)
    if not kind and p.name and is_a_whole(p.name):
        kind = LEFT_WHOLE
    elif not kind and "PER" in p.name.split():
        kind, said = LEFT_LIMIT, ""                                # "SF. PER BIKE" over "14 SF": a rate
    if not kind:
        out.append(p)
    elif left is not None and (p.name or p.unread):
        p.left, p.why = kind, _why_left(kind, p.name, p.value, said)
        left.append(p)


def printed_areas(word_boxes: Sequence[tuple], left: Optional[List[PrintedArea]] = None) -> List[PrintedArea]:
    """Every area printed on the plan: "<n> SQ. FT." after "NET:" or
    "GROSS:" on its own line, or with nothing before it on its line (a room
    label: its name is the line above). A figure inside a sentence ("STAIR
    AREAS: 71 SQ. FT. AND 71 SQ. FT.") is a note, not a label, and is not
    read. `word_boxes` are plan_page.PlanPage.directed_word_boxes.

    A figure inside a calculation ("300 SF /50 = 6.0"), a limit ("3 SF MAX.")
    and the area of a whole apartment or floor ("APT #1: 700 SF") are no room:
    they are not returned, and go to `left` with the reason. A figure whose name stands UNDER it is given that name
    (names_under)."""
    word_boxes = out_of_brackets(word_boxes)
    ltr = _printed_once([b for b in word_boxes if b[5] == "ltr"])
    out: List[PrintedArea] = []
    under = names_under(ltr)
    for b in ltr:
        if not _NUM.match(b[0]):
            continue
        h = b[4] - b[2]
        if h <= 0:
            continue
        cy = (b[2] + b[4]) / 2
        same = [c for c in ltr if abs((c[2] + c[4]) / 2 - cy) <= 0.4 * h]
        right = sorted([c for c in same if 0 <= c[1] - b[3] <= 1.2 * h], key=lambda c: c[1])
        nxt = [right[0]] if right else []
        if right:
            nxt += sorted([c for c in same if 0 <= c[1] - right[0][3] <= 1.2 * h], key=lambda c: c[1])[:1]
        n_unit = _is_sq_ft(nxt)
        if not n_unit:
            continue
        # The word before it: "NET:" / "GROSS:" sit a tab stop away (1.7
        # heights on Boyland); a word of a sentence one space away (0.3).
        ahead = [c for c in same if 0 <= b[1] - c[3] <= 3.5 * h]
        prev = max(ahead, key=lambda c: c[3]) if ahead else None
        p = prev[0].upper() if prev else ""
        if p not in ("NET:", "GROSS:") and prev is not None and b[1] - prev[3] > 1.2 * h:
            prev, p = None, ""                    # another label on the same baseline
        elif prev is not None and _a_tag_beside(same, prev, h):
            prev, p = None, ""                    # a partition's tag ("P1E") beside the label is no word of a sentence
        unit_txt = " ".join(c[0] for c in nxt[:n_unit])
        if p == "NET:":
            out.append(PrintedArea("net", float(b[0].replace(",", "")),
                                   f"{prev[0]} {b[0]} {unit_txt}", tuple(b[1:5])))
        elif p == "GROSS:":
            out.append(PrintedArea("gross", float(b[0].replace(",", "")),
                                   f"{prev[0]} {b[0]} {unit_txt}", tuple(b[1:5])))
        elif prev is None:
            name = under[b] if b in under else _name_above(ltr, b, h)
            unread = ""
            if isinstance(name, tuple):
                name, unread = "", name[1]
            text = (f"{name} " if name else "") + f"{b[0]} {unit_txt}"
            _keep(out, left, PrintedArea("room", float(b[0].replace(",", "")), text,
                                         tuple(b[1:5]), name=name, unread=unread), ltr, b, nxt[n_unit - 1], h)
        else:
            # "LIVING AREA 236 SQ. FT.": the room's name is the alphabetic
            # words just before the figure ON ITS OWN LINE (a drawing that
            # prints name and figure on one line). Nothing else may touch the
            # run: a word with a colon or digit ("STAIR AREAS: 71 SQ. FT.")
            # makes it a sentence, which is a note and is not read.
            run = _name_run(ltr, b, h)
            if run and not _reads_on(ltr, nxt[n_unit - 1], h):
                name = " ".join(c[0].upper() for c in run)
                text = f"{name} {b[0]} {unit_txt}"
                _keep(out, left, PrintedArea("room", float(b[0].replace(",", "")), text,
                                             tuple(b[1:5]), name=name), ltr, b, nxt[n_unit - 1], h)
    return out


#: Words that make a "name" a table's heading or a unit, not a room: the
#: window/door tables print "SF 134", "TOTAL WINDOW 102".
_NOT_A_ROOM = frozenset("SF SQ FT SQFT TOTAL WINDOW WINDOWS DOOR DOORS GLAZING AREA AREAS NET GROSS "
                        "LOT COVERAGE ZONING ZONE ALLOWED PROPOSED REQUIRED PROVIDED".split())


def _is_said(p: PrintedArea) -> bool:
    """A figure left out of the rooms is listed, except a cell of a table: its "name" is the cell above it ("81 SF")."""
    return p.left == LEFT_LIMIT or not {w.strip(".,:") for w in p.name.split()} & {"SF", "SQ", "FT", "SQFT"}


def _no_rooms_name(name: str) -> bool:
    """The name holds a word of a table's heading or a unit ("SF. PER BIKE", "FLOOR AREA"). "RECREATION AREA" and
    "LIVING AREA" are the exception: a room or a space of the closed lists and AREA, with no other such word and no colon (a colon is a box's line)."""
    ws = {w.strip(".,:") for w in name.split()}
    bad = ws & _NOT_A_ROOM
    if bad == {"AREA"} and ws & (_SPACE_WORDS | _ROOM_WORDS) and not name.rstrip().endswith(":") and name.split()[-1] == "AREA":
        return False
    return bool(bad)


def _is_a_space(name: str) -> bool:
    """"INDOOR RECREATION AREA": a space of the closed list and AREA. The same words are the same space whether its figure is
    printed "1061SF" or "1061 SF"."""
    ws = [w.strip(".,()") for w in name.upper().split()]
    return bool(ws) and ws[-1] == "AREA" and bool(set(ws) & _SPACE_WORDS) and not set(ws) & _NOT_ROOM_WORDS


def table_for_floors(table: Sequence[TableRow], sheet_levels: Sequence[str],
                     set_levels: Sequence[str]) -> Tuple[List[TableRow], List[Dict[str, Any]]]:
    """(the table rows that are this plan's, the lines left out).

    A Light & Air table can end with a line headed for apartments of ANOTHER
    floor of the set: Baily's A-104 table ends with "APT 5K,6K.7K  BEDROOM #2
    214 SF", the line for floors 5 to 7 (the printed "6K.7K" is the drawing's
    own typo), which A-105's own table prints again. Read as A-104's it made
    three rows from one printed line and refused the real 4K row (two table
    lines against one plan label).

    An apartment id's leading number is its floor ("4K" is on floor 4). A unit
    is left out ONLY when this plan's title names numbered floors, the unit's
    floor is none of them, and the unit's floor is one that ANOTHER plan of the
    set names (`set_levels`): a unit whose number is no floor of the set
    ("A1", "12B") stays. A row with units left in keeps them."""
    mine = {str(l) for l in sheet_levels if str(l).isdigit()}
    theirs = {str(l) for l in set_levels if str(l).isdigit()} - mine
    if not mine or not theirs:
        return list(table), []
    kept: List[TableRow] = []
    left: List[Dict[str, Any]] = []
    for t in table:
        units = list(t.units) or ([t.unit] if t.unit else [])
        gone = [u for u in units if re.match(r"\d+", u) and re.match(r"\d+", u).group(0) in theirs]
        if not gone:
            kept.append(t)
            continue
        left.append({"units": gone, "text": t.text, "name": t.name, "value": t.value,
                     "floors": sorted({re.match(r"\d+", u).group(0) for u in gone}, key=int)})
        rest = tuple(u for u in units if u not in gone)
        if rest:
            kept.append(TableRow(rest[0] if len(rest) == 1 else None, t.name, t.value, t.text,
                                 t.box, rest))
    return kept, left


#: floor_areas' reason for a printed room figure that sits in no closed room
SITS_ON_NO_CLOSED_ROOM = "the figure sits on no closed room"

#: what a plan is told when NOT ONE printed figure sat in a closed room
NO_ROOM_CLOSES_WHY = ("the walls on this plan do not close into rooms the program can measure, "
                      "so no room area was measured")


def no_room_closed(results: Sequence[Dict[str, Any]]) -> bool:
    """True when a floor's area check found NOT ONE printed figure inside a
    closed room: every row is a room row refused for sitting on no closed
    room. Measured on Baily (A-102, a plan with no wall layer): once its
    legend was read the room map was built, but its walls enclosed nothing
    around a label - 105 rows, every one "sits on no closed room", half of
    them cells of the Light & Air table named "97 SF" - and the stated rows
    (plan label and table agreeing) were lost. Such a floor is read as the
    drawing STATES its areas, with this reason."""
    results = [r for r in results if not r.get("left_out") and r.get("name") not in (NO_NAME, NOT_WHOLE)]
    return bool(results) and all(
        r.get("scope") == ROOM and r.get("computed") is None
        and r.get("why") == SITS_ON_NO_CLOSED_ROOM for r in results)


def stated_only(page, why: str, word_boxes: Optional[Sequence[tuple]] = None, *,
                sheet_levels: Sequence[str] = (), set_levels: Sequence[str] = (),
                left_out: Optional[List[Dict[str, Any]]] = None,
                figures: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """The room areas a plan PRINTS, when no room map could be built for it.
    The drawing states the figure; nothing here measures it, so every row is
    refused ("not checked") with `why` and carries no computed area. Only a
    label that names a room is stated: a heading or unit word ("SF 134",
    "TOTAL WINDOW 102") is a table's cell.

    EVERY SQUARE-FOOT FIGURE OF THE SHEET ENDS ONCE: a counted room's, a table's cell, or a row that says why it is not
    counted (rest_of_the_figures). `figures`, when given, is filled with {"box", "value", "end"} for each, "end" one of
    "room", "table", "not a room", "no name".

    `sheet_levels` / `set_levels` / `left_out`: table_for_floors."""
    boxes = out_of_brackets(page.directed_word_boxes if word_boxes is None else word_boxes)
    from lib import plan_closets as _closets, plan_room_names as _names
    out = []
    table = cells = light_air_rows(boxes)
    for t in cells:
        t.name = _closets.one_name(t.name)
    if sheet_levels and set_levels:
        # a line left out is still a TABLE's cell (never a plan label below)
        table, left = table_for_floors(cells, sheet_levels, set_levels)
        if left_out is not None:
            left_out += left
    def in_table(p):
        x, y = p.at
        return any(t.box[0] <= x <= t.box[2] and t.box[1] <= y <= t.box[3] for t in cells)
    left_ps: List[PrintedArea] = []
    named: List[PrintedArea] = []
    unread: List[PrintedArea] = []
    for p in printed_areas(boxes, left_ps):
        if in_table(p) or p.kind != "room":
            continue                    # a row of the Light & Air table: read as one, below
        if p.unread:
            unread.append(p)
        elif p.name and not _no_rooms_name(p.name):
            named.append(p)
    spaced = {id(p) for p in named}
    at = {(round(p.box[0]), round(p.box[1])) for p in named + left_ps}
    attached = [p for p in printed_room_labels(boxes, left_ps) if (round(p.box[0]), round(p.box[1])) not in at]
    rooms, again = once_each(named + attached, boxes)
    for p in rooms:
        p.name = _closets.one_name(p.name)
    left_ps = [p for p in left_ps if not in_table(p) and _is_said(p)] + again
    unread += [p for p in rooms if p.unread]
    rooms = [p for p in rooms if not p.unread]
    rest, cell_boxes = rest_of_the_figures(boxes, [p.box for p in rooms + left_ps + unread], cells)
    left_ps += [p for p in rest if p.left]
    unread += [p for p in rest if not p.left]
    from lib import plan_enclosed_names as _round
    unread, spaces = _round.settle(page, boxes, unread)
    left_ps = left_ps + spaces
    rooms, unread, left_ps = _names.settle(rooms, unread, left_ps)
    rooms, unread, whose = _closets.settle(page, rooms, unread, {t.name for t in table})
    out += [unread_row(p, why) for p in unread]
    if figures is not None:
        figures += [{"box": b, "value": v, "end": end} for end, its in (
            ("room", [(p.box, p.value) for p in rooms]), ("not a room", [(p.box, p.value) for p in left_ps]),
            ("no name", [(p.box, p.value) for p in unread]), ("table", [(b, None) for b in cell_boxes])) for b, v in its]
    # a label whose NAME the Light & Air table lists is paired with its rows (stated_rooms), so one room the plan
    # labels 81.06 SF and the table lists at 81 SF is one room
    listed = {t.name for t in table}
    paired = []
    for p in rooms:
        if id(p) in spaced and p.name not in listed:
            out.append({"scope": ROOM, "unit": None, "name": p.name, "printed": p.value,
                        "printed_text": p.text, "printed_box": [round(v, 1) for v in p.box],
                        "gross_printed": None, "gross_text": "", "computed": None,
                        "viewport": None, "why": why, "status": REFUSED, "diff_pct": None})
        else:
            paired.append(p)
    out += stated_rooms(boxes, why, table=table, labels=paired)
    for r in out if whose else ():
        if tuple(r["printed_box"]) in whose and r["name"].startswith("CLOSET OF "):
            r["why"] = f"{r['why']}; {whose[tuple(r['printed_box'])]}"
    return out + [left_row(p) for p in left_ps] + _closets.without_area(page, boxes, cells)


# ── the figures a plan prints as "126SF" and the Light & Air table ─────────
#
# MEASURED ON BAILY (852 E 176th), AR.pdf p14-19, 2026-12-16 (out/areas_baily/
# measure.txt). Two shapes the readers above never saw, both architect's
# statements and neither measured:
#   a plan label   "BEDROOM #1" over "126SF" - the figure is ONE word, the
#                  name has a "#1" in it;
#   the table      "LIGHT & AIR CALCULATIONS": "APT 2B" heading, then one row
#                  per room "BEDROOM #1 | 126 SF | 12.57 SF | ..." - the room's
#                  area is the first figure after its name.
# A layerless set has no room map, so a label cannot be placed in an
# apartment; the table can name one (its heading). So a label is never
# given an apartment: the table's row is, and the label is counted against it.

_ATTACHED_SF = re.compile(r"^(\d[\d,]*)SF\.?$", re.I)
#: a word of a room's name: "BEDROOM", "RM", "#1", "/"
_LABEL_WORD = re.compile(r"^(?:[A-Z][A-Z.\-]+|#\d{1,2}|[/&])$")
_APT_ID = re.compile(r"^[0-9]{0,2}[A-Z]{1,2}$|^[0-9]{1,3}$")
#: words that sit in a name's line and are no part of the name
_NOT_NAME_WORD = frozenset({"APT", "APARTMENT", "UNIT", "TYP", "TYP.", "SIM", "SIM.", "SQ", "FT", "SF", "AND", "OF"})
#: A name is a room's only when one of its words is a room word. MEASURED:
#: Legion's "OCCUPANCY LOAD FACTOR: 300SF x PERSON" box prints a figure in
#: the same shape under a name that is no room - 17 false areas on one sheet
#: before this. A name with none of these words is not read (never stated).
_ROOM_WORDS = frozenset("""ROOM RM BEDROOM BATHROOM BATH KITCHEN KITCHENETTE LIVING LIVINGROOM DINING STUDIO
OFFICE CORRIDOR HALL HALLWAY LOBBY VESTIBULE FOYER STAIR STAIRS STAIRWAY ELEVATOR ELEV LANDING CLOSET STORAGE
LAUNDRY MECH MECHANICAL UTILITY REFUSE TRASH COMPACTOR BICYCLE BIKE PACKAGE MAILROOM SUPER GYM LOUNGE DEN
PANTRY TOILET RESTROOM WC LIBRARY TERRACE BALCONY PORCH ENTRY ENTRANCE GARAGE""".split())
#: words of a space's name that are not in _ROOM_WORDS (they decide no reading of the "126SF" labels, whose list stays):
#: what _own_line may take for a room's name, and which "... AREA" is a space of its own
_SPACE_WORDS = frozenset("""RECREATION SITTING WAITING PLAY SEATING DINING SLEEPING RECEPTION WORK MEETING EXERCISE FITNESS
AMENITY COMMUNITY LAUNDRY STORAGE LOUNGE""".split())
_NAME_ROOM_WORDS = _ROOM_WORDS | _SPACE_WORDS | frozenset("DINETTE RETAIL FAMILY SPRINKLER METER BOILER PUMP".split())
_NOT_ROOM_WORDS = frozenset("OCCUPANCY OCCUPANT LOAD FACTOR PERSON TABLE TOTAL ALLOWED REQUIRED PROVIDED".split())


def _is_room_name(name: str) -> bool:
    words = {w.strip(".()") for w in re.split(r"[\s/&\-]+", name.upper())}          # "KITCHEN/LIVING" names two rooms' words
    return bool(words & _ROOM_WORDS) and not (words & _NOT_ROOM_WORDS)


@dataclass
class TableRow:
    unit: Optional[str]         # "2B", from the "APT 2B" heading above the row
    name: str                   # "BEDROOM #1"
    value: float                # square feet
    text: str                   # as printed: "BEDROOM #1 126 SF"
    box: Tuple[float, float, float, float]      # the row's name .. figure
    units: Tuple[str, ...] = ()  # every apartment the heading names ("APT 5A,6A,7A")


def _heading_ids(word: str) -> List[str]:
    """The apartments an "APT ..." heading names: "2B" -> [2B]; "5A,6A,7A" ->
    [5A, 6A, 7A] (a typical floor's table; the set prints "5K,6K.7K" once).
    [] when the word is not a list of apartment ids."""
    parts = [x.lstrip("#") for x in re.split(r"[,.;/&]", word.upper()) if x.lstrip("#")]
    return parts if parts and all(_APT_ID.match(x) for x in parts) else []


def _lines(boxes: Sequence[tuple], h_tol: float = 0.4) -> List[List[tuple]]:
    """Left-to-right words grouped into lines (a word joins the line whose
    centre is within h_tol of its height), top to bottom."""
    out: List[List[Any]] = []
    for b in sorted((c for c in boxes if c[5] == "ltr"), key=lambda c: (c[2] + c[4]) / 2):
        cy, hh = (b[2] + b[4]) / 2, b[4] - b[2]
        for L in out:
            if abs(L[0] - cy) <= h_tol * max(hh, 1e-6):
                L[1].append(b)
                break
        else:
            out.append([cy, [b]])
    return [sorted(L[1], key=lambda c: c[1]) for L in out]


def _label_name(ltr: Sequence[tuple], b: tuple, h: float):
    """The room name over an attached "126SF" label: the run of name words on
    the nearest line above, centred over the figure. "" when there is none
    (a figure inside a sentence or a table cell has no such line)."""
    cx = (b[1] + b[3]) / 2
    cands = [c for c in ltr if b[2] - 1.8 * h <= c[4] <= b[2] + 0.2 * h
             and c[3] > b[1] - 6 * h and c[1] < b[3] + 6 * h and c is not b]
    if not cands:
        return ""
    yb = max(c[4] for c in cands)
    line = sorted([c for c in cands if abs(c[4] - yb) < 0.5 * h], key=lambda c: c[1])
    # the word the figure sits under, then outward while a space apart
    anchor = [c for c in line if c[1] - 0.5 * h <= cx <= c[3] + 0.5 * h and _LABEL_WORD.match(c[0].upper())]
    if not anchor:
        return ""
    line = _own_line(line, h) or line
    anchor = [c for c in line if c in anchor]
    if not anchor:
        return ""
    i = line.index(anchor[0])
    lo = hi = i
    while lo > 0 and line[lo][1] - line[lo - 1][3] <= 0.8 * h and _LABEL_WORD.match(line[lo - 1][0].upper()):
        lo -= 1
    while hi + 1 < len(line) and line[hi + 1][1] - line[hi][3] <= 0.8 * h and _LABEL_WORD.match(line[hi + 1][0].upper()):
        hi += 1
    run = line[lo:hi + 1]
    words = [c[0].upper() for c in run]
    if not all(_LABEL_WORD.match(w) for w in words) or set(words) & _NOT_NAME_WORD:
        return ""
    if not any(re.match(r"^[A-Z]{2,}", w) for w in words):
        return ""
    # THE SAME RULE AS _name_above: a printed dimension joined to the name's line
    # means the label is not told apart from the drawing round it - refused by
    # name, never stored under a name cut short
    near = [c for c in ltr if abs(c[4] - yb) < 0.5 * h and c not in run and c is not b
            and (0 <= c[1] - run[-1][3] <= h or 0 <= run[0][1] - c[3] <= h
                 or (c[1] < run[-1][3] and c[3] > run[0][1]))]
    if any(_DIM_WORD.match(c[0]) and not _stands_apart(c, run, h) for c in near):
        return ("", "the label above the figure runs into a printed dimension, so its name is not read whole")
    return " ".join(words)


def printed_room_labels(word_boxes: Sequence[tuple], left: Optional[List[PrintedArea]] = None) -> List[PrintedArea]:
    """The room labels a plan prints with the figure as ONE word: "BEDROOM #1"
    over "126SF". Nothing else: a figure with a word before it on its own
    line is a note, and a name must stand on the line above, centred. A figure
    in a calculation or a limit goes to `left`, as in printed_areas; so does a name under the figure (names_under)."""
    word_boxes = out_of_brackets(word_boxes)
    ltr = _printed_once([b for b in word_boxes if b[5] == "ltr"])
    out: List[PrintedArea] = []
    under = names_under(ltr)
    for b in ltr:
        m = _ATTACHED_SF.match(b[0])
        h = b[4] - b[2]
        if not m or h <= 0:
            continue
        cy = (b[2] + b[4]) / 2
        if any(abs((c[2] + c[4]) / 2 - cy) <= 0.4 * h and 0 <= b[1] - c[3] <= 1.2 * h
               and _LABEL_WORD.match(c[0].upper()) for c in ltr if c is not b):
            continue                                   # a word of a sentence right before it
            # (a tag beside the label - "P2", "S 36" - is no word of a sentence)
        name = under[b] if b in under else _label_name(ltr, b, h)
        if isinstance(name, tuple):
            _keep(out, left, PrintedArea("room", float(m.group(1).replace(",", "")), f"{m.group(1)} SF",
                                         tuple(b[1:5]), name="", unread=name[1]), ltr, b, b, h)
            continue
        if not name or _no_rooms_name(name) or not (_is_room_name(name) or _is_a_space(name)):
            continue
        _keep(out, left, PrintedArea("room", float(m.group(1).replace(",", "")),
                                     f"{name} {m.group(1)} SF", tuple(b[1:5]), name=name), ltr, b, b, h)
    return out


# ── one room printed more than once ────────────────────────────────────────

def _printed_figure(text: str) -> str:
    """The last figure of a printed text: "BEDROOM #1 81.06 SF" -> "81.06"."""
    got = re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")
    return got[-1].replace(",", "") if got else ""


def same_figure(a: str, b: str) -> bool:
    """Two printed texts give one area: the same number, or the finer one rounded (either way at a half) to the
    other's decimals. "81.06 SF" in the room is "81 SF" in the table; 81.6 is not."""
    fa, fb = _printed_figure(a), _printed_figure(b)
    if not fa or not fb:
        return False
    da, db = len(fa.partition(".")[2]), len(fb.partition(".")[2])
    return abs(float(fa) - float(fb)) <= (1e-9 if da == db else 0.5 * 10 ** -min(da, db) + 1e-9)


def _plain_name(name: str) -> str:
    from lib.plan_closets import one_name
    return " ".join(w for w in (w.strip(".,:") for w in one_name(name.upper()).split()) if w)


#: this many "NAME  120 SF" lines stacked at one left edge are a list, not labels standing in their rooms
LIST_LINES = 3


def _box_lines(ps: Sequence[PrintedArea], ltr: Sequence[tuple]) -> List[bool]:
    """Per label, whether it is a line of a box or a list rather than a label in a room: its name ends with a colon
    ("RECREATION ROOM:"), or it is one of LIST_LINES name-and-figure lines stacked at one left edge."""
    edge: List[Optional[Tuple[float, float, float]]] = []
    for p in ps:
        h = max(p.box[3] - p.box[1], 1.0)
        cy = (p.box[1] + p.box[3]) / 2
        first = p.name.split()[0] if p.name else ""
        mine = [c for c in ltr if c[0].upper() == first and abs((c[2] + c[4]) / 2 - cy) <= 0.4 * h
                and 0 < p.box[0] - c[1] <= (len(p.name) + 4) * h]
        edge.append((max(mine, key=lambda c: c[1])[1], cy, h) if mine else None)
    out = []
    for i, p in enumerate(ps):
        listed = p.name.rstrip().endswith(":")
        if not listed and edge[i]:
            x, _y, h = edge[i]
            ys = sorted(e[1] for e in edge if e and abs(e[0] - x) <= 0.5 * h)
            k = ys.index(edge[i][1])
            lo = hi = k
            while lo > 0 and ys[lo] - ys[lo - 1] <= 2.5 * h:
                lo -= 1
            while hi < len(ys) - 1 and ys[hi + 1] - ys[hi] <= 2.5 * h:
                hi += 1
            listed = hi - lo + 1 >= LIST_LINES
        out.append(listed)
    return out


#: a drawing titled with one of these shows a part of a floor, not the floor again
_PART_OF_A_FLOOR = frozenset("EAST WEST NORTH SOUTH PART PARTIAL WING SIDE HALF".split())


def _drawing_of(p: PrintedArea, notes) -> Optional[int]:
    """Which titled drawing of the sheet a label stands in: the nearest title BELOW it, across at half weight."""
    x, y = p.at
    below = [(n.bbox[1] - y + 0.5 * abs((n.bbox[0] + n.bbox[2]) / 2 - x), i) for i, n in enumerate(notes) if n.bbox[1] > y]
    return min(below)[1] if below else None


def once_each(ps: Sequence[PrintedArea], word_boxes: Sequence[tuple]) -> Tuple[List[PrintedArea], List[PrintedArea]]:
    """(the rooms, each once; the labels left out as one of those rooms printed again, each with its reason).

    TWO WAYS A SHEET PRINTS ONE ROOM TWICE, each asked of the sheet itself:
      a box or a list ("RECREATION ROOM: 300 SF") repeats a label standing in the plan: same name, same figure;
      a floor is drawn again (a parking layout beside the 1st floor plan): same name, same figure, in another titled
      drawing that is not titled for another floor, most of whose rooms the fuller drawing prints too. Two parts of
      one floor ("EAST", "WEST", or a drawing whose rooms are mostly its own) are both counted.
    Two rooms of one name and one figure in ONE drawing are two rooms. A box line no label repeats is counted: it is
    the only place its room is printed. A box line whose name one label carries with ANOTHER figure leaves both out."""
    from lib.plan_scale import find_scale_notes
    from lib.plan_sheet_roles import title_levels
    ps = list(ps)
    named = [i for i, p in enumerate(ps) if p.name and not p.unread]
    gone: Dict[int, str] = {}
    listed = dict(zip(named, _box_lines([ps[i] for i in named], [b for b in word_boxes if b[5] == "ltr"])))
    free = [i for i in named if not listed[i]]
    drawn: Dict[str, List[int]] = {}
    for i in free:
        drawn.setdefault(_plain_name(ps[i].name), []).append(i)
    boxed: Dict[str, List[int]] = {}
    for i in named:
        if listed[i]:
            boxed.setdefault(_plain_name(ps[i].name), []).append(i)
    for name, its in boxed.items():
        labels = list(drawn.get(name, ()))
        rest = []
        for i in its:
            j = next((j for j in labels if same_figure(ps[i].text, ps[j].text)), None)
            if j is None:
                rest.append(i)
                continue
            labels.remove(j)
            gone[i] = (f"{ps[i].value:g} SF for {name} is printed again in a box or a list; the room is counted once, "
                       "from its label on the plan")
        for i in rest if drawn.get(name) else ():
            gone[i] = (f"a box or a list on the sheet gives {ps[i].value:g} SF for {name}, but the plan's own label"
                       f"{'s say' if len(drawn[name]) > 1 else ' says'} "
                       f"{', '.join(f'{v:g}' for v in sorted({ps[j].value for j in drawn[name]}))} SF")
            if len(its) == len(drawn[name]) == 1:
                gone[labels[0]] = f"the plan's label says {ps[labels[0]].value:g} SF for {name}, but a box or a list on the sheet gives {ps[i].value:g} SF"
    notes = [n for n in find_scale_notes(list(word_boxes))]
    if len(notes) > 1:
        levels = [frozenset(title_levels(n.title or "")) for n in notes]
        at = {i: _drawing_of(ps[i], notes) for i in free if i not in gone}
        size = Counter(d for d in at.values() if d is not None)
        known = {levels[d] for d in size if levels[d]}
        again: Dict[Tuple[int, int], List[int]] = {}
        for name, its in drawn.items():
            used: set = set()
            for i in its:
                for j in its:
                    a, b = at.get(i), at.get(j)                     # b's label j prints a's room i again
                    if (a is None or b is None or a == b or size[a] < size[b] or (size[a] == size[b] and a > b)
                            or (i, b) in used or (j, a) in used or not same_figure(ps[i].text, ps[j].text)):
                        continue
                    used |= {(i, b), (j, a)}
                    again.setdefault((a, b), []).append(j)
        for (a, b), js in sorted(again.items(), key=lambda kv: (-size[kv[0][0]], kv[0])):
            la, lb = levels[a], levels[b]
            if (la and lb and not la & lb) or not known:
                continue                                            # titled for another floor, or no title says any floor
            if any(_PART_OF_A_FLOOR & set(re.findall(r"[A-Z]+", (notes[k].title or "").upper())) for k in (a, b)):
                continue
            if 2 * len(js) <= size[b]:
                continue                                            # most of its rooms are its own
            where = f" ({notes[b].title.strip()})" if (notes[b].title or "").strip() else ""
            for j in js:
                gone.setdefault(j, f"{ps[j].value:g} SF for {ps[j].name} is printed again in another drawing of the sheet{where}; "
                                   "the room is counted once")
    kept, left = [], []
    for i, p in enumerate(ps):
        if i in gone:
            left.append(PrintedArea(p.kind, p.value, p.text, p.box, p.name, p.unread, LEFT_TWICE, gone[i]))
        else:
            kept.append(p)
    return kept, left


def left_row(p: PrintedArea) -> Dict[str, Any]:
    """The stored row of a figure left out of the rooms: refused, with its own reason, never measured."""
    return {"scope": ROOM, "unit": None, "name": p.name.rstrip(" :") or "(no room name)", "printed": p.value, "printed_text": p.text,
            "printed_box": [round(v, 1) for v in p.box], "gross_printed": None, "gross_text": "", "computed": None,
            "viewport": None, "why": p.why, "status": REFUSED, "diff_pct": None, "left_out": p.left}


def light_air_rows(word_boxes: Sequence[tuple]) -> List[TableRow]:
    """The rows of the Light & Air table: under a header line that reads
    "Room ... Area ... Required ... Provided", an "APT <id>" heading, then a
    row per room - its name, then its area "<n> SF" first. Only the words in
    the header's column span are read (the plan's words sit beside the table),
    and the table ends at a gap of 40 points."""
    ltr = [b for b in word_boxes if b[5] == "ltr"]
    out: List[TableRow] = []
    for hl in _lines(ltr):
        txt = [c[0] for c in hl]
        if not ("Room" in txt and "Area" in txt and ("Required" in txt or "Provided" in txt)):
            continue
        hroom = next(c for c in hl if c[0] == "Room")[1]
        x0 = hroom - 70
        x1 = max(c[3] for c in hl) + 4
        hy = max(c[4] for c in hl)
        # only the table TITLED "LIGHT & AIR ...": Legion's sheet has a second table
        # under the same column heads ("RECREATION WINDOW COMPLIANCE") whose rows
        # are another room list
        if not any({"LIGHT", "AIR", "&"} <= {c[0].upper() for c in tl} and hy - 70 <= max(c[4] for c in tl) < hy
                   and tl[0][1] < x1 and tl[-1][3] > x0 for tl in _lines(ltr)):
            continue
        col = [c for c in ltr if c[1] >= x0 and c[3] <= x1 and c[2] > hy - 1]
        unit: List[str] = []
        last = hy
        for ln in _lines(col):
            y = max(c[4] for c in ln)
            if y - last > 40:
                break
            words = [c[0] for c in ln]
            if ("Room" in words and "Area" in words) or {"COMPLIANCE", "CALCULATIONS"} & {w.upper() for w in words}:
                break                                   # the next table's header or title
            # the heading starts the line at the table's left edge; plan words
            # that share its band (the plan runs behind the table's columns)
            # sit a gap away
            ids = _heading_ids(words[1]) if len(words) >= 2 else []
            if (ids and words[0].upper().rstrip(".") == "APT"
                    and ln[0][1] < hroom - 8
                    and (len(ln) == 2 or ln[2][1] - ln[1][3] > 2 * (ln[1][4] - ln[1][2]))):
                unit, last = ids, y
                continue
            k = next((i for i in range(1, len(ln) - 1)
                      if _NUM.match(words[i]) and words[i + 1].upper() == "SF"), None)
            if k is None:
                continue
            name_w = [w.upper() for w in words[:k]]
            if not all(_LABEL_WORD.match(w) for w in name_w) or not any(re.match(r"^[A-Z]{2,}", w) for w in name_w):
                continue
            name = " ".join(name_w)
            if not _is_room_name(name):
                continue
            val = float(words[k].replace(",", ""))
            out.append(TableRow(unit[0] if len(unit) == 1 else None, name, val, f"{name} {words[k]} SF",
                                (ln[0][1], min(c[2] for c in ln), ln[k + 1][3], y), tuple(unit)))
            last = y
    return out


def _stated_row(name, value, text, box, unit, why, status=REFUSED, stated_by=(), room_map="", **extra):
    r = {"scope": ROOM, "unit": unit, "name": name, "printed": value,
         "printed_text": text, "printed_box": [round(v, 1) for v in box],
         "gross_printed": None, "gross_text": "", "computed": None,
         "viewport": None, "why": why, "status": status, "diff_pct": None,
         "stated_by": list(stated_by)}
    r["why"] = f"{why} ({room_map})" if room_map else why
    r.update(extra)
    return r


def _fmt(v: float) -> str:
    return f"{v:g}"


def stated_rooms(word_boxes: Sequence[tuple], why: str, skip: Sequence[PrintedArea] = (),
                 table: Optional[Sequence[TableRow]] = None,
                 labels: Optional[Sequence[PrintedArea]] = None) -> List[Dict[str, Any]]:
    """Room areas the drawing PRINTS as "126SF" labels and in its Light & Air
    table, each one a row that is "stated, not checked" - never measured.
    Pairing is by room name and figure, counted: a label is never placed in an
    apartment (no room map here); the table's heading names the apartment.

      table row + as many plan labels of its name and figure
                  -> "stated twice, agree", one row per apartment the heading
                     names (the architect's statement twice; not measured)
      table row + fewer labels   -> stated once (the table): which apartment's
                  label it is cannot be told
      table row, no label of its figure
                  -> stated once (the table), unless a label of the SAME NAME
                  with another figure is unmatched: then REFUSED, both said
      label, the table has no row of its name   -> stated once, floor level
      label, the table has the name but not the figure -> REFUSED by name,
                  both figures said and neither stated
    A table that rounds the plan's figure ("81 SF" for "81.06 SF") prints the
    same figure (same_figure). `skip`: labels printed_areas already read;
    `labels`: the plan's labels, when the caller has read them all."""
    skip_boxes = [p.box for p in skip]
    allab = [p for p in printed_room_labels(word_boxes)
             if not any(abs(p.box[0] - s[0]) < 1 and abs(p.box[1] - s[1]) < 1 for s in skip_boxes)] if labels is None else list(labels)
    labels = [p for p in allab if not p.unread]
    unread = [p for p in allab if p.unread]
    table = light_air_rows(word_boxes) if table is None else list(table)
    if not labels and not table and not unread:
        return []
    from lib import plan_room_questions as _rooms_asked
    TBL, PLAN = "Light & Air table", "plan label"
    by_lab: Dict[tuple, List[PrintedArea]] = {}
    texts: Dict[tuple, str] = {}
    for t in table:
        texts.setdefault((t.name, t.value), t.text)

    def key_of(p: PrintedArea) -> tuple:
        """The table's figure this label prints: the same, or the one it rounds to when it rounds to one alone."""
        if (p.name, p.value) in texts:
            return p.name, p.value
        near = [k for k, x in texts.items() if k[0] == p.name and same_figure(x, p.text)]
        return near[0] if len(near) == 1 else (p.name, p.value)
    for p in labels:
        by_lab.setdefault(key_of(p), []).append(p)
    by_tab: Dict[tuple, List[TableRow]] = {}
    for t in table:
        by_tab.setdefault((t.name, t.value), []).append(t)
    tab_vals: Dict[str, List[TableRow]] = {}
    for t in table:
        tab_vals.setdefault(t.name, []).append(t)

    def apts(t: TableRow) -> List[Optional[str]]:
        return list(t.units) or [None]

    def who(t: TableRow) -> str:
        return "APT " + (",".join(t.units) if t.units else "?")

    out: List[Dict[str, Any]] = []
    lab_left: List[PrintedArea] = []         # labels whose figure no table row of the name has
    tab_left: List[TableRow] = []            # table rows with no label of their figure
    for k in sorted(set(by_lab) | set(by_tab)):
        ls, ts = by_lab.get(k, []), by_tab.get(k, [])
        name, val = k
        if ls and ts:
            if len(ls) >= len(ts):
                # the plan's own figure when it is the finer print and every label of the group prints it
                fine = {p.value for p in ls}
                own = ls[0] if len(fine) == 1 and fine != {val} else None
                for t in ts:
                    for u in apts(t):
                        out.append(_stated_row(
                            name, own.value if own else val, own.text if own else t.text, t.box, u,
                            "stated twice, agree: the plan's label and the Light & Air table print the "
                            "same figure for this room. Both are the architect's statement; "
                            "nothing here measures it",
                            stated_by=(TBL, PLAN), plan_labels=len(ls)))
                for p in ls[len(ts):]:
                    out.append(_stated_row(
                        name, p.value, p.text, p.box, None,
                        "stated once, on the plan, for the floor: the table lists this room and "
                        f"figure {len(ts)} time(s) and the plan prints it {len(ls)} times; "
                        "no label is given an apartment. Not checked", stated_by=(PLAN,)))
            else:
                for t in ts:
                    for u in apts(t):
                        out.append(_stated_row(
                            name, val, t.text, t.box, u,
                            f"stated once, in the Light & Air table: {len(ls)} plan label(s) of this room "
                            f"and figure read for {len(ts)} table rows, so none can be tied to this one. "
                            "Not checked", stated_by=(TBL,), plan_labels=len(ls)))
        else:
            lab_left += ls
            tab_left += ts
    for name in sorted({p.name for p in lab_left} | {t.name for t in tab_left}):
        L = [p for p in lab_left if p.name == name]
        R = [t for t in tab_left if t.name == name]
        in_table = name in tab_vals
        tfigs = sorted({t.value for t in tab_vals.get(name, [])})
        tags = _rooms_asked.apartment_tags(word_boxes) if L and in_table else []
        for p in L:
            if not in_table:
                out.append(_stated_row(
                    name, p.value, p.text, p.box, None,
                    "stated once, on the plan, for the floor: the Light & Air table has no row for "
                    "this room name; no apartment is named. Not checked", stated_by=(PLAN,)))
                continue
            out.append(_stated_row(
                name, None, f"{name}: plan label {_fmt(p.value)} SF", p.box, None,
                f"REFUSED: the plan labels this {name} {_fmt(p.value)} SF but no row of the Light & Air "
                f"table for {name} has that figure (the table has {', '.join(_fmt(v) for v in tfigs)}); "
                "the plan cannot say whose it is. Neither figure is stated",
                stated_by=(PLAN, TBL), stated_values={"plan_label": p.value, "table": tfigs},
                **_rooms_asked.beside_apartment(tags, p.box, table)))      # (for the question that shows both places)
        for t in R:
            for u in apts(t):
                if L:
                    out.append(_stated_row(
                        name, None, f"{name}: table {_fmt(t.value)} SF", t.box, u,
                        f"REFUSED: the Light & Air table lists {name} in {who(t)} at {_fmt(t.value)} SF "
                        f"but the plan's labels for it include "
                        f"{', '.join(sorted({_fmt(p.value) for p in L}, key=float))} SF, matching no row; "
                        "neither figure is stated",
                        stated_by=(TBL, PLAN), stated_values={"table": t.value,
                                                             "plan_label": sorted({p.value for p in L})}))
                else:
                    out.append(_stated_row(
                        name, t.value, t.text, t.box, u,
                        "stated once, in the Light & Air table: no plan label of this name and figure "
                        "was read. Not checked", stated_by=(TBL,), plan_labels=0))
    for p in unread:
        out.append(_stated_row("(label not read whole)", p.value, p.text, p.box, None,
                               f"{p.unread}. Not checked", stated_by=(PLAN,)))
    if why:
        for r in out:
            r["why"] += f" [{why}]"
    return out


def _name_run(ltr: Sequence[tuple], b: tuple, h: float) -> List[tuple]:
    """The alphabetic words directly left of figure `b` on its line, nearest
    first reversed to reading order; [] when the run is not a standalone
    label (a non-name word beside it, or text a gap before it)."""
    cy = (b[2] + b[4]) / 2
    same = sorted((c for c in ltr if abs((c[2] + c[4]) / 2 - cy) <= 0.4 * h and c[3] <= b[1] + 0.2 * h),
                  key=lambda c: -c[3])
    run: List[tuple] = []
    edge = b[1]
    for c in same:
        if edge - c[3] > 1.2 * h:
            break
        if not _NAME_WORD.match(c[0].upper()) or c[0].upper().rstrip(".") in ("NET", "GROSS", "AND", "OF", "SQ"):
            return []
        run.append(c)
        edge = c[1]
    if not run:
        return []
    beyond = [c for c in same if c not in run and 0 <= edge - c[3] <= 3.5 * h]
    if beyond:
        return []                               # part of a longer line: a sentence
    return list(reversed(run))


_QUALIFIER = re.compile(r"^(?:NET|GROSS):?$", re.I)
_DIM_WORD = re.compile(r"^[+-]?\d+['\u2019\"\u201d\u2033\u2032]")


def _name_above(ltr: Sequence[tuple], b: tuple, h: float):
    """A room label's name: the nearest line above the figure that overlaps it,
    IN FULL - every word of that line joined to the alphabetic ones with no
    gap wider than a word space ("REFUSE ROOM (SEE DET.B A-101)", "INDOOR
    RECREATION AREA#1", "BEDROOM #1"). Never a shortened name: a printed
    dimension joined to the line means the label is not told apart from the
    drawing round it, and then ("", why) comes back as a tuple (the row is
    refused by name, not stored under a cut name)."""
    cands = [c for c in ltr if b[2] - 1.6 * h <= c[4] <= b[2] + 0.3 * h
             and c[1] < b[3] + 3 * h and c[3] > b[1] - 3 * h and _NAME_WORD.match(c[0].upper())]
    if not cands:
        return ""
    yb = max(c[4] for c in cands)
    anchor = [c for c in cands if abs(c[4] - yb) < 0.5 * h]
    row = sorted([c for c in ltr if abs(c[4] - yb) < 0.5 * h and c[0].strip()], key=lambda c: c[1])
    whole = _joined(row, anchor, h)
    if any(_DIM_WORD.match(c[0]) for c in whole):
        unit = [c for c in ltr if abs(c[4] - b[4]) <= 0.4 * h and 0 <= c[1] - b[3] <= 3 * h and _UNIT_PIECE.match(c[0])]
        own = _clear_of_dimensions([c for c in whole if not _QUALIFIER.match(c[0])], b, h, max(unit, key=lambda c: c[3], default=None))
        if own:
            return " ".join(c[0].upper() for c in own)
        return ("", "the label above the figure runs into a printed dimension, so its name is not read whole")
    own = _own_line([c for c in whole if not _QUALIFIER.match(c[0])], h)
    if own:
        return " ".join(c[0].upper() for c in own)
    line = whole
    # a wall's tag number beside the name ("9" in a diamond): another size of print, further off than a word space
    if (len(line) > 1 and re.match(r"^\d{1,2}$", line[0][0]) and line[1][1] - line[0][3] > 0.7 * h
            and abs((line[0][4] - line[0][2]) - (line[1][4] - line[1][2])) > 0.05 * h
            and _is_room_name(" ".join(c[0] for c in line[1:]))):
        line = line[1:]
    # NET: / GROSS: belong to the area figure's own syntax (printed_areas), not to the room's name
    while line and _QUALIFIER.match(line[-1][0]):
        line = line[:-1]
    while line and _QUALIFIER.match(line[0][0]):
        line = line[1:]
    return " ".join(c[0].upper() for c in line)


#: words of one line of print stand on one baseline: a word further off it (a share of the text height) is another text's
BASELINE = 0.15


def _joined(row: List[tuple], anchor: Sequence[tuple], h: float) -> List[tuple]:
    """`anchor` and every word of `row` joined to it with no gap wider than a word space."""
    ids = {id(c) for c in anchor}
    lo = min(i for i, c in enumerate(row) if id(c) in ids)
    hi = max(i for i, c in enumerate(row) if id(c) in ids)
    while lo > 0 and row[lo][1] - row[lo - 1][3] <= h:
        lo -= 1
    while hi < len(row) - 1 and row[hi + 1][1] - row[hi][3] <= h:
        hi += 1
    return row[lo:hi + 1]


def _own_line(line: Sequence[tuple], h: float) -> List[tuple]:
    """The words of a label that are the room's own, when the drawing SHOWS that others are not: a smoke detector's
    "SD" or a "Travel Distance" note printed beside "BEDROOM #2" stands on another baseline. Proven only when the
    words fall on more than one baseline, a room word (the closed lists) stands on exactly one of them, and the
    words on it are joined; [] otherwise, and the name is shown as printed."""
    rows: List[List[tuple]] = []
    for c in sorted(line, key=lambda c: c[4]):
        if rows and abs(c[4] - rows[-1][-1][4]) <= BASELINE * h:
            rows[-1].append(c)
        else:
            rows.append([c])
    if len(rows) < 2:
        return []
    named = [r for r in rows if any(set(re.split(r"[/&\-]", c[0].upper().strip(".,:"))) & _NAME_ROOM_WORDS for c in r)]
    if len(named) != 1:
        return []
    own = sorted(named[0], key=lambda c: c[1])
    if any(q[1] - p[3] > h for p, q in zip(own, own[1:])):
        return []
    return own


# ── a dimension drawn across a name ────────────────────────────────────────
#
# A dimension line runs through the room, so its figure often lands on the room's name: 11'-11" over the first letters of
# STAIRS, 20'-3" at the end of BICYCLE ROOM. It is no part of the name. It is told apart only when the drawing shows two
# prints, and only when what is left is a name made of the closed lists' words from end to end: a name that may have
# lost a word ("MASTER 12'-0\" BEDROOM") is still not read.

#: what may stand in a name beside its room words: a number, "#2", "/"
_NAME_PART = re.compile(r"^(?:#?\d{0,2}[A-Z]?|[/&\-])$")
#: "SQ." and "FT." after a figure: the label is as wide as both
_UNIT_PIECE = re.compile(r"^(?:S\.?F\.?|SQ\.?|FT\.?|SQ\.?FT\.?)$", re.I)
#: the pieces of a dimension that hold no foot or inch mark: "x", "-", "1/2"
_DIM_PIECE = re.compile(r"^(?:[xX\u00d7\-]|\d+/\d+[\"\u201d\u2033]?|\d+)$")


def _stands_apart(c: tuple, name: Sequence[tuple], h: float) -> bool:
    """`c`, a dimension beside a room's name, is another print than the name: the name is whole without it (each of its words is
    of the closed lists, one of them a room's), and `c` is printed over it, off its baseline, in another size, or a gap away."""
    parts = [w for n in name for w in ([n[0].upper()] if n[0].upper() in _SHORT_ROOM_WORDS
                                       else re.split(r"[/&\-]", n[0].upper().strip("(),.:"))) if w]
    rooms = [w in _NAME_ROOM_WORDS or w in _SHORT_ROOM_WORDS for w in parts]
    if not any(rooms) or not all(r or _NAME_PART.match(w) for r, w in zip(rooms, parts)):
        return False
    return (all(abs(c[4] - n[4]) > 0.12 * h or abs((c[4] - c[2]) - (n[4] - n[2])) > 0.05 * h for n in name)
            or any(min(c[3], n[3]) - max(c[1], n[1]) > 0.25 * h for n in name)
            or min(max(c[1] - n[3], n[1] - c[3]) for n in name) > 1.2 * h)


def _clear_of_dimensions(line: Sequence[tuple], b: tuple, h: float, last: Optional[tuple] = None) -> List[tuple]:
    """The words of a room's name on a line that a dimension runs into, or [] when the two cannot be told apart: every
    dimension stands apart from the name (_stands_apart), and the name is joined and centred on its figure."""
    dims = [c for c in line if _DIM_WORD.match(c[0])]
    more = True
    while more:                                     # "24\" x 84\"": the pieces between are the dimension's
        more = [c for c in line if c not in dims and _DIM_PIECE.match(c[0])
                and any(abs(c[4] - d[4]) <= 0.05 * h and max(c[1] - d[3], d[1] - c[3]) <= h for d in dims)]
        dims += more
    rest = [c for c in line if c not in dims]
    own = _own_line(rest, h) or rest
    if not own or any(q[1] - p[3] > h for p, q in zip(own, own[1:])) or max(c[4] for c in own) - min(c[4] for c in own) > BASELINE * h:
        return []
    if not all(_stands_apart(d, own, h) for d in dims):
        return []
    x0, x1 = b[1], (last or b)[3]
    return own if abs((own[0][1] + own[-1][3]) - (x0 + x1)) <= max(own[-1][3] - own[0][1], x1 - x0) else []


# ── a name under its figure ────────────────────────────────────────────────
#
# One plan prints both ways: "BEDROOM #1" over its figure, and "9.35 SF" over "CLOSET". Read only from above, half the
# rooms of a floor had no name, were not counted, and nothing said so.

#: a partition's tag beside a label ("P3", "P1E")
_PARTITION_TAG = re.compile(r"^[A-Z]{1,2}-?\d{1,2}[A-Z]?$")
#: rooms named by a short word of the closed list, never otherwise a label's
_SHORT_ROOM_WORDS = frozenset("CL. CLO. CLOS. WIC W.I.C. KIT.".split())
#: a word a name under (or a short one over) a figure may hold
_UNDER_WORD = re.compile(r"^(?:\(?[A-Z][A-Z.'/&\-]*\)?|#\d{0,2}[A-Z]?|\d|[/&\-])$")
#: a name this far (in text heights) from a figure is another label's
NAME_REACH = 1.2
#: ... and over it, as far as the readers above look (_name_above, _label_name)
OVER_REACH = 1.8
#: how much nearer (in text heights) one of two figures must be to the name between them
NEARER = 0.3

BETWEEN_TWO = "the room name printed beside it stands as near, or nearer, to another figure, so it has none of its own"

#: the unit of a floor area as sheets spell it, its first two words joined
_UNIT = re.compile(r"^\(?(?:S\.? ?F\.?|SQ\.? ?F(?:T|EE?T)\.?|SQUARE F(?:EE|OO)T|FT2|FT\u00b2)(?![A-Za-z])", re.I)
_A_FIGURE = re.compile(r"^\(?(\d[\d,]*(?:\.\d+)?)$")
_ONE_WORD_FIGURE = re.compile(r"^\(?(\d[\d,]*(?:\.\d+)?)(?:SF|S\.F\.?|SQFT|SQ\.FT\.?)(?![A-Za-z])", re.I)


def _a_tag_beside(same: Sequence[tuple], prev: tuple, h: float) -> bool:
    """`prev`, the word before a figure, is a partition's tag standing alone: no word of a sentence."""
    return bool(_PARTITION_TAG.match(prev[0].upper())) and not any(0 <= prev[1] - c[3] <= 1.2 * h for c in same if c is not prev)


class _Band:
    """The words of a sheet round one figure, in the sheet's own order: every reader of a label looks a few text heights up
    and down, and a sheet of 250 figures is not read whole for each."""

    def __init__(self, ltr: Sequence[tuple]):
        self.ltr = list(ltr)
        self.by_y = sorted(((c[2] + c[4]) / 2, i) for i, c in enumerate(self.ltr))
        self.ys = [y for y, _i in self.by_y]
        self.tall = sorted(((c[2] - c[4], i) for i, c in enumerate(self.ltr)))          # the tallest first

    def __call__(self, b: tuple, h: float) -> List[tuple]:
        y = (b[2] + b[4]) / 2
        got = {i for _y, i in self.by_y[bisect.bisect_left(self.ys, y - 6 * h):bisect.bisect_right(self.ys, y + 6 * h)]}
        for t, i in self.tall:                          # a word taller than the band is wide is asked by its edges
            if -t <= 4 * h:
                break
            got.add(i)
        return [self.ltr[i] for i in sorted(got)]


def out_of_brackets(word_boxes: Sequence[tuple]) -> List[tuple]:
    """The words, with "(104 SQ.FT.)" on a line of its own read as "104 SQ.FT.": a drawing's way to print a room's area
    under its name. Brackets inside a line of text, or under anything but a room's name, stay as they are."""
    words = list(word_boxes)
    opens = [i for i, c in enumerate(words) if c[5] == "ltr" and re.match(r"^\(\d[\d,]*(?:\.\d+)?(?:$|S)", c[0], re.I)]
    if not opens:
        return words
    ltr = [c for c in words if c[5] == "ltr"]
    band = _Band(ltr)
    for i in opens:
        b = words[i]
        h = b[4] - b[2]
        if h <= 0:
            continue
        near = band(b, h)
        if _ONE_WORD_FIGURE.match(b[0]) and b[0].endswith(")"):
            last, n = b, 0
        else:
            nxt = _beside_words(near, b, h, 2)
            n = next((k for k in (1, 2) if len(nxt) >= k and nxt[k - 1][0].endswith(")")
                      and _UNIT.match(" ".join(c[0] for c in nxt[:k]))), 0)
            if not n or not _A_FIGURE.match(b[0]):
                continue
            last = nxt[n - 1]
        ahead = _beside(near, b, h, -1, 2)
        if _beside(near, last, h, 1, 1) or ahead and not (len(ahead) == 1 and _PARTITION_TAG.match(ahead[0].upper())):
            continue
        over = [c for c in near if -0.3 * h <= b[2] - c[4] <= OVER_REACH * h and c[1] < last[3] and c[3] > b[1]
                and re.match(r"[A-Z(]", c[0].upper())]
        row = [c for c in near if over and abs(c[4] - max(o[4] for o in over)) < 0.5 * h and c[1] < last[3] + 3 * h and c[3] > b[1] - 3 * h]
        if not over or not _is_a_rooms(row):
            continue                            # "R7-1 WIDE STREET" over "(9,498 SF)" is no room: only a name of the closed lists
        if last is b:
            words[i] = (b[0][1:-1],) + tuple(b[1:])
        else:
            words[i] = (b[0][1:],) + tuple(b[1:])
            j = next(k for k, c in enumerate(words) if c is last)
            words[j] = (last[0][:-1],) + tuple(last[1:])
    return words


def _beside_words(ltr: Sequence[tuple], b: tuple, h: float, n: int) -> List[tuple]:
    """The next words after b on its line, as boxes."""
    cy = (b[2] + b[4]) / 2
    out: List[tuple] = []
    edge = b
    while len(out) < n:
        near = [c for c in ltr if c is not edge and c[0].strip() and abs((c[2] + c[4]) / 2 - cy) <= 0.4 * h and 0 <= c[1] - edge[3] <= 1.2 * h]
        if not near:
            break
        edge = min(near, key=lambda c: c[1])
        out.append(edge)
    return out


def sf_figures(word_boxes: Sequence[tuple]) -> List[Tuple[tuple, tuple, float]]:
    """EVERY number the sheet prints with a square-feet unit, however spelled and wherever it stands:
    [(the number's word, the last word of its unit, the value)]. What becomes of each is said by stated_only."""
    ltr = _printed_once([b for b in word_boxes if b[5] == "ltr"])
    band = _Band(ltr)
    out = []
    for b in ltr:
        h = b[4] - b[2]
        if h <= 0 or not b[0][:1] in "(0123456789" or not b[0]:
            continue
        m = _ONE_WORD_FIGURE.match(b[0])
        if m:
            out.append((b, b, float(m.group(1).replace(",", ""))))
            continue
        m = _A_FIGURE.match(b[0])
        if not m:
            continue
        cy = (b[2] + b[4]) / 2
        right = sorted((c for c in band(b, h) if c is not b and abs((c[2] + c[4]) / 2 - cy) <= 0.4 * h and -0.1 * h <= c[1] - b[3] <= 2.5 * h),
                       key=lambda c: c[1])
        if not right or right[0][1] - b[3] > 1.2 * h or not _UNIT.match(" ".join(c[0] for c in right[:2])):
            continue
        two = len(right) > 1 and not _UNIT.match(right[0][0] + " -")
        out.append((b, right[1] if two else right[0], float(m.group(1).replace(",", ""))))
    return out


def _is_a_rooms(words: Sequence[tuple]) -> bool:
    said = {w for c in words for w in re.split(r"[/&\-]", c[0].upper().strip(",:()")) if w}
    plain = {w.strip(".") for w in said}
    return bool(plain & _NAME_ROOM_WORDS or said & _SHORT_ROOM_WORDS) and not plain & (_NOT_ROOM_WORDS | (_NOT_A_ROOM - {"AREA"}))


def _name_line(ltr: Sequence[tuple], b: tuple, last: tuple, h: float, side: int):
    """The line of print next to a figure, above (-1) or under (1), when it is a room's name: (its words, the gap in text
    heights), or (None, why) for a room's name that runs into a printed dimension; None when it is no room's name.
    A room's name holds a room word of the closed lists, no colon, and stands centred over or under the figure."""
    x0, x1 = b[1], last[3]
    gap = (lambda c: c[2] - b[4]) if side > 0 else (lambda c: b[2] - c[4])
    near = [c for c in ltr if c[0].strip() and -0.3 * h <= gap(c) <= (NAME_REACH if side > 0 else OVER_REACH) * h and c[1] < x1 + h and c[3] > x0 - h
            and (c[2] + c[4] - b[2] - b[4]) * side > 0]
    if not near:
        return None
    first = min(near, key=gap)
    row = sorted((c for c in ltr if c[0].strip() and abs(c[4] - first[4]) < 0.5 * h), key=lambda c: c[1])
    whole = _joined(row, [c for c in near if abs(c[4] - first[4]) < 0.5 * h], h)
    clear = _clear_of_dimensions(whole, b, h, last) if any(_DIM_WORD.match(c[0]) for c in whole) else []
    words = clear or _own_line(whole, h) or whole
    while len(words) > 1 and _PARTITION_TAG.match(words[0][0].upper()) and not _is_a_rooms(words[:1]):
        words = words[1:]
    if not _is_a_rooms(words):
        return None
    if not clear and any(_DIM_WORD.match(c[0]) for c in whole):
        return None, "the label beside the figure runs into a printed dimension, so its name is not read whole"
    if len(words) > 6 or not all(_UNDER_WORD.match(c[0].upper()) for c in words):
        return None
    nx = (words[0][1] + words[-1][3]) / 2
    if abs(nx - (x0 + x1) / 2) > max(words[-1][3] - words[0][1], x1 - x0) / 2:
        return None
    return words, max(min(gap(c) for c in words), 0.0) / h


def names_under(ltr: Sequence[tuple]) -> Dict[tuple, Any]:
    """{the figure's word: its room name, or ("", why) when it has none after all} for the figures the readers above
    leave without a name: the room's name stands under them, or over them in a short form ("CL.").

    A NAME IS ONE FIGURE'S. A name that also stands over the next figure down is the nearer one's; when neither is
    nearer (NEARER), neither is counted. A figure that loses its name so looks under itself in turn. Two stacked labels never swap names: a figure with a name over it
    keeps it unless another figure is nearer to that name."""
    figs = [(b, last, b[4] - b[2]) for b, last, _v in sf_figures(ltr)]
    key = lambda words: tuple(sorted((c[1], c[2]) for c in words))  # noqa: E731
    over: Dict[int, Tuple[tuple, float]] = {}           # figure -> (its name's key, gap): it reads its name above or on its line
    owner: Dict[tuple, int] = {}
    below: Dict[int, Tuple[list, float]] = {}
    out: Dict[tuple, Any] = {}
    free: List[int] = []
    band = _Band(ltr)
    for i, (b, last, h) in enumerate(figs):
        ltr = band(b, h)
        cy = (b[2] + b[4]) / 2
        same = [c for c in ltr if c is not b and abs((c[2] + c[4]) / 2 - cy) <= 0.4 * h]
        ahead = [c for c in same if 0 <= b[1] - c[3] <= 1.2 * h]
        prev = max(ahead, key=lambda c: c[3]) if ahead else None
        if prev is not None and not _a_tag_beside(same, prev, h):
            run = _name_run(ltr, b, h)
            if run:
                owner[key(run)] = i                     # "CLOSET 9 SF": the name is on the figure's own line
                over[i] = (key(run), 0.0)
            continue
        up, dn = _name_line(ltr, b, last, h, -1), _name_line(ltr, b, last, h, 1)
        if dn and dn[0]:
            below[i] = dn
        if up and up[0]:
            over[i] = (key(up[0]), up[1])
            owner.setdefault(key(up[0]), i)
        attached = b is last
        name = _label_name(ltr, b, h) if attached else _name_above(ltr, b, h)
        if isinstance(name, tuple) and not (up is None and i in below):
            continue                                    # the name over it is a room's, not read whole: said so
        if up and up[0] and (not name or attached and not _is_room_name(name)):
            out[b] = " ".join(c[0].upper() for c in up[0])          # "CL."
        elif up and not up[0] and not name:
            out[b] = ("", up[1])
        elif not name or isinstance(name, tuple) or _is_sq_ft([(w,) for w in name.split()[-1:]]):
            free.append(i)
            if i not in below and dn:
                out[b] = ("", dn[1])
    wants: Dict[tuple, List[int]] = {}
    for i in free:
        if i in below:
            wants.setdefault(key(below[i][0]), []).append(i)

    def lose(j: int) -> None:
        """Figure j's name is nearer another figure: it is the name under j, or none."""
        over.pop(j, None)
        if j in below:
            take(j)
        out.setdefault(figs[j][0], ("", BETWEEN_TWO))

    def take(i: int) -> None:
        words, g = below[i]
        k = key(words)
        j = owner.get(k)
        if j == i:
            return
        if j is not None:
            gj = over[j][1] if j in over else below[j][1]
            if gj + NEARER < g:
                return                                  # the name is the next figure's
            if not g + NEARER < gj:
                out[figs[i][0]] = out[figs[j][0]] = ("", BETWEEN_TWO)
                return
        owner[k] = i
        out[figs[i][0]] = " ".join(c[0].upper() for c in words)
        if j is not None:
            out.pop(figs[j][0], None)
            lose(j)
    for k, its in sorted(wants.items(), key=lambda kv: min(figs[i][0][2] for i in kv[1])):
        if len(its) > 1:                                # two figures side by side over one name
            for i in its:
                out[figs[i][0]] = ("", BETWEEN_TWO)
        else:
            take(its[0])
    return out


# ── every figure of the plan is counted or said ────────────────────────────

#: a figure in a line of text, or printed under words that name no room
LEFT_NOTE, LEFT_HEADING = "note", "heading"
NO_NAME = "(no room name read)"
NOT_WHOLE = "(label not read whole)"
#: a table prints its figures in columns: this many one under another, no further apart than this (in text heights)
TABLE_ROWS, TABLE_STEP = 3, 3.2
#: ... and its columns stand no further apart than this
COLUMN_STEP = 10.0
#: the words over a table's columns of areas; a figure right under one of them, with more numbers on its row, is a cell
_COLUMN_HEADS = frozenset("AREA AREAS REQUIRED REQ. REQIRED PROVIDED PROPOSED ALLOWED FACTOR FT. SF SF.".split())


def _in_tables(figs: Sequence[Tuple[tuple, tuple, float]], ltr: Sequence[tuple], cells: Sequence[TableRow]) -> List[bool]:
    """Which figures are cells of a table: on a row of the Light & Air table, or in a column of TABLE_ROWS or more figures one
    under another, or on such a column's row. A figure with a room's name over or under it is a label, wherever it stands."""
    boxes = [(b[1], b[2], last[3], b[4]) for b, last, _v in figs]
    band = _Band(ltr)
    named = [any(l and l[0] for l in (_name_line(band(b, b[4] - b[2]), b, last, b[4] - b[2], s) for s in (-1, 1))) for b, last, _v in figs]
    cy = [(q[1] + q[3]) / 2 for q in boxes]
    h = [q[3] - q[1] for q in boxes]
    out = [any(t.box[0] <= (q[0] + q[2]) / 2 <= t.box[2] and t.box[1] <= y <= t.box[3] for t in cells) for q, y in zip(boxes, cy)]
    nxt: Dict[int, int] = {}
    for i, q in enumerate(boxes):
        under = [j for j, r in enumerate(boxes) if 0 < cy[j] - cy[i] <= TABLE_STEP * h[i] and abs(h[j] - h[i]) <= 0.15 * h[i]
                 and min(abs(q[0] - r[0]), abs(q[2] - r[2]), abs(q[0] + q[2] - r[0] - r[2]) / 2) <= 0.6 * h[i]]
        if under:
            nxt[i] = min(under, key=lambda j: cy[j])
    for i in range(len(figs)):
        run = [i]
        while run[-1] in nxt:
            run.append(nxt[run[-1]])
        if len(run) >= TABLE_ROWS:
            for j in run:
                out[j] = True
    numbers = [c for c in ltr if _A_FIGURE.match(c[0])]
    heads = [c for c in ltr if c[0].upper() in _COLUMN_HEADS]
    for i, q in enumerate(boxes):
        w = 25 * h[i]
        head = any(-0.3 * h[i] <= q[1] - c[4] <= TABLE_STEP * h[i] and c[1] < q[2] + h[i]
                   and c[3] > q[0] - h[i] for c in heads)
        if head and any(abs((c[2] + c[4]) / 2 - cy[i]) <= 0.3 * h[i] and (0 < c[1] - q[2] <= w or 0 < q[0] - c[3] <= w) for c in numbers):
            out[i] = True
            if i in nxt:
                out[nxt[i]] = True
    todo = [i for i, t in enumerate(out) if t]
    while todo:                                         # the rest of the row, a column's width apart: never across the sheet
        i = todo.pop()
        for j, r in enumerate(boxes):
            if (not out[j] and abs(cy[j] - cy[i]) <= 0.3 * h[i] and abs(h[j] - h[i]) <= 0.15 * h[i]
                    and max(r[0] - boxes[i][2], boxes[i][0] - r[2]) <= COLUMN_STEP * h[i]):
                out[j] = True
                todo.append(j)
    grid = {i for i, t in enumerate(out) if t}
    return [i in grid and not named[i] or any(t.box[0] <= (boxes[i][0] + boxes[i][2]) / 2 <= t.box[2] and t.box[1] <= cy[i] <= t.box[3]
                                              for t in cells) for i in range(len(figs))]


def rest_of_the_figures(word_boxes: Sequence[tuple], seen: Iterable[tuple], cells: Sequence[TableRow],
                        left: Sequence[PrintedArea] = ()) -> Tuple[List[PrintedArea], List[tuple]]:
    """(the square-foot figures of the sheet that no reader took, each with why it is no counted room; the table cells).
    `seen`: the boxes of the figures that were counted or already said. A figure with `unread` may well be a room (its name
    was not read); one with `left` is no room of its own."""
    ltr = _printed_once([b for b in word_boxes if b[5] == "ltr"])
    figs = sf_figures(ltr)
    under = names_under(ltr)
    seen = {tuple(q) for q in seen}
    tables = _in_tables(figs, ltr, cells)
    out: List[PrintedArea] = []
    cell_boxes: List[tuple] = []
    band = _Band(ltr)
    for (b, last, v), cell in zip(figs, tables):
        box = tuple(b[1:5])
        if box in seen:
            continue
        if cell:
            cell_boxes.append(box)
            continue
        h = b[4] - b[2]
        fig = f"{v:g} SF"
        ltr = band(b, h)
        same = [c for c in ltr if c is not b and abs((c[2] + c[4]) / 2 - (b[2] + b[4]) / 2) <= 0.4 * h]
        ahead, after = _beside(ltr, b, h, -1), _beside(ltr, last, h, 1)
        p = PrintedArea("room", v, fig, box)
        kind, said = _in_a_calculation(ltr, b, last, h)
        tab = max((c for c in same if 0 <= b[1] - c[3] <= 3.5 * h), key=lambda c: c[3], default=None)
        tail = b[0].upper().split("SF")[-1] if b is last else last[0].upper()
        if tab is not None and _QUALIFIER.match(tab[0]):
            p.left, p.why = LEFT_WHOLE, f"{fig} is the {tab[0].upper().strip(':')} area printed for an apartment or a floor, not for one room"
        elif kind:
            p.left, p.why = kind, _why_left(kind, "", v, said)
        elif re.search(r"[/=]", tail) or ahead and re.search(r"[=/xX\u00d7*+<>]$", ahead[-1]):
            p.left = LEFT_CALC
            p.why = f"{fig} is a number in a calculation (\"{' '.join(ahead + [fig] + after)}\"), not a room's own label"
        elif (ahead and not (len(ahead) == 1 and _PARTITION_TAG.match(ahead[0].upper()))) or [w for w in after if re.search(r"[A-Za-z]", w)]:
            p.left = LEFT_NOTE
            p.why = f"{fig} stands in a line of text (\"{' '.join(ahead + [fig] + after)}\"), not over or under a room's name"
        else:
            name = under[b] if b in under else _label_name(ltr, b, h) if b is last else _name_above(ltr, b, h)
            over = _line_over(ltr, b, last, h)
            if not isinstance(name, tuple) and b not in under and is_a_whole(over.replace("-", " ")):
                p.name, p.left, p.why = over, LEFT_WHOLE, _why_left(LEFT_WHOLE, over, v, "")
            elif isinstance(name, tuple):
                p.unread = name[1]
            elif not name or {w.strip(".,:") for w in name.split()} & {"SF", "SQ", "FT", "SQFT"}:
                p.unread = f"a figure of {fig} with no room name read beside it"
            elif is_a_whole(name):
                p.name, p.left, p.why = name, LEFT_WHOLE, _why_left(LEFT_WHOLE, name, v, "")
            elif _no_rooms_name(name) or set(name.split()) & _NOT_ROOM_WORDS:
                p.name, p.left, p.why = name, LEFT_HEADING, f"{fig} is printed under \"{name}\", which is no room"
            elif _is_room_name(name) or set(re.split(r"[\s/&\-]+", name)) & _NAME_ROOM_WORDS:       # never "not a name the app knows" of a name it knows
                p.unread = f"a figure of {fig} beside \"{name}\", printed in a way the app does not read as that room's area"
            else:
                p.unread = f"a figure of {fig} printed under \"{name}\", which is not a room name the app knows"
        out.append(p)
    return out, cell_boxes


def _line_over(ltr: Sequence[tuple], b: tuple, last: tuple, h: float) -> str:
    """The line of print right over a figure, whatever its words: "APT. #C", "2-BEDROOM"."""
    near = [c for c in ltr if c[0].strip() and -0.3 * h <= b[2] - c[4] <= 1.6 * h and c[1] < last[3] and c[3] > b[1]]
    if not near:
        return ""
    y = max(c[4] for c in near)
    row = sorted((c for c in ltr if c[0].strip() and abs(c[4] - y) < 0.5 * h), key=lambda c: c[1])
    return " ".join(c[0].upper() for c in _joined(row, [c for c in near if abs(c[4] - y) < 0.5 * h], h))


def unread_row(p: PrintedArea, why: str = "") -> Dict[str, Any]:
    """The stored row of a figure whose room has no name read whole: said with its figure and reason, never counted."""
    whole = "not read whole" in p.unread
    return {"scope": ROOM, "unit": None, "name": NOT_WHOLE if whole else NO_NAME, "printed": p.value, "printed_text": p.text,
            "printed_box": [round(v, 1) for v in p.box], "gross_printed": None, "gross_text": "", "computed": None,
            "viewport": None, "why": f"{p.unread}; {why}" if why else p.unread, "status": REFUSED, "diff_pct": None,
            **({"near_names": list(p.near)} if p.near else {})}


# ── the computed figure ────────────────────────────────────────────────────

def _shift(a, k: int, axis: int, sign: int):
    """b[i] = a[i - sign*k] along `axis` (False where it falls off)."""
    import numpy as np
    b = np.zeros_like(a)
    n = a.shape[axis]
    if k >= n:
        return b
    src, dst = [slice(None)] * 2, [slice(None)] * 2
    if sign > 0:
        src[axis], dst[axis] = slice(0, n - k), slice(k, n)
    else:
        src[axis], dst[axis] = slice(k, n), slice(0, n - k)
    b[tuple(dst)] = a[tuple(src)]
    return b


def wall_cells(lab, owned, thick_cells: int):
    """The cells a wall occupies: the barrier cells (label 0), and every
    closed region no unit or common area holds that is narrower than the
    thickest wall everywhere - the strip between a stud wall's two face
    lines, which the room map closes as a region of its own."""
    import numpy as np
    from scipy import ndimage
    free = lab == 0
    st = np.ones((thick_cells, thick_cells), bool)
    for L in np.unique(lab):
        if not L:
            continue
        R = lab == L
        if (R & owned).any():
            continue
        if not ndimage.binary_erosion(R, st).any():
            free |= R
    return free


def with_interior_walls(mask, free, reach: int):
    """The apartment's rooms and the walls BETWEEN them: every wall cell with
    the same apartment on both sides along a row or a column, within `reach`
    cells, through wall only. A perimeter wall has the apartment on one side
    only and is not taken."""
    out = mask.copy()
    for axis in (0, 1):
        hit = {}
        for sign in (1, -1):
            h = mask & False
            path = mask | True
            for k in range(1, reach + 1):
                h |= path & _shift(mask, k, axis, sign)
                path &= _shift(free, k, axis, sign)
            hit[sign] = h
        out |= free & hit[1] & hit[-1]
    return out


def _edges(mask) -> int:
    import numpy as np
    m = mask.astype(np.int8)
    return int(np.abs(np.diff(m, axis=0)).sum() + np.abs(np.diff(m, axis=1)).sum()
               + m[0].sum() + m[-1].sum() + m[:, 0].sum() + m[:, -1].sum())


def region_area_sf(mask, cell_pt: float, pt_per_in: float) -> float:
    """Square feet of a region of cells. A wall's face line falls somewhere
    inside the cell it marks, and that whole cell is barrier: on average the
    region stops half a cell short of the face. So each cell edge on the
    region's boundary adds half a cell (measured: a 2'-0" x 4'-0" closet
    reads 7.0 sf in whole cells, 8.0 with the half cell)."""
    side_in = cell_pt / pt_per_in
    return (int(mask.sum()) + 0.5 * _edges(mask)) * side_in ** 2 / 144.0


def region_viewport(sheet, lo, cell_pt: float, mask):
    """(the viewport whose ink bounds the region, why not). The walls round
    a region are ink of the drawing it is in: the bodies of ink
    (plan_scale.Sheet.labels) on the ring just outside it must be ONE body,
    and a viewport's. An annotation island inside the region (the NET box,
    an APT bubble) is not on the ring and does not matter."""
    import numpy as np
    from scipy import ndimage
    from lib import plan_scale as ps
    ring = ndimage.binary_dilation(mask, iterations=2) & ~mask
    ys, xs = np.nonzero(ring)
    L = sheet.labels
    bodies: Counter = Counter()
    for r, c in zip(ys, xs):
        x, y = lo[0] + (c + 0.5) * cell_pt, lo[1] + (r + 0.5) * cell_pt
        i, j = int(y / ps.CELL_PT), int(x / ps.CELL_PT)
        for k in {int(z) for z in L[max(i - 1, 0):i + 2, max(j - 1, 0):j + 2].ravel() if z}:
            bodies[k] += 1
    if not bodies:
        return None, NO_INK
    if len(bodies) > 1:
        return None, f"its walls are ink of {len(bodies)} separate drawings"
    (k,) = bodies
    v = next((v for v in sheet.viewports if v.body == k), None)
    if v is None:
        return None, NO_DRAWING
    return v, ""


def verdict(computed: Optional[float], printed: Optional[float]) -> str:
    if computed is None:
        return REFUSED
    if printed is None:
        return NO_PRINTED
    return AGREES if abs(computed / printed - 1) <= AREA_TOL else DISAGREES


# ── one floor ──────────────────────────────────────────────────────────────

def floor_areas(page, space: Dict[str, Any], *, scale_sheet=None,
                word_boxes: Optional[Sequence[tuple]] = None,
                thick_in: Optional[float] = None) -> List[Dict[str, Any]]:
    """Every apartment region and every printed room area on one plan, each
    with its computed figure (or why there is none), the figure printed in
    it, and the verdict. `space` is plan_space.build_space's map - the
    regions as they are BEFORE an open-to-below void joins a unit (a void is
    no floor area of the unit beside it)."""
    import numpy as np
    from lib import plan_scale as ps
    from lib.plan_sheet import CELL_IN, PT_PER_INCH, thickest_legend_wall_in

    boxes = out_of_brackets(page.directed_word_boxes if word_boxes is None else word_boxes)
    sheet = ps.read_sheet(page) if scale_sheet is None else scale_sheet
    lab, lo, cell = space["closed_lab"], space["lo"], float(space["cell_pt"])
    units: Dict[str, Any] = space.get("units") or {}
    left_ps: List[PrintedArea] = []
    printed = printed_areas(boxes, left_ps)
    if thick_in is None:
        try:
            thick_in = thickest_legend_wall_in([(b[0], (b[1] + b[3]) / 2, (b[2] + b[4]) / 2)
                                                for b in boxes])
        except ValueError:
            thick_in = None

    def cell_of(x, y):
        r, c = int((y - lo[1]) / cell), int((x - lo[0]) / cell)
        return (r, c) if 0 <= r < lab.shape[0] and 0 <= c < lab.shape[1] else None

    def scale_for(mask):
        """(pt_per_in, viewport dict, why)."""
        v, why = region_viewport(sheet, lo, cell, mask)
        if v is None:
            return None, None, why
        vd = {"title": v.title, "note": v.scale_text, "verified": v.verified,
              "pt_per_in": v.pt_per_in, "agreeing": v.agreeing}
        if not v.verified:
            return None, vd, f"its viewport ({v.title or 'untitled'}) is not verified: {v.refusal}"
        if abs(v.pt_per_in / PT_PER_INCH - 1) > ps.AGREE_TOL:
            return None, vd, (f"the region was closed assuming 1/4\" = 1'-0\"; its viewport "
                              f"verifies at {v.scale_text}")
        return v.pt_per_in, vd, ""

    owned = space.get("public")
    owned = np.zeros(lab.shape, bool) if owned is None else owned.copy()
    for m in units.values():
        owned |= m
    out: List[Dict[str, Any]] = []
    placed = set()

    # APARTMENTS: the unit region with its own interior walls, against the
    # NET printed inside it.
    for u in sorted(units):
        m = units[u]
        inside = [p for p in printed if p.kind in ("net", "gross")
                  and (cell_of(*p.at) is not None and m[cell_of(*p.at)])]
        nets = [p for p in inside if p.kind == "net"]
        gross = [p for p in inside if p.kind == "gross"]
        placed.update(id(p) for p in inside)
        row: Dict[str, Any] = {"scope": APARTMENT, "unit": u, "name": "",
                               "printed": None, "printed_text": "", "printed_box": None,
                               "gross_printed": gross[0].value if len(gross) == 1 else None,
                               "gross_text": gross[0].text if len(gross) == 1 else "",
                               "computed": None, "viewport": None, "why": ""}
        if len(nets) > 1:
            row.update(why=f"{len(nets)} NET figures are printed inside {u}'s region: "
                           + ", ".join(p.text for p in nets))
        elif nets:
            row.update(printed=nets[0].value, printed_text=nets[0].text,
                       printed_box=[round(v, 1) for v in nets[0].box])
        if not row["why"]:
            if thick_in is None:
                row["why"] = "no wall legend on the sheet: the walls between its rooms cannot be bounded"
            else:
                tc = int(math.ceil(thick_in / CELL_IN))
                free = wall_cells(lab, owned, tc)
                enc = with_interior_walls(m, free, tc + 1)
                ppi, vd, why = scale_for(enc)
                row.update(viewport=vd, why=why)
                if ppi:
                    row["computed"] = round(region_area_sf(enc, cell, ppi), 1)
        out.append(row)

    # A NET figure no apartment region holds: its apartment cannot be named
    # by place, so it is reported and checks nothing.
    for p in printed:
        if p.kind == "net" and id(p) not in placed:
            out.append({"scope": APARTMENT, "unit": None, "name": "", "printed": p.value,
                        "printed_text": p.text, "printed_box": [round(v, 1) for v in p.box],
                        "gross_printed": None, "gross_text": "", "computed": None,
                        "viewport": None,
                        "why": "no apartment region holds this printed figure"})

    # ROOMS: a printed room area against the closed room it sits in. A
    # label is a plan's only inside a titled drawing and off the outdoors:
    # the OCCUPANCY and LIGHT & AIR tables print "<n> SF." rows below the
    # plan, and a table's row is no room.
    titled = [v.drawing_bbox for v in sheet.viewports if v.note is not None]
    outdoors = set(space.get("outdoors") or ())

    def on_a_plan(p):
        x, y = p.at
        rc = cell_of(x, y)
        return (any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in titled)
                and rc is not None and int(lab[rc]) not in outdoors)
    rooms, again = once_each([p for p in printed if p.kind == "room" and p.name and on_a_plan(p)], boxes)
    rest, cell_boxes = rest_of_the_figures(boxes, (), light_air_rows(boxes))
    table_cells = set(cell_boxes)
    by_region: Dict[int, List[PrintedArea]] = {}
    for p in rooms:
        rc = cell_of(*p.at)
        L = int(lab[rc]) if rc is not None else 0
        by_region.setdefault(L, []).append(p)
    for L, ps_ in sorted(by_region.items()):
        for p in ps_:
            unit = None
            row = {"scope": ROOM, "unit": None, "name": p.name, "printed": p.value,
                   "printed_text": p.text, "printed_box": [round(v, 1) for v in p.box],
                   "gross_printed": None, "gross_text": "", "computed": None,
                   "viewport": None, "why": ""}
            if not L:
                row["why"] = SITS_ON_NO_CLOSED_ROOM
            else:
                R = lab == L
                unit = next((u for u, m in units.items() if (m & R).any()), None)
                row["unit"] = unit
                ppi, vd, why = scale_for(R)
                if vd is None and why in (NO_INK, NO_DRAWING) and p.box in table_cells:
                    continue                    # a table's cell, not a room of a plan
                row.update(viewport=vd, why=why)
                if len(ps_) > 1:
                    row["why"] = (f"its closed room holds {len(ps_)} printed room areas ("
                                  + ", ".join(q.text for q in ps_) + ") - it is no one room's")
                elif ppi:
                    row["computed"] = round(region_area_sf(R, cell, ppi), 1)
            out.append(row)
    left_ps = [q for q in left_ps if on_a_plan(q) and _is_said(q)] + again
    # what is printed on the plan and named no room is said, never dropped
    unread = [p for p in printed if p.kind == "room" and p.unread and on_a_plan(p)]
    seen = {p.box for p in printed if p.kind != "room" or p.name and on_a_plan(p)} | {p.box for p in left_ps + unread}
    rest = [p for p in rest if p.box not in seen and on_a_plan(p)]
    out += [left_row(p) for p in left_ps + [p for p in rest if p.left]]
    out += [unread_row(p) for p in unread + [p for p in rest if not p.left]]
    for r in out:
        r["status"] = verdict(r["computed"], r["printed"])
        if r["computed"] is not None and r["printed"]:
            r["diff_pct"] = round(100 * (r["computed"] / r["printed"] - 1), 2)
        else:
            r["diff_pct"] = None
    return out


# ── rows ───────────────────────────────────────────────────────────────────

#: the citation fields an area row carries from its page (as plan_emit)
CITE = ("project_id", "company_id", "file_id", "file_hash", "file_name",
        "page_id", "page_number", "sheet_number", "sheet_title", "discipline")


def area_rows(results: Iterable[Dict[str, Any]], page: Dict[str, Any], *,
              track: Optional[str] = None) -> List[Dict[str, Any]]:
    """One row per apartment and printed room area of one plan."""
    rows = []
    for i, r in enumerate(results):
        rows.append({
            **{k: page.get(k) for k in CITE},
            "record_type": RECORD_TYPE,
            "ordinal": i,
            "unit": r.get("unit"),
            "quote": r.get("printed_text") or "",
            "status": r["status"],
            "payload": {
                "scope": r["scope"], "name": r.get("name") or "",
                "printed_sf": r.get("printed"), "printed_box": r.get("printed_box"),
                "computed_sf": r.get("computed"), "diff_pct": r.get("diff_pct"),
                "gross_printed_sf": r.get("gross_printed"), "gross_text": r.get("gross_text") or "",
                "viewport": r.get("viewport"), "why": r.get("why") or "",
                "tolerance": AREA_TOL, "track": track,
                "drawing_track": page.get("drawing_track"),
                "drawing_track_label": page.get("drawing_track_label"),
                "area_version": AREA_VERSION,
            },
        })
        # a stated row (stated_rooms) says which statements it rests on: only
        # those rows carry the keys, so every other row is what it was
        for k in ("stated_by", "stated_values", "plan_labels", "left_out", "near_apt", "near_apt_box", "near_names", "closets"):
            if k in r:
                rows[-1]["payload"][k] = r[k]
        if "stated_by" in r:
            # the apartment its table heading names, beside the row's own unit
            rows[-1]["payload"]["apartment"] = r.get("unit")
    return rows


# ══════════════════════════════════════════════════════════════════════════
# The gate and the render
# ══════════════════════════════════════════════════════════════════════════

#: A question about an area: these words in the subject fetch the area rows.
_AREA_SUBJECT = re.compile(
    r"\b(?:area|areas|square|sq|sf|footage|size|sizes|big|net|gross|apartment|apartments|"
    r"apt|apts|unit|units|room|rooms|bedroom|bedrooms|living|kitchen|kitchenette|den|studio)\b",
    re.I)

#: An area figure in a claim: a number with an area unit.
AREA_UNIT = re.compile(
    r"\b(?:sq\.?\s*(?:ft|feet|foot)\.?|s\.?f\.?|sqft|square\s+(?:feet|foot|ft))(?![A-Za-z])|ft\s*(?:2|²)\b|ft²",
    re.I)

#: A room name that is only a word of the question ("the AREA of 2A") never
#: makes a clause about a room.
_GENERIC_NAMES = frozenset({"AREA", "ROOM", "SPACE", "SIZE", "NET", "GROSS", "TOTAL", "FLOOR",
                            "APT", "APARTMENT", "UNIT"})

#: An apartment tag in a claim (plan_search._UNIT_REF).
_UNIT_REF = re.compile(r"(?<![A-Za-z0-9.\-/])(\d{1,2}[A-Z]{1,2})(?![A-Za-z0-9])", re.I)


#: A thousands comma: "1,970".
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def join_thousands(text: str) -> str:
    """"1,970 sq ft" -> "1970 sq ft": the gate splits clauses at commas."""
    return _THOUSANDS.sub("", text or "")


def is_area_subject(subject: str, attribute: str = "") -> bool:
    return bool(_AREA_SUBJECT.search(f"{subject or ''} {attribute or ''}"))


def is_area_record(r: Dict[str, Any]) -> bool:
    return r.get("record_type") == RECORD_TYPE


def is_area_clause(clause: str) -> bool:
    return bool(AREA_UNIT.search(clause or ""))


def _payload(r):
    return r.get("payload") if isinstance(r.get("payload"), dict) else {}


def _figure(v) -> Optional[str]:
    if v is None:
        return None
    f = float(v)
    return str(int(f)) if f.is_integer() else str(f)


def _row_track(r) -> Optional[str]:
    return _payload(r).get("track")


def figures_in_clause(clause: str, records: Sequence[Dict[str, Any]],
                      tracks: frozenset = frozenset()) -> Tuple[set, set]:
    """(area figures the clause may state, area figures it may not), for a
    clause stating an area. `tracks`: the drawing tracks the clause names
    (plan_search._track_claim) - none named, every track's rows count.

    THE ROWS THE CLAUSE IS ABOUT: those of the apartments it names (2A); of
    those, the room rows whose name it names ("the bedroom in 2A"), else the
    apartment rows. Naming no apartment, the rooms it names anywhere, else
    every row - for what it may NOT state only: a figure withheld for some
    apartment is never stated as an area of nothing in particular.

    Per row:  agrees      -> printed and computed (rounded) may be stated
              disagrees   -> the printed figure may not, nor the GROSS in its box
              refused     -> nothing added, nothing withheld: a printed figure
                             binds only as it did before (a record quotes it)
              no_printed  -> nothing (the computed figure is never added)
    A figure one track withholds is withheld, whatever another allows: two
    tracks that differ bind only a claim that names its set."""
    rows = [r for r in records or [] if is_area_record(r)]
    if tracks:
        rows = [r for r in rows if _row_track(r) in tracks]
    if not rows:
        return set(), set()
    low = (clause or "").lower()
    units = {m.group(1).upper() for m in _UNIT_REF.finditer(clause or "")}
    known = {str(r.get("unit")).upper() for r in rows if r.get("unit")}
    units &= known
    names = {(_payload(r).get("name") or "") for r in rows if _payload(r).get("scope") == ROOM}
    named = {n for n in names if n and n not in _GENERIC_NAMES and re.search(r"\b" + re.escape(n.lower()) + r"\b", low)}
    if units:
        scope = [r for r in rows if str(r.get("unit") or "").upper() in units]
        if named:
            scope = [r for r in scope if _payload(r).get("scope") == ROOM
                     and _payload(r).get("name") in named]
        else:
            scope = [r for r in scope if _payload(r).get("scope") == APARTMENT]
        decide = True
    elif named:
        scope = [r for r in rows if _payload(r).get("scope") == ROOM
                 and _payload(r).get("name") in named]
        decide = True
    else:
        scope, decide = rows, False
    allow, drop = set(), set()
    for r in scope:
        p = _payload(r)
        st = r.get("status")
        printed, computed = _figure(p.get("printed_sf")), p.get("computed_sf")
        if st == AGREES:
            if decide:
                allow.add(printed)
                allow.add(str(int(round(float(computed)))))
        elif st == DISAGREES:
            drop.add(printed)
            # GROSS is printed in the NET's box and never measured: the box
            # is what the region contradicts, so its GROSS is withheld too.
            drop.add(_figure(p.get("gross_printed_sf")))
        # refused / no_printed / an uncontradicted GROSS: nothing added and
        # nothing withheld - a printed figure binds only as it did before,
        # through a returned record that prints it (question 1, 2026-10-26).
    allow.discard(None)
    drop.discard(None)
    return allow - drop, drop


def _no_room_why(p: Dict[str, Any]) -> str:
    """Why a stored figure is no room's, of a reading made before its name was known to be none ("ROOF"); ""."""
    from lib.plan_room_names import why
    return why(p.get("name"), p.get("printed_sf"))


def stated_kind(r: Dict[str, Any]) -> Optional[str]:
    """How a stored area row is stated, when it is a printed figure nothing
    measured: "twice" (plan label and apartment table agree), "plan", "table",
    "refused" (label and table disagree), "no_area" (closets with no area printed), "not_room" (a figure that is no room
    of its own: left_out), else None - a measured row, or one
    refused for a reason of its own (its region, scale or room map)."""
    p = _payload(r)
    why, sb = str(p.get("why") or ""), list(p.get("stated_by") or [])
    if p.get("scope") != ROOM or r.get("status") != REFUSED:
        return None
    if p.get("closets"):
        return "no_area"
    if p.get("left_out") or _no_room_why(p):
        return "not_room"
    if p.get("name") in (NOT_WHOLE, NO_NAME):
        return "unread"
    if why.startswith("REFUSED"):
        return "refused"
    if sb == ["Light & Air table", "plan label"] and why.startswith("stated twice"):
        return "twice"
    if sb == ["plan label"]:
        return "plan"
    if sb == ["Light & Air table"]:
        return "table"
    if (not sb and p.get("computed_sf") is None and _figure(p.get("printed_sf"))
            and re.search(r"room map|different frames|do not close into rooms|rooms on this plan were not outlined", why)):
        return "plan"            # the earlier reader's stated rows: a label with no room map to check it
    return None


def _figs(v) -> str:
    vals = v if isinstance(v, (list, tuple)) else [v]
    return ", ".join(f"{x:g}" for x in sorted({float(a) for a in vals if a is not None}))


def stated_text(r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What a contractor reads for a stated row: {"kind", "figure", "sentence",
    "detail"} - the sentence says what is printed and where and that it is not
    measured; `detail` is the engineer's reason, which never leads a line."""
    kind = stated_kind(r)
    if kind is None:
        return None
    p = _payload(r)
    fig = _figure(p.get("printed_sf"))
    sv = p.get("stated_values") or {}
    if kind == "no_area":
        why = str(p.get("why") or "")
        return {"kind": kind, "figure": None, "sentence": f"{why[:1].upper()}{why[1:]}. In no total.", "detail": ""}
    if kind == "not_room":
        why = str(p.get("why") or "") if p.get("left_out") else _no_room_why(p)
        return {"kind": kind, "figure": float(fig) if fig else None, "sentence": f"Not counted as a room: {why}.", "detail": ""}
    if kind == "unread" and p.get("name") == NO_NAME:
        s = f"Not stated: {str(p.get('why') or '').split(';')[0].split(' [')[0]}. Not counted, not measured."
    elif kind == "unread":
        s = (f"Not stated: a figure of {fig} SF is printed here, but the room name above it could not be "
             "read whole. Not measured.")
    elif kind == "twice":
        s = f"Printed on the drawing: {fig} SF (plan label and apartment table agree). Not measured."
    elif kind == "plan":
        s = f"Printed on the plan: {fig} SF. Not measured."
    elif kind == "table":
        s = f"Printed in the apartment table: {fig} SF. Not measured."
    else:
        sb = list(p.get("stated_by") or [])
        if sb[:1] == ["plan label"]:
            s = (f"Not stated: the plan labels this room {_figs(sv.get('plan_label'))} SF, but the apartment "
                 f"table gives {_figs(sv.get('table'))} SF for a room of this name. Neither figure is used.")
        else:
            u = r.get("unit")
            s = (f"Not stated: the apartment table gives {('APT ' + str(u) + ' ') if u else ''}"
                 f"{_figs(sv.get('table'))} SF, but the plan's labels for this room say "
                 f"{_figs(sv.get('plan_label'))} SF. Neither figure is used.")
    if p.get("person_says"):                 # what a person answered about it (lib.plan_room_questions)
        s = f"{s} {p['person_says']}"
    return {"kind": kind, "figure": float(fig.replace(",", "")) if fig else None,
            "sentence": s, "detail": str(p.get("why") or "")}


def render_area_evidence(records: Sequence[Dict[str, Any]]) -> str:
    """The area rows as the model is shown them: per apartment and room, what
    is printed, what the region measures, and which figure may be stated."""
    rows = [r for r in records or [] if is_area_record(r)]
    if not rows:
        return ""
    lines = ["Areas (the area printed on the plan, checked against the region the plan "
             f"closes for it at its viewport's VERIFIED scale; within {AREA_TOL:.0%} they "
             "agree). State an area ONLY where a line below says it may be stated:"]

    def key(r):
        p = _payload(r)
        return (str(r.get("unit") or "~"), p.get("scope") != APARTMENT, p.get("name") or "",
                str(r.get("sheet_number") or ""), str(p.get("track") or ""))
    for r in sorted(rows, key=key):
        p = _payload(r)
        who = (f"{r.get('unit')}" if p.get("scope") == APARTMENT and r.get("unit")
               else f"{p.get('name')}" + (f" in {r.get('unit')}" if r.get("unit") else "")
               if p.get("scope") == ROOM else "an apartment the plan does not name")
        where = str(r.get("sheet_number") or "?")
        label = p.get("drawing_track_label") or ("the filed set" if p.get("track") in (None, "filed")
                                                 else p.get("track"))
        where = f"{where}, {label}"
        kind = "NET" if p.get("scope") == APARTMENT else "area"
        pr, cp = _figure(p.get("printed_sf")), p.get("computed_sf")
        scale = (p.get("viewport") or {}).get("note") or ""
        st = r.get("status")
        if st == AGREES:
            s = (f"{kind} {pr} sq ft printed; the region measures {cp} sq ft at {scale} "
                 f"(verified) - they agree ({p.get('diff_pct'):+.1f}%). May be stated: {pr}.")
        elif st == DISAGREES:
            s = (f"{kind} {pr} sq ft printed, but the region measures {cp} sq ft at {scale} "
                 f"({p.get('diff_pct'):+.1f}%) - they DISAGREE. State NEITHER figure; say the "
                 f"printed area and the drawn region disagree.")
        elif st == NO_PRINTED:
            s = ("no area is printed for it on this sheet. Its measured region is NOT "
                 "stated; say no area is printed.")
        else:
            s = (f"{kind} {pr} sq ft printed, not checked ({p.get('why')})." if pr else
                 f"no area can be measured ({p.get('why')}).")
        if p.get("gross_printed_sf") is not None:
            s += (f" GROSS {_figure(p.get('gross_printed_sf'))} sq ft is printed in the same box: "
                  + ("withheld with it." if st == DISAGREES else "not measured, not checked."))
        lines.append(f"- {who} [{where}]: {s}")
    return "\n".join(lines)


def withheld_note(quote: str, records: Sequence[Dict[str, Any]]) -> str:
    """A suffix for a quoted record line that prints an area the check
    withheld (its unit tag and the figure both in the quote), so the
    fallback render never repeats a withheld figure as if it stood."""
    q = quote or ""
    for r in records or []:
        if not is_area_record(r) or r.get("status") != DISAGREES or not r.get("unit"):
            continue
        fig = _figure(_payload(r).get("printed_sf"))
        if fig and re.search(r"(?<![\d.])" + re.escape(fig) + r"(?![\d])", q.replace(",", "")) \
                and re.search(r"(?<![A-Za-z0-9])" + re.escape(str(r["unit"])) + r"(?![A-Za-z0-9])", q):
            return (f" - the plan's drawn region for {r['unit']} measures "
                    f"{_payload(r).get('computed_sf')} sq ft: this printed area is not confirmed")
    return ""


__all__ = ["AREA_TOL", "RECORD_TYPE", "COLLECTION", "AREA_VERSION",
           "AGREES", "DISAGREES", "NO_PRINTED", "REFUSED", "APARTMENT", "ROOM",
           "PrintedArea", "printed_areas", "sf_figures", "names_under", "rest_of_the_figures", "is_a_whole", "same_figure", "once_each", "printed_room_labels", "light_air_rows", "stated_rooms", "wall_cells", "with_interior_walls",
           "region_area_sf", "region_viewport", "verdict", "floor_areas", "area_rows",
           "is_area_subject", "is_area_record", "is_area_clause", "figures_in_clause",
           "render_area_evidence", "withheld_note", "stated_kind", "stated_text", "join_thousands"]
