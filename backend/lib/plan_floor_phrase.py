"""ONE GRAMMAR FOR THE FLOORS IN A TITLE. Pure: a title in, what it says of the building's floors out.

A title is a FLOOR PHRASE and THE REST.

  the floor phrase   a clean list or range of numbers tied to a FLOOR word of its own: "2ND FLOOR", "5TH, 6TH & 7TH FLOOR",
                     "2ND THRU 5TH FLOOR", "FLOORS 3-6", "TYPICAL FLOOR PLAN (2ND-5TH)". Several phrases are one list when a
                     list mark joins them, or when each has a PLAN word of its own.
  the rest           1. words that move, narrow or point to a floor (EXCEPT, EVEN, SEE, SIMILAR, ABOVE ..) and any other
                        number or level name. The grammar settles what it can (a street, an issue, a building, a scale, a
                        pointer to a sheet, a second name of the same floor); what is left hides the floor, with the reason.
                     2. any other word, known or not, with no digit in it: it hides nothing.

A number with a FLOOR word of its own wins over LEVEL 2 or GROUND beside it: those are second names of the floor. When the
two disagree the floor is not read. A wrong floor is worse than an asked one.

    read("LEVEL 02 - SECOND FLOOR PLAN")  ->  Read(numbers=(2,), why=None, drop=frozenset(), names=())
"""
from __future__ import annotations

import functools
import re
from typing import FrozenSet, List, NamedTuple, Optional, Sequence, Tuple


class Read(NamedTuple):
    numbers: Optional[Tuple[int, ...]]      # the numbered floors; () when it names none; None when they cannot be told
    why: Optional[str]                      # with None: what in the title stands in the way
    drop: FrozenSet[str]                    # named levels the title prints that are no level of this drawing ("5TH FLOOR ROOF")
    names: Tuple[str, ...]                  # floors under a name no number can be put to: "ground floor", "level 5", "low roof"


ONES = dict(zip("FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH".split(), range(1, 10)))
TEENS = dict(zip(("TENTH ELEVENTH TWELFTH THIRTEENTH FOURTEENTH FIFTEENTH SIXTEENTH SEVENTEENTH EIGHTEENTH NINETEENTH").split(),
                 range(10, 20)))
TENS = dict(zip("TWENTY THIRTY FORTY FIFTY SIXTY SEVENTY EIGHTY NINETY".split(), range(20, 100, 10)))
TIETHS = dict(zip("TWENTIETH THIRTIETH FORTIETH FIFTIETH SIXTIETH SEVENTIETH EIGHTIETH NINETIETH".split(), range(20, 100, 10)))
WRITTEN = {**ONES, **TEENS, **TIETHS}
#: number words that are no ordinal: in front of one they make another number ("HUNDRED FIRST", "TWELVE SECOND")
_COUNTING = frozenset("ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE THIRTEEN FOURTEEN FIFTEEN SIXTEEN "
                      "SEVENTEEN EIGHTEEN NINETEEN HUNDRED".split())

#: a number written out behind the word FLOOR: "FLOOR TWO"
_CARDINAL = dict(zip("ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE".split(), range(1, 13)))

#: full forms and short forms a numbered street is written with
_STREET = frozenset("STREET ST AVENUE AVE AV ROAD RD BOULEVARD BLVD PLACE PL DRIVE DR LANE LN COURT CT PARKWAY PKWY TERRACE TER WAY "
                    "CIRCLE HIGHWAY HWY PLAZA SQUARE SQ LOOP TRAIL CROSSING ALLEY WALK EXPRESSWAY TURNPIKE BROADWAY".split())
#: of those, the ones that may be a place in the building or a cut word: right after a list mark they settle nothing
_STREET_OR_NOT = frozenset("ST PL TERRACE TER PLAZA COURT CT WALK LOOP CIRCLE WAY SQUARE SQ".split())
#: what an ordinal counts when it counts an issue of the drawings
_ISSUE = frozenset("ISSUE ISSUES ISSUED REVISION REVISIONS REV REVISED SUBMISSION SUBMITTAL SUBMITTED ADDENDUM ADDENDA AMENDMENT BULLETIN "
                   "DRAFT EDITION PRINTING FILING REVIEW RELEASE UPDATE ROUND VERSION RESUBMISSION OBJECTION OBJECTIONS SET".split())
#: a word a plain number belongs to: BUILDING 2, OPTION 1, REV 3, LOT 5
_LABELS = frozenset("BUILDING BUILDINGS BLDG BLDGS TOWER HOUSE STRUCTURE OPTION OPT SCHEME ALT ALTERNATE ALTERNATIVE REV REVISION BULLETIN "
                    "ADDENDUM ASI RFI CCD ISSUE SUBMISSION AMENDMENT SHEET SHEETS SHT SHTS PAGE PAGES PG DWG DWGS DRAWING DRAWINGS LOT LOTS "
                    "BLOCK TYPE TYPES NO NOS NUMBER JOB PROJECT FILE DOC DOCUMENT SCALE STAIR STAIRS STAIRCASE ELEVATOR ELEV ROOM RM SUITE "
                    "LINE LINES GRID GRIDS COLUMN SECTION DETAIL DETAILS DET CODE VERSION VER STAGE STEP PACKAGE PKG ITEM NOTE NOTES "
                    "DISTRICT VOLUME VOL YEAR SKETCH SK KEYNOTE CHAPTER RISER RISERS SHAFT PHASE CLASS GROUP APARTMENT APARTMENTS APT "
                    "APTS UNIT UNITS AREA ZONE PART SECTOR QUADRANT WING SEGMENT PORTION "
                    "SCHOOL DORMITORY PARCEL HANGAR PIER MODEL SCENARIO POD SPACE ENGINE CO COMPANY SET PRICING "
                    "HOUSES TOWERS HOMES TOWNHOUSES STATION ROUTE DELTA PAA SITE TOWNHOUSE ROWHOUSE VILLA COTTAGE NFPA NEC IBC BC RS UL USE".split())
_UNIT_OF = frozenset("IN INCH INCHES FT FEET FOOT SF SQFT PSF PSI KSI MM CM LB LBS KIP KIPS GA DEG HR HRS HOUR HOURS AMP AMPS VOLT VOLTS KW TON "
                     "TONS CFM GPM BTU PERCENT".split())

#: things a title counts
_COUNTED = frozenset("BEDROOM BEDROOMS BR BED BEDS BATH BATHS UNIT UNITS APT APTS APARTMENT APARTMENTS FAMILY STORY STORIES STOREY "
                     "STOREYS CAR CARS BAY BAYS PERSON PEOPLE BUILDING BUILDINGS".split())

_FLOOR = frozenset("FLOOR FLOORS FLR FLRS FL FLS".split())
_LEVEL = frozenset("LEVEL LEVELS LVL LVLS".split())
_STORY = frozenset("STORY STOREY STORIES STOREYS".split())
_NOT_FLOOR = frozenset("FLOOD FLOODS DOOR DOORS".split())
_PLAN = frozenset("PLAN PLANS PLN PLNS FRAMING LAYOUT".split())
_LIST, _TO = frozenset({"&", "AND", ",", "/", "+", ";"}), frozenset({"TO", "THRU", "THROUGH"})
#: words between a number and its FLOOR that say nothing of which floor
_BETWEEN = frozenset("PROPOSED NEW EXISTING TYPICAL TYP OVERALL ENLARGED PARTIAL".split())
#: words that say which of the floors a title counts, or that it is about another floor: nothing settles them here
_WHICH = frozenset("EXCEPT EXCEPTING EXCL EXCLUDING EXCLUDES EVEN ODD OTHER SIMILAR SIM MATCH MATCHES MATCHING MATCHLINE BUT "
                   "LESS MINUS OMIT OMITS OMITTING DIFFERS DIFFER DIFFERENT UNLIKE VARIES EVERY".split())
#: a number with the unit it is measured or counted in, written as one word: "208V", "2BR"
_WITH_UNIT = re.compile(r"\d{2}X\d{2}|\d+(?:BR|BA|BD|V|KVA|KW|HP|PH|SF|PSF|PSI|CFM|GPM|MM|CM)")
_SEE = frozenset("SEE REFER REF".split())
_OVER = frozenset("ABOVE BELOW OVER UNDER BENEATH".split())
#: words before a second floor phrase that make it something other than one more floor of the list
_NOT_ONE_MORE = frozenset("FOR OF AT ON FROM AS PER LIKE SAME NO NOT OMIT WITHOUT OR BUT".split())
_DOCUMENT = frozenset("DETAIL DETAILS SECTION SECTIONS SCHEDULE SCHEDULES NOTE NOTES ELEVATION ELEVATIONS".split())
_NAMED = {"ROOF": "roof", "MEZZ": "mezzanine", "MEZZANINE": "mezzanine", "CELLAR": "cellar", "BASEMENT": "cellar", "SUBCELLAR": "subcellar",
          "SUBBASEMENT": "subcellar", "PENTHOUSE": "penthouse", "PH": "penthouse", "BULKHEAD": "bulkhead"}
