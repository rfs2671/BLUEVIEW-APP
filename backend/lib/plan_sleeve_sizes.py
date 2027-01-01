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

from lib import plan_sleeve_rule_words as W

UP, DOWN = "up", "down"

_FIG = r"(\d{1,2}(?:\s*-\s*\d{1,2}/\d{1,2}| \d{1,2}/\d{1,2})?|\d{1,2}/\d{1,2})"
_INCH = r"\s*(?:[\"”“]|''|’’|IN\b\.?|INCH(?:ES)?\b)\s*[ØøΦ]?"
_SERVICE = {"DCW": "cold water", "CW": "cold water", "DHW": "hot water", "HW": "hot water", "DHWR": "hot water return", "HWR": "hot water return",
            "HWC": "hot water return", "S": "sanitary", "SAN": "sanitary", "W": "sanitary", "SW": "sanitary", "V": "vent", "VENT": "vent", "ST": "storm", "SD": "storm", "RWL": "storm",
            "RL": "storm", "G": "gas", "GAS": "gas", "SPR": "sprinkler", "SP": "sprinkler", "FP": "sprinkler", "STP": "sprinkler",
            "SANITARY": "sanitary", "SOIL": "sanitary", "WASTE": "sanitary", "VENTS": "vent", "STORM": "storm", "LEADER": "storm", "R": "hot water return"}
_WAYS = {"UP&DN": (UP, DOWN), "UP&DOWN": (UP, DOWN), "UP/DN": (UP, DOWN), "DN&UP": (UP, DOWN), "UP": (UP,), "DN": (DOWN,), "DOWN": (DOWN,), "RISE": (UP,), "RISE&DN": (UP, DOWN),
         "DROP": (DOWN,), "VTR": (UP,)}
#: FROM BELOW is a pipe that comes through this floor's slab, TO ABOVE one that goes on to the next
_PLACE = r"(?:FROM|TO)\s+(?:THE\s+)?(?:(?:FLOOR|FLR|FL|LEVEL)\b\.?\s+)?(?:ABOVE|BELOW)"
#: what the pipe carries, and the words that say no more than that it is a pipe
_WHAT = r"(?:(?!(?:UP|DN|DOWN|RISE|DROP|VTR|FROM|TO)\b)[A-Z]{1,8}(?:&[A-Z]{1,4})?\.?\s*)?(?:\b(?:RISERS?|STACKS?|PIPES?|PIPING|LINES?|MAIN|CONT(?:INUES|INUED|'D|D)?)\b\.?\s*)*"
#: a note's line: (its size) (what the pipe carries) (the first way it goes) and nothing before it but a leader's dash or the "&" that carries on the line above
_LINE = re.compile(r"^(?:[-–&\s]|/(?!\d))*(?:" + _FIG + _INCH + r"\s*)?(" + _WHAT + r")\s*(?<![A-Z])(UP|DN|DOWN|RISE|DROP|VTR|" + _PLACE + r")\b(.*)$")
#: every way a line says; "from" turns it round: UP FROM BELOW is a pipe that comes through this floor's slab, DN FROM ABOVE one that does not
_WAY = re.compile(r"\b(UP|DN|DOWN|RISE|DROP|VTR)\b\.?(\s*FROM(?!\w))?|\b(?<!UP )(?<!DN )(?<!DOWN )(" + _PLACE + r")\b")
#: a size with a way after it, later in a line: another pipe, or the other end of this one with its own size
_NEXT = re.compile(_FIG + _INCH + r"\s*" + _WHAT + r"(?<![A-Z])(?=(?:UP|DN|DOWN|RISE|DROP|VTR|" + _PLACE + r")\b)")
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


def _plain(line: Any) -> str:
    """A note's line in one way of writing: capitals, straight quotes, FRM / FR / FR. / F/ as FROM, U&D and U/D as UP & DN."""
    t = str(line or "").upper().replace("”", '"').replace("“", '"').replace("’", "'").strip()
    t = re.sub(r"\b(?:FRM|FR)\b\.?(?=\s*(?:[A-Z\d]|$))\s*|\bF/\s*(?=[A-Z\d])", "FROM ", t)
    t = re.sub(r"\b(?:DWN|DNWD)\b", "DN", t)
    return re.sub(r"\bU\s*(?:&|/|\+)\s*D\b", "UP&DN", t).strip()


