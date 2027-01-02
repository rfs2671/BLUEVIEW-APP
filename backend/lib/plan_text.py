"""A vector drawing's own text layer, rebuilt at span level and structured.

WHY THIS EXISTS
===============

On a CAD-exported sheet every word and number is already in the PDF, exactly.
Index version 3 first sent that text to a vision model to transcribe back into
JSON, and on 588 Thomas S Boyland St that failed three ways in one run: the
notes section ran out of tokens on a 25,000-character general-notes sheet and
returned nothing, the model read the drawing-list index number "2" as the sheet
number, and a 12,000-character prompt cap cut the rest off before it was seen.

So for a vector page the text layer IS the extraction. Notes, schedules,
legends, callouts, stated quantities, dimensions, materials and tag counts are
read from it here, with no model. The vision model is asked only for what a
text layer cannot say: the sheet type and a short summary, plus a title-block
reading that is then checked against the sheet ids actually printed.

FRACTIONS
=========

pypdf flattened a stacked fraction into its digits: 3 1/2" came out as '3 12"'
and 7/8" as '78"'. At span level the fraction is visible — a smaller-font span
of joined digits between the whole number and the inch mark:

    '3 ' size 10.6 | '12' size 7.4 | '" METAL STUD' size 10.6

`rebuild_line` turns that back into '3 1/2" METAL STUD'. A small digit span
that stands alone, with nothing in its line to say which fraction it belongs
to, is not guessed at: it is kept as an UNVERIFIED dimension fragment.

PURE EXCEPT ONE FUNCTION
========================

Everything except `page_layouts` works on plain dicts — pdfplumber characters,
or the blocks/lines/spans shape built from them — so it is tested without a PDF. `page_layouts` is the only
function that imports the PDF library, lazily.
"""

from __future__ import annotations

import logging
import math
import re
import time as _time
from collections import Counter
from statistics import median
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

# ══════════════════════════════════════════════════════════════════════════
# Fractions
# ══════════════════════════════════════════════════════════════════════════

VULGAR_FRACTIONS = {
    "½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4",
    "⅕": "1/5", "⅖": "2/5", "⅗": "3/5", "⅘": "4/5", "⅙": "1/6",
    "⅚": "5/6", "⅐": "1/7", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8",
    "⅞": "7/8", "⅑": "1/9", "⅒": "1/10",
}
DENOMINATORS = (64, 32, 16, 8, 4, 2)
# A span this much smaller than the largest span in its line is set as a
# superscript/subscript — which is how CAD fonts draw a stacked fraction.
SMALL_RATIO = 0.8


def normalize_glyphs(text: str) -> str:
    """Unicode fractions and primes to the ASCII a search can match."""
    if not text:
        return text or ""
    out = []
    for i, ch in enumerate(text):
        frac = VULGAR_FRACTIONS.get(ch)
        if frac:
            if out and out[-1][-1:].isdigit():
                out.append(" ")
            out.append(frac)
        elif ch == "⁄":
            out.append("/")
        elif ch == "′":
            out.append("'")
        elif ch == "″":
            out.append('"')
        else:
            out.append(ch)
    return "".join(out)


def split_stacked_fraction(digits: str) -> Optional[str]:
    """'12' -> '1/2', '78' -> '7/8', '316' -> '3/16', '1516' -> '15/16'.

    None when no reading is a proper, reduced fraction with a drawing
    denominator — '24' would be 2/4, which no drawing prints, so it is not a
    fraction and is left alone."""
    d = (digits or "").strip()
    if not d.isdigit() or not 2 <= len(d) <= 4:
        return None
    for den in DENOMINATORS:
        s = str(den)
        if d.endswith(s) and len(d) > len(s):
            num = int(d[:-len(s)])
            if 0 < num < den and math.gcd(num, den) == 1:
                return f"{num}/{den}"
    return None


# ── A STACKED FRACTION IS STACKED BY POSITION, NOT BY SIZE ────────────────
#
# `rebuild_line` below finds a stacked fraction by looking for a SMALLER span,
# which is how some CAD fonts set one. On 588 Boyland they are not smaller:
# measured on the section on p30 of the updated set, every character of
# 9'-7 1/4" is size 3.448 and the fraction is stacked purely by offset - the
# 9'-7" on the baseline, the 1 half a size above it and the 4 half a size
# below, both at the same position along the line. So the size test never
# fired, the pieces merged into their neighbours, and the line came out as
#
#     9'-714"
#
# THAT IS A FABRICATED NUMBER, NOT A MISSING ONE. 9'-714" is printed nowhere
# on the drawing, it is stored as a record quote, and it is citable to a
# superintendent as a dimension. Nothing downstream can catch it either: the
# record genuinely contains 714, so an answer quoting it is correctly
# grounded in its source. Both halves of the reader agreed on a number the
# drawing does not say.
#
# So the fold happens HERE, on the characters, while the geometry still
# exists - and it NEVER concatenates.
_FRACTION_PERP_MIN = 0.18   # x its OWN size: farther off the baseline is stacked


def _reading_sign(rows: List[Dict[str, Any]]) -> float:
    """+1 when `along` grows down the list, -1 when the list was reversed.

    A mirrored line is reversed before this runs, so list order is reading
    order while `along` still runs the other way. Ordering on the raw value
    would then put the fraction at the wrong end of the line.
    """
    seen = [r["along"] for r in rows if r.get("along") is not None]
    if len(seen) < 2:
        return 1.0
    return 1.0 if seen[-1] >= seen[0] else -1.0


