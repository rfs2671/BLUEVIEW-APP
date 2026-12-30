"""A sheet number read from a title block that was drawn, not typed.

Many engineers' PDFs draw the title block and tags as vector shapes
("outlined text"): the text layer holds the firm and the sheet title and not
the number. plan_text.validate_sheet_number takes a sheet's number only from
title-block TEXT or the printed drawing list - by design: an earlier version
trusted the model plus body text and filed a roof plan under the number of the
section bubble that pointed AT it. Its principle stands here: A WRONG SHEET
NUMBER IS WORSE THAN NONE.

This module is the one other reader the number may come from, and it is built
to say no:

  1. THE TITLE BLOCK IS FOUND BY GEOMETRY, never by what the text layer says.
     It is the strip along one edge that a long frame rule bounds and that is
     full of table-cell rules (find_strip). The drawing area is never read, so
     a section or detail bubble cannot be mistaken for the sheet's own number.
  2. THAT STRIP IS READ WITH THE LOCAL OCR THE PRODUCT ALREADY SHIPS
     (lib.plan_ocr's RapidOCR engine, called as it is). A number is a
     candidate only when it is the whole text of an OCR box, and when two
     id-shaped boxes of similar size disagree there is no candidate.
  3. ONE SOURCE IS NEVER ENOUGH (decide). The OCR reading is accepted only
     when an independent source agrees: the model's own title answer; or the
     printed drawing list, with the list's title for that number found in the
     strip (or the strip's own "N OF M" equal to the list's index for it); or
     a gap in the file's own run of numbers together with a matching title.
  4. ANY DISAGREEMENT REFUSES. A model answer that names a different number,
     a number two pages claim, or a number another page of the file already
     carries from its own text gives NO number to the page that read it.
  5. THE ROW SAYS HOW THE NUMBER WAS PROVEN (`sheet_number_proof`), and the
     title-block flag names the proof; a refusal leaves today's flag alone.

Nothing here runs for a page that already has a number: the caller asks only
when plan_text.validate_sheet_number returned None.
"""
from __future__ import annotations

import gc
import logging
import re
import threading
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

#: bump when the rule changes what a page is given
READER_VERSION = "outlined-title-block-1"

#: DPI the strip is rendered at for OCR. The sheet number is the largest text
#: in the block; 150 dpi leaves it ~35 px tall.
STRIP_DPI = 150
#: a frame rule is a line this share of the page long
FRAME_SHARE = 0.85
#: a title block is never wider than this share of the page
MAX_STRIP_SHARE = 0.30
#: id-shaped boxes whose heights are within this share of the tallest are
#: "as big as the sheet number"; two different ones among them = no candidate
SIMILAR_HEIGHT = 0.80
#: shortest squashed title that counts as evidence
MIN_TITLE_CHARS = 6

_POSITION_RE = re.compile(r"(?<![\d.])(\d{1,3})\s*OF\s*(\d{1,3})(?!\d)", re.I)


def squash(s: Optional[str]) -> str:
    """Upper case, letters and digits only: 'PROPOSED 1ST' == 'PROPOSED1ST'.
    OCR glues and splits words; a title is compared with the spaces gone."""
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def id_key(s: Optional[str]) -> str:
    """A sheet id compared as printed: spaces gone, upper case."""
    return re.sub(r"\s+", "", (s or "")).upper()


def title_in(title: Optional[str], text_squashed: str) -> bool:
    t = squash(title)
    return len(t) >= MIN_TITLE_CHARS and t in text_squashed


# ══════════════════════════════════════════════════════════════════════════
# The printed drawing list: sheet id -> title
# ══════════════════════════════════════════════════════════════════════════

_ID_LINE = re.compile(r"[A-Z]{1,3}-\d{3}\.\d{2}")
_GLUED = re.compile(r"(\d{1,3})\s*([A-Z]{1,3}-\d{3}\.\d{2})\s*(.*)")


