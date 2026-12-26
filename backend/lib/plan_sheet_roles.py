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

ROLE_MECHANICAL, ROLE_ARCHITECTURAL = "mechanical", "architectural"

# ── discipline ─────────────────────────────────────────────────────────────

#: the letters a sheet number starts with -> discipline. Two-letter prefixes
#: first: SD-005 (sprinkler) is not an S (structural) sheet.
_NUMBER_PREFIX = (("SP", "SP"), ("SD", "SP"), ("FA", "FA"), ("EN", "GN"), ("EL", "EL"),
                  ("AR", "A"), ("ME", "M"), ("MH", "M"), ("PL", "P"), ("ST", "S"),
                  ("A", "A"), ("M", "M"), ("P", "P"), ("S", "S"), ("E", "E"),
                  ("G", "G"), ("Z", "Z"), ("T", "G"), ("H", "M"), ("F", "FA"),
                  ("L", "L"), ("C", "C"))
_NUM = re.compile(r"^([A-Z]{1,3})\s*[-.]?\s*\d", re.I)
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
    r"UNIT\s+PLANS?|SITE|PLOT|SURVEY|ZONING|LIFE\s+SAFETY|EGRESS|DEMOLITION|DEMO|"
    r"FINISH(ES)?|FURNITURE|COVER|INDEX|ENERGY|ADA|ACCESSIBILITY|ISOMETRIC|HEIGHT|"
    r"DEDUCTIONS?|FLOOR\s+AREA|LOT|COVERAGE|GRIDLINES?|RENDERS?|UNDERGROUND)\b", re.I)
_PLAN_WORD = re.compile(r"\bPLANS?\b", re.I)

# ── levels ─────────────────────────────────────────────────────────────────

_ORD_WORDS = {"FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4, "FIFTH": 5, "SIXTH": 6,
              "SEVENTH": 7, "EIGHTH": 8, "NINTH": 9, "TENTH": 10, "ELEVENTH": 11,
              "TWELFTH": 12}
_ORD = r"(?:(?P<w>" + "|".join(_ORD_WORDS) + r")|(?P<n>\d{1,2})\s*(?:ST|ND|RD|TH))"
_ORD_RE = re.compile(r"\b" + _ORD + r"\b", re.I)
_RANGE_RE = re.compile(
    r"\b" + _ORD.replace("?P<w>", "?P<w1>").replace("?P<n>", "?P<n1>")
    + r"\s*(?:FLOORS?|FLRS?\.?|FL\.?|LEVELS?)?\s*(?:TO|THRU|THROUGH|-|–)\s*"
    + _ORD.replace("?P<w>", "?P<w2>").replace("?P<n>", "?P<n2>") + r"\b", re.I)
_NAMED = (("roof", re.compile(r"\bROOF\b", re.I)),
          ("mezzanine", re.compile(r"\bMEZZ(ANINE)?\b", re.I)),
          ("cellar", re.compile(r"\b(CELLAR|BASEMENT|UNDERGROUND|SUB-?CELLAR)\b", re.I)),
          ("penthouse", re.compile(r"\bPENTHOUSE\b", re.I)),
          ("bulkhead", re.compile(r"\bBULKHEAD\b", re.I)))
_TYPICAL = re.compile(r"\b(TYP\.?|TYPICAL)\b", re.I)
_BELOW = re.compile(r"\b(UNDERGROUND|CELLAR|BASEMENT)\b", re.I)


def _n(m, w="w", n="n") -> Optional[int]:
    if m.group(w):
        return _ORD_WORDS[m.group(w).upper()]
    return int(m.group(n)) if m.group(n) else None


