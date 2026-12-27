"""THE LEDGER OF SHEETS: every current page ends in exactly one of three groups.

    used    a step reads it, and the entry says for what
    aside   set aside, with the true reason (a schedule, a detail sheet, a duplicate ...)
    named   not read, or not used: whatever is left over, named with what stands in the way

A new way for a title to fail needs no new case: a page nothing claims lands in `named`. Pure: rows in, entries out.

"AT LEAST" MEANS SOMETHING OF THIS KIND MAY REALLY BE MISSING, and nothing else:
    by kind    a sheet touches only the totals its trade could hold; a sheet of unknown trade, every one
    by floor   only where the building could have a floor of that kind without a plan: a floor the used plans or the
               section prove exists that this trade has no used plan for, or when no floor is known at all; and a named
               sheet whose own title says it is a floor under a name no number can be put to (GROUND FLOOR, LEVEL 3)
    by set     the totals are given per drawing set, so each set is judged by its own plans: another set's plan of a
               floor is not counted here
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

USED, ASIDE, NAMED = "used", "aside", "named"

#: the trades a quantity is taken from, or a plan is compared for
_QUANTITY_TRADES = {"A", "M", "S", "P"}
_TRADE = {"A": "architectural", "M": "mechanical", "S": "structural", "P": "plumbing", "E": "electrical",
          "FA": "fire alarm", "SP": "sprinkler", "G": "general", "Z": "zoning", "L": "landscape", "C": "civil"}

#: a sheet that is a document, not a plan of a floor. Over a title that ALSO names a floor's PLAN, these do not set it
#: aside: it may be that floor's plan, so it is named.
_DOCUMENT = ((r"\bSCHEDULES?\b", "a schedule sheet"), (r"\bDETAILS?\b", "a detail sheet"),
             (r"\bSECTIONS?\b", "a section sheet"), (r"\bELEVATIONS?\b", "an elevation sheet"),
             (r"\b(NOTES?|LEGENDS?|SYMBOLS?|ABBREVIATIONS?)\b", "a notes or legend sheet"),
             (r"\b(DIAGRAMS?|RISERS?)\b", "a diagram"), (r"\bTYPES\b", "a types sheet"), (r"\bTABLES?\b", "a table"),
             (r"\b(SPECIFICATIONS?|CALCULATIONS?)\b", "a text sheet"),
             (r"\b(COVER|INDEX|DRAWING\s+LIST|TITLE\s+SHEET)\b", "a cover or index sheet"))
#: a plan made for something else: never a floor's plan, whatever floor it names
_PURPOSE = ((r"\b(DEMOLITION|DEMO|REMOVALS?)\b", "a demolition plan"),
            (r"\b(REFLECTED|RCP)\b|\bCEILINGS?\b(?!\s+(?:FRAMING|JOISTS?|BEAMS?|SLABS?|STRUCTUR))", "a ceiling plan"),
            (r"\bFURNITURE\b", "a furniture plan"), (r"\bFINISH(ES)?\b", "a finish plan"),
            (r"\b(POWER|LIGHTING)\b", "a power or lighting plan"),
            (r"\b(KEY\s+PLANS?|ENLARGED|UNIT\s+PLANS?)\b", "a key or enlarged plan"),
            (r"\b(SITE|PLOT|SURVEY|ZONING)\b", "a site or zoning sheet"), (r"\bENERGY\b", "an energy sheet"),
            (r"\b(ADA|ACCESSIBILITY|EGRESS|LIFE\s+SAFETY|OCCUPANCY|FIRE\s+SEPARATION|SMOKE)\b",
             "a life-safety or accessibility plan"),
            (r"\b(ISOMETRIC|RENDERS?|RENDERINGS?)\b", "an isometric or rendering"),
            (r"\b(KITCHEN|BATHROOM)S?\b", "an enlarged room plan"), (r"\bSLEEVES?\b", "a sleeve drawing"),
            (r"\bGRIDLINES?\b", "a gridline sheet"), (r"\b(MAP\s+OF|FLOOD\s+INSURANCE)\b", "a survey or map"),
            (r"\bFIRE\s+SAFETY\b", "a fire safety plan"))


#: a trade's plan of the whole floor with what else is marked on it: "2ND FLOOR PLUMBING PLAN - ADA", "SANITARY PLAN WITH FURNITURE LAYOUT"
_MARKED_ON_A_TRADES_PLAN = re.compile(
    r"(\b(?:PLUMBING|SANITARY|WATER|WASTE|VENT|GAS|STORM|PIPING|HVAC|MECHANICAL|DUCTWORK|FRAMING|STRUCTURAL|SLAB)\s+PLAN)"
    r"\s*(?:(?:[-:,(]|WITH\b|W/)\s*(?:ADA|ACCESSIBILITY|ACCESSIBLE|FURNITURE)(?:\s+(?:LAYOUT|PLAN|COMPLIANT|NOTES?))?"
    r"|(?:&|AND\b|[,/+])\s*(?:[A-Z]+\s+){1,2}(?:DETAILS?|SECTIONS?|SCHEDULES?|NOTES?|LEGENDS?))\s*\)?\s*$")


def not_its_floors_plan(title: Any) -> Optional[str]:
    """`purpose_of`, but None where the title also names a floor's own plan ("1ST FLOOR & SITE PLAN"): what the structure step asks."""
    from lib import plan_title_floors as TF
    said = purpose_of(title)
    return None if said and _shares_a_floor_plan(TF.without_pointer(TF.readable(title)).upper()) else said


def purpose_of(title: Any) -> Optional[str]:
    """What a plan is made for when it is not a floor's own plan ("a demolition plan"), else None: asked by the fixture count too, so that a
    sheet set aside here is counted nowhere."""
    from lib import plan_title_floors as TF
    up = re.sub(r"\bSECTIONS?\s+\d+\b", " ", TF.without_pointer(TF.readable(title)).upper())        # SECTION 504 is a clause of a law
    up = _MARKED_ON_A_TRADES_PLAN.sub(r"\1", up)
    return next((said for rx, said in _PURPOSE if re.search(rx, up)), None)


#: what other trades draw of a whole floor: such a plan proves that the building has the floor
_POWER = next(rx for rx, said in _PURPOSE if said == "a power or lighting plan")
_WHOLE_FLOOR = _POWER + r"|\bFIRE\s+ALARM\b"
#: a floor's name with its PLAN right behind it: the title is a floor's plan, whatever stands around it
_CLEAN_PLAN = r"\b(?:FLOOR|FLR|FL|CELLAR|BASEMENT|ROOF)\b\.?\s+(?:(?:HVAC|MECHANICAL|PLUMBING|FRAMING|DUCTWORK|SANITARY|DOMESTIC|WATER|WASTE|VENT|GAS|STORM|PIPING|AND|&|STRUCTURAL|SLAB)\s+){0,4}PLANS?\b"
#: a room or a part of the building, whose name in front of PLANS makes them that part's: "STAIR FLOOR PLANS", "APARTMENT TYPE A PLAN"
_PART = r"(?:STAIR(?:S|CASES?|WAYS?)?|ELEVATORS?|ELEV\.?|APARTMENTS?|APTS?\.?|UNITS?|BATHROOMS?|KITCHENS?|TOILETS?)"
_PART_PLAN = (r"^\W*(?:(?:PROPOSED|NEW|EXISTING|TYPICAL|TYP\.?|ENLARGED|ARCHITECTURAL|ACCESSIBLE|DWELLING|RESIDENTIAL|EGRESS|MAIN|PASSENGER)\s+)*"
              + _PART + r"(?:\s*(?:&|/|,|\bAND\b)\s*" + _PART + r")*(?:\s+(?:TYPE\s+)?[-#\"']?(?:[A-Z]|\d{1,2}[A-Z]?)[\"']?)?\s*[-:]?\s*"
              r"(?:(?:TYPICAL|TYP\.?|ENLARGED|PROPOSED)\s+)*(?:FLOOR\s+)?(?:PLANS?|LAYOUTS?)\b")