def ways_said(text: str) -> Tuple[str, ...]:
    """Every way a line of a note says a pipe goes from this floor. () when a way and the word behind it do not go together (UP ... BELOW, DN ... ABOVE, with
    no FROM that could be read between them): the pipe may go either way."""
    text = _plain(text)
    got, last, single = set(), None, []
    ms = list(_WAY.finditer(text))
    for k, m in enumerate(ms):
        joined = last is not None and re.fullmatch(r"[\s.&/,+]*(?:AND)?\s*", text[last:m.start()])
        if m.group(3):                                            # FROM BELOW, TO ABOVE: a way of its own
            got.add(DOWN if m.group(3).endswith("BELOW") else UP)
            last = m.end()
            continue
        up, turned = m.group(1) in ("UP", "RISE", "VTR"), bool(m.group(2)) and not joined
        got.add(UP if up != turned else DOWN)
        rest = re.search(r"\b(ABOVE|BELOW)\b", text[m.end():ms[k + 1].start() if k + 1 < len(ms) else len(text)])
        if rest and not joined and (rest.group(1) == "ABOVE") != (up != bool(m.group(2))):
            single.append(m)
        last = m.end(1)
    if single and len(got) < 2:
        return ()
    return tuple(w for w in (UP, DOWN) if w in got)


#: behind a way: what a note may go on to say before a character that was not read stands for something else
def _cut_off(rest: str) -> bool:
    """Whether a character that was not read stands behind a way where FROM, or a second way, may have stood. A bracket ends what is said of the way."""
    return "?" in re.split(r"[(\[]", rest)[0]


def parse_line(line: str) -> Optional[Dict[str, Any]]:
    """{"inches" | None, "service" | None, "ways": (..), "text"} for one line of a riser's note; None when it is no such line. A line with an unread
    character ("?") before its way, or in place of a second way, is not read at all."""
    t = _plain(line)
    m = _LINE.match(t)
    if not m or "?" in t[:m.start(3) + 1]:
        return None
    what = _what(m.group(2))
    ways = ways_said(t[m.start(3):])
    if what is None or not ways or len(ways) < 2 and _cut_off(m.group(4)):
        return None
    v = inches(m.group(1)) if m.group(1) else None
    if m.group(1) and v not in NOMINAL:
        return None
    return {"inches": v, **what, "ways": ways, "text": t.strip("- "), "through_roof": bool(_THROUGH_ROOF.search(t[m.start(3):]))}


_FILLER = re.compile(r"\b(?:RISERS?|STACKS?|PIPES?|PIPING|LINES?|MAIN|CONT(?:INUES|INUED|'D|D)?)\b\.?")


def _what(words: Optional[str]) -> Optional[Dict[str, Any]]:
    """{"service" | None, "also": what else the same line speaks of (DHW&R is the hot water and its return)}; None for a word that is not known."""
    ws = [w for w in re.sub(r"[\s.]", "", _FILLER.sub(" ", words or "")).split("&") if w]
    if any(w not in _SERVICE for w in ws):
        return None
    sv = list(dict.fromkeys(_SERVICE[w] for w in ws))
    return {"service": sv[0] if sv else None, "also": tuple(sv[1:])}


_WAY_ONLY = re.compile(r"(?:\d\s*(?:[\"']+\s*)?|\?\s*[\"']+\s*)(" + _WHAT + r")\s*(?<![A-Z])(UP|DN|DOWN)\b(.*)$")


def way_line(line: str) -> Optional[Dict[str, Any]]:
    """`parse_line` for a line whose size is damaged (3 4" DHW DN, 1 DHW UP&DN) while the letters behind it are read whole: which way that pipe goes is known,
    its size is not."""
    t = _plain(line)
    m = _WAY_ONLY.search(t)
    what = _what(m.group(1)) if m else None
    ways = ways_said(t[m.start(2):]) if m else ()
    if what is None or not ways or "?" in t[m.start(1):]:
        return None
    return {"inches": None, **what, "ways": ways, "text": t.strip("- "), "through_roof": bool(_THROUGH_ROOF.search(t[m.start(2):]))}


