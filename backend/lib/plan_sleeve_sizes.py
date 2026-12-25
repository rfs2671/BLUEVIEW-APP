"""HOW BIG THE HOLE IS: the pipe's size as the drawing prints it, and the rule that turns it into a hole.

PIPE SIZE. Only a size printed at the pipe: the note beside its tag, as text or read stroke by stroke (lib.plan_stroke_text), one size for the way the
pipe goes and for its own service. Two notes that say different sizes, a figure with an unread character before it, or no inch mark: "to confirm",
with what was seen. The drawn circle is a symbol and never a size.

HOLE SIZE. The project's own note when it gives a rule for floors, quoted with its sheet; else the ONE rule a person picked; else nothing. The rule the
app proposes (SUGGESTED) is the app's and is called so. A note about a wall, a footing or a foundation is not a floor's rule."""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

UP, DOWN = "up", "down"

_FIG = r"(\d{1,2}(?:\s*-\s*\d{1,2}/\d{1,2}| \d{1,2}/\d{1,2})?|\d{1,2}/\d{1,2})"
_INCH = r"\s*(?:[\"”“]|''|’’|IN\b\.?|INCH(?:ES)?\b)\s*[ØøΦ]?"
_SERVICE = {"DCW": "cold water", "CW": "cold water", "DHW": "hot water", "HW": "hot water", "DHWR": "hot water return", "HWR": "hot water return",
            "HWC": "hot water return", "S": "sanitary", "SAN": "sanitary", "W": "sanitary", "SW": "sanitary", "V": "vent", "VENT": "vent", "ST": "storm", "SD": "storm", "RWL": "storm",
            "RL": "storm", "G": "gas", "GAS": "gas", "SPR": "sprinkler", "SP": "sprinkler", "FP": "sprinkler", "STP": "sprinkler"}
_WAYS = {"UP&DN": (UP, DOWN), "UP&DOWN": (UP, DOWN), "UP/DN": (UP, DOWN), "DN&UP": (UP, DOWN), "UP": (UP,), "DN": (DOWN,), "DOWN": (DOWN,), "RISE": (UP,), "RISE&DN": (UP, DOWN),
         "DROP": (DOWN,), "VTR": (UP,)}
#: a note's line: (its size) (what the pipe carries) (the first way it goes) and nothing before it but a leader's dash
_LINE = re.compile(r"^[-–\s]*(?:" + _FIG + _INCH + r"\s*)?((?:[A-Z]{1,4}(?:&[A-Z]{1,3})?\.?\s*)?)\s*(UP|DN|DOWN|RISE|DROP|VTR)\b(.*)$")
#: every way a line says; "from" turns it round: UP FROM BELOW is a pipe that comes through this floor's slab, DN FROM ABOVE one that does not
_WAY = re.compile(r"\b(UP|DN|DOWN|RISE|DROP|VTR)\b\.?(\s*(?:FROM|FR\.)(?!\w))?")
#: a size with a way after it, later in a line: another pipe, or the other end of this one with its own size
_NEXT = re.compile(_FIG + _INCH + r"\s*(?:[A-Z]{1,4}(?:&[A-Z]{1,3})?\.?\s*)?(?=(?:UP|DN|DOWN|RISE|DROP|VTR)\b)")
_THROUGH_ROOF = re.compile(r"\bVTR\b|\bTHR(?:U|OUGH)\s+(?:THE\s+)?ROOF\b")
#: pipe sizes that are made (nominal, inches)
NOMINAL = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 14.0, 15.0, 16.0)
#: outside of a pipe of that nominal size, inches: the larger of steel pipe and no-hub cast iron, so a hole measured from the outside is never short
OUTSIDE = {0.5: 0.84, 0.75: 1.05, 1.0: 1.315, 1.25: 1.66, 1.5: 1.9, 2.0: 2.375, 2.5: 2.875, 3.0: 3.5, 3.5: 4.0, 4.0: 4.5, 5.0: 5.563, 6.0: 6.625, 8.0: 8.625,
           10.0: 10.75, 12.0: 12.75, 14.0: 14.0, 15.0: 15.88, 16.0: 16.0}


