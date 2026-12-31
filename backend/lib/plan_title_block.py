"""Sheet number and title read from a set's text layer. No paid call.

A title block is a table drawn in the same place on most sheets of a set, so
its position is LEARNT from the set rather than assumed: the number cell is
the place where sheet-number-shaped strings repeat from page to page with a
different value on each.

Three places can name a sheet:
  * the title block  - the cell labelled SHEET TITLE / DRAWING TITLE / TITLE,
                       or the block beside the number;
  * the caption      - the name drawn under a drawing, above its scale note;
  * the drawing list - the id/title table on a cover sheet.
The indexer's model title, when there is one, is a fourth.

Two that agree settle it. One alone is used and marked. Two that disagree are
both named and neither is chosen.

Every position is in DISPLAY space (after /Rotate), and every line is laid out
in its own reading frame (u along the text, v down the stack of lines), so a
title block whose text runs up the sheet reads like any other.
"""
from __future__ import annotations

import logging
import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Sequence

from lib.plan_sheet_roles import TWO_TRADES
from lib.plan_title_floors import TITLE_CUT

log = logging.getLogger(__name__)

SETTLED, SINGLE, CONFLICT, MISSING = "settled", "single", "conflict", "missing"
PARTIAL = "part of the title not read"

# ── words and lines ──────────────────────────────────────────────────────


def _frame(x0: float, y0: float, x1: float, y1: float, d: str):
    """A display box in the reading frame of direction d: (u0, v0, u1, v1)."""
    if d == "rtl":
        return (-x1, -y1, -x0, -y0)
    if d == "ttb":
        return (y0, -x1, y1, -x0)
    if d == "btt":
        return (-y1, x0, -y0, x1)
    return (x0, y0, x1, y1)


