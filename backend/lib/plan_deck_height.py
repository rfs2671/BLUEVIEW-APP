"""HOW TALL ARE THE FULL-HEIGHT WALLS? THE STRUCTURAL PLANS SETTLE THE SLAB; A PERSON ANSWERS ONLY WHAT THEY CANNOT
(Roy, 2026-12-18: "Show the 2 options and receive an answer ..."; UPDATED 2026-12-21: "to get genuine slab thickness
need st plan since its superstructure, and thatll be a contridiction in one place its 8" slab the other is 8.5".")

THE 2026-12-21 RULING, WHICH REPLACES THE PER-FLOOR CHOICE WHERE THE STRUCTURAL PLANS PRINT THE SLAB
  * The slab is superstructure: the STRUCTURAL framing plan that names a level decides that level's slab thickness
    ("SLAB THICKNESS AT FLOOR, U.O.N.: 8""; a title such as "5TH-7TH FLOOR FRAMING PLAN" covers each floor it names).
    The deck height is the printed floor-to-floor less that slab, labelled "worked out from the drawings", with the
    section sheet and the structural sheet cited. NOBODY IS ASKED.
  * The architect's floor assembly may print another thickness (8.5"): that is not a choice for a person, it is a
    CONTRADICTION IN THE DRAWINGS, listed by lib.plan_disagree.slab_findings, and the app uses the structural figure.
  * PROOF RULE (lib.plan_extract tiers: "vision_read ... lowest, never a value"; an OCR read has nothing to catch a
    misread digit): a structural note read from a PICTURE (vision_read, ocr_*) never settles a floor by itself.
    Where such a note is all there is, the floor is asked (once for all floors with the same options), and a
    person's pick that AGREES with the picture-read figure is the second source that lets it stand.
  * A stored pick is never deleted, changed or contradicted silently: equal to the structural result -> the
    structural result is used and the pick stays on record; different -> BOTH are shown and the floor is asked,
    and until it is answered no wall square feet are made for that floor.
  * A structural plan that also prints a different thickness at one place ("10" THK. SLAB" ...) is said so: its
    general figure is not claimed for that place.
  * Floors with no structural figure the app could read are asked ONCE per group of floors that offer the same
    heights ("Same slab on floors 1, 4, 5 and 6?"), not once per floor.

THE RULINGS THIS STANDS ON (2026-12-15, still binding)
  * Wall SF is NEVER computed from floor-to-floor alone.
  * Sheetrock height is the ceiling height per wall type; full-height and rated types go to the
    underside of the deck per the wall-type legend.
  * No free-typed height. The person PICKS one of the drawings' own options.
So: no set prints a ceiling height, and a ceiling-height wall stays refused ("the drawings print no
ceiling height"). ONLY a wall type whose printed assembly says SLAB TO UNDERSIDE OF DECK (a full-height
type) is asked about, because the drawings themselves bound that wall: the slab below, the deck above.

WHAT IS ASKED, PER FLOOR. The printed floor-to-floor of the floor (the level marks of the section,
lib.plan_floor_to_floor) less each DISTINCT thickness the set prints for the slab ABOVE that floor:

        deck height  =  floor to floor  -  slab thickness

Each candidate cites its figures and sheets: 9'-8" (10'-4" floor to floor, 8" slab per S-202.00).
One candidate is still asked - nobody is auto-accepted. A floor with no printed thickness for its slab
above is NOT asked (nothing to offer); it says why, and its wall SF stays refused.

WHICH FLOORS. Every storey interval the section prints (1st to 2nd, ..., the roof up to the bulkhead),
never a pit or datum. Floors are asked ONE PER NAMED FLOOR: the question never says "same for 5, 6, 7"
unless somebody tells the app so, because the drawings do not (a typical-floor sheet counts floors, it
does not equate their heights).

THE ANSWER. A pick (one of the offered heights) or "not sure" (the floor stays refused). Each answer keeps
who gave it, their role and the date, and the exact offered options: when the drawings change the options
change, the answer is kept but no longer applied, and the floor is asked again.

THE SQUARE FEET (only after a pick; never before; never a default):
    framing wall area  = wall LF x the picked height
    sheetrock          = wall LF x the picked height x (board layers on side 1 + on side 2, as the assembly prints
                         them): ONE number, the arithmetic shown in its note
labelled "height picked by <name> from the drawings' options". A wall with no measured length says
"waiting for wall lengths" - the question can still be answered.

Pure: no database, no network, no PDF.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from fractions import Fraction
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_floor_to_floor as f2f
from lib.plan_dates import local_day
from lib.plan_text import one_trade

COLLECTION = "plan_deck_height_answers"

PICK, NOT_SURE = "pick", "not_sure"
ANSWERS = (PICK, NOT_SURE)
SPLIT = "split"          # "These floors are different": ask each floor of a grouped question on its own
UNSURE = "unsure"      # "Not sure" where the screen also has "No": nothing is turned down
NO = "no"              # what a row's `tapped` holds for the No button (else NOT_SURE or SPLIT); a pick has no `tapped`
SPLIT_WORDS = "These floors are different"

#: the reason a ceiling-height wall stays refused (ruling 2026-12-15)
NO_CEILING_HEIGHT = "the drawings print no ceiling height"
#: the line a measured-LF-less floor says
WAITING = "waiting for wall lengths"

ROLE_NAMES = {"admin": "Admin", "owner": "Owner", "pm": "Project Manager", "sm": "Site Manager"}

# ── the wall types that run slab to deck ────────────────────────────────────

#: "SLAB TO UNDERSIDE OF DECK", "FLOOR TO UNDERSIDE OF DECK", "... TO DECK ABOVE": a wall the drawing itself runs to the
#: structure above. A ceiling board (a layer "UNDERSIDE OF DECK" with no "slab to") is a ceiling, not a wall.
FULL_HEIGHT = re.compile(
    r"(?:SLAB|FLOOR)\s+TO\s+(?:THE\s+)?(?:UNDERSIDE\s+OF\s+(?:THE\s+)?(?:DECK|SLAB|STRUCTURE|FLOOR|ROOF)"
    r"|(?:DECK|STRUCTURE)\s+ABOVE)", re.I)
_LAYERS = re.compile(r"\b(\d+|ONE|TWO|THREE|FOUR)\s+LAYERS?\s+OF\s+(\d+/\d+|\d+)\s*[\"”]", re.I)
_WORDS = {"ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4}
_EACH_SIDE = re.compile(r"\bEACH\s+SIDE\b|\bBOTH\s+SIDES\b", re.I)
_TAG = re.compile(r"^(?:P|W|WT|PT|S|F)\d{1,2}[A-Z]?$")
_HEADER = re.compile(r"\b(?:ASSEMBLY|WALL)\b", re.I)
_WALLISH_SHEET = re.compile(r"WALL|PARTITION", re.I)
#: A DETAIL that labels the head of a partition "BOTTOM OF SLAB" draws it full height. The label, then the partition's own
#: title under it in the same column: never a ceiling, a concrete wall or a slab edge.
_TO_SLAB = re.compile(r"\bBOTTOM\s+OF\s+(?:THE\s+)?(?:CONC(?:RETE|\.)?\s+)?SLAB\b", re.I)
_DETAIL_SHEET = re.compile(r"WALL|PARTITION|DETAIL", re.I)
_DETAIL_TITLE = re.compile(r"\b(?:PARTITION|WALL)S?\b", re.I)
_DETAIL_NOT = re.compile(r"CEILING|SHEAR|CONCRETE|MASONRY(?!\s+EQUIVALENT)|\bCMU\b|BLOCK|SECTION|EDGE|FOUNDATION|PARAPET|EXTERIOR|TO\s+BE|FOLLOWS|:|\bSEE\b", re.I)
#: how far under its "BOTTOM OF SLAB" label a detail's title is drawn, and how far to the side it may start
_DETAIL_DROP_PT, _DETAIL_ASIDE_PT, _DETAIL_TEXT_PT = 450.0, 100.0, 130.0


def _detail_types(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The partition details whose head is labelled "BOTTOM OF SLAB", one entry per titled detail."""
    by_page: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        if r.get("record_type") == "text" and _box(r) and _DETAIL_SHEET.search(str(r.get("sheet_title") or "")):
            by_page.setdefault(str(r.get("page_id")), []).append(r)
    out: List[Dict[str, Any]] = []
    for rs in by_page.values():
        titles = [r for r in rs if _DETAIL_TITLE.search(_q(r)) and not _DETAIL_NOT.search(_q(r)) and len(_q(r)) < 90
                  and _q(r).upper() == _q(r)]
        seen = set()
        for r in rs:
            if not _TO_SLAB.search(_q(r)) or FULL_HEIGHT.search(_q(r)):
                continue
            bx = _box(r)
            under = [t for t in titles if 0 < _box(t)[1] - bx[1] < _DETAIL_DROP_PT and abs(_box(t)[0] - bx[0]) < _DETAIL_ASIDE_PT]
            if not under:
                continue
            head = min(under, key=lambda t: (_box(t)[1] - bx[1], abs(_box(t)[0] - bx[0])))
            hb = _box(head)
            if (round(hb[0]), round(hb[1])) in seen:
                continue
            seen.add((round(hb[0]), round(hb[1])))
            text = [_q(t) for t in sorted(rs, key=lambda t: _box(t)[1])
                    if 0 < _box(t)[1] - hb[1] < _DETAIL_TEXT_PT and abs(_box(t)[0] - hb[0]) < _DETAIL_ASIDE_PT / 2]
            layer = next((x for x in text if _LAYERS.search(x)), "")
            m = _LAYERS.search(layer)
            n = (int(m.group(1)) if m.group(1).isdigit() else _WORDS[m.group(1).upper()]) if m else None
            each = bool(_EACH_SIDE.search(layer))
            out.append({"sheet": r.get("sheet_number"), "title": _q(head), "tags": [], "layers_per_side": n, "each_side": each,
                        "layers_side1": n, "layers_side2": (n if each else 0) if n else None,
                        "quote": " | ".join(x for x in (_q(r), _q(head), layer) if x),
                        "page_id": r.get("page_id"), "page_number": r.get("page_number"), "file_id": r.get("file_id"),
                        "file_hash": r.get("file_hash"), "sheet_title": r.get("sheet_title")})
    return out


