"""THE sheet-role module of the clash path: for a sheet number and title, its discipline(s), its role and the floors it covers.

Every reader of the clash path asks HERE (plan_structural.pair_by_level / title_level(s) / plan_index / plan_series, plan_clash's
pair gate and notes pages, plan_clash_concrete's gate, plan_sleeves' A-plan pick and plumbing test, plan_stacks' plumbing test):
there is no second grammar. plan_sheet_roles keeps its own classify_sheet for the readers that want "no discipline" on a
number/title conflict (set health, the pass); it SHARES this module's prefix map and word list by import, so they cannot drift apart.

Real titles combine things: "PLUMBING & HVAC", "FIRST FLOOR & SITE PLAN", "ROOF & MECHANICAL BULKHEAD PLAN", "CELLAR &
FOUNDATION PLAN". So:

  discipline   the sheet number's letters first, in any separator style (P-101, P101, P.101, P1.01) and any prefix length
               (AR-, ST-, PL-, MEP-, MP-); a combined MEP / MP sheet is BOTH plumbing and mechanical. The title decides only
               when the number has no known prefix (then the index's discipline). A title word that names another discipline
               never takes a discipline away.
  floors       `floors_of(title)`: the levels a title names, as ("FLOOR_4",), ("FLOOR_5", "FLOOR_6", "FLOOR_7") for a typical
               plan that prints them, ("BULKHEAD", "ROOF") for "ROOF & MECHANICAL BULKHEAD PLAN". () when it names none or the
               naming is ambiguous. A single level is covered by a compound plan that names it (`same_floor`).
  role         plan | notes | details | sections | wall_elevations | schedule | not_a_plan | untitled. A plan is a sheet whose
               title names a floor, level, roof, cellar ... AND says PLAN (or names a bare level), and carries none of the words
               that make a sheet no plan of a level (the FULL list: elevation, section, detail, schedule, diagram, riser, notes,
               legend, reflected ceiling, key plan, enlarged, unit plan, plot, survey, zoning, life safety, egress, demolition,
               finish, furniture, cover, index, energy, ADA, accessibility, isometric, height, deductions, floor area, lot,
               coverage, gridlines, renders, underground). SITE is not one: "FIRST FLOOR & SITE PLAN" is a plan of floor 1.
  two plans of one floor
               kept together only when both are plain plans of it. A plan that is a fire-separation, smoke or occupancy plan
               of the floor is set aside for the plain plan, and the choice is returned (never silent).
  notes pages  a structural sheet whose title says NOTES, DETAILS, TYPICAL, SECTIONS, SCHEDULE, LEGEND, ABBREVIATIONS, CRITERIA,
               WALLS, ELEVATIONS or REINFORCING, or that has no title at all.
"""
from __future__ import annotations

import functools
import itertools
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from lib import plan_sheet_roles as R
from lib.plan_text import one_trade, sheet_letters

_PLAN_WORD = re.compile(r"\bPLANS?\b", re.I)
#: sheets that are no plan of a level whatever else the title says: plan_sheet_roles' FULL list (one list, imported), without SITE
#: ("FIRST FLOOR & SITE PLAN" is a plan of floor 1; a "SITE PLAN" names no floor and is no plan of one anyway)
_NOT_A_PLAN = re.compile(R._NOT_A_PLAN.pattern.replace("|SITE|", "|"), re.I)
#: plans OF a floor made for one purpose: the plain floor plan is preferred to them
#: A plan of a floor that is NOT the plan the other trades are drawn on. It never stands for the floor, however alone it is: two answers
#: to one question (ALTERNATE, OPTION, SCHEME), what is taken away (DEMOLITION), one trade's layer over the floor (POWER, LIGHTING ...),
#: a piece of it (PARTIAL, ENLARGED). A closed list: a word that is not here and not in the title parser's vocabulary is not read at all.
NOT_THE_PLAN = frozenset({"ALTERNATE", "ALT", "ALTERNATIVE", "OPTION", "OPTIONAL", "SCHEME", "DEMOLITION", "DEMO", "REMOVAL", "REMOVALS", "POWER",
                          "LIGHTING", "TELECOM", "DATA", "SECURITY", "SIGNAGE", "FURNITURE", "FINISH", "FINISHES", "PARTIAL", "ENLARGED"})
#: what an existing-conditions plan says of itself: set aside only where the set also has a plan of that floor that is not one
EXISTING = "EXISTING"


def _secondary(title: Any) -> bool:
    """A plan made for another purpose (fire separation, smoke, occupancy, life safety, egress, site, key: plan_title_floors.purpose(), the
    ONE list of those) or another plan of the floor beside the one it is built from (NOT_THE_PLAN)."""
    from lib import plan_title_floors as TF
    return TF.purpose(title) == "secondary" or bool(_words(title) & NOT_THE_PLAN)


def _words(title: Any) -> set:
    return set(re.findall(r"[A-Z]+", str(title or "").upper()))


def _purpose_words(title: Any) -> str:
    from lib import plan_title_floors as TF
    return " ".join(w.lower() for w in re.findall(r"[A-Z]+", str(title or "").upper()) if w in TF.PURPOSE_WORDS or w in NOT_THE_PLAN)


# ── titles a professional writes for a plan of several floors, read whole or not at all ─────────────────────────────────────────────
# plan_title_floors reads what the slab and deck readers may trust and leaves these to its callers. Here each form is matched from the
# first letter to the last: the floors, FLOOR and PLAN words, and trade words of a closed list. One word more and it is not read.
_ORDS = r"\d{1,2}(?:ST|ND|RD|TH)"
_TO, _AND = r"\s*(?:-|TO|THRU|THROUGH)\s*", r"\s*(?:,\s*&|,\s*AND\b|,|&|\bAND\b|/)\s*"
_SPAN = rf"(?:{_ORDS}(?:{_TO}{_ORDS})?|\d{{1,2}}\s*-\s*{_ORDS})"                       # 4TH, 4TH-6TH, 4-6TH
_LIST = rf"{_SPAN}(?:{_AND}{_SPAN})*"
_BARE = rf"\d{{1,2}}(?:{_TO}\d{{1,2}})?(?:{_AND}\d{{1,2}}(?:{_TO}\d{{1,2}})?)*"
_FLW = r"(?:FLOORS?|FLRS?|FLS?)\b\.?"
_TRADES = (r"(?:(?:PROPOSED|NEW|EXISTING|ARCHITECTURAL|STRUCTURAL|FRAMING|FORMWORK|SLAB|PLUMBING|SANITARY|SOIL|STORM|WASTE|VENT|DOMESTIC|WATER|GAS|PIPING|"
           r"MECHANICAL|HVAC|DUCTWORK|VENTILATION|ELECTRICAL|SPRINKLER|STANDPIPE|SLEEVE|SLEEVES|CONSTRUCTION|PARTITION|DIMENSION|DRAINAGE|SUPPLY|&|AND)"
           r"(?:\s*,\s*(?=[A-Z&])|\s+))*")
_LEAD = r"(?P<lead>(?:(?:PROPOSED|NEW|EXISTING|ARCHITECTURAL|TYPICAL|TYP\.?)\s+)*)"
_PLAIN_FORMS = tuple(re.compile("^" + f + "$") for f in (
    rf"{_LEAD}(?P<of>{_LIST})\s*(?:(?:TYPICAL|TYP\.?)\s+)?{_FLW}\s+(?P<mid>{_TRADES})PLANS?(?:\s*\(?\s*TYP(?:ICAL|\.)?\s*\)?)?",  # 4TH-6TH FL. PLAN
    rf"{_LEAD}(?:TYPICAL|TYP\.?)\s+{_FLW}\s+(?P<mid>{_TRADES})PLANS?\s*[-:,(]\s*(?P<of>{_LIST})\s*(?:{_FLW})?\s*\)?",             # TYPICAL FLOOR PLAN (4TH-6TH)
    rf"{_LEAD}(?:TYPICAL|TYP\.?)\s+{_FLW}\s+(?P<mid>{_TRADES})PLANS?\s*[-:,(]?\s*(?P<word>FLOORS|LEVELS)\s+(?P<bare>{_BARE})\s*\)?",  # TYPICAL FLOOR PLAN - FLOORS 4-6
    rf"{_LEAD}(?P<word>FLOORS?|LEVELS?)\s+(?P<bare>{_BARE})\s+(?P<mid>(?:FLOOR\s+)?{_TRADES})PLANS?",                                 # FLOORS 4-6 PLAN, LEVELS 4-6 PLAN
    rf"{_LEAD}(?P<mid>(?:FLOOR\s+)?{_TRADES})PLANS?\s*[-:,(]?\s*(?P<word>FLOORS|LEVELS)\s+(?P<bare>{_BARE})\s*\)?",                  # PLAN - FLOORS 4-6
    rf"{_LEAD}(?P<of>{_ORDS})\s*{_FLW}\s+(?P<mid>{_TRADES})PLANS?\s*[-,(]\s*(?P<sim>{_LIST})\s*(?:{_FLW})?\s+(?:SIMILAR|SIM\.?)\s*\)?",  # 4TH FLOOR PLAN (5TH & 6TH SIMILAR)
))
_ORD_WORD = {w: n for n, w in enumerate("FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH ELEVENTH TWELFTH THIRTEENTH FOURTEENTH "
                                        "FIFTEENTH".split(), 1)}