def drawing_list_titles(layouts: Iterable[Optional[Dict[str, Any]]]) -> Dict[str, str]:
    """sheet id -> the title the drawing list prints for it.

    Same pages as plan_text.drawing_list_index (five or more decimal ids on
    one page) and the same two shapes: 'N', 'ID', 'TITLE' on three lines, or
    'NID TITLE' on one. A title is taken only when it is the line right after
    the id (or the rest of the glued line) and is not itself a number or an
    id; anything else leaves the id with no title - never a guess."""
    from lib import plan_text as pt
    out: Dict[str, str] = {}
    for L in layouts:
        if not L or sum(1 for i in pt.sheet_ids(L.get("text") or "") if "." in i) < 5:
            continue
        lines = [l.strip() for b in L.get("blocks") or [] for l in b["lines"]]
        for k, line in enumerate(lines):
            g = _GLUED.fullmatch(line)
            if g and g.group(3).strip() and not _ID_LINE.fullmatch(g.group(3).strip()):
                out.setdefault(g.group(2), g.group(3).strip())
                continue
            if _ID_LINE.fullmatch(line) and k + 1 < len(lines):
                nxt = lines[k + 1]
                if (nxt and not re.fullmatch(r"\d{1,3}", nxt) and not _ID_LINE.search(nxt)
                        and not _GLUED.fullmatch(nxt)):
                    out.setdefault(line, nxt)
    return out


# ══════════════════════════════════════════════════════════════════════════
# Finding the title block by geometry
# ══════════════════════════════════════════════════════════════════════════

def find_strips(drawings: Sequence[Dict[str, Any]], width: float, height: float
                ) -> List[Dict[str, Any]]:
    """Candidate title strips, best first: [{"side", "bbox", "cells"}].

    A strip is the band between a page edge and the INNERMOST long frame rule
    within MAX_STRIP_SHARE of that edge, and `cells` is how many short rules
    lie wholly inside it - a title block is a table, an empty margin is not.
    A side with no long rule has no strip: nothing is assumed about where a
    title block 'usually' is.

    `drawings` are lib.plan_page.PlanPage.drawings (display space)."""
    vs: List[Tuple[float, float, float, float]] = []   # x, y0, y1
    hs: List[Tuple[float, float, float, float]] = []   # y, x0, x1
    short_v: List[Tuple[float, float, float]] = []
    short_h: List[Tuple[float, float, float]] = []
    for d in drawings:
        for it in d.get("items") or ():
            if it[0] != "l":
                continue
            (x0, y0), (x1, y1) = it[1], it[2]
            if abs(x0 - x1) < 0.6:
                ln = abs(y1 - y0)
                (vs.append((x0, min(y0, y1), max(y0, y1), ln)) if ln >= FRAME_SHARE * height
                 else short_v.append((x0, min(y0, y1), max(y0, y1))))
            elif abs(y0 - y1) < 0.6:
                ln = abs(x1 - x0)
                (hs.append((y0, min(x0, x1), max(x0, x1), ln)) if ln >= FRAME_SHARE * width
                 else short_h.append((y0, min(x0, x1), max(x0, x1))))
    found: List[Dict[str, Any]] = []

    def cells(box) -> int:
        bx0, by0, bx1, by1 = box
        n = 0
        for x, a, b in short_v:
            if bx0 <= x <= bx1 and a >= by0 and b <= by1:
                n += 1
        for y, a, b in short_h:
            if by0 <= y <= by1 and a >= bx0 and b <= bx1:
                n += 1
        return n

    right = [v[0] for v in vs if v[0] >= (1 - MAX_STRIP_SHARE) * width]
    if right:
        box = (min(right), 0.0, width, height)
        found.append({"side": "right", "bbox": box, "cells": cells(box)})
    left = [v[0] for v in vs if v[0] <= MAX_STRIP_SHARE * width]
    if left:
        box = (0.0, 0.0, max(left), height)
        found.append({"side": "left", "bbox": box, "cells": cells(box)})
    bottom = [h[0] for h in hs if h[0] >= (1 - MAX_STRIP_SHARE) * height]
    if bottom:
        box = (0.0, min(bottom), width, height)
        found.append({"side": "bottom", "bbox": box, "cells": cells(box)})
    top = [h[0] for h in hs if h[0] <= MAX_STRIP_SHARE * height]
    if top:
        box = (0.0, 0.0, width, max(top))
        found.append({"side": "top", "bbox": box, "cells": cells(box)})
    found.sort(key=lambda s: -s["cells"])
    return found