def _union(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def lines_from_words(words: Iterable[tuple]) -> List[Dict[str, Any]]:
    """[(text, x0, top, x1, bottom, direction)] -> lines. Words on one baseline
    and close together are one line; a wide gap ends it (the next cell)."""
    by_dir: Dict[str, list] = {}
    for t, x0, y0, x1, y1, d in words:
        t = str(t or "").strip()
        if not t:
            continue
        u0, v0, u1, v1 = _frame(x0, y0, x1, y1, d)
        by_dir.setdefault(d, []).append((v0, v1, u0, u1, t, (x0, y0, x1, y1)))
    out: List[Dict[str, Any]] = []
    for d, ws in by_dir.items():
        ws.sort(key=lambda w: ((w[0] + w[1]) / 2, w[2]))
        rows: List[list] = []
        for w in ws:
            mid, size = (w[0] + w[1]) / 2, w[1] - w[0]
            if rows:
                last = rows[-1][0]
                if abs(mid - (last[0] + last[1]) / 2) <= 0.45 * max(size, last[1] - last[0]):
                    rows[-1].append(w)
                    continue
            rows.append([w])
        for row in rows:
            row.sort(key=lambda w: w[2])
            seg = [row[0]]
            for w in row[1:]:
                if w[4] == seg[-1][4] and w[2] < seg[-1][3]:      # the same word drawn twice (faux bold)
                    continue
                size = max(w[1] - w[0], seg[-1][1] - seg[-1][0])
                ratio = (w[1] - w[0]) / max(seg[-1][1] - seg[-1][0], 0.1)
                if w[2] - seg[-1][3] <= 1.3 * size and 0.6 <= ratio <= 1.67:
                    seg.append(w)
                else:
                    out.append(_line(seg, d))
                    seg = [w]
            out.append(_line(seg, d))
    return out


def _line(seg, d):
    text = " ".join(w[4] for w in seg)
    return {"text": text, "dir": d, "box": _union([w[5] for w in seg]),
            "u0": min(w[2] for w in seg), "u1": max(w[3] for w in seg),
            "v0": min(w[0] for w in seg), "v1": max(w[1] for w in seg),
            "size": max(w[1] - w[0] for w in seg)}


def page_text(page) -> Dict[str, Any]:
    """One pdfplumber page as {w, h, lines}. Display space, origin removed."""
    from lib.plan_page import _word_boxes_by_direction
    try:
        ox, oy = float(page.bbox[0]), float(page.bbox[1])
    except Exception:
        ox = oy = 0.0
    w, h = float(page.width), float(page.height)
    words = _word_boxes_by_direction(page)
    if words and (abs(ox) > 0.5 or abs(oy) > 0.5):
        # words are reported in the box's own coordinates on some pages and
        # from zero on others: move them only if that puts more on the sheet
        def on(dx, dy):
            return sum(1 for q in words if 0 <= q[1] - dx <= w and 0 <= q[2] - dy <= h)
        if on(ox, oy) > on(0.0, 0.0):
            words = [(t, x0 - ox, y0 - oy, x1 - ox, y1 - oy, d) for t, x0, y0, x1, y1, d in words]
    from lib import plan_text as pt
    page = {"w": w, "h": h, "lines": lines_from_words(words)}
    try:
        page["numbers"] = pt.printed_numbers(page)          # of the whole page, before it is cut down
    except Exception as e:                                  # noqa: BLE001 - the page is then named as before
        log.warning("title block: the numbers of a page unread: %r", e)
    return _slim(page)


def _slim(page: Dict[str, Any]) -> Dict[str, Any]:
    """Only what the set read looks at, so a file's pages can be held together:
    the margins, the scale notes and the lines around them. A page listing
    five or more sheet numbers is a cover and is kept whole."""
    lines = page["lines"]
    listed = sum(1 for ln in lines
                 if is_number(re.sub(r"^\d{1,3}[.)]?\s+", "", ln["text"]).split(" ")[0]))
    if listed >= 5:
        return page
    scales = [ln for ln in lines if _SCALE_LINE.search(ln["text"])]

    def keep(ln):
        return _in_margin(page, ln) or any(
            ln is s or (ln["dir"] == s["dir"] and abs(ln["v0"] - s["v0"]) <= 6 * max(ln["size"], s["size"]))
            for s in scales)

    return dict(page, lines=[ln for ln in lines if keep(ln)])


# ── what a line is ───────────────────────────────────────────────────────

# 'A-101', 'A-101.00', 'A101', 'A.101', 'A1.01', 'FA-001', 'DM-101.01', 'S-2'
# or two trades' codes on one sheet, 'SP/SD-002.00' (plan_sheet_roles.TWO_TRADES)
_NUMBER = re.compile(rf"(?:{TWO_TRADES}/{TWO_TRADES}(?=[-.])|[A-Z]{{1,3}})" + r"(?:[-.]\d{1,4}(?:\.\d{1,3}){0,2}|\d{3}(?:\.\d{1,3})?|\d\.\d{1,3})[A-Z]?")
_NUMBER_LABEL = re.compile(r"^(?:SHEET|DRAWING|DWG)\.?\s*(?:NO|NUMBER|NUM|#)\.?\s*:?$", re.I)
_TITLE_LABEL = re.compile(r"^(?:(?:SHEET|DRAWING|DWG)\.?\s*)?(?:TITLE|NAME)\s*[:\-]?\s*(.*)$", re.I)
_LABEL = re.compile(
    r"^(?:DATE|SCALE|DRAWN|DRAWING|SHEET|DWG|CHECK(?:ED)?|APPROVED|SEAL|SIGNATURE|PROJECT|CLIENT|OWNER|"
    r"ARCHITECT|ENGINEER|CONSULTANTS?|REVISIONS?|ISSUE[DS]?|JOB|DOB|BIN|BLOCK|LOT|ADDRESS|NOTES? TO|"
    r"PROFESSIONAL|KEY ?PLAN|SITE ?MAP|NORTH|REV\.?|NO\.?|SHT|APPLICATION|PERMIT)\b[^a-z]{0,30}[:#]", re.I)
_BARE_LABEL = re.compile(
    r"^(?:DATE|SCALE|DRAWN(?: BY)?|DRAWING(?: BY| NO\.?| NUMBER)?|SHEET(?: NO\.?| NUMBER| SIZE)?|DWG(?: NO\.?)?|"
    r"CHECK(?:ED)?(?: BY)?|APPROVED(?: BY)?|SEAL(?: (?:AND|&) SIGNATURE)?|PROJECT(?: NO\.?| NAME)?|REVISIONS?|"
    r"REV\.?|NO\.?|OF|AS NOTED|AS SHOWN|JOB(?: NO\.?| NUMBER)?|DOB[A-Z ]*)$", re.I)
_PAGE_COUNT = re.compile(r"^(?:PAGE\s*(?:NO\.?)?\s*)?\(?\s*\d+(?:\s+\d+)?\s*OF\s*\d+\s*\)?$", re.I)
_DATE = re.compile(r"^[\s\d/.\-:]+$")
_SCALE_LINE = re.compile(r"\bSCALE\b\s*[:=]|\d\s*/\s*\d+\s*[\"”]\s*=|\d\s*[\"”]\s*=\s*\d|^SCALE\b.*\bN\.?T\.?S\b|^N\.T\.S\.?$", re.I)
_DRAWING_WORD = re.compile(
    r"\b(PLANS?|ELEVATIONS?|SECTIONS?|DIAGRAMS?|DETAILS?|SCHEDULES?|RISERS?|NOTES|LEGEND|FRAMING|FOUNDATION|"
    r"COVER|TITLE SHEET|VIEWS?|SURVEY|ANALYSIS|CALCULATIONS?|SPECIFICATIONS?)\b", re.I)


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s or "").upper()


def is_number(text: str) -> bool:
    from lib import plan_text as pt
    t = _squash(text)
    return bool(_NUMBER.fullmatch(t)) and not pt.names_no_sheet(t)


