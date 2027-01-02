"""What a sheet IS, read from its printed number and title together.

    classify_sheet(page)   -> {"discipline", "plan", "levels", "typical", "why"}
    plan_label(page, ...)  -> a name that is unique among a track's plans
    separate_viewports()   -> one viewport per level, or why not
    pair_generic(pages)    -> plan_derive.pair_plan_sheets' answer for a set
                              whose sheets are not numbered A-1xx.yy / M-1xx.yy

WHY THIS EXISTS. plan_derive.PLAN_SHEET only knows 588 Boyland's numbering. A
set from another office numbers its plans A-300.00 (four plans on one
number), M101, A1.01, or leaves the number unread. Every plan of such a set
was refused before anything was counted - including the doors, windows, walls
and printed room areas that the architectural plan carries alone.

NOTHING HERE LOOSENS A CHECK ON WHAT IS COUNTED. It decides which sheets are
ELIGIBLE for a step; every step keeps its own proof. A sheet whose role,
discipline or level cannot be read is refused BY NAME, with the reason the
reading is stored under.

  discipline  the number's letters when it prints them; else a discipline word
              in the title; else the index's discipline. A number and a title
              that disagree (S-300 titled MECHANICAL ...) is no discipline.
  plan        the title says PLAN(S), or is a bare level title ("PROPOSED 4TH
              FLOOR"), and carries none of the words of a sheet that is no
              plan of a level (elevation, section, schedule, riser, reflected
              ceiling, key plan, life safety ...).
  levels      the floors the title names: ordinals (1ST, FIRST), ranges (1ST
              TO 3RD, 5TH THRU 7TH), lists (5TH, 6TH, 7TH; 2ND/3RD), and the
              named levels ROOF, MEZZANINE, CELLAR, PENTHOUSE, BULKHEAD.
  one level per sheet, or one viewport per level. TWO sheets claiming one
  level of one discipline are both refused (never picked between).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib.plan_text import _TWO_TRADES

ROLE_MECHANICAL, ROLE_ARCHITECTURAL = "mechanical", "architectural"

# ── discipline ─────────────────────────────────────────────────────────────

#: the letters a sheet number starts with -> discipline. Two-letter prefixes
#: first: SD-005 (sprinkler) is not an S (structural) sheet.
_NUMBER_PREFIX = (("SP", "SP"), ("SD", "SP"), ("FA", "FA"), ("EN", "GN"), ("EL", "EL"),
                  ("AR", "A"), ("ME", "M"), ("MH", "M"), ("PL", "P"), ("ST", "S"),
                  ("A", "A"), ("M", "M"), ("P", "P"), ("S", "S"), ("E", "E"),
                  ("G", "G"), ("Z", "Z"), ("T", "G"), ("H", "M"), ("F", "FA"),
                  ("L", "L"), ("C", "C"))
#: two trades on one sheet, by their two-letter codes: "SP/SD-002" is sprinkler. Only these: "A/S-101" is a detail bubble.
TWO_TRADES = _TWO_TRADES
_NUM = re.compile(rf"^(?=[A-Z]{{1,3}}\s*[-.]?\s*\d|{TWO_TRADES}\s*/)([A-Z]{{1,3}})(?:\s*/\s*{TWO_TRADES})?\s*[-.]?\s*\d", re.I)
#: the index's discipline codes -> ours
_INDEX_DISC = {"AR": "A", "A": "A", "ME": "M", "M": "M", "MECH": "M", "MECHANICAL": "M",
               "PL": "P", "ST": "S", "SP": "SP", "FA": "FA", "EL": "E", "GN": "G"}
_TITLE_DISC = (
    (re.compile(r"\b(HVAC|MECHANICAL|VENTILATION)\b", re.I), "M"),
    (re.compile(r"\bPLUMBING\b", re.I), "P"),
    (re.compile(r"\b(SPRINKLER|STANDPIPE)\b", re.I), "SP"),
    (re.compile(r"\bFIRE\s+ALARM\b", re.I), "FA"),
    (re.compile(r"\b(FRAMING|STRUCTURAL|FOUNDATION)\b", re.I), "S"),
    (re.compile(r"\bELECTRICAL\b", re.I), "E"),
)

# ── what is no plan of a level ─────────────────────────────────────────────

_NOT_A_PLAN = re.compile(
    r"\b(ELEVATIONS?|SECTIONS?|DETAILS?|SCHEDULES?|DIAGRAMS?|RISERS?|NOTES?|SYMBOLS?|"
    r"LEGENDS?|REFLECTED|CEILINGS?|RCP|LIGHTING|SLEEVES?|KEY\s+PLANS?|ENLARGED|"
    r"UNIT\s+PLANS?|SITE|PLOT|SURVEY|ZONING|LIFE\s+SAFETY|EGRESS|DEMOLITION|DEMO|REMOVALS?|"
    r"FINISH(ES)?|FURNITURE|COVER|INDEX|ENERGY|ADA|ACCESSIBILITY|ISOMETRIC|HEIGHT|"
    r"DEDUCTIONS?|FLOOR\s+AREA|LOT|COVERAGE|GRIDLINES?|RENDERS?|UNDERGROUND)\b", re.I)
#: the tax lot in a title says where the building stands ("BLOCK 1234 LOT 5"): it is no drawing of a lot
_TAX_LOT = re.compile(r"\b(?:TAX\s+)?(?:(?:BLOCK|BLK)\.?\s*[:#]?\s*\d+\W*(?:AND\s+)?)?LOTS?\.?\s*[:#]?\s*\d+\b", re.I)
_PLAN_WORD = re.compile(r"\bPLANS?\b", re.I)


def not_a_plan(title: str) -> Optional["re.Match"]:
    """The word that makes a title no plan of a level (a section, a schedule, lot coverage), else None."""
    return _NOT_A_PLAN.search(_TAX_LOT.sub(" ", title))

# ── levels ─────────────────────────────────────────────────────────────────

_NAMED = (("roof", re.compile(r"\bROOF\b", re.I)),
          ("mezzanine", re.compile(r"\bMEZZ(ANINE)?\b", re.I)),
          ("cellar", re.compile(r"\b(CELLAR|BASEMENT|UNDERGROUND)\b", re.I)),
          ("penthouse", re.compile(r"\bPENTHOUSE\b", re.I)),
          ("bulkhead", re.compile(r"\bBULKHEAD\b", re.I)))
_TYPICAL = re.compile(r"\b(TYP\.?|TYPICAL)\b", re.I)
_UNDERGROUND = re.compile(r"\bUNDERGROUND\b", re.I)
_LISTED_UNDERGROUND = re.compile(r"(?:&|\bAND\b|[,/+])\s*UNDERGROUND\b|\bUNDERGROUND\s*(?:&|\bAND\b|[,/+])\s*\d", re.I)
#: the level below the cellar: a level of its own
_SUBCELLAR = re.compile(r"\bSUB[- ]?(CELLAR|BASEMENT)\b|\b(CELLAR|BASEMENT)\s+LEVEL\s+[2-9]\b"
                        r"|\b[2-9]\s?(ND|RD|TH)\s+(CELLAR|BASEMENT)\b"
                        r"|\bLOWER\s+(CELLAR|BASEMENT)\b|\b(CELLAR|BASEMENT)\s+(LEVEL\s+)?B?[2-9]\b(?!\W*(?:FAMIL|STOR|BED|UNIT|CAR))", re.I)


_ROOF_OF_BULKHEAD = re.compile(r"\bBULK?HEADS?\s+ROOFS?\b", re.I)


def title_levels(title: Optional[str]) -> List[str]:
    """The levels a sheet title names, as sorted strings ("1", "2", ..,
    "subcellar", "cellar", "mezzanine", "penthouse", "roof", "bulkhead"); []
    when it names none, or when which floors it means cannot be told
    (plan_title_floors.floors_read, the ONE reader of the numbers).
    "CELLAR & 1ST FLOOR" is two levels; "FIRST UNDERGROUND FLOOR" is the
    cellar, not floor 1. A low roof or a roof terrace is not the roof."""
    from lib.plan_floor_phrase import spelled
    from lib.plan_title_floors import OTHER_ROOF, floors_read, readable
    said = floors_read(title)
    if said.numbers is None:
        return []
    t = spelled(readable(title, digits=True))
    # pipe under the slab is under a floor, not on it, unless the title lists the floor beside it
    under = _UNDERGROUND.search(t) and not _LISTED_UNDERGROUND.search(t)
    got = set() if under else {str(n) for n in said.numbers}
    if _SUBCELLAR.search(t):
        t = _SUBCELLAR.sub(" ", t)
        got.add("subcellar")
    t = OTHER_ROOF.sub(" ", t)
    # "TOP OF BULKHEAD" is its own level: it is not the bulkhead floor, so the two plans never compete
    from lib.plan_title_floors import OWN_BULKHEADS, TOP_OF_BULKHEAD
    for token, rx in OWN_BULKHEADS:
        if rx.search(t):
            t = rx.sub(" ", t)
            got.add(token.lower())
    if _ROOF_OF_BULKHEAD.search(t):        # "BULKHEAD ROOF PLAN": the bulkhead's own roof, not the building's
        t = _ROOF_OF_BULKHEAD.sub(" ", t)
        got.add("bulkhead_top")
    if TOP_OF_BULKHEAD.search(t):
        t = TOP_OF_BULKHEAD.sub(" ", t)
        got.add("bulkhead_top")
    for key, rx in _NAMED:
        if key not in said.drop and rx.search(t):
            got.add(key)
    nums = sorted((k for k in got if k.isdigit()), key=int)
    return nums + sorted(k for k in got if not k.isdigit())


#: one numbered floor ("3RD") and a run of them ("3RD THRU 6TH FLOOR", "FLOORS 3-6"), in a title whose words are digits (readable)
_ORDINAL = re.compile(r"\b\d{1,2}\s*(?:ST|ND|RD|TH)\b", re.I)
_RANGE = re.compile(r"\b\d{1,2}\s*(?:ST|ND|RD|TH)?\s*(?:FLOORS?|FLRS?\.?|FL\.?|LEVELS?)?\s*(?:TO|THRU|THROUGH|-|–)\s*\d{1,2}\s*(?:ST|ND|RD|TH)?\b", re.I)


def several_plans(title: Optional[str]) -> bool:
    """The title names a plan for each of its floors ("FIRST AND SECOND FLOOR PLANS", "FIRST FLOOR PLAN & SECOND FLOOR
    PLAN"), not one plan that stands for all of them ("3RD, 4TH AND 5TH FLOOR PLAN", "3RD THRU 6TH FLOOR PLANS")."""
    from lib.plan_title_floors import readable
    t = readable(title, digits=True)
    return len(title_levels(title)) > 1 and not _RANGE.search(t) and not _TYPICAL.search(t) \
        and (len(_PLAN_WORD.findall(t)) > 1 or bool(re.search(r"\bPLANS\b", t, re.I)))


#: a title that says its plan is another floor's too, and floors given by bare numbers
_AND_OTHERS = re.compile(r"\b(?:TYP|TYPICAL|SIM|SIMILAR|SAME|ALSO)\b\.?", re.I)
_BARE_RANGE = re.compile(r"(?<![\d/.\-])\d{1,2}\s*(?:-|–|,|&|\bTO\b|\bTHRU\b|\bTHROUGH\b|\bAND\b)\s*\d{1,2}(?![\d/.'\"\-])", re.I)
_BARE_NUMBER = re.compile(r"(?<![\d/.\-])\b\d{1,2}\b(?![\d/.'\"\-])")
_BARE_FLOORS = re.compile(r"\bFLOORS?\s+\d{1,2}\b|" + _BARE_RANGE.pattern, re.I)


def more_floors(title: Optional[str]) -> bool:
    """The title gives its plan to floors that were not read from it ("2ND FLOOR PLAN (TYP. FOR 3-6)", "2ND FLOOR PLAN -
    TYPICAL"): the floors it does name are fewer than the plan is for. "3RD THRU 6TH FLOOR PLAN (TYPICAL)" names them all."""
    from lib.plan_title_floors import floors_read, readable
    t = readable(title, digits=True)
    levels = title_levels(title)
    names, rest = [lv for lv in levels if lv.isdigit()], _ORDINAL.sub(" ", t)
    if floors_read(title).numbers is None:          # (the reader cannot tell its floors, and it speaks of others)
        return bool(_BARE_FLOORS.search(rest) or _AND_OTHERS.search(t))
    if not names:
        return bool(not levels and _TYPICAL.search(t) and re.search(r"\bFLOORS?\b", t, re.I))
    unread = [n for n in _BARE_NUMBER.findall(rest) if str(int(n)) not in names]        # ("FLOORS 3-6 PLAN": all four are read)
    return bool(unread and _BARE_FLOORS.search(rest) or _AND_OTHERS.search(t) and (len(names) < 2 or unread))


# ── one sheet ──────────────────────────────────────────────────────────────

def _prefix(num: str) -> Optional[str]:
    m = _NUM.match(num.strip())
    if not m:
        return None
    letters = m.group(1).upper()
    for pre, disc in _NUMBER_PREFIX:
        if letters == pre:
            return disc
    return None


_TRADE_AND_FLOOR = re.compile(r"\W*(?:(?:MECHANICAL|HVAC|PLUMBING|SPRINKLER|ARCHITECTURAL|STRUCTURAL|FRAMING|PROPOSED|SUB-?|CELLAR|BASEMENT|FL|\d+(?:ST|ND|RD|TH)|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)\b\W*)+$", re.I)


def classify_sheet(page: Dict[str, Any]) -> Dict[str, Any]:
    """{"discipline": "A"|"M"|.. or None, "plan": bool, "levels": [...],
    "typical": bool, "why": str}. `why` names each reading's source, and is
    stored on the row the pass writes for the sheet."""
    from lib.plan_title_floors import readable, without_pointer
    num = str(page.get("sheet_number") or "").strip()
    title = readable(page.get("sheet_title"))
    why: List[str] = []
    d_num = _prefix(num) if num else None
    d_title = next((d for rx, d in _TITLE_DISC if rx.search(title)), None)
    d_idx = _INDEX_DISC.get(str(page.get("discipline") or "").strip().upper())
    if d_num and d_title and d_num != d_title:
        disc = None
        why.append(f"number {num} says {d_num} but the title says {d_title}: no discipline")
    elif d_num:
        disc = d_num
        why.append(f"discipline {d_num} from the number {num}")
    elif d_title:
        disc = d_title
        why.append(f"discipline {d_title} from the title word"
                   + ("" if not num else f" (number {num} has no known prefix)"))
    elif d_idx:
        disc = d_idx
        why.append(f"discipline {d_idx} from the index"
                   + ("" if num else " (no sheet number is printed)"))
    else:
        disc = None
        why.append("no discipline: no number prefix, title word or index discipline")
    levels = title_levels(title)
    word = _PLAN_WORD.search(title)
    bare_level = bool(levels) and re.search(r"\b(FLOORS?|FLRS?|LEVELS?|ROOF|MEZZANINE|PENTHOUSE|BULKHEAD)\b",
                                            title, re.I)
    if levels and not bare_level:        # "MECHANICAL 1ST FL.", "PLUMBING BASEMENT": a trade and a floor and nothing else
        bare_level = _TRADE_AND_FLOOR.match(title)
    from lib.plan_title_floors import TITLE_CUT
    cut = TITLE_CUT in title
    other = not_a_plan(without_pointer(title))
    is_plan = bool(title) and not cut and not other and bool(word or bare_level)
    if cut:
        why.append("part of the title is not read: it is not taken as a plan of any floor")
    elif other:
        why.append(f"not a plan of a level: title word {other.group(0).upper()!r}")
    elif is_plan:
        why.append("plan: title says PLAN" if word else "plan: bare level title")
    else:
        why.append("not a plan: the title names no plan or level" if title else "no title printed")
    if is_plan:
        why.append(f"levels {levels or 'none'} from the title {title!r}")
    return {"discipline": disc, "plan": is_plan, "levels": levels,
            "typical": bool(_TYPICAL.search(title)), "why": "; ".join(why)}


def pairing_discipline(info: Dict[str, Any]) -> Optional[str]:
    """What pair_generic takes a classified sheet as: "A", "M", "?" (a plan
    whose discipline cannot be read), or None (not taken)."""
    if not info["plan"] or info["discipline"] not in ("A", "M", None):
        return None
    return info["discipline"] or "?"


def plan_label(page: Dict[str, Any], taken: Dict[str, int]) -> str:
    """The sheet's own number when it is the only plan printing it, else the
    number with its page ("A-300.00 (p10)"), else the file and page."""
    num = str(page.get("sheet_number") or "").strip()
    pn = page.get("page_number")
    if num and taken.get(num, 0) <= 1:
        return num
    if num:
        return f"{num} (p{pn})"
    return f"{page.get('file_name') or 'unnumbered'} p{pn}"


def _with(p: Dict[str, Any], label: str, info: Dict[str, Any], level: Optional[str] = None,
          bbox=None) -> Dict[str, Any]:
    q = dict(p)
    q["printed_sheet_number"] = p.get("sheet_number")
    q["sheet_number"] = label
    q["sheet_reading"] = {"discipline": info["discipline"], "levels": info["levels"],
                          "level": level, "typical": info["typical"], "why": info["why"],
                          **({"serves": list(info["serves"])} if info.get("serves") else {})}
    if bbox is not None:
        q["viewport_bbox"] = [float(v) for v in bbox]
    return q


#: the levels one roof sheet may draw together
_ROOFTOP = frozenset({"roof", "bulkhead", "elevator_bulkhead", "stair_bulkhead"})


def roof_and_bulkhead(levels: Sequence[str]) -> bool:
    """"ROOF AND BULKHEAD PLAN": the roof and what stands on it."""
    return len(levels) > 1 and "roof" in levels and set(levels) <= _ROOFTOP


def floor_claims(arch: Sequence[Tuple[Dict[str, Any], Dict[str, Any]]], taken: Dict[str, int]) -> Dict[int, str]:
    """ONE FLOOR, ONE PLAN, for every pairing path: {index in `arch`: why that sheet is not read as its floor's plan}. `arch`:
    (page, classify_sheet reading) of the architectural plans. A sheet that is not the floor's own plan claims nothing; two own
    plans that name one level are both refused, each naming the other: none is picked, a person says which.
    "ROOF AND BULKHEAD PLAN" stands for each level it names that no other plan is titled for alone; what is left of it is
    set in its reading as "serves"."""
    from lib import plan_sheet_kind as K
    why: Dict[int, str] = {}
    claim: Dict[str, List[int]] = {}
    variants: List[Tuple[int, str]] = []
    both: List[int] = []
    for k, (p, i) in enumerate(arch):
        other = K.not_the_floor_plan_why(plan_label(p, taken), p.get("sheet_title"))
        if other:
            if K.never_the_floor_plan(p.get("sheet_title")):
                why[k] = other
            else:
                variants.append((k, other))
            continue
        if roof_and_bulkhead(i["levels"]):
            both.append(k)
            continue
        for lv in i["levels"]:
            claim.setdefault(lv, []).append(k)
    alone = {lv: list(ks) for lv, ks in claim.items()}
    for k in both:
        i = arch[k][1]
        left = [lv for lv in i["levels"] if lv not in alone]
        if not left:
            own = sorted({f"{arch[j][0].get('sheet_number') or 'unnumbered'} p{arch[j][0].get('page_number')}"
                          for lv in i["levels"] for j in alone[lv]})
            why[k] = f"{plan_label(arch[k][0], taken)}: the roof and the bulkhead each have a plan of their own ({', '.join(own)})"
            continue
        if len(left) < len(i["levels"]):
            i["serves"] = left
        for lv in left:
            claim.setdefault(lv, []).append(k)
    # A SHEET WORDED ANOTHER WAY claims a floor only when no plainly titled plan does; two of them claim it against
    # each other below, and neither is chosen
    plain = set(claim)
    for k, other in variants:
        if plain & set(arch[k][1]["levels"]):
            why[k] = other
        else:
            for lv in arch[k][1]["levels"]:
                claim.setdefault(lv, []).append(k)

    def said(j):
        return f"{arch[j][0].get('sheet_number') or 'unnumbered'} p{arch[j][0].get('page_number')}"

    for k, (p, i) in enumerate(arch):
        if k in why:
            continue
        clash = sorted({lv for lv in i.get("serves") or i["levels"] if len(claim[lv]) > 1})
        if clash:
            others = sorted({said(j) for lv in clash for j in claim[lv] if j != k})
            why[k] = (f"{plan_label(p, taken)}: level {', '.join(clash)} is claimed by more than one architectural plan "
                      f"({said(k)} and {', '.join(others)}): which one is the floor plan? None is picked [{i['why']}]")
    return why


# ── generic pairing ────────────────────────────────────────────────────────

_DISC_WORD = {"A": "an architectural", "M": "a mechanical", "S": "a structural", "P": "a plumbing", "E": "an electrical",
              "FA": "a fire alarm", "SP": "a sprinkler", "G": "a general", "L": "a landscape", "C": "a civil", "Z": "a zoning"}


def _no_partner_by_number(label: str, pages: Sequence[dict]) -> str:
    """Why a mechanical plan read by its title has no architectural partner by its number, as it is."""
    m = re.match(r"M-(1\d\d)\.\d+$", label.upper())
    if not m:
        return (f"{label} is numbered outside the M-1xx.yy plan series, so it is read by its "
                "printed floor title and has no architectural partner by number")
    same = [p for p in pages if re.match(rf"A-{m.group(1)}\.\d+$", str(p.get("sheet_number") or "").strip().upper())]
    no_plan = [p for p in same if not classify_sheet(p)["plan"]]
    if len(same) == 1 and no_plan:
        return (f"{label} has no architectural partner: {same[0]['sheet_number']} carries its number and is no plan of a floor "
                f"(its title is {same[0].get('sheet_title')!r}), so {label} is read by its printed floor title")
    return (f"the numbers of this set do not say which plans go together, so {label} is read by its printed floor title "
            "and no architectural plan of its floor was found for it")


def pair_generic(pages: Iterable[Dict[str, Any]], role_a: str = ROLE_ARCHITECTURAL,
                 role_m: str = ROLE_MECHANICAL, partner_by_floor: bool = False) -> Dict[str, Any]:
    """The pairing's answer for a set not numbered A-1xx.yy:
    {"pairs": [], "refused": [(page, reason, role)], "unpaired_mech": [],
     "arch_only": [page ...], "multi_level": [page ...], "readings": [...]}.

    EQUIPMENT IS NOT PLACED HERE. A mechanical plan of such a set that names
    a floor in its title is returned in `unpaired_mech`: its tag symbols are
    counted at building scope (count confirmed, placement not proven), the
    way M-106.00 is. Placing a symbol in an apartment needs a proven scale and
    registration, which this pairing never assumes. A mechanical plan whose
    title names no floor is refused by name. What this also answers is which
    ARCHITECTURAL plans can be read alone, and for which level.

    `multi_level` are architectural plans naming more than one level: the
    pass reads their viewports (separate_viewports) and refuses the sheet by
    name when they cannot be told apart."""
    from lib.plan_sheet_kind import part_why
    from lib.plan_title_floors import floor_reason
    pages = list(pages)
    infos = [(p, classify_sheet(p)) for p in pages]
    arch = [(p, i) for p, i in infos if pairing_discipline(i) == "A"]
    mech = [(p, i) for p, i in infos if pairing_discipline(i) == "M"]
    unknown = [(p, i) for p, i in infos if pairing_discipline(i) == "?"]
    taken: Dict[str, int] = {}
    for p, _i in arch:
        n = str(p.get("sheet_number") or "").strip()
        taken[n] = taken.get(n, 0) + 1
    refused: List[Tuple[dict, str, str]] = []
    arch_only: List[dict] = []
    multi: List[dict] = []
    # one level, one architectural plan
    claimed = floor_claims(arch, taken)
    for k, (p, i) in enumerate(arch):
        label = plan_label(p, taken)
        if not i["levels"]:
            why = floor_reason(p.get("sheet_title"))
            refused.append((_with(p, label, i),
                            (f"{label} ({p.get('sheet_title')}): {why}" if why else
                             f"{label} ({p.get('sheet_title')}) is an architectural plan whose title "
                             "names no level: it cannot be told from another floor") + f" [{i['why']}]",
                            role_a))
            continue
        if k in claimed:
            refused.append((_with(p, label, i), claimed[k], role_a))
            continue
        q = _with(p, label, i, level=i["levels"][0] if len(i["levels"]) == 1 else None)
        (multi if len(i["levels"]) > 1 else arch_only).append(q)
    unpaired: List[dict] = []
    for p, i in mech:
        label = str(p.get("sheet_number") or "").strip() or f"{p.get('file_name')} p{p.get('page_number')}"
        if not i["levels"]:
            # No floor named: nothing says which floor its symbols are on, or
            # that they are on one - refused by name, as before.
            why = floor_reason(p.get("sheet_title"))
            refused.append((p, (f"{label} ({p.get('sheet_title')}): {why} " if why else
                                f"{label} ({p.get('sheet_title') or 'untitled'}) looks like a mechanical plan "
                                "but its title names no floor: it cannot be told from another floor ")
                            + f"[{i['why']}]", role_m))
            continue
        # A MECHANICAL PLAN OF A SET NUMBERED ANOTHER WAY IS PAIRED BY ITS
        # PRINTED FLOOR TITLE (Baily M-300.00 .. M-305.00, "MECHANICAL 1ST
        # FLOOR"; the set's own drawing list names them as its floor plans).
        # It has no architectural partner by number, so it is counted at
        # BUILDING scope exactly as M-106.00 is: its tag symbols are located
        # and named on the sheet, the count is confirmed, and placement is
        # NOT proven - placing a symbol in an apartment needs this sheet's
        # verified scale and a proven registration, neither of which is
        # assumed here (the old reason assumed 1/4" = 1'-0", and counting a
        # tag needs no scale at all). Every proof gate downstream is unchanged.
        part = part_why(p)
        if part:
            refused.append((p, f"{label} ({p.get('sheet_title')}): {part}", role_m))
            continue
        q = _with(p, label, i, level=i["levels"][0] if len(i["levels"]) == 1 else None)
        q["generic_numbering"] = True
        q["sheet_scope_why"] = (_no_partner_by_number(label, pages) + "; placing its "
                                "symbols in an apartment needs this sheet's verified scale and a proven "
                                "registration, which are not assumed")
        unpaired.append(q)
    for p, i in unknown:
        label = str(p.get("sheet_number") or "").strip() or f"{p.get('file_name')} p{p.get('page_number')}"
        two = re.search(r"number \S+ says (\w+) but the title says (\w+)", i["why"])
        said = (f"is titled as {_DISC_WORD.get(two.group(2), 'another trade')} plan under {_DISC_WORD.get(two.group(1), 'another')} "
                "sheet's number: no step reads it" if two else "is titled as a plan but its discipline cannot be read")
        refused.append((p, f"{label} ({p.get('sheet_title')}) {said} [{i['why']}]", role_m))
    pairs: List[tuple] = []
    if partner_by_floor:
        # ONE floor, ONE plan of each: placement is still proven sheet by sheet
        # (scale and registration) by the takeoff, or refused there.
        def level(q):
            return (q.get("sheet_reading") or {}).get("level")
        for a in list(arch_only):
            mine = [m for m in unpaired if level(a) and level(m) == level(a)]
            if len(mine) == 1:
                pairs.append((a, mine[0]))
                arch_only.remove(a)
                unpaired.remove(mine[0])
    return {"pairs": pairs, "refused": refused, "unpaired_mech": unpaired, "arch_only": arch_only,
            "multi_level": multi}


# ── one sheet, several floors ──────────────────────────────────────────────

def separate_viewports(info: Dict[str, Any], sheet_viewports: Sequence[Any],
                       page_w: float, page_h: float) -> Tuple[Optional[List[Dict[str, Any]]], str]:
    """([{"level", "bbox", "title"}], "") when each level the sheet's title
    names has ONE drawing of its own, or (None, why not).

    PROOF REQUIRED: every drawing the sheet has is titled by its own title
    bar (plan_scale viewports with a title), each title names exactly one
    level, no level is named twice, the titles name exactly the levels of the
    sheet title, no drawing covers the whole sheet, and the drawings do not
    overlap. A TYPICAL sheet (one drawing standing for several floors) is
    never separated: its figures are per typical floor, not per floor."""
    levels = info["levels"]
    rooftop = roof_and_bulkhead(levels)
    if info.get("typical"):
        return None, ("one drawing stands for several floors (TYP.): a count read from it is "
                      "per typical floor, and nothing proves the floors are alike")
    titled = [v for v in sheet_viewports if (getattr(v, "title", "") or "").strip()
              and getattr(v, "note", None) is not None]
    if len(titled) < 2:
        return None, f"the sheet names {len(levels)} levels but {len(titled)} titled drawing(s) were found"
    got: Dict[str, Any] = {}
    for v in titled:
        lv = title_levels(v.title)
        if len(lv) != 1:
            return None, f"the drawing titled {v.title!r} names {len(lv)} levels, not one"
        if lv[0] in got:
            return None, f"two drawings are titled for level {lv[0]}"
        if str(getattr(v, "refusal", None) or "").startswith("no drawing found"):
            return None, f"no drawing was found for the title {v.title!r}"      # (each floor would be read as the whole sheet)
        got[lv[0]] = v
    # a stair's or an elevator's bulkhead is the bulkhead a roof sheet's title speaks of
    named = {"bulkhead" if rooftop and "bulkhead" in lv else lv for lv in got}
    if named != {"bulkhead" if rooftop and "bulkhead" in lv else lv for lv in levels}:
        return None, (f"the drawings are titled for levels {sorted(got)}, the sheet's title names "
                      f"{sorted(levels)}")
    boxes = [tuple(v.drawing_bbox) for v in got.values()]
    for b in boxes:
        if (b[2] - b[0]) >= 0.9 * page_w and (b[3] - b[1]) >= 0.9 * page_h:
            return None, "a drawing covers the whole sheet: the floors are not separate bodies of ink"
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) - max(a[1], b[1]) > 1:
                return None, "two drawings overlap: the floors cannot be told apart"
    return ([{"level": lv, "bbox": tuple(v.drawing_bbox), "title": v.title}
             for lv, v in sorted(got.items(), key=lambda kv: (not kv[0].isdigit(), kv[0]))], "")


