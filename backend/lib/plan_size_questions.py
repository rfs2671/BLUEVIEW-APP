"""THE SCHEDULE GIVES A DOOR ONE WIDTH AND THE PLAN PRINTS ANOTHER: WHO DECIDES.

    census(floors, open_page, schedules, families, track=, pages=)   the plan tags' set-health items, with this rule on top
    stamp(health, page_of, open_page)       the content of both sheets, on each item that may be asked
    every / questions / limit               the questions of the picture-question screen
    apply(project_id, items, answers)       what an answer makes the order list, the export and the chat say
    order_lines(ctx, records)               the sizes of a V.I.F. type, on every line of that type
    render(...)                             one picture with both places

THE RULE (the owner's rulings, 2026-12-23). A door is counted once whatever its size.
  A V.I.F. NOTE AT THE TYPE'S WIDTH (V.I.F., VERIFY IN FIELD, FIELD VERIFY, VARIES) says the width goes door by door: a
  door with a width printed at it has that width, every other door of the type has the schedule row's. No question.
  WITHOUT THE NOTE a printed width that is not the scheduled one is a doubt a person settles: one question a type, both
  places in one picture, the schedule's size suggested.

Only PRINTED widths are compared; a leaf's drawn length is used for one thing, a short "check it" note. An answer holds
for the type, the sizes and the content of the two sheets it was shown. Pure: no database, no network."""
from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_schedule_any as psa

log = logging.getLogger(__name__)

PREFIX = "sq-"
COLLECTION = "plan_size_answers"
KIND = "size"
#: the set-health items: a doubt (lib.plan_plan_tags writes the same kind), and a V.I.F. type's widths
DOUBT = "schedule_plan_width_disagrees"
BY_DOOR = "door_type_widths"
#: a note of the schedule that cannot be placed at the width or the height; stamp puts it on the type's size labels, and drops it
NOTE_NOT_PLACED = "schedule_note_not_placed"
#: door and window questions a drawing set, of every kind together
MAX_PER_SET = 3
#: what a schedule can give as the width of a door or a window (inches)
WIDTHS_IN = (12.0, 240.0)
#: two printed widths nearer than this (inches) are one size
SAME_SIZE_IN = 1.0
#: a door made in millimetres and one made in inches are the same door this near each other (inches): 915 mm is 36.02", 910 is 35.83"
ROUNDED_IN = 0.3
#: an unmarked door of a V.I.F. type is "clearly" another width when it is drawn this much off it (inches): with the
#: sheet's own doors proving how a leaf is drawn, and without
CLEARLY_IN, CLEARLY_UNPROVEN_IN = 3.0, 6.0

SCHEDULE, PLAN, FRAME, ARCHITECT, NOT_SURE = "schedule", "plan", "frame", "architect", "not_sure"
#: every door keeps the width printed at it; and a size on neither sheet, that the architect gave: "other:32.5"
EACH, OTHER = "each", "other"
ON_SITE = "V.I.F.: check the opening on site before ordering"

Word = Tuple[str, float, float, float, float, str]

# ── a note that the width goes door by door ────────────────────────────────

_VERB = r"(?:VERIF(?:Y|IED|ICATION)|VER\.|CONFIRM(?:ED|ATION)?|CHECK(?:ED)?|MEASURED?|DETERMINED?|ADJUST(?:ED)?|T\.?B\.?D\.?)"
_SITE = r"(?:FIELD|(?:JOB\s*-?\s*)?SITE)"
_PLACE = rf"(?:W/|WITH|IN|ON|AT|BY|@)[\s-]*(?:THE\s+)?{_SITE}(?:\s+CONDITIONS?)?"
_VIF = (r"V\s*[.\-/]?\s*I\s*[.\-/]?\s*F\b\.?|" + _VERB + r"\s+" + _PLACE + r"|"
        + _SITE + r"[\s-]+(?:TO\s+)?(?:BE\s+)?(?:VERIF(?:Y|IED|ICATION)|MEASURED?|MEASUREMENTS?|CONFIRM(?:ED|ATION)?|DETERMINED?|DIMENSIONS?)|"
        r"VARIES|VARY|VARYING|VARIABLE|VAR\.")
_NOTE = re.compile(rf"(?i)(?<![A-Z])(?:{_VIF})(?![A-Z])")
#: any word of the kind: it may be such a note, and no list of its spellings is ever whole (note_not_placed)
_HINT = re.compile(r"(?i)(?<![A-Z])(?:V\s*[.\-/]?\s*I\s*[.\-/]?\s*F(?![A-Z])|VERIF|VER\.|VAR(?:Y|IE|IA|IO|\.)|FIELD|(?:JOB\s*-?)?SITE(?![A-Z])|EXIST|EX(?:'?G|TG|\.|ST\.?)(?![A-Z])"
                   r"|CONFIRM|CHECK(?!ER)|MEASUR|DETERMIN|SUBJECT\s+TO|T\.?B\.?[CD](?![A-Z])|NOT\s+FINAL|APPROX|VARIOUS|DIFFER|CHANG(?:E|ING)"
                   r"|E\.?\s?T\.?\s?R(?![A-Z])|F\.?\s?V(?![A-Z])|FLD(?![A-Z])|PENDING|(?:ON\s+)?HOLD(?!\s*-?\s*OPEN|ER)|MULTIPLE|CUSTOM|(?:TO|CUT|TRIM)\s+(?:TO\s+)?FIT(?![A-Z])"
                   r"|\(E\))")
#: in a cell of the size itself: a footnote's mark, or a give
_SIZE_HINT = re.compile(r"\*|\+\s*/\s*-|[\u00b1~\u00b9\u00b2\u00b3\u2070-\u2079\u2020\u2021]")
_BY_PLAN = re.compile(r"(?i)\b(?:WIDTH|SIZE|W)S?\b[^.;]*\bPLANS?\b|\bPLANS?\b[^.;]*\b(?:WIDTH|SIZE)S?\b")
_FILL = re.compile(r"(?i)\b(?:WIDTH|WIDTHS|DOOR|DOORS|SIZE|SIZES|OPENING|TO|BE|AND|GC|G\.C\.|CONTRACTOR|SHALL|ALL|MIN|MAX|SEE\s+PLANS?)\b")
_X = re.compile(r"(?i)(?<=[\s\"'.)\u201d\u2019])[x\u00d7](?=[\s\d(V])|(?<=[A-Z])[x\u00d7](?=[\d(])|(?<=[\s\"'.)])by(?=\s*\d)")   # never the X of MAX
_DIM = re.compile(psa._DIM)
#: a bare figure in millimetres: 865, 2100 mm
_MM = re.compile(r"(?i)(?<![\d.'\"/-])\d{3,4}(?:\s*mm)?(?![\d.'\"/-])")
#: a heading, or a cell, that gives the height first
_HEIGHT_FIRST = re.compile(r"(?i)\bh\w*\s*[x\u00d7]\s*w")

#: the words a note about a DOOR'S OWN size is written in. Closed: a clause with any other word (frame, throat, jamb, saddle,
#: wall, undercut...) is about something else, or cannot be told from it, and is no note at the width.
_WIDE, _HIGH = {"WIDTH", "WIDTHS", "WIDE", "W"}, {"HEIGHT", "HEIGHTS", "HGT", "HGTS", "HT", "HIGH", "H"}
#: a door's size is its width and its height
_WHOLE = {"SIZE", "SIZES", "DIMENSION", "DIMENSIONS"}
#: what a V.I.F. or VARIES is written as while a clause is read: no word a schedule holds ("SEE NOTE 3 FOR WIDTH" is none)
_VIF_WORD = "VIFNOTE"
_PLAIN = set("""DOOR DOORS WINDOW WINDOWS OPENING OPENINGS LEAF LEAVES CLEAR ROUGH RO NOMINAL OVERALL FINAL ACTUAL ALL EACH EVERY THE ITS
    THIS IN ON AT BY TO BE IS ARE SHALL MUST WILL OR OF FROM FOR WITH GC CONTRACTOR SUBCONTRACTOR EXISTING COND CONDITION CONDITIONS
    SEE AS PER REFER PLAN PLANS SHOWN NOTED INDICATED SCHEDULE SCHEDULED DWG DWGS DRAWING DRAWINGS FLOOR PRIOR BEFORE ORDER ORDERING
    FABRICATION TYP TYPICAL LOCATION LOCATIONS UNIT UNITS ARCHITECT MIN MAX EXACT X SUBJECT MATCH REQUIRED BUILDING ONLY
    NOTE NOTES SELF CLOSING FIRE RATED HINGED BIFOLD POCKET INTERIOR EXTERIOR JOB""".split()) | _WHOLE
_VERBS = set("VERIFY VERIFIED CONFIRM CONFIRMED CHECK CHECKED MEASURE MEASURED DETERMINE DETERMINED ADJUST".split())
_JOIN = {"AND", "&", "/", "+", "X"}
_SITES = {"FIELD", "SITE", "JOBSITE"}
_WHERE = r"(?:APARTMENT|APT|BATH|BATHROOM|BED|BEDROOM|CLOSET|CORRIDOR|ENTRANCE|ENTRY|KITCHEN|LAUNDRY|LIVING\s+ROOM|MECHANICAL|ROOM|STORAGE|TOILET|UTILITY)S?"
#: the room a door is at says nothing of whose width it is: "BATHROOM DOOR WIDTH", "WIDTH VARIES AT EACH APARTMENT". A room
#: that is not said to be the door's place ("CORRIDOR WIDTH") stays a word that is not ours.
_AT_A_ROOM = re.compile(rf"\b(?:{_WHERE}[\s/&,]*)+(?=(?:DOORS?|WINDOWS?)\b)|\b(?:AT|IN|FOR|BY|PER)\s+(?:(?:THE|ALL|EACH|EVERY)\s+)*{_WHERE}\b")