def may_be_number(text: str) -> bool:
    """Whether what a model read on a scan can be a sheet's number at all: also the short "A1" and "S2" of a small set, which on a
    page with a text layer are too like a construction class to be taken from its words."""
    t = _squash(text)
    return is_number(t) or bool(re.fullmatch(r"(?!(?:OF|PG|PP|SH|NO)\d)[A-Z]{1,2}\d{1,2}[A-Z]?", t))


def _is_label(text: str) -> bool:
    t = text.strip()
    return bool(_BARE_LABEL.match(t.rstrip(":").strip()) or _LABEL.match(t) or _NUMBER_LABEL.match(t)
                or (t.endswith((":", "#")) and len(t) <= 30))


def _value_like(text: str) -> bool:
    if "(cid:" in text or _PAGE_COUNT.match(text.strip()):   # unmapped glyphs; "3 of 16"
        return False
    return bool(re.search(r"[A-Za-z]{2}", text)) and not _DATE.match(text) and not is_number(text)


def _centre(page, ln):
    b = ln["box"]
    return ((b[0] + b[2]) / 2 / page["w"], (b[1] + b[3]) / 2 / page["h"])


def _in_margin(page, ln) -> bool:
    x, y = _centre(page, ln)
    return x >= 0.72 or y >= 0.78


# ── the number cell ──────────────────────────────────────────────────────

_CELL_TOL = 0.035


def _candidates(page):
    return [ln for ln in page["lines"] if _in_margin(page, ln) and is_number(ln["text"])]


def learn_number_cell(pages: Sequence[Dict[str, Any]]) -> Optional[Dict[str, float]]:
    """{"x", "y", "size", "pages"}: where this set prints its sheet numbers, or
    None. A place qualifies on two or more pages showing different values."""
    cands = []
    for i, pg in enumerate(pages):
        if pg:
            for ln in _candidates(pg):
                x, y = _centre(pg, ln)
                cands.append((i, x, y, ln["size"] / pg["h"], _squash(ln["text"])))
    best = None
    for _i, x, y, size, _t in cands:
        near = [c for c in cands if abs(c[1] - x) <= _CELL_TOL and abs(c[2] - y) <= _CELL_TOL
                and 0.7 <= c[3] / max(size, 1e-6) <= 1.45]
        npages = len({c[0] for c in near})
        distinct = len({c[4] for c in near})
        if npages < 2 or distinct < 2:
            continue
        score = (min(npages, distinct), size, x + y)
        if best is None or score > best[0]:
            best = (score, {"x": x, "y": y, "size": size, "pages": npages})
    if not best:
        return None
    total = sum(1 for p in pages if p)
    return best[1] if best[1]["pages"] >= max(2, 0.25 * total) else None


def _number_line(page, cell) -> Optional[tuple]:
    """(line, how) for the sheet's own number, or None."""
    cands = _candidates(page)
    if not cands:
        return None
    if cell:
        near = [ln for ln in cands
                if abs(_centre(page, ln)[0] - cell["x"]) <= _CELL_TOL * 1.5
                and abs(_centre(page, ln)[1] - cell["y"]) <= _CELL_TOL * 1.5]
        if near:
            return max(near, key=lambda ln: ln["size"]), "cell"
    for lab in page["lines"]:
        if not _NUMBER_LABEL.match(lab["text"].strip()):
            continue
        near = [ln for ln in cands if ln["dir"] == lab["dir"]
                and -lab["size"] <= ln["v0"] - lab["v1"] <= 6 * ln["size"]
                and ln["u0"] - 3 * ln["size"] <= lab["u1"] and ln["u1"] + 3 * ln["size"] >= lab["u0"]]
        if near:
            return min(near, key=lambda ln: ln["v0"] - lab["v1"]), "label"
    if cell:
        return None                 # this set has a place for its numbers; nothing elsewhere is taken for one
    corner = [ln for ln in cands if _centre(page, ln)[0] >= 0.8 and _centre(page, ln)[1] >= 0.8]
    if corner:
        big = max(ln["size"] for ln in corner)
        top = [ln for ln in corner if ln["size"] >= 0.95 * big]
        if len({_squash(ln["text"]) for ln in top}) == 1:
            return top[0], "corner"
    return None


# ── the title block title ────────────────────────────────────────────────

def _strip_box(page, number) -> tuple:
    """The part of the sheet the title block occupies, told from where its
    number is: a right-hand column, or a bottom band."""
    x, y = _centre(page, number)
    w, h = page["w"], page["h"]
    if x >= 0.75:
        return (min(number["box"][0] - 0.06 * w, 0.82 * w), 0.0, w, h)
    return (0.0, min(number["box"][1] - 0.08 * h, 0.8 * h), w, h)


def _inside(box, ln) -> bool:
    b = ln["box"]
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def _tidy(title: str) -> str:
    """A stray number after the last word is not part of the title."""
    return re.sub(r"\b(PLANS?)\s+\d{1,3}$", r"\1", title, flags=re.I)