# ══════════════════════════════════════════════════════════════════════════
# Reading the strip
# ══════════════════════════════════════════════════════════════════════════

#: the engine is fed the strip in bands this tall (px), overlapping by BAND_OVERLAP.
#: MEASURED: a 358x3601 strip in one call peaked at 1.17 GB of working set; in
#: bands of 1000 px 394 MB; and a band 1 px tall (a naive remainder) 4 GB.
BAND_PX = 1000
BAND_OVERLAP = 160
#: a box this close to a band's cut edge may be half a word: it is dropped
EDGE_PX = 6
#: ONE OCR read at a time in this process (see read_page)
_READ_LOCK = threading.Lock()


def _bands(height: int) -> List[Tuple[int, int]]:
    """[(top, bottom)] covering 0..height, each at most BAND_PX + overlap tall
    and never shorter than BAND_OVERLAP * 2 (the last is pulled up)."""
    if height <= BAND_PX + BAND_OVERLAP:
        return [(0, height)]
    out, y = [], 0
    while y < height:
        b = min(y + BAND_PX, height)
        if height - b < 2 * BAND_OVERLAP:
            b = height
        out.append((y, b))
        if b >= height:
            break
        y = b - BAND_OVERLAP
    return out


def read_boxes(image) -> List[Dict[str, Any]]:
    """Every OCR box in a PIL image: {"text", "cx", "cy", "h", "conf"} in pixels.

    The engine is lib.plan_ocr's own (its lazy singleton), called as it is.
    plan_ocr._boxes keeps a box's centre and drops its size, and the size is
    what tells the sheet number from a bubble, so the engine is asked
    directly, band by band (BAND_PX). [] when the engine is absent: the
    caller then gets no number, which is today's behaviour."""
    from lib import plan_ocr
    eng = plan_ocr._load()
    if eng is None:
        return []
    import numpy as np
    arr = np.asarray(image.convert("RGB"))
    out: List[Dict[str, Any]] = []
    bands = _bands(arr.shape[0])
    for k, (top, bot) in enumerate(bands):
        try:
            res, _elapsed = eng(arr[top:bot])
        except Exception as e:                  # pragma: no cover - engine
            logger.warning("outlined title block OCR failed: %r", e)
            return []
        for item in res or []:
            try:
                box, text = item[0], str(item[1] or "").strip()
                conf = float(item[2]) if len(item) > 2 and item[2] is not None else -1.0
                xs = [float(p[0]) for p in box]
                ys = [float(p[1]) for p in box]
                if not text:
                    continue
                cut_top = k > 0 and min(ys) < EDGE_PX
                cut_bot = k < len(bands) - 1 and max(ys) > (bot - top) - EDGE_PX
                if cut_top or cut_bot:
                    continue
                out.append({"text": text, "cx": sum(xs) / 4, "cy": top + sum(ys) / 4,
                            "h": max(ys) - min(ys), "w": max(xs) - min(xs), "conf": conf})
            except Exception:
                continue
    return out