#: one room's own plan ("BOILER ROOM PLAN"), where the title names no floor
_ROOM_PLAN = r"\b(?:ROOM|RM\.?)\s+(?:(?:MECHANICAL|HVAC|PLUMBING|PIPING|FRAMING|STRUCTURAL|EQUIPMENT)\s+)?(?:FLOOR\s+)?(?:PLAN|LAYOUT)S?\b"
#: a landscape or civil drawing of the ground, whatever level it names
_GROUND_WORK = (r"\b(LANDSCAPE|LANDSCAPING|PLANTING|IRRIGATION|PAVING|PAVEMENT|GRADING|DRAINAGE|UTILIT(Y|IES)|SURVEY|HARDSCAPE|GARDEN|EROSION|"
                r"SOILS?|SITE|TREES?|GREEN|SEDIMENT|EXCAVATION|SHORING|BORINGS?|LOGISTICS|STREETSCAPE|SIDEWALK|CURB)\b")
#: what a plain word PLAN joined with a document is still called ("PROPOSED PLAN AND ELEVATIONS")
_BARE_PLAN = r"^\W*(?:(?:PROPOSED|NEW|EXISTING|HOUSE|BUILDING|ARCHITECTURAL|OVERALL|GENERAL|TYPICAL)\s+)*PLANS?\W*$"
#: sheet numbers that never carry a floor's plan
_NO_FLOOR_PREFIX = {"G", "Z", "L", "C"}
#: a floor's plan, by its title
_FLOOR_PLAN = r"\b(FLOOR|CELLAR|BASEMENT|ROOF|BULKHEAD|MEZZANINE|PENTHOUSE)\b.*\bPLANS?\b|\bFLOOR\s+PLANS?\b"
#: THE BULKHEAD ON A ROOF SHEET IS PROVED, NEVER GUESSED: its own name (or what stands in one) as a drawing's title or a room's
#: label, or a stair going down with its risers counted ("16R DN") or its name beside it ("STAIR A", "DN 16").
_BULKHEAD_NAME = r"BULK?H?EAD|BLKHD"
_IN_A_BULKHEAD = (r"\bELEV(ATOR|\.)?\s*(MACHINE|MOTOR)\s*(ROOM|RM)\b|\bELEV(ATOR|\.)?\s+OVERRUN\b|\bE\.?M\.?R\.?(?![A-Z])"
                  r"|\bELEV(ATOR|\.)?\s+CONTROL\s+(ROOM|RM)\b")
#: every word a room's label may hold beside the bulkhead's name. Any other word makes the line a note ("BULKHEAD DOOR")
_LABEL_WORDS = frozenset("BULKHEAD BULKHEADS BULKEAD BLKHD BULHEAD STAIR STAIRS ELEVATOR ELEV MECHANICAL MECH ROOF PLAN MAIN EL TOP OF TO T O THE "
                         "EXISTING NEW PROPOSED ROOM AND".split())
_STAIR_DOWN = r"\b(?:DN|DOWN)\b\.?[ \t]*([6-9]|[12]\d)?[ \t]*(RISERS?\b|R\b)?(?![ \t]*['\"/.%\u201d\u2019-])"
_RISERS_DOWN = r"(?<![/.\d-])\b([6-9]|[12]\d)[ \t]*(?:RISERS?|R)\b\.?[ \t]*(?:DN|DOWN)\b"
_NO_STAIR = r"\b(LADDERS?|HATCH(ES)?|SCUTTLES?|STEPS?|TERRACES?)\b"
_WATER = r"\b(LEADERS?|DRAINS?|GUTTERS?|SCUPPERS?|DOWNSPOUTS?|SLOPED?|SLOPES|SLOPING|PITCH(ED)?|R\.?D|PIPES?|VENTS?)\b"
_POINTS = r"\b(SEE|REFER|REF|DWG|SHEET|SHT)\b"
#: a pointer to the bulkhead's own sheet, which shows nothing of it here
_SEE_ELSEWHERE = r"\b(?:SEE|REFER)\b[^\n]{0,60}?(BULK?H?EAD|BLKHD)[^\n]*"
#: a drawing's scale: the word, or an architect's or engineer's ratio
_SCALE = r"\bSCALE\b|\d\s*/\s*\d+\s*\"\s*=|\d\s*\"\s*=\s*\d+\s*'"
#: words a floor's plan is titled with
_FLOOR_WORDS = r"\b(PLANS?|FLOORS?|FLRS?|LEVELS?|ROOF|CELLAR|BASEMENT|BULKHEAD|MEZZ\w*|PENTHOUSE)\b"


#: a level's name, with or without the word PLAN
_LEVEL_NAME = r"\b(FLOOR|FLR|FL|CELLAR|BASEMENT|ROOF|BULKHEAD|MEZZANINE|PENTHOUSE)\b"


def _a_level(text: str) -> bool:
    """Whether the words name a floor of the building, one no number can be told of included."""
    from lib import plan_title_floors as TF
    return bool(_levels([text]) or (re.search(_LEVEL_NAME, text) and TF.floor_reason(text)))


def _only_a_level(text: str) -> bool:
    """"2ND FLOOR", "CELLAR": a floor and nothing else."""
    return bool(re.fullmatch(r"\W*(?:PROPOSED\s+|NEW\s+)?(?:(?:\d{1,2}(?:ST|ND|RD|TH)|[A-Z]+)\s+FL(?:OO)?R?\.?|CELLAR|BASEMENT|ROOF|MEZZANINE)\W*", text)
                and _levels([text]))


_TWO_DRAWINGS = "a floor's plan and another drawing on one sheet: no step reads it"


def _shares_a_floor_plan(up: str) -> Optional[str]:
    """Why a title that names another drawing may still be a floor's own plan, else None: one part of it ("&", "AND", a
    comma or a slash joins parts) is a floor's plan and carries no other purpose ("FLOOR PLANS & ELEVATIONS", "FIRST
    FLOOR & SITE PLAN"), or the other drawing is only what it points to ("3RD FLOOR PLAN SEE 1ST FLOOR FOR NOTES")."""
    own = re.split(r"\b(?:FOR\s+[A-Z ]{0,40})?(?:SEE|REFER)\b", up)[0]
    other = [rx for rx, _said in _PURPOSE + _DOCUMENT]
    parts = [x for x in re.split(r"&|\bAND\b|[,/;+]|\bWITH\b|\bW/", own) if x.strip()]
    site = bool(re.search(r"\b(SITE|PLOT)\s+PLANS?\b", own))
    for x in parts:
        if any(re.search(rx, x) for rx in other):
            continue
        rest = [y for y in parts if y is not x]
        if (re.search(_FLOOR_PLAN, x) or (site and re.search(_LEVEL_NAME, x) and _a_level(x))
                # the plan and its elevations; a floor, and beside it another plan that names no floor of its own
                or (rest and re.search(_BARE_PLAN, x) and all(any(re.search(rx, y) for rx, _s in _DOCUMENT) for y in rest))
                or (len(parts) == 2 and _only_a_level(x) and any(re.search(r"\bPLANS?\b", y) and not _a_level(y) for y in rest))):
            return (_TWO_DRAWINGS if len(parts) > 1
                    else "it is a floor's plan that points to another sheet: no step reads it")
    return None