def one_roof_drawing(info: Dict[str, Any], sheet_viewports: Sequence[Any]) -> Tuple[Optional[str], str]:
    """("roof", "") when a sheet titled for the roof and the bulkhead has ONE plan drawing: it is read once, on the roof, and
    serves both. (None, why not) otherwise: two drawings go by their captions (separate_viewports), a sheet whose drawings
    have none is refused, and so is one whose roof has a plan of its own (its roof would be counted twice)."""
    if not roof_and_bulkhead(info.get("levels") or []):
        return None, "the sheet's title does not name the roof and the bulkhead"
    if info.get("serves"):
        return None, (f"the {' and the '.join(lv.replace('_', ' ') for lv in info['levels'] if lv not in info['serves'])} has a plan of its own, "
                      "and no captions on this sheet tell its drawings apart")
    plans = [v for v in sheet_viewports if getattr(v, "note", None) is not None and not _NOT_A_PLAN.search(getattr(v, "title", "") or "")]
    if len(plans) != 1:
        return None, ("no drawing on it has a caption, so which one is the roof and which the bulkhead is not known" if not plans else
                      f"it has {len(plans)} plan drawings, and their captions do not say which is the roof and which the bulkhead")
    said = title_levels(plans[0].title)
    if not set(said) <= _ROOFTOP:
        return None, f"its one drawing is titled {plans[0].title!r}"
    return "roof", ""