#: what a revision block prints. Never a sheet's title, wherever it is labelled.
_REVISION = re.compile(r"\b(?:REVIS(?:ED|IONS?)|ISSUED|(?:RE)?SUBMISSION|SUBMITTED|OBJECTIONS?|ADDENDUM|BULLETIN|PER\s+DOB|"
                       r"COMMENTS|PERMIT\s+SET|FILING|FOR\s+APPROVAL|(?:PE|RA|DOB)['\u2019]?S?\s+APPROVAL)\b", re.I)
_MAX_TITLE_LINES = 6


_JOINER = re.compile(r"^(?:&|\+|/|-|\u2013|,)$")


def _set_as_one(a, b) -> bool:
    """b is set directly under a as more of the same text: the same size, tight and overlapping it."""
    return (a is not b and not _is_label(a["text"].strip()) and _value_like(a["text"].strip())
            and 0.92 <= b["size"] / max(a["size"], 0.1) <= 1.08 and -0.6 * a["size"] <= b["v0"] - a["v1"] <= 0.5 * a["size"]
            and b["u0"] <= a["u1"] and b["u1"] >= a["u0"])


def _labelled_title(page, strip) -> Optional[tuple]:
    """(title, whole) from the cell labelled SHEET TITLE / DRAWING TITLE / TITLE, or None. The cell is everything under the label
    down to the next label (or the sheet number): EVERY line of it is the title, whatever its size or spacing. `whole` is False
    when a line of the cell could not be read into it."""
    span = min(page["w"], page["h"])
    labels = []
    for lab in page["lines"]:
        m = _TITLE_LABEL.match(lab["text"].strip())
        if not m or (strip and not _inside(strip, lab)) or (not strip and not _in_margin(page, lab)):
            continue
        labels.append((0 if re.match(r"(?i)(?:sheet|drawing|dwg)", lab["text"].strip()) else 1, lab["v0"], lab, m))
    for _rank, _v, lab, m in sorted(labels, key=lambda t: (t[0], -t[1])):
        inline = m.group(1).strip(" :-")
        if inline and _value_like(inline) and not _REVISION.search(inline):
            return _tidy(inline), True
        # across, the cell runs from its label: drawing text beside the title block is outside it
        band = sorted((ln for ln in page["lines"]
                       if ln is not lab and ln["dir"] == lab["dir"] and ln["v0"] >= lab["v1"] - 0.3 * lab["size"]
                       and ln["v0"] - lab["v1"] <= 0.2 * span and (not strip or _inside(strip, ln))
                       and lab["u0"] - 0.03 * span <= (ln["u0"] + ln["u1"]) / 2 <= lab["u0"] + 0.25 * span),
                      key=lambda ln: (ln["v0"], ln["u0"]))
        # "... COMPLIANCE / SHEET": set as one with the line above, it ends the title and labels nothing
        ends = [ln for ln in band if _squash(ln["text"]) in ("SHEET", "DRAWING") and any(_set_as_one(a, ln) for a in band)]
        closers = [ln["v0"] for ln in band if ln not in ends and (_is_label(ln["text"].strip()) or is_number(ln["text"].strip()))
                   and ln["u0"] <= lab["u0"] + 0.25 * span and ln["u1"] >= lab["u0"] - 0.03 * span]
        closer = min(closers, default=None)
        # the next cell starts at its label: a value set on the label's own line is that cell's, however tall
        cell = [ln for ln in band if closer is None or (ln["v0"] + ln["v1"]) / 2 < closer]
        got, whole = [], True
        for ln in cell:
            t = ln["text"].strip()
            if ln not in ends and (_is_label(t) or is_number(t)):
                continue                              # a label beside the title, not a line of it
            if _DATE.match(t) or _REVISION.search(t) or (_PAGE_COUNT.match(t) and "(" not in t):
                continue
            open_bracket = bool(got) and got[-1]["text"].count("(") > got[-1]["text"].count(")")
            joiner = bool(got) and _JOINER.match(t)     # "&" on its own line between two halves of a title
            if not (_value_like(t) or joiner or _PAGE_COUNT.match(t) or (open_bracket and t.endswith(")") and len(t) <= 8)):
                whole = False
                continue
            got.append(ln)
        if closer is None and got:
            # no next label closes the cell: it is the lines that follow one another from the label
            run = [got[0]]
            for ln in got[1:]:
                if ln["v0"] - run[-1]["v1"] > 2.0 * max(ln["size"], run[-1]["size"]):
                    break
                run.append(ln)
            got = run
        while got and _JOINER.match(got[-1]["text"].strip()):
            got, whole = got[:-1], False              # joined to nothing: the other half was not read
        if len(got) > _MAX_TITLE_LINES:
            got, whole = got[:_MAX_TITLE_LINES], False
        if not got:
            got = [ln for ln in page["lines"]
                   if ln is not lab and ln["dir"] == lab["dir"] and abs(ln["v0"] - lab["v0"]) <= 0.5 * lab["size"]
                   and 0 <= ln["u0"] - lab["u1"] <= 0.1 * span and _value_like(ln["text"])
                   and not _is_label(ln["text"]) and not _REVISION.search(ln["text"])][:1]
        if got:
            return _tidy(" ".join(ln["text"].strip() for ln in got)), whole
    return None