def number_from_boxes(boxes: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """What the strip says about the sheet: {"number", "position", "text",
    "ids", "why"}. `number` is None (with a `why`) unless exactly one sheet id
    is the whole text of the tallest id-shaped box."""
    from lib import plan_text as pt
    ordered = sorted(boxes, key=lambda b: (round(b["cy"] / 8.0), b["cx"]))
    text = squash(" ".join(b["text"] for b in ordered))
    joined = " ".join(b["text"] for b in ordered).upper()
    pm = None
    for m in _POSITION_RE.finditer(joined):
        n, of = int(m.group(1)), int(m.group(2))
        if 0 < n <= of:
            pm = (n, of)
            break
    ids = [b for b in boxes if pt.looks_like_a_sheet_number(b["text"])]
    out: Dict[str, Any] = {"number": None, "position": pm, "text": text,
                           "ids": sorted({id_key(b["text"]) for b in ids}), "why": None}
    if not ids:
        out["why"] = "no_sheet_id_in_title_block"
        return out
    tallest = max(b["h"] for b in ids)
    big = {id_key(b["text"]) for b in ids if b["h"] >= SIMILAR_HEIGHT * tallest}
    if len(big) != 1:
        out["why"] = "title_block_names_two_sheet_ids"
        return out
    out["number"] = next(iter(big))
    return out


def read_page(pdf_path: str, page_number: int, dpi: int = STRIP_DPI) -> Dict[str, Any]:
    """The title strip of one page, found and read: number_from_boxes's dict
    plus {"side", "bbox"}. `number` None, with `why`, on any doubt."""
    from lib.plan_page import PlanPage
    with _READ_LOCK:
        return _read_page_locked(PlanPage, pdf_path, page_number, dpi)


def _read_page_locked(PlanPage, pdf_path, page_number, dpi):
    pp = PlanPage(pdf_path, page_number)
    try:
        strips = find_strips(pp.drawings, pp.width, pp.height)
        if not strips:
            return {"number": None, "why": "no_title_strip_found"}
        best = strips[0]
        # Two sides equally full of cell rules: a title block cannot be told
        # from a ruled margin, so nothing is read.
        if len(strips) > 1 and strips[1]["cells"] >= 0.8 * best["cells"] > 0:
            return {"number": None, "why": "two_candidate_title_strips"}
        if best["cells"] < 6:
            return {"number": None, "why": "strip_has_no_table_rules"}
        img = pp.render(best["bbox"], dpi)
        try:
            got = number_from_boxes(read_boxes(img))
        finally:
            img.close()
        got["side"], got["bbox"] = best["side"], [round(v, 1) for v in best["bbox"]]
        return got
    finally:
        pp.close()
        del pp
        gc.collect()


# ══════════════════════════════════════════════════════════════════════════
# The decision
# ══════════════════════════════════════════════════════════════════════════

def _prefix(n: str) -> str:
    return re.match(r"[A-Z]+", n or "").group(0) if re.match(r"[A-Z]+", n or "") else ""


def _sort_key(n: str) -> Tuple:
    return tuple(int(x) for x in re.findall(r"\d+", n or ""))


def fits_gap(number: str, before: Optional[str], after: Optional[str]) -> bool:
    """`number` sorts strictly between the nearest numbered pages either side
    of the page, and shares their prefix. Both neighbours are required."""
    if not (number and before and after):
        return False
    if not (_prefix(number) == _prefix(before) == _prefix(after)):
        return False
    return _sort_key(before) < _sort_key(number) < _sort_key(after)


def decide(read: Optional[Dict[str, Any]], *, model_number: Optional[str],
           model_title: Optional[str], drawing_index: Optional[Dict[str, int]],
           drawing_titles: Optional[Dict[str, str]]
           ) -> Tuple[Optional[str], Optional[Dict[str, Any]], Optional[str]]:
    """(number, proof, refusal). Exactly one of number/refusal is set.

    `read` is one entry of read_file's result (read_page's dict plus the
    file-level facts `claimed_by_other` and `gap`). Accepts only when the OCR
    reading has independent support; see the module docstring."""
    from lib import plan_text as pt
    if not read:
        return None, None, None
    if not read.get("number"):
        return None, None, read.get("why") and "outlined:" + read["why"]
    n = read["number"]
    if read.get("claimed_by_other"):
        return None, None, "outlined:number_claimed_by_another_page"
    mv = id_key(model_number)
    if mv and pt.looks_like_a_sheet_number(mv) and mv != n:
        return None, None, "outlined:disagrees_with_model_title_answer"
    di = {id_key(k): v for k, v in (drawing_index or {}).items()}
    dt = {id_key(k): v for k, v in (drawing_titles or {}).items()}
    text = read.get("text") or ""
    how: List[str] = []
    if mv == n:
        how.append("ocr_equals_model_title_answer")
    if n in di:
        if title_in(dt.get(n), text):
            how.append("ocr_in_drawing_list_with_its_title")
        elif read.get("position") and read["position"][0] == di[n] and \
                sum(1 for v in di.values() if v == di[n]) == 1:
            how.append("ocr_position_equals_drawing_list_index")
    if not how and read.get("gap") and title_in(model_title, text):
        how.append("ocr_fits_gap_in_files_run_with_matching_title")
    if not how:
        return None, None, "outlined:no_independent_evidence"
    proof = {"how": how, "ocr": n, "reader": READER_VERSION,
             "side": read.get("side"), "model_answer": model_number or None}
    return n, proof, None


# ══════════════════════════════════════════════════════════════════════════
# The file: which pages are asked, and who claimed what
# ══════════════════════════════════════════════════════════════════════════

def read_file(pdf_path: str, ctx: Dict[str, Any], pages: Optional[Iterable[int]] = None
              ) -> Dict[int, Dict[str, Any]]:
    """{page_number: read} for each page of the file that today's code leaves
    without a number. Pages that already have one are never read.

    `ctx` is plan_text.file_context's result. A page is asked when it has a
    text layer worth the name (the vector path) and
    validate_sheet_number(None, ...) gives it nothing. Claims are settled
    here: two asked pages that read the same number both get
    `claimed_by_other`, and so does a page whose number another page of the
    file already carries from its own text."""
    from lib import plan_text as pt, plan_extract as pe
    titles = ctx.get("title_texts") or []
    texts = ctx.get("texts") or []
    di = ctx.get("drawing_index") or {}
    origin_pages = set(ctx.get("origin_pages") or ())
    sheet_reads = ctx.get("sheet_reads") or {}
    own: Dict[int, str] = {}
    todo: List[int] = []
    for i, tt in enumerate(titles, start=1):
        if len((texts[i - 1] if i - 1 < len(texts) else "").strip()) < pe.VECTOR_TEXT_THRESHOLD:
            continue
        num, _flag = pt.validate_sheet_number_checked(
            None, pt.sheet_ids(tt), [], di, pt.sheet_position(tt), tt,
            strict=i in origin_pages)
        num = (sheet_reads.get(i) or {}).get("printed") or num
        if num:
            own[i] = num
        else:
            todo.append(i)
    if pages is not None:
        todo = [p for p in todo if p in set(pages)]
    reads: Dict[int, Dict[str, Any]] = {}
    for p in todo:
        try:
            reads[p] = read_page(pdf_path, p)
        except Exception as e:
            logger.warning("outlined title block read failed p%s: %r", p, e)
            reads[p] = {"number": None, "why": "read_failed"}
    taken = {id_key(v) for v in own.values()}
    count: Dict[str, int] = {}
    for r in reads.values():
        if r.get("number"):
            count[r["number"]] = count.get(r["number"], 0) + 1
    for p, r in reads.items():
        n = r.get("number")
        if not n:
            continue
        r["claimed_by_other"] = n in taken or count[n] > 1
        before = next((own[q] for q in range(p - 1, 0, -1) if q in own), None)
        after = next((own[q] for q in range(p + 1, len(titles) + 1) if q in own), None)
        r["gap"] = fits_gap(n, before, after) and n not in taken
    return reads


__all__ = ["READER_VERSION", "squash", "drawing_list_titles", "find_strips",
           "number_from_boxes", "read_page", "decide", "read_file", "fits_gap"]