#: a caption that speaks of the floor and draws no plan of it
_NO_PLAN_DRAWN = re.compile(r"\b(?:ELEVATIONS?|SECTIONS?|DETAILS?|SCHEDULES?|DIAGRAMS?|RISERS?|NOTES?|LEGENDS?|SYMBOLS?|ISOMETRIC|AXONOMETRIC)\b", re.I)
_A_DRAWN_PLAN = re.compile(r"\b(?:PLANS?|LAYOUTS?|RCP|FLOORS?|FLRS?)\b", re.I)
#: the floors of a title, and the words beside them. THE LIST IS CLOSED: a title with any other word in it is not understood, and nothing is left
#: out on the word of a title that is not understood ("1ST FLOOR PLAN - EAST", "1ST FLOOR ANNEX PLAN": each may be another part of the building)
_FL = r"(?:FLOORS?|FLRS?|FL|LEVELS?|STOR(?:E?YS?|IES))\b\.?"
_N = r"\d{1,2}(?:ST|ND|RD|TH)?\b\.?"
_A_NAMED_FLOOR = r"(?:SUB[- ]?CELLAR|SUB[- ]?BASEMENT|CELLAR|BASEMENT|GROUND|ROOF|BULKHEADS?|PENTHOUSE|MEZZANINE)\b"
_A_FLOOR = rf"(?:{_FL}\s*{_N}|{_N}(?:\s*{_FL})?|{_A_NAMED_FLOOR}(?:\s*{_FL})?)"
_FLOORS_SAID = re.compile(rf"(?<![\w.]){_A_FLOOR}(?:\s*(?:[-\u2013\u2014,&/]|AND\b|TO\b|THRU\b|THROUGH\b)\s*{_A_FLOOR})*")
_SAYS_FLOOR = re.compile(rf"{_FL}|\d(?:ST|ND|RD|TH)\b|{_A_NAMED_FLOOR}")
_OTHER = (r"(?:(?:REFLECTED\s+)?CEILINGS?|RCP|(?:FLOOR\s+)?FINISH(?:ES)?|FURNITURE|DEMO(?:LITION)?|REMOVALS?|EXISTING(?:\s+CONDITIONS?)?|LIGHTING|POWER|"
          r"DIMENSIONS?|EGRESS|LIFE\s+SAFETY)\b")