def title_levels(title: Optional[str]) -> List[str]:
    """The levels a sheet title names, as sorted strings ("1", "2", ..,
    "cellar", "mezzanine", "penthouse", "roof", "bulkhead"); [] when it names
    none. "FIRST UNDERGROUND FLOOR" is the cellar, not floor 1."""
    t = str(title or "")
    below = bool(_BELOW.search(t))
    got = set()
    spans = []
    for m in _RANGE_RE.finditer(t):
        a, b = _n(m, "w1", "n1"), _n(m, "w2", "n2")
        if a and b and 0 < a <= b <= 40:
            got |= {str(k) for k in range(a, b + 1)}
            spans.append(m.span())
    for m in _ORD_RE.finditer(t):
        if any(s <= m.start() < e for s, e in spans):
            continue
        k = _n(m)
        if k and not below:
            got.add(str(k))
    for key, rx in _NAMED:
        if rx.search(t):
            got.add(key)
    nums = sorted((k for k in got if k.isdigit()), key=int)
    return nums + sorted(k for k in got if not k.isdigit())


def several_plans(title: Optional[str]) -> bool:
    """The title names a plan for each of its floors ("FIRST AND SECOND FLOOR PLANS", "FIRST FLOOR PLAN & SECOND FLOOR
    PLAN"), not one plan that stands for all of them ("3RD, 4TH AND 5TH FLOOR PLAN", "3RD THRU 6TH FLOOR PLANS")."""
    t = str(title or "")
    return len(title_levels(t)) > 1 and not _RANGE_RE.search(t) and not _TYPICAL.search(t) \
        and (len(_PLAN_WORD.findall(t)) > 1 or bool(re.search(r"\bPLANS\b", t, re.I)))


#: a title that says its plan is another floor's too, and floors given by bare numbers
_AND_OTHERS = re.compile(r"\b(?:TYP|TYPICAL|SIM|SIMILAR|SAME|ALSO)\b\.?", re.I)
_BARE_RANGE = re.compile(r"(?<![\d/.\-])\d{1,2}\s*(?:-|–|,|&|\bTO\b|\bTHRU\b|\bTHROUGH\b|\bAND\b)\s*\d{1,2}(?![\d/.'\"\-])", re.I)
_BARE_NUMBER = re.compile(r"(?<![\d/.\-])\b\d{1,2}\b(?![\d/.'\"\-])")
_BARE_FLOORS = re.compile(r"\bFLOORS?\s+\d{1,2}\b|" + _BARE_RANGE.pattern, re.I)


def more_floors(title: Optional[str]) -> bool:
    """The title gives its plan to floors that were not read from it ("2ND FLOOR PLAN (TYP. FOR 3-6)", "2ND FLOOR PLAN -
    TYPICAL"): the floors it does name are fewer than the plan is for. "3RD THRU 6TH FLOOR PLAN (TYPICAL)" names them all."""
    t = str(title or "")
    levels = title_levels(t)
    names, rest = [lv for lv in levels if lv.isdigit()], _ORD_RE.sub(" ", t)
    if not names:
        return bool(not levels and _TYPICAL.search(t) and re.search(r"\bFLOORS?\b", t, re.I))
    return bool(_BARE_FLOORS.search(rest) or _AND_OTHERS.search(t) and (len(names) < 2 or _BARE_NUMBER.search(rest)))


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


def classify_sheet(page: Dict[str, Any]) -> Dict[str, Any]:
    """{"discipline": "A"|"M"|.. or None, "plan": bool, "levels": [...],
    "typical": bool, "why": str}. `why` names each reading's source, and is
    stored on the row the pass writes for the sheet."""
    num = str(page.get("sheet_number") or "").strip()
    title = str(page.get("sheet_title") or "").strip()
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
    is_plan = bool(title) and not _NOT_A_PLAN.search(title) and bool(word or bare_level)
    if _NOT_A_PLAN.search(title):
        why.append(f"not a plan of a level: title word {_NOT_A_PLAN.search(title).group(0).upper()!r}")
    elif is_plan:
        why.append("plan: title says PLAN" if word else "plan: bare level title")
    else:
        why.append("not a plan: the title names no plan or level" if title else "no title printed")
    if is_plan:
        why.append(f"levels {levels or 'none'} from the title {title!r}")
    return {"discipline": disc, "plan": is_plan, "levels": levels,
            "typical": bool(_TYPICAL.search(title)), "why": "; ".join(why)}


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
                          "level": level, "typical": info["typical"], "why": info["why"]}
    if bbox is not None:
        q["viewport_bbox"] = [float(v) for v in bbox]
    return q