#: a drawing's caption says its scale; a sheet's title does not
_NOT_TO_SCALE = re.compile(r"\bN\.\s?T\.\s?S\b|\bNTS\b", re.I)


def _adjacent_title(page, number, strip, repeated) -> Optional[tuple]:
    """No label: the block beside the number. Lines that most sheets repeat
    (firm, address, project) are not a sheet's title."""
    span = min(page["w"], page["h"])

    def ok(ln, repeats=False):
        t = ln["text"].strip()
        return (ln["dir"] == number["dir"] and _inside(strip, ln) and _value_like(t) and not _is_label(t)
                and not _REVISION.search(t) and not _NOT_TO_SCALE.search(t) and (repeats or _squash(t) not in repeated or _DRAWING_WORD.search(t)) and abs(ln["v0"] - number["v0"]) <= 0.25 * span
                and abs((ln["u0"] + ln["u1"]) / 2 - (number["u0"] + number["u1"]) / 2) <= 0.22 * span)

    near = [ln for ln in page["lines"] if ln is not number and ok(ln)]
    # a line most sheets repeat ("HVAC PLANS") may finish a title, never start one
    own = [ln for ln in near if _squash(ln["text"].strip()) not in repeated]
    named = [ln for ln in own if _DRAWING_WORD.search(ln["text"])]
    pool = named or (own if repeated else [])
    if not pool:
        return None
    # a title sits in the number's column: a drawing's own caption beside the block, however big, comes after it
    def aside(ln):
        return abs((ln["u0"] + ln["u1"]) - (number["u0"] + number["u1"])) / 2 > (number["u1"] - number["u0"]) / 2 + 0.03 * span

    seed = min(pool, key=lambda ln: (aside(ln), -round(ln["size"]), abs(ln["v0"] - number["v0"])))
    # a line most sheets repeat CONTINUES a title when it is set as one with it: the same size, tight and under it
    also = [ln for ln in page["lines"] if ln is not number and ok(ln, repeats=True) and ln not in near]

    def gap(ln, b):
        return max(ln["v0"] - b["v1"], b["v0"] - ln["v1"])

    block = [seed]
    grew = True
    while grew and len(block) < _MAX_TITLE_LINES:
        grew = False
        for ln in near + also:
            if ln in block or not 0.8 <= ln["size"] / max(seed["size"], 0.1) <= 1.25:
                continue
            if ln in near:
                # lines set tight overlap a little; a line on the same baseline is another cell
                fits = any(-0.6 * seed["size"] <= gap(ln, b) <= 1.0 * seed["size"] for b in block)
            else:
                fits = 0.92 <= ln["size"] / seed["size"] <= 1.08 and any(
                    -0.6 * seed["size"] <= gap(ln, b) <= 0.5 * seed["size"] and ln["u0"] <= b["u1"] and ln["u1"] >= b["u0"]
                    for b in block)
            if fits and len(block) < _MAX_TITLE_LINES:
                block.append(ln)
                grew = True
    # a line set against the block that is not in it was left out: the title is not whole
    whole = not any(ln not in block and _squash(ln["text"].strip()) not in repeated
                    and any(-0.6 * seed["size"] <= max(ln["v0"] - b["v1"], b["v0"] - ln["v1"]) <= 1.0 * seed["size"]
                            and ln["u0"] <= b["u1"] and ln["u1"] >= b["u0"] for b in block)
                    for ln in near)
    return _tidy(" ".join(ln["text"].strip() for ln in sorted(block, key=lambda ln: ln["v0"]))), whole


# ── captions under drawings ──────────────────────────────────────────────

def captions(page, strip=None) -> List[str]:
    """The names printed directly above a scale note, outside the title block."""
    out: List[str] = []
    lines = page["lines"]
    for sc in lines:
        if not _SCALE_LINE.search(sc["text"]) or (strip and _inside(strip, sc)):
            continue
        above = [ln for ln in lines
                 if ln is not sc and ln["dir"] == sc["dir"] and -0.4 * ln["size"] <= sc["v0"] - ln["v1"] <= 2.5 * ln["size"]
                 and ln["u0"] <= sc["u1"] and ln["u1"] >= sc["u0"] and ln["size"] >= 0.9 * sc["size"]
                 and _value_like(ln["text"]) and not _SCALE_LINE.search(ln["text"])]
        if not above:
            continue
        ln = min(above, key=lambda a: sc["v0"] - a["v1"])
        text = re.sub(r"^\s*\d{1,2}\s+(?=[A-Z])", "", ln["text"]).strip(" :-")
        if _DRAWING_WORD.search(text) and len(text) <= 90 and text not in out:
            out.append(text)
    return out


# ── the drawing list ─────────────────────────────────────────────────────