def inches(text: Any) -> Optional[float]:
    """'1-1/2' -> 1.5; None for what is no plain size."""
    t = str(text or "").strip().strip("\"”“'’ØøΦ() ")
    m = re.fullmatch(r"(?:(\d{1,2})(?:\s*-\s*|\s+))?(\d{1,2})/(\d{1,2})|(\d{1,2})", t)
    if not m:
        return None
    if m.group(4):
        return float(m.group(4)) or None
    a, b = int(m.group(2)), int(m.group(3))
    if b not in (2, 4, 8, 16) or not 0 < a < b:
        return None
    return float(int(m.group(1) or 0) + Fraction(a, b))


def said(v: float) -> str:
    """2.5 -> 2-1/2\""""
    f = Fraction(v).limit_denominator(16)
    n, r = divmod(f.numerator, f.denominator)
    return (f"{n}" if not r else f"{n}-{r}/{f.denominator}" if n else f"{r}/{f.denominator}") + '"'


def ways_said(text: str) -> Tuple[str, ...]:
    """Every way a line of a note says a pipe goes from this floor."""
    got, last = set(), None
    for m in _WAY.finditer(text):
        up = m.group(1) in ("UP", "RISE", "VTR")
        joined = last is not None and re.fullmatch(r"[\s.&/,]*(?:AND)?\s*", text[last:m.start()])
        got.add(UP if up != (bool(m.group(2)) and not joined) else DOWN)
        last = m.end(1)
    return tuple(w for w in (UP, DOWN) if w in got)


def parse_line(line: str) -> Optional[Dict[str, Any]]:
    """{"inches" | None, "service" | None, "ways": (..), "text"} for one line of a riser's note; None when it is no such line. A line with an unread
    character ("?") before its way, or in place of a second way, is not read at all."""
    t = str(line or "").upper().replace("”", '"').replace("“", '"').replace("’", "'").strip()
    m = _LINE.match(t)
    if not m or "?" in t[:m.start(3) + 1] or re.match(r"\.?\s*(?:&|/|,|AND\b)\s*[A-Z]?\?", m.group(4)):
        return None
    word = re.sub(r"[\s.]", "", m.group(2) or "").split("&")[0]
    if word and word not in _SERVICE:
        return None
    v = inches(m.group(1)) if m.group(1) else None
    if m.group(1) and v not in NOMINAL:
        return None
    return {"inches": v, "service": _SERVICE.get(word), "ways": ways_said(t[m.start(3):]), "text": t.strip("- "), "through_roof": bool(_THROUGH_ROOF.search(t[m.start(3):]))}


def _ends_of(line: str) -> List[str]:
    """A line that gives each way a size of its own (4" UP, 3" DN) as a line for each."""
    t = str(line or "").upper().replace("”", '"').replace("“", '"').replace("’", "'").strip()
    first = _WAY.search(t)
    cuts = [m.start() for m in _NEXT.finditer(t, first.end(1))] if first else []
    if not cuts:
        return [line]
    return [t[a:b].strip().rstrip("&/, ").strip() for a, b in zip([0] + cuts, cuts + [len(t)])]


_GROUP = re.compile(r"^[-–\s]*(?:" + _FIG + r"(" + _INCH + r")?\s*)?([A-Z]{1,5})\s*(UP\s*(?:&|/|AND)\s*(?:DN|DOWN)|DN\s*(?:&|/|AND)\s*UP|UP|DN|DOWN|RISE|DROP|VTR)?\s*$")


