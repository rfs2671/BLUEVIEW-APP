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
from collections import Counter, defaultdict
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
    """Of several plans of the SAME floor, the ones to use: the plain floor plan, else the construction plan, else the partition plan, else the
    dimension plan. Two of the same kind both stay (nothing says which one)."""
    best = min((work_rank(p.get("sheet_title")) for p in plans), default=0)
    return [p for p in plans if work_rank(p.get("sheet_title")) == best]


def numbered_level(level: Any) -> Optional[int]:
    """2 for "2", "FLOOR_2", "LEVEL_2" and "level_2"; None for a level without a number."""
    m = re.fullmatch(r"(?:FLOOR_|LEVEL_)?(\d+)", str(level).strip().upper())
    return int(m.group(1)) if m else None


def one_numbering(job: Any, titles: Iterable[Any]) -> Any:
    """`job` as it is, or, when the set numbers EVERY floor as LEVEL n and none as nTH FLOOR, a copy in which LEVEL n is floor n in every level,
    floor key and title (the title keeps its printed words). A set that uses both keeps them apart: LEVEL 2 may be the first floor there."""
    from lib import plan_title_floors as TF
    fams = {t.split("_")[0] for x in titles for t in floors_of(x) if t.split("_")[0] in ("FLOOR", "LEVEL")}
    if fams != {"LEVEL"}:
        return job
    seen: Dict[int, Any] = {}
    keep: List[Any] = []                   # the originals stay alive while their ids are used

    def word(k: Any, v: str) -> str:
        if k in ("sheet_title", "title"):
            return v + TF.COUNTS_IN_LEVELS if v and not v.endswith(TF.COUNTS_IN_LEVELS) and any(t.startswith("LEVEL_") for t in floors_of(v)) else v
        if len(v) > 200 or "EVEL_" not in v and "evel_" not in v:
            return v
        return re.sub(r"\blevel_(\d+)\b", r"\1", re.sub(r"\bLEVEL_(\d+)\b", r"FLOOR_\1", v))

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
                out[walk(a) if isinstance(a, (str, tuple)) else a] = walk(b, a)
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
    cands = preferred(plain or cands)
    if not cands:
        return None, ("; ".join(why_not) if why_not else f"no {discipline} plan is titled {want.lower()}")
    if for_items and len(cands) > 1:
        return None, f"{len(cands)} plans are titled {want.lower()}: " + ", ".join(str(p.get("sheet_number")) for p in cands)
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


class Series:
    """THE NUMBERS OF PAIRED PLANS (the check that catches a wrong title): the sheets of one series stand the same number of sheets from
    their architect's plans. One plan drawn for floors 4 to 6 takes one number where the other set takes three: when the very next numbers
    are other plans it stands for each floor it names in the count, and when they are left free the numbers count as they are."""

    def __init__(self, pages: Iterable[dict]):
        self.more: Dict[Tuple[str, str], Dict[int, int]] = {}
        used: Dict[Tuple[str, str], Dict[int, List[str]]] = {}
        for p in pages or ():
            pn, lv = plan_number(p.get("sheet_number")), floors_of(p.get("sheet_title"))
            if pn and lv and _PLAN_WORD.search(str(p.get("sheet_title") or "")):
                for d in disciplines_of(p):
                    used.setdefault((d, pn[0]), {})[pn[1]] = _numbered(lv)
        for key, nums in used.items():
            alone = {v[0] for v in nums.values() if len(v) == 1}                     # a floor with a plan of its own needs no second number
            size = {s: len([f for f in v if f not in alone]) for s, v in nums.items() if len(v) > 1}
            self.more[key] = {s: n - 1 for s, n in size.items() if n > 1 and any(s < t < s + n for t in nums)}

    def _at(self, sheet: dict, level: Optional[str]) -> Optional[Tuple[int, int, int]]:
        """(number, number with the earlier plans of several floors counted out, this floor's place on its own plan)."""
        pn = plan_number(sheet.get("sheet_number"))
        if not pn:
            return None
        lv = _numbered(floors_of(sheet.get("sheet_title")))
        d = next(iter(disciplines_of(sheet)), "")
        on = lv.index(level) if level in lv else 0
        return pn[1], pn[1] + sum(n for s, n in self.more.get((d, pn[0]), {}).items() if s < pn[1]), on

    def check(self, pairs: Sequence[Tuple[dict, dict]]) -> Tuple[Optional[int], List[Optional[int]], List[bool]]:
        """(the set's offset or None, each pair's offset in the counting chosen, whether each pair holds it) for [(sheet, architect's sheet)]."""
        raw, out = [], []
        for o, a in pairs:
            lo, la = _numbered(floors_of(o.get("sheet_title"))), _numbered(floors_of(a.get("sheet_title")))
            lv = lo[0] if len(lo) == 1 else la[0] if len(la) == 1 else None
            x, y = self._at(o, lv), self._at(a, lv)
            raw.append(None if not x or not y else x[0] + x[2] - y[0] - y[2])      # a number is kept for each floor of a plan drawn once
            out.append(None if not x or not y else x[1] + x[2] - y[1] - y[2])

        def most(v):
            c = Counter(t for t in v if t is not None)
            k, n = c.most_common(1)[0] if c else (None, 0)
            return (k, n) if 2 * n > len(v) else (None, 0)
        s, r = most(out)[0], most(raw)[0]
        if s is not None or r is None:
            return s, out, [s is not None and v == s for v in out]
        return r, raw, [r is not None and v == r for v in raw]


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
    w = [("floor " + l[6:]) if l.startswith("FLOOR_") else ("level " + l[6:]) if l.startswith("LEVEL_") else l.lower() for l in levels]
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
        best = min((work_rank(p.get("sheet_title")) for p, _ in plain or items), default=0)
        keep = [(p, i) for p, i in plain or items if work_rank(p.get("sheet_title")) == best]
        out[fl] = [p for p, _ in keep]
        aside = [p for p, i in items if (p, i) not in keep]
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