_OTHER_WORK = re.compile(rf"\b{_OTHER}(?:\s*(?:&|/|,|AND\b)?\s*{_OTHER})*")
_BEFORE = re.compile(r"\b(?:EXISTING|DEMO|DEMOLITION|REMOVALS?)\b")
#: the same floor again, in words that do not say which of the two is its plan
_A_SECOND_TIME = re.compile(r"\b(?:OPTION|ALTERNATE|ALT|SCHEME)\b\.?\s*(?:NO\.?|#)?\s*(?:[A-Z]|\d)?\b|\b(?:PARKING|GARAGE|ENLARGED)\b")


def title_work(title: Any) -> str:
    """What a drawing with this caption is of its floor: "own", the floor's plan ("PROPOSED 3RD FLOOR PLAN"); "other", a plan of other work on the
    same floor ("3RD FLOOR REFLECTED CEILING PLAN", "EXISTING 3RD FLOOR PLAN"); "" when one word of it is not understood, names a part of the
    building, or says both."""
    from lib.plan_floor_phrase import spelled
    from lib.plan_title_floors import readable
    t = re.sub(r"\bR\.?\s?C\.?\s?P\b\.?", "RCP", str(spelled(readable(str(title or ""), digits=True)) or "").upper())
    t = _FLOORS_SAID.sub(lambda m: " " if _SAYS_FLOOR.search(m.group(0)) else m.group(0), t)
    other = _OTHER_WORK.search(t)
    rest = re.findall(r"[^\s().,:;\u2013\u2014-]+", _OTHER_WORK.sub(" ", t, count=1))
    if set(rest) - {"PLAN", "PLANS", "LAYOUT", "FLOOR", "FLOORS", "PROPOSED", "NEW", "CONSTRUCTION", "ARCHITECTURAL", "TYPICAL", "TYP"} or sum(w in ("PLAN", "PLANS", "LAYOUT") for w in rest) > 1:
        return ""
    if not other:
        return "own"
    return "" if "CONSTRUCTION" in rest or _BEFORE.search(other.group(0)) and {"PROPOSED", "NEW"} & set(rest) else "other"