def _ends_of(line: str) -> List[str]:
    """A line that gives each way a size of its own (4" UP, 3" DN) as a line for each."""
    t = _plain(line)
    first = _WAY.search(t)
    cuts = [m.start() for m in _NEXT.finditer(t, first.end(1) if first.group(1) else first.end())] if first else []
    if not cuts:
        return [line]
    return [t[a:b].strip().rstrip("&/, ").strip() for a, b in zip([0] + cuts, cuts + [len(t)])]


_GROUP = re.compile(r"^[-–\s]*(?:" + _FIG + r"(" + _INCH + r")?\s*)?([A-Z]{1,5})\s*(UP\s*(?:&|/|AND)\s*(?:DN|DOWN)|DN\s*(?:&|/|AND)\s*UP|UP|DN|DOWN|RISE|DROP|VTR)?\s*$")


def group_line(line: str) -> Optional[Dict[str, Any]]:
    """`parse_line` for the note of a riser GROUP, where a line may name a pipe and no way (4" SAN): its `ways` is then empty. None unless the line names
    a service. A figure without its inch mark is no size."""
    t = _plain(line)
    m = _GROUP.match(t)
    if not m or m.group(3) not in _SERVICE:
        return None
    v = inches(m.group(1)) if m.group(1) and m.group(2) else None
    way = re.sub(r"\s", "", m.group(4) or "").replace("AND", "&")
    return {"inches": v if v in NOMINAL else None, "service": _SERVICE[m.group(3)], "ways": _WAYS[way] if way else (), "also": (), "text": t.strip("- "), "through_roof": way == "VTR"}


