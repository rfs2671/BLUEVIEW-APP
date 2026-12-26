"""THE LEDGER OF PRINTED WIDTHS: every width a plan prints at a door, however it is spelled, and what became of it.

    marks(words, metric)                          the widths a sheet prints: 30", 2'-6", 72", (2)36", PR 3'-0", 762 mm ...
    ledger(found, words, drawings, ppi, ...)      for each drawn opening: the width that is its own, and the ones near it that
                                                  are not taken, each with its reason

A width printed within reach of a door is that door's, or another door's, or it is kept with the reason it was not used. It is
never dropped, and no more is one that is written as a length is and that no spelling here reads ("unread"). A width printed with a
door's tag, as one label, is that door's, wherever the tag stands. Two things are no door's width and stay out: a length whose own
dimension line is PROVEN to be drawn, to that length, somewhere else than across a doorway (a tick, an arrow or an extension line at
both of its ends, and never the ink of the door itself), and a figure whose words say it is a height, a depth or a diameter. Pure: no
database, no network."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_schedule_any as psa

#: what can be a door's or a pair's width, and what one leaf can be (inches)
WIDTH_IN = (12.0, 144.0)
#: the height in a W x H of a door; two other figures are a room's size
DOOR_HIGH_IN = (72.0, 120.0)
ONE_LEAF_IN = 62.0
#: over this a length printed near a single leaf is not taken for the leaf's: no swing door is that wide
WIDEST_LEAF_IN = 48.0
#: a width that is drawn so is a door's within this many leaf lengths of it (lib.plan_door_leaves); one that is not, within one
REACH, REACH_OFF = 1.6, 1.0
#: a figure with no inch mark says nothing farther than this many leaf lengths from the door; one that is written as only a length is
#: (2-6) is a width that is not proven from there to REACH_OFF: used where the leaf measures it, and else named
REACH_BARE = 0.8
#: a pair's own doorway, between its two leaves however far they stand open, is this near to it (leaf lengths)
IN_THE_DOORWAY = 0.5
#: a tag and the width over, under or beside it are one label when no more than this many letter heights are between them
LABEL_GAP = 2.0
#: and one farther from the mark, as far as this, may still be that door's: it is named there, not used
NAMED_GAP = 3.5
#: where neither a leaf nor a doorway was read at a mark, its door is somewhere round it: so is what stands this near to it (inches)
UNREAD_IN = 48.0
#: a longer line than so many heights of its letters is a note, not a door's label.
LABEL_LONG = 12.0
#: a figure with no inch mark that no leaf is drawn at is named only where it can be a door's width: even inches, and
LEAF_IN = (20.0, 48.0)
#: the dimension of a doorway ends this near the doorway's own two ends (inches): a frame stands between; and the opening left in
#: the wall for a frame, or the way that is clear, differs from its leaf by this much at most
JAMB_IN, ROUGH_IN = 4.5, 7.0
#: a door width printed in millimetres with no unit
BARE_MM = (500, 2500)
#: an unclaimed door tag this near a printed width (inches) may be the width's own door
TAG_IN = 60.0

Word = Tuple[str, float, float, float, float, str]


#: small raised digits after a digit are the inches: 2\u2076 is 2'-6"
_RAISED = re.compile(r"(?<=\d)[\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+")


def flat(text: Any) -> str:
    text = _RAISED.sub(lambda m: "-" + unicodedata.normalize("NFKC", m.group(0)), str(text or ""))
    s = psa.typed(text).replace("''", '"').replace("\u201d", '"').replace("\u201c", '"').replace("\u2033", '"')
    return re.sub(r"\s+", " ", s.replace("\u2019", "'").replace("\u2032", "'")).strip().upper()


#: a digit that is drawn no higher than so much of the digit before it is a raised one, or a part of a fraction
SMALL = 0.8


def spelled_raised(words: Sequence[Word], page: Any, near: Sequence[Tuple[float, float]], reach: float) -> List[Word]:
    """The words, with a number that stands no farther than `reach` from one of the places of `near` written as it is drawn: a 3 with a
    small raised 0 is 3'-0" and no 30, and 2'-8 with a small 1 over a small 2 behind it is 2'-8 1/2, and no 2'-81 and no 2'-8. The letters'
    own boxes say so; a page that has none keeps its words."""
    out: List[Optional[Word]] = list(words)
    if not hasattr(page, "letters"):
        return list(words)

    def is_near(w: Word) -> bool:
        x, y = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
        return any(abs(x - p[0]) <= reach and abs(y - p[1]) <= reach for p in near)
    digits = [(n, str(w[0]).strip(), _along(w)) for n, w in enumerate(out) if re.search(r"\d", str(w[0])) and w[5] in ("ltr", "btt", "ttb") and is_near(w)]
    parts = [(n, at) for n, t, at in digits if re.fullmatch(r"\d{1,2}", t)]
    held: Dict[Tuple[int, int], List[Any]] = {}
    for n, t, (s, e, across, h) in digits:
        w = words[n]
        plain = re.fullmatch(r"[1-9]\d{1,2}(?:[xX\u00d7][1-9]\d{1,2})?", t)
        if out[n] is None or not (plain or re.search(r"\d\d+/\d", t) or any(m != n and words[m][5] == w[5] and h2 <= SMALL * h and s < e2 and s2 <= e + h and abs(across2 - across) <= h
                                                                          for m, (s2, e2, across2, h2) in parts)):
            continue
        if not held:
            held[(0, -1)] = []
            for c in page.letters():
                held.setdefault((int((c[1] + c[3]) / 2 // 24), int((c[2] + c[4]) / 2 // 24)), []).append(c)
        # (letter, where it stands along the line, its foot, its height, its end, it stands in the word's own box)
        row = []
        for c in {c for i in range(int((w[1] - 2 * h) // 24), int((w[3] + 2 * h) // 24) + 1) for j in range(int((w[2] - 2 * h) // 24), int((w[4] + 2 * h) // 24) + 1) for c in held.get((i, j), ())}:
            x, y = (c[1] + c[3]) / 2, (c[2] + c[4]) / 2
            a, foot, tall, z = (c[1], -c[4], c[4] - c[2], c[3]) if w[5] == "ltr" else (-c[4], -c[3], c[3] - c[1], -c[2]) if w[5] == "btt" else (c[2], c[1], c[3] - c[1], c[4])
            at = -y if w[5] == "ltr" else -x if w[5] == "btt" else x
            if s - 0.5 <= (a + z) / 2 <= e + 1.5 * h and abs(at - (-across if w[5] != "ttb" else across)) <= h:
                row.append((c[0], a, foot, tall, z, w[1] - 0.5 <= x <= w[3] + 0.5 and w[2] - 0.5 <= y <= w[4] + 0.5))
        row.sort(key=lambda c: c[1])
        whole = _with_fractions(t, row)
        if whole:
            said, a, z = whole
            for m, (s2, e2, across2, h2) in parts:
                if m != n and words[m][5] == w[5] and h2 <= SMALL * h and a - 0.5 <= (s2 + e2) / 2 <= z + 0.5 and abs(across2 - across) <= h:
                    out[m] = None                   # a part of the fraction
            z = max(z, e)
            out[n] = (said, w[1], w[2], z, w[4], w[5]) if w[5] == "ltr" else (said, w[1], -z, w[3], w[4], w[5]) if w[5] == "btt" else (said, w[1], w[2], w[3], z, w[5])
            continue
        row = [c for c in row if c[5]]
        if not plain or "".join(c[0] for c in row) != t:
            continue
        said = t[0]
        for a_, b_ in zip(row, row[1:]):
            said += ("-" if a_[0].isdigit() and b_[0].isdigit() and b_[3] < 0.85 * a_[3] and b_[2] > a_[2] + 0.15 * a_[3] else "") + b_[0]
        out[n] = (said, *w[1:])
    return [w for w in out if w is not None]


def _with_fractions(t: str, row: Sequence[Tuple[str, float, float, float, float, bool]]) -> Optional[Tuple[str, float, float]]:
    """(the word with the small digits behind its own written as the fraction they are, from, to) of the last of them; None where there are none.
    `row`: (letter, start, foot, height, end, in the word's box) of the letters there, along the line."""
    full = [c for c in row if c[0].isdigit() and c[5]]
    if not full:
        return None
    tall = max(c[3] for c in full)
    foot = min(c[2] for c in full if c[3] > SMALL * tall)
    small = [c for c in row if c[0].isdigit() and c[3] <= SMALL * tall]
    said, k, last, at = "", 0, None, None
    big = [c for c in row if c not in small and c[5]]
    while small:
        low = [c for c in small if c[2] < foot + 0.3 * tall]
        high = [c for c in small if c not in low and low and c[1] < low[0][4] + 0.7 * tall]
        den = [c for i, c in enumerate(low) if i == 0 or c[1] - low[i - 1][4] <= 0.5 * tall][:2]
        if not high or not den or high[0][1] > den[-1][4] + 0.5 * tall:
            return None
        num = high[:2] if len(high) > 1 and high[1][1] - high[0][4] <= 0.4 * tall else high[:1]
        a, z = min(num[0][1], den[0][1]), max(num[-1][4], den[-1][4])
        before = [c for c in big if (c[1] + c[4]) / 2 < a and c[0] not in "/\u2044"]
        if last is not None and len(before) == k or not before or a - before[-1][4] > 1.2 * tall:
            break                                   # it stands behind another word
        said += "".join(c[0] for c in before[k:]) + f" {''.join(c[0] for c in num)}/{''.join(c[0] for c in den)}"
        k, last, at = len(before), z, a if at is None else at
        small = [c for c in small if c not in num and c not in den]
    if last is None:
        return None
    said += "".join(c[0] for c in [c for c in big if c[0] not in "/\u2044"][k:])
    left = list(re.sub(r"[\s/\u2044]", "", said))
    for c in re.sub(r"[\s/\u2044]", "", t):
        if c not in left:
            return None                             # the letters are not the word's
        left.remove(c)
    return said, at, last


# ── the words of a sheet as lines of print, whichever way they run ─────────

def _along(w: Word) -> Tuple[float, float, float, float]:
    """(start, end, middle across, letter height) of a word in the direction it is read."""
    if w[5] == "btt":
        return -w[4], -w[2], (w[1] + w[3]) / 2, w[3] - w[1]
    if w[5] == "ttb":
        return w[2], w[4], (w[1] + w[3]) / 2, w[3] - w[1]
    return w[1], w[3], (w[2] + w[4]) / 2, w[4] - w[2]


def _lines(words: Sequence[Word], gap: float = 1.2) -> List[List[Word]]:
    by_dir: Dict[Any, List[Tuple[Tuple[float, float, float, float], Word]]] = defaultdict(list)
    for w in words:
        if str(w[0]).strip():
            by_dir[w[5]].append((_along(w), w))
    out: List[List[Word]] = []
    for got in by_dir.values():
        got.sort(key=lambda t: (t[0][2], t[0][0]))
        rows: List[List[Tuple[Tuple[float, float, float, float], Word]]] = []
        for t in got:
            for r in reversed(rows[-6:]):
                if abs(r[0][0][2] - t[0][2]) <= 0.45 * max(t[0][3], 1e-6):
                    r.append(t)
                    break
            else:
                rows.append([t])
        for r in rows:
            r.sort(key=lambda t: t[0][0])
            cur = [r[0]]
            for t in r[1:]:
                if t[0][0] - cur[-1][0][1] <= gap * max(t[0][3], 1e-6):
                    cur.append(t)
                else:
                    out.append([x[1] for x in cur])
                    cur = [t]
            out.append([x[1] for x in cur])
    return out


def line_boxes(words: Sequence[Word]) -> List[Tuple[str, Tuple[float, float, float, float], List[Word]]]:
    """[(direction, (from, to, across, letter height), words)] of the lines of print."""
    return [(ws[0][5], (_along(ws[0])[0], _along(ws[-1])[1], *_along(ws[0])[2:]), ws) for ws in _lines(words)]


# ── the spellings ──────────────────────────────────────────────────────────

_FRACTION = r"(?:[\s-]+\d{1,2}/\d{1,2})?"
#: feet alone (3') only where no other figure hangs on them: 1'-77 is a text that is not read, not one foot
_FEET = rf"\d{{1,2}}\s*(?:'|-?\s*(?:FT|FEET|FOOT)(?![A-Z])\.?)(?:\s*-?\s*(?:1[01]|\d|0\d(?={_FRACTION}\s*(?:\"|IN)))(?!\d){_FRACTION}\s*(?:\"|IN(?:CH(?:ES)?)?\b\.?|(?![\d/]))|(?!\s*-\s*\d|\d))"
_INCH = rf"\d{{1,3}}{_FRACTION}\s*(?:\"|-?\s*(?:IN\.|INCHES\b|INCH\b|IN(?![A-Z0-9])))"
#: 2.5', 32.5", 32.125", 2.5 FT
_DECIMAL = r"\d{1,3}\.\d{1,4}\s*(?:['\"]|-?(?:FT|FEET|FOOT|INCHES|INCH|IN)(?![A-Z0-9])\.?)(?!\s*-?\s*\d)"
#: 2-6": the feet have no sign
_NO_FOOT = rf"[1-9]-(?:1[01]|\d){_FRACTION}\s*\""
#: 765 x 2100 MM: the unit is said once, for both
_METRIC = r"\d{3,4}(?:\s*MM\b|(?=\s*(?:\(?W\)?)?\s*[X\u00d7]\s*\d{3,4}\s*(?:\(?H\)?)?\s*MM\b))"
_LONG = rf"(?:{_DECIMAL}|{_FEET}|{_NO_FOOT}|{_INCH}|{_METRIC})"
#: which side of a W x H a figure is: 2'-6" (W) x 6'-8" (H)
_SIDE = r"(?:\s*\(?(?:W|WD|WIDE|H|HT|HIGH)\)?(?![A-Z0-9])\.?)?"
_DASH = r"[1-9]-(?:1[01]|\d)"
#: a leaf's thickness between its width and its height: 2'-6" x 1 3/4" x 6'-8"
_THICK = r"(?:[1-3][\s-]*)?\d{1,2}/\d{1,2}\s*\"?\s*[X\u00d7]\s*"
_TWO = r"(?:\(\s*2\s*\)\s*-?\s*|2\s*[@X\u00d7]\s*(?=\d)|2\s*/\s*(?=\d{1,2}\s*')|2-(?=\d{1,2}\s*'|(?:1[2-9]|[2-9]\d)\s*\"|\d{4}\b))"
_PAIR = r"(?:\(?\b(?:PAIR|PR)\b\.?\)?\s*(?:OF\s+|-(?=\d))?)"
#: (and no figure is a part of a longer one: 2'-81" is no 81")
_MARK = re.compile(rf"(?<![\d'\"/.])(?<!'-)(?<!' -)(?<!'- )(?:(?P<two>{_TWO})|(?P<pair>{_PAIR}))?(?P<a>{_LONG})(?:{_SIDE}\s*[X\u00d7]\s*(?:{_THICK})?(?P<b>{_LONG}){_SIDE})?"
                   # DOUBLE ACTING is how one leaf swings, and no pair
                   rf"(?:\s*(?P<after>\(?\b(?:PAIR|PR|(?:DBL|DOUBLE)(?!\.?[\s-]*(?:ACT|SWING|HUNG|GLAZ|RABB)))\b\.?\)?|\bEA\b\.?|\bEACH\b))?")
#: the same with no unit: 30, 2-6, 30x96, 2-6 x 8-0, 3068, 762, 765x2100, 765W x 2100H
_BARE = re.compile(rf"^(?P<two>{_TWO})?(?:(?P<a>(?:\d{{2}}|{_DASH}){_FRACTION})(?:\s*\(?W\)?)?(?:\s*[X\u00d7]\s*(?P<b>\d{{2}}|{_DASH})(?:\s*\(?H\)?)?)?|(?P<code>[1-9](?:1[01]|\d)[6-9](?:1[01]|\d))"
                   r"|(?P<mm>\d{3,4})(?:\s*\(?W\)?)?(?:\s*[X\u00d7]\s*(?P<high>\d{3,4})(?:\s*\(?H\)?)?)?)$")
#: the heights doors are made in, as the second half of a code: 3068 is 3'-0" x 6'-8" and nothing else
_CODE_HIGH = {66, 68, 70, 76, 80, 90, 610}
#: 2/6 and 2/6 x 6/8 are 2'-6"; 3/4 and 1/2 are fractions. 2-8/6-8 is a width and a height
_SLASH, _BOTH = re.compile(r"(?<![\d/-])([1-9])/(1[01]|\d)(?![\d/'\"-])"), re.compile(rf"^({_DASH})/({_DASH})$")
#: a door's mark before its width: D-3/30"
_MARK_SLASH = re.compile(r"(?<![A-Z0-9])([A-Z]{1,3}-?\d{1,3}[A-Z]?)/(?=\s*(?:\d{1,3}\s*['\"]|\d{4}(?!\d)|\d-\d{1,2}(?!\d)|\d\d\s*[X\u00d7]))")
#: a width with no unit wherever it stands in a word: (2668), 2-6, 2668-HM, (30x80). What touches it is read as the words beside it are.
#: Two digits alone are a length only where no letter touches them
_TOUCHED = re.compile(rf"(?<![\d.'\"])(?<!\d[-/])(?:(?P<two>{_TWO})|(?P<pair>{_PAIR}))?(?:(?P<a>{_DASH}|\d\d)\s*[X\u00d7]\s*(?P<b>{_DASH}|\d\d)|(?P<code>[1-9](?:1[01]|\d)[6-9](?:1[01]|\d))"
                      rf"|(?P<dash>{_DASH}{_FRACTION})|(?P<in>(?<![A-Z#-])\d\d(?![A-Z-])))(?![\d'\"/]|\.\d|-\d)")
#: what is written as a length is, or as two with an X between them, and is read as none: 1'-77", 2.6 x 6.8
_UNREAD = re.compile(r"(?<![\w.'\"/])\d[\d.\s'\"/-]*(?:['\"]|(?:FT|FEET|FOOT|IN|INCH|INCHES)(?![A-Z]))[\d/]*|(?<![\w.'\"/])\d+\.\d+\s*[X\u00d7]\s*\d+(?:\.\d+)?")
#: a sign right before a figure that makes it a level below zero: -2'-6". After a word, or a mark, it only parts the two: D-3 - 30"
_BELOW = re.compile(r"(?:^|[\s(\[])[-\u2013\u2014]+$|^[\s(\[]*[-\u2013\u2014]+\s*$")
_SAID_AFTER = re.compile(r"\(?(?<![A-Z])(?:PAIR|PR|(?:DBL|DOUBLE)(?!\.?[\s-]*(?:ACT|SWING|HUNG|GLAZ|RABB)))(?![A-Z])|(?<![A-Z])(?P<each>EA|EACH)(?![A-Z])")
#: words that say which other measure a figure is, a height, a depth, a diameter or a spacing, before it and after it
_NOT_BEFORE = re.compile(r"(?:\b(?:CLG|CEILING|HT|HGT|HEIGHT|AFF|EL|RAD|RADIUS|DIA|DIAM|DIAMETER|DEPTH|SILL|HEAD)\b[.:=]?\s*|[+\u00d8]\s*|\bR\s*=?\s*)$")
#: "= 30\"" and "@ 30\"" say a width only after a word for one, or after a door's mark: never a bar's spacing, #4 @ 12"
_SIGN_BEFORE = re.compile(r"(\S*?)\s*([=@])\s*$")
_WIDTH_WORD = re.compile(r"\(?(?:W|WD|WIDTH|WIDE|DOORS?|DR|[A-Z]{1,3}-?\d{1,3}[A-Z]?)[).:]?")
#: one letter after a figure is its side (8'-0" H, 24" D.) only where it is no initial of a door's own words (H.M., R.H., D.A.) and
#: no door's mark (D-3)
_ALONE = r"\.?(?=$|[\s,;)])(?!\s*[&/.-]?\s*(?:[A-Z]\b|\d))"
_NOT_AFTER = re.compile(rf"^\s*(?:A\.?F\.?F\b|HIGH\b|H{_ALONE}|HT\b|HGT\b|TALL\b|CLG\b|CEILING\b|DIA(?:M|METER)?\b|\u00d8|RAD(?:IUS)?\b|R{_ALONE}|DEEP\b|DP\b|D{_ALONE}|O\.?C\b|LONG\b(?!\s*LEAF)|THICK\b|SILL\b)")
_MEASURE = re.compile(r"(?<![A-Z0-9])(?:CLG|CEILING|HT|HGT|HEIGHT|A\.?F\.?F|EL|RAD|RADIUS|DIA|DIAM|DIAMETER|DEPTH|SILL|HEAD|HIGH|H|TALL|R|DEEP|DP|D|O\.?C|LONG|THICK)(?![A-Z0-9])\.?|[+\u00d8]")
#: words that say the figure is the hole in the wall or the frame, and not the door, before it and after it
_OPENING = r"(?:(?:ROUGH|MASONRY|MAS\.?|STUD|WALL)\s*(?:OPENINGS?|OPE?NG\.?|OPG\.?)|(?:ROUGH|MASONRY)\b)"
_HOLE = rf"(?:[RMC]\.\s?O\b\.?|[RMC]O\b|O\.\s?D\b\.?|{_OPENING}|(?:H\.?M\.?\s*|STEEL\s*|STL\.?\s*|METAL\s*|MTL\.?\s*|WD\.?\s*|WOOD\s*)?FRAMES?\b(?!\s*(?:AND|&)))"
_HOLE_BEFORE, _HOLE_AFTER = re.compile(rf"(?<![A-Z0-9.&]){_HOLE}(?:\s*(?:WIDTH|SIZE))?\s*[:=]?\s*$"), re.compile(rf"^\s*\(?{_HOLE}\)?")
#: what else on a plan has a width of its own. A word of a door after it makes it a door's again: 30" SHOWER DOOR
_THING = (r"(?:RANGE|STOVE|OVEN|COOK-?TOP|HOOD|D/?W|DISH-?WASHER|REF|REFR|REFRIG|REFRIGERATOR|FRIDGE|FREEZER|MICROWAVE|SINK|LAV|LAVATORY|VANITY|TUB|BATH-?TUB|SHOWER|SHWR|W/D|WASHER|DRYER|CAB|CABS|CABINETS?"
          r"|COUNTER|COUNTER-?TOP|SHELF|SHELVES|SHELVING|WINDOWS?|WIN|WDW|DUCTS?|BEAMS?|COLUMN|SOFFIT|ACCESS\s+PANEL|A\.P|ELEC\.?\s+PANEL|(?:GRAB|TOWEL)\s+BAR|TV|DRAIN|PIPE|RADIATOR|HEATER|PTAC|GUARD"
          r"|PAN|MIRROR|BENCH|DESK|TABLE|PLANTER|HATCH|CORRIDOR|TURNING|ADJUST(?:ABLE)?)(?![A-Z0-9/])\.?(?!\s*(?:DOORS?|DR)\b)")
_THING_BEFORE = re.compile(rf"(?<![A-Z0-9/.]){_THING}\s*[:=,-]?\s*$")
_THING_AFTER = re.compile(rf"^\s*(?:(?!(?:DOORS?|DR|LEAF|WIDE|CLR|CLEAR|MIN|MAX|AT|TO|FROM|BY|NEAR|FOR|IN|OF|THE|W)\b)[A-Z][A-Z./-]*\s+){{0,2}}{_THING}")
#: words that may say a radius or a level, or a rating, a right hand or an electric door: such a figure is a width only at a leaf drawn so
_DOUBT_BEFORE = re.compile(r"(?:\b(?:EL|RAD|RADIUS)\b[.:]?\s*|\bR\s*=?\s*)$")
_DOUBT_AFTER = re.compile(rf"^\s*(?:RAD(?:IUS)?\b|R{_ALONE}|D{_ALONE})")
#: 1'-6" + 4'-6": two leaves of two widths, one figure for each
_UNEVEN = re.compile(rf"^\s*\+\s*({_LONG})")
_CLEAR_BEFORE = re.compile(r"(?:(?<!\d)(?<!\d\s)\b(?:MIN|MAX)|\b(?:CLR|CLEAR|CL))\b\.?(?:\s*(?:OPENING|OPNG|OPG)\b)?[.:]?\s*$")         # 45 MIN. is a rating
_CLEAR_AFTER = re.compile(r"^\s*(?:MIN|MAX|CLR|CLEAR)\b")


def _whose(before: str, after: str) -> Tuple[Any, str, str]:
    """("hole" or "thing" where the words beside a figure say it is not the door's own width, those words before it, and after it)."""
    for kind, b, a in (("hole", _HOLE_BEFORE, _HOLE_AFTER), ("thing", _THING_BEFORE, _THING_AFTER)):
        got = a.search(after)
        if got:
            return kind, "", got.group(0)
        got = b.search(before)
        if got:
            return kind, got.group(0), ""
    return None, "", ""


def value_of(text: str) -> Optional[float]:
    """The inches of one printed length: 30", 2'-6", 2 FT 6 IN, 2.5', 762 MM, 2-6, 30."""
    s = text.strip()
    m = re.fullmatch(r"(\d{3,4})(?:\s*MM)?", s)
    if m:
        return float(m.group(1)) / 25.4
    m = re.fullmatch(r"(.*\d)[\s-]+(\d{1,2})/(\d{1,2})(\D*)", s)
    if m:                                           # 2'-8 5/16": any part of an inch
        whole = value_of(m.group(1) + m.group(4))
        return whole + int(m.group(2)) / int(m.group(3)) if whole and int(m.group(3)) > int(m.group(2)) else None
    s = re.sub(r"\s*-?\s*(?:FT|FEET|FOOT)(?![A-Z])\.?", "'", s)
    m = re.fullmatch(r"(\d{1,3}\.\d{1,4})\s*(?:(')|\"|-?(?:INCHES|INCH|IN)\.?)", s)
    if m:
        return float(m.group(1)) * (12 if m.group(2) else 1)
    s = re.sub(rf"^([1-9])-(?=(?:1[01]|\d){_FRACTION}\s*\"$)", r"\1'-", s)
    m = re.fullmatch(rf"([1-9])-((?:1[01]|\d){_FRACTION})", s)
    if m:
        s = f"{m.group(1)}'-{m.group(2)}\""
    if re.fullmatch(rf"\d{{2}}{_FRACTION}", s):
        return float(psa.inches(re.sub(r"(?<=\d)-(?=\d+/\d+)", " ", s) + '"') or 0)
    s = re.sub(r"\s*-?\s*(?:INCHES|INCH|IN\.?)$", '"', s)
    return psa.inches(re.sub(r"(?<=\d)-(?=\d+/\d+)", " ", s))


def _box(ws: Sequence[Word]) -> List[float]:
    return [min(w[1] for w in ws), min(w[2] for w in ws), max(w[3] for w in ws), max(w[4] for w in ws)]


def _wide_first(a: float, b: Optional[float]) -> Optional[float]:
    """The width of a W x H, or of an H x W; None when neither can be a door's height (a room's size)."""
    if b is None or b <= 3:                         # 30" x 1 3/4": the second is how thick it is
        return a
    if DOOR_HIGH_IN[0] <= b <= DOOR_HIGH_IN[1]:
        return a
    return b if DOOR_HIGH_IN[0] <= a <= DOOR_HIGH_IN[1] else None


def _two_codes(a: Optional[str], b: Optional[str]) -> Optional[float]:
    """26 x 68: no door is 68" high, and 6'-8" is a height doors are made in: 2'-6" x 6'-8"."""
    return int(a[0]) * 12.0 + int(a[1]) if a and b and re.fullmatch(r"[1-9]\d", a) and re.fullmatch(r"[6-9]\d", b) and int(b) in _CODE_HIGH else None


def marks(words: Sequence[Word], metric: bool = False, doubts: bool = False, names: Any = frozenset()) -> List[Dict[str, Any]]:
    """[{"text" as printed, "v" inches, "said" ("each": one leaf of two, "pair": a pair, None), "box", "at", "h", "way", "bare",
    "form", "clear" (True: MIN 30"; "uneven": 1'-6" + 4'-6"; "hole": R.O. 2'-10"; "thing": 30" RANGE; "axis": 30" LONG HALL; "unread": what
    is written as a length is and has no reading, 2.6 x 6.8; only with `doubts`)}] of every width the sheet prints. "bare": it has no unit ("form": "code"
    3068, "dash" 3-0, "mm" 915, "in" 36), so it is only taken where it is drawn so. A figure with a door's height after it (3068,
    30x80, 765x2100) needs no unit. `doubts`: with the figures whose words may say a radius or a level ("doubt"). `names`: the
    marks of the doors, in plain letters."""
    from lib import plan_size_gate as gate
    out: List[Dict[str, Any]] = []
    for ws in _lines(words):
        texts = [_MARK_SLASH.sub(r"\1 ", flat(w[0])) for w in ws]
        line = " ".join(texts)
        if not re.search(r"\d", line):
            continue
        starts, n = [], 0
        for t in texts:
            starts.append(n)
            n += len(t) + 1

        def of(a: int, b: int) -> List[Word]:
            return [w for w, s, t in zip(ws, starts, texts) if s < b and s + len(t) > a] or list(ws)

        def add(text: str, v: Optional[float], said: Optional[str], own: Sequence[Word], bare: bool, clear: Any, form: Optional[str] = None, rest: Sequence[str] = (), at: int = 0) -> None:
            if v is None or form != "unread" and not WIDTH_IN[0] - 0.01 <= v <= WIDTH_IN[1]:
                return
            rest = list(rest) + (["a minus sign"] if _BELOW.search(line[:at]) else [])
            b = _box(own)
            out.append({"text": text, "v": v, "said": said, "box": b, "at": ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), "h": _along(own[0])[3],
                        "way": "up" if own[0][5] in ("btt", "ttb") else "level", "bare": bare, "clear": clear, "form": form, "word": own[0], "doubt": False, "all": _box(ws),
                        "rest": [t for t in rest if t.strip()]})      # what else stands on its line (lib.plan_size_gate)
        read: List[Tuple[int, int]] = []
        held: List[Tuple[int, int]] = []            # what was read with no unit
        told_to = 0                                 # as far as a figure of two parts has said the line: 1'-6" + 3'-0"
        for m in _MARK.finditer(line):
            if value_of(m.group("a")) is None:
                continue                            # it is named below, as it stands
            read.append(m.span())
            if m.start() < told_to:
                continue
            before, after = line[:m.start()], line[m.end():]
            sign = _SIGN_BEFORE.search(before)
            doubt = bool(_DOUBT_BEFORE.search(before) or _DOUBT_AFTER.search(after))
            whose, words_b, words_a = _whose(before, after)
            if sign and sign.group(2) == "@" and not _WIDTH_WORD.fullmatch(sign.group(1)):
                continue
            a, b = value_of(m.group("a")), value_of(m.group("b")) if m.group("b") else None
            v = _wide_first(a, b) if a else None
            if not whose and (_NOT_BEFORE.search(before) or _NOT_AFTER.search(after)) and not (doubt and doubts):
                # a height, a depth or a diameter by its words. Where the line says more than that (30" LONG HALL) it is named, and not used
                if v is None or not LEAF_IN[0] <= v <= LEAF_IN[1] or not gate.foreign([_MEASURE.sub(" ", t) for t in (before, after)], names, v, True):
                    continue
                whose, words_b, words_a = "axis", before, after
            told = m.group("after") or ""
            said = "each" if m.group("two") or told.startswith("EA") else "pair" if m.group("pair") or told else None
            clear = bool(_CLEAR_BEFORE.search(before) or _CLEAR_AFTER.search(after))
            text = m.group(0).strip()
            if whose:
                add((words_b + text + words_a).strip(), v, said, of(m.start("a"), m.end("a")), False, whose)
                continue
            uneven = _UNEVEN.match(after)
            if uneven and v and value_of(uneven.group(1)):
                twice, told_to = value_of(uneven.group(1)) == v, m.end() + uneven.end()      # 2'-6" + 2'-6": two leaves of one width
                add(text + uneven.group(0), v if twice else v + value_of(uneven.group(1)), "each" if twice else None, of(m.start("a"), m.end() + uneven.end()), False, not twice and "uneven")
                continue
            if clear:
                text = (re.search(r"\S+\s*$", before).group(0) if _CLEAR_BEFORE.search(before) else "") + text \
                    + (_CLEAR_AFTER.match(after).group(0) if _CLEAR_AFTER.search(after) else "")
            add(text, v, said, of(m.start("a"), m.end("a")), False, clear, rest=(before, after), at=m.start())
            if b and out and out[-1]["text"] == text:
                out[-1]["by"] = True
            if doubt and out and out[-1]["text"] == text:
                out[-1]["doubt"] = True
        spans = [(i, i + 1) for i in range(len(ws))] + [(i - 1, i + 2) for i in range(1, len(ws) - 1) if texts[i] in ("X", "\u00d7", "/")] \
            + [(i, i + 2) for i in range(len(ws) - 1) if re.fullmatch(rf"\d{{2}}|{_DASH}", texts[i]) and re.fullmatch(r"\d/\d{1,2}", texts[i + 1])]       # 30 1/2
        spans = [(a, b) for a, b in spans if not any(c <= a and b <= d and (a, b) != (c, d) for c, d in spans)]
        spans = [(a - 1, b) if a and re.fullmatch(rf"{_PAIR}|\(\s*2\s*\)", texts[a - 1]) and texts[a - 1] else (a, b) for a, b in spans]    # PR 3068; (2) 3068
        for a, b in spans:
            text, own = " ".join(texts[a:b]), list(ws[a:b])
            if any(s < starts[a] + len(text) and e > starts[a] for s, e in read):
                continue                            # read with its unit
            pair = re.match(rf"{_PAIR}(?=\S)", text)
            spelled = text[pair.end():] if pair else text
            spelled = _BOTH.sub(r"\1 X \2", re.sub(r"^(\d\d)\+\1$", r"(2)\1", spelled))
            over = re.fullmatch(r"(\d\d) ?/ ?(\d\d)", spelled)               # 30/80 is a width over a door's height
            spelled = f"{over.group(1)} X {over.group(2)}" if over and DOOR_HIGH_IN[0] <= int(over.group(2)) <= DOOR_HIGH_IN[1] else spelled
            slashed = any(b == "0" or int(b) not in (2, 4, 8, 16) or math.gcd(int(a), int(b)) > 1 for a, b in _SLASH.findall(spelled))
            m = _BARE.match(_SLASH.sub(r"\1-\2", spelled) if slashed else spelled)
            if not m:
                continue
            held.append((starts[a], starts[a] + len(text)))
            high = int(m.group("high") or 0)
            by = value_of(m.group("b")) if m.group("b") else None
            firm = bool(by and DOOR_HIGH_IN[0] <= max(by, value_of(m.group("a")) or 0) <= DOOR_HIGH_IN[1] or m.group("code") and int(re.sub(r"^.(1[01]|\d)", "", m.group("code"))) in _CODE_HIGH or DOOR_HIGH_IN[0] <= high / 25.4 <= DOOR_HIGH_IN[1])
            rest = " ".join(texts[:a] + texts[b:])
            if m.group("mm") and not (metric or firm) or high and not firm or not firm and re.search(r"[X\u00d7'\"/]|\bMM\b", rest):
                continue
            if m.group("code"):
                g = re.fullmatch(r"([1-9])(1[01]|\d)([6-9])(1[01]|\d)", m.group("code"))
                v = int(g.group(1)) * 12.0 + int(g.group(2)) if g else None
            elif m.group("mm"):
                v = int(m.group("mm")) / 25.4
            else:
                v = _wide_first(value_of(m.group("a")) or 0.0, by) or _two_codes(m.group("a"), m.group("b"))
            whose, words_b, words_a = _whose(" ".join(texts[:a]), " ".join(texts[b:]))
            text = f"{words_b} {text} {words_a}".strip() if whose else text
            add(text, v or None, "each" if m.group("two") else "pair" if pair else None, own, not firm, whose or False,
                "slash" if slashed else "code" if m.group("code") else "mm" if m.group("mm") else "dash" if "-" in (m.group("a") or "") else "in",
                rest=texts[:a] + texts[b:], at=starts[a])
            if firm and out and out[-1]["text"] == text:
                out[-1]["by"] = True                # a size, and no dimension
        for m in _TOUCHED.finditer(line):
            if any(s < m.end() and e > m.start() for s, e in read + held):
                continue
            held.append(m.span())
            by = value_of(m.group("b")) if m.group("b") else None
            first = value_of(m.group("a")) if m.group("a") else None
            if m.group("code"):
                g = re.fullmatch(r"([1-9])(1[01]|\d)([6-9])(1[01]|\d)", m.group("code"))
                v, form = int(g.group(1)) * 12.0 + int(g.group(2)) if int(g.group(3) + g.group(4)) in _CODE_HIGH else None, "code"
            elif by:
                v, form = _wide_first(first, by) or _two_codes(m.group("a"), m.group("b")), "dash" if "-" in m.group("a") else "in"
            else:
                v, form = value_of(m.group("dash") or m.group("in")), "dash" if m.group("dash") else "in"
            firm = bool(m.group("code") or by and DOOR_HIGH_IN[0] <= max(by, first) <= DOOR_HIGH_IN[1])
            before, after = line[:m.start()], line[m.end():]
            if not firm and re.search(r"[X\u00d7'\"/]|\bMM\b", f"{before} {after}"):
                continue
            whose, words_b, words_a = _whose(before, after)
            text, tail = m.group(0).strip(), _SAID_AFTER.search(after)
            text = f"{words_b} {text} {words_a}".strip() if whose else text
            add(text, v, "each" if m.group("two") or tail and tail.group("each") else "pair" if m.group("pair") or tail else None, of(m.start(), m.end()), not firm, whose or False, form,
                rest=(before, after), at=m.start())
            if firm and out and out[-1]["text"] == text:
                out[-1]["by"] = True
        for m in _UNREAD.finditer(line) if doubts else ():
            # it is written as a width is, and no reading of it is known: it is named as it stands. Nothing is as wide as 0"
            if re.search(r"[1-9]", m.group(0)) and not any(s < m.end() and e > m.start() for s, e in read + held) and not re.fullmatch(r"[\d\s-]*\d+/\d+\s*(?:\"|IN\w*)", m.group(0)):
                add(m.group(0).strip(), 0.0, None, of(m.start(), m.end()), False, "unread", "unread")
    # "R.O." on a line of its own is said of the nearest figure of the block of text it is typed in, whatever stands on the lines
    # between them. (Any other word there is weighed by lib.plan_size_gate)
    rows = line_boxes(words) if out else []
    said = [" ".join(flat(w[0]) for w in ws) for _way, _at, ws in rows]

    def says(ws: Sequence[Word]) -> Optional[List[str]]:
        t = [flat(w[0]) for w in ws]
        return gate.foreign(t, names, -1.0, False) if re.search(r"\d", " ".join(t)) else []
    for n, (way, at, ws) in enumerate(rows):
        if not re.fullmatch(_HOLE, said[n]) or said[n] == "CO":        # CO alone is a detector's label
            continue
        for n2, _words in gate.block_of(way, at, rows, says):
            here = [k for k in out if any(k["word"] is w for w in rows[n2][2])]
            if here:
                k = min(here, key=lambda k: max(_along(k["word"])[0] - at[1], at[0] - _along(k["word"])[1]))
                if not k["clear"] and not gate.foreign(k.get("rest") or [], names, k["v"], bool(k.get("by"))):
                    k["clear"], k["text"] = "hole", f"{said[n]} {k['text']}" if rows[n2][1][2] > at[2] else f"{k['text']} {said[n]}"
                if not DOOR_HIGH_IN[0] <= k["v"] <= DOOR_HIGH_IN[1]:
                    break                           # a height alone on its line: the width it goes with stands on the next one
    # "PR" or "(2)" on a line of its own over or under the width it belongs to
    for w in words:
        t = flat(w[0])
        kind = "each" if re.fullmatch(r"\(\s*2\s*\)", t) else "pair" if re.fullmatch(r"\(?(?:PAIR|PR)\.?\)?", t) else None
        if not kind:
            continue
        s, e, across, h = _along(w)
        near = []
        for k in out:
            if k["said"] or k["word"][5] != w[5]:
                continue
            s2, e2, across2, h2 = _along(k["word"])
            if 0.45 * h < abs(across - across2) <= 1.8 * max(h, h2) and s <= e2 and e >= s2:
                near.append((abs(across - across2), id(k), k))
        if near:
            k = min(near)[2]
            k["said"], k["text"] = kind, f"{t} {k['text']}"
    return out


