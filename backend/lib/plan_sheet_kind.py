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

import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_sheet_roles as R

_PLAN_WORD = re.compile(r"\bPLANS?\b", re.I)
#: sheets that are no plan of a level whatever else the title says: plan_sheet_roles' FULL list (one list, imported), without SITE
#: ("FIRST FLOOR & SITE PLAN" is a plan of floor 1; a "SITE PLAN" names no floor and is no plan of one anyway)
_NOT_A_PLAN = re.compile(R._NOT_A_PLAN.pattern.replace("|SITE|", "|"), re.I)
#: plans OF a floor made for one purpose: the plain floor plan is preferred to them
def _secondary(title: Any) -> bool:
    """A plan made for another purpose (fire separation, smoke, occupancy, life safety, egress, site, key): the ONE word list is
    plan_title_floors.purpose(), not a list of this module's."""
    from lib import plan_title_floors as TF
    return TF.purpose(title) == "secondary"


def _purpose_words(title: Any) -> str:
    from lib import plan_title_floors as TF
    return " ".join(w.lower() for w in re.findall(r"[A-Z]+", str(title or "").upper()) if w in TF.PURPOSE_WORDS)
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
    m = PLAN_NUMBER.match(str(sheet_number or "").strip().upper())
    return (m.group(2), int(m.group(3))) if m else None


# ── floors ─────────────────────────────────────────────────────────────────

def _numbered(levels: Sequence[str]) -> List[str]:
    return [l for l in levels if l.startswith("FLOOR_")]


_ORD = re.compile(r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|"
                  r"\d{1,2}(?:st|nd|rd|th))\b", re.I)
_RANGE_SEP = re.compile(r"^\s*(?:-|\u2013|\u2014|TO|THRU|THROUGH)\s*$", re.I)
_LIST_SEP = re.compile(r"^\s*(?:,|&|AND|,\s*AND|,\s*&)\s*$", re.I)
#: a typical plan names at most this many floors
TYPICAL_MAX_FLOORS = 20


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
    if st == "unparsed" and TF.levels_said(title):
        return "named", TF.levels_said(title), None         # a word the closed parser has no meaning for hides no clean floor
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
    return TF.coverage(title)[0]


def coverage_why(title: Any) -> str:
    from lib import plan_title_floors as TF
    return TF.coverage(title)[1]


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
    cands = plain or cands
    if not cands:
        return None, ("; ".join(why_not) if why_not else f"no {discipline} plan is titled {want.lower()}")
    if for_items and len(cands) > 1:
        return None, f"{len(cands)} plans are titled {want.lower()}: " + ", ".join(str(p.get("sheet_number")) for p in cands)
    return cands[0], None


def floors_why(title: Optional[str]) -> Optional[str]:
    """Why a title that names a level yields no floors ("unparsed" / "other"), else None."""
    st, lv, why = floors_status(title)
    return why if not lv else None


def _compound(toks: Sequence[str]) -> Tuple[str, ...]:
    """A title that names two or more NAMED levels and no numbered floor ("ROOF & MECHANICAL BULKHEAD"): those levels."""
    got = sorted(set(toks))
    return tuple(got) if len(got) >= 2 and not _numbered(got) else ()


def same_floor(a: Sequence[str], b: Sequence[str]) -> bool:
    """True when two titles' levels are the same floor(s): equal sets, or one title names ONE level and the other is a compound
    plan (no typical numbered set) that names it too."""
    a, b = tuple(a or ()), tuple(b or ())
    if not a or not b:
        return False
    if sorted(a) == sorted(b):
        return True
    for x, y in ((a, b), (b, a)):
        if len(x) == 1 and x[0] in y and len(_numbered(y)) <= 1:
            return True
    return False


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
    return (f"{s_sheet} ({level_words(s_levels).replace('the ', '')}) is compared with {a_sheet}, which shows {level_words(a_levels)}")


def is_typical_levels(levels: Sequence[str]) -> bool:
    return len(_numbered(levels)) > 1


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
        keep = plain if plain else items
        out[fl] = [p for p, _ in keep]
        aside = [p for p, i in items if (p, i) not in keep]
        if aside and plain:
            kept = [str(p.get("sheet_number")) for p, _ in keep]
            what = ", ".join(f"the {_purpose_words(p.get('sheet_title')) or 'other-purpose'} plan {p.get('sheet_number')}" for p in aside)
            floor_w = ("roof" if fl == "roof" else f"{fl}{'st' if fl == '1' else 'nd' if fl == '2' else 'rd' if fl == '3' else 'th'} floor"
                       if fl.isdigit() else fl)
            picks.append({"floor": fl, "kept": kept, "set_aside": [str(p.get("sheet_number")) for p in aside],
                          "why": f"Compared with {', '.join(kept)}, the plain {floor_w} plan; {what} {'was' if len(aside) == 1 else 'were'} set aside."})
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