#: what a roof carries: "WITH ROOF DRAINS" is no plan of the roof
_ON_A_ROOF = frozenset("DRAIN DRAINS LEADER LEADERS HATCH GUTTER GUTTERS".split())
#: names of the floor at the street; a floor of its own only when nothing gives it a number
_STREET_FLOOR = frozenset("GROUND LOBBY STREET MAIN".split())
#: names of a floor no number can be put to: joined to a numbered floor by a list or a range they are one more floor of it
_NO_NUMBER = _STREET_FLOOR | frozenset("GRADE PLAZA PARLOR PARLOUR GARDEN CONCOURSE LOWER ENTRY ENTRANCE PROMENADE COMMERCIAL RETAIL GARAGE PARKING".split())
#: names a floor's plan is titled with ("PARLOR FLOOR PLAN"): a floor of the building that no number can be put to
_A_PLACE = frozenset("PARLOR PARLOUR GARDEN PLAZA CONCOURSE ENTRY ENTRANCE GARAGE PARKING PROMENADE AMENITY AMENITIES LOFT TOP INTERSTITIAL "
                     "TERRACE POOL SERVICE TRANSFER SUBGRADE BALCONY GALLERY".split())
#: words in front of FLOOR or LEVEL that name none
_NO_NAME = frozenset("PROPOSED NEW EXISTING TYPICAL TYP OVERALL ENLARGED PARTIAL THE EACH ALL EVERY PER ANY ONE THIS SAME OTHER SPLIT MULTI SINGLE SEA "
                     "WATER GRADE FINISHED FINISH RAISED SLAB OF AT ON FOR FROM IN IS AND OR AS EVEN ODD MORE REMAINING UNDERGROUND DUPLEX TRIPLEX".split())
#: a level between two floors, or under one: behind a floor it is not that floor ("2ND FLOOR INTERSTITIAL PLAN")
_BESIDE_A_FLOOR = frozenset("LOFT INTERSTITIAL CRAWL CRAWLSPACE".split())
#: of those, the ones an address ends with: behind a name they are the address ("MAIN STREET, 2ND FLOOR")
_IN_AN_ADDRESS = frozenset("STREET PLAZA GARDEN PROMENADE CONCOURSE GRADE".split())
#: the end of a range that is no number, and words that say there are more floors than the title lists
_AN_END = frozenset("TOP LAST UPPERMOST HIGHEST UPPER".split())
_MORE = frozenset("MORE STARTING BEGINNING REPEATS REPEATED REPEATING REMAINING SUBSEQUENT SUCCEEDING ONWARD ONWARDS ETC BALANCE "
                  "OTHERS".split())
#: things work is above or below of that are no floor of the title
_NO_LEVEL = frozenset("SLAB SLABS GRADE CEILING CEILINGS DECK GROUND RAISED FINISHED FINISH GARAGE RETAIL STAIR STAIRS LOBBY ENTRY PORCH COUNTER BEAM BEAMS "
                      "DOOR DOORS WINDOW WINDOWS TRANSFER CRAWL SIDEWALK YARD DRIVEWAY PARKING STORE STORES COMMERCIAL THIS".split())
#: a second floor phrase in front of these is a thing on that floor, not that floor's plan
_THINGS = frozenset("ROOM ROOMS OPENINGS OPENING BEAMS BEAM STAIR STAIRS SHAFT TERRACE BALCONY BALCONIES COLUMNS WALLS CEILING CEILINGS RCP PART "
                    "PARTIAL BATHROOM BATHROOMS KITCHEN KITCHENS TOILET TOILETS LOBBY CORRIDOR".split())
#: what may follow a floor that is drawn like another one
_ALIKE = frozenset("IDENTICAL SAME TYPICAL TYP".split())
#: words of a trade or a use, which may stand between a list mark and the next floor
_TRADE_WORDS = frozenset("ARCHITECTURAL STRUCTURAL MECHANICAL PLUMBING HVAC SPRINKLER ELECTRICAL RESIDENTIAL COMMERCIAL".split())
#: those, and the words a trade's plan is titled with: "2ND FLOOR & PARLOR WATER PLAN" is as "2ND FLOOR & PARLOR PLAN"
_A_TRADES_PLAN = _TRADE_WORDS | frozenset("SANITARY DOMESTIC WATER WASTE VENT GAS STORM PIPING DUCTWORK DUCT VENTILATION SLAB CONSTRUCTION "
                                          "DIMENSION PARTITION FLOOR".split())
#: "3RD FLOOR PLAN - 4 TIMES", "- 3 REQ'D": how many floors are built to the plan, and not which
_TIMES = frozenset(["TIMES", "REQ'D", "REQD", "REQUIRED", "THUS"])
#: what "4 FLOOR .." counts the floors of
_A_BUILDING = frozenset("BUILDING HOUSE HOME STRUCTURE DWELLING RESIDENCE TOWER WALKUP ADDITION EXTENSION RESIDENTIAL COMMERCIAL MIXED "
                        "APARTMENT APARTMENTS TOWNHOUSE HOTEL SCHOOL".split())
#: roofs that are not the main roof
_ROOF_OF_ITS_OWN = frozenset("CANOPY PORCH GARAGE EMR LOW LOWER UPPER HIGH HIGHER SETBACK".split())

_TOKEN = re.compile(
    r"(?P<date>\b\d{1,2}\s*[-/.]\s*\d{1,2}\s*[-/.]\s*\d{2,4}\b)"
    r"|(?P<of>\b\d+\s+OF\s+\d+\b|\b(?:P\.?\s?S|I\.?\s?S|M\.?\s?S|J\.?\s?H\.?\s?S|H\.?\s?S)\b\.?\s*#?\s*\d{1,3}\b(?!\s*(?:ST|ND|RD|TH)?\s*FL))"
    r"|(?P<amount>\b\d{1,3}(?:,\d{3})+\b|\b\d+\s*%|\b1\s*:\s*\d+\b)"
    r"|(?P<dec>(?<![\w.])(?<!LEVEL )(?<!FLOOR )(?<!FLOORS )(?<!LEVELS )\d{1,4}\.\d{1,3}(?![\w.])\s*(?:'|\u2019|\u2032|\")?)"
    r"|(?P<size>\d+(?:\s*-?\s*\d+/\d+)?\s*(?:[\"\u201d\u2033]|'|\u2019|\u2032)(?:\s*-?\s*\d+(?:\s*\d+/\d+)?\s*[\"\u201d\u2033])?|=|(?<![\d/])\d+/(?:2|4|8|16|32|64)(?![\d/A-Z])(?!\s*(?:FL|FLR|FLOORS?)\b))"
    r"|(?P<ord>(?<!\d)(?<!\d\.)\d{1,2}(?:ST|ND|RD|TH)(?=\b|FLOOR|FLR|FL\b)|(?<!\d)(?<!\d\.)\d{1,2}\s(?:ST|ND|RD|TH)\b)"
    r"|(?P<lnum>\b(?:LVL|L)\.?\s?-?\s?\d{1,2}\b(?![-./]\d))"
    r"|(?P<code>\b(?!FL)[A-Z]{1,3}[-.]?\d{2,4}(?:\.\d{1,3})*[A-Z]?\b|\b[A-Z]{1,3}[-.]?\d+(?:\.\d+)+\b)"
    r"|(?P<num>(?<![\w.])\d+(?![\w]|\.\d))"
    r"|(?P<mixed>\b[A-Z]*\d[A-Z0-9]*\b)"
    r"|(?P<sep>\bW\s?/|[&,/+;])|(?P<word>[A-Z]+(?:['\u2019][A-Z]+)?)"
    r"|(?P<dash>-)|(?P<open>[(\[])|(?P<close>[)\]])|(?P<colon>[:|])")


class _T(NamedTuple):
    kind: str
    text: str
    n: int = 0


