"""Which levels a sheet's TITLE names. One parser, no dependency on the deck, clash or takeoff code.

    parse("5TH-7TH FLOOR FRAMING PLAN")  ->  {"status": "named", "tokens": ["FLOOR_5", "FLOOR_6", "FLOOR_7"], ...}

`status`
    named     the title names levels we model; `tokens` lists them: FLOOR_n ascending, then ROOF, then BULKHEAD
    other     it names only a level we do not model (CELLAR, MEZZANINE, PENTHOUSE, a LOW ROOF): a correct "no floor"
    typical   a bare "TYPICAL FLOOR ...": it covers the floors no other sheet names (see `derive_typical`)
    unparsed  it clearly names a level but the words cannot be read into floors (a backwards range, a roof with an unknown
              qualifier, "2ND FLOOR TO ROOF"): `tokens` is [], and a caller must SAY so, never treat it as "no floors"
    none      it names no level at all (a schedule, a detail sheet)

The grammar (each rule has a test):
  * a floor is a suffixed ordinal (1ST, 2ND, FIRST ...) that is followed by FLOOR/FLR/FL/LEVEL, a plan word (FRAMING, PLAN,
    SLAB, STRUCTURAL), or a separator; or a number written right after the word FLOOR/LEVEL ("FLOORS 3 & 5-7", "LEVEL 02")
  * a number that is not one of those is NOT a floor: "BUILDING 1 - 6TH FLOOR", "TOWER 2", "PHASE 3 - ...", "AREA 4",
    "S-102", "EAST 176TH STREET" are not floors 1, 2, 3, 4
  * "," "&" "AND" "/" "+" list floors; "-" "TO" "THRU" "THROUGH" make an INCLUSIVE range whether the floor word is written
    once or on both ends ("2ND FLOOR THRU 6TH FLOOR", "2ND FL.-6TH FL.")
  * "(4TH-6TH SIMILAR)", "(4TH SIM.)", "TYP. 3RD-6TH" add those floors
  * PROPOSED or NEW between an ordinal and FLOOR is dropped; "TOP OF BULKHEAD" / "T.O. BULKHEAD" is BULKHEAD_TOP, a level of its
    own that is not modelled (status "other"), so it never competes with the BULKHEAD floor plan
  * ROOF is the main roof when nothing but a DESCRIBING word stands next to it (STRUCTURAL, TYPICAL, PARTIAL, MAIN, "AT ROOF",
    a plan word); BULKHEAD, LOW, UPPER, MECH, PENTHOUSE, ELEVATOR ... mean their OWN level; a word on neither list is "unparsed"
"""
from __future__ import annotations

import functools
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence

from lib import plan_floor_phrase as PHRASE

MAX_FLOOR = 99

_ORD_WORDS = {"FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4, "FIFTH": 5, "SIXTH": 6, "SEVENTH": 7, "EIGHTH": 8,
              "NINTH": 9, "TENTH": 10, "ELEVENTH": 11, "TWELFTH": 12, "THIRTEENTH": 13, "FOURTEENTH": 14, "FIFTEENTH": 15}

#: words that stand next to ROOF and describe it: it is still THE roof
DESCRIBING = frozenset({"STRUCTURAL", "TYPICAL", "TYP", "PARTIAL", "MAIN", "THE", "AT", "ON", "OVER", "OF", "FOR", "AND", "TOP",
                        "ENTIRE", "OVERALL", "NEW", "EXISTING", "PROPOSED", "ENLARGED", "FRAMING", "PLAN", "PLANS", "SLAB",
                        "DECK", "LEVEL", "FLOOR", "SIMILAR", "SIM", "ALL", "BUILDING", "SCHEDULE", "DETAILS", "DETAIL",
                        "SECTION", "SECTIONS", "AREA", "CONCRETE", "STEEL", "METAL", "FRAME", "EAST", "WEST", "NORTH", "SOUTH"})
#: words that make a roof (or floor) a DIFFERENT level from the one we model; it is named in `other_levels`, never asserted
OWN_LEVEL = frozenset({"LOW", "LOWER", "UPPER", "HIGH", "HIGHER", "MECH", "PENTHOUSE", "PH", "ELEVATOR", "ELEV",
                       "STAIR", "SETBACK", "TERRACE", "MEZZANINE", "MEZZ", "CELLAR", "BASEMENT", "ATTIC", "GROUND", "UNDERGROUND",
                       "SUB", "SUBCELLAR", "PIT", "PODIUM", "GARAGE", "AMENITY", "BALCONY", "CANOPY", "PARAPET", "TOWER",
                       "ROOFTOP"})
#: a word before ROOF that says it is ANOTHER building's roof (a name we cannot match to the section's levels)
NOT_THIS_ROOF = frozenset({"BUILDING", "BLDG", "WING", "ANNEX", "ADDITION", "PHASE", "AREA", "ZONE", "PART", "BLOCK", "HOUSE"})
#: a word before a number that numbers something other than a floor
NOT_FLOOR_NOUNS = frozenset({"BUILDING", "BLDG", "TOWER", "PHASE", "AREA", "UNIT", "WING", "ZONE", "PART", "SHEET", "TYPE", "NO",
                             "NUMBER", "ANNEX", "BLOCK", "LOT", "SECTION", "DETAIL", "GRID", "LINE", "SCHEME", "OPTION", "REV",
                             "REVISION", "BAY", "SUITE", "APT", "APARTMENT", "ROOM", "STAIR", "ELEVATOR", "SK"})
#: levels we do not model, named on their own
LEVEL_NOUNS = frozenset({"MEZZANINE", "PENTHOUSE", "PH", "UNDERGROUND"})        # the ones with a witness; GROUND, ATTIC ... are unparsed (CELLAR/BASEMENT/SUB-CELLAR are levels of their own: see the pre-pass)
#: words after a floor ordinal that keep it a floor
_AFTER_ORD = frozenset({"FRAMING", "STRUCTURAL", "SLAB", "PLAN", "PLANS", "SIMILAR", "SIM", "TYPICAL", "TYP", "FLOORS", "SLABS"})

# ---- pre-pass: every NUMBER must be explained. A recognised non-floor form becomes a sentinel; what is left is read by the
# floor grammar, and a number the grammar did not take is "unparsed" (never silently dropped, never guessed into a floor).
_LV = "\u00a7LV:"
_LB = "\u00a7LB:"
_OK, _DIM, _UNK = "\u00a7OK", "\u00a7DIM", "\u00a7UNK"
_STREET = r"(?:STREET|AVENUE|ROAD|BOULEVARD|PLACE|DRIVE|LANE|COURT|PARKWAY)"          # full words only: ST / PL / AVE are floors' neighbours too
_AFTER_SEP = re.compile(r"(?:[,&/+;-]|\bAND\b|\bTO\b|\bTHRU\b|\bTHROUGH\b)\s*$")


def _street(m):
    """A street address is a full form (ordinal + STREET/AVENUE/PLACE/ROAD ...) and never right after a list or range separator: there it
    is the next item of a list of floors, which the grammar then reads (and rejects, no FLOOR word)."""
    if _AFTER_SEP.search(m.string[:m.start()]):
        return m.group(0)
    return " " + _OK + " "


