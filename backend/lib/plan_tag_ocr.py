"""Tag labels drawn as a PICTURE, read by OCR - fail closed.

    read_page_tags(page, skip)         every hexagon / rounded-box tag on a page, read
    ocr_symbols(reads, marks, shapes)  the reads that prove a schedule mark, and the rest
    read_schedule_bubbles(page, boxes) the type bubbles of a schedule sheet drawn as a picture
    match_mark(read, marks, ...)       the ONE schedule mark a reading proves, or why not

WHY. 109 Legion's drawing sheets are 150-dpi pictures: the walls, the door and
window tag symbols (a hexagon "W3" for a window, a rounded box "D 40" for a
door) and the schedule's type bubbles ("G1", "W7") are PIXELS, and only the
room names, dimensions and notes are text. lib.plan_tag_symbols finds a tag
where a text word lies inside a vector outline, so on Legion it finds none,
and lib.plan_schedule_marks finds no panel strip, so no mark was known and no
tag could be counted by type. This module finds the symbols in the picture
and reads their labels.

WHAT IT ACTS ON. Only a tag-shaped outline with NO text of the PDF inside it
(`skip` is the page's word boxes): a tag whose label is text is read from the
text, exactly as before, and a page whose tags are all text never reaches the
OCR engine.

FAIL CLOSED. A label is READ only when ALL of these hold; otherwise the symbol
is UNREAD (listed with the reason, never counted as a type, never guessed):
  1. two renderings of the symbol (different enlargement) give the same text,
  2. every box the engine found has confidence >= MIN_CONF,
  3. the text IS a mark of the schedule (spelling as the schedule prints it,
     ignoring only case, spaces and dashes), and exactly one mark has that
     spelling,
  4. no OTHER mark is one look-alike character away from it (O/0, 3/8 ...),
  5. the mark's symbol shape, when the schedule says it, is the outline's.
A label read with confidence that is NOT a schedule mark (a damper tag MD1) is
`other`: not a door or window type, not counted, not "unread".

The engine is lib.plan_ocr's own lazy singleton, called as
lib.plan_outlined_sheet calls it: under that module's lock (one OCR read at a
time in this process), the page in bands of BAND_PX rows (peak memory is the
title-block reader's), one small crop at a time.
"""
from __future__ import annotations

import gc
import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

READER_VERSION = "legion-tag-ocr-2"
#: the drawings on these sets are 150-dpi pictures: one pixel is one picture pixel
RENDER_DPI = 150
BAND_PX = 1100
BAND_OVERLAP = 120
#: a tag symbol's size (pt) and shape (width / height)
MIN_W_PT, MAX_W_PT = 10.0, 40.0
MIN_H_PT, MAX_H_PT = 4.5, 16.0
MIN_ASPECT, MAX_ASPECT = 1.4, 4.0
#: a hexagon fills this much of its box; a rounded box (a stadium) more
HEX_FILL = (0.55, 0.79)
ROUND_FILL = (0.79, 0.97)
MIN_SOLIDITY = 0.80
#: a grey stroke is ink
INK_BELOW = 200
#: the interior must hold this many dark pixels to be a label at all
MIN_INK_PX = 20
#: a box the engine is less sure of than this is not a reading
MIN_CONF = 0.70
BORDER_PX = 24
#: a schedule bubble: a filled round disc this size (pt)
BUBBLE_PT = (9.0, 26.0)
BUBBLE_FILL = 0.80

#: characters the engine confuses; two marks one of these apart are ambiguous
_LOOKALIKE = {"O": "0", "0": "O", "I": "1", "1": "I", "L": "1", "B": "8", "8": "B",
              "S": "5", "5": "S", "Z": "2", "2": "Z", "G": "6", "6": "G",
              "3": "8", "7": "1"}
_MARK = re.compile(r"^[A-Z]{1,3}\d{1,3}[A-Z]?$")


def squash(s: Optional[str]) -> str:
    """Upper case, letters and digits only."""
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def _look_alike_keys(key: str) -> set:
    out = set()
    for i, c in enumerate(key):
        a = _LOOKALIKE.get(c)
        if a:
            out.add(key[:i] + a + key[i + 1:])
    return out