def drawn_again(levels: Sequence[str], sheet_viewports: Sequence[Any], page: Any, captions: Sequence[str] = ()) -> Tuple[List[Any], str, List[str], bool]:
    """(the drawings that show a floor of this sheet a second time, "", its floors, False) - the reflected ceiling plan beside the floor plan, the
    existing beside the proposed - or ([], why, floors, parts) when two drawings are of one floor and which one is its plan, or where the one ends
    and the other begins, is not known. `parts`: they may be two parts of it ("EAST" and "WEST", a word nobody knows), which is not proven.
    `captions`: every caption with a scale on the sheet, whether or not its drawing was told apart.

    A DRAWING IS LEFT OUT ONLY WHEN EVERY WORD OF BOTH TITLES IS UNDERSTOOD (title_work): one is the floor's own plan, the other is of other work
    on the same floor; AND ONLY WHEN IT LIES ON THAT PLAN (lib.plan_one_over_the_other): the titles can be known and the drawings be of two halves.
    A door drawn in both is one door, and so is a wall. Else both stay and nothing counted on them is settled: a part of the building left out
    without a word is worse than one that is held. `levels`: the floors the sheet is titled for. A caption that names no floor
    is this sheet's floor when it has one. The roof, and the roof with its bulkhead, are two places: nothing is drawn twice."""
    from lib.plan_floor_phrase import spelled
    from lib.plan_one_over_the_other import lies_on
    page_w, page_h = page.width, page.height

    def plan_of(title: str) -> frozenset:
        """the floors of which a drawing with this caption is a plan"""
        if not title or _NO_PLAN_DRAWN.search(title) or not _A_DRAWN_PLAN.search(title):
            return frozenset()
        of = frozenset(title_levels(title))
        if not of and len(levels) == 1 and (title_work(title) or re.search(r"\b(?:CEILINGS?|RCP|FINISH(?:ES)?|FURNITURE|DEMOLITION|DEMO)\b", title, re.I)):
            of = frozenset(levels)
        if not of and not title_work(title):        # ("3RD FLOOR PLAN 2": which floors it shows is not read, and this sheet's floor is named in it)
            of = frozenset(re.findall(r"\b(\d{1,2})(?:ST|ND|RD|TH)\b", str(spelled(title)).upper())) & frozenset(levels)
        return of

    def one_place(a: str, b: str) -> List[str]:
        """the floors that both captions show"""
        of, of_b = plan_of(a), plan_of(b)
        both = of & of_b
        return sorted(both) if both and (of == of_b or any(x.isdigit() for x in both)) else []        # (the roof, and the roof with its bulkhead: two places)

    parts = lambda *titles: not all(title_work(_A_SECOND_TIME.sub(" ", t.upper())) for t in titles)      # noqa: E731
    drawn = [(v, v.title.strip()) for v in sheet_viewports if getattr(v, "note", None) is not None and plan_of((getattr(v, "title", "") or "").strip())]
    again: List[Any] = []
    floors: List[str] = []
    for v, title in drawn:
        if title_work(title) == "own":
            for w, other in drawn:
                if title_work(other) == "other" and one_place(title, other) and plan_of(other) <= plan_of(title) and not any(w is x for x in again):
                    again.append(w)
                    floors += [f for f in one_place(title, other) if f not in floors]
    left = [(v, t) for v, t in drawn if not any(v is x for x in again)]
    for i, (v, title) in enumerate(left):
        for w, other in left[i + 1:]:
            both = one_place(title, other)
            if both:
                return [], (f"the drawings titled {title!r} and {other!r} are both of {'this floor' if len(both) == 1 else 'these floors'}, and it is not "
                            "said that the one shows the other again: what is in both would be counted twice"), both, parts(title, other)
    for v in [*again, *([v for v, _t in left] if again else ())]:
        b = v.drawing_bbox
        if str(getattr(v, "refusal", None) or "").startswith("no drawing found") or (b[2] - b[0]) >= 0.9 * page_w and (b[3] - b[1]) >= 0.9 * page_h:
            return [], f"the floor is drawn twice on it, and the drawing titled {v.title!r} is not told apart from the rest of the sheet", floors, False
    for v in again:
        for w, _t in left:
            a, b = v.drawing_bbox, w.drawing_bbox
            if min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) - max(a[1], b[1]) > 1:
                return [], f"the floor is drawn twice on it, and the drawings titled {w.title!r} and {v.title!r} are not told apart", floors, False
    # two captions in ONE drawing as it was read: where the one ends and the other begins is not known
    own = [str(t).strip() for t in captions if plan_of(str(t).strip()) and not any(str(t).strip() == d for _v, d in drawn)]
    for i, a in enumerate(own):
        for b in [*own[i + 1:], *(t for _v, t in drawn if a not in map(str.strip, t.split(" / ")))]:          # (a drawing with both captions has both in its title)
            both = one_place(a, b)
            if both:
                return [], f"{a!r} and {b!r} are both of one floor and their drawings are not told apart: what is in both would be counted twice", both, parts(a, b)
    for w in again:
        plans = [v for v, t in left if title_work(t) == "own" and one_place(t, w.title.strip())]
        if not any(lies_on(page, v, w) for v in plans):
            return [], f"it is not shown that the drawing titled {w.title!r} is of the same part of the floor as its plan", floors, True
    return again, "", floors, False