def _near(a: str, b: str) -> bool:
    """One letter added, left out, changed, or two swapped."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    x, y = a[i:], b[i:]
    return x[1:] == y[1:] or x[1:] == y or x == y[1:] or (x[:2] == y[:2][::-1] and x[2:] == y[2:])


@functools.lru_cache(maxsize=8192)
def _word_kind(w: str) -> str:
    if w in _FLOOR:
        return "floor"
    if w in _LEVEL:
        return "level"
    if w in _NOT_FLOOR or len(w) < 4 or w[0] != "F":
        return "word"
    return "floor" if _near(w, "FLOOR") or _near(w, "FLOORS") else "word"


def _is_bulkhead(w: str) -> bool:
    return len(w) >= 7 and w[0] == "B" and (_near(w, "BULKHEAD") or _near(w, "BULKHEADS"))


def spelled(title: str) -> str:
    """A title with the misspellings of BULKHEAD ("BULKEAD") set right."""
    return re.sub(r"[A-Za-z]{7,10}", lambda m: "BULKHEAD" if _is_bulkhead(m.group(0).upper()) else m.group(0), str(title or ""))


#: a number right after the word FLOOR, unless it counts what follows ("FLOOR TWO BEDROOM")
_NO_COUNT = r"(?!\s*[/-]?\s*(?:" + "|".join(sorted(_COUNTED)) + r")\b)"
_FLOOR_WRITTEN = re.compile(r"(?<!\dST )(?<!\dND )(?<!\dRD )(?<!\dTH )\b(FLOOR|FLR|FL)\b\.?\s*[-:]?\s*(" + "|".join(_CARDINAL) + r")\b"
                            + _NO_COUNT, re.I)
_FLOOR_MARKED = re.compile(r"\b(FLOOR|FLR|FL)\b\.?\s*(?:NO\b\.?|NUMBER\b|#|:)\s*(?=\d{1,2}\b" + _NO_COUNT + ")", re.I)
_APOSTROPHE = re.compile(r"(?<=\d)\s?['\u2019\u2032](?=(?:ST|ND|RD|TH)\b)", re.I)


_AN_ORDINAL = r"(?:\d{1,3}(?:ST|ND|RD|TH)|(?:" + "|".join(TENS) + r")(?:[\s-]*(?:" + "|".join(ONES) + r"))?|" + "|".join(WRITTEN) + r")\b"
#: "2) 5TH FLOOR PLAN", "1. PROPOSED 7TH FLOOR PLAN": the item's number, in front of a floor with an ordinal of its own
_ITEM = re.compile(r"^\s*\(?\d{1,2}[.)]\s+(?=(?:(?!AND\b|OR\b|TO\b|THRU\b|THROUGH\b)[A-Z]+\s+){0,3}" + _AN_ORDINAL + r"\s+FL)", re.I)
_UNTIL = re.compile(r"\b(?:UNTIL|TILL|UP\s+TO)\b(?=\s+" + _AN_ORDINAL + r"\s+FL)", re.I)
#: ... with the floor it starts at in front of it. "PLANS UP TO 5TH FLOOR" does not say where it starts: it is not the plan of the 5th
_STARTS = re.compile(r"(?:\b\d{1,3}|\b(?:FLOORS?|FLRS?|FL|LEVELS?|LVLS?)\b\.?|\b" + _AN_ORDINAL + r")\W*$", re.I)
_PLUS = re.compile(r"\bPLUS\b(?=\s+(?:ROOF|CELLAR|BASEMENT|PENTHOUSE|BULKHEAD|MEZZANINE|" + _AN_ORDINAL + r"))", re.I)


#: a drawing's scale ("1/4\" = 1'-0\"", "3/32\" SCALE" behind the plan). A whole number in front of the fraction belongs to it only in
#: 1 1/2", and never behind a FLOOR word or a mark of a list: "FLOORS 2-4 1/4\"=1'-0\"" is floors 2 to 4
_INCH = r"(?:[\"\u201d\u2033]|'')"
_SCALE = re.compile(r"[\s,;:(-]{0,3}(?:\bSCALE\b\s*[:=-]?\s*)?(?<![\d/])(?:(?P<whole>\d{1,2})[\s-]+)?(?P<part>\d{1,2}\s*/\s*\d{1,2}|\d{1,2})\s*" + _INCH
                    + r"\s*(?:=\s*\d{1,3}\s*(?:['\u2019\u2032]|FT\b)(?:\s*-?\s*\d{1,2}\s*" + _INCH + r")?|(?:SCALE\b\s*\)?\s*$))\s*(?:\bSCALE\b)?\s*\)?", re.I)
_IN_A_LIST = re.compile(r"(?:\b(?:FLOORS?|FLRS?|FL|LEVELS?|LVLS?)\b\.?|\d(?:ST|ND|RD|TH)?\s*-|[&,/+]|\b(?:AND|TO|THRU|THROUGH))\s*$", re.I)
#: the date of an issue, behind the plan: never "FLOORS 10/11/12"
_DATE = re.compile(r"(?<=[A-Z)])[\s,;:(-]*(?:\b(?:REVISED|REVISION|REV|DATED?|ISSUED?|UPDATED|AS\s+OF)\b\.?:?\s*)?(?<![\d/.-])"
                   r"\d{1,2}([/.-])\d{1,2}\1(?:20)?\d\d(?![\d/.-])(?!\s*(?:FL|LEVEL))\s*\)?", re.I)


#: the building's occupancy group behind the plan ("- R-2"): never B, P, L or C, which number a basement, a parking level or a cellar
_OCCUPANCY = re.compile(r"(?<=\bPLAN)\s*[-:,(]\s*[RAMEISFHU]-?[1-5]\s*\)?\s*$", re.I)


#: the name of the job or its street with a number of its own, in front of the floor's dash or behind the plan's: "FIRST BAPTIST CHURCH -
#: 2ND FLOOR PLAN", "2ND FLOOR PLAN - FIRST NATIONAL BANK". A list mark or a level's word in it, and it is no name
_A_JOB = (r"(?=[^-\u2013\u2014:|()&,/+]*\d|\d)(?:(?!(?:FLOORS?|FLRS?|FL|LEVELS?|LVLS?|STOR(?:Y|IES)|PLANS?|CELLAR|BASEMENT|ROOF|MEZZ\w*|PENTHOUSE|PH|"
          r"BULKHEAD|AND|OR|TO|THRU|THROUGH|WITH)\b)[A-Z0-9][A-Z0-9.'\u2019-]*\s+){1,6}(?:CHURCH|SCHOOL|BANK|HOTEL|HOSPITAL|ACADEMY|COLLEGE|TEMPLE|"
          r"SYNAGOGUE|LIBRARY|STREET|AVENUE|AVE|ROAD|BOULEVARD|BLVD|PARKWAY)\b\.?")
_JOB_WITH_A_NUMBER = re.compile(r"^\W*" + _A_JOB + r"\s*(?:\s[-\u2013\u2014]\s+|[:|]\s*)(?=.*\bFL)|(?<=\bPLAN)\s*(?:[-\u2013\u2014:|]|\()\s*"
                                + _A_JOB + r"\s*\)?\s*$", re.I)


def without_scale(t: str) -> str:
    """The title without the drawing's scale, the date of its issue and a job's name with a number in it: numbers that are no floors."""
    def scale(m):
        whole = m.group("whole")
        if not whole or (whole == "1" and re.sub(r"\s", "", m.group("part")) == "1/2" and not _IN_A_LIST.search(t[:m.start("whole")])):
            return " "
        return m.string[m.start():m.end("whole")] + " "

    def date(m):
        before = m.string[:m.end() - len(m.group(0))]
        return " " if re.search(r"\bPLANS?\b", before, re.I) and not re.search(r"\b(?:FLOORS?|FLRS?|FL|LEVELS?|LVLS?)\W*$", before, re.I) else m.group(0)
    return _JOB_WITH_A_NUMBER.sub("", _OCCUPANCY.sub("", _DATE.sub(date, _SCALE.sub(scale, t))))


def floor_number(t: str) -> str:
    """FLOOR TWO, FLOOR NO. 2, FLOOR: 2 and FLOOR #2 are FLOOR 2, unless FLOOR has a number in front of it already; 2'ND is 2ND; the
    mark of an item on its list is dropped; PLUS between two floors is "&", and UNTIL is TO."""
    t = _ITEM.sub("", t)
    t = _PLUS.sub("&", _UNTIL.sub(lambda m: "TO" if _STARTS.search(m.string[:m.start()]) else m.group(0) if m.group(0).upper().startswith("UP") else "THRU", t))
    t = _FLOOR_WRITTEN.sub(lambda m: f"{m.group(1)} {_CARDINAL[m.group(2).upper()]}", _APOSTROPHE.sub("", t))
    return _FLOOR_MARKED.sub(r"\1 ", t)


def nth(n: int) -> str:
    return f"{n}" + ("TH" if 10 <= n % 100 <= 20 else {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH"))


_ORDINAL_WORD = re.compile(r"\b(?:(" + "|".join(TENS) + r")(?:\s*-\s*|\s+)?(" + "|".join(ONES) + r")|(" + "|".join(WRITTEN) + r"))\b")


def not_a_number_word(before: str) -> Optional[str]:
    """The word right in front of a written ordinal that makes it another number, or one that cannot be told: a counting
    word, a misspelt tens word, or anything a hyphen without spaces ties to it ("TWNETY-FIRST"). None for a plain word."""
    m = re.search(r"(?<![0-9A-Z])([A-Z]+)(-|\s+)$", before)
    if not m:
        return None
    w = m.group(1)
    if m.group(2) == "-" and w not in WRITTEN and w not in _FLOOR | _LEVEL | _TO:
        return w
    return w if w in _COUNTING or (len(w) > 4 and w not in WRITTEN and any(_near(w, t) for t in TENS)) else None


_REFERENCE = re.compile(r"[(\[]\s*(?:SEE|REFER\s+TO|REF\.?(?:\s+TO)?)\b[^()\[\]]*[)\]]")


def _tokens(title: str) -> Tuple[Optional[List[_T]], Optional[str]]:
    t = re.sub(r"[\u2010-\u2015\u2212\u2026]|\.{2,}", "-", title.upper())
    t = spelled(t).replace("@", " AT ")
    t = re.sub(r"\bTHRU\.", "THRU", re.sub(r"\bAND\s*/\s*OR\b", " OR ", t))
    # a bracket that opens with SEE or REFER TO points elsewhere; an empty "(SEE)" is no reference
    t = re.sub(rf"(?:\b\d{{1,2}}(?:ST|ND|RD|TH)|\b(?:{'|'.join(WRITTEN)}))\s+(?=UNDERGROUND\s+FL)", "", t)        # "FIRST UNDERGROUND FLOOR"
    t = _REFERENCE.sub(lambda m: " " if re.search(r"\d|[A-Z]{3}.*[A-Z]{3}", re.sub(r"^.\s*(?:SEE|REFER\s+TO|REF)", "", m.group(0))) or
                       len(m.group(0).split()) > 1 else m.group(0), t)
    bad = None

    def number(m):
        nonlocal bad
        w = not_a_number_word(t[:m.start()])
        if w:
            bad = bad or f"the word {w} before {m.group(0)} is not understood"
        n = TENS[m.group(1)] + ONES[m.group(2)] if m.group(1) else WRITTEN[m.group(3)]
        return nth(n)
    t2 = _ORDINAL_WORD.sub(number, t)
    if bad:
        return None, bad
    t2 = re.sub(r"\b(\d{1,2}(?:ST|ND|RD|TH))\s*\(\s*\1\s*\)", r"\1", t2)                 # "FIRST (1ST) FLOOR": one floor, printed twice
    t2 = floor_number(without_scale(t2))
    out: List[_T] = []
    for m in _TOKEN.finditer(t2):
        k, s = m.lastgroup, m.group(0)
        if k == "ord":
            n, spaced = int(re.match(r"\d+", s).group(0)), re.search(r"\s", s)
            if spaced and not re.match(rf"\s*(?:{'|'.join(sorted(_FLOOR | _LEVEL))}|[-,&/])", t2[m.end():]):
                out += [_T("num", str(n), n), _T("word", s.split()[1])]        # "21 ST" with no FLOOR after it: a street
            else:
                out.append(_T("ord", s, n))
        elif k == "lnum":
            n = int(re.search(r"\d+", s).group(0))
            out += [_T("level", "LEVEL"), _T("num", str(n), n)]
        elif k == "num":
            out.append(_T("num", s + "." * bool(re.match(r"\.(?!\d)", t2[m.end():])), int(s)))
        elif k == "word":
            if s in ("AND", "WITH"):
                out.append(_T("sep", s))
            elif s in _TO:
                out.append(_T("to", s))
            elif s in _STORY and out and out[-1].kind == "ord":
                out.append(_T("floor", s))                 # "2ND STORY"; "2 STORY BUILDING" counts them
            else:
                out.append(_T(_word_kind(s), s))
        elif k == "sep":
            out.append(_T(k, "WITH" if s[0] == "W" else s))
        elif k in ("amount", "size", "date", "of", "dec", "code", "colon"):
            out.append(_T("settled", s))
        else:
            out.append(_T(k, s))
    return out, None


class _Phrase(NamedTuple):
    a: int                       # first token
    b: int                       # one past the last
    numbers: Tuple[int, ...]
    tied: bool                   # it has a FLOOR word of its own
    level: bool                  # its word is LEVEL and its number plain: a second numbering
    why: Optional[str]


def _values(seq: Sequence[Tuple[int, str]]) -> Tuple[Tuple[int, ...], Optional[str]]:
    """The floors of [(number, the mark before it)]: "" first or side by side, "list", "range"."""
    out = [seq[0][0]]
    ranged = False
    for (a, _m), (b, mark) in zip(seq, seq[1:]):
        if mark == "range":
            if b < a:
                return (), f"{nth(a).lower()} to {nth(b).lower()} runs backwards"
            if ranged and b != a + 1:
                return (), "two ranges run into each other"
            out += range(a, b + 1)
        elif mark == "" and b != a + 1:
            return (), f"no mark stands between {nth(a).lower()} and {nth(b).lower()}"
        else:
            out.append(b)
        ranged = mark == "range"
    if any(not 1 <= n <= 99 for n in out):
        return (), "a floor number is out of range"
    return tuple(sorted(set(out))), None


def _one_floor(toks: Sequence[_T], i: int) -> bool:
    """"2 FLOOR PLAN", "2 FLOOR HVAC PLAN": one plain number, one FLOOR and one PLAN, with nothing in front that the number could belong
    to. "2 FLOOR PLANS" counts them, and "2. FLOOR PLAN" may be the second item of a list."""
    before = toks[i - 1] if i else None
    k = i + 2
    while k < len(toks) and toks[k].text in _TRADE_WORDS - _A_BUILDING:
        k += 1
    return bool(k < len(toks) and toks[i].n and toks[i].text.isdigit() and toks[i + 1].kind == "floor" and not toks[i + 1].text.endswith("S")
                and toks[k].text in ("PLAN", "PLN", "FRAMING", "LAYOUT") and not any(t.text == "PLANS" for t in toks)
                and (before is None or before.text in _BETWEEN or before.kind in ("dash", "open", "settled")))


def _phrases(toks: Sequence[_T]) -> List[_Phrase]:
    """Every chain of numbers that is, or may be, a floor phrase, in order."""
    n, i, out = len(toks), 0, []

    def kind(j):
        return toks[j].kind if 0 <= j < n else ""

    def text(j):
        return toks[j].text if 0 <= j < n else ""

    def own_word(j):
        """The index of the FLOOR word that belongs to a number ending before j, else None."""
        k = j
        while text(k) in _BETWEEN or (kind(k) == "dash" and kind(k + 1) == "floor"
                                      and kind(k + 2) not in ("num", "ord")):        # in "FLOOR 3 - FLOOR 6" it is the next one's
            k += 1
        return k if kind(k) in ("floor", "level") else None

    while i < n:
        plain = kind(i) in ("floor", "level") and (kind(i + 1) in ("num", "ord") or (
            kind(i + 1) == "dash" and kind(i + 2) == "num" and kind(i) == "floor") or (kind(i + 1) == "open" and kind(i + 2) in ("num", "ord")))
        if plain and kind(i) == "level":              # "LOBBY LEVEL (1ST FLOOR)": the number has a FLOOR word of its own
            at = i + 1 + (kind(i + 1) == "open")
            w = own_word(at + 1) if kind(at) == "ord" else None
            if w is not None and kind(w) == "floor":
                i += 1
                continue
        last = -1
        if not plain and kind(i) == "num" and toks[i].n < 100:
            # "3-7 FLOORS": a list or range of plain numbers in front of the word. One alone may count floors ("2 FLOOR PLANS")
            last = i
            while kind(last + 1) in ("sep", "to", "dash") and kind(last + 2) == "num":
                last += 2
            alone = last == i and _one_floor(toks, i)
            if (last == i and not alone) or own_word(last + 1) is None or text(i - 1) in _LABELS or (
                    kind(i - 1) in ("sep", "to", "dash") and kind(i - 2) in ("num", "ord", "floor")):
                i = last + 1
                continue
            first = i
        elif plain:
            first = i + 1 + (kind(i + 1) in ("dash", "open"))
        elif kind(i) == "ord":
            first = i
        else:
            i += 1
            continue
        lead = toks[i] if plain else None
        level = bool(lead and lead.kind == "level")
        seq: List[Tuple[int, str]] = [(toks[first].n, "")]
        tied, end = bool(lead), first + 1
        ords = kind(first) == "ord"
        own = tied                      # whether the last number has the FLOOR word itself
        while True:
            w = own_word(end)
            if w is not None and not (level and toks[w].kind == "floor"):
                level = level or (toks[w].kind == "level" and not ords)
                end, tied = w + 1, True
                own = True
            # the next number of the chain
            j, marks = end, []
            while kind(j) in ("sep", "to", "dash") and text(j) != "WITH":
                marks.append(toks[j])
                j += 1
            if text(j) == "THE":
                j += 1
            led = kind(j) == ("level" if level else "floor") and kind(j + 1) in ("num", "ord") and bool(marks)
            if led:
                j += 1
            nxt = kind(j)
            if nxt not in ("ord", "num") or (nxt == "num" and not (led or (lead and not ords) or j <= last)) or (
                    nxt == "ord" and not ords and not led):
                break
            if nxt == "num" and toks[j].n > 99:
                break
            if nxt == "ord" and text(j + 1) in _STREET | _ISSUE and not (text(j + 1) in _STREET_OR_NOT and marks and tied):
                if tied or len(seq) > 1 or not marks:
                    break
                # "5TH & 6TH AVENUE": the whole chain is streets
                seq, end, tied = [], j + 2, False
                break
            if not marks and (tied or nxt == "num"):
                break                                        # "2ND FLOOR 3RD ..": two phrases, not one
            rng = any(m.kind in ("to", "dash") for m in marks)
            if rng and len(marks) > 1:
                break
            seq.append((toks[j].n, "range" if rng else "list" if marks else ""))
            own = led or bool(lead)
            end = j + 1
        if not seq:
            i = end
            continue
        if kind(first - 1) == "open" and plain and kind(end) == "close":
            end += 1
        numbers, why = _values(seq)
        after = text(end) if kind(end) == "word" else ""
        if not why and tied and not own and after and after not in _PLAN | _BETWEEN:
            why = f"nothing says what {nth(seq[-1][0]).lower()} counts"             # "2ND FLOOR & 3RD ZEBRA"
        if not why and lead and not ords and len(seq) > 1 and after in _COUNTED | _UNIT_OF:
            why = f"nothing says whether {seq[-1][0]} is a floor or counts something"      # "FLOOR 2 - 4 BEDROOM"
        out.append(_Phrase(i, end, numbers, tied, level, why))
        i = max(end, i + 1)
    return out


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _read(title: str) -> Read:
    toks, bad = _tokens(title)
    if toks is None:
        return Read(None, bad, frozenset(), ())
    n = len(toks)

    def kind(j):
        return toks[j].kind if 0 <= j < n else ""

    def text(j):
        return toks[j].text if 0 <= j < n else ""

    phrases = _phrases(toks)
    if phrases:
        for i, t in enumerate(toks):      # said first: it is why the numbers cannot be put together
            if t.kind == "word" and (t.text in _WHICH or (t.text == "ALTERNATE" and kind(i + 1) in ("floor", "level"))
                                     or (t.text == "ALTERNATING" and text(i + 1) not in ("TREAD", "TREADS"))):
                return Read(None, f"its title says {t.text}", frozenset(), ())
    names: List[str] = []
    drop: set = set()
    settled = {i for i, t in enumerate(toks) if t.kind == "settled"}
    has_floor_word = any(t.kind == "floor" for t in toks)

    # ── numbers that count something else ────────────────────────────────
    kept: List[_Phrase] = []
    for p in phrases:
        after = text(p.b)
        if not p.tied and (after in _ISSUE or after in _STREET) and len(p.numbers) == 1:
            joined = kind(p.a - 1) in ("sep", "to") and kind(p.a - 2) in ("floor", "ord", "level")
            if not (joined and after in _STREET_OR_NOT):
                settled.update(range(p.a, p.b + 1))
                continue
        if not p.tied and after in ("CELLAR", "BASEMENT"):        # "1ST CELLAR", "2ND CELLAR": levels of their own
            settled.update(range(p.a, p.b))
            continue
        kept.append(p)
    in_phrase = {i for p in kept for i in range(p.a, p.b)}

    # ── a pointer to another sheet: SEE, REFER TO or CONT. ON to the end of its bracket. Behind a plan that has its own
    #    floor it says where something else is drawn ("3RD FLOOR PLAN - SEE 5TH FLOOR FOR NOTES"); in front of one, or
    #    with one more floor joined to it, it cannot be told apart from the sheet's own
    for i, t in enumerate(toks):
        pointer = (t.text in _SEE and not (t.text == "REF" and kind(i + 1) not in ("ord", "num", "floor", "to", "settled"))) or (
            t.text in ("CONT", "CONTD", "CONTINUED") and text(i + 1) == "ON")
        if i in settled or not pointer:
            continue
        j = i
        while j < n and toks[j].kind not in ("open", "close"):
            j += 1
        there = [p for p in kept if i < p.a < j]
        if there or any(toks[k].text in _NAMED or toks[k].kind in ("floor", "level") for k in range(i + 1, j)):
            own = any(p.tied and not p.level and p.b <= i and any(toks[k].text in _PLAN for k in range(p.b, i)) for p in kept)
            more = any(toks[k].kind == "sep" for p in there for k in range(i + 1, p.a)) or any(
                toks[k].text in _NAMED and any(toks[m].kind == "sep" for m in range(i + 1, k)) for k in range(i + 1, j))
            if not own or more:
                return Read(None, f"it points to another floor after {t.text}", frozenset(), ())
            elsewhere = {_NAMED[toks[k].text] for k in range(i + 1, j) if toks[k].text in _NAMED}
            drop |= elsewhere - {_NAMED[toks[k].text] for k in range(n) if toks[k].text in _NAMED and not i < k < j}
            kept = [p for p in kept if p not in there]
        settled.update(range(i, j))
    # ── work of the next floor up or down, drawn on this one's plan: "2ND FLOOR PLAN (3RD FLOOR BEAMS ABOVE)"
    for p in [q for q in kept if q.tied and not q.level and len(q.numbers) == 1]:
        k = p.b
        while kind(k) == "word" and text(k) not in _OVER and text(k) not in _PLAN and k < p.b + 2:
            k += 1
        first = next((q for q in kept if q.tied and not q.level and q.b < p.a and not q.why), None)
        if first and text(k) in ("ABOVE", "BELOW") and (kind(p.a - 1) in ("open", "dash") or text(p.a - 1) == "WITH") and any(
                toks[m].text in _PLAN for m in range(first.b, p.a)) and p.numbers[0] == (
                    first.numbers[-1] + 1 if text(k) == "ABOVE" else first.numbers[0] - 1) and kind(k + 1) not in ("sep", "ord", "floor"):
            kept.remove(p)
            settled.update(range(p.a, k + 1))
    in_phrase = {i for p in kept for i in range(p.a, p.b)}

    # ── LEVEL n, and the names of floors no number can be put to ─────────
    levels = [p for p in kept if p.level and not (kind(p.a - 1) == "word" and text(p.a - 1) in ("CELLAR", "BASEMENT", "TYPE"))]
    if any(p.why for p in kept):
        return Read(None, next(p.why for p in kept if p.why), frozenset(), ())
    floors = [p for p in kept if not p.level]
    alias: List[Tuple[str, int, Optional[bool]]] = []          # (name, where, does it agree with the numbered floor)
    tied = [p for p in floors if p.tied]
    orphans = [p for p in floors if not p.tied]
    if not tied and len(orphans) == 1 and has_floor_word and not levels:
        o = orphans[0]
        # "TYPICAL FLOOR PLAN (2ND-5TH)", "FLOOR PLAN - 2ND": the title's FLOOR word has no other number
        if kind(o.b) not in ("word", "num", "mixed") or text(o.b) in _PLAN:
            tied, orphans = [o._replace(tied=True)], []
    numbered = set(x for p in tied for x in p.numbers)

    def marks_between(a: int, b: int) -> set:
        """The marks between two places: "list", "range", "dash", "plan"."""
        got = set()
        for j in range(a, b):
            if toks[j].kind == "sep":
                got.add("list")
            elif toks[j].kind == "to":
                got.add("range")
            elif toks[j].kind == "dash":
                got.add("dash")
            elif toks[j].text in _PLAN:
                got.add("plan")
        return got

    # several phrases on one title
    if tied:
        numbers = set(tied[0].numbers)
        for at, (p, q) in enumerate(zip(tied, tied[1:]), 1):
            got = marks_between(p.b, q.a)
            words = {toks[j].text for j in range(p.b, q.a)}
            each_a_plan = "plan" in got and "plan" in marks_between(
                q.b, tied[at + 1].a if at + 1 < len(tied) else n)
            told = any(toks[j].text in ("TYPICAL", "TYP") for j in range(max(p.b, q.a - 2), q.a))
            end_q = tied[at + 1].a if at + 1 < len(tied) else n
            if set(q.numbers) == numbers:
                pass
            elif not told and not _one_more(toks, p.b, q, end_q):
                return Read(None, f"it names {_said(numbers)} and {_said(q.numbers)}, and does not say both are drawn", frozenset(), ())
            elif words & _NOT_ONE_MORE and not told:
                return Read(None, f"it names {_said(numbers)} and {_said(q.numbers)}, and the words between them do not join them", frozenset(), ())
            elif "range" in got or not ("list" in got or each_a_plan or told or numbers <= set(q.numbers)):
                return Read(None, f"it names {_said(numbers)} and {_said(q.numbers)} with nothing that joins them", frozenset(), ())
            numbers |= set(q.numbers)
        for o in orphans:
            told = any(toks[j].text in ("TYPICAL", "TYP") for j in range(max(0, o.a - 2), o.a))
            clean = kind(o.b) not in ("word", "num", "mixed") or text(o.b) in _PLAN
            if not (clean and (told or numbers <= set(o.numbers))):
                return Read(None, f"it also prints {_said(o.numbers, True)}, with no FLOOR word of its own", frozenset(), ())
            numbers |= set(o.numbers)
        numbered = numbers
    elif orphans:
        return Read(None, f"it prints {_said(orphans[0].numbers, True)} with no FLOOR word of its own", frozenset(), ())

    roof_only = False

    def joined(at: int, end: int) -> bool:
        """Whether a list mark joins the level at [at, end) to a numbered floor."""
        for p in tied:
            a, b = (p.b, at) if p.b <= at else (end, p.a)
            between = [j for j in range(a, b)]
            if any(toks[j].kind in ("sep", "to") and toks[j].text != "/" for j in between):
                return True
        return False

    if tied:
        name = _named_neighbour(toks, tied, in_phrase, settled)
        if name:
            return Read(None, f"one of its floors has a name and no number ({name})", frozenset(), ())
        for p in tied:
            name = _nameless_neighbour(toks, p, settled)
            if name:
                return Read(None, f"one of its floors has a name and no number ({name})", frozenset(), ())
        more = next((t.text for i, t in enumerate(toks) if i not in settled and _says_more(toks, i, in_phrase)), None)
        if more:
            return Read(None, f"its title says {more}", frozenset(), ())
    for p in levels:
        name = "level " + "-".join(str(x) for x in (p.numbers[:1] + p.numbers[-1:] if len(p.numbers) > 1 else p.numbers))
        names.append(name)
        alias.append((name, p.a, True if set(p.numbers) == numbered else None if joined(p.a, p.b) else False))
    for i, t in enumerate(toks):
        nxt = i + 1
        if t.text in _STREET_FLOOR and kind(nxt) in ("floor", "level") and nxt not in in_phrase:
            names.append(f"{t.text.lower()} floor")
            alias.append((names[-1], i, None if joined(i, i + 2) else numbered == {1}))
        elif t.text == "GROUND" and text(i - 1) not in _OVER and (nxt == n or kind(nxt) in ("sep", "close", "dash") or text(nxt) in _PLAN):
            names.append("ground floor")
            alias.append((names[-1], i, None if joined(i, i + 1) else numbered == {1}))
        elif t.text in ("LOWER", "UPPER") and kind(nxt) in ("floor", "level") and nxt not in in_phrase:
            names.append(f"{t.text.lower()} level")
            alias.append((names[-1], i, None if joined(i, i + 2) else t.text == "UPPER" and bool(numbered) and min(numbered) > 1))
        elif t.text in ("ATTIC", "PODIUM"):
            names.append(t.text.lower())
            alias.append((names[-1], i, None if joined(i, i + 1) else False))
        elif t.text in _ROOF_OF_ITS_OWN and text(nxt) in ("ROOF", "ROOFS"):
            names.append({"LOW": "low", "LOWER": "low", "HIGH": "upper", "HIGHER": "upper"}.get(t.text, t.text.lower()) + " roof")
            if len(tied) == 1 and len(tied[0].numbers) == 1 and not alias and (
                    tied[0].b == i or (tied[0].a == i + 3 and text(i + 2) in ("AT", "OF", "ON", "OVER"))):
                numbered, roof_only = set(), True          # "3RD FLOOR SETBACK ROOF": the roof at that floor, not the floor
        elif t.text == "ROOF" and text(nxt) in ("TERRACE", "TERRACES"):
            names.append("roof terrace")
        elif not tied and not levels and i not in settled:
            name = _a_name(toks, i)
            if name and (not any(x.text in _NAMED for x in toks) or any(x.kind == "sep" for x in toks)):
                names.append(name)                     # beside CELLAR with no list mark it is a second name of the cellar
    if roof_only:
        return Read((), None, frozenset({"roof"}), tuple(dict.fromkeys(names)))
    if numbered and alias:
        for name, _at, agrees in alias:
            if agrees is None:
                return Read(None, f"one of its floors has a name and no number ({name})", frozenset(), tuple(dict.fromkeys(names)))
            if not agrees:
                return Read(None, f"it says {name} and {_said(numbered)}: the two do not agree", frozenset(), tuple(dict.fromkeys(names)))
        said = {a[0] for a in alias}
        names = [x for x in names if x not in said]

    # ── the roof, a mezzanine, the cellar beside a numbered floor ────────
    named = [(i, _NAMED[t.text]) for i, t in enumerate(toks) if t.text in _NAMED and i not in settled
             and not (t.text == "ROOF" and (text(i - 1) in _ROOF_OF_ITS_OWN or text(i + 1) in ("TERRACE", "TERRACES")))]
    for i, level in named:
        if not tied:
            j = next((k for k, _l in named if k > i), None)
            if j is not None and _l_differs(named, i, j) and "range" in marks_between(i, j):
                return Read(None, "it names a range between two levels that have no number", frozenset(), tuple(names))
            continue
        p = min(tied, key=lambda q: (q.a - i) if q.a > i else (i - q.b + 1))
        a, b = (p.b, i) if p.b <= i else (i + 1, p.a)
        got = {"list" for j in range(a, b) if toks[j].kind == "sep"} | {k for k in marks_between(a, b) if k != "list"}
        only = len(p.numbers) == 1
        if p.a > i and "list" in got and "plan" in got and not _its_own_plan(toks, p.b, n, True):
            # "ROOF PLAN & 7TH FLOOR MECHANICAL ROOM"
            return Read(None, f"it names the {level} and {_said(p.numbers)}, and does not say both are drawn", frozenset(), tuple(names))
        if (text(i + 1) in _DOCUMENT and "list" in got) or (level == "roof" and text(i + 1) in _ON_A_ROOF) or (
                p.b <= i and "list" in got and "plan" in got and text(i + 1) in _THINGS and not any(t.text in _PLAN for t in toks[i + 1:])):
            drop.add(level)                                  # "4TH FLOOR PLAN & ROOF DETAILS"
        elif "range" in got:
            return Read(None, f"a range from the {level} and {_said(p.numbers)} does not say which floors are between them", frozenset(), tuple(names))
        elif "list" in got:
            continue
        elif level == "penthouse" and only:
            drop.add(level)                                  # the penthouse is that floor
        elif level == "cellar" and "dash" in got and p.numbers[:1] == (1,) and (kind(i + 1) != "word" or text(i + 1) in _PLAN):
            continue                                         # nothing lies between the cellar and the 1st floor
        elif a == b and p.b == i and only and level in ("roof", "mezzanine") and len(tied) == 1:
            # "5TH FLOOR ROOF": the roof over part of it. "1ST FLOOR MEZZANINE": the mezzanine
            numbered = set()
            if level == "roof":
                drop.add(level)
                names.append(f"{nth(p.numbers[0]).lower()} floor roof")
        else:
            return Read(None, f"it says {level} beside {_said(p.numbers)} with nothing that joins them", frozenset(), tuple(names))

    # ── the rest: words that move a floor, and numbers nothing explains ──
    loose = None if numbered or levels or names else _loose_number(toks, settled, in_phrase, has_floor_word)
    if tied:
        for i, t in enumerate(toks):
            if i in settled or i in in_phrase:
                continue
            if t.kind == "word":
                nxt, prev = i + 1, text(i - 1)
                if (t.text in ("UP", "UPWARD", "UPWARDS", "DOWN", "LOWER", "HIGHER") and (prev in ("AND", "OR", "&") or kind(nxt) == "to")) \
                        or (t.text == "BETWEEN" and nxt in in_phrase) \
                        or (t.text == "FROM" and any(p.a == nxt and len(p.numbers) == 1 for p in tied)):
                    return Read(None, f"its title says {t.text}", frozenset(), tuple(names))
                if t.text in _OVER and not _over_settled(toks, i, in_phrase):
                    return Read(None, f"its title says {t.text}", frozenset(), tuple(names))
            elif t.kind == "to" and t.text != "TO" and i + 1 in in_phrase:
                return Read(None, "it names a range and not the floor it starts at", frozenset(), tuple(names))
            elif t.kind == "floor" and text(i - 1) in ("TYPICAL", "TYP") and any(
                    toks[j].text in ("&", "AND", "+") for p in tied for j in range(min(i, p.b), max(i, p.a))):
                return Read(None, "it names a typical floor beside a numbered one", frozenset(), tuple(names))
            elif t.kind == "num" and not _number_settled(toks, i, in_phrase):
                return Read(None, f"nothing says what the number {t.text} in its title counts", frozenset(), tuple(names))
            elif t.kind == "mixed" and not _WITH_UNIT.fullmatch(t.text) and not _label_settled(toks, i):
                return Read(None, f"nothing says what {t.text} in its title is", frozenset(), tuple(names))
    elif loose:
        return Read(None, f"nothing says whether {loose} in its title is a floor or counts something", frozenset(), ())
    elif has_floor_word and any(t.text in ("EVEN", "ODD") and kind(i + 1) == "floor" for i, t in enumerate(toks)):
        return Read(None, "its title says EVEN or ODD floors and does not list them", frozenset(), tuple(names))
    return Read(tuple(sorted(numbered)), None, frozenset(drop), tuple(dict.fromkeys(names)))


def _loose_number(toks: Sequence[_T], settled, in_phrase, has_floor_word: bool) -> Optional[str]:
    """A number that may be a floor, in a title no floor is read from: "2 FLOOR PLANS", "FLOOR PLANS - 1, 2 & ROOF", "2F PLAN",
    "2D FLOOR PLAN". One a label, a unit or a counted thing explains is not one."""
    plan = any(t.text in _PLAN for t in toks)
    for i, t in enumerate(toks):
        if i in settled or i in in_phrase:
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if t.kind == "num" and 0 < t.n < 100:
            if plan and [x.text for x in toks[i + 1:i + 3]] == ["/", "F"]:
                return f"{t.text}/F"
            if nxt and nxt.kind == "floor" and i + 2 < len(toks) and toks[i + 2].text in _A_BUILDING:
                continue                                  # "NEW 4 FLOOR BUILDING - ROOF PLAN"
            if has_floor_word and not (nxt and nxt.text in _COUNTED | _UNIT_OF) and not _number_settled(toks, i, in_phrase):
                return t.text
        elif t.kind == "mixed" and not _label_settled(toks, i):
            if (plan and re.fullmatch(r"\d{1,2}(?:F|FL|FLR)", t.text)) or (
                    re.fullmatch(r"[23]D", t.text) and nxt and nxt.kind == "floor"):
                return t.text
    return None


def _l_differs(named, i, j) -> bool:
    at = dict(named)
    return at[i] != at[j]


def _said(numbers, bare: bool = False) -> str:
    got = [nth(x).lower() for x in sorted(numbers)]
    if len(got) > 3 and got == [nth(x).lower() for x in range(min(numbers), max(numbers) + 1)]:
        got = [f"{got[0]} to {got[-1]}"]
    return ", ".join(got) + ("" if bare else " floor")


def _nameless_neighbour(toks: Sequence[_T], p: _Phrase, settled) -> Optional[str]:
    """A floor with a name and no number that a list or a range joins to a numbered phrase: "GROUND THRU 5TH FLOOR", "LOBBY & 2ND
    FLOOR", "2ND THRU TOP FLOOR". One slash beside the 1st floor alone is a second name of it ("GROUND / 1ST FLOOR")."""
    n = len(toks)

    def marks(j: int, step: int) -> int:
        while 0 <= j < n and toks[j].kind in ("sep", "to", "dash") and toks[j].text != "WITH":
            j += step
        return j

    def counts(got: Sequence[_T]) -> bool:
        return any(m.kind in ("sep", "to") for m in got) and not (p.numbers == (1,) and len(got) == 1 and got[0].text == "/")

    j = marks(p.a - 1, -1)
    got = toks[j + 1:p.a]
    if j >= 0 and j not in settled and toks[j].kind == "word" and counts(got):
        w, prev = toks[j].text, toks[j - 1] if j else None
        address = w in _IN_AN_ADDRESS and prev is not None and prev.kind in ("word", "num", "settled") and prev.text not in _BETWEEN | {"THE"}
        if (w in _NO_NUMBER and not address) or (got[0].text in ("THRU", "THROUGH") and w not in _NAMED and w not in _DOCUMENT):
            return w.lower()
    k = marks(p.b, 1)
    got = toks[p.b:k]
    if k < n and toks[k].kind == "word" and counts(got):
        w, nxt = toks[k].text, toks[k + 1] if k + 1 < n else None
        ends = nxt is None or nxt.kind in ("close", "dash", "sep", "floor", "level") or _to_its_plan(toks, k + 1)
        if (w in _NO_NUMBER and ends) or (got[-1].kind == "to" and w in _AN_END):
            return w.lower()
    # behind this floor's own PLAN, with a plan of its own: "2ND FLOOR HVAC PLAN & PARLOR HVAC PLAN"
    k = next((i + 1 for i in range(p.b, n) if toks[i].text in _PLAN), None) if _to_its_plan(toks, p.b) else None
    while k and k < n and toks[k].text in _PLAN:            # FRAMING PLAN
        k += 1
    if k and k + 1 < n and toks[k].kind == "sep" and toks[k].text != "WITH" and toks[k + 1].text in ("PARLOR", "PARLOUR", "GARDEN") and _to_its_plan(toks, k + 2):
        return toks[k + 1].text.lower()
    return None