# ── a length that measures something else ──────────────────────────────────

def _near_lines(got: Sequence[Dict[str, Any]], drawings: Any, ppi: float) -> Dict[int, List[Tuple[float, float, float, float]]]:
    """{mark: the straight lines drawn round it}, turned so that each mark is read level."""
    from lib import plan_door_leaves as dl
    cell = 40.0
    where: Dict[Tuple[int, int], set] = defaultdict(set)
    span = {}
    for i, k in enumerate(got):
        reach_a = reach_c = k["v"] * ppi + 4 * k["h"] + max(k["box"][2] - k["box"][0], k["box"][3] - k["box"][1]) / 2
        x, y = k["at"]
        rx, ry = (reach_c, reach_a) if k["way"] == "up" else (reach_a, reach_c)
        span[i] = (x - rx, y - ry, x + rx, y + ry)
        for cx in range(int((x - rx) // cell), int((x + rx) // cell) + 1):
            for cy in range(int((y - ry) // cell), int((y + ry) // cell) + 1):
                where[(cx, cy)].add(i)
    out: Dict[int, List[Tuple[float, float, float, float]]] = defaultdict(list)
    for a, b in dl._segments(drawings or []):
        n = max(1, int(math.dist(a, b) // cell) + 1)
        if n > 400:
            n = 400
        hit: set = set()
        for i in range(n + 1):
            hit |= where.get((int((a[0] + (b[0] - a[0]) * i / n) // cell), int((a[1] + (b[1] - a[1]) * i / n) // cell)), set())
        for i in hit:
            r = span[i]
            if max(a[0], b[0]) < r[0] or min(a[0], b[0]) > r[2] or max(a[1], b[1]) < r[1] or min(a[1], b[1]) > r[3]:
                continue
            out[i].append((a[1], a[0], b[1], b[0]) if got[i]["way"] == "up" else (a[0], a[1], b[0], b[1]))
    return out


def _by_the_text(k: Dict[str, Any], lines: Sequence[Tuple[float, float, float, float]]) -> List[Tuple[float, float, float, float]]:
    """Of the lines round a text, the ones that a length could be written on, whichever way they run."""
    (x, y), out = (k["at"][1], k["at"][0]) if k["way"] == "up" else k["at"], 3.0 * k["h"]
    return [t for t in lines if min(t[1], t[3]) <= y + out and max(t[1], t[3]) >= y - out or min(t[0], t[2]) <= x + out and max(t[0], t[2]) >= x - out]


def _off_the_doors(lines: Sequence[Tuple[float, float, float, float]], way: str, doors: Sequence[Dict[str, Any]], ppi: float
                   ) -> List[Tuple[float, float, float, float]]:
    """The lines without the doors' own ink: the edges of a leaf, which run beside the width that is printed at it, are no dimension
    line, whatever wall or frame crosses them, and the pieces of its swing are no tick."""
    from lib import plan_door_leaves as dl
    ends = [((y0, x0), (y1, x1)) if way == "up" else ((x0, y0), (x1, y1)) for x0, y0, x1, y1 in lines]
    gone: set = set()
    for a, b in (o.get("gap") or (dl._doorway(o) if len(o.get("leaves") or []) == 1 else o.get("hinges")) or ((math.inf, math.inf),) * 2 for o in doors):
        wide = 0.2 * math.dist(a, b) if a[0] < math.inf else 0.0        # a sill, or the head of the opening: a line from jamb to jamb
        gone |= {n for n, (p, q) in enumerate(ends) if wide and (max(math.dist(p, a), math.dist(q, b)) <= wide or max(math.dist(p, b), math.dist(q, a)) <= wide)}
    # a leaf nobody tagged may be no leaf at all, but the dimension line itself
    for lf in (lf for o in doors if o.get("tags") or o.get("width_in") is not None for lf in o.get("leaves") or []):
        gone |= {n for n, e in enumerate(ends) if all(dl._seg_dist(p, lf["a"], lf["b"]) <= dl.THICK_IN[1] * ppi for p in e)}
        for hinge in [lf["hinge"]] if lf.get("hinge") else [lf["a"], lf["b"]]:
            arc = []                                # pieces that stand square to their hinge, a leaf's length from it
            for n, (a, b) in enumerate(ends):
                r0, r1, long = math.dist(a, hinge), math.dist(b, hinge), math.dist(a, b)
                if long and abs(r0 - r1) <= 0.2 * long and abs(r0 - lf["len"]) <= 4 * ppi and long <= 0.5 * lf["len"]:
                    arc.append((r0, math.degrees(math.atan2(a[1] - hinge[1], a[0] - hinge[0])), n))
            mid = sorted(r for r, _t, _n in arc)[len(arc) // 2] if arc else 0.0
            arc = [x for x in arc if abs(x[0] - mid) <= 0.8]
            if len({round(t / 5) for _r, t, _n in arc}) >= 4:       # a swing is many of them, one after another; a tick is one
                gone |= {n for _r, _t, n in arc}
    return [line for n, line in enumerate(lines) if n not in gone]


def _ends(p: float, yy: float, lines: Sequence[Tuple[float, float, float, float]], h: float) -> bool:
    """A dimension line ends here: a tick, an arrow, or an extension line that crosses it. A line that only starts here (a wall's
    corner, a cabinet's) is none."""
    from lib import plan_door_leaves as dl
    for x0, y0, x1, y1 in lines:
        n = math.hypot(x1 - x0, y1 - y0)
        if n < 0.4 or dl._seg_dist((p, yy), (x0, y0), (x1, y1)) > 1.2:
            continue
        turn = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180
        turn = min(turn, 180 - turn)
        if 3 <= turn <= 78 or turn > 78 and min(y0, y1) < yy - 0.35 * h and max(y0, y1) > yy + 0.35 * h:
            return True
    return False


def measured(mark: Dict[str, Any], lines: Sequence[Tuple[float, float, float, float]], ppi: float) -> Optional[Tuple[float, float, float]]:
    """(from, to, across) of the dimension line a length is written on: a line beside the text, as the text runs, with a dimension's
    end (_ends) on either side of the text, as far apart as the length says. None: it is not proven to be written on one."""
    if mark.get("by"):
        return None                                 # 36" x 84" is a size, and no dimension
    x, y = (mark["at"][1], mark["at"][0]) if mark["way"] == "up" else mark["at"]
    want, h = mark["v"] * ppi, mark["h"]
    tol = max(0.6, 0.02 * want)
    level: Dict[float, List[Tuple[float, float]]] = defaultdict(list)
    for x0, y0, x1, y1 in lines:
        if abs(y0 - y1) <= 0.3 and abs(x0 - x1) >= 0.5 * h and abs((y0 + y1) / 2 - y) <= 1.6 * h:
            level[round((y0 + y1) / 2 * 2) / 2].append((min(x0, x1), max(x0, x1)))
    for yy, runs in level.items():
        lo, hi = x - want - h, x + want + h
        runs = [r for r in runs if r[1] >= lo and r[0] <= hi]
        cuts = {round(v, 1) for r in runs for v in r}
        for x0, y0, x1, y1 in lines:
            if abs(y0 - y1) <= 0.3 or min(y0, y1) > yy + 0.8 or max(y0, y1) < yy - 0.8:
                continue
            t = min(1.0, max(0.0, (yy - y0) / (y1 - y0)))
            cuts.add(round(x0 + (x1 - x0) * t, 1))
        cuts_ = sorted(c for c in cuts if lo <= c <= hi)
        for i, p in enumerate(cuts_):
            if p > x:
                break
            for q in cuts_[i + 1:]:
                if q - p > want + tol:
                    break
                if q < x or abs(q - p - want) > tol:
                    continue
                on = sum(max(0.0, min(q, r[1]) - max(p, r[0])) for r in _joined(runs))
                if (on >= 0.55 * (q - p) or _broken(mark, _joined(runs), p, q)) and _ends(p, yy, lines, h) and _ends(q, yy, lines, h):
                    return p, q, yy
    return None


def _broken(mark: Dict[str, Any], runs: Sequence[Tuple[float, float]], p: float, q: float) -> bool:
    """A line from p to q that is left open for the text that stands in it, and for no more."""
    a, b = (mark["all"][1], mark["all"][3]) if mark["way"] == "up" else (mark["all"][0], mark["all"][2])
    one, two = [r for r in runs if abs(r[0] - p) <= 0.8 and r[1] <= (a + b) / 2], [r for r in runs if abs(r[1] - q) <= 0.8 and r[0] >= (a + b) / 2]
    return bool(one and two) and one[0][1] >= a - mark["h"] and two[0][0] <= b + mark["h"]


def _joined(runs: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for a, b in sorted(runs):
        if out and a <= out[-1][1] + 0.3:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


# ── whose width it is ──────────────────────────────────────────────────────

def _sized(k: Dict[str, Any], o: Dict[str, Any]) -> Optional[Tuple[int, float, bool]]:
    """(leaves, one leaf's width, the figure was for the whole opening) of a printed width at an opening: told by its words, and
    where they do not say whether it is one leaf or both, by which of the two is nearer what is drawn."""
    v, n, drawn = k["v"], int(o.get("n") or 1), float(o.get("drawn_in") or 0)
    if k["said"] == "each":
        return 2, v, False
    if k["said"] == "pair" or n == 2:
        if v > ONE_LEAF_IN or not drawn:
            whole = v >= 60
        else:
            whole = abs(v / 2 - drawn) < abs(v - drawn)
        return 2, (v / 2 if whole else v), whole
    return 1, v, False


def _drawn_so(k: Dict[str, Any], o: Dict[str, Any]) -> bool:
    from lib import plan_door_leaves as dl
    n, w, _whole = _sized(k, o)
    return n == int(o.get("n") or 1) and w <= ONE_LEAF_IN and bool(o.get("drawn_in")) and dl._agrees(w, o)


def _off(k: Dict[str, Any], o: Dict[str, Any]) -> float:
    """How far the leaf that is drawn is from the width the figure gives it, in inches; no end of it where no leaf is read."""
    n, w, _whole = _sized(k, o)
    return abs(w - o["drawn_in"]) if o.get("leaves") and o.get("drawn_in") and n == int(o.get("n") or 1) else math.inf


def _reach_of(k: Dict[str, Any], o: Dict[str, Any], ends: bool = False) -> float:
    """How far the text is from the door, in leaf lengths. The middle of a pair's doorway is a whole leaf from either leaf when both
    stand open: what is printed between the two is the pair's, and what is near that place is near the pair."""
    from lib import plan_door_leaves as dl
    leaves = o.get("leaves") or []
    if not leaves:                                  # a doorway with no leaf: as wide as it is, and not a width it cannot have
        return dl._seg_dist(k["at"], *o["gap"]) / max(math.dist(*o["gap"]), 1e-6) if o.get("gap") else math.inf
    one = max(leaves[0]["len"], 1e-6)
    d = min(dl._seg_dist(p, lf["a"], lf["b"]) for lf in leaves for p in ([k["at"]] if not ends else _tips(k))) / one
    return min(d, IN_THE_DOORWAY + _hull_dist(k["at"], [p for lf in leaves for p in (lf["a"], lf["b"])]) / one) if len(leaves) == 2 else d


def _tips(k: Dict[str, Any]) -> List[Tuple[float, float]]:
    """The middle of a label, and for a long one (2'-8" x 8'-0") the two ends of it: where no door is at its middle, the end stands at one."""
    b, up, half = k["all"], k["way"] == "up", 1.5 * k["h"]
    lo, hi = (b[1], b[3]) if up else (b[0], b[2])
    if not k.get("by") or not 2 * half < hi - lo <= LABEL_LONG * k["h"]:
        return [k["at"]]
    return [k["at"]] + [(k["at"][0], v) if up else (v, k["at"][1]) for v in (lo + half, hi - half)]


def _hull_dist(p: Tuple[float, float], points: Sequence[Tuple[float, float]]) -> float:
    """How far a point is from the shape its corners go round; 0 inside it."""
    from lib import plan_door_leaves as dl
    ps, ring = sorted({(round(x, 3), round(y, 3)) for x, y in points}), []
    for side in (ps, ps[::-1]):
        got: List[Tuple[float, float]] = []
        for c in side:
            while len(got) > 1 and (got[-1][0] - got[-2][0]) * (c[1] - got[-2][1]) - (got[-1][1] - got[-2][1]) * (c[0] - got[-2][0]) <= 0:
                got.pop()
            got.append(c)
        ring += got[:-1]
    edges = list(zip(ring, ring[1:] + ring[:1]))
    if len(ring) > 2 and all((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= 0 for a, b in edges):
        return 0.0
    return min((dl._seg_dist(p, a, b) for a, b in edges), default=math.inf)


def _mark_box(p: Tuple[float, float], text: Optional[str], words: Sequence[Word]) -> Tuple[float, float, float, float]:
    """The box of a mark's own letters (S over 24 is one mark); the point itself where its words are not found."""
    def plain(t: Any) -> str:
        return re.sub(r"[^A-Z0-9]", "", flat(t))
    here = [(math.dist(((w[1] + w[3]) / 2, (w[2] + w[4]) / 2), p), w) for w in words if abs((w[1] + w[3]) / 2 - p[0]) <= 16 and abs((w[2] + w[4]) / 2 - p[1]) <= 16]
    mine = [w for d, w in here if (plain(w[0]) == plain(text) if text else d <= 0.5)]
    if not mine and text:
        mine = [w for d, w in here if plain(w[0]) and plain(w[0]) in plain(text) and d <= 1.6 * _along(w)[3]]
    return tuple(_box(mine[:1] if text and mine and plain(mine[0][0]) == plain(text) else mine)) if mine else (p[0], p[1], p[0], p[1])


def _labels(got: Sequence[Dict[str, Any]], found: Sequence[Dict[str, Any]], loose: Sequence[Tuple[float, float]], words: Sequence[Word] = ()
            ) -> Tuple[Dict[int, int], Dict[int, int], Dict[int, int], Dict[int, float]]:
    """({width: the opening whose tag it is printed with}, the same for the ones typed right at the tag, as one block of text, and the same
    for the ones that stand by a tag and nearer to another door's leaf, {width: how far it is from the letters of its tag}): over, under or
    beside the tag as one label, and no other tag as near (`loose`: the tags whose door was not found). The room between the two is
    measured from the letters of the tag. A width that stands nearer to another door's leaf than to the tag is left to the leaves,
    unless that door has a width of its own printed with its tag, or the two are one block and that leaf is not drawn so, or not as nearly so."""
    from lib import plan_door_leaves as dl
    from lib.plan_size_gate import ONE_BLOCK
    at = [((float(t["x"]), float(t["y"])), i, _mark_box((float(t["x"]), float(t["y"])), str(t["text"]), words)) for i, o in enumerate(found) for t in o.get("tags") or [] if t.get("x") is not None] \
        + [(tuple(p), None, _mark_box(tuple(p), None, words)) for p in loose]
    out: Dict[int, int] = {}
    block: Dict[int, int] = {}
    left: Dict[int, Tuple[int, set]] = {}
    off: Dict[int, float] = {}
    for j, k in enumerate(got):
        x0, y0, x1, y1 = k["all"]
        mid = ((x0 + x1) / 2, (y0 + y1) / 2) if k.get("by") else k["at"]       # 36" x 84" stands where the whole of it stands
        near = []
        for (x, y), i, b in at:
            dx, dy = max(x0 - b[2], 0, b[0] - x1), max(y0 - b[3], 0, b[1] - y1)
            pad = 0.5 * k["h"]
            level = x0 - pad <= x <= x1 + pad or b[0] - pad <= mid[0] <= b[2] + pad if dy > dx else \
                abs(mid[1] - (b[1] + b[3]) / 2) <= 0.6 * max(k["h"], b[3] - b[1], y1 - y0)
            if math.hypot(dx, dy) <= 2 * LABEL_GAP * k["h"]:
                near.append((math.hypot(dx, dy), level, i, math.dist((x, y), mid)))
        near.sort(key=lambda t: t[0])
        if not near:
            continue
        gap, level, i, far = near[0]
        if i is None or gap > LABEL_GAP * k["h"] or not level or any(n[2] != i and n[0] < 1.5 * gap + 0.2 * k["h"] for n in near[1:]):
            continue
        nearer = {n for n, o in enumerate(found) for lf in o.get("leaves") or [] if n != i and not _one_door(found[i], o) and dl._seg_dist(mid, lf["a"], lf["b"]) < far}
        one = gap <= ONE_BLOCK * k["h"] and not any(_drawn_so(k, found[n]) and _off(k, found[n]) <= _off(k, found[i]) for n in nearer)
        off[j] = gap
        if nearer and not one:
            left[j] = (i, nearer)
            continue
        out[j] = i
        if one:
            block[j] = i
    out.update({j: i for j, (i, nearer) in left.items() if nearer <= set(out.values())})
    for j in range(len(got)):                       # a line of that label under the one before it
        for j2, i in list(out.items()):
            a, b = got[j]["all"], got[j2]["all"]
            if j not in out and got[j]["way"] == got[j2]["way"] == "level" and a[0] < b[2] and a[2] > b[0] and max(a[1] - b[3], b[1] - a[3]) <= 0.8 * got[j]["h"]:
                out[j] = i
    return out, block, {j: i for j, (i, _nearer) in left.items()}, off


def _one_door(o: Dict[str, Any], bare: Dict[str, Any]) -> bool:
    """`bare`, an opening with no tag, is the tagged door `o` drawn a second time: each stands in the middle of the other."""
    if bare.get("tags"):
        return False
    return all(b[0] <= (a[0] + a[2]) / 2 <= b[2] and b[1] <= (a[1] + a[3]) / 2 <= b[3] for a, b in ((o["box"], bare["box"]), (bare["box"], o["box"])))


def _own(k: Dict[str, Any], o: Dict[str, Any], fits: bool) -> Dict[str, Any]:
    n, w, whole = _sized(k, o)
    return {"leaves": n, "width_in": w, "whole": whole, "text": k["text"], "said": k["said"], "box": k["box"], "fits": fits, "bare": k["bare"], "form": k["form"], "v": k["v"],
            "at_tag": bool(k.get("at_tag"))}


def _no_tags(got: List[Dict[str, Any]], words: Sequence[Word], wanted: Sequence[str]) -> List[Dict[str, Any]]:
    """Without the figures that are the second word of a door's tag: S over 24, or S 24, is the tag S24, not a 24" width."""
    def plain(t: Any) -> str:
        return re.sub(r"[^A-Z0-9]", "", flat(t))
    names = {plain(m) for m in wanted}
    letters = [(plain(w[0]), (w[1] + w[3]) / 2, (w[2] + w[4]) / 2) for w in words if re.fullmatch(r"[A-Z]{1,3}[-.]?", flat(w[0]))] if names else []
    return [k for k in got if not (k["bare"] and any(t + plain(k["text"]) in names and math.dist((x, y), k["at"]) <= 4 * k["h"] for t, x, y in letters))]


def ledger(found: Sequence[Dict[str, Any]], words: Sequence[Word], drawings: Any, ppi: float, metric: bool = False,
           wanted: Sequence[str] = (), tags: Sequence[Tuple[float, float]] = ()) -> List[Dict[str, Any]]:
    """For each opening of `found` (lib.plan_door_leaves): {"own": the width printed at it or None, "spare": [{"text", "width_in",
    "leaves", "why", "box"}]}. A width is one opening's: first where it is drawn so, nearest first, then the nearest opening that has
    none. "own" may be a width the leaf is not drawn at ("fits" False), and "neighbour" says the opening it may belong to instead
    has no width of its own. `wanted`: the marks of the door schedule; `tags`: where door tags stand that no drawn opening was found for."""
    from lib import plan_door_leaves as dl
    from lib import plan_size_gate as gate
    out: List[Dict[str, Any]] = [{"own": None, "spare": []} for _o in found]
    plain = {gate._plain(m) for m in list(wanted) + [t["text"] for o in found for t in o.get("tags") or []]} - {""}
    got = _no_tags(marks(words, metric, doubts=True, names=plain), words, wanted)
    if not found or not got:
        return out
    with_tag, block, by_tag, gaps = _labels(got, found, tags, words)
    marks_at = [(t["x"], t["y"]) for o in found for t in o.get("tags") or [] if t.get("x") is not None] + list(tags)
    lines_: List[Any] = []
    said_with: Dict[int, Tuple[bool, str]] = {}
    in_block: Dict[int, List[Any]] = {}

    def block_with(j: int) -> List[Any]:
        """The other lines of the block of text a figure is typed in."""
        if j not in in_block:
            if not lines_:
                lines_.extend(line_boxes(words))
            in_block[j] = gate.typed_with(got[j], lines_, plain, marks_at)
        return in_block[j]

    def beside(j: int) -> Tuple[bool, str]:
        """(other words stand on the figure's own line, the words that are printed with it and that a door's own width does not have)."""
        if j not in said_with:
            here = gate.foreign(got[j]["rest"], plain, got[j]["v"], bool(got[j].get("by")))
            said_with[j] = bool(here), " ".join(here or [t for _ws, words_ in block_with(j) for t in words_])[:40].strip()
        return said_with[j]

    def rival(j: int, i: int) -> Optional[int]:
        """Another clean figure, of another size, in the door's own swing, that its leaf measures better than this one, which stands out of it."""
        return next((j2 for j2, k in enumerate(got) if j2 != j and abs(k["v"] - got[j]["v"]) > 0.01 and not (k["clear"] or k["doubt"] or k["bare"]) and with_tag.get(j2, i) == i
                     and found[i].get("leaves") and math.dist(k["at"], got[j]["at"]) <= 2 * gate.FAR_IN * ppi and _fits_a_door(k, found[i]) and _off(k, found[i]) < _off(got[j], found[i])
                     and gate.stands_in(found[i], k["at"], got[j]["at"], ppi) and not beside(j2)[1]), None)
    for j, i in list(block.items()):                # a figure at one door's mark and at another's doorway, where the first has its own
        if with_tag.get(j) == i and rival(j, i) is not None and any(n != i and (o.get("leaves") or o.get("gap")) and gate.as_near(o, got[j]["at"], got[j]["at"], ppi, found[i]) for n, o in enumerate(found)):
            by_tag[j] = i
            del block[j], with_tag[j]
    reach: List[List[Tuple[float, int]]] = []           # for each mark, the openings it may be about
    for j, k in enumerate(got):
        here = []
        far = [_reach_of(k, o) for o in found]
        if min(far) > REACH_OFF:
            far = [_reach_of(k, o, True) for o in found]
        for i, o in enumerate(found):
            d = far[i]
            if k["bare"] and _feet_and_inches(k, o, metric) and (with_tag.get(j) == i or k["form"] == "dash" and d <= REACH_BARE):
                k["bare"] = False                   # 2-6 in a door's swing, or 765 under its tag, is its width
            if d <= (REACH if not k["bare"] else REACH_OFF if _feet_and_inches(k, o, metric) else REACH_BARE) or k["bare"] and block.get(j, -1) == i and _may_be_a_width(k, o) and not gate.foreign(k["rest"], plain, k["v"], False) or with_tag.get(j, -1) == i and (_fits_a_door(k, o) or not k["bare"] and _drawn_so(k, o) or not o["leaves"] and not k["bare"] and k["v"] >= LEAF_IN[0]):
                here.append((d, i))
        reach.append(sorted(here))
    # a clean width at the end of a line that leads to a door is that door's to confirm, wherever it stands
    clean = [j for j, k in enumerate(got) if j not in block and not (k["clear"] or k["doubt"] or k["bare"]) and LEAF_IN[0] <= k["v"] <= 2 * LEAF_IN[1] and not beside(j)[1]]
    led: Dict[int, int] = {}
    for j, i in zip(clean, gate.led_to(gate.leaders([got[j]["all"] for j in clean], [LABEL_GAP * got[j]["h"] for j in clean], drawings), found, ppi, gate.once(lambda: dl._Walls(drawings or [], ppi))) if clean else ()):
        if i is not None and with_tag.get(j, i) == i and _goes_in(got[j], found[i], ppi) and not any(i2 == i and d <= REACH_OFF for d, i2 in reach[j]):
            led[j] = by_tag[j] = i
            reach[j] = sorted([(IN_THE_DOORWAY, i)] + [(d, i2) for d, i2 in reach[j] if i2 != i])
    near = [j for j, here in enumerate(reach) if here]
    lines = _near_lines([got[j] for j in near], drawings, ppi)
    other: set = set()                              # the dimension of something else
    dims: Dict[int, set] = {}                       # a dimension that is drawn across a door: the doors it is drawn across
    along: set = set()                              # a line as long as the figure says runs along it
    opening: set = set()                            # the opening left in the wall for a door, wider than the door
    swing = _swings(found, drawings, ppi)
    for at, j in enumerate(near):
        doors = [found[i] for _d, i in reach[j]]
        here = _off_the_doors(_by_the_text(got[j], lines.get(at) or []), got[j]["way"], doors, ppi)
        run = measured(got[j], here, ppi) if got[j]["v"] else None
        if not run:
            if gate.at_a_line(got[j], here, ppi, _by_the_text(got[j], lines.get(at) or [])) or j not in block and gate.in_a_box(got[j], lines.get(at) or [], ppi) and gate.in_a_box(got[j], _off_the_doors(lines[at], got[j]["way"], doors, ppi), ppi):
                along.add(j)
            if any(i == with_tag.get(j) for _d, i in reach[j]):
                got[j]["at_tag"] = True             # one label with a tag: that door's, and no other's
                reach[j] = [(min(0.01 * math.dist(got[j]["at"], (t["x"], t["y"])) / got[j]["h"] for t in found[with_tag[j]]["tags"]), with_tag[j])]
            continue
        says = {i: _measures(run, got[j], found[i], ppi, swing) for _d, i in reach[j]}
        its = {i for i, what in says.items() if what == "door"}
        if its:
            dims[j] = its
        elif "opening" in says.values():
            opening.add(j)
            reach[j] = [(d, i) for d, i in reach[j] if says[i] == "opening"]
        else:
            other.add(j)
    taken: Dict[int, int] = {}

    def nearest(j: int, i: int) -> bool:
        """No other door with a tag is nearer to the figure."""
        return next((i2 for _d, i2 in reach[j] if i2 == i or found[i2].get("tags")), None) == i

    def twin(j: int, i: int) -> Optional[int]:
        """The same width once more at the door: one over each leaf, and no other door's label."""
        return next((j2 for j2 in near if j2 != j and j2 not in taken and with_tag.get(j2, i) == i and got[j2]["said"] is None and abs(got[j2]["v"] - got[j]["v"]) < 0.01
                     and nearest(j2, i)), None)

    def take(j: int, i: int, fits: bool) -> None:
        taken[j] = i
        out[i]["own"] = dict(_own(got[j], found[i], fits), dim=j in dims)
        if found[i].get("n") == 2 and got[j]["said"] is None and not out[i]["own"]["whole"]:
            j2 = twin(j, i)
            if j2 is not None:
                taken[j2] = i
                out[i]["own"].update(said="each", twin=True)    # one figure at each of two leaves: a pair, or two doors side by side
    # 1. the widths the reader of the leaves took already
    for i, o in enumerate(found):
        if o.get("width_in") is None:
            continue
        said = [j for j, k in enumerate(got) if not k["bare"] and _sized(k, o)[0] == o.get("n") and abs(_sized(k, o)[1] - o["width_in"]) < 0.01]
        # THE SAME PRINT, READ TWICE: where the figure at that very place says another width (2-6 1/2, taken as 2-6) or is one with no unit
        # (2/6), it is weighed below as this ledger reads it
        if o.get("prints_at") and all(any(k["box"][0] - 1 <= p[0] <= k["box"][2] + 1 and k["box"][1] - 1 <= p[1] <= k["box"][3] + 1 for k in got) for p in o["prints_at"]) \
                and not any(got[j]["box"][0] - 1 <= p[0] <= got[j]["box"][2] + 1 and got[j]["box"][1] - 1 <= p[1] <= got[j]["box"][3] + 1 for j in said for p in o["prints_at"]):
            continue
        # and one that stands in the swing of another door is that door's, whichever leaf it is nearer to
        if o.get("prints_at") and o.get("leaves") and all(gate.swept(o, p) > 0.01 and any(x is not o and x.get("leaves") and gate.swept(x, p) <= 0.01 for x in found)
                                                          for p in o["prints_at"]):
            continue
        mine = sorted((d, j) for j in said if j not in taken and got[j]["clear"] not in ("hole", "thing", "axis") for d, i2 in reach[j] if i2 == i)
        if not mine and any(i2 == i for j in said for _d, i2 in reach[j]):
            continue                                # what the leaves' reader took is the size of something else, by its own words
        if mine:
            take(mine[0][1], i, True)
        elif not any(got[j].get("at_tag") and _reach_of(got[j], o) <= REACH for j in said):      # that text is another door's label
            out[i]["own"] = {"leaves": int(o.get("n") or 1), "width_in": float(o["width_in"]), "whole": False, "text": "", "said": None, "box": None,
                             "fits": True, "bare": False, "v": float(o["width_in"]), "foreign": "" if said else "another word"}
    def over_each(j: int, i: int) -> bool:
        """The same figure over both leaves of a pair: the leaves' own mark, before any length printed for the whole of it."""
        return found[i].get("n") == 2 and got[j]["said"] is None and got[j]["v"] <= WIDEST_LEAF_IN and not got[j]["bare"] and nearest(j, i) and twin(j, i) is not None
    foreign = {j: beside(j)[1] for j in near}

    def typed_with(j: int, i: int) -> bool:
        """A clean width typed with the door's mark, as one block of text: that door's, before any length that is drawn at it."""
        return block.get(j) == i and with_tag.get(j) == i and not foreign[j] and _fits_a_door(got[j], found[i]) and rival(j, i) is None

    clean = [j for j in near if j not in other and j not in opening and not (got[j]["clear"] or got[j]["doubt"] or got[j]["bare"] or foreign[j])]

    def at_another(j: int, i: int) -> bool:
        """The figure stands in the swing of another door, and this one has a clean figure in its own: it is not this one's for its length."""
        return any(i2 != i and found[i2].get("leaves") and gate.swept(found[i2], got[j]["at"]) <= 0.01 for _d, i2 in reach[j]) \
            and any(j2 != j and _fits_a_door(got[j2], found[i]) and gate.stands_in(found[i], got[j2]["at"], got[j]["at"], ppi) for j2 in clean)
    # 2. the ones that are drawn so, nearest first; 3. the others, at the nearest door that has none, the ones that are not proven last
    listed = [any(t["text"] in wanted for t in o.get("tags") or []) for o in found]
    rows = sorted((-3 if typed_with(j, i) else -2 if over_each(j, i) else -1 if i in dims.get(j, ()) else 0 if _drawn_so(got[j], found[i]) and not at_another(j, i) and (block.get(j) == i or by_tag.get(j) != i or rival(j, i) is None)
                   else 3 if foreign[j] or j in along else 1 if listed[i] else 2, got[j]["bare"], d, j, i)
                  for j in near if j not in other and j not in opening and not got[j]["clear"] for d, i in reach[j] if (not got[j]["doubt"] or _drawn_so(got[j], found[i])) and (with_tag.get(j) == i or _goes_in(got[j], found[i], ppi)))
    for tier, bare, d, j, i in rows:
        off = not _drawn_so(got[j], found[i])
        if j in taken or out[i]["own"] or off and (d > REACH_OFF or bare or _sized(got[j], found[i])[0] == 1 and got[j]["v"] > WIDEST_LEAF_IN):
            continue
        take(j, i, not off)
    for j, i in list(taken.items()):
        own = out[i]["own"]
        if not own["fits"] and not own["at_tag"]:
            own["neighbour"] = any(i2 != i and d <= REACH_OFF and out[i2]["own"] is None for d, i2 in reach[j]) \
                or any(math.dist(t, got[j]["at"]) <= TAG_IN * ppi and math.dist(t, got[j]["at"]) < _gap(found[i], got[j]["at"]) for t in tags)
    # THE GATE: what stands against each of them (lib.plan_size_gate). What two doors could own is named at both
    for j, i in taken.items():
        own = out[i]["own"]
        if j in along:
            own["lined"] = True
        if led.get(j) == i:
            own["led"] = True
        if foreign[j]:
            own.update(foreign=foreign[j], on_line=beside(j)[0])
        for j2 in near:                             # another clean figure at the same door, of another size
            k = got[j2]
            if j2 in taken or j2 in other or j2 in opening or k["clear"] or k["doubt"] or k["bare"] or foreign[j2] or not _fits_a_door(k, found[i]) \
                    or abs(k["v"] - got[j]["v"]) < 0.01 or abs(math.prod(_sized(k, found[i])[:2]) - own["leaves"] * own["width_in"]) < 0.01 or not any(i2 == i and d <= REACH_OFF for d, i2 in reach[j2]):
                continue
            typed = block.get(j2) == i and with_tag.get(j2) == i
            if foreign[j] or block.get(j) != i and (typed or not own["fits"] and gate.as_near(found[i], k["at"], got[j]["at"], ppi)
                                                    or j not in dims and gate.stands_in(found[i], k["at"], got[j]["at"], ppi)) or block.get(j) == i and rival(j, i) == j2:
                own["beside"] = k["text"]
    for i, whose in gate.weigh(found, got, {j: i for j, i in taken.items() if dims.get(j) != {i}}, {j: i for j, i in block.items() if with_tag.get(j) == i}, by_tag, near, tags,
                               lambda j, i: bool(found[i]["leaves"]) and _drawn_so(got[j], found[i]), ppi, lambda j, i: _off(got[j], found[i]), gaps).items():
        out[i]["own"]["shared"] = True
        for i2 in whose - {-1}:
            for a, b in ((i, i2), (i2, i)):         # each of the two is told the other's figure
                j = next((j for j, at in taken.items() if at == a), None)
                if j is not None and listed[b] and abs(got[j]["v"] - (out[b]["own"] or {"v": 0})["v"]) > 0.01 and not any(x["box"] == got[j]["box"] for x in out[b]["spare"]):
                    n, w, _whole = _sized(got[j], found[b])
                    out[b]["spare"].append({"text": got[j]["text"], "width_in": w, "leaves": n, "v": got[j]["v"], "why": "either", "said": got[j]["said"], "box": got[j]["box"]})

    def could_be(j: int, i: int) -> bool:
        """No single leaf is wider than WIDEST_LEAF_IN: a figure over it that another door has is not said at a single one."""
        return got[j]["v"] <= WIDEST_LEAF_IN or found[i].get("n") == 2 or bool(got[j]["said"])
    # a width taken for a door the schedule does not list, which the count did not read there, is said at the listed door beside it
    for j, i in taken.items():
        here = [(d, i2) for d, i2 in reach[j] if listed[i2] and d <= REACH_OFF and could_be(j, i2)]
        if not listed[i] and found[i].get("width_in") is None and here and i not in dims.get(j, ()):    # its dimension line says whose it is
            n, w, _whole = _sized(got[j], found[min(here)[1]])
            out[min(here)[1]]["spare"].append({"text": got[j]["text"], "width_in": w, "leaves": n, "v": got[j]["v"], "why": "untagged",
                                              "said": got[j]["said"], "box": got[j]["box"], "sure": out[i]["own"]["fits"]})
    # a width the drawing gives to one door and that is printed nearer to another, which has none: it may be that one's
    for j, i in taken.items():
        mine = next((d for d, i2 in reach[j] if i2 == i), math.inf)
        for d, i2 in reach[j]:
            if d < mine - 0.05 and listed[i2] and out[i2]["own"] is None and i not in dims.get(j, ()) and not got[j]["bare"] and could_be(j, i2):
                n, w, _whole = _sized(got[j], found[i2])
                if not any(x["box"] == got[j]["box"] for x in out[i2]["spare"]):
                    out[i2]["spare"].append({"text": got[j]["text"], "width_in": w, "leaves": n, "v": got[j]["v"], "why": "next", "said": got[j]["said"], "box": got[j]["box"]})
                break
    def why(j: int) -> str:
        """What the words of a figure say against it, "" for nothing."""
        k = got[j]
        return k["clear"] if k["clear"] in ("uneven", "hole", "thing", "axis", "unread") else "clear" if k["clear"] else "foreign" if beside(j)[1] else "bare" if k["bare"] else ""
    # 4. what is left is named, once, at the nearest door that has a mark of the schedule, else at the nearest
    for j in near:
        here = [(d, i) for d, i in reach[j] if d <= REACH_OFF]
        if j in taken or j in other or not here or got[j]["doubt"]:
            continue
        k = got[j]
        if k["bare"] and not any(_may_be_a_width(k, found[i]) for _d, i in here):
            continue                                # a bare 15 or 101 is a room's number, not a door's width
        n = [(not listed[i], gate.swept(found[i], k["at"]) > 0.01 if found[i]["leaves"] or found[i].get("gap") else False, d, i) for d, i in here]     # the door it stands in the swing of
        i = min(n)[3]
        own, size = out[i]["own"], _sized(k, found[i])
        if own and k["v"] and (abs(own["v"] - k["v"]) < 0.01 or abs(own["leaves"] * own["width_in"] - size[0] * size[1]) < 0.01):
            continue                                # the same width, printed twice, or once for a leaf and once for the pair
        if own and k["clear"] in ("thing", "axis"):
            continue                                # a range beside a door that has its own width
        out[i]["spare"].append({"text": k["text"], "width_in": size[1], "leaves": size[0], "v": k["v"], "said": k["said"], "box": k["box"], "with": foreign[j],
                                "why": "opening" if j in opening else why(j) or ("wide" if not own and size[0] == 1 and k["v"] > WIDEST_LEAF_IN else "second" if own else "near")})
    # 5. a width that stands at no leaf but by the mark of a door, whatever is printed with it, is named at that door, and at every other
    # whose mark is as near; and so is one that stands somewhere round a mark whose door was not read
    at_marks = [((t["x"], t["y"]), i, _mark_box((t["x"], t["y"]), str(t["text"]), words)) for i, o in enumerate(found) for t in o.get("tags") or [] if t.get("x") is not None and listed[i]]
    far: List[Tuple[int, List[int]]] = []
    for j, k in enumerate(got):
        if j in taken or j in other or any(d <= REACH_OFF for d, _i in reach[j]) or k["clear"] in ("thing", "axis") or k["doubt"] or k["v"] and not (WIDTH_IN if j in with_tag else LEAF_IN)[0] <= k["v"] <= 2 * LEAF_IN[1] \
                or k["bare"] and not any(_feet_and_inches(k, o, metric) for o in found):       # 2-8 is written as only a length is
            continue
        for boxes, most in (([k["all"]], UNREAD_IN * ppi), ([_box(ws) for ws, _words in block_with(j)], 0.0)):     # the figure's own line, else the block of text it is in
            off = [(min(math.hypot(max(a[0] - b[2], 0, b[0] - a[2]), max(a[1] - b[3], 0, b[1] - a[3])) for a in boxes), i) for _p, i, b in at_marks if boxes and k["v"] <= _widest(found[i])]
            least = min([d for d, i in off if d <= max(NAMED_GAP * k["h"], 0.0 if found[i]["leaves"] or found[i].get("gap") else most)], default=None)
            if least is not None:
                far.append((j, sorted({i for d, i in off if d <= gate.AS_GOOD * least + k["h"]})))
                break
    lines = _near_lines([got[j] for j, _whose in far], drawings, ppi) if far else {}
    for at, (j, whose) in enumerate(far):
        here = _by_the_text(got[j], lines.get(at) or [])
        run = measured(got[j], here, ppi) if got[j]["v"] else None
        if run:
            whose = [i for i in whose if _measures(run, got[j], found[i], ppi, swing)]      # else it is the length of a wall, by its own line
        lined, none = got[j]["v"] and gate.at_a_line(got[j], here, ppi), [i for i in whose if not out[i]["own"]]
        for i in none or whose:                     # the doors with no width of their own, where there are any
            n, w, _whole = _sized(got[j], found[i])
            if not out[i]["own"] or abs(out[i]["own"]["v"] - got[j]["v"]) > 0.01:
                out[i]["spare"].append({"text": got[j]["text"], "width_in": w, "leaves": n, "v": got[j]["v"], "said": got[j]["said"], "box": got[j]["box"], "with": beside(j)[1],
                                        "why": "opening" if run else why(j) or ("lined" if lined else "either" if len(whose) > 1 else "off")})
    return out


def _gap(o: Dict[str, Any], p: Tuple[float, float]) -> float:
    b = o["box"]
    return math.hypot(max(b[0] - p[0], 0, p[0] - b[2]), max(b[1] - p[1], 0, p[1] - b[3]))


def _feet_and_inches(k: Dict[str, Any], o: Dict[str, Any], metric: bool) -> bool:
    """A figure that is written as only a length is: 2-6, 2/6, or 765 on a metric job. 36, 45 and 90 may be a rating."""
    return (k["form"] in ("dash", "slash") or k["form"] == "mm" and metric) and _may_be_a_width(k, o) and (k["form"] == "mm" or k["v"] % 2 == 0)


def _goes_in(k: Dict[str, Any], o: Dict[str, Any], ppi: float) -> bool:
    """A doorway with no leaf can have this width: it is as wide as the hole in the wall, or less by a frame."""
    return not o.get("gap") or -2.0 <= math.dist(*o["gap"]) / ppi - k["v"] <= ROUGH_IN


def _fits_a_door(k: Dict[str, Any], o: Dict[str, Any]) -> bool:
    """A length that can be the width of the door whose tag it stands with: a room's or a wall's length beside a tag is none."""
    _n, w, whole = _sized(k, o)
    return not k["bare"] and LEAF_IN[0] <= (k["v"] if whole and k["v"] <= WIDEST_LEAF_IN else w) <= WIDEST_LEAF_IN


def _widest(o: Dict[str, Any]) -> float:
    """The widest a door can be: one leaf or two. Of one whose leaves were not read it is not known that it is one."""
    return 2 * LEAF_IN[1] if int(o.get("n") or 1) == 2 or not o.get("leaves") else LEAF_IN[1]


def _may_be_a_width(k: Dict[str, Any], o: Dict[str, Any]) -> bool:
    """A figure with no unit that can be the width of this door: 3068 and 3-0 always, 900 on a metric job, 36 at a leaf, 72 at a pair."""
    most = 2 * LEAF_IN[1] if k["said"] else _widest(o)
    if k["form"] == "mm":
        return BARE_MM[0] <= round(k["v"] * 25.4) <= BARE_MM[1]
    return LEAF_IN[0] <= k["v"] <= most and (k["form"] in ("code", "dash", "slash") or k["v"] % 1 or k["v"] % 2 == 0)


def _swings(found: Sequence[Dict[str, Any]], drawings: Any, ppi: float):
    """swing(opening, axis): the side (+1, -1) of its hinge on which the door closes, along x (0) or y (1), told by the swing that is
    drawn round the hinge; 0 when none is found. The curves are gathered once, when they are first needed."""
    from lib import plan_door_leaves as dl
    held: List[Any] = []

    def side(o: Dict[str, Any], hinge: Tuple[float, float], axis: int) -> int:
        lf = o["leaves"][0]
        if not held:
            held.append(dl._Ink([d for d in drawings or []]))
        total = 0.0
        for x, y, ux, uy in held[0].near(hinge[0], hinge[1], lf["len"] + 4 * ppi):
            vx, vy = x - hinge[0], y - hinge[1]
            r = math.hypot(vx, vy)
            if lf["len"] - 1.2 <= r <= lf["len"] + 4 * ppi and abs(vx * ux + vy * uy) <= 0.3 * r and 3 <= abs(_turn(lf, hinge, (x, y))) <= 100:
                total += (vx, vy)[axis] / r
        return 1 if total > 1.0 else -1 if total < -1.0 else 0
    return side


def _turn(lf: Dict[str, Any], hinge: Tuple[float, float], p: Tuple[float, float]) -> float:
    tip = max((lf["a"], lf["b"]), key=lambda e: math.dist(e, hinge))
    turn = math.degrees(math.atan2(p[1] - hinge[1], p[0] - hinge[0]) - math.atan2(tip[1] - hinge[1], tip[0] - hinge[0]))
    return (turn + 180) % 360 - 180


def _doorways(o: Dict[str, Any], axis: int, swing: Any) -> List[Tuple[float, float]]:
    """Where the door's own doorway may lie along x (0) or y (1): from its hinge as far as the leaf is long, to the side the leaf
    closes to; a leaf that stands square to it closes to the side of its swing, or to either when none is drawn. For a pair, from
    hinge to hinge, and each half of it. A leaf's own length counts too: it may lie in its doorway, or be shown closed."""
    leaves, out = o["leaves"], []
    if len(leaves) == 2:
        ends = o.get("hinges") if o.get("hinges") else [p for lf in leaves for p in (lf["a"], lf["b"])]
        lo, hi = min(p[axis] for p in ends), max(p[axis] for p in ends)
        return [(lo, hi), (lo, (lo + hi) / 2), ((lo + hi) / 2, hi)]
    lf = leaves[0]
    for h, tip in ((lf["a"], lf["b"]), (lf["b"], lf["a"])):
        if lf.get("hinge") and math.dist(lf["hinge"], h) > 0.01:
            continue
        off = tip[axis] - h[axis]
        sides = [1 if off > 0 else -1] if abs(off) > 0.25 * lf["len"] else [swing(o, h, axis)] if swing else [0]
        for s in (1, -1) if sides == [0] else sides:
            out.append(tuple(sorted((h[axis], h[axis] + s * lf["len"]))))
    return out


def _measures(run: Tuple[float, float, float], k: Dict[str, Any], o: Dict[str, Any], ppi: float, swing: Any = None) -> str:
    """What a dimension line is to a door: "door", it is drawn across the door's own doorway and is as long as the door is wide (or it
    stands across the leaf itself); "opening", it is drawn across the doorway and is wider or narrower than the leaf, the hole left for
    a frame or the way that is clear; or ""."""
    axis = 1 if k["way"] == "up" else 0
    p, q, jamb = run[0], run[1], JAMB_IN * ppi
    if not o["leaves"]:                             # a doorway with no leaf: from the one end of the wall to the other
        if not o.get("gap"):                        # where the doorway is, is not known: a line that runs past its mark may be drawn at it
            return "opening" if o.get("centre") and p <= o["centre"][axis] <= q and LEAF_IN[0] * ppi <= q - p <= 2 * LEAF_IN[1] * ppi else ""
        a, b = o["gap"]
        lo, hi = sorted((a[axis], b[axis]))
        if not hi - lo > 0.9 * math.dist(a, b):
            return ""
        off = max(abs(p - lo), abs(q - hi))
        return "door" if off <= jamb else "opening" if off <= ROUGH_IN * ppi else ""
    ways = _doorways(o, axis, swing)
    if _drawn_so(k, o):
        if any(abs(p - lo) <= jamb and abs(q - hi) <= jamb for lo, hi in ways):
            return "door"
        b = o["box"]
        x, y = (run[0] + run[1]) / 2, run[2]
        if axis:
            x, y = y, x
        pad = 0.35 * k["v"] * ppi
        return "door" if b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad else ""
    return "opening" if any(abs(p - lo) <= ROUGH_IN * ppi and abs(q - hi) <= ROUGH_IN * ppi and abs((q - p) - (hi - lo)) <= ROUGH_IN * ppi
                            for lo, hi in ways) else ""