def group_line(line: str) -> Optional[Dict[str, Any]]:
    """`parse_line` for the note of a riser GROUP, where a line may name a pipe and no way (4" SAN): its `ways` is then empty. None unless the line names
    a service. A figure without its inch mark is no size."""
    t = str(line or "").upper().replace("”", '"').replace("“", '"').replace("’", "'").strip()
    m = _GROUP.match(t)
    if not m or m.group(3) not in _SERVICE:
        return None
    v = inches(m.group(1)) if m.group(1) and m.group(2) else None
    way = re.sub(r"\s", "", m.group(4) or "").replace("AND", "&")
    return {"inches": v if v in NOMINAL else None, "service": _SERVICE[m.group(3)], "ways": _WAYS[way] if way else (), "text": t.strip("- "), "through_roof": way == "VTR"}


def note_lines(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every readable line of the note beside a riser's tag."""
    out = []
    if row.get("riser_group"):
        return [dict(p, side=side) for side, ls in sorted((row.get("note_strokes") or {}).items()) for p in map(group_line, ls) if p]
    for side, ls in sorted((row.get("note_strokes") or {}).items()):
        out += [dict(p, side=side) for p in _parsed(ls)]
    return out or _parsed(row.get("note_lines") or ())


_SIZE_ONLY = re.compile(r"^[-–\s]*" + _FIG + _INCH + r"\s*(?:[A-Z]{1,4}(?:&[A-Z]{1,3})?)?\s*$")


def _parsed(ls: Sequence[str]) -> List[Dict[str, Any]]:
    """The lines as pipes; a size alone on its line belongs to the line under it (1-1/4" / UP&DN)."""
    out, carry = [], None
    for ln in (x for q in ls for x in _ends_of(q)):
        up = str(ln or "").upper().replace("”", '"').strip()
        p = parse_line(ln)
        if not p and _SIZE_ONLY.match(up):
            carry = up
            continue
        if p and not p["inches"] and carry:
            p = parse_line(f"{carry} {up.lstrip('- ')}") or p
        carry = None
        if p:
            out.append(p)
    return out


def ways_of(row: Dict[str, Any], service: Optional[str] = None) -> Optional[Tuple[str, ...]]:
    """Which way the note says the pipe goes: (up,), (down,), (up, down); None when no line is read. The OCR's words stand in when the strokes say
    nothing, for the way only."""
    if service is None and row.get("group_systems"):
        return row_ways(row)[0] or None
    ls = _mine(note_lines(row), service)
    if ls:
        got = {w for p in ls for w in p["ways"]}
        return tuple(w for w in (UP, DOWN) if w in got) or None
    if row.get("row_index") is not None:              # one circle of several under one note: the OCR's UP and DN may be another pipe's
        return None
    n = " ".join(v for v in (row.get("note_ocr") or {}).values() if v).upper()
    if not n:
        return None
    if re.search(r"UP\s*(?:&|AND|/)\s*D", n):
        return (UP, DOWN)
    got = ways_said(n)
    return got if len(got) == 1 else None


def row_ways(row: Dict[str, Any]) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """(the ways every line of a row's note says, the ways only some of its lines say): a row of pipes side by side with one note for them all. A way all of
    them go is known of each one; a way only some go is not known of any."""
    ls = note_lines(row)
    if not ls or len(ls) != len(row.get("note_lines") or ls):
        return (), ()
    every = set.intersection(*(set(p["ways"]) for p in ls))
    some = set().union(*(set(p["ways"]) for p in ls)) - every
    return tuple(w for w in (UP, DOWN) if w in every), tuple(w for w in (UP, DOWN) if w in some)


def _mine(ls: List[dict], service: Optional[str]) -> List[dict]:
    """The lines that speak of this pipe: those that name its service; lines that name none when none does."""
    own = [p for p in ls if p["service"] and p["service"] == service]
    if own:
        return own
    if service == "hot water return" and any(p["service"] == "hot water" for p in ls):
        return []
    return [p for p in ls if not p["service"]]


def pipe_size(row: Dict[str, Any], service: Optional[str], way: str) -> Dict[str, Any]:
    """{"status": "printed" | "to_confirm", "inches", "text", "quote", "why"} of the pipe in the direction it crosses the slab."""
    ls = _mine(note_lines(row), service)
    here = [p for p in ls if way in p["ways"] or not p["ways"]]
    seen = sorted({p["inches"] for p in here if p["inches"]})
    quote = "; ".join(dict.fromkeys(p["text"] for p in here or ls)) or None
    if len(seen) == 1 and all(p["inches"] for p in here):
        return {"status": "printed", "inches": seen[0], "text": said(seen[0]), "quote": quote, "why": None}
    why = ("the notes beside it print more than one size" if len(seen) > 1 else "no size could be read beside it")
    return {"status": "to_confirm", "inches": None, "text": None, "quote": quote, "why": why}


def agreed(sizes: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """One size from the plans above and below the slab: the printed one; when both print one and they differ, to confirm with both said."""
    got = [s for s in sizes if s["status"] == "printed"]
    vals = {s["inches"] for s in got}
    if len(vals) == 1:
        return dict(got[0], plans=len(got))
    if len(vals) > 1:
        return {"status": "to_confirm", "inches": None, "text": None, "quote": "; ".join(dict.fromkeys(s["quote"] for s in got if s["quote"])),
                "why": "the plans above and below the floor print different sizes: " + " and ".join(said(v) for v in sorted(vals))}
    return dict(sizes[0]) if sizes else {"status": "to_confirm", "inches": None, "text": None, "quote": None, "why": "no size could be read beside it"}


# ── the hole ───────────────────────────────────────────────────────────────

#: what the app proposes when the project gives no rule and nobody has picked one (never applied without a person's word)
SUGGESTED = {"kind": "add", "add_in": 2.0, "over": "nominal", "text": "hole = pipe size + 2 in", "suggested_by_app": True}
#: holes are formed in these sizes; a wanted hole goes up to the next
FORMED = (2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 24.0)

_VALUE = r"(\d{1,2}(?:\s*-?\s*\d{1,2}/\d{1,2})?|\d{1,2}/\d{1,2})\s*(?:(?:[\"”“]|'')\s*(?:INCH(?:ES)?\b)?|-?\s*(?:IN\b\.?|INCH(?:ES)?\b))"
_BIGGER = re.compile(r"(?:AT LEAST|MIN(?:IMUM|\.)?(?: OF)?|NOT LESS THAN)?\s*" + _VALUE + r"\s*(?:\(?MIN(?:IMUM|\.)?\)?\s*)?(?:GREATER|LARGER|BIGGER|MORE)\s+(?:IN DIAMETER\s+)?THAN\s+(?:THE\s+)?([^.;]{0,90})")
_AROUND = re.compile(r"(?:AT LEAST|MIN(?:IMUM|\.)?(?: OF)?|NOT LESS THAN)?\s*" + _VALUE + r"\s*(?:MIN(?:IMUM|\.)?\s*)?(?:ANNULAR (?:SPACE|CLEARANCE|GAP)|CLEARANCE ALL AROUND|CLEAR ALL AROUND|ALL AROUND)")
_FOR_HOLES = re.compile(r"\bSLEEVES?\b|\bCORE[SD]?\b|\bPENETRATIONS?\b|\bOPENINGS?\b|\bHOLES?\b")
_NOT_FLOOR = re.compile(r"\bFOUNDATION|\bFOOTING|\bEXTERIOR WALL|\bBELOW GRADE|\bFOUNDATIONS?\b|\bWALL SLEEVES?\b|\bBEAMS?\b|\bJOISTS?\b|\bSTUDS?\b|\bDUCT")
_WALL_ONLY = re.compile(r"\bWALLS?\b|\bPARTITIONS?\b")
_FLOOR = re.compile(r"\bFLOORS?\b|\bSLABS?\b")


def text_of_words(boxes: Sequence[tuple]) -> str:
    """The sheet's words as one text; a small figure set over another, with an inch mark or the word inch after it, is their fraction."""
    out: List[str] = []
    ws = [b for b in boxes if str(b[0]).strip()]
    i = 0
    while i < len(ws):
        a = ws[i]
        if i + 1 < len(ws) and re.fullmatch(r"\d{1,2}", str(a[0])) and re.fullmatch(r"\d{1,2}", str(ws[i + 1][0])):
            b = ws[i + 1]
            h = max(a[4] - a[2], 0.1)
            if (b[2] + b[4]) / 2 - (a[2] + a[4]) / 2 >= 0.3 * h and min(a[3], b[3]) - max(a[1], b[1]) >= -0.6 * h and int(b[0]) in (2, 4, 8, 16) and int(a[0]) < int(b[0]):
                out.append(f"{a[0]}/{b[0]}")
                i += 2
                continue
        out.append(str(a[0]))
        i += 1
    return " ".join(out)


_NUMBER = {"ONE": "1", "TWO": "2", "THREE": "3", "FOUR": "4", "FIVE": "5", "SIX": "6"}
_STEPS = re.compile(r"\b([1-4])\s+(?:NOMINAL\s+)?(?:PIPE\s+)?SIZES?\s+(?:LARGER|GREATER|BIGGER)\b")
_PLUS = re.compile(r"\b((?:PIPE|OUTSIDE|NOMINAL)\b[^.;+]{0,40}?)\s*(?:\+|\bPLUS\b)\s*" + _VALUE)
#: a note that gives the most a hole may be, or a size for some pipes only, is no rule for every pipe
_MOST = re.compile(r"\bMAX(?:IMUM)?\b|\bNOT? (?:BE |TO BE )?(?:MORE|LARGER|GREATER|BIGGER)\b|\bNOT (?:TO )?EXCEED|\bAT MOST\b")
_SOME = re.compile(r"\b(?:AND|OR|&) (?:LARGER|SMALLER|OVER|UNDER|ABOVE|LESS|GREATER|UP)\b|\bPIPES? (?:UP TO|OVER|UNDER|LESS|SMALLER|LARGER|GREATER)\b|\bUP TO \d|\d\s*\"?\s*(?:TO|THRU|THROUGH)\s*\d+(?:\s|\")"
                   r"|\bSPRINKLER|\bSTANDPIPE|\bDOMESTIC|\b(?:HOT|COLD) WATER|\bWATER PIP|\bSANITARY|\bSOIL\b|\bWASTE\b|\bSTORM\b|\bDRAINAGE|\bGAS\b|\bVENTS?\b|\bSTEAM\b|\bREFRIGERANT|\bCONDUITS?\b|\bELECTRIC|\bEXCEPT\b"
                   r"|\bUNINSULATED\b|\bINSULATED PIP|\bBARE\b")
_ABOUT_SIZE = re.compile(r"\bLARGER\b|\bGREATER\b|\bBIGGER\b|\bOVERSIZED?\b|\bSIZES? OF (?:THE )?(?:SLEEVE|HOLE|OPENING)|(?:\bANNULAR\b|\bCLEARANCE\b|\bPLUS\b)[^.;]{0,60}\d|\d[^.;]{0,30}(?:\bANNULAR\b|\bCLEARANCE\b)")


def _numbers(t: str) -> str:
    """TWO (2) INCHES -> 2 INCHES; TWO PIPE SIZES -> 2 PIPE SIZES."""
    t = re.sub(r"\b(?:ONE|TWO|THREE|FOUR|FIVE|SIX|ONE[- ]HALF)\s*\(\s*(\d[\d\-/ ]*?)\s*(\"?)\s*\)", r"\1\2", t)
    t = re.sub(r"\b(?:ONE[- ]HALF|HALF)(?=[- ]INCH)", "1/2", t)
    return re.sub(r"\b(ONE|TWO|THREE|FOUR|FIVE|SIX)\b(?=[\s\-]+(?:INCH|(?:NOMINAL\s+)?(?:PIPE\s+)?SIZES?\b))", lambda m: _NUMBER[m.group(1)], t)


def rules_in(text: str, sheet: Optional[str] = None) -> List[Dict[str, Any]]:
    """[{kind, add_in | steps, over: "outside" | "insulation" | "nominal", says, sheet, quote}]: each sentence that says how much larger than its pipe a floor's
    hole or sleeve is. `says`: "rule" for every pipe; "some" for some pipes only; "most" for a most; "unread" when it speaks of the size and no
    figure for it could be read. A sentence about walls alone, foundations, footings, beams or ducts gives none."""
    t = _numbers(re.sub(r"\s+", " ", str(text or "").upper().replace("’", "'")))
    out = []
    for s in re.split(r"(?<=[A-Z0-9\")][A-Z\")])[.;](?=\s|$)", t):
        s = s.strip()
        if not _FOR_HOLES.search(s) or _NOT_FLOOR.search(s) or (_WALL_ONLY.search(s) and not _FLOOR.search(s)):
            continue
        n = re.match(r"(\d{1,2}|[A-Z])[.)]\s", s)
        base = {"minimum": True, "sheet": sheet, "note": n.group(1) if n else None, "quote": s[-260:].strip()}
        plain = re.sub(r"\bNOT? LESS THAN\b", "", s)
        says = "most" if _MOST.search(plain) else "some" if _SOME.search(plain) else "rule"
        st, m, k = _STEPS.search(s), _BIGGER.search(s), 1.0
        if st:
            out.append({"kind": "sizes", "add_in": None, "steps": int(st.group(1)), "over": "nominal", "says": says, **base})
            continue
        over, val = (m.group(2), m.group(1)) if m else ("", None)
        if not m and _PLUS.search(s):
            over, val = _PLUS.search(s).groups()
        elif not m and _AROUND.search(s):
            over, val, k = s, _AROUND.search(s).group(1), 2.0
        v = inches(re.sub(r"\s*-\s*", "-", val)) if val else None
        if v and 0.25 <= v * k <= 8.0 and (k == 2.0 or re.search(r"PIPE|SERVED|DIAMETER|O\.? ?D|OUTSIDE|INSUL|COVER", over)):
            what = "insulation" if "INSUL" in over or "COVERING" in over else "nominal" if "NOMINAL" in over or re.search(r"PIPE (?:SIZE|DIAMETER)", over) and "OUTSIDE" not in over else "outside"
            out.append({"kind": "add", "add_in": v * k, "over": what, "says": says, **base})
        elif _ABOUT_SIZE.search(s):
            out.append({"kind": "unread", "add_in": None, "over": None, "says": "unread", **base})
    return out


def _quoted(r: Dict[str, Any]) -> str:
    return f"{r.get('sheet') or 'a note'}: \"{str(r.get('quote') or '')[:220]}\""


def rule_for(found: Iterable[Dict[str, Any]], picked: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The one rule of the project as the drawing states it. Notes that give two different rules, a rule for some pipes or only a most give none: a person
    picks, with the notes quoted."""
    found = list({(r.get("sheet"), r.get("quote")): r for r in found}.values())
    ok = [r for r in found if r.get("says", "rule") == "rule"]
    part = [r for r in found if r.get("says") in ("some", "most")]
    kinds = {(r.get("steps"), r["add_in"], r["over"]) for r in ok}
    own = _own(ok[0]) if len(kinds) == 1 and not part else None
    notes = [{"sheet": r.get("sheet"), "note": r.get("note"), "quote": r.get("quote"), "says": r.get("says", "rule")} for r in found]
    if picked and picked.get("add_in") is not None:
        return {"source": "user_choice", "text": f"hole = pipe size + {said(float(picked['add_in']))}, made up to the next size a hole is formed in", "add_in": float(picked["add_in"]),
                "over": "nominal", "sheet": None, "note": None, "quote": None, "suggested_by_app": bool(picked.get("suggested_by_app")),
                "chosen_by": picked.get("by"), "chosen_at": picked.get("at"), "project_note": own, "notes": notes}
    if own:
        return dict(own, notes=notes)
    if len(kinds) > 1:
        why = "the notes give more than one rule: " + " / ".join(_quoted(r) for r in ok[:3])
    elif part:
        some, most = [r for r in part if r["says"] == "some"], [r for r in part if r["says"] == "most"]
        why = " and ".join(([f"a note gives a rule for some pipes only ({_quoted(some[0])})"] if some else []) + ([f"a note gives only the most a hole may be ({_quoted(most[0])})"] if most else []))
    elif found:
        why = "the notes speak of the size of sleeves, but no rule could be read from them: " + " / ".join(_quoted(r) for r in found[:2])
    else:
        why = "no note of the set that could be read says how large a floor's hole is"
    return {"source": "none", "text": None, "add_in": None, "over": None, "sheet": None, "note": None, "quote": None, "suggested_by_app": False, "chosen_by": None,
            "chosen_at": None, "why": why, "notes": notes, "suggestion": dict(SUGGESTED)}


def _own(r: Dict[str, Any]) -> Dict[str, Any]:
    word = {"outside": "the outside of the pipe", "insulation": "the outside of the pipe's insulation", "nominal": "the pipe size"}[r["over"]]
    how = f"hole = {r['steps']} pipe size{'s' if r['steps'] > 1 else ''} larger than the pipe" if r.get("steps") else f"hole = {word} + {said(r['add_in'])} at least"
    return {"source": "project_note", "text": how + ", made up to the next size a hole is formed in", "add_in": r["add_in"], "steps": r.get("steps"), "over": r["over"],
            "sheet": r.get("sheet"), "note": r.get("note"), "quote": r.get("quote"), "suggested_by_app": False, "chosen_by": None, "chosen_at": None}


def hole_for(size: Dict[str, Any], rule: Dict[str, Any]) -> Dict[str, Any]:
    """{"status", "d_in", "at_least_in", "why"}: the round hole of a pipe by the project's rule."""
    none = {"status": "to_confirm", "d_in": None, "at_least_in": None, "w_in": None, "l_in": None, "angle_deg": None}
    if size.get("status") != "printed" or not size.get("inches"):
        return dict(none, why="the pipe's size is not printed where it could be read")
    if rule.get("source") not in ("project_note", "user_choice"):
        return dict(none, why="no rule for the size of the hole has been picked")
    if rule["over"] == "insulation":
        return dict(none, why="the rule counts the insulation, and its thickness is not read")
    d = float(size["inches"])
    if rule["over"] == "outside":
        d = OUTSIDE.get(d, d + 0.65)
    if rule.get("steps"):
        sizes = [v for v in NOMINAL if v != 3.5]          # 3-1/2" is a size nobody stocks
        i = next((i for i, v in enumerate(sizes) if v >= d), len(sizes)) + int(rule["steps"])
        if i >= len(sizes):
            return dict(none, why="larger than any round hole that is formed")
        want = sizes[i]
    else:
        want = d + float(rule["add_in"])
    made = next((v for v in FORMED if v >= want - 1e-6), None)
    if made is None:
        return dict(none, why="larger than any round hole that is formed")
    return dict(none, status="project_note" if rule["source"] == "project_note" else "user_rule", d_in=made, at_least_in=round(want, 3), why=None)


__all__ = ["UP", "DOWN", "inches", "said", "parse_line", "ways_said", "group_line", "note_lines", "row_ways", "ways_of", "pipe_size", "agreed", "SUGGESTED", "FORMED", "OUTSIDE", "text_of_words", "rules_in",
           "rule_for", "hole_for"]
