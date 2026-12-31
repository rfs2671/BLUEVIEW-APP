"""WHAT A MECHANICAL OR SPRINKLER PLAN DRAWS GOING UP OR DOWN: the notes that print a size with a direction (12X8 UP, 6 DIA DN 8X6 UP, 4" STANDPIPE RISER
UP/DN), each followed along its own leader to the duct or riser it is written for.

A note is read by a closed vocabulary: a size, a direction, the floors it is said of, and the words such a note is made of. A note that says a size and a
direction together with anything else is not guessed at: it is given back as lost, with its words. A box with a cross and no such note (a register, a damper, a
piece of equipment) is no riser here, only a shape the floor above or below may be compared with.

Where the note is written is never the place of the duct. The place is the outline its leader ends at; a leader that cannot be followed, or that ends between
two outlines, gives no place and says so.

Pure geometry on one page (`drawings`, `directed_word_boxes`); no floor and no slab is decided here (lib.plan_sleeve_ducts does)."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_stroke_text as T

#: OPEN: the note calls it a riser, or says THRU, and prints no direction
UP, DOWN, OPEN = "up", "down", "open"
Pt = Tuple[float, float]
Box = Tuple[float, float, float, float]

#: a line drawn paler than this in every colour is the background another trade drew
PALE = 90
#: strokes no larger than this are lettering (points)
LETTER_PT = 24.0
#: an arrowhead's longest side
ARROW_PT = 26.0
#: ends that meet
JOIN_PT = 0.6
#: a leader starts within this many letter heights of its note, and ends within this of its outline (points)
START_H, REACH_PT = 1.6, 10.0
#: what a riser's outline may measure (points)
RECT_PT, RING_PT = (2.0, 90.0), (0.7, 14.0)
#: two outlines this alike in distance from the arrow's point cannot be told apart
APART_PT = 1.0
MAX_HOPS, MAX_ENDS = 6, 4

_NUM = r"\d{1,3}(?:\.\d)?"
_FRAC = r"(?:\d{1,2}[ \-]?\d/\d{1,2}|\d/\d{1,2}|\d{1,2})"
_FROM, _AT = r"(?:FROM|FRM\.?|FR\.?|F/)", r"(?:THE )?(?:(?:FLOOR|FLR|FL|LEVEL)\.? )?"
_UP, _DN = r"(?:UP|RISES?)", r"(?:DN|DOWN|DWN|DROPS?)"
_TOK = [
    ("floors", re.compile(r"(?:\d{1,2}(?:ST|ND|RD|TH)?(?: ?FL(?:OOR|R)?\.?)?(?: ?, ?| ?& ?| AND ))*\d{1,2}(?:ST|ND|RD|TH)? ?FL(?:OORS?|RS?|S)?\b\.?:?")),
    ("rect", re.compile(rf"({_NUM}) ?\"? ?X ?({_NUM}) ?\"?(?![\dX])")),
    # 12"/8" or 14/6: a width over a height, where no fraction of an inch reads so (_slashed)
    ("slash", re.compile(r"(\d{1,3}) ?(\"?) ?/ ?(\d{1,3}) ?(\"?)(?![\dX/])")),
    ("round", re.compile(rf"({_NUM}) ?\"? ?(?:Ø|DIA(?:METER)?\b\.?|ROUND\b|RD\b)|(?:Ø|DIA\.?) ?({_NUM}) ?\"?")),
    ("both", re.compile(rf"(?:{_UP}\.? ?(?:/|&|AND\b|\+)? ?{_DN}|{_DN}\.? ?(?:/|&|AND\b|\+)? ?{_UP}|U ?[/&+] ?D)\b\.?")),
    ("down", re.compile(rf"(?:{_UP}\.? ?{_FROM} ?{_AT}BELOW|{_DN}\.? ?TO {_AT}BELOW|{_FROM} ?{_AT}BELOW|TO {_AT}BELOW|{_DN}(?!\.? ?{_FROM} ?{_AT}ABOVE))\b\.?")),
    ("up", re.compile(rf"(?:{_DN}\.? ?{_FROM} ?{_AT}ABOVE|{_UP}\.? ?TO {_AT}ABOVE|{_UP} TO ROOF|{_UP} THRU ROOF|{_UP} THROUGH ROOF|THRU ROOF|THROUGH ROOF|{_FROM} ?{_AT}ABOVE|TO {_AT}ABOVE|{_UP}(?!\.? ?{_FROM} ?{_AT}BELOW))\b\.?")),
    ("open", re.compile(r"(?:THRU|THROUGH)(?: (?:THE )?(?:FLOORS?|SLABS?))?\b\.?")),
    ("pipe", re.compile(rf"({_FRAC}) ?\"")),
    # a size of which a character could not be read, or is printed wrong (12'X8"): the direction after it still counts, the size does not
    ("smudged", re.compile(r"(?=[\d?X'\"Ø./]*[?X])(?=[\d?X'\"Ø./]*\d)[\d?X'\"Ø./]{2,}(?![\d\-])")),
]
SMUDGED = "smudged"
#: how many of a size: 2-12X8, (2) 6"Ø; never the whole inches of a size with a fraction (2-1/2")
_COUNT = re.compile(rf"(?:\(([2-9])\) ?-? ?|([2-9]) ?- ?)(?={_NUM} ?\"? ?X ?{_NUM}|{_NUM} ?\"? ?(?:Ø|DIA\b|DIAMETER\b|ROUND\b|RD\b)|Ø ?{_NUM}|{_FRAC} ?\")(?!\d/\d)")
#: the words a riser's note is made of besides its size and direction: which service it is, and that it is a riser
_SERVICES = [("combined", r"COMBINED|COMB|COMBINATION"), ("standpipe", r"FSP|STP|STANDPIPES?|STAND ?PIPES?|FIRE STANDPIPE"), ("sprinkler", r"SPKR|SPR|SPRKLR|SPRINKLERS?|SP|SPK|TCR|AUTOMATIC"),
             ("fire main", r"FIRE LINE|FIRE MAIN|FIRE SERVICE|(?:TO|FROM) (?:THE )?FDC|FDC")]
_PLAIN = (r"RISERS?|DUCTS?|DUCTWORK|SHAFTS?|EXHAUST|EXH|E\. ?A|EA|SUPPLY|S\. ?A|SA|RETURN|R\. ?A|RA|OUTSIDE|OUTDOOR|FRESH|O\. ?A|OA|AIR|TURNS?|TURNED|TURNING|TOILET|TE|TX|KITCHEN|KE|KX|DRYER|DRYERS|DE|DX|LAUNDRY|REFUSE|TRASH|CORRIDOR|BATHROOM|BATH|"
          r"GARAGE|VENT|VENTILATION|MAKE ?UP|MAKE-UP|STAIR|PRESSURIZATION|GREASE|GENERAL|RELIEF|TRANSFER|SMOKE|PURGE|CHUTE|IN|THE|WITH|W|PIPE|MAIN|FIRE|DRAIN|NEW|SQ|G\.?I\.?|FSD|FD|TYP|BLACK|STEEL|GALV|DRY|WET")
_WORDS = re.compile(rf"(?:{'|'.join(r for _n, r in _SERVICES)}|{_PLAIN})\b\.?|[/,&\-+().:]")
_STAIR = re.compile(r"\bR(?:ISERS?)? ?\.? ?@|\bTREADS?\b|\bT ?@|\d ?R ?\.? ?@|\d ?R\b ?[,/&+\-]? ?\d+ ?T\b")
#: 16R is a stair's risers, or the apartment at the rear of a floor (2R): the first only in a note without the size of a duct or a pipe
_STEPS = re.compile(r"\d ?R\b(?!\. ?A\b)")
#: 17R 7": the risers of a stair and their height
_HIGH = re.compile(r"(\d ?R)\b[ ,=]*[678](?:[ -]\d{1,2}/\d{1,2}|\.\d+)? ?\"(?! ?(?:X|Ø|DIA|ROUND|RD\b))")
#: other words and signs for a direction, by the ones the vocabulary knows
_OTHER_WAYS = ((re.compile(r"\bU\.P\b\.?|\bUPWARDS?\b|\bRISING\b|[\u2191\u21e7\u21d1\u2b06]"), " UP "), (re.compile(r"\bD\.N\b\.?|\bDOWNWARDS?\b|\bDROPPING\b|[\u2193\u21e9\u21d3\u2b07]"), " DN "), (re.compile(r"[\u2195\u21d5]"), " UP/DN "),
               (re.compile(r"(?<!UP )(?<!RISE )(?<!RISES )(?<!THRU )(?<!THROUGH )\bTO (?:THE )?ROOF(?: ABOVE)?\b(?! ?(?:DRAIN|LEADER|TOP|TANK|HATCH|PLAN|DECK))"), " UP TO ROOF "))
_AFTER_WITH = re.compile(r"\bW/|\bWITH\b|\bC/W\b")


def norm(s: str) -> str:
    s = str(s or "").upper()
    for a, b in (("”", '"'), ("“", '"'), ("″", '"'), ("''", '"'), ("’’", '"'), ("×", "X"), ("Φ", "Ø"), ("φ", "Ø"), ("⌀", "Ø"), ("∅", "Ø"), ("½", " 1/2"), ("¼", " 1/4"), ("¾", " 3/4"), ("‐", "-"), ("–", "-")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def _worded(s: str) -> str:
    """A note with its directions in the words of the vocabulary: 12X8 U.P. and 12X8 UPWARD are 12X8 UP."""
    s = norm(s)
    for rx, w in _OTHER_WAYS:
        s = rx.sub(w, s)
    return re.sub(r"\s+", " ", s).strip()


def _inches(s: str) -> float:
    whole, _, frac = s.replace("-", " ").strip().rpartition(" ")
    if "/" not in s:
        return float(s)
    a, b = frac.split("/")
    if not whole and len(a) == 2 and a[1] in "13":              # 21/2 lettered without its gap
        whole, a = a[0], a[1]
    return (float(whole) if whole else 0.0) + (float(a) / float(b) if float(b) else 0.0)


_POINTS = re.compile(r"\b(?:UP|DN|DOWN|DWN|ABOVE|BELOW|ROOF)\b|\bU ?[/&+] ?D\b")


def _slashed(m) -> Optional[str]:
    """What two figures over a stroke are: "rect" for a width and a height, None for a fraction of an inch (it is read as a pipe's size), SMUDGED where it can be
    either. A figure with its own inch mark before the stroke is no upper half of a fraction."""
    a, first, b = int(m.group(1)), bool(m.group(2)), int(m.group(3))
    if not a or not b:
        return SMUDGED
    if first or b not in (2, 4, 8, 16) or a % 2 == 0:
        return "rect"
    if a < b or a >= 10 and a % 10 < b and (a // 10 + (a % 10) / b) in (1.25, 1.5, 2.5, 3.5):
        return None
    return SMUDGED if a >= 10 and a % 10 < b else "rect"


def tokens(text: str, duct: bool = True) -> Tuple[List[Tuple[str, Any]], List[str]]:
    """(what a note's words say, the words that are not of its vocabulary). `duct`: a plan of ducts; on any other, two figures over a stroke are no size."""
    s, out, odd, i = _worded(text), [], [], 0
    while i < len(s):
        if s[i] == " ":
            i += 1
            continue
        m = _COUNT.match(s, i)
        if m:                                    # 2-12X8: two ducts of 12X8
            out.append(("count", int(m.group(1) or m.group(2))))
            i = m.end()
            continue
        for kind, rx in _TOK:
            m = rx.match(s, i)
            if m and m.end() > i:
                if kind == "slash":
                    what = _slashed(m)
                    if what is None:
                        continue
                    out.append(("rect", (float(m.group(1)), float(m.group(3)))) if what == "rect" and duct else (SMUDGED, None))
                elif kind == "floors":
                    out.append((kind, tuple(sorted({int(v) for v in re.findall(r"\d+", m.group(0))}))))
                elif kind == "rect":
                    out.append((kind, (float(m.group(1)), float(m.group(2)))))
                elif kind == "round":
                    out.append((kind, (float(m.group(1) or m.group(2)),)))
                elif kind == "pipe":
                    out.append((kind, (_inches(m.group(1)),)))
                else:
                    out.append((kind, None))
                i = m.end()
                break
        else:
            m = _WORDS.match(s, i)
            if m:
                w = m.group(0).strip(".")
                for name, rx in _SERVICES:
                    if re.fullmatch(rx, w):
                        out.append(("service", name))
                if re.fullmatch(r"RISERS?|DUCTS?|CHUTE|DRAIN", w):
                    out.append(("word", w.rstrip("S")))
                i = m.end()
            else:
                m = re.compile(r"\S+").match(s, i)
                odd.append(m.group(0))
                i = m.end()
    return out, odd


_SIZES = ("rect", "round", "pipe", SMUDGED)
_WAYS = {"up": (UP,), "down": (DOWN,), "both": (UP, DOWN)}


def _calls_it_a_riser(toks) -> bool:
    """A size and the word RISER, or THRU, and no direction: the thing stands upright here, and which floors it passes the note does not say."""
    kinds = [k for k, _v in toks]
    return any(k in _SIZES for k in kinds) and ("open" in kinds or ("word", "RISER") in toks) and not any(k in _WAYS for k in kinds)


def _of_a_stair(text: str, duct: bool = True) -> bool:
    t = norm(text)
    return bool(_STAIR.search(t)) or bool(_STEPS.search(t)) and not any(k in _SIZES for k, _v in tokens(_HIGH.sub(r"\1", t), duct)[0])


def parse(lines: Sequence[str], duct: bool = True) -> Optional[Dict[str, Any]]:
    """What a note says: {"says": [{floors, way, size, kind}], "service", "riser", "odd", "more"}; None when it prints no direction and does not call the thing a
    riser, or neither a size nor that it is a riser. A size belongs to the direction written after it (8X6 UP) - or before it, when the note begins with its
    directions (UP 8X6)."""
    text = " ".join(lines)
    if _of_a_stair(text, duct):
        return None
    head, more = norm(text), ""
    cut = _AFTER_WITH.search(head)
    if cut and cut.start() > 0:
        head, more = head[:cut.start()], head[cut.start():]
    toks, odd = tokens(head, duct)
    kinds = [k for k, _v in toks]
    if len(odd) <= 2 and _calls_it_a_riser(toks):
        size = [(k, v) for k, v in toks if k in _SIZES]
        toks = [t for t in toks if t[0] not in ("open", *_SIZES)] + [size[0], (OPEN, None)]
        toks += [] if len(size) == 1 else [size[1], (OPEN, None)]
        kinds = [k for k, _v in toks]
    elif not any(k in _WAYS for k in kinds):
        piece = _riser_piece(text) if norm(text) != norm(_riser_piece(text) or text) else None
        return dict(parse([piece], duct), more=norm(text)) if piece else None
    riser = ("word", "RISER") in toks or ("word", "DUCT") in toks
    if not any(k in _SIZES for k in kinds) and not riser:
        return None
    ways = dict(_WAYS, **({OPEN: (OPEN,)} if (OPEN, None) in toks[-1:] else {}))
    first = next(k for k in kinds if k in ways or k in _SIZES)
    says, floors, size, held = [], None, None, []
    for k, v in toks:
        if k == "floors":
            floors, size, held = v, None, []
        elif k in _SIZES:
            if first in ways:
                for s in held:
                    s["size"], s["kind"] = v, k
                held = []
            else:
                size = (k, v)
        elif k in ways:
            for w in ways[k]:
                says.append({"floors": floors, "way": w, "size": size[1] if size else None, "kind": size[0] if size else None})
                held.append(says[-1])
            if first not in ways:
                size = None
    seen, clash = {}, False
    for s in says:
        key = (s["floors"], s["way"])
        clash |= key in seen and seen[key] != (s["size"], s["kind"])
        seen[key] = (s["size"], s["kind"])
    # a riser note that names its size once says it of both ways
    sizes = {(s["kind"], s["size"]) for s in says if s["size"]}
    if len(sizes) == 1 and SMUDGED not in kinds and all(s["floors"] == says[0]["floors"] for s in says):
        k, v = next(iter(sizes))
        for s in says:
            s["kind"], s["size"] = k, v
    names = [v for k, v in toks if k == "service"]
    service = "combined" if "combined" in names or {"standpipe", "sprinkler"} <= set(names) else names[0] if names else None
    return {"says": says, "service": service, "riser": ("word", "RISER") in toks, "chute": ("word", "CHUTE") in toks, "odd": odd, "more": more, "clash": clash, "count": max((v for k, v in toks if k == "count"), default=1)}


# ── every pipe a note names ─────────────────────────────────────────────────

#: where one thing a note names ends and the next begins; the "&" of UP & DN ends nothing
_CUT = re.compile(r"\bC/W\b|\bW/|\bWITH\b|[,;+]|&|\bAND\b|\bPLUS\b")
_WAY_WORD = re.compile(rf"{_UP}|{_DN}|U|D")
#: what a riser's note may go on to name that is fitted to the pipe and is no pipe itself
_FITTING = r"VALVES?|ASSEMBLY|ASSEMBLIES|HOSES?|CAPS?|CAPPED|CHAINS?|CHAINED|ANGLE|FCV|FCVA|FLOOR CONTROL|TAMPER|FLOW|SWITCH(?:ES)?|GAU?GES?|CHECK|GATE|BUTTERFLY|TEST|CONNECTIONS?|CONN|OUTLETS?|ADAPTERS?|PLUGS?|REDUCERS?|CABINETS?|RACKS?|PRV|TRIM|HANGERS?|CLAMPS?"
_FITTED = re.compile(rf"(?:{_FITTING})\b\.?")
_PIPE_WORD = re.compile(r"\b(?:RISERS?|DRAINS?|PIPES?|PIPING|STANDPIPES?|MAINS?|STACKS?)\b")
#: a piece that is called a riser at its end is one, whatever stands before the word (1 1/4" TEST DRAIN RISER; not 2" RISER CLAMP)
_A_RISER = re.compile(rf"\bRISERS?\b(?:[\s.&/]*(?:{_UP}|{_DN}|U|D)\b)*[\s.]*$")
_DUCT_WORD = re.compile(r"\b(?:RISERS?|DUCTS?|DUCTWORK)\b")


_SIZE_FIRST = re.compile(r"(?:\d{1,3}|\d/\d{1,2})[ \-/\d]*(?:\"|X|Ø|DIA)|Ø")


def _run_on(lines: Sequence[str]) -> str:
    """The lines of a note as one text: a line that begins with a size begins something else."""
    out = ""
    for ln in map(norm, lines):
        out += (("; " if _SIZE_FIRST.match(ln) else " ") if out else "") + ln
    return out


def _pieces(text: str) -> List[str]:
    """A note cut into the things it names, one after another. A piece that says nothing but a way (UP & DN) stays with the one before it."""
    t, cuts = norm(text), [0]
    for m in _CUT.finditer(t):
        a, b = re.search(r"([A-Z]+)\.?\s*$", t[:m.start()]), re.match(r"\s*([A-Z]+)", t[m.end():])
        if not (a and b and _WAY_WORD.fullmatch(a.group(1)) and _WAY_WORD.fullmatch(b.group(1))):
            cuts.append(m.start())
    out = [re.sub(rf"^(?:{_CUT.pattern})\s*", "", t[a:b]).strip(" ,;&+") for a, b in zip(cuts, cuts[1:] + [len(t)])]
    return [p for p in out if p]


def _riser_piece(text: str) -> Optional[str]:
    """The one thing in a line that is a size and the word RISER and nothing the app does not know (2" DRAIN RISER & 2 1/2" ANGLE VALVE, CHAIN & CAP); None when there is none."""
    if not re.search(r"\bRISERS?\b", norm(text)):
        return None
    got = [p for p in _pieces(text) for toks, odd in [tokens(p)] if not odd and _calls_it_a_riser(toks) and not _FITTED.search(p)]
    return got[0] if got else None


def named_too(p: Dict[str, Any], lines: Sequence[str], rest: Sequence[str], duct: bool = True) -> List[Dict[str, Any]]:
    """The pipes (or ducts) a note names besides the one its direction is read for: [{"size", "kind", "text"}]. 4" RISER UP/DN W/ 2" ASSEMBLY, 2" DRAIN RISER: the
    drain riser is a pipe of its own; the assembly is fitted to the first. A size counts when nothing else used it and a pipe word stands with it."""
    want, word = ("rect", "round") if duct else ("pipe", "round"), _DUCT_WORD if duct else _PIPE_WORD
    said = {tuple(s["size"]) for s in p["says"] if s.get("size")}
    used, floors = set(said), any(s.get("floors") for s in p["says"])
    head, out = _run_on(lines), []
    cut = _AFTER_WITH.search(head)
    n = len(_pieces(head[:cut.start()] if cut and cut.start() > 0 else head))
    for k, piece in enumerate(_pieces(_run_on(list(lines) + list(rest)))):
        toks, odd = tokens(piece, duct)
        sizes = list(dict.fromkeys((kind, v) for kind, v in toks if kind in want))      # one piece may print a size for each way and each floor: one pipe
        way = any(kind in _WAYS for kind, _v in toks)
        if not sizes or way and (floors or len(sizes) == 1) and all(v in (said if floors else used) for _k, v in sizes):
            used -= {v for _k, v in sizes}
            continue
        if not _A_RISER.search(piece) and (odd or _FITTED.search(piece) or k >= n and not word.search(piece)):
            continue                                            # what is fitted to the pipe; its words are quoted with the note
        for kind, v in sizes:
            if v in used:
                used.discard(v)
            else:
                out.append({"size": v, "kind": kind, "text": piece})
    return out


# ── the page ────────────────────────────────────────────────────────────────

def _own(d: dict) -> bool:
    from lib.plan_stacks import is_own_layer
    c = d.get("colour")
    return is_own_layer(d.get("layer")) and not (c and min(c) > PALE)


def _points(d: dict) -> List[Pt]:
    return [tuple(p) for it in d["items"] for p in it[1:] if isinstance(p, (tuple, list))]


def _corners(d: dict) -> List[Pt]:
    out: List[Pt] = []
    for p in _points(d):
        if not any(abs(p[0] - q[0]) < 0.08 and abs(p[1] - q[1]) < 0.08 for q in out):
            out.append(p)
            if len(out) > 5:
                break
    return out


def _arrow(d: dict) -> Optional[Tuple[Pt, Tuple[Pt, Pt]]]:
    """(its point, the two corners of its back) when the path is one slender triangle."""
    if not 2 <= len(d["items"]) <= 6 or any(it[0] != "l" for it in d["items"]):
        return None
    r = d["rect"]
    if max(r[2] - r[0], r[3] - r[1]) > ARROW_PT:
        return None
    c = _corners(d)
    if len(c) != 3:
        return None
    sides = sorted(((math.dist(c[a], c[b]), k) for k, (a, b) in enumerate(((1, 2), (0, 2), (0, 1)))))
    if sides[0][0] < 0.3 or sides[0][0] > 0.75 * sides[1][0]:
        return None
    if len(d["items"]) == 2 and not d.get("filled"):
        return None
    k = sides[0][1]
    return c[k], tuple(p for j, p in enumerate(c) if j != k)


def _is_rect(c: Sequence[Pt]) -> Optional[List[Pt]]:
    """Four corners in order round, when they are a rectangle."""
    if len(c) != 4:
        return None
    mx, my = sum(p[0] for p in c) / 4, sum(p[1] for p in c) / 4
    c = sorted(c, key=lambda p: math.atan2(p[1] - my, p[0] - mx))
    if abs(math.dist(c[0], c[2]) - math.dist(c[1], c[3])) > 0.03 * math.dist(c[0], c[2]) + 0.15:
        return None
    if math.dist(((c[0][0] + c[2][0]) / 2, (c[0][1] + c[2][1]) / 2), ((c[1][0] + c[3][0]) / 2, (c[1][1] + c[3][1]) / 2)) > 0.3:
        return None
    return c


def _ring(d: dict) -> Optional[Tuple[float, float, float]]:
    """(cx, cy, r) of one closed round outline: a circle, or a band drawn round (its outer edge)."""
    x0, y0, x1, y1 = d["rect"]
    w, h = x1 - x0, y1 - y0
    if not 2 * RING_PT[0] <= max(w, h) <= 120 or abs(w - h) > 0.06 * max(w, h) + 0.25:
        return None
    pts = _points(d)
    if any(it[0] == "c" for it in d["items"]):
        if len(d["items"]) < 4 or any(it[0] != "c" for it in d["items"]):
            return None
        pts = [tuple(p) for it in d["items"] for p in (it[1], it[4])]
        floor_ = 0.97
    else:
        if len(d["items"]) < 8:
            return None
        floor_ = 0.70 if d.get("filled") else 0.93
    cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, (w + h) / 4
    far = [math.dist((cx, cy), p) for p in pts]
    if min(far) < floor_ * r - 0.15 or max(far) > 1.04 * r + 0.15:
        return None
    turn = {int((math.atan2(p[1] - cy, p[0] - cx) + math.pi) / (math.pi / 4) - 1e-9) for p in pts}
    return (cx, cy, r) if len(turn) >= (4 if d["items"][0][0] == "c" else 7) else None


def _open_ring(d: dict) -> Optional[Tuple[float, float, float]]:
    """(cx, cy, r) of a ring drawn open on one side, more than half of it round: a riser that turns down."""
    x0, y0, x1, y1 = d["rect"]
    if not 2.4 <= max(x1 - x0, y1 - y0) <= 2 * RING_PT[1] or min(x1 - x0, y1 - y0) < 0.5 * max(x1 - x0, y1 - y0):
        return None
    if d.get("filled"):
        if len(d["items"]) < 24:
            return None
        pts, slack = _points(d), 0.22
    elif len(d["items"]) >= 2 and all(it[0] == "c" for it in d["items"]):
        pts, slack = [tuple(p) for it in d["items"] for p in (it[1], it[4])], 0.05
        pts += [tuple((it[1][i] + 3 * it[2][i] + 3 * it[3][i] + it[4][i]) / 8 for i in (0, 1)) for it in d["items"]]
    else:
        return None
    a = np.array(pts, float)
    m = a.mean(0)
    q = a - m
    sol = np.linalg.lstsq(np.c_[q * 2, np.ones(len(q))], (q ** 2).sum(1), rcond=None)[0]
    r = math.sqrt(max(sol[2] + sol[0] ** 2 + sol[1] ** 2, 0.0))
    c = sol[:2] + m
    if not RING_PT[0] <= r <= RING_PT[1] or np.abs(np.hypot(*(a - c).T) - r).max() > slack * r + 0.1:
        return None
    ang = np.sort(np.arctan2(a[:, 1] - c[1], a[:, 0] - c[0]))
    gap = max(np.diff(ang).max(initial=0.0), ang[0] + math.tau - ang[-1])
    return (float(c[0]), float(c[1]), float(r)) if gap <= math.pi * 0.95 else None


class _Page:
    """The page's own ink, sorted into what a riser's note, leader and outline are made of."""

    def __init__(self, page):
        self.arrows: List[Tuple[Pt, Tuple[Pt, Pt]]] = []
        self.segs: List[Tuple[Pt, Pt]] = []
        self.rects: List[Dict[str, Any]] = []
        self.rings: List[Dict[str, Any]] = []
        self.blobs: List[Box] = []
        self.letters: Dict[Tuple, List[List[Pt]]] = defaultdict(list)
        for d in page.drawings:
            if not d.get("items") or not _own(d):
                continue
            r = d["rect"]
            a = _arrow(d)
            if a:
                self.arrows.append(a)
                continue
            ring = _ring(d)
            if ring:
                self.rings.append({"x": ring[0], "y": ring[1], "r": ring[2], "filled": bool(d.get("filled"))})
                if len(d["items"]) > 8:
                    continue
            else:
                ring = _open_ring(d)
                if ring:
                    self.rings.append({"x": ring[0], "y": ring[1], "r": ring[2], "filled": bool(d.get("filled")), "open": True})
            if d.get("filled"):
                if max(r[2] - r[0], r[3] - r[1]) <= 12:
                    self.blobs.append(tuple(r))
                # a thin filled strip is a line drawn with its width
                strip = self._strip(d)
                if strip:
                    self.segs.append(strip)
                continue
            path: List[List[Pt]] = []
            for it in d["items"]:
                if it[0] == "l":
                    a_, b_ = tuple(it[1]), tuple(it[2])
                    if a_ == b_:
                        continue
                    self.segs.append((a_, b_))
                    if path and math.dist(path[-1][-1], a_) < 0.05:
                        path[-1].append(b_)
                    else:
                        path.append([a_, b_])
                elif it[0] == "c":
                    p = [tuple(it[1])]
                    for k in range(1, 5):
                        t = k / 4
                        p.append(tuple((1 - t) ** 3 * it[1][i] + 3 * (1 - t) ** 2 * t * it[2][i] + 3 * (1 - t) * t * t * it[3][i] + t ** 3 * it[4][i] for i in (0, 1)))
                    self.segs += [(u, v) for u, v in zip(p, p[1:]) if u != v]
            if path and max(r[2] - r[0], r[3] - r[1]) <= LETTER_PT:
                self.letters[(d.get("layer"), d.get("colour"), d.get("width"))] += path
        self.grid: Dict[Tuple[int, int], List[Tuple[int, int]]] = defaultdict(list)
        for i, s in enumerate(self.segs):
            for e in (0, 1):
                self.grid[(int(s[e][0]), int(s[e][1]))].append((i, e))
        self.arrow_grid = defaultdict(list)
        for i, (tip, back) in enumerate(self.arrows):
            self.arrow_grid[(int(tip[0] // 32), int(tip[1] // 32))].append(i)
        self._rects()

    @staticmethod
    def _strip(d) -> Optional[Tuple[Pt, Pt]]:
        c = _corners(d)
        q = _is_rect(c) if len(c) == 4 else None
        if not q:
            return None
        a, b = math.dist(q[0], q[1]), math.dist(q[1], q[2])
        if min(a, b) > 0.2 * max(a, b) or max(a, b) < 2:
            return None
        mid = lambda p, r: ((p[0] + r[0]) / 2, (p[1] + r[1]) / 2)
        return (mid(q[1], q[2]), mid(q[3], q[0])) if a > b else (mid(q[0], q[1]), mid(q[2], q[3]))

    def ends_at(self, p: Pt, tol: float = JOIN_PT) -> List[Tuple[int, int]]:
        out = []
        for gx in range(int(p[0] - tol) - 1, int(p[0] + tol) + 2):
            for gy in range(int(p[1] - tol) - 1, int(p[1] + tol) + 2):
                out += [(i, e) for i, e in self.grid.get((gx, gy), ()) if math.dist(self.segs[i][e], p) <= tol]
        return out

    def _rects(self):
        """Every rectangle whose four sides are drawn, with the lines drawn inside it from its corners (a cross, one diagonal, or two lines that meet in it)."""
        seen = {}
        size = [math.dist(*s) for s in self.segs]
        for i, (a, b) in enumerate(self.segs):
            if not RECT_PT[0] <= size[i] <= RECT_PT[1]:
                continue
            ux, uy = (b[0] - a[0]) / size[i], (b[1] - a[1]) / size[i]
            for j, e in self.ends_at(b):
                if j == i or not RECT_PT[0] <= size[j] <= RECT_PT[1]:
                    continue
                c = self.segs[j][1 - e]
                vx, vy = (c[0] - b[0]) / size[j], (c[1] - b[1]) / size[j]
                if abs(ux * vx + uy * vy) > 0.03:
                    continue
                d = (a[0] + c[0] - b[0], a[1] + c[1] - b[1])
                key = tuple(round(v) for v in (min(a[0], b[0], c[0], d[0]) * 2, min(a[1], b[1], c[1], d[1]) * 2, max(a[0], b[0], c[0], d[0]) * 2, max(a[1], b[1], c[1], d[1]) * 2))
                if key in seen:
                    continue
                if self._side(c, d) and self._side(d, a):
                    seen[key] = {"corners": [a, b, c, d], "w": size[i], "h": size[j], "u": (ux, uy)}
        for q in seen.values():
            q["x"], q["y"] = sum(p[0] for p in q["corners"]) / 4, sum(p[1] for p in q["corners"]) / 4
            q["cross"] = self._cross(q)
            self.rects.append(q)
        for q in self.rects:                       # a duct's lining or frame: a plain rectangle drawn round it about the same middle
            q["frame"] = next((f["corners"] for f in sorted(self.rects, key=lambda f: f["w"] * f["h"]) if f is not q and not f["cross"] and math.dist((f["x"], f["y"]), (q["x"], q["y"])) <= 1.0
                               and q["w"] * q["h"] < f["w"] * f["h"] <= 3.0 * q["w"] * q["h"] and all(_inside(f["corners"], p, 0.3) for p in q["corners"])), None) if q["cross"] else None

    def _side(self, a: Pt, b: Pt) -> bool:
        return any(math.dist(self.segs[i][1 - e], b) <= JOIN_PT for i, e in self.ends_at(a))

    def _cross(self, q) -> int:
        """How many of its corners a line leaves slanting into it."""
        n = 0
        c = q["corners"]
        for k, p in enumerate(c):
            for i, e in self.ends_at(p):
                o = self.segs[i][1 - e]
                ux, uy = q["u"]
                dx, dy = o[0] - p[0], o[1] - p[1]
                L = math.hypot(dx, dy)
                if L < 0.3 * min(q["w"], q["h"]) or L > 1.05 * math.hypot(q["w"], q["h"]):
                    continue
                along, over = abs(dx * ux + dy * uy) / L, abs(dy * ux - dx * uy) / L
                if along > 0.12 and over > 0.12 and _inside(c, o, 0.6):
                    n += 1
                    break
        return n


def _inside(c: Sequence[Pt], p: Pt, slack: float = 0.0) -> bool:
    return _off(c, p) <= slack


def _off(c: Sequence[Pt], p: Pt) -> float:
    """How far outside a rectangle a point stands (0 inside)."""
    a, b, d = c[0], c[1], c[3]
    w, h = math.dist(a, b) or 1e-9, math.dist(a, d) or 1e-9
    u = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / w
    v = ((p[0] - a[0]) * (d[0] - a[0]) + (p[1] - a[1]) * (d[1] - a[1])) / h
    return math.hypot(max(0.0, -u, u - w), max(0.0, -v, v - h))


# ── the notes ───────────────────────────────────────────────────────────────

def _turn(b: Box, way: str) -> Box:
    """A box as it lies when its lettering is turned to read left to right."""
    x0, y0, x1, y1 = b
    return b if way == "ltr" else (-y1, x0, -y0, x1) if way == "btt" else (y0, -x1, y1, -x0)


def _back(b: Box, way: str) -> Box:
    x0, y0, x1, y1 = b
    return b if way == "ltr" else (y0, -x1, y1, -x0) if way == "btt" else (-y1, x0, -y0, x1)


def _in_tag(b: Box, tags) -> Optional[int]:
    """The tag whose ring lettering stands in."""
    x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    got = next((k for k, c in enumerate(tags) if math.dist((x, y), (c["x"], c["y"])) < c["r"]), None)
    if got is None:                                 # the first or last figure of a long name stands on the ring itself, but never beside it as a note does
        got = next((k for k, c in enumerate(tags) if math.dist((x, y), (c["x"], c["y"])) < 1.15 * c["r"] and abs(b[0] - c["x"]) <= c["r"] + 0.1 and abs(b[2] - c["x"]) <= c["r"] + 0.1), None)
    return got


def _word_lines(page, tags=()) -> List[Dict[str, Any]]:
    rows = []
    by = defaultdict(list)
    for w in page.directed_word_boxes:
        if str(w[0]).strip() and w[5] in ("ltr", "btt", "ttb"):
            by[w[5]].append((_turn(tuple(w[1:5]), w[5]), str(w[0]), _in_tag(w[1:5], tags)))
    for way, ws in by.items():
        ws.sort(key=lambda w: (w[0][0], w[0][1]))
        lines: List[Dict[str, Any]] = []
        near = defaultdict(list)
        for b, t, ring in ws:
            h, c = b[3] - b[1], (b[1] + b[3]) / 2
            got = None
            for k in range(int(c // 6) - 2, int(c // 6) + 3):
                for ln in near[k]:
                    if ln["ring"] != ring:
                        continue
                    q = ln["box"]
                    H = q[3] - q[1]
                    if -0.6 * H <= b[0] - q[2] <= 1.1 * H and (abs((q[1] + q[3]) / 2 - c) <= 0.35 * h and 0.6 <= h / max(H, 1e-6) <= 1.7 or _under_bar(ln["text"], q, b, t)):
                        got = ln
            if got is None:
                got = {"box": b, "text": t, "way": way, "ring": ring}
                lines.append(got)
                near[int(c // 6)].append(got)
            elif _under_bar(got["text"], got["box"], b, t):
                got["text"] = got["text"][:-1].rstrip() + " " + got["text"][-1] + "/" + t
                got["box"] = got["box"][:2] + (max(got["box"][2], b[2]), got["box"][3])
            else:
                q = got["box"]
                got["text"] += " " + t
                got["box"] = (min(q[0], b[0]), min(q[1], b[1]), max(q[2], b[2]), max(q[3], b[3]))
        rows += lines
    return rows


def _under_bar(text: str, line: Box, b: Box, t: str) -> bool:
    """Whether a small figure set low is the lower half of a fraction whose upper half ends the line: 2 1/2 kept as "21" and a "2" under it."""
    H = line[3] - line[1]
    return bool(re.fullmatch(r"2|4|8|16", t) and re.search(r"(?:^|\d| )[1357]$", text) and b[3] - b[1] <= 0.8 * H and b[1] >= line[1] + 0.25 * H and b[3] >= line[3] - 0.15 * H)


def _stroke_lines(pg: _Page, tags=(), beside: Optional[list] = None) -> List[Dict[str, Any]]:
    """The lettering drawn as strokes, read line by line. Only a heap of strokes that could hold a size and a direction is read; the lines of the others go into
    `beside`: a note may be lettered in more than one heap."""
    out = []
    heaps_of = defaultdict(list)
    for key, polys in pg.letters.items():
        for p in polys:
            heaps_of[(key, _in_tag(T.box([p]), tags))].append(p)
    for (_key, ring), polys in heaps_of.items():
        if len(polys) < (4 if ring is None else 2):
            continue
        bx = [T.box([p]) for p in polys]
        tall = sorted(b[3] - b[1] for b in bx if b[3] - b[1] > 1.0)
        wide = max(6.0, min(18.0, 1.8 * (tall[len(tall) * 3 // 4] if tall else 0.0)))
        parent = list(range(len(polys)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        cell = defaultdict(list)
        for i, b in enumerate(bx):
            for gx in range(int((b[0] - wide / 2) // 12), int((b[2] + wide / 2) // 12) + 1):
                for gy in range(int((b[1] - 2) // 12), int((b[3] + 2) // 12) + 1):
                    cell[(gx, gy)].append(i)
        for ids in cell.values():
            for n, i in enumerate(ids):
                for j in ids[n + 1:]:
                    if find(i) != find(j) and bx[i][0] - wide <= bx[j][2] and bx[j][0] - wide <= bx[i][2] and bx[i][1] - 4 <= bx[j][3] and bx[j][1] - 4 <= bx[i][3]:
                        parent[find(i)] = find(j)
        heaps = defaultdict(list)
        for i in range(len(polys)):
            heaps[find(i)].append(polys[i])
        for heap in heaps.values():
            if not (5 if ring is None else 1) <= len(heap) <= 700:             # KE over 1: the 1 is one stroke
                continue
            b = T.box(heap)
            if ring is not None:
                out += _read_heap(heap, "ltr", True, least=1)
                continue
            for way in (("ltr",) if b[2] - b[0] >= 0.8 * (b[3] - b[1]) else ("btt", "ltr")):
                got = _read_heap(heap, way, beside=beside)
                if got:
                    out += got
                    break
    return out


def _read_heap(heap, way, always=False, least: int = 2, beside: Optional[list] = None) -> List[Dict[str, Any]]:
    ps = heap if way == "ltr" else [[(-y, x) for x, y in p] for p in heap]
    out, hit = [], False
    for r in T.lines(ps):
        cols: List[List] = []                      # one line may hold two notes side by side
        bs = sorted(((T.box(p), p) for p in r), key=lambda t: t[0][0])
        h = max((b[3] - b[1] for b, _p in bs), default=0) or 1.0
        hi = None
        for b, p in bs:
            if hi is None or b[0] > hi + T.BLOCK_GAP * h:
                cols.append([])
                hi = b[2]
            cols[-1].append(p)
            hi = max(hi, b[2])
        for col in cols:
            t = T.read_line(col).strip()
            if sum(ch.isalnum() for ch in t) >= least:
                q = T.box([pl for p in col for pl in p])
                out.append({"box": q, "text": t, "way": way, "strokes": True})
                hit |= bool(re.search(r"(?<![A-Z])(?:UP|DN|DOWN|THRU|THROUGH)(?![A-Z])", _worded(t).replace("Ø", " ")))
    if not (hit or always) and beside is not None:
        beside += out
    return out if hit or always else []


def _notes(lines: Sequence[Dict[str, Any]], duct: bool = True) -> List[Dict[str, Any]]:
    """The lines that stand under each other as one note, cut where a direction is said again: [{lines, boxes, way, box}]."""
    good = []
    for ln in lines:
        toks, odd = tokens(ln["text"], duct)
        ln["pure"] = bool(toks) and not odd and any(k in _WAYS or k in _SIZES or k == "floors" or (k, _v) == ("word", "CHUTE") for k, _v in toks)
        ln["ways"] = any(k in _WAYS for k, _v in toks)
        ln["sizes"] = any(k in _SIZES for k, _v in toks)
        if ln["ways"] and not ln["sizes"] and not _POINTS.search(_worded(ln["text"])):
            ln["ways"] = ln["pure"] = False             # a rise or a drop without a size is a word of a sentence (a pressure drop)
        ln["said"] = ln["ways"] and (ln["sizes"] or any(k == "word" for k, _v in toks))
        ln["pure"] = ln["pure"] or not odd and _calls_it_a_riser(toks)
        ln["other"] = ln["sizes"] and not ln["ways"] and _riser_piece(ln["text"]) is not None      # a riser with its own size and no way: a second pipe under a note that has said its own
        ln["said"] = ln["said"] or ln["other"]
        if ln["pure"] or ln["said"] or ln["ways"]:
            good.append(ln)
    good.sort(key=lambda q: (q["way"], q["box"][1], q["box"][0]))
    used, out = set(), []

    def after(q, among=None):
        """The line right under this one, begun at the same edge (or set about the same middle)."""
        b = q["box"]
        h = b[3] - b[1]
        best = None
        for k, o in enumerate(good if among is None else among):
            c = o["box"]
            if o is q or o["way"] != q["way"] or (k in used or not o["pure"] if among is None else id(o) in told):
                continue
            if 0.3 * h < (c[1] + c[3] - b[1] - b[3]) / 2 <= 2.2 * h and (abs(c[0] - b[0]) <= 1.2 * h or abs(c[2] - b[2]) <= 1.2 * h or abs((c[0] + c[2] - b[0] - b[2]) / 2) <= 0.8 * h) and 0.6 <= (c[3] - c[1]) / max(h, 1e-6) <= 1.7:
                if best is None or c[1] < (good if among is None else among)[best]["box"][1]:
                    best = k
        return best

    def goes_on(note):
        """The lines under a note that belong to it and say nothing of its own direction: a second riser, or what the line before broke off in."""
        out, last = [], note[-1]
        while len(out) < 4:
            told.update(id(good[k]) for k in used)
            n = after(last, lines)
            o = lines[n] if n is not None else None
            if o is None or o["ways"] or not (o["other"] or _OPEN_END.search(norm(last["text"])) or _GOES_ON.match(norm(o["text"])) or _all_fitted(o["text"])):
                break
            told.add(id(o))
            used.update(k for k, g in enumerate(good) if g is o)
            out.append(o)
            last = o
        return out
    told: set = set()
    for k, q in enumerate(good):
        if k in used or not (q["pure"] or q["said"]):
            continue
        used.add(k)
        note = [q]
        while q["pure"] or len(note) == 1:
            n = after(note[-1])
            if n is None:
                break
            p = parse([x["text"] for x in note + [good[n]]], duct)
            if p and _twice(p) or good[n]["other"] and any(x["ways"] for x in note) and any(x["sizes"] for x in note):
                break
            used.add(n)
            note.append(good[n])
        out.append(note)
        note[0]["rest"] = goes_on(note)
        # a line of it that could not be read: what the note says of the other direction is not known
        b, h = note[-1]["box"], note[-1]["box"][3] - note[-1]["box"][1]
        note[0]["cut"] = any("?" in o["text"] and re.search(r"[\dXØ\"]", norm(o["text"])) and o["way"] == q["way"] and not o["pure"] and 0.3 * h < (o["box"][1] + o["box"][3] - b[1] - b[3]) / 2 <= 1.8 * h
                             and (abs(o["box"][0] - b[0]) <= 1.2 * h or abs(o["box"][2] - b[2]) <= 1.2 * h) for o in lines)
    return [{"cut": n[0]["cut"], "rest": n[0]["rest"], "lines": [x["text"] for x in n], "boxes": [_back(x["box"], x["way"]) for x in n], "turned": [x["box"] for x in n], "way": n[0]["way"]} for n in out]


#: more lines than this under one another are a column of text
NOTE_LINES = 40
#: the general notes of a sheet: an item of a numbered list, or what stands under the word NOTES. A note at a riser is neither, however long it is
_ITEM_NO = re.compile(r"^\(?(?:\d{1,2}|[A-Z])[.)](?= ?[A-Z])(?! ?[A-Z]\.)")
_HEADING = re.compile(r"^(?!SEE\b|REFER\b|AS\b|PER\b)(?:[A-Z/&,\-]+ ){0,3}(?:NOTES|SPECIFICATIONS?|REQUIREMENTS) ?:?$")
_WAY_SAID = re.compile(rf"\b(?:{_UP}|{_DN}|THRU|THROUGH|U ?[/&+] ?D)\b")
#: words with a direction that speak of what is walked on, or of the plans
_WALKED = re.compile(r"\b(?:STAIRS?|STEPS?|LADDERS?|RAMPS?|SLOPED?|PITCH(?:ED)?|ESCALATORS?|ELEVATORS?|HATCH|PLANS?)\b")


#: the words of a specification
_SPEC = re.compile(r"\b(?:SHALL|COMPLY|CONFORMS?|IN ACCORDANCE)\b")


def _apart(said: Sequence[str], duct: bool) -> bool:
    """Whether a text in the words of a specification has its size in one sentence and its direction in another: PIPES PASSING THROUGH WALLS SHALL .. 1/2" ORIFICE."""
    if not any(_SPEC.search(norm(t)) for t in said):
        return False
    size = [i for i, t in enumerate(said) if any(k in _SIZES for k, _v in tokens(t, duct)[0])]
    way = [i for i, t in enumerate(said) if _WAY_SAID.search(_worded(t))]
    return bool(size and way) and min(abs(a - b) for a in size for b in way) > 1


#: ALL DUCTS OF 12X8 AND LARGER, PIPES OVER 4": the size speaks of a class of them and is no one's own
_AND_LARGER = re.compile(r"\s*(?:(?:AND|OR|&)\s+)?(?:LARGER|SMALLER|GREATER|BIGGER|LESS)\b|\s*(?:AND|OR|&)\s+(?:OVER|UNDER)\b")
_LARGER_THAN = re.compile(r"\b(?:OVER|UNDER|EXCEEDING|(?:LARGER|SMALLER|GREATER|BIGGER|LESS) THAN)\s*$")


def _own_size(text: str, duct: bool) -> bool:
    """Whether a text gives a size that is one duct's or pipe's own."""
    s = _worded(text)
    for kind, rx in _TOK:
        if kind in _SIZES:
            s = rx.sub(lambda m: " " if _AND_LARGER.match(m.string, m.end()) or _LARGER_THAN.search(m.string[:m.start()]) else m.group(0), s)
    return any(k in _SIZES for k, _v in tokens(s, duct)[0])


def _general(block: Sequence[Dict[str, Any]], lines: Sequence[Dict[str, Any]]) -> bool:
    """Whether a block of lines is one of the sheet's general notes: it, or what stands over it in its column, is numbered or headed so."""
    top = block[0]["box"]
    h, x0, x1, said = top[3] - top[1], min(o["box"][0] for o in block), max(o["box"][2] for o in block), [o["text"] for o in block]
    for o in sorted((o for o in lines if o["way"] == block[0]["way"] and o["box"][3] <= top[1] + 0.3 * h), key=lambda o: -o["box"][3]):
        c = o["box"]
        if top[1] - c[3] > 2.6 * h:
            break
        if abs(c[0] - x0) <= 6 * h and c[2] > x0 and c[0] < x1:
            said.append(o["text"])
            top = c
    return any(_ITEM_NO.search(t) or _HEADING.search(t) for t in map(norm, said))


def _whole(lines: Sequence[Dict[str, Any]], beside: Sequence[Dict[str, Any]], notes: Sequence[Dict[str, Any]], duct: bool, led) -> List[Dict[str, Any]]:
    """The notes that say UP, DN or THRU and that `notes` does not hold as understood, each read over all its lines: 3" EXHAUST AIR / FROM / GWH UP says its size on
    the first line and its direction on the last. `led(note)`: whether a leader starts at it. None of them is dropped: what cannot be understood is named. One that
    `notes` holds without its size (KITCHEN EXHAUST / RISER UP under 8"Ø) is given with it, and the short one is marked `part`."""
    says = [(n, (parse(n["lines"], duct) or {}).get("says")) for n in notes]
    short = {(n["way"], tuple(b)): n for n, s in says if s and all(x["size"] is None and x["kind"] is None for x in s) for b in n["turned"]}
    read_ = {(n["way"], tuple(b)) for n, s in says if s for b in n["turned"]} - set(short)
    free = [q for q in list(lines) + list(beside) if q.get("ring") is None and (q["way"], tuple(q["box"])) not in read_]
    out, seen = [], set()

    def step(q, down) -> Optional[Dict[str, Any]]:
        b = q["box"]
        h, best = b[3] - b[1], None
        for o in free:
            c = o["box"]
            off = (c[1] + c[3] - b[1] - b[3]) / 2 * (1 if down else -1)
            if o["way"] == q["way"] and 0.3 * h < off <= 2.2 * h and 0.6 <= (c[3] - c[1]) / max(h, 1e-6) <= 1.7 and (best is None or off < best[0]) and (
                    abs(c[0] - b[0]) <= 1.2 * h or abs(c[2] - b[2]) <= 1.2 * h or abs((c[0] + c[2] - b[0] - b[2]) / 2) <= 0.8 * h):
                best = (off, o)
        return best[1] if best else None
    for q in free:
        if not _WAY_SAID.search(_worded(q["text"])):
            continue
        block = [q]
        for down in (True, False):
            while len(block) <= NOTE_LINES:
                o = step(block[-1] if down else block[0], down)
                if o is None:
                    break
                block.insert(len(block) if down else 0, o)
        key = frozenset((o["way"], tuple(o["box"])) for o in block)
        if key in seen or len(block) > NOTE_LINES:
            continue
        seen.add(key)
        said = [o["text"] for o in block]
        text = _worded(" ".join(said))
        toks, _odd = tokens(text, duct)
        size = any(k in _SIZES for k, _v in toks)
        if _of_a_stair(text, duct) or not size and (_WALKED.search(text) or not re.search(r"[A-Z]{2,}", _WAY_SAID.sub(" ", text))):
            continue                                            # UP 16, SLOPE DN: of a stair or a roof
        note = {"cut": False, "rest": [], "lines": said, "boxes": [_back(o["box"], o["way"]) for o in block], "turned": [o["box"] for o in block], "way": q["way"], "whole": True}
        parts = [short[k] for k in key if k in short]
        if parts and not size:
            continue                                            # it is held as it is
        if led(note) or size and _own_size(text, duct) and not _general(block, list(lines) + list(beside)) and not _apart(said, duct):
            out.append(note)
            for n in parts:
                n["part"] = True
    return out


def _as_said(lines: Sequence[str], duct: bool) -> Optional[Dict[str, Any]]:
    """A note that `parse` makes nothing of, as far as it can be told: its directions, and its size when it prints one alone."""
    toks, odd = tokens(" ".join(lines), duct)
    sizes = list(dict.fromkeys((k, v) for k, v in toks if k in _SIZES))
    kind, size = sizes[0] if len(sizes) == 1 else (None, None)
    ways = dict.fromkeys(w for k, _v in toks for w in (_WAYS.get(k) or ((OPEN,) if k == "open" else ())))
    says = [{"floors": None, "way": w, "size": size, "kind": kind} for w in ways]
    return {"says": says, "service": None, "riser": True, "chute": False, "odd": odd if sizes else [], "more": "", "clash": len(sizes) > 1, "unsized": not sizes} if says else None


#: a line that ends so goes on in the next, and one that begins so goes on from the line before; and a line of nothing but what is fitted to a pipe
_OPEN_END = re.compile(r"(?:[,&+/\-]|\bAND|\bWITH|\bW/)\s*$")
_GOES_ON = re.compile(r"(?:[,&+]|(?:AND|WITH|C/W)\b|W/)")


def _all_fitted(text: str) -> bool:
    left = _FITTED.sub(" ", norm(text))
    return left != norm(text) and not tokens(re.sub(rf"{_FRAC} ?\"", " ", left))[1]


def _twice(p) -> bool:
    seen = set()
    for s in p["says"]:
        for f in s["floors"] or (None,):
            if (f, s["way"]) in seen:
                return True
            seen.add((f, s["way"]))
    return False


# ── the leaders ─────────────────────────────────────────────────────────────

def _unturn(p: Pt, way: str) -> Pt:
    return p if way == "ltr" else (p[1], -p[0]) if way == "btt" else (-p[1], p[0])


def _landings(pg: _Page, note, tags) -> Tuple[List[Tuple[int, int]], Optional[dict]]:
    """(the leader ends that stand at this note, the tag beside it)."""
    out, way = [], note["way"]
    boxes = note["turned"]
    h = max(b[3] - b[1] for b in boxes)
    x0, x1 = min(b[0] for b in boxes), max(b[2] for b in boxes)
    y0, y1 = min(b[1] for b in boxes), max(b[3] for b in boxes)
    tag = None
    for c in tags:
        cx, cy, _a, _b = _turn((c["x"], c["y"], c["x"], c["y"]), way)
        if y0 - 0.7 * c["r"] <= cy <= y1 + 0.7 * c["r"]:
            gap = max(x0 - cx, cx - x1) - c["r"]
            if -0.3 * h <= gap <= 2.5 * h and (tag is None or gap < tag[0]):
                tag = (gap, c)
    spots = []
    for b in boxes:
        c = (b[1] + b[3]) / 2
        spots += [((b[0], c), -1, b), ((b[2], c), 1, b)]
    reach = START_H * h + 1.0
    for (sx, sy), side, b in spots:
        p = _unturn((sx, sy), way)
        for i, e in pg.ends_at(p, reach):
            q = pg.segs[i][e]
            tx, ty, _a, _b = _turn((q[0], q[1], q[0], q[1]), way)
            o = pg.segs[i][1 - e]
            ox, oy, _a, _b = _turn((o[0], o[1], o[0], o[1]), way)
            if _within(o, x0 - 0.3, y0 - 0.3, x1 + 0.3, y1 + 0.3, way) or abs(ox - tx) < 0.05 * h and min(ty, oy) >= b[1] - 0.2 * h and max(ty, oy) <= b[3] + 0.2 * h:
                continue                              # a stroke of the lettering itself
            if tag and math.dist(o, (tag[1]["x"], tag[1]["y"])) <= tag[1]["r"] + 1.0:
                continue
            if (tx - sx) * side >= -0.25 * h and (ox - tx) * side >= -0.05 and abs(ty - sy) <= 0.75 * h and math.dist(q, o) > 0.6 * h and not _within(o, x0, y0, x1, y1, way):
                out.append((i, e))
    if tag:
        c = tag[1]
        for i, e in _on_ring(pg, c):
            out.append((i, e))
    seen, uniq = set(), []
    for i, e in out:
        k = tuple(round(v, 1) for v in sorted(pg.segs[i])[0] + sorted(pg.segs[i])[1])
        if k not in seen:
            seen.add(k)
            uniq.append((i, e))
    return uniq, tag[1] if tag else None


def _within(p, x0, y0, x1, y1, way) -> bool:
    x, y, _a, _b = _turn((p[0], p[1], p[0], p[1]), way)
    return x0 < x < x1 and y0 < y < y1


def _on_ring(pg, c) -> List[Tuple[int, int]]:
    """The lines that leave a tag: one end on its ring or inside it, the other well outside."""
    out, m = [], (c["x"], c["y"])
    for i, e in pg.ends_at(m, c["r"] + 1.6):
        if math.dist(pg.segs[i][1 - e], m) > c["r"] + 2.5:
            out.append((i, e))
    return out


def _arrow_at(pg: _Page, p: Pt, frm: Pt) -> Optional[Tuple[Pt, Tuple[float, float]]]:
    """The point and the direction of the arrowhead a line ends in."""
    best = None
    for gx in (-1, 0, 1):
        for gy in (-1, 0, 1):
            for i in pg.arrow_grid.get((int(p[0] // 32) + gx, int(p[1] // 32) + gy), ()):
                tip, back = pg.arrows[i]
                mid = ((back[0][0] + back[1][0]) / 2, (back[0][1] + back[1][1]) / 2)
                L = math.dist(tip, mid) or 1e-9
                u = ((tip[0] - mid[0]) / L, (tip[1] - mid[1]) / L)
                along = (p[0] - mid[0]) * u[0] + (p[1] - mid[1]) * u[1]
                off = abs((p[0] - mid[0]) * u[1] - (p[1] - mid[1]) * u[0])
                d = math.dist(p, frm) or 1e-9
                same = ((p[0] - frm[0]) * u[0] + (p[1] - frm[1]) * u[1]) / d
                if -1.0 <= along <= L + 0.8 and off <= 0.8 and same > 0.9 and (best is None or off < best[0]):
                    best = (off, tip, u)
    return best[1:] if best else None


def _follow(pg: _Page, start: Tuple[int, int]) -> List[Dict[str, Any]]:
    """Where a leader ends: [{tip, u, arrow}]."""
    out, seen = [], {start[0]}
    todo = [(start[0], start[1], 0)]
    while todo:
        i, e, n = todo.pop()
        a, b = pg.segs[i][e], pg.segs[i][1 - e]
        hit = _arrow_at(pg, b, a)
        if hit:
            out.append({"tip": hit[0], "u": hit[1], "arrow": True})
            continue
        nxt = [(j, k) for j, k in pg.ends_at(b, 0.35) if j not in seen and math.dist(*pg.segs[j]) > 1.0]
        if n + 1 >= MAX_HOPS or len(nxt) > 3:
            nxt = []
        if not nxt:
            d = math.dist(a, b) or 1e-9
            out.append({"tip": b, "u": ((b[0] - a[0]) / d, (b[1] - a[1]) / d), "arrow": False})
        for j, k in nxt:
            seen.add(j)
            todo.append((j, k, n + 1))
    if any(o["arrow"] for o in out):
        out = [o for o in out if o["arrow"]]
    return out[:MAX_ENDS + 1]


def _enter_rect(corners, p, u, reach) -> Optional[float]:
    if _inside(corners, p, 0.4):
        return 0.0
    for k in range(1, int(reach * 4) + 1):
        if _inside(corners, (p[0] + u[0] * k / 4, p[1] + u[1] * k / 4)):
            return k / 4
    d = _off(corners, p)
    return d + 1.0 if d <= 2.0 else None


def _enter_ring(c, p, u, reach) -> Optional[float]:
    d = math.dist((c["x"], c["y"]), p)
    if d <= c["r"] + 0.4:
        return 0.0
    for k in range(1, int(reach * 4) + 1):
        if math.dist((c["x"], c["y"]), (p[0] + u[0] * k / 4, p[1] + u[1] * k / 4)) <= c["r"]:
            return k / 4
    return d - c["r"] + 1.0 if d - c["r"] <= 2.0 else None


def _shape_at(pg: _Page, end: Dict[str, Any], duct: bool, ring_note: bool = False, tag: Optional[dict] = None) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """(the outline a leader ends at, None) or (None, why there is none)."""
    p, u = end["tip"], end["u"]
    reach = REACH_PT if end["arrow"] else 1.0
    found, plain = [], []
    for q in pg.rects if duct else ():
        if q["cross"] and math.dist((q["x"], q["y"]), p) <= reach + 0.75 * math.hypot(q["w"], q["h"]):
            d = min((v for v in (_enter_rect(c, p, u, reach) for c in (q["corners"], q["frame"]) if c) if v is not None), default=None)
            if d is not None:
                found.append((d, q["w"] * q["h"], {"shape": "rect", "x": q["x"], "y": q["y"], "w": q["w"], "h": q["h"], "u": q["u"], "cross": q["cross"]}))
    for c in pg.rings:
        if duct and c.get("open"):
            continue
        if RING_PT[0] <= c["r"] <= (40.0 if duct else RING_PT[1]) and math.dist((c["x"], c["y"]), p) <= reach + c["r"] + 0.5:
            d = _enter_ring(c, p, u, reach)
            if d is not None and (not duct or _ring_crossed(pg, c)):
                found.append((d, math.pi * c["r"] ** 2, {"shape": "round", "x": c["x"], "y": c["y"], "d": 2 * c["r"]}))
            elif d is not None and end["arrow"] and c["r"] <= RING_PT[1] and not (tag and math.dist((c["x"], c["y"]), (tag["x"], tag["y"])) < 1):
                plain.append((d, math.pi * c["r"] ** 2, {"shape": "round", "x": c["x"], "y": c["y"], "d": 2 * c["r"], "plain": True}))
    if ring_note and not found:                     # a small round duct may be drawn as a plain ring: its arrow and its printed diameter say what it is
        found = plain
    # one outline inside another about one middle is one riser: the inner one is the duct, the outer one its lining or frame
    alone = []
    for f in sorted(found, key=lambda f: f[1]):
        if not any(math.dist((f[2]["x"], f[2]["y"]), (g[2]["x"], g[2]["y"])) <= 1.0 for g in alone):
            alone.append(f)
        else:
            k = next(i for i, g in enumerate(alone) if math.dist((f[2]["x"], f[2]["y"]), (g[2]["x"], g[2]["y"])) <= 1.0)
            alone[k] = (min(f[0], alone[k][0]),) + alone[k][1:]
    alone.sort(key=lambda f: f[0])
    if not alone and not duct and end["arrow"]:
        d = _dot(pg, p, reach)
        if d:
            return d, None
    if not alone:
        return None, "its leader ends at no duct outline that could be read" if duct else "its leader ends at no riser mark that could be read"
    if len(alone) > 1 and alone[1][0] - alone[0][0] < APART_PT:
        return None, "its leader ends between two marks"
    return alone[0][2], None


def _beside(pg, p) -> Optional[Dict[str, Any]]:
    """The one crossed outline near an arrow that stops short of it; None when there is none, or a second one as near."""
    d = sorted(((_off(q["corners"], p), k) for k, q in enumerate(pg.rects) if q["cross"] and abs(q["x"] - p[0]) < 60 and abs(q["y"] - p[1]) < 60), key=lambda t: t[0])
    if not d or d[0][0] > 2.0 * REACH_PT or len(d) > 1 and d[1][0] < 2.0 * d[0][0]:
        return None
    q = pg.rects[d[0][1]]
    return {"at": [round(q["x"], 2), round(q["y"], 2)], "shape": "rect", "w": q["w"], "h": q["h"], "turn": round(math.degrees(math.atan2(q["u"][1], q["u"][0])), 1), "off": round(d[0][0], 1)}


def _alike(pg, g) -> List[List[float]]:
    """The other plain rings of one size that stand in a row with this one: the note is written at the first of them only."""
    r = g["d"] / 2
    same = [c for c in pg.rings if abs(c["r"] - r) <= 0.04 * r + 0.05]
    row, todo = [], [(g["x"], g["y"])]
    while todo:
        p = todo.pop()
        for c in same:
            q = (c["x"], c["y"])
            if 0.5 * r < math.dist(p, q) <= 5 * r and math.dist(q, (g["x"], g["y"])) > 0.5 * r and not any(math.dist(q, o) < 0.5 * r for o in row):
                row.append(q)
                todo.append(q)
    return sorted([round(x, 2), round(y, 2)] for x, y in row)


def _ring_crossed(pg, c) -> bool:
    """A round duct is drawn with a slanting line across it (a tag's own line lies level)."""
    for i, (a, b) in enumerate(pg.segs):
        if abs(a[0] - c["x"]) <= c["r"] + 1 and abs(a[1] - c["y"]) <= c["r"] + 1 and min(abs(b[0] - a[0]), abs(b[1] - a[1])) > 0.15 * c["r"] and abs(math.dist(a, (c["x"], c["y"])) - c["r"]) <= 0.12 * c["r"] + 0.3 and math.dist(b, (c["x"], c["y"])) <= 1.12 * c["r"] + 0.3 \
                and math.dist(a, b) >= 0.7 * c["r"]:
            return True
    return False


def _dot(pg, p, reach) -> Optional[Dict[str, Any]]:
    """A riser drawn as one filled spot at the arrow's point."""
    heap = [b for b in pg.blobs if b[0] - 3 <= p[0] <= b[2] + 3 and b[1] - 3 <= p[1] <= b[3] + 3]
    if not heap:
        return None
    x0, y0, x1, y1 = min(b[0] for b in heap), min(b[1] for b in heap), max(b[2] for b in heap), max(b[3] for b in heap)
    w, h = x1 - x0, y1 - y0
    if not 1.5 <= max(w, h) <= 14 or abs(w - h) > 0.25 * max(w, h):
        return None
    return {"shape": "round", "x": (x0 + x1) / 2, "y": (y0 + y1) / 2, "d": max(w, h)}


def read(page, duct: bool, ink: Any = None) -> Dict[str, Any]:
    """{"marks": [...], "lost": [...], "boxes": [...], "rings": [...]} of one plan. A mark: its note's `lines`, what they `say`, `service`, the `tag` beside the note,
    where the outline stands (`at`), its drawn `shape`, `w`/`h` or `d` (points) and `turn` (degrees). A lost note: its `lines`, `at` (the note's place), `ends` (the outlines its
    leader ends at, when it could be followed) and `why`. Both: `also`, the other pipes the note names, and `rest`, the lines under it that go on with it.
    `ink`: the page's _Page when the caller has it."""
    pg = ink or _Page(page)
    tags = [c for c in pg.rings if 5.0 <= c["r"] <= 40.0 and not c.get("open")]
    aside: List[Dict[str, Any]] = []
    lines = _word_lines(page, tags) + _stroke_lines(pg, tags, aside)
    marks, lost = [], []
    notes = _notes(lines, duct)
    def spots(note, tags_):
        """Where the leaders of a note end, by the outlines they reach."""
        ends = [e for s in _landings(pg, note, tags_)[0] for e in _follow(pg, s)]
        return [(g["x"], g["y"]) for e in ends if e["arrow"] or not any(x["arrow"] for x in ends) for g in [_shape_at(pg, e, duct)[0]] if g]
    for note in list(notes):                       # a second riser under a note is a note of its own when a leader of its own leads to another outline
        for o in [o for o in note["rest"] if o["other"]]:
            alone = {"cut": False, "rest": [], "lines": [o["text"]], "boxes": [_back(o["box"], o["way"])], "turned": [o["box"]], "way": o["way"]}
            own = spots(alone, [])
            if own and not any(math.dist(a, b) <= 3.0 for a in own for b in spots(note, tags)):
                note["rest"] = [x for x in note["rest"] if x is not o]
                notes.append(alone)
    whole = _whole(lines, aside, notes, duct, lambda n: any(e["arrow"] for s in _landings(pg, n, tags)[0] for e in _follow(pg, s)))
    for note in [n for n in notes if not n.get("part")] + whole:
        p = parse(note["lines"], duct)
        if p is None and note.get("whole"):
            p = _as_said(note["lines"], duct)
        if p is None:
            continue
        if duct and p["service"] and not any(s["kind"] in ("rect", "round", SMUDGED) for s in p["says"]):
            continue                                                # another trade's riser named on this plan
        if not duct and not (p["service"] or p["riser"]):
            if not any(s["kind"] == "pipe" for s in p["says"]) and not (SMUDGED in {s["kind"] for s in p["says"]} and not any("X" in norm(t) for t in note["lines"])):
                continue
        if duct and all(s["kind"] == "pipe" for s in p["says"]) and not p["riser"]:
            pass
        b = (min(q[0] for q in note["boxes"]), min(q[1] for q in note["boxes"]), max(q[2] for q in note["boxes"]), max(q[3] for q in note["boxes"]))
        base = {"lines": note["lines"], "note_box": [round(v, 1) for v in b], "says": p["says"], "service": p["service"], "chute": p["chute"], "more": p["more"]}
        rest = [o["text"] for o in note["rest"]]
        also = named_too(p, note["lines"], rest, duct)
        base.update({"also": also} if also else {}, **({"rest": rest} if rest else {}))
        starts, tag = _landings(pg, note, tags)
        if not starts and not tag and (_general([{"text": t, "box": q, "way": note["way"]} for t, q in zip(note["lines"], note["turned"])], lines + aside)
                                       or any(s["size"] for s in p["says"]) and not _own_size(" ".join(note["lines"]), duct)):
            continue                                                # RUN THE 12X8 DUCT UP TO THE ROOF, item 2 of the general notes; INSULATE ALL DUCTS OVER 12X8 UP TO THE ROOF
        base["tag"] = _tag_text(tag, lines) if tag else None
        why = None
        if p.get("unsized"):
            why = "its note gives a direction and no size that could be read"
        elif p["odd"]:
            why = "its note says more than a size and a direction"
        elif p["clash"]:
            why = "its note gives two sizes for one direction"
        elif note["cut"]:
            why = "a line of its note could not be read"
        got, whys, seen, near = [], [], set(), None
        ends = [end for s in starts for end in _follow(pg, s)]
        ends = [e for e in ends if e["arrow"]] or ends
        ring_note = any(s["kind"] == "round" for s in p["says"])
        for end in ends:
            shape, w = _shape_at(pg, end, duct, ring_note, tag)
            if not shape and duct and end["arrow"]:
                near = near or _beside(pg, end["tip"])
            if shape and (round(shape["x"]), round(shape["y"])) not in seen:
                seen.add((round(shape["x"]), round(shape["y"])))
                got.append(shape)
            elif not shape:
                whys.append((not end["arrow"], w))
        if p.get("count", 1) > max(len(got), 1):            # 2-12X8: two ducts, and its arrow ends at one
            of = next((s for s in p["says"] if s["size"]), None)
            if of:
                base["also"] = [*base.get("also", []), *[{"size": of["size"], "kind": of["kind"], "text": " ".join(note["lines"])}] * (p["count"] - max(len(got), 1))]
        if why or not got:
            whys = [w for bare, w in sorted(whys)]
            lost.append(dict(base, near=near, **({"ends": [[round(g["x"], 2), round(g["y"], 2)] for g in got]} if got else {}), at=[round((b[0] + b[2]) / 2, 2), round((b[1] + b[3]) / 2, 2)], why=why or (whys[0] if whys else NO_LEADER)))
            continue
        for g in got:
            marks.append(dict(base, at=[round(g["x"], 2), round(g["y"], 2)], shape=g["shape"], w=g.get("w"), h=g.get("h"), d=g.get("d"),
                              turn=round(math.degrees(math.atan2(g["u"][1], g["u"][0])), 1) if g.get("u") else 0.0, together=len(got), alike=_alike(pg, g) if g.get("plain") else []))
    if duct:
        lost += _unread_tags(pg, tags, lines, marks, lost)
    marks, lost = _under_one_leader(marks, lost)
    marks = _shared_out(marks)
    rings = [[round(c["x"], 2), round(c["y"], 2), round(c["r"], 2)] for c in pg.rings if RING_PT[0] <= c["r"] <= RING_PT[1]]
    return {"marks": _once(marks), "lost": _once(lost), "boxes": [{"at": [round(q["x"], 2), round(q["y"], 2)], "w": round(q["w"], 2), "h": round(q["h"], 2), "turn": round(math.degrees(math.atan2(q["u"][1], q["u"][0])), 1)}
                                                                  for q in pg.rects if q["cross"]] if duct else [],
            "rings": rings, **({"joined": _joined(pg, rings)} if duct else {})}


NO_LEADER = "no leader could be followed from its note"


def _two_sizes(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Whether two notes give two sizes for one way: they are two pipes."""
    return any(s["way"] == t["way"] and s["floors"] == t["floors"] and s.get("size") and t.get("size") and tuple(s["size"]) != tuple(t["size"]) for s in a["says"] for t in b["says"])


def _under_one_leader(marks: List[Dict[str, Any]], lost: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """A second riser lettered right over or under a note, begun at the same edge and without a leader of its own, shares the note's arrows."""
    out, left = list(marks), []
    for x in lost:
        a = x["note_box"]
        h = min(a[2] - a[0], a[3] - a[1]) / max(len(x["lines"]), 1)
        level = a[2] - a[0] >= a[3] - a[1]
        i, j = (0, 1) if level else (1, 0)               # along the line, and across it

        def beside(m) -> bool:
            b = m["note_box"]
            return -0.3 * h <= max(b[j] - a[j + 2], a[j] - b[j + 2]) <= 1.2 * h and (abs(a[i] - b[i]) <= 1.2 * h or abs(a[i + 2] - b[i + 2]) <= 1.2 * h)
        near = [m for m in marks if beside(m) and _two_sizes(m, x)] if x["why"] == NO_LEADER and not x.get("near") else []
        if near and len({(tuple(m["note_box"]), tuple(m["lines"])) for m in near}) == 1:
            out += [dict({k: v for k, v in x.items() if k not in ("why", "near", "ends")}, **{k: m.get(k) for k in ("at", "shape", "w", "h", "d", "turn", "together", "alike")}) for m in near]
        else:
            left.append(x)
    return out, left


def _shared_out(marks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The lines of one note that give two sizes for one way and whose arrows end at the same outlines: 6" STANDPIPE RISER UP & DN over 2" DRAIN RISER UP & DN, with
    two arrows. As many lines as outlines: the larger size is the larger outline, when they are drawn clearly unlike, and that is said (`which`); drawn alike, each
    keeps its place and no size. Fewer outlines than lines: the first line has them, and the others are pipes the note names too."""
    by: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    for m in marks:
        by[(tuple(m["note_box"]), tuple(m["lines"]))].append(m)
    spots = lambda ms: frozenset((round(m["at"][0]), round(m["at"][1])) for m in ms)
    big = lambda s: max(s["size"])
    drawn = lambda m: max(v for v in (m.get("w"), m.get("h"), m.get("d"), 0.0) if v is not None)
    groups: List[List[List[Dict[str, Any]]]] = []
    for ms in by.values():
        g = next((g for g in groups if spots(g[0]) == spots(ms) and all(_two_sizes(x[0], ms[0]) for x in g)), None)
        if g is None:
            groups.append([ms])
        else:
            g.append(ms)
    out: List[Dict[str, Any]] = []
    for g in groups:
        n, places = len(g), sorted(g[0], key=drawn, reverse=True)
        if n == 1:
            out += g[0]
            continue
        if len(places) < n:
            named = [{"size": s["size"], "kind": s["kind"], "text": " ".join(ms[0]["lines"])} for ms in g[1:] for s in [next(s for s in ms[0]["says"] if s.get("size"))]]
            out += [dict(m, also=list(m.get("also") or []) + named) for m in g[0]]
            continue
        g = sorted(g, key=lambda ms: max(big(s) for s in ms[0]["says"] if s.get("size")), reverse=True)
        said = " and ".join(f"\"{' '.join(ms[0]['lines'])}\"" for ms in g)
        far = lambda vs: all(a > 1.15 * b for a, b in zip(vs, vs[1:]))
        order = [[min(big(s) for s in ms[0]["says"] if s.get("size")), max(big(s) for s in ms[0]["says"] if s.get("size"))] for ms in g]
        if len(places) == n and far([drawn(m) for m in places]) and all(a[0] > b[1] for a, b in zip(order, order[1:])):
            for ms, p in zip(g, places):
                out.append(dict(next(m for m in ms if m["at"] == p["at"]), which=f"its note names {n} of them, {said}, with {n} arrows: which is which is taken from the plan, which draws the larger one larger"))
            continue
        for p in places:
            says = [dict(s, size=None, kind=None) for k, s in enumerate(s for ms in g for s in ms[0]["says"])]
            says = [s for k, s in enumerate(says) if s not in says[:k]]
            out.append(dict(p, lines=[t for ms in g for t in ms[0]["lines"]], says=says, service=g[0][0]["service"] if len({ms[0]["service"] for ms in g}) == 1 else None,
                            which=f"its note names {n} of them, {said}, and its arrows end at {len(places)} that are drawn alike: which size this one has, the plan does not show"))
    return out


def _joined(pg: _Page, rings: Sequence[Sequence[float]]) -> List[List[int]]:
    """The pairs of rings of one size that a straight line runs between, rim to rim: a duct that steps aside, drawn at both its ends."""
    if len(rings) < 2:
        return []
    grid = defaultdict(list)
    for i, (x, y, _r) in enumerate(rings):
        grid[(int(x // 16), int(y // 16))].append(i)

    def at(p):
        near = [i for a in (-1, 0, 1) for b in (-1, 0, 1) for i in grid.get((int(p[0] // 16) + a, int(p[1] // 16) + b), ())]
        return [i for i in near if abs(math.dist(p, rings[i][:2]) - rings[i][2]) <= 0.25 * rings[i][2] + 0.3]
    out = set()
    for a, b in pg.segs:
        if math.dist(a, b) < 4.0:
            continue
        for i in at(a):
            for j in at(b):
                r = rings[i][2]
                if i != j and abs(r - rings[j][2]) <= 0.04 * r + 0.05 and abs(math.dist(rings[i][:2], rings[j][:2]) - 2 * r - math.dist(a, b)) <= 0.5 * r + 0.6:
                    out.add((min(i, j), max(i, j)))
    return [list(p) for p in sorted(out)]


def _unread_tags(pg, tags, lines, marks, lost) -> List[Dict[str, Any]]:
    """The tags whose arrow ends at a duct's crossed outline while no note beside them could be read: named, so that none goes missing in silence."""
    out = []
    for c in tags:
        if any(_off([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])], (c["x"], c["y"])) <= 2.5 * c["r"] for b in (m["note_box"] for m in lost)):
            continue
        for s in _on_ring(pg, c):
            g = next((g for e in _follow(pg, s) if e["arrow"] for g in [_shape_at(pg, e, True)[0]] if g), None)
            if g and not any(math.dist((g["x"], g["y"]), m["at"]) <= 3.0 for m in marks):
                name = _tag_text(c, lines)
                out.append({"lines": [f"duct {name}" if name else "duct with a tag"], "note_box": [round(v, 1) for v in (c["x"] - c["r"], c["y"] - c["r"], c["x"] + c["r"], c["y"] + c["r"])],
                            "says": [{"floors": None, "way": DOWN, "size": None, "kind": SMUDGED}], "service": None, "chute": False, "more": "", "tag": name, "near": None, "at": [round(g["x"], 2), round(g["y"], 2)],
                            "why": "no size with UP or DN could be read beside its tag: read there whether it goes through this slab"})
                break
    return out


def _once(rows):
    out, seen = [], set()
    for r in rows:
        k = (round(r["at"][0]), round(r["at"][1]), tuple(r["lines"]))
        if k not in seen:
            seen.add(k)
            out.append(r)
    return out


def _tag_text(c, lines) -> Optional[str]:
    ins = [q for q in lines for b in [_back(q["box"], q["way"])] if math.dist(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), (c["x"], c["y"])) <= c["r"] and b[2] - b[0] <= 2.6 * c["r"]]
    if any(q.get("strokes") for q in ins):           # a tag is lettered one way: a word of the background under it is no part of its name
        ins = [q for q in ins if q.get("strokes")]
    ins.sort(key=lambda q: _back(q["box"], q["way"])[1])
    name = " ".join(q["text"] for q in ins)
    return name if sum(ch.isalnum() for ch in name) >= 2 else None          # a T in a ring is a thermostat


__all__ = ["read", "parse", "named_too", "tokens", "norm", "UP", "DOWN", "OPEN", "SMUDGED"]