def match_mark(read: Optional[str], marks: Sequence[str], *, shapes: Optional[Dict[str, str]] = None,
               shape: Optional[str] = None) -> Tuple[Optional[str], Optional[str]]:
    """(mark, None) when `read` proves exactly one of `marks`, else (None, why)."""
    key = squash(read)
    if not key:
        return None, "nothing read"
    by_key: Dict[str, List[str]] = {}
    for m in marks:
        by_key.setdefault(squash(m), []).append(m)
    hit = by_key.get(key)
    if not hit:
        return None, f"reads '{read}', which is not a mark of the schedule"
    if len(hit) > 1:
        return None, f"'{read}' fits more than one mark ({', '.join(sorted(hit))})"
    for alt in _look_alike_keys(key):
        if alt in by_key and alt != key:
            return None, (f"reads '{read}', but '{by_key[alt][0]}' is also a mark and the "
                          f"engine confuses the two")
    mark = hit[0]
    want = (shapes or {}).get(mark)
    if want and shape and want != shape:
        return None, f"reads '{read}' in a {shape}, but the schedule draws {mark} in a {want}"
    return mark, None


#: a page is a PICTURE when raster images cover this share of it
PICTURE_SHARE = 0.5


def page_is_picture(page) -> bool:
    """True when the page's drawing is mostly raster images (109 Legion's
    sheets: 24 tiles of 900 x 900 px). A vector or text-tag sheet is never
    read here. A page object may say so itself (`is_picture`)."""
    flag = getattr(page, "is_picture", None)
    if flag is not None:
        return bool(flag)
    try:
        area = 0.0
        for o in page._pg.get_objects(filter=[3], max_depth=1):
            l, b, r, t = o.get_bounds()
            area += max(r - l, 0.0) * max(t - b, 0.0)
        return area >= PICTURE_SHARE * float(page.width) * float(page.height)
    except Exception:
        return False


# ══════════════════════════════════════════════════════════════════════════
# Reading one crop
# ══════════════════════════════════════════════════════════════════════════

def _ocr(eng, gray) -> Tuple[str, float, int]:
    """(text left to right, lowest confidence, boxes) of one grey crop."""
    import numpy as np
    arr = np.dstack([gray, gray, gray])
    res, _elapsed = eng(arr)
    got = []
    for item in res or []:
        try:
            xs = [float(p[0]) for p in item[0]]
            text = str(item[1] or "").strip()
            conf = float(item[2]) if len(item) > 2 and item[2] is not None else 0.0
        except Exception:
            continue
        if text:
            got.append((sum(xs) / len(xs), text, conf))
    got.sort()
    return "".join(g[1] for g in got), (min(g[2] for g in got) if got else 0.0), len(got)


#: the renderings of one symbol that are read: (how, enlargement). The same
#: symbol is read this many ways; a label is read only when VOTES agree.
VARIANTS = (("lin", 3), ("lin", 4), ("lin", 5), ("lin", 6), ("lin", 8), ("lin", 10), ("lin", 12),
            ("otsu", 5), ("otsu", 6))
#: a text must come out of this many renderings, and at least RIVAL_SHARE times as many as any other
VOTES = 4
#: a symbol with no text in this many renderings is blank
EARLY = 3
RIVAL_SHARE = 1.5   # the winner has at least this many times the votes of any other text