def _says_it_is_a_floor(names: Sequence[str]) -> bool:
    """Whether some name anything gave the sheet says it is a floor of the building that no number can be put to: GROUND
    FLOOR, LEVEL 3, LOW ROOF; or FLOOR PLANS, or a floor's plan whose floors cannot be told. A bare FLOOR PLAN says only
    that it is some floor's."""
    from lib import plan_title_block as tb
    from lib import plan_title_floors as TF
    for n in names:
        up = TF.readable(n).upper()
        plan = re.search(r"\b(PLANS?|FRAMING)\b", up)
        if TF.unnumbered_floor(up) and (plan or len(up.split()) <= 4):
            return True
        if plan and tb.TITLE_CUT not in n and not _levels([n]) and (
                re.search(r"\bFLOOR\s+(?:[A-Z]+\s+)?PLANS\b", up) or TF.numbered_floors(n) is None):
            return True
    return False


def _key(p: dict) -> str:
    return str(p.get("_id") or p.get("page_id") or f"{p.get('file_id')}:{p.get('page_number')}")


def _name(p: dict) -> str:
    where = f"{p.get('file_name')} p{p.get('page_number')}"
    num = str(p.get("sheet_number") or "").strip()
    if num and re.fullmatch(r"(?:PAGE\s*)?\d{1,3}(?:\s*OF\s*\d{1,3})?|[A-Z]", num, re.I):       # a page mark names no sheet by itself
        return f"{where} ({num})"
    return num or where


def _floor_order(f: str):
    return (0, int(f), "") if f.isdigit() else (1, 0, f)


def _levels(titles: Iterable[Any]) -> List[str]:
    """The floors any of these titles or level names name ("1", "cellar", "roof", "bulkhead" ..). "UNDERGROUND" is where
    pipe runs, not a floor the building has: only CELLAR or BASEMENT says there is a cellar."""
    from lib.plan_sheet_roles import title_levels
    got = set()
    for t in titles:
        t = re.sub(r"\bBULKEAD\b", "BULKHEAD", str(t or ""), flags=re.I)
        fs = {"bulkhead" if f.endswith("_bulkhead") else f for f in title_levels(t)}
        if re.search(r"\bUNDERGROUND\b", t, re.I) and not re.search(r"\b(CELLAR|BASEMENT)\b", t, re.I):
            fs.discard("cellar")
        got |= fs
    return sorted(got, key=_floor_order)


def _candidates(p: dict) -> List[str]:
    """Every name anything gave the sheet: a floor any of them names is a floor the sheet could hold."""
    out = [str(p.get("sheet_title") or "")]
    for v in ((p.get("title_read") or {}).get("sources") or {}).values() if isinstance(
            (p.get("title_read") or {}).get("sources"), dict) else ():
        out += [str(x) for x in (v if isinstance(v, list) else [v])]
    return [t for t in out if t]


def can_hold_a_floor(p: dict) -> bool:
    """Whether a sheet nothing reads could be some floor's plan, so that a total without it is "at least": nothing is
    known of its name, or some name anything gave it speaks of a plan or a floor."""
    from lib import plan_sheet_kind as K
    discs = set(K.disciplines_of(p))
    if discs and discs <= _NO_FLOOR_PREFIX:
        return False
    names = _candidates(p)
    return not names or any(re.search(_FLOOR_WORDS, n.upper()) or _levels([n]) for n in names)


def shows_bulkhead(p: dict) -> bool:
    """Whether the sheet itself shows a bulkhead: in its title, a drawing's caption, a room's label, or a stair that comes up
    onto the roof. The page reader's summary of the sheet is not the sheet."""
    for name in _candidates(p) + [str(p.get("spaces") or "")]:
        if re.search(f"{_BULKHEAD_NAME}|{_IN_A_BULKHEAD}", re.sub(_SEE_ELSEWHERE, " ", name.upper())):
            return True
    lines = [re.sub(r"[ \t]+", " ", x).strip() for x in str(p.get("raw_text") or "").upper().replace("\\N", "\n").split("\n")]
    a_stair = any(re.search(r"\bSTAIRS?\b", x) and not re.search(f"{_POINTS}|{_NO_STAIR}|{_WATER}", x) for x in lines)
    for i, line in enumerate(lines):        # an empty line parts two notes
        before, after = lines[i - 1] if i else "", lines[i + 1] if i + 1 < len(lines) else ""
        points = re.search(_POINTS, line) or re.search(_POINTS + r"[^.]*$|\b(FOR|OF|TO|AT|ABOVE|BELOW)$", before)
        if re.search(_IN_A_BULKHEAD, line) and not points:
            return True
        if re.search(_BULKHEAD_NAME, line) and not points \
                and (set(re.findall(r"[A-Z]{2,}", line)) <= _LABEL_WORDS or re.fullmatch(r"(?:\d+\s+)?(?:[A-Z&]+\s+){0,5}PLANS?", line)) \
                and not re.match(r"(DOORS?|FLASHING|DETAILS?)\b", after):
            return True
        near = "\n".join((before, line, after))
        if re.search(_NO_STAIR, near) or re.search(_WATER, line):
            continue                        # a ladder, a hatch, a leader or a slope, on this line or one it runs on from
        counted = re.search(_RISERS_DOWN, line) or next((m for m in re.finditer(_STAIR_DOWN, line) if m.group(1) and m.group(2)), None)
        if counted:
            return True
        if re.search(_STAIR_DOWN, line) and (re.search(r"\bSTAIRS?\b", line) or (re.search(r"\bSTAIRS?\b", near) and not re.search(_WATER, near))):
            return True
        if a_stair and re.fullmatch(r"DN\.? ?([6-9]|[12]\d)", line) and not re.search(_WATER, near):
            return True                     # a flight's own mark, on a sheet that speaks of its stairs
    return False


def _used_by_pairing(groups: Sequence[Tuple[str, List[dict]]]) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, set]]:
    """({page: what for}, {page: why refused}, {page: floors of its partner}) from the same pairing the pass runs, one
    drawing track at a time."""
    from lib import plan_derive
    used: Dict[str, str] = {}
    refused: Dict[str, str] = {}
    partner: Dict[str, set] = {}
    for _track, pages in groups:
        rows = [dict(p, page_id=_key(p)) for p in pages]
        got = plan_derive.pair_plan_sheets(rows)
        for a, m in got.get("pairs") or []:
            used.setdefault(a["page_id"], "the floor plan")
            used.setdefault(m["page_id"], "the mechanical plan")
            both = _levels([a.get("sheet_title"), m.get("sheet_title")])
            partner.setdefault(a["page_id"], set()).update(both)
            partner.setdefault(m["page_id"], set()).update(both)
        for a in list(got.get("arch_only") or []) + list(got.get("multi_level") or []):
            used.setdefault(a["page_id"], "the floor plan")
        for m in got.get("unpaired_mech") or []:
            used.setdefault(m["page_id"], "the mechanical plan")
        for p, why, _role in got.get("refused") or []:
            refused.setdefault(p["page_id"], why)
    return used, refused, partner


FOUNDATION = "the foundation plan: its footings are not counted, and no framing is taken from it"
FRAMING = "the framing plan"