def _box(r: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    b = r.get("bbox")
    try:
        return (float(b[0]), float(b[1]), float(b[2]), float(b[3])) if b and len(b) == 4 else None
    except (TypeError, ValueError):
        return None


def _q(r: Dict[str, Any]) -> str:
    return re.sub(r"\s+", " ", str(r.get("quote") or "").replace("\u2033", '"').replace("''", '"').replace("\u2019\u2019", '"')).strip()


def full_height_types(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The wall types whose printed assembly runs SLAB TO UNDERSIDE OF DECK, read from the text-layer rows
    of the wall-type legend sheets (a sheet titled for walls or partitions). One entry per printed
    assembly:  {sheet, title, tags, layers_per_side, each_side, quote, page_id, page_number, file_id}.
    `tags` are the type tags the legend draws beside it (P1A, P1B ...) - found by position, and [] where
    the legend draws none (the entry is then named by its title). Never a type read off a wall plan."""
    rows = [r for r in records if (r.get("source") in (None, "text_layer") or r.get("tier") == "text_layer")
            and r.get("read_by") != "vision"]
    out: List[Dict[str, Any]] = []
    seen = set()
    by_page: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        if _WALLISH_SHEET.search(str(r.get("sheet_title") or "")):
            by_page.setdefault(str(r.get("page_id")), []).append(r)
    for pid, rs in by_page.items():
        headers = [r for r in rs if r.get("record_type") == "text" and _box(r) and _HEADER.search(_q(r))
                   and _q(r).upper() == _q(r) and len(_q(r)) < 90 and FULL_HEIGHT.search(_q(r)) is None
                   and not re.search(r"\d\s*\"", _q(r)[:6])]
        tags = [r for r in rs if r.get("record_type") == "text" and _box(r) and _TAG.match(_q(r))]
        for r in rs:
            q, bx = _q(r), _box(r)
            if r.get("record_type") != "text" or bx is None or not FULL_HEIGHT.search(q):
                continue
            key = (pid, round(bx[0]), round(bx[1]))
            if key in seen:
                continue
            seen.add(key)
            m = _LAYERS.search(q)
            n = None
            if m:
                n = int(m.group(1)) if m.group(1).isdigit() else _WORDS[m.group(1).upper()]
            title = ""
            above = [h for h in headers if _box(h)[1] < bx[1] and bx[1] - _box(h)[1] < 420]
            if above:
                top = max(_box(h)[1] for h in above)
                band = [h for h in above if abs(_box(h)[1] - top) < 30]
                cx = bx[0] + 58.0
                h = min(band, key=lambda h: abs((_box(h)[0] + _box(h)[2]) / 2 - cx))
                title = _q(h)
            near = sorted({_q(t) for t in tags
                           if bx[0] - 95 <= _box(t)[0] <= bx[0] - 45 and 0 < _box(t)[1] - bx[1] < 420})
            each = bool(_EACH_SIDE.search(q))
            out.append({"sheet": r.get("sheet_number"), "title": title, "tags": near, "layers_per_side": n,
                        "each_side": each,
                        #: the board the assembly prints on each face, as printed: "2 LAYER ... EACH SIDE" is 2 and 2;
                        #: a face the assembly prints no board for counts 0
                        "layers_side1": n, "layers_side2": (n if each else 0) if n else None, "quote": q,
                        "page_id": r.get("page_id"), "page_number": r.get("page_number"),
                        "file_id": r.get("file_id"), "file_hash": r.get("file_hash"),
                        "sheet_title": r.get("sheet_title")})
    have = {(t["page_id"], t["title"]) for t in out}
    out += [t for t in _detail_types(rows) if (t["page_id"], t["title"]) not in have]
    return sorted(out, key=lambda t: (str(t["sheet"]), t["title"], t["tags"]))


# ── the slab above a floor ──────────────────────────────────────────────────

#: a thickness as a drawing prints it: 8, 8.5, 8 1/2, 8-1/2, 8½, 8 ½, 1/2 (never the tail of a longer figure: 5/8" is five
#: eighths, not 8). Every pattern below that reads a thickness builds on this one fragment.
_VULGAR = {"¼": Fraction(1, 4), "½": Fraction(1, 2), "¾": Fraction(3, 4), "⅓": Fraction(1, 3), "⅔": Fraction(2, 3),
           "⅛": Fraction(1, 8), "⅜": Fraction(3, 8), "⅝": Fraction(5, 8), "⅞": Fraction(7, 8)}
_VG = "[" + "".join(_VULGAR) + "]"
#: written with the characters themselves, not \\uXXXX escapes: this pattern is also sent to MongoDB's PCRE (retrieval_regex)
#: ... or feet and inches as ONE figure: 1'-2", 0'-8", 10'-4 1/2" (the feet part is never dropped)
_FT = r"(?:(?<![\d/.¼½¾⅓⅔⅛⅜⅝⅞])\d+\s*['’]\s*-?\s*)?"
NUMBER = (_FT + r"(?<![\d/.¼½¾⅓⅔⅛⅜⅝⅞])(?:\d+(?:\.\d+)?(?:\s*-?\s*(?:\d+/\d+|" + _VG + r"))?|\d+/\d+|" + _VG + r")")
_NUM = "(" + NUMBER + ")"
_NOTE = re.compile(r"SLAB\s+THICKNE[A-Z]*\.?\s*(?:AT\s+(?P<at>FLOOR|ROOF))?\s*,?\s*(?:(?P<uon>U\.?O\.?N\.?)|TYP\.?)?\s*[:=]?\s*(?P<n>" + NUMBER + r")\s*[\"”]", re.I)
#: BROAD retrieval, NARROW parsing: any record that puts SLAB / DECK / TOPPING next to THICK(NESS) / THK is fetched whether or not a
#: template can read it; a structural record with a digit that no reader took is asked, never dropped
_SLAB_THICK = re.compile(r"(?:SLAB|DECK|TOPPING)[^|]{0,60}(?:THICK|THK)|(?:THICK|THK)[^|]{0,60}(?:SLAB|DECK|TOPPING)", re.I)
#: a thickness printed for part of a structural plan: '10" THK. SLAB', '10" THICK CONCRETE SLAB'
_LOCAL = re.compile(_NUM + r"\s*[\"”]\s*(?:THK\.?|THICK\b)", re.I)
_FIRE = re.compile(r"FIRE\s+RATING:\s*(\d+)\s*(?:HR|HOUR)", re.I)
_UL = re.compile(r"UL\s+DESIGN\s*(?:NO\.?|#)\s*([A-Z]{1,2}\d{2,4})", re.I)
_FLOOR_TYPE = re.compile(r"FLOOR\s+TYPE:\s*(.*?)\s*(?:\||DESCRIPTION:|$)", re.I)
_DESC = re.compile(r"DESCRIPTION:\s*(.*?)(?:\||$)", re.I)
_SLAB_TOTAL = re.compile(_NUM + r"\s*[\"”]\s*(?:TOTAL|OVERALL)\s+(?:CONCRETE\s+)?SLAB", re.I)
_SLAB_IN = re.compile(_NUM + r"\s*[\"”]\s*(?:IN-?CAST\s+)?(?:MONOLITHIC\s+)?(?:CONCRETE\s+)?SLAB(?!\s+(?:SAND|EDGE|TO\b))", re.I)
_DETAIL_SLAB = re.compile(_NUM + r"\s*[\"”]\s*(?:IN-?CAST\s+MONOLITHIC\s+SLAB|THICK\s+ON\s+SITE-?POURED\s+CONCRETE\s+SLAB)", re.I)
_SL_TAG = re.compile(r"\bSL-?(\d)\b", re.I)


def _kind_of_type(text: str) -> str:
    """floor | roof for an assembly that can be placed on an upper floor's slab; "" for slab-on-grade and for a type
    that names a place (above open area, exterior, balcony ...) - nothing in the set says which floor that is."""
    t = text.upper()
    if re.search(r"ON[\s-]*GRADE|BELOW\s+GRADE|\bSOG\b", t):
        return ""
    if "ROOF" in t:
        return "roof"
    if "FLOOR" in t and not re.search(r"ABOVE|OPEN\s+AREA|EXTERIOR|BALCON|GARAGE|PARKING|CELLAR|TERRACE|ENTRY|LOBBY", t):
        return "floor"
    return ""



def is_structural_sheet(r: Dict[str, Any]) -> bool:
    """Whether a record is on a STRUCTURAL sheet: its classified discipline (set-health / page index), else the discipline the
    drafter's sheet-number prefix names. Never the floor title: an architectural floor plan titled for a floor is not a
    structural plan of that floor."""
    from lib.plan_text import discipline_from_sheet_number
    d = str(r.get("discipline") or "").strip()
    if d and d.lower() != "other":
        return d.upper() == "ST"
    return discipline_from_sheet_number(str(r.get("sheet_number") or "")) == "ST"


def storey_intervals(levels: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The storeys of a floor-to-floor read, as build_questions and the disagreement list both see them: a pit or datum is not a
    storey, except that the BASE PLANE is the ground floor (FLOOR_1) when the section marks no 1st floor of its own."""
    out: List[Dict[str, Any]] = []
    ivs = (levels or {}).get("intervals") or []
    has_first = any(i.get("from_token") == "FLOOR_1" for i in ivs)
    for iv in ivs:
        if str(iv.get("from") or "").upper() in f2f.NOT_A_STOREY:
            if str(iv["from"]).upper() in ("BASE PLANE", "BASEPLANE") and not has_first:
                iv = dict(iv, from_token="FLOOR_1")
                has_first = True
            else:
                continue
        out.append(iv)
    return out


# ── what a sheet's title scopes: the ONE shared parser (lib.plan_title_floors), for structural notes and architect notes alike ──

from lib import plan_title_floors as TF  # noqa: E402


_FOUNDATION_KIND = frozenset({"FOUNDATION", "FOUNDATIONS", "FOOTING", "FOOTINGS", "FTG", "MAT", "MATS"})
_FOUNDATION_ALSO = frozenset({"PLAN", "PLANS", "SLAB", "PILE", "PILES", "CAP", "CAPS", "AND", "PART", "OF"})


def is_foundation_title(title: Any) -> bool:
    """A foundation, mat or footing plan, by a closed list: every word of the title is known ("FOUNDATION PLAN", "MAT SLAB PLAN
    PART 1 OF 2"). A title that says anything else (a floor, an unknown abbreviation) is not one: the app cannot tell."""
    words = re.findall(r"[A-Z]+|\d+", str(title or "").upper().replace("&", " AND "))
    return bool(_FOUNDATION_KIND & set(words)) and all(
        w in _FOUNDATION_KIND or w in _FOUNDATION_ALSO or (w.isdigit() and i and words[i - 1] in ("PART", "OF"))
        for i, w in enumerate(words))


def _covers(tokens: Sequence[str], to_token: str, lowest: bool) -> bool:
    return "*" in tokens or to_token in tokens


def is_floor_plan(title: Any) -> bool:
    """A floor or framing PLAN by its title: not a general-notes, detail, schedule or section sheet, and not a foundation."""
    try:
        return not is_foundation_title(title) and (TF.sheet_role(str(title or "")) == "plan" or TF.parse(title)["status"] == "typical")
    except Exception:                                           # noqa: BLE001
        return False


def _slab_levels_named(title: Any) -> List[str]:
    """Every level a title names, as the slab questions count them: an elevator's or stair's own bulkhead asks the bulkhead's
    slab question, as it always has."""
    return list(dict.fromkeys("BULKHEAD" if t in ("ELEVATOR_BULKHEAD", "STAIR_BULKHEAD") else t for t in TF.tokens_of(title)))


def slab_tokens_of_title(title: str) -> List[str]:
    """The slab levels a title names: FLOOR_n ascending, then ROOF, then BULKHEAD; [] unless the title is fully read. A level
    of its own (MEZZANINE, CELLAR, BASEMENT_1 ...) is named by the parser but is no storey a slab question covers."""
    return [t for t in _slab_levels_named(title) if t.startswith("FLOOR_") or t in ("ROOF", "BULKHEAD")]


def _kind_of_sheet(title: str) -> str:
    """floor | roof | bulkhead from the levels the shared parser reads out of the title (never a substring of it)."""
    p = TF.parse(title)
    toks = slab_tokens_of_title(title)
    if "BULKHEAD" in toks:
        return "bulkhead"
    if "ROOF" in toks:
        return "roof"
    if toks or p["status"] == "typical" or any(t.startswith("LEVEL_") for t in TF.tokens_of(title)):
        return "floor"
    t = str(title or "").upper()
    return "floor" if "FRAMING" in t else ""


def _inch(text: Any) -> Optional[Fraction]:
    """ONE safe reader of a printed figure, used at every call site: the inches, or None when it is not a figure (a zero denominator,
    unreadable text). It never raises."""
    try:
        return _inch_raw(text)
    except (ZeroDivisionError, ValueError, TypeError, OverflowError):
        return None


def _inch_raw(text: str) -> Fraction:
    """A printed thickness as inches: 8, 8.5, 8 1/2, 8-1/2, 8½, 1/2, and feet-inches as one figure (1'-2" = 14, 0'-8" = 8).
    Sixteenths at the finest, as the drawings print."""
    t = re.sub(r"\s+", " ", str(text)).strip()
    feet = Fraction(0)
    mf = re.match(r"(\d+)\s*['’]\s*-?\s*(.*)$", t)
    if mf:
        feet, t = Fraction(int(mf.group(1)) * 12), mf.group(2).strip()
        if not t:
            return feet
    m = re.fullmatch(r"(\d+(?:\.\d+)?)?\s*-?\s*(?:(\d+)/(\d+)|(" + _VG + r"))?", t)
    if not m or not any(m.groups()):
        return feet + Fraction(t).limit_denominator(16)
    whole = Fraction(m.group(1)) if m.group(1) else Fraction(0)
    if m.group(2):
        whole += Fraction(int(m.group(2)), int(m.group(3)))
    elif m.group(4):
        whole += _VULGAR[m.group(4)]
    return (feet + whole).limit_denominator(16)


#: a slab is at least an inch: a figure under that is a board or a bar (5/8" gypsum, 1/2" plywood), never a slab
MIN_SLAB_INCHES = Fraction(1)
#: a transfer slab of 54-72" is real, so there is no cap where the figure is KEYED as a thickness ("SLAB THICKNESS ...: 54""). A
#: figure read only from a word beside it ('10'-4 1/2" SLAB' in an assembly line, a detail callout) is a slab up to six feet and a
#: height (a floor-to-floor, a ceiling) beyond: nothing in those forms says it is a thickness.
MAX_UNKEYED_INCHES = Fraction(72)      # the same ceiling for a keyed figure: over six feet is not a slab thickness

#: a slab poured on metal deck. A figure that mentions a deck settles ONLY in the two explicit forms, each of which prints the
#: total: 'X" TOTAL ...' or 'X" (T" ON D" DECK)' where T + D = X (cross-checked). Any other mention of a deck in the figure's own
#: clause means ASK, showing the note: the figure may be the topping or the total and nothing here can tell. A deck named in
#: another clause (". SEE NOTES ... ROOF DECK", "(... AT BULKHEAD)") does not belong to this figure and discards nothing.
_TOTAL_RX = re.compile(r"\s*(?:TOTAL|OVERALL)\b", re.I)
_PAREN_RX = re.compile(r"\s*\(\s*(?P<top>" + NUMBER + r")\s*[\"”]\s*[A-Z.\-/ ]{0,24}?\bON\s+(?:A\s+)?(?P<deck>" + NUMBER
                       + r")\s*[\"”]\s*[A-Z.\-/ ]{0,30}?\bDECK\b[^()]*\)", re.I)
_OTHER_SCOPE = re.compile(r"\([^()]*\b(?:AT|@)\s+(?:THE\s+)?(?:BULKHEAD|ROOF|ELEVATOR|STAIR|PENTHOUSE|PARAPET|MECH)[^()]*\)", re.I)
_CLAUSE_END = re.compile(r"\||;|\bSEE\b|\.(?:\s|$)", re.I)
_NOT_A_DECK = re.compile(r"\bNO\s+(?:METAL\s+)?DECK\b|\bROOF\s+DECK\b|\bDECK\s+(?:ABOVE|BELOW)\b", re.I)


#: a structural thickness NOTE settles only when the rest of its clause matches a CLOSED template: nothing, or only the concrete-
#: type words below; or 'TOTAL (T" ON D" DECK)' with T + D = the figure. Anything else (TOPPING, DECK, ROOF DECK, DECKING, MTL. DK.,
#: OVERALL, SEE, a semicolon, a brand name ...) means ask, with the note shown.
_NOTE_KEY = re.compile(r"SLAB\s+THICKNE", re.I)
_NOTE_FILLER = re.compile(r"\b(?:N\.?\s?W\.?\s?C?|L\.?\s?W\.?\s?C?|CONC(?:RETE)?|NORMAL|LIGHT|WEIGHT|WT)\b\.?", re.I)
#: the drawing's own callout printed after a note ("... 8" 1 S-202.00": a detail number and its sheet): a sheet number is not a clause
_NOTE_CALLOUT = re.compile(r"(?<![A-Z0-9/])(?:\d{1,2}\s*/\s*S|\d{1,2}\s+S)-\d{1,3}(?:\.\d{1,2})?(?![A-Z0-9])")
#: what may stand BEFORE the first "SLAB THICKNESS" of a record: nothing, or a note number ("5.", "NOTE 3:", "GENERAL NOTES: 5.")
_ZERO_DEN = re.compile(r"\d\s*/\s*0+(?![\d.])")
#: the same note written as a sentence, '2. SLAB SHALL BE 8" THICK U.O.N.'. Only this whole shape is a head.
_NOTE_SHALL = re.compile(r"SLAB\s+SHALL\s+BE\s+(?P<n>" + NUMBER + r")\s*[\"”]\s*THICK(?:NESS)?\b\s*,?\s*(?P<uon>U\.?O\.?N\.?)?(?P<at>(?!x)x)?", re.I)
_NOTE_HEAD = re.compile(r"SLAB\s+THICKNE|SLAB\s+SHALL\s+BE\s+(?=" + NUMBER + r"\s*[\"”]\s*THICK)", re.I)
_OWN_HEAD = re.compile(r"\b(?:STAIRS?|RAMP|LANDINGS?|PIT)\s+$|(?<![\d./])\d\s*/\s*\d{1,2}\s+OF\s+(?:THE\s+)?$", re.I)      # (or "1/3 OF SLAB THICKNESS")
#: THE ACCOUNTING VOCABULARY. Every number a slab/deck/thickness record prints is either a figure (read, or asked) or consumed by ONE of
#: these anchored tokens, each a whole printed form with its own shape ("GRADE 60", "#5@12" O.C.", "6000 PSI", "f'c = 4000", "ASTM A615",
#: "SEE DETAIL 5", "S-202.00"). A bare "C 12", "#8", "10.", "(10)", "TYPE 10", "NOTE 10", "DETAIL 8"" is NOT one: it asks. The first list
#: is valid beside a thickness head; the second adds the forms a record with no thickness phrase may carry (a scale, an elevation, a
#: board, a stair's own slab). A note number counts only at the very start of a record (or after a cell bar), before text.
#: what follows a number that makes it a FIGURE, never a label: an inch mark or an inch / millimetre unit
_UNIT = r"(?:[\"\u201d\u2033]|''|-?\s*(?:INCH(?:ES)?\b|IN\b|MM\b))"
_NF_HEAD = [(r_, re.compile(p_, re.I)) for r_, p_ in (
    ("a steel grade", r"\b(?:GRADE|GR)\.?\s*\d{2}\b"),
    ("a bar size with its spacing", r"#\s*\d{1,2}\s*@\s*\d+(?:\.\d+)?\s*(?:[\"\u201d]|\bIN\b)?\s*(?:[O0]\.?\s*C\.?|EA\b\.?)"),
    ("a bar size with its count", r"#\s*\d{1,2}\s+(?:BARS?|REBARS?|DOWELS?)\b"),
    ("a bar spacing", r"@\s*\d+(?:\.\d+)?\s*[\"\u201d]?\s*(?:[O0]\.?\s*C\.?|EA\b\.?)"),
    ("a strength or load with its unit", r"\b\d[\d,]*(?:\.\d+)?\s*(?:PSI|KSI|PCF|PSF|KIPS?|LBS?)\b"),
    ("a concrete or steel strength (f'c = n)", r"\bF\s*[\'\u2019]?\s*[CYU]\s*=\s*\d[\d,]*(?:\.\d+)?"),
    ("a standard (ASTM / ACI ...)", r"\b(?:ASTM|ACI|AISC|AWS|CRSI)\s*[A-Z]?-?\s*\d+[\w.\-]*(?:\s*,\s*(?:TABLE|SECTION|SEC\.?)\s*[\d.]+)?"),
    ("a detail callout (n/S-501)", r"\b\d+\s*/\s*[A-Z]{1,3}-?\d+(?:\.\d+)?\b"),
    ("a reference to a detail or note", r"\b(?:SEE|REFER\s+TO|PER)\s+(?:DETAIL|DTL|SHEET|NOTE|NOTES|PLAN|SECTION)\s*#?\s*\d{1,2}\b(?!\s*[\"\u201d]|\s*-?\s*(?:INCH|IN\b|MM\b|CM\b))"),
    ("a detail bubble beside its sheet", r"(?<![A-Z0-9/])\d{1,2}\s+[A-Z]{1,2}-\d{3}(?:\.\d{1,2})?(?![\d\"\u201d])"),
    ("a sheet with its detail bubble after it", r"(?<![A-Z0-9])[A-Z]{1,2}-\d{3}(?:\.\d{1,2})?\s+\d{1,2}\s*$"),
    ("a sheet number", r"(?<![A-Z0-9])[A-Z]{1,2}-\d{3}(?:\.\d{1,2})?(?![\d\"\u201d])"),
    ("a percentage", r"\b\d+(?:\.\d+)?\s*%"),
    ("the extractor's own table header", r"^\s*SCHEDULE\s+\d+\s*(?=\|)"),
    ("a sheet series", r"\b[A-Z]-\d+XX\b"),
    ("a drawing scale", r"\b\d+(?:\s+\d+/\d+|\s*/\s*\d+)?\s*[\"\u201d]\s*=\s*\d+['\u2019]\s*-?\s*\d*(?:\s*\d+/\d+)?[\"\u201d]?"),
    ("a steel thickness (mil / gauge)", r"\b\d+(?:\.\d+)?\s*(?:MILS?|GA|GAUGE|GAGE)\b"),
    ("a board or panel of another material", r"\b\d+(?:\s+\d+)?(?:\s*/\s*\d+)?\s*[\"\u201d]?\s*THICK\s+(?:DRAGONBOARD|GYP(?:SUM)?|GWB|PLYWOOD|SHEATHING|DENSGLASS|CEMENT\s+BOARD)\b"),
    ("a slab on grade", r"\b\d+(?:\.\d+)?\s*[\"\u201d]?\s*(?:THICK|THK\.?)\s+(?:SOG|S\.O\.G\.|SLAB[- ]ON[- ]GRADE)\b"),
    ("a rod or bar diameter", r"\b\d+(?:\s*/\s*\d+)?\s*[\"\u201d]?\s*[\u00d8\u2205\u2300]|\b\d+(?:\s*/\s*\d+)?\s*[\"\u201d]?\s*DIA(?:METER)?\b"),
    # WHAT ELSE A SLAB'S NOTES MEASURE (2026-12-26): each a whole printed form that says itself what it is, never a thickness of a slab
    ("a part of the slab's thickness", r"(?<![\d./])\d\s*/\s*\d{1,2}\s+OF\s+(?:THE\s+)?SLAB\s+THICKNE[A-Z]*"),
    ("a number of diameters", r"(?<![\d./])\d{1,2}\s*X\s+(?:THE\s+)?(?:OUTSIDE\s+)?DIAMETERS?\b"),
    ("a distance from something", r"\bWITHIN\s+" + NUMBER + r"\s*[\"\u201d]\s+OF\b"),
    ("a place in the pour", r"(?<![\d./])" + NUMBER + r"\s*[\"\u201d]\s+(?:CLEAR\s+)?FROM\s+(?:THE\s+)?(?:TOP|BOTTOM|EDGE|FACE)\s+OF\b"),
    ("a wire mesh", r"(?<![\d./])\d{1,2}\s*X\s*\d{1,2}\s*-?\s*W\s*\d+(?:\.\d+)?\s*X\s*W\s*\d+(?:\.\d+)?"),
    ("an equipment pad's own thickness", r"\bPADS?\s+SHALL\s+BE\s+" + NUMBER + r"\s*[\"\u201d]\s*(?:MIN(?:IMUM)?\b\.?\s*)?(?:IN\s+)?THICK(?:NESS)?\b"),
    ("a steel plate's size", r"(?<![\d./])" + NUMBER + r"\s*[\"\u201d]\s*(?:THK\.?|THICK)\s*X\s*" + NUMBER + r"\s*[\"\u201d]\s*(?:BRG\.?|BEARING|BASE|STEEL)\s*PLATE\b"),
    ("a width added to a beam's", r"\bWIDTH\s*\+\s*" + NUMBER + r"\s*[\"\u201d]"),
    ("the size of an opening", r"\b(?:OPENINGS?|OPNGS?\b\.?)\s+(?:(?:IS|ARE)\s+" + NUMBER + r"\s*(?:[\"\u201d]|MM\b)\s+OR\s+(?:LESS|SMALLER|LARGER|MORE)|(?:LESS|SMALLER|LARGER|GREATER)\s+THAN\s+" + NUMBER + r"\s*(?:[\"\u201d]|MM\b))"),
    ("a bar with its length", r"#\s*\d{1,2}\s*X\s*\d+['\u2019]\s*-\s*\d+(?:\s+\d+/\d+)?\s*[\"\u201d]"),
    ("a stair's, ramp's or pit's own slab", r"\b(?:STAIRS?|RAMP|LANDINGS?|PIT)\s+SLAB\s+THICKNE[A-Z]*\.?(?:\s*[:=]?\s*\d+(?:\.\d+)?(?:\s+\d+/\d+)?\s*[\"\u201d])?"),
)]
_NF_EXTRA = [(r_, re.compile(p_, re.I)) for r_, p_ in (
    ("an elevation", r"(?:\bEL(?:EV(?:ATION)?)?\b\.?|\bT\.?\s*/\s*[A-Z]+\b\.?|\bT\.O\.\s*[A-Z]+\b\.?)\s*[=:]?\s*[+\-]?\s*(?:\d+['\u2019]\s*(?:-\s*\d+(?:\s+\d+/\d+|\.\d+)?[\"\u201d]?)?|\d+\.\d+\s*['\u2019](?!\s*-?\s*\d))"),
    ("an elevation's datum", r"\bN[AG]VD\s*(?:OF\s+)?(?:19)?\d{2}\b"),
    # a length over six feet is no slab thickness (MAX_UNKEYED_INCHES); a shorter feet-inch length in a slab note IS a figure
    ("a length over six feet", r"(?<![\d.])(?:[7-9]|[1-9]\d+)['\u2019]\s*(?:-\s*\d+(?:\s+\d+/\d+|\.\d+)?[\"\u201d]?)?"),
    ("a table, schedule or detail label", r"\b(?:TABLE|SCHEDULE|FIGURE|FIG|DETAIL|DTL|SHEET|NOTE|NOTES|TYPE)\s*#?\s*\d+(?:\.\d+)*\b(?![\d.]*\s*" + _UNIT + r")"),
    ("an angle", r"\b\d+\s*\u00b0"),
    ("an ordinal", r"\b\d{1,2}(?:ST|ND|RD|TH)\b"),
    ("a span fraction (D/2, L/3)", r"(?<![A-Z0-9/])[DL]\s*/\s*\d{1,3}\b(?!\s*" + _UNIT + r")"),
)]
#: a note number that heads a record ("5.", "NOTE 3:", "GENERAL NOTES: 5.", "2.1.3.") followed by text: counted only at the very start
_NF_NOTE_NO = re.compile(r"^\s*(?:(?:GENERAL\s+)?NOTES?\s*\d{0,2}\s*[:.)-]?\s*)?(?:\d{1,2}(?:\.\d{1,2}){0,3}\s*[.:)]+\s+(?=[A-Z]))?", re.I)
#: THE CONCRETE OVER THE BARS: in a sentence whose subject is the cover (it names no thickness and no slab that "shall be"), a figure
#: standing "OF n"" after COVER, or "n" FOR <what it covers>"
_NF_COVER = re.compile(r"\bCONCRETE\s+COVER\b", re.I)
_NF_COVER_FIG = re.compile(r"\bCOVER\s+OF\s+" + NUMBER + r"\s*[\"\u201d]|(?<![\d./])" + NUMBER + r"\s*[\"\u201d]\s+FOR\s+(?:SLABS?|BEAMS?|WALLS?|COLUMNS?|FOOTINGS?|"
                           r"(?:#\s*\d{1,2}\s+)?BARS\b|ALL\s+CONCRETE\s+(?:PLACED|EXPOSED|CAST))", re.I)
#: A STAIR'S SLAB TABLE ("STAIR SLAB THICK. & REINF. FOR DIFF. NO. OF ..."): every figure in it is the stair's, while it names no other slab
_NF_STAIR_TABLE = re.compile(r"^\s*(?:\d{1,2}\s*[\u2014\u2013-]\s*)?STAIR\s+SLAB\s+(?:THICK(?:NESS)?|THK)\b\.?\s*(?:&|AND)\s*REINF", re.I)
_OTHER_SLAB = re.compile(r"SLAB|DECK|TOPPING|FLOOR|ROOF", re.I)
_NF_STAIR_T = re.compile(r"\bT\s*=\s*\d+(?:\.\d+)?\s*[\"\u201d]", re.I)


def _consume(text: str, extra: bool = False, lead: bool = False) -> Tuple[str, List[str]]:
    """(what is left of `text`, the reasons consumed): the anchored non-figure tokens are blanked out. `lead`: also the note number at the
    very start of the record."""
    t = str(text)
    why: List[str] = []
    if lead:
        m = _NF_NOTE_NO.match(t)
        if m and re.search(r"\d", m.group(0)) and not re.match(r"\s*" + _UNIT, t[m.end():], re.I):
            why.append("a note number")
            t = " " * m.end() + t[m.end():]
        t = re.sub(r"(?<=\|)\s*\d{1,2}(?:\.\d{1,2}){0,3}\s*[.:)]+\s+(?=[A-Z])", " ", t)
    if extra and re.search(r"\bSTAIRS?\b", t, re.I) and _NF_STAIR_T.search(t):
        why.append("a stair's own slab (t = n)")
        t = _NF_STAIR_T.sub(" ", t)
    m = _NF_STAIR_TABLE.match(t)
    if m and not _OTHER_SLAB.search(t[m.end():]):
        return " ", why + ["a stair's own slab table"]
    if _NF_COVER.search(t):
        said = [_NF_COVER_FIG.sub(" ", s) if _NF_COVER.search(s) and not re.search(r"THICK|THK|SLABS?\s+SHALL", s, re.I) else s
                for s in re.split(r"(?<=[A-Z\"\u201d]\.)(?=\s)", t)]
        if "".join(said) != t:
            why.append("the concrete cover over the bars")
            t = "".join(said)
    for r_, rx in (_NF_HEAD + (_NF_EXTRA if extra else [])):
        t2 = rx.sub(" ", t)
        if t2 != t:
            why.append(r_)
            t = t2
    return t, why


def _only_non_figures(after: str) -> bool:
    """True when every number in `after` belongs to the closed list of anchored non-dimension forms (so the head is only a label)."""
    return not re.search(r"[\d\u00bc\u00bd\u00be]", _consume(after)[0])


#: A record is ACCOUNTED FOR when it ends as a fact, an ask, or "not a slab figure" with a reason from the closed lists above. These decide
#: the third: a record that mentions SLAB / DECK / TOPPING / THK / THICK and a digit.
_SLABISH = re.compile(r"SLAB|DECK|TOPPING|\bTHK|THICK", re.I)
#: words that only LIST a record beside a floor's question (never make it ask by themselves): a precast plank, a fill
_SHOW_ONLY = re.compile(r"\bPLANKS?\b|\bFILL\b", re.I)
#: the shapes of a number that can BE a thickness: an inch mark / unit, a decimal or fraction, a number beside THK/THICK, "t = n"
_FIGURE_SHAPED = re.compile(r"\d\s*(?:[\"\u201d]|''|\bIN\b|\bINCH|\bMM\b|\bCM\b|\bTHK|\bTHICK)|\d\s*-?\s*(?:INCH|IN\b|MM\b)|=\s*\d|\d+\.\d|\d\s*/\s*\d|\b(?:THK|THICK\w*)\W{0,16}[\d\u00bc\u00bd\u00be]|\bT\s*=\s*\d|[\u00bc\u00bd\u00be]", re.I)
_DIGIT = re.compile(r"[\d\u00bc\u00bd\u00be]")


def account_text(q: str) -> Tuple[str, str]:
    """('figure', '') when the record prints a number that is not consumed by a known non-figure token, else ('non_figure', reason).
    A record with a thickness phrase (a SLAB THICKNESS head, a slab beside THICK/THK, a callout "n\" THK.", "n\" SLAB") is read STRICTLY:
    every digit must be consumed. Any other record that merely mentions slab / deck / topping (a legend, a detail title, a reinforcement
    note) asks only if what is left holds a number shaped like a thickness."""
    q = str(q or "")
    strict = bool(_NOTE_HEAD.search(q) or _SLAB_THICK.search(q) or _LOCAL.search(q) or _DETAIL_SLAB.search(q) or _SLAB_IN.search(q)
                  or _SLAB_TOTAL.search(q))
    left, why = _consume(q, extra=not strict, lead=True)
    if not _DIGIT.search(left):
        return "non_figure", "; ".join(dict.fromkeys(why)) or "no number"
    if strict or _FIGURE_SHAPED.search(left):
        return "figure", ""
    return "non_figure", "no number shaped like a thickness"


_QUOTES = {"\u2019": "'", "\u2018": "'", "\u2032": "'", "\u00b4": "'", "`": "'", "\u201c": '"', "\u201d": '"', "\u2033": '"'}


def norm_text(q: Any) -> str:
    """A record's full text with only its SPELLING made uniform: quote marks ('' is "), fractions as decimals, the dots and spaces of
    abbreviations, thousands commas, sheet number forms (S203 = S-203 = S-203.00). Nothing is dropped, cut or interpreted."""
    t = str(q or "").upper()
    for a_, b_ in _QUOTES.items():
        t = t.replace(a_, b_)
    t = t.replace("''", '"')
    t = re.sub(r"(\d)?\s*-?\s*(" + _VG + ")", lambda m: f"{m.group(1) or ''}{_dec(_VULGAR[m.group(2)])}" if m.group(1)
               else " " + f"0{_dec(_VULGAR[m.group(2)])}", t)
    t = re.sub(r"(?<![\d./])(?:(\d+)(?:\s*-\s*|\s+))?(\d{1,2})/(2|4|8|16)(?![\d/])",
               lambda m: f"{m.group(1) or 0}{_dec(Fraction(int(m.group(2)), int(m.group(3))))}" if int(m.group(2)) < int(m.group(3)) else m.group(0), t)
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)
    t = re.sub(r"(?<![A-Z0-9])(AR|ST|SK|S|A|M|P|E)(?:\s*-\s*)?(\d{3})(?:\.00)?(?![\d.])", r"\1-\2", t)
    t = re.sub(r"\.(?!\d)", " ", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\b([A-Z]) (?=[A-Z]\b)", r"\1", t)
    t = re.sub(r"(?<=\d) (?=[\"'])", "", t)
    t = re.sub(r" ?([@#=:,;|()\-/]) ?", r"\1", t)
    t = re.sub(r"(#\d{1,2}@\d+(?:\.\d+)?)\"", r"\1", t)
    return t.strip()


def _dec(x: Fraction) -> str:
    """the decimals of a fraction under one: 1/2 -> ".5" """
    return f"{float(x):.4f}".rstrip("0")[1:]


#: what follows a number that makes it a LENGTH: then no marker consumes it
_LEN = r"(?![\d.]*\s*(?:\"|'|-?\s*(?:INCH(?:ES)?\b|IN\b|MM\b|CM\b)))"
#: THE ONE RULE (2026-12-22): after normalizing, a number may be ignored only if it carries its own non-length marker. An inch figure
#: is never ignored (the spacing of a bar callout excepted), a bare number is never ignored. Everything else is listed on the question.
#: a drawing scale in its FULL printed form (1 1/2" = 1'-0"); anything less is a figure
_SCALE = re.compile(r"(?<![\d./])(?:\d+(?:\.\d+)?\s)?(?:\d+/)?\d+(?:\.\d+)?\"=\d+'-?\d+(?:\.\d+)?\"")
_MARKED = [re.compile(x) for x in (
    r"#\d{1,2}@\d+(?:\.\d+)?\"?(?:\s*(?:OC|EA|0 ?C)\b)?",          # a bar callout with its spacing ("0.C." is an O.C. misread, here only)
    r"#\s*\d{1,2}(?!\d)" + _LEN,                                                          # a bar size
    r"(?<![\d.])\d+(?:\.\d+)?\s*(?:PSI|KSI)\b",                                              # a strength
    r"(?<![\d.])\d+(?:\.\d+)?\s*%",                                                           # a percentage
    r"\bGR(?:ADE)?\s*(?:40|60|75|80)(?!\d)" + _LEN,                                        # a steel grade
    r"\bF'?[CY]=\d+(?:\.\d+)?" + _LEN,                                                       # f'c = , fy =
    r"(?<![\d.])\d+(?:ST|ND|RD|TH)(?![A-Z])",                                                    # an ordinal (1ST, 4TH)
    r"(?<![\d.])\d+(?:\.\d+)?(?:\u00b0|DEG(?:REES?)?(?![A-Z]))",                                   # an angle (90\u00b0, 45DEG)
    r"(?<![A-Z])ACI ?318-\d{2}(?!\d)" + _LEN,                                                        # the ACI code and its year
    r"(?<![A-Z])ASTM ?[A-Z]?\d+(?:\.\d+)*(?![\d/])" + _LEN,                                             # an ASTM standard (A615)
    r"(?<![A-Z])(?:ACI|AISC|NYC ?BC|BC|SECTION|TABLE|FIG|DETAIL) ?#? ?\d+(?:\.\d+)*(?![\d/])" + _LEN,     # a standard, section, table ...
    r"(?<![\d.])\d+(?:\.\d+){2,}(?![\d.])" + _LEN,                                                   # a reference with two dots or more
    r"(?<![A-Z0-9/])[A-Z]/\d(?![\d./])" + _LEN,                                                        # D/2, L/4
    r"(?<![A-Z])EL(?:EV(?:ATION)?)?[=:]? ?[+\-]? ?\d+\.\d+'(?! ?-? ?\d)",                                # an elevation in decimal feet
    r"(?<![A-Z])N[AG]VD ?(?:19)?\d{2}(?!\d)" + _LEN,                                                    # its datum
    r"(?<![A-Z])T/SLAB ?(?:(?:ELEV(?:ATION)?|EL) ?)?[=:]? ?[+\-] ?\d+'(?:-?\d+(?:\.\d+)?\"?)?",           # top of slab, signed, in feet
)]
#: a signed elevation (in feet, or in decimals): used only on a record that says it is an elevation
_SIGNED = [re.compile(r"(?<![0-9\"'])[+\-] ?\d+'(?:-?\d+(?:\.\d+)?\"?)?"), re.compile(r"(?<![0-9\"'])[+\-] ?\d+\.\d+(?![\d\"'])")]
_ELEVATION_SAID = re.compile(r"(?<![A-Z])(?:EL(?![A-Z])|ELEV|T\.\s?O(?![A-Z])|B\.\s?O(?![A-Z]))", re.I)
_THICK_SAID = re.compile(r"(?<![A-Z])(?:THK|THICK|DEPTH)", re.I)


def sheet_prefixes(sheets: Iterable[Any]) -> frozenset:
    """the letter prefixes of this set's own sheet numbers ("S", "A", "SOE"): only these make a "letters-number" a sheet or detail id"""
    out = set()
    for x in sheets or ():
        m = re.match(r"\s*([A-Z]{1,3})\s*-?\s*\d", one_trade(x).upper())
        if m:
            out.add(m.group(1))
    return frozenset(out)


def _sheet_marks(prefixes: Iterable[str]) -> List["re.Pattern"]:
    """a sheet or detail id, and a detail on a sheet ("3/S-501")"""
    alt = "|".join(sorted((re.escape(x) for x in prefixes or ()), key=lambda x: (-len(x), x)))
    if not alt:
        return []
    return [re.compile(r"(?<![A-Z0-9/])\d{1,2}/(?:" + alt + r")-\d{1,4}(?:\.\d{1,2})?(?!\d)" + _LEN),
            re.compile(r"(?<![A-Z0-9])(?:" + alt + r")-\d{1,4}(?:\.\d{1,2})?(?!\d)" + _LEN)]


def _strip_marked(q: Any, t: str, prefixes: Iterable[str]) -> str:
    """the normalized text `t` of `q` with everything that carries its own non-length marker blanked out. A signed number is an
    elevation only when the record says so (EL, ELEV, T.O., B.O.) and names no thickness or depth."""
    raw = str(q or "")
    marks = _sheet_marks(prefixes) + _MARKED
    if _ELEVATION_SAID.search(raw) and not _THICK_SAID.search(raw):
        marks = marks + _SIGNED
    for rx in marks:
        t = rx.sub(" ; ", t)
    return t


def unmarked_numbers(q: Any, scales: bool = True, prefixes: Iterable[str] = (), bubble_of: str = "") -> List[str]:
    """the numbers of a record that carry no non-length marker of their own, number words included: while there is one, the note is
    counted. A full drawing scale is a marker; `scales=False` keeps its numbers. `prefixes`: the set's sheet-number letters.
    `bubble_of`: a general or details sheet's own number, so a detail bubble printed before it is no figure."""
    t = norm_text(q)
    if bubble_of:
        t = re.sub(r"(?<![A-Z0-9/.\-#@])\d{1,2} (?=" + re.escape(norm_text(bubble_of)) + r"(?![\d.]))", " ; ", t)
    if scales:
        t = _SCALE.sub(" ", t)
    t = _strip_marked(q, t, prefixes)
    t = _NOT_A_COUNT.sub(" ", t)
    return re.findall(r"\d+(?:\.\d+)?", t) + [m.group(0) for m in _NUMBER_WORD.finditer(t)]


_UNITS_W = "ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE".split()
_TEENS_W = "TEN ELEVEN TWELVE THIRTEEN FOURTEEN FIFTEEN SIXTEEN SEVENTEEN EIGHTEEN NINETEEN".split()
_TENS_W = "TWENTY THIRTY FORTY FIFTY SIXTY SEVENTY EIGHTY NINETY".split()
_WORD_VALUE = dict({w: i for i, w in enumerate(_UNITS_W, 1)}, **{w: i for i, w in enumerate(_TEENS_W, 10)},
                   **{w: 10 * i for i, w in enumerate(_TENS_W, 2)})
#: a number written in words, one to ninety-nine
_WORDS_RX = (r"(?<![A-Z])(?:(?:" + "|".join(_TENS_W) + r")(?:[\s-]?(?:" + "|".join(_UNITS_W) + r"))?|"
             + "|".join(_TEENS_W + _UNITS_W) + r")(?![A-Z])")
_NUMBER_WORD = re.compile(_WORDS_RX, re.I)
#: an inch figure written in words: a figure like any other
_SPELLED = re.compile(_WORDS_RX + r"(?=[\s-]*INCH)", re.I)
#: "ONE WAY SLAB", "TWO-RUN STAIR": a kind of thing, not a count
_NOT_A_COUNT = re.compile(r"(?<![A-Z])(?:ONE|TWO)[\s-]+(?:WAY|RUN|SIDED?)(?![A-Z])", re.I)


def _word_value(w: str) -> float:
    w = w.upper()
    for tens in _TENS_W:
        if w.startswith(tens):
            rest = w[len(tens):].strip(" -")
            return float(_WORD_VALUE[tens] + (_WORD_VALUE.get(rest) or 0))
    return float(_WORD_VALUE[w])


def _table_rows(r: Dict[str, Any]) -> Optional[List[List[str]]]:
    """a table record's rows of non-empty cells (its column heads are the first), or None"""
    p = r.get("payload") or {}
    if not isinstance(p, dict) or not p.get("rows") and not p.get("columns"):
        return None
    heads = [str((c or {}).get("header") or "") if isinstance(c, dict) else str(c or "") for c in p.get("columns") or []]
    rows = [heads] + [list(x.values()) if isinstance(x, dict) else list(x or []) for x in p.get("rows") or []]
    return [c for c in ([str(v).strip() for v in row if str(v or "").strip()] for row in rows) if c] or None


def is_slab_record(r: Dict[str, Any]) -> bool:
    """a record the accounting covers: on a structural sheet, a SLAB THICKNESS head (with or without a figure) or any mention of slab / deck /
    topping / thickness that holds a digit"""
    q = _q(r)
    return bool(q) and (bool(_NOTE_HEAD.search(q)) or (bool(_SLABISH.search(q) or _SHOW_ONLY.search(q)) and bool(_DIGIT.search(q) or _SPELLED.search(q)))) and is_structural_sheet(r)


_CELLAR_FAMILY = frozenset({"CELLAR", "SUBCELLAR", "SUBBASEMENT", "BASEMENT"})
_ORD_WORD = {"FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4, "FIFTH": 5, "SIXTH": 6, "SEVENTH": 7, "EIGHTH": 8, "NINTH": 9, "TENTH": 10}


def named_levels(q: str) -> List[str]:
    """The levels a record's OWN text names ("AT 5TH FLOOR", "3RD-5TH FLOORS", "SECOND FLOOR", "ROOF", "BULKHEAD"), over-inclusive on purpose:
    a sheet that does not place a record is asked for these levels too."""
    t = re.sub(r"\s+", " ", str(q or "").upper())
    nums: set = set()
    if re.search(r"\bFLOORS?\b|\bFLRS?\b", t):
        ords = [int(x) for x in re.findall(r"\b(\d{1,2})\s*(?:ST|ND|RD|TH)\b", t)]
        ords += [_ORD_WORD[w] for w in re.findall(r"\b(FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)\b", t)]
        nums.update(ords)
        for a_, b_ in re.findall(r"\b(\d{1,2})\s*(?:ST|ND|RD|TH)?\s*(?:-|TO|THRU|THROUGH)\s*(\d{1,2})\s*(?:ST|ND|RD|TH)\b", t):
            if 0 < int(a_) <= int(b_) <= 99:
                nums.update(range(int(a_), int(b_) + 1))
        nums.update(int(x) for x in re.findall(r"\bFLOORS?\s*(\d{1,2})\b", t))
    out = [f"FLOOR_{n}" for n in sorted(nums) if 0 < n < 100]
    if re.search(r"\bROOF\b", t):
        out.append("ROOF")
    if re.search(r"\bBULKHEADS?\b|\bBULKEAD\b", t):
        out.append("BULKHEAD")
    return out


#: the words a GENERAL thickness head may carry: "SLAB THICKNESS AT FLOOR, U.O.N.:". Any other qualifier ("AT 5TH FLOOR", "AT CORE") names a place.
_GENERAL_HEAD = re.compile(r"SLAB\s+THICKNE[A-Z]*\.?\s*(?:AT\s+FLOOR)?\s*,?\s*(?:U\.?O\.?N\.?|TYP\.?)?\s*[:=]?\s*(?=$|\||SLAB\b|ALL\b|[A-Z]+\s+CONCRETE\b)", re.I)


def corroborated(q: str, page_facts: Sequence[Dict[str, Any]]) -> str:
    """Why a record that holds an unread figure or an empty head changes nothing, '' when it does: (1) it is a legend LABEL for the general
    thickness ("SLAB THICKNESS AT FLOOR, U.O.N.:") on a page whose general note was read WITH its figure; (2) every figure it prints is
    a figure the same page already gave as a fact (a legend column that repeats the note's 8")."""
    if not page_facts:
        return ""
    if re.search(r"\bDECK|\bDK\b|COMPOSITE|TOPPING", q, re.I):
        return ""                                   # a slab on a deck: the same figure may be the topping alone, so it is asked
    heads = [m.start() for m in _NOTE_HEAD.finditer(q) if not _OWN_HEAD.search(q[:m.start()])]
    if heads and not read_notes(q) and any(str(f.get("needle") or "").upper().startswith("SLAB THICKNE") for f in page_facts):
        if all(_GENERAL_HEAD.match(q[a_:]) or _GENERAL_HEAD.match(re.sub(r"^.*?(?=SLAB\s+THICKNE)", "", q[a_:], flags=re.S)) for a_ in heads):
            return "a legend label of the general thickness note, read with its figure on this page"
    left, _w = _consume(q, lead=True)
    have = {Fraction(f["inches"]) for f in page_facts}
    figs = []
    for m in re.finditer(r"(" + NUMBER + r")\s*[\"\u201d]", left):
        v = _inch(m.group(1))
        figs.append(v)
    rest = re.sub(r"(" + NUMBER + r")\s*[\"\u201d]", " ", left)
    if figs and all(v is not None and v in have for v in figs) and not _DIGIT.search(rest):
        return "every figure it prints is a figure this page gave as a fact"
    return ""


def _is_label_head(q: str) -> bool:
    """a record whose SLAB THICKNESS head prints no figure of its own (only non-figures, or nothing): its figure may be in another row"""
    return any(not _OWN_HEAD.search(q[:m.start()]) for m in _NOTE_HEAD.finditer(q)) and not read_notes(q)


def label_head_pages(rows: Iterable[Dict[str, Any]]) -> List[Any]:
    """The pages that hold a structural record whose SLAB THICKNESS head prints no figure: a caller fetches the rows beside them."""
    return sorted({r.get("page_id") for r in rows if r.get("page_id") is not None and is_structural_sheet(r) and _is_label_head(_q(r))},
                  key=str)


def _beside(head: Dict[str, Any], other: Dict[str, Any]) -> bool:
    """`other` stands on the head's row to its right, or in the column box just under it"""
    a, b = _box(head), _box(other)
    if a is None or b is None:
        return False
    h = max(a[3] - a[1], 1.0)
    w = max(a[2] - a[0], 1.0)
    if abs((b[1] + b[3]) / 2 - (a[1] + a[3]) / 2) < 0.8 * h and a[2] - 5 <= b[0] <= a[2] + 4 * w:
        return True
    return a[3] - 0.6 * h <= b[1] <= a[3] + 3 * h and b[0] <= a[2] + 0.5 * w and b[2] >= a[0] - 0.5 * w


#: a number standing directly in the head's value slot ("SLAB THICKNESS: 10", "... AT FLOOR, U.O.N.: 8.5"): the template cannot read it
_VALUE_SLOT = re.compile(r"^[A-Z]*\.?\s*(?:AT\s+[A-Z]+)?\s*,?\s*(?:U\.?O\.?N\.?|TYP\.?)?\s*[:=\-]?\s*\(?\s*(?:\d|[\u00bc\u00bd\u00be])", re.I)
_NOTE_PREFIX = re.compile(r"\s*(?:(?:GENERAL\s+)?NOTES?\s*\d{0,2}\s*[:.)-]?\s*)?(?:\d{1,2}\s*[.:)]\s*)?\s*", re.I)
_NOTE_TOTAL = re.compile(r"\s*(?P<tot>TOTAL\s*)?\(?\s*(?:(?P<top>" + NUMBER + r")\s*[\"\u201d]\s*(?:[A-Z.]+\s+){0,3}?)?ON\s+(?P<deck>" + NUMBER
                         + r")\s*[\"\u201d]\s*(?:[A-Z.]+\s+){0,3}?DECK\s*\)?\s*\.?\s*$", re.I)


def _note_reading(text: str, end: int, inches: Fraction):
    """None (the figure is the slab: the clause after it is empty, concrete-type words or the drawing's own detail callout),
    ("sum", {...}) for an explicit total, else ("ask", None). `text` is ONE clause: a '|' inside it, or anything else, is asked."""
    tail = str(text)[end:]
    if "|" in tail:
        return ("ask", None)
    m = _NOTE_TOTAL.match(tail)
    if m and (m.group("top") or m.group("tot")):
        deck = _inch(m.group("deck"))
        top = _inch(m.group("top")) if m.group("top") else Fraction(0)
        if deck is None or top is None:
            return ("ask", None)
        if m.group("top"):
            ok = abs((top + deck) - inches) <= Fraction(1, 16)
        else:                                        # "X" TOTAL ON D" DECK": the total is printed, the deck is printed
            top = inches - deck
            ok = deck < inches
        return ("sum", {"topping": float(top), "deck": float(deck)}) if ok else ("ask", None)
    if m:
        return ("ask", None)
    rest = _NOTE_FILLER.sub(" ", _NOTE_CALLOUT.sub(" ", tail))
    return None if not re.sub(r"[\s.,:()\-]+", "", rest) else ("ask", None)


def read_notes(q: str) -> List[Dict[str, Any]]:
    """EVERY 'SLAB THICKNESS' note a record prints, one reading each: {"at": None|"FLOOR"|"ROOF", "uon", "inches", "match", "comp"} with
    comp None (the figure is the slab), ("sum", ...), or ("ask", why) where why is "deck" (a deck/topping is named) or "note"
    (anything else, or text before the first note that is not a note number). A record whose clauses print different figures for the
    same level is asked as a whole."""
    q = str(q or "")
    heads = [m.start() for m in _NOTE_HEAD.finditer(q)]
    out: List[Dict[str, Any]] = []
    for k, a in enumerate(heads):
        if _OWN_HEAD.search(q[:a]):
            continue                          # "STAIR SLAB THICKNESS": a stair's own slab, never a floor's (the accounting names it)
        clause = q[a:(heads[k + 1] if k + 1 < len(heads) else len(q))]
        m = _NOTE.match(clause) or _NOTE_SHALL.match(clause)
        ask = "deck" if re.search(r"\bDECK|\bDK\b|TOPPING|COMPOSITE", clause, re.I) else "note"
        if not m:
            # a bare legend label has nothing numeric in its value slot; anything numeric after the head that the template does not
            # read ("AT 8TH FLOOR: 10"", "10 IN.", "(TYP.): 10"", "VARIES") makes the WHOLE record ask
            after = q[a + len(_NOTE_HEAD.match(clause).group(0)):]
            if _VALUE_SLOT.match(after) or not _only_non_figures(after):
                out.append({"at": None, "uon": False, "inches": None, "match": None, "comp": ("ask", "note"),
                            "reason": "a slab thickness note the template does not read"})
            continue
        if not out and not _NOTE_PREFIX.fullmatch(q[:a]):
            out.append({"at": None, "uon": False, "inches": None, "match": None, "comp": ("ask", ask)})
            continue
        inches = _inch(m.group("n"))
        if inches is None:
            out.append({"at": None, "uon": False, "inches": None, "match": None, "comp": ("ask", "note"),
                        "reason": "a fraction with a zero denominator is not a figure"})
            continue
        if inches < MIN_SLAB_INCHES:
            out.append({"at": None, "uon": False, "inches": inches, "match": None, "comp": ("ask", "note"),
                        "reason": "a figure under 1 in is not read as a slab"})
            continue
        comp = _note_reading(clause, m.end(), inches)
        if comp and comp[0] == "ask":
            comp = ("ask", ask)
        out.append({"at": (m.group("at") or "").upper() or None, "uon": bool(m.group("uon")), "inches": inches, "match": m, "comp": comp})
    return out


def _deck_reading(text: str, end: int, inches: Fraction):
    """What the clause after a thickness figure says about a deck: None (no deck: the figure is the slab), ("total", None) or
    ("sum", {"topping", "deck"}) (explicit forms: the figure IS the total), ("ask", None) (a deck is named and the total is not)."""
    tail = str(text)[end:end + 160]
    if _TOTAL_RX.match(tail):
        return ("total", None)
    m = _PAREN_RX.match(tail)
    if m:
        top, deck = _inch(m.group("top")), _inch(m.group("deck"))
        if top is None or deck is None:
            return ("ask", None)
        return ("sum", {"topping": float(top), "deck": float(deck)}) if abs((top + deck) - inches) <= Fraction(1, 16) else ("ask", None)
    tail = _OTHER_SCOPE.sub(" ", tail)
    clause = tail
    for cut in _CLAUSE_END.finditer(tail):
        word = re.search(r"([A-Za-z]*)$", tail[:cut.start()]).group(1)
        if cut.group(0).startswith(".") and 0 < len(word) <= 4:
            continue                      # "CONC.", "N.W.", "NWC.", "TYP.": an abbreviation, not the end of a clause
        clause = tail[:cut.start()]
        break
    clause = _NOT_A_DECK.sub(" ", clause)
    return ("ask", None) if re.search(r"\bDECK\b|\bCOMPOSITE\b", clause, re.I) else None


#: the lower part of a structural plan's notes box, where the slab notes sit under the reinforcement legend (measured on the
#: Bailey S-202/S-205 layout: the legend and rebar boxes fill the top two thirds of the ruled grid, the slab boxes the rest)
NOTES_ZONE_FROM = 0.67


#: what a retrieval of a project's records must fetch for the slab/height readers: built FROM the parsers' own patterns, so a
#: spelling a parser accepts can never be missing from what is retrieved (tests send every parser's phrases through it)
_RETRIEVAL_EXTRA = (r"UNDERSIDE\s+OF", r"REINFORCEMENT\s+LEGEND", r"\bPLATES?\b", r"\bMATS?\b", r"DEPTH",
                    r"\bCONC(?:RETE)?\.?\s*(?:FLR|FLOOR)")


def retrieval_regex() -> str:
    """One case-insensitive regex (Mongo / PCRE compatible) matching any record a slab or height parser reads."""
    return "|".join(p.pattern for p in (_NOTE, _NOTE_HEAD, _SLAB_THICK, _SLABISH, _SHOW_ONLY, _LOCAL, _FLOOR_TYPE, _DESC, _SLAB_IN, _DETAIL_SLAB, _SL_TAG, _SLAB_TOTAL, FULL_HEIGHT, _ELEV, _TO_SLAB)) + "|" + "|".join(_RETRIEVAL_EXTRA)


def legend_context_regex() -> str:
    """The other words of a wall-type legend or a slab-detail page that the readers use by POSITION (the legend's headers, the
    type tags drawn beside an assembly, the 'SL-n' label under a callout): fetched for the pages a trigger was found on, and
    only these - never every text line of the page, which on a big detail sheet runs to thousands."""
    return "|".join((_TAG.pattern, _HEADER.pattern, r"\bSL-?\d", _DETAIL_TITLE.pattern, _LAYERS.pattern))


def _notes_zones(rows: Sequence[Dict[str, Any]]) -> Dict[Any, Tuple[float, float, float, float]]:
    """{page_id: (x0, y0, x1, y1)}: where on the sheet the slab notes are, from the STORED position of the notes box's ruled
    grid (the schedule record that holds the reinforcement legend), never a guess from another page. Used only to zoom a
    picture on the note when the words are not in the sheet's text layer (a note drawn as strokes)."""
    out: Dict[Any, Tuple[float, float, float, float]] = {}
    for r in rows:
        bx = r.get("bbox")
        if r.get("record_type") != "schedule" or not bx or len(bx) != 4 or "REINFORCEMENT LEGEND" not in _q(r).upper():
            continue
        h = float(bx[3]) - float(bx[1])
        if h <= 0 or float(bx[2]) - float(bx[0]) > 420:
            continue
        out[r.get("page_id")] = (float(bx[0]) - 8, float(bx[1]) + NOTES_ZONE_FROM * h, float(bx[2]) + 8, float(bx[3]) + 8)
    return out


def slab_facts(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """slab_facts_ex without the notes it could not place."""
    return slab_facts_ex(records)[0]


def _reading_order(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Top to bottom, then left to right, whatever order the records came in. One line is a run of records whose middles
    are within half a text height of the one before (never a rounded coordinate, which 0.3 pt can flip)."""
    mid = lambda o: (_box(o)[1] + _box(o)[3]) / 2
    lines: List[List[Dict[str, Any]]] = []
    for o in sorted(rows, key=lambda o: (mid(o), _box(o)[0], _q(o))):
        h = max(_box(o)[3] - _box(o)[1], 1.0)
        if lines and mid(o) - mid(lines[-1][-1]) <= 0.5 * h:
            lines[-1].append(o)
        else:
            lines.append([o])
    return [o for line in lines for o in sorted(line, key=lambda o: (_box(o)[0], _q(o)))]


def _note_box_of(head: Dict[str, Any], others: Sequence[Dict[str, Any]], zone) -> List[Dict[str, Any]]:
    """Every record beside or below a head inside its own note box: the sheet's note column when the head stands in it, else
    whatever stands beside or under the head, or under one of those. This WIDE box is what the evidence and the list show;
    which figure is read is _value_rows()."""
    a = _box(head)
    h = max(a[3] - a[1], 1.0)
    boxed = _reading_order([o for o in others if o is not head and _box(o) is not None])
    inside = lambda b: zone[0] <= (b[0] + b[2]) / 2 <= zone[2] and zone[1] <= (b[1] + b[3]) / 2 <= zone[3]
    if zone and inside(a):
        return [o for o in boxed if inside(_box(o)) and _box(o)[1] >= a[1] - 0.8 * h]
    got, todo = [], [head]
    while todo:
        at = todo.pop(0)
        for o in boxed:
            if o not in got and _beside(at, o) and _box(o)[1] >= a[1] - 0.8 * h:
                got.append(o)
                todo.append(o)
    return _reading_order(got)


def _value_rows(head: Dict[str, Any], others: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The only records a head's figure is read from: what stands on the head's own line to its right, and the single line
    directly below it in the same column."""
    a = _box(head)
    h = max(a[3] - a[1], 1.0)
    w = max(a[2] - a[0], 1.0)
    mid = lambda b: (b[1] + b[3]) / 2
    boxed = [o for o in others if o is not head and _box(o) is not None]
    own = [o for o in boxed if abs(mid(_box(o)) - mid(a)) < 0.8 * h and a[2] - 5 <= _box(o)[0] <= a[2] + 4 * w]
    under = [o for o in boxed if o not in own and mid(_box(o)) - mid(a) >= 0.8 * h and _box(o)[1] <= a[3] + 3 * h
             and _box(o)[0] <= a[2] + 0.5 * w and _box(o)[2] >= a[0] - 0.5 * w]
    if under:
        top = min(mid(_box(o)) for o in under)
        under = [o for o in under if mid(_box(o)) - top <= 0.5 * h]
    return _reading_order(own + under)


def _away_from(head: Dict[str, Any], o: Dict[str, Any]) -> float:
    a, b = _box(head), _box(o)
    return max(0.0, b[0] - a[2], a[0] - b[2]) ** 2 + max(0.0, b[1] - a[3], a[1] - b[3]) ** 2


_BARE_VALUE = re.compile(r"^\s*\d+(?:\.\d+)?\s*$")


def _seen_figures(rows: Sequence[Dict[str, Any]], prefixes) -> List[Tuple[float, Dict[str, Any]]]:
    """(inches, record) of every distinct figure these records print that a slab could be"""
    out: Dict[float, Dict[str, Any]] = {}
    for o in rows:
        figs = thickness_figures(_q(o), prefixes)
        if _BARE_VALUE.match(_q(o)):
            figs = [float(_q(o))]
        for v in figs:
            if float(MIN_SLAB_INCHES) <= v <= float(MAX_UNKEYED_INCHES):
                out.setdefault(round(v, 3), o)
    return sorted(out.items(), key=lambda x: x[0])


def _join_label_heads(rows: List[Dict[str, Any]], neighbour_pages: Optional[Iterable[Any]]):
    """A SLAB THICKNESS head that prints no figure may print it in the rows beside it ("SLAB THICKNESS AT FLOOR, U.O.N.:" then
    '10"'). It is read only from _value_rows(), and only when exactly one figure stands there and reads as a plain note.
    Otherwise every figure seen there is made an option (a `seen_only` record: offered, never settled or proposed) and the
    floor is asked. When the head is not read, every figure-shaped row on the page goes with it into the evidence and the
    list; when it is, the rest of its note box does (`head_members`). A head with no position, or whose page was not fetched
    whole (`neighbour_pages`), asks. Returns (rows, {id(row): why it asks})."""
    fetched = None if neighbour_pages is None else set(neighbour_pages)
    by_page: Dict[Any, List[Dict[str, Any]]] = {}
    for r in rows:
        by_page.setdefault(r.get("page_id"), []).append(r)
    zones = _notes_zones(rows)
    prefixes = sheet_prefixes(r.get("sheet_number") for r in rows)
    figure_shaped = lambda o: bool(_DIGIT.search(_q(o))) and bool(_FIGURE_SHAPED.search(_consume(_q(o), extra=True, lead=True)[0]))
    out: List[Dict[str, Any]] = []
    force: Dict[int, str] = {}
    for r in rows:
        q = _q(r)
        if not (is_structural_sheet(r) and _is_label_head(q)):
            out.append(r)
            continue
        pg = r.get("page_id")
        page = [o for o in by_page.get(pg, []) if o is not r]
        anyfig = [o for o in page if figure_shaped(o)]
        anyfig = (_reading_order([o for o in anyfig if _box(o) is not None])
                  + sorted((o for o in anyfig if _box(o) is None), key=_q))
        unfetched = fetched is None or pg not in fetched
        if _box(r) is None:
            # no position: the row beside it cannot be found, so ANY figure-shaped row on the page may be its value
            new = dict(r, head_members=anyfig) if anyfig else r
            if anyfig or unfetched:
                force[id(new)] = "the head prints no figure and has no position on the sheet to find the row beside it"
            out.append(new)
            continue
        near = _note_box_of(r, page, zones.get(pg))
        value = _value_rows(r, page)
        seen = _seen_figures(value, prefixes)
        if len(seen) == 1:
            inches, row = seen[0]
            joined = q + " " + _q(row)
            got = [x for x in read_notes(joined) if x["inches"] is not None]
            plain = len(got) == 1 and (not got[0]["comp"] or got[0]["comp"][0] != "ask") and abs(float(got[0]["inches"]) - inches) < 0.001
            if plain:
                out.append(dict(r, quote=joined, head_members=[o for o in near if o is not row]))
                continue
        if not seen and len(value) == 1:
            got = read_notes(q + " " + _q(value[0]))
            if len(got) == 1 and got[0]["comp"] and got[0]["comp"][0] == "sum":
                out.append(dict(r, quote=q + " " + _q(value[0]), head_members=[o for o in near if o is not value[0]]))
                continue
        members = near + [o for o in anyfig if o not in near]
        if seen or any(figure_shaped(o) or _note_numbers(o, prefixes) for o in near):
            new = dict(r, quote="; ".join([q] + [_q(o) for o in near]), head_members=members, head_shown=True)
            force[id(new)] = "the head prints no figure and the rows beside it do not give exactly one thickness"
            out.append(new)
            at = "ROOF" if re.search(r"\bROOF\b", q, re.I) else "FLOOR"
            offered = dict(seen)                 # the figures on its line or under it, and every inch figure in its box
            for o in near:
                for v in thickness_figures(_q(o), prefixes):
                    if float(MIN_SLAB_INCHES) <= v <= float(MAX_UNKEYED_INCHES):
                        offered.setdefault(round(v, 3), o)
            for inches, row in sorted(offered.items(), key=lambda x: (_away_from(r, x[1]), x[0]))[:MAX_SEEN]:
                out.append(dict(r, quote=f'SLAB THICKNESS AT {at}, U.O.N.: {_trim(Fraction(inches).limit_denominator(16))}"',
                                seen_only=True, bbox=row.get("bbox")))
            continue
        new = dict(r, head_members=members) if members else r
        if unfetched:
            force[id(new)] = "the head prints no figure and the rows beside it were not read"
        out.append(new)
    return out, force


def _slab_facts_impl(records: Iterable[Dict[str, Any]], storeys: Optional[Sequence[str]] = None,
                  titles: Optional[Iterable[Dict[str, Any]]] = None, neighbour_pages: Optional[Iterable[Any]] = None,
                  ledger: Optional[List[Dict[str, Any]]] = None):
    """Every thickness the set prints for a floor's slab, as {inches, kind: floor|roof|bulkhead, what: slab, sheet,
    tier, tag, slab_tokens, quote}. A floor structure that is not a slab (C-joists) is never an option. Three printed forms, each read where it is printed and nowhere else:
      1. a structural plan's general note: "SLAB THICKNESS AT FLOOR, U.O.N.: 8"" (kind from the plan's title);
      2. a floor/roof assembly: "FLOOR TYPE: ROOF WITH TERRACE TILES | DESCRIPTION: 8.5" IN-CAST MONOLITHIC
         SLAB" (kind from the FLOOR TYPE it names);
      3. a detail's own callout ("10" IN-CAST MONOLITHIC SLAB ... FLOOR FINISH"): kind from the words it prints
         with it, else the nearest "SL-n" tag whose assembly the set's schedule defined; a callout that none of
         these places is NOT used (it is listed in `unplaced`, never turned into an option).
    `tier` is how the line was read: "text_layer" or something else (a picture read) - the option says so.
    Slab-on-grade and below-grade slabs are never a floor's slab above."""
    rows = [r for r in records if r.get("quote")]
    rows, force_ask = _join_label_heads(rows, neighbour_pages)
    #: id(record) -> "fact" | "ask": the outcome of every record. The ACCOUNTING pass at the end sees all of them.
    touched: Dict[int, str] = {}
    facts: List[Dict[str, Any]] = []
    sl_kind: Dict[str, str] = {}
    #: notes this function could NOT place on any level, so they are never silently dropped: {why: "title"|"deck", ...}
    unscoped: List[Dict[str, Any]] = []
    # a bare "TYPICAL FLOOR" plan covers the storeys no other sheet of its discipline names; that needs the storeys and the titles
    title_rows = list(titles) if titles is not None else rows
    parsed: Dict[bool, Dict[Any, Dict[str, Any]]] = {True: {}, False: {}}
    for tr in title_rows:
        if tr.get("sheet_title"):
            parsed[is_structural_sheet(tr)][(tr.get("sheet_number"), tr.get("sheet_title"))] = TF.parse(tr.get("sheet_title"))
    #: only a framing/slab PLAN counts as naming a floor: a stair section "1ST TO 3RD FLOOR" or a schedule does not make those
    #: floors somebody else's
    typical = {k: TF.derive_typical(v, storeys or (), counts={kk for kk in v if TF.sheet_role(kk[1]) == "plan"}) if storeys else {}
               for k, v in parsed.items()}

    def scope(r):
        """(tokens, why, proposed): the levels this record's sheet title scopes it to, or why it cannot be placed. `proposed`: a
        bare TYPICAL FLOOR plan's floors are DERIVED (the storeys no plan names), so they are a proposal a person confirms with
        the typical sheet's picture, never a figure that settles a height by itself."""
        pt = TF.parse(r.get("sheet_title"))
        if pt["status"] == "named":
            all_toks = _slab_levels_named(r.get("sheet_title"))
            placed = slab_tokens_of_title(r.get("sheet_title"))
            if len(placed) != len(all_toks) or pt["other_levels"] or not placed:
                # the title also names a level the slab path does not place (CELLAR, MEZZANINE, LEVEL 3 ...): the note may be that
                # level's own slab, so the whole sheet asks. A title that names ONLY such levels (CELLAR PLAN) is not skipped either:
                # its note may be the slab above it (ask_tokens names the floor above a cellar).
                return [], "title", False
            return placed, None, False
        if pt["status"] == "typical":
            got = typical[is_structural_sheet(r)].get((r.get("sheet_number"), r.get("sheet_title")))
            return (got, None, True) if got else ([], "title", False)
        if pt["status"] == "unparsed" or (pt["status"] in ("none", "other") and is_structural_sheet(r)):
            return [], "title", False
        return [], None, False                             # an architect's sheet that names no level: not a structural slab record

    def ask_tokens(r):
        """the levels a record this sheet cannot place asks: the floors its title places, the floor above a cellar for a cellar-only plan,
        else every floor (None); always together with the levels the record's own text names"""
        title = r.get("sheet_title")
        pt = TF.parse(title)
        placed = slab_tokens_of_title(title)
        if placed:
            base: Optional[List[str]] = list(placed)
        elif pt["status"] == "named" and pt["tokens"] and all(t in _CELLAR_FAMILY for t in pt["tokens"]):
            base = ["FLOOR_1"]
        else:
            return None
        return base + [x for x in named_levels(_q(r)) if x not in base]

    def lost(r, why, inches=None, reason=None, tokens=None):
        touched[id(r)] = "ask"
        if tokens is None and why in ("note", "deck") and TF.parse(r.get("sheet_title"))["status"] == "named":
            tokens = slab_tokens_of_title(r.get("sheet_title")) or None
        if tokens is not None and "*" not in tokens:
            tokens = list(tokens) + [x for x in named_levels(_q(r)) if x not in tokens]
        key = (r.get("sheet_number"), r.get("page_id"), why, tuple(sorted(tokens or ["*"])), _q(r))
        if not any((u["sheet"], u["page_id"], u["why"], tuple(sorted(u["tokens"] or ["*"])), u.get("full")) == key for u in unscoped):
            unscoped.append({"sheet": r.get("sheet_number"), "title": r.get("sheet_title"), "why": why, "tokens": tokens, "full": _q(r),
                             "structural": is_structural_sheet(r), "quote": _q(r)[:400], "inches": None if inches is None else float(inches), "reason": reason,
                             "rows": _table_rows(r), "bbox": list(_box(r)) if _box(r) else None,
                             "page_id": r.get("page_id"), "page_number": r.get("page_number"), "file_id": r.get("file_id"),
                             "file_hash": r.get("file_hash"), "region": zones.get(r.get("page_id"))})

    def shown(r, reason):
        """a slab record that is neither read nor asked: listed beside the floors it may be about ("2 other slab notes")"""
        toks_o, why_o, _p = scope(r)
        if why_o or not toks_o:
            toks_o = ask_tokens(r)
        else:
            toks_o = list(toks_o) + [x for x in named_levels(_q(r)) if x not in toks_o]
        toks_o = toks_o or ["*"]
        if not any(u["why"] == "other" and u["sheet"] == r.get("sheet_number") and u.get("full") == _q(r) for u in unscoped):
            unscoped.append({"sheet": r.get("sheet_number"), "title": r.get("sheet_title"), "why": "other", "tokens": toks_o, "full": _q(r),
                             "structural": True, "quote": _q(r)[:400], "inches": None, "reason": reason, "page_id": r.get("page_id"),
                             "page_number": r.get("page_number"), "file_id": r.get("file_id"), "file_hash": r.get("file_hash"),
                             "region": zones.get(r.get("page_id")), "rows": _table_rows(r), "bbox": list(_box(r)) if _box(r) else None})

    def add(inches, kind, what, r, tag="", needle="", tokens=None, uon=False, region=None, structural=False, composite=None, proposed=False, keyed=False):
        if kind in ("floor", "roof", "bulkhead") and inches >= MIN_SLAB_INCHES and inches <= MAX_UNKEYED_INCHES:
            touched.setdefault(id(r), "fact")
            full = re.sub(r"\s+", " ", str(r.get("quote") or ""))
            fr, ul = _FIRE.search(full), _UL.search(full)
            facts.append({"inches": inches, "kind": kind, "what": what, "sheet": r.get("sheet_number"), "needle": needle,
                          "context": [w for w in re.findall(r"[A-Z]{4,}", _q(r).upper())][:30],
                          "tier": r.get("tier") or r.get("source") or "", "read_by": r.get("read_by"),
                          "glyph_exact": bool(r.get("glyph_exact") or (r.get("payload") or {}).get("exact")), "tag": tag, "quote": _q(r)[:400],
                          "page_id": r.get("page_id"), "page_number": r.get("page_number"),
                          "file_id": r.get("file_id"), "file_hash": r.get("file_hash"),
                          "record_type": r.get("record_type"), "region": region, "bbox": list(_box(r)) if _box(r) else None,
                          #: the slab levels a structural plan frames (None: an assembly, placed by its type or SL tag)
                          #: AUTHORITY (a structural sheet's own note) is kept apart from SCOPE (slab_tokens: the levels it covers)
                          "structural": bool(structural and tokens), "slab_tokens": tokens, "sheet_title": r.get("sheet_title"), "uon": bool(uon), "others": [], "composite": composite, "proposed": bool(proposed),
                          #: a figure from a STRUCTURAL sheet is never "the architect's", whatever scoped it
                          "on_structural": bool(is_structural_sheet(r)),
                          #: seen beside an empty head but not read as its figure: offered, never settled
                          "seen_only": bool(r.get("seen_only")),
                          #: an assembly's own fire rating and UL design, as printed with it (a fact, not an opinion)
                          "fire": ({"hours": fr.group(1) if fr else None, "ul": ul.group(1).upper() if ul else None}
                                   if (fr or ul) else None)})

    zones = _notes_zones(rows)
    ambiguous_tags: set = set()
    for r in rows:
        q = _q(r)
        if _ZERO_DEN.search(q) and any(rx.search(q) for rx in (_NOTE, _NOTE_HEAD, _LOCAL, _FLOOR_TYPE, _DETAIL_SLAB, _SL_TAG, _SLAB_IN, _SLAB_TOTAL)):
            lost(r, "note", None, reason="a fraction with a zero denominator is not a figure")
            continue
        notes = read_notes(q) if _NOTE_HEAD.search(q) else []
        if notes:
            toks, why, proposed = scope(r)
            if why or not toks:
                if why:
                    if r.get("seen_only"):          # its head is already listed; this only offers the figure
                        touched[id(r)] = "ask"
                        continue
                    lost(r, why, next((x["inches"] for x in notes if x["inches"] is not None), None),
                         reason=("the title also names a level this reader does not place (cellar, mezzanine, LEVEL n ...): the note may be that level's slab"
                                 if TF.parse(r.get("sheet_title"))["status"] == "named" else None),
                         tokens=ask_tokens(r))
                continue
            bad = next((x for x in notes if x["comp"] and x["comp"][0] == "ask"), None)
            if bad is not None:
                lost(r, bad["comp"][1], bad["inches"], reason=bad.get("reason") or "the note says more than one plain slab thickness")
                continue
            over = next((x for x in notes if x["inches"] > MAX_UNKEYED_INCHES), None)
            if over is not None:
                lost(r, "note", over["inches"], reason=f"figure over {int(MAX_UNKEYED_INCHES)} in is not read as a slab")
                continue
            numbered = [t for t in toks if t.startswith("FLOOR_")]
            figures: Dict[tuple, Any] = {}
            conflict = None
            for x in notes:
                if x["at"] == "ROOF":
                    level_toks = [t for t in toks if t == "ROOF"]
                elif x["at"] == "FLOOR":
                    level_toks = numbered or list(toks)      # AT FLOOR covers the roof only when the plan names no numbered floor
                else:
                    level_toks = list(toks)
                if not level_toks:
                    lost(r, "note", x["inches"], reason=f"the note is for {x['at'].lower() if x['at'] else 'a level'} and this sheet covers no such level")
                    figures = {}
                    conflict = True
                    break
                for t in level_toks:
                    if figures.setdefault(t, x) is not x and figures[t]["inches"] != x["inches"]:
                        lost(r, "note", x["inches"], reason="the record prints different thicknesses for the same level")
                        figures, conflict = {}, True
                        break
                if conflict:
                    break
            if not conflict:
                uncovered = [t for t in toks if t not in figures]
                if uncovered:
                    lost(r, "note", notes[0]["inches"], reason=f"{', '.join(uncovered)} is not covered by any slab note on this sheet")
            if conflict:
                continue
            groups: Dict[int, tuple] = {}
            for t, x in figures.items():
                groups.setdefault(id(x), (x, []))[1].append(t)
            for x, ltoks in groups.values():
                comp = x["comp"]
                composite = None
                if comp and comp[0] == "sum":
                    composite = dict(comp[1], text=f"{_trim(Fraction(comp[1]['topping']).limit_denominator(16))}\" topping on a "
                                                   f"{_trim(Fraction(comp[1]['deck']).limit_denominator(16))}\" deck")
                # a plan's note applies to the levels its title names (a structural plan's is THE engineer's; an architectural
                # plan's own note is the architect's figure, like its assembly: never a structural one)
                add(x["inches"], ("floor" if any(t.startswith("FLOOR_") for t in ltoks) else _kind_of_sheet(r.get("sheet_title"))), "slab", r, needle=x["match"].group(0), tokens=[t for t in toks if t in ltoks],
                    uon=x["uon"], region=zones.get(r.get("page_id")) if is_structural_sheet(r) else None,
                    structural=is_structural_sheet(r) and not proposed, composite=composite, proposed=proposed, keyed=True)
            continue
        ft = _FLOOR_TYPE.search(q)
        ds = _DESC.search(q)
        if ft and ds:
            kind = _kind_of_type(ft.group(1))
            tag = (_SL_TAG.search(q) or [None, ""])[1] if _SL_TAG.search(q) else ""
            if tag and kind:
                if sl_kind.setdefault(tag, kind) != kind:
                    ambiguous_tags.add(tag)           # two assemblies claim one SL tag: which is which depends on order, so none
            s_ = _SLAB_IN.search(ds.group(1)) or _SLAB_TOTAL.search(ds.group(1))
            if s_:
                v_ = _inch(s_.group(1))
                if v_ is None:
                    lost(r, "note", None, reason="a fraction with a zero denominator is not a figure")
                    continue
                comp = ("total", None) if re.search(r"TOTAL", s_.group(0), re.I) else _deck_reading(ds.group(1), s_.end(), v_)
                if comp and comp[0] == "ask":
                    lost(r, "deck", v_)
                    continue
                composite = None
                if comp and comp[0] == "sum":
                    composite = dict(comp[1], text=f"{_trim(Fraction(comp[1]['topping']).limit_denominator(16))}\" topping on a "
                                                   f"{_trim(Fraction(comp[1]['deck']).limit_denominator(16))}\" deck")
                add(v_, kind, "slab", r, "SL-" + tag if tag else "", needle=s_.group(0), composite=composite)
    for t_ in ambiguous_tags:
        sl_kind.pop(t_, None)
    seen_assembly = {(f["sheet"], f["inches"], f["kind"]) for f in facts}
    #: a sheet that DEFINES the assemblies (its FLOOR TYPE rows) is read from those rows: its own callouts are the same
    #: drawing, and a callout under the slab-on-grade panel must never become a floor's slab
    schedule_sheets = {f["sheet"] for f in facts if f["tag"] or f["record_type"] in ("schedule", "note")}
    schedule_sheets |= {r.get("sheet_number") for r in rows if _FLOOR_TYPE.search(_q(r)) and _DESC.search(_q(r))}
    labels = [(r, _SL_TAG.search(_q(r))) for r in rows if r.get("record_type") == "text" and _box(r)
              and re.search(r"\bSLAB:\s*SL-?\d|\bTAG:\s*SL-?\d|\(\s*SL-?\d\s*\)|^SL-?\d$", _q(r), re.I)]
    for r in rows:
        q = _q(r)
        if r.get("record_type") not in ("text", "dimension", "note") or not _DETAIL_SLAB.search(q):
            continue
        if r.get("sheet_number") in schedule_sheets:
            continue
        if _NOTE.search(q) or (_FLOOR_TYPE.search(q) and _DESC.search(q)):
            continue
        t = _inch(_DETAIL_SLAB.search(q).group(1))
        if t is None:
            continue
        if re.search(r"BELOW\s+GRADE|ON[\s-]*GRADE|CELLAR|EXISTING", q, re.I):
            continue
        # a detail's callout is placed ONLY by the SL tag drawn beside it, and only where that tag's assembly is one
        # the set places on an upper floor (sl_kind); a callout no tag places stays dropped
        kind, tag = "", ""
        bx = _box(r)
        # a detail draws its SL tag BELOW its callouts (and the tag of the detail above sits higher still), so the tag
        # that belongs to a callout is the first one under it in the same column - never merely the nearest
        if bx and labels:
            cx = (bx[0] + bx[2]) / 2
            best = None
            for lr, lm in labels:
                lb = _box(lr)
                if lb is None or lm is None:
                    continue
                gap = lb[1] - bx[3]
                if gap < -4 or gap > 700 or abs((lb[0] + lb[2]) / 2 - cx) > 300:
                    continue
                if best is None or (gap, lm.group(1)) < best:
                    best = (gap, lm.group(1))
            if best and best[1] in sl_kind:
                kind, tag = sl_kind[best[1]], "SL-" + best[1]
        if kind and (r.get("sheet_number"), t, kind) not in seen_assembly:
            add(t, kind, "slab", r, tag, needle=_DETAIL_SLAB.search(q).group(0))
    # THE ACCOUNTING PASS. Every record on a structural sheet that mentions slab / deck / topping / thickness and holds a digit ends in
    # exactly one of: a fact; an ask (scoped to the floors the sheet places, plus the floors the record itself names; every floor when the
    # title cannot be placed); or "not a slab figure" with a reason from the closed lists, and only when every digit is consumed by an
    # anchored non-figure token. No reader's regex excuses a record: a reader that matched and produced neither a fact nor an ask is
    # asked here.
    for r in rows:
        if not is_slab_record(r):
            continue
        q = _q(r)
        got = touched.get(id(r))
        if got:
            if got == "fact" and len(unmarked_numbers(_LIST_NUMBER.sub(" ", q), scales=False)) > 1:
                shown(r, "a slab note with more numbers than the one the app read")
            if ledger is not None:
                ledger.append({"sheet": r.get("sheet_number"), "quote": q, "outcome": got, "reason": ""})
            continue
        pf = [f for f in facts if f.get("page_id") == r.get("page_id")]
        corr = corroborated(q, pf) if pf and id(r) not in force_ask else ""
        if corr:
            touched[id(r)] = "non_figure"
            if unmarked_numbers(q, scales=False):
                shown(r, corr)
            if ledger is not None:
                ledger.append({"sheet": r.get("sheet_number"), "quote": q, "outcome": "non_figure", "reason": corr})
            continue
        if id(r) in force_ask:
            verdict, why_nf = "figure", force_ask[id(r)]
        else:
            verdict, why_nf = account_text(q)
        if not (_NOTE_HEAD.search(q) or _SLABISH.search(q)) and verdict == "figure":
            verdict, why_nf = "non_figure", "no number shaped like a thickness"       # plank / fill alone: shown, never an ask
        if verdict == "non_figure":
            touched[id(r)] = "non_figure"
            if unmarked_numbers(q, scales=False):
                shown(r, "a slab note the app did not read a thickness from")
            if ledger is not None:
                ledger.append({"sheet": r.get("sheet_number"), "quote": q, "outcome": "non_figure", "reason": why_nf})
            continue
        toks_u, why_u, _prop = scope(r)
        reason = force_ask.get(id(r)) or "a slab or deck thickness this reader does not recognize"
        if why_u:
            lost(r, why_u, reason=reason, tokens=ask_tokens(r))
        else:
            lost(r, "note", reason=reason, tokens=toks_u)
        if ledger is not None:
            ledger.append({"sheet": r.get("sheet_number"), "quote": q, "outcome": "ask", "reason": reason})
    missing = [r for r in rows if is_slab_record(r) and id(r) not in touched]
    if missing:
        raise AssertionError(f"{len(missing)} slab record(s) ended with no outcome")
    _structural_scope(facts, rows)
    # one fact per (inches, kind, sheet, what): the same printed number twice on a sheet is one
    # The record order decides nothing: of two copies the PROVEN one (the sheet's own text) is kept, then the one with a
    # position, and what only the other copy holds (the fire rating, the zoom region, the places noted otherwise) is carried.
    uniq: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
    for f in facts:
        k = (f["inches"], f["kind"], f["sheet"], f["what"])
        got = uniq.get(k)
        if got is None:
            uniq[k] = f
            continue
        rank = lambda x: (not x.get("seen_only"), is_proof(x), bool(x.get("region")), str(x.get("tier") or ""), str(x.get("quote") or ""), str(x.get("page_id")))
        keep, other = (f, got) if rank(f) > rank(got) else (got, f)
        if not keep.get("fire") and other.get("fire"):
            keep["fire"] = other["fire"]
        if not keep.get("region") and other.get("region"):
            keep["region"] = other["region"]
        keep["others"] = keep["others"] + [o for o in other["others"] if o not in keep["others"]]
        keep["uon"] = bool(keep.get("uon") or other.get("uon"))
        uniq[k] = keep
    out = sorted(uniq.values(), key=lambda f: (f["kind"], f["inches"], str(f["sheet"])))
    for f in out:
        f["others"] = sorted(f["others"], key=lambda o: (str(o.get("sheet")), float(o["inches"]), str(o.get("quote"))))
    return out, unscoped



def slab_facts_ex(records: Iterable[Dict[str, Any]], storeys: Optional[Sequence[str]] = None, titles: Optional[Iterable[Dict[str, Any]]] = None,
                  neighbour_pages: Optional[Iterable[Any]] = None):
    """The slab facts of a set of records and the records whose figure could not be placed: (facts, unscoped). NEVER raises. If the
    reading fails for ANY reason (including a cursor that dies while the records are being listed), no fact is settled from a partial,
    cross-record view: every record that prints a slab or height is listed (why "note", "the notes on S-xxx could not be read"), so
    the floors it touches are asked."""
    rows: List[Dict[str, Any]] = []
    try:
        rows = list(records or [])
        tl = list(titles) if titles is not None else None
        return _slab_facts_impl(rows, storeys=storeys, titles=tl, neighbour_pages=neighbour_pages)
    except Exception:                                           # noqa: BLE001 - total by contract
        lost_: List[Dict[str, Any]] = []
        seen = set()
        try:
            rx = re.compile(retrieval_regex(), re.I)
        except Exception:                                       # noqa: BLE001
            rx = None
        for r in rows:
            try:
                q = _q(r)
                if not q or (rx is not None and not rx.search(q)):
                    continue
                key = (r.get("sheet_number"), r.get("page_id"))
                if key in seen:
                    continue
                seen.add(key)
                lost_.append({"sheet": r.get("sheet_number"), "title": r.get("sheet_title"), "why": "note", "structural": True,
                              "tokens": ["*"], "quote": q[:400], "inches": None,
                              "reason": f"the notes on {r.get('sheet_number') or 'this sheet'} could not be read", "page_id": r.get("page_id"),
                              "page_number": r.get("page_number"), "file_id": r.get("file_id"), "file_hash": r.get("file_hash"), "region": None})
            except Exception:                                   # noqa: BLE001
                continue
        if True:          # a failed read means EVERY floor asks, even when no retrieved record names a sheet (only architect rows, or none)
            lost_.append({"sheet": None, "title": None, "why": "note", "structural": True, "tokens": ["*"], "quote": "", "inches": None,
                          "reason": "the notes could not be read", "page_id": None, "page_number": None, "file_id": None, "file_hash": None,
                          "region": None})
        return [], lost_


slab_facts_safe = slab_facts_ex                                # the name the server used: one function, never two meanings

def _structural_scope(facts: List[Dict[str, Any]], rows: Sequence[Dict[str, Any]]) -> None:
    """What a structural plan's general note does and does not cover (in place). On one plan, a note that says U.O.N.
    ("unless otherwise noted") is THE general figure; a thickness note without it, or a '10" THK. SLAB' callout, that
    differs is a place the plan notes otherwise: it is listed on the general fact's `others`, never made a second
    candidate, and the general figure is never claimed for it. A plan whose notes all lack U.O.N. keeps them all."""
    by: Dict[Any, List[Dict[str, Any]]] = {}
    for f in facts:
        if f.get("structural"):
            by.setdefault(f["page_id"], []).append(f)
    for pid, fs in by.items():
        if any(f["uon"] for f in fs):
            for f in [f for f in fs if not f["uon"]]:
                if any(g["uon"] and g["inches"] == f["inches"] for g in fs):
                    continue                  # the same figure printed again: one figure (its copies merge, the proof is kept)
                general = [g for g in fs if g["uon"] and g["inches"] != f["inches"]]
                for g in general:
                    g["others"].append({"inches": float(f["inches"]), "sheet": f["sheet"], "quote": f["quote"]})
                facts.remove(f)
            fs = [f for f in fs if f["uon"] or any(g["uon"] and g["inches"] == f["inches"] for g in fs)]
        for r in rows:
            if r.get("page_id") != pid or r.get("record_type") not in ("text", "dimension", "note", "callout"):
                continue
            q = _q(r)
            if "SLAB" not in q.upper() or _NOTE.search(q):
                continue
            for m in _LOCAL.finditer(q):
                t = _inch(m.group(1))
                if t is None or t < MIN_SLAB_INCHES:
                    continue
                for g in fs:
                    if g["inches"] != t and not any(o["quote"] == q[:400] for o in g["others"]):
                        g["others"].append({"inches": float(t), "sheet": g["sheet"], "quote": q[:400]})


_PART_TAIL = re.compile(r"\s*[-\u2013(]?\s*(?:PART|SHEET|PAGE|PG)\s*\d+\s*OF\s*\d+\s*\)?\s*$|\s*[-\u2013(]?\s*(?:PART|SHEET|SECTION|AREA|ZONE)\s*[A-Z0-9]{1,2}\s*\)?\s*$|\s*\(\s*\d+\s*OF\s*\d+\s*\)\s*$", re.I)


def _plan_base(title: Any) -> str:
    """A framing plan's title without its trailing PART marker: PART A and PART B of one plan are one plan."""
    t = re.sub(r"\s+", " ", str(title or "").upper()).strip()
    return _PART_TAIL.sub("", t).strip(" -")


_DEFAULT_WHY = {"note": "the note says more than one plain slab thickness, or a figure this reader does not recognize",
                "deck": "a slab on metal deck whose deck depth is not printed", "title": "the sheet's title does not say which floors it covers",
                "unread": "no slab figure was read from this plan", "floor": "the app could not tell which floor this sheet covers", "other": "a slab note the app did not read a thickness from"}


_REFERENCE_SHEET = re.compile(r"\bLEGENDS?\b|\bABBREVIATIONS?\b|\bSYMBOLS?\b", re.I)


def unread_structural(pages: Iterable[Dict[str, Any]], facts: Sequence[Dict[str, Any]],
                      rows: Sequence[Dict[str, Any]] = (), unscoped: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """The sheets a question must NAME and show, because their slab figure is missing or cannot be used:
      why "unread"   a STRUCTURAL slab/framing plan whose title names levels but from which no slab figure was read at all (even a
                     picture read counts as read). A plan that is only PART B of a plan whose note WAS read, a schedule, a detail
                     sheet, a column schedule: not named, they carry no slab note of their own
      why "title"    a note printed on a sheet whose title cannot be read into floors (slab_facts_ex `unscoped`)
      why "deck"     a slab poured on metal deck whose deck depth is not printed, so no total can be worked out
    A bare TYPICAL plan whose figure was read (a `proposed` fact) is read: it comes with `read`, for build_questions alone, which shows
    it to nobody (an earlier version called it unread, and answers were stored so).
    Each: {sheet, title, tokens, why, page_id, file_id, file_hash, page_number, region, structural}. `tokens` is the levels the
    sheet covers, "*" for every level (a title that does not say). `pages` are the project's current page rows."""
    zones = _notes_zones(rows)
    read = {str(f.get("sheet")) for f in facts if f.get("structural")}
    read_bases = {(_plan_base(f.get("sheet_title")), tuple(f.get("slab_tokens") or ())) for f in facts if f.get("structural")}
    listed = {str(u.get("page_id")) for u in unscoped if u.get("why") != "other"}
    typical_sheets = {str(f.get("sheet")) for f in facts if f.get("proposed") and not f.get("seen_only")}
    out: List[Dict[str, Any]] = []
    for p in pages:
        if not is_structural_sheet(p):
            continue
        sheet = str(p.get("sheet_number") or "")
        title = str(p.get("sheet_title") or "")
        parsed = TF.parse(title)
        toks = slab_tokens_of_title(title)
        why = "unread"
        foundation = is_foundation_title(title)        # all its title decides: it never blocks a floor above the lowest
        if foundation:
            toks = ["*"]
        elif parsed["status"] == "typical":
            toks = ["*"]                               # a bare TYPICAL FLOOR plan covers floors its title does not list
        elif not toks:
            if TF.tokens_of(title) and all(t in _CELLAR_FAMILY for t in TF.tokens_of(title)):
                continue                               # a cellar plan: its floor is known and none of these floors stands on it
            toks, why = ["*"], "floor"                 # the title ties it to no floor: named for every floor
        pid = p.get("page_id") if p.get("page_id") is not None else p.get("_id")
        if not sheet or sheet in read or str(pid) in listed:
            continue
        if TF.sheet_role(title) not in (("plan",) if why == "unread" else ("plan", "other", "unknown", "", None)):
            continue                                   # a section, schedule, detail or notes sheet carries no slab note of its own
        if why == "floor" and _REFERENCE_SHEET.search(title):
            continue                                   # a legend or abbreviations sheet is no plan of any floor (its slab notes are listed)
        if (_plan_base(title), tuple(toks)) in read_bases:
            continue                                   # the other PART of a plan whose note was read
        out.append({"sheet": sheet, "title": p.get("sheet_title"), "tokens": toks, "why": why, "page_id": str(pid),
                    "file_id": p.get("file_id"), "file_hash": p.get("file_hash"), "page_number": p.get("page_number"),
                    "region": zones.get(str(pid)) or zones.get(pid), "structural": True, "quote": "", "foundation": foundation,
                    "plan": why == "unread" and is_floor_plan(title),
                    "reason": _DEFAULT_WHY[why]})
        if parsed["status"] == "typical" and sheet in typical_sheets:      # (never by its title: another sheet may have the same one)
            out[-1]["read"] = True
    for u in unscoped:
        toks = list(u.get("tokens") or []) or (slab_tokens_of_title(u.get("title")) if u.get("why") in ("deck", "note") else [])
        if u.get("why") in ("deck", "note") and TF.parse(u.get("title"))["status"] == "typical":
            toks = ["*"]
        why_u = u["why"]
        foundation = is_foundation_title(u.get("title"))
        if foundation:
            toks, why_u = ["*"], "note" if why_u == "title" else why_u
        out.append({"sheet": str(u.get("sheet") or ""), "title": u.get("title"), "tokens": toks or ["*"], "why": why_u,
                    "page_id": str(u.get("page_id")), "file_id": u.get("file_id"), "file_hash": u.get("file_hash"),
                    "page_number": u.get("page_number"), "region": u.get("region"), "structural": bool(u.get("structural")),
                    "quote": u.get("quote") or "", "full": u.get("full") or u.get("quote") or "", "foundation": foundation,
                    "plan": is_floor_plan(u.get("title")),
                    "reason": u.get("reason") or _DEFAULT_WHY[why_u], "bbox": u.get("bbox"), "rows": u.get("rows")})
    out.sort(key=lambda u: (_sheet_key(u["sheet"]), u["page_id"], u["why"]))
    return out


def unread_structural_safe(pages: Iterable[Dict[str, Any]], facts: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]] = (),
                           unscoped: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """unread_structural that never raises: on a failure every structural plan sheet is listed as unread, with the reason."""
    pages = list(pages or [])
    try:
        return unread_structural(pages, facts, rows, unscoped=unscoped)
    except Exception:                                           # noqa: BLE001 - total by contract
        out: List[Dict[str, Any]] = []
        for p in pages:
            try:
                if not is_structural_sheet(p):
                    continue
                pid = p.get("page_id") if p.get("page_id") is not None else p.get("_id")
                out.append({"sheet": str(p.get("sheet_number") or ""), "title": p.get("sheet_title"), "tokens": ["*"], "why": "note",
                            "page_id": str(pid), "file_id": p.get("file_id"), "file_hash": p.get("file_hash"), "page_number": p.get("page_number"),
                            "region": None, "structural": True, "quote": "", "reason": "this sheet could not be read"})
            except Exception:                                   # noqa: BLE001
                continue
        if not out:
            out.append({"sheet": "", "title": None, "tokens": ["*"], "why": "note", "page_id": "", "file_id": None, "file_hash": None,
                        "page_number": None, "region": None, "structural": True, "quote": "", "reason": "the sheets could not be read"})
        return out


# ── the structural top-of-slab elevations ───────────────────────────────────

_NUM_ORD = r"(?:\d{1,2}(?:ST|ND|RD|TH)|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)"
#: "T.O. BULKHEAD EL. 82'-4"", "T.O. SLAB ELEVATOR BULKHEAD 97'-4"", "TOP OF SLAB 3RD FLOOR EL. 20'-8"": a structural plan's top of
#: a level. "T.O." or "TOP OF" only - the bare word "TO" ("1ST FLOOR TO 2ND FLOOR: 12'-0"") is a storey height, not an elevation
_ELEV = re.compile(
    r"\b(?:T\.\s?O\.|TOP\s+OF)\s*(?:OF\s+)?(?P<kind>STEEL|SLAB|DECK|CONC(?:RETE)?\.?|BEAM|FOOTING|WALL|PARAPET)?\s*(?:AT\s+)?"
    r"(?P<name>(?:ELEV(?:ATOR|\.)?\s+)?BULKHEAD|ROOF|" + _NUM_ORD + r"\s+FLOOR)\s*[:=]?\s*(?:EL\.?|ELEV\.?)?\s*\(?\+?\s*"
    r"(?P<ft>\d+)\s*'\s*-?\s*(?P<in>\d+(?:\s*-?\s*\d+/\d+)?)\s*[\"”]", re.I)
_ORD_NUMS = {"FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4, "FIFTH": 5, "SIXTH": 6, "SEVENTH": 7, "EIGHTH": 8, "NINTH": 9, "TENTH": 10}


def level_key(name: Any, token: Any = None) -> str:
    """One key for a level however two drawings spell it: FLOOR_n, ROOF, BULKHEAD, ELEVATOR BULKHEAD."""
    tok = str(token or "")
    if tok.startswith("FLOOR_") or tok == "ROOF":
        return tok
    t = re.sub(r"\([^)]*\)", " ", str(name or "")).upper()
    t = re.sub(r"\bELEV(?:ATOR|\.)?\b\.?", "ELEVATOR", t)
    t = re.sub(r"\s+", " ", t).strip()
    m = re.match(r"(\d{1,2})\s*(?:ST|ND|RD|TH)?\s+FLOOR\b", t)
    if m:
        return f"FLOOR_{int(m.group(1))}"
    m = re.match(r"(" + "|".join(_ORD_NUMS) + r")\s+FLOOR\b", t)
    if m:
        return f"FLOOR_{_ORD_NUMS[m.group(1)]}"
    if "BULKHEAD" in t:
        return "ELEVATOR BULKHEAD" if "ELEVATOR" in t else "BULKHEAD"
    if t.startswith("ROOF"):
        return "ROOF"
    return t


def _structural_elevations_impl(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The top-of-slab elevations each STRUCTURAL sheet prints: [{sheet, page_id, file_id, file_hash, page_number,
    levels: {key: inches}, quotes: {key: the printed words}}]. A level printed twice with different figures on one sheet is
    left out (nothing can be compared with it); a sheet that prints fewer than two levels is not listed."""
    by: Dict[Any, Dict[str, Any]] = {}
    clash: Dict[Any, set] = {}
    for r in rows:
        if r.get("record_type") not in ("text", "dimension", "note", "callout") or not is_structural_sheet(r):
            continue
        q = _q(r)
        for m in _ELEV.finditer(q):
            if len(m.group("ft")) > 6 or len(re.sub(r"\D", "", m.group("in"))) > 6:
                continue                                    # a number over 6 digits is not a figure
            key = level_key(m.group("name"))
            in_ = _inch(m.group("in"))
            if in_ is None:
                continue
            inches = Fraction(int(m.group("ft")) * 12) + in_
            kind = re.sub(r"[^A-Z]", "", (m.group("kind") or "").upper())[:4]       # STEEL / SLAB / DECK / CONC ...: never mixed
            if kind in ("PARA", "WALL", "BEAM", "FOOT"):
                continue                                    # a parapet, wall, beam or footing top is not a level's top
            pid = (r.get("page_id"), kind)
            e = by.setdefault(pid, {"sheet": r.get("sheet_number"), "page_id": r.get("page_id"), "kind": kind, "levels": {}, "quotes": {},
                                    "file_id": r.get("file_id"), "file_hash": r.get("file_hash"), "page_number": r.get("page_number")})
            if key in e["levels"] and e["levels"][key] != inches:
                clash.setdefault(pid, set()).add(key)
            e["levels"][key] = inches
            e["quotes"].setdefault(key, q[:200])
    out = []
    for pid, e in by.items():
        for k in clash.get(pid, ()):
            e["levels"].pop(k, None)
            e["quotes"].pop(k, None)
        if len(e["levels"]) >= 2:
            out.append(e)
    return sorted(out, key=lambda e: (_sheet_key(e["sheet"]), str(e["page_id"]), e["kind"]))


def structural_elevations(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """_structural_elevations_impl that never raises: on any failure no elevation is listed (nothing is compared with it)."""
    try:
        return _structural_elevations_impl(list(rows or []))
    except Exception:                                           # noqa: BLE001 - total by contract
        return []


# ── the floors and their options ────────────────────────────────────────────

def derive_levels(rows: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The floor-to-floor the set's section prints, from plan_records (the same steps as server._level_evidence,
    which production uses; this is for tools that hold the rows): {"sheet", "title", "levels", "intervals"}
    or None when no section prints two level marks."""
    cand = [r for r in rows if re.search(f2f.LEVEL_MARK_QUERY, r.get("quote") or "")
            or re.search(f2f.LEVEL_FORM_QUERY, r.get("quote") or "")]
    elevated = {str(r.get("page_id")) for r in cand if str(r.get("quote") or "").strip().upper().startswith("EL")}
    have = {id(r) for r in cand}
    cand += [r for r in rows if str(r.get("page_id")) in elevated and id(r) not in have
             and re.search(f2f.POSITIONAL_CONTEXT_QUERY, r.get("quote") or "")]
    by: Dict[str, List[Dict[str, Any]]] = {}
    for r in sorted(cand, key=lambda r: (str(r.get("page_id")), r.get("ordinal") or 0)):
        by.setdefault(str(r.get("page_id")), []).append(r)
    pages = {}
    for k, prs in by.items():
        ms = f2f.page_marks(prs)
        if ms:
            pages[k] = dict(prs[0], marks=ms, gaps=f2f.page_gaps(prs))
    sec = f2f.choose_section(list(pages.values()))
    if sec:
        d = f2f.derive(sec["marks"], sec.get("gaps") or ())
    else:                       # a name and an elevation only (lib.plan_named_levels)
        from lib import plan_named_levels as nl
        every: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            every.setdefault(str(r.get("page_id")), []).append(r)
        got = nl.levels({k: v for k, v in every.items() if any(re.search(nl.QUERY, str(r.get("quote") or ""), re.I) for r in v)})
        if not got:
            return None
        sec, d = got["section"], got["derived"]
    if d.get("why"):
        return None
    return {"sheet": sec.get("sheet_number"), "title": sec.get("sheet_title"),
            "levels": [{"name": m["name"], "token": m.get("token")} for m in d["levels"]],
            "intervals": [{"from": i["from"], "to": i["to"], "from_token": i.get("from_token"),
                           "to_token": i.get("to_token"), "inches": Fraction(i["inches"]), "text": i["text"]}
                          for i in d["intervals"]]}


def section_floor_facts(rows: Sequence[Dict[str, Any]], levels: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The floor the building SECTION draws, as an architect's figure for the slab above each storey it is drawn in: never a
    structural one, so it never settles anything, and where the structural plan prints another thickness it is shown and named
    beside it."""
    if not levels:
        return []
    mine = [r for r in rows if r.get("sheet_number") == levels.get("sheet")]
    by: Dict[Fraction, Dict[str, Any]] = {}
    for iv in levels.get("intervals") or []:
        got = f2f.drawn_floor(mine, Fraction(iv["inches"]))
        to = str(iv.get("to_token") or "")
        if not got or not to:
            continue
        t, r = got
        said = f"{r.get('sheet_number')} section draws a {f2f.feet_inches(t)} floor inside {iv['text']} floor to floor"
        f = by.setdefault(t, {"inches": t, "kind": "roof" if to == "ROOF" else "floor", "what": "slab",
                              "sheet": r.get("sheet_number"), "needle": str(r.get("quote") or "").strip(), "context": [],
                              "tier": r.get("tier") or r.get("source") or "", "read_by": r.get("read_by"), "glyph_exact": False,
                              "tag": "", "quote": said, "page_id": r.get("page_id"), "page_number": r.get("page_number"),
                              "file_id": r.get("file_id"), "file_hash": r.get("file_hash"), "record_type": r.get("record_type"),
                              "region": None, "bbox": list(r.get("bbox")), "drawn_at": list(r.get("bbox")), "structural": False, "slab_tokens": [],
                              "sheet_title": r.get("sheet_title"), "uon": False, "others": [], "composite": None,
                              "proposed": False, "on_structural": False, "seen_only": False, "fire": None})
        f["slab_tokens"].append(to)
    return list(by.values())


def levels_from_record(rec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The same shape from the derived row server._level_evidence returns."""
    p = rec.get("payload") or {}
    if p.get("why") or not p.get("floor_to_floor"):
        return None
    return {"sheet": rec.get("sheet_number"), "title": rec.get("sheet_title"),
            "levels": [{"name": l["name"], "token": l.get("token")} for l in p.get("levels") or []],
            "intervals": [{"from": i["from"], "to": i["to"], "from_token": i.get("from_token"),
                           "to_token": i.get("to_token"), "inches": Fraction(i["inches"]).limit_denominator(64),
                           "text": i["text"]} for i in p["floor_to_floor"]]}


def _above_kind(iv: Dict[str, Any]) -> str:
    """What the slab ABOVE a floor is: the roof, the bulkhead roof, or another floor."""
    to, name = str(iv.get("to_token") or ""), str(iv.get("to") or "").upper()
    if "BULKHEAD" in name or to == "BULKHEAD":
        return "bulkhead"
    if to == "ROOF" or "ROOF" in name:
        return "roof"
    return "floor"


#: the words that tell one roof from another, as a section prints them
_ROOF_NAMES = frozenset({"MAIN", "LOWER", "UPPER", "HIGH", "LOW", "PENTHOUSE", "SETBACK", "EAST", "WEST", "NORTH", "SOUTH"})


def floor_label(iv: Dict[str, Any]) -> str:
    tok, name = iv.get("from_token"), str(iv.get("from") or "")
    lab = f2f.level_label(tok) if tok else ""
    if lab and tok == "ROOF":
        own = set(re.findall(r"[A-Z]+", name.upper())) - {"ROOF", "LEVEL"}
        base = name.lower() if own and own <= _ROOF_NAMES else "roof level" if "BULKHEAD" in str(iv.get("to") or "").upper() else "roof"
        return f"{base} (walls up to the bulkhead)" if "BULKHEAD" in str(iv.get("to") or "").upper() else base
    if lab:
        return lab.lower()
    if "BULKHEAD" in name.upper():
        return f"{name.lower()} (walls up to the {str(iv.get('to') or '').lower()})"
    return name.title().lower() if name else "this floor"


def _cite_sheets(fs: Sequence[Dict[str, Any]]) -> str:
    out = []
    for f in fs:
        s = str(f["sheet"])
        if s not in out:
            out.append(s)
    return ", ".join(out)


#: how a line was read: these tiers are a picture read by a model or OCR, the rest come from the sheet's own text
PICTURE_TIERS = ("vision_read", "vision", "ocr_grid_cell", "ocr_freeform", "ocr")


def _tier_note(fs: Sequence[Dict[str, Any]]) -> str:
    pic = sorted({str(f["sheet"]) for f in fs if not is_proof(f)})
    return (" (read from the picture of " + ", ".join(pic) + ")") if pic else ""


def fact_applies(f: Dict[str, Any], iv: Dict[str, Any]) -> bool:
    """Whether a printed slab thickness is the slab ABOVE this floor. A structural plan applies only to the level its
    title names (the "3RD FLOOR FRAMING PLAN" frames the 3rd floor's slab, the one above the 2nd floor); an assembly or a
    detail placed by its SL tag applies to an upper floor (floor type) or to the roof (roof type). Never a slab-on-grade."""
    to = str(iv.get("to_token") or "")
    if f.get("slab_tokens"):
        return to in f["slab_tokens"]
    if f["kind"] == "floor":
        return to.startswith("FLOOR_")
    if f["kind"] == "roof":
        return to == "ROOF"
    return False


#: what an option keeps of each figure it comes from: where it is, and HOW IT WAS READ (a copy that dropped these lost the caption)
_FACT_KEYS = ("sheet", "page_id", "page_number", "file_id", "file_hash", "quote", "tier", "needle", "context", "region",
              "read_by", "record_type", "glyph_exact", "structural", "composite", "proposed", "on_structural", "sheet_title", "bbox",
              "seen_only", "drawn_at")
#: how many figures seen beside an unread head are offered, the nearest first ("Another thickness" covers the rest)
MAX_SEEN = 4


def _comp_note(fs: Sequence[Dict[str, Any]]) -> str:
    c = next((f["composite"] for f in fs if f.get("composite")), None)
    return f" ({c['text']})" if c else ""


def wall_height(floor_to_floor_in: Any, slab_in: Any) -> Optional[Tuple[float, str]]:
    """THE wall height: today's floor to floor less a slab thickness, as (inches, "9'-8\""); None when no wall is left. The
    offered buttons, the structural proposal, a person's stored thickness (so the question, the takeoff and the export) all
    come through here; nothing stores a height and applies it later."""
    deck = Fraction(floor_to_floor_in) - Fraction(slab_in).limit_denominator(64)
    return None if deck <= 0 else (float(deck), f2f.feet_inches(deck))


#: what rows written before 2026-12-22 held as HEIGHTS, and the thickness each one stands for now
_HEIGHTS = ("picked_inches", "picked_text", "picked_cite", "against_structural_in", "rejected_proposal_in", "floor_to_floor_in")


def from_stored(row: Dict[str, Any], key: str) -> Dict[str, Any]:
    """THE MIGRATION, and the only place a stored height is read. A row keeps the slab THICKNESS; an older row that kept a
    height has its thickness worked out from the floor to floor it was shown with. Where that does not come out exactly
    there is no thickness, and the floor is asked again. Every height key is dropped."""
    then = ((row.get("evidence") or {}).get(key) or {}).get("f2f", row.get("floor_to_floor_in"))

    def slab(height):
        if height is None or then is None:
            return None
        v = float(then) - float(height)
        t = Fraction(v).limit_denominator(16)
        return float(t) if t > 0 and abs(float(t) - v) < 1e-6 else None
    out = {k: v for k, v in row.items() if k not in _HEIGHTS}
    for new, old in (("picked_slab_in", "picked_inches"), ("against_structural_slab_in", "against_structural_in"),
                     ("rejected_slab_in", "rejected_proposal_in")):
        if out.get(new) is None:
            out[new] = slab(row.get(old))
    return out


def pick_of(row: Dict[str, Any], q: Dict[str, Any]) -> Dict[str, Any]:
    """A stored row as it stands on this floor today: the person's thickness, and the wall height it gives from TODAY'S floor
    to floor (absent when the row has no readable thickness or it leaves no wall). `raw` is the row as stored."""
    a = from_stored(row, floor_key(q))
    a["raw"] = row
    slab = a.get("picked_slab_in")
    h = wall_height(q["floor_to_floor_in"], slab) if slab is not None else None
    if h:
        by = " entered by a person" if a.get("entered") else ""
        a.update(height_in=h[0], height_text=h[1],
                 cite=f"{h[1]} ({q['floor_to_floor']} floor to floor, {_inch_words(slab)} slab{by})")
    return a


def options_for(iv: Dict[str, Any], facts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The candidate deck heights of one floor, tallest first: the printed floor-to-floor less each distinct
    thickness printed for the slab above THAT floor, each with its figures and sheets. []: nothing printed to subtract."""
    use = [f for f in facts if fact_applies(f, iv)]
    by: Dict[Fraction, List[Dict[str, Any]]] = {}
    for f in use:
        by.setdefault(f["inches"], []).append(f)
    out = []
    for t in sorted(by):
        h = wall_height(iv["inches"], t)
        if not h:
            continue
        fs = by[t]
        what = "slab"
        out.append({
            "inches": h[0], "text": h[1],
            "figures": f"{iv['text']} floor to floor less {_trim(t)}\" {what}",
            "cite": (f"{h[1]} ({iv['text']} floor to floor, "
                     f"{_trim(t)}\" {what}{_comp_note(fs)} per {_cite_sheets(fs)}){_tier_note(fs)}"),
            "sheets": [str(f["sheet"]) for f in fs],
            "slab_in": float(t), "what": what, "facts": [{k: f.get(k) for k in _FACT_KEYS} for f in fs]})
    return sorted(out, key=lambda o: -o["inches"])


def _trim(x: Fraction) -> str:
    f = float(x)
    return str(int(f)) if f == int(f) else (f"{f:g}")


def input_hash(iv: Dict[str, Any], options: Sequence[Dict[str, Any]], types: Sequence[Dict[str, Any]]) -> str:
    """The identity of what a person was shown: the floor, its printed floor-to-floor, every option's figures
    and the full-height types. A change in any of them is a different question (the old answer is kept, not applied)."""
    key = "|".join([str(iv.get("from")), str(iv.get("to")), str(float(iv["inches"]))]
                   + [f"{o['inches']}:{o['slab_in']}:{','.join(o['sheets'])}" for o in options]
                   + sorted(f"{t.get('sheet')}:{t.get('title')}:{','.join(t.get('tags') or [])}:{t.get('layers_per_side')}:{t.get('layers_side1')}:{t.get('layers_side2')}"
                            for t in types))
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def question_id(project_id: Any, iv: Dict[str, Any], phash: str) -> str:
    return hashlib.sha1(f"{project_id}|deck_height|{iv.get('from')}|{phash}".encode("utf-8")).hexdigest()[:20]


def type_names(types: Sequence[Dict[str, Any]]) -> str:
    names = []
    for t in types:
        n = "/".join(t.get("tags") or []) or t.get("title") or "an unnamed type"
        if t.get("title") and t.get("tags"):
            n += f" ({t['title'].lower()})"
        if n not in names:
            names.append(n)
    return "; ".join(names)


def is_proof(f: Dict[str, Any]) -> bool:
    """A printed figure that may settle a height by itself: read from the sheet's own text. A picture read (vision, OCR)
    is the lowest tier (lib.plan_extract): nothing catches a misread digit, so it never settles alone.
    A CALLOUT row is not the sheet's own text either: plan_records labels every callout "text_layer" whatever read it,
    and the S-202/S-203 note rows come from the model's read of a page whose text layer holds ~34 words and no
    "THICKNESS" (the note is drawn as strokes). A callout is therefore a picture read here, whatever its tier says."""
    if str(f.get("tier") or "") == "registered_glyph" and not f.get("glyph_exact"):
        return False      # text read from outlined strokes counts only when every letter matched a trusted shape exactly
    return (str(f.get("tier") or "") not in PICTURE_TIERS and f.get("record_type") != "callout"
            and f.get("read_by") != "vision")


def structural_view(iv: Dict[str, Any], facts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every distinct slab thickness a STRUCTURAL plan prints for the slab above this floor, with the sheets, whether any
    of them is proof (the sheet's own text), and the places the plan notes another thickness (`others`)."""
    by: Dict[Fraction, List[Dict[str, Any]]] = {}
    for f in facts:
        if f.get("structural") and not f.get("seen_only") and fact_applies(f, iv):      # a seen figure is only offered
            by.setdefault(f["inches"], []).append(f)
    out = []
    for t in sorted(by):
        fs = by[t]
        deck = Fraction(iv["inches"]) - t
        if deck <= 0:
            continue
        sheets = [str(x) for x in dict.fromkeys(f["sheet"] for f in fs)]
        own = any(is_proof(f) for f in fs)
        # SECOND SOURCE: another sheet's own text, for the same slab, prints the same thickness. The architect's detail
        # (placed by its SL tag, read from the sheet's text) is read by a different path than the structural note.
        second = [] if own else [str(x) for x in dict.fromkeys(
            a["sheet"] for a in facts if _is_architect_fact(a) and fact_applies(a, iv) and is_proof(a)
            and a["inches"] == t and str(a["sheet"]) not in sheets)]
        out.append({"slab_in": float(t), "deck_in": float(deck), "text": f2f.feet_inches(deck),
                    "proof": own or bool(second), "second": second, "sheets": sheets,
                    "picture": any(not is_proof(f) for f in fs), "facts": fs,
                    "others": [o for f in fs for o in (f.get("others") or [])]})
    return out


def _is_architect_fact(f: Dict[str, Any]) -> bool:
    """An architect's figure: not a structural plan's, not a derived TYPICAL proposal, and not anything printed on a structural
    sheet. A proposal is never a source of any kind (it neither settles nor corroborates)."""
    return not f.get("structural") and not f.get("proposed") and not f.get("on_structural")


def architect_view(iv: Dict[str, Any], facts: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by: Dict[Fraction, List[Dict[str, Any]]] = {}
    for f in facts:
        if _is_architect_fact(f) and fact_applies(f, iv):
            by.setdefault(f["inches"], []).append(f)
    return [{"slab_in": float(t), "sheets": [str(x) for x in dict.fromkeys(f["sheet"] for f in by[t])],
             "fire": min((f["fire"] for f in by[t] if f.get("fire")), key=lambda x: (str(x.get("hours")), str(x.get("ul"))), default=None),
             "facts": by[t]} for t in sorted(by)]


def settle(iv: Dict[str, Any], facts: Sequence[Dict[str, Any]], section_sheet: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The deck height the STRUCTURAL plans settle for the slab above this floor, or None. Settled only when the structural
    plans that name this level print ONE thickness and at least one of those lines is the sheet's own text (the proof
    rule); a picture-read figure, or two structural figures that differ, settle nothing. `provenance` is the sentence the
    takeoff carries: the section's floor-to-floor, the structural sheet, and any place the plan or the architect differs."""
    sv = structural_view(iv, facts)
    if len(sv) != 1 or not sv[0]["proof"]:
        return None
    x = sv[0]
    t = Fraction(x["slab_in"]).limit_denominator(16)
    deck_in, deck_text = wall_height(iv["inches"], t) or (float(Fraction(iv["inches"]) - t), "")
    arch = architect_view(iv, facts)
    sheets = ", ".join(x["sheets"])
    tt = _trim(t)
    second = ", ".join(x.get("second") or [])
    parts = [f"height worked out from the drawings: {iv['text']} floor to floor"
             + (f" ({section_sheet})" if section_sheet else "")
             + f" less the {tt}\" slab{_comp_note(x['facts'])} the structural plan prints ({sheets})"
             + (f", and the architect's detail ({second}) prints the same {tt}\"" if second else "")]
    for o in x["others"]:
        parts.append(f"{o['sheet']} also prints {_trim(Fraction(o['inches']).limit_denominator(16))}\" for part of the slab, "
                     f"so {tt}\" is not claimed for that part")
    diff = [a for a in arch if abs(a["slab_in"] - x["slab_in"]) > 1e-6]
    if diff:
        parts.append("the architect prints " + " and ".join(f"{_trim(Fraction(a['slab_in']).limit_denominator(16))}\" ({', '.join(a['sheets'])})"
                                                          for a in diff)
                     + " instead; it is listed under Drawings that disagree and the structural figure is used")
    return {"slab_in": x["slab_in"], "inches": deck_in, "text": deck_text, "sheets": x["sheets"],
            "cite": f"{deck_text} ({iv['text']} floor to floor, {tt}\" slab per {sheets}, structural)",
            "architect": [{k: a[k] for k in ("slab_in", "sheets")} for a in arch], "others": x["others"],
            "second_source": x.get("second") or [], "picture": x["picture"],
            "provenance": "; ".join(parts)}


#: the name an extractor gives an untitled table ("Schedule 1"): not the drawing's words, and its number is no figure
_TABLE_NAME = re.compile(r"^\s*SCHEDULE\s+\d+\b", re.I)


#: THE EVIDENCE NEVER INTERPRETS (2026-12-22): a record with any digit or number word and any of these words is part of what a
#: person's answer stands on. Markers only decide how it is LISTED.
_EVIDENCE_SLAB = re.compile(r"SLAB|DECK|TOPPING|PLANK|\bFILL|\bPLATES?\b|\bMATS?\b|\bTHK|THICK|DEPTH|\bCONC(?:RETE)?\.?\s*(?:FLR|FLOOR)", re.I)


def _says_a_number(words: str) -> bool:
    return bool(_DIGIT.search(words) or _NUMBER_WORD.search(words))


def _own_words(r: Dict[str, Any]) -> str:
    q = str(r.get("quote") or "")
    return _TABLE_NAME.sub(" ", q) if str(r.get("record_type") or "") in ("schedule", "table") or "|" in q else q


#: any slab note, figure or not ("SLAB: SEE SCHEDULE", "10\" FLAT PLATE"): SHOWN to a person, never read for a figure
SLAB_MENTION = r"\bSLABS?\b|FLAT\s+PLATE|METAL\s+DECK"
_MENTION = re.compile(SLAB_MENTION, re.I)


def slab_mentions(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every structural record that speaks of a slab: {sheet, quote, tokens ("*": every level), foundation}."""
    out = []
    for r in rows or ():
        words = str(r.get("quote") or "")
        if not words or not _MENTION.search(words) or not is_structural_sheet(r):
            continue
        toks, foundation = ["*"], False
        try:
            title = r.get("sheet_title")
            placed = slab_tokens_of_title(title)
            foundation = is_foundation_title(title)
            if not foundation and TF.parse(title)["status"] == "named" and placed and len(placed) == len(_slab_levels_named(title)):
                toks = list(placed) + [x for x in named_levels(_q(r)) if x not in placed]
        except Exception:                                       # noqa: BLE001
            pass
        out.append({"sheet": str(r.get("sheet_number") or ""), "quote": " ".join(words.split()), "tokens": toks,
                    "foundation": foundation})
    return out


def _floor_notes(mentions: Sequence[Dict[str, Any]], texts: Sequence[Dict[str, Any]], unread: Sequence[Dict[str, Any]],
                 to: str, lowest: bool) -> List[Dict[str, str]]:
    """The slab notes that could apply to one floor, word for word with their sheets (a foundation sheet: the lowest only)."""
    found = [(m["sheet"], m["quote"]) for m in mentions
             if _covers(m["tokens"], to, lowest) and (lowest or not m["foundation"])]
    found += [((t.get("note") or {}).get("sheet"), (t.get("note") or {}).get("full")) for t in texts
              if t.get("note") and _covers(t["tokens"], to, lowest) and (lowest or not t.get("foundation"))]
    found += [(u.get("sheet"), u.get("full") or u.get("quote")) for u in unread
              if u.get("structural") and u.get("quote") and (lowest or not (u.get("foundation") or is_foundation_title(u.get("title"))))]
    seen: Dict[str, Dict[str, str]] = {}
    for sheet, words in found:
        if words:
            seen.setdefault(_note_key(sheet, words), {"sheet": str(sheet or ""), "quote": " ".join(str(words).split())})
    return sorted(seen.values(), key=lambda n: (_sheet_key(n["sheet"]), n["quote"]))


def slab_texts(rows: Iterable[Dict[str, Any]], neighbour_pages: Optional[Iterable[Any]] = None) -> List[Dict[str, Any]]:
    """EVERY record on a structural sheet that has a slab word and any digit or number word (and every SLAB THICKNESS head with what
    stands in its note box): its full text, spelling normalized and nothing else. Nothing here is interpreted. `tokens` is the levels
    its sheet covers, over-inclusive ("*": every level, whenever the title does not say exactly which; LOWEST: a foundation plan).
    The record's own words and place are kept beside it, so whatever is part of the evidence can be shown."""
    rows = [r for r in rows or () if r.get("quote")]
    try:
        rows = [r for r in _join_label_heads(rows, neighbour_pages)[0] if not r.get("seen_only")]
    except Exception:                                           # noqa: BLE001
        pass
    out = []
    for r in rows:
        if not is_structural_sheet(r):
            continue
        words = _own_words(r)
        members = list(r.get("head_members") or [])
        head = bool(_NOTE_HEAD.search(words))
        if not (head or members or (_EVIDENCE_SLAB.search(words) and _says_a_number(words))):
            continue
        toks, foundation = ["*"], False
        try:
            title = r.get("sheet_title")
            placed = slab_tokens_of_title(title)
            foundation = is_foundation_title(title)
            if foundation:
                pass                                            # as a general sheet: every floor
            elif TF.parse(title)["status"] == "named" and placed and len(placed) == len(_slab_levels_named(title)):
                toks = list(placed) + [x for x in named_levels(_q(r)) if x not in placed]
        except Exception:                                       # noqa: BLE001
            pass
        for piece in [r] + members:
            said = words if piece is r else _own_words(piece)
            full = _q(piece)
            out.append({"sheet": norm_text(r.get("sheet_number")), "tokens": toks, "text": norm_text(said),
                        "plan": is_floor_plan(r.get("sheet_title")),
                        "head": bool(head or members), "foundation": foundation,
                        "note": {"sheet": str(r.get("sheet_number") or ""), "title": r.get("sheet_title"), "why": "other", "tokens": toks,
                                 "structural": True, "full": full, "quote": full, "page_id": str(piece.get("page_id")),
                                 "page_number": piece.get("page_number"), "file_id": piece.get("file_id"), "file_hash": piece.get("file_hash"),
                                 "plan": is_floor_plan(r.get("sheet_title")), "region": None, "rows": _table_rows(piece), "bbox": list(_box(piece)) if _box(piece) else None}})
    return out


def _hash(x: Any) -> str:
    return hashlib.sha1(json.dumps(x, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]


def evidence_of(iv: Dict[str, Any], options: Sequence[Dict[str, Any]], texts: Sequence[Dict[str, Any]],
                unread: Sequence[Dict[str, Any]], struct: Sequence[Dict[str, Any]] = (), shown: Sequence[Dict[str, Any]] = (),
                lowest: bool = False) -> Dict[str, Any]:
    """What stood for ONE floor when it was asked: the floor to floor, the offered options, the multiset of the text of every slab record
    on the sheets covering it, and the plans covering it that could not be read. An answer is applied only while `hash` is unchanged.
    `f2f_text` and `struct` are kept beside it for the words of "what changed" and are not part of the hash."""
    to = str(iv.get("to_token") or "")
    base = {"f2f": round(float(iv["inches"]), 3),
            "offered": sorted([round(float(o["slab_in"]), 3), sorted({norm_text(x) for x in o.get("sheets") or []})]
                              for o in options if o.get("slab_in") is not None),
            "text": sorted([f"{t['sheet']}\t{t['text']}" for t in texts if _covers(t["tokens"], to, lowest)]
                           + sorted(_architect_shown(options, shown))),
            "unread": sorted({norm_text(u.get("sheet")) for u in unread if u.get("why") in ("unread", "floor")})}
    return dict(base, hash=_hash(base), f2f_text=iv.get("text"), struct=sorted({round(float(x["slab_in"]), 3) for x in struct}))


def evidence_was(iv: Dict[str, Any], options: Sequence[Dict[str, Any]], texts: Sequence[Dict[str, Any]], unread: Sequence[Dict[str, Any]],
                 read_typical: Sequence[Dict[str, Any]], shown: Sequence[Dict[str, Any]] = (), lowest: bool = False) -> List[str]:
    """The hashes the same drawings had while a TYPICAL plan that was read was counted as unread (until 2026-12-24). An answer stored with
    one of them was given on these very drawings: it stands. The typical plan is the one read today, or one whose note is in the
    evidence though today it covers none of the floors (another floor's own plan came into the set since)."""
    there = {t["sheet"] for t in texts if t.get("note") and t["note"].get("sheet") and TF.parse(t["note"].get("title"))["status"] == "typical"}
    out = []
    for more in ({norm_text(u.get("sheet")) for u in read_typical}, there - {norm_text(u.get("sheet")) for u in unread if u.get("why") in ("unread", "floor")}):
        if more:
            was = list(unread) + [{"sheet": s, "why": "unread"} for s in sorted(more)]
            out.append(evidence_of(iv, options, texts, was, shown=shown, lowest=lowest)["hash"])
    return list(dict.fromkeys(out))


def _with_notes(evidence: Dict[str, Any], notes: Sequence[Dict[str, str]]) -> Dict[str, Any]:
    """The evidence of a floor with no question, with every slab note shown under it: what is shown is what was answered."""
    if not notes:
        return evidence
    base = {k: evidence[k] for k in ("f2f", "offered", "text", "unread")}
    base["notes"] = sorted(_note_key(n["sheet"], n["quote"]) for n in notes)
    return dict(evidence, notes=base["notes"], hash=_hash(base))


def _note_key(sheet: Any, words: Any) -> str:
    return f"{norm_text(sheet)}\t{norm_text(_TABLE_NAME.sub(' ', str(words or '')))}"


def _architect_shown(options: Sequence[Dict[str, Any]], shown: Sequence[Dict[str, Any]]) -> set:
    """every slab or deck note of the architect's that the question shows: the ones its figures were read from, and those listed"""
    out = {_note_key(f.get("sheet"), f.get("quote")) for o in options for f in o.get("facts") or [] if not _on_structural(f)}
    return out | {_note_key(u.get("sheet"), u.get("full") or u.get("quote")) for u in shown
                  if not u.get("structural", True) and (u.get("full") or u.get("quote"))}


def question_evidence(q: Dict[str, Any]) -> str:
    """the hash a question's screen echoes back with its answer: over the evidence of every floor it covers"""
    by = q.get("evidence_by") or {floor_key(q): q.get("evidence") or {}}
    return _hash(sorted([k, (v or {}).get("hash")] for k, v in by.items()))


def _shown_hashes(members: Sequence[Dict[str, Any]]) -> List[str]:
    """question_evidence of the floors as they are, as a screen of today and one opened before an update (evidence_was) echoes it"""
    of = lambda pick: question_evidence({"evidence_by": {floor_key(m): {"hash": pick(m.get("evidence_was") or [m["evidence"]["hash"]])} for m in members}})
    return [question_evidence({"evidence_by": {floor_key(m): m["evidence"] for m in members}}), of(lambda x: x[0]), of(lambda x: x[-1])]


def screen_evidence(q: Dict[str, Any], no_button: bool) -> str:
    """what a screen echoes: the hash of what it showed, and whether it had the No button. The same question (the same id) is shown
    with and without it, so only the screen can say which of the two its "not_sure" came from."""
    return f"{question_evidence(q)}:{NO if no_button else NOT_SURE}"


def _in(x: Any) -> str:
    return _trim(Fraction(float(x)).limit_denominator(16)) + '"'


def change_parts(old: Dict[str, Any], new: Dict[str, Any]) -> List[Tuple[str, str, Tuple[str, ...]]]:
    """What is different on the drawings since an answer was given: [(what, sheet or "", its figures)], one per short sentence
    (change_words). A sheet the floor did not have then was ADDED for it, and one it has no more is no longer used: neither "now
    prints" nor "changed", which would be said of a sheet that says what it always said."""
    out: List[Tuple[str, str, Tuple[str, ...]]] = []
    if old.get("f2f") != new.get("f2f"):
        out.append(("f2f", "", (str(new.get("f2f_text")), str(old.get("f2f_text")))))
    was, now_ = Counter(old.get("text") or []), Counter(new.get("text") or [])
    added, removed = now_ - was, was - now_

    def figures(c):
        by: Dict[str, Counter] = {}
        for row, n in c.items():
            sheet, _, text = row.partition("\t")
            by.setdefault(sheet, Counter())
            # feet and inches are one figure, printed whole ("1'-2\"", never its last part)
            for m in re.findall(r"(?<![\d.'@])(\d+'\s?-?\s?\d+(?:\s\d/\d+|\.\d+)?\"|\d+(?:\.\d+)?\")", re.sub(r"#\d{1,2}@\S+", " ", text)):
                by[sheet][m] += n
        return by
    fa, fr, had, has = figures(added), figures(removed), figures(was), figures(now_)
    then_, today = _sheets_of(old), _sheets_of(new)
    unread = set(new.get("unread") or [])
    for sheet in sorted(set(fa) | set(fr) | (then_ ^ today), key=_sheet_key):
        if sheet not in then_:
            slabs = [_in(t) for t, sheets in new.get("offered") or [] if sheet in sheets]
            seen = slabs or sorted(has.get(sheet, {}))
            out.append(("added unread", sheet, ()) if sheet in unread else ("added", sheet, tuple(seen) if len(seen) <= 3 else ()))
            continue
        if sheet not in today:
            out.append(("gone", sheet, ()))
            continue
        # "now prints" only what the sheet did not print before; "no longer" only what it prints nowhere now
        a = sorted(set(fa.get(sheet, {})) - set(had.get(sheet, {})))
        r = sorted(set(fr.get(sheet, {})) - set(has.get(sheet, {})))
        out.append(("now", sheet, (" and ".join(a), " and ".join(r))) if a else ("stop", sheet, tuple(r)) if r else ("note", sheet, ()))
    was_n, now_n = set(old.get("notes") or []), set(new.get("notes") or [])
    out += [("new note", s, ()) for s in sorted({n.partition("\t")[0] for n in now_n - was_n}, key=_sheet_key)]
    out += [("old note", s, ()) for s in sorted({n.partition("\t")[0] for n in was_n - now_n}, key=_sheet_key)]
    told = {s for _w, s, _f in out}
    out += [("unread", s, ()) for s in sorted(unread - set(old.get("unread") or []), key=_sheet_key) if s not in told]
    said = " ".join(change_words(p) for p in out)
    off = lambda e: {x[0] for x in e.get("offered") or []}
    for what, some in (("gives", off(new) - off(old)), ("lost", off(old) - off(new))):
        out += [(what, "", (_in(t),)) for t in sorted(some) if not re.search(r"(?<![\d.])" + re.escape(_in(t)), said)]
    return list(dict.fromkeys(out))


def change_words(part: Tuple[str, str, Tuple[str, ...]], sheets: Sequence[str] = (), floors: int = 1) -> str:
    """One short sentence for one kind of change, true of every sheet and floor it is said for: 'S-204 now prints 10" (it printed 8").'
    / '9 sheets were added for these floors and print 8".' More than three sheets are a count: each is named on its picture."""
    what, sheet, figs = part
    sheets = list(sheets) or [sheet]
    one = len(sheets) == 1
    s, here = _few_sheets(sheets, _and(sheets)), "this floor" if floors == 1 else "these floors"
    if what == "f2f":
        return f"The floor to floor is now {figs[0]} (it was {figs[1]})."
    if what == "now":
        return f"{s} now print{'s' if one else ''} {figs[0]}" + (f" ({'it' if one else 'they'} printed {figs[1]})." if figs[1] else ".")
    if what in ("added", "added unread"):
        return (f"{s} {'was' if one else 'were'} added for {here}"
                + (" and could not be read." if what != "added" else f" and print{'s' if one else ''} {_and(figs)}." if figs else "."))
    return {"gone": f"{s} {'is' if one else 'are'} no longer used for {here}.",
            "stop": f"{s} no longer print{'s' if one else ''} {' and '.join(figs)} there.",
            "note": f"A slab note on {s} changed.",
            "new note": f"{s} {'has' if one else 'have'} a slab note that was not shown when this was answered.",
            "old note": f"A slab note shown from {s} when this was answered is not there now.",
            "unread": f"The app can no longer read the slab note on {s}.",
            "gives": f"The drawings now also give {figs[0]}." if figs else "", "lost": f"The drawings no longer give {figs[0]}." if figs else "",
            "bad": "The earlier answer could not be read."}[what]


def evidence_changes(old: Dict[str, Any], new: Dict[str, Any]) -> List[str]:
    """What is different on one floor's drawings since an answer was given, one short sentence each."""
    return list(dict.fromkeys(change_words(p) for p in change_parts(old, new)))


def _listed(unread: Iterable[Dict[str, Any]], others: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """every slab note the app did not take a thickness from, asked or not, once per sheet and text"""
    out: Dict[Any, Dict[str, Any]] = {}
    for u in list(unread) + list(others):
        if u.get("quote"):
            out.setdefault((norm_text(u.get("sheet")), norm_text(u.get("full") or u.get("quote"))), u)
    return sorted(out.values(), key=lambda u: (_sheet_key(str(u.get("sheet"))), str(u.get("full") or u.get("quote"))))


# ── the lists a person reads ────────────────────────────────────────────────
# The fingerprint (slab_texts) is what keeps an answer honest; these lists are only for reading. A note is COUNTED when it could state a
# thickness; every other one is still listed, uncounted.

_INCH_UNIT = r"(?:\"|-?\s*(?:INCH(?:ES)?\b|IN\b|MM\b|CM\b))"
_FEET_INCHES = re.compile(r"(?<![\d.])(\d+)'\s*-?\s*(\d+(?:\.\d+)?)\"?")
_INCH_FIGURE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(" + _INCH_UNIT + ")")
_BESIDE = r"(?:THK|THICK(?:NESS)?|SLAB|DECK|TOPPING)S?"
_BARE_AFTER = re.compile(r"(?<![A-Z])" + _BESIDE + r"(?![A-Z])[\s:=,\-]*(\d+(?:\.\d+)?)(?![\d.'\"/A-Z])")
_BARE_BEFORE = re.compile(r"(?<![\d.A-Z#@/\-'\"])(\d+(?:\.\d+)?)[\s\-]*(?=" + _BESIDE + r"(?![A-Z]))")
_NOTE_NUMBER = re.compile(r"^\s*\d{1,2}\s*\.+\s*(?=[A-Za-z])")
#: a note's own list number ("5.", "NOTE 3:", "1.."): no figure
_LIST_NUMBER = re.compile(r"(?:^|(?<=\|))\s*(?:(?:GENERAL\s+)?NOTES?\s*\d{0,2}\s*[:.)-]?\s*)?(?:\d{1,2}(?:\.\d{1,2}){0,3}\s*[.)]+\s*(?=[A-Za-z]))?", re.I)


def thickness_figures(q: Any, prefixes: Iterable[str] = ()) -> List[float]:
    """The figures of a note that could be a thickness, in inches: an inch figure in any spelling (quote marks, INCH, IN, MM, in words,
    feet and inches) outside a bar callout's spacing, or a bare number directly beside THK / THICK / SLAB / DECK / TOPPING. A full
    drawing scale, a note's own list number and every number with a marker of its own are none of them."""
    t = norm_text(_NOTE_NUMBER.sub(" ", str(q or "")))
    t = _strip_marked(q, _SCALE.sub(" ; ", t), prefixes)
    out: List[float] = []

    def take(rx, value):
        nonlocal t
        out.extend(value(m) for m in rx.finditer(t))
        t = rx.sub(" ; ", t)
    take(_FEET_INCHES, lambda m: float(m.group(1)) * 12 + float(m.group(2)))
    take(_INCH_FIGURE, lambda m: float(m.group(1)) / (25.4 if "MM" in m.group(2) else 2.54 if "CM" in m.group(2) else 1))
    take(_SPELLED, lambda m: _word_value(m.group(0)))
    take(_BARE_AFTER, lambda m: float(m.group(1)))
    take(_BARE_BEFORE, lambda m: float(m.group(1)))
    return out


def _units(u: Dict[str, Any]) -> List[str]:
    """the pieces of a note a person reads: the note itself, or a table's rows (its cells where the rows are not kept)"""
    q = str(u.get("full") or u.get("quote") or "")
    rows = u.get("rows")
    if not rows and "|" not in q:
        return [q]
    parts = [" ".join(row) for row in rows] if rows else q.split("|")
    out = [re.sub(r"\s+", " ", _TABLE_NAME.sub(" ", p)).strip() for p in parts]
    out = list(dict.fromkeys(x for x in out if x))
    # a label in one cell and its bare number in the next
    pairs = [f"{a} {b}" for a, b in zip(out, out[1:]) if re.fullmatch(r"\d+(?:\.\d+)?", b) and re.search(_BESIDE + "$", a, re.I)]
    return [x for x in out if not any(x in p.split(" ") or p.startswith(x + " ") for p in pairs)] + pairs


def note_figures(u: Dict[str, Any], prefixes: Iterable[str] = ()) -> List[float]:
    return [v for x in _units(u) for v in thickness_figures(x, prefixes)]


def _own_bubbles(text: str, sheet: str) -> str:
    """`text` without the drawing-mark numbers beside the note's OWN sheet number: 1-2 digits before it when they follow an
    inch mark, O.C., PSI or PLAN ('... PSI. 1 S-202'), and 1-2 digits after it at the very end of the note ('... S-401 3')."""
    m = re.match(r"\s*([A-Z]{1,3})\s?-?\s?(\d+)(\.\d+)?", one_trade(sheet).upper())
    if not m:
        return text
    own = rf"(?<![A-Z]){m.group(1)}\s?-?\s?{m.group(2)}(?:{re.escape(m.group(3) or '.00')})?(?![\d]|\.\d)"
    text = re.sub(rf'(["\u201d\u2033]|(?<![A-Z])[O0]\.? ?C\b\.?|(?<![A-Z])PSI\b\.?|(?<![A-Z])PLAN\b)(\s*)(?<![\d.#@/-])\d{{1,2}}(?=\s+{own})',
                  r"\1 ; ", text, flags=re.I)
    return re.sub(rf"({own})\s+\d{{1,2}}\s*$", r"\1 ;", text, flags=re.I)


def _note_numbers(u: Dict[str, Any], prefixes: Iterable[str]) -> List[str]:
    """the unmarked numbers of a listed note: its own list numbers and the extractor's table name aside"""
    text = _TABLE_NAME.sub(" ", str(u.get("full") or u.get("quote") or ""))
    own = ""
    if "*" in (u.get("tokens") or []) and TF.sheet_role(str(u.get("title") or "")) != "plan":
        own = str(u.get("sheet") or "")                      # a general or details sheet
    return unmarked_numbers(_LIST_NUMBER.sub(" ", _own_bubbles(text, str(u.get("sheet") or ""))), prefixes=prefixes, bubble_of=own)


def _says_only(u: Dict[str, Any], values: Sequence[float], prefixes: Iterable[str]) -> bool:
    """every number the note states is one of `values`"""
    for n in _note_numbers(u, prefixes):
        v = _word_value(n) if n[0].isalpha() else float(n)
        if not any(_eq(v, s) for s in values):
            return False
    return True


def _figure_parts(u: Dict[str, Any]) -> List[str]:
    """of a table: the cells that hold a figure on their own, else the rows that do"""
    cells = [re.sub(r"\s+", " ", _TABLE_NAME.sub(" ", c)).strip() for row in u.get("rows") or [] for c in row]
    return list(dict.fromkeys(c for c in cells if thickness_figures(c))) or [x for x in _units(u) if thickness_figures(x)]


def note_cell(u: Dict[str, Any]) -> Optional[str]:
    """for a table: the row or cell that holds the figure (the picture is cut to it)"""
    if not u.get("rows") and "|" not in str(u.get("full") or u.get("quote") or ""):
        return None
    return next(iter(_figure_parts(u)), None)


def note_words(u: Dict[str, Any]) -> str:
    """the note's own words, never a table's syntax: of a table, the rows that hold a figure, else its words"""
    units = _units(u)
    if len(units) == 1 and "|" not in str(u.get("full") or u.get("quote") or ""):
        return str(u.get("quote") or "")
    with_figure = _figure_parts(u)
    words = "; ".join(with_figure) if with_figure else ", ".join(units)
    return words if len(words) <= 300 else words[:300].rsplit(" ", 1)[0] + " ..."


def _was_read(q: Dict[str, Any], u: Dict[str, Any]) -> bool:
    """the question was read from this record and used every figure in it"""
    full = str(u.get("full") or u.get("quote") or "")[:400]
    used = [(f, o.get("slab_in")) for o in q.get("options") or [] for f in o.get("facts") or []
            if f.get("page_id") == u.get("page_id") and str(f.get("quote") or "") == full and o.get("slab_in") is not None]
    prefixes = q.get("sheet_prefixes") or ()
    figures = note_figures(u, prefixes)
    said = [s for _f, s in used]
    words = str(u.get("full") or u.get("quote") or "")
    own = re.match(r"([A-Z]+)-?(\d+)", one_trade(norm_text(u.get("sheet"))))
    if own:                                                  # its own callout after the figure ('8" 1 S-202.00')
        words = re.sub(r'(?<=["\u201d\u2033]) ?\d{1,2} +(?=' + own.group(1) + r"\s?-?\s?" + own.group(2) + r"(?!\d))", " ", words, flags=re.I)
    return (bool(used) and len(figures) <= len(used) and all(any(_eq(v, s) for s in said) for v in figures)
            and _says_only(dict(u, full=words), said, prefixes))


def _meet(a: Sequence[float], b: Sequence[float]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _read_twice(q: Dict[str, Any], u: Dict[str, Any]) -> bool:
    """The same note read a second time (a table over the note column, say): it lies on the source note's sheet, its box meets the
    source note's box (the note's own, else the note column it was read in), and every figure in it is the source's."""
    prefixes = q.get("sheet_prefixes") or ()
    figures, box = note_figures(u, prefixes), u.get("bbox")
    if not figures or not box:
        return False
    near = [o["slab_in"] for o in q.get("options") or [] for f in o.get("facts") or []
            if o.get("slab_in") is not None and f.get("page_id") == u.get("page_id")
            and (f.get("bbox") or f.get("region")) and _meet(box, f.get("bbox") or f.get("region"))]
    return bool(near) and all(any(_eq(v, s) for s in near) for v in figures) and _says_only(u, near, prefixes)


def note_lists(q: Dict[str, Any], unread: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The notes of one question: `notes` (they state a number with no marker of its own, on the sheets of these floors),
    `general_notes` (the same on sheets that cover every floor) and `also_notes` (the rest, the source note read a second time
    included). `n` is the note's place in the crop route's list."""
    own: List[Dict[str, Any]] = []
    general: List[Dict[str, Any]] = []
    also: List[Dict[str, Any]] = []
    prefixes = q.get("sheet_prefixes") or ()
    for i, u in enumerate(_listed(unread, q.get("other_notes") or [])):
        if _was_read(q, u):
            continue
        row = {"sheet": u["sheet"], "quote": note_words(u), "n": i}
        counted = bool(_note_numbers(u, prefixes)) and not _read_twice(q, u)
        (also if not counted else general if "*" in (u.get("tokens") or ["*"]) else own).append(row)
    n, g, a = len(own), len(general), len(also)
    return {"notes": own, "notes_line": "" if not n else f"{n} other slab note{'' if n == 1 else 's'} on these sheets",
            "general_notes": general, "general_line": "" if not g else f"{g} general slab note{'' if g == 1 else 's'} for every floor",
            "also_notes": also,
            "also_line": "" if not a else f"Also on these sheets: {a} more slab note{'' if a == 1 else 's'}"}


def answer_words(a: Dict[str, Any], floors: Optional[str] = None) -> str:
    """'Ann chose 8" slab for the 2nd floor.' for the line after someone else answered. `floors`: said instead of the row's own
    floor ("": none)."""
    who = a.get("unsure_by_name" if a.get("unsure") else "answered_by_name") or "Someone"
    floors = (_the(a["floor"]) if a.get("floor") else "") if floors is None else floors
    where = f" for {floors}" if floors else ""
    if a.get("unsure") or a.get("answer") != PICK:
        did = tapped_of(a)
        if did == SPLIT:
            return f'{who} tapped "{SPLIT_WORDS}"{where}.'
        if did != NOT_SURE:
            return _no_words(from_stored(a, str(a.get("key") or "")), who) + f"{where}."
        return f"{who} answered Not sure{where}."
    t = _said(a)
    return f"{who} chose {t + ' slab' if t else 'a thickness'}{where}."


def tapped_of(a: Dict[str, Any]) -> Optional[str]:
    """The button behind a row that is no pick, or no longer one: NO, NOT_SURE or SPLIT. None for a row an earlier version stored
    that cannot tell a No from a Not sure (both were kept as the figure turned down): its words must be true of both."""
    if a.get("tapped"):
        return a["tapped"]
    # an earlier version raised a row's revision for "These floors are different" and wrote nothing else of the tap
    if a.get("unsure") and a.get("from_rev") is not None and int(a.get("rev") or 0) != int(a["from_rev"]) + 1:
        return SPLIT
    if a.get("choice") == UNSURE or (a.get("rejected_slab_in") is None and a.get("rejected_proposal_in") is None):
        return NOT_SURE
    by = a.get("rejected_by_name")
    return NOT_SURE if by and by != _not_sure_by(a) else None


def _no_words(a: Dict[str, Any], by: Optional[str]) -> str:
    """'Bo said 8" was not right' of a No that was tapped; of an earlier version's row that may have been a Not sure,
    'Bo did not confirm 8"' (no full stop)"""
    fig = _in(a["rejected_slab_in"]) if a.get("rejected_slab_in") is not None else "the figure"
    if a.get("rejected_with_no"):
        return f"{by or 'Someone'} said {fig} was not right"
    return f"{by} did not confirm {fig}" if by else f"{fig} was not confirmed"


def _said(a: Dict[str, Any]) -> str:
    """the slab thickness an answer picked, as printed ('8"'): stored, else the floor to floor less the picked height"""
    try:
        t = a.get("picked_slab_in")
        if t is None:
            t = from_stored(a, str(a.get("key") or ""))["picked_slab_in"]
        return _in(t) if float(t) > 0 else ""
    except (KeyError, TypeError, ValueError):
        return ""


def keyed_storeys(levels: Dict[str, Any]) -> List[Tuple[Dict[str, Any], str]]:
    """[(storey, its floor's own identity)]: the printed name and which one of that name it is, in the section's order.
    Never the level token, which MAIN ROOF and LOWER ROOF share."""
    names: Counter = Counter()
    out = []
    for iv in storey_intervals(levels):
        name = re.sub(r"\s+", " ", str(iv.get("from") or iv.get("from_token") or "")).strip().upper()
        names[name] += 1
        out.append((iv, f"{name}#{names[name]}"))
    return out


def build_questions(project_id: Any, levels: Optional[Dict[str, Any]], facts: Sequence[Dict[str, Any]],
                    types: Sequence[Dict[str, Any]], unread: Sequence[Dict[str, Any]] = (),
                    texts: Sequence[Dict[str, Any]] = (), mentions: Sequence[Dict[str, Any]] = (),
                    notes_unchecked: bool = False) -> Dict[str, Any]:
    """{"questions": [...], "not_asked": [{floor, why}], "why_none": str|None}. One entry per storey interval, for a
    set that prints a full-height wall type. `state` is "settled" where the structural plans settle the slab (settle()),
    else "ask". These are the FLOORS; who is asked what (one question for all floors that offer the same heights, a
    stored pick that differs from the structural plan) is plan_asks(), because it depends on the stored answers.
    `unread` (unread_structural): structural plans that cover floors but print no readable slab figure; a floor they cover
    carries them as `unread_structural`, so its question can say so and show the sheet. It is not part of the question's
    identity (an answer stays valid when a sheet becomes readable: the options change, and that changes the identity)."""
    if not types:
        return {"questions": [], "not_asked": [],
                "why_none": "no wall type prints a full-height assembly (slab to underside of deck), so every wall "
                            "square foot stays refused: " + NO_CEILING_HEIGHT}
    if not levels or not levels.get("intervals"):
        return {"questions": [], "not_asked": [],
                "why_none": "the set prints no floor-to-floor the app can read"}
    qs, skipped, quiet = [], [], []
    read_typical, unread = [u for u in unread if u.get("read")], [u for u in unread if not u.get("read")]
    prefixes = sheet_prefixes([t["sheet"] for t in texts] + [u.get("sheet") for u in unread] + [f.get("sheet") for f in facts]
                              + [t.get("sheet") for t in types] + [levels.get("sheet")])
    for at, (iv, key) in enumerate(keyed_storeys(levels)):
        lowest = at == 0
        opts = options_for(iv, facts)
        label = floor_label(iv)
        to = str(iv.get("to_token") or "")
        here = [u for u in unread if _covers(u["tokens"], to, lowest)]
        if not lowest:                                 # a foundation sheet is listed here, and never blocks
            here = [dict(u, why="other") if u.get("foundation") else u for u in here if u.get("quote") or not u.get("foundation")]
        others = [u for u in here if u.get("why") == "other"]
        unread_here = [u for u in here if u.get("why") != "other"]
        # INVARIANT: a level settles only if EVERY slab-related record on EVERY structural sheet whose title covers it was fully read.
        # A record that asks (a note the template did not read, a deck without its depth, a title that names a level not placed, a
        # failed read) makes the level ask, whatever another sheet prints.
        blockers = [u for u in here if u.get("why") in ("note", "deck", "title") and u.get("structural")]
        # INVARIANT: a floor a structural slab head or plan covers has a question, with or without a figure to offer: a person
        # can always enter the thickness
        # ASKED only when there is something of this floor's to look at: a slab head on a floor or framing plan that covers it, or
        # a figure of its own (read, seen, or printed on its own plan). A general or foundation note alone never asks.
        reason = bool(opts) or any(t.get("head") and t.get("plan") and _covers(t["tokens"], to, lowest) for t in texts) or any(
            u.get("plan") and u.get("quote") and note_figures(u, prefixes) for u in unread_here + others)
        for i, o in enumerate(opts, 1):
            o["id"] = f"o{i}"
        h = input_hash(iv, opts, types)
        # a floor-to-floor read from a picture of the section (or a scanned page) never settles a height by itself
        f2f_picture = levels.get("proof") is False
        st = None if (f2f_picture or blockers) else settle(iv, facts, levels.get("sheet"))
        # INVARIANT: every text the evidence holds can be opened from the question (the lists and the picture route read these)
        listed_ = {_note_key(u.get("sheet"), u.get("full") or u.get("quote")) for u in unread_here + others if u.get("quote")}
        extra = {_note_key(t["note"]["sheet"], t["note"]["full"]): t["note"] for t in texts if t.get("note") and _covers(t["tokens"], to, lowest)}
        source_ = {"options": opts, "sheet_prefixes": sorted(prefixes)}       # the note a figure was read from opens from its button
        others = others + [v for k, v in extra.items() if k not in listed_ and not _was_read(source_, v)]
        (qs if reason else quiet).append({
            "kind": "deck_height", "id": question_id(project_id, dict(iv, **{"from": key}), h), "input_hash": h, "key": key,
            "floor": label, "level": iv.get("from"), "level_token": iv.get("from_token"),
            "up_to": iv.get("to"), "floor_to_floor_in": float(iv["inches"]), "floor_to_floor": iv["text"],
            "section_sheet": levels.get("sheet"), "options": opts,
            "state": "settled" if st else "ask", "settled": st,
            #: every structural figure printed for this floor's slab (any tier), so a pick can be held against it
            "struct": [{k: x[k] for k in ("slab_in", "deck_in", "text", "proof", "picture", "sheets", "others", "second")}
                       for x in structural_view(iv, facts)],
            "signature": _signature(opts),
            "unread_structural": unread_here, "other_notes": others, "sheet_prefixes": sorted(prefixes),
            "evidence": evidence_of(iv, opts, texts, unread_here, structural_view(iv, facts), shown=unread_here + others, lowest=lowest),
            "evidence_was": evidence_was(iv, opts, texts, unread_here, read_typical, shown=unread_here + others, lowest=lowest),
            "f2f_picture": f2f_picture,
            "types": [{k: t.get(k) for k in ("sheet", "title", "tags", "layers_per_side", "each_side", "layers_side1", "layers_side2")} for t in types],
        })
        if not reason:
            notes = _floor_notes(mentions, texts, unread_here + others, to, lowest)
            why = _why_not_asked(unread_here, {n["sheet"] for n in notes}, notes_unchecked)
            quiet[-1].update(quiet=True, state="ask", settled=None, why_not=why, slab_notes=notes,
                             evidence=_with_notes(quiet[-1]["evidence"], notes))
            skipped.append({"floor": label, "key": key, "why": why})
    #: a floor nothing asks about still has its stored answers: with_answered() brings it back when there is one
    return {"quiet": quiet, "questions": qs, "not_asked": skipped, "notes_unchecked": notes_unchecked, "why_none": None if qs else
            "no printed slab or deck thickness; the full-height walls' height cannot be offered from the drawings"}


def _why_not_asked(unread: Sequence[Dict[str, Any]], noted: set, unchecked: bool = False) -> str:
    """Why a floor has no slab question, in sentences that are true of the set: the slab notes that could not be read, the
    structural plans the app could not tie to a floor, and what was (or was not) found on this floor's own plan. `noted`:
    the sheets with a slab note to show. `unchecked`: the slab notes could not all be read just now, so no sheet is said
    to have none."""
    missed = [u for u in unread if u.get("structural") and not u.get("foundation")]
    untied = sorted({str(u.get("sheet")) for u in missed if u.get("why") == "floor"}, key=_sheet_key)
    failed = sorted({str(u.get("sheet")) for u in missed if u.get("why") not in ("floor", "unread")}, key=_sheet_key)
    plans = sorted({str(u.get("sheet")) for u in missed if u.get("plan") and u.get("why") == "unread"}, key=_sheet_key)
    out = [f"The slab note on {x} could not be read." for x in failed]
    said_unchecked = False
    for x in plans:
        if x in noted:
            out.append(f"The app could not read a slab thickness on {x}, the structural plan for this floor.")
        elif unchecked:
            said_unchecked = True
            out.append(f"The app could not check {x} for a slab note just now. Try again in a few minutes.")
        else:
            out.append(f"{x} is the plan for this floor, but the app found no slab note on it.")
    # "none was found" is said only when no structural plan was left untied to a floor: one of those may be this floor's
    if not plans and not untied and not any(u.get("plan") and str(u.get("sheet")) in failed for u in missed):
        out.append("No structural plan for this floor was found in the set.")
    out += [f"{x} has a slab note, but the app could not tell which floor it is." if x in noted else
            f"{x} is a structural plan, but the app could not tell which floor it is." for x in untied]
    if unchecked and not said_unchecked:
        out.append("The app could not check the structural sheets for slab notes just now. Try again in a few minutes.")
    return " ".join(out)


def no_slab_line(row: Dict[str, Any]) -> str:
    """'The 3rd floor: no structural plan for this floor was found in the set.'"""
    floor, why = str(row["floor"]), str(row["why"])
    if why[1:2].islower():
        why = why[0].lower() + why[1:]
    return f"{floor if floor.lower().startswith('the ') else 'The ' + floor}: {why}"


def no_slab_floors(built: Dict[str, Any], answers: Dict[str, Dict[str, Any]], types: Sequence[Dict[str, Any]],
                   walls: Optional[Dict[str, set]]) -> List[Dict[str, Any]]:
    """The floors that have no slab question and need one for their full-height walls: [{floor, key, level_token, why,
    question}]. `walls`: {level token: the wall types measured on it, "" for a wall of no type}, or None. A floor is left
    out only when its walls are measured and none can be full height."""
    asked = {floor_key(q) for q in built.get("questions") or []}
    tags = {t for x in types for t in x.get("tags") or []}
    out = []
    for q in built.get("quiet") or []:
        here = (walls or {}).get(q.get("level_token"))
        if floor_key(q) in asked or (here and tags and "" not in here and not here & tags):
            continue
        out.append({"floor": q["floor"], "key": floor_key(q), "level_token": q.get("level_token"), "why": q.get("why_not") or "",
                    "notes": q.get("slab_notes") or [], "question": q})
    return out


def _signature(opts: Sequence[Dict[str, Any]]) -> str:
    """Two floors with the same signature offer the same slab thicknesses, in the same order. The floor to floor is no part of it: a
    person is asked for a THICKNESS, once, and each floor's wall height is worked out from its own floor to floor."""
    return ",".join(f"{o['slab_in']}" for o in opts)


# ── the answer ──────────────────────────────────────────────────────────────

def with_answered(built: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """The built questions plus every floor that is no longer asked about but has a stored pick: an answer never drops out
    silently."""
    back = [q for q in built.get("quiet") or []
            if any(a.get("answer") == PICK for a in _mine(q, answers))]
    if not back:
        return built
    keys = {floor_key(q) for q in back}
    order = {floor_key(q): i for i, q in enumerate(list(built["questions"]) + back)}
    return dict(built, questions=sorted(list(built["questions"]) + back, key=lambda q: order[floor_key(q)]),
                not_asked=[x for x in built["not_asked"] if x.get("key") not in keys], why_none=None)


def role_name(role: Any) -> str:
    return ROLE_NAMES.get(str(role or "").lower(), str(role or "").title() or "Team member")


def floor_key(q: Dict[str, Any]) -> str:
    """The identity a stored answer keeps for a floor: the storey interval's own (build_questions)."""
    return str(q.get("key") or q.get("level_token") or q.get("level") or q.get("floor") or "")


#: the one answers document of a project: {_id, project_id, company_id, kind, rev, floors: [one row per floor]}. The deck-height
#: questions are read from the current drawings, not per drawing track, so there is one track.
FLOORS_KIND = "deck_floors"


def floors_doc_id(project_id: Any) -> str:
    return f"floors:{project_id}:filed"


def floor_entry(key: str, answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """the current row of one floor in the project's answers document"""
    for a in answers.values():
        if a.get("kind") == FLOORS_KIND:
            for e in a.get("floors") or []:
                if e.get("key") == key:
                    return e
    return None


def floor_rev(key: str, entry: Optional[Dict[str, Any]], doc_or_answers: Any) -> int:
    """The revision of one floor that a screen must have seen to save over it: its row's, or the one a split gave it (a split
    raises every floor in it, answered or not, so a screen drawn before it is stale)."""
    docs = [doc_or_answers] if doc_or_answers and doc_or_answers.get("kind") == FLOORS_KIND else list((doc_or_answers or {}).values())
    split = [int((d.get("split_rev") or {}).get(key) or 0) for d in docs if isinstance(d, dict) and d.get("kind") == FLOORS_KIND]
    return max([int((entry or {}).get("rev") or 0)] + split)


class Refused(Exception):
    """an answer that was not saved: `code` is drawings_changed | answered_by_other | refresh | invalid"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


DRAWINGS_CHANGED = "The drawings changed since this screen was opened, so your answer was not saved. Look at the question again."
REFRESH = "Please close and reopen this screen (or refresh the app), then answer again."
REGROUPED = "The questions changed since this screen was opened, so your answer was not saved. Look at the question again."


def _taken_apart_words(doc: Dict[str, Any], keys: Iterable[str]) -> str:
    """for a screen that still asks floors together after somebody took them apart"""
    who = next((n for n in ((doc.get("split_by") or {}).get(k) for k in sorted(keys)) if n), None) or "Someone"
    return f'{who} tapped "{SPLIT_WORDS}", so each floor is its own question now. Your answer was not saved. Look at the question again.'


def write_answer(project_id: Any, company_id: Any, doc: Optional[Dict[str, Any]], questions: Sequence[Dict[str, Any]],
                 answers: Dict[str, Dict[str, Any]], choice: str, *, question_id: str, evidence: str,
                 floor_revs: Dict[str, int], user_id: str, name: str, role: str, now, same_as_floor: str = "") -> Tuple[Dict[str, Any], bool]:
    """The project's answers document with `choice` written to each floor the screen showed: (document, changed). Pure; the caller
    saves it only if the stored revision is still `doc`'s (and calls again if not). `evidence` and `floor_revs` are what the screen
    showed. A retry of a save that happened returns the document unchanged. Raises Refused and writes nothing otherwise."""
    have = {e["key"]: e for e in (doc or {}).get("floors") or []}
    shown, _, mark = str(evidence).partition(":")       # screen_evidence
    sent, unsure_only = choice, choice == UNSURE      # UNSURE: "Not sure" on a one-figure screen, which also has a No
    rows_ = [have.get(k) for k in floor_revs]
    if floor_revs and all(e and e.get("sent_question") == question_id and e.get("unsure_by" if e.get("unsure") else "answered_by") == str(user_id)
                          and e.get("choice") == choice
                          and e.get("sent_evidence") == evidence and e.get("from_rev") == floor_revs[e["key"]]
                          and e.get("rev") == floor_revs[e["key"]] + 1 for e in rows_):
        return doc, False
    members = [q for q in questions if floor_key(q) in floor_revs]
    split_ = sorted((doc or {}).get("split") or [])
    if choice == SPLIT and doc and set(floor_revs) <= set(split_):
        return doc, False
    if (not members or {floor_key(q) for q in members} != set(floor_revs) or len({q["signature"] for q in members}) != 1
            or shown not in _shown_hashes(members)):
        raise Refused("drawings_changed", DRAWINGS_CHANGED)
    # floors a person took apart are never answered together again, whatever screen asks for it
    if len(floor_revs) > 1 and set(floor_revs) & set(split_):
        raise Refused("refresh", _taken_apart_words(doc or {}, set(floor_revs) & set(split_)))
    moved = [m for m in members if floor_rev(floor_key(m), have.get(floor_key(m)), doc) != int(floor_revs[floor_key(m)])]
    if moved:                                              # every floor somebody else answered is named, not only the first
        by: Dict[str, List[Dict[str, Any]]] = {}
        for m in moved:
            if have.get(floor_key(m)):
                by.setdefault(answer_words(have[floor_key(m)], ""), []).append(m)
        raise Refused("answered_by_other", "Someone else just answered this, so your answer was not saved. " + (
            " ".join(f"{words[:-1]} for {floors_phrase(ms)}." for words, ms in by.items()) or "Look at the question again."))
    # THE EXACT FLOORS of the answer must be a question there is RIGHT NOW (from the document just read), or one floor already
    # answered, or the very floors this person's screen answered together before (Back)
    now_ = plan_asks(project_id, questions, answers)
    sets = {frozenset(a.get("floor_keys") or [floor_key(a)]) for a in now_["asks"]} | {frozenset([floor_key(q_)]) for q_, _r in now_["answered"]}
    # ... or a question from before other floors joined it: nobody touched these floors (their revisions were just checked)
    sets |= {frozenset(a.get("floor_keys") or [floor_key(a)]) for a in asks_before_joined(now_, answers)}
    if (frozenset(floor_revs) not in sets
            and not all((have.get(k) or {}).get("sent_floors") == sorted(floor_revs) for k in floor_revs)):
        raise Refused("refresh", REGROUPED)
    if choice == SPLIT:
        # "These floors are different": each is asked on its own from now on. An answer given for them together stops
        # applying; its row is kept as it was, marked unsure.
        write = int((doc or {}).get("rev") or 0) + 1
        for k in floor_revs:
            e = have.get(k)
            if e and e.get("answer") == PICK and len(e.get("sent_floors") or []) > 1:
                if e.get("rejected_slab_in") is not None and not e.get("rejected_by_name") and tapped_of(e) != SPLIT:
                    e = dict(e, rejected_by_name=_not_sure_by(e))      # whose No it was: the next line writes another name
                have[k] = dict(e, tapped=SPLIT, unsure=True, unsure_by=str(user_id), unsure_by_name=name or "a team member",
                               unsure_by_role=role_name(role), unsure_at=now, updated_at=now, rev=int(floor_revs[k]) + 1, write=write)
        raised = dict((doc or {}).get("split_rev") or {}, **{k: int(rev) + 1 for k, rev in floor_revs.items()})
        return {"_id": floors_doc_id(project_id), "project_id": str(project_id), "company_id": company_id, "kind": FLOORS_KIND,
                "rev": write, "floors": [have[k] for k in sorted(have)], "split": sorted(set(split_) | set(floor_revs)),
                "split_rev": raised, "split_by": dict((doc or {}).get("split_by") or {}, **{k: name or "a team member" for k in floor_revs}),
                "updated_at": now}, True
    no_button = _no_was_shown(mark, question_id, members, answers,
                              now_["asks"] + [q_ for q_, _r in now_["answered"]] + asks_before_joined(now_, answers))
    #: a No is a No only where the screen had that button: `not_sure` from any other screen is its "Not sure"
    said_no = choice == NOT_SURE and no_button
    choice = NOT_SURE if unsure_only else choice
    pick, entered_by, kept_from, picks = None, {}, {}, {}
    typed = str(choice).startswith("slab:")
    if typed:
        picks = {floor_key(m): _entered_pick(choice, m) for m in members}      # every floor checked before any is written
        pick = picks[floor_key(members[0])]
    elif choice != NOT_SURE:
        # the same button on every floor (the same thickness), with each floor's own wall height
        picks = {floor_key(m): o for m in members for o in m["options"] if o["id"] == choice}
        pick = picks.get(floor_key(members[0]))
        if pick is None:
            # a thickness a person kept, which the drawings no longer offer: only one that is stored for these floors
            # (after Back the screen still offers the figure the last save replaced: it is stored with the row)
            kept = {floor_key(m): next((x for x in (pick_of(a, m) for a in list(_mine(m, answers, raw=True))
                                                    + list((have.get(floor_key(m)) or {}).get("replaced") or []))
                                        if x.get("answer") == PICK and x.get("height_in") is not None
                                        and choice == _kept_id(x["picked_slab_in"])), None) for m in members}
            if all(kept.values()):
                # who entered it is each floor's own: one floor's person is never written on another floor
                entered_by = {k: x.get("entered_by") or x.get("answered_by_name") for k, x in kept.items() if x.get("entered")}
                # "Keep" is a person's own statement on EVERY floor it is tapped for, typed in or chosen from a button before
                kept_from = {k: x.get("kept_from") or x.get("answered_by_name") or "Someone" for k, x in kept.items() if not x.get("entered")}
                picks = {k: {"id": choice, "inches": v["height_in"], "text": v["height_text"], "cite": v["cite"],
                             "slab_in": v["picked_slab_in"]} for k, v in kept.items()}
                pick = picks[floor_key(members[0])]
        if pick is None:
            raise Refused("invalid", "not one of the options the drawings offer")
    write = int((doc or {}).get("rev") or 0) + 1
    for m in members:
        k = floor_key(m)
        r = resolve(m, answers)
        prior = r.get("pick")
        old = prior_pick(m, answers)                      # the floor's stored pick, applied or not
        pick = picks.get(k, pick)
        q = dict(m, options=[o for o in m["options"] if pick is None or o["id"] != pick["id"]] + ([pick] if pick else []))
        st = m.get("settled")
        shown_slabs = [st["slab_in"]] if st else [x["slab_in"] for x in m.get("struct") or []]
        if pick is None:
            turned_down = (st or _only_slab(m)) if said_no else None
            # a Not sure takes back nobody's No: the floor keeps it, with its name
            no = None if turned_down else _last_no(m, answers)
            q = dict(q, rejected_slab_in=(turned_down or {}).get("slab_in") if no is None else no["rejected_slab_in"])
        elif r["state"] == "conflict":
            q = dict(q, against_slab=shown_slabs[0] if shown_slabs else None)
        elif r["state"] == "decided" and prior:
            q = dict(q, against_slab=prior.get("against_structural_slab_in"))
        elif pick is not None and shown_slabs and not any(_eq(pick["slab_in"], x) for x in shown_slabs):
            # every slab screen names the structural figure, so any other thickness, typed or on a button (the architect's), is the
            # person's answer after seeing it: it stands, is listed as a contradiction, and is not asked a second time
            q = dict(q, against_slab=shown_slabs[0])
        row = make_answer(project_id, company_id, q, choice, user_id=user_id, name=name, role=role, now=now,
                          same_as_floor=same_as_floor, rev=int(floor_revs[k]) + 1)
        if pick is None and old:
            # "Not sure" (or "No") never loses a person's figure: the row stays as it was stored, marked unsure
            row = dict({kk: vv for kk, vv in old["raw"].items() if kk not in ("_id", "key")}, unsure=True, unsure_by=str(user_id),
                       unsure_by_name=name or "a team member", unsure_by_role=role_name(role), unsure_at=now, updated_at=now,
                       rev=row["rev"])
            row["unsure_evidence"] = m["evidence"]["hash"]      # what the floor's sheets said when somebody was not sure
            row["rejected_slab_in"] = q.get("rejected_slab_in")
            if by_hand(row) and not row.get("entered"):
                row["kept"] = True                         # the button is about to be written over: what the row knew stays
        elif pick is None and r["state"] != "conflict" and not turned_down:
            row["earlier_yes"] = (have.get(k) or {}).get("earlier_yes")
        if pick is None:
            row["tapped"] = NO if turned_down else NOT_SURE
            for kk in ("rejected_by_name", "rejected_with_no"):
                row.pop(kk, None)
            if turned_down:
                row.update(rejected_by_name=name or "a team member", rejected_with_no=True)
            elif no is not None:
                row.update(rejected_by_name=_no_by(no), rejected_with_no=bool(no.get("rejected_with_no")))
        if typed or k in entered_by:
            row.update(entered=True, entered_by=entered_by.get(k) or name)
        elif k in kept_from:
            row.update(kept=True, kept_from=kept_from[k])
        if pick is not None and m.get("quiet"):
            row["no_drawing"] = True                       # nothing of this floor's was there to read
        row.pop("_id", None)
        if pick is not None and old and old.get("picked_slab_in") is not None:
            before = list(old["raw"].get("replaced") or [])
            if not _eq(old["picked_slab_in"], pick["slab_in"]):
                before.append({kk: vv for kk, vv in old["raw"].items() if kk not in ("_id", "replaced")})
            if before:
                row["replaced"] = before
        have[k] = dict(row, key=k, floor_keys=[k], level_token=None, level=None, from_rev=int(floor_revs[k]), choice=sent, no_button=no_button,
                       sent_question=question_id, sent_evidence=evidence, sent_floors=sorted(floor_revs), write=write)
    return {"_id": floors_doc_id(project_id), "project_id": str(project_id), "company_id": company_id, "kind": FLOORS_KIND,
            "rev": write, "floors": [have[k] for k in sorted(have)], "split": split_,
            "split_rev": dict((doc or {}).get("split_rev") or {}), "split_by": dict((doc or {}).get("split_by") or {}), "updated_at": now}, True


def _no_was_shown(mark: str, question_id: str, members: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]],
                  live: Sequence[Dict[str, Any]]) -> bool:
    """Whether the screen the answer came from had the button "No, that is not right": the screen echoes it (screen_evidence). A
    screen opened before it did: what that question shows now, else what its floors would show asked again."""
    if mark in (NO, NOT_SURE):
        return mark == NO
    q = next((x for x in live if x["id"] == question_id), None)
    if q is not None:
        return NO in person_question(q, answers)["buttons"]

    def one_figure(m):
        r, one = resolve(m, answers), _only_slab(m)
        facts = (one or {}).get("facts") or []
        return r["state"] != "conflict" and r.get("rejected") is None and bool(
            m.get("settled") or (facts and not all(f.get("seen_only") for f in facts)))
    return all(one_figure(m) for m in members)


def _kept_id(slab_in: Any) -> str:
    return f"kept:{round(float(slab_in), 3):g}"


def make_answer(project_id: Any, company_id: Any, q: Dict[str, Any], choice: str, *, user_id: str, name: str,
                role: str, now, same_as_floor: str = "", rev: int = 1) -> Dict[str, Any]:
    """The stored answer document for `choice`: an option id ("o1"..) or "not_sure". Raises ValueError for any
    other value - a height is only ever one of the offered options. `q` is a floor, a GROUP of floors that offer the
    same heights (the answer is kept with each floor's key), or a conflict question (the answer keeps the structural
    height it was given against, so the choice made after seeing both is not asked again)."""
    pick = None
    if choice != NOT_SURE:
        pick = next((o for o in q["options"] if o["id"] == choice), None)
        if pick is None:
            raise ValueError("not one of the options the drawings offer")
    keys = list(q.get("floor_keys") or [floor_key(q)])
    return {"_id": q["id"], "project_id": str(project_id), "company_id": company_id, "kind": "deck_height",
            "floor": q["floor"], "level": q.get("level"), "level_token": q.get("level_token"),
            "floor_keys": keys, "group": bool(q.get("group")),
            "input_hash": q["input_hash"],
            #: what the person was shown, per floor (evidence_of): the answer is applied only while the drawings still show this
            "evidence": dict(q.get("evidence_by") or ({floor_key(q): q["evidence"]} if q.get("evidence") else {})),
            "against_structural_slab_in": q.get("against_slab"),
            #: a "no" to a proposed figure: the thickness the app read and the person did not accept
            #: (a later "Not sure" on the ask that followed keeps it: it stays until a person picks or confirms a thickness)
            "rejected_slab_in": ((q.get("proposal_slab_in") if q.get("proposal") else q.get("rejected_slab_in")) if pick is None else None),
            "picked_slab_in": None if pick is None else pick.get("slab_in"),
            #: the integer revision of this answer: 1 for the first, +1 each time it is changed (a stale save is refused)
            "rev": int(rev),
            "options": [{k: o.get(k) for k in ("id", "slab_in")} for o in q["options"]],
            "answer": NOT_SURE if pick is None else PICK, "picked_option": None if pick is None else pick["id"],
            "same_as_floor": (str(same_as_floor)[:60] or None) if pick is not None else None,
            "answered_by": str(user_id), "answered_by_name": name or "a team member",
            "answered_by_role": role_name(role), "answered_at": now, "updated_at": now}


def _pickable(slab_in: Any) -> bool:
    """whether the "Another thickness" picker can show and send this figure exactly: 4 to 36 inches, in quarters"""
    t = float(slab_in)
    return ENTERED_MIN <= int(t) <= ENTERED_MAX and abs(t * 4 - round(t * 4)) < 1e-9


def _another(q: Dict[str, Any], shown: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The last choice on every slab question: any thickness. It opens on the architect's figure when the architect prints
    one that has no button of its own, and says whose it is."""
    have = {o["id"] for o in shown}
    by = _floor_to_floors(q)
    low = {"floor_to_floor_in": min(h for (h, _t), _ms in by)}     # the lowest floor decides which thickness leaves a wall
    if len(by) > 1:
        low["heights"] = [{"floors": floors_phrase(ms), "floor_to_floor_in": h} for (h, _t), ms in by]
    for o in q["options"]:
        arch = sorted({str(f["sheet"]) for f in o.get("facts") or [] if not _on_structural(f) and str(f["sheet"]).startswith("A")},
                      key=_sheet_key)
        if o["id"] not in have and arch and o.get("slab_in") is not None and _pickable(o["slab_in"]):
            return dict(low, label="Another thickness", prefill=o["slab_in"],
                        note=f"The architect's {_and(arch)} print{'s' if len(arch) == 1 else ''} {_inch_words(o['slab_in'])}.")
    return dict(low, label="Another thickness", prefill=None, note="")


def when(d: Any) -> str:
    day = local_day(d)
    return day.strftime("%b %d, %Y").replace(" 0", " ") if day else str(d or "")[:10]


#: a thickness a person typed in ("Another thickness"): whole inches 4 to 36, and a quarter, half or three quarters
_ENTERED = re.compile(r"slab:([0-9]{1,2})(\.25|\.5|\.75)?")
ENTERED_MIN, ENTERED_MAX = 4, 36


def _entered_pick(choice: str, q: Dict[str, Any]) -> Dict[str, Any]:
    """The pick a typed thickness stands for on one floor; Refused when it is no thickness or leaves no wall."""
    m = _ENTERED.fullmatch(choice)
    if not m or not ENTERED_MIN <= int(m.group(1)) <= ENTERED_MAX:
        raise Refused("invalid", f"enter a slab thickness from {ENTERED_MIN} to {ENTERED_MAX} inches")
    t = int(m.group(1)) + float(m.group(2) or 0)
    h = wall_height(q["floor_to_floor_in"], t)
    if not h:
        raise Refused("invalid", f"a {_inch_words(t)} slab leaves no wall height on {q['floor_to_floor']} floor to floor")
    deck, text = h
    return {"id": choice, "inches": deck, "text": text, "slab_in": t,
            "cite": f"{text} ({q['floor_to_floor']} floor to floor, {_inch_words(t)} slab entered by a person)"}


def by_hand(a: Dict[str, Any]) -> bool:
    """a person's own figure, which stands though the drawings do not offer it: one they typed in, or an earlier one they kept (a
    row stored before `kept` was written says so by the button that was tapped)"""
    return bool(a.get("entered") or a.get("kept") or str(a.get("picked_option") or "").startswith("kept:"))


def provenance(ans: Dict[str, Any]) -> str:
    if ans.get("provenance"):
        return ans["provenance"]
    if by_hand(ans) and not ans.get("entered"):
        who, by = ans.get("answered_by_name"), ans.get("kept_from")
        said = _inch_words(ans.get("picked_slab_in"))
        did = f"{who} kept the {said} chosen before" if by in (None, who) else f"{who} kept the {said} {by} chose"
        return f"{did} ({ans.get('answered_by_role')}, {when(ans.get('answered_at'))}); a person's earlier figure, kept when it was asked again"
    if ans.get("entered"):
        who, by = ans.get("answered_by_name"), ans.get("entered_by")
        said = _inch_words(ans.get("picked_slab_in"))
        did = f"{who} entered {said}" if by in (None, who) else f"{who} kept the {said} {by} entered"
        nothing = "; no drawing was read for this floor's slab" if ans.get("no_drawing") else ""
        return (f"{did} ({ans.get('answered_by_role')}, {when(ans.get('answered_at'))}); a person's figure, not one read "
                f"from the drawings{nothing}")
    return (f"height picked by {ans.get('answered_by_name')}, {ans.get('answered_by_role')}, "
            f"{when(ans.get('answered_at'))}, from the drawings' options")


def _eq(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) < 0.01
    except (TypeError, ValueError):
        return False


def prior_pick(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The newest stored PICK for this floor: by the floor's own answer id, its level token, or a group answer that
    kept its key. Never filtered by the drawings' hash: a pick is kept whatever the drawings did since.
    The newest answer wins: a later "Not sure" on the floor (or on a group it is in) withdraws the older pick, so none
    stands. (A "Not sure" given to a CONFLICT question - it has `against_structural_slab_in` - withdraws nothing: neither
    height was applied while it was open.)"""
    mine = _mine(q, answers)
    if not mine:
        return None
    newest = max(mine, key=lambda a: str(a.get("answered_at") or ""))
    return pick_of(newest["raw"], q) if newest.get("answer") == PICK else None


def _mine(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]], *, rejections: bool = False, raw: bool = False) -> List[Dict[str, Any]]:
    """The stored answers that count for this floor (a pick, or a "Not sure" that withdraws one). With `rejections`, a "Not sure" given to a
    CONFIRM question (it has `rejected_slab_in`: the person said no to the proposed figure) counts as well. The floor's row in the
    project's answers document supersedes every row an earlier version wrote for it."""
    key, tok, lvl = floor_key(q), q.get("level_token"), q.get("level")
    mine = []
    now_ = floor_entry(key, answers)
    for stored in ([now_] if now_ else [x for x in answers.values() if x.get("kind") != FLOORS_KIND]):
        a = dict(from_stored(stored, key), raw=stored)
        if a.get("answer") != PICK and (a.get("answer") != NOT_SURE
                                        or (a.get("against_structural_slab_in") is not None and not rejections)):
            continue
        if (stored is now_ or a.get("_id") == q["id"] or key in (a.get("floor_keys") or []) or (tok and tok in (a.get("floor_keys") or []))
                or (tok and a.get("level_token") == tok)
                or (lvl and not tok and a.get("level") == lvl)):
            mine.append(stored if raw else a)
    return mine


def prints_words(struct: Sequence[Dict[str, Any]]) -> str:
    """'S-202 prints 8", S-203 prints 10"': what each structural sheet prints, thickness by thickness"""
    return ", ".join(f"{', '.join(str(s) for s in x['sheets'])} prints {_inch_words(x['slab_in'])}" for x in struct)


def _struct_words(q: Dict[str, Any]) -> str:
    xs = q.get("struct") or []
    def high(x):                                           # one height, or none: floors of several heights are told elsewhere
        return f" ({x['text']} high)" if len({m["floor_to_floor_in"] for m in _members(q)}) == 1 else ""
    return "; ".join(f"{', '.join(x['sheets'])} print{'s' if len(x['sheets']) == 1 else ''} {_trim(Fraction(x['slab_in']).limit_denominator(16))}\""
                     + high(x) + ("" if x["proof"] and not x.get("picture") or x.get("second") else ", read from the picture of the sheet") for x in xs)


def _only_slab(q: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """the one option of a question the drawings give one slab figure for (the screen asks Yes / No / Not sure), else None"""
    o = q.get("options") or []
    return o[0] if len(o) == 1 and o[0].get("slab_in") is not None else None


def resolve(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """What stands for one floor: {"state", "answer", "pick"}. `answer` is what the takeoff applies (None: nothing is).
      propose     the structural plans' height, NOT applied: a person confirms it (Roy's ruling: nothing settles silently)
      confirmed   a person said yes to the proposal: the structural plans' height is applied, the pick stays on record
      decided     a person chose AFTER being shown the structural figure and their earlier pick
      corroborated a pick that equals a picture-read structural figure (a second source for it)
      picked      a stored pick that is one of the heights now offered, with no structural figure to hold it against
      conflict    a stored pick that differs from a structural figure: neither is applied until a person answers
      ask         nothing stands; a person is asked"""
    pick = prior_pick(q, answers)
    st = q.get("settled")
    slabs = [x["slab_in"] for x in q.get("struct") or []]
    stale = changes = None
    if pick is not None and (pick.get("unsure") or pick.get("height_in") is None or not _still_shown(q, pick)):
        # INVARIANT: an answer is valid only for the evidence the person was shown. It is kept, never applied, and asked again.
        stale, pick = pick, None
        old = _old_evidence(q, stale)
        changes = change_parts(old, q["evidence"]) if old and q.get("evidence") else []
        if stale.get("picked_slab_in") is None:
            changes = [("bad", "", ())] + changes

    def out(state, answer=None, p=None, **kw):
        r = dict({"state": state, "answer": answer, "pick": p}, **kw)
        if stale is not None:
            r.update(stale=stale, changes=changes)
        return r

    def rejected_by(a, slab):
        return (a.get("answer") == NOT_SURE or a.get("unsure")) and _eq(a.get("rejected_slab_in"), slab)
    if pick is None:
        if stale is not None:
            said = stale.get("picked_slab_in")
            # a kept answer that still differs from the structural plan comes back on the conflict screen, keep button and all
            if slabs and said is not None and not any(_eq(said, x) for x in slabs) and stale.get("height_in") is not None:
                return out("conflict", p=stale)
        one = st or _only_slab(q)
        if one is not None:
            no = _last_no(q, answers)
            if no is not None and _eq(no["rejected_slab_in"], one["slab_in"]):
                return out("ask", rejected=no)
        # RULING (Roy, 2026-12-22): a slab thickness is ALWAYS confirmed by a person. What the structural plans settle is a
        # PROPOSAL: nothing is applied (no wall SF) until a person says yes.
        return out("propose" if st else "ask")
    mine_ = pick["picked_slab_in"]
    against = pick.get("against_structural_slab_in")
    if st:
        if _eq(mine_, st["slab_in"]):
            return out("confirmed", _from_settled(q, pick), pick)
        if _eq(against, st["slab_in"]):
            return out("decided", _decided(pick, q), pick)
        if any(rejected_by(a, st["slab_in"]) for a in _mine(q, answers, rejections=True)):
            # the person said NO to the proposal and then chose after being asked: that choice stands (no conflict to ask)
            return out("picked", pick, pick)
        return out("conflict", p=pick)
    if slabs:
        if any(_eq(mine_, x) for x in slabs):
            # two structural thicknesses are a contradiction the pick does not remove: both are named, never "agrees"
            said = (f"; {prints_words(q['struct'])}. {pick.get('answered_by_name') or 'Someone'} chose {_inch_words(mine_)}."
                    if len(set(slabs)) > 1 else f"; the structural plan agrees ({_struct_words(q)})")
            return out("corroborated", dict(pick, provenance=provenance(pick) + said), pick)
        if any(_eq(against, x) for x in slabs):
            return out("decided", _decided(pick, q), pick)
        return out("conflict", p=pick)
    if by_hand(pick) or any(_eq(mine_, o.get("slab_in")) for o in q["options"]):
        return out("picked", pick, pick)
    stale = pick                       # a figure the drawings do not offer does not stand: the question says it
    return out("ask", p=pick)


def _last_no(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """the floor's row that holds a figure turned down, unless a thickness was given after it"""
    said = [a for a in _mine(q, answers, rejections=True) if a.get("answer") == PICK or a.get("rejected_slab_in") is not None]
    a = max(said, key=lambda x: str(x.get("updated_at") or x.get("answered_at") or "")) if said else None
    return a if a is not None and a.get("rejected_slab_in") is not None and (a.get("answer") == NOT_SURE or a.get("unsure")) else None


def _no_by(a: Dict[str, Any]) -> Optional[str]:
    """who turned a row's figure down; None when an earlier version wrote over the name"""
    return a.get("rejected_by_name") or (None if tapped_of(a) == SPLIT else _not_sure_by(a))


def _old_evidence(q: Dict[str, Any], a: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    return (a.get("evidence") or {}).get(floor_key(q))


def _still_shown(q: Dict[str, Any], a: Dict[str, Any]) -> bool:
    """whether the floor still shows what it showed when `a` was given. An answer stored without evidence is asked again once."""
    return q.get("evidence") is None or _same_evidence(q, (_old_evidence(q, a) or {}).get("hash"))


def _same_evidence(q: Dict[str, Any], then: Any) -> bool:
    """whether `then` is the hash of what the floor shows now (evidence_was: as an earlier version worked it out)"""
    return then == (q.get("evidence") or {}).get("hash", "") or then in (q.get("evidence_was") or ())


def _earlier(q: Dict[str, Any], r: Dict[str, Any]) -> Dict[str, Any]:
    """the question, carrying the earlier answer it no longer applies and what changed since"""
    if r.get("stale") is None:
        return q
    return dict(q, earlier=r["stale"], changes=list(r.get("changes") or []))


def carry_acknowledgement(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """The question to answer from: a plain floor question whose floor is `decided` (the person chose after being shown the
    structural figure) carries that figure forward, so saving a height again does not drop the acknowledgement. resolve()
    only says `decided` while the structural figure is still the one acknowledged; if it changed the conflict returns."""
    if q.get("group") or q.get("conflict") or q.get("against_slab") is not None:
        return q
    r = resolve(q, answers)
    if r["state"] == "decided" and r["pick"] and r["pick"].get("against_structural_slab_in") is not None:
        return dict(q, against_slab=r["pick"]["against_structural_slab_in"])
    return q


def with_kept_option(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """A plain floor question whose APPLIED height is not one of the heights now offered (a person kept an earlier height the
    drawings no longer print) gets that height as one more option, so the screen can show it picked and the person can
    confirm it again. The option id is the next free "oN"; the question is otherwise unchanged."""
    if q.get("group") or q.get("conflict"):
        return q
    ap = resolve(q, answers)["answer"]
    if not ap or ap.get("answer") != PICK or ap.get("height_in") is None:
        return q
    if any(_eq(o["inches"], ap["height_in"]) for o in q["options"]):
        return q
    new = {"id": _kept_id(ap["slab_in" if ap.get("settled") else "picked_slab_in"]), "inches": ap["height_in"],
           "text": ap["height_text"], "cite": ap.get("cite") or ap["height_text"], "sheets": [],
           "slab_in": ap["slab_in" if ap.get("settled") else "picked_slab_in"], "what": "slab", "facts": [],
           "role": "pick"}
    return dict(q, options=list(q["options"]) + [new])


def _decided(pick: Dict[str, Any], q: Dict[str, Any]) -> Dict[str, Any]:
    return dict(pick, provenance=provenance(pick)
                + f"; chosen after being shown the structural plan ({_struct_words(q)}), which it contradicts")


def _from_settled(q: Dict[str, Any], pick: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    st = q["settled"]
    prov = st["provenance"]
    if pick:
        prov += (f"; the {pick['height_text']} that {pick.get('answered_by_name')} picked on {when(pick.get('answered_at'))} "
                 f"is the same, and stays on record")
    return {"answer": PICK, "height_in": st["inches"], "height_text": st["text"], "cite": st["cite"],
            "slab_in": st["slab_in"], "picked_slab_in": st["slab_in"],
            "settled": True, "provenance": prov, "answered_by_name": None, "pick_on_record": pick and pick.get("_id")}


def applied(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What to apply to this floor: the structural plans' (settled) or a person's thickness that stands, with the wall height
    it gives today (`height_in`, `height_text`), else None."""
    return resolve(q, answers)["answer"]


# ── who is asked what ───────────────────────────────────────────────────────

def floors_phrase(qs: Sequence[Dict[str, Any]]) -> str:
    """"floors 1, 4, 5 and 6" / "floors 2 to 7" / "the 7th floor" / "the 7th floor and the roof level"."""
    nums, other = [], []
    for q in qs:
        m = re.fullmatch(r"FLOOR_(\d+)", str(q.get("level_token") or ""))
        (nums if m else other).append(int(m.group(1)) if m else q["floor"])
    parts = []
    if len(nums) == 1:
        parts.append(f"floor {nums[0]}" if not other else f"floor {nums[0]}")
    elif nums:
        nums.sort()
        runs: List[List[int]] = []
        for n in nums:
            if runs and n == runs[-1][-1] + 1:
                runs[-1].append(n)
            else:
                runs.append([n])
        txt = [t for r in runs for t in ([f"{r[0]} to {r[-1]}"] if len(r) >= 3 else [str(x) for x in r])]
        parts.append("floors " + (txt[0] if len(txt) == 1 else ", ".join(txt[:-1]) + " and " + txt[-1]))
    parts += [("the " + o if not str(o).startswith("the ") else str(o)) for o in other]
    if len(qs) == 1 and nums:
        return f"the {qs[0]['floor']}"
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _by_height(q: Dict[str, Any], height) -> List[Tuple[Tuple[float, str], List[Dict[str, Any]]]]:
    """[((inches, words), its floors)]: `height(floor)` over the floors of a question, in their order"""
    by: Dict[float, Tuple[Tuple[float, str], List[Dict[str, Any]]]] = {}
    for m in _members(q):
        h = height(m)
        if h is not None:
            by.setdefault(round(float(h[0]), 3), (h, []))[1].append(m)
    return list(by.values())


def _heights_words(by: Sequence[Tuple[Tuple[float, str], List[Dict[str, Any]]]]) -> str:
    """'9'-4"' / '11'-4" on the 1st floor and 9'-4" on floors 2 to 9' / '9'-4" to 11'-4", by floor'"""
    if len(by) > 3:
        ordered = sorted(h for h, _ms in by)
        return f"{ordered[0][1]} to {ordered[-1][1]}, by floor"
    return by[0][0][1] if len(by) == 1 else _and([f"{h[1]} on {floors_phrase(ms)}" for h, ms in by])


def _walls(q: Dict[str, Any], slab_in: Any) -> str:
    """the wall height a thickness gives on each floor of the question; "" when a floor is left with no wall"""
    by = _by_height(q, lambda m: wall_height(m["floor_to_floor_in"], slab_in) or (0.0, ""))
    return "" if any(not h[1] for h, _ms in by) else _heights_words(by)


def _floor_to_floors(q: Dict[str, Any]):
    return _by_height(q, lambda m: (float(m["floor_to_floor_in"]), str(m["floor_to_floor"])))


def _f2f_words(q: Dict[str, Any]) -> str:
    """'10'-4" floor to floor' / 'floor to floor 12'-0" on the 1st floor and 10'-4" on floors 2 to 9'"""
    by = _floor_to_floors(q)
    return f"{_heights_words(by)} floor to floor" if len(by) == 1 else f"floor to floor {_heights_words(by)}"


def _merge_options(members: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The first floor's options, each carrying every member's sheets and facts (the same heights, the same slab)."""
    first = members[0]
    one_height = len({m["floor_to_floor_in"] for m in members}) == 1
    out = []
    for i, o in enumerate(first["options"]):
        facts = []
        for m in members:
            mo = m["options"][i]
            for f in mo["facts"]:
                if not any((f["sheet"], f.get("page_id"), f.get("needle")) == (g["sheet"], g.get("page_id"), g.get("needle")) for g in facts):
                    facts.append(f)
        # ONE record per sheet button: the facts are sorted, and `sheets` is read from them, so button k always opens
        # facts[k] (two lists sorted separately drifted apart: "See it on S-202" showed S-203)
        facts.sort(key=lambda f: (_sheet_key(str(f["sheet"])), str(f.get("page_id")), str(f.get("needle"))))
        sheets = [str(f["sheet"]) for f in facts]
        cited = list(dict.fromkeys(sheets))
        t = Fraction(o["slab_in"]).limit_denominator(16)
        out.append(dict(o, sheets=sheets, facts=facts,
                        cite=(f"{o['text']} ({first['floor_to_floor']} floor to floor, {_trim(t)}\" slab{_comp_note(facts)} per {', '.join(cited)})"
                              if one_height else f"{_trim(t)}\" slab{_comp_note(facts)} per {', '.join(cited)}") + _tier_note(facts)))
    return out


def _sheet_key(s: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", s)]


def _union_unread(members: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: Dict[Any, Dict[str, Any]] = {}
    for m in members:
        for u in m.get("unread_structural") or []:
            out.setdefault((u["sheet"], u["page_id"], u.get("why"), tuple(sorted(u.get("tokens") or [])), u.get("full") or u.get("quote")), u)
    return sorted(out.values(), key=lambda u: (_sheet_key(u["sheet"]), u["page_id"]))


def _app_read(members: Sequence[Dict[str, Any]]) -> Optional[str]:
    """What the app read for floors whose proposal a person turned down, said once per thickness: '8" slab (S-202.00 and S-203.00)'."""
    by: Dict[str, List[str]] = {}
    for m in members:
        for txt, sheets in m.get("app_read_parts") or []:
            have = by.setdefault(txt, [])
            have.extend(x for x in sheets if x not in have)
    if not by:
        return None
    def names(l):
        return l[0] if len(l) == 1 else ", ".join(l[:-1]) + " and " + l[-1]
    return "; ".join(f"{t} ({names(sorted(v, key=_sheet_key))})" for t, v in by.items())


def _rejected(members: Sequence[Dict[str, Any]]) -> Optional[str]:
    """The thicknesses a person said no to, for the ask that follows: '8"' (or '8" and 10"')."""
    seen = list(dict.fromkeys(t.replace(" slab", "") for m in members for t, _s in (m.get("app_read_parts") or [])))
    return None if not seen else (seen[0] if len(seen) == 1 else ", ".join(seen[:-1]) + " and " + seen[-1])


def _pictures(q: Dict[str, Any], unread: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The pictures of a slab question, in the order a person should look: the structural sheets first (those whose note the app could
    not read, then the structural notes it did read), the architect's detail last. Each is a crop-route address: part, n, k."""
    out: List[Dict[str, Any]] = []
    seen = set()
    of_page = q.get("page_floors") or {}

    def add(part, n, k, sheet, structural, label, page):
        key = (part, str(sheet), label)
        if key in seen:
            return
        seen.add(key)
        #: `floors`: which of the question's floors this sheet is for, when it is not for all of them
        out.append({"part": part, "n": n, "k": k, "sheet": str(sheet), "structural": bool(structural), "label": label,
                    "floors": of_page.get(str(page), "")})
    said = "the plan for this floor" if q.get("quiet") else "its slab note could not be read"
    for i, u in enumerate(unread):
        if u.get("structural", True):
            add("unread", i, 0, u["sheet"], True, said, u.get("page_id"))
    for oi, o in enumerate(q["options"]):
        for k, f in enumerate(o.get("facts") or []):
            if f.get("structural"):
                add("slab", oi, k, f["sheet"], True, f"{_trim(Fraction(o['slab_in']).limit_denominator(16))}\" slab" if o.get("slab_in") else "", f.get("page_id"))
    for i, u in enumerate(unread):
        if not u.get("structural", True):
            add("unread", i, 0, u["sheet"], False, said, u.get("page_id"))
    for oi, o in enumerate(q["options"]):
        for k, f in enumerate(o.get("facts") or []):
            if not f.get("structural"):
                add("slab", oi, k, f["sheet"], False, f"{_trim(Fraction(o['slab_in']).limit_denominator(16))}\" slab" if o.get("slab_in") else "", f.get("page_id"))
    return out


#: a person looks at a few pictures, never at ten: the others' sheets are named in the words
MAX_PICTURES = 3


def _question_pictures(q: Dict[str, Any], unread: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every slab question opens on a slab note: the structural one it was read from, else the structural plan that could not be read,
    else the architect's figure. Never the wall-type drawing."""
    pics = sorted(_pictures(q, unread), key=lambda p: (not p["structural"], p["part"] != "slab"))
    if len(pics) > MAX_PICTURES:
        # a figure to confirm: the sheets it was read from, first. An ask: the first of them and the first sheet with a note that was
        # not read come before the rest (a sheet pictured for its figure shows its other notes too)
        read_on = {p["sheet"] for p in pics if p["part"] == "slab" and p["structural"]}
        other = [p for p in pics if p["part"] == "unread" and p["sheet"] not in read_on]
        rest = [p for p in pics if p["part"] != "unread" or p in other]
        firsts = [] if q.get("proposal") else rest[:1] + [p for p in other[:1] if p not in rest[:1]]
        keep = (firsts + [p for p in rest if p not in firsts])[:MAX_PICTURES]
        pics = [p for p in pics if p in keep]
    if pics:
        return pics
    return [{"part": "note", "n": i, "k": 0, "sheet": str(u.get("sheet")), "structural": True, "label": "", "floors": ""}
            for i, u in enumerate(_listed(unread, q.get("other_notes") or []))][:1]


def _page_floors(members: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """{page: 'the 4th floor'} for every sheet of a question that is not for all of its floors"""
    by: Dict[str, List[Dict[str, Any]]] = {}
    for m in members:
        for page in {str(f.get("page_id")) for o in m["options"] for f in o.get("facts") or []} | {
                str(u.get("page_id")) for u in m.get("unread_structural") or []}:
            by.setdefault(page, []).append(m)
    return {page: floors_phrase(ms) for page, ms in by.items() if len(ms) < len(members)}


def group_question(project_id: Any, members: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    first = members[0]
    keys = [floor_key(m) for m in members]
    h = hashlib.sha1("|".join(sorted(m["input_hash"] for m in members)).encode("utf-8")).hexdigest()[:16]
    gid = hashlib.sha1(f"{project_id}|deck_group|{'/'.join(sorted(keys))}|{h}".encode("utf-8")).hexdigest()[:20]
    return {"kind": "deck_height", "group": True, "id": gid, "input_hash": h, "floor": floors_phrase(members),
            "floors": [m["floor"] for m in members], "floor_keys": keys, "level": None, "level_token": None,
            "floor_to_floor_in": first["floor_to_floor_in"], "floor_to_floor": first["floor_to_floor"],
            "section_sheet": first.get("section_sheet"), "options": _merge_options(members), "types": first["types"],
            "member_ids": [m["id"] for m in members],
            #: each floor with its own earlier answer: what is said about an earlier answer is said for the floors it is true of
            "members": [{k: m.get(k) for k in ("id", "key", "level", "level_token", "floor", "floor_to_floor_in", "floor_to_floor", "evidence", "evidence_was", "earlier", "changes", "pick",
                                               "struct", "settled", "quiet", "why_not", "options")} for m in members],
            "unread_structural": _union_unread(members),
            "other_notes": _listed((), [u for m in members for u in m.get("other_notes") or []]),
            "sheet_prefixes": sorted({x for m in members for x in m.get("sheet_prefixes") or []}),
            "page_floors": _page_floors(members),
            "evidence_by": {floor_key(m): m["evidence"] for m in members if m.get("evidence")},
            "earlier": next((m["earlier"] for m in sorted((m for m in members if m.get("earlier")),
                                                          key=lambda m: str(m["earlier"].get("answered_at") or ""), reverse=True)), None),
            "changes": list(dict.fromkeys(c for m in members for c in m.get("changes") or [])),
            "rejected_slab_in": next((m["rejected_slab_in"] for m in members if m.get("rejected_slab_in") is not None), None),
            #: every floor's figure was turned down with the No button (an earlier version's row may have been a Not sure)
            "rejected_with_no": all(m.get("rejected_with_no") for m in members if m.get("rejected_slab_in") is not None),
            "f2f_picture": any(m.get("f2f_picture") for m in members),
            "app_read": _app_read(members), "rejected": _rejected(members)}


def confirm_question(project_id: Any, members: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The ONLY new kind of question: the floors whose structural slab the drawings print once and the proof rule would have settled
    are PROPOSED, and one question per distinct proposed height shows what the app read ("Floors 2 to 3: 8" slab, from S-202 and S-203.
    Correct?"). Yes = the proposed option; another option = another value; No = Not sure, which turns the floors into the ordinary ask."""
    g = group_question(project_id, members)
    st = members[0]["settled"]
    gid = hashlib.sha1(f"{project_id}|deck_confirm|{'/'.join(sorted(g['floor_keys']))}|{g['input_hash']}|{st['inches']}".encode("utf-8")).hexdigest()[:20]
    opts = [dict(o) for o in g["options"]]
    for o in opts:
        o["role"] = "proposal" if _eq(o["inches"], st["inches"]) else "other"
    opts.sort(key=lambda o: (0 if o["role"] == "proposal" else 1, -o["inches"]))
    sheets = list(dict.fromkeys(x for m in members for x in m["settled"]["sheets"]))
    # the pictures of the proposed height: the sheets the app READ it from come first (the first one is the picture shown under the
    # question); the architect's detail that prints the same thickness follows. One button k always opens facts[k].
    for o in opts:
        if o["role"] == "proposal":
            o["facts"] = sorted(o["facts"], key=lambda f: (0 if str(f["sheet"]) in sheets else 1, _sheet_key(str(f["sheet"])), str(f.get("page_id")), str(f.get("needle"))))
            o["sheets"] = [str(f["sheet"]) for f in o["facts"]]
    return dict(g, id=gid, options=opts, proposal=True, proposal_in=float(st["inches"]), proposal_slab_in=float(st["slab_in"]),
                proposal_sheets=sheets, member_ids=[m["id"] for m in members])


def conflict_question(project_id: Any, q: Dict[str, Any], pick: Dict[str, Any]) -> Dict[str, Any]:
    """One floor whose stored pick differs from a structural figure: BOTH are shown, the structural one first. `q` may be a
    group (difference_group): floors whose same pick differs from the same figure."""
    st = q.get("settled")
    sdeck = [st["inches"]] if st else [x["deck_in"] for x in q.get("struct") or []]
    opts = [dict(o) for o in q["options"]]
    mine = pick["height_in"]
    slab = pick.get("picked_slab_in", pick.get("slab_in"))
    if not any(_eq(mine, o["inches"]) for o in opts):
        opts.append({"id": _kept_id(slab), "inches": mine, "text": pick["height_text"], "cite": pick.get("cite") or pick["height_text"],
                     "sheets": [], "slab_in": slab, "what": "slab", "facts": []})
    for o in opts:
        o["role"] = "structural" if any(_eq(o["inches"], d) for d in sdeck) else ("pick" if _eq(o["inches"], mine) else "other")
    opts.sort(key=lambda o: ({"structural": 0, "pick": 1}.get(o["role"], 2), -o["inches"]))
    floors_ = "/".join(sorted(q["floor_keys"])) if q.get("group") else floor_key(q)
    cid = hashlib.sha1(f"{project_id}|deck_conflict|{floors_}|{sdeck}|{slab}|{mine}|{q['input_hash']}".encode("utf-8")).hexdigest()[:20]
    return dict(q, id=cid, conflict=True, options=opts, against_slab=(st["slab_in"] if st else (q.get("struct") or [{}])[0].get("slab_in")), state="conflict",
                pick=dict({k: pick.get(k) for k in ("height_text", "height_in", "cite", "answered_by_name", "answered_by_role",
                                                    "answered_at", "entered")}, slab_in=slab))


def difference_group(project_id: Any, members: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """What conflict_question() asks about: the floor itself, or the floors that share the pick and the figure, with every sheet the
    figure is printed on."""
    if len(members) == 1:
        return members[0]
    join = lambda k, xs: list(dict.fromkeys(s for x in xs for s in x.get(k) or []))
    struct = []
    for x in members[0].get("struct") or []:
        xs = [y for m in members for y in m.get("struct") or [] if _eq(y["slab_in"], x["slab_in"])]
        struct.append(dict(x, sheets=join("sheets", xs), second=join("second", xs), proof=all(y["proof"] for y in xs),
                           picture=any(y.get("picture") for y in xs), others=[o for y in xs for o in y.get("others") or []]))
    return dict(group_question(project_id, members), struct=struct, settled=members[0].get("settled"))


def _earlier_meaning(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """What the floor's earlier answer SAID: the thickness picked, None when none is kept or no thickness comes out of the row (the
    question says of that floor that it could not be read). Never which row holds it or when it was given. A "Not
    sure" or a No keeps no floor apart: the question says it for its own floor (_not_sure_words), and a figure turned down that
    the drawings still print is in same()."""
    pick = prior_pick(q, answers)
    return None if pick is None else _said(pick) or None


def _by_earlier(floors: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]], join: bool = True) -> List[List[Dict[str, Any]]]:
    """Floors that show the same picture and choices, apart only where people SAID different thicknesses for them. A floor nobody
    gave a thickness for says nothing against the others: it is asked with them (`join`), unless two thicknesses were said, or the
    others' screen has a "Keep" button, which that floor has nothing to keep for."""
    by: Dict[Optional[str], List[Dict[str, Any]]] = {}
    for q in floors:
        by.setdefault(_earlier_meaning(q, answers), []).append(q)
    said = [m for m in by if m is not None]
    if join and None in by and len(said) == 1 and not any(_keep_is_offered(q) for q in by[said[0]]):
        return [list(floors)]
    return list(by.values())


#: a floor's elevation in feet (36.39', +12.5'): it differs from floor to floor and is no slab thickness
_ELEVATION_FIGURE = re.compile(r"[+-]?\d+\.\d+ ?['\u2019\u2032](?!\s*-?\s*\d)")


def plan_asks(project_id: Any, questions: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Who is asked what, from the floors (build_questions) and the stored answers:
      asks       conflicts first (a pick that differs from the structural plan: one question for the floors with the same pick against
                 the same figure, whatever its sheet), then ONE question for all the floors that still need an answer,
                 share the source picture, offer the same thicknesses and whose earlier answers do not differ
      pools      what `asks` was made from: (maker, floors that show the same), for asks_before_joined
      answered   floors a stored pick stands for, as before (a pick can still be changed)
      settled    floors the structural plans settle: not asked, listed with how
    Every floor is in exactly one of these."""
    conflicts, answered, settled, need, proposals = [], [], [], [], []
    split = {k for a in answers.values() if a.get("kind") == FLOORS_KIND for k in a.get("split") or []}
    for q in questions:
        r = resolve(q, answers)
        q = _earlier(q, r)
        if r["state"] == "settled":
            settled.append((q, r))
        elif r["state"] == "conflict":
            conflicts.append(dict(q, pick=r["pick"]))
        elif r["state"] == "propose":
            proposals.append(q)
        elif r["state"] == "ask":
            read = q.get("settled") or _only_slab(q)
            if r.get("rejected") is not None and read:
                q = dict(q, rejected_slab_in=r["rejected"].get("rejected_slab_in"), rejected_with_no=bool(r["rejected"].get("rejected_with_no")),
                         app_read_parts=[(f"{_trim(Fraction(str(read['slab_in'])).limit_denominator(16))}\" slab", list(read['sheets']))])
            need.append(q)
        else:
            answered.append((q, r))

    def source(q):
        """Floors share a question only when the structural sheets shown are the source for every one of them: (what was read, the
        sheets that were not read). A figure that was READ and is the same is one source, whatever its sheet. Several figures keep the
        floor by itself: nothing says which is for which floor, one sheet may hold a plan of each.
        The sheets that were not read are the same sheets for each floor, WHATEVER kind they are: a floor's own plan keeps it apart, a general notes or details sheet that is shown on every floor keeps none apart.
        Ruled 2026-12-22: floors no structural sheet says anything for are never one question because their choices match: with nothing
        read, only an unread floor or framing plan (`plan`) joins them, never a notes sheet or a plan with neither floor nor note read."""
        sheets = [u for u in q.get("unread_structural") or [] if u.get("structural", True)]
        read = tuple({x["slab_in"] for x in q.get("struct") or []})
        # A FLOOR'S OWN PLAN WHOSE THICKNESS WAS READ, with another note on it that was not: floors whose plans print that note in
        # the same words look the same (only the elevation of each floor's slab differs in it), so they are one question. A plan
        # nothing was read from keeps its floor apart, as before
        here = {str(f.get("page_id")) for o in q["options"] for f in o.get("facts") or [] if f.get("structural") and not f.get("seen_only")}
        unread = tuple(sorted({_ELEVATION_FIGURE.sub("#'", norm_text(u.get("full") or u["quote"]))
                               if str(u.get("page_id")) in here and u.get("quote") else str(u.get("page_id")) for u in sheets}))
        # a bare TYPICAL plan's figure, read: the same sheet for every floor it is put on
        typical = tuple(sorted({(o["slab_in"], str(f.get("page_id"))) for o in q["options"] for f in o.get("facts") or []
                                if f.get("proposed") and not f.get("seen_only")}))
        if floor_key(q) in split or len(read) > 1 or not (read or typical or any(u.get("plan") for u in sheets)):
            return ("own", floor_key(q))
        return ("sheets", read or typical, unread, q.get("why_not"))

    def same(q):
        return (q["signature"], source(q), q.get("rejected_slab_in"))

    def same_difference(q):
        """the same pick against the same source, as for a first question; floors a person took apart stay apart"""
        return (q["signature"], source(q), bool(q.get("settled")), _in(q["pick"]["picked_slab_in"]), _earlier_meaning(q, answers))

    differ: Dict[Any, List[Dict[str, Any]]] = {}
    for q in conflicts:
        differ.setdefault(same_difference(q), []).append(q)
    groups: Dict[Any, List[Dict[str, Any]]] = {}
    for q in need:
        groups.setdefault(same(q), []).append(q)
    # ONE confirm question per (proposed thickness, the thicknesses offered): the same look is never asked twice
    confirms: Dict[Any, List[Dict[str, Any]]] = {}
    for q in proposals:
        confirms.setdefault((round(float(q["settled"]["slab_in"]), 3), same(q)), []).append(q)

    def differs(pid, ms):
        return conflict_question(pid, difference_group(pid, ms), ms[0]["pick"])
    pools = ([(differs, ms) for ms in differ.values()] + [(group_question, ms) for ms in groups.values()]
             + [(confirm_question, ms) for ms in confirms.values()])
    answered.sort(key=lambda x: int((floor_entry(floor_key(x[0]), answers) or {}).get("write") or 0))      # the newest answer last
    return {"asks": [make(project_id, ms) for make, pool in pools for ms in _by_earlier(pool, answers)],
            "answered": answered, "settled": settled,
            "pools": [(lambda ms_, make=make: make(project_id, ms_), pool) for make, pool in pools]}


def shown_questions(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The list a person is given: what is saved, floor by floor (correcting one floor touches no other), the newest answer last, then
    what is asked. "Go back one question" goes to the answer given before it, also when the list was read again."""
    return [q for q, _r in plan["answered"]] + list(plan["asks"])


def asks_before_joined(plan: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The questions there were before an answer to OTHER floors changed who is asked together: floors that came to look the same and
    joined, or one whose own answer now keeps a floor out. What was there before is the floors written up to some point, asked
    with or without the floors nobody had answered. Nobody touched the floors of such a question: a person who still has it on
    screen can open its pictures and answer it."""
    out: Dict[frozenset, Dict[str, Any]] = {}
    now_ = {frozenset(a.get("floor_keys") or [floor_key(a)]) for a in plan["asks"]}
    for make, pool in plan["pools"]:
        at = [int((floor_entry(floor_key(m), answers) or {}).get("write") or 0) for m in pool]
        for last in sorted(set(at)):
            for join in (True, False):
                for ms in _by_earlier([m for m, w in zip(pool, at) if w <= last], answers, join):
                    keys = frozenset(floor_key(m) for m in ms)
                    if keys not in now_ and keys not in out:
                        out[keys] = make(ms)
    return list(out.values())


# ── the questions as a person sees them ─────────────────────────────────────

def same_as(q: Dict[str, Any], prev: Optional[Tuple[Dict[str, Any], Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """The "same as the floor just answered" shortcut: `prev` is (question, applied answer) of the floor answered just
    before this one in the list. Offered only when this floor's options are IDENTICAL (same heights, same count) to that
    floor's; the option is the one that matches what was picked there. It is a way to give THIS floor's answer, not
    a copy: the answer is stored on this floor, by whoever taps it. (The list no longer uses it: floors that offer the
    same heights are ONE question, see plan_asks.)"""
    if not prev:
        return None
    pq, pa = prev
    mine = [round(o["inches"], 3) for o in q["options"]]
    if mine != [round(o["inches"], 3) for o in pq["options"]]:
        return None
    opt = next((o for o in q["options"] if abs(o["inches"] - float(pa["height_in"])) < 0.001), None)
    if opt is None:
        return None
    return {"floor": pq["floor"], "option_id": opt["id"], "label": f"Same as the {pq['floor']} ({opt['text']})"}


def _unread_words(unread: Sequence[Dict[str, Any]]) -> str:
    """One sentence per reason a sheet is shown: its note could not be read, its title does not say which floors it covers, or
    it is a slab on metal deck whose deck depth is not printed."""
    def names(us):
        sheets = " and ".join(u["sheet"] for u in us)
        kind = "structural plan" if all(u.get("structural", True) for u in us) else "sheet"
        return sheets, (f"The {kind}{'s' if len(us) > 1 else ''} {sheets}"), len(us) > 1
    out = []
    for why in ("unread", "floor", "title", "deck", "note"):
        us = list({u["sheet"]: u for u in unread if u.get("why", "unread") == why}.values())
        if not us:
            continue
        if why == "floor":
            out.extend(f"The app could not tell which floor sheet {u['sheet']} covers." for u in us)
            continue
        sheets, subj, pl = names(us)
        if why == "unread":
            out.append(f"{subj} cover{'' if pl else 's'} these floors but {'their' if pl else 'its'} slab note could not be read; "
                       f"here {'they are' if pl else 'it is'}.")
        elif why == "title":
            out.append(f"{subj} print{'' if pl else 's'} a slab note, but {'their titles do' if pl else 'its title does'} not say which "
                       f"floors {'they' if pl else 'it'} cover{'' if pl else 's'}; here {'they are' if pl else 'it is'}.")
        elif why == "note":
            out.append(f"{subj} print{'' if pl else 's'} a slab note that says more than one plain slab thickness (or names another level, or could not be read), "
                       f"so no thickness is taken from {'them' if pl else 'it'}; here {'they are' if pl else 'it is'}.")
        else:
            out.append(f"{subj} print{'' if pl else 's'} a slab on metal deck but not the deck depth, so the slab thickness cannot be "
                       f"worked out; here {'they are' if pl else 'it is'}.")
    return " ".join(out)


def _scope(q: Dict[str, Any]) -> str:
    """the floors a question is about, inside a sentence: 'the 4th floor' / 'floors 4 to 6'"""
    return str(q["floor"]) if len(q.get("floor_keys") or []) > 1 else _the(q["floor"])


def _the(floor: Any) -> str:
    f = str(floor or "")
    return f if f.lower().startswith("the ") else f"the {f}"


def _cite_sheets_plain(o: Dict[str, Any]) -> str:
    return ", ".join(dict.fromkeys(str(x) for x in o.get("sheets") or [])) or "the drawings"


def _members(q: Dict[str, Any]) -> Sequence[Dict[str, Any]]:
    """the floors of a question, each with its own earlier answer"""
    return q.get("members") or [q]


def _per_floor(said: Sequence[Tuple[Dict[str, Any], str]]) -> str:
    """[(floor, sentence)] as one text: the sentence alone when it is true of every floor, else each sentence with its floors.
    'Ann said 8".' / 'For the 4th floor: Ann said 8". For floors 5 and 6: Bo said 8".'"""
    by: Dict[str, List[Dict[str, Any]]] = {}
    for m, words in said:
        by.setdefault(words, []).append(m)
    if len(by) == 1:
        return next(iter(by))
    return " ".join(f"For {floors_phrase(ms)}: {words}" for words, ms in by.items() if words)


_AGAIN = " Please check it again."


def _said_by_floor(said: Sequence[Tuple[Dict[str, Any], str, str, Sequence[Tuple]]]) -> str:
    """[(floor, who, words, what changed)] as one text, each thing said once: people who said the same are named together, a change is
    one sentence for all the sheets and floors it is true of, a sentence is for its floors only when it is not for all of them, and
    "Please check it again." closes the text.
    'Ann and Bo said 8". 9 sheets were added for these floors and print 8".' / 'For floors 4 and 5: Ann said 8". For the 6th floor: Cy
    was not sure.'"""
    by: Dict[Tuple[str, bool], Tuple[List[str], List[Dict[str, Any]]]] = {}
    changed: Dict[Tuple[str, Tuple[str, ...]], Tuple[List[str], List[Dict[str, Any]]]] = {}
    again = False
    for m, who, words, parts in said:
        again = again or words.endswith(_AGAIN)
        names, ms = by.setdefault((words[:-len(_AGAIN)] if words.endswith(_AGAIN) else words, bool(who)), ([], []))
        ms.append(m)
        if who and who not in names:
            names.append(who)
        for what, sheet, figs in parts:
            sheets, on = changed.setdefault((what, tuple(figs)), ([], []))
            if sheet not in sheets:
                sheets.append(sheet)
            if m not in on:
                on.append(m)
    texts = [[ms, f"{_and(names)} {words}" if names else words, []] for (words, _w), (names, ms) in by.items()]
    alone = len(texts) == 1
    told = [t for t in texts if t[1]]
    ids = lambda ms: {id(m) for m in ms}
    every, apart = [], []                                  # the changes of all the floors that are told, and of some others
    for (what, figs), (sheets, on) in list(changed.items())[:MAX_CHANGES]:
        words = change_words((what, sheets[0], figs), sorted(sheets, key=_sheet_key), len(on))
        mine = next((t for t in told if ids(t[0]) == ids(on)), None)
        if mine is not None:
            mine[2].append(words)
        elif len(told) > 1 and ids(on) == {i for t in told for i in ids(t[0])}:
            every.append((on, words))
        else:
            same_ = next((x for x in apart if ids(x[0]) == ids(on)), None)
            if same_:
                same_[1].append(words)
            else:
                apart.append((on, [words]))
    out = []
    if every:
        out.append(("" if len(every[0][0]) == len(said) else f"For {floors_phrase(every[0][0])}: ") + " ".join(w for _on, w in every))
    out += [("" if alone else f"For {floors_phrase(ms)}: ") + " ".join([t] + more) for ms, t, more in told]
    out += [f"For {floors_phrase(on)}: " + " ".join(ws) for on, ws in apart]
    return " ".join(out) + (_AGAIN if again else "")


#: how many kinds of change a question names
MAX_CHANGES = 4


def _changed_words(q: Dict[str, Any]) -> str:
    return _said_by_floor([(m, *_changed_words_of(m)) for m in _members(q)])


def _did_words(a: Dict[str, Any]) -> str:
    """'Ann entered 8"' / 'Ann chose 8"'"""
    who = a.get("answered_by_name") or "Someone"
    return (f"{who} {'entered' if a.get('entered') and a.get('entered_by') in (None, who) else 'chose'} "
            f"{_inch_words(a['picked_slab_in'])}")


def _changed_words_of(q: Dict[str, Any]) -> Tuple[str, str, Sequence[Tuple]]:
    """a floor's earlier answer that no longer applies: (who, 'said 8".', what changed since: change_parts)"""
    a = q.get("earlier")
    if not a:
        return "", "", ()
    t = _said(a)
    ch = q.get("changes") or []
    return a.get("answered_by_name") or "Someone", (f"said {t}." if t else "answered before.") + ("" if ch else _AGAIN), ch


def _sheets_of(ev: Dict[str, Any]) -> set:
    return ({t.partition("\t")[0] for t in ev.get("text") or []} | {x for o_ in ev.get("offered") or [] for x in o_[1]}
            | set(ev.get("unread") or []))


def _sheet_gone(m: Dict[str, Any]) -> bool:
    """none of the sheets this floor's earlier answer was given on shows it now"""
    then = ((m.get("earlier") or {}).get("evidence") or {}).get(floor_key(m))
    left = _sheets_of(then) if then else set()
    return bool(left) and not left & _sheets_of(m.get("evidence") or {})


def _keep_is_offered(m: Dict[str, Any]) -> bool:
    """whether this floor's earlier answer gives its question a "Keep" button: a person's own figure, or one whose sheet is gone,
    unless the drawings offer that very thickness: it has its button already"""
    was = (m.get("earlier") or {}).get("picked_slab_in")
    return was is not None and not any(_eq(o.get("slab_in"), was) for o in m["options"] if o.get("facts")) and (bool(m.get("quiet")) or by_hand(m["earlier"]) or _sheet_gone(m))


def _earlier_option(q: Dict[str, Any]) -> Optional[str]:
    a = q.get("earlier")
    t = _said(a) if a else ""
    return next((o["id"] for o in q["options"] if t and o.get("slab_in") is not None and _in(o["slab_in"]) == t), None)


def _and(words: Sequence[str]) -> str:
    w = list(words)
    return w[0] if len(w) == 1 else ", ".join(w[:-1]) + " and " + w[-1]


def _on_structural(f: Dict[str, Any]) -> bool:
    return bool(f.get("structural") or f.get("on_structural"))


def _inch_words(x: Any) -> str:
    return _trim(Fraction(float(x)).limit_denominator(16)) + '"'


def _source(o: Dict[str, Any]) -> str:
    """the sheets a button's figure was read from: the structural ones, else the architect's"""
    facts = o.get("facts") or []
    own = [f for f in facts if _on_structural(f)]
    sheets = sorted({str(f["sheet"]) for f in own or facts}, key=_sheet_key)
    if not sheets:
        return ""
    words = _and(sheets) if len(sheets) <= 3 else f"{sheets[0]}, {sheets[1]} and {len(sheets) - 2} more"
    return f"architect's {words}" if not own and all(x.startswith("A") for x in sheets) else words


def _why_asked(q: Dict[str, Any], unread: Sequence[Dict[str, Any]]) -> str:
    """WHY the slab is asked, in the drawings' own terms: which sheets print which figure, and which structural plan was not read."""
    by: Dict[Tuple[int, str], List[str]] = {}
    for o in q["options"]:
        for f in o.get("facts") or []:
            if o.get("slab_in") is None or f.get("seen_only"):
                continue
            sheet = str(f["sheet"])
            group = 0 if _on_structural(f) else (2 if sheet.startswith("A") else 1)
            said = by.setdefault((group, sheet), [])
            if _inch_words(o["slab_in"]) not in said:
                said.append(_inch_words(o["slab_in"]))
    out: List[str] = []
    for group in (0, 1, 2):
        same: Dict[Tuple[str, ...], List[str]] = {}
        for (g, sheet) in sorted((k for k in by if k[0] == group), key=lambda k: _sheet_key(k[1])):
            same.setdefault(tuple(by[(g, sheet)]), []).append(sheet)
        parts = [f"{_few_sheets(sheets, _and(sheets))} print{'s' if len(sheets) == 1 else ''} {_and(list(figs))}" for figs, sheets in same.items()]
        if parts and group == 2:
            out.append(f"The architect's {_and(parts)}.")
        else:
            out.extend(p + "." for p in parts)
    read = {sheet for g, sheet in by if g == 0}
    missed = [u for u in unread if u.get("structural", True) and str(u.get("sheet") or "") not in read]
    untied = sorted({str(u.get("sheet")) for u in missed if u.get("why") == "floor"}, key=_sheet_key)
    failed = sorted({str(u.get("sheet")) for u in missed if u.get("why") != "floor"}, key=_sheet_key)
    if failed:
        out.append(("The app could not read" if out else "The app could not be sure: it could not read") + f" the slab note on {_and(failed)}."
                   + " Please read it in the picture.")
    out.extend(f"The app could not tell which floor sheet {x} covers." for x in untied)
    return " ".join(out) or "The app could not be sure from the drawings."


def _few_sheets(sheets: Sequence[Any], names: str) -> str:
    """up to three sheets by name; more are a count in the heading (each is named on its picture), so the answers stay on the screen"""
    return names if len(sheets) <= 3 else f"{len(sheets)} sheets"


NOT_COUNTED = "Nothing is counted until you confirm it."


def _one_figure(floor: str, q: Dict[str, Any], slab: Any, sheets: str, typical: bool = False) -> Tuple[str, str]:
    """THE screen for one slab figure (a structural proposal, or the only figure the drawings print): (heading, the one line)."""
    short = re.sub(r" \([^)]*\)", "", floor).replace("roof level", "roof").replace("and the bulkhead", "and bulkhead")
    f2f = _floor_to_floors(q)
    return (f"{short[:1].upper() + short[1:]}: {_trim(Fraction(str(slab)).limit_denominator(16))}\" slab, read from "
            f"{'the typical framing plan ' if typical else ''}{sheets}. Correct?",
            f"Then the full-height walls are {_walls(q, slab)}" + (f" (floor to floor {_heights_words(f2f)})" if len(f2f) == 1 else "")
            + f". {NOT_COUNTED}")


def _a(figure: str) -> str:
    """'an 8" slab', 'a 10" slab'"""
    return ("an " if figure.startswith("8") or re.match(r"1[18](?!\d)", figure) else "a ") + figure


def _conflict_screen(q: Dict[str, Any]) -> Dict[str, Any]:
    """The structural plan against a person's earlier answer, on the one-figure screen: the heading, one line, "Yes" for
    the structural figure, "No, keep" for the earlier one (a real answer: stored with the person's name and listed as a
    contradiction with the structural plan), "Not sure". Everything else is in `note`, behind the notes tap."""
    pk = q["pick"]
    st = q.get("settled")
    struct = q.get("struct") or ([dict(st, deck_in=st["inches"])] if st else [])
    mine = _inch_words(pk["slab_in"])
    members = _members(q)
    gave = [((m.get("pick") or {}).get("answered_by_name") or "Someone", when((m.get("pick") or {}).get("answered_at"))) for m in members]
    name, day = gave[0][0], gave[0][1].split(",")[0]
    one = len(set(gave)) == 1                          # one person, one day: said once; else each with the floors it is true of
    by_who: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for m, g in zip(members, gave):
        by_who.setdefault(g, []).append(m)
    answered = _and([f"{n} answered {mine} on {d.split(',')[0]}" + ("" if one else f" for {floors_phrase(ms)}") for (n, d), ms in by_who.items()])
    seen_then = [((m.get("earlier") or {}).get("evidence") or {}).get(floor_key(m)) or {} for m in members]
    olds = [sorted(x.get("struct") or []) for x in seen_then]
    old = olds[0] if all(x == olds[0] for x in olds) else []      # "it printed" is said only when it is true of every floor
    #: "now" and "it" are the sheet the person was shown: another sheet that took its place printed nothing then
    same_sheet = all(norm_text(s) in _sheets_of(x) for m, x in zip(members, seen_then) for y in m.get("struct") or struct for s in y["sheets"])
    #: the walls "were" the kept height only while the floor to floor is the one the person was shown
    #: (floors of several heights get the new heights only: two lists of heights in one line cannot be read)
    several = len(_floor_to_floors(q)) > 1
    kept_walls = _walls(q, pk["slab_in"])
    was = ("" if several else f" (they were {kept_walls})" if all(x.get("f2f") == float(m["floor_to_floor_in"]) for m, x in zip(members, seen_then))
           else f" (with {mine}, {kept_walls})")
    now_ = sorted({round(float(x["slab_in"]), 3) for x in struct})
    changed = bool(old) and old != now_
    floor = _scope(q)
    floor = floor[:1].upper() + floor[1:]
    figures = [(_inch_words(x["slab_in"]), _few_sheets(x["sheets"], _and(sorted({str(s) for s in x["sheets"]}, key=_sheet_key))), x) for x in struct]
    if len(figures) == 1:
        fig, sheets, x = figures[0]
        several_sheets = len(x["sheets"]) > 1
        verb = "print" if several_sheets else "prints"
        heading = f"{floor}: {sheets} {'now ' if changed and same_sheet else ''}{verb} {_a(fig)} slab. Use {fig}?"
        if changed:
            said = " and ".join(_inch_words(v) for v in sorted(old))
            it = f"The earlier plan{'s' if several_sheets else ''}" if not same_sheet else "They" if several_sheets else "It"
            line = f"{it} printed {said} when {name} answered on {day}." if one and said == mine else f"{it} printed {said} when {answered}."
            line += f" Full-height walls would be {_walls(q, x['slab_in'])}{was}."
        else:
            line = f"{answered}. With {fig}, full-height walls would be {_walls(q, x['slab_in'])}" + ("." if several else f" (with {mine}, {kept_walls}).")
    else:
        heading = (f"{floor}: the structural plans print " + " and ".join(f"{fig} ({sheets})" for fig, sheets, _x in figures)
                   + ". Which is it?")
        line = (f"{answered}. Full-height walls would be "
                + " or ".join(f"{_walls(q, x['slab_in'])} with {fig}" for fig, _s, x in figures) + ".")
    options = []
    for o in q["options"]:
        hit = next((fig for fig, _s, x in figures if _eq(o["inches"], x["deck_in"])), None)
        if hit:
            options.append({"id": o["id"], "label": f"Yes, {hit} slab" if len(figures) == 1 else f"{hit} slab",
                            "detail": "", "sheets": o["sheets"], "proposed": True, "keep": False})
    options += [{"id": o["id"], "label": f"No, keep {mine}", "detail": "", "sheets": o["sheets"], "proposed": False, "keep": True}
                for o in q["options"] if _eq(o["inches"], pk["height_in"])][:1]
    note = [_changed_words(q), f"Structural plan{'s' if any(len(x['sheets']) > 1 for x in struct) else ''}: {_struct_words(q)}.",
            _per_floor([(m, f"{n}'s answer: {mine}, {d}.") for m, (n, d) in zip(members, gave)]),
            f"If you keep {mine}, it is listed under Drawings that disagree."]
    return {"question": heading, "where": line, "options": options, "note": " ".join(x for x in note if x)}


def _not_sure_by(a: Dict[str, Any]) -> Optional[str]:
    """who gave a row's Not sure or No (a pick that was kept through it has another name on it)"""
    return a.get("unsure_by_name") if a.get("unsure") else a.get("answered_by_name")


def _not_sure_of(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """The floor's newest answer when it is a "Not sure" or a No, as (it, None) while the drawings are the ones it was given on,
    else (None, it). (None, None): the newest answer is a thickness, or there is none."""
    rows = _mine(q, answers, rejections=True)
    a = max(rows, key=lambda x: str(x.get("updated_at") or x.get("answered_at") or "")) if rows else None
    if a is None or not (a.get("answer") == NOT_SURE or a.get("unsure")):
        return None, None
    then = a.get("unsure_evidence") if a.get("unsure") else (_old_evidence(q, a) or {}).get("hash")
    # a row an earlier version stored under the floor's own question id: the id holds the drawings' readings
    entry = floor_entry(floor_key(q), answers)
    if (_same_evidence(q, then) and (not entry or entry.get("sent_evidence"))) or (a.get("_id") is not None and a.get("_id") == q.get("id")):
        return a, None
    return None, a


def _not_sure_words(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]], pick_is_shown: bool) -> str:
    """What the question says of a floor's No, Not sure or floors taken apart, each as it was tapped and with the name of whoever
    tapped it (never "you": anybody on the job can be reading): 'Ann was not sure on Dec 22.', after a thickness 'Ann said 8" on
    Dec 22. Bob said 8" was not right.' (`pick_is_shown`: the question already says the floor's earlier thickness). What changed
    since is said after it (_said_by_floor)."""
    stands, old = _not_sure_of(q, answers)
    a = stands or old
    if not a:
        return ""
    if a.get("unsure"):
        by, said, on = a.get("answered_by_name"), _said(a), a.get("answered_at")
    else:
        y = a.get("earlier_yes") or {}
        by, said, on = y.get("by"), y.get("slab"), y.get("on")
    # a Not sure that withdrew nothing (an earlier version's, on a structural conflict) has the floor's earlier answer beside it
    # in a row of its own: whatever prior_pick() still counts is said, never hidden behind the Not sure
    beside = None if a.get("unsure") or pick_is_shown else prior_pick(q, answers)
    if beside is not None:
        by, said, on = beside.get("answered_by_name"), _said(beside), beside.get("answered_at")
    who, did = _not_sure_by(a) or "Someone", tapped_of(a)
    first = f"{by or 'Someone'} said {said} on {when(on).split(',')[0]}. " if said else ""
    if not said and (beside is not None or a.get("unsure")):
        first = f"{by or 'Someone'} answered on {when(on).split(',')[0]}, but that answer could not be read. "
    turned = a if a.get("rejected_slab_in") is not None else _last_no(q, answers)      # the No, also under a later Not sure
    no = "" if turned is None else _no_words(turned, _no_by(turned)) + "."
    then = ""
    if did == SPLIT:
        then = f'{who} tapped "{SPLIT_WORDS}".'
    elif did == NOT_SURE:
        day = when(a.get("unsure_at") or a.get("answered_at") or a.get("updated_at")).split(",")[0]
        then = f"{who} was not sure" + (f" on {day}." if day and not no and (not first or beside is not None) else ".")
    if not no and not then:
        return ""
    words = first + " ".join(x for x in (no, then) if x)
    if stands or (first and beside is None and not no):
        return words
    seen = a.get("unsure_evidence") if a.get("unsure") else _old_evidence(q, a)
    return words + (" The drawings changed since." if seen and did != SPLIT else " Please check it again.")


def saved_words(q: Dict[str, Any], a: Dict[str, Any]) -> Dict[str, str]:
    """what a question says once a thickness is saved for its floors: whose it is, the day, the walls, and that it can be changed"""
    walls = _walls(q, a["picked_slab_in"])
    by = ", ".join(x for x in (a.get("answered_by_name") or "a team member", when(a.get("answered_at")).split(",")[0] if a.get("answered_at") else "") if x)
    return {"where": f"Saved: {_said(a)} slab ({by})."
                     + (f" The full-height walls are {walls}." if walls else "")
                     + "".join(f" {w}" for w in dict.fromkeys(m.get("why_not") for m in _members(q) if m.get("quiet")) if w),
            "help": "This is saved. To change it, tap another answer."}


def person_question(q: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int = 0, of: int = 0,
                    prev: Optional[Tuple[Dict[str, Any], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The plain question: the drawings' options as big buttons, "Not sure", the sheets it comes from. A floor, a group of
    floors ("Same slab on floors 1, 4, 5 and 6?") or a conflict (the structural plan against your earlier pick)."""
    q = with_kept_option(q, answers)
    t = q["types"]
    layers = sorted({x["layers_per_side"] for x in t if x.get("layers_per_side")})
    sheets = sorted({str(x["sheet"]) for x in t if x.get("sheet")})
    cur = None
    if not q.get("group") and not q.get("conflict"):
        r = resolve(q, answers)
        cur = r["answer"] if r["state"] in ("picked", "corroborated", "decided", "confirmed") else None
    keys = list(q.get("floor_keys") or [floor_key(q)])
    entries = [floor_entry(k, answers) for k in keys]
    taps: set = set()                                      # the button behind each floor's Not sure
    if cur is None:
        # a saved "Not sure" for this very question (the same id comes back on a reload), or one that stands on every floor
        # of it, however each was given: the newest of them
        a0 = answers.get(q["id"])
        if a0 and a0.get("input_hash") == q["input_hash"] and a0.get("answer") == NOT_SURE and not any(entries):
            cur, taps = a0, {tapped_of(a0)}
        else:
            each = [_not_sure_of(m, answers)[0] for m in _members(q)]
            taps = {tapped_of(e) for e in each if e}
            # after a No or "These floors are different" nobody has answered yet: that tap led to THIS question
            if all(each) and not taps & {NO, SPLIT}:
                cur = dict(max(each, key=lambda e: str(e.get("updated_at") or e.get("answered_at") or "")), answer=NOT_SURE)
    n_opt = len(q["options"])
    unread = q.get("unread_structural") or []
    seen = lambda o: bool(o.get("facts")) and all(f.get("seen_only") for f in o["facts"])
    any_seen = any(seen(o) for o in q["options"])
    confirm = n_opt == 1 and bool(q["options"][0].get("facts")) and not any_seen and not q.get("conflict") and not q.get("proposal") and not q.get("rejected")
    has_struct = any(f.get("structural") for o in q["options"] for f in o.get("facts") or [])
    against = _conflict_screen(q) if q.get("conflict") else None
    one_figure = bool(q.get("proposal")) or bool(against) or (confirm and q["options"][0].get("slab_in") is not None)
    if q.get("proposal"):
        srcs = q.get("proposal_sheets") or []
        names = srcs[0] if len(srcs) == 1 else ", ".join(srcs[:-1]) + " and " + srcs[-1] if srcs else "the structural plans"
        o0 = next((o for o in q["options"] if o.get("role") == "proposal"), q["options"][0])
        question, where = _one_figure(q["floor"], q, o0["slab_in"], _few_sheets(srcs, names))
        finishes = "Until you answer, no wall square feet are shown for " + q["floor"] + "."
        help_ = ("Look at the yellow box. Yes if it says that thickness. No if it says another one. "
                 "Not sure leaves it open; nothing is counted until you answer.")
    elif against:
        question, where = against["question"], against["where"]
        finishes = f"Until you answer, no wall square feet are shown for {_scope(q)}."
        help_ = ("Look at the yellow box. Yes uses the structural plan. No keeps the earlier answer. "
                 "Not sure leaves it open; nothing is counted until you answer.")
    elif q.get("group"):
        many = len(q["floor_keys"]) > 1
        question = f"{_the(q['floor'])}: how thick is the slab over it?"
        if has_struct:
            # the structural slab IS printed; what keeps it from settling is named (a picture-read floor-to-floor, ...)
            figs = "; ".join(dict.fromkeys(f"{', '.join(dict.fromkeys(str(f['sheet']) for f in o['facts'] if f.get('structural')))} "
                                           f"{_trim(Fraction(str(o['slab_in'])))}\"" for o in q["options"]
                                           if any(f.get("structural") for f in o.get("facts") or [])))
            where = (f"The structural slab is printed for {q['floor']} ({figs}; {_f2f_words(q)})."
                     + (" One answer covers all of them." if many else ""))
        else:
            where = (f"No structural slab the app can use is printed for {q['floor']} ({_f2f_words(q)})."
                     + (" One answer covers all of them." if many else ""))
        if unread:
            where = (f"{_unread_words(unread)} "
                     + ("" if has_struct else "The architect's figures are all there is to pick from. ")
                     + f"({_f2f_words(q)}.)" + (" One answer covers all of them." if many else ""))
        finishes = "Until you answer, no wall square feet are shown for " + q["floor"] + "."
        help_ = ""
    else:
        question = f"{_the(q['floor'])}: how thick is the slab over it?"
        where = f"The drawings print {q['floor_to_floor']} floor to floor and no ceiling height."
        if unread:
            where = f"{_unread_words(unread)} {where}"
        finishes = f"Until you pick, no wall square feet are shown for {_the(q['floor'])}."
        help_ = ""

    read_note = ""
    if confirm and one_figure:
        # ONE height is all the drawings give: that is not a choice, it is a figure to confirm
        o = q["options"][0]
        facts_ = o.get("facts") or []
        shown = _cite_sheets_plain(o)
        scope = q["floor"] if (q.get("group") and len(q.get("floor_keys") or []) > 1) else _the(q["floor"])
        typical = bool(facts_) and all(f.get("proposed") for f in facts_)     # a bare TYPICAL plan's floors are derived
        # a saved answer names the sheets it was asked with: the structural plans that decide, not the architect's that agrees
        read_ = [(m.get("settled") or {}).get("sheets") or [] for m in _members(q)]
        srcs = list(dict.fromkeys(s for x in read_ for s in x)) if all(read_) else list(dict.fromkeys(o.get("sheets") or []))
        question, where = _one_figure(scope, q, o["slab_in"], _few_sheets(srcs, _and(srcs) if all(read_) else shown), typical)
        help_ = ("Look at the yellow box. Yes if it says that thickness. No if it says another one. "
                 "Not sure leaves it open; nothing is counted until you answer.")
        if not all(is_proof(f) for f in facts_):
            read_note = f"The app read the thickness on {shown} from a picture of the sheet, not from its text. Check it against the drawing."
    if q.get("app_read"):
        where = (f"The app read {q['app_read']}; {'that was turned down' if q.get('rejected_with_no') else 'it was not confirmed'}, "
                 f"so it is not used. " + where)
    if q.get("f2f_picture"):
        f2f_ = _floor_to_floors(q)
        said = (f"The {f'{f2f_[0][0][1]} floor to floor' if len(f2f_) == 1 else _f2f_words(q)} was read from the picture of the section"
                + (f" ({q['section_sheet']})" if q.get("section_sheet") else "") + ": check it against the drawing.")
        if one_figure:                # one line on the screen: how a figure was read is behind the notes tap
            read_note = f"{read_note} {said}".strip()
        else:
            where = f"{said} {where}"
    # THE SLAB ASK (Roy's ruling: the structural slab decides, so the question asks the SLAB): the thicknesses are the buttons, each with
    # the wall height it gives in small words; two short lines say why it is asked; the long reasons sit behind a tap ("why").
    slab_ask = not one_figure
    why = ""
    if slab_ask:
        many_ = len(q.get("floor_keys") or []) > 1
        scope_ = q["floor"] if many_ else _the(q["floor"])
        # (the walls of a floor run up to the slab OVER it: "the slab" alone could be the one it stands on)
        question = f"{scope_[:1].upper() + scope_[1:]}: how thick is the slab over {'each' if many_ else 'it'}?"
        why = where
        # how a figure was read (from a picture, not the sheet's own text) is disclosed here, behind the tap, in plain words
        pic = sorted({str(f["sheet"]) for o in q["options"] for f in o.get("facts") or [] if not is_proof(f)}, key=_sheet_key)
        if pic:
            why += " The app read the thickness on " + ", ".join(pic) + " from a picture of the sheet, so check it against the drawing."
        where = _why_asked(q, unread)                 # a figure that was turned down is told in `changed`, with the name
        # two printed figures: the box in the first picture is on one of them only
        two = sum(any(_on_structural(f) and not f.get("seen_only") for f in o.get("facts") or []) for o in q["options"]) > 1
        help_ = (f"Look at each picture, then tap the thickness for {'these floors' if many_ else 'this floor'}." if two else
                 "Look at the yellow box, then tap the thickness it says.") + " Not sure leaves it open; nothing is counted until you answer."

    def slab_of(o):
        return o["slab_in"]

    def slab_label(o):
        return f"{_inch_words(slab_of(o))} slab"

    def slab_source(o):
        return _source(o) if o.get("facts") else "" if (cur or {}).get("answer") == PICK else "an earlier answer"
    shown_options = q["options"]
    if slab_ask:                                  # the structural figure's button first
        shown_options = sorted(shown_options, key=lambda o: 2 if seen(o) else 0 if any(_on_structural(f) for f in o.get("facts") or []) else 1)
    if one_figure:                                # a figure that was not read is never on the one-figure screen
        shown_options = [o for o in shown_options if not seen(o)]
    #: a person's earlier figure that the drawings no longer let stand by itself
    ea = q.get("earlier") or {}
    was = ea.get("picked_slab_in")
    kept_walls = _walls(q, was) if was is not None else ""
    gone = bool(ea) and (bool(q.get("quiet")) or any(_sheet_gone(m) for m in _members(q)))
    entered = any(by_hand(m.get("earlier") or {}) for m in _members(q))

    def figure_words(end):
        """what each floor's person entered or chose; a floor with no earlier figure says nothing"""
        return _per_floor([(m, _did_words(m["earlier"]) + end(m) if (m.get("earlier") or {}).get("picked_slab_in") is not None else "")
                           for m in _members(q)])
    if q.get("quiet"):
        # nothing of this floor's was there to read: its true reason, never the words for a note that would not read
        where, why, help_ = q.get("why_not") or where, "", "Enter a slab only if you know it."
    if against:
        out_options = against["options"]
        read_note = f"{read_note} {against['note']}".strip()
        # a printed figure the picker cannot send (not a quarter inch) has its own button, with its exact value
        for o in q["options"]:
            if o.get("slab_in") is not None and o.get("facts") and not _pickable(o["slab_in"]) \
                    and not any(x["id"] == o["id"] for x in out_options):
                src = _source(o)
                out_options = out_options + [{"id": o["id"], "label": slab_label(o), "source": src,
                                              "detail": f"{src[0].upper()}{src[1:]}. Walls would be {_walls(q, o['slab_in'])}.",
                                              "sheets": o["sheets"], "proposed": False, "keep": False}]
    else:
        # NEVER a bare height on a button: the slab thickness is what a person reads off the drawing
        out_options = []
        for o in shown_options:
            yes = one_figure and (o.get("role") == "proposal" or not q.get("proposal"))
            src = slab_source(o)
            said = f"{src[0].upper()}{src[1:]}." if src else ""
            label = f"It could be {_inch_words(slab_of(o))} (seen near the note)" if seen(o) else slab_label(o)
            out_options.append({"id": o["id"], "label": f"Yes, {label}" if yes else label, "source": src,
                                "detail": "" if yes else said if one_figure else f"{said} Walls would be {_walls(q, slab_of(o))}.".strip(),
                                "sheets": o["sheets"], "proposed": yes, "keep": False})

    other = _another(q, out_options)
    if not against and (cur or {}).get("answer") != PICK and kept_walls and (entered or gone) and not any(
            _eq(o.get("slab_in"), was) for o in shown_options if o.get("facts")):
        out_options = out_options + [{"id": _kept_id(was), "label": f"Keep {_inch_words(was)}", "source": "an earlier answer",
                                      "detail": f"{figure_words(lambda m: '.')} Walls would be {kept_walls}.",
                                      "sheets": [], "proposed": False, "keep": True}]
    if entered and was is not None and _pickable(was):
        other = dict(other, prefill=float(was), note=figure_words(lambda m: "."))
    pictures = _question_pictures(q, unread)
    if one_figure and len({p["sheet"] for p in pictures if p["floors"] and p["part"] == "slab"}) > 1:
        yes_ = ("Yes uses the structural plans. No keeps the earlier answer. If a sheet says another thickness" if against
                else "Yes if the yellow box says that thickness on every sheet. If one says another")
        help_ = f'Each sheet is for its own floors. {yes_}, tap "{SPLIT_WORDS}". Not sure leaves it open; nothing is counted until you answer.'
        shown_ = {p["sheet"] for p in pictures}
        more_ = sorted({p["sheet"] for p in _pictures(q, unread) if p["part"] == "slab" and p["structural"] and p["floors"]} - shown_, key=_sheet_key)
        if more_:
            help_ += f" The app read the same thickness on {_and(more_)}, not pictured here."
    if (cur or {}).get("answer") == PICK:                # a saved answer never reads as an open question
        saved = saved_words(q, r["pick"])
        where, help_, finishes = saved["where"], saved["help"], ""
    said_ = [(m, "", "" if (cur or {}).get("answer") == PICK else _not_sure_words(m, answers, bool(against))) for m in _members(q)]
    # a Not sure that withdrew nothing has the floor's earlier answer beside it: what changed since THAT is said too
    since = lambda m: () if against or (_not_sure_of(m, answers)[0] or _not_sure_of(m, answers)[1] or {}).get("unsure") else [
        c for c in m.get("changes") or () if c[0] != "bad"]            # (that it could not be read is in the words)
    return {
        "kind": "deck_height", "group_id": "deck", "spot_id": q["id"], "id": q["id"],
        "tag": "", "sheet": ", ".join(sheets), "floor": q["floor"],
        "question": question, "where": where, "help": help_,
        "types": "" if q.get("proposal") else type_names(t),
        "one_figure": one_figure, "read_note": read_note,
        #: a plan that could not be read is said under the answers (not behind a tap), with the button that shows it
        "unread_note": _unread_words(unread) if one_figure and unread else "",
        "layers": ("" if q.get("proposal") else " / ".join(sorted({f"{x['layers_side1']} layer(s) on side 1 + {x.get('layers_side2') or 0} on side 2"
                                      for x in t if x.get("layers_side1")})) if layers else ""),
        "options": out_options,
        "other": other if out_options else dict(other, label="Enter the slab thickness"),
        #: floors asked together can be told apart: the answer "split" asks each on its own
        "split": {"label": SPLIT_WORDS} if len(keys) > 1 else None,
        "confirm": confirm,
        "unread": [{"sheet": u["sheet"], "label": f"See the {'structural plan' if u.get('structural', True) else 'sheet'} {u['sheet']}"} for u in unread],
        #: what the answer must echo back (write_answer): the hash of what this screen shows, and each floor's revision
        "evidence": screen_evidence(q, one_figure and not against), "floor_revs": {k: floor_rev(k, e, answers) for k, e in zip(keys, entries)},
        #: "no" saves `not_sure` (the figure is turned down: the floor is then asked); "Not sure" beside it saves UNSURE
        "buttons": dict({"not_sure": "Not sure"}, **({"no": "No, that is not right"} if one_figure and not against else {})),
        "proposal": bool(q.get("proposal")),
        # what changed since an earlier answer, and that answer (shown beside it, never applied)
        "changed": _said_by_floor([(m, w, t, since(m) if t else ()) if t or against else (m, *_changed_words_of(m)) for m, w, t in said_]),
        "earlier_option": _earlier_option(q),
        **note_lists(q, unread),
        "slab_ask": slab_ask, "why": why, "rejected": q.get("rejected") or None, "floor_keys": keys,
        "pictures": pictures,
        "same_as": None,
        "answer": "yes" if (cur and cur.get("answer") == PICK) else ("not_sure" if cur else None),
        #: "Not sure" has the tick only where that button was tapped (an old row that cannot tell it from a No has none)
        "tapped": NOT_SURE if cur and cur.get("answer") != PICK and taps == {NOT_SURE} else None,
        # the id of the option that IS the applied height (a stored id belongs to the question it was given on)
        "picked_option": (next((o["id"] for o in q["options"] if cur.get("height_in") is not None and _eq(o["inches"], cur["height_in"])), None)
                          if cur and cur.get("answer") == PICK else None),
        "provenance": provenance(cur) if cur and cur.get("answer") == PICK else "",
        "finishes": finishes, "floors": q.get("floors"), "conflict": bool(q.get("conflict")),
        "number": number, "of": of,
    }


# ── the square feet, after a pick ───────────────────────────────────────────

def floor_token_of(level_title: Any) -> Optional[str]:
    """The level token a wall row's floor title ("THIRD FLOOR PLAN") names, or None when it names none or several."""
    from lib.plans.level_suggestion import tokens_in
    toks = tokens_in(str(level_title or ""), field_is_a_level=False)[0]
    return toks[0] if len(toks) == 1 else None


#: in the reason of a square-foot line refused because nothing gives this floor's slab
NO_SLAB_MARK = "the slab above the "


def no_slab_reason(deck: Dict[str, Any], level: Any, wall_type: Any) -> str:
    """The reason on a takeoff line of a full-height wall on a floor that has no slab question and no entered slab ("" else).
    `deck["no_slab"]`: {level token: (floor, why)}."""
    from lib.plans.level_suggestion import tokens_in
    if not any(str(wall_type) in (t.get("tags") or []) for t in deck.get("types") or []):
        return ""
    mine = [deck["no_slab"][t] for t in tokens_in(str(level or ""), field_is_a_level=False)[0] if t in (deck.get("no_slab") or {})]
    return " ".join(f"Square feet not given: {NO_SLAB_MARK}{floor} is not known. {why}" for floor, why in mine)


def wall_square_feet(wall_lines: Sequence[Dict[str, Any]], questions: Sequence[Dict[str, Any]],
                     answers: Dict[str, Dict[str, Any]], types: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The wall SF lines a pick makes possible. `wall_lines`: one dict per (set, sheet, floor title, wall type):
    {"item": "Wall type P1A", "wall_type": "P1A", "level": "THIRD FLOOR PLAN", "track": ..., "sheet": ...,
     "gross_lf": float|None, "net_lf": float|None}.
    A line is made ONLY for a wall type a full-height assembly names AND a floor with an applied pick:
        framing   = gross LF x height
        sheetrock = net LF x height x (board layers on side 1 + on side 2, as the assembly prints them)  - ONE line
    where LF is None the line says "waiting for wall lengths" with no number. Everything else: no line (the caller's
    refused line stands)."""
    by_tok: Dict[str, List[Dict[str, Any]]] = {}
    for q in questions:
        if q.get("level_token"):
            by_tok.setdefault(q["level_token"], []).append(q)
    by_name = {str(q.get("level")): q for q in questions}
    tmap: Dict[str, Dict[str, Any]] = {}
    for t in types:
        for tag in t.get("tags") or []:
            tmap.setdefault(tag, t)
    out = []
    for w in wall_lines:
        t = tmap.get(str(w.get("wall_type") or ""))
        if t is None:
            continue
        same = by_tok.get(floor_token_of(w.get("level"))) or []
        got = [applied(x, answers) for x in same]
        q, a = (same[0], got[0]) if got and all(g and _eq(g["height_in"], got[0]["height_in"]) for g in got) else (None, None)
        if a is None:
            continue
        h_in = Fraction(a["height_in"]).limit_denominator(64)
        h_ft = float(h_in / 12)
        note = provenance(a)
        base = {"item": w.get("item"), "level": w.get("level"), "floor": q["floor"], "track": w.get("track"),
                "sheet": w.get("sheet"), "height_in": float(h_in), "height_text": a["height_text"],
                "provenance": note, "unit": "SF", "answered_by_name": a.get("answered_by_name"),
                "settled": bool(a.get("settled")), "entered": bool(a.get("entered")),
                "kept": by_hand(a) and not a.get("entered")}
        l1, l2 = t.get("layers_side1"), t.get("layers_side2")
        if l1 is None:
            l1, l2 = t.get("layers_per_side"), (t.get("layers_per_side") if t.get("each_side") else 0)
        for basis, lf in (("Framing wall area (full height)", w.get("gross_lf")),
                          ("Sheetrock board (full height, as the assembly prints it)", w.get("net_lf"))):
            board = basis.startswith("Sheetrock")
            if board and not l1:
                out.append({**base, "basis": basis, "qty": None, "arithmetic": "",
                            "state": "layers not printed", "note": "the assembly prints no number of board layers"})
                continue
            if lf is None:
                out.append({**base, "basis": basis, "qty": None, "arithmetic": "", "state": WAITING, "note": WAITING})
                continue
            if board:
                layers = l1 + (l2 or 0)
                qty = round(float(lf) * h_ft * layers, 2)
                ar = (f"{_r2(lf)} LF x {a['height_text']} ({_r2(h_ft)} ft) x ({l1} layer(s) side 1 + {l2 or 0} layer(s) side 2)"
                      f" = {qty:,.2f} SF")
                out.append({**base, "basis": basis, "qty": qty, "arithmetic": ar, "state": "figure", "layers_total": layers,
                            "note": (f"net wall length x height x board layers on side 1 + side 2 as the assembly prints "
                                     f"them ({l1} + {l2 or 0}); {note}")})
            else:
                qty = round(float(lf) * h_ft, 2)
                out.append({**base, "basis": basis, "qty": qty, "state": "figure",
                            "arithmetic": f"{_r2(lf)} LF x {a['height_text']} ({_r2(h_ft)} ft) = {qty:,.2f} SF",
                            "note": f"wall length x height; {note}"})
    return out


def _r2(x: Any) -> str:
    return f"{float(x):,.2f}".rstrip("0").rstrip(".")


# ── the picture ─────────────────────────────────────────────────────────────

def _norm(t: str) -> str:
    return re.sub(r"[^A-Z0-9./]", "", str(t).upper())


def find_words(boxes: Sequence[Sequence[Any]], needle: str, context: Sequence[str] = ()
               ) -> Optional[Tuple[float, float, float, float]]:
    """The box round the first place the page's words print `needle` (words in order, each within 90 pt of the one
    before: a phrase that wraps onto the next line is still found). `boxes`: (text, x0, y0, x1, y1, ...) as
    PlanPage.directed_word_boxes gives. None when it is not printed."""
    toks = [_norm(t) for t in needle.split() if _norm(t)]
    if not toks:
        return None
    ws = [(_norm(b[0]), float(b[1]), float(b[2]), float(b[3]), float(b[4])) for b in boxes]
    # A DRAWING'S SCALE (1/4" = 1'-0") prints a length that is on no drawing: a figure right of an equals sign is never the one meant
    equals = [] if "=" in needle else [(float(b[1]), float(b[2]), float(b[3]), float(b[4])) for b in boxes if str(b[0]).strip().endswith("=")]
    of_scale = lambda w: any(e[1] < (w[2] + w[4]) / 2 < e[3] and -2 <= w[1] - e[2] <= 2 * (w[4] - w[2]) for e in equals)      # noqa: E731
    found, ends = [], []
    for first in [w for w in ws if w[0] == toks[0] and not of_scale(w)]:
        chain = [first]
        for t in toks[1:]:
            last = chain[-1]
            near = [w for w in ws if w[0] == t and w not in chain
                    and abs((w[1] + w[3]) / 2 - (last[1] + last[3]) / 2) < 90
                    and abs((w[2] + w[4]) / 2 - (last[2] + last[4]) / 2) < 90]
            if not near:
                chain = []
                break
            chain.append(min(near, key=lambda w: abs(w[1] - last[3]) + abs(w[2] - last[2])))
        if chain:
            found.append((min(w[1] for w in chain), min(w[2] for w in chain),
                          max(w[3] for w in chain), max(w[4] for w in chain)))
            ends.append(chain[-1])
    if not found:
        return None
    # one printed phrase, reached from its own first word and from the same word on the line above: the tightest is the phrase
    if len(toks) > 1:
        found = [b for b, e in zip(found, ends)
                 if not any(e2 == e and (c[3] - c[1], c[2] - c[0]) < (b[3] - b[1], b[2] - b[0]) for c, e2 in zip(found, ends))]
    if len(found) == 1 or not context:
        return found[0]
    want = {_norm(c) for c in context} - set(toks)

    def score(b):
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        return len({w[0] for w in ws if w[0] in want and abs((w[1] + w[3]) / 2 - cx) < 330 and abs((w[2] + w[4]) / 2 - cy) < 70})
    return max(found, key=score)


def render_crop(page: Any, needle: str, wall: bool, context: Sequence[str] = (), *, width_px: int = 1100) -> bytes:
    return render_crop_info(page, needle, wall, context, width_px=width_px)[0]


def _clamp_clip(page: Any, clip: Sequence[float]) -> Tuple[float, float, float, float]:
    return (max(0.0, float(clip[0])), max(0.0, float(clip[1])), min(float(page.width), float(clip[2])), min(float(page.height), float(clip[3])))


def locate_note_box(page: Any, clip: Sequence[float], needle: str) -> Optional[Dict[str, Any]]:
    """WHERE a note drawn as strokes prints on the sheet (it has no words in the text layer): the zoomed notes box is read with the local
    OCR (lib.plan_ocr, RapidOCR) and the note's head line, with the value line under it, is returned in PAGE points:
    {"box": [x0, y0, x1, y1], "lh": the head line's height}. None when the OCR is not there, or finds no head, or two heads (never guess).
    HEAVY (about 1.3 s and 220 MB on a notes box): it is run by lib.plan_note_locate in a child process, never in the web process."""
    try:
        from lib import plan_ocr
        eng = plan_ocr._load()
        if eng is None:
            return None
        import numpy as np
        clip = _clamp_clip(page, clip)
        dpi = max(72, int(72 * 1100 / max(1.0, clip[2] - clip[0])))
        img = page.render(clip, dpi)
        k = img.width / max(1e-6, clip[2] - clip[0])
        res, _t = eng(np.asarray(img.convert("RGB")))
        items = []
        for it in (res or []):
            xs = [float(p[0]) for p in it[0]]
            ys = [float(p[1]) for p in it[0]]
            items.append((str(it[1]), min(xs), min(ys), max(xs), max(ys)))
        head = re.sub(r"\s+", " ", needle.upper()).strip()
        head = " ".join(head.split()[:2]) or "SLAB THICKNESS"
        hits = [i for i in items if head in re.sub(r"\s+", " ", i[0].upper())]
        if len(hits) != 1:
            return None
        h = hits[0]
        lh = max(1.0, h[4] - h[2])
        below = [i for i in items if i is not h and i[2] >= h[4] - 0.3 * lh and i[2] - h[4] < 1.6 * lh
                 and i[3] < h[3] + 6 * lh and i[1] < h[3]]
        value = min(below, key=lambda i: i[2]) if below else None
        x0, y0 = min(h[1], value[1] if value else h[1]), h[2]
        x1, y1 = max(h[3], value[3] if value else h[3]), (value[4] if value else h[4])
        return {"box": [clip[0] + x0 / k, clip[1] + y0 / k, clip[0] + x1 / k, clip[1] + y1 / k], "lh": lh / k}
    except Exception:
        return None


def _crop_with_box(page: Any, clip: Sequence[float], located: Dict[str, Any]) -> Optional[Tuple[bytes, bool]]:
    """The picture CENTRED on a located note (see locate_note_box), boxed in yellow. Pure drawing: no OCR."""
    try:
        from io import BytesIO
        from PIL import ImageDraw
        clip = _clamp_clip(page, clip)
        dpi = max(72, int(72 * 1100 / max(1.0, clip[2] - clip[0])))
        img = page.render(clip, dpi)
        k = img.width / max(1e-6, clip[2] - clip[0])
        bx = located["box"]
        x0, y0, x1, y1 = [(bx[0] - clip[0]) * k, (bx[1] - clip[1]) * k, (bx[2] - clip[0]) * k, (bx[3] - clip[1]) * k]
        lh = float(located["lh"]) * k
        pad = 0.5 * lh
        d = ImageDraw.Draw(img)
        for i in range(6):
            d.rectangle((x0 - pad - i, y0 - pad - i, x1 + pad + i, y1 + pad + i), outline=(250, 204, 21))
        d.rectangle((x0 - pad - 7, y0 - pad - 7, x1 + pad + 7, y1 + pad + 7), outline=(120, 53, 15))
        cy = (y0 + y1) / 2
        half = (y1 - y0) / 2 + 1.6 * lh + pad
        top, bot = max(0, int(cy - half)), min(img.height, int(cy + half))
        if bot - top < 60:
            return None
        left, right = max(0, int(x0 - pad - 2.5 * lh)), min(img.width, int(x1 + pad + 2.5 * lh))
        out = img.crop((left, top, right, bot))
        buf = BytesIO()
        out.save(buf, "PNG", optimize=True)
        return buf.getvalue(), True
    except Exception:
        return None


def _locate_note(page: Any, clip: Sequence[float], needle: str) -> Optional[Tuple[bytes, bool]]:
    """locate_note_box + _crop_with_box in one call (tests, and the child's self-check). Never called on the web request path."""
    located = locate_note_box(page, clip, needle)
    return None if located is None else _crop_with_box(page, clip, located)


def _row_height(boxes: Sequence[Sequence[Any]]) -> float:
    """One text row on this sheet, in points: the lower quartile of the text layer's word heights (notes are set smaller than titles),
    13 pt (a measured notes row) when the layer has too few words, kept between 6 and 40."""
    hs = sorted(float(b[4]) - float(b[2]) for b in boxes if float(b[4]) > float(b[2]))
    if len(hs) < 20:
        return 13.0
    return max(6.0, min(40.0, hs[len(hs) // 4]))


def render_crop_info(page: Any, needle: str, wall: bool, context: Sequence[str] = (), *, width_px: int = 1100
                     , region: Optional[Sequence[float]] = None, located: Optional[Dict[str, Any]] = None,
                     need: Optional[List[Any]] = None, mark: Optional[Sequence[float]] = None,
                     inside: Optional[Sequence[float]] = None) -> Tuple[bytes, bool]:
    """A PNG of the part of the drawing the question is made from, the printed words boxed in yellow. `page`: a
    lib.plan_page.PlanPage. `wall`: the wall-type detail (its header, section and tag round the words); else the slab
    thickness' own callout. When the words are not found the whole sheet is drawn, so a picture is always shown."""
    from io import BytesIO
    from PIL import ImageDraw
    boxes = page.directed_word_boxes
    words = needle.split()
    hit = None
    for tries in (needle, " ".join(words[:3]), " ".join(words[:2])):
        hit = find_words(boxes, tries, context) if tries else None
        if hit:
            break
    small_note = None
    if inside is not None:                       # a table's figure cell: looked for only inside the table's own box
        within = [b for b in boxes if inside[0] - 5 <= (float(b[1]) + float(b[3])) / 2 <= inside[2] + 5
                  and inside[1] - 5 <= (float(b[2]) + float(b[4])) / 2 <= inside[3] + 5]
        hit = None
        for tries in (needle, " ".join(words[:3]), " ".join(words[:2])):
            hit = find_words(within, tries) if tries else None
            if hit:
                break
        if hit:
            mark, region = hit, (hit[0] - 160, hit[1] - 90, hit[2] + 160, hit[3] + 90)
    if hit is None and region:
        clip = tuple(float(v) for v in region)       # a zoom on the note's box (stored position), not the whole sheet
        # The words are not in the text layer. Where the note PRINTS in that zoom was found beforehand by lib.plan_note_locate (a child
        # process, cached per sheet): never by the OCR here. `need` tells the caller a located box would sharpen this picture.
        if located is not None and located.get("box"):
            drawn = _crop_with_box(page, clip, located)
            if drawn is not None:
                return drawn
        elif located is None and need is not None:
            need.append(clip)
        # With no located box (the default: PLAN_NOTE_LOCATE is off) the picture is the record's OWN region, padded by one text row above and
        # below so no row is cut through. The yellow box is drawn on that region only when it is no taller than about 3 text rows (then the
        # region IS the note); a taller region is shown plain, unboxed. Never a guess at where in a tall region the note is.
        row = _row_height(boxes)
        clip = (clip[0], clip[1] - row, clip[2], clip[3] + row)
        if (region[3] - region[1]) <= 3.2 * row:
            small_note = (float(region[0]), float(region[1]), float(region[2]), float(region[3]))
    elif hit is None:
        clip = (0.0, 0.0, float(page.width), float(page.height))
    elif wall:
        clip = (hit[0] - 110, hit[1] - 90, hit[0] + 300, hit[1] + 300)
    else:
        clip = (hit[0] - 260, hit[1] - 130, hit[2] + 260, hit[3] + 160)
    clip = (max(0.0, clip[0]), max(0.0, clip[1]), min(float(page.width), clip[2]), min(float(page.height), clip[3]))
    dpi = max(72, int(72 * width_px / max(1.0, clip[2] - clip[0])))
    img = page.render(clip, dpi)
    if mark is not None and region:                  # a listed note whose record has its own position: box it in a readable surround
        hit = tuple(float(v) for v in mark)
        clip = (max(0.0, float(region[0])), max(0.0, float(region[1])), min(float(page.width), float(region[2])), min(float(page.height), float(region[3])))
        dpi = max(72, int(72 * width_px / max(1.0, clip[2] - clip[0])))
        img = page.render(clip, dpi)
    if hit is None and small_note is not None:
        hit = small_note
    if hit is not None:
        k = img.width / (clip[2] - clip[0])
        d = ImageDraw.Draw(img)
        x0, y0, x1, y1 = ((hit[0] - 4 - clip[0]) * k, (hit[1] - 4 - clip[1]) * k,
                          (hit[2] + 4 - clip[0]) * k, (hit[3] + 4 - clip[1]) * k)
        for i in range(6):
            d.rectangle((x0 - i, y0 - i, x1 + i, y1 + i), outline=(250, 204, 21))
        d.rectangle((x0 - 7, y0 - 7, x1 + 7, y1 + 7), outline=(120, 53, 15))
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue(), hit is not None
