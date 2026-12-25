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
_LETTERS = re.compile(r"^([A-Z]{1,3})\s*[-.]?\s*\d", re.I)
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
    if st == "named" and _numbered(toks) and len(_numbered(toks)) != len(toks):
        return "unparsed", (), f"it names a numbered floor together with {', '.join(t for t in toks if not t.startswith('FLOOR_')).lower()}: no one set of floors"
    if st == "named" and r.get("other_levels"):
        return "other", (), (f"it names {', '.join(toks).lower()} together with {', '.join(r['other_levels']).lower()}, a level the title "
                             "parser does not model: not read")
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
    t = str(title or "")
    if t.strip() and _NOT_A_PLAN.search(t):
        return f"{name} ({title!r}) is not a plan of a floor ({_NOT_A_PLAN.search(t).group(0).lower()}): not compared"
    return None


def other_purpose_why(sheet: Any, title: Any) -> Optional[str]:
    """A plan made for another purpose (fire separation, life safety, site, key ...) is not the floor's plan: the reason, else None."""
    if _secondary(title):
        return f"{sheet or 'a sheet'} ({title!r}) is a plan made for another purpose ({_purpose_words(title)}): not compared as the floor's plan"
    return None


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
    if not plain:
        return None, ("; ".join(why_not) if why_not else f"no {discipline} plan is titled {want.lower()}")
    cands = plans_naming(want, plain)
    if for_items and len(cands) > 1:
        return None, two_plans_why(want, cands)
    return cands[0], None


# ── one plan for several floors ─────────────────────────────────────────────
# A TYPICAL PLAN COUNTS FOR EACH FLOOR ITS TITLE NAMES, AND ONLY THOSE. Every step that sets a sheet against another discipline's plan
# (stacks, structure, clash, sleeves, 3D, takeoff) asks the functions below which plan stands for a floor and which floors two sheets
# have in common, so a sheet of floor 5 meets "4TH-6TH FLOOR PLAN" as floor 5 everywhere or nowhere.

def plans_naming(level: str, plans: Iterable[dict]) -> List[dict]:
    """The plans that stand for `level`, of whole-floor plans of one discipline: those titled for it alone, else those that name it with
    other named levels ("ROOF & BULKHEAD PLAN"), else the typical plans that name it among their floors. More than one: they are
    rivals, and no caller may pick between them (two_plans_why)."""
    ranks: Dict[int, List[dict]] = defaultdict(list)
    for p in plans:
        lv = floors_of(p.get("sheet_title"))
        if level in lv:
            ranks[0 if len(lv) == 1 else 1 if len(_numbered(lv)) <= 1 else 2].append(p)
    return ranks[min(ranks)] if ranks else []


def two_plans_why(level: str, plans: Sequence[dict]) -> str:
    """The refusal of a floor two plans of one rank name. "titled" for plans of that floor alone; typical ones "name" it."""
    names = ", ".join(str(p.get("sheet_number")) + (f" ({typical_words(floors_of(p.get('sheet_title')))})" if is_typical(p.get("sheet_title")) else "")
                      for p in plans)
    if any(is_typical(p.get("sheet_title")) for p in plans):
        return f"{len(plans)} plans name {level_words((level,))}: {names}; none is picked"
    return f"{len(plans)} plans are titled {level.lower()}: {names}"


def partners(levels: Sequence[str], plans: Sequence[dict]) -> Tuple[List[Tuple[dict, List[str]]], List[Tuple[str, List[dict]]]]:
    """([(plan, the levels it stands for)], [(level, its rival plans, or none)]) for a sheet that names `levels`: each level goes to the
    one plan that stands for it (plans_naming). A sheet drawn for floors 4 to 6 meets one typical plan of the same floors once, or three
    single plans a floor each; a level with no plan, or with two, is handed back and must be said."""
    got: List[Tuple[dict, List[str]]] = []
    left: List[Tuple[str, List[dict]]] = []
    for lv in levels:
        cands = plans_naming(lv, plans)
        if len(cands) != 1:
            left.append((lv, cands))
            continue
        mine = next((g for g in got if g[0] is cands[0]), None)
        if mine:
            mine[1].append(lv)
        else:
            got.append((cands[0], [lv]))
    return got, left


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
        groups[subject(p.get("sheet_title")) if by_subject else ""].append(p)
    for ps in groups.values():
        for p in ps:
            mine = floors_of(p.get("sheet_title"))
            if not is_typical_levels(mine):
                continue
            for lv in mine:
                cands = plans_naming(lv, ps)
                if len(cands) == 1 and cands[0] is p:
                    continue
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
    w = [("floor " + l[6:]) if l.startswith("FLOOR_") else ("level " + l[6:]) if l.startswith("LEVEL_") else l.lower() for l in levels]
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
        if st != "named" or len(lv) < 2 or not all(v.startswith("FLOOR_") for v in lv) or tuple(lv) in seen:
            continue
        seen.add(tuple(lv))
        out[(_letters(num), at[0])].append((at[1], len(lv) - 1))
    return out


def _letters(sheet_number: Optional[str]) -> str:
    m = re.match(r"\s*([A-Za-z]*)", str(sheet_number or ""))
    return m.group(1).upper()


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
        return at[1] + up, sum(n for seq, n in before.get((_letters(num), at[0]), ()) if seq < at[1])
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
    title = str(page.get("sheet_title") or "").strip()
    if not title or _NOT_A_PLAN.search(title):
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