def _framing(groups: Sequence[Tuple[str, List[dict]]]) -> Dict[str, Dict[str, Optional[str]]]:
    """{page: {drawing set: None where the structure step takes its framing, else why it does not}}: the title alone does not say
    that a framing plan is counted, so the step's own pairing is asked (plan_structural.pairing_of), set by set."""
    from lib import plan_structural as S
    out: Dict[str, Dict[str, Optional[str]]] = {}
    for track, pages, _borrowed in S.pages_per_track([(t, [dict(p, page_id=_key(p)) for p in ps]) for t, ps in groups]):
        got = S.pairing_of(pages)
        for x in got["refused"]:
            out.setdefault(x["page"]["page_id"], {}).setdefault(track, _framing_why(x["reason"], x["page"]))
        for x in got["pairs"]:
            out.setdefault(x["s"]["page_id"], {})[track] = None
    return out


def _plumbing(groups: Sequence[Tuple[str, List[dict]]]) -> Tuple[Dict[str, set], Dict[str, set]]:
    """({page: the drawing sets whose fixtures are counted from it}, {page: those whose pipe stacks are}): asked of the two steps."""
    from lib import plan_plumbing_fixtures as F
    from lib import plan_stacks as ST
    from lib.plan_title_floors import without_set_count
    rows = [(t, without_set_count([dict(p, page_id=_key(p)) for p in ps])) for t, ps in groups]
    fixtures: Dict[str, set] = {}
    stacks: Dict[str, set] = {}
    for t, ps in rows:
        for p in ps:
            if F.sheet_kind(p) == "plan":
                fixtures.setdefault(p["page_id"], set()).add(t)
    for t, ps in ST.plumbing_per_track(rows).items():
        for p in ps:
            if ST.is_plan(p):
                stacks.setdefault(p["page_id"], set()).add(t)
    return fixtures, stacks


def _framing_why(why: str, p: dict) -> str:
    """The structure step's refusal, in words for a person."""
    from lib import plan_title_floors as TF
    for rx, said in ((r"no architectural plan in this track is titled|has no architectural plan titled that one level|other numbering",
                      "no architectural plan is titled for its floor alone, so its framing is not counted"),
                     (r"\d+ architectural plans are titled", "more than one architectural plan is titled for its floor, so its framing is not counted"),
                     (r"pages of .* in this track", "more than one current sheet carries its number, and which one counts is not known"),
                     (r"contradicts its (?:title|number)|one title may be wrong|may be wrong too|may have changed places",
                      "its title and its number, or those of a sheet beside it, do not agree on the floor, so its framing is not counted"),
                     (r"draws the existing floor", "it draws the floor as it stands today, so its framing is not counted"),
                     (r"series offset|in the series; the set's|cannot be paired by series",
                      "its number does not run with the architectural plans' numbers, so its framing is not counted"),
                     (r"so .* is not paired$|is not paired$", "the architectural plan of its floor is not shown to be the whole floor's own plan, "
                                                             "so its framing is not counted")):
        if re.search(rx, why):
            return said
    if re.search(r"does not say plainly", why):
        return TF.floor_reason(p.get("sheet_title")) or "its title does not say plainly which one floor it is"
    return _say_why(re.sub(r"^[^:]*\): ", "", why))


def _conflict(p: dict) -> str:
    said = (p.get("title_read") or {}).get("sources")
    said = said if isinstance(said, dict) else {}
    words = {"title_block": "the title block says", "drawing_list": "the drawing list says",
             "model": "the page reader says", "caption": "the drawing's caption says"}
    bits = [f"{words.get(k, k)} {', '.join(v) if isinstance(v, list) else v}"
            for k, v in sorted(said.items(), key=lambda kv: list(words).index(kv[0]) if kv[0] in words else 9) if v]
    return ", ".join(bits) if bits else "its title is read two ways"


def _aside_by_every_name(p: dict) -> Optional[str]:
    """Why a sheet is set aside when each of its names would set it aside: two names that lead to one use are no question."""
    names = _candidates(p)
    got = [read([dict(p, sheet_title=n, title_read={"status": "single", "sources": {"title_block": n}})])[0][0] for n in names]
    return got[0]["what"] if got and all(e["group"] == ASIDE and not e["floors"] for e in got) else None


def _say_why(why: str) -> str:
    """A pairing's reason without the bracketed working it carries for the record (it may hold brackets of its own)."""
    s, depth = str(why or "").strip(), 0
    if s.endswith("]"):
        for i in range(len(s) - 1, -1, -1):
            depth += (s[i] == "]") - (s[i] == "[")
            if not depth:
                s = s[:i]
                break
    if re.search(r"is not shown to be a plan of the whole floor", s):
        return "its title does not show that it is the plan of a whole floor"
    return s.strip().rstrip(".")


def sheet_trades(p: dict) -> Optional[frozenset]:
    """The quantity trades a sheet could hold: its title's trade words first ("PLUMBING PLAN" under an A number is
    plumbing), else its number's or its index's. None when nothing says (it could hold any); empty when it is a trade no
    quantity is taken from."""
    from lib import plan_sheet_kind as K
    from lib import plan_sheet_roles as R
    from lib.plan_title_floors import readable
    title = readable(p.get("sheet_title"))
    said = {d for rx, d in R._TITLE_DISC if rx.search(title)} or set(K.disciplines_of(p))
    return frozenset(said & _QUANTITY_TRADES) if said else None


def _not_read(p: dict) -> bool:
    """Its last reading failed and no earlier one stands in for it (server._index_page_or_mark)."""
    return p.get("index_state") == "failed" and not p.get("kept_reading")


def _paper(p: dict) -> bool:
    """A page of running text and no drawing (a letter, an agreement, a form): the page reader took it for text, it
    prints no drawing's sheet number and no scale, it names no room and its title no floor's plan. The stored rows hold
    no measure of line work, so a page the reader took for a plan or a detail is never called paper."""
    from lib import plan_text
    num = str(p.get("sheet_number") or "").strip()
    if num and plan_text.looks_like_a_sheet_number(num):
        return False
    if str(p.get("sheet_type") or "").lower() not in ("notes", "cover", "other") or p.get("spaces"):
        return False
    if re.search(_FLOOR_PLAN, str(p.get("sheet_title") or "").upper()):
        return False
    text = " ".join(str(p.get(k) or "") for k in ("raw_text", "notes", "summary"))
    return len(text) >= 80 and not re.search(_SCALE, text.upper())


def _shape(num: Any) -> str:
    """A sheet number's system: "A-101.00" -> "A-#", "A.1.1" -> "A.#.#"."""
    n = re.sub(r"\.0\d$", "", str(num or "").strip().upper())
    return re.sub(r"\d+", "#", n)


def _natural(num: str):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", num)]


def _span(nums: Sequence[str]) -> str:
    got = sorted({re.sub(r"\.0\d$", "", n) for n in nums}, key=_natural)
    return got[0] if len(got) == 1 else f"{got[0]} to {got[-1]}"


#: names of a floor that mean the same place as one another when a building is told by both
_SAME_PLACE = {"ground floor": "1", "lobby floor": "1", "street floor": "1", "main floor": "1", "lower level": "cellar"}


#: names of a part of another floor: covered by that floor's plan
_SMALL_ROOF = frozenset({"roof terrace", "canopy roof", "porch roof", "garage roof", "emr roof"})        # the roof plan shows them from above
_PART_OF_ANOTHER = _SMALL_ROOF | {"lobby floor"}
#: what stands on the roof: the trades whose total is "at least" when it has no plan of its own. What stands in a bulkhead for the
#: others is drawn on the floors below and on the roof, and that is said, never counted as short
_ON_THE_ROOF = frozenset({"bulkhead", "bulkhead_top"})
BULKHEAD_SHORT = ("A", "S")


