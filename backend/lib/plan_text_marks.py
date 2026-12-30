"""EQUIPMENT TAGS THE PICTURE READER MISSED AND THE FILE ITSELF PRINTS.

The equipment pass reads a mechanical sheet's tags from its picture (lib.plan_takeoff.sweep), because many offices draw
their tags as outlines. A picture reader misses a tag here and there: one that a duct line touches, one that sits close to
another word. Where the file also prints its tags as text, the text says every one of them exactly, so a tag that the
picture reader has no read for is taken from the text.

ONLY A TAG THAT STANDS ALONE. The picture reader gives a line of print as one read ("PROVIDE PTAC-7 AT ..." is one line and
no tag), and the file gives it word by word. So a word counts only when no other word stands beside it on its own line, and
only when the page shows ink there: text that is hidden on the sheet is no tag a person could see.

A place where the picture reader read ANOTHER tag is left as it was read: two readings disagree there, and nothing here
decides it. A misread of the same tag is no other tag ("TAC-7" on a printed PTAC-7: the same number, one letter off, and
neither the schedules nor the sheet's text have a TAC-7): there the text is taken.

WHERE THE TEXT PROVES A COUNT (census() for one sheet, prove() for a whole reading). A mark's located labels are proven when,
on every sheet that was read, each of them stands on that tag printed as text, each tag printed is one of them, and nothing
on the sheet could make a printed tag something else than one thing on the plan: see census(). One place that fails takes the
proof from the whole mark, never only from its sheet, and the count is then checked or asked about as any other.

Pure over a lib.plan_page.PlanPage. A sheet with no text layer (tags drawn as outlines) gives nothing, and its reads stay
exactly what they were.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

#: the shape of an equipment tag: letters, a hyphen, a number ("PTAC-7", "ERV-1A")
_MARK = re.compile(r"^[A-Z]{1,6}-\d{1,3}[A-Z]?$")
#: a word this near the next one on the same line (in text heights) is part of a line of print
BESIDE = 1.2
#: ... and is lettered at its size: a room's name in larger letters behind a tag is another print
SAME_LINE = 1.2
#: ... and stands level with it: its top and bottom together are off by less than this many text heights
LEVEL = 0.6
#: the share of a tag's box that is dark where the tag can be seen
INK = 0.03

logger = logging.getLogger(__name__)
Box = Tuple[float, float, float, float]


def _alone(w: Sequence[Any], words: Sequence[Sequence[Any]]) -> bool:
    """no other word on its line, in the direction the word is written"""
    x0, y0, x1, y1 = (float(v) for v in w[1:5])
    across = x1 - x0 >= y1 - y0
    h = (y1 - y0) if across else (x1 - x0)
    for o in words:
        if o is w:
            continue
        a0, b0, a1, b1 = (float(v) for v in o[1:5])
        if not across:                          # written up the sheet: the line runs the other way
            gap, off = max(b0 - y1, y0 - b1), abs(a0 - x0) + abs(a1 - x1)
        else:
            gap, off = max(a0 - x1, x0 - a1), abs(b0 - y0) + abs(b1 - y1)
        oh = (b1 - b0) if across else (a1 - a0)
        if off < LEVEL * h and gap < BESIDE * h and max(oh, h) <= SAME_LINE * max(min(oh, h), 0.1):
            return False
    return True


def _seen(page: Any, box: Box) -> bool:
    try:
        hist = page.render(box, 100).convert("L").histogram()
    except Exception:
        return False
    return sum(hist[:140]) >= INK * max(1, sum(hist))


def printed(page: Any, right_edge: float) -> List[Tuple[str, Box]]:
    """[(tag, box)]: every tag-shaped word the file prints alone on its line, left of the title block."""
    words = list(getattr(page, "directed_word_boxes", None) or [])
    out: List[Tuple[str, Box]] = []
    for w in words:
        t = str(w[0]).strip().upper()
        if _MARK.match(t) and (float(w[1]) + float(w[3])) / 2 <= right_edge and _alone(w, words):
            out.append((t, tuple(float(v) for v in w[1:5])))
    return out


def with_text(reads: Sequence[Tuple[str, float, float, Box]], page: Any, right_edge: float,
              known: Iterable[str] = ()) -> List[Tuple[str, float, float, Box]]:
    """The picture's reads, and after them each tag the file prints where the picture has no read of a tag. `known`: the tags
    of the schedules."""
    out = list(reads)
    marks = [(str(r[0]).upper(), r[3]) for r in reads]
    good = printed(page, right_edge)
    real = _real(known, page)
    for tag, b in good:
        if any(_over(b, o) and _holds(t, plain_tag(tag), real) for t, o in marks):
            continue                            # read there already, as this tag or as another
        if _seen(page, b):
            out.append((tag, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b))
    return out


def _real(known: Iterable[str], page: Any) -> set:
    """every tag there is: the schedules', and all the sheet's text holds"""
    return {plain_tag(t) for t in known} | {plain_tag(t) for w in getattr(page, "directed_word_boxes", None) or [] for t in _TOKEN.findall(str(w[0]).upper())}


def _misread(read: str, tag: str, real: set) -> bool:
    """what the picture read on the printed `tag` is that tag misread: no tag there is, and the same number one letter off, or a
    piece of it ("HP-4" of WSHP-4), or it with what is drawn behind it ("HREF48" of EF-8 on a room's name)"""
    from lib.plan_symbols import _edit
    got = _tags_in(read)
    cut = lambda t: re.match(r"([A-Z]+)(\d+)(.*)", t).groups()  # noqa: E731
    (a, n, z) = cut(tag)

    def in_order(small: str, large: str) -> bool:
        rest = iter(large)
        return all(c in rest for c in small)
    one_off = lambda g: g[1] == n and _edit(g[0], a) + (g[2] != z) <= 1  # noqa: E731
    return bool(got) and not got & real and all(one_off(cut(g)) or len(g) >= 3 and g in tag or in_order(tag, g) for g in got)


def _holds(read: str, tag: str, real: set) -> bool:
    """the picture's read `read` settles the place where `tag` is printed: it is that tag and no more than its rating, or it
    holds another tag. One that runs the tag together with a room's name ("BEDROOM PTAC-7") is no label to the count."""
    got = _tags_in(read)
    if not got or _misread(read, tag, real):
        return False
    return got != {tag} or not re.search(r"[A-Z]{2}", plain_tag(read).replace(tag, "", 1))


def _over(b: Box, o: Box) -> bool:
    """a read (box `o`) stands on the printed word (box `b`)"""
    cx, cy, h = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, min(b[2] - b[0], b[3] - b[1])
    return o[0] - h <= cx <= o[2] + h and o[1] - h / 2 <= cy <= o[3] + h / 2


# ── does the text prove the count? ─────────────────────────────────────────

_TOKEN = re.compile(r"(?<![A-Z0-9])[A-Z]{1,6}-?\d{1,3}[A-Z]?(?![A-Z0-9])")
#: the head of a part of the sheet that is no floor plan at its own size: a tag under it is a picture of one that is on the plan
_PART = re.compile(r"\b(?:KEY ?PLAN|ENLARGED|PART(?:IAL)? PLAN|BLOW ?UP|LEGEND|SYMBOLS?|ABBREVIATIONS|DETAILS?|SCHEDULES?|SECTIONS?|"
                   r"ELEVATIONS?|RISERS?|DIAGRAMS?|SCHEMATIC|ISOMETRIC)\b", re.I)
#: ... and not a note that sends the reader to one
_POINTS = re.compile(r"\b(?:SEE|REFER|REFERENCE|PER|AS|IN|ON|WITH|FOR|TO|AND|OF|BY|THE|SHOWN|PROVIDE|INDICATED)\b|[.;,]\s*$", re.I)
#: a head is lettered this much larger than the tags, or is a line of its own of at most HEAD_WORDS words that is no sentence
HEAD, HEAD_WORDS = 1.25, 5
#: a drawing of its own, in letters no larger than the tags: a floor plan's title by the one reader of titles, or it takes the proof
_DRAWING = re.compile(r"\b(?:PLANS?|LAYOUTS?|DEMOLITION|DEMO|REMOVALS?|ALTERNATES?|OPTIONS?|CONTINUED|CONTINUATION)\b", re.I)
_MATCH_LINE = re.compile(r"\bMATCH ?LINE\b", re.I)
#: the same said in letters drawn as lines, which only the picture reader sees: its reads are too rough for a closed list, so
#: these are the words that are looked for; in printed text too, near a tag
_DRAWN_DOUBT = re.compile(r"\bTYP(?:ICAL)?\b|\(\d{1,2}\)|\bX ?\d\b|\bREQ\b|REQ'?D|\bQTY\b|\bEACH\b|\bEXIST|\(E\)|\bREMOVED?\b|\bRELOCATE|\bFUTURE\b|"
                          r"\bOTHERS\b|\bABOVE\b|\bBELOW\b|\bALTERNATE\b", re.I)
#: printed text with one of these words this near a tag (in its text heights) takes the proof, whether it belongs to the tag or not
NOTE_REACH = 6.0
#: a list of tags (a legend, a schedule): another tag straight over or under this one, this near (in text heights)
LISTED = 4.0
#: the letters of one mark on one sheet differ by no more than this; a key plan's are smaller, an enlarged plan's larger
SAME_SIZE = 1.15
#: a tag only the text says must look like one the picture reader read too: the share of that one's ink found here, and of this one's there
LOOKS, CLEAN = 0.75, 0.30


def plain_tag(t: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(t).upper())


def _tags_in(read: str) -> set:
    """the tags one read of the picture holds, a line of print's too, and one whose hyphen stands between spaces"""
    return {plain_tag(t) for x in (read, re.sub(r"\s*-\s*", "-", read), read.replace(" ", "")) for t in _TOKEN.findall(x)}


def _height(b: Sequence[float]) -> float:
    return min(b[2] - b[0], b[3] - b[1])


def _other_drawing(lines: Sequence[Tuple[str, float, Box]], tag_h: float, right_edge: float, tags: Iterable[str]) -> str:
    """Why this is not a sheet with one floor plan on it, "" when it is: every head in large letters is one floor plan's title
    or says nothing (lib.plan_tag_words), and no line of its own names another drawing."""
    from lib.plan_sheet_roles import several_plans
    from lib.plan_tag_words import floor_title, head_ok
    tags, plans = set(tags), 0
    for t, h, b in lines:
        if (b[0] + b[2]) / 2 > right_edge:
            continue
        big = h >= HEAD * tag_h
        short = len(t.split()) <= HEAD_WORDS and not _POINTS.search(t)
        if big and floor_title(t):
            plans += 2 if several_plans(t) else 1
        elif big and not head_ok(t, tags) or _MATCH_LINE.search(t) or short and _DRAWING.search(t) and not floor_title(t):
            return f"the sheet also shows: {t[:60]}"
    return "the sheet shows several plans" if plans > 1 else ""


def _lines(words: Sequence[Sequence[Any]]) -> List[Tuple[str, float, float]]:
    """[(text, letter height, middle x)] the level lines of print of the sheet"""
    ws = sorted((w for w in words if float(w[3]) - float(w[1]) >= 0.8 * (float(w[4]) - float(w[2])) or len(str(w[0])) < 2),
                key=lambda w: (round(float(w[4]) / 2), float(w[1])))
    out: List[List[Any]] = []
    for w in ws:
        h, last = float(w[4]) - float(w[2]), out[-1] if out else None
        if last and abs(last[3] - float(w[4])) <= 0.4 * h and -h <= float(w[1]) - last[2] <= 1.2 * max(h, last[1]):
            last[0], last[1], last[2] = f"{last[0]} {w[0]}", max(last[1], h), max(last[2], float(w[3]))
        else:
            out.append([str(w[0]), h, float(w[3]), float(w[4]), float(w[1])])
    return [(ln[0], ln[1], (ln[2] + ln[4]) / 2) for ln in out]


def _heads(words: Sequence[Sequence[Any]], tag_h: float, right_edge: float) -> List[str]:
    """the heads of parts of the drawing that are no floor plan (a key plan, a legend, a detail)"""
    return [t for t, h, x in _lines(words) if x <= right_edge and _PART.search(t)
            and (h >= HEAD * tag_h or (len(t.split()) <= HEAD_WORDS and not _POINTS.search(t)))]


def _in_pieces(words: Sequence[Sequence[Any]]) -> List[str]:
    """tags the file prints in two words ("PTAC-" and "7", or the number under the letters): the text does not say them whole"""
    out = []
    heads = [w for w in words if re.fullmatch(r"[A-Z]{1,6}-?", str(w[0]).upper())]
    tails = [w for w in words if re.fullmatch(r"-?\d{1,3}[A-Z]?", str(w[0]).upper())]
    for a in heads:
        h = _height([float(v) for v in a[1:5]])
        for b in tails:
            if not (str(a[0]).endswith("-") or str(b[0]).startswith("-")):
                continue
            dx = max(float(b[1]) - float(a[3]), float(a[1]) - float(b[3]))
            dy = max(float(b[2]) - float(a[4]), float(a[2]) - float(b[4]))
            if dx <= h and dy <= h:
                out.append(plain_tag(str(a[0]) + str(b[0])))
    return out


def _ink(page: Any, b: Box) -> Any:
    import numpy as np
    return np.asarray(page.render((b[0] - 1, b[1] - 1, b[2] + 1, b[3] + 1), 200).convert("L")) < 140


def _looks_like(page: Any, b: Box, known: Sequence[Box]) -> bool:
    """The print at `b` looks like that of the same tag where the picture reader read it too. Words a file holds and does not
    show have other ink under them, or none; ink alone is no proof that the tag can be seen."""
    import numpy as np
    try:
        here = _ink(page, b)
        for o in known:
            if (o[2] - o[0] >= o[3] - o[1]) != (b[2] - b[0] >= b[3] - b[1]) or abs((o[2] - o[0]) - (b[2] - b[0])) > 2 or abs((o[3] - o[1]) - (b[3] - b[1])) > 2:
                continue
            there = _ink(page, o)
            for dy in range(-3, 4):
                for dx in range(-3, 4):
                    h, w = min(here.shape[0], there.shape[0]), min(here.shape[1], there.shape[1])
                    m = np.roll(there[:h, :w], (dy, dx), (0, 1))
                    both = float((m & here[:h, :w]).sum())
                    if both >= LOOKS * max(1, m.sum()) and both >= CLEAN * max(1, here[:h, :w].sum()):
                        return True
    except Exception:
        logger.warning("a printed tag could not be compared", exc_info=True)
    return False


def census(reads: Sequence[Any], page: Any, right_edge: float, known: Iterable[str] = ()) -> Dict[str, Any]:
    """What one sheet's text says about its tags, `reads` being the picture's own. {"blind": why no tag of the sheet is
    proven, "", "printed": {tag: [box]}, "bad": {tag: why}}, tags as plain_tag() writes them.

    Refused, each because the text would otherwise prove too much: a sheet with no text; a sheet that also holds a key plan, a
    legend, a detail, an enlarged or a second plan; a tag printed in a line of words, in pieces, in the title block, twice in
    one place, or where nobody can see it; one read by the picture and not printed; one the picture reads as another tag; one
    in a list; one lettered at two sizes; one with print of its own that is not known to say nothing (lib.plan_tag_words)."""
    from lib import plan_tag_words as TW
    words = list(getattr(page, "directed_word_boxes", None) or [])
    no_ink = getattr(page, "no_ink", False)     # a sheet's stored print (lib.plan_printed_count), which asks for the picture's own reads instead
    if not words:
        return {"blind": "the sheet has no text", "printed": {}, "bad": {}}
    bad: Dict[str, str] = {}
    fail = lambda t, why: bad.setdefault(plain_tag(t), why)  # noqa: E731
    marks = [(t, r[3]) for r in reads for t in [str(r[0]).upper()] if _tags_in(t)]
    good, real = printed(page, right_edge), _real(known, page)
    at = {b for _t, b in good}
    on: Dict[str, List[Box]] = {}
    every: List[Tuple[str, Box]] = []
    for w in words:
        b = tuple(float(v) for v in w[1:5])
        for t in _TOKEN.findall(str(w[0]).upper()):
            every.append((plain_tag(t), b))
            if b not in at:
                fail(t, "it is printed in a note, a list or the title block")
    for t in _in_pieces(words):
        fail(t, "it is printed in pieces")
    alone: List[Tuple[str, Box]] = []
    tags = {t for t, _b in good}
    rest = TW.lines(w for w in words if tuple(float(v) for v in w[1:5]) not in at)
    for t, b in good:
        k, h = plain_tag(t), _height(b)
        across = b[2] - b[0] >= b[3] - b[1]
        said = [_tags_in(r) for r, o in marks if _over(b, o) and not _misread(r, k, real)]
        if any(k in s for s in said):           # read there as itself: a scrap of it at the edge of a second look is no tag
            said = [s for s in said if k in s or s & real]
        if any(s and k not in s for s in said):
            fail(k, "the picture reads another tag there")
            for s in said:
                for x in s:
                    fail(x, "the text prints another tag there")
        if not any(k in s for s in said):
            alone.append((k, b))
        if any(_same_box(b, o) for o in on.get(k, ())):
            fail(k, "it is printed twice in one place")
        for w in words:
            o = tuple(float(v) for v in w[1:5])
            if o == b:
                continue
            dy = max(o[1] - b[3], b[1] - o[3])
            if across and _MARK.match(str(w[0]).upper()) and plain_tag(w[0]) != k and abs(o[0] - b[0]) <= 1.0 and 0 <= dy <= LISTED * h:
                fail(k, "it stands in a list")
        for line, lh, _o in TW.belongs(b, rest):
            if not TW.harmless(line, tags, big=lh >= HEAD * h):
                fail(k, f"print beside it may say something about it: {line[:40]}")
        for line, _lh, o in rest:                # a little further off: only a word that says it
            if _DRAWN_DOUBT.search(line) and max(TW._gaps(b, o, True)) <= NOTE_REACH * h and not TW.harmless(line, tags):
                fail(k, f"print near it may say something about it: {line[:40]}")
        near = (b[0] - 3 * h, b[1] - 1.5 * h, b[2] + 3 * h, b[3] + 1.5 * h)
        for r in reads:
            if _DRAWN_DOUBT.search(str(r[0])) and r[3][0] < near[2] and r[3][2] > near[0] and r[3][1] < near[3] and r[3][3] > near[1]:
                fail(k, f"print beside it may say something about it: {str(r[0])[:40]}")
        if not no_ink and not _seen(page, b):
            fail(k, "it cannot be seen")
        on.setdefault(k, []).append(b)
    for k, bs in on.items():
        hs = [_height(b) for b in bs]
        if max(hs) > SAME_SIZE * min(hs):
            fail(k, "it is lettered at two sizes")
    for k, b in alone:                          # only the text says it: it has to look like one that both say
        if not no_ink and k not in bad and not _looks_like(page, b, [o for o in on[k] if (k, o) not in alone]):
            fail(k, "it could not be seen for certain")
    for r, o in marks:
        for t in _tags_in(r):
            if not any((k == t or _misread(t, k, real)) and _over(b, o) for k, b in every):
                fail(t, "it is drawn and not printed as text")
    blind = ""
    if on:
        from lib.plan_plumbing_fixtures import drawing_titles
        tag_h = max(_height(b) for bs in on.values() for b in bs)
        heads = _heads(words, tag_h, right_edge) + _heads([(r[0], *r[3]) for r in reads if not _tags_in(str(r[0]))], tag_h, right_edge)
        blind = f"the sheet also shows: {heads[0][:60]}" if heads else _other_drawing(TW.lines(words), tag_h, right_edge, tags)
        if not blind and len(drawing_titles(words, right_edge)) > 1:
            blind = "the sheet shows several plans"
        if not blind:
            note = TW.note_against(rest, tags)
            blind = f"a note on the sheet says of its equipment: {note[:80]}" if note else ""
    return {"blind": blind, "printed": on, "bad": bad}


def _same_box(a: Box, b: Box) -> bool:
    h = _height(a)
    return abs(a[0] - b[0]) < h and abs(a[1] - b[1]) < h


class Reads(list):
    """a sheet's labels, with what its own text says about them (census())"""
    census: Optional[Dict[str, Any]] = None


def prove(rows: Iterable[Dict[str, Any]], sheets: Dict[Any, Any]) -> None:
    """payload["tag_printed"] = True on every located row of a mark whose count the text proves on each sheet of `sheets`
    ({page: the sheet's Reads, or None for one that could not be read}). A mark that is not proven says nothing, and that it was
    looked at is said on every row (`text_checked`): what is stored of the sheets never proves it afterwards."""
    rows, seen = list(rows), {k: getattr(v, "census", None) for k, v in sheets.items()}
    for r in rows:
        if r.get("label") and any(seen.values()) and (r.get("page_id") or (r.get("file_id"), r.get("page_number"))) in seen:
            r["payload"]["text_checked"] = True
    if not seen or any(not c or c["blind"] == "the sheet has no text" for c in seen.values()):
        return
    of: Dict[Tuple[str, str], Dict[Any, List[Dict[str, Any]]]] = {}
    for r in rows:
        if r.get("label") and (r.get("page_id") or (r.get("file_id"), r.get("page_number"))) in seen:
            of.setdefault((str((r.get("payload") or {}).get("family")), str(r["label"])), {}).setdefault(
                r.get("page_id") or (r.get("file_id"), r.get("page_number")), []).append(r)
    for (_family, tag), by in of.items():
        k = plain_tag(tag)
        if all(k not in c["bad"] and len(c["printed"].get(k, ())) == len(by.get(p, ())) and not (c["blind"] and k in c["printed"])
               and all(any(r.get("bbox") and _over(b, r["bbox"]) for r in by.get(p, ())) for b in c["printed"].get(k, ()))
               for p, c in seen.items()):
            for rs in by.values():
                for r in rs:
                    r["payload"]["tag_printed"] = True


def on_sheet(reads: Any, page: Any, segs: Any, known: Iterable[str] = ()) -> Any:
    """with_text() for a sheet of the pass, up to its title block as the picture reader is (plan_takeoff.sweep), and its
    census(). The picture reader's own labels stand whatever happens here: a sheet it could read is never lost to this."""
    if not getattr(page, "directed_word_boxes", None):
        return reads
    try:
        from lib.plan_cells import title_block_edge
        edge = title_block_edge(segs, page.width, page.height)
        out = Reads(with_text(list(reads or []), page, edge, known))
    except Exception:
        logger.warning("the tags a sheet prints as text were not looked at", exc_info=True)
        return reads
    try:
        out.census = census(list(reads or []), page, edge, known)
    except Exception:
        logger.warning("whether a sheet's text proves its tags was not looked at", exc_info=True)
    return out