def _to_its_plan(toks: Sequence[_T], i: int) -> bool:
    """Whether a PLAN stands at `i`, or a trade's words and then one: "PLAN", "DOMESTIC WATER PLAN"."""
    while i < len(toks) and toks[i].text in _A_TRADES_PLAN:
        i += 1
    return i < len(toks) and toks[i].text in _PLAN


def _a_name(toks: Sequence[_T], i: int) -> Optional[str]:
    """The floor whose name begins at `i`, in a title with no numbered floor: "PARLOR FLOOR PLAN", "PLAZA LEVEL", "LEVEL P2", "LOFT PLAN",
    "CRAWL SPACE PLAN". Before FLOOR PLAN only a word that names a place counts ("DIMENSION FLOOR PLAN" does not); LEVEL is always one."""
    n, t = len(toks), toks[i]
    nxt, after = toks[i + 1] if i + 1 < n else None, toks[i + 2] if i + 2 < n else None

    def ends(x):                    # the title, a mark, or its PLAN within three words ("GARDEN FLOOR DOMESTIC WATER PLAN")
        if x is None or x.kind in ("sep", "close", "dash", "open", "settled"):
            return True
        k = next(j for j in range(i + 1, n) if toks[j] is x)
        return any(toks[j].text in _PLAN and all(y.kind == "word" for y in toks[k:j]) for j in range(k, min(k + 4, n)))
    if t.kind == "mixed" and re.fullmatch(r"[A-Z]{1,2}\d{1,2}", t.text) and (
            (nxt is not None and nxt.kind == "level") or (i and toks[i - 1].kind == "level")):
        return f"level {t.text.lower()}"
    if t.kind != "word":
        return None
    if t.text == "CRAWL" and nxt is not None and nxt.text == "SPACE" and ends(after) or t.text == "CRAWLSPACE" and ends(nxt):
        return "crawl space"
    if t.text == "LOFT" and ends(nxt):
        return "loft"
    if t.text == "SKY" and nxt is not None and nxt.text == "LOBBY" and ends(after):
        return "sky lobby"
    if t.text == "TIER" and nxt is not None and nxt.kind == "num" and ends(after):
        return f"tier {nxt.n}"
    if nxt is None or nxt.kind not in ("floor", "level") or nxt.text.endswith("S") or not ends(after) or t.text in _NO_NAME \
            or t.text in _NAMED or t.text in _STREET_FLOOR | {"LOWER", "UPPER"}:
        return None
    if t.text in _A_PLACE or (nxt.kind == "level" and t.text not in _TRADE_WORDS | _PLAN):
        return f"{t.text.lower()} {'level' if nxt.kind == 'level' else 'floor'}"
    return None


