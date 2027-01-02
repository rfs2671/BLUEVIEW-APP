"""THE WALL LEGEND OF A WHOLE SET, KEYED BY TAG (2026-12-23, walls on any set).

A wall type is defined wherever the set prints it - a WALL LEGEND on the plan, a WALL TYPES sheet, a details sheet - and
the plans tag walls with it. This reads every entry on every page it is handed, keyed by its TAG, and says what a person
must settle instead of guessing:

AN ENTRY is a tag (1, 1A, 2A, P3, W-1: TAG_RE) printed left of a title line that names a wall (WALL / PARTITION / SHAFT /
CHASE / FURRING; never DETAIL, DOOR, WINDOW...). Its TEXT is the lines under the title in its column, down to the next
entry; its DRAWING TEXT is what the section beside it prints (above the title, in its column, back to the entry above;
or to the right of the text, inside its rows).

ITS THICKNESS, from (in this order, never a guess):
  1. the printed OVERALL dimension of its section: the one dimension on the top row of the section's dimensions when a
     row of layer dimensions lies under it, or the section's only dimension;
  2. the sum of the section's printed layer dimensions (one row of them, no overall);
  3. the LAYER SUM of its text, only when EVERY thickness in the text is a known kind (CLOSED VOCABULARY: boards by
     layers, studs, EIFS / rigid insulation, concrete / masonry, channels / furring, an air or shaft space; cavity
     insulation and spacing @16" O.C. add nothing). One unknown thickness, a "min" or an alternative ("TAG #1A)")
     and there is no layer sum.
  otherwise none: the legend's thickness is not stated.
  A STUD WITH NO WIDTH ("ROW OF METAL STUD @ 16" O.C.") is never given one: the entry's stud width is ASKED, and the
  question says where a width is printed elsewhere in the entry (layered set B's note: "... EACH SIDE OF 2 1/2" METAL STUD").
  "BOTTOM OF SLAB" printed at the top of its section makes it a FULL-HEIGHT type (handed to the slab questions).

TWO SHEETS DEFINING ONE TAG DIFFERENTLY (thickness more than 1/2" apart, or a different fire rating) is a CONTRADICTION
to ask - unless the heading of one of the two legends limits it ("CELLAR WALL TYPES"): a limited legend governs only the
floors it names. Pure: no database, no PDF (lines_of reads a page's text lines through lib.plan_text)."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib.plan_once import Once, page_key

#: a legend's thickness and a drawn wall's agree within this (the operator's rule)
AGREE_IN = 0.5
#: two sheets' thicknesses for one tag agree within this
SAME_IN = 0.5

TAG_RE = re.compile(r"^(?:[A-Z]{1,2}-?)?\d{1,2}[A-Z]?$")
WALL_TITLE = re.compile(r"\b(WALLS?|PARTITIONS?|SHAFT ?WALL|CHASE|FURRING)\b", re.I)
NOT_A_WALL_TITLE = re.compile(r"\b(DETAIL|DOOR|WINDOW|ROOF|STAIR DETAIL|SECTION|ELEVATION|FLOOR ASSEMBLY|CEILING"
                              r"|LED|LUMINAIRE|SCONCE|FIXTURE|LAMP|LIGHT|LIGHTING|MOUNTED|SIGN|SIGNAGE"
                              r"|CONNECTION|JUNCTION|INTERSECTION|TRANSITION|INTERFACE|JAMB|PARAPET|FLASHING|TERMINATION)\b", re.I)
#: a wall's thickness is at most this: a printed dimension above it measures something else (a room, a run: 8'-6")
MAX_THICK_IN = 36.0
RATING = re.compile(r"\((\d)\s*(?:HR|HRS|HOUR|HOURS)\b[^)]*\)|\b(\d)\s*(?:HR|HRS|HOUR)S?\.?\s+(?:FIRE\s+)?RATED\b", re.I)
#: a heading that LIMITS a legend to some floors
LIMIT = re.compile(r"\b(CELLAR|BASEMENT|SUB-?CELLAR|ROOF|BULKHEAD|PENTHOUSE|GROUND FLOOR|FIRST FLOOR|(\d+)(?:ST|ND|RD|TH) FLOOR)\b", re.I)
HEADING = re.compile(r"\b(WALL|PARTITION)\s+(TYPES?|LEGEND|SCHEDULE)\b", re.I)
FULL_HEIGHT = re.compile(r"\bBOTTOM\s+OF\s+(?:SLAB|DECK)\b|\bB\.?O\.?S\.?\b|\bTO\s+(?:U/S|UNDERSIDE)\s+OF\s+(?:SLAB|DECK)\b", re.I)

#: an inch mark: ", ”, '' (two apostrophes, as CAD text types it: 3'' RIGID INSULATION) or IN
_IN = r'(\d+[\s-]+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)\s*(?:"|”|\'\'|IN\b)'
INCH = re.compile(_IN, re.I)
DIM_ONLY = re.compile(r"^\s*(?:(\d{1,2})\s*['’]\s*-?\s*)?(?:(\d{1,2}(?:\s+\d+/\d+)?|\d+/\d+)\s*[\"”])?\s*$")

ENTRY_W = 330.0          # an entry's text column, pt to the right of its title's left edge
ENTRY_H = 420.0          # at most this far under its title
SIDE_W = 420.0           # a section to the right of the text, at most this far
ABOVE_H = 420.0          # a section above the title, at most this far
BELOW_H = 520.0          # a section under the title and its text, at most this far
MIN_THICK_IN = 2.0       # a figure thinner than this is a layer's, never a wall's
BODY_GAP = 24.0          # an entry's text ends at the first gap wider than this between two of its lines


def _num(s: str) -> float:
    s = s.strip()
    s = re.sub(r"(?<=\d)[\s-]+(?=\d+/)", " ", s)
    if " " in s:
        a, b = s.split(None, 1)
        return float(a) + float(Fraction(b))
    return float(Fraction(s)) if "/" in s else float(s)


def dim_only(text: str) -> Optional[float]:
    """Inches of a line that is a whole dimension and nothing else (1'-4", 11 1/4", 3/4", 1'-0"), else None."""
    m = DIM_ONLY.match(text or "")
    if not m or not (m.group(1) or m.group(2)):
        return None
    if not m.group(2) and "'" not in text and "’" not in text:
        return None
    return float(m.group(1) or 0) * 12.0 + (_num(m.group(2)) if m.group(2) else 0.0)


@dataclass
class Entry:
    tag: str
    sheet: str
    page: int
    title: str
    bbox: Tuple[float, float, float, float]
    text: List[str] = field(default_factory=list)
    drawing: List[str] = field(default_factory=list)
    dims: List[Tuple[float, float, float]] = field(default_factory=list)     # (inches, x, y) of the section's dimensions
    rating: Optional[int] = None
    limit: str = ""
    thick_in: Optional[float] = None
    thick_from: str = ""
    layer_sum_in: Optional[float] = None
    layer_why: str = ""
    no_width_stud: str = ""
    width_elsewhere: str = ""
    full_height: bool = False
    per_structural: bool = False
    side: str = ""            # where the sheet draws this entry's section: right / above / below
    unread: List[float] = field(default_factory=list)      # heights of the section's figures that could not be read whole
    variant_why: str = ""     # one tag of an entry that defines several, whose own thickness could not be read: why
    bound_in: Optional[float] = None       # ... and the overall the entry prints for one of them: its walls are about that

    def brief(self) -> Dict[str, Any]:
        return {"tag": self.tag, "sheet": self.sheet, "page": self.page, "title": self.title, "rating": self.rating,
                "limit": self.limit, "thick_in": self.thick_in, "thick_from": self.thick_from,
                "no_width_stud": self.no_width_stud, "width_elsewhere": self.width_elsewhere,
                "full_height": self.full_height, "bbox": [round(v, 1) for v in self.bbox],
                "materials": materials_of(self), "boards": boards_of(self),
                **({"variant_why": self.variant_why} if self.variant_why else {}), "layers": layers_of(self)}


#: WHAT A TYPE IS BUILT OF (2026-12-24): a closed list of words in the entry's own title, text and section. "MASONRY
#: EQUIVALENT" is a rating, a "CEMENT BOARD" a board: neither is concrete.
MATERIAL_WORDS = (
    ("concrete", re.compile(r"\b(?:POURED|CAST[- ]IN[- ]PLACE|REINFORCED)\s+CONCRETE\b|\bCONCRETE\s+(?:(?:LOAD[- ]?)?BEARING\s+|"
                            r"SHEAR\s+|FOUNDATION\s+|RETAINING\s+)*(?:WALL|BLOCK|MASONRY|FOUNDATION)\b|\bC\.?M\.?U\b"
                            r"|\b(?:SOLID|GROUTED|HOLLOW)\s+(?:BLOCK|MASONRY)\b|\bMASONRY\s+(?:WALL|UNIT|BLOCK)", re.I)),
    ("studs", re.compile(r"\bSTUDS?\b", re.I)),
    ("furring", re.compile(r"\bFURRING\b|\b(?:RESILIENT|HAT|METAL|MTL\.?|FURRING)\s+CHANNELS?\b", re.I)),
    ("gypsum", re.compile(r"\bGYP(?:SUM)?\b|\bG\.?\s?W\.?\s?B\b|\bSHEETROCK\b|\bDENS[- ]?(?:E[- ]?)?(?:GLASS|ARMOR)\b"
                          r"|\bDRYWALL\b|\bWALL\s?BOARD\b", re.I)),
)
BOARD_LAYERS = re.compile(r"\b(?:\d+|ONE|TWO|THREE)\s+LAYERS?\s+(?:OF\s+)?[^,;:]{0,70}?(?:GYPSUM\s+BOARD|GYPSUM|GYP\.?(?:\s*B(?:OAR)?D\.?)?"
                          r"|G\.?W\.?B\.?|SHEETROCK|DENS\w*|PANELS?)(?:[^,;:.]{0,20}?\bEACH\s+SIDE)?", re.I)


#: the next entry's own heading, run into this one's text ("16 INTERIOR PARTITION")
NEXT_ENTRY = re.compile(r"^\s*[A-Z]?\d{1,2}[A-Z]?\.?\s+(?:INTERIOR|EXTERIOR|SHAFT|CHASE|PARTITION|FURRED)\b", re.I)
#: "TAG #14A) ...": where what is said of one tag of the entry begins; "FOLLOWING BY:": where what comes after it does
VARIANT_TAG = re.compile(r"\bTAG\s*#\s*([A-Z]*\d+[A-Z]?)\)?", re.I)
FOLLOWED = re.compile(r"\bFOLLOW(?:ING|ED)\s+BY\s*[:;,]?", re.I)
_ROOT = re.compile(r"^((?:[A-Z]{1,2}-?)?\d{1,2})[A-Z]?$")


def _until_next(lines: Sequence[str]) -> str:
    mine = []
    for t in lines:
        if mine and NEXT_ENTRY.match(t):
            break
        mine.append(t)
    return " ".join(mine)


def variant_text(joined: str, tag: str) -> Optional[str]:
    """What an entry's text says of ONE of the tags it prints (2026-12-24): what is said of all of them and, stage by
    stage ("... FOLLOWING BY: ..."), its own part ("TAG #x) ..."). A stage that says nothing of this tag and nothing of
    all, but one other tag, is what this one is followed by (14A: a board and furring, followed by 14's wall). None when
    it cannot be told what follows."""
    out, begun = [], False
    for n, stage in enumerate(FOLLOWED.split(joined)):
        ms = list(VARIANT_TAG.finditer(stage))
        shared = stage[:ms[0].start()] if ms else stage
        parts = [(m.group(1).upper(), stage[m.end():ms[i + 1].start() if i + 1 < len(ms) else len(stage)]) for i, m in enumerate(ms)]
        own = [t for g, t in parts if g == tag.upper()]
        out.append(shared)
        out += own
        if not own and parts and begun:
            if len(parts) > 1:
                return None
            out.append(parts[0][1])
        begun = begun or bool(own)
    return " ".join("; ".join(x.strip(" ;,") for x in out if x.strip(" ;,")).split())


def _own_text(e: "Entry", lines: Sequence[str]) -> str:
    """The entry's lines up to the next entry's heading, without what is said of another variant of its tag."""
    joined = _until_next(lines)
    return joined if not VARIANT_TAG.search(joined) else (variant_text(joined, e.tag) or "")


def layers_of(e: "Entry") -> List[str]:
    """The entry's own layers in its words, in order: each clause that names a material or a thickness; at most eight."""
    said = [" ".join(c.split()).strip(" ,;.") for c in re.split(r"[;,]\s+|\.\s+(?=[A-Z0-9])", ABBREV_PERIOD.sub(r"\1", _own_text(e, e.text)))]
    return [c for c in said if c and (INCH.search(c) or any(rx.search(c) for _k, rx in MATERIAL_WORDS))
            and not re.match(r"^(?:USE|FOR|BASED|SEE|AS PER)\b", c, re.I)][:8]


def variants(e: "Entry", others: Sequence[str] = ()) -> List["Entry"]:
    """AN ENTRY DEFINES EVERY TAG IT PRINTS (2026-12-24): its own symbol, a second symbol beside its text and every
    "TAG #x)" of its text, when it is the same number with another letter (`others`: the tags entries of their own on the
    page define). Each is a type of its own: its own layers (variant_text) and its own thickness - the printed overall for
    the one whose layers add up to it, the sum of its layers for another, none (and why) when that cannot be read."""
    root = _ROOT.match(e.tag)
    joined = _until_next(e.text)
    kin = lambda t: root and t != e.tag and t not in others and _ROOT.match(t) and _ROOT.match(t).group(1) == root.group(1)  # noqa: E731
    in_text = [t for t in dict.fromkeys(m.group(1).upper() for m in VARIANT_TAG.finditer(joined)) if t == e.tag or kin(t)]
    symbols = [t.strip().upper() for t in e.text if TAG_RE.match(t.strip()) and kin(t.strip().upper())]
    body = [t for t in e.text if t.strip().upper() not in symbols]
    if not [t for t in in_text if t != e.tag]:
        return [replace(e, text=body)] + [replace(e, tag=t, text=body) for t in dict.fromkeys(symbols)]
    joined = _until_next(body)
    out, sums = [], {}
    for t in dict.fromkeys([e.tag] + in_text + symbols):
        own = variant_text(joined, t)
        s, why, _nw, _w = layer_sum([own]) if own else (None, "what it is made of cannot be told apart", "", "")
        sums[t] = s
        out.append((t, own, s, why))
    drawn = e.thick_in
    got = []
    for t, own, s, why in out:
        v = replace(e, tag=t, text=[own] if own else [], layer_sum_in=s, layer_why=why, no_width_stud="", width_elsewhere="")
        if e.per_structural:
            got.append(v)
            continue
        if drawn is not None and s is not None and abs(s - drawn) <= 0.1:
            v.thick_in, v.thick_from = drawn, e.thick_from
        elif s is not None and MIN_THICK_IN <= s <= MAX_THICK_IN:
            v.thick_in, v.thick_from = s, "the layers its text lists"
        else:
            v.thick_in, v.thick_from, v.bound_in = None, "", drawn
            v.variant_why = (f"the legend on {e.sheet} gives wall type {t} no exact thickness: {why or 'its layers cannot be added up'}"
                             + (f" (the {_fi(drawn)} it prints is not said to be {t}'s)" if drawn is not None else ""))
        got.append(v)
    return got


def _all_words(e: "Entry") -> str:
    return " ".join([e.title or "", _own_text(e, e.text), _own_text(e, e.drawing)])


def materials_of(e: "Entry") -> List[str]:
    """The materials the entry names (MATERIAL_WORDS), in that order; [] when it names none that can be read."""
    w = _all_words(e)
    return [k for k, rx in MATERIAL_WORDS if rx.search(w)]


def boards_of(e: "Entry") -> List[str]:
    """The entry's own words for its board layers ("2 LAYERS OF 5/8" TYPE "X" GYPSUM BOARD EACH SIDE"), at most three."""
    said = [" ".join(m.group(0).split()) for m in BOARD_LAYERS.finditer(_own_text(e, e.text))] or \
        [" ".join(m.group(0).split()) for m in BOARD_LAYERS.finditer(_own_text(e, e.drawing))]
    return list(dict.fromkeys(said))[:3]


# ── the layer sum: a closed vocabulary ───────────────────────────────────────

BOARD = (r"(?:GYP(?:SUM)?|G\.?W\.?B\.?|GWB|BD\.?|BOARD|SHEETROCK|DENSGLASS|DENS-?GLASS|DENSE-?GLASS|DENSE\s+BOARD|DENSARMOR"
         r"|DENS\s*ARMOR|CEMENT\s*BOARD|PANELS?)")
STUD = r"(?:STUDS?|STUD@)"
#: the kinds a thickness may be, each a pattern on the words AFTER the thickness (and, for boards, the layers before it)
KINDS = (
    ("stud", re.compile(r"^[,\s]*(?:\d+\s*(?:GAUGE|GA\.?)\s*|(?:GAUGE|GA\.?)\s*\d+\s*|STL\.?\s*|STEEL\s*|METAL\s*|MTL\.?\s*|C-?H\s*|USG\s*)*" + STUD, re.I)),
    ("board", re.compile(r"^[,\s]*(?:THICK\s+)?(?:TYPE\s*['\"]?[A-Z]{1,2}['\"]?\s*)?(?:FIRE[- ]?RATED\s*|FIRECODE\s*|ABUSE[- ]RESISTANT\s*|HI-?IMPACT\s*|MOLD[- ]RESISTANT\s*)*" + BOARD, re.I)),
    ("cladding", re.compile(r"^[,\s]*(?:EIFS|EPS|STUCCO|RIGID|(?:CONTINUOUS\s+)?(?:FOAM|XPS|POLYISO)|MINERAL\s+WOOL\s+BOARD)", re.I)),
    ("concrete", re.compile(r"^[,\s]*(?:POURED\s+|CAST[- ]IN[- ]PLACE\s+|C\.?I\.?P\.?\s+|REINFORCED\s+)?(?:CONCRETE|CONC\.?|CMU|BLOCK|BRICK|MASONRY)", re.I)),
    ("channel", re.compile(r"^[,\s]*(?:RESILIENT\s+CHANNEL|FURRING(?:\s+CHANNEL)?|HAT\s+CHANNEL|Z-?FURRING)", re.I)),
    ("space", re.compile(r"^[,\s]*(?:SHAFT\s+SPACE|AIR\s+SPACE|AIR\s+GAP|CAVITY\s+SPACE)", re.I)),
    ("cavity", re.compile(r"^[,\s]*(?:R-?\d+\s*)?(?:BATT\s*)?(?:SOUND\s+)?(?:ATTENUATION\s+)?(?:BLANKET\s+)?(?:INSULATION|BATT)\b.*\b(?:CAVITY|BETWEEN)", re.I)),
)
LAYERS = re.compile(r"(\d+|ONE|TWO|THREE)\s+LAYERS?\s+(?:OF\s+)?$", re.I)
#: INSULATION "WITH" A STUD is in the stud's cavity (2026-12-23, layered set B type 2: "OF 3 5/8" METAL STUD @ 16" O.C.
#: WITH 3" SOUND ATTENUATION BLANKET INSULATION"): it adds nothing to the wall, when it is no thicker than the stud
WITH_INSULATION = re.compile(r"^[,\s]*(?:R-?\d+\s*)?(?:SOUND\s+)?(?:ATTENUATION\s+)?(?:BLANKET\s+|BATT\s+)?(?:INSULATION|BATTS?)\b",
                             re.I)
WITH_BEFORE = re.compile(r"\bWITH\s*$", re.I)
#: CAVITY INSULATION named for the cavity ("4" CAVITY SPRAY FOAM INSULATION"): in the stud's cavity, no thicker than it
CAVITY_FILL = re.compile(r"^[,\s]*CAVITY\s+(?:SPRAY\s+)?(?:FOAM\s+)?(?:INSULATION|BATTS?)\b", re.I)
#: a SIZE ("36"X48"" of a sheet): never a thickness
SIZE_AFTER = re.compile(r"^\s*[X×]\s*\d", re.I)
SIZE_BEFORE = re.compile(r"\d\s*(?:\"|”|'')?\s*[X×]\s*$", re.I)
#: A THICKNESS THAT IS THE STRUCTURAL ENGINEER'S ("CAST-IN-PLACE CONCRETE SHEAR WALL (AS PER STRUCTURAL)"): the
#: structural plan decides it (structural_thickness), never the legend's other words
PER_STRUCTURAL = re.compile(r"\b(?:AS\s+)?PER\s+STRUCT(?:URAL|\.)?(?:\s+(?:DRAWINGS?|DWGS?\.?|PLANS?))?\b"
                            r"|\bSEE\s+STRUCT(?:URAL|\.)?(?:\s+(?:DRAWINGS?|DWGS?\.?|PLANS?))?\b", re.I)
#: the drafting abbreviations whose period ends no clause (a closed list)
ABBREV_PERIOD = re.compile(r"\b(GYP|BD|MTL|STL|GA|TYP|EA|DIA|CONC|INSUL|FIN|FLR|CLG)\.(?=\s)", re.I)
#: a stud's spacing: "@ 16" O.C.", "24" O.C."
ON_CENTER = re.compile(r"^\s*(?:O\.?\s*C\.?|OC\b|ON\s+CENTER)", re.I)
_WORDNUM = {"ONE": 1, "TWO": 2, "THREE": 3}
SPACING_BEFORE = re.compile(r"@\s*$")
SPACING_AFTER = re.compile(r"^\s*(?:O\.?\s*C\.?|OC\b|ON\s+CENTER|MAX\b|A\.?F\.?F\.?|ABOVE)", re.I)
UNSURE = re.compile(r"^\s*(?:MIN\b|MINIMUM\b|MAX\b|NOMINAL\b|\+/-|±|TYP\b)", re.I)
VARIANT = re.compile(r"\bTAG\s*#|\bALTERNATE\b|\bOPTION(?:AL)?\b|\bOR\s+EQUAL\b(?=.*\d\s*\")", re.I)


def _stud_widths(clause: str) -> List[str]:
    out = []
    for m in INCH.finditer(clause):
        before, after = clause[:m.start()], clause[m.end():]
        if SPACING_BEFORE.search(before) or SPACING_AFTER.match(after):
            continue
        if KINDS[0][1].match(after):
            out.append(m.group(0))
    return out


#: a clause that DEFINES a row of studs (at its start, or after ROW OF) - not one that refers to studs defined elsewhere
#: ("STEEL BRACING TO STUDS @24" O.C.")
STUD_DEFINED = re.compile(r"(?:^|\bROWS?\s+OF\s+)(?:EACH\s+SIDE\s+)?(?:\d+\s*(?:GA\.?|GAUGE)\s+)?"
                          r"(?:(?:METAL|MTL\.?|STL\.?|STEEL|WOOD|LIGHT[- ]GAUGE)\s*)?STUDS?(?:\b|@)", re.I)


def no_width_stud(text: Sequence[str]) -> str:
    """The words of the first clause that names a STUD with no width before it ("ROW OF METAL STUD @ 16" O.C."), or ""."""
    for line in text:
        for clause in re.split(r"[;.]\s+|,\s+(?![\d ]*(?:GAUGE|GA\b))", line):
            if STUD_DEFINED.search(clause.strip()) and not _stud_widths(clause):
                return clause.strip()
    return ""


def layer_sum(text: Sequence[str], *, items: Optional[List[Tuple[str, Any, str]]] = None, variants: bool = True
              ) -> Tuple[Optional[float], str, str, str]:
    """(inches or None, why none, a stud with no width - its words - or "", the stud width printed in the text - its
    words - or ""). Every thickness token must be a known kind. `items`, when given, collects each thickness read as
    (what, value, its words) - "stud", "board" ((thickness, layers)), "spacing", a cladding's first word, "concrete" -
    the material a note and a section are compared by. variants=False reads past an alternative (a reading, never a
    settled thickness)."""
    joined = " ".join(t.strip() for t in text)
    stud_widths = []
    stud_in: List[float] = []
    with_ins: List[Tuple[float, str]] = []
    total, why = 0.0, ""
    keep = items if items is not None else []
    # a drafting abbreviation's period ends no clause ("2 LAYERS 5/8" GYP. BD. TYPE 'X' EACH SIDE" is one board)
    joined = ABBREV_PERIOD.sub(r"\1", joined)
    if variants and VARIANT.search(joined):
        why = "the entry gives alternatives (" + VARIANT.search(joined).group(0).strip() + ")"
    for clause in re.split(r";\s+|\.\s+(?=[A-Z0-9])|\n", joined):
        for m in INCH.finditer(clause):
            before, after = clause[:m.start()], clause[m.end():]
            t = _num(m.group(1))
            if SPACING_BEFORE.search(before) or SPACING_AFTER.match(after):
                if ON_CENTER.match(after) or (SPACING_BEFORE.search(before) and not SPACING_AFTER.match(after)):
                    keep.append(("spacing", t, f"{m.group(0)}{after[:6].rstrip()}"))
                continue
            if SIZE_AFTER.match(after) or SIZE_BEFORE.search(before):
                continue                      # a size (36"X48"), not a thickness
            if re.search(r"(?:^|[\s(,])(?:R|STC|U)\s*-\s*$", before, re.I):
                continue                      # an R-value or a rating number, not a thickness
            if UNSURE.match(after):
                why = why or f"a thickness is not exact ({m.group(0)}{after[:8].rstrip()})"
                continue
            kind = next((k for k, rx in KINDS if rx.match(after)), None)
            if kind is None and ((WITH_BEFORE.search(before) and WITH_INSULATION.match(after)) or CAVITY_FILL.match(after)):
                with_ins.append((t, f"{m.group(0)}{after[:24].rstrip()}"))
                continue
            if kind is None:
                why = why or f"a thickness of a kind it does not know: {m.group(0)}{after[:24].rstrip()}"
                continue
            if kind == "cavity":
                continue
            lm0 = LAYERS.search(before)
            nxt = INCH.search(after)
            words = f"{lm0.group(0) if lm0 else ''}{m.group(0)}{after[:min(26, nxt.start() if nxt else 26)]}".strip()
            if kind == "stud":
                stud_widths.append(f"{m.group(0)}{after[:20].rstrip()}")
                stud_in.append(t)
                keep.append(("stud", t, words))
                total += t
                continue
            n, each = 1, 1
            lm = LAYERS.search(before)
            if kind == "board":
                if lm:
                    n = _WORDNUM.get(lm.group(1).upper()) or int(lm.group(1))
                # EACH SIDE in the board's own words (up to the next comma) doubles it
                if re.search(r"\bEACH\s+SIDE\b|\bBOTH\s+SIDES\b|\bE\.S\.(?=\s|$)", after.split(",")[0], re.I):
                    each = 2
                keep.append(("board", (t, n * each), words))
            elif kind == "cladding":
                keep.append((after.strip().split()[0].upper().strip(",") if after.strip() else kind, t, words))
            else:
                keep.append((kind, t, words))
            total += t * n * each
    for t, words in with_ins:
        if not stud_in or t > min(stud_in) + 1e-6:
            why = why or f"insulation thicker than its stud, or with no stud: {words}"
    nowidth = no_width_stud(text)
    if nowidth and not why:
        why = f"a stud with no width: {nowidth}"
    return (None if why or total <= 0 else round(total, 3)), why, nowidth, "; ".join(stud_widths)


def _reading(items: Sequence[Tuple[str, Any, str]], borrow_stud: Optional[float] = None) -> Optional[float]:
    """The thickness a source's items add up to; a source naming no stud width borrows `borrow_stud` (the other
    source's one stud), said by the caller."""
    tot, studs = 0.0, 0
    for k, v, _w in items:
        if k == "spacing":
            continue
        if k == "stud":
            studs += 1
        tot += v[0] * v[1] if k == "board" else v
    if not studs and borrow_stud is not None:
        tot += borrow_stud
    return round(tot, 3) if tot > 0 else None


def note_vs_section(e: "Entry") -> Dict[str, Any]:
    """{"differ": [(what, the note's words, the section's words)], "readings_in": [...], "note_in", "section_in"} for an
    entry that prints both a note (its text) and a section (its drawing's callouts). Compared by material, and only
    what BOTH print: a stud's width and spacing, each board's thickness and layers, each cladding's thickness. A
    source with a thickness of a kind it does not know gives no reading (it is never guessed)."""
    out: Dict[str, Any] = {"differ": [], "readings_in": [], "note_in": None, "section_in": None}
    if not e.text or not e.drawing:
        return out
    ia: List[Tuple[str, Any, str]] = []
    ib: List[Tuple[str, Any, str]] = []
    _sa, why_a, _n, _w = layer_sum(e.text, items=ia, variants=False)
    _sb, why_b, _n, _w = layer_sum(e.drawing, items=ib, variants=False)
    ok_a = not why_a or why_a.startswith("a stud with no width")
    ok_b = not why_b or why_b.startswith("a stud with no width")
    for what in sorted({k for k, _v, _x in ia} & {k for k, _v, _x in ib}):
        va = sorted(v for k, v, _x in ia if k == what)
        vb = sorted(v for k, v, _x in ib if k == what)
        if va != vb:
            out["differ"].append((what, "; ".join(x for k, _v, x in ia if k == what),
                                  "; ".join(x for k, _v, x in ib if k == what)))
    sa = [v for k, v, _x in ia if k == "stud"]
    sb = [v for k, v, _x in ib if k == "stud"]
    na = _reading(ia, sb[0] if len(sb) == 1 else None) if ok_a and (sa or len(sb) == 1) else None
    nb = _reading(ib, sa[0] if len(sa) == 1 else None) if ok_b and (sb or len(sa) == 1) else None
    out["note_in"], out["section_in"] = na, nb
    out["readings_in"] = sorted({x for x in (na, nb) if x is not None})
    return out


def readings_of(e: "Entry") -> List[float]:
    """Every thickness an OPEN entry's sources give (its note, its section, each read past an alternative): what its
    walls may be. None for a type whose thickness is the structural engineer's."""
    if e.per_structural:
        return []
    if e.variant_why:
        return [e.bound_in] if e.bound_in else []
    nv = note_vs_section(e)
    if nv["readings_in"]:
        return nv["readings_in"]
    one = layer_sum(e.text or e.drawing, variants=False)[0] if (e.text or e.drawing) else None
    return [one] if one else []


# ── a thickness that is the structural engineer's ───────────────────────────

#: a structural concrete wall's outline is on a layer whose own name holds CONCRETE (or CONC) and WALL, and none of
#: BELOW / ABOVE / DEMO (a wall drawn from another floor, or removed); a closed list
_CONC_WORDS, _WALL_WORDS, _NOT_HERE = {"CONCRETE", "CONCTETE", "CONC"}, {"WALL", "WALLS"}, {"BELOW", "ABOVE", "DEMO", "EXISTING"}
#: a wall's outline is at least this many times as long as it is thick (a column's is not)
WALL_ASPECT = 3.0


def is_concrete_wall_layer(layer: str) -> bool:
    words = set(re.findall(r"[A-Z]+", str(layer or "").split("|")[-1].split("$")[-1].upper()))
    return bool(words & _CONC_WORDS) and bool(words & _WALL_WORDS) and not words & _NOT_HERE


def structural_thickness(pages: Sequence[Dict[str, Any]], open_page, *, read_sheet=None
                         ) -> Tuple[Optional[float], str, List[Dict[str, Any]]]:
    """(the one thickness the structural set draws its concrete walls, or None; where / why; every wall read) - for a
    legend type whose thickness is the structural engineer's (Entry.per_structural). Read on every S sheet: each closed
    outline on a concrete wall layer, in a drawing whose scale verified, not framed (lib.plan_structural._hatch_kind),
    at least WALL_ASPECT long. Its short side is its thickness, to 1/8". One thickness (within SAME_IN): that one,
    cited. Several, or none: None - and why, to ask."""
    from lib import plan_structural as PSt
    if read_sheet is None:
        from lib import plan_scale
        read_sheet = plan_scale.read_sheet
    found: List[Dict[str, Any]] = []
    for page in pages:
        if not str(page.get("sheet_number") or "").strip().upper().startswith("S"):
            continue
        try:
            pg = open_page(page)
            sheet = read_sheet(pg)
        except Exception:
            continue
        hatch = [(it[1][0], it[1][1], it[2][0], it[2][1]) for d in pg.drawings
                 if PSt._is_hatch_layer(d.get("layer")) for it in d["items"] if it[0] == "l"]
        for x0, y0, x1, y1 in (leg for _box, corners, _layer in PSt.closed_outlines(pg.drawings, lambda d: is_concrete_wall_layer(d.get("layer")), None)
                               for leg in ([_box] if len(corners) == 4 else PSt.legs_of(corners))):
            if PSt._hatch_kind((x0, y0, x1, y1), hatch)[0] is not None:
                continue                                  # a braced frame or a stud wall drawn on the same layer
            short, long_ = sorted((x1 - x0, y1 - y0))
            if long_ < WALL_ASPECT * short:
                continue                                  # a column
            v = sheet.at((x0 + x1) / 2, (y0 + y1) / 2)
            if v is None or not getattr(v, "verified", False) or not getattr(v, "pt_per_in", None):
                continue
            found.append({"thick_in": round(short / v.pt_per_in * 8) / 8, "sheet": page.get("sheet_number"),
                          "page": page.get("page_number"), "viewport": v.title or v.scale_text,
                          "rect": [round(z, 2) for z in (x0, y0, x1, y1)]})
    if not found:
        return None, "no concrete wall is drawn on a structural plan whose scale verified", []
    ts = sorted(f["thick_in"] for f in found)
    if ts[-1] - ts[0] > SAME_IN:
        kinds = sorted({round(t * 2) / 2 for t in ts})
        return None, (f"the structural plans draw concrete walls {', '.join(_fi(t) for t in kinds)} thick: which one a "
                      f"wall of this type is needs its place on the structural plan"), found
    t = ts[len(ts) // 2]
    where = sorted({f"{f['sheet']} {f['viewport']}" for f in found})
    return t, f"{'; '.join(where)}: {len(found)} concrete wall{'s' if len(found) > 1 else ''}, every one {_fi(t)}", found


def settle_structural(found: Sequence[Any], got: Tuple[Optional[float], str, List[Dict[str, Any]]]) -> None:
    """Give every per-structural entry (`found`: entries, or (entry, page) pairs) the structural plan's thickness, in
    place; when there is none, say why on the entry (index() asks it)."""
    t, why, _walls = got
    for x in found:
        e = x[0] if isinstance(x, tuple) else x
        if not e.per_structural or e.thick_in is not None:
            continue
        if t is not None:
            e.thick_in, e.thick_from = float(t), f"the structural plan: {why}"
        else:
            e.layer_why = f"its thickness is the structural engineer's, and {why}"


# ── reading a page ──────────────────────────────────────────────────────────

def _cx(b):
    return (b[0] + b[2]) / 2.0


def _cy(b):
    return (b[1] + b[3]) / 2.0


def entries(lines: Sequence[Tuple[str, Sequence[float]]], sheet: str = "", page: int = 0) -> List[Entry]:
    """Every wall-type entry on one page. `lines`: [(text, (x0, y0, x1, y1))], one per text line (lib.plan_text)."""
    lines = [(str(t or "").strip(), tuple(float(v) for v in b)) for t, b in lines if str(t or "").strip()]
    tags = [(t, b) for t, b in lines if TAG_RE.match(t) and (b[2] - b[0]) < 30]
    found: List[Entry] = []
    used = set()
    for t, b in tags:
        # its TITLE: the lines that start just right of the tag, from up to two lines above it to its bottom
        cand = sorted([(tt, bb) for tt, bb in lines if bb[0] > b[2] - 1 and bb[0] - b[2] <= 30
                       and bb[3] >= b[1] - 28 and _cy(bb) <= _cy(b) + 3 and not TAG_RE.match(tt)], key=lambda c: c[1][1])
        # a line above the tag that ends a sentence belongs to the entry before it
        while cand and cand[0][1][3] < b[1] and re.search(r"[.:;]\s*$", cand[0][0]):
            cand = cand[1:]
        title = " ".join(tt for tt, _bb in cand)
        if not cand or not WALL_TITLE.search(title) or NOT_A_WALL_TITLE.search(title):
            continue
        key = tuple(id(bb) for _tt, bb in cand)
        if any(k in used for k in key):
            continue
        used.update(key)
        found.append(Entry(tag=t.upper(), sheet=sheet, page=page, title=clean_title(title),
                           bbox=(b[0], min(bb[1] for _t, bb in cand), max(bb[2] for _t, bb in cand), max(bb[3] for _t, bb in cand))))
    # each entry's text: its column, under the title, down to the next entry's title in the column
    for e in found:
        x0, top = e.bbox[0], e.bbox[3]
        nxt = min([o.bbox[1] for o in found if o is not e and o.bbox[1] > e.bbox[1] + 4
                   and abs(o.bbox[0] - x0) < ENTRY_W * 0.6] + [top + ENTRY_H])
        cand = sorted([(t, bb) for t, bb in lines if x0 - 25 <= bb[0] <= x0 + ENTRY_W * 0.6 and top - 1 <= bb[1] < nxt - 2
                       and bb[2] <= x0 + ENTRY_W + 60], key=lambda l: l[1][1])
        # the entry's text is ONE paragraph: it ends at the first gap wider than two lines
        body, bottom = [], top
        for t, bb in cand:
            if bb[1] - bottom > BODY_GAP:
                break
            body.append((t, bb))
            bottom = max(bottom, bb[3])
        e.text = [t for t, bb in sorted(body, key=lambda l: (l[1][1], l[1][0])) if dim_only(t) is None]
        e.bbox = (e.bbox[0], e.bbox[1], max([e.bbox[2]] + [bb[2] for _t, bb in body]), max([e.bbox[3]] + [bb[3] for _t, bb in body]))
    _sections(lines, found)
    for e in found:
        e.limit = heading_limit(lines, e)
        _settle(e)
    own = {e.tag for e in found}
    found = [v for e in found for v in variants(e, own)]
    # ONE PAGE, ONE TAG, TWO ENTRIES: the tag was read beside the wrong title (a reference set's plan sheets carry a key whose
    # symbols are graphics: one text tag is the nearest to three titles). Which is the tag's is not known: none is kept.
    seen: Dict[str, set] = defaultdict(set)
    for e in found:
        seen[e.tag].add((e.title, e.thick_in, e.rating))
    return [e for e in found if len(seen[e.tag]) == 1]


def clean_title(t: str) -> str:
    """A title without what is no part of it (2026-12-24): the end of a sentence before it ("RCNY S.1014.01.) INTERIOR
    PARTITION": a bracket closed that it never opened) and the commas it ends in."""
    i = t.find(")")
    if i >= 0 and "(" not in t[:i] and WALL_TITLE.search(t[i + 1:]):
        t = t[i + 1:]
    return re.sub(r"\s*,(?:\s*,)+", ",", t).strip(" ,;")


def _whole_fractions(lines):
    """[(text, bbox)] with a small fraction whose two halves were kept as two lines (a "5" raised at the start of an
    8") made one 5/8": digits half its height, in its upper half, against its first digit."""
    out, gone = [], set()
    tops = [(t, b) for t, b in lines if re.fullmatch(r"\d{1,2}", t)]
    for t, b in lines:
        m = re.fullmatch(r'(2|4|8|16|32)\s*"', t)
        if m:
            h = b[3] - b[1]
            on = [(tt, bb) for tt, bb in tops if id(bb) not in gone and bb[3] - bb[1] <= 0.75 * h
                  and b[1] - 0.5 * h <= bb[1] <= b[1] + 0.15 * h and b[1] < bb[3] < b[3] - 0.15 * h
                  and b[0] - 0.6 * h <= bb[0] <= b[0] + 0.25 * h and bb[2] >= b[0] - 0.15 * h
                  and int(tt) % 2 and int(tt) < int(m.group(1))]
            if len(on) == 1:
                gone.add(id(on[0][1]))
                out.append((f'{on[0][0]}/{m.group(1)}"', (b[0], b[1], b[0] + (b[3] - b[1]) + 1.0, b[3])))
                continue
        out.append((t, b))
    return [(t, b) for t, b in out if id(b) not in gone]


def _sections(lines, found: List[Entry]) -> None:
    """Each entry's section: its dimensions and callouts, from the entry's OWN CELL only (2026-12-24).

    A legend draws its sections to the right of the text, ABOVE the title or BELOW it, one way for the whole sheet. Which
    of the last two is decided once, from all the entries: only a section above can stand over the first title of a
    column, only one below can stand under the last. A figure between two titles is then the one's or the other's, never
    both's. Where the sheet does not prove the side, no figure above or below a title is anybody's: no thickness."""
    lines = _whole_fractions(lines)
    same_col = lambda o, e: abs(o.bbox[0] - e.bbox[0]) < ENTRY_W * 0.6                        # noqa: E731

    def flat(t, bb) -> bool:
        """Is a figure printed ACROSS the page? One taller than wide is a height, printed up the sheet - unless it is so
        short (one digit, or a stacked fraction) that its own letters stand taller than it is wide."""
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        # one half over the other and the inch mark, nothing before them: the tallest figure printed across a page
        alone = re.fullmatch(r'\d{1,2}/\d{1,2}\s*"', t)
        return dim_only(t) is None or h <= w or (h <= (2.5 if alone else 2.0) * w and (len(t) <= 2 or "/" in t))
    cells: Dict[int, Dict[str, list]] = {}
    first, last = set(), set()
    for e in found:
        x0, y0, x1, y1 = e.bbox
        over = [o.bbox[3] for o in found if o is not e and o.bbox[3] <= y0 + 2 and same_col(o, e)]
        under = [o.bbox[1] for o in found if o is not e and o.bbox[1] >= y1 - 2 and same_col(o, e)]
        prev, nxt = max(over + [y0 - ABOVE_H]), min(under + [y1 + BELOW_H])
        if not over:
            first.add(id(e))
        if not under:
            last.add(id(e))
        nobody = lambda bb: not any(o is not e and o.bbox[0] - 5 <= _cx(bb) <= o.bbox[2] + 5       # noqa: E731
                                    and o.bbox[1] - 2 <= _cy(bb) <= o.bbox[3] + 2 for o in found)
        mine = [(t, bb) for t, bb in lines if x0 - 40 <= _cx(bb) <= x0 + ENTRY_W and flat(t, bb) and nobody(bb)
                # a figure nearer to another column's title, in that column's width, is that entry's
                and not any(o is not e and not same_col(o, e) and o.bbox[0] - 40 <= _cx(bb) and x0 < o.bbox[0]
                            and abs(o.bbox[1] - y0) < ENTRY_H for o in found)]
        cells[id(e)] = {
            "right": [(t, bb) for t, bb in lines if x1 < bb[0] <= x1 + SIDE_W and bb[1] >= y0 - 25 and bb[3] <= y1 + 10
                      and not any(o is not e and o.bbox[0] <= bb[0] <= o.bbox[2] and o.bbox[1] <= _cy(bb) <= o.bbox[3]
                                  for o in found)],
            # a section above or below its title is drawn upright: its thickness reads ACROSS the page (a line taller
            # than wide there is a height - "18" MAX ABOVE FLOOR" - never a thickness)
            "above": [(t, bb) for t, bb in mine if prev - 2 <= bb[1] and bb[3] <= y0 + 1],
            "below": [(t, bb) for t, bb in mine if y1 - 1 <= bb[1] and bb[3] <= nxt + 1]}
    has = lambda e, k: any(dim_only(t) for t, _bb in cells[id(e)][k])                          # noqa: E731
    up = sum(1 for e in found if id(e) in first and has(e, "above"))
    down = sum(1 for e in found if id(e) in last and has(e, "below"))
    n_up, n_down = (sum(1 for e in found if has(e, k)) for k in ("above", "below"))
    n_any = sum(1 for e in found if has(e, "above") or has(e, "below"))
    down = down if n_down >= max(2, 0.5 * len(found)) else 0      # one figure under one entry is another detail's
    side = "above" if up and (not down or (n_up == n_any and n_down < n_any)) else \
        "below" if down and (not up or (n_down == n_any and n_up < n_any)) else \
        "above" if not n_up and not down else ""
    alone = {k: sum(1 for e in found if has(e, k) and not has(e, z)) for k, z in ((side, "right"), ("right", side))} \
        if side else {}
    for e in found:
        c = cells[id(e)]
        own = c[side] if side else []
        if own and c["right"] and side and has(e, side) and has(e, "right"):
            sec, e.side = ((own, side) if alone[side] > alone["right"] else (c["right"], "right") if alone["right"] > alone[side]
                           else ([], ""))
        else:
            sec, e.side = own + c["right"], (side if side and has(e, side) else "right")
        e.dims = [(dim_only(t), _cx(bb), _cy(bb)) for t, bb in sec if dim_only(t)]
        e.unread = [_cy(bb) for t, bb in sec if dim_only(t) is None and re.match(r"^[\d\s/'\"-]+$", t)]
        e.drawing = [t for t, bb in sorted(sec, key=lambda l: (l[1][1], l[1][0])) if dim_only(t) is None]


def heading_limit(lines: Sequence[Tuple[str, Sequence[float]]], e: Entry) -> str:
    """The floors a legend's heading limits its entries to ("CELLAR"), from the nearest WALL TYPES / WALL LEGEND heading
    above the entry in its column; "" when none limits it."""
    best = None
    for t, b in lines:
        if HEADING.search(t) and b[3] <= e.bbox[1] + 2 and abs(b[0] - e.bbox[0]) < 500:
            d = e.bbox[1] - b[3]
            if best is None or d < best[0]:
                best = (d, t)
    if not best:
        return ""
    m = LIMIT.search(best[1])
    return m.group(1).upper() if m else ""


def _per_structural(e: Entry) -> bool:
    """Whether the entry leaves its wall's thickness to the structural plan: it says so (PER_STRUCTURAL, not about the
    reinforcement: "SEE STRUCTURAL PLANS FOR REINFORCEMENT" is the rebar's) and prints no concrete thickness."""
    words = " ".join([e.title] + list(e.text))
    said = [m for m in PER_STRUCTURAL.finditer(words) if not re.match(r"[\s,)(]*(?:\w+\s+){0,2}(?:FOR\s+)?REINF", words[m.end():], re.I)]
    if not said:
        return False
    items: List[Tuple[str, Any, str]] = []
    layer_sum(list(e.text) + list(e.drawing), items=items, variants=False)
    return not any(k == "concrete" for k, _v, _w in items)


def _settle(e: Entry) -> None:
    e.per_structural = _per_structural(e)
    rm = RATING.search(" ".join([e.title] + e.text[:3]))
    e.rating = int(rm.group(1) or rm.group(2)) if rm else None
    e.full_height = bool(FULL_HEIGHT.search(" ".join(e.drawing[:3]))) or bool(
        e.drawing and FULL_HEIGHT.search(e.drawing[0]))
    s, why, _nw, widths = layer_sum(e.text)
    nowidth = no_width_stud([" ".join(e.text)]) if e.text else ""
    dnowidth = no_width_stud(e.drawing) if e.drawing else ""
    dwidths = "; ".join(w for line in e.drawing for w in _stud_widths(line))
    e.layer_sum_in, e.layer_why = s, why
    e.no_width_stud = dnowidth or nowidth
    if e.no_width_stud:
        e.width_elsewhere = widths if dnowidth and widths else (dwidths if nowidth and dwidths else "")
    rows: Dict[int, List[Tuple[float, float]]] = defaultdict(list)
    for v, x, y in e.dims:
        rows[round(y / 6.0)].append((v, x))
    keys = sorted(rows, reverse=e.side == "below")     # the overall is the outermost row: the top one of a section above, the last under one below
    torn = any(round(y / 6.0) in rows for y in e.unread)     # a figure of the row that could not be read whole
    if len(e.dims) == 1:
        e.thick_in, e.thick_from = e.dims[0][0], "the printed overall dimension"
    elif len(keys) >= 2 and (len(rows[keys[0]]) == 1 or sorted(v for v, _x in rows[keys[0]])[-2] < MIN_THICK_IN):
        e.thick_in, e.thick_from = max(v for v, _x in rows[keys[0]]), "the printed overall dimension"
        if max([sum(v for v, _x in rows[k]) for k in keys[1:]]) > e.thick_in + AGREE_IN and not (
                e.layer_sum_in and abs(e.layer_sum_in - e.thick_in) <= AGREE_IN):
            e.thick_in, e.thick_from = None, ""           # its own layers are more than it: no overall of this section
    elif len(keys) == 1 and len(rows[keys[0]]) >= 2 and not torn and not any(re.search(r"\bVARIES\b", d, re.I) for d in e.drawing):
        e.thick_in, e.thick_from = round(sum(v for v, _x in rows[keys[0]]), 3), "the sum of the printed layer dimensions"
    elif e.layer_sum_in:
        e.thick_in, e.thick_from = e.layer_sum_in, "the layers its text lists"
    if e.no_width_stud and e.thick_from == "the layers its text lists":
        if dnowidth and not nowidth and len(_stud_widths(" ".join(e.text))) == 1:
            # THE NOTE PRINTS THE STUD THE SECTION LEAVES OUT (2026-12-23): the section's callout names the stud with no
            # width, the note prints exactly one - and every one of the note's thicknesses is of a known kind
            e.thick_from = (f"the layers its note lists (the section names the stud with no width, \"{dnowidth}\"; the "
                            f"note prints it: {widths})")
            e.no_width_stud = e.width_elsewhere = ""
        else:
            e.thick_in, e.thick_from = None, ""
    if e.thick_in is not None and not (MIN_THICK_IN <= e.thick_in <= MAX_THICK_IN):
        e.thick_in, e.thick_from = None, ""           # a room's or a run's dimension beside the entry, never its thickness
    if e.per_structural and e.thick_from != "the printed overall dimension":
        # the legend's layers are the finishes ON the structure: the wall's thickness is the structural plan's
        e.thick_in, e.thick_from = None, ""
        e.layer_why = "its thickness is the structural engineer's (" + PER_STRUCTURAL.search(
            " ".join([e.title] + list(e.text))).group(0).strip() + "): read from the structural plan"


def lines_of(pdf_path: str, page_number: int) -> List[Tuple[str, Tuple[float, float, float, float]]]:
    """A page's text lines with stacked fractions rebuilt (lib.plan_text)."""
    from lib import plan_text as pt
    return pt.text_lines_at(pdf_path, page_number)


def may_hold_legend(words: Sequence[Any]) -> bool:
    """A cheap look before a page's text lines are rebuilt: two titles' words and a thickness or a rating."""
    up = [str(w[0]).upper() for w in words]
    n_wall = sum(1 for t in up if t in ("WALL", "WALLS", "PARTITION", "PARTITIONS", "WALL,"))
    return n_wall >= 2 and any(t in ("HOUR", "HR", "HRS", "STUD", "STUDS", "GYP.", "GYPSUM", "G.W.B.", "RATED") for t in up)


# ── the set ─────────────────────────────────────────────────────────────────

def _fi(x: Optional[float]) -> str:
    if x is None:
        return "no thickness"
    ft, inch = divmod(round(x * 16) / 16.0, 12)
    whole = int(inch)
    frac = Fraction(inch - whole).limit_denominator(16)
    s = (f"{whole}" if whole or not frac or ft else "") + (f" {frac}" if frac else "")
    return (f"{int(ft)}'-{s.strip() or '0'}\"" if ft else f"{s.strip()}\"")


def kind_of(title: str) -> str:
    """"concrete" / "framed" / "" from an entry's title words (closed: CONCRETE / MASONRY / CMU / BLOCK; STUD /
    PARTITION / SHAFT / CHASE / FURRING)."""
    t = re.sub(r"\bMASONRY\s+EQUIVALENT\b", " ", (title or "").upper())          # a rating, never a material
    if re.search(r"\b(CONCRETE|MASONRY|CMU|BLOCK|BRICK)\b", t):
        return "concrete"
    if re.search(r"\b(STUD|PARTITION|SHAFT|CHASE|FURRING|DRYWALL|GYPSUM)\b", t):
        return "framed"
    return ""


def index(found: Sequence[Entry]) -> Dict[str, Any]:
    """{"by_tag": {tag: [entries]}, "contradictions": [...], "asks": [...]} for a set."""
    by: Dict[str, List[Entry]] = defaultdict(list)
    for e in found:
        by[e.tag].append(e)
    contradictions, asks = [], []
    for tag, es in sorted(by.items()):
        general = [e for e in es if not e.limit]
        told = False
        for i, a in enumerate(general):
            for b in general[i + 1:]:
                if a.sheet == b.sheet or told:
                    continue
                th = a.thick_in is not None and b.thick_in is not None and abs(a.thick_in - b.thick_in) > SAME_IN
                rt = a.rating is not None and b.rating is not None and a.rating != b.rating
                ka, kb = kind_of(a.title), kind_of(b.title)
                kd = bool(ka and kb and ka != kb)
                if th or rt or kd:
                    told = True                       # one contradiction per tag: the first two sheets that disagree
                    contradictions.append({"kind": "legend_conflict", "tag": tag, "a": a.brief(), "b": b.brief(),
                                           # TWO MATERIALS (ruled 2026-12-23): the sheets name different kinds of wall
                                           "materials": [ka, kb], "material_differs": kd,
                                           "why": (f"wall type {tag}: {a.sheet} gives " + (f"\"{a.title}\", " if kd else "") + f"{_fi(a.thick_in)}"
                                                   + (f", {a.rating} hour" if rt else "") + f" ({a.thick_from or 'not stated'}); "
                                                   f"{b.sheet} gives " + (f"\"{b.title}\", " if kd else "") + f"{_fi(b.thick_in)}" + (f", {b.rating} hour" if rt else "")
                                                   + f" ({b.thick_from or 'not stated'})")})
        # ONE ENTRY, TWO SOURCES THAT DIFFER (2026-12-23): an open entry whose note and section list different layers is
        # for the architect - both quoted, never one picked
        for e in es:
            if e.thick_in is not None or e.per_structural or e.variant_why:
                continue
            nv = note_vs_section(e)
            if not nv["differ"]:
                continue
            said = "; ".join(f"the note: \"{a}\", the section: \"{b}\"" for _k, a, b in nv["differ"])
            contradictions.append({"kind": "note_vs_section", "tag": tag, "a": e.brief(), "readings_in": nv["readings_in"],
                                   "differ": [list(d) for d in nv["differ"]],
                                   "why": (f"wall type {tag} on {e.sheet}: its note and its section differ - {said}"
                                           + (f" ({' against '.join(_fi(x) for x in nv['readings_in'])} in all)"
                                              if len(nv["readings_in"]) > 1 else "")
                                           + " - ask the architect; its walls count by length, the thickness is open")})
        for e in es:
            if e.per_structural and e.thick_in is None:
                asks.append({"kind": "structural_thickness", "tag": tag, "entry": e.brief(),
                             "why": f"wall type {tag} on {e.sheet}: {e.layer_why}"})
                break
        differ = {c["a"]["sheet"] for c in contradictions if c["tag"] == tag and c["kind"] == "note_vs_section"}
        for e in es[:1] if all(x.no_width_stud == es[0].no_width_stud for x in es) else es:
            if e.no_width_stud and e.sheet not in differ:      # one question per thing: the contradiction asks it
                asks.append({"kind": "stud_width", "tag": tag, "entry": e.brief(),
                             "why": (f"wall type {tag} on {e.sheet}: \"{e.no_width_stud}\" gives no stud width"
                                     + (f"; the entry prints {e.width_elsewhere} elsewhere" if e.width_elsewhere else ""))})
    return {"by_tag": {t: [e.brief() for e in es] for t, es in by.items()}, "contradictions": contradictions, "asks": asks}


def thickest_in(found: Sequence[Entry], floor_words: str = "") -> Optional[Tuple[Optional[float], str]]:
    """(the thickest wall the set's legend prints for a floor, where) - the bound on a wall's thickness for a plan whose
    own sheet prints no legend (layered sets A and B keep theirs on a sheet of its own): the general entries and those
    limited to this floor. A bound only when EVERY such entry prints a thickness - a type with none might be the
    thickest, and a wall thicker than the bound would be missed without a word - else (None, the types with none).
    None when the set has no entry for the floor."""
    fw = (floor_words or "").upper()
    mine = [e for e in found if not e.limit or e.limit in fw]
    if not mine:
        return None
    # an OPEN type (its thickness not settled) bounds at its thickest reading (readings_of); one with no reading at
    # all bounds nothing - a wall thicker than any bound could be missed without a word
    reads = {id(e): readings_of(e) for e in mine if e.thick_in is None}
    none = sorted({e.tag for e in mine if e.thick_in is None and not reads[id(e)]}, key=lambda t: (len(t), t))
    if none:
        return None, f"no thickness was read from the set's wall legend for wall type{'s' if len(none) > 1 else ''} {', '.join(none)}"
    cands = [(float(e.thick_in), -e.page, e, False) for e in mine if e.thick_in is not None]
    cands += [(max(reads[id(e)]), -e.page, e, True) for e in mine if e.thick_in is None]
    t, _p, e, open_ = max(cands, key=lambda c: (c[0], c[1]))
    where = f"wall type {e.tag} on {e.sheet or ('p' + str(e.page))}"
    return t, (f"the thickest reading of {where} (its thickness is open: {e.layer_why or 'its note and section differ'})"
               if open_ else where)


def thicknesses_in(found: Sequence[Entry], floor_words: str = "") -> List[float]:
    """Every wall thickness the set's legend prints for a floor (its general entries and those limited to it): what
    settles the thickness of a wall drawn as overlapping bands (lib.plan_walls.merge_overlaps)."""
    fw = (floor_words or "").upper()
    return sorted({float(e.thick_in) for e in found if e.thick_in is not None and (not e.limit or e.limit in fw)})


def tags_in(found: Sequence[Entry], floor_words: str = "") -> Dict[str, Optional[float]]:
    """{tag: its thickness, or None when it has none or its entries disagree} for every tag the set's legend defines
    for a floor (its general entries and those limited to it)."""
    fw = (floor_words or "").upper()
    by: Dict[str, List[Optional[float]]] = defaultdict(list)
    for e in found:
        if not e.limit or e.limit in fw:
            by[e.tag].append(e.thick_in)
    out: Dict[str, Optional[float]] = {}
    for tag, ts in by.items():
        known = [t for t in ts if t is not None]
        out[tag] = float(known[0]) if known and len(known) == len(ts) and max(known) - min(known) <= SAME_IN else None
    return out


def legend_for(idx: Dict[str, Any], tag: str, floor_words: str = "") -> Tuple[Optional[Dict[str, Any]], str]:
    """(the entry that defines `tag` for a floor, or None, why). A legend limited to some floors governs those floors;
    otherwise the general entries, which must agree (a contradiction gives none)."""
    es = (idx.get("by_tag") or {}).get(str(tag).upper()) or []
    if not es:
        return None, "no legend in the set defines this tag"
    lim = [e for e in es if e["limit"] and e["limit"] in (floor_words or "").upper()]
    if lim:
        es = lim
    else:
        es = [e for e in es if not e["limit"]]
    if not es:
        return None, "only a legend limited to other floors defines this tag"
    known = [e for e in es if e["thick_in"] is not None]
    # (one sheet whose note and drawing of it differ defines it all the same: only its thickness is open, 2026-12-24)
    if any(c["tag"] == str(tag).upper() and c["kind"] == "legend_conflict" for c in idx.get("contradictions") or []) and not lim:
        return None, "two sheets define this tag differently"
    return (known[0] if known else es[0]), ""


# ── the pass: the set's legend, and what it says about each wall row ────────

#: the row kind of a legend question the drawings raise (lib.plan_layer_questions asks it)
LEGEND_ISSUE = "legend_issue"
#: a wall no tag reaches is offered the legend's types drawn within this many inches of it - the tag's own tolerance
#: (AGREE_IN): a type a tag could not state on it is not offered (2026-12-24)
OPTION_IN = AGREE_IN
#: WALLS THAT LOOK ALIKE (2026-12-24) share one question: one fill, and no more than this between the thinnest and thickest
ALIKE_IN = 0.5


def alike(rows: Sequence[Dict[str, Any]], offered=None) -> List[Tuple[float, List[Dict[str, Any]]]]:
    """[(the thickness they are drawn at, rows)]: wall rows in groups of one look - the same fill, ALIKE_IN from the
    thinnest to the thickest. The group with the most feet is taken first; `offered(rows)` true (a type fits them all)
    comes before feet. The thickness is their feet-weighted mean to 1/8 inch: what is DRAWN, never a type's."""
    out = []
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by[str(r["payload"].get("fill") or "")].append(r)
    for fill in sorted(by):
        rest = sorted(by[fill], key=lambda r: float(r["payload"]["thick_in"]))
        while rest:
            ts = [float(r["payload"]["thick_in"]) for r in rest]
            best, j = None, 0
            for i in range(len(rest)):
                if i and ts[i] == ts[i - 1]:
                    continue
                j = max(j, i)
                while j < len(rest) and ts[j] - ts[i] <= ALIKE_IN + 1e-6:
                    j += 1
                got = rest[i:j]
                key = (bool(offered and offered(got)), sum(float(r["payload"].get("lf") or 0) for r in got), -ts[i])
                if best is None or key > best[0]:
                    best = (key, got)
            grp = best[1]
            w = sum(float(r["payload"].get("lf") or 0) for r in grp)
            t = (sum(float(r["payload"]["thick_in"]) * float(r["payload"].get("lf") or 0) for r in grp) / w if w > 0
                 else sum(float(r["payload"]["thick_in"]) for r in grp) / len(grp))
            out.append((round(t * 8) / 8.0, grp))
            ids = {id(r) for r in grp}
            rest = [r for r in rest if id(r) not in ids]
    return out


def _tag_order(t: str) -> Tuple[int, str]:
    m = re.match(r"^(\d+)", str(t))
    return (int(m.group(1)) if m else 10 ** 6, str(t))
#: the row kind of a full-height wall type the legend draws to the bottom of the slab
LEGEND_FULL_HEIGHT = "legend_full_height"


def full_height_types(wall_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The full-height types the set's legend draws, in lib.plan_deck_height.full_height_types' shape."""
    out = []
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != LEGEND_FULL_HEIGHT:
            continue
        e = p.get("entry") or {}
        out.append({"sheet": r.get("sheet_number"), "title": e.get("title"), "tags": [p.get("tag")],
                    "layers_per_side": None, "each_side": None, "quote": p.get("quote") or "BOTTOM OF SLAB",
                    "page_id": r.get("page_id"), "page_number": r.get("page_number"), "file_id": r.get("file_id"),
                    "from": "wall legend (lib.plan_wall_legend)"})
    return out


#: a page's legend entries as printed, kept by the file's content: the pass reads the set's legend for its walls and again
#: for every track's structure, and rebuilding a sheet's text lines is most of a minute each time
_ENTRIES = Once(200)
#: the structural plans' one wall thickness, per set of structural sheets
_THICKNESS = Once(8)


def read_set(pages: Sequence[Dict[str, Any]], open_page) -> List[Tuple[Entry, Dict[str, Any]]]:
    """Every entry of every page that may hold a legend: [(entry, the page dict it is on)]. A page that fails is skipped.
    A page is read once per file content; every call gets entries of its own, as printed (settle_structural changes them)."""
    out = []
    for page in pages:
        try:
            pg = open_page(page)
            path = getattr(pg, "path", None)
            if not path or not may_hold_legend(pg.words):
                continue
            number, sheet = int(page["page_number"]), str(page.get("sheet_number") or "")
            key = page_key(pg)
            for e in _ENTRIES.get(key and (key, sheet), lambda: entries(lines_of(path, number), sheet, number)):
                out.append((e, page))
        except Exception:
            continue
    return out


def read_settled(pages: Sequence[Dict[str, Any]], open_page) -> List[Tuple[Entry, Dict[str, Any]]]:
    """The set's legend as the walls are read with it: read_set, and a type whose thickness is the structural engineer's
    ("AS PER STRUCTURAL") given the structural plan's. THE one reading for every step that opens a plan's walls."""
    found = read_set(pages, open_page)
    if any(e.per_structural for e, _p in found):
        settle_structural(found, _THICKNESS.get(_structural_key(pages, open_page), lambda: structural_thickness(pages, open_page)))
    return found


def _structural_key(pages: Sequence[Dict[str, Any]], open_page) -> Optional[tuple]:
    """What the structural sheets hold and are called; None when one of them is not a whole page of a file on disk."""
    out = []
    for p in pages:
        if str(p.get("sheet_number") or "").strip().upper().startswith("S"):
            try:
                key = page_key(open_page(p))
            except Exception:
                key = None
            if key is None:
                return None
            out.append((key, p.get("sheet_number"), p.get("page_number")))
    return tuple(out) or None


def build_up(drawn: float, beside: Sequence[Dict[str, Any]], ent: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """{"drawn_in", "with_in", "total_in"}: THE WHOLE BUILD-UP AGREES (2026-12-24) - a line drawn along the wall's face (one on
    each side at most) stands off it by a layer the entry prints, and with it the wall is as thick as the entry; else None."""
    printed = []
    for c in ent.get("layers") or []:
        m = INCH.match(c)
        if m and not SPACING_AFTER.match(c[m.end():]) and not UNSURE.match(c[m.end():]):
            printed.append(_num(m.group(1)))
    near = [b for b in beside if any(abs(float(b["in"]) - t) <= 0.25 for t in printed)]
    sums = [float(b["in"]) for b in near] + [float(a["in"]) + float(b["in"]) for a in near for b in near
                                            if (a.get("side") or 0) < (b.get("side") or 0)]
    for t in sorted(sums):
        if abs(drawn + t - float(ent["thick_in"])) <= AGREE_IN:
            return {"drawn_in": drawn, "with_in": t, "total_in": round(drawn + t, 3)}
    return None


def _apart(e: Dict[str, Any], twins: Sequence[Dict[str, Any]]) -> str:
    """The first layer of the entry that one of its `twins` (entries that read the same) does not print at that place."""
    mine = e.get("layers") or []
    for i, c in enumerate(mine):
        if any(i >= len(t.get("layers") or []) or t["layers"][i].upper() != c.upper() for t in twins):
            return c + (")" if c.count("(") > c.count(")") else "")
    return ""


#: two leaves of one wall stand no further apart than this (inches), and a leaf ends within LEAF_END_PT of the wall it goes on from
LEAF_APART_IN, LEAF_END_PT = 12.0, 3.0


def leaves(wall_rows: Sequence[Dict[str, Any]]) -> Dict[int, str]:
    """{id(row): type}: THE TWO LEAVES OF A TAGGED WALL (2026-12-25). Two walls without a type, alike and side by side over one
    stretch, one of them inside the band of a thicker TAGGED wall and against its end, share a face with it: that wall goes on as
    two leaves (a shaft, a pipe chase). What type a leaf is drawn as is not said, and it is no wall of its own to ask about with
    the closet walls of its thickness."""
    from lib.plan_takeoff_trades import pt_per_inch
    on: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") == "wall" and p.get("source") != "unlayered" and p.get("rect") and p.get("axis") in ("h", "v") \
                and p.get("thick_in") is not None and r.get("status") in ("typed", "untyped"):
            on[(r.get("page_id"), p["axis"])].append(r)
    out: Dict[int, str] = {}
    for (_page, ax), rs in on.items():
        i, j = (1, 0) if ax == "h" else (0, 1)                    # i: across the wall, j: along it
        z = lambda r: (r["payload"]["rect"][i], r["payload"]["rect"][i + 2], r["payload"]["rect"][j], r["payload"]["rect"][j + 2])  # noqa: E731
        free = [r for r in rs if r["status"] == "untyped"]
        for r in free:
            ppi, t = pt_per_inch(r["payload"].get("scale_text")), float(r["payload"]["thick_in"])
            s, e, a, b = z(r)
            other = ppi and next((q for q in free if q is not r and abs(float(q["payload"]["thick_in"]) - t) <= 0.5
                                  and abs(z(q)[2] - a) <= LEAF_END_PT and abs(z(q)[3] - b) <= LEAF_END_PT
                                  and 0 < max(z(q)[0] - e, s - z(q)[1]) <= LEAF_APART_IN * ppi), None)
            if not other:
                continue
            for w in rs:
                ws, we, wa, wb = z(w)
                if w["status"] == "typed" and w["payload"].get("tags") and float(w["payload"]["thick_in"]) > t + 1.0 \
                        and s >= ws - 1.0 and e <= we + 1.0 and min(abs(s - ws), abs(e - we)) <= 1.0 \
                        and min(abs(wb - a), abs(wa - b)) <= LEAF_END_PT:
                    out[id(r)] = out[id(other)] = str(w["payload"]["wall_type"])
    return out


def apply(found: Sequence[Tuple[Entry, Dict[str, Any]]], wall_rows: List[Dict[str, Any]], *, track: str) -> List[Dict[str, Any]]:
    """The wall rows with what the set's legend says about each TAGGED wall read from layers (a painted wall read
    without layers keeps its own legend reading, lib.plan_walls_ink), plus one LEGEND_ISSUE row per thing to ask.
    With no entry in the set, the rows are returned exactly as they were."""
    if not found:
        return wall_rows
    from lib.plan_wall_type import LEGEND_KEYS
    from lib.plan_walls import CITE, RECORD_TYPE, WALLS_VERSION
    brief = lambda e: {k: e.get(k) for k in LEGEND_KEYS}                                            # noqa: E731
    idx = index([e for e, _p in found])
    page_of = {(e.sheet, e.page): p for e, p in found}
    from lib.plan_wall_gate import give_crossed
    give_crossed(idx, wall_rows)
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("source") != "unlayered" and (p.get("kind") == "unattached_tag" or r.get("status") == "ambiguous"):
            # a wall an ANSWER may type carries the entry of every type it may be given (lib.plan_wall_type.Read.entry)
            got = {t: legend_for(idx, t, str(r.get("sheet_title") or ""))[0] for t in dict.fromkeys(
                str(t) for t in [p.get("tag")] + list(p.get("between_types") or []) + list(p.get("tags") or []) if t)}
            p["type_legends"] = {t: brief(e) for t, e in got.items() if e}
        if p.get("kind") != "wall" or r.get("status") != "typed" or not p.get("wall_type") or p.get("source") == "unlayered":
            continue
        ent, why = legend_for(idx, str(p["wall_type"]), str(r.get("sheet_title") or ""))
        if ent is None:
            p["legend_why"] = why
            continue
        p["legend"] = brief(ent)
        if ent["thick_in"] is not None and p.get("thick_in") is not None \
                and abs(float(p["thick_in"]) - float(ent["thick_in"])) > AGREE_IN:
            whole = build_up(float(p["thick_in"]), p.get("beside") or [], ent)
            if whole:
                p["built_up"] = whole
            else:
                p["legend_mismatch"] = True
    # one question per type and look (alike): its key and the thickness it states are on every wall it is about
    off: Dict[Tuple[str, float], List[Dict[str, Any]]] = defaultdict(list)
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("legend_mismatch"):
            off[(str(p["wall_type"]), float(p["legend"]["thick_in"]))].append(r)
    for (tag, _th), rs in off.items():
        for t, grp in alike(rs):
            for r in grp:
                r["payload"].update(drawn_in=t, mismatch_key=f"MISMATCH:{tag}:{t:g}"
                                    + (":" + str(r["payload"]["fill"]) if r["payload"].get("fill") else ""))
    # A WALL NO TAG REACHES (2026-12-23): the legend's types of the thickness it is drawn at - within OPTION_IN, the
    # nearest only - for the one question per thickness per set (lib.plan_layer_questions). A wall with a structural
    # wall mark is never offered a type: the structural rule settles it.
    cache: Dict[Tuple[str, str], Optional[Dict[str, Any]]] = {}
    tags = sorted(idx.get("by_tag") or {}, key=_tag_order)
    # the types the set's own tags put on walls drawn at a thickness (a tag the legend draws at another thickness is
    # not evidence of it): offered where the legend draws no type within OPTION_IN
    seen: List[Tuple[str, float, float]] = []
    askable: List[Dict[str, Any]] = []
    # a set whose plans fill their poured walls: a wall drawn without that fill is not opened on a concrete type
    fills = any((r.get("payload") or {}).get("fill") for r in wall_rows)
    leaf = leaves(wall_rows)
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") == "wall" and r.get("status") == "typed" and p.get("tags") and p.get("wall_type") \
                and p.get("thick_in") is not None and not p.get("legend_mismatch") and p.get("source") != "unlayered":
            seen.append((str(p["wall_type"]), float(p["thick_in"]), float(p.get("lf") or 0)))
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "wall" or r.get("status") != "untyped" or p.get("source") == "unlayered" \
                or p.get("thick_in") is None:
            continue
        if p.get("unknown_tags"):
            # A TAG THE LEGEND LACKS REACHES IT (2026-12-24): it is tagged, so it is in no question about untagged walls
            p["thickness_options"] = []
            p["options_why"] = f"it is tagged {', '.join(map(str, p['unknown_tags']))}, which no legend of the set defines"
            continue
        if id(r) in leaf:
            p["thickness_options"] = []
            p["options_why"] = f"it is one of the two leaves a wall tagged {leaf[id(r)]} goes on as: the drawing does not say its type"
            p["why"] = f"no tag of its own: one of the two leaves the wall tagged {leaf[id(r)]} goes on as"
            continue
        if p.get("struct_mark"):
            p["thickness_options"] = []
            p["options_why"] = f"a structural wall mark ({p['struct_mark']}) is on it: the structural rule settles it"
            continue
        if p.get("tag_reach"):
            # A TAG THAT NAMES NO WALL REACHES IT (lib.plan_walls.guess_never_beats_a_tag): asked in that tag's question
            # (which wall it names), never in its thickness's - until it is answered it is no type
            p["thickness_options"] = []
            p["options_why"] = (f"tag {p['tag_reach'][0]}'s leader reaches it and it is not settled which wall the tag "
                                "names: asked in that tag's question")
            continue
        askable.append(r)

    def fitting(grp, title) -> List[Dict[str, Any]]:
        """The legend's types within OPTION_IN of EVERY wall of the group; concrete-filled walls: never a framed type."""
        ts = [float(r["payload"]["thick_in"]) for r in grp]
        got = []
        for t in tags:
            if (t, title) not in cache:
                cache[(t, title)] = legend_for(idx, t, title)[0]
            ent = cache[(t, title)]
            if ent is None or ent.get("thick_in") is None or max(abs(float(ent["thick_in"]) - x) for x in ts) > OPTION_IN:
                continue
            if grp[0]["payload"].get("fill") and kind_of(ent["title"] or "") == "framed":
                continue
            got.append(ent)
        return got
    titles = {str(r.get("sheet_title") or "") for r in askable}
    group_of = {id(r): (t, grp) for t, grp in alike(askable, lambda g: any(fitting(g, x) for x in titles)) for r in grp}
    for r in askable:
        p = r["payload"]
        drawn, grp = group_of[id(r)]
        fill = str(p.get("fill") or "")
        near = fitting(grp, str(r.get("sheet_title") or ""))
        if fills and not fill and any(kind_of(e["title"] or "") != "concrete" for e in near):
            # the set fills its poured walls and these are not filled: a concrete type is not offered beside one that fits
            near = [e for e in near if kind_of(e["title"] or "") != "concrete"]
        says = {e["tag"]: f"{e['title']}, {_fi(e['thick_in'])}" + (f", {e['rating']} hour" if e.get("rating") else "") for e in near}
        apart = {e["tag"]: _apart(e, [o for o in near if o is not e and says[o["tag"]] == says[e["tag"]]]) for e in near}
        p["drawn_in"] = drawn
        p["thickness_options"] = [{"tag": e["tag"], "thick_in": float(e["thick_in"]), "material": kind_of(e["title"] or ""),
                                   "says": says[e["tag"]] + (f": {apart[e['tag']]}" if apart[e["tag"]] else ""),
                                   # two entries that read the same are told apart by the legend itself: pictured
                                   **({"place": {**{k: e.get(k) for k in ("sheet", "page", "bbox")},
                                                 **{k: (page_of.get((e["sheet"], e["page"])) or {}).get(k)
                                                    for k in ("file_id", "file_hash", "page_id")}}} if apart[e["tag"]] else {}),
                                   "sheet": e.get("sheet"), "legend": brief(e),
                                   **({"fill_not_drawn": True} if fills and not fill and kind_of(e["title"] or "") == "concrete" else {})}
                                  for e in near]
        if not near:
            # NO LEGEND TYPE AT THIS THICKNESS (2026-12-23): the types the set's tags put on walls drawn within OPTION_IN
            # of every wall of the group, and the type a corner tag suggests; never chosen and never pre-filled for being
            # the only one, offered in the one question per look per set
            ts = [float(x["payload"]["thick_in"]) for x in grp]
            at_ = [(t, th, lf) for t, th, lf in seen if max(abs(th - x) for x in ts) <= OPTION_IN
                   and not (fill and any(kind_of(b["title"] or "") == "framed" for b in (idx.get("by_tag") or {}).get(t, ())))]
            ft: Dict[str, float] = defaultdict(float)
            for t, _th, lf in at_:
                ft[t] += lf
            if p.get("suggested_type") and not (fill and any(
                    kind_of(b["title"] or "") == "framed" for b in (idx.get("by_tag") or {}).get(str(p["suggested_type"]), ()))):
                ft[str(p["suggested_type"])] += 0.0
            if ft:
                th_ = drawn
                p["thickness_options"] = [{"tag": t, "thick_in": th_, "material": "",
                                           "says": (f"type {t}, not in the legend's types at this thickness: tagged on "
                                                    f"{ft[t]:,.0f} ft of walls drawn {_fi(th_)} on this set"
                                                    if ft[t] else f"type {t}, suggested by the tag in this wall's corner"),
                                           "sheet": None, "from_tags": True,
                                           **({"legend": brief(e_)} if (e_ := legend_for(idx, t, str(r.get("sheet_title") or ""))[0])
                                              else {})} for t in sorted(ft, key=_tag_order)]
            else:
                p["options_why"] = (f"no {'concrete ' if fill else ''}type of the legend is within {_fi(OPTION_IN)} of "
                                    f"{_fi(drawn)}, the thickness these walls are drawn at")
        if p["thickness_options"]:
            p["thickness_key"] = (f"THICK:{drawn:g}:" + (f"{fill}:" if fill else "")
                                  + "/".join(str(o["tag"]) for o in p["thickness_options"]))
    out = list(wall_rows)
    seen_fh = set()
    for e, pg in found:
        # a FULL-HEIGHT type ("BOTTOM OF SLAB" atop its section): one row each, for the slab / deck-height questions
        if e.full_height and (e.tag, e.sheet) not in seen_fh:
            seen_fh.add((e.tag, e.sheet))
            out.append({**{k: pg.get(k) for k in CITE}, "record_type": RECORD_TYPE, "unit": None, "status": "legend",
                        "payload": {"kind": LEGEND_FULL_HEIGHT, "tag": e.tag, "track": track, "walls_version": WALLS_VERSION,
                                    "entry": e.brief(), "quote": next((t for t in e.drawing if FULL_HEIGHT.search(t)), "")}})
    # a question is asked only about a tag a counted wall carries: a contradiction no wall of the set uses changes nothing
    used = {str((r.get("payload") or {}).get("wall_type")).upper() for r in wall_rows
            if (r.get("payload") or {}).get("kind") == "wall" and r.get("status") == "typed"
            and (r.get("payload") or {}).get("source") != "unlayered" and (r.get("payload") or {}).get("wall_type")}
    for issue in list(idx["contradictions"]) + list(idx["asks"]):
        if str(issue["tag"]).upper() not in used:
            continue
        first = issue.get("a") or issue.get("entry")
        page = page_of.get((first["sheet"], first["page"])) or {}
        places = [x for x in (issue.get("a"), issue.get("b"), issue.get("entry")) if x]
        out.append({**{k: page.get(k) for k in CITE}, "record_type": RECORD_TYPE, "unit": None, "status": "open",
                    "payload": {"kind": LEGEND_ISSUE, "issue": issue["kind"], "tag": issue["tag"], "track": track,
                                "walls_version": WALLS_VERSION, "why": issue["why"],
                                "material_differs": bool(issue.get("material_differs")),
                                "places": [{**x, **{k: (page_of.get((x["sheet"], x["page"])) or {}).get(k)
                                                    for k in ("file_id", "file_hash", "page_id", "file_name")}}
                                           for x in places]}})
    return out


__all__ = ["tags_in", "note_vs_section", "readings_of", "structural_thickness", "settle_structural", "is_concrete_wall_layer", "LEGEND_ISSUE", "LEGEND_FULL_HEIGHT", "full_height_types", "thickest_in", "thicknesses_in", "MAX_THICK_IN", "read_set", "apply", "Entry", "entries", "index", "legend_for", "layer_sum", "dim_only", "lines_of", "may_hold_legend",
           "heading_limit", "AGREE_IN", "SAME_IN", "TAG_RE"]