def _ordinal(n: int) -> str:
    return f"{n}" + ("TH" if 10 <= n % 100 <= 20 else {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH"))


def _numbers(text: str) -> Optional[List[int]]:
    """[4, 5, 6] of "4TH-6TH", "4TH, 5TH & 6TH", "4-6"; None for a range that runs backwards, a floor named twice, or one past the parser's top."""
    from lib import plan_title_floors as TF
    got: List[int] = []
    for part in re.split(_AND, text.strip()):
        n = [int(x) for x in re.findall(r"\d+", part)]
        if len(n) not in (1, 2) or n[0] > n[-1] or (len(n) == 2 and n[0] == n[1]):
            return None
        got += range(n[0], n[-1] + 1)
    return got if got == sorted(set(got)) and got[0] >= 1 and got[-1] <= TF.MAX_FLOOR else None


@functools.lru_cache(maxsize=4096)
def _plain(title: str) -> Optional[Tuple[Tuple[str, ...], str]]:
    """(the levels, the same title written for one of them) for a title in one of the plain forms above, else None. The second is what the
    title parser is asked everything else of (what the plan is for, whether it is the whole floor)."""
    from lib import plan_title_floors as TF
    in_levels = title.endswith(TF.COUNTS_IN_LEVELS)         # LEVEL n is this set's floor n (one_numbering)
    t = re.sub(r"\s+", " ", re.sub("[\u2010-\u2015\u2212]", "-", title.rstrip(TF.COUNTS_IN_LEVELS).upper())).strip(" .")
    t = re.sub(r"\b(" + "|".join(_ORD_WORD) + r")\b", lambda m: _ordinal(_ORD_WORD[m.group(1)]), t)
    for rx in _PLAIN_FORMS:
        m = rx.match(t)
        if not m:
            continue
        g = m.groupdict()
        nums = _numbers(g.get("of") or g.get("bare"))
        also = _numbers(g["sim"]) if g.get("sim") else []
        if not nums or also is None or set(nums) & set(also):
            return None
        fam = "LEVEL" if str(g.get("word") or "").startswith("LEVEL") and not in_levels else "FLOOR"
        nums = sorted(nums + also)
        # the form was read whole, so a trade word the parser does not know is left out of what it is asked
        mid = " ".join(w for w in re.findall(r"[A-Z]+", g.get("mid") or "") if w not in ("FLOOR", "CONSTRUCTION", "AND") and w in TF.VOCABULARY)
        lead = " ".join(w for w in (g.get("lead") or "").split() if not w.startswith("TYP"))
        one = f"LEVEL {nums[0]}" if fam == "LEVEL" else f"{_ordinal(nums[0])} FLOOR"
        return tuple(f"{fam}_{n}" for n in nums), " ".join(f"{lead} {one} {mid} PLAN".split())
    return None


def _read_as(title: Any) -> Any:
    """The title the parser is asked of: a plain form it cannot read, written for one of its floors, else the title itself."""
    from lib import plan_title_floors as TF
    if len(str(title or "")) > TF.MAX_TITLE or TF.parse(title)["status"] != "unparsed" or TF.levels_said(title):
        return title
    got = _plain(str(title or ""))
    return got[1] if got else title


_NOTES_TITLE = re.compile(r"\b(NOTES?|DETAILS?|TYPICAL|TYP|SECTIONS?|SCHEDULES?|LEGENDS?|ABBREVIATIONS?|CRITERIA|WALLS?|ELEVATIONS?|"
                          r"REINFORC(?:ING|EMENT))\b", re.I)
_LEVEL_WORD = re.compile(r"\b(FLOORS?|FLRS?|LEVELS?|ROOF|MEZZANINE|PENTHOUSE|BULKHEAD|CELLAR|BASEMENT)\b", re.I)

#: combined sheets: one number, two disciplines
_COMBINED = {"MEP": ("P", "M"), "MP": ("P", "M")}
_LETTERS = R._NUM
#: a plan sheet number: letters (any prefix), an optional separator (A-103, A103, A.103, A 103), series digit, two-digit number, optional .NN
PLAN_NUMBER = re.compile(r"^([A-Z]{1,3})[-.\s]?(\d)\.?(\d\d)(?:\.(\d\d))?$")


# ── discipline ─────────────────────────────────────────────────────────────

def disciplines_of(page: Dict[str, Any]) -> Tuple[str, ...]:
    """The discipline codes of a sheet: its number's prefix (MEP and MP are plumbing AND mechanical), else the title's words
    (plumbing and mechanical together when both are named), else the index's. () when nothing says. Never nulled because two disagree."""
    num = str(page.get("sheet_number") or "").strip()
    m = _LETTERS.match(num) if num else None
    if m and m.group(1).upper() in _COMBINED:
        return _COMBINED[m.group(1).upper()]
    d = R._prefix(num) if num else None
    if d:
        return (d,)
    title = str(page.get("sheet_title") or "")
    hits = []
    for rx, dd in R._TITLE_DISC:
        if rx.search(title) and dd not in hits:
            hits.append(dd)
    if "P" in hits and "M" in hits:
        return ("P", "M")
    if hits:
        return (hits[0],)
    d = R._INDEX_DISC.get(str(page.get("discipline") or "").strip().upper())
    return (d,) if d else ()


def discipline_of(page: Dict[str, Any]) -> Optional[str]:
    """The sheet's first discipline (see disciplines_of); use is_discipline to ask about one."""
    d = disciplines_of(page)
    return d[0] if d else None


def is_discipline(page: Dict[str, Any], code: str) -> bool:
    return code in disciplines_of(page)


def plan_number(sheet_number: Optional[str]) -> Optional[Tuple[str, int]]:
    """(series digit, sequence) of a plan sheet number in any lettering: "S-104.00" -> ("1", 4), "ST-204" -> ("2", 4); None when the
    number is not letters + a type digit + a two-digit sequence."""
    m = PLAN_NUMBER.match(one_trade(sheet_number).strip().upper())
    return (m.group(2), int(m.group(3))) if m else None


# ── floors ─────────────────────────────────────────────────────────────────

def _numbered(levels: Sequence[str]) -> List[str]:
    """The numbered storeys among `levels`, FLOOR_n or LEVEL_n (a title names one family, never both)."""
    return [l for l in levels if l.startswith(("FLOOR_", "LEVEL_"))]


_ORD = re.compile(r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|"
                  r"\d{1,2}(?:st|nd|rd|th))\b", re.I)
_RANGE_SEP = re.compile(r"^\s*(?:-|\u2013|\u2014|TO|THRU|THROUGH)\s*$", re.I)
_LIST_SEP = re.compile(r"^\s*(?:,|&|AND|,\s*AND|,\s*&)\s*$", re.I)
#: a typical plan names at most this many floors
TYPICAL_MAX_FLOORS = 20


_AN_ORDINAL_LEVEL = re.compile(r"(?:\b\d{1,2}(?:ST|ND|RD|TH)|\b[A-Z]+(?:ST|ND|RD|TH))\s+LEVELS?\b", re.I)
_A_FLOOR_WORD = re.compile(r"\bFL(?:OO)?R?S?\b", re.I)


def floors_status(title: Optional[str]) -> Tuple[str, Tuple[str, ...], Optional[str]]:
    """(status, levels, why) for a title, from lib.plan_title_floors (the ONE title parser, shared with the slab and deck readers):
    status named | other | typical | unparsed | none. `levels` are level tokens ("FLOOR_4", "ROOF", "BULKHEAD"); `why` says in words why a
    title that clearly names a level has none ("unparsed": it cannot be read; "other": a level that parser does not model, e.g. CELLAR).
    A numbered floor beside another level ("5TH FLOOR AND ROOF PLAN") names no one set of floors and is unparsed here, as the operator's
    2026-10-26 rule reads it. A caller must SAY the why, never treat an unparsed title as "no floors"."""
    from lib import plan_title_floors as TF
    r = TF.parse(title)
    st, toks = r["status"], tuple(r["tokens"])
    if st == "named" and TF.numbered_floors(title) is None:
        return "unparsed", (), TF.floors_unread_why(title)        # the one reader refuses it ("3RD FLOOR & MECHANICAL FLOOR FRAMING PLAN")
    if st == "named" and _numbered(toks) and len(_numbered(toks)) != len(toks):
        return "unparsed", (), f"it names a numbered floor together with {', '.join(t for t in toks if not t.startswith('FLOOR_')).lower()}: no one set of floors"
    if st == "named" and r.get("other_levels"):
        return "other", (), (f"it names {', '.join(toks).lower()} together with {', '.join(r['other_levels']).lower()}, a level the title "
                             "parser does not model: not read")
    if st == "named" and toks == ("BULKHEAD",) and TF.levels_said(title) == ("BULKHEAD_TOP",):
        return st, ("BULKHEAD_TOP",), None                  # "BULKHEAD ROOF PLAN" is the top of the bulkhead, a level beside the bulkhead's own
    said = TF.levels_said(title) if st == "unparsed" else ()
    if said and _AN_ORDINAL_LEVEL.search(str(title)) and not str(title).endswith(TF.COUNTS_IN_LEVELS):
        # "2ND & 3RD LEVEL PLAN": levels, which are floors only in a set that counts in levels (one_numbering); beside a FLOOR nobody can tell
        if _A_FLOOR_WORD.search(str(title)):
            return "unparsed", (), "it names a floor together with a level, and a level's number may not be the floor's"
        said = tuple(re.sub(r"^FLOOR_", "LEVEL_", t) for t in said)
    if said:
        return "named", said, None         # a word the closed parser has no meaning for hides no clean floor
    plain = _plain(str(title or "")) if st == "unparsed" and len(str(title or "")) <= TF.MAX_TITLE else None
    if plain and TF.parse(plain[1])["status"] == "named":
        return "named", plain[0], None                      # "LEVELS 4-6 PLAN", "4-6TH FLOOR PLAN", "4TH FLOOR PLAN (5TH SIMILAR)": read whole
    if st in ("other", "unparsed"):
        why = (f"it names a level the title parser does not model ({', '.join(r.get('other_levels') or [])})" if st == "other"
               else "the words cannot be read into floors" + (f" ({r['unparsed']})" if r.get("unparsed") else ""))
        return st, (), why
    return st, toks, None


def floors_of(title: Optional[str]) -> Tuple[str, ...]:
    """The levels a title names, as level tokens ("FLOOR_4", "ROOF", "BULKHEAD"): one level, the floors a typical plan prints
    ("5TH-7TH FLOOR" -> FLOOR_5, FLOOR_6, FLOOR_7), or a compound title's named levels. () when it names none, or refuses: see
    floors_status for the reason. THE ADAPTER: every clash-path reader of a title's floors goes through here, and it goes through
    plan_title_floors."""
    return floors_status(title)[1]


def not_plain_floor(sheet: Any, title: Optional[str], default: str = "it names no floor, or more than one") -> str:
    """"the title of S-104 does not say plainly which floor it is (<why>)": the ONE wording of a refusal for a title whose floor is not plain."""
    return f"the title of {sheet or 'an unnumbered sheet'} ({title!r}) does not say plainly which floor it is ({floors_why(title) or default})"


def plan_area(title: Any) -> Optional[str]:
    """"east", "north+west" ... when a title says the plan covers only PART of its floor (plan_title_floors.area), else None."""
    from lib import plan_title_floors as TF
    a = TF.area(title)
    return a.lower().replace("+", " and ") if a else None


def coverage_of(title: Any) -> str:
    """"whole", "partial" or "unknown": plan_title_floors.coverage(title), the ONE list. "unknown" (a title the parser does not read) is
    treated as not whole by every caller, with its reason: a plan that cannot be shown to cover the whole floor is not compared as it."""
    from lib import plan_title_floors as TF
    return TF.coverage(_read_as(title))[0]


def coverage_why(title: Any) -> str:
    from lib import plan_title_floors as TF
    return TF.coverage(_read_as(title))[1]


#: what may stand on a floor plan's sheet, or in its title, without making it another kind of sheet: a schedule or notes printed beside
#: the plan, an issue, a building's label, a pointer to another sheet
_BESIDE_A_PLAN = re.compile(
    r"(?<=PLAN)\s*(?:AND|&|,|/|WITH|W/|\+|-)\s*(?:[A-Z]+\s+){0,2}(?:SCHEDULES?|DETAILS?|NOTES?|LEGENDS?|SECTIONS?|ELEVATIONS?)\b.*$"
    r"|(?<=PLAN)\W+(?:SEE|REFER\s+TO|REF\.?|CONT(?:INUED|\.|D)?\s+ON)\b.*$"
    r"|\W+(?:REV(?:ISION)?|ADDENDUM|BULLETIN|ASI|RFI|ISSUE|SUBMISSION|AMENDMENT)\b\.?\s*[-#]?\s*\d*\s*\)?"
    r"|\W+(?:(?:TAX\s+)?(?:BLOCK|BLK|LOTS?)\b\.?\s*[:#]?\s*\d+\W*(?:AND\s+)?)+"
    r"|\b(?:BUILDING|BLDG|TOWER|PHASE|OPTION)\.?\s*[-#]?\s*(?:\d{1,2}|[A-Z])\b", re.I)


#: how many homes a floor has: "1ST FLOOR PLAN - 4 UNITS" ("TYP. OF 4 UNITS" is one home's plan)
_HOW_MANY = re.compile(r"(?<!OF )(?<!FOR )\b(?:\d{1,3}|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|TEN)\s+"
                       r"(?:DWELLING\s+|RESIDENTIAL\s+)?(?:UNITS|APARTMENTS|APTS)\b", re.I)


def _of_the_plan(t: str) -> str:
    """A floor plan's title without what is printed beside the plan; any other title as it is."""
    t = _HOW_MANY.sub(" ", t)
    return _BESIDE_A_PLAN.sub(" ", t) if re.search(r"\bFL(?:OO)?R?S?\b.*\bPLAN\b|\b(?:ROOF|CELLAR|BASEMENT)\b.*\bPLAN\b", t, re.I) else t


#: a plan turned over: its floors are read and its places are not the floor's
_OTHER_HAND = re.compile(r"\bOPP(?:OSITE|\.)? HAND(?:ED)?\b|\bMIRROR(?:ED| IMAGE)?\b|\bREVERSED?\b(?= PLAN|\W*$)", re.I)


_LEGEND_TITLE = re.compile(r"LEGEND|SYMBOL|PARTITION|WALL TYPE|GENERAL NOTES|ABBREVIATION", re.I)


def may_carry_a_legend(title: Optional[str]) -> bool:
    """Whether a sheet's title says it holds the legend of the set, or its notes."""
    return bool(_LEGEND_TITLE.search(str(title or "")))


def not_whole_why(sheet: Any, title: Any) -> Optional[str]:
    """THE ONE QUESTION every pairing path asks of every sheet it would compare: is this a plan of a whole floor, made to be compared? Else the
    refusal (never None for a sheet that is: no plan of a floor (demolition, life-safety ... titles), only part of its floor, or made for
    another purpose)."""
    name = sheet or "a sheet"
    cov = coverage_of(title)
    if cov == "unknown" and str(title or "").strip():
        return (f"{name} ({title!r}) is not shown to be a plan of the whole floor ({coverage_why(title)}): not checked, no architect plan "
                "is known to cover this place")
    if cov == "partial":
        a = plan_area(title)
        part = f"the {a} part of the floor" if a else "only part of its floor"
        return (f"{name} ({title!r}) shows {'only ' + part if a else part}: not checked, no architect plan covers this place "
                "(a plan of part of a floor is not compared as the whole floor)")
    from lib.plan_title_floors import readable
    t = _of_the_plan(readable(title))
    if _OTHER_HAND.search(t):
        return (f"{name} ({title!r}) is drawn the other way round ({_OTHER_HAND.search(t).group(0).lower()}): not compared, what lies on it is "
                "not where the floor has it")
    if t.strip() and _NOT_A_PLAN.search(t):
        return f"{name} ({title!r}) is not a plan of a floor ({_NOT_A_PLAN.search(t).group(0).lower()}): not compared"
    return None


def other_purpose_why(sheet: Any, title: Any) -> Optional[str]:
    """A plan made for another purpose (fire separation, life safety, site, key ...) is not the floor's plan: the reason, else None."""
    if _secondary(title):
        return f"{sheet or 'a sheet'} ({title!r}) is a plan made for another purpose ({_purpose_words(title)}): not compared as the floor's plan"
    return None


#: every word an architectural floor's own plan is titled with: the level words, PLAN, and what only says "as proposed". CLOSED:
#: any other word names another kind of sheet (partition, construction, existing, power, amended ...) and is not the floor's plan.
_OWN_PLAN_WORDS = frozenset("""PLAN PLANS PLN FLOOR FLOORS FL FLR FLRS LEVEL LEVELS PROPOSED NEW ARCHITECTURAL ARCH OVERALL
    TYPICAL TYP MAIN AND THRU THROUGH TO ROOF BULKHEAD BULKHEADS BULKEAD CELLAR BASEMENT SUB SUBCELLAR MEZZANINE MEZZ PENTHOUSE
    GROUND ELEVATOR ELEV STAIR MECHANICAL MECH TOP OF T O FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH
    ELEVENTH TWELFTH THIRTEENTH FOURTEENTH FIFTEENTH""".split())


def _judged_by_purpose() -> frozenset:
    from lib import plan_title_floors as TF
    return TF.PURPOSE_WORDS            # other_purpose_why has already said whether these make it another kind of plan


def not_the_floor_plan_why(sheet: Any, title: Any) -> Optional[str]:
    """THE ONE CLAIM CHECK every pairing path asks of an architectural sheet: is it the floor's own plan? None when it is (or when
    it prints no title, which says nothing), else why not, naming the sheet."""
    from lib.plan_title_floors import readable
    t = readable(title)
    if not t:
        return None
    why = not_whole_why(sheet, title) or other_purpose_why(sheet, title)
    if why:
        return why
    other = [w for w in re.findall(r"\d+(?:ST|ND|RD|TH)\b|[A-Z]+", _of_the_plan(t.upper())) if not w[0].isdigit() and w not in _OWN_PLAN_WORDS and w not in _judged_by_purpose()]
    if other:
        return (f"{sheet or 'a sheet'} ({title!r}) is not shown to be the floor's own plan ({' '.join(other).lower()}): "
                "not taken as the floor plan")
    return None


#: words that make an architectural sheet NEVER its floor's plan, however few other plans the floor has: it is made for
#: something else, or it shows only part of the floor. CLOSED.
_NEVER_THE_FLOOR_PLAN = frozenset("""DEMOLITION DEMO REFLECTED CEILING CEILINGS RCP FURNITURE FINISH FINISHES POWER
    LIGHTING KEY ENLARGED PARTIAL PART UNIT UNITS EGRESS SAFETY SEPARATION SMOKE OCCUPANCY ACCESSIBILITY ADA TOILET TOILETS
    BATHROOM BATHROOMS KITCHEN KITCHENS""".split())


def never_the_floor_plan(title: Any) -> bool:
    """Whether a sheet that is not plainly its floor's plan may still never be taken for it. One that may (a partition,
    dimension or "2ND FL. PLAN" sheet) stands for its floor only when nothing plainer and nothing else claims it."""
    from lib.plan_title_floors import readable
    t = _HOW_MANY.sub(" ", readable(title))
    words = set(re.findall(r"[A-Z]+", t.upper()))
    return bool(words & _NEVER_THE_FLOOR_PLAN or _NOT_A_PLAN.search(R._TAX_LOT.sub(" ", t)) or plan_area(t) or coverage_of(t) == "partial"
                or _secondary(t))


_PLUMBING_WORDS = re.compile(r"\b(?:PLUMBING|SANITARY|STORM|VENT|WASTE|WATER|GAS|DOMESTIC|SUPPLY|PIPING)\b|&|\bAND\b", re.I)


def is_plumbing_plan(page: Dict[str, Any]) -> bool:
    """Whether a plumbing sheet is a plan: it says PLAN, or its title is its trade and a floor and nothing else ("PLUMBING 2ND FLOOR")."""
    from lib import plan_title_floors as TF
    from lib.plan_sheet_roles import title_levels
    title = str(page.get("sheet_title") or "")
    return TF.sheet_role(title) == "plan" or (
        TF.sheet_role(_PLUMBING_WORDS.sub(" ", title)) == "plan" and bool(title_levels(title)))


def part_why(page: Dict[str, Any]) -> Optional[str]:
    """Why a plan is not its whole floor's, else None: THE ONE QUESTION the pairing of every trade, the plumbing steps and the page
    list ask of it, so that the count and what is said of it never disagree. (never_the_floor_plan asks it of an architect's plan.)"""
    from lib import plan_title_floors as TF
    title = page.get("sheet_title")
    return TF.part_reason(title) if coverage_of(title) == "partial" else None


def partial_why(sheet: Any, title: Any) -> Optional[str]:
    """Kept name: the partial-plan refusal (see `not_whole_why`)."""
    w = not_whole_why(sheet, title)
    return w if w and "no architect plan covers this place" in w else None


#: the plans of one floor drawn for one kind of work, in the order they are used when the set has no plain floor plan
_WORK_PLANS = (("CONSTRUCTION",), ("PARTITION", "PARTITIONS"), ("DIMENSION", "DIMENSIONS", "DIMENSIONED"))


def work_rank(title: Any) -> int:
    """0 a plain floor plan, 1 a construction plan, 2 a partition plan, 3 a dimension plan: the lowest one a floor has is used."""
    words = set(re.findall(r"[A-Z]+", str(title or "").upper()))
    return next((i for i, ws in enumerate(_WORK_PLANS, 1) if words & set(ws)), 0)


def _work_word(title: Any) -> str:
    r = work_rank(title)
    return ("", "construction", "partition", "dimension")[r]


def preferred(plans: Sequence[dict]) -> List[dict]:
    """Of several plans of the SAME floor, the ones to use: the floor's own plan (not_the_floor_plan_why), else the construction plan, else the
    partition plan, else the dimension plan. Two of the same kind both stay, and so does a plan titled with a word nobody ranks beside them
    ("EXISTING", "AMENDED"): nothing says which one."""
    plans = list(plans)
    own = [p for p in plans if not not_the_floor_plan_why(p.get("sheet_number"), p.get("sheet_title"))]
    if own:                                # (a CONSTRUCTION plan is the floor's own plan too, after the one titled with the floor alone)
        first = min(work_rank(p.get("sheet_title")) for p in own)
        return [p for p in own if work_rank(p.get("sheet_title")) == first]
    left = [p for p in plans if not never_the_floor_plan(p.get("sheet_title"))]
    ranks = [work_rank(p.get("sheet_title")) for p in left]
    return [p for p, r in zip(left, ranks) if r == min(ranks)] if left and all(ranks) else plans


def numbered_level(level: Any) -> Optional[int]:
    """2 for "2", "FLOOR_2", "LEVEL_2" and "level_2"; None for a level without a number."""
    m = re.fullmatch(r"(?:FLOOR_|LEVEL_)?(\d+)", str(level).strip().upper())
    return int(m.group(1)) if m else None


def one_numbering(job: Any, titles: Iterable[Any]) -> Any:
    """`job` as it is, or, when the set numbers EVERY floor as LEVEL n and none as nTH FLOOR, a copy in which LEVEL n is counted as floor n in
    every level, floor key and title (the title keeps its printed words), so that two sheets of LEVEL 2 are compared. A set that uses both keeps
    them apart: LEVEL 2 may be the first floor there. It is a way to count and no more: `as_printed` names the levels again in what comes out."""
    from lib import plan_title_floors as TF
    fams = {t.split("_")[0] for x in titles for t in floors_of(x) if t.split("_")[0] in ("FLOOR", "LEVEL")}
    if fams != {"LEVEL"}:
        return job

    def word(k: Any, v: str) -> str:
        if k in ("sheet_title", "title"):
            return v + TF.COUNTS_IN_LEVELS if v and not v.endswith(TF.COUNTS_IN_LEVELS) and any(t.startswith("LEVEL_") for t in floors_of(v)) else v
        if len(v) > 200 or "EVEL_" not in v and "evel_" not in v:
            return v
        return re.sub(r"\blevel_(\d+)\b", r"\1", re.sub(r"\bLEVEL_(\d+)\b", r"FLOOR_\1", v))
    return _words_changed(job, word)


def as_printed(result: Any) -> Any:
    """A result of a job from `one_numbering` as the set prints it: LEVEL n in every key, token and sentence, never floor n
    (lib.plan_levels_said), and the internal mark taken out."""
    from lib import plan_levels_said as LS
    from lib import plan_title_floors as TF
    mark, shown = TF.COUNTS_IN_LEVELS, repr(TF.COUNTS_IN_LEVELS)[1:-1]

    def word(k: Any, v: str) -> str:
        v = v.replace(mark, "").replace(shown, "")
        return v if k == "sheet_title" or k == "title" and v.isupper() else LS.text(k, v)
    return _words_changed(result, word)


def _words_changed(job: Any, word: Callable[[Any, str], str]) -> Any:
    """A copy of plain data with every text v under the key k as word(k, v); what was one object stays one."""
    seen: Dict[int, Any] = {}
    keep: List[Any] = []                   # the originals stay alive while their ids are used

    def walk(x: Any, k: Any = None) -> Any:
        if isinstance(x, str):
            return word(k, x)
        if not isinstance(x, (dict, list, tuple, set)) or not x:
            return x
        if id(x) in seen:
            return seen[id(x)]
        keep.append(x)
        if isinstance(x, dict):
            out: Any = {}
            seen[id(x)] = out
            for a, b in x.items():
                out[walk(a, k) if isinstance(a, (str, tuple)) else a] = walk(b, k if isinstance(a, str) and a.isdigit() else a)
            return out
        first = next(iter(x))
        if isinstance(first, (int, float)) and not any(isinstance(v, (str, dict, list, tuple, set)) for v in x):
            return x                                        # a point
        if isinstance(x, list):
            out = []
            seen[id(x)] = out
            out.extend(walk(v, k) for v in x)
            return out
        got = type(x)(walk(v, k) for v in x) if type(x) in (tuple, set) else x
        seen[id(x)] = got
        return got
    return walk(job)


def plan_for(pages: Sequence[dict], discipline: str, level: Any, *, for_items: bool = True) -> Tuple[Optional[dict], Optional[str]]:
    """(the plan, None) or (None, the reason): THE one function that says which plan of discipline `discipline` stands for `level`
    ("FLOOR_4", "ROOF", "4"). Every plan must be a whole-floor plan (not_whole_why), the plain plan is preferred to one made for another
    purpose and a floor with only such plans is refused, and exactly one candidate may remain when `for_items` (items are compared with it).
    Sheet numbers go through plan_number for every discipline; nothing here knows a prefix or a series."""
    want = str(level).upper()
    want = "FLOOR_" + want if want.isdigit() else want
    cands = []
    why_not = []
    for p in pages:
        if not is_discipline(p, discipline):
            continue
        if not plan_number(p.get("sheet_number")):
            continue
        lv = floors_of(p.get("sheet_title"))
        if want not in lv:
            continue
        w = not_whole_why(p.get("sheet_number"), p.get("sheet_title"))
        if w:
            why_not.append(w)
            continue
        cands.append(p)
    plain = [p for p in cands if not _secondary(p.get("sheet_title"))]
    if cands and not plain:
        return None, ("only plans made for another purpose exist for " + want.lower() + ": "
                      + ", ".join(f"{p.get('sheet_number')} ({_purpose_words(p.get('sheet_title'))})" for p in cands))
    if not plain:
        return None, ("; ".join(why_not) if why_not else f"no {discipline} plan is titled {want.lower()}")
    cands = plans_naming(want, plain)
    if for_items and len(cands) > 1:
        return None, two_plans_why(want, cands)
    return cands[0], None


def no_structure_why(by_track: Sequence[Tuple[Any, Sequence[dict]]], results: Optional[Dict[Any, dict]] = None) -> Optional[str]:
    """Why no structure could be compared, when the set's own titles or the step that paired its plans say it: the step that failed, with the
    drawings. None when there is nothing better to say than that no structure was read."""
    pages = [p for _t, ps in by_track or () for p in ps]
    said = lambda ps: ", ".join(f"{p.get('sheet_number')} ({p.get('sheet_title')})" for p in ps[:4]) + (f" and {len(ps) - 4} more" if len(ps) > 4 else "")
    for d, who in (("S", "structural"), ("A", "architect's")):
        of = [p for p in pages if is_discipline(p, d) and re.search(r"\bPLANS?\b|\bFRAMING\b", str(p.get("sheet_title") or ""), re.I)]
        if of and not any(floors_of(p.get("sheet_title")) for p in of):
            return f"not run: no {who} plan with a floor in its title was found: {said(of)}"
        if d == "S" and not of:
            return None
        if not of:
            return "not run: no architect's plan was found in this set, so nothing could be placed on one"
    whys = list(dict.fromkeys(str(r.get("reason")) for q in (results or {}).values() for r in ((q or {}).get("summary") or {}).get("refused") or [] if r.get("reason")))
    return "not run: no structural plan could be put on its architect's plan: " + "; ".join(whys[:3]) + (f"; and {len(whys) - 3} more" if len(whys) > 3 else "") if whys else None


# ── one plan for several floors ─────────────────────────────────────────────
# A TYPICAL PLAN COUNTS FOR EACH FLOOR ITS TITLE NAMES, AND ONLY THOSE. Every step that sets a sheet against another discipline's plan
# (stacks, structure, clash, sleeves, 3D, takeoff) asks the functions below which plan stands for a floor and which floors two sheets
# have in common, so a sheet of floor 5 meets "4TH-6TH FLOOR PLAN" as floor 5 everywhere or nowhere.

def plans_naming(level: str, plans: Iterable[dict]) -> List[dict]:
    """The plans that stand for `level`, of whole-floor plans of one discipline: those titled for it alone, else those that name it with
    other named levels ("ROOF & BULKHEAD PLAN"), else the typical plans that name it among their floors. More than one: they are
    rivals, and no caller may pick between them (two_plans_why)."""
    ranks: Dict[Tuple[int, int], List[dict]] = defaultdict(list)
    for p in plans:
        lv = floors_of(p.get("sheet_title"))
        if level in lv:
            ranks[(_standing(p.get("sheet_title")), 0 if len(lv) == 1 else 1 if len(_numbered(lv)) <= 1 else 2)].append(p)
    got = ranks[min(ranks)] if ranks else []
    if len(got) > 1 and all(is_discipline(p, "A") for p in got):      # the floor's own plan before one titled with another subject's word
        # ... and of the plans of one kind of work the construction plan, then the partition plan, then the dimension plan
        own = preferred(got)
        return own if len(own) == 1 else got
    return got


#: one place under two names. The slab over a bulkhead is framed by either of the second two; pipes there are not
SAME_PLACE = {"CELLAR": "BASEMENT", "BASEMENT": "CELLAR"}
SAME_SLAB = {**SAME_PLACE, "BULKHEAD": "BULKHEAD_TOP", "BULKHEAD_TOP": "BULKHEAD"}


def _standing(title: Any) -> int:
    """0 the plan of its floors, 1 one that says CONSTRUCTION, PARTITION, DIMENSION or SITE PLAN beside it, 2 the floor as it is before the work (EXISTING), 3 an alternate, a
    power plan and the like (NOT_THE_PLAN). A plan of a higher number never stands for a floor that a plan of a lower one names, not even
    where the lower one is typical and this one is titled for the floor alone."""
    w = _words(title)
    return 3 if _secondary(title) else 2 if EXISTING in w and not w & {"PROPOSED", "NEW"} else 1 if w & {"CONSTRUCTION", "PARTITION", "DIMENSION", "SITE"} else 0


def set_aside(pages: Iterable[dict], code: str = "A") -> List[Dict[str, Any]]:
    """[{"level", "kept": [numbers], "sheet", "title", "why"}]: every plan of discipline `code` that names a floor another plan stands for, one
    entry a plan. Nothing is replaced, or passed over, without a line; a title that is not read is here by the floors it seems to name."""
    from lib import plan_title_floors as TF
    pages = [p for p in pages if is_discipline(p, code) and plan_number(p.get("sheet_number"))]
    whole = whole_plans(pages, code)
    out: Dict[int, Dict[str, Any]] = {}
    for p in pages:
        title = str(p.get("sheet_title") or "")
        got = TF.parse(title)
        names = floors_of(title) or tuple(got.get("partial_tokens") or ())
        if not names or not re.search(r"\bPLANS?\b", title.upper()) or not (_standing(title) or not floors_of(title)):
            continue
        for lv in names:
            kept = [k for k in plans_naming(lv, whole) if k is not p]
            if len(kept) != 1 or any(k is p for k in plans_naming(lv, whole)):
                continue
            e = out.setdefault(id(p), {"levels": [], "kept": [], "sheet": p.get("sheet_number"), "title": title, "page_id": p.get("page_id")})
            e["levels"].append(lv)
            e["kept"] += [k for k in (str(kept[0].get("sheet_number")),) if k not in e["kept"]]
    for e in out.values():
        what = _purpose_words(e["title"]) or ("existing" if EXISTING in _words(e["title"]) else "") or _work_word(e["title"])
        e["why"] = (f"{e['sheet']} ({e['title']!r}) is not the plan {level_words(e['levels'])} " + ("is" if len(e["levels"]) == 1 else "are")
                    + f" compared on: {', '.join(e['kept'])} is. "
                    + (f"It is set aside as the {what} plan." if what else "Its title is not read plainly, so it is set aside."))
    return list(out.values())


def two_plans_why(level: str, plans: Sequence[dict]) -> str:
    """The refusal of a floor two plans of one rank name. "titled" for plans of that floor alone; typical ones "name" it."""
    names = ", ".join(str(p.get("sheet_number")) + (f" ({typical_words(floors_of(p.get('sheet_title')))})" if is_typical(p.get("sheet_title")) else "")
                      for p in plans)
    if any(is_typical(p.get("sheet_title")) for p in plans):
        return f"{len(plans)} plans name {level_words((level,))}: {names}; none is picked"
    return f"{len(plans)} plans are titled {level.lower()}: {names}"


def partners(levels: Sequence[str], plans: Sequence[dict], mine: Iterable[dict] = (),
             same: Dict[str, str] = {}) -> Tuple[List[Tuple[dict, List[str]]], List[Tuple[str, List[dict]]]]:
    """([(plan, the levels it stands for)], [(level, its rival plans, or none)]) for a sheet that names `levels`: each level goes to the
    one plan that stands for it (plans_naming). A sheet drawn for floors 4 to 6 meets one typical plan of the same floors once, or three
    single plans a floor each; a level with no plan, or with two, is handed back and must be said. `same`: the names that are one place
    (SAME_PLACE): where no plan has a level's name the other name answers, unless `mine`, the sheets of this trade, draw both."""
    said = {l for p in mine for l in floors_of(p.get("sheet_title"))} if same else set()
    got: List[Tuple[dict, List[str]]] = []
    left: List[Tuple[str, List[dict]]] = []
    for lv in levels:
        cands = plans_naming(lv, plans)
        if not cands and same.get(lv) and same[lv] not in said:
            cands = plans_naming(same[lv], plans)
        if len(cands) != 1:
            left.append((lv, cands))
            continue
        have = next((g for g in got if g[0] is cands[0]), None)
        if have:
            have[1].append(lv)
        else:
            got.append((cands[0], [lv]))
    return got, left


def _names_places(plan: dict) -> bool:
    """A plan titled for two or more NAMED levels ("ROOF AND BULKHEAD PLAN"), which may be two drawings; a typical plan is one."""
    return len(floors_of(plan.get("sheet_title"))) > 1 and not is_typical(plan.get("sheet_title"))


def on_its_drawing(got: List[Tuple[dict, List[str]]], left: List[Tuple[str, List[dict]]], drawings_of
                   ) -> Tuple[List[Tuple[dict, List[str]]], List[Tuple[str, List[dict]]], List[Tuple[str, str]]]:
    """`partners`' answer after compound_refusal: (got, left, [(level, why)]) - a plan of several named levels serves a level only when it
    is one drawing, or has one captioned for the level; of several such plans the one that does is the plan."""
    keep, still, whys = [], [], []
    for a, lvs in got:
        no = {lv: w for lv in lvs for w in [compound_refusal(lv, a, drawings_of) if _names_places(a) else None] if w}
        whys += no.items()
        if len(no) < len(lvs):
            keep.append((a, [lv for lv in lvs if lv not in no]))
    for lv, rivals in left:
        no = [(a, compound_refusal(lv, a, drawings_of) if _names_places(a) else None) for a in rivals]
        ok = [a for a, w in no if not w]
        if rivals and not ok:
            whys.append((lv, "; ".join(w for _a, w in no)))
        elif len(rivals) > 1 and len(ok) == 1:
            keep.append((ok[0], [lv]))
        else:
            still.append((lv, ok))
    return keep, still, whys


def view_of(level: str, plan: dict, drawings_of) -> Optional[Tuple[tuple, List[tuple]]]:
    """compound_view for a plan of several named levels; None for any other, whose drawings are not asked."""
    return compound_view(level, plan, drawings_of) if _names_places(plan) else None


def whole_plans(pages: Iterable[dict], code: str = "A", series: Any = None) -> List[dict]:
    """The pages that may stand for a floor: plans of discipline `code` (of one series, when given) of the whole floor, made for no other
    purpose."""
    from lib import plan_title_floors as TF
    out = []
    for p in pages:
        num, title = p.get("sheet_number"), p.get("sheet_title")
        at = plan_number(num)
        if (at and (series is None or at[0] == series) and is_discipline(p, code) and floors_of(title)
                and TF.sheet_role(str(title or "")) == "plan" and not not_whole_why(num, title) and not other_purpose_why(num, title)):
            out.append(p)
    return out


def levels_kept(levels: Sequence[str], plan: dict, plans: Sequence[dict]) -> Tuple[Tuple[str, ...], Optional[str]]:
    """(the `levels` that `plan` stands for among `plans`, why it does not stand for the others or None): the pairing's own rule asked again
    of a stored row. A typical plan does not stand for a floor that has a plan of its own, or that a second typical plan names."""
    keep, whys = [], []
    for lv in levels:
        cands = plans_naming(lv, plans)
        mine = any(str(c.get("page_id")) == str(plan.get("page_id")) for c in cands)
        if not cands or (mine and len(cands) == 1):
            keep.append(lv)
        elif mine:
            whys.append(two_plans_why(lv, cands))
        else:
            whys.append(f"{level_words((lv,))} has a plan of its own ({', '.join(str(c.get('sheet_number')) for c in cands)}), so "
                        f"{plan.get('sheet_number')} does not stand for it")
    return tuple(keep), "; ".join(dict.fromkeys(whys)) or None


def shared_levels(a: Sequence[str], b: Sequence[str]) -> Tuple[str, ...]:
    """The levels two sheets may be compared on: all of them when they are the same floor(s) (same_floor), else, where one of the two is
    a typical plan, the numbered floors both name. () when they have none: they are sheets of different floors."""
    a, b = tuple(a or ()), tuple(b or ())
    if same_floor(a, b):
        return a if len(a) <= len(b) else b
    if is_typical_levels(a) or is_typical_levels(b):
        return tuple(l for l in _numbered(a) if l in b)
    return ()


def row_levels(row: Dict[str, Any], sheet: str = "p_sheet") -> Tuple[str, ...]:
    """The levels a stored row of a P sheet (a stack, a pipe run) stands on: what its pairing wrote ("floors"), else what its two sheets'
    titles share. NEVER the architect's title alone: the pipes of floor 5 lie on the typical plan of floors 4 to 6 and are floor 5's."""
    if row.get("floors"):
        return tuple(row["floors"])
    title = lambda k: floors_of((row.get(k) or {}).get("title") or (row.get(k) or {}).get("sheet_title"))
    a, p = title("a_sheet"), title(sheet)
    if row.get("level") and str(row["level"]) in a:
        return (str(row["level"]),)
    return shared_levels(p, a) if p else a


def typical_words(levels: Sequence[str]) -> str:
    """"typical plan of floors 4 to 6", "typical plan of floors 4, 5, 7", or "" for a plan of one floor."""
    n = sorted({int(l[6:]) for l in _numbered(levels) if l[6:].isdigit()})
    if len(n) < 2:
        return ""
    run = len(n) > 2 and n == list(range(n[0], n[-1] + 1))
    return "typical plan of floors " + (f"{n[0]} to {n[-1]}" if run else f"{n[0]} and {n[1]}" if len(n) == 2 else ", ".join(map(str, n)))


_LEVEL_TOKENS = re.compile(r"\b(?:TYPICAL|TYP|FLOORS?|FLRS?|FL|LEVELS?|THRU|THROUGH|TO|AND|PROPOSED|PLANS?|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|"
                           r"SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH|\d+(?:ST|ND|RD|TH)?)\b\.?|[^A-Z]+")


def subject(title: Any) -> str:
    """What a floor's sheet draws, its floors taken out: "4TH-6TH FLOOR SANITARY PLAN" and "5TH FLOOR SANITARY PLAN" are one subject."""
    return " ".join(_LEVEL_TOKENS.sub(" ", re.sub(r"\d+\s*(?:ST|ND|RD|TH)?\b", " ", str(title or "").upper())).split())


def one_sheet_a_floor(sheets: Sequence[dict], *, by_subject: bool = True) -> Dict[int, Dict[str, str]]:
    """{id(sheet): {level: why it does not draw it}} for the sheets of ONE series: a typical sheet gives up a floor that has a sheet of its
    own on the same subject, and a floor two typical sheets name is refused on both. So no floor is drawn, or counted, twice."""
    out: Dict[int, Dict[str, str]] = defaultdict(dict)
    groups: Dict[str, List[dict]] = defaultdict(list)
    for p in sheets:
        if _secondary(p.get("sheet_title")):
            continue                                     # an alternate or a power sheet takes no floor from the sheet of the work
        groups[subject(p.get("sheet_title")) if by_subject else ""].append(p)
    for ps in groups.values():
        for p in ps:
            mine = floors_of(p.get("sheet_title"))
            if not is_typical_levels(mine):
                continue
            for lv in mine:
                cands = plans_naming(lv, ps)
                if any(c is p for c in cands) and len({plan_number(c.get("sheet_number")) or id(c) for c in cands}) == 1:
                    continue                                 # a sheet and its revision are one sheet
                if p in cands:
                    out[id(p)][lv] = two_plans_why(lv, cands)
                else:
                    out[id(p)][lv] = f"{level_words((lv,))} has a sheet of its own ({', '.join(str(c.get('sheet_number')) for c in cands)})"
    return out


def floors_why(title: Optional[str]) -> Optional[str]:
    """Why a title that names a level yields no floors ("unparsed" / "other"), else None."""
    st, lv, why = floors_status(title)
    return why if not lv else None


def _compound(toks: Sequence[str]) -> Tuple[str, ...]:
    """A title that names two or more NAMED levels and no numbered floor ("ROOF & MECHANICAL BULKHEAD"): those levels."""
    got = sorted(set(toks))
    return tuple(got) if len(got) >= 2 and not _numbered(got) else ()


def same_floor(a: Sequence[str], b: Sequence[str], *, typical: bool = False) -> bool:
    """True when two titles' levels are the same floor(s): equal sets, or one title names ONE level and the other is a compound
    plan (no typical numbered set) that names it too. `typical`: a plan titled for several numbered floors is the plan of each of them,
    so one of its floors answers it too (a caller first looks for a plan of that floor alone)."""
    a, b = tuple(a or ()), tuple(b or ())
    if not a or not b:
        return False
    if sorted(a) == sorted(b):
        return True
    for x, y in ((a, b), (b, a)):
        if len(x) == 1 and x[0] in y and (typical or len(_numbered(y)) <= 1):
            return True
    return False


class Drawing(tuple):
    """One plan drawing on a sheet: the levels its own caption names (empty: no caption), and its box."""
    bbox: Optional[Tuple[float, ...]] = None

    def __new__(cls, levels, bbox=None):
        d = super().__new__(cls, levels)
        d.bbox = tuple(bbox) if bbox else None
        return d


#: an uncaptioned body of ink counts as a drawing from this share of the sheet's largest one (a legend or a key is far smaller)
DRAWING_SHARE = 0.06


#: a caption made ONLY of these words and floor numbers names a floor's drawing even without the word PLAN
#: ("5TH, 6TH, 7TH FLOOR"); one other word (CEILING, DETAIL, ...) and it must say PLAN as before
_FLOOR_WORD = re.compile(r"PROPOSED|TYPICAL|FLOORS?|FLR|AND|TO|THRU|THROUGH|ROOF|CELLAR|BASEMENT|BULKHEAD|FIRST|SECOND|THIRD|"
                         r"FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|\d{1,2}(ST|ND|RD|TH)?")


def _floor_caption(title: str) -> bool:
    words = re.findall(r"[A-Z0-9]+", title.upper())
    return bool(floors_of(title)) and all(_FLOOR_WORD.fullmatch(w) for w in words)


def plan_drawings(page) -> List[Drawing]:
    """The plan drawings on an opened sheet (lib.plan_scale's viewports): those captioned PLAN, and every large body with no
    caption. A captioned detail, section or schedule is not one."""
    from lib import plan_scale
    got = []
    for v in plan_scale.read_sheet(page).viewports:
        x0, y0, x1, y1 = v.drawing_bbox
        title = str(v.title or "").strip()
        if min(x1 - x0, y1 - y0) < plan_scale.DRAWING_MIN_PT or (title and not _PLAN_WORD.search(title.upper())
                                                           and not _floor_caption(title)):
            continue
        got.append((title, (x0, y0, x1, y1), (x1 - x0) * (y1 - y0)))
    largest = max((a for _t, _b, a in got), default=0.0)
    return [Drawing(floors_of(t) if t else (), b) for t, b, a in got if t or a >= DRAWING_SHARE * largest]


def drawings_reader(open_page):
    """`drawings_of` for the pairing functions: each sheet read once, only when a plan of several levels is asked about."""
    held: Dict[str, Any] = {}

    def drawings_of(row):
        key = str(row.get("page_id"))
        if key not in held:
            pg = open_page(row)
            try:
                held[key] = plan_drawings(pg)
            finally:
                if hasattr(pg, "close"):
                    pg.close()
        return held[key]
    return drawings_of


def compound_view(level: str, page: Dict[str, Any], drawings_of) -> Optional[Tuple[tuple, List[tuple]]]:
    """(the box of the drawing captioned for `level`, the other drawings' boxes) on a sheet with several drawings, else None:
    the sheet is then lined up on that drawing alone."""
    if drawings_of is None:
        return None
    try:
        got = drawings_of(page) or []
    except Exception:
        return None
    if len(got) < 2:
        return None
    keep = [d for d in got if tuple(d) == (level,) and getattr(d, "bbox", None)]
    if not keep:
        return None
    return keep[0].bbox, [d.bbox for d in got if d is not keep[0] and getattr(d, "bbox", None)]


def compound_refusal(level: str, page: Dict[str, Any], drawings_of) -> Optional[str]:
    """THE ONE RULE, plumbing and structural, for a plan titled for two or more levels, asked only when no plan is titled for `level`
    alone: None when the plan serves `level`. One plan drawing on the sheet serves every level the title names; with two or more, each
    serves the level its own caption names. `drawings_of(page)` is one entry per drawing, the levels its caption names (() for no
    caption); None or empty means they could not be counted, which refuses. Without `drawings_of` nothing on the sheet is asked."""
    if drawings_of is None:
        return None
    try:
        got = drawings_of(page)
    except Exception:
        got = None
    what = f"{page.get('sheet_number')} ({page.get('sheet_title')!r})"
    word = level_words([level])
    if not got:
        return f"{what} is titled for more than one level and the drawings on it could not be counted, so it is not used for {word}"
    if len(got) == 1 or any(tuple(d) == (level,) for d in got):
        return None
    return f"{what} holds {len(got)} drawings and none has a caption naming {word}, so it is not used for {word}"


def offset_why(levels: Sequence[str], others: Iterable[Sequence[str]]) -> Optional[str]:
    """When `levels` (LEVEL_n tokens, say) are compared with a plan whose levels are of the OTHER numbering family (FLOOR_n), the reason
    that is not a comparison: plan_title_floors.same_floor answers "unknown" ("levels and floors may be offset"). None when no plan
    of the other family names the same number (or when nothing crosses families)."""
    from lib import plan_title_floors as TF
    for o in others:
        for a in levels or ():
            for b in o or ():
                st, why = TF.same_floor(a, b)
                if st == "unknown":
                    return why
    return None


def floor_keys(title: Optional[str]) -> List[str]:
    """floors_of as the sleeve path keys them: "5", "roof"."""
    return [l[len("FLOOR_"):] if l.startswith("FLOOR_") else l.lower() for l in floors_of(title)]


def level_words(levels: Sequence[str]) -> str:
    """("FLOOR_2",) -> "floor 2"; ("ROOF", "BULKHEAD") -> "the roof and the bulkhead"."""
    w = [("floor " + l[6:]) if l.startswith("FLOOR_") else ("level " + l[6:]) if l.startswith("LEVEL_") else l.lower().replace("_", " ") for l in levels]
    w = [x if x.startswith(("floor", "level")) else "the " + x for x in w]
    return " and ".join(w)


def compared_with(s_sheet: Any, s_levels: Sequence[str], a_sheet: Any, a_levels: Sequence[str]) -> Optional[str]:
    """When a plan is compared with a plan that shows MORE levels than it ("S-106 (roof) is compared with A-105.01, which shows the roof
    and the bulkhead"), the line that says so; None when both name the same levels."""
    if sorted(s_levels) == sorted(a_levels):
        return None
    return (f"{s_sheet} ({level_words(s_levels).replace('the ', '')}) is compared with {a_sheet}, "
            + (f"the {typical_words(a_levels)}" if is_typical_levels(a_levels) else f"which shows {level_words(a_levels)}"))


def is_typical_levels(levels: Sequence[str]) -> bool:
    return len(_numbered(levels)) > 1


def saved_sheets(plans: Iterable[dict], code: str = "A") -> Dict[Tuple[str, str], List[Tuple[int, int]]]:
    """{(letters, series digit): [(sequence, sheets saved)]}: the plans of one discipline that draw several numbered floors on one sheet,
    each set of floors once. A discipline with one sheet a floor runs away from these numbers by them."""
    from lib import plan_title_floors as TF
    out: Dict[Tuple[str, str], List[Tuple[int, int]]] = defaultdict(list)
    seen = set()
    for a in plans:
        num, title = a.get("sheet_number"), a.get("sheet_title")
        at = plan_number(num)
        if not at or not is_discipline(a, code) or TF.sheet_role(str(title or "")) != "plan" or not_whole_why(num, title) or other_purpose_why(num, title):
            continue
        st, lv, _why = floors_status(title)
        if st != "named" or len(lv) < 2 or len(_numbered(lv)) != len(lv) or tuple(lv) in seen:
            continue
        seen.add(tuple(lv))
        out[(sheet_letters(num), at[0])].append((at[1], len(lv) - 1))
    return out


def series_offsets(rows: Sequence[Tuple[Any, Any, Any, Any, str]], saved: Dict[Tuple[str, str], List[Tuple[int, int]]],
                   own_saved: Optional[Dict[Tuple[str, str], List[Tuple[int, int]]]] = None) -> Tuple[List[Optional[int]], bool]:
    """(the offset of each pair in its series, True when it is counted in floors) for [(number, title, A number, A title, the level the
    pair meets on)] of one series. The sheets' own numbers are read first. Where one side draws several floors on a sheet the two run
    apart, and each number is read as the place of the pair's floor: the sheet's number and the floor's place on it (a set that keeps
    104 for "4TH-6TH" and 107 for the 7th), or that and the sheets saved before it (a set that numbers straight on). The reading most
    sheets hold is the series'; the sheets' own numbers win a tie."""
    own_saved = own_saved or {}

    def place(num, title, level, before):
        at, mine = plan_number(num), floors_of(title)
        up = mine.index(level) if level in mine else 0
        return at[1] + up, sum(n for seq, n in before.get((sheet_letters(num), at[0]), ()) if seq < at[1])
    plain: List[Optional[int]] = []
    by_floor: List[Optional[int]] = []
    straight: List[Optional[int]] = []
    sheets = []
    for num, title, a_num, a_title, level in rows:
        sheets.append(num)
        i, j = plan_number(num), plan_number(a_num)
        if not i or not j:
            for r in (plain, by_floor, straight):
                r.append(None)
            continue
        (p, ps), (a, as_) = place(num, title, level, own_saved), place(a_num, a_title, level, saved)
        plain.append(i[1] - j[1])
        by_floor.append(p - a)
        straight.append(p + ps - a - as_)

    def held(offs):
        """how many sheets hold the commonest offset with every one of their floors"""
        per: Dict[Any, set] = defaultdict(set)
        for n, o in zip(sheets, offs):
            per[n].add(o)
        votes: Dict[Any, int] = defaultdict(int)
        for got in per.values():
            if len(got) == 1 and None not in got:
                votes[next(iter(got))] += 1
        return max(votes.values(), default=0)
    best = max((plain, by_floor, straight), key=held)      # max keeps the first of equals: the sheets' own numbers
    return best, best is not plain


def majority(sheets: Sequence[Any], offsets: Sequence[Optional[int]]) -> Tuple[Optional[int], int, int]:
    """(the offset a strict majority of the sheets hold, or None, how many hold the commonest, how many sheets). A sheet set against
    several plans is one voice."""
    per: Dict[Any, set] = defaultdict(set)
    for n, o in zip(sheets, offsets):
        per[n].add(o)
    votes: Dict[Any, int] = {}
    for got in per.values():
        if len(got) == 1:
            o = next(iter(got))
            votes[o] = votes.get(o, 0) + 1
    if not votes:
        return None, 0, len(per)
    off = max(votes, key=lambda o: votes[o])
    return (off if 2 * votes[off] > len(per) and off is not None else None), votes[off], len(per)


# ── when two sheets claim one floor, and when a sheet's number contradicts its title ────────────────────────────────────────
# THE PRINTED TITLE NAMES THE FLOOR, AND A FLOOR CLAIMED TWICE IS CONTESTED. Within one trade and one number series no two plans of the whole
# floor print one level (a numbered floor, a cellar, a roof, a bulkhead, a mezzanine: all alike), so where two do, one title was copied from
# the other and not changed, and neither names its sheet's floor by itself. What settles it is the running order of the numbers: the claim
# that is right leaves the other sheet a level of the building that no sheet of the series prints, in its own place between its neighbours.
# One claim that does: it is used and the other is named. None, or both: nothing says which, and both are refused. A set skips numbers, saves
# sheets with typical plans of any floors, slips in a mezzanine or an alternate: none of that says a title is wrong.
# The ground under the lowest slab is a level like the others: an UNDERGROUND title is copied as easily as a floor's. A trade that prints most of
# its floors twice draws each on two sheets, and copied nothing. Where the floor is the first digit (S-101, S-201, S-301) the series are one run.

#: what a plan of the pipes in the ground under a slab says of itself (plan_stacks.below_slab_title). NOT here: cellar, basement, below grade
BELOW_SLAB_WORDS = re.compile(r"\b(under[\s-]?ground|below[\s-]+(?:the[\s-]+)?slab|under[\s-]?slab|sub[\s-]?slab)\b", re.I)
UNDERGROUND = "UNDERGROUND"
_LEVEL_NOUNS_RX = re.compile(r"\b(?:ROOF|BULKHEADS?|BULKEAD|MEZZ(?:ANINE)?|SUB[\s-]?CELLAR|CELLAR|BASEMENT|SUB|SITE|MAIN|PROPOSED|NEW|EXISTING|MECHANICAL|ELEVATOR|STAIR)\b")
#: a level of its own beside the one the parser reads: the elevator's bulkhead is not the bulkhead
_OF_ITS_OWN = frozenset({"ELEVATOR", "STAIR", "MECHANICAL"})


def _run_key(num: Any, title: Any) -> Tuple[str, str, str]:
    """The run of sheets a sheet belongs to: its letters, its series digit, what it draws whatever the floor."""
    at = plan_number(num)
    return sheet_letters(num), at[0] if at else "", " ".join(sorted(re.findall(r"[A-Z]+", _LEVEL_NOUNS_RX.sub(" ", subject(BELOW_SLAB_WORDS.sub(" ", str(title or "")))))))


def digit_is_floor(numbers: Iterable[Tuple[str, int]]) -> bool:
    """Whether sheets are numbered with the floor as the first digit (S-101, S-201, S-301): three series or more, and most of one sheet."""
    per: Dict[str, Set[int]] = defaultdict(set)
    for digit, seq in numbers:
        per[digit].add(seq)
    return len(per) >= 3 and 2 * sum(len(v) == 1 for v in per.values()) > len(per)


#: where the levels without a number stand in the climb
_STANDS_AT = {UNDERGROUND: -3, "SUBCELLAR": -2, "CELLAR": -1, "BASEMENT": 0, "PENTHOUSE": 999, "ROOF": 1000, "BULKHEAD": 1001, "STAIR_BULKHEAD": 1001,
              "ELEVATOR_BULKHEAD": 1001, "BULKHEAD_TOP": 1002}


def _height(levels: Sequence[str]) -> Optional[int]:
    """Where a sheet stands in the climb: its lowest numbered floor; the roof and the bulkhead above every floor, a cellar below them. None
    where the building decides it (a mezzanine)."""
    n = [int(l[6:]) for l in _numbered(levels) if l[6:].isdigit()]
    if n:
        return min(n)
    at = [_STANDS_AT.get(l) for l in levels]
    return min(at) if at and None not in at else None


def _skips(levels: Sequence[str]) -> bool:
    """A typical plan of floors that are not one above the other (2nd, 4th & 6th): it has no one place in the climb."""
    n = [int(l[6:]) for l in _numbered(levels) if l[6:].isdigit()]
    return bool(n) and max(n) - min(n) + 1 != len(set(n))


#: a climb that repeats a floor is as long as one that reaches another, less this
EQUAL_COSTS = 1 / 1024


#: a run that falls while another trade climbs falls by this many sheets: two that changed places at its ends make three
FALLS_LEAST = 4


def _out_of_order(run: Sequence[Tuple[int, int, Any]], climbs: bool = False) -> List[Any]:
    """The keys of the entries of [(number, value, key)] that stand against the order of the others: values that climb with the numbers (or fall
    with them, where more do). An entry is named when a longest climb does without it, and it is not one of a second climb of its own (two or
    more next to each other in order: the cellars drawn after the roof). `climbs`: another trade of the set does."""
    run = sorted(run, key=lambda t: (t[0], t[1]))
    n = len(run)
    if n < 3:
        return []
    best: Optional[Tuple[float, List[int], int]] = None
    for sign in (1, -1):
        v = [sign * r[1] for r in run]
        up = [1.0] * n                                    # the longest climb that ends here, and the longest that starts here
        down = [1.0] * n
        for i in range(n):
            up[i] += max((up[j] - EQUAL_COSTS * (v[j] == v[i]) for j in range(i) if v[j] <= v[i]), default=0)
        for i in range(n - 1, -1, -1):
            down[i] += max((down[j] - EQUAL_COSTS * (v[j] == v[i]) for j in range(i + 1, n) if v[i] <= v[j]), default=0)
        top = max(up)
        if sign < 0 and climbs and top < FALLS_LEAST - 0.5:
            continue
        on = [i for i in range(n) if abs(up[i] + down[i] - 1 - top) < 1e-6]
        per: Dict[int, int] = defaultdict(int)
        for i in on:
            per[round(up[i])] += 1
        off = [i for i in range(n) if i not in on or per[round(up[i])] > 1]       # in no longest climb, or only in some of them
        if best is None or top > best[0]:
            best = (top, off, sign)
    _top, off, sign = best
    alone = []
    at = {x: k for k, x in enumerate(sorted({sign * r[1] for r in run}))}
    for i in off:                                         # (a climb of its own takes one level after the other: 1ST, 4TH among 2ND and 3RD is none)
        beside = [j for j in (i - 1, i + 1) if j in off and at[sign * run[max(i, j)][1]] - at[sign * run[min(i, j)][1]] == 1]
        if not beside:
            alone.append(run[i][2])
    return alone


def said_words(levels: Sequence[str]) -> str:
    """The levels as a title prints them: "4TH FLOOR", "4TH-6TH FLOOR", "ROOF & BULKHEAD"."""
    n = sorted(int(l[6:]) for l in _numbered(levels) if l[6:].isdigit())
    if not n:
        return " & ".join(levels)
    if levels[0].startswith("LEVEL_"):
        return "LEVEL " + (f"{n[0]}-{n[-1]}" if len(n) > 1 else str(n[0]))
    return (_ordinal(n[0]) if len(n) == 1 else f"{_ordinal(n[0])}-{_ordinal(n[-1])}" if not _skips(levels) else ", ".join(map(_ordinal, n))) + " FLOOR"


class _Claim:
    """One plan of a run: its place in the numbers, the levels it prints, where those stand in the climb (None: only the building says)."""

    def __init__(self, page: dict, *more: dict):
        """`more`: the other plans the same sheet draws (lib.plan_sheet_split). One sheet has one place in the numbers, whichever of its plans is drawn over the
        other, and stands there with all its floors."""
        self.pages, self.name = [page, *more], str(page.get("sheet_number"))
        self.title = page.get("sheet_title")
        at = plan_number(self.name)
        self.digit, self.num = at[0], int(at[0]) * 100 + at[1]
        slab = BELOW_SLAB_WORDS.sub(" ", str(self.title or ""))
        self.ground = slab != str(self.title or "")               # the pipes under a slab: of no storey, whichever slab it names
        self.levels = (UNDERGROUND,) if self.ground else floors_of(self.title)
        if more:
            every = {l for p in self.pages for l in floors_of(p.get("sheet_title"))}
            self.levels = tuple(sorted(every, key=lambda l: ((_span_of((l,), None) or (0.0,))[0], l)))
        self.key = (tuple(sorted(self.levels)), frozenset(_words(self.title) & _OF_ITS_OWN), floors_of(slab) if self.ground else ())
        self.text = re.findall(r"[A-Z0-9]+", str(self.title or "").upper())
        self.span: Optional[Tuple[float, float]] = None


def _span_of(levels: Sequence[str], mezzanine: Optional[float]) -> Optional[Tuple[float, float]]:
    if _skips(levels):
        return None
    at = [float(int(l[6:])) if l.startswith(("FLOOR_", "LEVEL_")) and l[6:].isdigit() else mezzanine if l == "MEZZANINE" else _STANDS_AT.get(l) for l in levels]
    return (min(at), max(at)) if at and None not in at else None


def _stand(run: Sequence[_Claim], mezzanine: Optional[float]) -> None:
    """Where each sheet of a run stands in the climb. The plan of the ground may be drawn beside any storey that has a slab on it: under the
    lowest one, or after a cellar."""
    for k, c in enumerate(run):
        c.span = _span_of(c.levels, mezzanine)
        if c.ground:
            before = [q.span[1] for q in run[:k] if q.span]
            at = max(before) if before and max(before) < 1 else _STANDS_AT[UNDERGROUND]
            c.span = (at, at)


def _plan_of_its_floors(num: Any, title: Any) -> bool:
    """Whether a sheet claims its level: the whole floor, made for no other purpose, or the ground under one."""
    from lib import plan_title_floors as TF
    if other_purpose_why(num, title) or "SITE" in _words(title):   # (a floor drawn on the site plan is numbered with the site plans)
        return False
    if BELOW_SLAB_WORDS.search(str(title or "")):
        return TF.sheet_role(str(title)) == "plan" and not plan_area(title)
    return bool(floors_of(title)) and not not_whole_why(num, title)


def _runs_of(sheets: Iterable[dict]) -> List[List[_Claim]]:
    """The whole-floor plans of one trade by what they draw and their number series, each number once. Series that share no more than one title
    are one run, S-101, S-201, S-301 or a cellar at S-001 under S-101: two that share more draw the building twice."""
    by: Dict[Any, Dict[str, Dict[Any, _Claim]]] = defaultdict(lambda: defaultdict(dict))
    plans: Dict[Any, List[dict]] = {}                          # the plans one sheet draws are one sheet of the run
    for n, p in enumerate(sheets):
        num, title = p.get("sheet_number"), p.get("sheet_title")
        if not plan_number(num) or not _plan_of_its_floors(num, title):
            continue
        piece = None if BELOW_SLAB_WORDS.search(str(title)) else p.get("piece")
        plans.setdefault((piece["of"], _run_key(num, title)) if piece else n, []).append(p)
    for ps in plans.values():
        num, title = ps[0].get("sheet_number"), ps[0].get("sheet_title")
        c, k = _Claim(*ps), _run_key(num, title)
        at = by[(k[0], k[2], _standing(title) == 2)][c.digit]
        if (c.num, c.key) in at:
            at[(c.num, c.key)].pages += ps
        else:
            at[(c.num, c.key)] = c

    def shares(one, other) -> int:
        """how many titles of `one` name a level that `other` names too"""
        levels = {l for c in other for l in c.levels}
        return len({c.key for c in one if levels & set(c.levels)})
    out = []
    for digits in by.values():
        runs: List[List[_Claim]] = []
        for _d, got in sorted(digits.items()):
            mine = list(got.values())
            home = next((r for r in runs if max(shares(mine, r), shares(r, mine)) <= 1), None)
            if home is None:
                runs.append(mine)
            else:
                home += mine
        out += [sorted(r, key=lambda c: c.num) for r in runs]
    return out


#: this many levels printed twice, and most of a run's, are a habit and no slip of the pen
TWICE_LEAST = 3


def _drawn_twice(run: List[_Claim]) -> Tuple[int, List[List[_Claim]]]:
    """(how many sheets the run draws a floor on, the run as one climb or as several): 1ST, 1ST, 2ND, 2ND ... is one climb of two sheets a
    floor; 1ST to 4TH and then 1ST to 4TH again are two climbs, each with its own order."""
    by: Dict[Any, List[_Claim]] = defaultdict(list)
    for c in run:
        by[c.key].append(c)
    size = lambda g: len({c.num for c in g})                                                                             # noqa: E731
    times = max((n for n in map(size, by.values()) if n > 1), key=lambda n: sum(1 for g in by.values() if size(g) == n), default=1)
    full = [g for g in by.values() if size(g) == times]
    if times == 1 or len(full) < TWICE_LEAST or 2 * len(full) <= len(by):
        return 1, [run]
    nth = [[sorted({c.num for c in g})[k] for g in full] for k in range(times)]
    if all(max(a) < min(b) for a, b in zip(nth, nth[1:])):
        starts = [min(b) for b in nth[1:]]
        return times, [r for r in ([c for c in run if sum(c.num >= s for s in starts) == k] for k in range(times)) if r]
    return times, [run]


def _contested(run: Sequence[_Claim]) -> List[List[_Claim]]:
    """The sheets of a run that print the same level, at different numbers (P-203.00 and P-203.01 are one sheet and its revision)."""
    by: Dict[Any, List[_Claim]] = defaultdict(list)
    for c in run:
        by[c.key].append(c)
    return [g for g in by.values() if len({c.num for c in g}) > 1]


def _also_drawn(run: Sequence[_Claim]) -> List[Tuple[_Claim, _Claim, dict, dict]]:
    """[(sheet, another, its plan, the other's plan)] of one floor, where one of the two sheets draws the plans of several floors and only some of those are
    drawn again: a sheet whose floors are all drawn again belongs to a second set of plans."""
    own = [(c, p, tuple(sorted(floors_of(p.get("sheet_title"))))) for c in run if not c.ground for p in c.pages if p.get("piece") or len(c.pages) == 1]
    several = lambda c: len({l for d, _p, l in own if d is c}) > 1                                                     # noqa: E731
    again = {id(c): {l for d, _p, l in own if d is c and any(e.num != c.num and m == l for e, _q, m in own)} for c in run}
    out = []
    for k, (c, p, l) in enumerate(own):
        for d, q, m in own[k + 1:]:
            if m == l and d.num != c.num and any(several(x) and len(again[id(x)]) < len({n for e, _p, n in own if e is x}) for x in (c, d)):
                out.append((c, d, p, q))
    return out


def _mezzanine(runs: Iterable[Sequence[_Claim]]) -> Optional[float]:
    """Where the mezzanine stands: over the floor that more than half of the runs that print it once have it over, else nowhere that is known."""
    got: List[float] = []
    for run in runs:
        twice = {id(c) for g in _contested(run) for c in g}
        for k, c in enumerate(run):
            if c.levels != ("MEZZANINE",) or id(c) in twice:
                continue
            under = [_span_of(q.levels, None) for q in run[:k] if id(q) not in twice and not q.ground]
            over = [_span_of(q.levels, None) for q in run[k + 1:] if id(q) not in twice and not q.ground]
            under, over = [s for s in under if s], [s for s in over if s]
            if under or over:
                got.append(max(s[1] for s in under) + 0.5 if under else min(s[0] for s in over) - 0.5)
    return next((m for m in got if 2 * got.count(m) > len(got)), None)


def _in_order(items: Sequence[Tuple[int, Tuple[float, float]]], sign: int) -> bool:
    """Whether the spans climb with the numbers (sign 1) or fall; one that lies within the next one (a 5th floor beside 4TH-6TH) may."""
    items = sorted(set(items))                            # (a sheet and its revision are one place)
    for (n, a), (m, b) in zip(items, items[1:]):
        within = (a[0] <= b[0] and b[1] <= a[1]) or (b[0] <= a[0] and a[1] <= b[1])     # ... or beside its like: the elevator's bulkhead and the bulkhead
        if n == m or not (within or (a[1] < b[0] if sign > 0 else b[1] < a[0])):
            return False
    return True


def _rightful(group: Sequence[_Claim], run: Sequence[_Claim], missing: Dict[str, Optional[float]]) -> Tuple[Optional[_Claim], Dict[int, str]]:
    """(the one sheet of `group` whose claim can be right, {id(other): the level its number says}) or (None, {}): a claim can be right when
    every other sheet of the group then has a level of `missing` to itself, in its own place in the order of the numbers."""
    twice = {id(c) for g in _contested(run) for c in g}
    known = [(c.num, c.span) for c in run if id(c) not in twice and c.span]
    can: Dict[int, List[Dict[int, str]]] = {}

    def fits(fixed, left, free, sign, said):
        if not left:
            yield said
            return
        c = left[0]
        for lv in free:
            at = missing[lv]
            if at is None or _in_order([*fixed, (c.num, (at, at))], sign):
                yield from fits([*fixed, (c.num, (at, at))] if at is not None else fixed, left[1:], [f for f in free if f != lv], sign, {**said, id(c): lv})
    for right in group:
        for sign in (1, -1):
            fixed = [*known, *([(right.num, right.span)] if right.span else [])]
            if right.span is None or not _in_order(fixed, sign):
                continue
            can.setdefault(id(right), []).extend(itertools.islice(fits(fixed, [c for c in group if c is not right], list(missing), sign, {}), 8))
    can = {k: v for k, v in can.items() if v}
    if len(can) != 1:
        return None, {}
    k, ways = next(iter(can.items()))
    return next(c for c in group if id(c) == k), {q: lv for q, lv in ways[0].items() if all(w.get(q) == lv for w in ways)}


def _sheet_left_out(level: float, run: Sequence[_Claim], group: Sequence[_Claim], used: Set[Tuple[str, int]]) -> bool:
    """Whether the numbers pass one over where a level stands that no sheet of the set prints (A-103, A-105 round a 4th floor): its own sheet may
    be the one that is not here, and then the level waits for no other."""
    under = max((c.num for c in run if c not in group and c.span and c.span[1] < level), default=None)
    over = min((c.num for c in run if c.span and c.span[0] > level and (under is None or c.num > under)), default=None)
    if under is None or over is None or under // 100 != over // 100:
        return False
    return any((str(under // 100), n % 100) not in used for n in range(under + 1, max(over, max(c.num for c in group)) + 1) if n // 100 == under // 100)


def _waits(level: str, at: Optional[float], run: Sequence[_Claim]) -> bool:
    """Whether a level that no sheet prints must have one: a floor, or a level between two that are printed. Not one under them all: the lowest
    slab lies on the ground, and the engineer has no framing for it."""
    return at is not None and any(c.span and c.span[0] < at for c in run) and (
        level.startswith(("FLOOR_", "LEVEL_")) or any(c.span and c.span[1] > at for c in run))


def _slipped(group: Sequence[_Claim], run: Sequence[_Claim], missing: Dict[str, Optional[float]]) -> List[Tuple[_Claim, Optional[str]]]:
    """[(sheet, the level no sheet prints)] that may each carry the title of the sheet beside it, where two that stand next to each other print one
    title and nothing settles whose it is: from the two to a level that waits for a sheet. A floor waits, and so does a level between two that are printed.
    One under them all (a cellar the engineer calls the foundation) may have no sheet: then the slip is believed only where a sheet stands on the
    other side of the two. Over the topmost title nothing need say that a bulkhead is there: it is believed while it takes no more than half
    of them."""
    known = [c for c in run if c.span and c not in group]
    unplaced = [c for c in run if not c.span and not _skips(c.levels) and c not in group]           # (a mezzanine nobody places)
    out: List[Tuple[_Claim, Optional[str]]] = []
    for a, b in zip(run, run[1:]):
        if a not in group or b not in group or a.text != b.text or not a.span:
            continue
        above, below = [c for c in known if c.num > b.num], [c for c in known if c.num < a.num]
        for l, m in missing.items():
            if m is None:
                continue
            up = m > a.span[1]
            moved = [c for c in (above if up else below) if (a.span[1] < c.span[0] and c.span[1] < m if up else m < c.span[0] and c.span[1] < a.span[0])]
            last = min((c.num for c in above if c.span[1] > m), default=None) if up else max((c.num for c in below if c.span[0] < m), default=0)
            moved += [c for c in unplaced if (b.num < c.num and (last is None or c.num < last) if up else last < c.num < a.num)]
            if _waits(l, m, run) or up or above:
                out += [(c, l) for c in moved]
        if 2 * (1 + len(above)) <= len(run):
            out += [(c, None) for c in [*above, *(c for c in unplaced if c.num > b.num)] if not c.span or a.span[1] < c.span[0]]
    return out


def number_contradicts(sheets: Iterable[dict], building: Iterable[dict] = ()) -> Dict[int, str]:
    """{id(sheet): why} for the plan sheets of one trade whose title is not its floor's, or cannot be shown to be: one of two that claim a level
    (see above), and one that stands out of the order of the numbers. `building`: the plans of every trade of the set, which say what levels the
    building has and where its mezzanine stands. What is there today (EXISTING) is a run by itself. The sheet whose claim the numbers bear
    out is not in it; of two that nothing tells apart both are, and with them every sheet the same slip may have moved (_slipped)."""
    sheets = list(sheets)
    runs = _runs_of(sheets)
    used = {(str(int(n[0])), n[1] % 100) for n in (plan_number(p.get("sheet_number")) for p in sheets) if n}
    trades: Dict[str, List[dict]] = defaultdict(list)
    for p in building:
        trades[(disciplines_of(p) or ("",))[0]].append(p)
    others = [r for ps in trades.values() for r in _runs_of(ps)]
    mezzanine = _mezzanine(others or runs)
    names = {l for r in others for c in r for l in c.levels} - {UNDERGROUND}       # (a trade that draws no plan of the ground lacks none)
    out: Dict[int, str] = {}

    def say(c: _Claim, why: str) -> None:
        for p in c.pages:
            out.setdefault(id(p), why)
    for run in [*runs, *others]:
        _stand(run, mezzanine)
    climbing = [r for r in others if sum(bool(c.span) and not c.ground for c in r) > 1 and _in_order([(c.num, c.span) for c in r if c.span], 1)]
    for run, times in [(r, n) for n, rs in map(_drawn_twice, runs) for r in rs]:
        if times > 1:                                                    # each floor on so many sheets: one printed oftener has one that is not its own
            for g in _contested(run):
                if len({c.num for c in g}) > times:
                    for c in g:
                        say(c, f"Sheets {', '.join(q.name for q in g)} all say {said_words(c.levels)}, where the other floors have {times} sheets each: one title may be wrong")
        mine = {l for c in run for l in c.levels}
        family = "LEVEL_" if any(l.startswith("LEVEL_") for l in mine) else "FLOOR_"
        n = [int(l[6:]) for l in names | mine if l.startswith(family) and l[6:].isdigit()]
        levels = {l for l in names if not l.startswith(("FLOOR_", "LEVEL_"))} | ({f"{family}{k}" for k in range(min(n), max(n) + 1)} if n else set())
        missing = {l: (_span_of((l,), mezzanine) or (None,))[0] for l in sorted(levels - mine, key=lambda l: (_height((l,)) or 0, l))}
        of = {n: [c for c in run if c.num == n] for n in dict.fromkeys(c.num for c in run)}
        for two in of.values():                                          # P-203.00 and P-203.01, where the others are a sheet a number
            if len(two) > 1 and 2 * sum(len(v) == 1 for v in of.values()) > len(of):
                for c in two:
                    say(c, f"{' and '.join(q.name for q in two)} are one sheet by their number and say {' and '.join(said_words(q.levels) for q in two)}: one title may be wrong")
        groups = _contested(run) if times == 1 else []
        one_series = digit_is_floor((c.digit, c.num % 100) for c in run) or len({c.digit for c in run}) == 1
        for a, b, p, q in _also_drawn(run) if times == 1 else ():        # one plan of a sheet that draws several, and another sheet of that floor
            why = f"Sheets {a.name} and {b.name} both say {said_words(floors_of(p.get('sheet_title')))}; one title may be wrong"
            out.setdefault(id(p), why)
            out.setdefault(id(q), why)
        for group in groups:
            others_at = [(q.num, q.span) for q in run if q.span and q not in group]
            right, at = _rightful(group, run, missing)
            if right is not None and any(l not in names and missing[l] is not None and _sheet_left_out(missing[l], run, group, used) for l in at.values()):
                right, at = None, {}
            slip = _slipped(group, run, missing)
            if right is not None and at and slip and not any(_waits(l, missing[l], run) for l in at.values()):
                right, at = None, {}                                     # a cellar this trade may not draw, where a longer slip explains it as well
            if right is None and not one_series and len({c.digit for c in group}) > 1 and not any(
                    _in_order([*others_at, (c.num, (m, m))], 1) for c in group for m in missing.values() if m is not None):
                continue                                                 # two series that share one floor, and no level waits for a sheet
            both = f"Sheets {' and '.join(dict.fromkeys(c.name for c in group))} {'both' if len(group) == 2 else 'all'} say {said_words(group[0].levels)}"
            for c in group:
                if right is None:
                    say(c, f"{both}; one title may be wrong")
                elif c is not right:
                    say(c, f"{both}; by the order of the numbers {c.name} is " + (f"{said_words((at[id(c)],))}, which no other sheet prints" if id(c) in at else "another level")
                        + ": its number contradicts its title")
            for c, l in slip if right is None else ():
                say(c, f"{both}" + (f" and no sheet says {said_words((l,))}: the title of {c.name}, between them," if l else f" and nothing settles which: the title of {c.name}, after them,")
                    + " may be wrong too")
        for c in run:                                                    # a floor's own sheet beside a typical one may be a copy, where a level waits for it
            wide = next((t for t in run if len(c.levels) == 1 and is_typical_levels(t.levels) and c.levels[0] in t.levels and t.num != c.num), None)
            if wide is None or not c.span or any(c in g for g in groups):
                continue
            rest = [(q.num, q.span) for q in run if q is not c and q.span]
            top = max((n for n, _s in rest), default=c.num)                # (a trade that draws no roof plan is no sign: a floor is, or a place between two sheets)
            fit = [l for l, m in missing.items() if m is not None and (l.startswith(("FLOOR_", "LEVEL_")) or c.num < top) and _in_order([*rest, (c.num, (m, m))], 1)]
            if fit:
                say(c, f"Sheets {wide.name} and {c.name} both say {said_words(c.levels)}, and by the order of the numbers {c.name} may be "
                       f"{said_words((fit[0],))}, which no sheet prints; one title may be wrong")
        # two or three sheets have no order of their own: numbered down the building where another trade climbs it, the first and the last may have changed places
        up = next((r for r in climbing if not {id(p) for c in r for p in c.pages} & {id(p) for c in run for p in c.pages}), None)
        storeys = [c for c in run if c.span and not c.ground]
        if up and 2 <= len(storeys) <= 3 and all(a.span[0] > b.span[1] for a, b in zip(storeys, storeys[1:])):
            for c in (storeys[0], storeys[-1]):
                say(c, f"{storeys[0].name} says {said_words(storeys[0].levels)} and {storeys[-1].name} says {said_words(storeys[-1].levels)}, while {up[0].name} to "
                       f"{up[-1].name} climb the building: the two titles may have changed places")
        digits = sorted({c.digit for c in run})
        for part in [*([d] for d in digits), *([digits] if len(digits) > 1 else [])]:
            order = [c for c in run if c.digit in part and c.span and id(c.pages[0]) not in out]
            off = _out_of_order([(q.num, q.span[0], q) for q in order], bool(up))
            for c in off:
                # one sheet alone in another series, or of the ground, may just be drawn there: it is wrong where a level waits in its place, or two changed places
                if (len(part) > 1 and not one_series or c.ground) and len(off) < 2 and not any(
                        m is not None and _in_order([*((q.num, q.span) for q in order if q is not c), (c.num, (m, m))], 1) for m in missing.values()):
                    continue
                i = order.index(c)
                near = order[max(i - 1, 0):i] + order[i + 1:i + 2]
                say(c, f"{c.name} prints {level_words(c.levels)}, but in the series it stands {'between ' if len(near) == 2 else 'beside '}"
                       + " and ".join(f"{q.name} ({level_words(q.levels)})" for q in near) + ": its number contradicts its title")
    return out


def without_copies(plans: Sequence[dict], wrong: Dict[int, str]) -> List[dict]:
    """`plans` less those whose title is another one's (number_contradicts), where that other one stands: it is its floor's plan alone. Where
    neither is borne out both stay, and the floor has two."""
    return [p for p in plans if id(p) not in wrong or not any(
        q is not p and id(q) not in wrong and sorted(floors_of(q.get("sheet_title"))) == sorted(floors_of(p.get("sheet_title"))) for q in plans)]


def copy_why(level: str, rivals: Sequence[dict], wrong: Dict[int, str]) -> Optional[str]:
    """What the contested titles say of a floor that finds no plan: that its two plans claim it, or that the plan whose number is this
    floor's prints another; None where they say nothing of it."""
    if rivals:
        return next((wrong[id(p)] for p in rivals if id(p) in wrong), None) if len(rivals) > 1 else None
    return next((w for w in wrong.values() if f" is {said_words((level,))}, which no other" in w), None)


#: the engineer's plan of the bars in a slab: the framing plan of the floor stands before it
_BARS = frozenset({"REINFORCING", "REINFORCEMENT", "REBAR"})


def one_plan_a_floor(pages: Sequence[dict], code: str, series: str) -> Tuple[List[dict], Dict[int, str]]:
    """([the sheets of discipline `code` that are paired], {id(plan of a floor): why it is not}): the whole of number series `series`, and of
    the others every plan of a floor that series has none of - a roof at S-201 over S-101 to S-105, S-101, S-201, S-301 for floors 1, 2 and 3. A
    plan of a floor that has one already is named with the one that stands for it; one whose floor is not read is named with that."""
    from lib import plan_title_floors as TF
    mine = [p for p in pages if is_discipline(p, code) and plan_number(p.get("sheet_number"))]
    used = [p for p in mine if plan_number(p.get("sheet_number"))[0] == series]
    whole = lambda p: bool(floors_of(p.get("sheet_title"))) and not not_whole_why(p.get("sheet_number"), p.get("sheet_title")) \
        and not other_purpose_why(p.get("sheet_number"), p.get("sheet_title"))
    aside: Dict[int, str] = {}
    rest: Dict[str, List[dict]] = defaultdict(list)
    for p in mine:
        num, title = p.get("sheet_number"), p.get("sheet_title")
        if plan_number(num)[0] == series:
            continue
        if whole(p):
            rest[plan_number(num)[0]].append(p)
        elif TF.sheet_role(str(title or "")) == "plan" and _LEVEL_WORD.search(str(title)):
            aside[id(p)] = (not_whole_why(num, title) or other_purpose_why(num, title)) if floors_of(title) else not_plain_floor(num, title)
    bars = lambda p: bool(_words(p.get("sheet_title")) & _BARS)
    wrong = number_contradicts(mine, pages)                 # a floor claimed twice is contested first: neither claimant is passed over for the other
    for _digit, ps in sorted(rest.items(), key=lambda kv: (all(map(bars, kv[1])), kv[0])):
        at: Dict[str, dict] = {}
        for q in used:
            if whole(q):
                at.update({l: at.get(l, q) for l in floors_of(q.get("sheet_title"))})
        twice = {l for p in ps for l in floors_of(p.get("sheet_title")) if l in at}
        contested = lambda p: id(p) in wrong or any(id(at[l]) in wrong for l in floors_of(p.get("sheet_title")) if l in at)      # noqa: E731, B023
        for p in ps:
            num, lv = p.get("sheet_number"), floors_of(p.get("sheet_title"))
            has = [l for l in lv if l in at]
            # a series that goes on where the other ends shares no floor with it: one floor that both name may be a copied title (number_contradicts)
            if not has or (len(twice) == 1 and len(ps) > 1 or contested(p)) and bars(p) == bars(at[has[0]]):
                used.append(p)
            else:
                by = list(dict.fromkeys(str(at[l].get("sheet_number")) for l in has))
                aside[id(p)] = f"{num} ({p.get('sheet_title')!r}) is not compared: {' and '.join(by)} {'is' if len(by) == 1 else 'are'} the plan of {level_words(has)} that is"
    return used, aside


def existing_beside(sheets: Sequence[dict]) -> Dict[int, str]:
    """{id(sheet): why} for the sheets of the building as it stands (EXISTING) of a floor the set also draws new, on the same subject: what is
    there today is never compared as what will be built."""
    out = {}
    for p in sheets:
        num, title = p.get("sheet_number"), p.get("sheet_title")
        if _standing(title) != 2:
            continue
        lv = set(floors_of(title))
        new = [q for q in sheets if q is not p and lv & set(floors_of(q.get("sheet_title"))) and _standing(q.get("sheet_title")) < 2
               and _run_key(q.get("sheet_number"), q.get("sheet_title"))[2] == _run_key(num, title)[2]]
        if new:
            out[id(p)] = f"{num} draws the existing floor and {new[0].get('sheet_number')} draws the new one"
    return out


def crossed_pairs(rows: Sequence[Tuple]) -> List[Optional[str]]:
    """For [(number, title, A number, A title, the levels they meet on, and for one plan of a sheet that draws several the sheet's id)] of one track, per pair: why it contradicts the others, or None. The two
    series climb the building past the same floors, so the pairs never cross; one that does is mistitled on one side. A sheet that meets
    a typical plan above its first floor says nothing here."""
    out: List[Optional[str]] = [None] * len(rows)
    by: Dict[Any, List[Tuple[Tuple[str, int], Tuple[str, int], int]]] = defaultdict(list)
    for k, (num, title, a_num, a_title, on, *_sheet) in enumerate(rows):
        i, j = plan_number(num), plan_number(a_num)
        al = floors_of(a_title)
        if i and j and on and not _skips(al) and not _skips(floors_of(title)) and (not is_typical_levels(al) or al[0] in on):
            key = _run_key(num, title)
            by[(key[0], key[2], sheet_letters(a_num))].append((i, j, k))
    runs: Dict[Any, List[Tuple[int, int, int]]] = defaultdict(list)
    for key, got in by.items():
        mine, theirs = (digit_is_floor(g[x] for g in got) for x in (0, 1))           # (then the series are one, floor after floor)
        for i, j, k in got:
            runs[(key, "" if mine else i[0], "" if theirs else j[0])].append((int(i[0]) * 100 + i[1], int(j[0]) * 100 + j[1], k))
    for run in runs.values():
        # a sheet of several floors meets a plan a floor: it is in the climb once, at its first
        first: Dict[Tuple[int, str], Tuple[int, int, int]] = {}
        for n, a, k in sorted(run):
            first.setdefault((n, str(next((x for x in rows[k][5:] if x), rows[k][1]))), (n, a, k))
        bad = set(_out_of_order(list(first.values())))
        for n, _a, k in run:
            if k in bad:
                other = min((r for r in first.values() if r[2] != k), key=lambda r: (r[2] in bad, abs(r[0] - n)))
                out[k] = (f"{rows[k][0]} pairs with {rows[k][2]} by title, but {rows[other[2]][0]} pairs with {rows[other[2]][2]}: the two numbers cross "
                          "in the series, so one of the titles contradicts its number")
    return out


def is_typical(title: Optional[str]) -> bool:
    """A plan that names several NUMBERED floors (counted once per floor, labelled typical)."""
    return len(_numbered(floors_of(title))) > 1


# ── role ───────────────────────────────────────────────────────────────────

def role_of(page: Dict[str, Any]) -> str:
    """plan | notes | details | sections | wall_elevations | schedule | not_a_plan | untitled, from the title alone."""
    title = str(page.get("sheet_title") or "").strip()
    if not title:
        return "untitled"
    if floor_plan_info(page):
        return "plan"
    from lib import plan_title_floors as TF
    r = TF.sheet_role(title)                      # the ONE role rule; this maps its words onto this module's names
    if r == "elevation" and re.search(r"\bWALLS?\b", title.upper()):
        return "wall_elevations"
    mapped = {"schedule": "schedule", "section": "sections", "detail": "details", "notes": "notes"}.get(r)
    if mapped:
        return mapped
    return "not_a_plan"


def floor_plan_info(page: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """{"levels", "typical", "secondary"} when the title is a plan of one or more levels, else None."""
    from lib.plan_title_floors import readable
    title = readable(page.get("sheet_title"))
    if not title or _NOT_A_PLAN.search(R._TAX_LOT.sub(" ", title)):
        return None
    levels = floors_of(title)
    if not levels:
        return None
    if not (_PLAN_WORD.search(title) or _LEVEL_WORD.search(title)):
        return None
    return {"levels": levels, "typical": is_typical(title), "secondary": _secondary(title)}


def floor_plans_by_floor(pages: Sequence[dict], code: str = "A") -> Tuple[Dict[str, List[dict]], List[Dict[str, Any]]]:
    """({floor key: [plan pages]}, picks): the plans of discipline `code` by the floors their titles name (a typical plan is under each
    floor it names, a compound plan under each level it names). `picks` names each floor where a plan was set aside for another:
    {"floor", "kept", "set_aside", "why"}."""
    by: Dict[str, List[Tuple[dict, Dict[str, Any]]]] = defaultdict(list)
    for p in pages:
        if not is_discipline(p, code):
            continue
        info = floor_plan_info(p)
        if info:
            for lv in info["levels"]:
                by[lv[len("FLOOR_"):] if lv.startswith("FLOOR_") else lv.lower()].append((p, info))
    out: Dict[str, List[dict]] = {}
    picks: List[Dict[str, Any]] = []
    for fl, items in by.items():
        plain = [(p, i) for p, i in items if not i["secondary"]]
        used = preferred([p for p, _ in plain or items])
        keep = [(p, i) for p, i in plain or items if any(p is q for q in used)]
        out[fl] = [p for p, _ in keep]
        aside = [p for p, i in items if (p, i) not in keep]
        lv = "FLOOR_" + fl if fl.isdigit() else fl.upper()
        own = plans_naming(lv, [p for p in out[fl] if not not_whole_why(p.get("sheet_number"), p.get("sheet_title"))])
        if own and len(own) < len(out[fl]) and not is_typical(own[0].get("sheet_title")):
            for p in [p for p in out[fl] if is_typical(p.get("sheet_title"))]:
                picks.append({"floor": fl, "kept": [str(o.get("sheet_number")) for o in own], "set_aside": [str(p.get("sheet_number"))],
                              "why": f"Compared with {', '.join(str(o.get('sheet_number')) for o in own)}, the plan of {level_words((lv,))} alone; "
                                     f"{p.get('sheet_number')} ({typical_words(floors_of(p.get('sheet_title')))}) was set aside."})
            out[fl] = [p for p in out[fl] if not is_typical(p.get("sheet_title"))]
        if aside and plain:
            kept = [str(p.get("sheet_number")) for p, _ in keep]
            what = ", ".join(f"the {_purpose_words(p.get('sheet_title')) or _work_word(p.get('sheet_title')) or 'other-purpose'} plan {p.get('sheet_number')}" for p in aside)
            floor_w = ("roof" if fl == "roof" else f"{fl}{'st' if fl == '1' else 'nd' if fl == '2' else 'rd' if fl == '3' else 'th'} floor"
                       if fl.isdigit() else fl)
            picks.append({"floor": fl, "kept": kept, "set_aside": [str(p.get("sheet_number")) for p in aside],
                          "why": f"Compared with {', '.join(kept)}, the {_work_word(keep[0][0].get('sheet_title')) or 'plain'} {floor_w} plan; {what} {'was' if len(aside) == 1 else 'were'} set aside."})
    return out, picks


def structural_notes_pages(pages: Sequence[dict]) -> List[dict]:
    """The structural sheets that may print the engineer's notes, schedules and wall sections: one page per sheet number."""
    out, seen = [], set()
    for p in pages:
        if not is_discipline(p, "S"):
            continue
        t = str(p.get("sheet_title") or "").strip()
        sn = str(p.get("sheet_number") or "")
        if sn in seen or not (not t or _NOTES_TITLE.search(t)):
            continue
        seen.add(sn)
        out.append(p)
    return out


wall_section_pages = structural_notes_pages