def _named_neighbour(toks: Sequence[_T], tied: Sequence[_Phrase], in_phrase, settled) -> Optional[str]:
    """A floor with a name of its own that a list mark joins to a numbered floor, on either side: "PARLOR FLOOR & 2ND FLOOR PLAN", "2ND
    FLOOR PLAN & GARDEN FLOOR PLAN", "2ND FLOOR & LOFT PLAN"; or a level that is not the floor it stands behind ("2ND FLOOR LOFT PLAN").
    Any word does before its own FLOOR when a mark follows it, or when it alone stands between the numbered FLOOR, a mark and FLOOR."""
    n = len(toks)
    ends = {p.b for p in tied}
    alone = any(p.numbers == (1,) for p in tied)
    for i, t in enumerate(toks):
        if i in settled or i in in_phrase or t.kind != "word" or t.text in _NO_NAME or t.text in _NAMED:
            continue
        if t.text in _BESIDE_A_FLOOR and i in ends and (i + 1 == n or toks[i + 1].text == "SPACE" or _to_its_plan(toks, i + 1)):
            return t.text.lower()
        nxt = toks[i + 1] if i + 1 < n else None
        a_floor = nxt is not None and nxt.kind in ("floor", "level") and i + 1 not in in_phrase and not nxt.text.endswith("S")
        name = _a_name(toks, i)
        k = i - 1                                              # "WALK-OUT LEVEL"
        while k > 0 and toks[k].kind == "dash" and toks[k - 1].kind == "word" and k - 1 not in in_phrase and toks[k - 1].text not in _PLAN:
            k -= 2
        before = toks[k] if k >= 0 else None
        if a_floor and not name:
            marked = i + 2 < n and toks[i + 2].kind in ("sep", "to") and toks[i + 2].text != "WITH"
            # behind another plan's own PLAN: "2ND FLOOR PLAN & COMMERCIAL FLOOR PLAN". A bare "& MECHANICAL FLOOR PLAN" is that trade's
            its_plan = k > 0 and toks[k - 1].text in _PLAN and (t.text in ("COMMERCIAL", "RESIDENTIAL") or (
                t.text == "MECHANICAL" and (nxt.kind == "level" or (i + 2 < n and toks[i + 2].text not in ("PLAN", "PLANS") and _to_its_plan(toks, i + 2)))))
            if marked or (before is not None and before.kind in ("sep", "to") and before.text != "WITH" and (k in ends or its_plan)):
                name = f"{t.text.lower()} {'level' if nxt.kind == 'level' else 'floor'}"
        if not name:
            continue
        if k < i - 1:
            name = "-".join(x.text.lower() for x in toks[k + 1:i] if x.kind == "word") + "-" + name
        last = i + 2 if a_floor or t.text in ("CRAWL", "SKY", "TIER") else i + 1
        for p in tied:
            between = toks[p.b:k + 1] if p.b <= i else toks[last:p.a]
            got = [x for x in between if x.kind in ("sep", "to") and x.text != "WITH"]
            mark = max((j for j, x in enumerate(between) if x in got), default=0)        # right behind the mark stands the floor or its name
            if got and all(x.kind in ("sep", "to", "dash", "word") for x in between[:mark]) and all(
                    x.text in _BETWEEN | _TRADE_WORDS | {"THE"} for x in between[mark + 1:]) \
                    and not (alone and len(got) == 1 and got[0].text == "/"):
                return name
    return None