#: a title-block field with its value ("DRAWN: ED"), which sits beside a sheet number as a drawing list's row does
_FIELD = re.compile(r"^\s*(?:DRAWN|DRN|CHECKED|CHK|APPROVED|DESIGNED|DATE|SCALE|JOB|PROJECT|PROJ|DWG|SHEET|REV|SEAL)\b[^:]{0,12}:", re.I)


def drawing_list(page) -> Dict[str, str]:
    """sheet id -> title, from a page that prints at least five id rows."""
    rows: Dict[str, str] = {}
    lines = page["lines"]
    for ln in lines:
        if ln["dir"] != "ltr" or _in_margin(page, ln) and _centre(page, ln)[0] >= 0.85:
            continue
        m = re.match(r"^(?:\d{1,3}[.)]?\s+)?(\S+)(?:\s+(.*))?$", ln["text"].strip())
        if not m or not is_number(m.group(1)):
            continue
        sid, rest = _squash(m.group(1)), (m.group(2) or "").strip(" :-")
        if not (rest and _value_like(rest)):
            right = sorted((o for o in lines if o["dir"] == ln["dir"] and o is not ln
                            and abs((o["v0"] + o["v1"]) - (ln["v0"] + ln["v1"])) <= 1.2 * ln["size"]
                            and 0 <= o["u0"] - ln["u1"] <= 0.3 * page["w"]), key=lambda o: o["u0"])
            right = [o for o in right if not _DATE.match(o["text"])]
            rest = right[0]["text"].strip(" :-") if right else ""
        if rest and _value_like(rest) and not _is_label(rest) and not _FIELD.match(rest):
            rows.setdefault(sid, rest)
    return rows if len(rows) >= 5 else {}


# ── agreement ────────────────────────────────────────────────────────────

_ORDINALS = {"FIRST": "1ST", "SECOND": "2ND", "THIRD": "3RD", "FOURTH": "4TH", "FIFTH": "5TH",
             "SIXTH": "6TH", "SEVENTH": "7TH", "EIGHTH": "8TH", "NINTH": "9TH", "TENTH": "10TH"}
_FILLER = {"PROPOSED", "NEW", "THE", "AND", "OF", "SHEET", "DRAWING"}


def _words(title: str) -> set:
    out = set()
    for w in re.findall(r"[A-Z0-9]+", str(title or "").upper().replace("BULKEAD", "BULKHEAD")):
        w = _ORDINALS.get(w, w)
        if len(w) > 3 and w.endswith("S") and not w.endswith("SS"):
            w = w[:-1]
        if w not in _FILLER:
            out.add(w)
    return out


def _floors(title: str) -> set:
    """The floors a title names. "4TH & ROOF PLANS" leaves out the word FLOOR: too little to file a sheet under that floor, and
    enough to compare it with the other name printed for the same sheet."""
    from lib import plan_title_floors as tf
    got = tf.parse(title)
    if got.get("tokens"):
        return set(got["tokens"])
    whys = got.get("unparsed") or []
    return set(got.get("partial_tokens") or []) if whys and all(w.startswith("an ordinal with no FLOOR word") for w in whys) else set()


_LEVEL_WORDS = {"GROUND", "CELLAR", "BASEMENT", "SUBCELLAR", "ROOF", "BULKHEAD", "MEZZANINE", "PENTHOUSE",
                "ATTIC", "FOUNDATION"}


def _levels(title: str) -> set:
    """The words that say which level: "GROUND", "5TH", "ROOF". Read apart
    from the floors parser, which leaves some of them unread on purpose."""
    return {w for w in _words(title) if w in _LEVEL_WORDS or re.fullmatch(r"\d{1,2}(ST|ND|RD|TH)", w)}


def agree(a: str, b: str) -> bool:
    """Two printed names for one sheet. Different floors never agree."""
    fa, fb = _floors(a), _floors(b)
    if fa and fb and fa != fb:
        return False
    la, lb = _levels(a), _levels(b)
    if la and lb and not la & lb:
        return False
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return _squash(a) == _squash(b)
    return wa <= wb or wb <= wa or len(wa & wb) / len(wa | wb) >= 0.4


#: a caption that points at a drawing or names a piece of one: never the sheet's title, and it confirms nothing
_NOT_THE_SHEETS_NAME = re.compile(r"\bKEY\s*PLAN\b|\bENLARGED\b|\bSEE\b|\bREFER\b|\bSIM(?:ILAR)?\b", re.I)

#: what makes two plans of one floor different drawings
_KINDS = (("demolition", r"\bDEMO(?:LITION)?\b"), ("reflected ceiling", r"\bREFLECTED\b|\bCEILING\b|\bRCP\b"),
          ("egress", r"\bEGRESS\b|\bOCCUPANCY\b"), ("enlarged", r"\bENLARGED\b"), ("partial", r"\bPARTIAL\b"),
          ("existing", r"\bEXISTING\b|\bEXIST\b"), ("partition", r"\bPARTITIONS?\b"), ("construction", r"\bCONSTRUCTION\b"),
          ("power", r"\bPOWER\b"), ("lighting", r"\bLIGHTING\b"), ("framing", r"\bFRAMING\b"),
          ("foundation", r"\bFOUNDATION\b"), ("furniture", r"\bFURNITURE\b"), ("finish", r"\bFINISH(?:ES)?\b"))