def note_lines(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every readable line of the note beside a riser's tag. A drop that ends at its fixture (`drops_end`: lib.plan_drops) goes no way through a slab."""
    ends = row.get("drops_end")
    ls = _note_lines(row)
    return [dict(p, ways=(), ends=True) if p["text"] in ends else p for p in ls] if ends else ls


def _note_lines(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    if row.get("riser_group"):
        return [dict(p, side=side) for side, ls in sorted((row.get("note_strokes") or {}).items()) for p in map(group_line, ls) if p]
    for side, ls in sorted((row.get("note_strokes") or {}).items()):
        out += [dict(p, side=side) for p in _parsed(ls)]
    if not out and row.get("boxed"):                 # the note of a boxed tag may name its pipe and no way: 4" ST
        out = [dict(p, side=side) for side, ls in sorted((row.get("note_strokes") or {}).items()) for p in map(group_line, ls) if p]
    return out or _parsed(row.get("note_lines") or ())


_FIGURE = re.compile(r"(?<![\d/])" + _FIG + _INCH)


def pipes_named(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Every size a note prints with the word of a pipe behind it, one after another and whether or not the line says a way: [{"inches", "service" | None, "also",
    "ways", "text"}]. The size of a valve or a cleanout is fitted to a pipe and is none."""
    from lib.plan_duct_marks import _A_RISER, _FITTED, _PIPE_WORD
    out = []
    strokes = [ls for _side, ls in sorted((row.get("note_strokes") or {}).items()) if ls]
    for t in (_plain(ln) for ls in strokes or [list(row.get("note_lines") or ())] for ln in ls):
        at = [m for m in _FIGURE.finditer(t)]
        for k, m in enumerate(at):
            piece = t[m.start():at[k + 1].start() if k + 1 < len(at) else len(t)].strip(" ,;&+/-")
            v, behind = inches(m.group(1)), t[m.end():at[k + 1].start() if k + 1 < len(at) else len(t)].strip(" ,;&+/-.")
            if v not in NOMINAL or "?" in piece or _FITTED.search(piece) and not _A_RISER.search(piece):
                continue
            p = parse_line(piece) or group_line(piece)
            if not p:
                what = _what(behind)
                if what and what["service"]:
                    p = {**what, "ways": ()}
                elif _PIPE_WORD.search(piece):
                    p = {"service": None, "also": (), "ways": ways_said(piece)}
            if p and (p["service"] or _PIPE_WORD.search(piece)):
                out.append({"inches": v, "service": p["service"], "also": tuple(p.get("also") or ()), "ways": tuple(p["ways"]), "text": piece})
    return out


_SIZE_ONLY = re.compile(r"^[-–\s]*" + _FIG + _INCH + r"\s*(?:[A-Z]{1,4}(?:&[A-Z]{1,3})?)?\s*$")


def _parsed(ls: Sequence[str]) -> List[Dict[str, Any]]:
    """The lines as pipes; a size alone on its line belongs to the line under it (1-1/4" / UP&DN)."""
    out, carry = [], None
    for k, ln in ((k, x) for k, q in enumerate(ls) for x in _ends_of(q)):
        up = str(ln or "").upper().replace("”", '"').strip()
        p = parse_line(ln)
        if p and not p["inches"] and not p["service"] and not carry and out and out[-1]["line"] in (k, k - 1):
            # a way alone under a line, or after an "&", is the rest of that line: 4" S UP / & DN
            on = parse_line(f"{out[-1]['text']} & {p['text'].lstrip('&/ ')}")
            if on:
                out[-1] = dict(on, line=k)
                continue
        if not p and _SIZE_ONLY.match(up):
            carry = up
            continue
        if p and not p["inches"] and carry:
            p = parse_line(f"{carry} {up.lstrip('- ')}") or p
        carry = None
        p = p or way_line(up)
        if p:
            out.append(dict(p, line=k))
    return out


def may_say(line: str) -> bool:
    """Whether a line that was not read may hold a way: a word that is one, or one that would be with its unread letters filled in."""
    t = re.sub(r"[\d\-/ .]+[\"'”“]+\s*", " ", str(line or "").upper().replace("”", '"'))
    if re.search(r"\b(?:UP|DN|DOWN)(?![A-Z])", _plain(line)):
        return True
    for w in re.sub(r"\s*([&/])\s*", r"\1", t).split():
        w = w.strip(".,&/-")
        if len(w) >= 2 and any(len(w) == len(k) and all(a in ("?", b) for a, b in zip(w, k)) for k in ("UP", "DN", "DOWN", "UP&DN", "UP/DN", "DN&UP", "UP&DOWN") if "?" not in w or len(k) != 4):
            return True
    return False


def no_way(row: Dict[str, Any]) -> str:
    """What stands beside a tag where no UP or DN could be read: nothing, a note with characters that were not read, or whole words that say no way the app
    knows. The words are quoted, so that a person sees at once what the sheet says."""
    ls = [str(x) for s in (row.get("note_strokes") or {}).values() for x in s if str(x).strip("? ")] or [str(x) for x in row.get("note_lines") or () if str(x).strip("? ")]
    if not ls:
        return "no UP or DN could be read beside it"
    said_ = " / ".join(ls[:4])
    if any("?" in x for x in ls):
        return f"its note reads \"{said_}\", where ? is a character that could not be read: which way it goes could not be told from it"
    if any(ways_said(x) or re.search(r"\b(?:UP|DN|DOWN|RISE|DROP)\b", _plain(x)) for x in ls):
        odd = [w for x in ls for m in [_LINE.match(_plain(x))] for w in re.findall(r"[A-Z][A-Z&./]*", _plain(x) if m is None else m.group(2) or "") if _what(w) is None and not _WAY.fullmatch(w)]
        return f"its note reads \"{said_}\"" + (f": the app does not know the word{'s' if len(set(odd)) > 1 else ''} {', '.join(dict.fromkeys(odd))}, and takes no way from a line it does not understand" if odd else
                                               ": which way it goes could not be told from it for sure")
    return f"its note reads \"{said_}\", and names no UP or DN"


def unsure(row: Dict[str, Any], service: Optional[str]) -> Optional[str]:
    """Why the way read for this pipe may not be all that its note says: a line of the note that could not be read, or one that names no service between
    lines that name two. None when the note is read whole."""
    if row.get("riser_group") or service is None:
        return None
    strokes = [ls for ls in (row.get("note_strokes") or {}).values() if ls]
    for ls in strokes or [list(row.get("note_lines") or ())]:
        for ln in ls:
            t = str(ln or "").upper().replace("”", '"').strip()
            if not _parsed([ln]) and may_say(t):
                return "a line of the note beside it could not be read" + ("" if "?" in t else f" ({t})")
    if _whose(note_lines(row), service)[1]:
        return "one line of its note names no service, and the note does not say which pipe that line speaks of"
    return None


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
    by: Dict[Any, set] = {}                             # a line that gives each way its own size (4" UP, 3" DN) is one line of one pipe
    for k, p in enumerate(note_lines(row)):
        by.setdefault((p.get("side"), p.get("line", -1 - k)), set()).update(p["ways"])
    if not by or len(by) != len(row.get("note_lines") or by):
        return (), ()
    every = set.intersection(*by.values())
    some = set().union(*by.values()) - every
    return tuple(w for w in (UP, DOWN) if w in every), tuple(w for w in (UP, DOWN) if w in some)


def _whose(ls: List[dict], service: Optional[str]) -> Tuple[List[dict], bool]:
    """(the lines that speak of this pipe, whether a line's owner stays open). A line that names a service speaks of that pipe. One that names none carries on
    the line before it, or the other half of its own line (4" S UP/3" DN), when the note names one service only; in a note that names none it speaks of the pipe."""
    own = [p for p in ls if p["service"] and (p["service"] == service or service in p.get("also", ()))]
    if not own:
        if service == "hot water return" and any(p["service"] == "hot water" for p in ls):
            return [], False
        return [p for p in ls if not p["service"]], False
    open_ = False
    for side in {p.get("side") for p in own}:
        here = [p for p in ls if p.get("side") == side]
        said_ = {w for p in own if p.get("side") == side for w in p["ways"]}
        for k, p in enumerate(here):
            if p["service"] or set(p["ways"]) <= said_:
                continue
            near = here[k - 1] if k else None
            if {q["service"] for q in here if q not in own} - {None}:
                open_ = True
            elif here[k - 1 if k else 1].get("line") == p.get("line") or near is not None and not str(service).startswith("hot water"):
                own.append(p)
            else:
                open_ = True
    return [p for p in ls if any(p is q for q in own)], open_


def _mine(ls: List[dict], service: Optional[str]) -> List[dict]:
    return _whose(ls, service)[0]


def own_lines(row: Dict[str, Any], service: Optional[str]) -> List[dict]:
    """The lines of a riser's note that speak of its pipe of this service."""
    return _mine(note_lines(row), service)


def pipe_size(row: Dict[str, Any], service: Optional[str], way: str) -> Dict[str, Any]:
    """{"status": "printed" | "to_confirm", "inches", "text", "quote", "why"} of the pipe in the direction it crosses the slab."""
    ls = _mine(note_lines(row), service)
    here = [p for p in ls if way in p["ways"] or not p["ways"] and not p.get("ends")]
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

_VALUE = r"(?<![\d/])(\d{1,2}(?:\s*-?\s*\d{1,2}/\d{1,2})?|\d{1,2}/\d{1,2})\s*(?:(?:[\"”“]|'')\s*(?:INCH(?:ES)?\b)?|-?\s*(?:IN\b\.?|INCH(?:ES)?\b))"
#: a figure that counts on both sides of the pipe
_EACH_SIDE = r"ALL AROUND|ALL ROUND|ALL SIDES|EACH SIDE|EVERY SIDE|BOTH SIDES|EITHER SIDE|EACH WAY"
_BIGGER = re.compile(r"(?:AT LEAST|MIN(?:IMUM|\.)?(?: OF)?|NOT LESS THAN)?\s*" + _VALUE + r"\s*(?:\(?MIN(?:IMUM|\.)?\)?\s*)?(?:GREATER|LARGER|BIGGER|MORE)\s+(?:IN DIAMETER\s+)?((?:ON\s+)?(?:" + _EACH_SIDE + r")\s+)?THAN\s+(?:THE\s+)?([^.;]{0,90})")
_AROUND = re.compile(r"(?:AT LEAST|MIN(?:IMUM|\.)?(?: OF)?|NOT LESS THAN)?\s*" + _VALUE + r"\s*(?:MIN(?:IMUM|\.)?\s*)?(?:ANNULAR (?:SPACE|CLEARANCE|GAP)|CLEARANCE ALL AROUND|CLEAR ALL AROUND|ALL AROUND)")
#: such words stand right behind the pipe they speak of; anywhere else in the sentence they may speak of a seal, and the figure is not counted
_RIGHT_BEHIND = re.compile(r"(?:(?:THE|ITS|OF|A|EACH|PIPES?|PIPING|OUTSIDE|EXTERNAL|NOMINAL|DIAMETERS?|DIA|SIZES?|O\.?D|PASSING|THROUGH|THRU|IT|SERVED|BEING|AND|OR|ON|INSULATION|COVERING)\b[.,]?\s*)*(?:" + _EACH_SIDE + r")\b")
#: what makes a sentence no rule for the size: it forbids, it sets sleeves apart from one another or from the bars and the columns, or its figure is a range
_FORBIDS = re.compile(r"\bNOT (?:BE )?(?:PERMITTED|ALLOWED|ACCEPTABLE|ACCEPTED|PROVIDE|INSTALL|USE|MAKE|CORE|CUT)|\b(?:SHALL|MUST|DO|MAY|CAN|SHOULD|WILL)\s*NOT\b|\bCANNOT\b|\bPROHIBIT|\bNEVER\b|\bAVOID|\bUNACCEPTABLE|\bNO (?:SLEEVE|HOLE|OPENING|CORE|PENETRATION)|\bUNLESS\b|\bINSTEAD\b|\bIN LIEU\b")
_APART = re.compile(r"\bADJACENT\b|\bSPAC(?:ED|ING)\b|\bAPART\b|\bBETWEEN (?!(?:THE )?(?:OUTSIDE (?:OF )?(?:THE )?)?(?:PIPES?|PIPING|SLEEVES?) AND\b)|\bC(?:ENTER|\.)?[- ]?(?:TO|/)[- ]?C|\bREINFORC(?:ING|EMENT)\b|\bREBARS?\b|\bBARS?\b|\bCOLUMNS?\b|\bCLEAR(?:ANCE)? (?:FROM|TO|OF)\b|\bAROUND FROM\b|\bEDGES?\b")
_RANGE = re.compile(r"(?:\d|[\"”“]|\bIN\.?|\bINCH(?:ES)?)\s*(?:-|–|\bTO\b|\bOR\b|\bTHRU\b)\s*$")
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
                   r"|\bSPRINKLER|\bSTANDPIPE|\bDOMESTIC|\b(?:HOT|COLD) WATER|\bWATER PIP|\bSANITARY|\bSOIL\b|\bWASTE\b|\bSTORM\b|\bDRAINAGE|\bGAS\b|\bVENTS?\b|\bSTEAM\b|\bREFRIGERANT|\bCONDUITS?\b|\bELECTRIC|\bEXCEPT\b|\bOTHERWISE\b|\bWHERE\b|\bWHEN\b"
                   r"|\bDRAINS?\b|\bCLOSETS?\b|\bTOILETS?\b|\bSHOWERS?\b|\bTUBS?\b|\bFIXTURES?\b|\bUNINSULATED\b|\bINSULATED PIP|\bBARE\b")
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
    end = r"(?<=[A-Z0-9\")][A-Z\")])(?<! IN)(?<!\bMAX)(?<!\bMIN)(?<!\bDIA)(?<!\bAPPROX)"
    for whole, k_, s in ((w, i, c) for w in re.split(end + r"\.(?=\s|$)", t) for i, c in enumerate(re.split(r";(?=\s|$)", w))):
        s = s.strip()
        beside = [c for i, c in enumerate(re.split(r";(?=\s|$)", whole)) if i != k_]
        if not _FOR_HOLES.search(s) or _NOT_FLOOR.search(s) or (_WALL_ONLY.search(s) and not _FLOOR.search(s)):
            continue
        n = re.match(r"(\d{1,2}|[A-Z])[.)]\s", s)
        base = {"minimum": True, "sheet": sheet, "note": n.group(1) if n else None, "quote": (s if W.says_no_more(beside) else whole)[-260:].strip()}
        plain = re.sub(r"\b(?:(?:SHALL|MUST|TO|SHOULD)\s+)?NOT? (?:BE )?(?:LESS|SMALLER) THAN\b", "", s)
        says = "most" if _MOST.search(plain) else "some" if _SOME.search(plain) or not W.for_every_pipe(s) or not W.says_no_more(beside) else "rule"
        unread = {"kind": "unread", "add_in": None, "over": None, "says": "unread", **base}
        st, m, k, at = _STEPS.search(s), _BIGGER.search(s), 1.0, None
        if (_FORBIDS.search(plain) and says == "rule") or _APART.search(plain):
            if st or m or _ABOUT_SIZE.search(s):
                out.append(unread)
            continue
        if st:
            out.append({"kind": "sizes", "add_in": None, "steps": int(st.group(1)), "over": "nominal", "says": says, **base})
            continue
        over, val = (m.group(3), m.group(1)) if m else ("", None)
        if m:
            at, k = m.start(1), 2.0 if m.group(2) else 1.0
        elif _PLUS.search(s):
            p = _PLUS.search(s)
            (over, val), at = p.groups(), p.start(2)
        elif _AROUND.search(s):
            over, val, k, at = s, _AROUND.search(s).group(1), 2.0, _AROUND.search(s).start(1)
        if val and k == 1.0 and re.search(r"\b(?:" + _EACH_SIDE + r")\b", s):
            behind = _RIGHT_BEHIND.match(s[m.start(3):] if m else s[p.end():].lstrip(" ,"))
            k = 2.0 if behind else 0.0
        v = inches(re.sub(r"\s*-\s*", "-", val)) if val else None
        if v and (not k or _RANGE.search(s[:at])):
            out.append(unread)
        elif v and 0.25 <= v * k <= 8.0 and re.search(r"PIPE|PIPING|SERVED|O\.? ?D\b|OUTSIDE|INSUL|COVER" + (r"|ANNULAR" if over is s else ""), over):
            what = "insulation" if "INSUL" in over or "COVERING" in over else "nominal" if "NOMINAL" in over or re.search(r"PIPE SIZE" if k == 2.0 else r"PIPE (?:SIZE|DIAMETER)", over) and "OUTSIDE" not in over else "outside"
            out.append({"kind": "add", "add_in": v * k, "over": what, "says": says, **base})
        elif _ABOUT_SIZE.search(re.sub(r"\b(MAX|MIN)\.", r"\1", s)):
            out.append(unread)
    return out


#: a hole a pipe goes through is spoken of as such: a sleeve, a core or a penetration, or a hole with the pipe named
_A_PIPES_HOLE = re.compile(r"\bSLEEVE[SD]?\b|\bCOR(?:E[SD]?|ING)\b|\bPENETRATIONS?\b|\bPIP(?:ES?|ING)\b|\bPLUMBING\b|\bCONDUITS?\b|\bRISERS?\b")
#: the hole of a screw, a bolt or an anchor, and the sleeve that joins two pipes, are no hole of a slab
_FASTENER = re.compile(r"\b(?:SCREWS?|BOLTS?|ANCHORS?|DOWELS?|RIVETS?|NAILS?)\b")
_COUPLING = re.compile(r"\bJOINTS?\b|\bCOUPLINGS?\b|\bBANDS?\b|\bGASKETS?\b|\bSHIELDS?\b")
_GOES_THROUGH = re.compile(r"\bTHR(?:OUGH|U)\b|\bPASS|\bPENETRAT|\bFLOORS?\b|\bSLABS?\b|\bDECKS?\b")


def of_a_pipes_hole(r: Dict[str, Any]) -> bool:
    """Whether a note no rule could be read from speaks of the hole of a pipe at all: only such a note is shown as what the set says of the holes."""
    if r.get("says") != "unread":
        return True
    q = str(r.get("quote") or "").upper()
    return bool(_A_PIPES_HOLE.search(q)) and not _FASTENER.search(q) and (not _COUPLING.search(q) or bool(_GOES_THROUGH.search(q)))


def _quoted(r: Dict[str, Any]) -> str:
    return f"{r.get('sheet') or 'a note'}: \"{str(r.get('quote') or '')[:220]}\""


def rule_for(found: Iterable[Dict[str, Any]], picked: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The one rule of the project as the drawing states it. Notes that give two different rules, a rule for some pipes or only a most give none: a person
    picks, with the notes quoted."""
    found = list({(r.get("sheet"), r.get("quote")): r for r in found if of_a_pipes_hole(r)}.values())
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
        why = " and ".join(([f"a note gives a rule for some pipes or some places only ({_quoted(some[0])})"] if some else []) + ([f"a note gives only the most a hole may be ({_quoted(most[0])})"] if most else []))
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


__all__ = ["UP", "DOWN", "inches", "said", "parse_line", "ways_said", "group_line", "note_lines", "own_lines", "row_ways", "ways_of", "unsure", "may_say", "pipe_size", "agreed", "SUGGESTED", "FORMED", "OUTSIDE", "text_of_words", "rules_in",
           "rule_for", "hole_for"]