def _says_more(toks: Sequence[_T], i: int, in_phrase) -> bool:
    """A word or a mark that says there are more floors than the title lists: "AND REMAINING FLOORS", "ALL RESIDENTIAL FLOORS", "EACH
    2ND FLOOR", "2ND FLOOR UP", "TYP. UPPER FLOORS", "TYP. FOR ALL", "2ND FLOOR PLAN THRU TOP", "(2ND FLOOR +)"."""
    t, n = toks[i], len(toks)
    nxt = toks[i + 1] if i + 1 < n else None
    if t.text in _MORE:
        return True
    if t.kind == "to":
        return bool(nxt and nxt.text in _AN_END and not (i + 2 < n and toks[i + 2].text == "OF"))        # "TO TOP OF SLAB" is a height
    if t.text == "+":
        return i - 1 in in_phrase and (nxt is None or nxt.kind == "close")
    if t.text in ("UP", "UPWARD", "UPWARDS"):
        return i - 1 in in_phrase or (i > 1 and toks[i - 1].kind in ("dash", "open") and i - 2 in in_phrase)
    if t.text == "UPPER":
        return bool(nxt and nxt.kind in ("floor", "level") and nxt.text.endswith("S"))
    if t.text not in ("ALL", "EACH"):
        return False
    if t.text == "EACH" and i + 1 in in_phrase:
        return True
    if t.text == "ALL" and (nxt is None or nxt.kind in ("close", "dash")) and i > 1 and toks[i - 1].text in ("FOR", "OF", "AT") \
            and any(x.text in ("TYP", "TYPICAL") for x in toks[max(0, i - 3):i]):
        return True
    k = i + 1
    if k < n and toks[k].kind == "word" and toks[k].text not in _PLAN:
        k += 1
    return k < n and toks[k].kind in ("floor", "level") and (k == i + 1 or t.text == "EACH" or toks[k].text.endswith("S"))