def meaning(title: str) -> Dict[str, Any]:
    """What a title says its sheet is: which floors, which building, which part, which kind of plan."""
    t = str(title or "").upper()
    part = frozenset(re.findall(r"\b(?:PART|AREA|SECTOR|WING|ZONE)\s+([A-Z0-9]{1,2})\b", t)
                     + (re.findall(r"\b(EAST|WEST|NORTH|SOUTH)\b", t) if "PARTIAL" in t or "PART " in t else []))
    return {"floors": frozenset(_floors(title)) | frozenset(_levels(title)),
            "building": frozenset(re.findall(r"\b(?:BUILDING|BLDG\.?|TOWER)\s+([A-Z0-9]{1,2})\b", t)),
            "part": part, "kinds": frozenset(name for name, rx in _KINDS if re.search(rx, t))}


def differ(a: str, b: str) -> bool:
    """Two titles that cannot be one sheet's name: another kind of plan, or each names a floor, building or part and not the same."""
    x, y = meaning(a), meaning(b)
    return x["kinds"] != y["kinds"] or any(x[k] and y[k] and x[k] != y[k] for k in ("floors", "building", "part"))


def _confirms(a: str, b: str) -> bool:
    """`b` is a second reading of the floor `a` names, not merely no contradiction of it."""
    return not differ(a, b) and meaning(a)["floors"] == meaning(b)["floors"] and agree(a, b)


def settle(sources: Dict[str, Any]) -> Dict[str, Any]:
    """{"status", "title", "sources"} from any of title_block / drawing_list /
    model (a str each) and caption (a list: the drawings on the sheet).

    SETTLED needs a second source that says the same floors; SINGLE is one
    source's word. A caption names a drawing, not the sheet: it can confirm the
    sheet's title, it contradicts it only by naming other floors, and it stands
    for the sheet only when the sheet has one caption and nothing else names
    it. A key plan, an enlarged piece or a "see sheet" note is no caption."""
    named = {k: str(sources[k]).strip() for k in ("model", "title_block", "drawing_list")
             if str(sources.get(k) or "").strip()}
    caps = [c for c in sources.get("caption") or [] if c and not _NOT_THE_SHEETS_NAME.search(c)]
    kept = dict(named)
    if caps:
        kept["caption"] = caps
    res = {"status": MISSING, "title": None, "sources": kept}
    keys = list(named)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if differ(named[a], named[b]) or not agree(named[a], named[b]):
                return dict(res, status=CONFLICT)
    if named:
        first = named[keys[0]]
        # of names that agree, the one that says which floor
        from lib import plan_title_floors as tf
        title = next((named[k] for k in keys if tf.parse(named[k]).get("tokens")),
                     next((named[k] for k in keys if meaning(named[k])["floors"]), first))
        own = meaning(title)["floors"]
        confirmed = sum(1 for k in keys if _confirms(title, named[k])) > 1
        floors_of_caps = frozenset().union(*[meaning(c)["floors"] for c in caps]) if caps else frozenset()
        if own and floors_of_caps:
            # other drawings on the sheet have their own captions: a conflict only when NO caption is of the sheet's floors
            if not any(meaning(c)["floors"] and meaning(c)["floors"] <= own for c in caps):
                return dict(res, status=CONFLICT)
            confirmed = confirmed or any(_confirms(title, c) for c in caps)
        elif not own:
            confirmed = confirmed or any(_confirms(title, c) for c in caps)
        return dict(res, status=SETTLED if confirmed else SINGLE, title=title)
    if len(caps) == 1:
        return dict(res, status=SINGLE, title=caps[0])
    return res


# ── a floor one source names ─────────────────────────────────────────────

#: said on a floor's lines until a second source agrees; it never blocks
TITLE_ONLY = "floor name read from the title block only"


def from_caption(page: dict) -> bool:
    """The stored title is a drawing's caption and nothing else names the sheet."""
    return bool(page.get("sheet_title")) and set((page.get("title_read") or {}).get("sources") or ()) == {"caption"}


def single_source_floors(pages: Sequence[dict]) -> List[tuple]:
    """((floor, sheet number), ...): the floors whose architectural plan is named by ONE reading of its title and by no other
    sheet of another discipline (a structural or mechanical plan of the same floor is a second source)."""
    from lib.plan_takeoff_plain import floor_keys

    def named(p):
        return {f for f in floor_keys(p.get("sheet_title")) if f != "Other"}

    def arch(p):
        return str(p.get("sheet_number") or "").upper().startswith("A")

    second = set()
    for p in pages:
        if not arch(p):
            second |= named(p)
    return sorted({(f, str(p.get("sheet_number") or "")) for p in pages
                   if arch(p) and (p.get("title_read") or {}).get("status") == SINGLE and not from_caption(p)
                   for f in named(p) - second})