def _flat(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").replace("''", '"').replace("\u201d", '"').replace("\u2019", "'")).strip()


def _clause(text: str) -> Tuple[bool, set, bool]:
    """(it holds such a note, the sides it names, every word of it is one of ours)."""
    toks = re.findall(r"[A-Z]+|[&/+]", text)
    note = _VIF_WORD in toks or bool(_VERBS & set(toks) and _SITES & set(toks))
    own = _PLAIN | _WIDE | _HIGH | _VERBS | _JOIN | _SITES | {_VIF_WORD}
    known = all(t in own for t in toks)
    sides = [("w" if t in _WIDE else "h", i) for i, t in enumerate(toks) if t in _WIDE | _HIGH]
    names = {s for s, _i in sides}
    if not names and _WHOLE & set(toks) and not {"ROUGH", "RO"} & set(toks):
        names = {"w", "h"}                          # "SIZE V.I.F.": of the door, not of the hole it stands in
    elif len(names) == 2:                           # both sides: joined ("WIDTH & HEIGHT"), or each with a note of its own
        i, j = sides[0][1], sides[-1][1]
        joined = set(toks[i + 1:j]) & _JOIN and not set(toks[i + 1:j]) - _JOIN - {"DOOR", "OPENING"}
        turns = re.sub(r"n+", "n", "".join("n" if t == _VIF_WORD else "s" for t in toks if t == _VIF_WORD or t in _WIDE | _HIGH))
        if len(sides) != 2 or not (joined or turns in ("snsn", "nsns")):
            return note, set(), False
    if not note and "w" in names and _VERBS & set(toks):
        note = True                                 # "VERIFY OPENING WIDTH"
    return note, names, known


def sides_of(text: Any) -> set:
    """Which of a door's own sides ("w", "h") the words say to verify, or that varies. A note that stands alone after a
    clause ("WIDTH AS PER PLAN, V.I.F.") is about what that clause names."""
    s = _AT_A_ROOM.sub(" ", _NOTE.sub(f" {_VIF_WORD} ", _DIM.sub(" ", _flat(text).upper().replace("G.C.", "GC").replace("R.O.", "RO"))))
    out: set = set()
    before: set = set()
    alone = False
    for part in re.split(r"[.;,()\[\]\n\u2013\u2014]|(?<=\s)-(?=\s)", re.sub(r"[:=*#\"']|\bW/", lambda m: " WITH " if "W" in m.group(0) else " ", s)):
        if not re.search(r"[A-Z]", part):
            continue
        note, names, known = _clause(part)
        if note and known:
            out |= names or before
        elif alone and names and known and not set(re.findall(r"[A-Z]+", part)) - _WIDE - _HIGH - _JOIN - _WHOLE:
            out |= names                            # "V.I.F. (WIDTH)"
        alone = note and known and not names and not before
        # "MIN CLEAR WIDTH 32\"; VERIFY IN FIELD": the clear opening's figure, not the door's own width
        before = names if known and not {"CLEAR", "MIN", "MAX"} & set(re.findall(r"[A-Z]+", part)) else set()
    return out


def is_note(text: Any) -> bool:
    """The words are such a note and nothing else (a length may stand with it: 2'-10" V.I.F.)."""
    s = _flat(text)
    if not _NOTE.search(s):
        return False
    rest = _MM.sub(" ", psa._DASHED.sub(" ", _DIM.sub(" ", _FILL.sub(" ", _NOTE.sub(" ", s)))))
    return not re.search(r"[A-Za-z0-9]", rest)


#: the letter that says which side a figure of a size cell is: 2'-10"W, 8'-0" H, 2'-10" WIDE
_SIDE_LETTER = re.compile(r"(?i)(?:(?<=[\s\d\"'.)])|^)(?:(W|WIDE|WIDTH)|(H|HIGH|HT|HGT|HEIGHT))\b\.?(?=\s|$|[,;(])")


def _cell_sides(cell: Any, header: str = "") -> List[str]:
    """The size cell's sides, the width's first, without the letters that say which is which."""
    parts = [p.strip() for p in _X.split(_flat(cell)) if p.strip()]
    if len(parts) > 1:
        said = [{"w" if m.group(1) else "h" for m in _SIDE_LETTER.finditer(p)} for p in parts[:2]]
        if _HEIGHT_FIRST.search(header or "") and said[0] != {"w"} or said[0] == {"h"} and said[1] != {"h"} or said[1] == {"w"} and said[0] != {"w"}:
            parts[0], parts[1] = parts[1], parts[0]
        parts = [re.sub(r"\s+", " ", _SIDE_LETTER.sub(" ", p)).strip() for p in parts]
    return parts


def cell_says(cell: Any, header: str = "") -> bool:
    """A SIZE cell says the WIDTH goes door by door. "V.I.F. X 8'-0\"" does; "3'-0\" X V.I.F." is about the height;
    a note after a whole size, set apart from it, is about the size, unless it names the height or something else."""
    s = _flat(cell)
    if not _NOTE.search(s):
        return "w" in sides_of(s)
    parts = _cell_sides(cell, header)
    if len(parts) < 2:
        named = sides_of(s)
        return "w" in named if named else is_note(s)            # the whole cell: the size varies
    first, second = parts[:2]
    named = sides_of(re.sub(r"(?<=[\d\"'])\s*(?:W|H|WIDE|HIGH)\b\.?", " ", s, flags=re.I))   # 8'-0"H names its figure, not the note
    if named:
        return "w" in named
    if is_note(first):
        return True
    m = _DIM.match(second)
    apart = second[m.end():] if m else ""
    return bool(re.match(r"\s*[,(;\u2013\u2014-]", apart) and is_note(apart))


def words_say(words: Any) -> bool:
    """A remark that names the door's width: "VERIFY WIDTH IN FIELD", "WIDTH & HEIGHT V.I.F."."""
    return "w" in sides_of(words)


#: a column that is about another part than the door itself
_OTHER_PART = re.compile(r"(?i)\b(?:frame|jamb|head|sill|saddle|threshold|wall|partition|glass|glazing|louver|hardware|undercut|throat|trim)\b")
#: a column of words about the whole row, where a note that stands alone is about the door's size
_REMARKS = re.compile(r"(?i)\b(?:remarks?|notes?|comments?)\b")


#: a column that is about something no size is part of, whatever its cells say
_ELSE = r"(?:FINISH(?:ES)?|COLOU?RS?|PAINT(?:ING)?|STAIN|SWINGS?|HAND(?:ING)?S?|HARDWARE|HDWE?\.?|LOCATIONS?|CLOSERS?|LOCKSETS?|KEYING)"
_ELSE_HEAD = re.compile(rf"(?i)^\W*(?:(?:DOORS?|DR\.?|WINDOWS?|FIRE|ROOM)\s+)?(?:{_ELSE}|ROOMS?(?:\s+NAMES?)?|FLOORS?|LABEL|RATING|LOCKS?|KEYS?|GLASS|GLAZING|QTY\.?|QUANTITY)(?:\s+(?:SET|GROUP|TYPE|NO\.?|#))?\W*$")
#: words that may be about a size under any heading
_SIZE_WORD = re.compile(r"(?i)\b(?:WIDTHS?|WIDE|W|HEIGHTS?|HIGH|HGT|HT|H|SIZES?|DIMENSIONS?|DIMS?|OPENINGS?|R\.?O\.?|FRAMES?)\b|\d\s*['\"]")
#: a clause that is plainly about something else, by its whole grammar and never by one word of it: "FINISH: VARIES", "SWING TO BE
#: VERIFIED IN FIELD", "VERIFY HANDING IN FIELD", "FIELD PAINTED". "VARIES BY LOCATION" is none: what varies is not said
_PLAINLY_ELSE = [re.compile(p) for p in (
    rf"(?:THE )?(?:DOORS? )?{_ELSE}(?:(?: AND | ?[&/] ?){_ELSE})*(?: ?[:-])?(?: (?:TO BE|SHALL BE|IS|ARE))? ?(?:{_VIF_WORD}|{_VERB} {_VIF_WORD})(?: (?:BY|PER|AT|IN|W/|WITH) (?:THE )?(?:LOCATIONS?|APARTMENTS?|UNITS?|FLOORS?|OWNER|ARCHITECT|PLANS?))?",
    rf"{_VERB} (?:THE )?(?:DOORS? )?{_ELSE}(?:(?: AND | ?[&/] ?){_ELSE})*(?: (?:IN|ON|AT|W/|WITH) (?:THE )?(?:FIELD|SITE|OWNER|ARCHITECT))?",
    r"(?:PAINT|FINISH|PRIME|STAIN)(?:ED)? (?:IN|ON|AT) (?:THE )?(?:FIELD|SITE)",
    r"(?:TO BE )?(?:FIELD|SITE)[ -]?(?:PAINT(?:ED)?|FINISH(?:ED)?|PRIMED?|STAIN(?:ED)?)(?: DOORS?)?(?: (?:TO MATCH|BY) [A-Z]+)?",
    r"(?:W/ ?|WITH )?DOOR CHECKS?(?: AND [A-Z]+)?|(?:W/ ?|WITH )DOOR CHECKS?")]
#: a cell that only says yes to its heading, and one that says no
_TICK = re.compile(r"(?i)^(?:X|Y|YES|\u2713|\u2714|\u221a|\u2022|\u25cf|REQ'?D\.?|REQUIRED)$")
_NO = re.compile(r"(?i)^(?:N|NO|N/?A|NONE|-+|\u2014|\u2013)$")


#: where to look for what stands before it
_AS_THERE = re.compile(r"(?:SEE|REFER TO|AS PER|PER|AS SHOWN ON) (?:FLOOR )?(?:PLANS?|NOTES? \d+)")


def _of_the_door(head: str, text: Any) -> str:
    """The cell's words without what is plainly about something else than a size. "" when nothing is left."""
    s = _flat(text)
    if _ELSE_HEAD.search(head or "") and not _SIZE_WORD.search(s):
        return ""
    left, dropped = [], False
    for part in re.split(r"(?<=[;\n])|(?<=[A-Za-z]{3}\.)\s|(?<=,)\s", s):
        bare = re.sub(r"\s+", " ", _NOTE.sub(f" {_VIF_WORD} ", part.upper())).strip(" ,;.")
        dropped = any(rx.fullmatch(bare) for rx in _PLAINLY_ELSE) or dropped and bool(_AS_THERE.fullmatch(bare))      # "SWING VARIES, SEE PLAN"
        if not dropped:
            left.append(part)
    return " ".join(left).strip()


def _told_cells(row: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The row's cells as they speak: a tick under V.I.F. or FIELD VERIFY says what its heading says, and a "no" there nothing."""
    out = []
    for head, text in row["cells"]:
        if _noted(head) and _NO.match(_flat(text)):
            continue
        if _noted(head) and _TICK.match(_flat(text)):
            out.append((head if _OTHER_PART.search(head) else "REMARKS", _flat(head)))
        else:
            out.append((head, _flat(text)))
    return out


def _heads(row: Dict[str, Any], side: str) -> str:
    return str((row.get("heads") or {}).get(side) or "")


def _column_says(row: Dict[str, Any]) -> bool:
    """The note stands over the whole column of sizes, or of widths: "SIZE (V.I.F.)"."""
    for side, field in (("size", "size_text"), ("width", "width_said")):
        head = re.sub(r"(?i)\(?\b[wh]\w*\.?\s*[x\u00d7]\s*[wh]\w*\.?\)?", " ", _heads(row, side))
        if row.get(field) and not _NO.match(_flat(row[field])) and "w" in sides_of(head):
            return True
    return False


def row_says(row: Dict[str, Any]) -> bool:
    """The schedule's own row says it, at the width."""
    side = _flat(row.get("width_said"))
    cells = [(head, text) for head, text in _told_cells(row) if not _OTHER_PART.search(head or "")] if row.get("cells") else [("", row.get("words"))]
    size = _flat(row.get("size_text"))              # read on its own, by its two sides
    cells = [(head, _flat(text).replace(size, " ") if size else text) for head, text in cells]
    return (cell_says(row.get("size_text"), _heads(row, "size")) or (is_note(side) and sides_of(side) != {"h"}) or _column_says(row)
            or any(words_say(c) or (_REMARKS.search(head or "") and is_note(c) and sides_of(c) != {"h"}) for head, c in cells))


def _noted(text: Any) -> bool:
    return bool(_HINT.search(_flat(text)))


def _is_the_heights(text: Any) -> bool:
    """Every such word of the text is about the height, for certain."""
    parts = [p for p in re.split(r"[.;,()\[\]\n]", _NOTE.sub(f" {_VIF_WORD} ", _flat(text).upper())) if _VIF_WORD in p or _HINT.search(p)]
    return sides_of(text) == {"h"} and (len(parts) < 2 or all(_WHICH_HIGH.search(p) for p in parts))


_WHICH_HIGH = re.compile(r"\b(?:HEIGHTS?|HGTS?|HT|HIGH|H)\b")


#: a part of a door, or a thing at it, whose size or width is not the door's
_PART = re.compile(r"\b(?:FRAMES?|JAMBS?|HEADS?|SILLS?|SADDLES?|THRESHOLDS?|WALLS?|PARTITIONS?|GLASS|GLAZING|GLAZED|LOUVERS?|HARDWARE|UNDER-?CUTS?|THROAT|TRIM|CASING|STOPS?|"
                   r"KICK\s*-?PLATES?|PLATES?|VISION|LITES?|LIGHTS?|SIDE-?LITES?|SIDE-?LIGHTS?|TRANSOMS?|PANELS?|PEEP-?HOLES?|VIEWERS?|GASKETS?|WEATHER-?STRIP(?:PING)?|SWEEPS?|GAPS?|"
                   r"THK\.?|THICK(?:NESS)?|HINGES?|CORES?|A\.?F\.?F|GRILLES?|DUCTS?|LEVERS?|LOCKS?|LOCKSETS?|BOLTS?|PULLS?)\b")
#: a clear or a least opening's figure: the door's own width it is not
_CLEAR_FIGURE = re.compile(rf"\b(?:MIN(?:IMUM)?|CLR|CLEAR)\b[.:]?\s*(?:CLR|CLEAR)?\.?\s*{psa._DIM}|{psa._DIM}\s*(?:MIN(?:IMUM)?\.?\s*)?(?:CLR|CLEAR)\b", re.I)
_WIDE_WORD = re.compile(r"\b(?:WIDTHS?|WIDE|SIZES?|DIMENSIONS?|DIMS?)\b")
#: the words of a remark that say nothing of a size, in the order materials, fire, hardware, how it opens, looks, place, grammar. Any other
#: word may be about the width: the row is then quoted, and its size is not the one to suggest.
_NO_SIZE = set("""HM H M WD WOOD WDN STEEL STL ST MTL METAL HOLLOW SOLID CORE SC HC KALAMEIN ALUM ALUMINUM AL GLASS GL GLZ GLAZED GLAZING TEMP TEMPERED
    INSUL INSULATED INSULATION PANEL PANELS PANELED FLUSH LOUVER LOUVERED LOUVERS GALV GALVANIZED STAINLESS SS MDF VINYL FIBERGLASS PLYWOOD VENEER OAK BIRCH MAPLE PINE LAMINATE WIRE WIRED LOW IRON LAMINATED VISION LITE LITES LIGHT PEEPHOLE PEEP HOLE VIEWER
    FIRE RATED RATING RATE FPSC F P S C SELF CLOSING CLOSER CLOSERS CLOSE HR HRS HOUR HOURS MIN MINS MINUTE MINUTES LABEL LABELED LABELLED UL SMOKE SEAL SEALS TIGHT GASKET GASKETS GASKETED PROOF FIREPROOF
    HARDWARE HDWR HDW HW LOCK LOCKS LOCKSET LATCH LATCHSET DEADBOLT BOLT HINGE HINGES HINGED LEVER HANDLE KNOB PULL PUSH PLATE PLATES KICK KICKPLATE PANIC BAR DEVICE STOP STOPS SADDLE THRESHOLD SWEEP WEATHERSTRIP WEATHERSTRIPPING WEATHERSTRIPPED STRIP STRIPPING
    BUZZER INTERCOM ELECTRIC STRIKE MAGNETIC KEY KEYED CARD READER ACCESS CONTROL ALARM ALARMED ACOUSTIC ACOUSTICAL STC SOUND SPRING HOLD OPEN OPENER OPERATOR AUTOMATIC AUTO MOTORIZED UNDERCUT CUT BALL CATCH TRACK CHAIN
    PAIR PAIRS PR DBL DOUBLE SINGLE LEAF LEAVES SWING SWINGING SWINGS SLIDING SLIDER SLIDE BIFOLD BI FOLD FOLDING BYPASS PASS POCKET ROLL ROLLING UP DOWN COILING OVERHEAD ACTING HAND HANDED LEFT RIGHT LH RH LHR RHR OUT INWARD OUTWARD
    PAINT PAINTED PTD PRIME PRIMED PRIMER FACTORY SHOP FINISH FINISHED FINISHES FIN PREFINISHED STAIN STAINED COLOR COLOUR CLEAR POLY BRUSHED SATIN BRONZE BLACK WHITE GREY GRAY ANODIZED NATURAL MANUFACTURER MFR MFG
    APT APTS APARTMENT APARTMENTS BATH BATHROOM BATHROOMS BATHS BED BEDROOM BEDROOMS BEDS CLOSET CLOSETS CLOS CL CORRIDOR CORRIDORS HALL HALLWAY ENTRANCE ENTRY ENT KITCHEN KITCHENS LAUNDRY LIVING MECHANICAL MECH ROOM ROOMS RM RMS STORAGE STOR TOILET TOILETS UTILITY
    STAIR STAIRS STAIRWELL EGRESS EXIT EXTERIOR EXT INTERIOR INT ELEVATOR ELEV LOBBY VESTIBULE ROOF BULKHEAD CELLAR BASEMENT GARAGE TERRACE BALCONY YARD REFUSE TRASH COMPACTOR BOILER ELECTRICAL METER GAS WATER SPRINKLER PUBLIC PRIVATE OFFICE LOUNGE GYM RECREATION BIKE COMMERCIAL RETAIL COMMUNITY FACILITY SHAFT
    HANDICAP HANDICAPPED ADA ACCESSIBLE ANSI NYC BC CODE COMPLY COMPLIANT COMPLIANCE COMPLIES MEA BSA NFPA LL LAW LOCAL ENERGY SECTION REQUIREMENT REQUIREMENTS
    DOOR DOORS DR DRS WINDOW WINDOWS FRAME FRAMES FRAMED FRAMELESS KD WELDED JAMB JAMBS HEAD SILL TRIM CASING UNIT UNITS TYPE TYPICAL TYP GRADE HEAVY DUTY COMMERCIAL RESIDENTIAL NEW APPROVED EQUAL EQ OR AND THE A AN W WITH WITHOUT NO NONE NOT BY OF TO TOP BOTTOM BOTH SIDE SIDES IN ON AT FOR FROM
    IS ARE BE SHALL PROVIDE PROVIDED INSTALL INSTALLED ALL EACH PER OWNER TENANT INCLUDE INCLUDES INCLUDING NOTE NOTES HAVE HAS N/A NA""".split())
_REST_OF_IT = re.compile(r"[A-Z]+(?:/[A-Z](?![A-Z]))?")


def _may_be_the_size(text: str, remarks: bool) -> str:
    """"size": the words may hold the door's own width: a word of width or size, or a length a door can have, not said to be the height's,
    a clear opening's or another part's. "word": a remark holds a word that is not known to be about something else. "": neither."""
    out = ""
    for part in re.split(r"[;,\n]|(?<=[A-Z]{3}\.)\s", _flat(text).upper()):
        if _WHICH_HIGH.search(part) and not _WIDE_WORD.search(part):
            continue
        lengths = [psa.inches(m.group(0)) for m in _DIM.finditer(_CLEAR_FIGURE.sub(" ", part))]
        sized = _WIDE_WORD.search(part) or any(v and WIDTHS_IN[0] <= v <= WIDTHS_IN[1] for v in lengths) or re.search(r"\(E\)", part)
        if sized and not _PART.search(part):
            return "size"
        words = {t for t in _REST_OF_IT.findall(re.sub(r"[A-Z]*\d[A-Z\d]*|\bW/|\b[A-Z]-(?=\d)", " ", _PART.sub(" ", _DIM.sub(" ", part)).replace(".", ""))) if len(t) > 1 or len(part.strip()) == 1}
        if remarks and words - _NO_SIZE:
            out = "word"
    return out


def note_not_placed(row: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """{"text", "column"} of words in the row, as printed, that may be about the width and are not for certain about it (row_says) nor about
    the height or another part: a word of the verify, varies, field or existing kind, a width or a size, or a remark with a word that is not
    known to say nothing of a size (`weak`: quoted, and no more). It may be the width's, so the row's own size is not the one to suggest."""
    if row_says(row):
        return None

    def quote(text: Any) -> str:
        s = _flat(text)
        if len(s) <= 70:
            return s
        parts = [p.strip() for p in re.split(r"(?<=[;\n])|(?<=[A-Za-z]{3}\.)\s|(?<=,)\s", s) if _noted(p)]
        return (parts or [s])[0].strip(" ,;")[:120].strip()
    size, width = _flat(row.get("size_text")), _flat(row.get("width_said"))
    high = _is_the_heights(size)
    if size and (_noted(size) or _SIZE_HINT.search(size)) and not _is_the_heights(size):
        parts = _cell_sides(size, _heads(row, "size"))
        high = len(parts) == 2 and not _noted(parts[0]) and not _SIZE_HINT.search(parts[0]) and \
            (_NOTE.match(parts[1]) or re.match(r"\(\s*" + _NOTE.pattern[4:], parts[1], re.I))     # X V.I.F.; a note after a whole size may be about both
        if not high:
            return {"text": quote(size), "column": ""}
    if width and (_noted(width) or _SIZE_HINT.search(width)) and not _is_the_heights(width):
        return {"text": quote(width), "column": ""}
    for side in ("size", "width"):
        head = _heads(row, side)
        if head and _noted(head) and not _is_the_heights(head) and not _TICK.match(width) and not _NO.match(width):
            return {"text": quote(head), "column": ""}
    if not high and _beside_the_size(size):
        return {"text": quote(size), "column": ""}
    own = {size, width, _flat(row.get("height_said"))}
    weak = None
    cells = _told_cells(row) if row.get("cells") else [("", _flat(row.get("words")).replace(size, " ") if size else row.get("words") or "")]
    for head, text in cells:
        s = _of_the_door(head, text)
        if not s or s in own or _is_the_heights(s):
            continue
        note = {"text": quote(s), "column": "" if not head or _REMARKS.search(head) or _flat(head) == s else _flat(head)}
        if _noted(s) or _BY_PLAN.search(s) or _SIZE_HINT.search(s) and not re.search(r"[A-Za-z]", s):
            return note
        kind = _may_be_the_size(s, bool(_REMARKS.search(head))) if head and not _OTHER_PART.search(head) and not _ELSE_HEAD.search(head) else ""
        if kind == "size":
            return note
        if kind:
            weak = weak or dict(note, weak=True)
    if not row.get("width_in") and stated_width(row) and (odd := _beside_the_width(row)):
        return {"text": quote(size or odd), "column": ""}
    return weak


def _beside_the_size(size: str) -> bool:
    """A size cell holds a word beside its two sides that is not known to say nothing: 2'-10" x 8'-0" (EXIST)."""
    left = _SIDE_LETTER.sub(" ", _MM.sub(" ", _DIM.sub(" ", psa.typed(size))))
    words = set(re.findall(r"[A-Z]+", _X.sub(" ", left).upper().replace(".", "")))
    return bool(words - _NO_SIZE - {"X", "MM", "NOM", "NOMINAL", "EA", "THK", "THICK", "BY"})


#: words beside the one width of a size cell that change nothing about it
_SAYS_NOTHING = re.compile(r"(?i)\b(?:TYP(?:ICAL)?|NOM(?:INAL)?|W|WIDE|WIDTH|DOORS?|LEAF)\b\.?")
#: words that make the one figure one leaf of more
_OF_MORE = re.compile(r"(?i)\(\s*[2-9]\s*\)|\b(?:PR|PAIR|PAIRS|DBL|DOUBLE|EA|EACH|LEAVES|[2-9]\s*[@x\u00d7])(?![a-z])|[-+/]\s*$|^\s*[<>]")


def _beside_the_width(row: Dict[str, Any]) -> str:
    """What a size cell prints beside its one width that is not known to say nothing: (EXIST.), U.O.N., (1). The width stands, and
    the words are quoted."""
    for text in _width_texts(row):
        left = _SAYS_NOTHING.sub(" ", _NOTE.sub(" ", _DIM.sub(" ", _GIVE.sub(" ", text))))
        if re.search(r"[A-Za-z0-9]", left):
            return text
    return ""


def _width_texts(row: Dict[str, Any]) -> List[str]:
    return [t for t in ((_cell_sides(row.get("size_text"), _heads(row, "size")) or [""])[0], _flat(row.get("width_said"))) if t]


#: how much a size may be off is no size: 2'-10" +/- 1"
_GIVE = re.compile(rf"(?<=[\d'\"])\s*(?:\+\s*/\s*-|\u00b1)\s*(?:{psa._DIM})?|\+\s*/\s*-|\u00b1")


def _bare(text: Any) -> str:
    """A cell without its note, and without the brackets the note stood in."""
    return re.sub(r"\(\s*\)", " ", _GIVE.sub(" ", _NOTE.sub(" ", _flat(text)))).strip(" ,;")


def stated_width(row: Dict[str, Any]) -> Optional[float]:
    """The row's width. A cell that prints ONE width with the note ("2'-10\" V.I.F. X 8'-0\"") states that width; one that
    prints two (2'-6" TO 2'-10") states none. Other words beside the one width ("(EXIST.)", "U.O.N.") do not take it away; they are
    quoted (note_not_placed)."""
    if row.get("width_in"):
        return float(row["width_in"])
    for side, field in (("size", "size_text"), ("width", "width_said")):
        cell, head = _flat(row.get(field)), _heads(row, side)
        if not _NOTE.search(cell):
            continue
        said = _bare(cell)                          # as the schedule reader reads it without the note: 865 under (mm), 3068
        w = psa.size_of(psa.spoken(said, head), head)[0] if side == "size" else psa.length(said, head)
        if w:
            return w
    for text in _width_texts(row):
        if row.get("two") and not _NOTE.search(text):
            continue                                # two rows of one table disagree: neither is its width
        bare = _GIVE.sub(" ", text)
        got = {psa.inches(m.group(0)) for m in _DIM.finditer(bare)} - {None}
        if len(got) == 1 and not _OF_MORE.search(_DIM.sub(" ", bare)) and WIDTHS_IN[0] <= min(got) <= WIDTHS_IN[1]:
            return got.pop()
    return None


def _no_one_width(row: Dict[str, Any]) -> Optional[str]:
    """The width's words where they hold a figure and no one size: 2'-6" TO 2'-10"."""
    if stated_width(row):
        return None
    return next((s for t in _width_texts(row) if re.search(r"\d", s := _bare(t))), None)


def is_metric(row: Dict[str, Any]) -> bool:
    return bool(_metric(row))


def _metric(row: Dict[str, Any]) -> Optional[str]:
    """The width's figure where the sheet prints it in millimetres."""
    w = stated_width(row)
    for text in _width_texts(row) if w else ():
        m = re.match(r"^(\d+(?:\.\d+)?)(?:\s*mm)?\b", _bare(text), re.I)
        if m and abs(float(m.group(1)) / 25.4 - w) < 0.02:
            return m.group(1)
    return None


def stated_words(row: Dict[str, Any]) -> str:
    """The row's width as the sheet prints it: 3'-2", 38", or 965 mm (about 3'-2")."""
    w = stated_width(row)
    if not w:
        return ""
    mm = _metric(row)
    if mm:
        return f"{mm} mm (about {feet(round(2 * w) / 2)})"
    plain = any(psa.inches(t) == w and "'" not in t for t in (_bare(x) for x in _width_texts(row)))
    return _inch(w) if plain or row.get("in_inches") else feet(w)


# ── the schedule sheet: where a type's row is, and what stands over its drawing ───────────────────────────────────

def _mid(b: Sequence[Any]) -> Tuple[float, float]:
    return (b[1] + b[3]) / 2, (b[2] + b[4]) / 2


def _runs(words: Sequence[Word], gap: float = 2.2) -> List[Dict[str, Any]]:
    """The level words of a sheet as runs: words on one line with no gap wider than `gap` letter heights."""
    out: List[Dict[str, Any]] = []
    level = sorted((w for w in words if w[5] == "ltr" and str(w[0]).strip()), key=lambda w: (_mid(w)[1], w[1]))
    lines: List[List[Word]] = []
    for w in level:
        h = max(w[4] - w[2], 1e-6)
        for ln in reversed(lines[-6:]):
            if abs(_mid(ln[0])[1] - _mid(w)[1]) <= 0.45 * h:
                ln.append(w)
                break
        else:
            lines.append([w])
    for ln in lines:
        ln.sort(key=lambda w: w[1])
        cur = [ln[0]]
        for w in ln[1:] + [None]:
            if w is not None and w[1] - cur[-1][3] <= gap * max(w[4] - w[2], 1e-6):
                cur.append(w)
                continue
            out.append({"words": cur, "text": " ".join(str(c[0]) for c in cur), "box": _union([c[1:5] for c in cur])})
            cur = [w]
    return out


def _union(boxes: Sequence[Sequence[float]]) -> List[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _centre(b: Sequence[float]) -> Tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _aligned(items: Sequence[Tuple[str, List[float]]], axis: int, tol: float) -> List[List[Tuple[str, List[float]]]]:
    """The marks standing in one line across (axis 1) or down (axis 0) the sheet."""
    out: List[List[Tuple[str, List[float]]]] = []
    for it in sorted(items, key=lambda t: _centre(t[1])[axis]):
        if out and abs(_centre(out[-1][-1][1])[axis] - _centre(it[1])[axis]) <= tol:
            out[-1].append(it)
        else:
            out.append([it])
    return out


def _span_box(run: Dict[str, Any], a: int, b: int) -> List[float]:
    """The box of the words of a run that hold characters a..b of its text."""
    at, got = 0, []
    for w in run["words"]:
        n = len(str(w[0]))
        if at < b and at + n > a:
            got.append(w[1:5])
        at += n + 1
    return _union(got) if got else list(run["box"])


def _sizes_in(run: Dict[str, Any]) -> List[Tuple[Optional[float], Optional[float], List[float], str]]:
    """(width, height, box, text) of every size, and every lone length, a run prints."""
    text, out = run["text"], []
    pat = re.compile(rf"(?P<w>{psa._DIM})(?:\s*[xX\u00d7]\s*(?P<h>{psa._DIM}))?")
    for m in pat.finditer(text):
        w = psa.inches(_flat(m.group("w")))
        h = psa.inches(_flat(m.group("h"))) if m.group("h") else None
        if w:
            out.append((w, h, _span_box(run, m.start(), m.end()), _flat(m.group("w"))))
    return out


def schedule_places(words: Sequence[Word], rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{mark: {"mark_box", "box" (the printed size), "text" (its width as printed)}} for the rows of one sheet. The marks
    stand in a column (sizes to their right) or across the top (sizes under them); the size taken is the one of the
    row's own width and height nearest the mark, and nearer it than any other mark of the sheet."""
    wanted = {str(r["mark"]) for r in rows}
    marks = [(str(w[0]).strip().upper(), list(w[1:5])) for w in words
             if w[5] == "ltr" and str(w[0]).strip().upper() in wanted]
    if not marks:
        return {}
    tall = sorted(b[3] - b[1] for _m, b in marks)[len(marks) // 2]
    down, across = _aligned(marks, 0, 1.2 * tall), _aligned(marks, 1, 0.6 * tall)

    def best(groups):
        return max((len({m for m, _b in g}) for g in groups), default=0)
    is_down = best(down) >= best(across) and best(down) > 1 or best(across) <= 1
    groups = sorted(down if is_down else across, key=lambda g: -len({m for m, _b in g}))
    sizes = [s for run in _runs(words, gap=1.2) for s in _sizes_in(run)]
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        mark, width, tall_first = str(r["mark"]), stated_width(r), bool(_HEIGHT_FIRST.search(_heads(r, "size")))
        for g in groups:
            here = [b for m, b in g if m == mark]
            if not here:
                continue
            b = here[0]
            x, y = _centre(b)
            others = [_centre(o) for m, o in g if m != mark]
            near = []
            for w, h, box, text in sizes:
                w, h = (h, w) if tall_first and h else (w, h)
                if width is None or abs(w - width) > 0.01 or (h and r.get("height_in") and abs(h - r["height_in"]) > 0.01):
                    continue
                sx, sy = _centre(box)
                if is_down:
                    ok = abs(sy - y) <= 1.6 * tall and box[0] > b[0] and all(abs(sy - oy) >= abs(sy - y) for _ox, oy in others)
                else:
                    ok = sy > y and all(abs(sx - ox) >= abs(sx - x) for ox, _oy in others) \
                         and not any(y + tall < oy < sy and abs(ox - x) < 3 * tall for ox, oy in (_centre(o) for m, o in marks if m != mark))
                if ok:
                    near.append((0 if h else 1, math.dist((x, y), (sx, sy)), box, text))
            if near:
                _w, _d, box, text = min(near)
                out[mark] = {"mark_box": [round(v, 1) for v in b], "box": [round(v, 1) for v in box], "text": text}
                break
            out.setdefault(mark, {"mark_box": [round(v, 1) for v in b], "box": None, "text": None})
    return out


#: a lone length over this (inches) is no door's width, when the type's own is not known
WIDEST_IN = 72.0


def drawn_notes(words: Sequence[Word], lines: Sequence[Sequence[float]], marks: Sequence[str],
                sizes: Optional[Dict[str, Tuple[Optional[float], Optional[float]]]] = None) -> Dict[str, List[float]]:
    """{mark: the note's box} for every note printed level where a type's WIDTH is dimensioned, in the column of its mark.
    A height is dimensioned sideways, or beside the drawing, and its words may stand level too; so the note counts only
    level with another type's OWN width (`sizes`: {mark: (its row's width, height)}), or where a dimension line runs on from
    it; never when it stands beside or inside the drawing, between the ends of its long upright lines, and never when the
    type's own width is printed at another height of its drawing."""
    wanted = set(marks)
    found = [(str(w[0]).strip().upper(), list(w[1:5])) for w in words
             if w[5] == "ltr" and str(w[0]).strip().upper() in wanted]
    if not found:
        return {}
    runs = _runs(words, gap=1.0)
    notes = [r for r in runs if is_note(r["text"]) and sides_of(r["text"]) != {"h"}]
    if not notes:
        return {}
    tall = sorted(b[3] - b[1] for _m, b in found)[len(found) // 2]
    rows = _aligned(found, 1, 0.8 * tall)
    level = [ln for ln in lines if abs(ln[1] - ln[3]) <= 0.5]
    upright = [(ln[0], min(ln[1], ln[3]), max(ln[1], ln[3])) for ln in lines if abs(ln[0] - ln[2]) <= 0.5]
    out: Dict[str, List[float]] = {}
    lone = [(r["box"], v) for r in runs if (v := psa.inches(_flat(r["text"])))]

    def own_width(mark: str, v: float) -> bool:
        w, h = (sizes or {}).get(mark) or (None, None)
        return abs(v - w) <= 0.01 if w else v <= WIDEST_IN and v != h
    for note in notes:
        nx, ny = _centre(note["box"])
        nh = note["box"][3] - note["box"][1]
        line = min(rows, key=lambda g: abs(_centre(g[0][1])[1] - ny))
        my = _centre(line[0][1])[1]
        xs = sorted((_centre(b)[0], m) for m, b in line)
        if len(xs) == 1:
            half, mine = 25.0 * nh, xs[0]
        else:
            mine = min(xs, key=lambda t: abs(t[0] - nx))
            half = min(b[0] - a[0] for a, b in zip(xs, xs[1:]) if b[0] > a[0]) / 2 if len({x for x, _m in xs}) > 1 else 25.0 * nh
        if abs(mine[0] - nx) > half or len({m for x, m in xs if abs(x - mine[0]) < 1}) > 1:
            continue
        beside = {round(x) for x, a, b in upright if b - a >= 6 * nh and a + nh < ny < b - nh and not a <= my <= b
                  and abs(x - mine[0]) < 0.95 * half}
        if len(beside) > 1:
            continue
        w = ((sizes or {}).get(mine[1]) or (None,))[0]
        if w and any(abs(v - w) <= 0.01 and abs(_centre(b)[0] - mine[0]) <= half and (_centre(b)[1] - my) * (ny - my) > 0
                     and abs(_centre(b)[1] - ny) > 2.5 * nh and min(rows, key=lambda g: abs(_centre(g[0][1])[1] - _centre(b)[1])) is line
                     for b, v in lone):
            continue
        peers = any(abs(_centre(b)[1] - ny) <= 1.6 * nh and abs(_centre(b)[0] - mine[0]) > half
                    and any(abs(_centre(b)[0] - x) <= half and own_width(m, v) for x, m in xs if m != mine[1]) for b, v in lone)
        if peers or _on_dimension_line(note["box"], level, mine[0] - half, mine[0] + half):
            out.setdefault(mine[1], [round(v, 1) for v in note["box"]])
    return out


def _on_dimension_line(box: Sequence[float], lines: Sequence[Sequence[float]], lo: float, hi: float) -> bool:
    """A level line runs on from the note's side, or just over or under it: the dimension line it is written on. A line
    from one side of the column to the other is the table's own."""
    h, w = box[3] - box[1], box[2] - box[0]
    for x0, y0, x1, y1 in lines:
        a, b = min(x0, x1), max(x0, x1)
        if abs(y0 - y1) > 0.5 or b - a < 0.4 * w or (a <= lo + 2 and b >= hi - 2) or a < lo - 2 or b > hi + 2:
            continue
        if not box[1] - 1.2 * h <= y0 <= box[3] + 1.2 * h:
            continue
        beside = (0 <= box[0] - b <= 2 * h or 0 <= a - box[2] <= 2 * h) and box[1] - h <= y0 <= box[3] + h
        across = a <= box[0] + 1 and b >= box[2] - 1
        if beside or across:
            return True
    return False


def _straight_lines(page: Any) -> List[Tuple[float, float, float, float]]:
    from lib import plan_door_leaves as dl
    return [(a[0], a[1], b[0], b[1]) for a, b in dl._segments(page.drawings) if abs(a[1] - b[1]) <= 0.5 or abs(a[0] - b[0]) <= 0.5]


def schedule_rows(schedules: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """EVERY row of a door or a window in every schedule that can be read, none dropped: a mark two schedules list has the row
    of each, one listed again on a later sheet of one schedule keeps the later row (`again`), and a schedule drawn as
    elevations gives a row for each panel whose size was read."""
    from lib import plan_openings as popen
    from lib.plan_plan_tags import schedule_proven
    fams = popen.families(schedules or [])              # whose width a mark has is decided there, once
    out: List[Dict[str, Any]] = []

    def rows_of(s: Dict[str, Any]):
        name = str(s.get("name") or "").strip().upper()
        if popen.schedule_kind(name) and not psa.is_hardware(name) and schedule_proven(s.get("tier")):
            for e in psa.read_entries(name, s.get("columns") or [], s.get("rows") or [])["entries"]:
                if e["kind"] in ("door", "window"):
                    yield name, e
    for s in psa.expand_schedules(schedules or []):
        for name, e in rows_of(s):
            f = fams.get(name) or {}
            two = e["mark"] in (f.get("two_rows") or {})
            width = (f.get("widths") or {}).get(e["mark"]) if e["kind"] == "door" else None if two else e["width_in"]
            out.append(dict(e, width_in=width, height_in=None if two else e["height_in"], family=name,
                            sheet=s.get("sheet_number"), two=two))
        name = str(s.get("name") or "").strip().upper()
        if s.get("sizes") and s.get("form") and popen.schedule_kind(name) in ("door", "window") and schedule_proven(s.get("tier")):
            tags = set((fams.get(name) or {}).get("tags") or [])
            for mark, (w, h) in sorted(s["sizes"].items()):
                if mark in tags:
                    out.append({"mark": mark, "kind": popen.schedule_kind(name), "width_in": float(w), "height_in": float(h), "size_text": "",
                                "width_said": "", "height_said": "", "type": None, "qty": "", "pair": False, "words": "", "said": "",
                                "in_inches": True, "panel": True, "family": name, "sheet": s.get("sheet_number"), "two": False,
                                "sheets": list(s.get("read_from") or [s.get("sheet_number")])})
    first = {(r["family"], r["mark"]): r for r in out}
    if len(schedules or []) > 1:
        for s in schedules:
            for x in psa.expand_schedules([s]):
                for name, e in rows_of(x):
                    base = first.get((name, e["mark"]))
                    if base is not None and not base.get("panel"):
                        out.append(dict(e, width_in=e["width_in"] if base["two"] else base["width_in"], family=name,
                                        sheet=s.get("sheet_number"), two=base["two"], again=True))
    return out


#: a size printed under one of these is the hole in the wall, not the door
_NOT_THE_DOOR = re.compile(r"(?i)\b(?:ROUGH|MASONRY|FRAME|R\.?O\.?)(?![A-Za-z])")


def _size_is_the_hole(box: Sequence[float], runs: Sequence[Dict[str, Any]]) -> bool:
    h = box[3] - box[1]
    return any(_NOT_THE_DOOR.search(r["text"]) and r["box"][0] <= box[2] and r["box"][2] >= box[0]
               and -h <= box[1] - r["box"][1] <= 3 * h for r in runs)


def read_schedules(rows: Sequence[Dict[str, Any]], pages: Sequence[Dict[str, Any]],
                   open_page: Callable[[Dict[str, Any]], Any]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """{(family, mark): {"vif", "note", "remark", "place", "row", "could"}} for every row: does a note let its width go door by
    door, or is there one that cannot be placed (`note`), or one about its height (`remark`), where is its row, and the widths its rows give it (`could`: more than one when two tables under one heading
    differ). A sheet that cannot be opened leaves the row's own words."""
    from lib import plan_tag_symbols as pts
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    by_sheet: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        key = (str(r.get("family")), str(r["mark"]))
        r = dict(r, noted=row_says(r))
        said = _NOTE.search(_flat(r.get("words")))
        fact = out.setdefault(key, {"vif": False, "remark": None, "note": None, "place": None, "row": r, "all": []})
        fact["all"].append(r)
        fact["vif"] = fact["vif"] or r["noted"]
        here = note_not_placed(r)
        if here and (not fact["note"] or fact["note"].get("weak") and not here.get("weak")):
            fact["note"] = here
        fact["remark"] = fact["remark"] or (_flat(said.group(0)) if said else None)
        for sheet in r.get("sheets") or [r.get("sheet")]:
            by_sheet[str(sheet or "")].append(r)
    page_of = {str(p.get("sheet_number") or ""): p for p in reversed(list(pages or []))}
    for sheet, here in by_sheet.items():
        if not sheet or sheet not in page_of:
            continue
        try:
            page = open_page(page_of[sheet])
            words = pts.word_frame(page)[0]
            if not words:
                continue
            runs = _runs(words, gap=1.0)
            places = schedule_places(words, here)
            sizes = {str(r["mark"]): (stated_width(r), r.get("height_in")) for r in here}
            drawn = (drawn_notes(words, _straight_lines(page), list(sizes), sizes) if any(is_note(r["text"]) for r in runs) else {})
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("sizes on the schedule sheet %s not located: %r", sheet, e)
            continue
        for r in here:
            fact = out[(str(r.get("family")), str(r["mark"]))]
            place = places.get(str(r["mark"]))
            if place and r.get("panel") and place["box"] and _size_is_the_hole(place["box"], runs):
                fact["row"] = dict(r, width_in=None)
                fact["all"] = [fact["row"]]
            if place and not (fact["place"] or {}).get("box"):
                fact["place"] = dict(place, sheet=sheet)
            if str(r["mark"]) in drawn:
                fact["vif"] = True
                for x in fact["all"]:
                    x["noted"] = x["noted"] or sheet in [str(v) for v in x.get("sheets") or [x.get("sheet")]]
    for fact in out.values():
        again = [r for r in fact["all"] if r.get("again")]
        those = again if fact["row"].get("two") and len(again) > 1 else fact["all"][:1]
        fact["could"] = sorted({stated_width(r) for r in those}, key=lambda w: w or 0)
        if fact["vif"]:
            fact["note"] = None
        if fact["vif"] or fact["note"]:
            fact["remark"] = None
    return out


# ── the plans: what is printed at each door of a type ──────────────────────

_ROOM = re.compile(r"^(?:BATH(?:ROOM)?|BED(?:ROOM)?|MASTER|KITCHEN|LIVING|DINING|FOYER|LOBBY|CORRIDOR|HALL(?:WAY)?|STAIRS?|"
                   r"STORAGE|LAUNDRY|CLOSET|MECH(?:ANICAL)?|ELECTRIC(?:AL)?|BOILER|TRASH|REFUSE|COMPACTOR|OFFICE|GYM|TERRACE|"
                   r"BALCONY|VESTIBULE|PANTRY|W/D|HWH|TOILET|UTILITY|METER|PARKING|GARAGE|ROOF|BULKHEAD|ELEVATOR|LOUNGE|"
                   r"RECREATION|BIKE|BICYCLE|MAIL|PACKAGE|RETAIL|COMMERCIAL|COMMUNITY)$", re.I)
#: a room's name is near a door within this distance of it (inches)
ROOM_REACH_IN = 120.0


def _near_room(box: Sequence[float], words: Sequence[Word], ppi: float) -> str:
    c = _centre(box)
    near = [(math.dist(c, _mid(w)), str(w[0]).strip().upper()) for w in words if _ROOM.match(str(w[0]).strip(" ().,:"))]
    near = [n for n in near if n[0] <= ROOM_REACH_IN * ppi]
    return min(near)[1].strip(" ().,:") if near else ""


def _label_box(o: Dict[str, Any], width: float, words: Sequence[Word]) -> Optional[Tuple[List[float], str]]:
    """The printed width at the door, (box, text): the nearest text of that figure."""
    c = o["centre"]
    got = [(math.dist(c, _mid(w)), [w[1], w[2], w[3], w[4]], _flat(w[0])) for w in words
           if (v := psa.inches(re.sub(r"^\(\d\)\s*", "", _flat(w[0])))) and abs(v - width) < 0.01]
    return min(got)[1:] if got else None


def _crowd(box: Sequence[float], words: Sequence[Word]) -> int:
    """How many words stand round a place: the fewer, the clearer its picture."""
    half = max(60.0, box[2] - box[0], box[3] - box[1])
    x, y = _centre(box)
    return sum(1 for w in words if abs(_mid(w)[0] - x) <= half and abs(_mid(w)[1] - y) <= 0.6 * half)


def _levels(page: Dict[str, Any]) -> List[str]:
    """The floors one plan is drawn for. A sheet with a drawing for each floor is read drawing by drawing: one floor each."""
    from lib.plan_glyph_pass import _own_levels
    if page.get("viewport_bbox"):
        level = (page.get("sheet_reading") or {}).get("level")
        return [str(level)] if level else []
    return [str(x) for x in page.get("typical_levels") or _own_levels(page)]


def _sheet_label(page: Dict[str, Any]) -> str:
    """The sheet as lib.plan_disagree names it on its size labels."""
    from lib.plan_disagree import _label
    return str(_label(dict(page, sheet_number=re.sub(r"\s*\[level .*\]$", "", str(page.get("sheet_number") or "")))))


def plan_floors(floors: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    """{sheet: how many floors one door or window of it stands for} of the floor plans the count reads (run_pass keeps it for
    stamp). A sheet that is not here is not counted from: an elevation, an enlarged plan."""
    out: Dict[str, int] = {}
    for f in floors:
        p = f["arch_p"]
        out[_sheet_label(p)] = max(1, len(_levels(p)))
    return out


def _figure(own: Dict[str, Any]) -> Optional[str]:
    """A printed width as the plan prints it, where that is not plain inches: 3'-0", 762 mm (about 2'-6"); for a pair's whole
    opening (6'-0", 72") always."""
    v, text = own["v"], own["text"]
    if "MM" in text or own.get("form") == "mm":
        return f"{round(v * 25.4)} mm (about {feet(round(2 * v) / 2)})"
    if "'" in text or re.search(r"\d-\d", re.sub(r"^\(?\s*2\s*\)?\s*-", "", text)):
        return feet(v)
    return _inch(v) if own["whole"] else None


def _as_text(text: str) -> str:
    """A width's own words for a sentence: 36" x 96", PR 3'-0", 762 mm."""
    return re.sub(r"\s*MM\b", " mm", re.sub(r"(?<=[\d\"' ])X(?=[\d ])", "x", re.sub(r"(?<=\d) (?=[\"'])", "", text)))


def page_facts(page: Any, sheet: str, levels: Sequence[str], rows: Sequence[Dict[str, Any]], declared: Sequence[str],
               tags_of: Callable[[Any], Any]) -> List[Dict[str, Any]]:
    """Every drawn door of the page that a mark of `rows` names, with the ledger of the widths printed round it
    (lib.plan_printed_widths): `own` its width, and `spare` the others, each with why it is not used."""
    from lib import plan_door_leaves as dl
    from lib import plan_plan_tags as ppt
    from lib import plan_printed_widths as pw
    from lib import plan_size_gate as gate
    from lib import plan_tag_symbols as pts
    from lib.plan_legend_samples import without_samples
    marks = {str(r["mark"]) for r in rows}
    page = without_samples(page)                    # the page the doors were counted on: no door a legend draws to explain itself
    found = getattr(page, "size_doors", None)
    if found is None:                               # a plan with tag layers: its doors were not read by the count
        tags = [t for t in tags_of(page)[0] if t.get("layer_kind") != "window"]
        if not any(t["text"] in marks for t in tags):
            return []
        found = ppt.drawn_doors(page, tags, declared)[0]
    found = [o for o in found or [] if not o.get("removal")]        # a door on a layer of work to be removed is not ordered
    # A MARK AT WHICH NO DOOR COULD BE READ (a pocket door, a cased opening, a mark in an outline that is not proven a door's) is in no
    # number (lib.plan_door_ledger). The width printed at it is named, and is never the size of a door that is counted
    stands = {t["text"] for o in found for t in o.get("tags") or []}
    loose_tags = [t for t in getattr(page, "size_loose", None) or [] if t["text"] in marks]
    loose_tags += [t for t in tags_of(page)[0] if t["text"] in marks - stands and re.search(r"[A-Za-z]", str(t["text"])) and t.get("layer_kind") != "window"
                   and all(math.dist((t["x"], t["y"]), (x["x"], x["y"])) > 12 for x in loose_tags)]
    found += [
        {"leaves": [], "n": 1, "centre": (t["x"], t["y"]), "box": (t["x"] - 12, t["y"] - 12, t["x"] + 12, t["y"] + 12), "drawn_in": None, "width_in": None,
         "why": None, "sliding": False, "tags": [t], "uncounted": True} for t in loose_tags]
    if not any(t["text"] in marks for o in found for t in o.get("tags") or []):
        return []
    words = pts.word_frame(page)[0] or []
    ppi = dl.page_scale(page, words) or 1.0
    words = pw.spelled_raised(words, page, [o["centre"] for o in found if o.get("centre")], gate.FAR_IN * ppi)
    found = gate.place_marks(found, getattr(page, "drawings", None), ppi, [_mid(w) for w in words])
    proven = ppt.printed_widths(found)
    held = [(t["x"], t["y"], t["text"]) for o in found for t in o.get("tags") or []]
    # (the door's own mark once more, in the line right under its tag: D-3 - 30")
    loose = [_mid(w) for w in words if str(w[0]).strip().upper() in marks and re.search(r"[A-Za-z]", str(w[0]))
             and all(math.dist(_mid(w), h[:2]) > (ONCE_MORE_PT if h[2] == str(w[0]).strip().upper() else 12) for h in held)]
    books = pw.ledger(found, words, getattr(page, "drawings", None), ppi, any(is_metric(r) for r in rows), marks, loose)
    for o, book in zip(found, books):               # a door that a mark standing off it may name: its size is to be confirmed for that mark
        own = book["own"]
        if own and o.get("far") and own["text"]:
            at = [(math.dist(o["centre"], x["centre"]), n) for n, x in enumerate(found) if x.get("leaves") == [] and x.get("tags") and not x.get("gap") and x["tags"][0]["text"] == (o["far"] if isinstance(o["far"], str) else o.get("may_be"))]
            if at and not books[min(at)[1]]["own"]:
                books[min(at)[1]]["spare"].append({k: own[k] for k in ("text", "width_in", "leaves", "v", "said", "box")} | {"why": "apart"})
    for o, book in zip(found, books):               # and one that is printed at the other leaf of its opening is named at the mark
        own = books[o["other"]]["own"] if o.get("other") is not None else None
        if own and own["text"]:
            book["spare"] = [x for x in book["spare"] if x["box"] != own["box"]] + [{k: own[k] for k in ("text", "width_in", "leaves", "v", "said", "box")} | {"why": "leaf"}]
    out = []
    every = [_label_at(t, words) for o in found for t in o.get("tags") or []] + [[p[0] - 6, p[1] - 6, p[0] + 6, p[1] + 6] for p in loose]
    for o, book in zip(found, books):
        t = next((t for t in o.get("tags") or [] if t["text"] in marks), None)
        if t is None:
            continue
        book["spare"] = [dict(x, at_tag=True) if x["why"] == "either" and _is_of_the_tag(x, _label_at(t, words), every) else x for x in book["spare"]]
        uneven = [o["drawn_in"], found[o["other"]]["drawn_in"]] if o.get("other") is not None else None
        own, label = book["own"], None
        if own and o.get("uncounted"):
            label = own["box"]
            if own["text"]:
                book["spare"] = [x for x in book["spare"] if x["box"] != own["box"]] + [
                    {k: own[k] for k in ("text", "width_in", "leaves", "v", "said", "box")} | {"why": "foreign" if own.get("foreign") else "no door", "with": own.get("foreign") or ""}]
            own = None
        if own and o.get("leaves") == []:                 # no leaf is there to agree or to disagree with
            own = dict(own, fits=True)
        if own:
            label = own["box"] or (_label_box(o, own["width_in"], words) or (None,))[0]
        drawn = None
        if (own is None or not own["fits"]) and o.get("drawn_in") and not uneven:
            est = ppt._from_drawing(o, proven) if len(proven) >= ppt.PROOF_DOORS else None
            drawn = {"in": float(est if est else o["drawn_in"]), "proven": bool(est)}
        n = int(o.get("n") or 1)
        out.append({"mark": t["text"], "sheet": sheet, "levels": list(levels), "leaves": n, "drawn_leaves": n, **({"uncounted": True} if o.get("uncounted") else {}),
                    "each": n == 2 and sum(x["text"] == t["text"] for x in o["tags"]) == 2, "uneven": uneven,
                    "pair_said": bool(own and (own["said"] and not own.get("twin") or own["whole"])),
                    "unpaired": n == 2 and not (own and (own["said"] and not own.get("twin") or own["whole"] and own.get("dim"))) and not dl.one_opening(o),
                    "width_in": None, "text": None, "own": own, "spare": book["spare"], "drawn_in": o.get("drawn_in"), "measures": gate.measures(o, found),
                    "no_opening": bool(own and o.get("width_in") is None and "no wall opening" in str(o.get("why") or "")),
                    "box": [round(v, 1) for v in o["box"]], "label": [round(v, 1) for v in label] if label else None, "tag": _label_at(t, words),
                    "near": _near_room(o["box"], words, ppi), "drawn": drawn, "crowd": _crowd(o["box"], words)})
    return out


#: a whole size, width and height
_WHOLE_SIZE = re.compile(r"\d[\s\"'\u201d\u2019]*X\s*\d", re.I)


def _is_of_the_tag(x: Dict[str, Any], tag: Sequence[float], every: Sequence[Sequence[float]]) -> bool:
    """A whole size (36" x 84") written as one with a door's mark, no farther from it than a line and a half of its own height (the mark's
    outline stands between), and clearly farther from every other mark: it is the size of the door of that mark, whatever other door
    swings near."""
    b = x.get("box")
    if not b or x.get("v") is None or not _WHOLE_SIZE.search(str(x.get("text") or "")):
        return False
    high = min(b[2] - b[0], b[3] - b[1])
    gap = lambda t: math.hypot(max(t[0] - b[2], b[0] - t[2], 0.0), max(t[1] - b[3], b[1] - t[3], 0.0))    # noqa: E731
    mine = gap(tag)
    return mine <= 1.5 * high and all(gap(t) >= mine + high for t in every if math.dist(_centre(t), _centre(tag)) > 1.0)


#: a mark printed again this near its own tag is the first word of the line under it: two tags as near would lie over each other
ONCE_MORE_PT = 24.0


def _label_at(t: Dict[str, Any], words: Sequence[Word]) -> List[float]:
    at = (t["x"], t["y"])
    got = [(math.dist(at, _mid(w)), w) for w in words if str(w[0]).strip().upper() == t["text"]]
    if got and min(got, key=lambda g: g[0])[0] <= 12:
        w = min(got, key=lambda g: g[0])[1]
        return [round(v, 1) for v in w[1:5]]
    return [round(at[0] - 6, 1), round(at[1] - 6, 1), round(at[0] + 6, 1), round(at[1] + 6, 1)]


# ── words ──────────────────────────────────────────────────────────────────

def _whole(v: float) -> Tuple[int, str]:
    """(whole inches, " 1/2" or ""), to the sixteenth of an inch."""
    n = round(v * 16)
    part = n % 16
    if not part:
        return n // 16, ""
    k = math.gcd(part, 16)
    return n // 16, f" {part // k}/{16 // k}"


def feet(inches: float) -> str:
    n, part = _whole(inches)
    return f"{n // 12}'-{n % 12}{part}\""


def _inch(v: float) -> str:
    n, part = _whole(v)
    return f'{n}{part}"'


def _sheets(names: Sequence[str]) -> str:
    names = sorted(set(names))
    return ("sheet " if len(names) == 1 else "sheets ") + ", ".join(names)


def _plan_words(leaves: int, width: float, text: Optional[str] = None, whole: bool = False) -> str:
    return (text or _inch(width)) if leaves == 1 else text if whole and text else f"two {text or _inch(width)} leaves"


def _w(w: Dict[str, Any]) -> str:
    """A printed width as the plan prints it."""
    return _plan_words(w["leaves"], w["width_in"], w.get("text"), bool(w.get("whole")))


def _and(parts: Sequence[str]) -> str:
    """a; a and b; a, b and c."""
    return " and ".join(x for x in (", ".join(parts[:-1]), parts[-1]) if x)


def _units(noun: str, n: int) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _doors(n: int) -> str:
    return _units("door", n)


# ── the pass ───────────────────────────────────────────────────────────────

def census(floors: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any], schedules: Sequence[Dict[str, Any]],
           families: Dict[str, Dict[str, Any]], *, track: str = "filed", pages: Sequence[Dict[str, Any]] = ()
           ) -> List[Dict[str, Any]]:
    """lib.plan_plan_tags.census, with every width in doubt settled by the rule above. The plans are opened once: each is
    read here as soon as the count is done with it. A failure here is logged and leaves the count as it came."""
    from lib import plan_plan_tags as ppt
    rows = schedule_rows(schedules)
    doors = [r for r in rows if r["kind"] == "door"]
    declared = sorted({str(t) for f in families.values() if f.get("kind") == "door"
                       for t in list(f.get("tags") or []) + list(f.get("numeric") or [])
                       + [u[0] for u in f.get("unproven") or []] + list(f.get("widths") or {})})
    facts: List[Dict[str, Any]] = []
    tagged: Dict[Tuple[str, float], Dict[str, int]] = {}
    read = _read(rows, pages, open_page)
    by_door = any(v["vif"] and v["row"]["kind"] == "door" for v in read.values())
    held: List[Tuple[Any, Dict[str, Any]]] = []
    failed: List[str] = []

    def take() -> None:
        while held:
            page, p = held.pop()
            sheet = str(p.get("sheet_number") or f"p{p.get('page_number')}")
            try:
                facts.extend(dict(f, title=str(p.get("sheet_title") or "")) for f in page_facts(page, sheet, _levels(p), doors, declared, ppt.page_tags))
                if by_door:
                    for width, got in width_tags(page, declared, ppt.page_tags).items():
                        tagged[(sheet, width)] = got
            except Exception as e:                  # one sheet never sinks the pass
                log.exception("door sizes on %s not read: %r", sheet, e)
                failed.append(sheet)

    # (a plan that may not count is read for the ledger of its tags alone: no size of it is ordered or asked)
    asked = {id(f.get("arch_p")) for f in floors or [] if f.get("ledger_only")}

    def keep(p: Dict[str, Any]) -> Any:
        take()
        page = open_page(p)
        if doors and id(p) not in asked:
            held.append((page, p))
        return page
    out = ppt.census(floors, keep, schedules, families, track=track)
    take()
    if not rows:
        return out
    try:
        return settle(out, facts, read, rows, track, failed, tagged)
    except Exception as e:
        log.exception("door sizes not settled: %r", e)
        return out


def _read(rows: Sequence[Dict[str, Any]], pages: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any]
          ) -> Dict[Tuple[str, str], Dict[str, Any]]:
    try:
        return read_schedules(rows, pages, open_page)
    except Exception as e:
        log.exception("the schedule rows' sizes not read: %r", e)
        return {}


def width_tags(page: Any, declared: Sequence[str], tags_of: Callable[[Any], Any]) -> Dict[float, Dict[str, int]]:
    """{width: {"singles", "pairs", "odd"}} of the drawn doors a WIDTH tag names: how many are one leaf, how many two facing
    leaves, and how many of the single ones are drawn at another width than their tag."""
    from lib import plan_door_leaves as dl
    from lib import plan_plan_tags as ppt
    from lib.plan_legend_samples import without_samples
    page = without_samples(page)
    found = getattr(page, "size_doors", None)
    if found is None:
        tags = [t for t in tags_of(page)[0] if t.get("layer_kind") != "window"]
        if not any(ppt.width_of(t["text"]) for t in tags):
            return {}
        found = ppt.drawn_doors(page, tags, declared)[0]
    out: Dict[float, Dict[str, int]] = defaultdict(lambda: {"singles": 0, "pairs": 0, "odd": 0})
    for o in (o for o in found or [] if not o.get("removal")):
        width = next((w for t in o.get("tags") or [] if (w := ppt.width_of(t["text"])) is not None), None)
        if width is None:
            continue
        out[float(width)]["pairs" if o.get("n") == 2 else "singles"] += 1
        if o.get("n") == 1 and not dl._agrees(float(width), o):
            out[float(width)]["odd"] += 1
    return dict(out)


#: which building of a job a schedule or a plan names itself for
_BUILDING = re.compile(r"\b(?:BUILDING|BLDG|TOWER|BLOCK|WING|HOUSE|PHASE)S?\.?\s*(?:NO\.?|#)?\s*([A-Z]|\d{1,3}|I{2,3}|IV|NORTH|SOUTH|EAST|WEST)\b", re.I)


def _buildings(text: Any) -> set:
    return {m.group(1).upper() for m in _BUILDING.finditer(str(text or ""))}


def _building_words(name: Any) -> str:
    """building A, as a schedule's name has it; the name itself where that says no building."""
    m = _BUILDING.search(str(name or ""))
    return f"{m.group(0).split()[0].lower().rstrip('.')} {m.group(1).upper()}".replace("bldg", "building") if m else str(name or "")


def _parts(families: Sequence[str], doors: Sequence[Dict[str, Any]]) -> List[Tuple[List[str], List[Dict[str, Any]]]]:
    """[(families, their doors)]: a mark two schedules list is each schedule's own where every sheet it stands on names the
    building of one of them; else the doors are held against all of them together."""
    if len(families) < 2 or not doors:
        return [(list(families), list(doors))]
    names = {f: _buildings(f) for f in families}
    mine: Dict[str, List[Dict[str, Any]]] = {f: [] for f in families}
    for d in doors:
        said = _buildings(d.get("title"))
        fits = [f for f in families if len(said) == 1 and names[f] == said]
        if len(fits) != 1:
            return [(list(families), list(doors))]
        mine[fits[0]].append(d)
    return [([f], got) for f, got in mine.items()]


def settle(items: Sequence[Dict[str, Any]], facts: Sequence[Dict[str, Any]], read: Dict[Tuple[str, str], Dict[str, Any]],
           rows: Sequence[Dict[str, Any]], track: str, failed: Sequence[str] = (),
           tagged: Optional[Dict[Tuple[str, float], Dict[str, int]]] = None) -> List[Dict[str, Any]]:
    """The count's items with the rule applied: a V.I.F. type's widths by door, one doubt for each other type."""
    out = [dict(it) for it in items]
    rows = [r for r in rows if not r.get("again")]
    door_rows = [r for r in rows if r.get("kind") != "window"]
    of: Dict[str, List[str]] = defaultdict(list)
    for (family, mark), fact in sorted(read.items()):
        if fact["row"].get("kind") != "window":
            of[mark].append(family)
        elif fact["vif"]:
            out.append(_by_door(family, mark, fact, stated_width(fact["row"]), [], [], [], track))
        if fact.get("note") and not fact["note"].get("weak") and not fact["vif"]:
            out.append({"kind": NOTE_NOT_PLACED, "sheet": fact["row"].get("sheet"), "subject": mark, "family": family, "track": track, "note": fact["note"],
                        "detail": f"{mark}: the schedule {_note_words(fact['note'])}, and it does not say which size that is about"})
    tied = tie_widths(out, door_rows, {m for m, fs in of.items() if any(read[(f, m)]["vif"] for f in fs)}, tagged or {})
    by_mark: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for f in facts:
        by_mark[f["mark"]].append(f)
    for mark, all_families in sorted(of.items()):
        parts = _parts(all_families, by_mark.get(mark, []))
        for families, doors in parts:
            got = [read[(f, mark)] for f in families]
            could = {w for g in got for w in g["could"]}
            stated = next(iter(could)) if len(could) == 1 else None
            vif = next(((f, g) for f, g in zip(families, got) if g["vif"]), None)
            metric = any(is_metric(r) for g in got for r in g["all"])
            asks = not vif and any(g.get("note") and not g["note"].get("weak") for g in got)     # such a note may be the width's: the mark counts, and it is asked
            if any(r["row"].get("pair") and (stated_width(r["row"]) or math.inf) <= ONE_LEAF_IN for r in got):
                doors = [dict(d, each=True) if d["leaves"] == 2 else d for d in doors]           # 3'-0", PAIR: the leaf's width, or the pair's
            if any(r["row"].get("pair") for r in got):                                           # the schedule says it is a pair, and two leaves are drawn
                doors = [dict(d, unpaired=False) for d in doors]
            doors = [_one_door(_its_width(d, could, bool(vif), metric, asks), could, got) for d in doors]
            look = _look(doors, stated, could, bool(vif))
            printed = [d for d in doors if d["width_in"] is not None]
            other = [d for d in printed if not any(_fits(d, w, metric) for w in could)]
            mine = [it for it in out if it.get("kind") == DOUBT and it.get("family") in families and it.get("subject") == mark]
            if not vif and mine and any(str(s) in str(m.get("detail")) for s in failed for m in mine):
                continue                            # one of its sheets could not be read here: the count's own line stands
            new: List[Dict[str, Any]] = []
            if vif:
                rest = " or ".join(_as_printed(g, w) for w in sorted(w for w in could if w) for g in got if w in g["could"]) \
                    if len(could) > 1 and None not in could else None
                new = [dict(_by_door(vif[0], mark, vif[1], stated, doors, other, tied.get(mark) or [], track, rest, look, _without_the_note(got) if doors else []),
                            families=families)]
            elif len(could) > 1:
                if None in could:
                    other = []                      # a row that gives no width may be this door's
                if printed:
                    new = [_two_schedules(families, mark, got, printed, other, track)]
            elif other and stated:
                agree = sum(len(d["levels"]) or 1 for d in printed if d not in other)
                bare = sum(len(d["levels"]) or 1 for d in doors if d["width_in"] is None)
                unsure = any(d["width_in"] is None and (d.get("unsure") or d.get("notes")) for d in doors)
                new = [dict(_doubt(f, mark, g, stated, other, track, agree, look, bare), unsure=unsure, group=f"{'/'.join(families)}#{mark}#{stated:g}") for f, g in zip(families, got)]
                placed = next((n for n in new if (n["schedule_place"] or {}).get("box")), None)
                if placed:                          # one row stands in both: either sheet shows it
                    new = [n if (n["schedule_place"] or {}).get("box") else dict(n, schedule_place=placed["schedule_place"]) for n in new]
            elif printed and could == {None}:       # the schedule gives the type no width: each door has the one printed at it
                new = [dict(_by_door(families[0], mark, got[0], None, doors, printed, [], track, None, look), families=families)]
            if look and not new:                    # nothing to settle: the places alone, on the type's lines
                new = [_check_places(f, mark, g, stated, look, track) for f, g in zip(families, got)]
            elif look and len(could) > 1 and not vif:
                new = [dict(n, look=_look_places(look), detail=f"{n['detail']}. {_look_words(_look_places(look))}") for n in new]
            if len(all_families) > 1:               # its doors are counted by their tags, under no one schedule: which lines are its own
                own = {"several": True, **({"on_sheets": sorted({d["sheet"] for d in doors}), "building": _building_words(families[0])} if len(parts) > 1 else {})}
                new = [dict(n, **own) for n in new]
            if new or len(all_families) > 1 or printed and not other:   # the last: 36" at a door of 915 mm is no disagreement
                out = [it for it in out if it not in mine] + new
    return _by_type(_counted_or_not(out), door_rows, by_mark)


def _counted_or_not(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A bare number at a door drawn another width than its row says is not in the count (lib.plan_plan_tags._numbers_at_doors):
    its size line then never says that the door was counted."""
    off = {(str(it.get("mark")), str(it.get("sheet"))) for it in items if it.get("class") == "number" and it.get("counted") is False}
    return [dict(it, detail=it["detail"].replace("Counted once.", "Not in the count."))
            if off and it.get("kind") == DOUBT and any((str(it.get("subject")), s) in off for w in it.get("by_width") or [] for s in w["sheets"])
            else it for it in items]


def _one_door(door: Dict[str, Any], could: set, rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """ONE MARK where the reader joined two leaves, of a type whose schedule gives a single door: the mark is one door, of the
    width printed at it, and the place is one to check. A row that says a pair, a width printed as (2)36", or a row's width
    nearer both leaves than one, is a pair; a mark over each leaf is left as it is."""
    w = door["width_in"]
    if door["leaves"] != 2 or door.get("each") or door.get("pair_said") or w is None or None in could or not could or any(r["row"].get("pair") for r in rows) \
            or any(abs(c - 2 * w) <= abs(c - w) for c in could):
        return door
    return dict(door, leaves=1, joined=True)


def _without_the_note(got: Sequence[Dict[str, Any]]) -> List[str]:
    """The rows of the mark, in another schedule or table, that hold no V.I.F. note: named, for whose door it is is not known."""
    noted = {str(r.get("sheet")) for g in got for r in g["all"] if r.get("noted")}
    out = []
    for g in got:
        for r in g["all"]:
            words = f"the {r.get('kind') or 'door'} schedule on sheet {r.get('sheet')} gives {r['mark']} {'as ' + stated_words(r) if stated_width(r) else 'no width'}"
            if noted and str(r.get("sheet")) not in noted and words not in out:
                out.append(words)
    return out


def _its_width(d: Dict[str, Any], could: set, vif: bool, metric: bool, asks: bool = False) -> Dict[str, Any]:
    """THE LEDGER, CLOSED: the width printed at the door becomes its width, or is kept in `notes` with the reason it is not used,
    and so are the others printed near it. At a V.I.F. type the printed mark wins over the leaf as it is drawn, and the drawing's
    disagreement is said; only a mark that may be the next door's is not taken. So it is where the row holds a note that cannot be
    placed (`asks`): the mark is then what is asked about. Without a note a mark the drawing contradicts is named, unless it is the
    schedule's own width."""
    from lib import plan_printed_widths as pw
    from lib import plan_size_gate as gate
    own, notes, spare = d.get("own"), [], list(d.get("spare") or [])
    out = dict(d, notes=notes)

    def note(v: Any, text: str, how: str, why: str, kind: str, doubt: bool = True, beside: str = "") -> None:
        """A width printed at the door that is not simply its width. `doubt`: it leaves the door's size open."""
        notes.append({"v": v, "figure": text, "how": how, "why": why, "of": kind, "beside": beside, "doubt": doubt, "words": f"{text} {how}: {why}"})
    pair_row = bool(d.get("each")) and d["leaves"] == 2     # the row's width may be one leaf's or both's

    def agrees(x: Dict[str, Any]) -> bool:
        """The figure is the schedule's own size, and it does not say that it is one leaf of two: nothing disagrees."""
        near = ROUNDED_IN if metric else 0.01
        return any(w is not None and (abs(x["v"] - w) <= near and (not x.get("said") or bool(x.get("twin")) or pair_row)
                                      or pair_row and abs(x["v"] / 2 - w) <= near) for w in could)
    label = next((x for x in spare if x.get("at_tag") and agrees(x)), None)
    said_there = label is not None                  # the size the schedule gives, written with the mark itself: nothing else is asked
    label = label or next((x for x in spare if x["why"] not in ("clear", "either") and agrees(x)), None)
    if label and (said_there or own and own.get("dim") and not vif) and not (own and any(_fits(dict(d, **own), w, metric) for w in could)):
        # a closet's depth or a wall's length is drawn where the mark stands, and the schedule's own size is printed at it too
        spare = [x for x in spare if x is not label] + ([{"text": own["text"], "v": own["v"], "why": "second"}] if own else [])
        n = d["leaves"]
        own = {"leaves": n, "width_in": label["v"] / n, "whole": n == 2, "text": label["text"], "said": None, "box": label["box"], "fits": True, "v": label["v"]}
        out.update(own=own, label=[round(v, 1) for v in label["box"]], pair_said=n == 2)
    if own:
        size = {"leaves": own["leaves"], "width_in": own["width_in"], "text": _figure(own), "whole": own["whole"]}
        text = _as_text(own["text"]) or _w(size)
        inches = round((d.get("drawn") or {}).get("in") or d.get("drawn_in") or 0)
        drawn = f'the leaf is drawn about {inches}" wide' if d["leaves"] == 1 else f'the two leaves are drawn about {inches}" wide each'
        if own["leaves"] != d["leaves"]:
            drawn = "one leaf is drawn" if d["leaves"] == 1 else "two leaves are drawn"
        same = any(_fits(dict(d, **size), w, metric) for w in could)
        doubt = "" if same or agrees(own) else gate.against(d, own, could, vif)
        if (same or agrees(own)) and gate.not_its_own(d, own, could):       # APT 2-10 is no print of the 2'-10" the schedule gives, and nothing disagrees
            out["unsure"] = True
        elif doubt and own.get("shared") and not (own.get("foreign") or d.get("uneven")):      # told with the other figures of the two doors
            spare = [{"text": own["text"], "v": own["v"], "why": "either"}] + spare
        elif doubt:                                 # it does not pass the gate: the schedule's size stays, to be confirmed
            note(own["v"], text, NEAR, doubt, gate.kind_of(d, own, could), beside=str(own.get("foreign") or ""))
        elif own["fits"] and (vif or asks or same or not d.get("no_opening")) or same:
            out.update(size)
        elif agrees(own):
            pass
        elif own["fits"]:
            note(own["v"], text, AT, "no wall opening is found round the leaf, a cabinet or a shower door is drawn the same way", "cabinet")
        elif own.get("neighbour"):
            note(own["v"], text, NEAR, WHY["either"][0], "either")
        elif vif or asks:
            out.update(size)
            note(None, text, f"is printed at it and {'used' if vif else 'asked about'}", drawn, "drawn")
        else:
            note(own["v"], text, AT, drawn, "drawn")
    either = [x for x in spare if x["why"] == "either" and not agrees(x)]
    if len(either) > 1 and out["width_in"] is None:                # what two doors could own is told once
        note([x["v"] for x in either], _some([_as_text(x["text"]) for x in either]), "are printed near it and not used", WHY["either"][1], "either")
        spare = [x for x in spare if x["why"] != "either"]
    for x in spare:
        settled = out["width_in"] is not None and any(_fits(out, w, metric) for w in could)
        if agrees(x) and (out["width_in"] is None or settled):
            continue                                # the schedule's own size once more
        if settled and own["fits"] and (x.get("sure") or x["v"] > pw.WIDEST_LEAF_IN * d["leaves"]):
            continue                                # the door has the schedule's size printed and drawn: the other is another door's, or no leaf is that wide
        if x["why"] == "second" and any(n["of"] == "foreign" and _as_text(x["text"]) in n["beside"] for n in notes):
            continue                                # told with the figure it is printed with
        why = {"wide": "one leaf is drawn, and no leaf is that wide" if d.get("drawn_in") else "no leaf is that wide",
               "opening": "it is the length of a line drawn beside the doorway" + (f', and {"the leaf is" if d["leaves"] == 1 else "the leaves are"} drawn about {round(d["drawn_in"])}" wide' if d.get("drawn_in") else ""),
               "second": f"{_as_text(own['text']) or _inch(own['v'])} is printed at {'the door itself' if out['width_in'] is not None or agrees(own) else 'it too'}" if own else ""}.get(x["why"]) \
            or WHY.get(x["why"], WHY["near"])[0].format(beside=x.get("with"))
        note(x["v"], _as_text(x["text"]), NEAR, why, x["why"], _leaves_open(x, d, could), str(x.get("with") or ""))
    # the schedule's size stays, and nothing says it is settled: not even that size once more, printed at the door itself
    out["confirm"] = out["width_in"] is None and not d.get("uncounted") and any(n["doubt"] for n in notes) and not (own and agrees(own) and not own.get("shared") and not own.get("foreign"))
    return out


def _leaves_open(x: Dict[str, Any], d: Dict[str, Any], could: set) -> bool:
    """A figure that is not used leaves the size of the door open. One that says itself what else it is does not, where the schedule's
    size goes with it: a clear opening is no wider than its door, the hole in the wall or the frame is as wide or a little wider, and
    the leaf is not drawn at another width."""
    from lib import plan_printed_widths as pw
    if x["why"] == "axis":
        return False
    if x["why"] not in ("clear", "hole"):
        return True
    n, sizes = d["leaves"], [w for w in could if w]
    fits = [w for w in sizes if (x["v"] <= w + 0.01 if x["why"] == "clear" else w - 0.5 <= x["v"] <= w + pw.ROUGH_IN)]
    return not (fits or sizes and x["v"] > pw.WIDEST_LEAF_IN * n + pw.ROUGH_IN) or bool(d.get("drawn")) and _drawn_apart(d, fits or sizes)


def _drawn_apart(d: Dict[str, Any], sizes: Sequence[float]) -> bool:
    """The leaf is clearly drawn at a width that is none of these."""
    one, least = d["drawn"]["in"], CLEARLY_IN if d["drawn"]["proven"] else CLEARLY_UNPROVEN_IN
    return all(abs(w - size) >= least for size in sizes for w in ({one} if d["leaves"] == 1 else {one, 2 * one}))


def _look(doors: Sequence[Dict[str, Any]], stated: Optional[float], could: set, vif: bool) -> List[Dict[str, Any]]:
    """The places a person should look at, whatever is decided about the size: a printed width that is not used or that the drawing
    contradicts, a leaf of a V.I.F. type clearly drawn at another width, and one mark at two leaves."""
    out = []
    for d in doors:
        if d.get("joined"):
            out.append(dict(d, words="one mark, and the drawing seems to show two leaves: they may be two doors that stand near each other"))
        out += [dict(d, **n, printed=True, not_used=n["v"], confirm=bool(d.get("confirm"))) for n in d.get("notes") or []]
        if d["width_in"] is not None or d.get("notes") or not (vif and stated and d.get("drawn")):
            continue
        one = d["drawn"]["in"]
        if _drawn_apart(d, [stated]):
            out.append(dict(d, words=(f'drawn about {round(one)}" wide' if d["leaves"] == 1 else f'drawn as two leaves about {round(one)}" wide each')
                            + f", listed as {feet(stated)}"))
    return out


def _look_places(look: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [dict({"sheet": d["sheet"], "box": d["box"], "near": d["near"], "words": d["words"], "drawn": (d.get("drawn") or {}).get("in")},
                 **({"printed": True, "not_used": d.get("not_used"), **{k: d.get(k) for k in ("figure", "how", "why", "of", "beside")}} if d.get("printed") else {}),
                 **({"confirm": max(1, len(d.get("levels") or []))} if d.get("confirm") else {})) for d in look]


def _unused(d: Dict[str, Any], width: float) -> bool:
    """A place to look at where this width is printed and not used."""
    v = d.get("not_used")
    return any(abs((x or 0) - width) < 0.01 for x in (v if isinstance(v, (list, tuple)) else [v]))


def _to_confirm(h: Dict[str, Any]) -> int:
    """How many doors of the type have a width printed near them that is not proven to be theirs: the schedule's size stays, to be confirmed."""
    return sum({(str(d["sheet"]), tuple(d["box"])): int(d["confirm"]) for d in h.get("look") or [] if d.get("confirm")}.values())


def _confirm_words(h: Dict[str, Any], doors: int) -> str:
    """" (size to confirm at 2 of them)", after the doors that keep the schedule's size; "" for none."""
    n = min(_to_confirm(h), doors) if doors else _to_confirm(h)
    return "" if not n else " (size to confirm)" if n == doors else f" (size to confirm at {n} of them)"


def _check_places(family: str, mark: str, fact: Dict[str, Any], stated: Optional[float], look: Sequence[Dict[str, Any]], track: str) -> Dict[str, Any]:
    """A type whose size is not in doubt and which has places to look at: a line, never a question."""
    from lib import plan_plan_tags as ppt
    sheet = fact["row"].get("sheet")
    says = stated_words(fact["row"]) if stated else ""
    places = _look_places(look)
    return {"kind": DOUBT, "sheet": sheet, "subject": mark, "family": family, "track": track, "kind_of": "door", "scheduled_in": stated,
            "scheduled_as": says, "by_width": [], "look": places,
            "detail": f"Check on the plan: {ppt._on(sheet)} gives {mark}{f' as {says} wide' if says else ' two sizes'}. {_look_words(places)}"}


def _fits(door: Dict[str, Any], width: Optional[float], metric: bool = False) -> bool:
    """The door has the row's width. Two leaves with the mark over EACH are one double door or two doors that face each other:
    the row may give the leaf or the pair, so either one agrees. A size turned from millimetres into inches is a rounding off."""
    near = ROUNDED_IN if metric or " mm" in str(door.get("text") or "") else 0.01
    return bool(width) and (abs(door["leaves"] * door["width_in"] - width) <= near
                            or bool(door.get("each")) and abs(door["width_in"] - width) <= near)


def _as_printed(fact: Dict[str, Any], width: float) -> str:
    row = next((r for r in fact["all"] if stated_width(r) and abs(stated_width(r) - width) <= 0.01), None)
    return stated_words(row) if row else feet(width)


#: a pair's row gives one leaf's width when it is no more than this (inches)
ONE_LEAF_IN = 48.0

#: a column of types: A, B2, 3. A material or a word (HM, WD, FLUSH) is no type
_TYPE_CODE = re.compile(r"^(?:[A-Z]|[A-Z]{1,2}-?\d{1,2}|\d{1,2})$")


def _by_type(items: List[Dict[str, Any]], rows: Sequence[Dict[str, Any]], doors: Dict[str, List[Dict[str, Any]]]
             ) -> List[Dict[str, Any]]:
    """A TABLE WITH A ROW FOR EVERY DOOR ("101 ... TYPE A"): what is in doubt is the type's size, so its doors are asked about
    once. It is such a table when doors share a type and no mark stands at more than one place of the plans."""
    code = {(r["family"], str(r["mark"])): str(r.get("type") or "").strip().upper() for r in rows}
    per_door: Dict[str, bool] = {}
    for family in {f for f, _m in code}:
        marks = [m for f, m in code if f == family]
        types = [code[(family, m)] for m in marks if _TYPE_CODE.match(code[(family, m)])]
        per_door[family] = len(types) > len(set(types)) and all(len(doors.get(m) or []) <= 1 for m in marks)
    out = []
    for it in items:
        t = code.get((it.get("family"), str(it.get("subject"))))
        if it.get("group") and per_door.get(it["family"]) and t and _TYPE_CODE.match(t):
            it = dict(it, group="#".join([it["group"].split("#")[0], "type " + t, f"{it['scheduled_in']:g}"]), group_type=t)
        out.append(it)
    return out


def _two_schedules(families: Sequence[str], mark: str, got: Sequence[Dict[str, Any]], printed: Sequence[Dict[str, Any]],
                   other: Sequence[Dict[str, Any]], track: str) -> Dict[str, Any]:
    """A mark two schedules give two sizes, on plans that do not say whose door it is. A door whose width is in one of them is
    no doubt. One whose width is in neither is named, and not put to a person beside a row that may be another's."""
    from lib import plan_plan_tags as ppt
    rows, seen = [], set()
    for g in got:
        for r in ([x for x in g["all"] if x.get("again")] if g["row"].get("two") else [g["row"]]):
            said = f"{stated_words(r) or 'no width'} in {ppt._on(r.get('sheet'))}"
            if said not in seen:
                seen.add(said)
                rows.append(said)
    widths = _by_width(other or printed)
    prints = " and ".join(f"{_w(w)} at {_doors(w['count'])} ({_sheets(list(w['sheets']))})" for w in widths)
    base = {"sheet": got[0]["row"].get("sheet"), "subject": mark, "family": families[0], "families": list(families), "track": track,
            "kind_of": "door", "scheduled_in": None, "by_width": widths, "schedules": rows, "look": []}
    head = f"{mark} is in two door schedules or tables with two sizes: {' and '.join(rows)}"
    which = "The plans do not say which building or table a door is from"
    if other:
        return dict(base, kind=DOUBT, detail=f"Schedule and plan disagree: {head}, and the plans print {prints}, which is neither. {which}. "
                                             f"Counted once. Size to settle: ask the architect")
    return dict(base, kind=BY_DOOR, detail=f"{head}. The plans print {prints}. {which}, so each door keeps the width printed at it")


#: a single leaf narrower than this (inches) is a cupboard's, and the type of no room door
ROOM_DOOR_IN = 24.0


def tie_widths(items: List[Dict[str, Any]], rows: Sequence[Dict[str, Any]], vif: set,
               tagged: Dict[Tuple[str, float], Dict[str, int]]) -> Dict[str, List[Dict[str, Any]]]:
    """A TAG THAT HOLDS A WIDTH on a set whose types are not tagged by mark. A single door of a width no other single
    door's row can have is the one single-door type whose width goes door by door: every door of the tag must be DRAWN as one
    leaf, none cupboard-narrow, and none at a closet the schedule itself calls a double door. A pair is the double door's row (settled by the count). Two types that
    could be it, or a door not proven single: no type is said - and no disagreement either, for a type with a V.I.F. note
    has no width to disagree with. {mark: its width items}; the items say so."""
    from lib import plan_plan_tags as ppt
    doubles = {str(r["mark"]) for r in ppt._double_rows(rows)} | {str(r["mark"]) for r in rows if r.get("pair")}
    out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    if not vif:
        return out
    for it in items:
        if it.get("class") != "width" or not it.get("counted") or it.get("kind_of") != "door":
            continue
        width, pair = float(it.get("width_in") or 0), str(it.get("subject") or "").startswith("pair of")
        mark = str(it["mark"]) if it.get("mark") else None
        drawn = tagged.get((str(it.get("sheet")), width)) or {}
        single = (not pair and drawn.get("singles") == int(it.get("count") or 0)
                  and (not drawn.get("pairs") or str(it.get("subject")).endswith("doors")))
        if mark is None and single and width >= ROOM_DOOR_IN and "closets double doors" not in str(it.get("detail")):
            could = {str(r["mark"]) for r in rows if str(r["mark"]) not in doubles
                     and (str(r["mark"]) in vif or not stated_width(r) or abs(stated_width(r) - width) <= 0.01)}
            mark = could.pop() if len(could) == 1 else None
        if mark is None or mark not in vif:
            said, at, _rest = str(it.get("detail")).partition(". Schedule and plan disagree: this sheet tags")
            if at:
                free = sorted(vif)
                it["detail"] = (f"{said}. The width of type{'' if len(free) == 1 else 's'} {' and '.join(free)} goes door by door "
                                f"in the door schedule. {ON_SITE}")
            continue
        row = next(r for r in rows if str(r["mark"]) == mark)
        it["mark"], it["type_mark"] = mark, mark
        it["detail"] = (f"type {mark} in {ppt._on(row.get('sheet'))}, the one {'double' if pair else 'single'}-door type whose "
                        f"width goes door by door. {ON_SITE}"
                        + (f". {_doors(drawn['odd'])} of these {'is' if drawn['odd'] == 1 else 'are'} drawn at another width than "
                           f"the tag" if drawn.get("odd") else ""))
        out[mark].append({"width_in": width, "leaves": 2 if pair else 1, "count": int(it.get("count") or 0),
                          "sheet": str(it.get("sheet") or ""), "levels": list(it.get("levels") or [])})
    return out


def _text_of(got: Sequence[Tuple[Optional[str], bool]]) -> Dict[str, Any]:
    """The one way a width is printed at every door that has it."""
    (text, whole), same = got[0], len(set(got)) == 1
    return dict({"text": text}, **({"whole": True} if whole else {})) if text and same else {}


def _by_width(doors: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    got: Dict[Tuple[int, float], Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    text: Dict[Tuple[int, float], List[Any]] = defaultdict(list)
    for d in doors:
        text[(d["leaves"], float(d["width_in"]))].append((d.get("text"), bool(d.get("whole"))))
        got[(d["leaves"], float(d["width_in"]))][d["sheet"]] += int(d.get("count") or 1) * max(1, len(d.get("levels") or []))
    return [dict({"width_in": w, "leaves": n, "count": sum(s.values()), "sheets": dict(sorted(s.items()))},
                 **(_text_of(text[(n, w)])))
            for (n, w), s in sorted(got.items())]


def _by_door(family: str, mark: str, fact: Dict[str, Any], stated: Optional[float], doors: Sequence[Dict[str, Any]],
             other: Sequence[Dict[str, Any]], tied: Sequence[Dict[str, Any]], track: str, rest: Optional[str] = None,
             look: Sequence[Dict[str, Any]] = (), unnoted: Sequence[str] = ()) -> Dict[str, Any]:
    sheet, noun = fact["row"].get("sheet"), str(fact["row"].get("kind") or "door")
    return _said_by_door({
        "kind": BY_DOOR, "sheet": sheet, "subject": mark, "family": family, "track": track, "scheduled_in": stated,
        "scheduled_as": stated_words(fact["row"]) if stated else rest, "scheduled_range": None if stated or rest else _no_one_width(fact["row"]),
        "kind_of": noun, "by_width": _by_width(list(other) + list(tied)), "all_tied": bool(tied) and not doors, "look": _look_places(look),
        **({"unnoted": list(unnoted)} if unnoted else {}), **({} if fact["vif"] else {"no_width": True})})


def _said_by_door(h: Dict[str, Any]) -> Dict[str, Any]:
    """A V.I.F. type's item with its line written from what it holds."""
    noun, sheet, stated, quote = str(h.get("kind_of") or "door"), h.get("sheet"), h.get("scheduled_as"), h.get("scheduled_range")
    where = f"the {noun} schedule" + (f" (sheet {sheet})" if sheet else "")
    said = "; ".join(f"{_w(w)} at {_units(noun, w['count'])} ({_sheets(list(w['sheets']))})" for w in h["by_width"])
    rest = f"every other {noun} of the type is {stated}, as scheduled{_confirm_words(h, 0)}" if stated else \
        f"the size of every other {noun} of the type is not given" + (f" (the schedule says {quote})" if quote else "")
    more = "".join(f". {x}" for x in (_unnoted_words(h), _look_words(h.get("look") or []), _elsewhere_words(h)) if x)
    if h.get("no_width"):
        return dict(h, detail=f"Type {h['subject']}: {where} gives no width{f' (it says {quote})' if quote else ''}. The plans print {said}. "
                              f"The size of every other {noun} of the type is not given: check it before ordering{more}")
    return dict(h, detail=f"Type {h['subject']} goes {noun} by {noun} ({where} says its width varies or is to be verified in the field): "
                          + (f"the plans print {said}; {rest}" if said else rest) + f". {ON_SITE}{more}")


def _unnoted_words(h: Dict[str, Any]) -> str:
    got = h.get("unnoted") or []
    return f"{_and(got)[:1].upper()}{_and(got)[1:]} and has no such note. The plans do not say which building or schedule a {h.get('kind_of') or 'door'} is from" if got else ""


def _note_words(note: Dict[str, str]) -> str:
    """says "HOLLOW CORE V.I.F."; says "VARIES" under FINISH."""
    return f'says "{note["text"]}"' + (f' under {note["column"]}' if note.get("column") else "")


#: how many places are told of the doors that have one kind of reason, and how many figures and words of them
LOOK_PLACES, LOOK_FIGURES = 6, 3
NEAR, AT = "is printed near it and not used", "is printed at it and not used"
#: why a figure is not used: of one, and of several
WHY = {"clear": ("it is a clear or a least opening", "they are clear or least openings"),
       "hole": ("it is the opening in the wall or the frame, not the door", "they are openings in the wall or frames, not doors"),
       "thing": ("its words say it is the size of something else", "their words say they are sizes of something else"),
       "axis": ("its words say that it is another measure than a width", "their words say that they are other measures than a width"),
       "uneven": ("it gives two leaves of two widths", "each gives two leaves of two widths"), "bare": ("it has no unit", "they have no unit"),
       "wide": ("no leaf is that wide", "no leaf is that wide"),
       "untagged": ("it is as near to a door that has no mark", "each is as near to a door that has no mark"),
       "next": ("it may be the next door's, whose leaf is drawn so", "each may be the next door's, whose leaf is drawn so"),
       "either": ("it may be the next door's", "each may be the next door's"),
       "apart": ("it is printed at a door this mark stands apart from", "each is printed at a door the mark stands apart from"),
       "off": ("it stands off the door's mark", "they stand off the doors' marks"),
       "leaf": ("it is printed at one of two leaves of two widths in one opening", "each is printed at one of two leaves of two widths in one opening"),
       "no door": ("no door could be read at the mark", "no door could be read at the marks"),
       "near": ("it is not certain that it is this door's", "it is not certain that they are these doors'"),
       "unread": ("it is not read as a length", "they are not read as lengths"),
       "foreign": ("{beside} is printed with it, so it may be the size of something else", "{beside} printed with them, so they may be the size of something else"),
       "lined": ("a line as long as that is drawn along it, so it may be the length of something else",
                 "a line as long as each says is drawn along it, so they may be the length of something else"),
       "led": ("", "each stands apart from its door, at the end of a line"), "narrow": ("", "few doors are that narrow, and no leaf that wide is drawn there"),
       "beside": ("", "another width is printed there too"), "second": ("", "another width is printed there too"),
       "opening": ("", "each is the length of a line drawn beside a doorway, and of no leaf that is read there"),
       "drawn": ("", "the leaves there are drawn at another width")}


def _some(names: Sequence[str]) -> str:
    """The first few of them, each once: 28", 30", 2-6 and 4 more."""
    got = list(dict.fromkeys(names))
    return _and(got[:LOOK_FIGURES] + ([f"{len(got) - LOOK_FIGURES} more"] if len(got) > LOOK_FIGURES else []))


def _why_words(told: Sequence[Dict[str, Any]]) -> str:
    """Why the widths of these places are not used, in one clause: the words of the one reason there is, or, where the figures differ,
    the first figures and the kind of reason."""
    if len({d["words"] for d in told}) == 1:
        return str(told[0]["words"])
    figures, beside, whys = _some([str(d["figure"]) for d in told]), list(dict.fromkeys(str(d.get("beside") or "") for d in told)), {str(d["why"]) for d in told}
    many = len({str(d["figure"]) for d in told}) > 1
    how = re.sub(r"^(?:is|are) ", "are " if many else "is ", str(told[0]["how"])).replace(" it ", " them ")
    why = next(iter(whys)) if len(whys) == 1 and not many else WHY.get(str(told[0]["of"]), ("", next(iter(whys))))[1].format(beside=f"{_some(beside)} {'is' if len(beside) == 1 else 'are'}")
    return f"{figures} {how}: {why}"


def _look_words(look: Sequence[Dict[str, Any]]) -> str:
    """"Size to confirm at 3 doors. Look at one on sheet A-101 near BATH and 2 on sheet A-102 (why)": the places of one kind of reason
    together, the first LOOK_PLACES of them. Every printed width is named; of the leaves that are only drawn at another width, four places."""
    if not look:
        return ""
    n = _to_confirm({"look": look})
    groups: Dict[str, Tuple[Dict[Tuple[str, str], int], List[Dict[str, Any]]]] = {}
    left, plain = 0, 0
    for d in sorted(look, key=lambda d: not d.get("printed")):
        at, kind = (str(d["sheet"]), str(d.get("near") or "")), f"{d['of']}|{d['how']}" if d.get("of") else str(d["words"])
        if not d.get("printed") and at not in groups.get(kind, ({}, []))[0]:
            plain += 1
            if plain > 4:
                left += 1
                continue
        got, told = groups.setdefault(kind, ({}, []))
        got[at] = got.get(at, 0) + 1
        told.append(d)
    said = ", ".join(_and([f"{'one' if k == 1 else k} on sheet {sheet}{' near ' + near if near else ''}" for (sheet, near), k in list(at.items())[:LOOK_PLACES]]
                          + ([f"{sum(list(at.values())[LOOK_PLACES:])} more"] if len(at) > LOOK_PLACES else [])) + f" ({_why_words(told)})"
                     for at, told in groups.values())
    return (f"Size to confirm at {_doors(n)}. " if n else "") + f"Look at {said}" + (f" and {left} more" if left else "")


def _elsewhere_words(h: Dict[str, Any]) -> str:
    """The sheets that are no floor plan the count reads and print another width: named, and nothing is counted from them."""
    def name(x: Dict[str, Any]) -> str:
        return f"{x['sheet']} ({x['title']})" if x.get("title") else str(x["sheet"])
    have = {w["width_in"] for w in h["by_width"]}
    return ". ".join(f"Sheet {name(x)} prints {_inch(x['width_in'])}, and nothing is counted from it: check which {h.get('kind_of') or 'door'}s it means"
                     for x in h.get("elsewhere") or [] if x["width_in"] not in have)


def _asked(widths: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The widths to settle: the single doors' where the type has any; a pair beside them is named in the line, not asked."""
    return [w for w in widths if w["leaves"] == 1] or list(widths)


def _far(widths: Sequence[Dict[str, Any]], stated: float) -> List[Dict[str, Any]]:
    """The widths that are another size than the schedule's, not a rounding of it."""
    return [w for w in widths if abs(w["leaves"] * w["width_in"] - stated) >= SAME_SIZE_IN]


def _doubt(family: str, mark: str, fact: Dict[str, Any], stated: float, other: Sequence[Dict[str, Any]],
           track: str, agree: int = 0, look: Sequence[Dict[str, Any]] = (), bare: int = 0) -> Dict[str, Any]:
    """`agree`: the doors that print the schedule's size, `bare`: the ones that print none. An answer is about neither."""
    from lib import plan_plan_tags as ppt
    sheet, says = fact["row"].get("sheet"), stated_words(fact["row"]) or feet(stated)
    widths = sorted(_by_width(other), key=lambda w: -w["count"])
    plan = _and([f"{_w(w)} on {_sheets(list(w['sheets']))}" for w in widths])
    asked = _far(_asked(widths), stated)
    first = (asked or widths)[0]
    # the clearest place of the most common width: its width found, one leaf, the fewest words round it
    order = sorted(other, key=lambda d: (d["leaves"] != first["leaves"], d["width_in"] != first["width_in"], bool(d.get("joined")), d["label"] is None, d["crowd"], d["sheet"], d["box"]))
    end = f"Size to settle: {' or '.join([says] + [_w(w) for w in asked])}" if asked else \
        "They are less than an inch apart: order the schedule's size" if not _far(widths, stated) else \
        f"Size to settle: {' or '.join([says] + [_w(w) for w in _far(widths, stated)])}"
    places = _look_places(look)
    return {"kind": DOUBT, "sheet": sheet, "subject": mark, "family": family, "track": track, "kind_of": "door",
            "scheduled_in": stated, "scheduled_as": says, "by_width": widths, "remark": fact.get("remark"), "note": fact.get("note"), "look": places,
            "agree": agree, "bare": bare, "schedule_place": fact.get("place"),
            "doubt_places": [{k: d.get(k) for k in ("sheet", "box", "label", "tag", "width_in", "text", "whole", "leaves", "near", "levels")} for d in order],
            "detail": f"Schedule and plan disagree: {ppt._on(sheet)} gives {mark} as {says} wide, the plans print "
                      f"{plan} at the door. Counted once. {end}" + (f". The schedule {_note_words(fact['note'])}: it may be about the width" if fact.get("note") and asked else "")
                      + (f". {_look_words(places)}" if places else "")}


# ── the content of both sheets ─────────────────────────────────────────────

def page_content(page: Any) -> str:
    """What a sheet shows: its words and its ink, by place. The same sheet in a new file is the same content."""
    words = sorted(f"{w[0]}@{round(w[1])},{round(w[2])},{w[5]}" for w in page.directed_word_boxes)
    ink = sorted(",".join(str(round(v)) for v in d["rect"]) for d in page.drawings if d.get("rect"))
    return hashlib.sha1(("|".join(words) + "#" + "|".join(ink)).encode("utf-8", "replace")).hexdigest()[:20]


def stamp(health: Sequence[Dict[str, Any]], page_of: Dict[Tuple[str, str], Dict[str, Any]],
          open_page: Callable[[Dict[str, Any]], Any], floors: Optional[Dict[str, Dict[str, int]]] = None) -> List[Dict[str, Any]]:
    """The items that may be asked, with `content`: {sheet: its content} of the two sheets shown. A sheet that cannot be
    opened leaves the item without it, and it is then named in the list and not asked. The size labels are first told by
    their sheets (`floors`: {track: plan_floors}, else the sheets' titles), and those beside a V.I.F. type's tag are given
    to that type (labels_of_vif_types)."""
    from lib import plan_search as S
    out, done = [], {}
    names: Dict[str, str] = {}
    for (track, _n), p in page_of.items():
        names[track] = str(p.get("drawing_track_label") or "") if track != S._FILED and p.get("drawing_track_label") else names.get(track) or S._track_label(track, [])
    sheets = {(track, _sheet_label(p)): _label_sheet(p, (floors or {}).get(track)) for (track, _n), p in reversed(list(page_of.items()))}
    notes = {(_track(it), str(it.get("subject"))): it["note"] for it in health if it.get("kind") == NOTE_NOT_PLACED}
    told = [dict(it, labels=_labels_told(it, sheets), **({"note": notes[k]} if (k := (_track(it), str(it.get("tag")))) in notes else {})) if _label_widths(it) else it
            for it in health if it.get("kind") != NOTE_NOT_PLACED]
    for it in labels_of_vif_types(told):
        ask = _ask_of(it)
        if ask:
            got: Dict[str, str] = {}
            for sheet in {ask["schedule_place"]["sheet"], ask["places"][0]["sheet"]}:
                key = (str(it.get("track") or "filed"), str(sheet))
                try:
                    if key not in done:
                        done[key] = page_content(open_page(page_of[key]))
                    got[str(sheet)] = done[key]
                except Exception as e:
                    log.warning("the content of sheet %s was not read: %r", sheet, e)
            it = dict(it, content=got)
        if len(names) > 1 and it.get("kind") in (DOUBT, _LABEL_KIND, BY_DOOR) and _track(it) in names:
            it = dict(it, set_name=names[_track(it)])
        out.append(it)
    return out


# ── the questions ──────────────────────────────────────────────────────────

_LABEL_KIND = "drawings_disagree_size"              # lib.plan_disagree.KIND_SIZE: a W x H label beside a tag
_CHECKED_KIND = "drawings_checked"                  # lib.plan_disagree.KIND_CHECKED: how many of them were found
_WXH = re.compile(r'^\s*(\d+(?:\.\d+)?)\s*(?:"|in\b\.?)\s*[xX\u00d7]\s*(\d+(?:\.\d+)?)\s*(?:"|in\b\.?|$)')


def _label_widths(it: Dict[str, Any]) -> Optional[Tuple[float, float, bool]]:
    """(the schedule's width, the label's, the heights agree) of a size label held against the schedule."""
    if it.get("kind") != _LABEL_KIND or it.get("basis") != "schedule":
        return None
    a, b = _WXH.match(str(it.get("agreed") or "")), _WXH.match(str(it.get("printed") or ""))
    return (float(a.group(1)), float(b.group(1)), a.group(2) == b.group(2)) if a and b else None


def _label_sheet(page: Dict[str, Any], floors: Optional[Dict[str, int]]) -> Dict[str, Any]:
    """{"sheet", "title", "is", "floors"} of a sheet size labels stand on. "floor": a floor plan the count reads, and how many
    floors one label of it stands for; "plan": a plan that is not counted from (an enlarged one); "other": an elevation, a
    section, a detail."""
    from lib import plan_sheet_roles as roles
    title = str(page.get("printed_sheet_title") or page.get("sheet_title") or "").strip()
    n = (floors or {}).get(_sheet_label(page))
    if n is None and not floors:                    # the pass did not say which plans it counted: the title does
        n = max(1, len(_levels(page))) if not roles._NOT_A_PLAN.search(title) and (_levels(page) or roles._PLAN_WORD.search(title)) else None
    drawn_from_above = (roles._PLAN_WORD.search(title) and not re.search(r"(?i)\b(?:ELEVATIONS?|SECTIONS?|DETAILS?|SCHEDULES?)\b", title)
                        or roles.title_levels(title) and not roles._NOT_A_PLAN.search(title))
    return {"sheet": str(page.get("sheet_number") or _sheet_label(page)), "title": title, "floors": n or 0,
            "is": "floor" if n else "plan" if drawn_from_above else "other"}


def _labels_told(it: Dict[str, Any], sheets: Dict[Tuple[str, str], Dict[str, Any]]) -> Dict[str, Any]:
    """A size label's finding by the sheets it stands on: {"sheets": {sheet: how many doors or windows print it}, "agree": the
    same for the schedule's own size, "first": one place on each, "counted": they are floor plans, "elsewhere": the sheets that are
    no plan, "names": the sheets' own numbers}. An enlarged plan is used only where no floor plan prints the size, and its
    labels are places, not doors."""
    def of(label: str) -> Dict[str, Any]:
        return sheets.get((_track(it), label)) or {"sheet": label, "title": "", "is": "floor", "floors": 1}
    raw: Dict[str, int] = {str(k): int(v) for k, v in (it.get("counts") or {}).items()}
    first = {str(k): list(v) for k, v in (it.get("first_on") or {}).items()}
    for p in it.get("places") or []:
        if p.get("role") == "flagged":
            if not it.get("counts"):
                raw[str(p["sheet"])] = raw.get(str(p["sheet"]), 0) + 1
            first.setdefault(str(p["sheet"]), list(p["box"]))
    kind = next((k for k in ("floor", "plan") if any(of(s)["is"] == k for s in raw)), None)
    use = [s for s in raw if of(s)["is"] == kind]
    names = {str(p["sheet"]): of(str(p["sheet"]))["sheet"] for p in it.get("places") or []}
    return {"counted": kind == "floor", "sheets": {of(s)["sheet"]: raw[s] * (of(s)["floors"] or 1) for s in use},
            "each": {of(s)["sheet"]: raw[s] for s in use}, "first": {of(s)["sheet"]: first[s] for s in use if s in first},
            "agree": sum(int(n) * of(str(s))["floors"] for s, n in (it.get("agree_counts") or {}).items() if of(str(s))["is"] == "floor"),
            "elsewhere": [{"sheet": of(s)["sheet"], "title": of(s)["title"]} for s in raw if of(s)["is"] == "other"], "names": names}


def _track(it: Dict[str, Any]) -> str:
    return str(it.get("track") or "filed")


def labels_of_vif_types(health: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A W x H label at a V.I.F. type's tag is the width of that door or window, not a disagreement: its count goes with the
    type's widths, where the doors read from the drawing do not hold it already, and the label's own finding goes. One whose
    height differs as well stays: the note is about the width."""
    out = list(health)
    at = {(_track(it), str(it.get("subject"))): i for i, it in enumerate(out) if it.get("kind") == BY_DOOR and not it.get("schedules")}
    gone: Dict[str, int] = defaultdict(int)
    keep = []
    for i, it in enumerate(out):
        got = _label_widths(it)
        k = at.get((_track(it), str(it.get("tag")))) if got else None
        if k is None or (got and got[0] == got[1]):
            keep.append(i)
            continue
        h, told = out[k], it.get("labels") or _labels_told(it, {})
        widths = [dict(w, sheets=dict(w["sheets"])) for w in h["by_width"]]
        look, elsewhere = list(h.get("look") or []), list(h.get("elsewhere") or [])
        if told["counted"] and told["sheets"]:
            w = next((w for w in widths if w["leaves"] == 1 and abs(w["width_in"] - got[1]) < 0.01), None)
            if w is None:
                w = {"width_in": got[1], "leaves": 1, "count": 0, "sheets": {}}
                widths.append(w)
            for sheet, n in told["sheets"].items():
                n -= sum(int(d["confirm"]) for d in look if d.get("confirm") and str(d["sheet"]) == sheet and _unused(d, got[1]))
                if n <= 0:
                    continue
                w["sheets"][sheet] = max(n, w["sheets"].get(sheet, 0))
                for _ in range(told["each"][sheet]):        # a leaf drawn at the width its label prints is no place to check
                    at_ = next((i for i, d in enumerate(look) if str(d["sheet"]) == sheet and (
                        _unused(d, got[1]) and not d.get("confirm") or not d.get("printed") and d.get("drawn") and abs(d["drawn"] - got[1]) < CLEARLY_IN)), None)
                    if at_ is None:
                        break
                    look.pop(at_)
            w["count"] = sum(w["sheets"].values())
            widths = [x for x in widths if x["count"]]
            widths.sort(key=lambda w: (w["leaves"], w["width_in"]))
        else:                                       # printed on sheets nothing is counted from
            elsewhere += [{"sheet": s, "title": "", "width_in": got[1]} for s in told["sheets"]]
            elsewhere += [dict(x, width_in=got[1]) for x in told["elsewhere"]]
        out[k] = _said_by_door(dict(h, by_width=widths, look=look, elsewhere=elsewhere))
        if got[2]:
            gone[_track(it)] += 1
        else:
            keep.append(i)
    out = [out[i] for i in sorted(keep)]
    for i, it in enumerate(out):
        n = gone.get(_track(it), 0)
        if n and it.get("kind") == _CHECKED_KIND and it.get("found") is not None:
            left = max(0, int(it["found"]) - n)
            detail = re.sub(rf"\b{int(it['found'])} disagreements? found", f"{left} disagreement{'' if left == 1 else 's'} found", str(it.get("detail") or ""))
            out[i] = dict(it, found=left, detail=detail)
    return out


def _ask_of(it: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """An item as something to ask: both places known, one leaf's width not simply the row's for the pair, and the two
    printed widths more than a rounding apart. None: it stays a named line."""
    if it.get("kind") == DOUBT:
        if not (it.get("schedule_place") or {}).get("sheet") or not it.get("doubt_places") or not it.get("scheduled_in"):
            return None
        stated = float(it["scheduled_in"])
        widths = _asked(it["by_width"])
        if any(w["leaves"] > 1 and abs(w["width_in"] - stated) < SAME_SIZE_IN for w in widths):
            return None                             # the row may give one leaf of the pair
        plan = _far(widths, stated)
        if not plan:
            return None
        sizes = {(w["leaves"], w["width_in"]) for w in plan}
        places = [p for p in it["doubt_places"] if (p["leaves"], p["width_in"]) in sizes]
        if not places or not places[0].get("label"):
            return None
        return {"stated": stated, "says": str(it.get("scheduled_as") or feet(stated)), "plan": plan, "agree": int(it.get("agree") or 0), "bare": int(it.get("bare") or 0),
                "left": [w for w in _far(it["by_width"], stated) if w not in plan and abs(w["width_in"] - stated) >= SAME_SIZE_IN],
                "places": places, "schedule_place": it["schedule_place"], "more": None,
                "mark": str(it["subject"]), "family": str(it.get("family") or ""), "kind_of": "door", "remark": it.get("remark"), "note": it.get("note"),
                "look": f" {_look_words(it['look'])}." if it.get("look") else "", "unsure": bool(it.get("unsure"))}
    got = _label_widths(it)
    if got:
        stated, w, _same = got
        told = it.get("labels") or _labels_told(it, {})
        sheets = told["sheets"]
        sched = [p for p in it.get("places") or [] if p.get("role") == "reference"]
        doors = [{"sheet": s, "box": b, "label": b, "tag": None, "width_in": w, "leaves": 1, "near": "", "levels": []} for s, b in told["first"].items()]
        if not (doors and sched) or abs(stated - w) < SAME_SIZE_IN:
            return None
        return {"stated": stated, "says": _inch(stated), "places": doors, "mark": str(it.get("tag") or ""), "family": str(it.get("family") or ""),
                "plan": [{"width_in": w, "leaves": 1, "count": sum(sheets.values()), "sheets": sheets, "each": told["each"], "counted": told["counted"]}],
                "remark": None, "note": it.get("note"), "agree": told["agree"], "bare": None, "left": [], "more": sheets,
                "schedule_place": {"sheet": told["names"].get(str(sched[0]["sheet"]), sched[0]["sheet"]), "box": sched[0]["box"], "mark_box": None, "text": None},
                "kind_of": _label_noun(it)}
    return None


def _label_noun(it: Dict[str, Any]) -> str:
    return "window" if re.search(r"(?i)\bwindow\b", str(it.get("detail") or "")) else "door"


def _add(into: List[Dict[str, Any]], more: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Two lists of widths as one."""
    out = [dict(w, sheets=dict(w["sheets"])) for w in into]
    for m in more:
        w = next((w for w in out if (w["leaves"], w["width_in"]) == (m["leaves"], m["width_in"])), None)
        if w is None:
            out.append(dict(m, sheets=dict(m["sheets"])))
            continue
        w["count"] += m["count"]
        for field in ("sheets", "each"):
            for sheet, n in (m.get(field) or {}).items():
                w[field] = dict(w.get(field) or {}, **{sheet: (w.get(field) or {}).get(sheet, 0) + n})
    return out


def set_names(items: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """{track: how its drawing set is called}, where a job has more than one: each question, answer and line to send then says
    whose it is, in the words the order list has over that set. stamp marks the items of such a job; {} for a job of one set."""
    from lib import plan_search as S
    from lib.plan_takeoff_plain import SET_NAME
    named = {_track(it): str(it["set_name"]) for it in items if it.get("set_name")}
    tracks = {_track(it) for it in items if it.get("kind") in (DOUBT, _LABEL_KIND, BY_DOOR)} | set(named)
    newer = len(tracks - {S._FILED}) == 1
    return {t: SET_NAME["filed"] if t == S._FILED else SET_NAME["latest"] if newer else named.get(t) or S._track_label(t, []) for t in tracks} if len(tracks) > 1 or named else {}


def _asks(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What is asked, ONE FOR EACH TYPE of a set: the doubts of one group (the doors of a type in a table with a row for every
    door; one mark in two equal schedules), and the size labels of one tag. A type its doors already put in doubt, or
    whose width goes door by door, is never asked again for its labels."""
    known = {(_track(it), str(it.get("subject"))) for it in items if it.get("kind") == BY_DOOR or it.get("kind") == DOUBT and it.get("by_width")}
    got: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    sets = set_names(items)
    for it in items:
        ask = _ask_of(it)
        if ask is None:
            continue
        label = it.get("kind") == _LABEL_KIND
        if label and (_track(it), ask["mark"]) in known:
            continue
        key = (_track(it), "label" if label else "door", ask["mark"] if label else str(it.get("group") or f"{ask['family']}#{ask['mark']}#{ask['stated']:g}"))
        have = got.get(key)
        content = dict(it.get("content") or {})
        if have is None:
            got[key] = dict(ask, building=it.get("building"), track=_track(it), set=sets.get(_track(it)), members=[it], marks=[ask["mark"]], content=content, type=it.get("group_type"))
            continue
        have["members"].append(it)
        have["content"].update(content)
        if not label and ask["mark"] in have["marks"]:
            continue                                # the same doors, on another copy of the row
        if label and ask["stated"] != have["stated"]:
            continue
        have["marks"] += [ask["mark"]] if ask["mark"] not in have["marks"] else []
        have["plan"], have["left"] = _add(have["plan"], ask["plan"]), _add(have["left"], ask["left"])
        have["places"] = have["places"] + ask["places"]
        have["agree"] = have["agree"] if label else have["agree"] + ask["agree"]
        have["bare"] = have["bare"] if label else have["bare"] + ask["bare"]
        have["unsure"] = bool(have.get("unsure") or ask.get("unsure"))
        have["remark"], have["note"] = have["remark"] or ask["remark"], have["note"] or ask["note"]
    for ask in got.values():
        ask["plan"].sort(key=lambda w: (-w["count"], w["leaves"], w["width_in"]))
        top = ask["plan"][0]
        ask["places"].sort(key=lambda p: (p["leaves"], p["width_in"]) != (top["leaves"], top["width_in"]))
        if ask["type"]:
            ask["mark"] = ask["type"]
    return list(got.values())


def items_of(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [r for r in records if r.get("kind") in (DOUBT, _LABEL_KIND, BY_DOOR)]


def _key(project_id: Any, ask: Dict[str, Any]) -> str:
    sizes = ",".join(f"{w['leaves']}x{w['width_in']:g}" for w in sorted(ask["plan"], key=lambda w: (w["leaves"], w["width_in"])))
    return PREFIX + hashlib.sha1(f"{project_id}|{ask['track']}|{ask['family']}|{ask['mark']}|{ask['stated']:g}|{sizes}".encode()).hexdigest()[:20]


def _pictured(ask: Dict[str, Any]) -> Tuple[str, str]:
    return str(ask["schedule_place"]["sheet"]), str(ask["places"][0]["sheet"])


def _shown(ask: Dict[str, Any]) -> str:
    return hashlib.sha1("|".join(ask["content"].get(s, "") for s in _pictured(ask)).encode()).hexdigest()[:20]


def _known(ask: Dict[str, Any]) -> bool:
    return all(ask["content"].get(s) for s in _pictured(ask))


def stamp_of(answers: Optional[Dict[str, Dict[str, Any]]], gid: str) -> str:
    prev = (answers or {}).get(gid) or {}
    return f"{prev.get('choice')}|{prev.get('answered_at')}"


def _value(w: Dict[str, Any]) -> str:
    """A plan size's own button value: the size itself, so an answer never moves to another one when the counts change."""
    return f"{PLAN}:{w['leaves']}x{w['width_in']:g}"


def _choices(ask: Dict[str, Any], waiting: bool = False) -> List[Dict[str, Any]]:
    """`waiting`: the question is with the architect. "Not sure" would take it back from there; "No answer yet" leaves it."""
    noun, many = ask["kind_of"], len(ask["plan"]) > 1
    out = [{"value": SCHEDULE, "text": ask["says"], "small": "the schedule's size", "suggested": not ask["note"], "width_in": ask["stated"]}]
    for w in ask["plan"]:
        out.append({"value": _value(w), "text": _w(w), "small": f"the plan's size at {_units(noun, w['count'])}" if many and w.get("counted", True) else "the plan's size",
                    "suggested": False, "width_in": w["leaves"] * w["width_in"]})
    if many:
        out.append({"value": EACH, "text": f"Each {noun} as the plan prints it", "small": _and([f"{_w(w)} at {w['count']}" for w in ask["plan"]]), "suggested": False})
    if _one_bigger(ask):
        out.append({"value": FRAME, "text": "The bigger one includes the frame", "small": _small_one(ask), "suggested": False})
    out.append({"value": ARCHITECT, "text": "Ask the architect again" if waiting else "Ask the architect", "small": "", "suggested": False})
    out.append({"value": NOT_SURE, "text": "No answer yet" if waiting else "Not sure", "small": "", "suggested": False})
    return out


def _small_one(ask: Dict[str, Any]) -> str:
    """What "The bigger one includes the frame" orders, and for which doors."""
    every_one = ask["stated"] > ask["plan"][0]["width_in"] and _apart(ask)
    return f"order {(_pick(ask, FRAME) or ('', 0))[0]}" + (f" for every {ask['kind_of']} of this type" if every_one else "")


def _one_bigger(ask: Dict[str, Any]) -> bool:
    """"The bigger one" says one size only where there are two in all."""
    return len(ask["plan"]) == 1 and ask["plan"][0]["leaves"] == 1


def _name(ask: Dict[str, Any]) -> str:
    """Door type D-2; Door type A (doors 101, 102, 103 and 3 more); Door type D-2 (Latest drawings)."""
    noun, marks = ask["kind_of"], ask["marks"]
    more = f" and {len(marks) - 3} more" if len(marks) > 3 else ""
    return f"{noun.capitalize()} type {ask['mark']}" + (f" ({noun}{'' if len(marks) == 1 else 's'} {', '.join(marks[:3])}{more})" if ask["type"] else "") + _in_set(ask)


def _in_set(ask: Dict[str, Any]) -> str:
    """Whose door it is, where a job has two buildings or two drawing sets: " in building A (Latest drawings)"."""
    return (f" in {ask['building']}" if ask.get("building") else "") + (f" ({ask['set']})" if ask.get("set") else "")


def _says(ask: Dict[str, Any]) -> str:
    return _and([_w(w) for w in ask["plan"]])


def _the_rest(ask: Dict[str, Any]) -> str:
    """The doors of the type an answer is not about."""
    return " and ".join(f"{_units(ask['kind_of'], w['count'])} with {_w(w)}" for w in ask["left"])


def _plan_noun(ask: Dict[str, Any]) -> str:
    return "floor plan" if all(w.get("counted", True) for w in ask["plan"]) else "plan"


def _apart(ask: Dict[str, Any]) -> int:
    """How many doors of the type an answer is not about."""
    return ask["agree"] + (ask["bare"] or 0) + sum(w["count"] for w in ask["left"])


def _how_many(ask: Dict[str, Any]) -> str:
    """How many doors the question is about, or, on plans nothing is counted from, how many places print it."""
    n = sum(w["count"] for w in ask["plan"] if w.get("counted", True))
    if n:
        total = n + _apart(ask)
        return f"{n} of {_units(ask['kind_of'], total)}" if total > n else _units(ask["kind_of"], n)
    n = sum(w["count"] for w in ask["plan"])
    return f"Printed at {_units('place', n)} on a plan the app does not count from"


def _surely(ask: Dict[str, Any], n: int) -> str:
    """" that is surely its own", after "no width printed", where some of those doors have a width near them that is not used."""
    return "" if not ask.get("unsure") else f" that is surely {'its' if n == 1 else 'their'} own"


def _the_others(ask: Dict[str, Any]) -> str:
    """What becomes of the doors of the type the question is not about."""
    n, left = ask["agree"] + (ask["bare"] or 0), sum(w["count"] for w in ask["left"])
    if left:
        return (f"{'1 other stays' if n == 1 else f'{n} others stay'} {ask['says']}. " if n else "") + \
            f"This is not about {_the_rest(ask)}: {'its size stays' if left == 1 else 'their sizes stay'} to settle on the order list"
    return "" if not n else f"The other {'one stays' if n == 1 else f'{n} stay'} {ask['says']}"


def _floors_alike(ask: Dict[str, Any]) -> str:
    """Why more doors are counted than places are shown: one sheet stands for several floors."""
    n = sum(w["count"] for w in ask["plan"] if w.get("counted", True))
    places = len(ask["places"]) if ask["more"] is None else sum(sum((w.get("each") or {}).values()) for w in ask["plan"])
    return f"One plan can stand for several floors: {_units('place', places)} on the plans, {_units(ask['kind_of'], n)} in the building" if n > places > 0 else ""


def _about(ask: Dict[str, Any]) -> str:
    """"This is about 3 of 6 doors. The other 3 stay 2'-10"."; "" where the answer is about every door of the type."""
    if not _apart(ask) or not any(w.get("counted", True) for w in ask["plan"]):
        return ""
    return f"This is about {_how_many(ask)} of this type. {_the_others(ask)}."


def architect_line(ask: Dict[str, Any]) -> str:
    """What to send the architect, whole: with how many doors his answer is used for, or he answers for the whole type."""
    noun = ask["kind_of"]
    at = _and([f"{_w(w)} on {_sheets(list(w['sheets']))}" for w in ask["plan"]])
    return (f"{_name(ask)}: the {noun} schedule on sheet {ask['schedule_place']['sheet']} says {ask['says']} wide. The {_plan_noun(ask)} says {at}. "
            f"Which width is right?{' ' if _about(ask) else ''}{_about(ask)}")


def every(project_id: Any, items: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]] = None,
          me: Any = None) -> List[Dict[str, Any]]:
    """One question for each type in doubt, answered or not, most doors first. `me` is the person who looks at them."""
    out: List[Dict[str, Any]] = []
    for ask in _asks(items):
        if not _known(ask):
            continue
        gid, shown = _key(project_id, ask), _shown(ask)
        if any(q["group_id"] == gid for q in out):
            continue
        prev = (answers or {}).get(gid) or {}
        choices = _choices(ask, prev.get("shown") == shown and prev.get("choice") == ARCHITECT)
        current = prev.get("shown") == shown and (prev.get("choice") in {c["value"] for c in choices} or _other(prev.get("choice")) is not None)
        picked = prev.get("choice") if current else None
        if _other(picked) is not None:              # the size the architect gave is a button of its own from then on
            choices.insert(len(ask["plan"]) + 1, {"value": picked, "text": _pick(ask, picked)[0], "small": "the size that was given", "suggested": False, "width_in": _other(picked)})
        noun, mark, plan, says = ask["kind_of"], ask["mark"], ask["plan"], ask["says"]
        first, sched = ask["places"][0], ask["schedule_place"]
        count = sum(w["count"] for w in plan)
        others = ask["places"][1:]
        at: Dict[Tuple[str, str], List[str]] = defaultdict(list)
        if ask["more"] is None:
            for p in others:
                at[(str(p["sheet"]), _w(p))].append(p.get("near") or "")
        else:                                       # labels: how many each sheet prints, less the one pictured
            for w in plan:
                for sheet, n in w["each"].items():
                    n -= sheet == str(first["sheet"]) and w["width_in"] == first["width_in"]
                    if n:
                        at[(sheet, _w(w))] += [""] * n
        others_n = sum(len(v) for v in at.values())
        both = [(ask["stated"], says)] + [(w["leaves"] * w["width_in"], _w(w)) for w in plan]
        same = ", ".join(f"{text} is {_inch(v) if text == feet(v) else feet(v)}" for v, text in both if " mm" not in text)
        remark = (f' The schedule also says "{ask["remark"]}" for this type, about its height.' if ask.get("remark") else "")
        note = ask["note"]
        many = (f" The plan prints {len(plan)} different sizes for this type. One size is then ordered for all of these {noun}s; to keep each {noun} as it is printed, "
                f"tap that answer." if len(plan) > 1 else "")
        has = f', and {_note_words(note)}' if note else ""
        listed = (f"The schedule also {_note_words(note)}. It does not say which size that is about, so no size is suggested. Look at both places, or ask the architect."
                  if note else f"The schedule is the list the {noun}s are ordered from, so its size is suggested.")
        agree = (f" At {_units('other ' + noun, ask['agree'])} of this type the plan prints {says}, as the schedule: "
                 f"nothing is asked about {'it' if ask['agree'] == 1 else 'them'}." if ask["agree"] else "")
        bare = (f" At {_units('more ' + noun, ask['bare'])} of this type the plan prints no width{_surely(ask, 1)}: {'it stays' if ask['bare'] == 1 else 'they stay'} {says}, "
                f"as the schedule says, whatever you answer." if ask["bare"] else "")
        frame = (f" If the bigger figure is the opening with its frame, say so: the {noun} itself is then the smaller one{', for every ' + noun + ' of this type' if ask['stated'] > plan[0]['width_in'] else ''}."
                 if _one_bigger(ask) else "")
        who = _who(prev) if current else ""
        out.append({
            "kind": KIND, "group_id": gid, "spot_id": gid, "tag": mark, "kind_of": noun, "track": ask["track"], "family": ask["family"],
            "sheet": str(first["sheet"]), "floor": _sheets([s for w in plan for s in w["sheets"]] or [str(first["sheet"])]), "callout": "", "hidden": False,
            "question": f"{_name(ask)}. The {noun} schedule says {says} wide{has}. The {_plan_noun(ask)} says {_says(ask)}. Which size will you order?".replace('.". The', '." The'),
            "where": ". ".join(x for x in (same, _how_many(ask), _the_others(ask), _floors_alike(ask)) if x) + ".",
            "help": f"The drawings give this {noun} {'two' if len(plan) == 1 else len(plan) + 1} widths. "
                    f"{listed}{many}{frame}{agree}{bare}{remark}{ask.get('look') or ''}",
            "choices": choices, "suggested": None if note else SCHEDULE,
            "buttons": {"not_sure": "Not sure"}, "verdicts": {c["value"]: c["value"] for c in choices},
            "alt": f"Two places. On top the {noun} schedule, sheet {sched['sheet']}, says {says}. Under it the {_plan_noun(ask)}, "
                   f"sheet {first['sheet']}, says {_w(first)}.",
            "also_line": f"Also at {others_n} more place{'' if others_n == 1 else 's'}" if others_n else "",
            "also_notes": [{"n": i, "sheet": f"Sheet {s}", "quote": f"{len(rooms)} with {w}" + _rooms(rooms)}
                           for i, ((s, w), rooms) in enumerate(sorted(at.items()))],
            "places": [{"sheet": sched["sheet"], "box": sched["box"], "mark_box": sched["mark_box"], "role": "schedule", "text": says},
                       {"sheet": first["sheet"], "box": first["box"], "label": first["label"], "tag": first["tag"], "role": "plan",
                        "text": _w(first), "name": _plan_noun(ask).capitalize()}],
            "count": count, "set": ask.get("set") or "", "building": ask.get("building") or "", "shown": shown, "evidence": shown, "answer": prev.get("answer") if current else None,
            "picked": picked, "seen": stamp_of(answers, gid), "building_blocked_by": [],
            "architect_line": architect_line(ask), "about": _about(ask), "waiting": picked == ARCHITECT, "from_architect": bool(current and prev.get("asked_architect")),
            "chosen": _chosen(ask, picked, prev), "marks": list(ask["marks"]),
            "chosen_by": who, "name": _name(ask), **_asked_words(prev if current else {}, me),
            "finishes": f"Your answer is the size on the order list for type {mark}{_in_set(ask)}."})
    return sorted(out, key=lambda q: (q["track"], -q["count"], q["tag"]))


def _chosen(ask: Dict[str, Any], picked: Optional[str], ans: Dict[str, Any]) -> str:
    """The closing list's line of a chosen size: which type, the size, for how many doors, and what the answer said about it."""
    head = f"{ask['kind_of'].capitalize()} type {ask['mark']}{_in_set(ask)}"
    if picked == EACH:
        return f"{head}: each {ask['kind_of']} as the plan prints it, {_and([_w(w) + ' at ' + _units(ask['kind_of'], w['count']) for w in ask['plan']])}"
    got = _pick(ask, picked)
    if not got:
        return ""
    n = sum(w["count"] for w in ask["plan"] if w.get("counted", True))
    how = _units(ask["kind_of"], n + _apart(ask)) if _whole_type(ask, picked) and n else _how_many(ask).replace("Printed", "printed")
    big = f". The bigger one, {max([(ask['stated'], ask['says'])] + [(w['width_in'], _w(w)) for w in ask['plan']])[1]}, includes the frame" if picked == FRAME else ""
    return f"{head}: {got[0]}, {how}{big}{'. This is what the architect answered' if ans.get('asked_architect') else ''}"


def _rooms(rooms: Sequence[str]) -> str:
    named = sorted({r for r in rooms if r})
    return f", near {', '.join(named)}" if named else ""


def limit(questions: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """At most MAX_PER_SET door and window questions a drawing set, of every kind given, most doors first. An answered one
    keeps its place, so answering never brings up a new one; and it never drops off the screen when a new reading changes the
    counts: every question a person answered, or put to the architect, is shown, and the untouched ones fill what is left."""
    rows = sorted(questions, key=lambda q: (str(q["track"]), -int(q["count"]), str(q["tag"])))
    touched = {id(q) for q in rows if q.get("picked") or q.get("answer") or q.get("waiting")}
    left: Dict[str, int] = defaultdict(lambda: MAX_PER_SET)
    for q in rows:
        left[str(q["track"])] -= id(q) in touched
    out = []
    for q in rows:
        if id(q) not in touched:
            left[str(q["track"])] -= 1
        if id(q) in touched or left[str(q["track"])] >= 0:
            out.append(q)
    return out


def left_out(questions: Sequence[Dict[str, Any]], asked: Sequence[Dict[str, Any]], items: Sequence[Dict[str, Any]]) -> str:
    """"2 more door types still have two sizes: D-10 and D-11. See the order list.": the types no question is shown for, because a set
    has more than MAX_PER_SET or a place cannot be pictured. The screen that closes the questions says so. "" for none."""
    shown = {q["group_id"] for q in asked}
    told = {(q["track"], m) for q in questions if q["group_id"] in shown or q["answer"] == "yes" for m in q.get("marks") or []}
    names, sets = {}, set_names(items)
    for q in questions:
        if q["kind"] == KIND and q["group_id"] not in shown and q["answer"] != "yes":
            names[(q["track"], q["marks"][0])] = (q["kind_of"], f"{q['tag']}{_in_set(q)}")
            told |= {(q["track"], m) for m in q["marks"]}
    for it in items:
        key = (_track(it), str(it.get("subject")))
        if it.get("kind") == DOUBT and "Size to settle" in str(it.get("detail")) and key not in told:
            names.setdefault(key, (str(it.get("kind_of") or "door"), f"{key[1]}{f' ({sets[key[0]]})' if sets.get(key[0]) else ''}"))
    said = []
    for noun in ("door", "window"):
        got = [name for _k, (n, name) in sorted(names.items()) if n == noun]
        if got:
            rest = f"{', '.join(got[:4])} and {len(got) - 4} more" if len(got) > 5 else _and(got)
            said.append(f"{len(got)} more {noun} type{' still has' if len(got) == 1 else 's still have'} two sizes: {rest}.")
    return " ".join(said + ["See the order list."]) if said else ""


#: the widest and the narrowest size a person may type (inches)
_TYPED_IN = (12.0, 144.0)


def _other(choice: Any) -> Optional[float]:
    """The inches of "other:32.5", a size the architect gave that neither sheet prints."""
    m = re.fullmatch(rf"{OTHER}:(\d{{1,3}}(?:\.\d{{1,4}})?)", str(choice or ""))
    v = float(m.group(1)) if m else 0.0
    return v if _TYPED_IN[0] <= v <= _TYPED_IN[1] else None


def answer_doc(q: Dict[str, Any], choice: str) -> Optional[Dict[str, Any]]:
    """What an answer stores of the question, or None when it is not one of its buttons. A size on neither sheet is one only while
    the question is with the architect."""
    c = next((c for c in q["choices"] if c["value"] == choice), None)
    if c is None and _other(choice) is not None and q["waiting"]:
        c = {"text": feet(_other(choice)), "width_in": _other(choice)}
    if c is None:
        return None
    # a question put to the architect is not answered: it waits on the screen for what the architect says
    return {"choice": choice, "answer": NOT_SURE if choice in (NOT_SURE, ARCHITECT) else "yes", "said": c["text"], "width_in": c.get("width_in"), "type": q["tag"],
            "track": q["track"], "shown": q["shown"], "sizes": [x["text"] for x in q["choices"] if x["value"] == SCHEDULE or x["value"].startswith(PLAN)]}


# ── what an answer does ────────────────────────────────────────────────────

def _who(ans: Dict[str, Any]) -> str:
    return ", ".join(str(x) for x in (ans.get("answered_by_name"), ans.get("answered_by_role"), _day(ans.get("answered_at"))) if x)


def _asked_words(ans: Dict[str, Any], me: Any) -> Dict[str, Any]:
    """Whether a saved answer is the reader's own, and, over a question put to the architect, who asked and when."""
    mine, day = bool(me) and str(ans.get("answered_by") or "") == str(me), _day(ans.get("answered_at"))
    if ans.get("choice") != ARCHITECT:
        return {"mine": mine, "waiting_words": ""}
    named = [str(x) for x in (ans.get("answered_by_name"), ans.get("answered_by_role")) if x]
    who = "You" if mine else ", ".join(named) + ("," if len(named) > 1 else "") if named else "A team member"
    return {"mine": mine, "waiting_words": f"{who} asked the architect{f' on {day}' if day else ''}. What did the architect say?"}


def same_already(q: Dict[str, Any], ans: Dict[str, Any]) -> str:
    """What a person is told who gave the answer another one had just given: nothing is lost, and there is nothing to do again."""
    what = "asked the architect" if ans.get("choice") == ARCHITECT else "answered Not sure" if ans.get("choice") == NOT_SURE else f"chose {ans.get('said')}" if ans.get("width_in") is not None else f'answered "{ans.get("said")}"'
    return f"{q['kind_of'].capitalize()} type {q['tag']}{_in_set(q)}: {ans.get('answered_by_name') or 'a team member'} already {what}. It is saved."


def already(q: Dict[str, Any], ans: Dict[str, Any], me: Any = None) -> str:
    """What a person is told whose answer came after another one: who saved which size, and when. The question itself is then on
    the screen with that answer marked, to be changed or kept. `me` is that person: an own earlier answer is said as such."""
    name, who = f"{q['kind_of'].capitalize()} type {q['tag']}{_in_set(q)}", _who(ans) or "a team member"
    if me and ans.get("answered_by") == me:
        who = ", ".join(x for x in ("you", _day(ans.get("answered_at"))) if x)
    if ans.get("choice") == ARCHITECT:
        said = f"{name} was already put to the architect by {who}"
    elif ans.get("choice") == NOT_SURE:
        said = f"{name} was already left as Not sure by {who}"
    elif ans.get("width_in") is None:
        said = f'{name} was already saved as "{ans.get("said")}" by {who}'
    else:
        said = f"{name} was already saved as {ans.get('said')} by {who}"
    return f"{said}. Your answer was not saved. You can change it here."


def _day(at: Any) -> str:
    """The day at the job, New York's: Dec 24."""
    from lib.plan_dates import local_day
    day = local_day(at) if at else None
    return f"{day:%b} {day.day}" if day else ""


def _clean(text: str) -> str:
    return text.replace(";", ",")                   # a check is split at its semicolons


def _pick(ask: Dict[str, Any], choice: Optional[str]) -> Optional[Tuple[str, float]]:
    """(the size to order as printed, its width) of an answer that settles it."""
    if _other(choice) is not None:
        return feet(_other(choice)), _other(choice)
    sizes = dict([(SCHEDULE, (ask["says"], ask["stated"]))] + [(_value(w), (_w(w), w["leaves"] * w["width_in"])) for w in ask["plan"]])
    if choice == FRAME and _one_bigger(ask):
        return min(sizes.values(), key=lambda x: x[1])
    return sizes.get(str(choice))


def _whole_type(ask: Dict[str, Any], choice: Any) -> bool:
    """The answer is about every door of the type: the schedule's figure is the one that has the frame in it, so no door is that wide."""
    return choice == FRAME and _one_bigger(ask) and ask["stated"] > ask["plan"][0]["width_in"]


def _said(ask: Dict[str, Any], ans: Dict[str, Any]) -> Tuple[str, Optional[float]]:
    """(the line, the width to order). The line names the doors the answer is about, and the ones it is not."""
    choice, plan, noun = str(ans.get("choice")), ask["plan"], ask["kind_of"]
    counted = any(w.get("counted", True) for w in plan)
    both = f"The {noun} schedule says {ask['says']}, the {_plan_noun(ask)} says {_says(ask)}"
    on = _sheets([s for w in plan for s in w["sheets"]]) if any(w["sheets"] for w in plan) else ""
    who, n = _who(ans), sum(w["count"] for w in plan if w.get("counted", True))
    left = (f". Not part of this answer: {_the_rest(ask)}. Size to settle for {'it' if sum(w['count'] for w in ask['left']) == 1 else 'them'}: "
            + " or ".join([ask["says"]] + [_w(w) for w in ask["left"]])) if ask["left"] else ""
    if choice == ARCHITECT:
        return (f"Ask the architect: which width is {noun} type {ask['mark']}? {both} (sheet {ask['schedule_place']['sheet']}, "
                f"{on}). Size to settle until the architect answers, asked by {who}{left}"), None
    if ans.get("asked_architect"):
        who += f", as the architect's answer (asked by {_who(ans['asked_architect'])})"
    if choice == EACH and len(plan) > 1:
        rest = f". The other {_units(noun, _apart(ask) - sum(w['count'] for w in ask['left']))} stay {ask['says']}, as scheduled" if ask["agree"] or ask["bare"] else ""
        return (f"Size chosen: each {noun} as the plan prints it, {_and([_w(w) + ' at ' + _units(noun, w['count']) for w in plan])}, chosen by {who}. {both}{f' ({on})' if on else ''}{rest}{left}"), None
    got = _pick(ask, choice)
    if got is None:
        return "", None
    text, width = got
    gone = [w for w in plan if len(plan) > 1 and choice != _value(w)]
    over = f". Also for the {noun}s where the plan prints {_and([f'''{_w(w)} ({_units(noun, w['count'])})''' for w in gone])}" if gone else ""
    whole = _whole_type(ask, choice)
    where = (f" at the {_units(noun, n + ask['agree'] + (ask['bare'] or 0))}" if whole and left else f" for every {noun} of the type" if whole and (_apart(ask) or ask["bare"] is None) else
             f" at the {_units(noun, n) if counted else noun + 's'} where the plan prints another size" if not whole and (_apart(ask) or ask["bare"] is None) else "")
    rest = over + (f". The {_units(noun, ask['agree'])} printed {ask['says']} stay{'s' if ask['agree'] == 1 else ''} so" if ask["agree"] and not whole else "")
    both += f" ({on})" if on else ""
    if ask["bare"] and not whole:
        rest += f". The {_units(noun, ask['bare'])} with no width printed{_surely(ask, ask['bare'])} stay{'s' if ask['bare'] == 1 else ''} {ask['says']}, as scheduled"
    rest += left
    if choice == SCHEDULE:
        return f"Size chosen: {text} wide{where}, the schedule's size, chosen by {who}. {both}{rest}", width
    if choice == FRAME:
        big = max([(ask["stated"], ask["says"])] + [(w["width_in"], _w(w)) for w in plan])
        small, big = (t if " mm" in t else feet(v) for v, t in ((width, text), big))
        return f"Size chosen: order the {noun} {small} wide{where}, {big} is with its frame, said by {who}. {both}{rest}", width
    if _other(choice) is not None:
        return f"Size chosen: {text} wide{where}, a size neither sheet prints, chosen by {who}. {both}{rest}", width
    named = text + (f" ({feet(width)})" if text != feet(width) and not text.startswith("two") else "")
    return f"Size chosen: {named} wide{where}, the plan's size, chosen by {who}. {both}{rest}", width


def _settled(ask: Dict[str, Any], ans: Dict[str, Any]) -> Dict[str, str]:
    """{a printed width asked about: the size to order there} of an answer that settles it (_apart_words)."""
    if ans.get("choice") == EACH:
        return {_value(w): _w(w) for w in ask["plan"]}
    got = _pick(ask, str(ans.get("choice")))
    text = "" if got is None else feet(got[1]) if ans.get("choice") == FRAME and " mm" not in got[0] else got[0]
    return dict({_value(w): text for w in ask["plan"]}, **({"rest": text} if _whole_type(ask, ans.get("choice")) else {})) if text else {}


def apply(project_id: Any, items: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The items with every answered size said: the size chosen with who said so, or the line to send the architect. An
    answer holds only while both sheets show what they showed. A size label in doubt gets its type one item of its own
    once it can be asked, so the type's line says it too."""
    family_of = {str(it.get("subject")): str(it.get("family")) for it in items
                 if it.get("kind") in ("schedule_unit_size", "schedule_unit_type") and it.get("family")}
    said_of: Dict[int, Tuple[str, Optional[float], Dict[str, str]]] = {}
    new: List[Dict[str, Any]] = []
    for ask in _asks(items):
        if not _known(ask):
            continue
        ans = answers.get(_key(project_id, ask)) or {}
        said, width = _said(ask, ans) if ans.get("shown") == _shown(ask) else ("", None)
        settled = _settled(ask, ans) if said else {}
        it = ask["members"][0]
        if it.get("kind") == DOUBT:
            if said:
                said_of.update({id(m): (said + (f". {_look_words(m['look'])}" if m.get("look") else ""), width, settled) for m in ask["members"]})
            continue
        family = ask["family"] or family_of.get(ask["mark"])
        if family:
            new.append({"record_type": it.get("record_type"), "project_id": it.get("project_id"), "kind": DOUBT, "sheet": it.get("sheet"),
                        "subject": ask["mark"], "family": family, "track": it.get("track"), "chosen_in": width, "kind_of": ask["kind_of"],
                        "scheduled_in": ask["stated"], "scheduled_as": ask["says"], "by_width": [w for w in ask["plan"] if w.get("counted")], "settled": settled,
                        "detail": _clean(said) or
                        f"Schedule and plan disagree: the {ask['kind_of']} schedule (sheet {ask['schedule_place']['sheet']}) gives "
                        f"{ask['mark']} as {ask['says']} wide, the plans print {_says(ask)}. Counted once. "
                        f"Size to settle: {' or '.join([ask['says']] + [_w(w) for w in ask['plan']])}"})
    new += _labels_elsewhere(items, family_of)
    return [dict(it, detail=_clean(said_of[id(it)][0]), chosen_in=said_of[id(it)][1], settled=said_of[id(it)][2], person_confirmed=bool(said_of[id(it)][2]))
            if id(it) in said_of else it for it in items] + new


def _labels_elsewhere(items: Sequence[Dict[str, Any]], family_of: Dict[str, str]) -> List[Dict[str, Any]]:
    """A size only an elevation, a section or a detail prints is no floor plan's: nobody is asked, and the type's lines name the
    sheet. (The V.I.F. types have theirs already.)"""
    out = []
    by_door = {(_track(it), str(it.get("subject"))) for it in items if it.get("kind") == BY_DOOR}
    for it in items:
        got, told = _label_widths(it), it.get("labels") or {}
        family = str(it.get("family") or "") or family_of.get(str(it.get("tag")))
        if not got or not family or (_track(it), str(it.get("tag"))) in by_door or told.get("sheets") or not told.get("elsewhere") or abs(got[0] - got[1]) < SAME_SIZE_IN:
            continue
        noun, sched = _label_noun(it), next((str(p["sheet"]) for p in it.get("places") or [] if p.get("role") == "reference"), "")
        listed = f"the {noun} schedule" + (f" (sheet {told['names'].get(sched, sched)})" if sched else "")
        where = " and ".join(f"sheet {x['sheet']}" + (f" ({x['title']})" if x.get("title") else "") for x in told["elsewhere"])
        out.append({"record_type": it.get("record_type"), "project_id": it.get("project_id"), "kind": DOUBT, "sheet": it.get("sheet"), "subject": str(it.get("tag")),
                    "family": family, "track": it.get("track"),
                    "detail": _clean(f"Check on the plan: {where} prints {it.get('tag')} {_inch(got[1])} wide, {listed} says {_inch(got[0])}. "
                                     f"No floor plan the app counts from prints it. Check the size before ordering")})
    return out


# ── the order list ─────────────────────────────────────────────────────────

def order_lines(ctx: Any, records: Sequence[Dict[str, Any]], labels: Optional[Dict[Optional[str], str]] = None) -> None:
    """The widths of a V.I.F. type on every line of it: "Sizes by door: type 3 has 30\" doors 9, 2'-10\" doors 4", from
    the whole-building count where there is one. One sentence for the type, the same on each of its lines. A mark two
    schedules list has it on its lines under both. Each drawing set's lines have that set's widths, from its own count (`labels`:
    {track: how the lines name its set})."""
    from lib import plan_search as S
    from lib.plan_takeoff_export import BUILDING, DOORS_WINDOWS, Line, _of_its_set, _said_for
    seen: set = set()
    for h in records:
        if h.get("record_type") != "set_health" or h.get("kind") not in (BY_DOOR, DOUBT):
            continue
        families, by_door = [str(f) for f in h.get("families") or [h.get("family")]], h["kind"] == BY_DOOR
        shown = S._type_name(str(h.get("subject")))
        # a mark two schedules list is counted by its tags, under neither of them; where the plans say whose door is whose, only
        # the lines of its own sheets are this schedule's
        loose = f"{str(h.get('kind_of') or 'door').capitalize()} tags with no readable schedule" if len(families) > 1 or h.get("unnoted") or h.get("several") else None
        sheets = h.get("on_sheets")
        if loose:                                   # one row in two equal schedules is one finding there
            key = (h.get("track"), h.get("subject"), tuple(sheets or ()), loose)
            loose = None if key in seen else loose
            seen.add(key)

        def its(ln: Any) -> bool:
            if not _of_its_set(ln, h, labels):
                return False
            if ln.item == loose and ln.tag == str(h.get("subject")):
                return sheets is None or bool(set(sheets) & set(re.split(r"[,;]\s*", str(ln.sheets or ""))))
            return ln.item in families and ln.tag == shown
        totals = {ln.set_label: int(ln.qty) for ln in reversed(ctx.out) if its(ln) and ln.scope == BUILDING and ln.qty is not None and ln.item != loose}
        for ln in ctx.out:                          # counted sheet by sheet, floor by floor: their sum is the type's count
            if ln.item == loose and its(ln) and ln.qty is not None and ln.set_label not in totals:
                totals[ln.set_label] = sum(int(x.qty) for x in ctx.out if x.item == loose and its(x) and x.qty is not None and x.set_label == ln.set_label)
        note = "" if h.get("schedules") or h.get("no_width") or not by_door else ON_SITE
        said = False
        for lines in (ctx.out, ctx.refused):
            for i, ln in enumerate(lines):
                if its(ln):
                    said, total = True, totals.get(ln.set_label)
                    if by_door:
                        words = _clean(split_words(h, total)) + _said_for(dict(h, detail=""), labels)
                    else:                           # its first family's lines have the finding already
                        told = ln.item == families[0]
                        words = "; ".join(x for x in ("" if told else _clean(_said_for(h, labels)), _clean(_apart_words(h, total))) if x)
                    check = str(ln.check or "").replace("no door schedule was read: size not shown", "more than one door schedule lists it") if ln.item == loose else ln.check
                    lines[i] = ln._replace(check="; ".join(x for x in (check, words, note) if x))
        # A TYPE NO DOOR IS COUNTED OF has no line to stand on: what is printed at its marks is named all the same
        marks = [dict(x, confirm=0) for x in h.get("look") or [] if x.get("printed")]
        if not said and (marks or h.get("by_width")):
            noun_of = str(h.get("kind_of") or "door")
            where = sorted({str(x["sheet"]) for x in marks} | {str(x) for w in h.get("by_width") or [] for x in w.get("sheets") or []})
            # what the finding says of the count was true where its doors had a line; here that is said first, and once
            under = sorted({str(ln.item) for ln in ctx.out if ln.tag == shown and ln.qty and _of_its_set(ln, h, labels)})
            counted = f"its {noun_of}s are counted under {' and '.join(under)}" if under else f"no {noun_of} is counted by this mark"
            # (nor is one of them said to be counted by its tag beside it: lib.plan_plan_tags)
            for i, ln in enumerate(ctx.refused if not under else []):
                if ln.counted and ln.tag in (shown, str(h.get("subject"))) and _of_its_set(ln, h, labels):
                    ctx.refused[i] = ln._replace(counted=False, reason=ln.reason.replace("it is counted by its tag", "it is not counted").replace(
                        "they are counted by their tags", "they are not counted"))
            told = re.sub(r"\s*\bCounted once\.", "", _clean(_said_for(h, labels))) if h.get("by_width") else _look_words(marks)
            ctx.refused.append(Line(DOORS_WINDOWS, families[0], shown, BUILDING, "", None, "ea", (labels or {}).get(h.get("track")) or "", ", ".join(where), "", "", "",
                                    f"{shown}: {counted}. {told}"))


def _apart_words(h: Dict[str, Any], total: Optional[int]) -> str:
    """The doors of a type whose size was or is asked, size by size, so that a line never says the answer about some of them of all:
    "Sizes by door: 30\" doors 1 (A-101: 1), 2'-10\" doors 4". "" where every door has the one size."""
    noun, stated, says = str(h.get("kind_of") or "door"), h.get("scheduled_in"), str(h.get("scheduled_as") or "")
    widths = h.get("by_width") or []
    if not widths or not stated or h.get("schedules"):
        return ""
    settled, sizes, far = h.get("settled") or {}, {}, _far(widths, float(stated))
    asked = _far(_asked(widths), float(stated)) or far
    ask = " or ".join([says] + [_w(w) for w in asked])
    says = settled.get("rest") or says              # the bigger figure has the frame in it: no door of the type is that wide
    for w in widths:                                # a pair beside single doors is its own size to settle
        text = settled.get(_value(w)) or (f"{ask if w in asked and not settled else ' or '.join([str(h.get('scheduled_as') or ''), _w(w)])} (to settle)" if w in far else says)
        got = sizes.setdefault(text, [0, {}])
        got[0] += w["count"]
        for sheet, n in (w.get("sheets") or {}).items():
            got[1][sheet] = got[1].get(sheet, 0) + n
    k = sum(n for n, _s in sizes.values())
    if len(sizes) == 1 and (total == k or total is None and not h.get("agree") and not h.get("bare") or set(sizes) == {says}):
        return ""
    same = sizes.pop(says, [0, {}])[0]
    parts = [re.sub(r"\btwo ([^,]*?) leaves\b", r"pair of \1", text) + f" {noun}s {n}" + (f" ({', '.join(f'{s}: {m}' for s, m in sorted(on.items()))})" if on else "") for text, (n, on) in sizes.items()]
    if total is None:
        parts.append(f"every other {noun} {says}, as scheduled{_confirm_words(h, 0)}")
    elif total - k + same > 0:
        parts.append(f"{says} {noun}s {max(total - k, 0) + same}{_confirm_words(h, max(total - k, 0) + same)}")
    many = f". {k} {noun}s are printed with a width of their own and {total} are counted: check the count" if total is not None and k > total else ""
    return f"Sizes by {noun}: {', '.join(parts)}{many}"


def split_words(h: Dict[str, Any], total: Optional[int]) -> str:
    """"Sizes by door: 30\" doors 9, 2'-10\" doors 4"."""
    noun = str(h.get("kind_of") or "door")
    parts = [f"{'' if w['leaves'] == 1 else 'pair, ' if w.get('whole') else 'pair of '}{_plan_words(1, w['width_in'], w.get('text'))} {noun}s {w['count']}"
             + (f" ({', '.join(f'{s}: {n}' for s, n in w['sheets'].items())})" if w["sheets"] else "") for w in h["by_width"]]
    if h.get("schedules"):
        return ". ".join(x for x in (f"Sizes by {noun}: {', '.join(parts)}. In two schedules or tables: {' and '.join(h['schedules'])}", _look_words(h.get("look") or [])) if x)
    k, stated = sum(w["count"] for w in h["by_width"]), h.get("scheduled_in")
    text = h.get("scheduled_as") or (feet(stated) if stated else None)
    size = f"{text} {noun}s" if text else "size not given"
    quote = f" (the schedule says {h['scheduled_range']})" if h.get("scheduled_range") and not text else ""
    many = f"{k} {noun}s are printed with a width of their own and {total} are counted: check the count" if total is not None and k > total else ""
    if total is not None and total >= k and not h.get("all_tied"):
        if total > k:
            parts.append(f"{size} {total - k}{quote}{_confirm_words(h, total - k) if text else ''}")
    else:
        rest = "every other" if parts else "every"
        parts.append(f"{rest} {noun} {text}, as scheduled{_confirm_words(h, 0)}" if text else f"{rest} {noun}: size not given{quote}")
    return ". ".join(x for x in (f"Sizes by {noun}: {', '.join(parts)}", many, _unnoted_words(h), _look_words(h.get("look") or []), _elsewhere_words(h)) if x)


# ── the picture ────────────────────────────────────────────────────────────

PANEL_W, PANEL_H, BAND_H = 900, 290, 66
_SIZE_COLOUR, _DOOR_COLOUR = (220, 38, 38), (250, 204, 21)


def _panel(page: Any, strong: Sequence[float], light: Sequence[Sequence[float]], least_pt: float) -> Any:
    """A cut of the sheet round the boxes: the printed size in a thick red box, the mark and the door in yellow."""
    from PIL import Image, ImageDraw
    all_ = _union([strong] + [b for b in light if b])
    x, y = _centre(all_)
    w = max(least_pt, 1.25 * (all_[2] - all_[0]) + 24, (1.25 * (all_[3] - all_[1]) + 24) * PANEL_W / PANEL_H)
    w = min(w, page.width, page.height * PANEL_W / PANEL_H)
    h = w * PANEL_H / PANEL_W
    x0, y0 = min(max(0.0, x - w / 2), page.width - w), min(max(0.0, y - h / 2), page.height - h)
    img = page.render((x0, y0, x0 + w, y0 + h), max(72, int(72 * PANEL_W / w))).convert("RGB")
    img = img.resize((PANEL_W, PANEL_H), Image.LANCZOS)
    k, d = PANEL_W / w, ImageDraw.Draw(img)

    def box(b, colour, thick, pad):
        r = [(b[0] - pad - x0) * k, (b[1] - pad - y0) * k, (b[2] + pad - x0) * k, (b[3] + pad - y0) * k]
        d.rounded_rectangle(r, radius=10, outline=colour, width=thick)
    for b in light:
        if b:
            box(b, _DOOR_COLOUR, 6, 3)
    box(strong, _SIZE_COLOUR, 8, 3)
    return img


def render(schedule_page: Any, plan_page: Any, q: Dict[str, Any]) -> bytes:
    """Both places in one picture, one over the other, each under a band that says which it is and what it says."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    from lib.plan_spot_questions import _font
    sched, plan = q["places"]
    noun = "Window" if " window " in f" {q['question'].lower()} " else "Door"
    top = _panel(schedule_page, sched["box"] or sched["mark_box"], [sched["mark_box"]], 210.0)
    size = max(plan["box"][2] - plan["box"][0], plan["box"][3] - plan["box"][1])
    under = _panel(plan_page, plan["label"], [plan["box"], plan["tag"]], max(110.0, 3.0 * size))
    out = Image.new("RGB", (PANEL_W, 2 * (PANEL_H + BAND_H) + 10), (255, 255, 255))
    d = ImageDraw.Draw(out)
    y = 0
    for name, place, img in ((f"{noun} schedule", sched, top), (plan.get("name") or "Floor plan", plan, under)):
        d.rectangle((0, y, PANEL_W, y + BAND_H), fill=(23, 37, 52))
        d.text((18, y + 10), f"{name} says {place['text']}", fill=(255, 255, 255), font=_font(42))
        label = f"sheet {place['sheet']}"
        small = _font(30)
        d.text((PANEL_W - 18 - d.textlength(label, font=small), y + 19), label, fill=(203, 213, 225), font=small)
        out.paste(img, (0, y + BAND_H))
        y += BAND_H + PANEL_H + 10
    buf = BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()