def typical_label(levels: Sequence[str]) -> str:
    """The words every figure read from a typical-floor sheet carries."""
    return "typical floor - drawn once, counted for floors " + ", ".join(str(l) for l in levels)


def typical_floors(info: Dict[str, Any], sheet_viewports: Sequence[Any]) -> Tuple[Optional[List[str]], str]:
    """(the floors, "") when the sheet is ONE drawing that its own title names
    for several numbered floors, or (None, why not).

    OPERATOR RULING 2026-12-17 ("count once per floor"): when one drawing is
    titled for floors 5, 6 and 7 it is read once and counted for each floor
    it names. PROOF REQUIRED: the sheet's title names two or more numbered
    floors; the sheet has exactly one titled drawing (plan_scale viewport with
    a scale note); and that drawing's OWN title names exactly the floors the
    sheet's title does. Never inferred from similarity: a sheet with two or
    more titled drawings goes to separate_viewports (a drawing per floor), and
    a sheet whose drawing's title names other floors, or none, is refused."""
    levels = list(info.get("levels") or [])
    if len(levels) < 2 or not all(str(l).isdigit() for l in levels):
        return None, "the sheet's title does not name two or more numbered floors"
    titled = [v for v in sheet_viewports if (getattr(v, "title", "") or "").strip()
              and getattr(v, "note", None) is not None]
    if len(titled) != 1:
        return None, f"the sheet names {len(levels)} levels but {len(titled)} titled drawing(s) were found"
    got = title_levels(titled[0].title)
    if sorted(got) != sorted(levels):
        return None, (f"the drawing's own title {titled[0].title!r} names levels {got}, "
                      f"the sheet's title names {levels}")
    if several_plans(titled[0].title):
        return None, (f"the title {titled[0].title!r} names a plan for each floor, not one plan for all of them: which "
                      "drawing is which floor's is not shown")
    return levels, ""