def _size_clusters(live: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Characters grouped by type size.

    A FRACTION IS OFFSET RELATIVE TO ITS OWN SIZE, not to the biggest type on
    the line. Measured on SSP-003.00: a 5.18pt callout and a 0.94pt dimension
    share one line, and judging the dimension's 0.35pt offset against the
    callout's size hid the fraction completely. Each size is judged on its own.
    """
    out: List[List[Dict[str, Any]]] = []
    for c in sorted(live, key=lambda c: float(c.get("size") or 0)):
        size = float(c.get("size") or 0)
        if out and abs(float(out[-1][0].get("size") or 0) - size) <= _SIZE_TOL:
            out[-1].append(c)
        else:
            out.append([c])
    return out


#: x size along the line: how far either way a character looks when working
#: out where ITS OWN baseline sits. Wide enough to span a dimension and its
#: inch mark, narrow enough to exclude the next label along.
_FRACTION_LOCAL_SPAN = 2.5


def _local_baseline(group: List[Dict[str, Any]], c: Dict[str, Any],
                    size: float) -> Optional[float]:
    """Where the baseline sits AROUND this character.

    The first version took one baseline for the whole size cluster, as the
    most common offset. On A-500.00 the line is

        1 5/8" VARIES

    and the six characters of VARIES, which sit lower than the dimension,
    outvoted the two characters of the dimension's own baseline. The
    numerator fell into the baseline bucket, `up` came out empty, nothing
    folded, and the corpus kept 158" - a live, citable record for a drawing
    that says 1 5/8".

    A median over the characters NEAR this one along the line cannot be
    outvoted by a word further down the line, and a median rather than a
    mean so the numerator and denominator cannot drag it either.
    """
    near = [o for o in group
            if abs(o["along"] - c["along"]) <= _FRACTION_LOCAL_SPAN * size]
    if len(near) < 3:
        return None
    # A NON-DIGIT CANNOT BE HALF OF A FRACTION, so the inch mark, the foot
    # mark and the dash are the one anchor that is always ON the baseline.
    # Preferring them is what keeps a short label right: in `7 3/16"` the
    # three fraction characters outnumber the two baseline ones, so a median
    # over everything is dragged onto the denominator and the 7 is read as a
    # numerator. The " cannot be, so it decides.
    anchors = [o["perp"] for o in near if not o["text"].isdigit()]
    perps = sorted(anchors) if anchors else sorted(o["perp"] for o in near)
    return perps[len(perps) // 2]


def fold_stacked_fractions(chars: List[Dict[str, Any]]
                           ) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Characters with each stacked fraction spelled n/d, plus what looked odd.

    A digit above the baseline paired with a digit below it, in the SAME GAP
    between two baseline characters, is a stacked fraction - and the geometry
    says which is the numerator, so this never has to guess a split the way
    `split_stacked_fraction` does.

    THE GAP IS THE PAIRING RULE, not a distance. A numerator is not reliably
    centred over its denominator: on SSP-003.00 the 3 of 3/16 sits left of the
    1, and any tolerance wide enough to catch that is wide enough to pair
    digits that have nothing to do with each other. What IS always true is
    that the whole fraction occupies one slot in the baseline text, between
    the inches digit and the inch mark.

    IT NEVER CONCATENATES, which is the whole point. When the pieces are
    digits they are written n/d, because the offset already established that a
    fraction is what they are; an unusual denominator is REPORTED rather than
    silently accepted or silently dropped. When they are not digits the pieces
    are removed from the line and reported, because running them into their
    neighbours is what produced 9'-714".
    """
    live = [c for c in chars
            if (c.get("text") or "").strip() and c.get("along") is not None]
    if len(live) < 3:
        return chars, []
    sign = _reading_sign(live)

    used: List[int] = []
    inserts: List[Tuple[float, str]] = []
    odd: List[str] = []

    for group in _size_clusters(live):
        if len(group) < 3:
            continue
        size = max(float(c.get("size") or 0) or 1.0 for c in group)
        step = _FRACTION_PERP_MIN * size
        # EACH CHARACTER AGAINST ITS OWN NEIGHBOURHOOD, never against one
        # baseline for the whole line. See _local_baseline.
        where: Dict[int, str] = {}
        for c in group:
            lb = _local_baseline(group, c, size)
            if lb is None:
                where[id(c)] = "base"
            elif c["perp"] < lb - step:
                where[id(c)] = "up"
            elif c["perp"] > lb + step:
                where[id(c)] = "down"
            else:
                where[id(c)] = "base"
        # ONLY A DIGIT CAN BE HALF OF A FRACTION, and the inch mark is the
        # reason this is not merely tidiness: " sits high by design, so on
        # A-500.00 it was read as a numerator over the 2 of an adjacent
        # 2 1/2", and folding that pair REMOVED both from the line - 8" 21
        # became 8 1. Dropping a character is the same class of harm as
        # running two together. A non-digit is left exactly where it was.
        up = [c for c in group
              if where[id(c)] == "up" and c["text"].isdigit()]
        dn = [c for c in group
              if where[id(c)] == "down" and c["text"].isdigit()]
        if not up or not dn:
            continue
        rail = sorted((sign * c["along"] for c in group
                       if where[id(c)] == "base"))

        def slot(c):
            """Which gap between baseline characters this one falls in."""
            a = sign * c["along"]
            lo = 0
            for i, r in enumerate(rail):
                if r < a:
                    lo = i + 1
            return lo

        by_slot: Dict[int, Dict[str, List[Dict[str, Any]]]] = {}
        for c in up:
            by_slot.setdefault(slot(c), {}).setdefault("up", []).append(c)
        for c in dn:
            by_slot.setdefault(slot(c), {}).setdefault("dn", []).append(c)

        for sl, parts in sorted(by_slot.items()):
            u, d = parts.get("up") or [], parts.get("dn") or []
            if not u or not d:
                # Half a fraction with nothing under or over it. Reported,
                # and left where it is rather than joined to a neighbour.
                continue
            u.sort(key=lambda c: sign * c["along"])
            d.sort(key=lambda c: sign * c["along"])
            num = "".join(c["text"] for c in u)
            den = "".join(c["text"] for c in d)
            at = min(sign * c["along"] for c in u + d)
            # Both runs are digits by construction; the only judgement left
            # is whether the denominator is one a drawing prints.
            inserts.append((at, f"{num}/{den}"))
            if int(den) not in DENOMINATORS or not 0 < int(num) < int(den):
                odd.append(f"{num}/{den}")
            used.extend(id(c) for c in u + d)

    if not used:
        return chars, []

    drop = set(used)
    keep = [c for c in chars if id(c) not in drop]
    template = next((c for c in keep if (c.get("text") or "").strip()), None)
    if template is None:
        return chars, odd

    out: List[Dict[str, Any]] = []

    def put(txt: str) -> None:
        """A fraction follows its inches digit with a space, as it is read."""
        last = next((o["text"] for o in reversed(out)
                     if (o.get("text") or "").strip()), "")
        if last[-1:].isdigit():
            out.append(dict(template, text=" ", along=None, perp=None))
        for ch in txt:
            out.append(dict(template, text=ch, along=None, perp=None))

    pending = sorted(inserts)
    for c in keep:
        a = c.get("along")
        while pending and a is not None and sign * a > pending[0][0]:
            put(pending.pop(0)[1])
        out.append(c)
    while pending:
        put(pending.pop(0)[1])
    return out, odd


def rebuild_line(spans: List[Dict[str, Any]]) -> Tuple[str, int]:
    """Join a line's spans, restoring stacked fractions. (text, fractions_fixed)."""
    sizes = [float(s.get("size") or 0) for s in spans if (s.get("text") or "").strip()]
    big = max(sizes) if sizes else 0.0
    out: List[str] = []
    fixed = 0
    for i, s in enumerate(spans):
        t = s.get("text") or ""
        core = t.strip()
        if big and core.isdigit() and (s.get("stacked") or float(s.get("size") or 0) <= SMALL_RATIO * big):
            # where the digits STAND says it; only spans that come without their places are judged by size alone
            frac = s["stacked"] if "stacked" in s else split_stacked_fraction(core)
            nxt = (spans[i + 1].get("text") or "") if i + 1 < len(spans) else ""
            prev = "".join(out)
            if frac and (s.get("stacked") or nxt.lstrip()[:1] in ('"', "'", "″", "′")
                         or re.search(r"\d\s*$", prev)):
                if re.search(r"\d$", prev):
                    out.append(" ")
                out.append(frac)
                if nxt[:1].isalpha():
                    out.append(" ")
                fixed += 1
                continue
        out.append(t)
    return normalize_glyphs("".join(out)), fixed


# ══════════════════════════════════════════════════════════════════════════
# Page layout
# ══════════════════════════════════════════════════════════════════════════

def layout_from_dict(page_dict: Dict[str, Any], *, width: float, height: float,
                     page_number: int, tables: Optional[List[Dict[str, Any]]] = None
                     ) -> Dict[str, Any]:
    """Blocks of rebuilt lines, the page text, and the fraction bookkeeping."""
    page = page_dict
    raw_blocks = [b for b in page_dict.get("blocks") or [] if b.get("type", 0) == 0]
    all_sizes = [float(s.get("size") or 0)
                 for b in raw_blocks for l in b.get("lines") or []
                 for s in l.get("spans") or [] if (s.get("text") or "").strip()]
    body = median(all_sizes) if all_sizes else 0.0

    blocks: List[Dict[str, Any]] = []
    fixed_total = 0
    unverified: List[str] = []
    for b in raw_blocks:
        lines: List[str] = []
        line_bboxes: List[List[float]] = []
        for l in b.get("lines") or []:
            spans = [s for s in l.get("spans") or [] if s.get("text")]
            if not spans:
                continue
            txt, fixed = rebuild_line(spans)
            fixed_total += fixed
            core = txt.strip()
            if not core:
                continue
            biggest = max(float(s.get("size") or 0) for s in spans)
            if (not fixed and body and re.fullmatch(r"\d{1,4}", core)
                    and biggest <= SMALL_RATIO * body):
                # A fraction piece on its own. Kept, not guessed, not dropped.
                unverified.append(core)
            lines.append(core)
            line_bboxes.append([float(v) for v in (l.get("bbox") or b.get("bbox")
                                                   or (0, 0, 0, 0))])
        if lines:
            blocks.append({"bbox": [float(x) for x in b.get("bbox") or (0, 0, 0, 0)],
                           "lines": lines, "line_bboxes": line_bboxes,
                           "text": "\n".join(lines)})
    return {
        "page_number": page_number,
        "width": float(width), "height": float(height),
        "text": "\n".join(b["text"] for b in blocks),
        "blocks": blocks,
        "tables": tables or [],
        "fractions_rebuilt": fixed_total,
        "fractions_unverified": unverified[:200],
        "fractions_odd": list(page.get("fractions_odd") or [])[:200],
        "lines_mirrored": int(page.get("lines_mirrored") or 0),
        "lines_dropped_mirrored": int(page.get("lines_dropped_mirrored") or 0),
    }


# ── LINES ARE BUILT FROM CHARACTERS IN DRAWING ORDER ──────────────────────
#
# pdfminer's own line grouping is geometric, and a stacked fraction is
# geometrically NOT on its line: the numerator sits above the baseline and the
# denominator below it. Measured on A-500.00, pdfminer returned '2" METAL STUD'
# with the '3 1' of '3 1/2"' filed in a different box. CAD writes a label's
# characters in order, so following the drawing order and breaking only on a
# real jump keeps the fraction with its label.
_LINE_ALONG_MAX = 1.6      # x size: farther along the text direction is a new line
_LINE_ALONG_BACK = 0.6     # x size: stepping back more than this is a new line
_LINE_PERP_MAX = 0.75      # x size: a fraction's offset stays under this
_SPACE_GAP = 0.25          # x size: a gap this wide between glyphs is a space
_BLOCK_PERP_MAX = 2.4      # x size: the next line of the same label
_SIZE_TOL = 0.3


def _char_dir(ch: Dict[str, Any]) -> Tuple[float, float]:
    m = ch.get("matrix") or (1, 0, 0, 1, 0, 0)
    a, b = float(m[0]), float(m[1])
    n = math.hypot(a, b) or 1.0
    # pdfplumber's top/bottom run downward; the PDF matrix's y runs upward.
    return (a / n, -b / n)


def _char_center(ch: Dict[str, Any]) -> Tuple[float, float]:
    return ((float(ch["x0"]) + float(ch["x1"])) / 2, (float(ch["top"]) + float(ch["bottom"])) / 2)


def _char_extent(ch: Dict[str, Any], d: Tuple[float, float]) -> float:
    return abs((float(ch["x1"]) - float(ch["x0"])) * d[0]) + abs((float(ch["bottom"]) - float(ch["top"])) * d[1])


def lettering_height(ch: Dict[str, Any]) -> float:
    """How tall a character is set, whichever way its line runs. THE one place a character's size is taken from.

    pdfplumber's `size` is the height of the character's box ON THE PAGE. On a line that runs up the sheet that is the
    character's own step along the line: a 1 and a 2 of one dimension are then different "sizes", an M is twice a 1, and
    a 12" was read as a small 12 beside a big inch mark - 1/2". On a slanted line it is a mix of the two. The box is
    |a| adv + |c| f wide and |b| adv + |d| f high (matrix a b c d, step adv, font size f), so what is left of it once the
    step is taken out is the lettering, and its part across the line is the height. A line that reads across the sheet
    keeps exactly the number it always had."""
    size = float(ch.get("size") or 0) or 1.0
    m = ch.get("matrix")
    if not m or len(m) < 4:
        return size
    a, b, c, d = (float(v) for v in m[:4])
    if abs(b) <= 1e-6 * abs(a) or not (c or d):
        return size
    w, h = float(ch["x1"]) - float(ch["x0"]), float(ch["bottom"]) - float(ch["top"])
    if abs(size - h) > 0.01 * max(size, h):
        return size                                   # a font written top to bottom: its size is its width already
    step = ch.get("adv")
    if step is None:
        if abs(a) > 1e-6 * abs(b):
            return size                               # slanted, and how far it steps is not told
        step = 0.0                                    # straight up or down: the step has no part in the width
    step = abs(float(step))
    across = math.copysign(max(0.0, w - abs(a) * step), c), math.copysign(max(0.0, h - abs(b) * step), d)
    return abs(a * across[1] - b * across[0]) / math.hypot(a, b) or size


#: x its own size: how far apart, across the line, the two halves of a fraction set smaller than its line stand at least,
#: and how level the digits of one half are
_STACK_APART, _STACK_LEVEL = 0.5, 0.15


def _stacked(chars: List[Dict[str, Any]]) -> Optional[str]:
    """"n/d" when a run of digits is one over the other by where they STAND, None otherwise. A fraction set smaller than
    its line has no character of its own size on the baseline to be measured from; its halves are measured from each
    other."""
    if len(chars) < 2 or any(c.get("perp") is None or not c["text"].isdigit() for c in chars):
        return None
    size = max(c["size"] for c in chars)
    top, low = min(c["perp"] for c in chars), max(c["perp"] for c in chars)
    if low - top < _STACK_APART * size:
        return None
    up = [c for c in chars if c["perp"] - top <= _STACK_LEVEL * size]
    down = [c for c in chars if low - c["perp"] <= _STACK_LEVEL * size]
    if len(up) + len(down) != len(chars):
        return None
    num, den = ("".join(c["text"] for c in half) for half in (up, down))
    n, d = int(num), int(den)
    return f"{n}/{d}" if d in DENOMINATORS and 0 < n < d and math.gcd(n, d) == 1 else None


_INCH = ('"', "\u2033", "\u201d")


def _opens_with_a_fraction(a: Dict[str, Any], b: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """The characters of `b` with `a`'s before them, when `a` is the upper half of the fraction `b` opens with; else None.

    A fraction set as tall as its line, with no whole inches before it (3/4"), starts with its upper half: nothing stands on
    the line yet, so the lower half is more than a line's wobble away and began a line of its own - a 3, and then a 4". The
    inch mark after the two says where the line runs: one half stands above it and one below, both before it, one over the
    other. Anything less is two figures, and stays so."""
    up = [c for c in a["chars"] if c["text"].strip()]
    rest = [c for c in b["chars"] if c["text"].strip()]
    n = next((i for i, c in enumerate(rest) if not c["text"].isdigit()), 0)
    if not (0 < len(up) <= 2 and 0 < n <= 2 and all(c["text"].isdigit() for c in up) and rest[n]["text"] in _INCH) \
            or a["d"][0] * b["d"][0] + a["d"][1] * b["d"][1] <= 0.98:
        return None
    d, down, mark = b["d"], rest[:n], rest[n]
    size = max(c["size"] for c in up + down)
    if min(c["size"] for c in up + down) < size - _SIZE_TOL:
        return None
    sx, sy = a["start_c"][0] - b["start_c"][0], a["start_c"][1] - b["start_c"][1]
    dx, dy = sx * d[0] + sy * d[1], -sx * d[1] + sy * d[0]
    moved = [dict(c, along=c["along"] + dx, perp=c["perp"] + dy) if c["along"] is not None else c for c in a["chars"]]
    up = [c for c in moved if c["text"].strip()]
    step = _FRACTION_PERP_MIN * size
    above, below = [mark["perp"] - c["perp"] for c in up], [c["perp"] - mark["perp"] for c in down]
    mid = [sum(c["along"] for c in half) / len(half) for half in (up, down)]
    num, den = (int("".join(c["text"] for c in half)) for half in (up, down))
    if min(above + below) < step or max(above + below) > size or abs(mid[0] - mid[1]) > 0.75 * size \
            or any(not 0 < mark["along"] - c["along"] <= 2.5 * size for c in up + down) \
            or den not in DENOMINATORS or not 0 < num < den or math.gcd(num, den) != 1:
        return None
    return moved + b["chars"]


def page_dict_from_chars(chars: List[Dict[str, Any]]) -> Dict[str, Any]:
    """pdfplumber characters -> the blocks/lines/spans shape layout_from_dict
    reads. Pure: a character is a dict with text, size, x0, x1, top, bottom
    and matrix, exactly as pdfplumber's page.chars gives it."""
    lines: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for ch in chars:
        text = ch.get("text") or ""
        if not text:
            continue
        size = lettering_height(ch)
        d = _char_dir(ch)
        c = _char_center(ch)
        ext = _char_extent(ch, d)
        joined = False
        if cur is not None and (d[0] * cur["d"][0] + d[1] * cur["d"][1]) > 0.98:
            vx, vy = c[0] - cur["last_c"][0], c[1] - cur["last_c"][1]
            along = vx * d[0] + vy * d[1]
            # Offset from the LINE, not from the previous glyph: a numerator
            # sits above the baseline and its denominator below it, so glyph to
            # glyph they are nearly a full small-size apart while each is well
            # within a fraction's offset of the line itself.
            sx, sy = c[0] - cur["start_c"][0], c[1] - cur["start_c"][1]
            perp = abs(-sx * d[1] + sy * d[0])
            big = max(cur["max_size"], size)
            if -_LINE_ALONG_BACK * big <= along <= _LINE_ALONG_MAX * big + cur["last_ext"] and \
                    perp <= _LINE_PERP_MAX * big:
                gap = along - (cur["last_ext"] + ext) / 2
                # an inch mark ends a figure: the digit after it starts the next one, however close it is lettered
                ended = text.isdigit() and len(cur["chars"]) > 1 and cur["chars"][-1]["text"] == '"' \
                    and cur["chars"][-2]["text"].isdigit() and gap > 0
                if (gap > _SPACE_GAP * min(cur["last_size"], size) or ended) and text != " " \
                        and not cur["chars"][-1]["text"].endswith(" "):
                    cur["chars"].append({"text": " ", "size": cur["last_size"],
                                         "along": None, "perp": None})
                # WHICH WAY THE LINE IS BEING WRITTEN. A page rotated in the
                # PDF can emit its glyphs right to left along the same text
                # direction, and the line comes out mirrored: 'GNIDLIUB' for
                # BUILDING. _LINE_ALONG_BACK allows a step backwards, because a
                # stacked fraction needs one, so the join itself cannot refuse.
                cur["back" if along < 0 else "fwd"] += 1
                joined = True
        if not joined:
            cur = {"d": d, "chars": [], "max_size": size, "start_c": c,
                   "x0": float(ch["x0"]), "x1": float(ch["x1"]),
                   "top": float(ch["top"]), "bottom": float(ch["bottom"]),
                   "fwd": 0, "back": 0}
            lines.append(cur)
        _sx, _sy = c[0] - cur["start_c"][0], c[1] - cur["start_c"][1]
        cur["chars"].append({
            "text": text, "size": size,
            # WHERE THE CHARACTER SITS ON ITS LINE, kept because a stacked
            # fraction is stacked by POSITION and nothing downstream can see
            # it once these are merged into spans.
            "along": _sx * cur["d"][0] + _sy * cur["d"][1],
            "perp": -_sx * cur["d"][1] + _sy * cur["d"][0]})
        cur["last_c"], cur["last_ext"], cur["last_size"] = c, ext, size
        cur["max_size"] = max(cur["max_size"], size)
        cur["x0"] = min(cur["x0"], float(ch["x0"]))
        cur["x1"] = max(cur["x1"], float(ch["x1"]))
        cur["top"] = min(cur["top"], float(ch["top"]))
        cur["bottom"] = max(cur["bottom"], float(ch["bottom"]))

    folded_odd: List[str] = []

    def spans_of(line_chars):
        spans: List[Dict[str, Any]] = []
        of: List[List[Dict[str, Any]]] = []
        for c in line_chars:
            if spans and (abs(spans[-1]["size"] - c["size"]) <= _SIZE_TOL or c["text"] == " "):
                spans[-1]["text"] += c["text"]
                of[-1].append(c)
            else:
                spans.append({"text": c["text"], "size": c["size"]})
                of.append([c])
        for s, own in zip(spans, of):
            frac = _stacked([c for c in own if c["text"].strip()]) if s["text"].strip().isdigit() else None
            if s["text"].strip().isdigit():
                s["stacked"] = frac               # None: these digits stand on one line, and no slash is made up for them
        return spans

    # A MIRRORED LINE IS NOT A LINE. Every step backwards and none forwards is
    # a line written right to left: reverse it and it reads. Steps in BOTH
    # directions is a line whose reading order cannot be recovered from the
    # order the glyphs were drawn in, and it is dropped rather than quoted — a
    # reversed string inside a citation is a fabrication that looks verified,
    # and nothing downstream can tell it from a real quote.
    mirrored = dropped = 0
    kept: List[Dict[str, Any]] = []
    for ln in lines:
        real = [c for c in ln["chars"] if (c["text"] or "").strip()]
        if ln["back"] > 0 and len(real) > 1:
            if ln["fwd"] == 0:
                ln["chars"] = list(reversed(ln["chars"]))
                mirrored += 1
            elif ln["back"] > ln["fwd"]:
                dropped += 1
                continue
        whole = _opens_with_a_fraction(kept[-1], ln) if kept else None
        if whole:
            half = kept.pop()
            ln.update(chars=whole, max_size=max(ln["max_size"], half["max_size"]), x0=min(ln["x0"], half["x0"]),
                      x1=max(ln["x1"], half["x1"]), top=min(ln["top"], half["top"]), bottom=max(ln["bottom"], half["bottom"]))
        kept.append(ln)
    lines = kept

    blocks: List[Dict[str, Any]] = []
    prev = None
    for ln in lines:
        bbox = [ln["x0"], ln["top"], ln["x1"], ln["bottom"]]
        # A LEGEND CELL IS A LINE, NOT A BLOCK. Three stacked labels arrive as
        # one block, and pairing whole blocks produced 'A = EXIT SIGN DOOR TAG
        # WINDOW TAG'. The line keeps its own box so a legend can be read row
        # by row.
        # The fold runs on CHARACTERS, before spans_of drops the geometry.
        # It is the last place a stacked fraction can still be recognised.
        ln["chars"], _odd = fold_stacked_fractions(ln["chars"])
        folded_odd.extend(_odd)
        entry = {"spans": spans_of(ln["chars"]), "bbox": list(bbox)}
        same_block = False
        if prev is not None and (ln["d"][0] * prev["d"][0] + ln["d"][1] * prev["d"][1]) > 0.98:
            vx = ln["start_c"][0] - prev["start_c"][0]
            vy = ln["start_c"][1] - prev["start_c"][1]
            along = vx * ln["d"][0] + vy * ln["d"][1]
            perp = abs(-vx * ln["d"][1] + vy * ln["d"][0])
            size = max(ln["max_size"], prev["max_size"])
            length = abs((prev["x1"] - prev["x0"]) * ln["d"][0]) + abs((prev["bottom"] - prev["top"]) * ln["d"][1])
            if 0.5 * size <= perp <= _BLOCK_PERP_MAX * size and abs(along) <= length + size:
                same_block = True
        if same_block:
            b = blocks[-1]
            b["lines"].append(entry)
            b["bbox"] = [min(b["bbox"][0], bbox[0]), min(b["bbox"][1], bbox[1]),
                         max(b["bbox"][2], bbox[2]), max(b["bbox"][3], bbox[3])]
        else:
            blocks.append({"type": 0, "bbox": bbox, "lines": [entry]})
        prev = ln
    return {"blocks": blocks, "lines_mirrored": mirrored,
            "lines_dropped_mirrored": dropped,
            "fractions_odd": folded_odd}


# ── A SCHEDULE'S LAST ROW UNDER THE LAST RULED LINE ───────────────────────
#
# Baily's M-600.00 PTAC schedule prints four rows - PTAC-7 134, -9 8, -12 56,
# -15 45 - and the finder returned three: the table's last ruled line is drawn
# at y 310.12, the PTAC-15 label starts at y 310.07, and the row has no line
# under it, so the finder ends the table above it. 45 units vanished with
# nothing said. A row that follows the table's last line is added when its
# first cell is an identifier of the same shape as the rows above it
# (extend_open_bottom_rows), and an identifier the sheet prints in the
# schedule's own region that is STILL not in the rows is stored on the table
# (missing_row_ids -> set-health item schedule_identifier_not_in_rows).
_ROW_ID = re.compile(r"^[A-Z]{1,6}-?\d{1,3}[A-Z]?(?:/[A-Z]{1,6}-?\d{1,3}[A-Z]?)?$")
_ID_TOL = 3.0           # pt: a label this far above the last line still follows it
_MAX_EXTRA_ROWS = 40


def _first_cell_id(cell: Any) -> str:
    t = re.sub(r"\s+", " ", str(cell or "")).strip().upper()
    t = t.split(" ")[0] if t else ""
    return t if _ROW_ID.match(t) else ""


def _id_prefix(ident: str) -> str:
    m = re.match(r"[A-Z]+", ident)
    return m.group(0) if m else ""


def extend_open_bottom_rows(page, table, rows: List[List[Any]], bbox: List[float],
                            words: Optional[List[Dict[str, Any]]] = None
                            ) -> Tuple[List[List[Any]], List[float], List[str]]:
    """(rows, bbox, missing ids) for one pdfplumber table.

    Rows the finder left under the table's last ruled line are read from the
    last row's own column edges and appended, while the first cell is an
    identifier whose letters match the identifiers above. Then every
    identifier printed down the first column within three row-heights under
    the table's top and bottom that is not in the rows is returned as missing
    (it is stored on the schedule and named in set health). A table whose first
    column holds fewer than two such identifiers is no schedule of identifiers
    and is returned as it was."""
    try:
        trs = list(table.rows)
        firsts = [str(r[0] or "").strip() for r in rows if r]
        body_ids = [_first_cell_id(f) for f in firsts]
        body_ids = [i for i in body_ids if i]
        # a schedule of identifiers: most of what its first column prints IS one
        # (a title row, a header and a few blanks are allowed, a prose table is not)
        if len(body_ids) < 2 or not trs or len(body_ids) < 0.6 * len([f for f in firsts if f]):
            return rows, bbox, []
        last = trs[-1]
        cells = list(last.cells)
        xs = [c for c in cells if c]
        if not xs:
            return rows, bbox, []
        col0 = next((c for c in cells if c), None)
        cx0, cx1 = float(col0[0]), float(col0[2])
        ncols = len(cells)
        if rows and max(len(r) for r in rows) != ncols:
            return rows, bbox, []
        prefixes = {_id_prefix(i) for i in body_ids}
        height = float(last.bbox[3]) - float(last.bbox[1])
        if height <= 1:
            return rows, bbox, []
        if words is None:
            words = page.extract_words()
        out_rows, bottom = [list(r) for r in rows], float(bbox[3])
        seen = set(body_ids)

        def id_words(lo: float, hi: float) -> List[Dict[str, Any]]:
            return sorted((w for w in words
                           if cx0 - 2 <= float(w["x0"]) and float(w["x1"]) <= cx1 + 2
                           and lo <= float(w["top"]) < hi and _first_cell_id(w["text"])
                           and _id_prefix(_first_cell_id(w["text"])) in prefixes),
                          key=lambda w: float(w["top"]))
        for _ in range(_MAX_EXTRA_ROWS):
            nxt = id_words(bottom - _ID_TOL, bottom + height * 0.9)
            if not nxt:
                break
            top = float(nxt[0]["top"]) - 1.0
            later = id_words(float(nxt[0]["top"]) + 2.0, float(nxt[0]["top"]) + height * 2.0)
            end = min(float(later[0]["top"]) - 1.0, top + height * 1.6) if later else top + height
            # the row ends where the next line of its first column starts: the
            # NOTES heading under the table is not part of the last row
            below = [float(w["top"]) for w in words
                     if cx0 - 2 <= float(w["x0"]) and float(w["x1"]) <= cx1 + 2
                     and float(w["top"]) >= float(nxt[0]["bottom"]) - 1.0
                     and float(w["top"]) > float(nxt[0]["top"]) + 2.0]
            if below:
                end = min(end, min(below) - 1.0)
            end = min(end, float(page.height))
            row: List[Any] = []
            for c in cells:
                if not c:
                    row.append(None)
                    continue
                try:
                    txt = page.crop((float(c[0]), top, float(c[2]), end)).extract_text() or ""
                except Exception:
                    txt = ""
                row.append(txt.strip())
            if not _first_cell_id(row[0] if row else ""):
                break
            out_rows.append(row)
            seen.add(_first_cell_id(row[0]))
            bottom = end
        # every identifier printed down the first column, from the table's top to
        # three row heights past what was read, that no row holds
        top0, lim = float(bbox[1]), bottom + height * 3.0
        missing = []
        for w in id_words(top0, lim):
            ident = _first_cell_id(w["text"])
            if ident not in seen and ident not in missing:
                missing.append(ident)
        return out_rows, [float(bbox[0]), float(bbox[1]), float(bbox[2]), bottom], missing
    except Exception:
        return rows, bbox, []


def tables_of(page) -> List[Dict[str, Any]]:
    """The tables pdfplumber finds on a page, each {"bbox", "rows"} - a
    schedule's rows left under its last ruled line included, and
    "missing_ids" when an identifier printed in its region is in no row."""
    out: List[Dict[str, Any]] = []
    words: Optional[List[Dict[str, Any]]] = None
    found = list(page.find_tables())
    for t in found:
        rows, bbox = t.extract(), [float(x) for x in t.bbox]
        if words is None:
            try:
                words = page.extract_words()
            except Exception:
                words = []
        rows, bbox, missing = extend_open_bottom_rows(page, t, rows, bbox, words)
        d = {"bbox": bbox, "rows": rows}
        if missing:
            d["missing_ids"] = missing
        out.append(d)
    # an identifier another table of the page holds is that table's row, not a
    # row this one lost (two schedules stacked in one column)
    held = {_first_cell_id(r[0]) for d in out for r in d["rows"] if r}
    for d in out:
        if d.get("missing_ids"):
            d["missing_ids"] = [i for i in d["missing_ids"] if i not in held]
            if not d["missing_ids"]:
                del d["missing_ids"]
    # A DOOR OR WINDOW SCHEDULE RULED IN BLOCKS (one per floor) is one schedule under one heading, not a table per block
    from lib import plan_schedule_blocks as blocks
    try:
        printed = "".join(str(c.get("text") or "") for c in page.chars).upper()
        if not re.search(r"DOOR|WINDOW", printed) or not re.search(r"WIDTH|SIZE|HEIGHT", printed):
            return out
        words = page.extract_words() if words is None else words
        rules = blocks.Rules([(float(s["x0"]), float(s["top"]), float(s["x1"]), float(s["bottom"]))
                              for s in list(page.lines) + list(page.rects)])
    except Exception:
        return out
    return blocks.merged(out, words, rules, lambda ts: schedules_from_tables(ts, float(page.width), float(page.height)))


def page_layouts(pdf_bytes: bytes, *, pages: Optional[Iterable[int]] = None,
                 with_tables: bool = True) -> List[Optional[Dict[str, Any]]]:
    """One layout per page (1-based `pages` limits which are built; the rest
    are None). The only function here that touches the PDF library.

    pdfplumber (MIT). Its coordinates are the page box as drawn in the file —
    this set's sheets carry /Rotate 270 and pdfplumber reports them 2592x1728
    with the title block on the right, which is what the edge strips expect."""
    import io as _io

    wanted = set(pages) if pages else None
    out: List[Optional[Dict[str, Any]]] = []
    with _open_pdf(_io.BytesIO(pdf_bytes)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            if wanted is not None and i not in wanted:
                out.append(None)
                continue
            from_zero(page)
            tables: List[Dict[str, Any]] = []
            if with_tables:
                try:
                    tables = tables_of(page)
                except Exception:
                    tables = []
            out.append(layout_from_dict(
                page_dict_from_chars(page.chars), width=float(page.width),
                height=float(page.height), page_number=i, tables=tables))
            try:
                page.close()
            except Exception:
                pass
    return out


# ── ONE PAGE IN MEMORY AT A TIME ──────────────────────────────────────────
#
# page_layouts above parses a whole file and returns every layout. Indexing
# no longer uses it: on 588 Thomas S Boyland St three files at once, each held
# whole, plus their page rasters, took the container down. Indexing reads a
# file from disk, keeps only what the whole file is needed for — each page's
# text, the sheet profile, the tag vocabulary, the drawing-list index — and
# parses a page's full layout again only when that page is being indexed.

def page_origin(page) -> Tuple[float, float]:
    """Where the page's box starts, (0, 0) for nearly every sheet. THE one answer to "how far off are this page's places"."""
    moved = getattr(page, "_moved_from", None)
    try:
        ox, oy = moved or (float(page.bbox[0]), float(page.bbox[1]))
    except Exception:
        return 0.0, 0.0
    return (ox, oy) if abs(ox) > 0.5 or abs(oy) > 0.5 else (0.0, 0.0)


def from_zero(page):
    """`page` (pdfplumber) with every place on it measured from the sheet's own corner.

    A page's box may start anywhere (-1296, 864). pdfplumber adds that start to every letter, line and
    table it hands over, while the sheet's picture, its width and its height start at 0: a box cut out of the picture at
    such a place is off the paper, or on another part of it. The start is taken out here, before anything is read, so
    that no reader has to remember it. page_origin() still says where the box started."""
    ox, oy = page_origin(page)
    if not (ox or oy) or hasattr(page, "_moved_from") or hasattr(page, "_objects"):
        return page                                  # starts at 0, moved already, or its places are handed out already
    try:
        for name in ("mediabox", "cropbox", "bbox"):
            x0, y0, x1, y1 = getattr(page, name)
            setattr(page, name, (x0 - ox, y0 - oy, x1 - ox, y1 - oy))
        page._moved_from = (ox, oy)
    except Exception:                                # a page that is not pdfplumber's: read where it stands
        pass
    return page


def _open_pdf(source):
    """A path, or a binary stream. The one place the PDF library is imported."""
    import logging as _logging

    import pdfplumber  # imported here so the pure functions need nothing

    _logging.getLogger("pdfminer").setLevel(_logging.ERROR)
    return pdfplumber.open(source)


#: the operators that only build a drawn path, with their numbers (m l c v y re h). A string, a hex string or an inline
#: picture is matched first and kept whole, so a number and a letter written inside one are never taken for an operator.
_PATH_OPERATORS = re.compile(
    rb"(\((?:[^()\\]|\\.|\((?:[^()\\]|\\.){0,4000}\)){0,4000}\)|<[^<>]{0,8000}>|\bBI\b.*?\bEI\b)"
    rb"|(?:[-+.\d]+\s+){2,6}(?:[mlcvy]|re)(?=\s)|(?<=\s)h(?=\s)", re.S)


def without_paths(data: bytes) -> bytes:
    """A content stream with its path-building operators taken out: what is left draws the same text. Everything else stays byte for byte: a space
    put after `<</MCID 0>` would part the `>>` that closes a dictionary, and the page would read as one with no words at all."""
    return _PATH_OPERATORS.sub(rb"\1", data)


def text_only(page):
    """`page` (pdfplumber) parsed WITHOUT building its drawn paths, for a reader that wants its characters and nothing
    else. A CAD sheet holds hundreds of thousands of paths and pdfplumber makes a dict of each before it can hand over
    one word; most of the parse is spent on their numbers, so those are taken out of the stream first. The characters
    are the same objects in the same order; the page's lines, curves and rects read empty, so never hand such a page to a
    reader of drawings."""
    if hasattr(page, "_layout") or hasattr(page, "_objects"):
        return page                                  # already parsed: nothing to save
    try:
        from pdfminer.pdfinterp import PDFPageInterpreter
        from pdfminer.pdftypes import PDFStream, stream_value
        from pdfplumber.page import PDFPageAggregatorWithMarkedContent

        class _NoPaths(PDFPageAggregatorWithMarkedContent):
            def paint_path(self, *a, **k):
                return None

        class _NoPathOperators(PDFPageInterpreter):          # the page's own stream and every form drawn from it
            def execute(self, streams):
                super().execute([PDFStream({}, without_paths(stream_value(s).get_data())) for s in streams])
        device = _NoPaths(page.pdf.rsrcmgr, pageno=page.page_number, laparams=page.pdf.laparams)
        _NoPathOperators(page.pdf.rsrcmgr, device).process_page(page.page_obj)
        page._layout = device.get_result()
    except Exception:                                # the ordinary parse says what is wrong with the page
        page.__dict__.pop("_layout", None)
    return page


def text_lines_at(pdf_path: str, page_number: int) -> List[Tuple[str, Tuple[float, float, float, float]]]:
    """page_layout_at's text lines and their boxes, and nothing else of the page."""
    with _open_pdf(pdf_path) as pdf:
        page = text_only(pdf.pages[page_number - 1])
        try:
            L = layout_from_dict(page_dict_from_chars(page.chars), width=float(page.width),
                                 height=float(page.height), page_number=page_number, tables=[])
        finally:
            page.close()
    return [(t, tuple(bb)) for b in L.get("blocks") or []
            for t, bb in zip(b.get("lines") or [], b.get("line_bboxes") or [])]


def page_facts(page, number: int, pdf_path: str = "") -> Dict[str, Any]:
    """What one OPEN page gives to the facts of its whole file (join_facts). A page whose text cannot be read gives
    none, and does not take the others with it. `block`: its words as lines, for the sheet number and title the sheet
    itself prints (lib.plan_title_block); None where the page would not read."""
    from lib import plan_outlined_sheet as _pos
    try:
        from_zero(page)
        L = layout_from_dict(page_dict_from_chars(page.chars), width=float(page.width),
                             height=float(page.height), page_number=number)
        _note_origin(L, page)
    except MemoryError:
        raise
    except Exception as e:                                              # noqa: BLE001
        logging.getLogger(__name__).warning("page %d of %s has no readable text: %r", number, pdf_path, e)
        return {"number": number, "text": "", "profile": None, "vocab": set(), "index": {}, "title": "", "origin": False,
                "titles": {}, "block": None}
    block = None
    try:
        from lib import plan_title_block as _ptb
        block = _ptb.page_text(page)
    except Exception as e:                                              # noqa: BLE001
        logging.getLogger(__name__).warning("title block: page %d of %s unread: %r", number, pdf_path, e)
    return {"number": number, "text": L["text"], "profile": file_sheet_profile([L]), "vocab": set(tag_vocabulary([L])),
            "index": drawing_list_index([L]), "title": title_region(L), "origin": bool(L.get("origin")),
            "titles": _pos.drawing_list_titles([L]), "block": block}


def page_facts_at(pdf_path: str, number: int) -> Dict[str, Any]:
    with _open_pdf(pdf_path) as pdf:
        page = pdf.pages[number - 1]
        try:
            return page_facts(page, number, pdf_path)
        finally:
            page.close()


def join_facts(facts: List[Dict[str, Any]], pdf_path: str = "") -> Dict[str, Any]:
    """The whole file's facts from its pages', in page order: the first page to name a thing keeps it."""
    title_prefixes: set = set()
    text_prefixes: set = set()
    vocab: set = set(SEED_TAGS)
    drawing_index: Dict[str, int] = {}
    drawing_titles: Dict[str, str] = {}
    profiles = [f["profile"] for f in facts if f["profile"]]
    for f in facts:
        title_prefixes |= set((f["profile"] or {}).get("title_prefixes") or ())
        text_prefixes |= set((f["profile"] or {}).get("text_prefixes") or ())
        vocab |= f["vocab"]
        for sid, n in f["index"].items():
            drawing_index.setdefault(sid, n)
        for sid, t in f["titles"].items():
            drawing_titles.setdefault(sid, t)
    try:
        from lib import plan_title_block as _ptb
        sheet_reads = _ptb.read_set([f["block"] for f in facts], drawing_titles)
    except Exception as e:                                              # noqa: BLE001
        logging.getLogger(__name__).warning("title block: %s unread: %r", pdf_path, e)
        sheet_reads = {}
    return {
        "page_count": len(facts),
        "texts": [f["text"] for f in facts],
        "profile": {"vector_pages": sum(p["vector_pages"] for p in profiles),
                    "title_id_pages": sum(p["title_id_pages"] for p in profiles),
                    "title_prefixes": sorted(title_prefixes), "text_prefixes": sorted(text_prefixes)},
        "tag_vocab": frozenset(vocab),
        "drawing_index": drawing_index,
        # The two facts lib.plan_outlined_sheet needs from the same pass: each page's title strip as
        # text (to know which pages the text left without a number) and the drawing list's titles.
        "title_texts": [f["title"] for f in facts],
        "origin_pages": [f["number"] for f in facts if f["origin"]],
        "drawing_titles": drawing_titles,
        "sheet_reads": sheet_reads,
    }


def file_context(pdf_path: str, opened=None) -> Dict[str, Any]:
    """Whole-file facts from a PDF on disk, one page parsed and released at a
    time. Tables are not read here (they are read per page at index time).

    THE FILE IS REOPENED FOR EVERY PAGE. Measured peak memory over the text
    pass, closing each page inside ONE open file vs reopening per page:
    588 Boyland SET_UPDATED 130 MB vs 22 MB, AR 391 MB vs 287 MB. pdfplumber
    keeps parser state across pages of an open document that page.close()
    does not release; reopening costs no measurable time."""
    facts: List[Dict[str, Any]] = []
    with _open_pdf(pdf_path) as pdf:
        count = len(pdf.pages)
    for i in range(1, count + 1):
        t0 = _time.monotonic()
        with _open_pdf(pdf_path) as pdf:
            page = pdf.pages[i - 1]
            try:
                facts.append(page_facts(page, i, pdf_path))
            finally:
                page.close()
        if opened is not None:
            opened(i, _time.monotonic() - t0)
    return join_facts(facts, pdf_path)


# ══════════════════════════════════════════════════════════════════════════
# A grid the text layer cannot read
# ══════════════════════════════════════════════════════════════════════════
#
# M-200.00 prints seven schedules and gives the text layer NOT ONE CHARACTER
# from any of them. It is not a scan — the page has 8,046 vector paths and no
# images. The mechanical engineer exports with text converted to curves, so
# every letterform is an outline and every character code is gone.
#
# The RULING LINES are ordinary strokes and they survive. Measured inside the
# PTAC schedule's box, 2026-09-16:
#
#     3,576 edges, 0 characters
#     horizontal: 6 rules of width 894pt, everything else <= 100pt
#     vertical:   2 outer edges 157pt tall, column rules at 44.9pt and 24.6pt,
#                 everything else <= 10pt
#
# A rule is LONG and a letter stroke is SHORT, and on this page that is a
# clean separation rather than a tuned one. pdfplumber's own `lines` strategy
# drowns in the glyph edges and reports a 3x4 table where a 6x16 is printed,
# which is why this does not just raise its tolerance.
#
# This function finds the RECTANGLES. It does not read anything: rendering and
# OCR live in lib/plan_ocr.py, and the split is deliberate — the geometry is
# exact and testable, the reading is not.

_RULE_MIN_H = 150.0     # pt: a row rule spans most of a schedule
_RULE_MIN_V = 20.0      # pt: a column rule spans at least the header band
_RULE_TOL = 1.5         # pt: two rules this close are one rule drawn twice


def _dedupe_rules(vals: List[float], tol: float = _RULE_TOL) -> List[float]:
    out: List[float] = []
    for v in sorted(vals):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def ruled_grids(page, min_rows: int = 2, min_cols: int = 3) -> List[Dict[str, Any]]:
    """Every ruled grid on the page, with the characters printed inside it.

    A grid with `chars` of 0 is a schedule the text layer cannot read. Nothing
    here decides what to do about that — `page_layout_at` marks them and the
    indexer decides whether OCR is available."""
    try:
        edges = page.edges
    except Exception:
        return []
    hs = [e for e in edges if e.get("orientation") == "h"
          and float(e.get("width") or 0) >= _RULE_MIN_H]
    if not hs:
        return []
    # Rules that share a span belong to the same table. Rounding to 5pt keeps
    # a table whose rules differ by a hairline together without merging two
    # tables that happen to sit in the same columns.
    spans: Dict[Tuple[int, int], List[Any]] = {}
    for e in hs:
        spans.setdefault((round(float(e["x0"]) / 5), round(float(e["x1"]) / 5)),
                         []).append(e)
    vs_all = [e for e in edges if e.get("orientation") == "v"
              and float(e.get("height") or 0) >= _RULE_MIN_V]
    out: List[Dict[str, Any]] = []
    for es in spans.values():
        rows = _dedupe_rules([float(e["top"]) for e in es])
        if len(rows) < min_rows + 1:
            continue
        x0 = min(float(e["x0"]) for e in es)
        x1 = max(float(e["x1"]) for e in es)
        y0, y1 = rows[0], rows[-1]
        cols = _dedupe_rules([float(e["x0"]) for e in vs_all
                              if x0 - 3 <= float(e["x0"]) <= x1 + 3
                              and float(e["top"]) >= y0 - 3
                              and float(e["bottom"]) <= y1 + 3])
        if len(cols) < min_cols + 1:
            continue
        chars = sum(1 for c in page.chars
                    if x0 <= float(c["x0"]) and float(c["x1"]) <= x1
                    and y0 <= float(c["top"]) and float(c["bottom"]) <= y1)
        out.append({"bbox": [x0, y0, x1, y1], "rows": rows, "cols": cols,
                    "chars": chars})
    # A grid that CONTAINS another is a border or a title block, not a
    # schedule. The sheet frame encloses everything and would otherwise be
    # reported as the biggest table on every page.
    leaves = []
    for g in out:
        gx0, gy0, gx1, gy1 = g["bbox"]
        if any(h is not g and gx0 <= h["bbox"][0] and h["bbox"][2] <= gx1
               and gy0 <= h["bbox"][1] and h["bbox"][3] <= gy1 for h in out):
            continue
        leaves.append(g)
    leaves.sort(key=lambda g: (g["bbox"][1], g["bbox"][0]))
    return leaves


def _note_origin(L: Dict[str, Any], page) -> None:
    """Record where the page's box starts when that is not (0, 0), and whether the layout's places still carry it."""
    ox, oy = page_origin(page)
    if ox or oy:
        L["origin"] = [ox, oy]
        L["from_zero"] = hasattr(page, "_moved_from")


def page_layout_at(pdf_path: str, page_number: int, with_tables: bool = True, first=None) -> Dict[str, Any]:
    """One page's full layout, tables included, from a PDF on disk. `first(page)` is called on the open page
    before anything else (lib.open_pages takes the file's facts from the same parse).

    `ocr_grids` are the ruled grids with no characters inside them — printed
    schedules the text layer cannot read. They carry rectangles only; nothing
    has been read off them yet."""
    with _open_pdf(pdf_path) as pdf:
        page = from_zero(pdf.pages[page_number - 1])
        try:
            if first is not None:
                first(page)
            tables: List[Dict[str, Any]] = []
            blind: List[Dict[str, Any]] = []
            if with_tables:
                try:
                    tables = tables_of(page)
                except Exception:
                    tables = []
                try:
                    blind = [g for g in ruled_grids(page) if g["chars"] == 0]
                except Exception:
                    blind = []
            L = layout_from_dict(page_dict_from_chars(page.chars), width=float(page.width),
                                 height=float(page.height), page_number=page_number,
                                 tables=tables)
            L["ocr_grids"] = blind
            _note_origin(L, page)
            # The drawn symbols, described once while the page is open. The
            # LEGEND is not known yet — fields_from_layout pairs these with it
            # — so this carries shapes and boxes and decides nothing.
            L["glyph_clusters"], L["mark_words"] = _glyph_inputs(page)
            return L
        finally:
            page.close()


def _glyph_inputs(page) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(clusters, short words). Both are what lib/plan_glyphs needs and neither
    means anything on its own. A page with no paths — a scan — yields nothing,
    which is how the 7 non-vector pages on this project opt out."""
    from lib import plan_glyphs
    try:
        clusters = plan_glyphs.describe_page(page)
    except Exception:
        return [], []
    if not clusters:
        return [], []
    words = []
    try:
        for w in page.extract_words():
            t = str(w.get("text") or "")
            # Only a mark can name a member, and a mark is short. Carrying the
            # whole page's words here would be most of the text layer again.
            if 0 < len(t) <= plan_glyphs.MEMBER_TEXT_MAX:
                words.append({"text": t, "x0": float(w["x0"]), "x1": float(w["x1"]),
                              "top": float(w["top"]), "bottom": float(w["bottom"])})
    except Exception:
        words = []
    return clusters, words


# ══════════════════════════════════════════════════════════════════════════
# Sheet ids and the title block
# ══════════════════════════════════════════════════════════════════════════

# 'S-001.00', 'A-500', 'SSP-004.00'. A hyphen or letter may not precede, so
# 'C-AJ-2086' (a UL system) yields nothing; digits may, because pypdf-style
# text glues a drawing-list index to the id ('2S-001.00GENERAL NOTES').
# ── WHAT A SHEET NUMBER LOOKS LIKE, IN ONE PLACE ──────────────────────────
#
# This required a DASH and exactly THREE digits, so it could not see the
# dotted scheme `A.0.1` that ordinary NYC architectural sets use. The cost was
# not a missed id: `588 THOMAS BOYLAND ST SET_UPDATED .pdf` numbers all 44 of
# its pages A.0.1 through A.1.7, none of them matched, the file therefore
# looked like a set with no sheet numbers, `looks_combined` fired, and the
# whole file was SKIPPED as a duplicate of the AR sets. The ceiling heights
# printed on its sections reached nothing.
#
# THE RULE IS STRUCTURAL, not a list of schemes: letters, a separator, then
# digit groups. The leading letter is what does the work — it excludes the
# code citations (110.3.4), phone numbers (212-961), zoning figures (1704.13)
# and dates (08-24) that share the shape and are NOT sheet numbers.
#
# A TRAILING REVISION LETTER (`A-101A`) is admitted because the validator
# already claimed to accept one; the finder could not see it, which is the
# same disagreement in miniature. Reconciled rather than left split.
#
# NOT WIDENED SPECULATIVELY. `A101`, with no separator at all, does not appear
# in any set here; it is left out rather than guessed at. See the validator
# below, which used to accept it and no longer does.
SHEET_ID_RE = re.compile(
    r"(?<![A-Z\-.])("
    # DASHED, unchanged in what it accepts: three digits, an optional .DD,
    # an optional revision letter. The `.DD|(?!\d)` alternation is load
    # bearing and is why it is not written as `(?:\.\d{2})?` — the sheet id
    # arrives GLUED to its page count ('A-500.0024 OF 31') and to its drawing
    # list index ('2S-001.00GENERAL NOTES'), so the decimal must be preferred
    # without a trailing constraint that the glue would fail.
        # The revision letter belongs to the BASE number (A-101A), never
    # after a decimal, and scoping it that way is also what stops it
    # eating the G of a glued "S-001.00GENERAL NOTES".
    r"[A-Z]{1,3}-\d{3}(?:\.\d{2}|[A-Z]?(?!\d))"
    r"|"
    # DOTTED. At least two groups, so `A.1` in prose is not an id.
    r"[A-Z]{1,3}\.\d{1,2}(?:\.\d{1,2})+"
    r")")
_TITLE_WORDS = re.compile(
    r"\b(SHEET|DRAWING|TITLE|SCALE|DATE|PROJECT|DRAWN|CHECKED|SEAL|JOB|REVISION|ISSUE|DWG)\b",
    re.I)


#: a dotted text of a sheet number's shape that says something else: a height ("EL.30.27"), a date ("DEC.12.24"), a paragraph
#: of a code ("SEC.4.13"), a revision or a lot. An electrical sheet "EL-101.00" has a dash and is not one of them.
_NEVER_A_SHEET = re.compile(
    r"^(?:EL|ELV|LEV|LVL|TOS|TOW|TOC|BOS|BOT|TOP|INV|AFF|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC|"
    r"SEC|ART|PAR|FIG|TAB|TBL|REV|VER|NO|NOS|LOT|BLK|BIN|TEL|FAX|EXT|ZR|APT|QTY|DIA|DIM|MAX|MIN|TYP|REF|EQ)\.")


def names_no_sheet(text: str) -> bool:
    """A text of a sheet number's shape that is known to be a height, a date or a paragraph of a code."""
    return bool(_NEVER_A_SHEET.match(text))


def sheet_ids(text: str) -> List[str]:
    seen: List[str] = []
    for m in SHEET_ID_RE.finditer((text or "").upper()):
        if m.group(1) not in seen and not names_no_sheet(m.group(1)):
            seen.append(m.group(1))
    return seen


def title_region(layout: Dict[str, Any], cap: int = 3000, own: Optional[str] = None) -> str:
    """The edge strip that reads most like a title block. Pages arrive rotated
    either way, so all four edges are scored rather than assuming the right.
    `own`: the sheet's number where it is proven (own_numbers); an edge that
    does not print it is not the title block's when another edge does."""
    W, H = layout.get("width") or 0, layout.get("height") or 0
    blocks = layout.get("blocks") or []
    if not (W and H and blocks):
        return ""
    # A PAGE WHOSE BOX DOES NOT START AT (0, 0) -- Baily's AR.pdf: mediabox
    # (-1296, 864, 1296, 2592) -- has every character reported that far from
    # the origin, so its title block sat at x=2445,y=1641 as 1149,2505: below the
    # bottom of the page, in no edge strip at all, and the strip that "won"
    # was whatever plan text lay near an edge. 13 of that file's 35 sheets
    # were left without a number. `origin` is set by page_layout_at only when
    # it is not (0, 0), so every other page reads exactly as before.
    ox, oy = (0.0, 0.0) if layout.get("from_zero") else layout.get("origin") or (0.0, 0.0)
    if ox or oy:
        blocks = [dict(b, bbox=[b["bbox"][0] - ox, b["bbox"][1] - oy,
                                b["bbox"][2] - ox, b["bbox"][3] - oy]) for b in blocks]
    strips = {
        "right": [b for b in blocks if b["bbox"][0] >= 0.8 * W],
        "left": [b for b in blocks if b["bbox"][2] <= 0.2 * W],
        "bottom": [b for b in blocks if b["bbox"][1] >= 0.85 * H],
        "top": [b for b in blocks if b["bbox"][3] <= 0.15 * H],
    }
    # A decimal sheet id outranks title words. Measured on S-001.00: the strip
    # holding its general notes says SHEET and DRAWING more often than the
    # title block does, and cites S-400/S-401 — scoring words first picked it.
    best, best_score = "", (-1, -1)
    texts = []
    for bl in strips.values():
        text = "\n".join(b["text"] for b in bl)
        texts.append((bl, text))
        score = (sum(1 for i in sheet_ids(text) if "." in i), len(_TITLE_WORDS.findall(text)))
        if bl and score > best_score:
            best, best_score = text, score
    # A DRAWING LIST ON THE SAME PAGE OUTRANKS THE TITLE BLOCK BY COUNT. Sheet 1
    # of a set often prints the whole list along an edge -- five to nine
    # decimal ids -- while the real title block carries one. Counting ids
    # picked the list, and the id printed just before a stray 'n OF m' in it
    # (the NEXT sheet's) was filed as this sheet's number: M-100.00 as M-200.00.
    # So when the winner is list-shaped (two or more distinct decimal ids), a
    # strip that is title-block-shaped -- exactly one distinct decimal id and a
    # printed 'DRAWING NO' / 'SHEET NO' / '... TITLE' caption -- and whose id
    # IS one of the list's, is the page's own title block, and it wins. A list
    # that does not name that id, a strip with no caption, and a title block
    # with two ids all keep the scoring above.
    win_ids = {i for i in sheet_ids(best) if "." in i}
    if len(win_ids) >= 2:
        listed = []
        for bl, text in texts:
            if not bl or text is best:
                continue
            dec = {i for i in sheet_ids(text) if "." in i}
            if len(dec) == 1 and dec <= win_ids and _TITLE_CAPTION.search(text):
                listed.append((len(_TITLE_WORDS.findall(text)), text, dec))
        if listed and len({next(iter(d)) for _, _, d in listed}) == 1:
            best = max(listed, key=lambda o: o[0])[1]
    if own and own not in _own_ids(best[:cap]):
        having = [t for bl, t in texts if bl and own in _own_ids(t[:cap])]
        if having:
            best = max(having, key=lambda t: len(_TITLE_WORDS.findall(t)))
    return best[:cap]


def _own_ids(text: str) -> set:
    """sheet_ids, and a number of two trades by its whole name."""
    return set(sheet_ids(text)) | {m.group(0) for m in _MENTION.finditer((text or "").upper())}


# What a real title block prints beside its number. A drawing list prints ids
# and names; only a title block captions the box the number sits in.
_TITLE_CAPTION = re.compile(
    r"\b(?:DRAWING|SHEET|DWG)\s*(?:NO|NUMBER|#)\b|\b(?:DRAWING|SHEET)\s+TITLE\b", re.I)


# A SHEET'S PLACE IN ITS OWN SET, printed in the title block: '16 OF 31'.
# Two numbers that claim the same place are the same sheet — A-105.00 in the
# June owners set and A-105.01 in the August reissue both read '16 OF 31'.
# NOT THE TAIL OF THE SHEET NUMBER. The plumbing set prints
# 'P-202.00 of 19' — the number, then how many sheets there are, with no
# index at all. Without the dot in this lookbehind the '00' of P-202.00
# reads as position zero, and the id found in front of it is 'P-202'.
_SHEET_POSITION_RE = re.compile(r"(?<![\d.])(\d{1,3})\s*OF\s*(\d{1,3})(?!\d)", re.I)

# What a sheet number looks like. Everything else in a project's files — a
# DOB form numbered 'Page 2 of 2', a survey numbered '0', an attachment
# numbered 'F' — is a document, not a drawing.
# THE VALIDATOR ACCEPTS EXACTLY WHAT THE FINDER FINDS, which it did not
# before. With `-?` optional and up to four letters it also accepted `IIA1`
# (a construction class), `R19` and `R11.5` (insulation values), `I1` and `P5`
# — none of them sheet numbers, all of them printed in title blocks. A finder
# too narrow and a validator too broad fail in opposite directions, and the
# gap between them is where `F`, `1` and `PAGE 2 OF 2` became sheet numbers.
#
# MEASURED BEFORE CHANGING, against all 173 sheet numbers the corpus holds:
# zero become unfindable, zero become invalid. The six shapes above stop being
# accepted, and `A.0.1` starts being both found and valid.
#: 'SP/SD-002.00': two trades on one sheet. The same closed list as plan_sheet_roles.TWO_TRADES (this module imports nothing of it)
_TWO_TRADES = r"(?:SP|SD|FP|FA|PL|ME|MH|EL|ST|AR)"
_SHEET_NUMBER_RE = re.compile(
    r"^(?:(?:" + _TWO_TRADES + r"/" + _TWO_TRADES + r"|[A-Z]{1,3})-\d{3}(?:\.\d{2}|[A-Z]?)"
    r"|[A-Z]{1,3}\.\d{1,2}(?:\.\d{1,2})+)$")


def _position_match(text: str):
    """The '16 OF 31' match, once it makes sense as a place in a set."""
    for m in _SHEET_POSITION_RE.finditer(text or ""):
        n, of = int(m.group(1)), int(m.group(2))
        if 0 < n <= of:
            return m
    return None


# ── WHICH FILING THIS SHEET BELONGS TO ────────────────────────────────────
#
# Measured on 588 Boyland: the title blocks carry NO document type and NO
# approval status. 'ISSUED FOR', 'PAA', 'FOR FILING', 'NOT FOR CONSTRUCTION'
# and 'PRELIMINARY' appear on zero pages. "PE'S APPROVAL" and "SEAL AND
# SIGNATURE" are printed CAPTIONS beside empty boxes — on 43 pages the text
# immediately after "DRAWING BY" is literally "SEAL AND SIGNATURE".
#
# What they do carry is the DOB job number with its filing suffix, and it
# varies by file along exactly the axis that matters:
#
#   AR - 3.28.25   I1      Owners set     I1      ST   S2
#   PL - 6.29.26   S5      MH - 7.2.26    S6      SP   S7
#   AR - 8.18.26   P5   <- the .01 reissue is a different filing class
#
# dob_logs already tracks these same identifiers (raw_dob_id B01141294-P8,
# signal_kind filing_pending), which is why APPROVAL STATUS IS NOT STORED
# HERE: it changes without the drawing changing, and a status frozen at index
# time is a lie with a date on it. The filing id is the join.
_FILING_RE = re.compile(r"\b(B\d{6,9})\s*-\s*([A-Z]{1,2}\d{1,3})\b", re.I)
_ISSUE_RE = re.compile(
    r"DATE\s+ISSUE\s+OR\s+REVISION\s+(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})", re.I)
# I = initial filing, S = a subsequent filing, P = a post-approval amendment.
# Derived, never read: no sheet prints these words.
_FILING_KIND = {"I": "initial", "S": "subsequent", "P": "post_approval_amendment"}


def filing_id(text: str) -> Optional[str]:
    """'B01141294-P5', or None. Seven of sixteen files on this project carry
    none at all, and that absence is itself an authority signal."""
    m = _FILING_RE.search(text or "")
    return f"{m.group(1).upper()}-{m.group(2).upper()}" if m else None


def document_type(filing: Optional[str], file_name: str = "") -> Optional[str]:
    """Derived from the filing suffix, plus the one thing a name can say."""
    if re.search(r"\bAS[\s_-]?BUILT\b", file_name or "", re.I):
        return "as_built"
    if not filing:
        return None
    suffix = filing.rsplit("-", 1)[-1]
    return _FILING_KIND.get(suffix[:1].upper())


def issue_date(text: str) -> Optional[str]:
    """The date beside 'DATE ISSUE OR REVISION'. Cleaner than the file name's:
    AR - 3.28.25.pdf prints 2/27/2025."""
    m = _ISSUE_RE.search(re.sub(r"\s+", " ", text or ""))
    return m.group(1) if m else None


def sheet_position(text: str) -> Optional[Tuple[int, int]]:
    """'16 OF 31' -> (16, 31), or None when the title block does not say."""
    m = _position_match(text)
    return (int(m.group(1)), int(m.group(2))) if m else None


def looks_like_a_sheet_number(value: Optional[str]) -> bool:
    v = re.sub(r"\s+", "", (value or "")).upper()
    return bool(_SHEET_NUMBER_RE.fullmatch(v)) and not names_no_sheet(v)


# ── THE NUMBER A SHEET PRINTS FOR ITSELF ──────────────────────────────────
#
# title_region picks the page edge with the most sheet numbers on it. Where a plan's section marks stand along one edge, that
# is the edge that names OTHER sheets: three floor plans that print A-101.00, A-102.00 and A-104.00 were all filed as the
# section sheet their marks point at, because only wrong numbers were offered.
#
# A drafter prints a sheet's own number LARGE, alone, near an edge, inside the title block; a mark that points at another
# sheet is small. So a number is proven by
#   size:  alone on its line, near an edge, beside title-block words, and OWN_NUMBER_RATIO x every other sheet number printed;
#   place: alone where the other sheets of the file have theirs proven, about as large, and none printed clearly larger.
# LARGE IS NOT ENOUGH: a title block also prints the sheet it refers to, replaces or was copied from, and can print that one
# larger than its own. So nothing is proven where
#   - another sheet's number stands alone in a title block of the page too (a list of drawings in the running text is none);
#   - words beside the number say it is another sheet's (REFERENCE, SEE, SUPERSEDES, MATCH LINE, CONT. ON ...);
#   - something of a sheet number's look that is no number this app knows ("A101", "A-1", "1/A-101") stands there. Two or three
#     characters ("R-2", "W15") are a door, a wall or a zone as often: they say nothing where they are small and the page's number
#     stands in the cell the other sheets have theirs in;
#   - the same number is proven for two pages of the file: neither has it;
#   - the model read another number off the sheet (plan_extract).
# Anything that is not proven is numbered as it was before, and where something stood in the way the number is not sure. Whatever
# number a page is stored under is looked at once more (number_doubt): against what stands in its title block, and against the
# proven numbers of the file, which run in order and are of one trade.
# Nothing is ever put together that is not printed: a number set in two pieces ("A-" over "101.00") is read only when the
# pieces are set as one.

OWN_NUMBER_RATIO = 1.5      # x the largest other sheet number on the page, and x its running text
_OWN_EDGE = 0.2             # of the page: a title block runs along an edge
_OWN_PLACE = 0.035          # of the page: the same cell on another sheet
_OWN_PLACE_PAGES = 3        # sheets that must have theirs in a cell before it proves another
_OWN_CLEARLY = 1.2          # x: another number this much larger, and the cell proves nothing
_OWN_LINE = re.compile(
    r"(?:(?:SHEET|DRAWING|DWG)\.?(?:NO|NUMBER|NUM|#)?[.:]*)?"
    r"((?:" + _TWO_TRADES + r"/" + _TWO_TRADES + r"|[A-Z]{1,3})-\d{3}(?:\.\d{2}|[A-Z]?)|[A-Z]{1,3}\.\d{1,2}(?:\.\d{1,2})+)")
_OWN_POSITION = re.compile(r"(?:\s+|(?<=\.\d\d))\(?(?:\d{1,3}\s*)?OF\s*\d{1,3}\)?\s*$")     # " 3 OF 12"; glued only to ".00"
_MENTION = re.compile(r"(?<![A-Z\-./])" + _TWO_TRADES + r"/" + _TWO_TRADES + r"-\d{3}(?:\.\d{2}|[A-Z]?(?!\d))|" + SHEET_ID_RE.pattern)
_PIECE_HEAD = re.compile(r"(?:" + _TWO_TRADES + r"/)?[A-Z]{1,3}[-.]?|[A-Z]{1,3}-\d{3}\.?|[A-Z]{1,3}\.\d{1,2}\.?")
_PIECE_TAIL = re.compile(r"[-.]?\d{1,3}(?:\.\d{1,2})*[A-Z]?")
#: words beside a number that say it is another sheet's
_ANOTHERS = re.compile(
    r"\b(?:REFERENCES?|REFER(?:RED)?|REF|SEE|SUPERSED(?:ES?|ED|ING)|REPLAC(?:ES?|ED|ING|EMENT)|REVISES|VOIDS?|FORMERLY|PREVIOUS(?:LY)?|"
    r"REVISING|AMEND(?:S|ED|ING|MENTS?)?|ISSUED\s+(?:TOGETHER\s+|ALONG\s+)?WITH|(?:READ|USED?)\s+(?:TOGETHER\s+|ALONG\s+)?WITH|IN\s+CONJUNCTION|"
    r"ACCOMPAN(?:Y|IES|IED|YING)|SUPPLEMENT(?:S|ED|ING|AL|ARY)?|ADDEND(?:UM|A)|ATTACH(?:ED|MENT)|MODIF(?:Y|IES|YING)|CORRECT(?:S|ING)|CLARIF(?:Y|IES|YING)|"
    r"CANCEL(?:S|L?ED|L?ING)|WITHDRAWS|DELETES|CHANGES|IN\s+(?:LIEU|PLACE)\s+OF|INSTEAD\s+OF|PART\s+OF|COORDINATED?\s+WITH|RELATED|ASSOCIATED|COMPANION|"
    r"ORIGINALLY|EXCERPTS?|EXTRACT(?:ED|S)?|ADJACENT|ADJOINING|(?:NEXT|PRIOR|LAST|OLD|EARLIER|OTHER)\s+(?:SHEET|DRAWING|DWG)|"
    r"MATCH\s*-?\s*LINES?|CONT(?:INUED|INUES|INUATION|'?D)?\b\.?\s*(?:ON|FROM|AT)|CONTINUED|CONT'?D|COPIED|COPY\s+OF|BASED\s+ON|"
    r"BACKGROUND|OVERLAY|(?:FOR|FROM|ON|AT|TO|PER)\s+(?:SHEET|DRAWING|DWG)S?|ALSO)\b")
#: what looks like a sheet's number and is none this app knows: "A101", "A1.01", "A-1", "A-101.1", "A-1001", "SK-1", "1/A-101"
_OTHER_SHAPE = re.compile(
    r"(?:(?:SHEET|DRAWING|DWG)\.?(?:NO|NUMBER|NUM|#)?[.:]*)?"
    r"(?:[A-Z]{1,2}/|\d{1,2}/)?[A-Z]{1,4}[-.]?\d{1,4}(?:[-.]\d{1,3}){0,3}[A-Z]?(?:\(?(?:\d{1,3})?OF\d{1,3}\)?)?")
#: "ALT-1" (the kind of job), "PAGE 10 OF 16", "PHASE 2": of that look and never a sheet's number
_NEVER_ONE = re.compile(r"(?:ALT|NB|PAGE|PG|REV|NO|LOT|BLK|BIN|APT|UNIT|TYPE|LEV|LVL|FL|PH|OF)[-.]?\d")
_LABELLED = re.compile(r"\b(?:SHEET|DRAWING|DWG)\.?\s*(?:NO|NUMBER|NUM|#)[.:\s]*$")
_OTHER_AS_LARGE = 0.65      # x: an unknown number this much of a sheet's size may be the sheet's own (a door or room tag is smaller)
#: ... and one written so is no door, wall or zone: three digits, two groups of them, or a detail's number before it
_SHEET_SHAPE = re.compile(r"[A-Z0-9]{1,2}/.+|[A-Z]{1,4}[-.]?(?:\d{3,4}|\d{1,3}(?:[-.]\d{1,3})+)[A-Z]?")
#: "A-1", no larger than the running text: a sheet's number only where nothing better says what the page's number is
_SHORT_SHEET = re.compile(r"[AMPSE]-\d{1,2}")
_LISTED = 3                 # numbers one under the other in the running text: a list of drawings
_LIST_TEXT = 1.35           # x the running text: the letters of such a list, and of the marks of a drawing
_MARKS_OWN = re.compile(r"[A-Z]?\d{1,2}[A-Z]?|[A-Z](?:-[A-Z])?")     # what a section mark holds beside the sheet: "3", "7C", "B-B"


def one_trade(number: Any) -> str:
    """"SP/SD-002.00" as "SD-002.00", which is how other sheets and earlier issues write the same sheet. Any other number as it is."""
    return re.sub(r"^\s*" + _TWO_TRADES + r"/(?=" + _TWO_TRADES + r"-\d)", "", str(number or ""), flags=re.I)


#: Put before the letters in a pattern that looks for a sheet's number in a sentence, it takes in the first trade of a sheet
#: of two ("SP/" of "SP/SD-004.00"): without it the number is found from "SD" on and the "SP/" is left behind.
SHEET_LEAD = r"(?:" + _TWO_TRADES + r"/(?=" + _TWO_TRADES + r"-?\d))?"


def sheet_letters(number: Any) -> str:
    """The letters a sheet's number starts with, which say whose sheet it is; of two trades those that stand at the number:
    "SP/SD-004.00" is "SD", as the same sheet stored as "SD-004.00" is."""
    return re.match(r"[A-Z]*", one_trade(number).strip().upper()).group(0)


def sheet_pattern(number: Any, dash: str = "-") -> str:
    """A regular expression for the stored numbers a person means by `number`: "SD-002", "SP-002" and "SP/SD-002" are one
    sheet; any other number is itself."""
    n = one_trade(number)
    m = re.match(r"(" + _TWO_TRADES + r")-(\d.*)$", n, re.I)
    if not m:
        return re.escape(n).replace(r"\-", "-").replace("-", dash)
    rest = dash + re.escape(m.group(2))
    return rf"(?:(?:{_TWO_TRADES}/)?{m.group(1)}{rest}|{m.group(1)}/{_TWO_TRADES}{rest})"


def _own_line(text: str) -> Optional[str]:
    """The sheet number a line of a title block is: alone, or with its own label or "16 OF 31"."""
    t = (text or "").upper()
    m = _OWN_LINE.fullmatch(re.sub(r"\s+", "", _OWN_POSITION.sub("", t)))
    if m and "-" not in m.group(1) and re.search(r"\d\s*OF\b", t) and not re.search(r"\d\s+\(?\d{1,3}\s*OF\b", t):
        return None                                     # "A.0.13 OF 12": A.0.1 and 3 of 12, or A.0.13
    return m.group(1) if m and not names_no_sheet(m.group(1)) else None


def _same_sheet(a: str, b: str) -> bool:
    """"A-101" is A-101.00 written short."""
    return a == b or a.split(".")[0] == b.split(".")[0] and "-" in a and "-" in b and ("." not in a or "." not in b)


def _set_together(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """`b` goes on from `a` as one text: next to it on its line, or right under it, in one size."""
    big = max(a["size"], b["size"])
    if a["dir"] != b["dir"] or min(a["size"], b["size"]) < 0.6 * big:
        return False
    beside = abs((a["v0"] + a["v1"]) - (b["v0"] + b["v1"])) <= 0.5 * big and -0.2 * big <= b["u0"] - a["u1"] <= 0.8 * big
    under = (-0.4 * big <= b["v0"] - a["v1"] <= 0.5 * big and min(a["size"], b["size"]) >= 0.9 * big
             and abs((a["u0"] + a["u1"]) - (b["u0"] + b["u1"])) <= 1.0 * big)
    return beside or under


def printed_numbers(page: Dict[str, Any]) -> Dict[str, Any]:
    """Every sheet number one page prints, from its lines (plan_title_block.page_text): {"text": the size of its running text,
    "numbers": [{"n", "size", "x", "y" (of the page, 0..1), "alone", "titled", "said", "worded", "drawn"}], "others": [the same, of what
    looks like a sheet's number and is none the app knows]}. `alone`: it is the whole of its line and no mark's; `titled`:
    title-block words stand round it; `said`: words beside it say it is another sheet's (`worded`: also where no title-block words stand round it); `drawn`: it belongs to the drawing or
    to a list of drawings, not to a title block."""
    W, H, lines = page.get("w") or 0, page.get("h") or 0, page.get("lines") or []
    out: List[Dict[str, Any]] = []
    if not (W and H and lines):
        return {"text": 0.0, "numbers": out, "others": []}
    span, words = min(W, H), float(median([ln["size"] for ln in lines]))
    squashed = [re.sub(r"\s+", "", ln["text"]).upper() for ln in lines]
    tails = [(j, t) for j, t in enumerate(squashed) if len(t) <= 9 and _PIECE_TAIL.fullmatch(t)]
    digits = [ln for ln, t in zip(lines, squashed) if re.fullmatch(r"[A-Z]?\d{1,2}|[A-Z]", t)]
    captions = [((o["box"][0] + o["box"][2]) / 2, (o["box"][1] + o["box"][3]) / 2, {w.upper() for w in _TITLE_WORDS.findall(o["text"])})
                for o in lines if _TITLE_WORDS.search(o["text"])]
    anothers = [ln for ln in lines if _ANOTHERS.search(ln["text"].upper())]

    def said(ln, size):
        """The words stand over the number, under it or before it, with no more than a line of theirs between."""
        for o in anothers:
            if o is ln:
                return True
            if o["dir"] != ln["dir"]:
                continue
            beside = min(o["v1"], ln["v1"]) > max(o["v0"], ln["v0"]) and -o["size"] <= ln["u0"] - o["u1"] <= 3 * o["size"]
            stacked = min(o["u1"], ln["u1"]) > max(o["u0"], ln["u0"]) and max(ln["v0"] - o["v1"], o["v0"] - ln["v1"]) <= 1.5 * o["size"]
            if beside or stacked:
                return True
        return False

    def in_the_drawing(ln, box, size):
        """A number no title block stands round; or one no larger than the running text that a mark of the drawing holds: the mark's
        own short number is beside it or under it."""
        text = ln["text"].strip().upper()
        if re.match(r"(?:SHEET|DRAWING|DWG)\b", text):
            return False
        small, x, y = size <= _LIST_TEXT * words, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        if len(set().union(*(w for cx, cy, w in captions if max(abs(cx - x), abs(cy - y)) <= (0.2 if small else 0.3) * span))) < 2:
            return True
        near = [o for o in lines if o is not ln and max(o["box"][0] - box[2], box[0] - o["box"][2], o["box"][1] - box[3], box[1] - o["box"][3]) <= 2 * size]
        return small and any(_MARKS_OWN.fullmatch(o["text"].strip().upper()) for o in near) and not any(_TITLE_CAPTION.search(o["text"]) for o in near)

    def add(n, ln, box, size, alone, out=out):
        x, y = (box[0] + box[2]) / 2 / W, (box[1] + box[3]) / 2 / H
        if alone:
            # a section mark: its own short number stands right over the sheet's, in one circle
            alone = not any(o is not ln and o["dir"] == ln["dir"]
                            and -0.4 * size <= ln["v0"] - o["v1"] <= 1.2 * size and o["size"] >= 0.6 * size
                            and abs((o["u0"] + o["u1"]) - (ln["u0"] + ln["u1"])) <= 1.2 * size for o in digits)
        # a title block is a column or a band along an edge
        titled = alone and len(set().union(*(w for cx, cy, w in captions if min(abs(cx - x * W), abs(cy - y * H)) <= 0.12 * span
                                             and max(abs(cx - x * W), abs(cy - y * H)) <= 0.6 * span))) >= 2
        words_say = said(ln, size) if alone else bool(_ANOTHERS.search(ln["text"].upper()))
        out.append({"n": n, "size": float(size), "x": x, "y": y, "alone": bool(alone), "titled": bool(titled), "worded": words_say,
                    "said": bool(titled and alone and words_say), "drawn": bool(titled and in_the_drawing(ln, box, size))})

    taken = set()
    for i, a in enumerate(lines):
        # set in two pieces, neither of them a number
        head = squashed[i]
        if a["size"] < 1.2 * words or len(head) > 9 or not _PIECE_HEAD.fullmatch(head):
            continue                                                    # a sheet's own number is larger than its text
        for j, tail in tails:
            b = lines[j]
            if i == j or j in taken or not _set_together(a, b):
                continue
            n = _own_line(head + tail)
            if n and n != _own_line(head):
                taken |= {i, j}
                add(n, a, (min(a["box"][0], b["box"][0]), min(a["box"][1], b["box"][1]),
                           max(a["box"][2], b["box"][2]), max(a["box"][3], b["box"][3])), max(a["size"], b["size"]), True)
                break
    for i, ln in enumerate(lines):
        if i in taken:
            continue
        n = _own_line(ln["text"])
        if n:
            add(n, ln, ln["box"], ln["size"], True)
            continue
        for m in _MENTION.finditer(ln["text"].upper()):
            if not names_no_sheet(m.group(0)):
                # "SHEET NO. A-101.00 REV 2" says what the sheet is, whatever else its line holds
                own = bool(_LABELLED.search(ln["text"].upper()[:m.start()])) and not _ANOTHERS.search(ln["text"].upper())
                add(m.group(0), ln, ln["box"], ln["size"], own)
    others: List[Dict[str, Any]] = []
    for i, ln in enumerate(lines):
        plain = re.sub(r"\s*([-./])\s*", r"\1", ln["text"].strip().upper())
        if i not in taken and (ln["size"] >= 1.2 * words or _SHEET_SHAPE.fullmatch(plain) or _SHORT_SHEET.fullmatch(plain)) and len(squashed[i]) <= 24 and not _own_line(ln["text"]) \
                and _OTHER_SHAPE.fullmatch(squashed[i]) and not names_no_sheet(squashed[i]) and not _NEVER_ONE.match(squashed[i]):
            add(squashed[i], ln, ln["box"], ln["size"], True, others)
    small = [o for o in out if o["alone"] and o["size"] <= _LIST_TEXT * words]
    for o in small:
        along = [q["n"] for q in small if abs(q["size"] - o["size"]) <= 0.1 * o["size"]
                 and min(abs(q["x"] - o["x"]) * W, abs(q["y"] - o["y"]) * H) <= o["size"]]
        # a list of drawings, or one sheet pointed at again and again
        o["drawn"] = o["drawn"] or len({one_trade(n) for n in along}) >= _LISTED or sum(q["n"] == o["n"] for q in small) >= _LISTED
    return {"text": words, "numbers": out, "others": others}


def _largest(numbers: Sequence[Dict[str, Any]], besides: str) -> float:
    return max((o["size"] for o in numbers if not _same_sheet(o["n"], besides)), default=0.0)


def another_is_read(model_value: Any, own: str, text: str) -> Optional[bool]:
    """Whether the model read another sheet's number than `own` off the page: None if not, else whether the page prints it in its
    text (a number drawn as lines is on the sheet and not in its text)."""
    v = re.sub(r"\s+", "", str(model_value or "")).upper()
    if not _OTHER_SHAPE.fullmatch(v) or _same_sheet(one_trade(v), one_trade(own)):
        return None
    return bool(re.search(r"(?<![A-Z0-9])" + r"\s*".join(map(re.escape, v)) + r"(?!\d)", (text or "").upper()))


def _near_an_edge(o: Dict[str, Any]) -> bool:
    return min(o["x"], 1 - o["x"], o["y"], 1 - o["y"]) <= _OWN_EDGE


def _strangers(found: Dict[str, Any], size: Optional[float] = None) -> List[str]:
    """What a title block of the page prints that looks like a sheet's number and is none this app knows. `size`: the number of the
    page is proven, or stands where the other sheets have theirs, this large; a small "R-2" says nothing against it, nor does what
    is no larger than the running text (a code's section, "ZR 23-22")."""
    return list(dict.fromkeys(
        re.sub(r"^(?:SHEET|DRAWING|DWG)\.?(?:NO|NUMBER|NUM|#)?[.:]*(?=.*\d)|\(?\d*OF\d+\)?$", "", o["n"])
        for o in sorted(found.get("others") or [], key=lambda o: -o["size"]) if o["alone"] and o["titled"] and not o["drawn"] and _near_an_edge(o)
        and (size is None or o["size"] >= _OTHER_AS_LARGE * size or o["size"] >= 1.2 * found["text"] and _SHEET_SHAPE.fullmatch(o["n"]))))


def _contested(found: Dict[str, Any], own: Dict[str, Any]) -> bool:
    """Whether something on the page stands in the way of `own` being the sheet's number."""
    return (own["drawn"] or any(o["said"] for o in found["numbers"] if o["alone"] and _same_sheet(o["n"], own["n"]) and o["size"] >= 0.8 * own["size"])
            or any(o["alone"] and o["titled"] and not o["drawn"] and _near_an_edge(o) and not _same_sheet(o["n"], own["n"]) for o in found["numbers"])
            or bool(_strangers(found, own["size"])))


def _own_by_size(found: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The number that is by far the largest one page prints in a title block (see above), or None."""
    got = [o for o in found["numbers"] if o["alone"] and o["titled"] and _near_an_edge(o)]
    if not got:
        return None
    # the longest writing of the largest: "A-101.00" before "A-101"
    best = max(got, key=lambda o: (round(o["size"], 1), len(o["n"])))
    rest = max(_largest(found["numbers"], best["n"]), found["text"])
    return dict(best, how="size") if best["size"] >= OWN_NUMBER_RATIO * rest else None


#: why a page is not sure of its number, as lib.plan_set_health says it after "..., and that is not sure: "
SEVERAL_NUMBERS = "the page prints several sheet numbers and none of them is clearly its own"
ONE_NUMBER_TWICE = "the number that stands out on it stands out on another page of the same file too"


def own_numbers(pages: Sequence[Optional[Dict[str, Any]]], unsure: Optional[Dict[int, str]] = None) -> Dict[int, Dict[str, Any]]:
    """{page number (1-based): {"n", "how": "size" | "place", ...}} for the pages of one file (printed_numbers each, None for a
    page that did not read). A page that proves none is not in it; `unsure` is given the pages where something stood in the way,
    with the reason."""
    unsure = {} if unsure is None else unsure
    sized = {}
    for i, p in enumerate(pages, 1):
        got = _own_by_size(p) if p else None
        if got and _contested(p, got):
            unsure[i] = SEVERAL_NUMBERS
        elif got:
            sized[i] = got

    def at(o, c):
        return abs(o["x"] - c["x"]) <= _OWN_PLACE and abs(o["y"] - c["y"]) <= _OWN_PLACE and 0.8 <= o["size"] / c["size"] <= 1.25

    cells = []
    for c in sized.values():
        ns = {o["n"] for o in sized.values() if at(o, c)}
        if len(ns) >= _OWN_PLACE_PAGES:
            cells.append((len(ns), c))
    # nearly every sheet of the file has its number in one cell: a large number elsewhere is not a sheet's own
    home = max(cells, key=lambda t: t[0], default=None)
    out = {i: o for i, o in sized.items() if not home or home[0] < 0.6 * len(sized) or any(at(o, c) for _k, c in cells)}
    for i, p in enumerate(pages, 1):
        if not p or i in out or i in unsure or not cells:
            continue
        here = [o for o in p["numbers"] if o["alone"] and any(at(o, c) for _k, c in cells)]
        if len({o["n"] for o in here}) == 1 and _largest(p["numbers"], here[0]["n"]) <= _OWN_CLEARLY * here[0]["size"]:
            if _contested(p, here[0]):
                unsure[i] = SEVERAL_NUMBERS
            else:
                out[i] = dict(here[0], how="place")
    # by its size alone a number is the sheet's own only where nothing else there may be one, however small
    for i, o in list(out.items()):
        if o["how"] == "size" and not any(at(o, c) for _k, c in cells) and _strangers(pages[i - 1]):
            del out[i]
            unsure[i] = SEVERAL_NUMBERS
    # one number, two pages: neither has it
    twice = {i for i, a in out.items() for j, b in out.items() if i != j and _same_sheet(one_trade(a["n"]), one_trade(b["n"]))}
    unsure.update(dict.fromkeys(twice, ONE_NUMBER_TWICE))
    return {i: o for i, o in out.items() if i not in twice}


def number_facts(pages: Sequence[Optional[Dict[str, Any]]], page: int, proven: Dict[int, str]) -> Dict[str, Any]:
    """What number_doubt holds a page's number against: {"strangers", "said", "stand": what its title block prints (printed_numbers of
    the file's `pages`), "page", "proven": {page: the number proven for it} of the whole file, "unknown": three other sheets of it and
    more have a number this app does not know, and fewer than three one it does}."""
    found = pages[page - 1]
    alone = [o for o in (found or {}).get("numbers") or [] if o["alone"] and o["titled"] and not o["drawn"] and _near_an_edge(o)]
    every = [o for o in (found or {}).get("numbers") or [] if o["worded"] or o["alone"] and not o["drawn"]]
    return {"strangers": _strangers(found or {}), "said": sorted({o["n"] for o in every} - {o["n"] for o in every if not o["worded"]}), "stand": sorted({o["n"] for o in alone}),
            "page": page, "proven": proven,
            # the numbers that stand by themselves on a page of the file with no number of its own: it is stored under that one
            "elsewhere": sorted({o["n"] for i, p in enumerate(pages, 1) if p and i != page and i not in proven
                                 for o in [o for o in p["numbers"] if o["alone"] and o["titled"] and not o["drawn"] and _near_an_edge(o)]
                                 if len({x["n"] for x in p["numbers"] if x["alone"] and x["titled"] and not x["drawn"] and _near_an_edge(x)}) == 1}),
            "unknown": len(proven) < _OWN_PLACE_PAGES <= sum(bool(p and _strangers(p)) for i, p in enumerate(pages, 1) if i != page)}


def _order_key(number: Any) -> Tuple[str, tuple]:
    n = one_trade(re.sub(r"\s+", "", str(number or "")).upper())
    return sheet_letters(n), (tuple(int(d) for d in re.findall(r"\d+", n)), re.sub(r"^.*\d", "", n))


def _out_of_place(number: str, page: int, proven: Dict[int, str]) -> Optional[str]:
    """Why `number` is no number for this page among the proven numbers of the file's other pages, or None: they run in order and it
    does not, or they are of one trade and it is of another. Fewer than three of them, or numbers in no order, say nothing."""
    letters, own = _order_key(number)
    others = {p: n for p, n in proven.items() if p != page}
    run = sorted([(p, _order_key(n)[1], n) for p, n in others.items() if _order_key(n)[0] == letters] + [(page, own, number)])
    if len(run) > _OWN_PLACE_PAGES:
        up, down = [1] * len(run), [1] * len(run)
        for i in range(len(run)):
            up[i] += max((up[j] for j in range(i) if run[j][1] < run[i][1]), default=0)
        for i in reversed(range(len(run))):
            down[i] += max((down[j] for j in range(i + 1, len(run)) if run[j][1] > run[i][1]), default=0)
        most, me = max(u + d - 1 for u, d in zip(up, down)), next(i for i, r in enumerate(run) if r[0] == page)
        # the longest run of numbers in order: a page that is in none of them, or could be left out for another, is out of order
        in_all = up[me] + down[me] - 1 == most and sum(u == up[me] and u + d - 1 == most for u, d in zip(up, down)) == 1
        if not in_all and most >= max(_OWN_PLACE_PAGES, 0.75 * (len(run) - 1)):
            by = [r[2] for i, r in enumerate(run) if i != me and (i < me) != (r[1] < own)]
            if by:
                return f"the sheets of its file run in order, and {number} is out of order beside {by[0]}"
    def trade_of(n):                                    # letters the app has no trade for ("SK") are a kind of their own
        return discipline_from_sheet_number(sheet_letters(n)) or sheet_letters(n)
    trade, trades = trade_of(number), [trade_of(n) for n in others.values()]
    main = max(sorted(set(trades) - {"GN"}), key=trades.count, default=None)
    if main and len(run) == 1 and trades.count(main) >= _OWN_PLACE_PAGES:
        before, after = (next((sheet_letters(others[p]) for p in order if p in others), None)
                         for order in (range(page - 1, 0, -1), range(page + 1, max(others) + 1)))
        if trade != "GN" and trade not in trades or before == after:
            return f"it is the only {letters} sheet among the {next(sheet_letters(n) for n in others.values() if trade_of(n) == main)} sheets of its file"
    return None


def number_doubt(number: str, facts: Optional[Dict[str, Any]]) -> Optional[str]:
    """Why the number a page is stored under is not sure, going by what its title block prints and by the file's other sheets
    (number_facts), or None."""
    if not facts:
        return None
    own = one_trade(re.sub(r"\s+", "", str(number or "")).upper())
    proven = _same_sheet(one_trade(facts["proven"].get(facts["page"])), own)
    if not proven:
        strange = [s for s in facts["strangers"] if s != own]
        if strange:
            return f"its title block prints {strange[0]} too"
        if any(_same_sheet(one_trade(n), own) for n in facts["said"]):
            return "the words beside it on the page say it is another sheet's"
        if any(not _same_sheet(one_trade(n), own) for n in facts["stand"]):
            return SEVERAL_NUMBERS
    # one number, two pages of the file: neither is sure
    if any(p != facts["page"] and _same_sheet(one_trade(n), own) for p, n in facts["proven"].items()) or proven and any(
            _same_sheet(one_trade(n), own) for n in facts.get("elsewhere") or []):
        return ONE_NUMBER_TWICE
    if facts["unknown"] and looks_like_a_sheet_number(own) and _OWN_LINE.fullmatch(own):
        return "the other sheets of its file have numbers of another kind"
    return _out_of_place(number, facts["page"], facts["proven"])


def _id_beside_position(title_text: str) -> Optional[str]:
    """The sheet id printed immediately before '16 OF 31', if there is one.

    The title block prints the number and the place together; a section bubble
    prints a number and a detail digit. On the roof plan in the June gas-change
    set the title block is not in the text layer at all, and the only ids in
    the edge strips are the bubbles — which is how that sheet came to be filed
    as A-300, the sheet it points AT, colliding with the real A-300.00."""
    m = _position_match(title_text)
    if not m:
        return None
    before = (title_text or "")[max(0, m.start() - 60):m.start()]
    found = sheet_ids(before)
    return found[-1] if found else None


def validate_sheet_number(model_value: Optional[str], title_ids: List[str],
                          page_ids: List[str],
                          drawing_index: Optional[Dict[str, int]] = None,
                          position: Optional[Tuple[int, int]] = None,
                          title_text: str = "",
                          ) -> Tuple[Optional[str], Optional[str]]:
    """(sheet_number, flag). The TITLE BLOCK decides, and nothing else names
    the sheet.

    The case this exists for: S-001.00's title strip reads '2S-001.00' — its
    position in the drawing list glued to its id — and the model returned "2".

    ── WHAT `page_ids` NO LONGER DOES ─────────────────────────────────────
    #
    # There used to be a branch here that accepted the model's reading when it
    # appeared anywhere in the page's text. On the roof plan in
    # 'AR - 6.9.26 (Gas change).pdf' the title strip yielded nothing, and the
    # only sheet ids on the page were the five its section bubbles point AT:
    # A-200, A-201, A-202, A-300, A-301. The model answered "A-300", the branch
    # confirmed it against a callout, and the roof plan was filed as A-300 —
    # colliding with the real A-300.00, LONGITUDINAL SECTIONS.
    #
    # A callout bubble cannot be told apart from a title-block id by looking at
    # the text: '16 A-105.00' in a title strip and '1 A-300' in a bubble are
    # the same shape, and on this project 26 of 113 pages print their own
    # number that way. So the body text does not get a vote at all. When the
    # title block yields nothing, the drawing list gets one chance, and then
    # the page is left UNNUMBERED and flagged. A wrong sheet number is worse
    # than none: none is a gap, wrong is a sheet that hides another one.
    #
    # `page_ids` stays in the signature — callers pass it, and it is still the
    # right thing to show the model in the prompt.
    """
    def norm(s):
        return re.sub(r"\s+", "", s or "").upper()

    v = norm(model_value)
    by_norm = {norm(i): i for i in title_ids}

    # THE ID PRINTED NEXT TO THE PLACE IS THE SHEET'S OWN. Every title block in
    # this set reads '... DRAWING NO. SHEET NO. <address> A-105.01 16 OF 31
    # ROOF AND BULKEAD PLAN'. The bubbles never carry a place.
    own = _id_beside_position(title_text)
    if own:
        return own, (None if v == norm(own) else "sheet_number_corrected")

    decimal = [i for i in title_ids if "." in i]
    if len(decimal) == 1:
        return decimal[0], (None if v == norm(decimal[0])
                            else ("sheet_number_corrected" if v else "sheet_number_from_text"))
    if len(decimal) > 1:
        # Several full ids in the strip: the model picking one of them is a
        # choice between printed candidates, which is what it is good at.
        return (by_norm.get(v) or decimal[0]), "sheet_number_ambiguous"
    if len(title_ids) == 1:
        return title_ids[0], (None if v == norm(title_ids[0])
                              else ("sheet_number_corrected" if v else "sheet_number_from_text"))
    # NOTHING IN THE TITLE BLOCK. The drawing list is the one other place that
    # names this sheet without guessing: the set's own index says which sheet
    # is number 16, and the title block says this page is 16 of 31.
    if position and drawing_index:
        at = sorted({s for s, n in drawing_index.items() if n == position[0]})
        if len(at) == 1:
            return at[0], "sheet_number_from_drawing_list"
    return None, ("sheet_number_ambiguous" if title_ids else "sheet_number_unresolved")


def validate_sheet_number_checked(model_value, title_ids, page_ids, drawing_index=None,
                                 position=None, title_text="", strict=False):
    """validate_sheet_number, plus `strict` for a page whose title strip was
    found only after the box origin was corrected (layout["origin"]). Nothing
    has ever been checked against such a strip, so a choice between several
    printed ids must be the model's (never "the first"), and a model answer
    that is itself a sheet id and names another one refuses the page. With
    strict off this is validate_sheet_number, untouched."""
    got, flag = validate_sheet_number(model_value, title_ids, page_ids, drawing_index,
                                      position, title_text)
    if not (strict and got):
        return got, flag
    mv = re.sub(r"\s+", "", model_value or "").upper()
    gk = re.sub(r"\s+", "", got).upper()
    if flag == "sheet_number_ambiguous" and mv != gk:
        return None, "sheet_number_ambiguous"
    if looks_like_a_sheet_number(mv) and mv != gk:
        return None, "sheet_number_disagrees_with_model"
    return got, flag


def headings(layout: Dict[str, Any], limit: int = 40, cap: int = 1500) -> str:
    """Short uppercase lines that name what is on the sheet — context for the
    one summary call, in place of the whole text layer."""
    kw = re.compile(r"PLAN|SCHEDULE|DETAIL|SECTION|ELEVATION|NOTES?|TYPES?|LEGEND|"
                    r"DIAGRAM|RISER|CONDITIONS|INSPECTION|REQUIREMENTS|:$")
    out: List[str] = []
    for b in layout.get("blocks") or []:
        for line in b["lines"]:
            s = line.strip()
            if 3 <= len(s) <= 60 and s.upper() == s and re.search(r"[A-Z]{3}", s) and kw.search(s):
                if s not in out:
                    out.append(s)
            if len(out) >= limit:
                break
    return "\n".join(out)[:cap]


# ══════════════════════════════════════════════════════════════════════════
# Structure from text
# ══════════════════════════════════════════════════════════════════════════

LABEL_MAX_CHARS = 40
_NOTE_NUM_ONLY = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)\.$")
_NOTE_NUM_INLINE = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*)\.\s+(.+)$")
_NOTE_HEADING = re.compile(
    r"\b(NOTES?|CONDITIONS|REQUIREMENTS|SPECIFICATIONS?|INSPECTIONS?|WARRANTY)\b", re.I)


def classify_block(text: str) -> str:
    """notes | heading | legend | label | text"""
    lines = (text or "").split("\n")
    first = lines[0].strip()
    if "LEGEND" in first.upper():
        return "legend"
    if _NOTE_NUM_ONLY.match(first) or _NOTE_NUM_INLINE.match(first):
        return "notes"
    if len(lines) == 1 and first.endswith(":") and _NOTE_HEADING.search(first) and len(first) <= 60:
        return "heading"
    if len(text) <= LABEL_MAX_CHARS:
        return "label"
    return "text"


def _bbox_gap(a: List[float], b: List[float]) -> float:
    """Distance between two boxes; 0 when they touch or overlap."""
    dx = max(0.0, b[0] - a[2], a[0] - b[2])
    dy = max(0.0, b[1] - a[3], a[1] - b[3])
    return max(dx, dy)


# A numbered note continues into the next block when that block is this close:
# CAD writes a note's number as its own text object, and on S-001.00 the
# number of note 8.2 ends the block that holds the text of 8.1.
NOTE_CHAIN_GAP = 40.0
# Unnumbered notes are taken only this close to the NOTES header or the last
# note taken, and never from above the header.
UNNUMBERED_NOTE_GAP = 60.0
_NOTES_HEADER = re.compile(r"^(?:[A-Z0-9&/().,'\-]+\s+){0,5}NOTES?\s*:?$")


def _caps_sentence(s: str) -> bool:
    return (not re.search(r"[a-z]", s) and bool(re.search(r"[A-Z]{3,}", s))
            and len(s.split()) >= 2 and len(s) <= 400)


def notes_from_blocks(blocks: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], set]:
    """(notes, indices of the blocks they came from).

    Read as a stream of lines, because a block is a drawing object, not a note:
    one block can hold a heading and three notes, and a number can end the
    block before its own text. Numbered notes split where the numbers are.
    Under a NOTES header, short all-caps blocks with no numbers are notes too,
    one per block. No length cap: a long note is a long chunk, never a
    truncated one."""
    notes: List[Dict[str, Any]] = []
    consumed: set = set()
    heading = None
    current = None
    last_bbox = None
    header_bbox = None          # the NOTES header unnumbered notes hang from
    chain_bbox = None           # the last block taken as an unnumbered note
    for bi, b in enumerate(blocks):
        near = last_bbox is not None and _bbox_gap(last_bbox, b["bbox"]) <= NOTE_CHAIN_GAP
        if not near or (current is not None and current["number"] is None):
            current = None
        used = False
        for raw in b["lines"]:
            s = raw.strip()
            if not s:
                continue
            upper_only = s.upper() == s
            if upper_only and len(s) <= 60 and (
                    (s.endswith(":") and _NOTE_HEADING.search(s)) or _NOTES_HEADER.match(s)):
                heading = s.rstrip(":").strip()
                current = None
                used = True
                if _NOTES_HEADER.match(s):
                    header_bbox, chain_bbox = b["bbox"], b["bbox"]
                continue
            only = _NOTE_NUM_ONLY.match(s)
            inline = _NOTE_NUM_INLINE.match(s)
            if only or inline:
                current = {"number": (only or inline).group(1),
                           "text": inline.group(2) if inline else "", "heading": heading}
                notes.append(current)
                used = True
                continue
            if current is not None:
                current["text"] = (current["text"] + " " + s).strip()
                used = True
                continue
            if (header_bbox is not None and _caps_sentence(s)
                    and b["bbox"][1] >= header_bbox[1] - 2
                    and _bbox_gap(chain_bbox, b["bbox"]) <= UNNUMBERED_NOTE_GAP):
                current = {"number": None, "text": s, "heading": heading}
                notes.append(current)
                chain_bbox = b["bbox"]
                used = True
        if used:
            consumed.add(bi)
            last_bbox = b["bbox"]
    return [n for n in notes if n["text"]], consumed


# Legend entries are separate drawing objects beside the word LEGEND. On
# A-100.00 they sit up to ~200pt away, below and to the right, and the file
# writes them interleaved with unrelated labels — so they are found by where
# they are, not by what came next.
LEGEND_RADIUS = 260.0


# A legend is TWO COLUMNS: the mark, and what it means, on the same row.
# Radius-based pairing ignored that, and on the architectural sheets it matched
# symbols from one column to wall-type text from another — 'EXIT SIGN = 2.5"
# STUD, 1 LAYER GYB.' and 'EXHAUST FAN = 6" STUD, R19 BATT-R11.5 RIGID INSU.,
# STUCCO FINISH', both corroborated on two sheets because the same legend block
# is extracted the same wrong way every time it appears.
SYMBOL_MAX_CHARS = 14        # a mark is short: 'PTAC-1', 'RD OD', 'DHW&R'
LEGEND_ROW_TOL = 0.60        # share of a row's height two blocks may differ by
LEGEND_HEIGHT_RATIO = 1.6    # a taller text is a label that wrapped, not this row
LEGEND_GAP_RATIO = 8.0       # a text further right than this is another column


def _row_overlap(a: List[float], b: List[float]) -> float:
    """Vertical overlap of two bboxes as a share of the shorter one."""
    top, bot = max(a[1], b[1]), min(a[3], b[3])
    short = min(a[3] - a[1], b[3] - b[1]) or 1.0
    return max(0.0, bot - top) / short


# What a MARK looks like, as opposed to a short phrase. 'RD OD', 'PTAC-1',
# 'DHW&R', 'W1' and 'A' are marks; 'PTAC UNIT', 'EXIT SIGN' and 'EXHAUST FAN'
# are what a mark MEANS, and reading them as marks is how a symbol column got
# paired to the wrong text. Every token has to be mark-shaped: short, or
# carrying a digit or a connector.
_SYMBOL_TOKEN = re.compile(r"[A-Z0-9&/.\-\"']+")


# WHAT MAY BECOME A COUNTABLE TAG. Seeding the tag vocabulary from every
# legend symbol put 'A', 'F', 'N', 'T', 'W' and '1' into it, and '1' was then
# counted 138 times across 11 sheets — which is not a tag, it is the digit one.
# A tag is a MARK: letters with an optional number, two characters at least,
# two tokens at most. A bare letter is a callout bubble or a column head.
def looks_like_a_tag(text: str) -> bool:
    """A mark a plan prints as a label, as opposed to a letter in a bubble.

    The FIRST token carries the letters and is at least two characters; a
    following token may be the instance number. 'W1', 'AD', 'PTAC-1', 'RD OD',
    'KE 1' and 'DHW&R' are marks. 'A', 'F', 'N', 'T', 'W' and '1' are not, and
    seeding them from the legend had '1' counted 138 times over 11 sheets."""
    t = (text or "").strip().upper()
    toks = t.split()
    if not t or len(t) > 12 or len(toks) > 2:
        return False
    head = toks[0]
    if len(head) < 2 or not re.fullmatch(r"[A-Z][A-Z&/]{0,3}-?\d{0,2}[A-Z]?", head):
        return False
    if len(toks) == 2 and not re.fullmatch(r"\d{1,2}|[A-Z]{1,3}\d{0,2}", toks[1]):
        return False
    return True


def _looks_like_a_symbol(text: str) -> bool:
    t = (text or "").strip()
    if not t or len(t) > SYMBOL_MAX_CHARS:
        return False
    toks = t.split()
    if not toks or len(toks) > 2:
        return False
    return all(_SYMBOL_TOKEN.fullmatch(tok)
               and (len(tok) <= 3 or re.search(r"[0-9&/]", tok)) for tok in toks)


def legend_from_blocks(blocks: List[Dict[str, Any]]) -> Tuple[List[Dict[str, str]], set]:
    """(entries, indices of the blocks they came from).

    A mark is paired with the text on ITS OWN ROW, to its right, and ONLY when
    the geometry leaves no choice: one mark, one text, similar heights, a small
    gap. Anything else is reported unpaired.

    ── WHY IT REFUSES ─────────────────────────────────────────────────────
    #
    # Radius matching gave 'EXIT SIGN = 2.5" STUD, 1 LAYER GYB.' and 'EXHAUST
    # FAN = 6" STUD, R19 BATT-R11.5 RIGID INSU., STUCCO FINISH' — symbols from
    # one column against wall types from another, on two sheets each, because
    # the same legend is misread the same way every time it appears.
    #
    # Row matching alone is not enough either. A-100.00 stacks SD and CM
    # against ONE label that wraps over two lines, and pairing by row gives
    # 'SD = SMOKE/CARBON MONOXIDE' and 'CM = DETECTOR': two records, both
    # wrong, both looking exactly like the right answer. The wrapped label is
    # twice the height of the mark beside it, and that is the tell.
    #
    # An unpaired mark and an unpaired text are both true records of what is
    # printed. A wrong pair is not, and nothing downstream can catch it."""
    out: List[Dict[str, str]] = []
    consumed: set = set()
    for i, b in enumerate(blocks):
        first = b["lines"][0].strip().upper()
        if "LEGEND" not in first or len(first) > 40:
            continue
        consumed.add(i)
        hb = b["bbox"]
        if len(b["lines"]) > 1:
            for line in b["lines"][1:]:
                if line.strip():
                    out.append({"symbol": "", "meaning": line.strip()[:200],
                                "pair": "same_block"})
            continue
        cells = []
        for j, o in enumerate(blocks):
            if j == i or j in consumed:
                continue
            text = " ".join(l.strip() for l in o["lines"] if l.strip())
            if not text or len(text) > 200 or "LEGEND" in text.upper():
                continue
            if _bbox_gap(hb, o["bbox"]) > LEGEND_RADIUS or o["bbox"][1] < hb[1] - 2:
                continue
            cells.append((j, [float(v) for v in o["bbox"]], text))
        used: set = set()
        for idx, (j, bb, text) in enumerate(cells):
            if idx in used or not _looks_like_a_symbol(text):
                continue
            h = max(1.0, bb[3] - bb[1])
            mates = []
            for m, (k, kb, ktext) in enumerate(cells):
                if m in used or m == idx or kb[0] < bb[2]:
                    continue                          # must sit to the RIGHT
                if _row_overlap(bb, kb) < LEGEND_ROW_TOL:
                    continue                          # must share the row
                if not re.search(r"[A-Za-z]{3,}", ktext):
                    continue
                if (kb[3] - kb[1]) > LEGEND_HEIGHT_RATIO * h:
                    continue                          # a wrapped label, not this row's
                if kb[0] - bb[2] > LEGEND_GAP_RATIO * h:
                    continue                          # too far to be its own column
                mates.append((m, k, ktext))
            if len(mates) == 1:
                m, k, ktext = mates[0]
                out.append({"symbol": text[:60], "meaning": ktext[:200], "pair": "row",
                            "bbox": [float(v) for v in bb],
                            "meaning_bbox": [float(v) for v in kb]})
                used.add(idx); used.add(m)
                consumed.add(j); consumed.add(k)
            else:
                # THE SHEET'S OWN WORDS, NOT A MEANING. A mark with nothing
                # pairable on its row is reported as the mark — but "AD" alone
                # is useless in an answer, so the nearest text the sheet does
                # print travels with it, labelled for what it is. It is NOT a
                # definition and must never be rendered as one.
                near = None
                for _m, (_k, kb, ktext) in enumerate(cells):
                    if _m in used or _m == idx or not re.search(r"[A-Za-z]{3,}", ktext):
                        continue
                    d = _bbox_gap(bb, kb)
                    if near is None or d < near[0]:
                        near = (d, ktext)
                out.append({"symbol": text[:60], "meaning": "", "pair": "unpaired",
                            "nearby": (near[1][:200] if near else ""),
                            "bbox": [float(v) for v in bb]})
                used.add(idx); consumed.add(j)
        for idx, (j, bb, text) in enumerate(cells):
            if idx in used or not re.search(r"[A-Za-z]{3,}", text):
                continue
            out.append({"symbol": "", "meaning": text[:200], "pair": "unpaired",
                        "bbox": [float(v) for v in bb]})
            consumed.add(j)
    return out[:80], consumed


def drawing_list_index(layouts: Iterable[Optional[Dict[str, Any]]]) -> Dict[str, int]:
    """sheet id -> its number in the set's drawing list.

    Read from pages that list at least five sheets. The number is either glued
    to the id ('2S-001.00') or the text object written just before it ('2',
    then 'S-001.00'). Used to recognise a model reading that number as the
    sheet's revision."""
    out: Dict[str, int] = {}
    for L in layouts:
        if not L or sum(1 for i in sheet_ids(L.get("text") or "") if "." in i) < 5:
            continue
        lines = [l.strip() for b in L.get("blocks") or [] for l in b["lines"]]
        for k, line in enumerate(lines):
            glued = re.fullmatch(r"(\d{1,3})\s*([A-Z]{1,3}-\d{3}\.\d{2})", line)
            if glued:
                out.setdefault(glued.group(2), int(glued.group(1)))
                continue
            if re.fullmatch(r"[A-Z]{1,3}-\d{3}\.\d{2}", line) and k > 0 \
                    and re.fullmatch(r"\d{1,3}", lines[k - 1]):
                out.setdefault(line, int(lines[k - 1]))
    return out


_CALLOUT_RES = (
    re.compile(r"\b(\d{1,2})\s*/\s*([A-Z]{1,3}-\d{3}(?:\.\d{2})?)"),
    re.compile(r"\bSEE\s+(?:DETAIL\s+)?(?:(\d{1,2})\s+)?(?:ON\s+)?(?:SHEET\s+)?([A-Z]{1,3}-\d{3}(?:\.\d{2})?)"),
)


def callouts_from_text(text: str) -> List[Dict[str, Any]]:
    out, seen = [], set()
    for rx in _CALLOUT_RES:
        for m in rx.finditer(text or ""):
            key = (m.group(1), m.group(2))
            if key in seen:
                continue
            seen.add(key)
            out.append({"text": m.group(0)[:160], "detail_number": m.group(1),
                        "target_sheet": m.group(2)})
    return out[:150]


# Same line only: '(3)' closing a UL design number must not adopt the next
# line's 'R-11.5 EPS' as the thing it counts.
_STATED_QTY = re.compile(r"\((\d{1,4})\)[ \t]*([A-Z][A-Z0-9 \-/&.]{2,40}?)[ \t]*(?=$|,|;)", re.M)


def elements_from_evidence(legend: List[Dict[str, Any]],
                           schedules: List[Dict[str, Any]],
                           tag_counts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Things on the sheet that a builder counts or locates.

    ── WHY THIS IS NOT READ FROM THE PROSE ───────────────────────────────
    #
    # It used to be: a regex for '(N) SOMETHING' over the page text. On 588
    # Boyland that produced nine element records, of which seven were sentence
    # fragments — 'WORKING DAYS TO PERFORM REVIEW count=10', 'OF THE NEW YORK
    # CITY BUILDING CODE count=7', 'TWO TIMES TO SIGNAL EVACUATION count=2' —
    # each marked count_verified, because 'verified' only ever meant the digits
    # were in the text, which they were, having been taken from it.
    #
    # An element now needs something structural behind it: a legend symbol, a
    # schedule row, or a tag counted on the plan. Nothing is inferred from a
    # sentence.
    """
    out: List[Dict[str, Any]] = []
    meaning_of = {(e.get("symbol") or "").strip(): (e.get("meaning") or "").strip()
                  for e in legend or [] if (e.get("symbol") or "").strip()}
    for e in legend or []:
        sym, mean = (e.get("symbol") or "").strip(), (e.get("meaning") or "").strip()
        if not sym:
            continue
        near = (e.get("nearby") or "").strip()
        out.append({"name": mean or sym, "tag": sym, "count_if_stated": None,
                    "count_basis": "not_stated", "location_hint": "legend",
                    # Set only when the sheet did not say what the mark means.
                    "described_by": "" if mean else near,
                    "name_is_the_mark": not mean})
    for t in tag_counts or []:
        tag = (t.get("tag") or "").strip()
        if not tag:
            continue
        out.append({"name": meaning_of.get(tag) or tag, "tag": tag,
                    "count_if_stated": t.get("count"),
                    "count_basis": "tag_occurrences", "location_hint": "tags on the sheet"})
    for sc in schedules or []:
        cols = [str(c or "") for c in (sc.get("columns") or [])]
        qty = _qty_column_index(cols)
        for row in (sc.get("rows") or [])[:200]:
            mark = str((row or [""])[0] or "").strip()
            if not mark or not _looks_like_a_symbol(mark):
                continue
            n = None
            disputed = None
            if qty is not None and qty < len(row):
                cell = str(row[qty] or "").strip()
                n = int(cell) if re.fullmatch(r"\d{1,6}", cell) else None
                # ── A CELL TWO READS DISAGREED ON IS NOT "NOT STATED" ──────
                #
                # The sheet states it plainly; we could not read it twice the
                # same way. Falling through to not_stated would throw away
                # both the disagreement and the fact that there IS a quantity
                # printed there — and the crew would be told the schedule is
                # silent about something it says.
                if n is None and cell:
                    disputed = next(
                        (d for d in (sc.get("contested_cells") or [])
                         if (d.get("mark") or "").strip().upper() == mark.upper()
                         and d.get("col") == qty), None)
            # ── THE BASIS IS THE SCHEDULE'S SOURCE, NOT "IT WAS A SCHEDULE" ─
            #
            # This read `ocr_grid -> ocr_schedule_qty, everything else ->
            # schedule_qty`, and "everything else" includes a schedule the
            # VISION MODEL read off the image. On M-200.00 that put
            # `PTAC-1 count 21` at schedule_cell — the strongest tier there is
            # — on the strength of a picture. The number was right; the badge
            # was not, and nothing downstream could tell it from a cell the
            # text layer handed over.
            #
            # "vision_read" is spelled rather than imported: plan_extract
            # imports THIS module, so the constant cannot come back the other
            # way. plan_records.BASIS_TIERS is where it is mapped to a tier.
            basis = "not_stated"
            if n is not None:
                basis = {"ocr_grid": "ocr_schedule_qty",
                         "vision": "vision_read"}.get(sc.get("source"),
                                                      "schedule_qty")
            el = {"name": meaning_of.get(mark) or mark, "tag": mark,
                  "count_if_stated": n, "count_basis": basis,
                  "location_hint": (sc.get("name") or "schedule")[:120]}
            if disputed:
                # Same shape the vision-versus-OCR contest produces, so the
                # record writer, the gate and both renders need to know only
                # one thing rather than two.
                el["count_contested"] = True
                el["count_readings"] = [
                    {"value": int(v), "read_by": "ocr_grid"}
                    for v in (disputed.get("readings") or [])
                    if str(v).strip().isdigit()]
                el["count_basis"] = "ocr_schedule_qty"
            out.append(el)
    return _mark_contested(out)[:150]


# ── WHEN TWO READINGS OF ONE CELL DISAGREE, NEITHER IS THE VALUE ───────────
#
# M-200.00 is read TWICE: the vision model reads the schedule off the image,
# and the grid OCR reads the same table out of its ruling lines. On the
# re-index of 2026-09-18 they disagreed about one cell —
#
#     ROOMS PTAC UNITS SCHEDULE, PTAC-2, QTY:  vision 9, OCR 6
#
# — and every other cell of both rows agreed exactly. The sheet prints 9.
#
# The OCR reading won, because `ocr_grid_cell` outranks `vision_read`, so a
# superintendent asking how many PTAC-2 units would have been told SIX and
# shown it as a printed schedule cell. That is the `41 PTAC units` failure in
# a new costume: not a model summing what no cell prints, but one reader
# misreading a digit and being believed because of its badge.
#
# THERE IS NO BASIS FOR PICKING A WINNER. A tier says how a number was come
# by, not whether it is right, and the pass before this one had the two
# readings agreeing 42 of 42 — so the tier order is not evidence about which
# reader is correct on the cell where they differ.
#
# So the disagreement itself becomes the fact. Both readings are kept, both
# are marked contested, and retrieval refuses to quote either as a value: the
# crew is told the sheet shows a quantity, that the readings disagree, and to
# check the sheet. That is strictly more useful than a confident wrong number,
# and it is the only thing the data supports.
def _mark_contested(elements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flag every element whose cell another reading of the same cell disputes."""
    by_cell: Dict[tuple, List[Dict[str, Any]]] = {}
    for el in elements:
        if el.get("count_if_stated") is None:
            continue
        if el.get("count_basis") not in _SCHEDULE_BASES:
            continue        # a tag count and a schedule row are not one cell
        key = ((el.get("tag") or "").strip().upper(),
               (el.get("location_hint") or "").strip().upper())
        by_cell.setdefault(key, []).append(el)
    for key, group in by_cell.items():
        values = {int(e["count_if_stated"]) for e in group}
        if len(values) < 2:
            continue
        readings = sorted(
            {(int(e["count_if_stated"]), str(e.get("count_basis"))) for e in group})
        for e in group:
            e["count_contested"] = True
            e["count_readings"] = [{"value": v, "read_by": b} for v, b in readings]
    return elements


# The bases that mean "a cell of a schedule". A tag counted on the plan and a
# schedule row are two different facts about the same mark, not two readings
# of one cell, and they are allowed to differ without either being wrong.
_SCHEDULE_BASES = frozenset({"schedule_qty", "ocr_schedule_qty", "vision_read"})


_QTY_HEADER_WORDS = ("qty", "quantity", "no.", "number", "count", "total")


def _qty_column_index(columns: List[str]) -> Optional[int]:
    for i, c in enumerate(columns or []):
        h = (c or "").strip().lower()
        if h in _QTY_HEADER_WORDS or "qty" in h or "quantity" in h:
            return i
    return None


_DIM_RE = re.compile(
    r"\d{1,3}'\s*-\s*\d{1,2}(?:\s+\d{1,2}/\d{1,2})?\"|"
    r"(?<![\d/])\d{1,2}\s+\d{1,2}/\d{1,2}\"|"
    r"(?<![\d/])\d{1,2}/\d{1,2}\"|"
    r"(?<![\d/'\-])\d{1,3}\"")

# A DRAWING SCALE IS NOT A DIMENSION. '3/4"=1'-0"' under a detail title is the
# scale the detail is drawn at. Live test 2026-09-15: "stucco thickness" was
# answered with 'FOUNDATION DETAIL STUCCO (UNEXCEVATED) Scale: 3/4"=1'-0"'.
SCALE_EXPR_RE = re.compile(
    r"\bSCALE\s*:?\s*(?:N\.?T\.?S\.?|AS\s+(?:NOTED|INDICATED|SHOWN))|"
    r"(?:\bSCALE\s*:?\s*)?(?:\d{1,2}\s+)?\d{1,2}(?:/\d{1,3})?\"\s*=\s*\d{1,3}'\s*-?\s*\d{0,2}(?:\s+\d/\d)?\"?",
    re.I)


def strip_scales(text: str) -> str:
    """Blank out scale expressions, keeping every other character's position."""
    return SCALE_EXPR_RE.sub(lambda m: " " * len(m.group(0)), text or "")


def dimensions_from_text(text: str) -> List[str]:
    out: List[str] = []
    for m in _DIM_RE.finditer(strip_scales(text or "")):
        v = re.sub(r"\s+", " ", m.group(0))
        if v not in out:
            out.append(v)
    return out[:200]


_MATERIAL_RE = re.compile(
    r"\b(\d{1,2}\s*GA\b|GAUGE|GAGE|STUCCO|GYP|GYPSUM|CONCRETE|CMU|MASONRY|STEEL|STUDS?|"
    r"INSUL|EPS|BATT|PLYWOOD|SHEATHING|MEMBRANE|FIRE\s*RATED|\d\s*HR\b|PSI|REBAR|HELICAL|"
    r"PILES?|LUMBER|DECK|BRICK|COPPER|PVC|CAST IRON)\b", re.I)


def material_lines(blocks: List[Dict[str, Any]]) -> List[str]:
    out: List[str] = []
    for b in blocks:
        for line in b["lines"]:
            s = line.strip()
            if 4 <= len(s) <= 200 and _MATERIAL_RE.search(s) and s not in out:
                out.append(s)
    return out[:200]


def schedules_from_tables(tables: List[Dict[str, Any]], width: float, height: float
                          ) -> List[Dict[str, Any]]:
    """Tables the PDF library found, minus the ones that are not schedules.

    Measured on this set: the finder also returns the whole title-block frame
    and a sheet's note columns as 'tables'. Those cover most of the page or are
    mostly empty cells, and both are dropped here."""
    from lib.plan_schedule_blocks import KEPT
    out = []
    page_area = (width or 0) * (height or 0)
    for t in tables or []:
        if t.get("blocks"):                     # read as one schedule already (lib.plan_schedule_blocks): whole, never cut
            b = t["blocks"]
            clean = lambda c: re.sub(r"\s+", " ", normalize_glyphs(c or "")).strip()
            out.append({"name": clean(b["name"])[:120], "columns": [clean(c)[:80] for c in b["columns"]],
                        "rows": [[clean(c)[:160] for c in r] for r in b["rows"]], "bbox": [float(v) for v in b["bbox"]],
                        **{k: b[k] for k in KEPT if k in b}})
            continue
        rows = [[re.sub(r"\s+", " ", normalize_glyphs(c or "")).strip() for c in r]
                for r in t.get("rows") or []]
        rows = [r for r in rows if any(r)]
        if len(rows) < 2 or max(len(r) for r in rows) < 2:
            continue
        x0, y0, x1, y1 = t.get("bbox") or (0, 0, 0, 0)
        if page_area and (x1 - x0) * (y1 - y0) > 0.5 * page_area:
            continue
        cells = [c for r in rows for c in r]
        if not cells or sum(1 for c in cells if c) / len(cells) < 0.4:
            continue
        first = [c for c in rows[0] if c]
        if len(first) == 1 and len(rows) > 2:
            name, columns, body = first[0], rows[1], rows[2:]
        else:
            from lib.plan_schedule_marks import is_title_block_table
            columns, body = rows[0], rows[1:]
            # (a revision block with the sheet's title in it is not the schedule that title names)
            name = "TABLE" if is_title_block_table("", columns) else next((c for c in cells if "SCHEDULE" in c.upper()), "TABLE")
        out.append({"name": name[:120], "columns": [c[:80] for c in columns[:30]],
                    "rows": [[c[:160] for c in r[:30]] for r in body[:600 if re.search(r"(?i)\b(?:door|window)s?\b", name) else 200]],
                    # WHERE ON THE SHEET. The finder already knows; it was
                    # discarded here, so an answer could name a schedule and
                    # not say where to look on a 36-inch drawing.
                    "bbox": [float(v) for v in (t.get("bbox") or (0, 0, 0, 0))],
                    **{k: t[k] for k in KEPT if t.get(k) is not None},
                    **({"missing_ids": [str(i) for i in t["missing_ids"]]}
                       if t.get("missing_ids") else {})})
    # twelve tables a sheet, and every door or window schedule past them: none is cut unsaid
    return out[:12] + [s for s in out[12:] if re.search(r"(?i)\b(?:door|window)s?\b.*\bschedule", s["name"])]


# ── A TABLE WITH NO TITLE TAKES THE HEADING PRINTED OVER IT ────────────────
#
# A-400.00 on 588 Boyland draws its door schedule as elevations: doors A to E,
# each with its width across and its height up the side. The finder read the
# grid and found no cell saying SCHEDULE, so the table was named "TABLE", and
# the heading "INTERIOR DOOR SCHEDULE" printed 15 pt over its top-left corner
# became a separate line of text. Asked for the door schedule, the record
# that prints 3'-0" X 7'-0" matched one word of two and ranked ninth of eight
# (2026-10-25).
#
# So a table named "TABLE" takes the ONE line directly above it (ruling
# 2026-10-25): left edges aligned, a small gap, nothing printed in between,
# and a word in it. Measured on all 26 such tables in production: the three
# on A-400.00 get WINDOW, INTERIOR DOOR and EXTERIOR DOOR SCHEDULE; a floor
# label 16 pt off the corner of a zoning diagram, a dimension over an
# elevation, and everything farther away get nothing, and stay "TABLE".
_HEADING_WORD = re.compile(r"[A-Za-z]{3,}")


def name_untitled_tables(schedules: List[Dict[str, Any]],
                         blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`schedules` with each one named "TABLE" given the heading directly
    above it, when there is exactly one."""
    lines = [(t, bb) for b in blocks or []
             for t, bb in zip(b.get("lines") or [], b.get("line_bboxes") or [])
             if t and bb]
    out = []
    for s in schedules or []:
        if s.get("name") != "TABLE" or not any(s.get("bbox") or ()):
            out.append(s)
            continue
        x0, y0, x1, _y1 = s["bbox"]

        def between(top: float) -> bool:
            # Anything printed across the table's width, below the heading
            # and above the table.
            return any(b0 >= top - 1 and b1 <= y0 + 1 and a0 < x1 and a1 > x0
                       for _t, (a0, b0, a1, b1) in lines)

        heads = []
        for text, (a0, b0, a1, b1) in lines:
            h = b1 - b0
            if h <= 0 or not _HEADING_WORD.search(text):
                continue
            if -1 <= y0 - b1 <= h and abs(a0 - x0) <= h / 4 and not between(b1):
                heads.append(text.strip())
        out.append(dict(s, name=heads[0][:120]) if len(heads) == 1 else s)
    return out


# ══════════════════════════════════════════════════════════════════════════
# Tags
# ══════════════════════════════════════════════════════════════════════════

SEED_TAGS = frozenset({"PTAC", "RD", "FD", "AD", "CO", "FCO", "VTR", "WH", "HB", "EF", "SD", "CM"})
# No hyphen: 'R-19' is an insulation value, not a mark.
_MARK_RE = re.compile(r"^[A-Z]{1,3}\d{1,2}[A-Z]?$")
TAG_SOURCE = "text-layer tag count"


def tag_vocabulary(layouts: Iterable[Optional[Dict[str, Any]]]) -> FrozenSet[str]:
    """Tags worth counting: a fixed set of MEP abbreviations, plus every mark a
    schedule, legend or note on this set DEFINES — a line that starts with
    'W1' and goes on to describe it, or a table row keyed by 'P3'."""
    vocab = set(SEED_TAGS)
    for L in layouts:
        if not L:
            continue
        # THE SHEET'S OWN LEGEND IS THE TAG LIST. Every mark the legend column
        # prints is a mark worth counting on the plan, whether or not it is in
        # the seed set — the seed set is a dozen MEP abbreviations and cannot
        # know what this drafter uses.
        for e, _used in [legend_from_blocks(L.get("blocks") or [])]:
            for entry in e:
                sym = (entry.get("symbol") or "").strip()
                if sym and looks_like_a_tag(sym) and not SHEET_ID_RE.match(sym):
                    vocab.add(sym)
        for b in L.get("blocks") or []:
            if classify_block(b["text"]) == "label":
                continue
            for line in b["lines"]:
                words = line.split()
                if len(words) >= 3 and _MARK_RE.match(words[0]) and not SHEET_ID_RE.match(words[0]):
                    vocab.add(words[0])
        for t in L.get("tables") or []:
            for r in t.get("rows") or []:
                first = next((c for c in r if c), "") or ""
                tok = first.split()[0] if first.split() else ""
                if _MARK_RE.match(tok):
                    vocab.add(tok)
    return frozenset(vocab)


#: How far apart two prints of the same mark must be to be two marks, in PDF
#: points. A CAD export commonly writes the same annotation twice at the SAME
#: coordinates; two real marks on a plan are metres apart on the sheet, so a
#: couple of points is generous in the direction of counting both.
TAG_SAME_SPOT_PTS = 2.0


def count_tags(layout: Dict[str, Any], vocab: FrozenSet[str],
               exclude: FrozenSet[int] = frozenset()) -> List[Dict[str, Any]]:
    """How often each tag is PRINTED AS A LABEL on this sheet.

    Only short blocks count — a tag on a plan is a label on its own. The word
    'PTAC' inside a window-area calculation, which is where it appears on this
    set's floor plans, is not a PTAC tag and is not counted. This is a count of
    labels, never a schedule total, and it says so in its source.

    ── COUNTED BY POSITION, NOT BY OCCURRENCE ─────────────────────────────
    #
    # A CAD export writes the same annotation into the content stream more
    # than once. Measured on P-206.00 (PL - 6.29.26.pdf p14) 2026-09-19:
    # `AD` is found FOUR times at TWO distinct positions — every rect exactly
    # duplicated — and this reported `AD count 4` for a roof plan carrying two
    # area drains. A superintendent asking how many area drains there are was
    # told double.
    #
    # So a mark counts once per PLACE it is printed. Two prints within
    # TAG_SAME_SPOT_PTS of each other are one mark; anything further apart is
    # two, because two real marks on a sheet are nowhere near each other.
    """
    seen: Dict[str, List[Tuple[float, float]]] = {}
    for i, b in enumerate(layout.get("blocks") or []):
        # A legend entry or a note defines a tag; it is not a tag on the plan.
        if len(b["text"]) > LABEL_MAX_CHARS or i in exclude:
            continue
        bbox = b.get("bbox") or (0.0, 0.0, 0.0, 0.0)
        try:
            x, y = float(bbox[0]), float(bbox[1])
        except (TypeError, ValueError, IndexError):
            x, y = 0.0, 0.0
        # CASE-SENSITIVE. A tag is printed in capitals. Upper-casing the block
        # first turned the sprinkler engineer's address, '128 Museum Village
        # Rd', into an RD tag, and the bot answered "RD tag appears 1 time on
        # SP-003.00" for roof drains.
        for tok in re.findall(r"[A-Za-z0-9\-]+", b["text"]):
            if tok not in vocab:
                continue
            spots = seen.setdefault(tok, [])
            if any(abs(x - sx) <= TAG_SAME_SPOT_PTS
                   and abs(y - sy) <= TAG_SAME_SPOT_PTS for sx, sy in spots):
                continue
            spots.append((x, y))
    counts = Counter({k: len(v) for k, v in seen.items()})
    return [{"tag": k, "count": v, "source": TAG_SOURCE} for k, v in counts.most_common(60)]


def empty_table_grids(layout: Dict[str, Any], max_fill: float = 0.1) -> int:
    """Tables DRAWN on the sheet whose cells carry no text.

    M-200.00 on 588 Boyland: the ROOMS PTAC UNITS SCHEDULE, the exhaust fan,
    heater and fan schedules are ruled grids whose contents are drawn as
    shapes. The table finder sees the grids and every cell is empty; the text
    layer holds only the title block. Such a grid is a schedule the text layer
    cannot read, and it is the signal to read it from the image instead.

    Not counted: a grid under 2x2, and anything over half the page (the
    title-block frame)."""
    W, H = float(layout.get("width") or 0), float(layout.get("height") or 0)
    page_area = W * H
    n = 0
    for t in layout.get("tables") or []:
        rows = t.get("rows") or []
        if len(rows) < 2 or max((len(r) for r in rows), default=0) < 2:
            continue
        x0, y0, x1, y1 = t.get("bbox") or (0, 0, 0, 0)
        if page_area and (x1 - x0) * (y1 - y0) > 0.5 * page_area:
            continue
        cells = [c for r in rows for c in r]
        filled = sum(1 for c in cells if (c or "").strip())
        if cells and filled / len(cells) <= max_fill:
            n += 1
    return n


# ══════════════════════════════════════════════════════════════════════════
# Everything a vector page yields without a model
# ══════════════════════════════════════════════════════════════════════════

def _strip_lines(blocks: List[Dict[str, Any]], boilerplate: FrozenSet[str]) -> List[Dict[str, Any]]:
    if not boilerplate:
        return blocks
    out = []
    for b in blocks:
        lines = [l for l in b["lines"]
                 if re.sub(r"\s+", " ", l.strip().lower()) not in boilerplate]
        if lines:
            out.append({"bbox": b["bbox"], "lines": lines, "text": "\n".join(lines)})
    return out


def fields_from_layout(layout: Dict[str, Any], boilerplate: FrozenSet[str] = frozenset(),
                       tag_vocab: FrozenSet[str] = SEED_TAGS) -> Dict[str, Any]:
    from lib.plan_schedule_blocks import with_type_counts
    blocks = _strip_lines(layout.get("blocks") or [], boilerplate)
    text = "\n".join(b["text"] for b in blocks)
    notes, note_blocks = notes_from_blocks(blocks)
    legend, legend_blocks = legend_from_blocks(blocks)
    used = note_blocks | legend_blocks
    text_blocks = [{"kind": classify_block(b["text"]), "text": b["text"],
                    "bbox": [float(v) for v in (b.get("bbox") or (0, 0, 0, 0))]}
                   for i, b in enumerate(blocks) if i not in used]
    tags = count_tags({"blocks": blocks}, tag_vocab, frozenset(used))
    out = {
        # The raw blocks, not the boilerplate-stripped ones: they keep each
        # line's box, and "nothing printed in between" means anything printed.
        "schedules": with_type_counts(name_untitled_tables(
            schedules_from_tables(layout.get("tables") or [],
                                  layout.get("width") or 0, layout.get("height") or 0),
            layout.get("blocks") or [])),
        "notes": notes,
        "legend": legend,
        "callouts": callouts_from_text(text),
        "elements": [],   # filled below, from structure only
        "dimensions": dimensions_from_text(text),
        "dimensions_unverified": list(layout.get("fractions_unverified") or []),
        "materials": material_lines(blocks),
        "tag_counts": tags,
        "text_blocks": text_blocks,
    }
    out["elements"] = elements_from_evidence(legend, out["schedules"], tags)
    # ── THINGS THE SHEET DRAWS RATHER THAN LETTERS ─────────────────────────
    #
    # A roof drain is a square with an X in it. Nothing above can see it: a
    # schedule quantity covers what somebody scheduled, a tag count covers
    # what somebody lettered. The glyph pass counts what somebody DREW, and
    # only where the legend resolves to exactly one mark — see plan_glyphs
    # for why an ambiguous template emits nothing at all.
    if layout.get("glyph_clusters"):
        from lib import plan_glyphs
        try:
            drawn, gflags = plan_glyphs.count_symbols(
                layout["glyph_clusters"],
                plan_glyphs.legend_rows_from_fields(legend),
                layout.get("mark_words") or [])
            out["elements"] = out["elements"] + drawn
            out["glyph_flags"] = gflags
        except Exception:
            out["glyph_flags"] = ["glyph_count_failed"]
    return out


# ══════════════════════════════════════════════════════════════════════════
# A combined set: the whole project re-issued as one PDF
# ══════════════════════════════════════════════════════════════════════════
#
# 588 Thomas S Boyland St carries "588 THOMAS BOYLAND ST SET_UPDATED.pdf" —
# 44 pages of sheets that are also uploaded as their own discipline sets, most
# with no sheet number in the title block. Indexed, it pays for every sheet
# twice, and with no sheet numbers the supersession pass cannot tell its pages
# are the same sheets, so a question can be answered from the duplicate.

COMBINED_MAX_TITLE_ID_SHARE = 0.5

# The prefixes a sheet id on a NYC set actually uses. Anything else that looks
# like an id in the text — 'NY-112', 'FO-202', 'AJ-208' — is a code, a detail
# reference or a UL system, and must not make a file look like a discipline
# nobody else covers.
DISCIPLINE_PREFIXES = frozenset({
    "A", "AR", "S", "ST", "P", "PL", "M", "MH", "ME", "E", "EL", "FA", "FP", "SP",
    "SSP", "G", "GN", "T", "Z", "C", "L", "RCP", "D", "EN", "DM", "LS",
})


def _prefix(sheet_id: str) -> str:
    return sheet_id.split("-")[0].upper()


# ══════════════════════════════════════════════════════════════════════════
# Which discipline a PAGE belongs to
# ══════════════════════════════════════════════════════════════════════════
#
# ── IT USED TO BE THE FILE NAME, AND THE FILE NAME SAID "ST" ───────────────
#
# `detect_discipline(file_name)` ran a regex over the file name and stamped
# one value on every page of the file. MEASURED on the 588 Boyland set:
#
#     "588 THOMAS BOYLAND ST SET_UPDATED .pdf"  ->  ST
#                            ^^ the building's own street
#
# All 44 A.N.N sheets live in that file: FLOOR PLAN x7, RENDERS x9, PLUMBING
# PLAN x5, KITCHEN KEY PLAN x4, SECTION x3, RCP AND LIGHTING x3. Every one
# tagged structural, because of an address. 44 of the 58 ST pages were wrong,
# and ST was the largest bucket in the corpus.
#
# It is not cosmetic. There are indexes on (project_id, discipline) and
# `search_plans` takes a discipline argument, so a wrong value silently
# narrows a filtered query — a plumbing question misses five plumbing sheets
# filed under structural.
#
# ── THE ORDER OF EVIDENCE ──────────────────────────────────────────────────
#
#   1. THE SHEET NUMBER'S PREFIX. It is printed on the sheet, it is what the
#      drafter assigned, and no fragment of an address can reach it.
#   2. THE SHEET TITLE. Only when there is no usable prefix.
#   3. THE FILE NAME, LAST AND NEVER FIRST — a tie-breaker for a page that
#      has neither of the above, which is most spec pages.
#
# PREFIX BEATS TITLE ON PURPOSE. `A.4.1 PLUMBING PLAN` is an ARCHITECTURAL
# sheet that shows plumbing; the drafter said so by numbering it A. Its title
# stays "PLUMBING PLAN" in `sheet_title`, recorded as what the sheet SHOWS,
# and is not re-derived into a discipline. Reversing these two would move 5
# pages of the architectural set back out of it for the same reason the file
# name moved all 44.

#: The alphabetic head of a sheet number. `A.3.1` -> `A`, `SSP-009.00` ->
#: `SSP`, `1 OF 3` -> `` — a page position has no prefix and must not get one.
_SHEET_ALPHA = re.compile(r"^\s*([A-Za-z]{1,4})(?=[^A-Za-z]|$)")

#: prefix -> discipline. SSP and FA are here because without them the site
#: safety and fire alarm sets were `other` BY OMISSION rather than by error —
#: 20 pages that no filter could reach.
PREFIX_DISCIPLINE = {
    "A": "AR", "AR": "AR", "RCP": "AR", "DM": "AR", "D": "AR",
    "S": "ST", "ST": "ST", "STR": "ST", "STRL": "ST",
    "M": "ME", "ME": "ME", "MH": "ME", "MECH": "ME",
    "P": "PL", "PL": "PL", "PLB": "PL",
    "E": "EL", "EL": "EL", "ELEC": "EL",
    "SP": "SP", "FP": "SP", "SPK": "SP",
    "FA": "FA",
    "SSP": "SSP", "LS": "SSP",
    # General: title sheets, zoning, energy, civil, landscape. Kept as one
    # bucket rather than invented codes — a new code is a new filter value
    # and every caller would have to learn it.
    "T": "GN", "G": "GN", "GN": "GN", "Z": "GN", "EN": "GN",
    "C": "GN", "CV": "GN", "L": "GN",
}

#: (keyword, discipline), FIRST MATCH WINS, so order is the specificity
#: ordering.
#:
#: ── WHAT IS NOT HERE, DELIBERATELY ─────────────────────────────────────
#:
#: 'DETAIL' and 'SCHEDULE' mapped to AR. Every trade draws details and
#: schedules, so the word says what KIND of sheet it is, not whose: on 588
#: Boyland 'TYPICAL SAFETY DETAILS' is site safety and 'NOTES, LEGEND,
#: DETAILS AND RISER DIAGRAM' is fire alarm. Measured before removing
#: 'SCHEDULE': it decided no page in the corpus.
#:
#: 'WATER SERVICE' is not a plumbing term. A combined fire and domestic
#: service sheet names both, and one discipline per sheet cannot hold both;
#: see `discipline_for_page`.
#:
#: REFLECTED CEILING and RCP come BEFORE the electrical terms. A reflected
#: ceiling plan carries its light fixtures and is architectural; 588
#: Boyland's A.3.2-A.3.4 are titled "REFLECTED CEILING PLAN AND LIGHTING
#: PLAN". Only LIGHTING, POWER and ELECTRICAL mean EL.
TITLE_DISCIPLINE = (
    ("SITE SAFETY", "SSP"), ("SIDEWALK SHED", "SSP"), ("CRANE", "SSP"),
    ("FIRE ALARM", "FA"),
    # A backflow / RPZ / cross-connection sheet is plumbing even when it
    # names the sprinkler service the assembly protects.
    ("RPZ", "PL"), ("BACKFLOW", "PL"), ("CROSS CONNECTION", "PL"),
    ("SPRINKLER", "SP"), ("STANDPIPE", "SP"), ("FIRE PROTECTION", "SP"),
    ("PLUMBING", "PL"), ("SANITARY", "PL"), ("WATER SUPPLY", "PL"),
    ("MECHANICAL", "ME"), ("HVAC", "ME"), ("VENTILATION", "ME"),
    ("REFLECTED CEILING", "AR"), ("RCP", "AR"),
    ("ELECTRICAL", "EL"), ("LIGHTING", "EL"), ("POWER", "EL"),
    ("STRUCTURAL", "ST"), ("FOUNDATION", "ST"), ("FRAMING", "ST"),
    ("ZONING", "GN"), ("ENERGY", "GN"), ("GENERAL NOTES", "GN"),
    ("TITLE SHEET", "GN"), ("DRAWING LIST", "GN"),
    ("FLOOR PLAN", "AR"), ("ELEVATION", "AR"), ("SECTION", "AR"),
    ("FACADE", "AR"), ("RENDER", "AR"),
)


def discipline_from_sheet_number(sheet_number: str) -> Optional[str]:
    """The discipline the drafter assigned, read off the number they printed."""
    m = _SHEET_ALPHA.match(str(sheet_number or ""))
    if not m:
        return None
    return PREFIX_DISCIPLINE.get(m.group(1).upper())


def discipline_from_title(sheet_title: str) -> Optional[str]:
    t = str(sheet_title or "").upper()
    if not t:
        return None
    for word, code in TITLE_DISCIPLINE:
        if word in t:
            return code
    return None


def set_prefix_count(set_prefixes: Optional[Iterable[str]]) -> Optional[int]:
    """How many distinct discipline prefixes the SET (the file) numbers its
    sheets with, or None when that is not known."""
    if set_prefixes is None:
        return None
    return len({str(p or "").strip().upper() for p in set_prefixes}
               & set(PREFIX_DISCIPLINE))


def discipline_for_page(sheet_number: str = "", sheet_title: str = "",
                        file_discipline: str = "",
                        set_prefixes: Optional[Iterable[str]] = None,
                        file_trade: str = "") -> str:
    """Sheet number, title, file — never the file first.

    `file_discipline` is what `detect_discipline(file_name)` returned. It is
    accepted only for a page that has neither a mappable prefix nor a
    matching title, which in practice is spec pages and unnumbered sheets,
    and it is ignored when it is `other`.

    ── A PREFIX IS EVIDENCE ONLY WHERE THE SET HAS MORE THAN ONE ──────────
    #
    # `set_prefixes` is every sheet-number prefix the file uses (its
    # profile's `title_prefixes`). A prefix distinguishes disciplines only if
    # the set uses more than one: in AR - 3.28.25 (A, GN, RCP, T, Z) or MH
    # (EN, M) the drafter chose a letter per discipline, and the prefix wins.
    #
    # 588 Boyland's design set numbers EVERY sheet 'A.' — floor plans, the
    # lighting plans A.3.0-A.3.1 and the plumbing plans A.4.0-A.4.5 alike —
    # so there 'A' says nothing about discipline, and the TITLE decides.
    #
    # The single prefix is then the fallback BEFORE the file name, not
    # dropped. FA-001 'NOTES, LEGEND, DETAILS AND RISER DIAGRAM' and
    # SSP-010.00 'TYPICAL SAFETY DETAILS-1' name no discipline; their sets'
    # one prefix is right. Skipping it would reach the file name, which is
    # `other` for those files and `ST` — the street — for 588 Boyland's
    # KITCHEN PLAN and SITE PLAN sheets: the defect #642 fixed, back again.
    #
    # `None` means the set is unknown (no text layer): the prefix leads, as
    # it did before this.
    #
    # ── ONE DISCIPLINE PER SHEET IS A KNOWN LIMIT ─────────────────────────
    #
    # A combined sheet gets one answer. 'REFLECTED CEILING PLAN AND
    # LIGHTING PLAN' is AR; the cross-connection set's 3 OF 3, 'NEW 2"
    # COMBINED WATER SERVICE, SPRINKLER WITH DOMESTIC TAKE-OFF PLAN', is SP.
    """
    by_number = discipline_from_sheet_number(sheet_number)
    n = set_prefix_count(set_prefixes)
    if by_number and (n is None or n >= 2):
        return by_number
    by_title = discipline_from_title(sheet_title)
    # "FIRST FLOOR PLAN" names no trade: a number that names one (P-201, SP/SD-002) says whose plan it is
    if by_number in ("ME", "PL", "ST", "SP", "FA", "EL") and by_title == "AR" \
            and discipline_from_title(re.sub(r"\bFLOOR\s+PLANS?\b", " ", str(sheet_title or ""), flags=re.I)) != "AR":
        return by_number
    # A PAGE WITH NO SHEET NUMBER, IN A FILE WHOSE OTHER SHEETS PRINT ONE TRADE: "FIRST FLOOR PLAN" in a plumbing set is that
    # trade's plan, not the architect's. A title that names a trade of its own still wins.
    if file_trade and not str(sheet_number or "").strip() and by_title in (None, "AR"):
        return file_trade
    if by_title:
        return by_title
    if by_number:
        return by_number
    # THE FILE NAME, AND ONLY HERE. `other` is not evidence — it is the
    # absence of a match, and passing it through as a value would make a
    # page that could not be classified indistinguishable from one the file
    # name classified as nothing.
    from_file = str(file_discipline or "").strip()
    return from_file if from_file and from_file != "other" else "other"


def file_sheet_profile(layouts: Iterable[Optional[Dict[str, Any]]]) -> Dict[str, Any]:
    """How much of a file carries its own sheet numbers, and which disciplines
    its text shows."""
    vector = title_pages = 0
    title_prefixes: set = set()
    text_prefixes: set = set()
    for L in layouts:
        if not L or len((L.get("text") or "").strip()) < 100:
            continue
        vector += 1
        tids = sheet_ids(title_region(L))
        if tids:
            title_pages += 1
            title_prefixes |= {_prefix(i) for i in tids}
        text_prefixes |= {_prefix(i) for i in sheet_ids(L.get("text") or "")}
    return {
        "vector_pages": vector,
        "title_id_pages": title_pages,
        "title_prefixes": sorted(p for p in title_prefixes if p in DISCIPLINE_PREFIXES),
        "text_prefixes": sorted(p for p in text_prefixes if p in DISCIPLINE_PREFIXES),
    }


# A one- or two-page file is not a re-issue of the project. On 588 Boyland the
# as-built survey (1 page) and the shed drawing (1 page) were both taken for
# combined sets because their one page had no sheet number.
COMBINED_MIN_VECTOR_PAGES = 3


def looks_combined(profile: Dict[str, Any]) -> bool:
    """Most of its pages have no sheet number in the title block, and there
    are enough of them to be a set."""
    vp = int(profile.get("vector_pages") or 0)
    return (vp >= COMBINED_MIN_VECTOR_PAGES
            and int(profile.get("title_id_pages") or 0) / vp < COMBINED_MAX_TITLE_ID_SHARE)


def combined_set_decision(profile: Dict[str, Any],
                          discipline_sets: Dict[str, Iterable[str]]) -> Optional[Dict[str, Any]]:
    """The skip, with its reason — or None, and the file is indexed.

    Skipped only when BOTH hold: most pages lack a title-block sheet number,
    and every discipline the file shows is already covered by the project's
    own discipline sets. A file whose disciplines cannot be read at all is
    indexed: nothing says it is a duplicate."""
    if not looks_combined(profile):
        return None
    disciplines = set(profile.get("text_prefixes") or [])
    if not disciplines:
        return None
    covering = {name: {p.upper() for p in prefixes}
                for name, prefixes in (discipline_sets or {}).items()}
    covering = {name: ps for name, ps in covering.items() if ps & disciplines}
    covered = set().union(*covering.values()) if covering else set()
    if not disciplines <= covered:
        return None
    vp = int(profile["vector_pages"])
    missing = vp - int(profile["title_id_pages"])
    return {
        "reason": (f"{missing} of {vp} pages have no sheet number in the title block, and "
                   f"every discipline it shows ({', '.join(sorted(disciplines))}) is already "
                   f"indexed from its own set."),
        "disciplines": sorted(disciplines),
        "covered_by": sorted(covering),
        "title_id_pages": int(profile["title_id_pages"]),
        "vector_pages": vp,
    }


__all__ = [
    "file_sheet_profile", "looks_combined", "combined_set_decision", "DISCIPLINE_PREFIXES",
    "discipline_for_page", "discipline_from_sheet_number", "set_prefix_count",
    "discipline_from_title", "PREFIX_DISCIPLINE", "TITLE_DISCIPLINE",
    "COMBINED_MAX_TITLE_ID_SHARE",
    "normalize_glyphs", "split_stacked_fraction", "rebuild_line", "layout_from_dict",
    "page_layouts", "page_dict_from_chars", "drawing_list_index", "file_context", "page_layout_at",
    "SHEET_ID_RE", "sheet_ids", "title_region", "validate_sheet_number",
    "sheet_position", "looks_like_a_sheet_number", "printed_numbers", "own_numbers", "number_facts", "number_doubt", "one_trade", "sheet_pattern",
    "filing_id", "document_type", "issue_date",
    "headings", "classify_block", "notes_from_blocks", "legend_from_blocks",
    "callouts_from_text", "elements_from_evidence", "dimensions_from_text", "material_lines",
    "schedules_from_tables", "name_untitled_tables", "ruled_grids", "SEED_TAGS", "TAG_SOURCE", "tag_vocabulary", "count_tags",
    "fields_from_layout",
]