def _one_more(toks: Sequence[_T], after: int, q: _Phrase, end: int) -> bool:
    """Whether a second floor phrase is one more floor the sheet draws: a mark stands right in front of it, or a plan has just
    ended there, and what follows is a PLAN of its own, not a thing on that floor. "2ND FLOOR PLAN W/ 3RD FLOOR BEAMS" and
    "2ND FLOOR PLAN & 3RD FLOOR STAIR PLAN" draw the 2nd floor alone."""
    skip = _BETWEEN | _PLAN | _TRADE_WORDS | {"THE"}
    j = q.a - 1
    if j - 1 >= after and toks[j - 1].text in _LABELS:
        j -= 2                                            # "BUILDING A 2ND FLOOR / BUILDING B 3RD FLOOR PLAN"
    if not (j >= after and (toks[j].text in _PLAN or toks[j].text == "|")):
        while j >= after and (toks[j].text in skip or toks[j].kind in ("open", "floor")):
            j -= 1
        if j >= after and not (toks[j].kind in ("sep", "to", "dash", "close") and toks[j].text != "WITH"):
            return False
    return _its_own_plan(toks, q.b, end, any(t.text in _PLAN for t in toks[after:q.a]))


def _its_own_plan(toks: Sequence[_T], a: int, end: int, ended: bool) -> bool:
    """Whether the words behind a floor, up to the next one, leave it a floor's plan. `ended`: a plan before it has had its own
    PLAN word, so this one needs its own ("2ND FLOOR PLAN & 3RD FLOOR OPENINGS")."""
    rest = toks[a:end]
    first = next((t.text for t in rest if t.kind == "word"), None)
    if first is None or first in _ALIKE:
        return True
    at = next((k for k, t in enumerate(rest) if t.text in _PLAN), None)
    if ended:
        return at is not None and not any(t.text in _THINGS or t.text in _DOCUMENT for t in rest[:at])
    return at is not None or not any(t.text in _THINGS for t in rest)