#: another drawing at least this much of the plan's width and height could be a plan of another floor (a key plan, a legend and a
#: detail are much smaller; the floors of one building are about one size)
_PLAN_SIZE = 0.5
#: a caption that is only a floor's name: "4TH FLOOR", "PROPOSED 5TH FLOOR PLAN"
_FLOOR_CAPTION = re.compile(r"(?:PROPOSED\s+)?(?:(?:\d{1,2}\s*(?:ST|ND|RD|TH)|[A-Z]+)\s+(?:FLOORS?|FLRS?\.?|FL\.?|LEVEL)|(?:FLOOR|LEVEL)\s+\d{1,2})(?:\s+PLAN)?", re.I)


def one_uncaptioned_plan(info: Dict[str, Any], sheet_title: Optional[str], sheet_viewports: Sequence[Any], lines: Sequence[Dict[str, Any]] = (),
                         twin: bool = False) -> Tuple[Optional[List[str]], str]:
    """(the floors, "") when no drawing on the sheet has a caption and the sheet is ONE plan for the numbered floors its own title names
    ("4TH-6TH FLOOR PLAN"), or (None, why not). A title block is often all the title a plan has (2026-12-26). PROOF REQUIRED:
      the title names one plan for all its floors (several_plans is false)
      one drawing on the sheet is plan-sized; every other is less than half its width or height
      that drawing is measured: three of its own dimensions back the one scale the sheet prints - or, for a mechanical plan, which prints
      few dimensions, the architect's plan of the same floors was proven to be one drawing (`twin`)
      no two captions on it name two of the floors in two places (`lines`: plan_scale.text_lines): two plans drawn into each other"""
    levels = [str(x) for x in info.get("levels") or []]
    if len(levels) < 2 or not all(x.isdigit() for x in levels):
        return None, "the sheet's title does not name two or more numbered floors"
    if several_plans(sheet_title) or more_floors(sheet_title):
        return None, f"the title {sheet_title!r} does not name one plan for exactly these floors"
    if any((getattr(v, "title", "") or "").strip() for v in sheet_viewports):
        return None, "a drawing on it has a caption"
    size = lambda v: (v.drawing_bbox[2] - v.drawing_bbox[0], v.drawing_bbox[3] - v.drawing_bbox[1])                # noqa: E731
    by = sorted(sheet_viewports, key=lambda v: -size(v)[0] * size(v)[1])
    if not by:
        return None, "no drawing was found on it"
    plan, (w, h) = by[0], size(by[0])
    like = [v for v in by[1:] if size(v)[0] >= _PLAN_SIZE * w and size(v)[1] >= _PLAN_SIZE * h]
    if like:
        return None, f"it has {len(like) + 1} drawings of about one size and none has a caption: which is which floor's is not shown"
    if not twin and not (getattr(plan, "verified", False) and getattr(plan, "scale_from", "") in ("title block", "dimensions")):
        return None, "its drawing has no caption, and its own dimensions do not prove its scale"
    x0, y0, x1, y1 = plan.drawing_bbox
    said = []
    for ln in lines:
        b = ln["bbox"]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if x0 <= cx <= x1 and y0 <= cy <= y1 and _FLOOR_CAPTION.fullmatch(str(ln["text"]).strip()):
            got = title_levels(ln["text"])
            if len(got) == 1 and got[0] in levels:
                said.append((got[0], cx, cy))
    for i, (a, ax, ay) in enumerate(said):
        for b_, bx, by_ in said[i + 1:]:
            if a != b_ and (abs(ax - bx) >= 0.3 * w or abs(ay - by_) >= 0.3 * h):
                return None, f"floors {a} and {b_} are named in two places on it: they may be two plans"
    return levels, ""