def _enlarge(gray, how: str, k: int):
    import cv2
    import numpy as np
    big = cv2.resize(gray, None, fx=k, fy=k,
                     interpolation=cv2.INTER_LINEAR if how == "lin" else cv2.INTER_CUBIC)
    if how == "otsu":
        big = cv2.threshold(big, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    return np.pad(big, BORDER_PX, mode="constant", constant_values=255)


def _digit_slots(key: str) -> str:
    """A mark is letters then digits, so after its first digit a letter-shaped
    O / I / L is a digit the engine drew as a letter (D4O is D40). Nothing else
    is changed."""
    m = re.match(r"^([A-Z]*\d)(.*)$", key)
    if not m:
        return key
    return m.group(1) + m.group(2).replace("O", "0").replace("I", "1").replace("L", "1")


def _settle(reads: List[Tuple[str, float, int]]) -> Dict[str, Any]:
    """{"text", "conf", "reads", "votes", "why"} from the renderings' reads.
    `text` is the one text at least VOTES renderings give with confidence >=
    MIN_CONF, when it has RIVAL_SHARE times the votes of any other text: a symbol the
    renderings argue about (W3 read as EM by half of them) is unread."""
    votes: Dict[str, int] = {}
    best: Dict[str, Tuple[str, float]] = {}
    for text, conf, _n in reads:
        key = _digit_slots(squash(text))
        if key and conf >= MIN_CONF:
            votes[key] = votes.get(key, 0) + 1
            if key not in best or conf > best[key][1]:
                best[key] = (text, conf)
    row: Dict[str, Any] = {"text": None, "conf": 0.0, "reads": [r[0] for r in reads],
                           "votes": dict(votes), "why": None}
    order = sorted(votes.items(), key=lambda kv: -kv[1])
    if not order:
        row["why"] = "no label read" if not any(squash(r[0]) for r in reads) else \
            f"read '{next(r[0] for r in reads if squash(r[0]))}' only below confidence {MIN_CONF:.2f}"
    elif order[0][1] < VOTES:
        row["why"] = f"no text read in {VOTES} renderings ({', '.join(f'{k} x{n}' for k, n in order)})"
    elif len(order) > 1 and order[0][1] < RIVAL_SHARE * order[1][1]:
        row["why"] = f"the renderings disagree ({', '.join(f'{k} x{n}' for k, n in order)})"
    else:
        row["text"] = order[0][0]
        row["conf"] = best[order[0][0]][1]
    return row


def _read_gray(eng, gray) -> Dict[str, Any]:
    """Read one symbol every way in VARIANTS. A symbol the first EARLY renderings
    find no text in at all is blank (a hole in a hatch, not a tag): the rest are
    not read, which is what keeps a page of hatching cheap."""
    reads = []
    for i, (how, k) in enumerate(VARIANTS):
        reads.append(_ocr(eng, _enlarge(gray, how, k)))
        if i + 1 == EARLY and not any(squash(r[0]) for r in reads):
            reads += [("", 0.0, 0)] * (len(VARIANTS) - EARLY)
            break
    return _settle(reads)


# ══════════════════════════════════════════════════════════════════════════
# Finding tag outlines in the picture
# ══════════════════════════════════════════════════════════════════════════

def _bands(height: int) -> List[Tuple[int, int]]:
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


def _candidates(gray, y0: int, scale: float, band_h: int, first: bool, last: bool):
    """[(contour, box_px, shape)] - tag-shaped holes of one band's grey image."""
    import cv2
    bw = (gray < INK_BELOW).astype("uint8")
    cs, hier = cv2.findContours(bw, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    if hier is None:
        return out
    for i, c in enumerate(cs):
        if hier[0][i][3] == -1:                 # an outer boundary: not a hole
            continue
        x, y, w, h = cv2.boundingRect(c)
        wp, hp = w / scale, h / scale
        if not (MIN_W_PT <= wp <= MAX_W_PT and MIN_H_PT <= hp <= MAX_H_PT
                and MIN_ASPECT <= w / h <= MAX_ASPECT):
            continue
        if (y <= 1 and not first) or (y + h >= band_h - 1 and not last):
            continue                            # cut by the band: the next band has it whole
        area = cv2.contourArea(c)
        hc = cv2.convexHull(c)
        hull = cv2.contourArea(hc)
        if hull <= 0 or area / hull < MIN_SOLIDITY:
            continue
        # judged on the HULL: a label that touches its outline makes the hole
        # ragged (solidity 0.86 on 109 Legion's "D 40") but not the symbol
        fill = hull / float(w * h)
        approx = cv2.approxPolyDP(hc, 0.05 * cv2.arcLength(hc, True), True)
        if HEX_FILL[0] <= fill < HEX_FILL[1] and 5 <= len(approx) <= 7 and 1.6 <= w / h <= 3.6:
            shape = "hexagon"
        elif ROUND_FILL[0] <= fill <= ROUND_FILL[1] and w / h >= 1.8:
            shape = "rect"
        else:
            continue
        out.append((c, (x, y, w, h), shape))
    return out


def _interior(gray, c, box):
    """The grey crop inside the outline, the stroke and everything outside it
    white. None when it holds no ink (an empty hole is not a label)."""
    import cv2
    import numpy as np
    x, y, w, h = box
    pad = 2
    y0, x0 = max(y - pad, 0), max(x - pad, 0)
    roi = gray[y0:y + h + pad, x0:x + w + pad]
    mask = np.zeros(roi.shape, np.uint8)
    # the HULL: a label that touches its outline makes the hole ragged, and the
    # ragged hole would cut the label's last letter off (D 40 read as D4)
    cv2.drawContours(mask, [cv2.convexHull(c) - np.array([[x0, y0]])], -1, 255, -1)
    mask = cv2.erode(mask, np.ones((3, 3), np.uint8), iterations=1)
    out = np.where(mask > 0, roi, 255).astype(np.uint8)
    return out if int((out < 140).sum()) >= MIN_INK_PX else None


def read_page_tags(page, skip: Sequence[Sequence[float]] = ()) -> List[Dict[str, Any]]:
    """One dict per tag-shaped outline in the picture of `page` that has no
    word of the PDF inside it (`skip`: word boxes (x0, y0, x1, y1) in points):
    {"x", "y", "box", "shape", "text", "conf", "reads", "why"}. `text` is the
    label both enlargements agree on, or None with `why`. The engine absent, or
    any failure, leaves `text` None: today's behaviour."""
    import numpy as np
    from lib import plan_ocr
    from lib import plan_outlined_sheet as pos
    S = RENDER_DPI / 72.0
    H = int(round(page.height * S))
    out: List[Dict[str, Any]] = []
    seen: List[Tuple[float, float]] = []
    if not page_is_picture(page):
        return out
    with pos._READ_LOCK:
        eng = plan_ocr._load()
        bands = _bands(H)
        for k, (top, bot) in enumerate(bands):
            img = page.render((0.0, top / S, page.width, bot / S), RENDER_DPI)
            try:
                gray = np.asarray(img.convert("L"))
            finally:
                img.close()
            cands = _candidates(gray, top, S, gray.shape[0], k == 0, k == len(bands) - 1)
            for c, (x, y, w, h), shape in cands:
                cx, cy = (x + w / 2.0) / S, (top + y + h / 2.0) / S
                if any(abs(cx - sx) < 1.0 and abs(cy - sy) < 1.0 for sx, sy in seen):
                    continue                    # the overlap's second sight of it
                seen.append((cx, cy))
                if any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in skip):
                    continue                    # its label is text of the PDF: read from the text
                crop = _interior(gray, c, (x, y, w, h))
                if crop is None:
                    continue
                row = {"x": cx, "y": cy, "box": (x / S, (top + y) / S, (x + w) / S, (top + y + h) / S),
                       "shape": shape, "text": None, "conf": 0.0, "reads": [], "why": None}
                out.append(row)
                if eng is None:
                    row["why"] = "OCR engine not available"
                    continue
                try:
                    row.update(_read_gray(eng, crop))
                except Exception as e:          # one tag never sinks the page
                    logger.warning("tag OCR failed: %r", e)
                    row["why"] = f"not read ({type(e).__name__})"
            del gray
            gc.collect()
    out.sort(key=lambda r: (r["y"], r["x"]))
    return out


def ocr_symbols(reads: Sequence[Dict[str, Any]], marks: Sequence[str],
                shapes: Optional[Dict[str, str]] = None) -> Dict[str, List[Dict[str, Any]]]:
    """Settle `read_page_tags`' rows against the schedules' marks:
    {"symbols": [tag_symbols-shaped dicts with "ocr": True],
     "unread": [could not be read or is ambiguous],
     "other": [read with confidence, not a mark of the schedule],
     "blank": [tag-shaped outlines in which no text was seen at all]}.
    A symbol carries the SCHEDULE's spelling of the mark."""
    symbols, unread, other, blank = [], [], [], []
    for r in reads:
        if r["text"] is None and not any(_MARK.match(k) and n >= 2 for k, n in (r.get("votes") or {}).items()):
            # no text, or text that is nowhere near a mark (a dimension, hatching):
            # a tag-shaped hole that is not a legible tag. UNREAD is kept for a symbol
            # that reads like a mark in several renderings and is not settled.
            blank.append({"x": r["x"], "y": r["y"], "box": r["box"], "shape": r["shape"]})
            continue
        if r["text"] is None:
            mark, why = None, r["why"]
            bucket = unread
        else:
            mark, why = match_mark(r["text"], marks, shapes=shapes, shape=r["shape"])
            bucket = other if (why or "").endswith("which is not a mark of the schedule") else unread
            if bucket is other and not _MARK.match(squash(r["text"])):
                blank.append({"x": r["x"], "y": r["y"], "box": r["box"], "shape": r["shape"]})
                continue
        if mark is None:
            bucket.append({"x": r["x"], "y": r["y"], "box": r["box"], "shape": r["shape"],
                           "read": r["reads"], "text": r["text"], "why": why})
            continue
        # the OUTLINE's class (hexagon / rounded box) is not trusted to be the same
        # on every sight of a tag (a small rounded box can class as either), so a
        # pictured tag has ONE shape, "pictured", and no mark is refused for two
        symbols.append({"text": mark, "x": r["x"], "y": r["y"], "box": r["box"],
                        "shape": "pictured", "outline": r["shape"], "table": False, "ocr": True,
                        "ocr_read": r["text"], "ocr_conf": round(r["conf"], 3)})
    return {"symbols": symbols, "unread": unread, "other": other, "blank": blank}


# ══════════════════════════════════════════════════════════════════════════
# A schedule sheet's type bubbles drawn as a picture
# ══════════════════════════════════════════════════════════════════════════

_KIND = re.compile(r"(?i)^(WINDOWS?|DOORS?)$")


def _side_titles(boxes: Sequence[Tuple]) -> List[Dict[str, Any]]:
    """[{"kind", "x", "yc"}]: each "... DOORS SCHEDULE" / "WINDOWS SCHEDULE"
    printed as one vertical line of text, with the centre of its text. The
    panels of that schedule sit to the right of it, around that centre."""
    cols: Dict[Tuple[int, str], List[Tuple]] = {}
    for b in boxes:
        if len(b) > 5 and b[5] in ("ttb", "btt"):
            cols.setdefault((int(round((b[1] + b[3]) / 2 / 6)), b[5]), []).append(b)
    out = []
    for (_k, _d), ws in cols.items():
        ws.sort(key=lambda w: w[2])
        lines, cur = [], [ws[0]]
        for w in ws[1:]:                       # one line: words closer than a word-gap apart
            if w[2] - cur[-1][4] > 12.0:
                lines.append(cur)
                cur = []
            cur.append(w)
        lines.append(cur)
        for ln in lines:
            if "SCHEDULE" not in " ".join(w[0].upper() for w in ln):
                continue
            kinds = {("window" if w[0].upper().startswith("WINDOW") else "door")
                     for w in ln if _KIND.match(w[0])}
            if len(kinds) != 1:
                continue
            out.append({"kind": next(iter(kinds)), "x": sum((w[1] + w[3]) / 2 for w in ln) / len(ln),
                        "yc": (min(w[2] for w in ln) + max(w[4] for w in ln)) / 2})
    return out


def _bubbles(gray, scale: float, first: bool, last: bool):
    """[(centre_px, radius_px, mask_box)] - filled dark round discs of one band."""
    import cv2
    bw = (gray < 110).astype("uint8")
    n, lab, st, cen = cv2.connectedComponentsWithStats(bw, connectivity=8)
    out = []
    H = gray.shape[0]
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        wp, hp = w / scale, h / scale
        if not (BUBBLE_PT[0] <= wp <= BUBBLE_PT[1] and BUBBLE_PT[0] <= hp <= BUBBLE_PT[1]):
            continue
        if not 0.85 <= w / h <= 1.18:
            continue
        if (y <= 1 and not first) or (y + h >= H - 1 and not last):
            continue
        # a disc with a label in it is a ring of ink: bounding box fill ~ pi/4
        # minus the label's white strokes
        if area < 0.45 * w * h:
            continue
        out.append(((x + w / 2.0, y + h / 2.0), min(w, h) / 2.0, (x, y, w, h)))
    return out


def read_schedule_bubbles(page, boxes: Sequence[Tuple]) -> Dict[str, Any]:
    """The type marks of an elevation-style schedule sheet whose bubbles are a
    picture: {"marks", "kinds", "unread", "why_not"}. `kinds` maps a mark to
    "door" / "window" from the vertical title its bubble sits beside; a bubble
    that is under no title (or two) is not used. A bubble read by both
    enlargements, confidently, in the form of a mark is a mark; any other is
    listed in `unread`."""
    import numpy as np
    from lib import plan_ocr
    from lib import plan_outlined_sheet as pos
    titles = _side_titles(boxes)
    res: Dict[str, Any] = {"marks": [], "kinds": {}, "unread": [], "why_not": None}
    if not page_is_picture(page):
        res["why_not"] = "the sheet is not a picture"
        return res
    if not titles:
        res["why_not"] = "no vertical DOORS / WINDOWS SCHEDULE title on the sheet"
        return res
    S = RENDER_DPI / 72.0
    H = int(round(page.height * S))
    seen: List[Tuple[float, float]] = []
    with pos._READ_LOCK:
        eng = plan_ocr._load()
        if eng is None:
            res["why_not"] = "OCR engine not available"
            return res
        bands = _bands(H)
        for k, (top, bot) in enumerate(bands):
            img = page.render((0.0, top / S, page.width, bot / S), RENDER_DPI)
            try:
                gray = np.asarray(img.convert("L"))
            finally:
                img.close()
            for (cx_, cy_), r, (x, y, w, h) in _bubbles(gray, S, k == 0, k == len(bands) - 1):
                cx, cy = cx_ / S, (top + cy_) / S
                if any(abs(cx - sx) < 1.0 and abs(cy - sy) < 1.0 for sx, sy in seen):
                    continue
                seen.append((cx, cy))
                pad = 2
                roi = gray[max(y - pad, 0):y + h + pad, max(x - pad, 0):x + w + pad]
                inv = (255 - roi).astype(np.uint8)       # white label on a black disc -> dark on light
                yy, xx = np.ogrid[:roi.shape[0], :roi.shape[1]]
                m = (xx - (cx_ - max(x - pad, 0))) ** 2 + (yy - (cy_ - max(y - pad, 0))) ** 2 <= (r - 1.5) ** 2
                inv = np.where(m, inv, 255).astype(np.uint8)
                try:
                    got = _read_gray(eng, inv)
                except Exception as e:
                    got = {"text": None, "why": f"not read ({type(e).__name__})", "reads": []}
                # the title this bubble belongs to: the nearest one by the centre of its text,
                # among those to its left, and clearly nearer than the next
                near = sorted((abs(t["yc"] - cy), t) for t in titles if cx > t["x"])
                here = [near[0][1]] if near and (len(near) == 1 or near[0][0] < 0.8 * near[1][0]) else []
                where = {"x": cx, "y": cy, "read": got["reads"]}
                key = _digit_slots(squash(got["text"]))
                if got["text"] is None or not _MARK.match(key):
                    res["unread"].append(dict(where, why=got["why"] or f"reads '{got['text']}', not in the form of a mark"))
                    continue
                if len(here) != 1:
                    res["unread"].append(dict(where, why=f"'{got['text']}': under {len(here)} schedule titles"))
                    continue
                kind = here[0]["kind"]
                if key in res["kinds"] and res["kinds"][key] != kind:
                    res["kinds"][key] = None
                    continue
                if key not in res["marks"]:
                    res["marks"].append(key)
                res["kinds"].setdefault(key, kind)
            del gray
            gc.collect()
    # THE SCHEDULE'S OWN INSET TAGS: each panel also draws its tag symbol (the
    # hexagon "W3 60x72" under the elevation), read like a plan tag. A mark read
    # from a bubble AND an inset must give the same kind; one read from either
    # alone is used. A bubble the renderings argue about is then not lost.
    try:
        for r in read_page_tags(page, [(b[1], b[2], b[3], b[4]) for b in boxes]):
            key = _digit_slots(squash(r["text"]))
            if r["text"] is None or not _MARK.match(key):
                continue
            near = sorted((abs(t["yc"] - r["y"]), t) for t in titles if r["x"] > t["x"])
            if not near or (len(near) > 1 and near[0][0] >= 0.8 * near[1][0]):
                continue
            kind = near[0][1]["kind"]
            if res["kinds"].get(key, kind) != kind:
                res["kinds"][key] = None
                continue
            res["kinds"][key] = kind
            if key not in res["marks"]:
                res["marks"].append(key)
    except Exception as e:                      # the insets only ever add marks
        logger.warning("schedule inset tags not read: %r", e)
    res["marks"] = [m for m in res["marks"] if res["kinds"].get(m)]
    if not res["marks"]:
        res["why_not"] = "no type bubble could be read"
    return res