def _named_floors(title: Any, top: int = 0) -> List[str]:
    """The floors a title gives a name but no number for, one by one: "low roof", "level 5" ("LEVELS 2-5" is four). `top` is
    the highest floor any sheet names: a "5TH FLOOR ROOF" over it is the building's roof, any other may be a setback's."""
    from lib import plan_title_floors as TF
    out = []
    for n in TF.unnumbered_floors(title):
        over = re.match(r"(\d+)[a-z]{2} floor roof$", n)
        if over and top and int(over.group(1)) > top:
            out.append("roof")
            continue
        m = re.match(r"level (\d+)-(\d+)$", n)
        out += [f"level {k}" for k in range(int(m.group(1)), int(m.group(2)) + 1)] if m and int(m.group(2)) - int(m.group(1)) < 60 else [n]
    return out


def _has(have: Iterable[str], floor: str) -> bool:
    """Whether a trade's floors hold this one, under this name or another of the same place."""
    have = set(have)
    if floor in have or _SAME_PLACE.get(floor) in have or any(_SAME_PLACE.get(h) == floor for h in have):
        return True
    if floor in _SMALL_ROOF:
        return "roof" in have
    if floor == "bulkhead_top":                       # the roof of a bulkhead: drawn with the bulkhead, or on the roof
        return bool({"bulkhead", "roof"} & have)
    if floor == "bulkhead":                           # its walls stand on the roof: the roof plan of a trade that draws the bulkhead's top
        return {"roof", "bulkhead_top"} <= have
    m = re.match(r"level (\d+)$", floor)
    if m or floor.isdigit():
        return bool({m.group(1) if m else floor, f"level {m.group(1) if m else floor}"} & have)
    return floor == "upper level" and any(h.isdigit() and int(h) > 1 for h in have)


def _missing(cov: Dict[str, Any], t: str) -> List[str]:
    """The floors the building has that trade `t` has no used plan for."""
    have = cov["covers"][t]
    return sorted((f for f in cov["known"] if not _has(have, f)), key=_floor_order)


def _covered(entries: Sequence[dict], partner: Dict[str, set], levels: Sequence[str], track: Optional[str] = None,
             mine: Optional[set] = None) -> Dict[str, Any]:
    """What ONE drawing set's used plans cover: {"covers": {trade: floors}, "known": the floors the building has, by this
    set's plans and the section, "floorless": trades with a used plan that names no floor, "told": {trade: floors known
    only from a sheet of that trade that is itself named as not used}, "run": {(trade, number system): the used plans'
    numbers}}."""
    from lib import plan_sheet_roles as R
    from lib import plan_title_floors as TF
    covers: Dict[str, set] = {t: set() for t in _QUANTITY_TRADES}
    floorless, foundation = set(), set()
    top = max([int(f) for e in entries for f in e["floors"] if f.isdigit()] or [0])
    for e in entries:
        if (e["group"] != USED and e["what"] != FOUNDATION) or not e["own"] or e["step"] == "by_drawing" or track in e["not_in"]:
            continue
        title = e["page"].get("sheet_title")
        got = set(_levels([title]))
        below = e["what"] == "the below-slab plumbing plan"
        pipe_only = not got and (below or bool(R.title_levels(title)))       # an underground plan
        if not pipe_only:
            got |= set(_named_floors(title, top))
        if not got and not pipe_only:
            got = set(partner.get(e["key"], set()))       # a plan that names no floor covers its partner's
        if "roof" in got and shows_bulkhead(e["page"]):
            got.add("bulkhead")
        for t in e["own"]:
            if e["what"] == FOUNDATION:        # it shows the lowest level, and any floor it names
                foundation.add(t)
                covers[t] |= got
            elif got:
                covers[t] |= got
            elif not pipe_only:
                floorless.add(t)
    known = set().union(*covers.values()) | set(_levels(levels))
    place = {int(m.group(1)): f for f in sorted(known, reverse=True) if (m := re.match(r"(?:level )?(\d+)$", f))}
    if place:
        # every floor between the lowest and the highest, under the name its neighbours have; over a cellar the lowest is the 1st.
        # Many buildings have no 13th: only when something names it
        said = known.union(*(e["floors"] for e in entries), *(_named_floors(e["page"].get("sheet_title")) for e in entries))
        word = "" if any(f.isdigit() for f in place.values()) else "level "
        first = 1 if "cellar" in known else min(place)
        known |= {f"{word}{n}" for n in range(first, max(place)) if n not in place and (n != 13 or said & {"13", "level 13"})}
    # A FLOOR ONE TRADE ALONE DRAWS IS A FLOOR OF THE BUILDING, whether or not that trade's plan is used: a plan named as not
    # used, or a fire alarm or a sprinkler plan, proves it for the others
    told: Dict[str, set] = {t: set() for t in _QUANTITY_TRADES}
    more: set = set()
    for e in entries:
        title = TF.readable(e["page"].get("sheet_title"))
        up = title.upper()
        # another trade's plan of a whole floor (power, lighting, fire alarm) proves the floor as well, and tells of no missing sheet
        other = e["group"] == ASIDE and bool(re.search(_WHOLE_FLOOR, up))
        if e["group"] == USED or e["step"] not in (None, "unused") or not (known or foundation) \
                or (e["group"] == ASIDE and e["own"] != frozenset() and not other) \
                or not re.search(r"\bPLANS?\b", up) or re.search(_PART_PLAN, up) or re.search(_GROUND_WORK, up) \
                or any(re.search(rx, up) for rx, _s in _PURPOSE + _DOCUMENT if not (other and rx == _POWER)) \
                or (TF.purpose(title) == "secondary" and not other) \
                or (mine is not None and e["key"] not in mine):       # another set's sheet, read with this one
            continue
        by_name = set(_named_floors(title, top))
        for f in set(_levels([title])) | by_name:
            if f in by_name or not _has(known, f):
                for t in () if other else _QUANTITY_TRADES if e["own"] is None else e["own"]:
                    told[t].add(f)
            if not _has(known, f) and f not in _SMALL_ROOF:       # no floor the other trades would draw
                more.add(f)
    known |= more
    lowest = next((f for f in ("subcellar", "cellar") if f in known), "1" if known else "cellar")
    for t in foundation:       # a foundation plan is the lowest level's
        covers[t].add(lowest)
        known.add(lowest)
    # one place, one name: a number before a name for it
    known = {f for f in known if f.isdigit() or not any(k != f and k.isdigit() and _has({k}, f) for k in known)}
    if known & {"bulkhead", "bulkhead_top"}:       # what stands on a roof proves the roof
        known.add("roof")
    run: Dict[Tuple[str, str], set] = {}
    for e in entries:
        at = _numbered(e)
        for t in (e["own"] or ()) if at and e["group"] == USED else ():
            run.setdefault((t, at[0]), set()).add(at[1])
    # the sheets nobody could read that go on from a run's ends, number by number
    dark = {_numbered(e) for e in entries if e["step"] in ("title", "failed", "cut")}
    ends: Dict[Tuple[str, str], Tuple[set, set]] = {}
    for (t, sys_), nums in run.items():
        up, down = set(), set()
        n = max(nums) + 1
        while (sys_, n) in dark:
            up.add(n)
            n += 1
        n = min(nums) - 1
        while (sys_, n) in dark:
            down.add(n)
            n -= 1
        ends[t, sys_] = (up, down)
    below = any(e["group"] == USED and e["what"] == "the below-slab plumbing plan" for e in entries)
    return {"below": below, "covers": covers, "known": known, "floorless": floorless, "told": told, "run": run, "ends": ends}


def _numbered(e: dict) -> Optional[Tuple[str, int]]:
    """A sheet number's system and place in it: "A-103.00" -> ("A-", 103)."""
    m = re.match(r"(.*?)(\d+)(?:\.0\d)?$", str(e["page"].get("sheet_number") or "").strip())
    return (m.group(1), int(m.group(2))) if m else None