#: what stands within this far of a floor's drawing is that floor's
BESIDE_PT = 36.0


class MaskedPage:
    """A page with the OTHER viewports' ink and words removed, so a step
    reads one floor of a multi-floor sheet. Coordinates are the page's own:
    a row's boxes still point at the right place on the sheet. Everything
    outside every viewport (title block, legend, notes) is kept."""

    def __init__(self, page, keep_bbox, other_bboxes):
        self._pg, self._others = page, [tuple(b) for b in other_bboxes]
        self.keep_bbox = tuple(keep_bbox)
        self.width, self.height, self.rotation = page.width, page.height, page.rotation
        self.path, self.page_number = page.path, page.page_number
        self._box = getattr(page, "_box", None)

    def _inside_other(self, x: float, y: float) -> bool:
        """In another floor's drawing, or just outside it (a tag in front of its outer wall) and nearer to it than to this one."""
        far = lambda b: max(b[0] - x, 0.0, x - b[2]) + max(b[1] - y, 0.0, y - b[3])      # noqa: E731
        at = min(map(far, self._others), default=None)
        return at is not None and (at == 0 or at <= BESIDE_PT and at < far(self.keep_bbox))

    def beyond(self, x: float, y: float) -> bool:
        """Outside every floor's drawing: read with each floor of the sheet, and which of them it is on is not shown."""
        b = self.keep_bbox
        return max(b[0] - x, 0.0, x - b[2]) + max(b[1] - y, 0.0, y - b[3]) > BESIDE_PT

    @property
    def drawings(self):
        if not hasattr(self, "_d"):
            self._d = [d for d in self._pg.drawings
                       if not self._inside_other((d["rect"][0] + d["rect"][2]) / 2,
                                                 (d["rect"][1] + d["rect"][3]) / 2)]
        return self._d

    @property
    def directed_word_boxes(self):
        if not hasattr(self, "_b"):
            self._b = [w for w in self._pg.directed_word_boxes
                       if not self._inside_other((w[1] + w[3]) / 2, (w[2] + w[4]) / 2)]
        return self._b

    @property
    def frame_shift(self):
        return self._pg.frame_shift

    @property
    def frame_refusal(self):
        return self._pg.frame_refusal

    @property
    def directed_words(self):
        return [(t, (x0 + x1) / 2, (top + bot) / 2, d)
                for t, x0, top, x1, bot, d in self.directed_word_boxes]

    @property
    def words(self):
        return [(t, x, y) for t, x, y, _d in self.directed_words]

    def render(self, clip, dpi):
        return self._pg.render(clip, dpi)

    def close(self):
        self._pg.close()