def _suffix(n: int) -> str:
    return "TH" if 10 <= n % 100 <= 20 else {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH")


#: a number written right after a level word or a floor list may BE a floor ("LEVEL 2 HR", "FLOOR 4-6 UNIT", "2ND, 3 BR"):
#: then it is not explained away, the title is unparsed
_AFTER_FLOORWORD = r"(?P<pre>)\b"
_AFTER_FLOORISH = re.compile(r"(?:\d|\d(?:ST|ND|RD|TH)|\bFLOORS?|\bLEVELS?|\bFLRS?|\bFL|\bLVLS?)\.?\s*(?:[-,&/+;]|\bTO\b|\bTHRU\b|\bTHROUGH\b|\bAND\b)?\s*$")


def _guard(m):
    before = m.string[:m.start()]
    if _AFTER_FLOORISH.search(before):
        return " " + _UNK + " "
    return " " + _OK + " "


#: THE MINIMAL PRE-PASS. Every form here has a witness in the 256 real titles of three projects (a street address, a page count, an
#: ordinal word, a mezzanine, a unit count, an inch dimension) or is a constant of the trade that a professional writes whatever
#: the projects at hand contain (FLOOR, LEVEL). The forms with NO witness are deleted, and a title that uses one is unparsed:
#: dates, scales, sheet numbers, letter-number labels (B1, P2, L2, 2A), FL / FLR / LVL abbreviations, roman numerals, STORY, ordinals
#: spelled past FIFTEENTH, cellar / basement levels, feet-inch and elevation dimensions, fire ratings, fractions.
#: "TOP OF BULKHEAD" / "T.O. BULKHEAD": the plan of the bulkhead's top, a level of its own and not the bulkhead floor. Closed:
#: these two spellings, directly before BULKHEAD. TOP OF anything else is not vocabulary and stays unread.
TOP_OF_BULKHEAD = re.compile(r"(?:\bTOP\s+OF\s+|\bT\.\s?O\.?\s?)BULKHEAD\b", re.I)

#: the elevator's and the stair's bulkhead are levels of their own, not the building's bulkhead. Closed: these words directly
#: before BULKHEAD, with the "ROOF" of that same bulkhead if printed.
OWN_BULKHEADS = (("ELEVATOR_BULKHEAD", re.compile(r"\b(?:ELEVATOR\b|ELEV\b\.?)\s*BULKHEADS?\b(?:\s+ROOF\b)?", re.I)),
                 ("STAIR_BULKHEAD", re.compile(r"\bSTAIRS?\b\s*BULKHEADS?\b(?:\s+ROOF\b)?", re.I)))

_BETWEEN = re.compile(r"\b(\d{1,2}(?:ST|ND|RD|TH)|" + "|".join(_ORD_WORDS) + r")\s+(?:PROPOSED|NEW)\s+(?=FLOORS?\b)")

_PRE = [
    (re.compile(r"[\u2013\u2014\u2212]"), "-"),
    (re.compile(r"@"), " AT "),
    # a street address: 4TH STREET, 2ND AVE
    (re.compile(r"\b\d{1,3}(?:ST|ND|RD|TH)\s+" + _STREET + r"\b"), _street),
    # ordinal words: FIRST..FIFTEENTH
    (re.compile(r"\b(" + "|".join(_ORD_WORDS) + r")\b"), lambda m: f" {_ORD_WORDS[m.group(1)]}{_suffix(_ORD_WORDS[m.group(1)])} "),
    # "1ST PROPOSED FLOOR PLAN": PROPOSED or NEW written between an ordinal and its FLOOR says nothing about which floor
    (_BETWEEN, r"\1 "),
    (TOP_OF_BULKHEAD, " \u00a7LV:BULKHEAD_TOP "),
    (OWN_BULKHEADS[0][1], " \u00a7LV:ELEVATOR_BULKHEAD "),
    (OWN_BULKHEADS[1][1], " \u00a7LV:STAIR_BULKHEAD "),
    (re.compile(r"\bMEZZ(?:ANINE)?\b\.?"), " \u00a7LV:MEZZANINE "),
    # CELLAR / BASEMENT / SUB-CELLAR: levels of their own, a constant of the trade (nearly every New York building has a cellar)
    (re.compile(r"\bSUB[- ]?CELLAR\b"), " \u00a7LV:SUBCELLAR "),
    (re.compile(r"\bCELLAR\b"), " \u00a7LV:CELLAR "),
    (re.compile(r"\bBASEMENT\b"), " \u00a7LV:BASEMENT "),
    # a page count
    (re.compile(r"\b(?:(?:SHEET|PAGE|PG|PART)\s+)?\d+\s+OF\s+\d+\b"), " " + _OK + " "),
    # a unit count
    (re.compile(_AFTER_FLOORWORD + r"\d+(?:\s|-)?(?:BEDROOMS?|BDRMS?|BR|BEDS?|BAYS?|UNITS?|APTS?|CARS?|STALLS?|SPACES?|PEOPLE|PERSON|"
                r"STORIES|STORY|STOREYS?|BLDGS?|BUILDINGS?)\b\.?"), _guard),
    # an inch dimension
    (re.compile(r"\b\d+(?:\s*-?\s*\d+/\d+)?\s*(?:[\"\u201d]|''|\bIN\b|\bINCH(?:ES)?\b|\bFT\b|\bFEET\b|\bSF\b|\bPSF\b|\bPSI\b|"
                r"\bKSI\b|\bMM\b|\bCM\b|\bLBS?\b|\bKIPS?\b|\bGA\b|\bDEG\b)\.?"), " " + _DIM + " "),
    # "1ST PROPOSED FLOOR PLAN": the floor to be built is the floor
    (re.compile(r"(?<=\d(?:ST|ND|RD|TH))\s+(?:PROPOSED|NEW)\s+(?=FLOORS?\b)"), " "),
    # level words -> FLOOR; LEVEL keeps its own family (LEVEL n may be FLOOR n-1 on a given building)
    (re.compile(r"\bFLOORS?\b"), " FLOOR "),
    (re.compile(r"\bLEVELS?\b"), " \u00a7LEVELW "),
]

_TOK = re.compile(
    r"(?P<ord>(?<![\d])\d{1,2})\s*(?P<suf>ST|ND|RD|TH)\b"
    r"|(?P<sent>\u00a7(?:OK|DIM|UNK|LV:[A-Z_0-9]+|LB:[A-Z_0-9]+))"
    r"|(?P<num>(?<![\d/])\d{1,2}(?![\d/'\"\u2019\u201d]|\.\d))"
    r"|(?P<floor>\bFLOOR\b|\u00a7LEVELW)"
    r"|(?P<roof>\bROOF\b)"
    r"|(?P<bulk>\bBULKHEADS?\b|\bBULKEAD\b)"
    r"|(?P<range>\b(?:THROUGH|THRU|TO)\b|-)"
    r"|(?P<list>,|;|&|\bAND\b|/|\+)"
    r"|(?P<lp>\()|(?P<rp>\))"
    r"|(?P<word>[A-Z]+)"
    r"|(?P<junk>[^\s.:'\"\u2019\u201c\u201d])")


MAX_TITLE = 200


def _tokens(title: Any) -> List[tuple]:
    if len(str(title or "")) > MAX_TITLE:
        return [("junk", "TOO_LONG")]
    t = re.sub(r"\s+", " ", _one_level(str(title or "").rstrip(COUNTS_IN_LEVELS)).replace("\u00a7", " ").upper()).strip()      # the internal sentinel is never input
    for rx, rep in _PRE:
        t = rx.sub(rep, t)
    out: List[tuple] = []
    for m in _TOK.finditer(t):
        k = m.lastgroup
        if m.group("ord") is not None:
            out.append(("ord", int(m.group("ord")), True))
        elif m.group("num") is not None:
            out.append(("ord", int(m.group("num")), False))
        elif k == "suf":
            continue
        elif k == "floor":
            out.append(("floor", "LEVEL" if m.group("floor").startswith("\u00a7") else "FLOOR"))
        elif k == "junk":
            out.append(("junk", m.group("junk")))   # a character no rule reads ("#", "*", "?"): never silently dropped
        elif k == "sent":
            v = m.group("sent")
            if v.startswith("\u00a7LV:"):
                out.append(("lvl", v[4:]))
            elif v.startswith("\u00a7LB:"):
                out.append(("lab", v[4:]))
            else:
                out.append(("sent", v[1:]))
        else:
            out.append((k, m.group(k)))
    return out


_SIM_WORDS = frozenset({"TYP", "TYPICAL", "SIM", "SIMILAR"})

#: THE CONTRACT. A title is "named" only if every WORD in it is here (or is read by a rule of the grammar below: an own-level word
#: next to ROOF/BULKHEAD, a level noun). The connectors (& AND , / - TO THRU THROUGH), the level words (FLOOR LEVEL FL LVL ROOF
#: BULKHEAD, ordinals, numbers) and the recognised non-floor forms (date, scale, sheet number, page count, fire rating,
#: dimension) are tokens of their own. Any other word ("EXCEPT", "SEE", "ABOVE", "OVER", "OF", "HAND", "AREA", "ZONE", "GRID",
#: "TYPE", "UNIT", "CORE", "PARKING", ...) can change what a number means, so the title is unparsed.
#: words that say what a plan is FOR (a site plan, a fire-separation plan, a life-safety plan). Vocabulary: they never change which
#: floors a title covers. purpose() reports them so a caller can prefer the plain floor plan of the same level.
PURPOSE_WORDS = frozenset({"SITE", "FIRE", "SEPARATION", "RATED", "SMOKE", "OCCUPANCY", "LIFE", "SAFETY", "EGRESS", "ACCESSIBILITY", "KEY"})


#: a plan split by wing: a closed set of area qualifiers. They never change the floor set; `area()` says the plan covers PART of the floor.
#: The single letters could be grid or unit labels, so they count only after a "-" at the very END of the title.
AREA_QUALIFIERS = frozenset({"NORTH", "SOUTH", "EAST", "WEST", "N", "S", "E", "W", "NE", "NW", "SE", "SW", "NORTHEAST", "NORTHWEST",
                             "SOUTHEAST", "SOUTHWEST"})
_AREA_LONG = frozenset(w for w in AREA_QUALIFIERS if len(w) > 1)

#: a closed set of words that, DIRECTLY before BULKHEAD, are part of that level (no floor, no change to the set)
BULKHEAD_QUALIFIERS = frozenset({"MECHANICAL", "MECH", "ELEVATOR", "ELEV", "STAIR"})

VOCABULARY = frozenset({
    "FRAMING", "PLAN", "PLANS", "STRUCTURAL", "SLAB", "SLABS", "FOUNDATION", "PARTIAL", "OVERALL", "ENLARGED", "TYPICAL", "TYP",
    "NEW", "PROPOSED", "EXISTING", "ARCHITECTURAL", "SIMILAR", "SIM", "MAIN", "CEILING", "CLG", "CEILINGS", "REFLECTED",
    "EDGE", "PT",
    # a trade or discipline names WHICH plan of a level it is; it never relates one level to another
    "PLUMBING", "MECHANICAL", "HVAC", "ELECTRICAL", "SPRINKLER", "STANDPIPE", "FIRE", "ALARM", "DOMESTIC", "WATER", "GAS",
    # a floor plan by the work it is drawn for: it is that floor's plan (plan_sheet_kind.preferred says which of several is used)
    "CONSTRUCTION", "PARTITION", "PARTITIONS", "DIMENSION", "DIMENSIONS", "DIMENSIONED",
    "SANITARY", "STORM", "SLEEVES", "SLEEVE", "ALTERNATE", "LIGHTING", "POWER", "PROTECTION", "DEMOLITION", "REINFORCING",
    "REINF", "LAYOUT", "FRMG", "PLN", "SUPPLY", "RETURN", "EXHAUST", "VENTILATION", "TELECOM", "DATA", "SECURITY"}) | PURPOSE_WORDS | _AREA_LONG



# ── WHAT IS SETTLED BEFORE A TITLE IS READ, FOR EVERY READER ────────────────
#
# One place, used by this parser and by plan_sheet_roles.title_levels, plan_takeoff_plain.floor_keys and
# plan_derive.title_ordinal: written ordinals 1 to 99 become digits, a "(SEE ...)" bracket is a reference and not a
# level, "PLAN & NOTES" / "PLAN AND DETAILS" (or schedules, legends) is a plan, and a "CONSTRUCTION PLAN" is a plan.
_WRITTEN = PHRASE.WRITTEN
_COMPOUND_RX = re.compile(r"\b(" + "|".join(PHRASE.TENS) + r")(?:\s*-\s*|\s+)?(" + "|".join(PHRASE.ONES) + r")\b", re.I)
_WRITTEN_RX = re.compile(r"\b(" + "|".join(_WRITTEN) + r")\b", re.I)
#: a bracket that opens with SEE and says what to see; a bare "(SEE)" is not a reference
_SEE_BRACKET = re.compile(r"[(\[]\s*SEE\b[^()\[\]]*?(?:\b(?:FLOORS?|PLANS?|NOTES?|DWGS?|DRAWINGS?|SHEETS?|DETAILS?)\b|\d)"
                          r"[^()\[\]]*[)\]]", re.I)
_PLAN_ENDING = re.compile(r"\b(PLANS?)\s*(?:&|\bAND\b|/|\+|,|\bW/|\bWITH\b)\s*(?:(?:GENERAL|KEY)\s+)?(?:NOTES?|DETAILS?|SCHEDULES?|LEGENDS?)"
                          r"(?:\s*(?:&|\bAND\b|,|/)\s*(?:NOTES?|DETAILS?|SCHEDULES?|LEGENDS?))*(?=\s*(?:$|[(\[]))", re.I)
_CONSTRUCTION = re.compile(r"\bCONSTRUCTION\s+(?=PLANS?\b)", re.I)
#: a numbered street is never a floor: "21ST STREET", "TWENTY-FIRST ST.", "71 ST AVENUE"
_NUMBERED_STREET = re.compile(r"\b(?:\d{1,3}\s?(?:ST|ND|RD|TH)|" + "|".join(_WRITTEN) + r")\s+"
                     r"(STREET|ST(?![A-Z])\.?|AVENUE|AVE(?![A-Z])\.?|ROAD|RD(?![A-Z])\.?|PLACE|PL\.|BOULEVARD|BLVD\.?|"
                     r"DRIVE|LANE|COURT|TERRACE|PARKWAY)", re.I)


def _unbracketed(title: Any) -> str:
    t = _SEE_BRACKET.sub(" ", str(title or ""))
    t = re.sub(r"\bTHRU\.", "THRU", t, flags=re.I)
    return _COMPOUND_RX.sub(lambda m: _digits(PHRASE.TENS[m.group(1).upper()] + PHRASE.ONES[m.group(2).upper()]), t)


def _no_streets(title: Any) -> str:
    """The title without its numbered streets, for a reader that only takes floors out of it (the title grammar reads a
    street itself). Right after a list or range separator it may be the next floor of the list: left as printed."""
    return _NUMBERED_STREET.sub(lambda m: m.group(0) if _AFTER_SEP.search(m.string[:m.start()]) else m.group(1),
                                _unbracketed(title))


def _digits(n: int) -> str:
    return f"{n}{_suffix(n)}"


def readable(title: Any, *, digits: bool = False) -> str:
    """The title as every reader reads it (see above). A written number this cannot read is left as it was printed.
    FIRST to FIFTEENTH are left written for this module's own grammar unless `digits`."""
    t = _no_streets(title) if digits else _unbracketed(title)
    if not floor_unknown(title):
        t = _WRITTEN_RX.sub(lambda m: _digits(_WRITTEN[m.group(1).upper()])
                            if digits or _WRITTEN[m.group(1).upper()] > 15 else m.group(1), t)
    t = _CONSTRUCTION.sub("", t)
    t = _PLAN_ENDING.sub(r"\1", t)
    t = PHRASE.floor_number(_of_the_job(t))
    return re.sub(r"[ \t]{2,}", " ", t).strip()


#: what a title says of the JOB and not of the drawing. The work on its rooms ("KITCHEN & BATHROOM RENOVATION"), before the plan or behind
#: it, unless it is work on part of the building or a demolition; behind the plan, the building's use ("- R-2 OCCUPANCY"), what is
#: also marked on it ("(SMOKE DETECTORS)"), or a count of one sheet
_WORK = (r"(?=[A-Z&/,\s]*\b(?:KITCHENS?|BATH(?:ROOM)?S?|TOILETS?|LAUNDRY|LOBBY|CORRIDORS?|STAIRS?|ROOMS?|STORES?)\b)"
         r"(?:(?!DEMO|PART|PHASE|AREA|ZONE|WINGS?\b|NORTH|SOUTH|EAST|WEST)[A-Z&/,]+\s+){0,6}"
         r"(?:RENOVATIONS?|ALTERATIONS?|REMODEL(?:ING)?|CONVERSION|REHABILITATION)")
_JOB = re.compile(r"(?<=\bPLAN)\s*[-:,(\s]\s*" + _WORK + r"\s*\)?\s*$"
                  r"|^\W*" + _WORK + r"\s*[-:]\s*(?=.*\bPLAN)"
                  r"|^\W*\d{1,3}[\s-]?(?:UNIT|FAMILY)\s+(?:RESIDENTIAL\s+|APARTMENT\s+)?(?:BUILDING|BLDG\.?|HOUSE|DWELLING|RESIDENCE)\s*[-:]\s*(?=.*\bFL.*\bPLAN)"
                  r"|(?<=\bPLAN)\s*[-:,(]\s*ACCESSIBLE\s+(?:UNITS|APARTMENTS)\s*\)?\s*$"
                  r"|(?<=\bPLAN)\s*[-:,(]\s*(?:(?:MIXED|RESIDENTIAL|COMMERCIAL|BUSINESS|[A-Z]-?\d)\s+OCCUPANCY|OCCUPANCY\s+(?:GROUP|CLASS)\s+"
                  r"[A-Z](?:-?\d)?)\s*\)?\s*$"
                  r"|[\s,(-]{0,4}\bUSE\s+GROUP\s+[A-Z](?:-?\d)?\b\s*\)?"
                  r"|(?<=\bPLAN)\s*[-:,(]\s*\d(?:\s*1/2)?[\s-]*(?:HRS?|HOURS?)\b\.?\s+(?:FIRE[\s-]+)?RATED\s+(?:WALLS?|PARTITIONS?|CONSTRUCTION)\s*\)?\s*$"
                  r"|(?<=\bPLAN)\s*(?:[-:,(]|W/|WITH\b)\s*SMOKE\s+(?:DETECTORS?|ALARMS?)\s*\)?\s*$"
                  r"|[\s,(-]{0,4}(?:\b(?:SHEET|SHT|PAGE|DWG|DRAWING)\.?\s*)?\b1\s+OF\s+1\b\s*\)?", re.I)
#: one site of a job of several, as BUILDING 2 is one building: "SITE 2 - 1ST FLOOR PLAN"
_ONE_SITE = re.compile(r"^\W*SITE\s*[-#]?\s*(?:\d{1,2}|[A-Z])\b\s*[-:,]\s*(?=.*\b(?:FL(?:OO)?R?S?|CELLAR|BASEMENT|ROOF)\b.*\bPLAN)", re.I)


#: what the name of a job or its street ends with. A compass word, SIDE, END, HALF or WING inside such a name is no part of a floor
_NAME_ENDS = (r"(?:STREET|AVENUE|AVE\.?|ROAD|RD\.?|BOULEVARD|BLVD\.?|PLACE|DRIVE|LANE|PARKWAY|HIGHWAY|SCHOOL|COLLEGE|ACADEMY|HOTEL|HOSPITAL|CHURCH|TEMPLE|"
              r"LIBRARY|CENT(?:ER|RE)|LOFTS|APARTMENTS|RESIDENCES|CONDOMINIUMS?|HOMES|HOUSES|TOWERS?|MANOR|VILLAGE|BUILDING|BLDG\.?|HOUSE)")
_COMPASS = r"(?:NORTH|SOUTH|EAST|WEST)(?:\s?-?\s?(?:EAST|WEST))?"
_NAME = (r"(?=[^:|()\n]*\b(?:NORTH|SOUTH|EAST|WEST|NORTHEAST|NORTHWEST|SOUTHEAST|SOUTHWEST|HALF|WING)\b)(?!(?:[^:|()\n]*\W)?" + _COMPASS + r"\s+WINGS?\b)"
         r"(?:(?!\b(?:FL(?:OO)?R?S?|LEVELS?|PLANS?|ROOF|CELLAR|BASEMENT|PART(?:IAL)?|ENLARGED|PHASE|AREA|ZONE|SECTOR|PORTION|OF)\b)[^:|()\n])*?\b" + _NAME_ENDS)
_NAMED_JOB = re.compile(r"^\W*" + _NAME + r"\s*(?:\s[-\u2013\u2014]\s*|[:|]\s*)(?=.*\b(?:FL(?:OO)?R?S?|LEVELS?|CELLAR|BASEMENT|ROOF|MEZZANINE|PENTHOUSE|BULKHEAD)\b)"
                        r"|(?<=\bPLAN)\s*[-\u2013\u2014:,(]\s*" + _NAME + r"\s*\)?\s*$", re.I)
#: which building of the job, by the compass: as BUILDING 2, it narrows no floor
_BUILDING_BY_COMPASS = re.compile(r"\b" + _COMPASS + r"\s+(?=(?:TOWER|BUILDING|BLDG|HOUSE)\b)|(?<=\bTOWER)\s+" + _COMPASS + r"\b(?!\s+(?:WING|SIDE|END|HALF|PART))"
                                  r"|(?<=\bBUILDING)\s+" + _COMPASS + r"\b(?!\s+(?:WING|SIDE|END|HALF|PART))", re.I)


def _of_the_job(t: str) -> str:
    """The title without what it says of the job; one too long to be a title is left as it is."""
    if len(t) > MAX_TITLE or not _A_FLOOR.search(t.upper()):
        return t
    return _ONE_SITE.sub("", _JOB.sub("", t))


def _no_job_name(t: str) -> str:
    """The title without the name of its job, its street or its tower, for a reader that asks what part of the floor is drawn."""
    return _BUILDING_BY_COMPASS.sub("", _NAMED_JOB.sub("", t)) if len(t) <= MAX_TITLE and _A_FLOOR.search(t.upper()) else t


def without_pointer(title: Any) -> str:
    """A floor plan's title without the note that points to another sheet: "3RD FLOOR PLAN SEE 1ST FLOOR FOR NOTES" is the third
    floor's plan. Only a pointer behind the title's own PLAN is taken off, and what it says of the floors is judged by `floors_read`."""
    t = str(title or "")
    m = re.search(r"\bPLANS?\b(\W+(?:SEE|REFER\s+TO)\b.*)$", t, re.I | re.S)
    return t[:m.start(1)] if m and _A_FLOOR.search(t[:m.start(1)].upper()) else t


def floor_unknown(title: Any) -> bool:
    """A written ordinal behind a word that makes it another number, or one that cannot be told ("HUNDRED FIRST",
    "TWNETY-FIRST"): never the last word on its own (plan_floor_phrase.not_a_number_word)."""
    t = _no_streets(title).upper()
    return any(PHRASE.not_a_number_word(t[:m.start()]) for m in _WRITTEN_RX.finditer(t))


def _read_chain(toks: Sequence[tuple], i: int, plain_ok: bool, mixed_ok: bool = False):
    """A chain of floors starting at toks[i] (an "ord"): (floors|None, next_index, valid). `floors` None: a range that cannot
    be read (backwards, past MAX_FLOOR)."""
    n = len(toks)
    vals: List[tuple] = []          # (value, is_range_to_this, suffixed)
    j = i
    pending_range = False
    plain_after_floor = plain_ok
    bad = False
    while j < n:
        k = toks[j][0]
        if k == "ord":
            suffixed = toks[j][2]
            prev_floor = j > 0 and toks[j - 1][0] == "floor"
            if not suffixed and not (plain_ok or plain_after_floor or prev_floor):
                break
            if not suffixed and not prev_floor and not mixed_ok and any(sf for _, _, sf in vals):
                break                  # "2ND & 4TH FLOORS & 12": a bare number after suffixed ordinals is not another floor
            v = toks[j][1]
            if not 1 <= v <= MAX_FLOOR:
                bad = True
            vals.append((v, pending_range, suffixed))
            pending_range = False
            j += 1
            if j < n and toks[j][0] == "floor":
                plain_after_floor = True
                j += 1
            k2 = j
            seps = []
            while k2 < n and toks[k2][0] in ("list", "range"):
                seps.append(toks[k2][0])
                k2 += 1
            if seps and k2 < n and (toks[k2][0] == "ord" or (toks[k2][0] == "floor" and k2 + 1 < n and toks[k2 + 1][0] == "ord")):
                if toks[k2][0] == "floor":
                    plain_after_floor = True
                    k2 += 1
                nxt = toks[k2]
                if not nxt[2] and not (plain_ok or plain_after_floor or toks[k2 - 1][0] == "floor"):
                    break
                pending_range = seps[-1] == "range" and len(seps) == 1
                j = k2
                continue
            break
        else:
            break
    if bad or not vals:
        return None, j, False
    out = {vals[0][0]}
    for idx in range(1, len(vals)):
        v, rng, _sf = vals[idx]
        if rng:
            if v < vals[idx - 1][0]:
                return None, j, False
            out |= set(range(vals[idx - 1][0], v + 1))
        else:
            out.add(v)
    return sorted(out), j, True


_LVL_ORDER = ["MEZZANINE", "CELLAR", "SUBCELLAR", "SUBBASEMENT", "BASEMENT", "LOWER_LEVEL"]


def _lvl_sort(name: str):
    base = name.split("_")[0] if name[:8] in ("BASEMENT", "PARKING_") and "_" in name else name
    return (name.split("_")[0], name)


# ── the closed GRAMMAR: exactly one floor expression per title ───────────────────────────────────────────────────────────
#: letters: O suffixed ordinal, N plain number, F floor word (attached to a number), R roof, K bulkhead, V own level, B label,
#: S range separator, C list separator, ( ), M SIMILAR/SIM, W anything else that is not a level (plan, purpose, trade, noise words)
_ITEM = r"(?:OF?(?:SOF?)?|[RKV])"                                     # a level, or a range of two ordinals
_NUMITEM = r"N(?:SN)?"
_EXPR = (r"(?:" + _ITEM + r"(?:C" + _ITEM + r")*"                      # a level, or a list of levels
         r"|F" + _NUMITEM + r"(?:C" + _NUMITEM + r")*(?:C[RKV])*"      # FLOORS 3 & 5-7 (& ROOF)
         r"|" + _NUMITEM + r"(?:C" + _NUMITEM + r")*F(?:C[RKV])*"      # 3 & 5 FLOORS, 3-7 FLOORS
         r"|FN(?:SFN)"                                                 # FLOOR 3 - FLOOR 7
         r"|F\(" + _NUMITEM + r"(?:C" + _NUMITEM + r")*\)"                      # FLOOR (3-7)
         r"|B)")
_STRICT = re.compile(_EXPR)                                           # SIMILAR clauses are deleted: no witness in the corpus


def _strict(toks: Sequence[tuple], nfloors: int = 0) -> Optional[str]:
    """None when the title holds EXACTLY ONE floor expression of the closed grammar, else the reason it does not."""
    n = len(toks)
    # an area qualifier (EAST ...) may appear at most once, and never inside a list or range of levels
    areas = [i for i, t in enumerate(toks) if t[0] == "word" and t[1] in AREA_QUALIFIERS]
    if len(areas) > 1:
        return "more than one area qualifier"
    for i in areas:
        for j in (i - 1, i + 1):
            if 0 <= j < n and toks[j][0] in ("list", "range") and toks[j] != ("range", "-"):
                return "an area qualifier inside a list"
    attached_f = set()
    for i, t in enumerate(toks):
        if t[0] == "floor" and ((i + 1 < n and toks[i + 1][0] == "ord") or (i > 0 and toks[i - 1][0] == "ord")
                                or (i + 2 < n and toks[i + 1][0] == "lp" and toks[i + 2][0] == "ord")):
            attached_f.add(i)
    letters: List[str] = []
    in_floor_chain = False                                     # "FLOORS 3RD-7TH": ordinals after a floor word are numbers of it
    for i, t in enumerate(toks):
        k = t[0]
        if k == "floor":
            in_floor_chain = i in attached_f and i + 1 < n and toks[i + 1][0] == "ord"
        elif k not in ("ord", "range", "list"):
            in_floor_chain = False
        if k == "ord":
            after_floor = in_floor_chain
            letters.append("N" if (not t[2] or after_floor) else "O")
        elif k == "floor":
            letters.append("F" if i in attached_f else "W")
        elif k == "roof":
            letters.append("q" if i > 0 and toks[i - 1][0] == "bulk" else "R")          # "BULKHEAD ROOF": the bulkhead's own roof
        elif k == "bulk":
            letters.append("K")
        elif k == "lvl":
            letters.append("V")
        elif k == "lab":
            letters.append("B")
        elif k == "range":
            letters.append("D" if t[1] == "-" else "S")        # D: a bare hyphen (may be a title separator), S: TO / THRU / THROUGH
        elif k == "list":
            if t[1] in ("&", "AND") and i > 0 and toks[i - 1][0] == "list" and toks[i - 1][1] == ",":
                letters.append("q")                                # the Oxford form "5TH, 6TH, & 7TH" (a placeholder keeps letters aligned with toks)
                continue
            letters.append("C")
        elif k == "lp":
            letters.append("(")
        elif k == "rp":
            letters.append(")")
        elif k == "word" and t[1] in BULKHEAD_QUALIFIERS and i + 1 < n and toks[i + 1][0] == "bulk":
            letters.append("q")                                # "MECHANICAL BULKHEAD": part of that level, adds nothing
        elif k == "word" and (t[1] in OWN_LEVEL or t[1] in LEVEL_NOUNS or t[1] == "AT"):
            nb = [toks[j][0] for j in (i - 1, i + 1) if 0 <= j < n]
            nl = [toks[j][0] for j in (i - 1, i + 1) if 0 <= j < n]
            letters.append("q" if any(x in ("roof", "bulk", "lvl") for x in nb)
                           else "V" if (t[1] in OWN_LEVEL and "list" in nl) else "W")   # "4TH FLOOR, PENTHOUSE, & BULKHEAD"
        elif k == "junk" or (k == "sent" and t[1] == "UNK"):
            return "a character or number that is not read"
        else:
            letters.append("W")
    typical = any(t[0] == "word" and t[1] in ("TYPICAL", "TYP") for t in toks)
    if typical and any(t[0] == "floor" and i not in attached_f for i, t in enumerate(toks)) and any(c in "ONRKVB" for c in letters):
        return "TYPICAL FLOOR beside a named level"                 # the typical floors would be dropped
    # a parenthesised group with no level in it is plain words
    s = list(letters)
    stack = []
    for i, c in enumerate(s):
        if c == "(":
            stack.append(i)
        elif c == ")" and stack:
            a = stack.pop()
            if not any(x in "ONFRKVB" for x in s[a + 1:i]):
                for j in range(a, i + 1):
                    s[j] = "W"
    s = [c for c in s if c != "q"]
    # segments: maximal runs of non-W letters; a segment holding a level is a floor expression
    segs: List[List[str]] = []
    cur: List[str] = []
    edges: List[tuple] = []
    start = 0
    for i, c in enumerate(s + ["W"]):
        if c == "W":
            if cur:
                segs.append(cur)
                edges.append((start > 0 and s[start - 1] == "W", i < len(s) and s[i] == "W"))
            cur = []
            start = i + 1
        else:
            cur.append(c)
    segs = [(g, e) for g, e in zip(segs, edges) if any(x in "ONRKVBF" for x in g)]
    if not segs:
        return None
    # a TYPICAL / TYP. word that stands before no level expression is a relation we do not model (the sheet is typical for floors
    # the title does not name): never dropped
    for i, t in enumerate(toks):
        if nfloors >= 2:
            break                                   # "5TH THRU 7TH FLOOR PLAN (TYPICAL)": typical for the floors the title names
        if t[0] == "word" and t[1] in ("TYP", "TYPICAL") and letters[i] == "W":
            j = i + 1
            while j < n and letters[j] in ("W", "q"):
                j += 1
            if j >= n or letters[j] not in "ONRKVBF":
                return "a TYPICAL word that names no level"
    if len(segs) > 1:
        return "more than one floor expression"
    g, (wl, wr) = segs[0]
    stripped_c = False
    if g and g[0] in "DC" and wl:
        stripped_c = stripped_c or g[0] == "C"
        g = g[1:]
    if g and g[-1] in "DC" and wr:
        stripped_c = stripped_c or g[-1] == "C"
        g = g[:-1]
    if typical and stripped_c:
        return "TYPICAL joined to a named level"
    if g and g[0] == "(" and g[-1] == ")" and "(" not in g[1:-1]:
        g = g[1:-1]
    if "D" in g:                                                  # a bare hyphen inside the expression is a range
        g = ["S" if x == "D" else x for x in g]
    if typical and (any(x in "VB" for x in g) or ("C" in g and any(x in "RKV" for x in g))):
        return "TYPICAL beside a named level"
    if not _STRICT.fullmatch("".join(g)):
        return "the floor expression is not one level, one list or one range"
    return None


def _gate(toks: Sequence[tuple], nfloors: int, other_level: bool) -> Optional[str]:
    """THE MINIMAL GRAMMAR, as one gate over a title that names a level: the reason it is not readable, or None. Every form it lets
    through has a witness in the real titles, or is a constant of the trade (FLOOR n, LEVEL n, nTH FLOOR, ROOF, BULKHEAD)."""
    n = len(toks)
    # "AT ROOF" / "@ ROOF" has no witness (ROOF itself has): deleted
    if any(t[0] == "word" and t[1] == "AT" for t in toks):
        return "the word AT (AT ROOF, AT BULKHEAD) has no witness"
    # SIMILAR clauses are deleted (no witness): "(4TH-6TH SIMILAR)", "(5TH SIM.)", "SIMILAR"
    if any(t[0] == "word" and t[1] in ("SIM", "SIMILAR") for t in toks):
        return "a SIMILAR clause"
    # a plain number is a floor only right after FLOOR / LEVEL and only as the title's one level ("FLOOR 3", "LEVEL 02")
    ords = [i for i, t in enumerate(toks) if t[0] == "ord"]
    plain = [i for i in ords if not toks[i][2]]
    if plain:
        if len(ords) != 1 or not (plain[0] > 0 and toks[plain[0] - 1][0] == "floor"):
            return "a plain number that is not the one level after FLOOR or LEVEL"
        if any(t[0] in ("roof", "bulk", "lvl", "lab") for t in toks) or other_level:
            return "a plain floor number beside another level"
    # every ordinal belongs to a chain that ends at a FLOOR word ("2ND/3RD FLOOR", "5TH THRU 7TH FLOOR") or follows one ("FLOOR (3RD)");
    # a bare ordinal ("2ND PLAN", "FRAMING PLAN - 2ND", "2ND & 3RD") has no witness
    def _chain(i: int) -> List[int]:
        """the indices of the ordinals of the chain that starts at ordinal i (separators: one list/range token, or the Oxford pair , &)"""
        out = [i]
        while True:
            e = out[-1]
            if e + 2 < n and toks[e + 1][0] in ("list", "range") and toks[e + 2][0] == "ord":
                out.append(e + 2)
            elif e + 3 < n and toks[e + 1][0] == "list" and toks[e + 2][0] == "list" and toks[e + 3][0] == "ord":
                out.append(e + 3)
            else:
                return out
    covered: set = set()
    for i, t in enumerate(toks):
        if t[0] != "ord" or not t[2] or i in covered:
            continue
        members = _chain(i)
        covered.update(members)
        e = members[-1]
        prev_floor = (i > 0 and toks[i - 1][0] == "floor") or (i > 1 and toks[i - 1][0] == "lp" and toks[i - 2][0] == "floor")
        if not (e + 1 < n and toks[e + 1][0] == "floor") and not prev_floor:
            return "an ordinal with no FLOOR word (2ND PLAN, FRAMING PLAN - 2ND)"
    # two levels of their own joined by a slash (BASEMENT/CELLAR) are two names for one level or two levels: not read
    for i, t in enumerate(toks):
        if t == ("list", "/") and 0 < i < n - 1 and toks[i - 1][0] == "lvl" and toks[i + 1][0] == "lvl":
            return "two levels of their own joined by a slash"
    # a list joins levels only with the separators a production declares (, & AND /): ";" and "+" between levels have none
    for i, t in enumerate(toks):
        if t[0] == "list" and t[1] in (";", "+") and 0 < i < n - 1 and all(
                x[0] in ("ord", "floor", "roof", "bulk", "lvl", "lab") or (x[0] == "word" and (x[1] in OWN_LEVEL or x[1] in LEVEL_NOUNS))
                for x in (toks[i - 1], toks[i + 1])):
            return "a list separator with no production (; or +) between levels"
    # FOUNDATION beside a list or range joins another level: never silently dropped
    for i, t in enumerate(toks):
        if t == ("word", "FOUNDATION") and any(0 <= j < n and toks[j][0] in ("list", "range") and toks[j] != ("range", "-") for j in (i - 1, i + 1)):
            return "FOUNDATION joined to another level"
    # one naming system: FLOOR family (2ND FLOOR, FLOOR 3) or LEVEL family (LEVEL 3); LEVEL n may be FLOOR n-1
    fams = set()
    for i, t in enumerate(toks):
        if t[0] != "floor":
            continue
        nxt = toks[i + 1] if i + 1 < n and toks[i + 1][0] == "ord" else (toks[i + 2] if i + 2 < n and toks[i + 1][0] == "lp"
                                                                           and toks[i + 2][0] == "ord" else None)
        prv = toks[i - 1] if i > 0 and toks[i - 1][0] == "ord" else None
        if nxt is not None or prv is not None:
            fams.add(t[1])
            if t[1] == "LEVEL" and (prv is not None or (nxt is not None and nxt[2])):
                return "a LEVEL written as an ordinal (2ND LEVEL)"
        elif t[1] == "LEVEL" and not ((i > 0 and toks[i - 1][0] == "lvl") or (i + 1 < n and toks[i + 1][0] == "lvl")):
            return "a LEVEL word that is not attached to a number"      # "2ND FLOOR LEVEL PLAN": the family is the word beside the number
    if len(fams) > 1:
        return "floors and levels named in two systems (FLOOR n and LEVEL n are offset by one on many buildings)"
    # TYPICAL / TYP.: only with two or more named floors (a prefix "TYP. 3RD-6TH" or a descriptor after them), never with one floor,
    # a roof, a bulkhead or a level of its own
    if any(t[0] == "word" and t[1] in ("TYP", "TYPICAL") for t in toks):
        if nfloors < 2 or any(t[0] in ("roof", "bulk", "lvl", "lab") for t in toks) or other_level:
            return "TYPICAL with fewer than two named floors, or beside a roof, bulkhead or level of its own"
    # an area qualifier is the LAST word of the title (after an optional hyphen); a single letter only after a hyphen
    for i, t in enumerate(toks):
        if t[0] == "word" and t[1] in AREA_QUALIFIERS:
            last = i == n - 1
            if not last or (len(t[1]) == 1 and not (i > 0 and toks[i - 1] == ("range", "-"))):
                return f"the word {t[1]} stands where an area qualifier is not read"
    # a bulkhead: only a closed-set qualifier directly before it, and no other level word in its clause
    for i, t in enumerate(toks):
        if t[0] != "bulk":
            continue
        a = i
        while a > 0 and toks[a - 1][0] != "list":
            a -= 1
        b = i + 1
        while b < n and toks[b][0] != "list":
            b += 1
        for j in range(a, b):
            w = toks[j]
            if w[0] == "word" and (w[1] in OWN_LEVEL or w[1] in LEVEL_NOUNS) and not (w[1] in BULKHEAD_QUALIFIERS and j == i - 1):
                if not (w[1] == "AT" and j == i - 1):
                    return f"the word {w[1]} stands beside a bulkhead and is not in the closed set"
    return None


#: a title that names a level in a form we do not read must never be "none" (no floors): these are those forms
_FLOORISH = re.compile(
    r"\b(?:SUB-?BASEMENT|GROUND|ATTIC|PODIUM)\b"
    r"|\b(?:LOWER|UPPER|STREET|TOP|SUB|GRADE)\s+(?:LEVELS?|FLOORS?)\b"
    r"|\b[A-Z]+(?:TEENTH|IETH)(?:[- ][A-Z]+)?\s+(?:FLOORS?|LEVELS?)\b|\b(?:TWENTY|THIRTY|FORTY|FIFTY)[- ][A-Z]+\s+(?:FLOORS?|LEVELS?)\b"
    r"|\b(?:[A-Z]+\s+)?STOR(?:Y|EY|IES)\b"
    r"|\b(?:L|B|P|FL|FLR|LVL)-?\d{1,2}\b"
    r"|\b\d{1,2}(?:ST|ND|RD|TH)?\.?\s*-?\s*(?:FLOORS?|FLRS?|FL|LEVELS?|LVLS?|ROOF)\b"
    r"|\b(?:FLOORS?|FLRS?|FL|LEVELS?|LVLS?)\.?\s*-?\s*(?:\d{1,2}|[IVX]{1,4})\b"
    r"|\b[BP]\s+LEVEL\b|\bLEVEL\s+[BP]-?\d\b")


#: appended to a title of which a line could not be read: it names no floor to any reader
TITLE_CUT = "(PART OF THE TITLE NOT READ)"


#: at the end of a title: every numbered plan of this set counts in LEVELS, so LEVEL 2 is this set's floor 2 (plan_sheet_kind.one_numbering).
#: It prints nothing and is never part of the title's words.
COUNTS_IN_LEVELS = "\u2060"
_ONE_ORD = re.compile(r"\b(?:\d{1,2}(?:ST|ND|RD|TH)|" + "|".join(_ORD_WORDS) + r")\b")
_NUM_WORDS = {w: i for i, w in enumerate(("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN", "ELEVEN", "TWELVE",
                                          "THIRTEEN", "FOURTEEN", "FIFTEEN"), 1)}
_ORD_LEVEL = re.compile(r"\b(?:(\d{1,2})(ST|ND|RD|TH)|(" + "|".join(_ORD_WORDS) + r"))\s+LEVEL\b(?!\s*\d)")
_LEVEL_WORDED = re.compile(r"\bLEVEL\s+(" + "|".join(sorted(_NUM_WORDS, key=len, reverse=True)) + r")\b")
_LEVEL_FLOOR = re.compile(r"\b(LEVEL\s+\d{1,2})\s+FLOOR(?=\s+(?:[A-Z]+\s+){0,2}PLANS?\b)")


def _one_level(title: str) -> str:
    """The other ways to print one LEVEL n: LEVEL TWO, 2ND LEVEL, SECOND LEVEL, LEVEL 2 FLOOR PLAN. Only a title that names that one level
    and no other number of a floor; everything else is left as it is printed."""
    t = title.upper()
    if "LEVEL" not in t:
        return title
    if len(_ONE_ORD.findall(t)) == 1 and not re.search(r"\bLEVEL\s+\d|\bLEVELS\b", t):
        t2 = _ORD_LEVEL.sub(lambda m: f"LEVEL {int(m.group(1)) if m.group(1) else _ORD_WORDS[m.group(3)]}", t)
        if t2 != t and (not (m := _ORD_LEVEL.search(t)).group(1) or _suffix(int(m.group(1))) == m.group(2)):
            t = t2
    elif not _ONE_ORD.search(t):
        t = _LEVEL_WORDED.sub(lambda m: f"LEVEL {_NUM_WORDS[m.group(1)]}", t)
    t = _LEVEL_FLOOR.sub(r"\1", t) if not _ONE_ORD.search(t) else t
    return title if t == title.upper() else t


def _parse(title: Any) -> Dict[str, Any]:
    """parse(): memoised on the title text (coverage, tokens_of and the callers each parse the same title); a copy is returned."""
    title = title if isinstance(title, str) else str(title or "")
    in_levels = title.endswith(COUNTS_IN_LEVELS)
    d = _parse_cached(_one_level(title.rstrip(COUNTS_IN_LEVELS)))
    if in_levels:
        d = dict(d, tokens=["FLOOR_" + t[6:] if t.startswith("LEVEL_") else t for t in d["tokens"]])
    return {**d, "tokens": list(d["tokens"]), "other_levels": list(d["other_levels"]), "unparsed": list(d["unparsed"]),
            "partial_tokens": list(d["partial_tokens"])}


def _attached_families(toks: Sequence[tuple]) -> set:
    """the family (FLOOR / LEVEL) of every floor word that is attached to a number; a word beside no number names nothing"""
    n = len(toks)
    out = set()
    for i, t in enumerate(toks):
        if t[0] == "floor" and ((i + 1 < n and toks[i + 1][0] == "ord") or (i > 0 and toks[i - 1][0] == "ord")
                                or (i + 2 < n and toks[i + 1][0] == "lp" and toks[i + 2][0] == "ord")):
            out.add(t[1])
    return out


def _parse_uncached(title: Any) -> Dict[str, Any]:
    if len(str(title or "")) > MAX_TITLE:
        return {"status": "unparsed", "tokens": [], "other_levels": [], "unparsed": ["title too long"], "partial_tokens": [], "production": None}
    title = str(title or "").replace("\u00a7", " ")
    toks = _tokens(title)
    floors: set = set()
    levels: set = set()
    roof = False
    bulk = False
    other: List[str] = []
    unparsed: List[str] = []
    typical = any(t[0] == "word" and t[1] in ("TYPICAL", "TYP") for t in toks)
    levelish = False
    consumed: set = set()
    n = len(toks)
    has_floor_word = any(t[0] == "floor" for t in toks)

    def own_in_clause(at: int) -> bool:
        """an own-level word (LOW, UPPER, PENTHOUSE ...) in the same clause as toks[at]; a clause ends at , & AND / +"""
        a = at
        while a > 0 and toks[a - 1][0] != "list":
            a -= 1
        b = at + 1
        while b < n and toks[b][0] != "list":
            b += 1
        return any((x[0] == "word" and x[1] in OWN_LEVEL) or x[0] == "lvl" for x in toks[a:b])

    def through_range(at: int) -> bool:
        """a range (-, TO, THRU) joins this level to another LEVEL: the levels between are not ours to list. "PLUMBING -
        UNDERGROUND PLAN" is a title separator, not a range."""
        def levelish_tok(x):
            return x[0] in ("ord", "floor", "lvl", "roof") or (x[0] == "word" and x[1] in LEVEL_NOUNS)
        if at >= 2 and toks[at - 1][0] == "range" and levelish_tok(toks[at - 2]):
            return True
        return at + 2 < n and toks[at + 1][0] == "range" and levelish_tok(toks[at + 2])

    labels: List[str] = []

    def own_adjacent_to_number(at: int) -> bool:
        """a level of its own written with an ordinal or number ("2ND CELLAR", "CELLAR LEVEL 2", "1ST MEZZANINE"): not modelled"""
        def numberish(j):
            if not 0 <= j < n:
                return False
            return toks[j][0] == "ord" or (toks[j][0] == "floor" and j + 1 < n and toks[j + 1][0] == "ord") \
                or (toks[j][0] == "floor" and j - 1 >= 0 and toks[j - 1][0] == "ord")
        return numberish(at - 1) or numberish(at + 1)

    def mark(a: int, b: int) -> None:
        consumed.update(range(a, b))

    i = 0
    while i < n:
        t = toks[i]
        k = t[0]
        if k == "sent":
            if t[1] == "UNK":
                unparsed.append("a number or word not readable as a level")
                levelish = True
            consumed.add(i)
            i += 1
            continue
        if k == "lvl":
            levelish = True
            levels.add(t[1])
            consumed.add(i)
            if own_adjacent_to_number(i):
                unparsed.append(f"{t[1]} written with a number")
            if through_range(i):
                unparsed.append(f"a range through {t[1]}")
            i += 1
            continue
        if k == "lab":
            levelish = True
            labels.append(t[1])
            consumed.add(i)
            i += 1
            continue
        if k == "ord":
            prev = toks[i - 1] if i > 0 else None
            q0 = i - 1 if (prev and prev[0] != "floor") else i - 2
            if q0 >= 2 and toks[q0][0] == "range" and toks[q0 - 1][0] == "word" and toks[q0 - 1][1] in _SIM_WORDS:
                unparsed.append("SIMILAR TO a floor")          # "SIMILAR TO 5TH" is a reference, not a list
            start_floor = prev is not None and prev[0] == "floor" and (i - 1) not in consumed
            lp_floor = (i > 1 and toks[i - 1][0] == "lp" and toks[i - 2][0] == "floor" and (i - 2) not in consumed)
            after_sim = False
            q = i - 1
            if q >= 0 and toks[q][0] == "lp":
                q -= 1
            if q >= 0 and toks[q][0] == "word" and toks[q][1] in _SIM_WORDS:
                after_sim = True
            if q >= 0 and toks[q][0] == "floor" and q - 1 >= 0 and toks[q - 1][0] == "word" and toks[q - 1][1] in _SIM_WORDS:
                after_sim = True
            if not t[2] and not (start_floor or lp_floor or after_sim):
                # "3-7 FLOORS", "3 & 5 FLOOR PLAN", "(3-5 SIM)": plain numbers that END at a floor word or are marked similar.
                # Never after a noun that numbers something else, never behind a skipped number.
                if prev and prev[0] == "word" and prev[1] in NOT_FLOOR_NOUNS:
                    consumed.add(i)
                    i += 1
                    continue
                got, j, ok = _read_chain(toks, i, plain_ok=True)
                tail_of_skipped = prev is not None and prev[0] in ("range", "list") and i > 1 and toks[i - 2][0] in ("ord", "sent", "lvl")
                sim_after = j < n and toks[j][0] == "word" and toks[j][1] in _SIM_WORDS
                if (got is not None and ok and not tail_of_skipped and not any(x[0] == "ord" and x[2] for x in toks[i:j])
                        and ((toks[j - 1][0] == "floor" and len(got) >= 2) or sim_after)):
                    floors |= set(got)
                    levelish = True
                    mark(i, j)
                    i = max(j, i + 1)
                    continue
                i += 1                    # left unconsumed: judged at the end
                continue
            got, j, ok = _read_chain(toks, i, plain_ok=(start_floor or lp_floor or after_sim), mixed_ok=after_sim)
            nxt = toks[j] if j < n else None
            follows_ok = (nxt is None or nxt[0] != "word" or nxt[1] in _AFTER_ORD
                          or (j > i and toks[j - 1][0] == "floor") or start_floor or lp_floor)
            if t[2] and nxt is not None and nxt[0] == "word" and nxt[1] not in _AFTER_ORD and toks[j - 1][0] != "floor":
                follows_ok = False
            levelish_before = levelish
            levelish = True
            # a floor's CEILING names no slab: "2ND FLOOR CEILING PLAN"
            ceiling = any(x[0] == "word" and x[1] in ("CEILING", "CLG", "CEILINGS") for x in toks[j:j + 2])
            if got is None:
                unparsed.append("range")
                mark(i, j)
            elif not follows_ok:
                if has_floor_word and any(x[0] == "floor" for x in toks[j:]):
                    unparsed.append("ordinal followed by " + str(nxt[1]))
                else:
                    levelish = levelish_before
                mark(i, j)
            elif ceiling:
                other.append("CEILING")
                mark(i, j)
            else:
                floors |= set(got)
                mark(i, j)
                # "2 - 4 1/2" TOPPING": a dimension joined to the chain by a separator might be floors; do not guess
                if (j + 1 < n and toks[j][0] in ("list", "range") and toks[j + 1][0] == "sent" and toks[j + 1][1] == "DIM"):
                    unparsed.append("a dimension joined to a floor list")
            i = max(j, i + 1)
            continue
        if k == "floor":
            if (i + 1 < n and toks[i + 1][0] == "ord") or (i + 2 < n and toks[i + 1][0] == "lp" and toks[i + 2][0] == "ord"):
                i += 1
                continue
            # a bare FLOOR word ("FLOOR PLAN") names nothing; "LEVEL 2A" is FLOOR + an explained token and is not readable
            if (i + 1 < n and toks[i + 1][0] == "sent") or (i > 0 and toks[i - 1][0] == "sent"):
                levelish = True
            i += 1
            continue
        if k == "roof":
            levelish = True
            prev = toks[i - 1] if i > 0 else None
            nxt = toks[i + 1] if i + 1 < n else None
            pw = prev[1] if prev and prev[0] == "word" else None
            nw = nxt[1] if nxt and nxt[0] == "word" else None
            if pw == "AT":
                consumed.add(i - 1)                                 # "FRAMING PLAN AT ROOF"
                if own_in_clause(i):
                    unparsed.append("a roof next to another level")
                else:
                    roof = True
            elif prev and prev[0] == "bulk":
                pass                                               # "BULKHEAD ROOF": the bulkhead's own
            elif (pw in OWN_LEVEL) or (prev and prev[0] == "lvl"):
                other.append(f"{pw or prev[1]} ROOF")
                consumed.add(i - 1)
            elif nw in OWN_LEVEL and nw not in ("TOWER",):
                other.append(f"ROOF {nw}")
                consumed.add(i + 1)
            elif pw == "MECHANICAL":
                other.append("MECHANICAL ROOF")                    # a mechanical roof is not THE roof
                consumed.add(i - 1)
            elif pw is not None and (pw in NOT_THIS_ROOF or len(pw) == 1):
                unparsed.append(f"{pw} ROOF")
            elif (nxt and nxt[0] == "ord") or (nxt and nxt[0] == "floor" and i + 2 < n and toks[i + 2][0] == "ord"):
                unparsed.append("ROOF LEVEL n")
            elif prev and prev[0] in ("floor", "ord"):
                unparsed.append("a floor roof")                    # "1ST FLOOR ROOF": the roof OF a floor, not the main roof
            elif prev and prev[0] == "range" and i > 1 and toks[i - 2][0] in ("ord", "floor", "lvl"):
                unparsed.append("range to roof")
            elif own_in_clause(i):
                unparsed.append("a roof next to another level")     # "ROOF (LOW)", "ROOF - UPPER": which roof?
            else:
                roof = True
            i += 1
            continue
        if k == "bulk":
            levelish = True
            bulk = True
            if i > 0 and toks[i - 1][0] == "word" and (toks[i - 1][1] in BULKHEAD_QUALIFIERS or toks[i - 1][1] == "AT"):
                consumed.add(i - 1)                                 # ELEVATOR BULKHEAD, AT BULKHEAD (the closed set only)
            i += 1
            continue
        if k == "word" and t[1] in LEVEL_NOUNS:
            other.append(t[1])
            consumed.add(i)
            if own_adjacent_to_number(i):
                unparsed.append(f"{t[1]} written with a number")
            if through_range(i):
                unparsed.append(f"a range through {t[1]}")
        i += 1
    # a letter-number label (B1, P2, L2) is a level only when nothing else in the title names a level
    if labels:
        if floors or levels or roof or bulk or other or len(labels) > 1 or any(x[0] == "floor" for x in toks) and False:
            unparsed.append("a label (" + labels[0] + ") next to another level")
        else:
            lab = labels[0]
            if lab.startswith("FLOOR_"):
                floors.add(int(lab.split("_")[1]))
            else:
                levels.add(lab)
    # every number is explained and every word is in the vocabulary: anything else can change what a number means
    if levelish or floors or levels or roof or bulk:
        for idx, tk in enumerate(toks):
            if tk[0] == "junk":
                unparsed.append(f"the character {tk[1]} is not read")
                break
            if tk[0] == "word" and tk[1] in PURPOSE_WORDS and any(0 <= j < len(toks) and toks[j][0] == "ord" for j in (idx - 1, idx + 1)):
                unparsed.append(f"the word {tk[1]} stands beside a number")
                break
            if (tk[0] == "word" and tk[1] in AREA_QUALIFIERS and len(tk[1]) == 1 and idx == len(toks) - 1 and idx >= 1
                    and toks[idx - 1] == ("range", "-")):
                continue                                           # "1ST FLOOR PLAN - E": a single letter only after a final hyphen
            if tk[0] == "word" and idx not in consumed and tk[1] not in VOCABULARY and tk[1] not in _SIM_WORDS:
                unparsed.append(f"the word {tk[1]} is not in the vocabulary")
                break
        for idx, tk in enumerate(toks):
            if tk[0] == "ord" and idx not in consumed:
                unparsed.append(f"an unexplained number {tk[1]}")
                break
    if "MECHANICAL ROOF" in other and (floors or levels or roof or bulk):
        unparsed.append("a mechanical roof beside another level")
    if (floors or levels or roof or bulk) and not unparsed:
        why = _gate(toks, len(floors), bool(other) or bool(levels))
        if why:
            unparsed.append(why)
    if (floors or levels or roof or bulk) and not unparsed:
        why = _strict(toks, len(floors))
        if why:
            unparsed.append(why)
    if (floors or levels or roof or bulk) and not unparsed and any(t[0] == "word" and t[1] in ("CEILING", "CLG", "CEILINGS") for t in toks):
        other.append("CEILING")                               # a ceiling plan names no slab, whatever the word order
        floors, levels, roof, bulk = set(), set(), False, False
    fam = "LEVEL" if _attached_families(toks) == {"LEVEL"} else "FLOOR"
    tokens = ([f"{fam}_{x}" for x in sorted(floors)] + (["ROOF"] if roof else []) + (["BULKHEAD"] if bulk else [])
              + sorted(levels, key=lambda x: (_LVL_ORDER.index(x) if x in _LVL_ORDER else 9, x)))
    production = None
    if tokens and not unparsed:
        production = _production(title, tokens)
        if production is None:
            unparsed.append("no declared production accepts this title")
    if unparsed:
        status, tokens_out = "unparsed", []
    elif tokens:
        status, tokens_out = "named", tokens
    elif other:
        status, tokens_out = "other", []
        if undeclared_forms(title):
            status = "unparsed"                  # a level of its own beside a form that is not read ("PH ... L4")
            unparsed.append("a level of its own beside a form that is not read")
    elif typical and has_floor_word:
        # TYPICAL FLOOR is a proposal for the storeys no plan names: every word must be vocabulary ("TYPICAL UPPER FLOOR" is some
        # of the floors, "TYPICAL TOWER FLOOR" another building's)
        if (any(t[0] == "word" and t[1] not in VOCABULARY and t[1] not in _SIM_WORDS for t in toks) or any(t[0] == "junk" for t in toks)
                or any(t[0] in ("ord", "sent") for t in toks)):
            status, tokens_out = "unparsed", []
        else:
            status, tokens_out = "typical", []
    elif levelish:
        status, tokens_out = "unparsed", []
    else:
        status, tokens_out = "none", []
        raw_up = str(title or "").upper()
        if any(t[0] == "ord" and t[2] for t in toks) and (re.search(r"\b\d{1,2}(?:ST|ND|RD|TH)\b", raw_up) or _role_core(title) == "plan" or len(raw_up.split()) <= 3):
            status = "unparsed"                  # an ordinal that no FLOOR word explains: never "no floors"
            unparsed.append("an ordinal with no FLOOR word")
        elif _FLOORISH.search(re.sub(r"\s+", " ", str(title or "").upper())):
            status = "unparsed"                  # it names a level in a form that is not read: never "no floors"
            unparsed.append("a level written in a form that is not read")
    return {"status": status, "tokens": tokens_out, "other_levels": sorted(set(other)), "unparsed": unparsed,
            "partial_tokens": tokens if unparsed else [], "production": production if status == "named" else None}


#: the productions that can ACCEPT a level expression: a title is "named" only when at least one of these matches it, and the result
#: carries their ids ("production"). Declared in PRODUCTIONS with their witness counts.
LEVEL_PRODUCTIONS = ("ordinal + FLOOR", "ordinal word + FLOOR", "range with a hyphen", "range with TO / THRU", "list with & / AND",
                     "list with commas", "list with /", "Oxford comma list", "ROOF", "BULKHEAD", "MEZZANINE", "CELLAR / BASEMENT / SUB-CELLAR (a level of its own, never a range end, never numbered)",
                     "PENTHOUSE / PH / UNDERGROUND", "FLOOR n / LEVEL n (the one level of the title)")


_LEVEL_RX: List[tuple] = []


def _production(title: Any, tokens: Sequence[str]) -> Optional[str]:
    if not _LEVEL_RX:
        # acceptance patterns: the witnessed patterns, widened so an ordinal WORD joins a list or range the way a numeral does
        wide = {
            "range with a hyphen": r"\b" + _ORDF + r"(?:\s*FLOORS?)?\s*-\s*" + _ORDF + r"\b",
            "list with commas": r"\b" + _ORDF + r"(?:\s*FLOORS?)?\s*,\s*" + _ORDF + r"\b",
            "list with /": r"\b" + _ORDF + r"(?:\s*FLOORS?)?\s*/\s*" + _ORDF + r"\b",
            "Oxford comma list": r",\s*(?:&|AND)\s*" + _ORDF + r"\b",
            "BULKHEAD": r"\bBULKH?EADS?\b",                      # the tokenizer reads the one misspelling a real title prints (BULKEAD)
        }
        _LEVEL_RX.extend((name, re.compile(wide.get(name, PRODUCTION_PATTERNS[name]))) for name in LEVEL_PRODUCTIONS)
    t = re.sub(r"[\u2010-\u2015\u2212]", "-", str(title or "").replace("\u00a7", " ").upper())
    t = _BETWEEN.sub(r"\1 ", re.sub(r"\s+", " ", t).strip())       # the form under "1ST PROPOSED FLOOR" is "1ST FLOOR"
    hit = [name for name, rx in _LEVEL_RX if rx.search(t)]
    # EVERY kind of level the title names needs a production of its own kind among the hits (a roof's production cannot accept a floor)
    floor_prods = {"ordinal + FLOOR", "ordinal word + FLOOR", "range with a hyphen", "range with TO / THRU", "list with & / AND", "list with commas",
                   "list with /", "Oxford comma list", "FLOOR n / LEVEL n (the one level of the title)"}
    cel = {n for n in LEVEL_PRODUCTIONS if n.startswith("CELLAR")}
    kinds = {"ROOF": {"ROOF"}, "BULKHEAD": {"BULKHEAD"}, "MEZZANINE": {"MEZZANINE"}, "CELLAR": cel, "BASEMENT": cel, "SUBCELLAR": cel}
    joins = floor_prods - {"ordinal + FLOOR", "ordinal word + FLOOR", "FLOOR n / LEVEL n (the one level of the title)"}
    if sum(1 for tk in tokens if tk.split("_")[0] in ("FLOOR", "LEVEL")) >= 2 and not (joins & set(hit)):
        return None                                  # two floors need a production that JOINS floors, not two single-level hits
    for tk in tokens:
        need = floor_prods if tk.split("_")[0] in ("FLOOR", "LEVEL") else kinds.get(tk)
        if need is not None and not (need & set(hit)):
            return None
    return "; ".join(hit) if hit else None


def same_floor(a: str, b: str) -> tuple:
    """(same | different | unknown, reason) for two level tokens. FLOOR n and LEVEL n are different naming systems and may be offset by
    one on a given building, so across the two families the answer is unknown and a caller refuses."""
    a, b = str(a), str(b)
    fa, fb = a.split("_")[0], b.split("_")[0]
    if {fa, fb} == {"FLOOR", "LEVEL"}:
        return "unknown", "levels and floors may be offset"
    return ("same", "") if a == b else ("different", "")


def _area(title: Any) -> Optional[str]:
    """The area qualifier of a title (EAST, NORTHWEST ...) when it is the LAST word of the title (after an optional hyphen), else None:
    "EAST 176TH STREET" is not an area. A single letter counts only after a hyphen. The plan covers only PART of the floor."""
    toks = _tokens(_no_job_name(str(title or "")))
    if not toks or toks[-1][0] != "word" or toks[-1][1] not in AREA_QUALIFIERS:
        return None
    if len(toks[-1][1]) == 1 and not (len(toks) >= 2 and toks[-2] == ("range", "-")):
        return None
    return toks[-1][1]


_parse_cached = functools.lru_cache(maxsize=4096)(_parse_uncached)


def _tokens_of(title: Any) -> List[str]:
    """The levels a title names, [] unless the title is fully read (status 'named')."""
    return list(parse(title)["tokens"])


_ROLE_NOUNS = [("section", r"\bSECTIONS?\b"), ("elevation", r"\bELEVATIONS?\b"), ("schedule", r"\bSCHEDULES?\b"),
               ("detail", r"\bDETAILS?\b"), ("notes", r"\bNOTES?\b"), ("diagram", r"\bDIAGRAMS?\b|\bRISERS?\b"),
               ("other", r"\bLEGENDS?\b|\bINDEX\b|\bCOVER\b|\bGENERAL\b")]
_PLANISH = frozenset({"PLAN", "PLANS"})
_PLANISH_2 = frozenset({"FRAMING", "STRUCTURAL", "REINFORCING", "REINF", "LAYOUT", "SLAB", "SLABS", "PT", "FOUNDATION"})


def _purpose(title: Any) -> str:
    """"secondary" when the title says what the plan is for (FIRE SEPARATION, LIFE SAFETY, SMOKE, OCCUPANCY, EGRESS, ACCESSIBILITY, KEY, or a SITE plan with no floor), else "primary". SITE joined with a floor is primary.
    It never changes which floors the title covers; a caller that pairs a sheet with the plan of a level prefers a primary one."""
    words = set(re.findall(r"[A-Z]+", str(title or "")[:MAX_TITLE].upper()))
    found = words & PURPOSE_WORDS
    if not found:
        return "primary"
    if found == {"SITE"}:
        # a sheet that joins a floor with SITE draws the whole floor plus the site (ruling): primary. A bare SITE PLAN is not a floor plan.
        p = parse(title)
        return "primary" if p["status"] == "named" and any(t.startswith("FLOOR_") or t == "ROOF" for t in p["tokens"]) else "secondary"
    return "secondary"


def _role_core(title: Any) -> Optional[str]:
    """the part of sheet_role that reads only the words of the title (never the levels it names); None when the title needs the level reading.
    parse() uses this and never sheet_role(), so the two cannot call each other."""
    t = re.sub(r"\bFRMG\b", "FRAMING", re.sub(r"\bPLN\b", "PLAN", re.sub(r"\s+", " ", str(title or "")[:MAX_TITLE].upper()).strip()))
    words = set(re.findall(r"[A-Z]+", t))
    mod = re.search(r"\bPLANS?\s+(DETAIL|SECTION|ELEVATION|SCHEDULE|NOTE|DIAGRAM)S?\b", t)
    if mod:
        return mod.group(1).lower()                    # PLAN used as a modifier of the head noun ("PLAN DETAILS")
    if words & _PLANISH:
        return "plan"
    for role, rx in _ROLE_NOUNS:
        if re.search(rx, t):
            return role
    if words & _PLANISH_2:
        return "plan"
    return None


def _sheet_role(title: Any) -> str:
    """What kind of sheet a title is, by ONE rule (the deck, the clash and the takeoff code share it):
      "plan"     it says PLAN / FRAMING ("FRAMING PLAN & DETAILS" is a plan), or a structural plan form (STRUCTURAL, REINFORCING,
                 PT LAYOUT, SLAB, FOUNDATION) with no section/detail/schedule noun, or only a level ("LEVEL 3", "2ND FLOOR")
      section / elevation / schedule / detail / notes / diagram   the first such noun when there is no PLAN word
      "unsure"   it names a level but also words we do not know: a caller treats it as a plan it cannot place (never "other")
      "other"    it names no level and says nothing of a plan"""
    core = _role_core(title)
    if core is not None:
        return core
    t = re.sub(r"\bFRMG\b", "FRAMING", re.sub(r"\bPLN\b", "PLAN", re.sub(r"\s+", " ", str(title or "")[:MAX_TITLE].upper()).strip()))
    words = set(re.findall(r"[A-Z]+", t))
    p = parse(t)
    if p["status"] in ("named", "typical", "other", "unparsed"):
        rest = [w for w in re.findall(r"[A-Z]+", re.sub(r"\d+(?:ST|ND|RD|TH)|\d+", " ", t))]
        known = {"FLOOR", "FLOORS", "FLR", "FL", "LEVEL", "LEVELS", "LVL", "ROOF", "TYP", "TYPICAL", "THRU", "THROUGH", "TO", "AND", "FIRST",
                 "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH", "EIGHTH", "NINTH", "TENTH", "BULKHEAD", "MEZZANINE", "SIM",
                 "SIMILAR", "MEZZ", "CELLAR", "BASEMENT", "PENTHOUSE", "GROUND", "L", "B", "P", "PH", "II", "III", "IV"}
        return "plan" if all(w in known for w in rest) and p["status"] != "unparsed" else "unsure"
    return "other"


def derive_typical(parsed: Dict[Any, Dict[str, Any]], storey_tokens: Iterable[str],
                   counts: Optional[Iterable[Any]] = None) -> Dict[Any, Optional[List[str]]]:
    """A PROPOSAL, never an answer. For every sheet whose title is a bare TYPICAL FLOOR: the storeys no other sheet names
    individually, or None when that cannot be derived (every storey is named elsewhere, or nothing is named elsewhere).
    `parsed`: key -> parse(title). `counts`: the keys that may count as "naming" a floor (framing/slab PLANS only: a section or
    a schedule that mentions floors 1-3 does not make them somebody else's); default every key. A caller must ASK about the
    proposed floors (with the typical sheet's picture) and never let a derived floor settle a height by itself."""
    storeys = [t for t in storey_tokens if str(t).startswith("FLOOR_")]
    allow = None if counts is None else set(counts)
    named = set()
    for key, p in parsed.items():
        if p["status"] == "named" and (allow is None or key in allow):
            named |= {t for t in p["tokens"] if t.startswith("FLOOR_")}
    left = [t for t in storeys if t not in named]
    out: Dict[Any, Optional[List[str]]] = {}
    for key, p in parsed.items():
        if p["status"] == "typical":
            out[key] = left if (left and named) else None
    return out


# ── THE PRODUCTIONS: every form the module reads, with the number of the 256 real titles (three projects) that contain it ────────────
_ORDW = "FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH|THIRTEENTH|FOURTEENTH|FIFTEENTH"
_ORDF = r"(?:\d{1,2}(?:ST|ND|RD|TH)|" + _ORDW + r")"
#: name -> (titles of the corpus that contain it, why it is kept when that is 0). A form NOT here is deleted: a title that uses it is unparsed.
PRODUCTIONS: Dict[str, tuple] = {
    "ordinal + FLOOR": (43, "witnessed"),
    "ordinal word + FLOOR": (24, "witnessed"),
    "range with a hyphen": (2, "witnessed"),
    "range with TO / THRU": (4, "witnessed"),
    "list with & / AND": (3, "witnessed"),
    "list with commas": (3, "witnessed"),
    "list with /": (1, "witnessed"),
    "Oxford comma list": (1, "witnessed"),
    "ROOF": (15, "witnessed"),
    "BULKHEAD": (5, "witnessed"),
    "closed-set qualifier before BULKHEAD": (1, "witnessed"),
    "MEZZANINE": (7, "witnessed"),
    "CELLAR / BASEMENT / SUB-CELLAR (a level of its own, never a range end, never numbered)": (0, "a constant of the trade: nearly every New York building has a cellar"),
    "PENTHOUSE / PH / UNDERGROUND": (6, "witnessed"),
    "purpose word": (32, "witnessed"),
    "TYP. beside two or more floors": (11, "witnessed"),
    "MECHANICAL ROOF (a level of its own)": (1, "witnessed"),
    "CEILING plan": (3, "witnessed"),
    "street address": (1, "witnessed"),
    "page count (n OF m)": (6, "witnessed"),
    "unit count": (1, "witnessed"),
    "inch dimension": (1, "witnessed"),
    "FLOOR n / LEVEL n (the one level of the title)": (0, "a professional writes LEVEL 2 FRAMING PLAN constantly; it is read only as the title's single level, never in a list or range"),
    "bare TYPICAL FLOOR": (0, "a professional writes TYPICAL FLOOR PLAN constantly; it names no floor itself and only ever proposes floors that a caller must ask about"),
    "area qualifier as the last word": (0, "plans split by wing are routine; the qualifier only makes coverage partial and is read only as the last word"),
    "PARTIAL / ENLARGED word": (0, "a professional writes PARTIAL and ENLARGED plans constantly; the words only ever make coverage partial"),
}
PRODUCTION_PATTERNS: Dict[str, str] = {
    "ordinal + FLOOR": r"\b\d{1,2}(?:ST|ND|RD|TH)\.?\s*FLOORS?\b",
    "ordinal word + FLOOR": r"\b(?:" + _ORDW + r")\s+FLOORS?\b",
    "range with a hyphen": r"\b\d{1,2}(?:ST|ND|RD|TH)(?:\s*FLOORS?)?\s*-\s*\d{1,2}(?:ST|ND|RD|TH)\b",
    "range with TO / THRU": r"\b" + _ORDF + r"(?:\s+FLOORS?)?\s+(?:TO|THRU|THROUGH)\s+" + _ORDF + r"\b",
    "list with & / AND": r"\b" + _ORDF + r"(?:\s+FLOORS?)?\s*(?:&|\bAND\b)\s*" + _ORDF + r"\b",
    "list with commas": r"\b\d{1,2}(?:ST|ND|RD|TH)\s*,\s*\d{1,2}(?:ST|ND|RD|TH)\b",
    "list with /": r"\b\d{1,2}(?:ST|ND|RD|TH)\s*/\s*\d{1,2}(?:ST|ND|RD|TH)\b",
    "Oxford comma list": r",\s*(?:&|AND)\s*\d{1,2}(?:ST|ND|RD|TH)\b",
    "ROOF": r"\bROOF\b",
    "BULKHEAD": r"\bBULKHEADS?\b",
    "closed-set qualifier before BULKHEAD": r"\b(?:MECHANICAL|MECH|ELEVATOR|ELEV|STAIR)\s+BULKHEAD\b",
    "MEZZANINE": r"\bMEZZ(?:ANINE)?\b",
    "CELLAR / BASEMENT / SUB-CELLAR (a level of its own, never a range end, never numbered)": r"\b(?:SUB[- ]?CELLAR|CELLAR|BASEMENT)\b",
    "PENTHOUSE / PH / UNDERGROUND": r"\b(?:PENTHOUSE|PH|UNDERGROUND)\b",
    "purpose word": r"\b(?:" + "|".join(sorted(PURPOSE_WORDS)) + r")\b",
    "TYP. beside two or more floors": r"\bTYP(?:ICAL)?\b",
    "MECHANICAL ROOF (a level of its own)": r"\bMECHANICAL\s+ROOF\b",
    "CEILING plan": r"\b(?:CEILINGS?|CLG)\b",
    "street address": r"\b\d{1,3}(?:ST|ND|RD|TH)\s+(?:STREET|AVENUE|ROAD)\b",
    "page count (n OF m)": r"\b\d+\s+OF\s+\d+\b",
    "unit count": r"\b\d+[\s-]?(?:BEDROOMS?|BDRMS?|BR|BEDS?|BAYS?|UNITS?|APTS?|CARS?|STALLS?|SPACES?|PEOPLE|PERSON|STORIES|STORY|STOREYS?|BLDGS?|BUILDINGS?)\b",
    "inch dimension": r"\b\d+(?:\s*-?\s*\d+/\d+)?\s*(?:[\"\u201d]|''|\bIN\b|\bINCH(?:ES)?\b|\bFT\b|\bFEET\b|\bSF\b|\bPSF\b|\bPSI\b)",
    "FLOOR n / LEVEL n (the one level of the title)": r"\b(?:FLOORS?|LEVELS?)[\s.]*\d{1,2}(?!\d|ST|ND|RD|TH)",
    "bare TYPICAL FLOOR": r"\bTYP(?:ICAL)?\.?\s+FLOORS?\b",
    "area qualifier as the last word": r"[-\s](?:" + "|".join(sorted(AREA_QUALIFIERS)) + r")$",
    "PARTIAL / ENLARGED word": r"\b(?:PARTIAL|ENLARGED)\b",
}
#: forms that were READ before and have no witness: detected on the raw title so a test can prove none of them is in a named title
_DELETED_FORMS = {
    "ordinal + FL/FLR": r"\b\d{1,2}(?:ST|ND|RD|TH)\.?\s*(?:FLRS?|FL)\b",
    "ordinal + LEVEL/LVL": r"\b(?:\d{1,2}(?:ST|ND|RD|TH)|" + _ORDW + r")\.?\s*(?:LEVELS?|LVLS?)\b",
    "STORY": r"\bSTOR(?:Y|EY|IES)\b",
    "FL n / FLR n / LVL n": r"\b(?:FLRS?|FL|LVLS?)\.?\s*-?\s*\d",
    "L n": r"\bL-?0?\d{1,2}\b",
    "roman numeral": r"\b(?:FLOORS?|LEVELS?|FLR|FL|LVL)\.?\s*-?\s*(?:XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)\b",
    "B1/P1 label": r"\b[BP]-?\d\b",
    "bare-number list": r"(?<![A-Z\d])\d{1,2}\s*(?:FLOORS?|FLRS?|FL)\b|\b(?:FLOORS?|LEVELS?)\s*\d{1,2}\s*(?:[-&,/+]|TO\b|THRU\b|AND\b)",
    "FLOOR n/m": r"\b(?:FLOORS?|LEVELS?)\s*\d{1,2}\s*/\s*\d",
    "SIMILAR clause": r"\bSIM(?:ILAR)?\b",
    "date": r"\b\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*(?:\d{4}|\d{2})\b",
    "scale": r"\d\s*[\"']?\s*=\s*\d",
    "sheet number": r"\b[A-Z]{1,3}-\d{1,3}(?:\.\d{1,2})?\b",
    "cellar/basement level": r"\b(?:SUB-?BASEMENT|GROUND|ATTIC|PODIUM)\b",
    "AT ROOF": r"\bAT\s+(?:ROOF|BULKHEAD)\b|@",
}


def undeclared_forms(title: Any) -> List[str]:
    """The deleted forms (no witness in the corpus) a title contains; a title that is read as named must have none."""
    t = re.sub(r"\s+", " ", _one_level(str(title or "").rstrip(COUNTS_IN_LEVELS)).upper()).strip()
    return [name for name, rx in _DELETED_FORMS.items() if re.search(rx, t)]


#: a drawing of PART of a floor. A CLOSED list: a direction, a wing, a half; AREA, ZONE, PART, BLOCK, PHASE or UNIT with a
#: letter or number of its own; PARTIAL, ENLARGED. "AMENITY AREA", "NET AREA" name no part. What only looks like one (an
#: area schedule, a flood zone, a block wall, a tax block) is taken out first.
_NO_PART = re.compile(
    r"\bBLOCK\s*[:#]?\s*\d+\W+(?:AND\s+)?LOTS?\b|\b(?:FLOOR|FLOOD)\s+(?:AREAS?|ZONES?)\b(?!\s+[\x27\x22]?[A-Z0-9]\b)|\bWING\s+WALLS?\b"
    r"|\bZONE\s+[RCM]\d{1,2}[A-Z]?\b|\b(?:STREET|ST|AVENUE|AVE|ROAD|RD|PLACE|PL|BOULEVARD|BLVD)\b\.?,?\s+[NS]\.?\s?[EW]\b\.?"
    r"|\b[NS]\.?\s?[EW]\b\.?\s+(?=\d{1,3}(?:ST|ND|RD|TH)?\s+(?:STREET|ST|AVENUE|AVE|ROAD|RD|PLACE|PL|BOULEVARD|BLVD)\b)"
    r"|\bAREA\s+(?:DRAINS?|SCHEDULES?|CALC[A-Z]*|TABLES?|TABULATIONS?|DIAGRAMS?)\b|\bHALF\s+(?:BATHS?|HEIGHT|SIZE|SCALE)\b")
_DIRECTION = r"(?:NORTH|SOUTH|EAST|WEST)(?:\s?-?\s?(?:EAST|WEST))?"
_LABEL = r"['\"\u2018\u2019\u201c\u201d]?(?:[A-Z]|\d{1,2}(?![\d,.])[A-Z]?|[A-Z]\d{1,2}|II|III|IV|ONE|TWO|THREE)\b"
#: what may stand between a floor or a room and its PLAN: the trade that draws it
_TRADES = (r"(?:HVAC|MECHANICAL|PLUMBING|SPRINKLER|ELECTRICAL|FRAMING|FLOOR|DUCTWORK|PIPING|SANITARY|DOMESTIC|WATER|WASTE|VENT|GAS|STORM|SLAB|"
           r"STRUCTURAL|DIMENSION|CONSTRUCTION|PARTITION|LIGHTING|POWER)")
_PART_OF = re.compile(
    r"\b(?:WINGS?|HALF|HALVES|SECTORS?|QUADRANT|QUAD|PORTION|SEGMENT|PARTIAL|ENLARGED|BLOW-?UP)\b"
    r"|^\W*(?:PART\.?|PT\.)\s+(?:OF\s+)?(?=(?:THE\s+)?(?:\d|FL|[A-Z]+\s+(?:FL|PLAN)))|\bPART\.?\s+(?:" + _TRADES + r"\s+)*PLANS?\b"
    r"|(?<=\bPLAN)\s*[-:,(]\s*(?:PART\.?|PERIMETER)\s*\)?\s*$|(?<=\bPLAN)\s*\(?\s*[A-H]\s+OF\s+[A-H]\b"
    r"|\bFL(?:OO)?R?\b\.?\s+(?:\d{1,2}\s+)?" + _DIRECTION + r"\s+(?:" + _TRADES + r"\s+)*PLANS?\b"
    r"|\b" + _DIRECTION + r"\s+OF\s+(?:(?:(?:COLUMN|COL\.?|GRID)\s+)?LINE|GRID|(?:EXPANSION|SEISMIC|BUILDING)\s+JOINT)\b"
    r"|(?<=\bPLAN)\s*[-:,(]?\s*ENLARGEMENTS?\b|(?<=\bPLAN)\s+AT\s+(?:ENTRANCE|ELEVATORS?|STAIRS?|LOBBY|CORE)\b"
    r"|(?<=\bPLAN)\s*[-:,(]?\s*[\x22\x27\u2018\u201c][A-H][\x22\x27\u2019\u201d]|^\W*(?:LARGE|(?:3/8|1/2|3/4|1)\s*[\"\u201d\u2033])[\s-]+SCALE\b"
    r"|\b(?:" + _DIRECTION + r"|[NS]\.?[EW]\.?|LEFT|RIGHT|FRONT|REAR)\s+(?:CORNER|ANNEX)\b|(?<=\bPLAN)\s*[-:,(]\s*(?:UPPER|LOWER)\s+(?:LEFT|RIGHT)\b"
    r"|(?<=\bPLAN)\s*[-,(]\s*(?:1/2|2/2|[1-3]/3|[1-4]/4)\s*\)?\s*$|(?<=\bPLAN)\s*[-:,(]\s*(?:TENANT|SEG\.?)\s+" + _LABEL + r"\s*\)?\s*$"
    r"|(?<=\bPLAN)\s*[-:,(]\s*(?:FRONT|REAR|LEFT|RIGHT|CENTRAL|CENTER|MIDDLE|SIDE\s+[A-Z\d])\s*\)?\s*$"
    # a room and nothing else of the floor; "FOR REFERENCE ONLY" is a whole plan
    r"|(?<=\bPLAN)\s*[-:,(]\s*(?:LOBBY|KITCHENS?|BATHROOMS?|TOILETS?|CORRIDORS?|STORES?|APARTMENTS?|EXTENSION|ADDITION|ANNEX|CORE|STAIRS?|SHAFTS?|TERRACES?)\s+ONLY\s*\)?\s*$"
    r"|(?<!& )(?<!AND )\b(?:AREA|ZONE|PART|BLOCK|POD|SPACE|SECTION|CLUSTER)[\s-]+" + _LABEL +
    r"|\b(?:SUITE|STE)\.?\s*#?\s*(?:\d+[A-Z]?|[A-Z])\b"
    r"|\b[NS]\.\s?[EW]\b\.?"
    r"|(?<![\d/])\b\d+\s+OF\s+\d+\b"
    # what stands between two lines of the grid
    r"|\b(?:GRIDS?|(?:COLUMN|COL\.?|GRID)\s+LINES?|LINES)\s*\.?\s*[A-Z\d]{1,3}(?:\.\d)?\s*(?:-|TO\b|THRU\b|THROUGH\b)\s*[A-Z\d]{1,3}(?:\.\d)?\b"
    # one apartment; a run of them ("APARTMENTS 2A TO 2D") may be all the floor has
    r"|\b(?:UNITS?|APTS?|APARTMENTS?)\b\.?\s*[-#]?\s*" + _LABEL + r"(?!\s*(?:-|&|,|TO\b|THRU\b|THROUGH\b|AND\b)\s*(?:\d{1,2}[A-Z]?|[A-Z])\b(?!\s*FL[A-Z]*\b\.?(?!\s*\d)))"
    # the part of the job a floor's plan is drawn for; in front of the floor it names the job ("PHASE 2 - 3RD FLOOR PLAN")
    r"|(?<=[A-Z)\s-])(?<!^)\bPHASE\s*-?\s*" + _LABEL + r"(?!.*\bFL)"
    r"|\b(?:" + _DIRECTION + r"|LEFT|RIGHT|REAR|FRONT)\s+(?:SIDE|AREA|PART|END)\b"
    r"|\b(?:FLOORS?|FLRS?|FL|LEVEL)\.?\s+(?:" + _DIRECTION + r"|FRONT|REAR)\s+(?:[A-Z]+\s+)?PLANS?\b|\bPLANS?\W+" + _DIRECTION + r"(?:\s*/\s*" + _DIRECTION + r")?\W*$"
    r"|(?:^|[-(,:])\s*" + _DIRECTION + r"\s*(?:$|[-),:])|^\W*" + _DIRECTION + r"\s+\d{1,2}(?:ST|ND|RD|TH)\s+FL"
    r"|-\s*(?:[NSEW]|NE|NW|SE|SW)\W*$")


_A_FLOOR = re.compile(r"\b(?:FLOORS?|FLRS?|FL|LEVELS?|ROOF|CELLAR|BASEMENT|MEZZ(?:ANINE)?|PENTHOUSE|BULKHEAD|ATTIC)\b")


#: one room or part of a floor, by name ("- OAK TERRACE" is a street)
_ROOM = (r"(?:LOBBY|TOILETS?(?:\s+ROOMS?)?|BATHROOMS?|KITCHENS?|CORRIDORS?|STAIRS?|STAIRCASES?|ELEVATORS?|RAMPS?|SHAFTS?|CORE|GYM|"
         r"RESTROOMS?|GYMNASIUM|COURTYARD|DAYCARE|POOL(?:\s+AREA)?|LAUNDRY(?:\s+ROOM)?|AUDITORIUM|CAFETERIA|CLASSROOMS?|(?:(?<!\w )|(?<=FLOOR ))TERRACES?|BALCON(?:Y|IES)|PATIO|(?:TENANT|RETAIL|AMENITY)\s+SPACE)")
#: that room's own plan, whatever trade draws it: named behind the plan ("2ND FLOOR HVAC PLAN - ELEVATOR LOBBY", "- STAIR A"), or
#: between the floor and its PLAN ("2ND FLOOR KITCHEN HVAC PLAN"). An "&", a WITH or a comma joins one more thing to the whole floor
_ROOM_PLAN = re.compile(
    r"\bPLANS?\s*[-:(\s]\s*(?:(?!AND\b|WITH\b|SEE\b|REFER\b|FOR\b|AT\b|INCL)[A-Z]+\s+){0,3}(?:ROOMS?|" + _ROOM + r")"
    r"(?:\s+[-#]?(?:[A-Z]|\d{1,4}[A-Z]?))?\s*\)?\s*$"
    r"|\b(?:FL(?:OO)?R?|LEVEL)\b\.?\s+(?:\d{1,2}\s+)?(?:(?:(?:MAIN|PUBLIC|COMMON|RESIDENTIAL|ELEVATOR|MEN'?S|WOMEN'?S)\s+)?" + _ROOM + r"|"
    r"(?:[A-Z]+\s+)?(?:RM\.?|ROOMS?|SUITE))\s+"
    r"(?:" + _TRADES + r"\s+)*PLANS?\b", re.I)


def _part_of(title: Any) -> Optional[str]:
    """The words that say a plan draws only part of its floor, in a title the grammar does not read, else None."""
    t = _NO_PART.sub(" ", _no_job_name(re.sub(r"\s+", " ", str(title or "")[:MAX_TITLE].upper()).strip()))
    m = _PART_OF.search(t) or _ROOM_PLAN.search(t) if _A_FLOOR.search(t) else None
    return m.group(0).strip(" -(),:") if m else None


def part_reason(title: Any) -> str:
    """Why a plan `coverage` calls partial is not taken as its floor's, in words for a person."""
    t = _NO_PART.sub(" ", _no_job_name(re.sub(r"\s+", " ", str(title or "")[:MAX_TITLE].upper()).strip()))
    m = re.search(r"\b(?:(SHEET|SHT|PAGE|PART|DWG|DRAWING)\.?\s*)?(\d+\s+OF\s+\d+)\b", t)
    if m:
        word = {"SHT": "sheet ", "DWG": "drawing "}.get(m.group(1), (m.group(1) or "").lower() + " " if m.group(1) else "")
        return f"its title says {word}{m.group(2).lower()}, and whether the rest of its floor is on another sheet cannot be told"
    part = _part_of(title) or ""
    if part.startswith("PHASE"):
        return f"it is drawn for {part.lower()} only"
    return "it shows only part of its floor"


#: a room or a part of the building whose own plan a title may be ("2ND FLOOR KITCHEN PLAN"): not shown to be the whole floor
_A_ROOM = re.compile(r"\b(?:APARTMENTS?|APTS?|UNITS?|KITCHENS?|BATHROOMS?|BATHS?|TOILETS?|STAIRS?|STAIRCASES?|ELEVATORS?|ELEV|LOBBY|CORRIDORS?|"
                     r"ROOMS?|SHAFTS?|KEY|AREAS?|ZONES?)\b", re.I)


#: a word or a mark of a part of the floor that `_part_of` cannot say the part of ("PART", "1/2", a lone "EAST")
_A_PART = re.compile(r"\b(?:PART|PARTIAL|ENLARGED|MATCH\s*LINES?|(?:NORTH|SOUTH)?(?:EAST|WEST)|NORTH|SOUTH)\b|\bOF\s+\d|(?<![\d/])\d+/\d+(?!\s*[\"\u201d\u2033])")
#: a compass word in front of a numbered street
_ON_A_STREET = re.compile(r"\b(?:NORTH|SOUTH|EAST|WEST)\s+(?=(?:\d+(?:ST|ND|RD|TH)|[A-Z]+)\s+(?:STREET|ST|AVENUE|AVE|ROAD|RD)\b)")


_SET_COUNT = re.compile(r"[\s,(-]*(?:\b(SHEET|SHT|PAGE|DWG|DRAWING)\.?\s*)?\b(\d{1,3})\s+OF\s+(\d{1,3})\b\s*\)?", re.I)


def without_set_count(pages):
    """Pages whose titles count the sheets of the SET ("SHEET 2 OF 3"), without that count: sheets 1 to m, of one trade or of all,
    are all here, or each of several names a floor, and no two of a trade name the same floors. A count that runs over one floor
    stays: it may be a floor in parts."""
    from lib.plan_sheet_roles import _prefix, title_levels
    pages, by = list(pages), {}
    for k, p in enumerate(pages):
        m = _SET_COUNT.search(str(p.get("sheet_title") or ""))
        if m:
            own = _prefix(str(p.get("sheet_number") or ""))
            for d in {own, None} if m.group(1) else {own}:         # a bare "2 OF 9" counts the sheets of its own trade only
                by.setdefault((d, int(m.group(3))), []).append((k, int(m.group(2))))
    for (_d, of), got in by.items():
        floors = [f and (_prefix(str(pages[k].get("sheet_number") or "")),) + f
                  for k, _n in got for f in [tuple(title_levels(pages[k].get("sheet_title")))]]
        whole = sorted(n for _k, n in got) == list(range(1, of + 1))
        over_floors = len(got) > 1 and len({n for _k, n in got}) == len(got) and all(floors)
        if (whole or over_floors) and len(set(x for x in floors if x)) == sum(map(bool, floors)):
            for k, _n in got:
                pages[k] = dict(pages[k], sheet_title=_SET_COUNT.sub("", str(pages[k]["sheet_title"])).strip())
    return pages


def levels_said(title: Any) -> tuple:
    """The level tokens (FLOOR_2, ROOF, CELLAR) the one reader reads from a title `parse` has no words for ("2ND FLOOR STEEL FRAMING
    PLAN"): its numbered floors, or its one named level. () when it cannot tell, when a numbered floor stands beside a named level or a
    foundation, and when the title says it draws only part of the floor."""
    said = floors_read(title)
    t = re.sub(r"\s+", " ", _no_job_name(PHRASE.without_scale(str(title or "")[:MAX_TITLE].upper())))
    if len(str(title or "")) > MAX_TITLE or said.numbers is None or _part_of(title) or _A_PART.search(_ON_A_STREET.sub("", t)) \
            or re.search(r"\bFOUNDATIONS?\b", t) or (re.search(r"\bUNDERGROUND\b", t) and not re.search(r"\b(?:CELLAR|BASEMENT)\b", t)):
        return ()
    from lib.plan_sheet_roles import title_levels
    lv = title_levels(title)
    if said.numbers:
        return tuple(f"FLOOR_{n}" for n in said.numbers) if set(lv) <= {str(n) for n in said.numbers} else ()
    return (lv[0].upper(),) if len(lv) == 1 and not said.names and not lv[0].isdigit() else ()


def _coverage(title: Any) -> tuple:
    """(whole | partial | unknown, reason). `whole`: the title names its floors and nothing limits them. `partial`: it says it covers only
    PART of them (an area qualifier, PARTIAL, ENLARGED, PART n OF m, n OF m). `unknown`: the title cannot settle it (not read, names no
    level, a bare TYPICAL FLOOR): a caller that needs a whole floor refuses both partial and unknown."""
    p = parse(title)
    t = re.sub(r"\s+", " ", str(title or "")[:MAX_TITLE].upper()).strip()
    if re.search(r"\bKEY\s+PLANS?\b", t):
        return "unknown", "the sheet carries a key plan, so the floor may be split"
    part = _part_of(title)
    if part:
        return "partial", f"the word{'s' if ' ' in part else ''} {part}"
    if p["status"] == "unparsed" and len(t) < MAX_TITLE and p["unparsed"][:1] != ["internal error reading the title"] and not _A_ROOM.search(t) and levels_said(title):
        return "whole", "names its floors and nothing that limits them"
    if p["status"] == "unparsed":
        return "unknown", "the title is not read: " + (p["unparsed"][0] if p["unparsed"] else "unreadable")
    if p["status"] != "named":
        return "unknown", "the title names no floor or roof we model (" + p["status"] + ")"
    if re.search(r"\bKEY\s+PLANS?\b", t):
        return "unknown", "the sheet carries a key plan, so the floor may be split"
    a = area(title)
    if a:
        return "partial", f"the area qualifier {a}"
    words = set(re.findall(r"[A-Z]+", t))
    for w in ("PARTIAL", "ENLARGED"):
        if w in words:
            return "partial", f"the word {w}"
    if re.search(r"\b\d+\s+OF\s+\d+\b", t):
        return "partial", "a part count (n OF m)"
    if "PART" in words:
        return "partial", "the word PART"
    return "whole", "names its floors and nothing that limits them"


# ── THE NUMBERED FLOORS OF ANY TITLE, FOR EVERY READER ─────────────────────
#
# plan_sheet_roles.title_levels, plan_takeoff_plain.floor_keys, plan_derive.title_ordinal and plan_walls.floor_of all ask
# here, and here asks lib.plan_floor_phrase: ONE grammar, a floor phrase and the rest of the title. A title whose floor
# cannot be told is None, with the reason (`floors_why`), and the sheet is asked about: a wrong floor is worse.

#: a roof that is not the main roof
OTHER_ROOF = re.compile(r"\b(?:CANOPY|PORCH|GARAGE|EMR|LOW|LOWER|UPPER|HIGH|HIGHER|SETBACK)\s+ROOFS?\b|\bROOF\s+TERRACES?\b", re.I)
_UNREAD = PHRASE.Read(None, "part of its title could not be read", frozenset(), ())


def floors_read(title: Any) -> "PHRASE.Read":
    """Everything a title says of its floors (plan_floor_phrase.Read). Total."""
    t = str(title or "")
    if TITLE_CUT in t:
        return _UNREAD
    try:
        return PHRASE.read(t[:MAX_TITLE])
    except Exception:                                       # noqa: BLE001 - total by contract
        return _UNREAD


def numbered_floors(title: Any) -> Optional[List[int]]:
    """The numbered floors a title names, [] when it names none, None when it speaks of floors that cannot be told. Total."""
    got = floors_read(title).numbers
    return None if got is None else list(got)


def floors_unread_why(title: Any) -> Optional[str]:
    """What in the title stands in the way of its floor, in words; None when nothing does."""
    return floors_read(title).why


def floor_reason(title: Any) -> Optional[str]:
    """Why no floor is read from a title that speaks of one, in words for a person; None when it names its floors, or
    names none at all."""
    said = floors_read(title)
    if said.numbers is None:
        return f"which floor it shows cannot be told: {said.why}"
    if said.names and not said.numbers:
        if all(re.match(r"level \d|ground floor$", n) for n in said.names):       # lib.plan_floors_by_the_set found no proof of its number
            return f"its title says {' and '.join(said.names)}, and no title of the set shows which floor that is, counted from the street"
        return f"its title says {' and '.join(said.names)}, which is no numbered floor the app can place"
    return None


def unnumbered_floors(title: Any) -> List[str]:
    """The floors a title says it is under a name no number can be put to: "ground floor", "level 3", "low roof", "attic"."""
    return list(floors_read(title).names)


def unnumbered_floor(title: Any) -> bool:
    return bool(unnumbered_floors(title))


# ── TOTAL FUNCTIONS: nothing in this module raises on any title; an internal failure reads as "unparsed" ───────────────────────
_INTERNAL = "internal error reading the title"


def _total(fn, fallback):
    def wrapped(*a, **k):
        try:
            return fn(*a, **k)
        except Exception:                                   # noqa: BLE001 - total by contract
            return fallback() if callable(fallback) else fallback
    wrapped.__name__ = fn.__name__.lstrip("_")
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _failed() -> Dict[str, Any]:
    return {"status": "unparsed", "tokens": [], "other_levels": [], "unparsed": [_INTERNAL], "partial_tokens": []}


def _as_read(fn):
    """`fn` of the title as every reader reads it (`readable`)."""
    def wrapped(title, *a, **k):
        return fn(readable(title), *a, **k)
    wrapped.__name__, wrapped.__doc__ = fn.__name__, fn.__doc__
    return wrapped


parse = _total(_as_read(_parse), _failed)
tokens_of = _total(_tokens_of, [])
purpose = _total(_as_read(_purpose), "primary")
area = _total(_as_read(_area), None)
sheet_role = _total(_as_read(_sheet_role), "unsure")
coverage = _total(_as_read(_coverage), ("unknown", _INTERNAL))