# ── generic pairing ────────────────────────────────────────────────────────

def pair_generic(pages: Iterable[Dict[str, Any]], role_a: str = ROLE_ARCHITECTURAL,
                 role_m: str = ROLE_MECHANICAL) -> Dict[str, Any]:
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
    pages = list(pages)
    infos = [(p, classify_sheet(p)) for p in pages]
    arch = [(p, i) for p, i in infos if i["plan"] and i["discipline"] == "A"]
    mech = [(p, i) for p, i in infos if i["plan"] and i["discipline"] == "M"]
    unknown = [(p, i) for p, i in infos if i["plan"] and i["discipline"] not in ("A", "M")
               and i["discipline"] is None]
    taken: Dict[str, int] = {}
    for p, _i in arch:
        n = str(p.get("sheet_number") or "").strip()
        taken[n] = taken.get(n, 0) + 1
    refused: List[Tuple[dict, str, str]] = []
    arch_only: List[dict] = []
    multi: List[dict] = []
    # one level, one architectural plan
    claim: Dict[str, List[int]] = {}
    for k, (_p, i) in enumerate(arch):
        for lv in i["levels"]:
            claim.setdefault(lv, []).append(k)
    for k, (p, i) in enumerate(arch):
        label = plan_label(p, taken)
        if not i["levels"]:
            refused.append((_with(p, label, i),
                            f"{label} ({p.get('sheet_title')}) is an architectural plan whose title "
                            f"names no level: it cannot be told from another floor [{i['why']}]",
                            role_a))
            continue
        clash = sorted({lv for lv in i["levels"] if len(claim[lv]) > 1})
        if clash:
            others = sorted({str(arch[j][0].get("sheet_number")) + f" p{arch[j][0].get('page_number')}"
                             for lv in clash for j in claim[lv] if j != k})
            refused.append((_with(p, label, i),
                            f"{label}: level {', '.join(clash)} is claimed by more than one "
                            f"architectural plan ({', '.join(others)}): ambiguous, none is picked "
                            f"[{i['why']}]", role_a))
            continue
        q = _with(p, label, i, level=i["levels"][0] if len(i["levels"]) == 1 else None)
        (multi if len(i["levels"]) > 1 else arch_only).append(q)
    unpaired: List[dict] = []
    for p, i in mech:
        label = str(p.get("sheet_number") or "").strip() or f"{p.get('file_name')} p{p.get('page_number')}"
        if not i["levels"]:
            # No floor named: nothing says which floor its symbols are on, or
            # that they are on one - refused by name, as before.
            refused.append((p, f"{label} ({p.get('sheet_title') or 'untitled'}) looks like a mechanical plan "
                               "but its title names no floor: it cannot be told from another floor "
                               f"[{i['why']}]", role_m))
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
        q = _with(p, label, i, level=i["levels"][0] if len(i["levels"]) == 1 else None)
        q["generic_numbering"] = True
        q["sheet_scope_why"] = (f"{label} is numbered outside the M-1xx.yy plan series, so it is read by its "
                                "printed floor title and has no architectural partner by number; placing its "
                                "symbols in an apartment needs this sheet's verified scale and a proven "
                                "registration, which are not assumed")
        unpaired.append(q)
    for p, i in unknown:
        label = str(p.get("sheet_number") or "").strip() or f"{p.get('file_name')} p{p.get('page_number')}"
        refused.append((p, f"{label} ({p.get('sheet_title')}) is titled as a plan but its discipline "
                           f"cannot be read [{i['why']}]", role_m))
    return {"pairs": [], "refused": refused, "unpaired_mech": unpaired, "arch_only": arch_only,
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
    if sorted(got) != sorted(levels):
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