# ── the set ──────────────────────────────────────────────────────────────

def file_trade(numbers: Iterable[str]) -> str:
    """The one trade the sheet numbers a file prints (its drawing list and its pages' own numbers) belong to, or "" when they
    name none or more than one. Title and general sheets name no trade."""
    from lib import plan_text as pt
    trades = {pt.discipline_from_sheet_number(n) for n in numbers if n} - {None, "GN"}
    return next(iter(trades)) if len(trades) == 1 else ""


def read_set(pages: Sequence[Optional[Dict[str, Any]]],
             listed: Optional[Dict[str, str]] = None) -> Dict[int, Dict[str, Any]]:
    """{page number (1-based): {"number", "number_how", "printed", "not_sure", "facts", "title_block",
    "caption", "drawing_list"}} for one file's pages (page_text each; None for
    a page that could not be read). One page's failure never loses the rest."""
    cell = learn_number_cell(pages)
    index: Dict[str, set] = {}
    for sid, t in (listed or {}).items():
        index.setdefault(_squash(sid), set()).add(t)
    seen: Counter = Counter()
    have = [p for p in pages if p]
    for n, pg in enumerate(pages, 1):
        if not pg:
            continue
        try:
            for sid, t in drawing_list(pg).items():
                if not any(agree(t, o) for o in index.get(sid, ())):
                    index.setdefault(sid, set()).add(t)
            seen.update({_squash(ln["text"]) for ln in pg["lines"] if _in_margin(pg, ln)})
        except Exception as e:                                  # noqa: BLE001
            log.warning("title block: drawing list unread on page %d: %r", n, e)
    repeated = {t for t, c in seen.items() if len(have) >= 3 and c > 0.5 * len(have)}
    from lib import plan_text as pt
    unsure: Dict[int, str] = {}
    numbers = [(p or {}).get("numbers") for p in pages]
    try:
        printed = pt.own_numbers(numbers, unsure)
    except Exception as e:                                      # noqa: BLE001
        log.warning("title block: the sheets' own numbers unread: %r", e)
        printed = {}
    proven = {p: o["n"] for p, o in printed.items()}
    out: Dict[int, Dict[str, Any]] = {}
    for n, pg in enumerate(pages, 1):
        if not pg:
            continue
        try:
            got: Dict[str, Any] = {"number": None, "number_how": None, "title_block": None,
                                   "caption": [], "drawing_list": None}
            found = _number_line(pg, cell)
            strip = None
            if found:
                line, got["number_how"] = found
                got["number"] = _squash(line["text"])
                strip = _strip_box(pg, line)
            # a number in the bottom-right corner sits in a right column OR a
            # bottom band: an explicit title label is followed wherever it is
            read = _labelled_title(pg, strip) or (strip and _labelled_title(pg, None))
            if not read and found:
                read = _adjacent_title(pg, found[0], strip, repeated)
            got["title_block"], got["title_whole"] = read or (None, True)
            got["caption"] = captions(pg, strip)
            listed_titles = index.get(got["number"] or "", set())
            if len(listed_titles) == 1:
                got["drawing_list"] = next(iter(listed_titles))
            got["listed"] = bool(listed_titles)
            if n in printed:                                    # proven to be the sheet's own (plan_text.own_numbers)
                got["printed"] = printed[n]["n"]
            got["facts"] = pt.number_facts(numbers, n, proven)
            if n in unsure:                                     # a number stands out, and something says it may be another sheet's
                got["not_sure"] = unsure[n]
            out[n] = got
        except Exception as e:                                  # noqa: BLE001
            log.warning("title block unread on page %d: %r", n, e)
    # what the file's sheets print, read once for the whole file
    trade = file_trade(list(index) + [g["number"] for g in out.values()])
    for g in out.values():
        g["file_trade"] = trade
    return out


def page_fields(read: Optional[Dict[str, Any]], number: Optional[str],
                model_title: Optional[str]) -> Dict[str, Any]:
    """What the indexer stores for one page: {"sheet_number", "sheet_title",
    "title_read"}. A number or a model title the indexer
    already had is kept (it has weighed the number proven to be the sheet's own,
    read["printed"]: plan_extract); this only fills what was missing and records
    what the sheet prints."""
    read = read or {}
    own = read.get("number")
    number = number or read.get("printed")
    title = settle({"model": model_title, "title_block": read.get("title_block"),
                    "drawing_list": read.get("drawing_list"), "caption": read.get("caption")})
    stored = model_title or title["title"]
    if not model_title and read.get("title_block") and not read.get("title_whole", True):
        # the cut title is kept, marked: no reader takes it for the sheet's whole name, so it is no floor's plan
        title, stored = dict(title, status=PARTIAL), f"{title['title'] or read['title_block']} {TITLE_CUT}"
    return {
        "sheet_number": number or own,
        "sheet_title": stored,
        "title_read": {"status": title["status"], "sources": title["sources"]},
    }