def _in_the_run(e: dict, cov: Dict[str, Any], t: str) -> bool:
    """A sheet whose title is not read and whose number stands between two used floor plans of its trade, or next below the plan of
    a trade whose used plans begin over the 1st floor: a floor's plan, most likely."""
    at = _numbered(e) if e["step"] in ("title", "failed", "cut") else None
    run = cov["run"].get((t, at[0]), ()) if at else ()
    have = cov["covers"][t]
    if at and (t, at[0]) in cov["ends"]:
        up, down = cov["ends"][t, at[0]]
        below = {"cellar", "subcellar", "lower level", "basement"}
        others = any(have2 and k != t for k, have2 in cov["covers"].items())
        if at[1] in up and "roof" not in have and sum(f not in below for f in have) > 1:
            return True            # the plans go on after the last one read, and none of them is the roof's
        if at[1] in down and not (have & below) and not others and any(_has(have, x) for x in ("1",)):
            return True            # the usual place of a cellar, and no other trade's plans say that there is none
    return any(n > at[1] for n in run) and (any(n < at[1] for n in run) or (at[1] + 1 in run and not _has(have, "1") and any(f.isdigit() for f in have)))


def _below_the_run(e: dict, cov: Dict[str, Any]) -> bool:
    """A plumbing sheet with no title read, numbered next below the set's first plumbing plan, while no underground plan is
    used: it may be that plan, which only the pipe stacks are counted from."""
    plumbing = e["own"] is None or "P" in e["own"]
    at = _numbered(e) if plumbing and e["step"] in ("title", "failed", "cut") and can_hold_a_floor(e["page"]) else None
    run = cov["run"].get(("P", at[0]), ()) if at else ()
    return bool(run) and at[1] + 1 == min(run) and not cov["below"]


def _typical_unnamed(title: Any) -> bool:
    """"TYPICAL FLOOR PLAN": the plan of several floors, and which ones is not said. A room's or an apartment's typical plan is not one."""
    from lib import plan_title_floors as TF
    up = TF.readable(title).upper()
    return bool(re.search(r"\bTYP(?:ICAL|\.)?\s+(?:[A-Z]+\s+)?(?:FLOORS?|FLRS?|FL)\b", up) and re.search(r"\bPLANS?\b", up)
                and not re.search(_PART_PLAN, up) and not _levels([title]))


def _short(e: dict, cov: Dict[str, Any]) -> List[str]:
    """The trades whose totals a named sheet may leave short in one drawing set."""
    from lib import plan_title_floors as TF
    if e["step"] == "caption":       # a used sheet whose floor is known: short only where the trade's plans do not show every floor
        def whole(t):
            have = cov["covers"][t]
            return "roof" in have and _has(have, "1") and t not in cov["floorless"] and not [
                f for f in _missing(cov, t) if f not in _ON_THE_ROOF or t in BULKHEAD_SHORT]
        return sorted(t for t in (_QUANTITY_TRADES if e["own"] is None else e["own"]) if not whole(t))
    if e["step"] == "floor":
        return sorted(_QUANTITY_TRADES if e["own"] is None else e["own"])
    if e["step"] in (None, "paper") or not (e["floor_plan"] or can_hold_a_floor(e["page"])):
        return []
    names = _candidates(e["page"])
    a_floor = _says_it_is_a_floor(names)
    # a terrace is a part of the roof and a lobby one of the 1st floor: with that floor's plan used nothing more is missing
    parts = [n for name in names for n in TF.unnumbered_floors(name)]
    only_part = bool(parts) and set(parts) <= _PART_OF_ANOTHER and not any(_levels([n]) for n in names)
    # "FLOOR PLANS" names none: over a trade whose used plans show every floor from the first to the roof, it holds nothing more
    no_name = a_floor and not e["floors"] and not any(TF.unnumbered_floor(n) or TF.numbered_floors(n) is None for n in names)
    out = []
    for t in sorted(_QUANTITY_TRADES if e["own"] is None else e["own"]):
        have = cov["covers"][t]
        whole = bool("roof" in have and _has(have, "1") and t not in cov["floorless"] and not _missing(cov, t))
        if t in e["never_counted"] and not (e["less"] and e["floors"] and not a_floor and all(_has(have, f) for f in e["floors"])):
            short = True               # the step that counts this trade says it does not take this sheet
        elif only_part:
            short = any(not _has(have, n) for n in parts)
        elif a_floor and not (no_name and whole):
            short = True               # no plan is used under that name
        elif e["floors"]:
            short = any(not _has(have, f) for f in e["floors"])
        else:
            gone = [f for f in _missing(cov, t) if f not in _ON_THE_ROOF or t in BULKHEAD_SHORT]
            short = bool(any(map(_typical_unnamed, names)) or _in_the_run(e, cov, t) or not cov["known"] or t in cov["floorless"] or not have or gone)
        if short:
            out.append(t)
    return out