def _over_settled(toks: Sequence[_T], i: int, in_phrase) -> bool:
    """ABOVE, BELOW, OVER, UNDER that speak of a thing and not of a floor: "BELOW SLAB", "OVER GARAGE", "BEAMS ABOVE"."""
    nxt = toks[i + 1] if i + 1 < len(toks) else None
    prev = toks[i - 1] if i else None
    j = i + 1
    while j < len(toks) and toks[j].text == "THE":
        j += 1
    if j in in_phrase:                                    # "PIPING BELOW 1ST FLOOR": work of another level
        return False
    if nxt is not None and nxt.text in _NO_LEVEL:
        return True
    if prev is not None and (i - 1 in in_phrase or prev.kind == "sep" or prev.text == "OR"):
        return False                                      # "3RD FLOOR AND ABOVE HVAC PLAN"
    if nxt is not None and nxt.kind == "word" and nxt.text not in _NAMED and nxt.text not in _PLAN:
        return True
    return bool(prev and prev.kind == "word" and i - 1 not in in_phrase and prev.text not in _PLAN and prev.text not in _NAMED
                and prev.text not in ("SLAB", "OR", "AS", "IS", "THE", "ALL"))


def _number_settled(toks: Sequence[_T], i: int, in_phrase) -> bool:
    """A plain number that counts something else: a label's (BUILDING 2), a measure, a thing counted (3 BEDROOM), an address,
    or one no building has a floor for."""
    t = toks[i]
    if t.n > 99:
        return True
    j = i - 1
    while j >= 0 and (toks[j].kind in ("num", "mixed", "ord") and j not in in_phrase or toks[j].text in ("&", ",", "AND", "-", "TO", "THRU", "/")):
        j -= 1
    if j >= 0 and (toks[j].text in _LABELS or (j and re.fullmatch("[A-Z]", toks[j].text) and toks[j - 1].text in ("GROUP", "CLASS"))):
        return True                                       # "BUILDING 2", "USE GROUP R-2"
    nxt = toks[i + 1] if i + 1 < len(toks) else None
    if nxt and nxt.kind == "dash" and i + 2 < len(toks) and toks[i + 2].text in _COUNTED:
        return True                                       # "4-STORY BUILDING"
    return bool(nxt and nxt.kind == "word" and nxt.text not in _TIMES and nxt.text not in _PLAN and nxt.text not in _WHICH and nxt.text not in _OVER
                and nxt.text not in _NAMED and nxt.text not in ("OR", "TYPICAL", "TYP"))


def _label_settled(toks: Sequence[_T], i: int) -> bool:
    """"APARTMENTS 2A TO 2D", "TYPE B1", "RM 2A"."""
    j = i - 1
    while j >= 0 and (toks[j].kind in ("num", "mixed") or toks[j].text in ("&", ",", "AND", "-", "TO", "THRU", "/")):
        j -= 1
    return j >= 0 and toks[j].text in _LABELS


read = functools.lru_cache(maxsize=8192)(_read)