def read(pages: Iterable[dict], tracks: Optional[Sequence[Tuple[str, List[dict]]]] = None, levels: Sequence[str] = (),
         answered: Iterable[str] = (), included: Iterable[str] = (),
         fixture_rows: Optional[Sequence[dict]] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(one entry per page of `pages`, the floors a trade has no used plan for). `pages` are the project's current index
    rows; `tracks` is what the pass reads, per drawing track (server._glyph_track_pages), without it the pages are one
    set; `levels` are level names the building section prints; `answered` the keys of the pages the office's answers left
    out, `included` those its answers put in; `fixture_rows` what the fixture step stored (lib.plan_plumbing_fixtures), None when
    nobody asked it. An entry: {"page", "key", "name", "group", "what", "step", "trades" (the totals it may
    leave short, in any set), "only" (the one quantity of its trade it is about, when not the whole trade: "fixtures", "stacks"),
    "short" ({track: those trades}), "own", "floors" (the floors it may be), "structural", "never_counted" (trades whose
    own step says it does not take the sheet), "not_in" (the sets a used sheet is not used in)}. `step` is the kind of thing
    said about the sheet, None when nothing is. A gap: {"track", "trade", "floors", "roof" (the trade has a used roof plan),
    "elsewhere" ({floor: the sheet of another drawing set that is titled for it})}, per drawing track."""
    from lib import plan_sheet_kind as K
    from lib import plan_sheet_roles as R
    from lib import plan_title_block as tb
    from lib import plan_title_floors as TF
    from lib.plan_plumbing_fixtures import why_nothing
    from lib.plan_stacks import below_slab_title

    pages = TF.without_set_count(pages or ())
    if tracks is None:
        tracks = [("filed", pages)]
    sets_of: Dict[str, List[str]] = {}
    for tk, ps in tracks:
        for p in ps:
            sets_of.setdefault(_key(p), []).append(tk)
    answered, included = {str(k) for k in answered}, {str(k) for k in included}
    used, refused, partner = _used_by_pairing(tracks)
    framing = _framing(tracks)
    fixtures, stacks = _plumbing(tracks)
    own_sets = {k: list(v) for k, v in sets_of.items()}
    for k, by_set in framing.items():       # a set with no framing plan of its own is read with another set's
        if k in sets_of:
            sets_of[k] += [tk for tk in by_set if tk not in sets_of[k]]
    out: List[Dict[str, Any]] = []
    later: List[Dict[str, Any]] = []       # second plans of a floor: judged once every used floor is known

    def put(p, group, what, step=None, own=None):
        e = {"page": p, "key": _key(p), "name": _name(p), "group": group, "what": what, "step": step,
             "own": own if own is not None else frozenset() if step == "paper" else sheet_trades(p), "trades": [], "short": {},
             "floor_plan": own is not None, "floors": _levels(_candidates(p)), "structural": "S" in K.disciplines_of(p),
             "never_counted": frozenset(), "not_in": frozenset(),
             "less": bool(K.part_why(p)) or bool(re.search(r"\b(ALT(ERNATE)?|OPTION|BULLETIN)\b", str(p.get("sheet_title") or "").upper()))}
        out.append(e)
        return e

    for p in pages:
        k = _key(p)
        title = TF.readable(p.get("sheet_title"))
        read_ = p.get("title_read") or {}
        status = read_.get("status")
        if k not in sets_of:
            put(p, ASIDE, "left out by the office's answer" if k in answered
                else "replaced by a newer copy of the sheet, or its drawing set is set aside")
            continue
        # a floor a drawing's caption alone names: said of a sheet that is read
        caption = "caption" if tb.from_caption(p) and _levels([p.get("sheet_title")]) else None
        if k in used and (title or used[k] != "the mechanical plan"):      # an untitled sheet is no mechanical plan by its number alone
            why = TF.floors_unread_why(p.get("sheet_title")) if title else None
            if why:
                put(p, USED, f"{used[k]}, but which floor it shows cannot be told: {why}", "floor")
            elif title and _typical_unnamed(p.get("sheet_title")) and not partner.get(k):
                put(p, USED, f"{used[k]}, counted once: its title says it is a typical floor's and not of which floors", "floor")
            else:
                put(p, USED, used[k], caption)
            continue
        if k in included and k in refused:
            put(p, USED, "the doors and windows: the office answered that it is part of the set")
            continue
        if _paper(p):
            put(p, ASIDE, "a text page", "paper")
            continue
        if p.get("is_spec_page"):
            put(p, ASIDE, "a specification or text page, not a drawing")
            continue
        if not title and k in used:        # it IS read, beside the plan of its number; what it shows is not proved
            why = ("the page could not be read" if _not_read(p) else _conflict(p) if status == tb.CONFLICT
                   else "its title could not be read")
            put(p, NAMED, f"read as a mechanical plan by its number alone: {why}", "floor")
            continue
        if not title:
            if _not_read(p):
                put(p, NAMED, "the page could not be read", "failed")
            elif status == tb.CONFLICT and k in fixtures and k not in stacks:
                # the fixture step reads it: its titles differ in words and name the same floors (plan_plumbing_fixtures.agreed_title)
                put(p, USED, "the plumbing plan, its fixtures counted by the floor each drawing on it is titled for, but its pipe stacks are "
                             "not counted: its titles are worded differently", "one_step").update(never_counted=frozenset("P"), only="stacks")
            elif status == tb.CONFLICT:
                aside = _aside_by_every_name(p)
                put(p, ASIDE if aside else NAMED, aside or _conflict(p), None if aside else "conflict")
            else:
                put(p, NAMED, "its title could not be read", "title")
            continue
        if tb.TITLE_CUT in title:
            put(p, NAMED, "part of its title could not be read", "cut")
            continue
        discs = set(K.disciplines_of(p))
        own = sheet_trades(p) or frozenset()
        info = R.classify_sheet(p)
        floors = info["levels"] or list(K.floors_of(title))
        is_plan = bool(info["plan"] or TF.sheet_role(title) == "plan")
        floor_plan = is_plan and bool(floors)
        up = re.sub(r"\bSECTIONS?\s+\d+\b", " ", TF.without_pointer(title).upper())     # SECTION 504 is a clause of a law
        purpose = purpose_of(title)
        if "S" in own and re.search(r"\bFOUNDATION\b", up) and re.search(r"\bPLANS?\b", up) and not purpose \
                and not re.search(r"\b(DETAILS?|SECTIONS?|SCHEDULES?|NOTES?)\b", up):
            if discs == {"A"}:       # an architect's sheet makes no structural set; the floor it draws beside the foundation is a floor's
                if any(_a_level(x) for x in re.split(r"&|\bAND\b|[,/;+]", up) if not re.search(r"\bFOUNDATION\b", x)):
                    later.append(put(p, NAMED, f"titled {p.get('sheet_title')!r}: {_TWO_DRAWINGS}", "unused", own=frozenset("A")))
                else:
                    put(p, ASIDE, FOUNDATION, own=frozenset())
                continue
            if None not in framing.get(k, {}).values():        # "CELLAR & FOUNDATION PLAN" may hold a floor's framing
                put(p, ASIDE, FOUNDATION)
                continue
        if "S" in (own or discs) and floor_plan and not purpose and TF.purpose(title) != "secondary":
            # THE STRUCTURE STEP SAYS WHETHER ITS FRAMING IS COUNTED, set by set, not the title
            if re.search(r"\bCEILINGS?\s+(?:FRAMING|JOISTS?|BEAMS?)\b", up):
                put(p, NAMED, f"titled {p.get('sheet_title')!r}: it frames the ceiling of its floor, and which floor or roof that framing "
                              "carries is not said, so it is not counted", "unused")["never_counted"] = frozenset("S")
                continue
            said = framing.get(k, {})
            none = ("its number is outside the series of the set's framing plans" if "S" in discs else
                    "its number is not a framing plan's number") + ", so its framing is not counted"
            here = {tk: said.get(tk, none) for tk in sets_of[k]}
            if all(here.values()):
                put(p, NAMED, f"titled {p.get('sheet_title')!r}: {next(iter(here.values()))}", "unused")["never_counted"] = frozenset("S")
            elif any(here.values()):
                e = put(p, USED, f"{FRAMING}, but not in every drawing set: {next(w for w in here.values() if w)}", "one_set")
                e.update(never_counted=frozenset("S"), not_in=frozenset(tk for tk, w in here.items() if w))
            else:
                put(p, USED, FRAMING, caption)
            continue
        # pipe under the slab is read by the plumbing stacks (lib.plan_stacks.below_slab_title), whatever floor is named
        if "P" in own and below_slab_title(title) and re.search(r"\bPLANS?\b", up) and not purpose:
            put(p, USED, "the below-slab plumbing plan", caption)
            continue
        # a plumbing floor plan, an underground one included, unless it shows only part of its floor
        if "P" in (discs | own) and floor_plan and not purpose and not K.part_why(p) and TF.purpose(title) != "secondary":
            left = [w for w, step in (("fixtures", fixtures), ("pipe stacks", stacks)) if k not in step]      # the two steps say, not the title
            if not left:
                put(p, USED, "the plumbing plan", caption)
            elif len(left) == 1:
                put(p, USED, f"the plumbing plan, but its {left[0]} are not counted", "one_step")["never_counted"] = frozenset("P")
            else:
                put(p, NAMED, f"titled {p.get('sheet_title')!r}: no step counts it", "unused")["never_counted"] = frozenset("P")
            continue
        document = next((said for rx, said in _DOCUMENT if re.search(rx, up)), None)
        shared = _shares_a_floor_plan(up) if purpose or document else None
        if not floors and (re.search(_PART_PLAN, up) or (re.search(_ROOM_PLAN, up) and not _a_level(up) and not _says_it_is_a_floor([title]))):
            put(p, ASIDE, "the plan of one room or one part of the building")
            continue
        if purpose and not shared and own and floors and re.search(_CLEAN_PLAN, up) and not re.search(_PART_PLAN, up):
            # the purpose stands outside a clean "2ND FLOOR PLAN": set aside with it only while another plan of that floor is used
            later.append(put(p, NAMED, f"titled {p.get('sheet_title')!r}: it reads as {purpose}, and no other plan of its floor is used", "unused"))
            later[-1]["aside"] = f"{purpose}: not a floor's plan"
            continue
        if purpose and not shared:
            if document and not re.search(r"\b(PLANS?|LAYOUTS?)\b", up):       # "FINISHES SCHEDULE" is a schedule, no finish plan
                put(p, ASIDE, document)
                continue
            put(p, ASIDE, f"{purpose}: not a floor's plan")
            continue
        # a title that says PLAN (or LAYOUT) and a floor is named, whether or not its floor could be read
        if document and not shared and not (re.search(r"\b(PLANS?|LAYOUTS?)\b", up) and (floors or _a_level(up))):
            put(p, ASIDE, document)
            continue
        if discs and discs <= {"G", "L", "C"} and is_plan and (floors or _says_it_is_a_floor([title])) and not sheet_trades(p) and not purpose \
                and not any(rx.search(title) for rx, _d in R._TITLE_DISC) and TF.purpose(title) != "secondary" \
                and (discs == {"G"} or not re.search(_GROUND_WORK, up)):
            word = _TRADE[sorted(discs)[0]]
            later.append(put(p, NAMED, f"titled {p.get('sheet_title')!r} under a {word} sheet's number: no step reads it",
                             "unused", own=frozenset("A")))
            continue
        if discs and not discs & _QUANTITY_TRADES:
            put(p, ASIDE, f"{_an(_TRADE.get(sorted(discs)[0], 'other-trade'))} sheet: no quantity is taken from it")
            continue
        if shared:
            later.append(put(p, NAMED, f"titled {p.get('sheet_title')!r}: {shared}", "unused"))
            continue
        if TF.purpose(title) == "secondary":
            later.append(put(p, NAMED, "it is a plan made for another purpose, and no floor plan of its floor is used",
                             "unused"))
            continue
        if k in fixtures and not floors and not purpose and "P" in own and not _says_it_is_a_floor([title]) and not _typical_unnamed(title):
            nothing = why_nothing(p, fixture_rows) if fixture_rows is not None else None       # what the step DID, when it is known
            if nothing:
                put(p, NAMED, nothing, "uncounted")
            else:
                put(p, USED, "plumbing fixtures are counted by the floor each drawing on it is titled for", "by_drawing")
            continue
        why = TF.floor_reason(title) if not info["levels"] else None
        if floor_plan and (K.part_why(p) or K.coverage_of(title) == "partial"):
            why = K.part_why(p)
        elif not floors and not why and (re.search(r"names no (?:level|floor)", refused.get(k) or "")
                                         or (re.search(r"\b(PLANS?|LAYOUTS?)\b", up) and not _word_in_the_way(title))):
            why = "its title names no floor"
        elif floor_plan and not why and "M" in own and not refused.get(k):
            why = "no architectural plan is used under its number, and it is read only beside one"
        put(p, NAMED, (None if why else _say_why(refused.get(k))) or f"titled {p.get('sheet_title')!r}: {why or _word_in_the_way(title) or 'no step reads it'}", "unused")

    # ── what each trade has a used plan for, one drawing set at a time ─────
    cov = {tk: _covered([e for e in out if tk in sets_of.get(e["key"], ())], partner, levels, tk,
                        {e["key"] for e in out if tk in own_sets.get(e["key"], ())}) for tk, _ps in tracks}
    gaps: List[Dict[str, Any]] = []
    for tk, c in cov.items():
        for t, have in sorted(c["covers"].items()):
            # a sheet of its own that says so is named already, and a roof sheet that is not used speaks for what stands on the roof
            named = {f for e in out if (e["group"] == NAMED or tk in e["not_in"]) and t in (e["own"] or ()) and tk in sets_of.get(e["key"], ())
                     for f in set(e["floors"]) | set(_named_floors(e["page"].get("sheet_title")))
                     | (partner.get(e["key"], set()) if e["step"] == "floor" else set())}
            named |= c["told"][t] | (_ON_THE_ROOF if "roof" in named else set())
            short = [f for f in _missing(c, t) if not _has(named, f)]
            if have and t not in c["floorless"] and short:
                gaps.append({"track": tk, "trade": t, "floors": short, "roof": "roof" in have, "elsewhere": {
                    f: e["name"] for f in short for e in reversed(out) if e["group"] == USED and t in (e["own"] or ())
                    and e["key"] in sets_of and tk not in sets_of[e["key"]] and f in _levels([e["page"].get("sheet_title")])}})

    for e in later:
        if e["floors"] and e["own"] and not _says_it_is_a_floor(_candidates(e["page"])) and all(
                set(e["floors"]) <= cov[tk]["covers"][t] for t in e["own"] for tk in sets_of[e["key"]]):
            e.update(group=ASIDE, what=e.get("aside") or "another plan of a floor whose floor plan is used", step=None)

    # ── a second set of floor plans, numbered another way ──────────────────
    systems: Dict[str, List[str]] = {}
    for e in out:
        num = str(e["page"].get("sheet_number") or "").strip()
        for t in (e["own"] or ()) if num and e["group"] == USED else ():
            systems.setdefault(t, []).append(num)
    other: Dict[Tuple[str, str], List[dict]] = {}
    for e in out:
        num = str(e["page"].get("sheet_number") or "").strip()
        up = TF.readable(e["page"].get("sheet_title")).upper()
        if e["group"] == USED or e["key"] not in sets_of or not num or not e["own"] or len(e["own"]) != 1 or e["step"] == "paper" \
                or not re.search(_FLOOR_PLAN, up) or any(re.search(rx, up) for rx, _s in _PURPOSE + _DOCUMENT):
            continue
        t = next(iter(e["own"]))
        if systems.get(t) and _shape(num) not in {_shape(n) for n in systems[t]}:
            other.setdefault((t, _shape(num)), []).append(e)
    for (t, _s), found in other.items():
        if len(found) < 2:
            continue
        said = (f"A second set of floor plans ({_span([e['name'] for e in found])}) is in the files. The numbers come "
                f"from {_span(systems[t])}. Is that the right set?")
        for e in found:
            e.update(group=NAMED, what=said, step="second")

    # ── which totals each named sheet may leave short, in each set it is in ─
    for e in out:
        e["short"] = {tk: _short(e, cov[tk]) if not e["not_in"] or tk in e["not_in"] else [] for tk in sets_of.get(e["key"], ())}
        e["trades"] = sorted({t for ts in e["short"].values() for t in ts})
        if e["step"] in ("by_drawing", "uncounted"):
            e["only"] = "fixtures"
        elif not e["trades"] and any(_below_the_run(e, cov[tk]) for tk in e["short"]):
            e.update(only="stacks", trades=["P"], short={tk: ["P"] * _below_the_run(e, cov[tk]) for tk in e["short"]})
    return out, gaps


def ledger(pages: Iterable[dict], tracks: Optional[Sequence[Tuple[str, List[dict]]]] = None,
           levels: Sequence[str] = ()) -> List[Dict[str, Any]]:
    return read(pages, tracks, levels)[0]


def _word_in_the_way(title: str) -> Optional[str]:
    """The word that keeps a title from being a floor's plan ("LOT", "SECTION"), said as the reason when nothing else is."""
    from lib import plan_sheet_kind as K
    m = K._NOT_A_PLAN.search(K.R._TAX_LOT.sub(" ", title))
    return f"its title says {m.group(0).upper()}, so it is not shown to be a floor's plan" if m else None


def _an(word: str) -> str:
    return ("an " if word[:1] in "aeiou" else "a ") + word
