"""What of a page a person can see. For the counting readers (lib.plan_columns_by_mark).

PlanPage lists every painted path and every word of a page, also those on a layer that is off, outside their clip, or under an opaque
patch drawn later. `only` gives the page with just what shows on its rendered picture: the picture is the second, independent witness of
everything that is counted. `pasted` lists what shows and is no path or word: pictures and markups, which no reader here looks into.
`hidden` lists what was taken away at a size a person would ask about, and `unread` finds ink on the picture that none of the paths kept
explains: a gradient, a sign of a symbol font, a pattern.

A page with no PDF behind it (a stored reading) is taken as it is.
"""
from __future__ import annotations

import ctypes
import math
from typing import Any, List, Optional, Tuple

import numpy as np

PX = 2.0                         # pixels to the point
CONTRAST = 0.05                  # a stroke stands out from what is round it by at least this
HIDDEN, PARTLY = 0.12, 0.6       # so little of a thing shows: it is hidden, or partly covered
_STROKE_POINTS = 48
WIDE_PT = 2.5                    # a stroke so wide is judged by its tone over its whole width: both its edges lie outside the window of CONTRAST
UNREAD = 0.2                     # the picture is darker than the paths make it by this much: something else is drawn there


class Shown:
    """A page whose `drawings` and `directed_word_boxes` are what shows. `veiled`: the boxes of things that show only in part;
    `pasted`: [{"what", "box"}]; `hidden`: the boxes of the closed or wide things that do not show; `grey`: the picture, None when there is none."""

    def __init__(self, page, drawings, words, veiled, pasted_, hidden=(), grey=None):
        self._page, self.drawings, self.directed_word_boxes, self.veiled, self.pasted = page, drawings, words, veiled, pasted_
        self.hidden, self.grey = list(hidden), grey

    @property
    def directed_words(self):
        return [(t, (x0 + x1) / 2, (top + bot) / 2, d) for t, x0, top, x1, bot, d in self.directed_word_boxes]

    @property
    def words(self):
        return [(t, x, y) for t, x, y, _d in self.directed_words]

    def __getattr__(self, name):
        return getattr(self._page, name)


def around(a: np.ndarray, n: int, what) -> np.ndarray:
    """The least (np.minimum) or the most (np.maximum) of a picture of bytes within a square of n by n, n odd, round every place."""
    for _axis in (0, 1):
        got = np.full((a.shape[0] + n - 1, a.shape[1]), 255 if what is np.minimum else 0, dtype=np.uint8)
        got[n // 2:n // 2 + a.shape[0]] = a
        have = 1
        while have < n:                                                # each step looks twice as far
            step = min(have, n - have)
            got = what(got[:-step], got[step:])
            have += step
        a = got.T
    return np.ascontiguousarray(a)


def only(page) -> Any:
    """The page with only what shows on its picture."""
    if isinstance(page, Shown):
        return page
    if not hasattr(page, "_pg"):
        return Shown(page, page.drawings, page.directed_word_boxes, [], [])
    img = page.render((0.0, 0.0, page.width, page.height), int(72 * PX)).convert("L")
    raw = np.asarray(img, dtype=np.uint8)
    grey = raw.astype(np.float32) / 255.0
    low = around(raw, 3, np.minimum).astype(np.float32) / 255.0
    spread = around(raw, 7, np.maximum).astype(np.float32) / 255.0 - low
    size = grey.shape

    def at(pts):
        p = np.asarray(pts, dtype=float).reshape(-1, 2)
        i, j = (p[:, 1] * PX).astype(int), (p[:, 0] * PX).astype(int)
        ok = (i >= 0) & (j >= 0) & (i < size[0]) & (j < size[1])
        return np.clip(i, 0, size[0] - 1), np.clip(j, 0, size[1] - 1), ok
    drawings, veiled = page.drawings, []
    pts: List[tuple] = []
    own: List[int] = []
    for n, d in enumerate(drawings):
        got = _points(d["items"])
        pts += got
        own += [n] * len(got)
    if not pts:
        return Shown(page, drawings, page.directed_word_boxes, [], pasted(page, grey), (), grey)
    i, j, ok = at(pts)
    seen = ok & (spread[i, j] >= CONTRAST) & (low[i, j] < 0.985)
    own_ = np.array(own)
    total = np.bincount(own_, minlength=len(drawings))
    share = np.bincount(own_, weights=seen, minlength=len(drawings)) / np.maximum(total, 1)
    keep, hidden = [], []
    for n, d in enumerate(drawings):
        r = d["rect"]
        w, h = r[2] - r[0], r[3] - r[1]
        tone = _tone(d)
        if d.get("filled") and tone is not None and tone >= 0.985 and (d.get("width") is None or _lum(d.get("colour")) >= 0.985):
            keep.append(d)                                             # a white patch shows by what it hides
            continue
        s = float(share[n])
        wide = float(d.get("width") or 0.0)
        if wide >= WIDE_PT and not d.get("filled") and _lum(d.get("colour")) < 0.9:
            a, b, good = at(_across(d["items"], wide))                 # a filled bar: its own tone, or something darker, over all its width
            s = max(s, float((good & (grey[a, b] <= _lum(d.get("colour")) + 0.25)).mean()) if len(a) else 0.0)
        if d.get("filled") and tone is not None and tone < 0.9 and min(w, h) >= 3.0:
            inside = _inside(d["items"], r)
            if len(inside):
                a, b, good = at(inside)
                s = float((good & (grey[a, b] <= tone + 0.25)).mean())     # its own tone, or something darker drawn over it
                if s <= HIDDEN and d.get("width") is not None and _lum(d.get("colour")) < 0.9 and float(share[n]) > PARTLY:
                    s = PARTLY / 2                                     # its outline shows and its fill does not
        if s <= HIDDEN:
            if max(w, h) < 1.5 and total[n] and ok[own_ == n].all():
                keep.append(d)                                         # too small to be told from its paper
            elif min(w, h) + wide >= 3.0 and max(w, h) + wide <= 420.0 and (d.get("filled") or wide >= WIDE_PT or _closed(d["items"])):
                hidden.append((r[0] - wide / 2, r[1] - wide / 2, r[2] + wide / 2, r[3] + wide / 2) if w < 0.5 or h < 0.5 else tuple(r))
            continue
        keep.append(d)
        if s < PARTLY and 3.0 <= min(w, h) and max(w, h) <= 420.0:
            veiled.append(tuple(r))
    words = []
    for q in page.directed_word_boxes:
        x0, y0, x1, y1 = q[1:5]
        a, b = np.meshgrid(np.linspace(x0, x1, 9), np.linspace(y0, y1, 7))
        i, j, good = at(np.stack([a.ravel(), b.ravel()], 1))
        if (good & (spread[i, j] >= CONTRAST)).mean() >= 0.1:
            words.append(q)
    return Shown(page, keep, words, veiled, pasted(page, grey), hidden, grey)


def _closed(items) -> bool:
    return len(items) >= 3 and math.dist(items[0][1], items[-1][-1]) <= 1.0


def _across(items, width: float) -> List[tuple]:
    """Places along the strokes of a path and over their width."""
    out = []
    for it in items[:_STROKE_POINTS]:
        (x1, y1), (x2, y2) = it[1], it[-1]
        n = max(math.dist(it[1], it[-1]), 1e-6)
        ux, uy = (x2 - x1) / n, (y2 - y1) / n
        for t in (0.1, 0.3, 0.5, 0.7, 0.9):
            for o in (-0.35, 0.0, 0.35):
                out.append((x1 + ux * n * t - uy * o * width, y1 + uy * n * t + ux * o * width))
    return out


def _runs(items) -> List[list]:
    """The connected runs of a path as points."""
    out: List[list] = []
    for it in items:
        p, q = it[1], it[-1]
        if not out or math.dist(out[-1][-1], p) > 1.0:
            out.append([p])
        if it[0] != "l":
            for t in (0.25, 0.5, 0.75):
                w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
                out[-1].append(tuple(sum(w[m] * it[m + 1][a] for m in range(4)) for a in (0, 1)))
        out[-1].append(q)
    return out


def unread(shown, least: float, most: float) -> List[tuple]:
    """The boxes of the patches of ink on the picture, `least` to `most` points on a side, that no path kept, no picture and no word explains.
    A word explains its own letters; a sign of one solid block is no letter."""
    grey = getattr(shown, "grey", None)
    if grey is None:
        return []
    from PIL import Image, ImageChops, ImageDraw
    from scipy import ndimage
    img = Image.new("L", (grey.shape[1], grey.shape[0]), 255)
    pen = ImageDraw.Draw(img)
    for d in shown.drawings:
        if d.get("filled"):
            tone = _tone(d)
            tone = 0 if tone is None else int(round(tone * 255))
            runs = [[(x * PX, y * PX) for x, y in r] for r in _runs(d["items"]) if len(r) >= 3]
            if len(runs) == 1:
                pen.polygon(runs[0], fill=tone, outline=tone)
            elif runs:                                                 # a run inside another is a hole in it
                xs, ys = [p[0] for r in runs for p in r], [p[1] for r in runs for p in r]
                x0, y0 = max(int(min(xs)) - 1, 0), max(int(min(ys)) - 1, 0)
                x1, y1 = min(int(max(xs)) + 2, img.width), min(int(max(ys)) + 2, img.height)
                if x1 <= x0 or y1 <= y0:
                    continue
                mask = Image.new("1", (x1 - x0, y1 - y0), 0)
                if len(runs) > 400:
                    q = ImageDraw.Draw(mask)
                    for r in runs:
                        q.polygon([(x - x0, y - y0) for x, y in r], fill=1)
                else:
                    for r in runs:
                        one = Image.new("1", mask.size, 0)
                        ImageDraw.Draw(one).polygon([(x - x0, y - y0) for x, y in r], fill=1)
                        mask = ImageChops.logical_xor(mask, one)
                img.paste(tone, (x0, y0, x1, y1), mask)
        if d.get("width") is not None:
            tone, w = int(round(_lum(d.get("colour")) * 255)), max(int(round(float(d["width"]) * PX)), 1)
            for r in _runs(d["items"]):
                pen.line([(x * PX, y * PX) for x, y in r], fill=tone, width=w)
    rest = np.asarray(img, dtype=np.uint8).astype(np.float32) / 255.0 - grey >= UNREAD
    for o in shown.pasted:                                             # said on its own
        x0, y0, x1, y1 = (int(v * PX) for v in o["box"])
        rest[max(y0 - 2, 0):y1 + 3, max(x0 - 2, 0):x1 + 3] = False
    n = max(int(0.7 * least * PX), 5) | 1
    kept = around(rest.astype(np.uint8), n, np.minimum) if rest.any() else np.zeros_like(rest)
    if not kept.any():
        return []
    lab, _n = ndimage.label(around(kept, n, np.maximum) > 0, np.ones((3, 3)))
    words = np.array([q[1:5] for q in shown.directed_word_boxes], dtype=float).reshape(-1, 4)
    long_ = np.array([len(str(q[0]).strip()) > 1 for q in shown.directed_word_boxes], dtype=bool)
    out = []
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        b = (sl[1].start / PX, sl[0].start / PX, sl[1].stop / PX, sl[0].stop / PX)
        w, h = b[2] - b[0], b[3] - b[1]
        if max(w, h) < least or max(w, h) > most:
            continue
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        at = (words[:, 0] - 1 <= x) & (x <= words[:, 2] + 1) & (words[:, 1] - 1 <= y) & (y <= words[:, 3] + 1)
        if at.any() and ((at & long_).any() or float((rest[sl]).mean()) < 0.7):
            continue
        out.append(b)
    return out


def _lum(c) -> float:
    return 0.0 if c is None else (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255.0


def _tone(d: dict) -> Optional[float]:
    """The tone a path is filled with, None when it has no plain colour."""
    c = d.get("fill_colour", d.get("colour"))
    return None if c is None else _lum(c)


def _points(items) -> List[tuple]:
    """Places along the strokes of a path, spread over its whole length."""
    each = max(2, min(12, _STROKE_POINTS // max(len(items), 1)))
    step = max(1, len(items) * each // (4 * _STROKE_POINTS))
    out = []
    for it in items[::step]:
        p, q = it[1], it[-1]
        if it[0] == "l":
            out += [(p[0] + (q[0] - p[0]) * (k + 0.5) / each, p[1] + (q[1] - p[1]) * (k + 0.5) / each) for k in range(each)]
        else:
            for k in range(each):
                t = (k + 0.5) / each
                w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
                out.append(tuple(sum(w[m] * it[m + 1][a] for m in range(4)) for a in (0, 1)))
    return out


def _inside(items, r) -> np.ndarray:
    """Places inside a filled path, by the even-odd rule over its strokes."""
    n = 7
    gx, gy = np.meshgrid(r[0] + (np.arange(n) + 0.5) * (r[2] - r[0]) / n, r[1] + (np.arange(n) + 0.5) * (r[3] - r[1]) / n)
    p = np.stack([gx.ravel(), gy.ravel()], 1)
    odd = np.zeros(len(p), dtype=bool)
    for it in items:
        run = [it[1], it[2]] if it[0] == "l" else [it[1]] + [tuple(sum(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)[m] * it[m + 1][a]
                                                                       for m in range(4)) for a in (0, 1)) for t in (0.25, 0.5, 0.75, 1.0)]
        for (x1, y1), (x2, y2) in zip(run, run[1:]):
            if y1 == y2:
                continue
            cross = (p[:, 1] < y1) != (p[:, 1] < y2)
            odd ^= cross & (p[:, 0] < x1 + (p[:, 1] - y1) * (x2 - x1) / (y2 - y1))
    return p[odd]


def pasted(page, grey: Optional[np.ndarray] = None) -> List[dict]:
    """The pictures and the markups that show on the page: [{"what": "picture" | "markup", "box"}]. Links, popups, and markups that are
    hidden, do not print or have nothing to paint are none."""
    import pypdfium2.raw as R

    from lib.pdfium_lock import PDFIUM_LOCK
    from lib.plan_page import _mul
    out: List[dict] = []

    def box_of(corners) -> Tuple[float, float, float, float]:
        q = [page._to_display(x, y) for x, y in corners]
        return (min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q))

    def walk(obj, pm, depth):
        kind = R.FPDFPageObj_GetType(obj)
        if kind not in (R.FPDF_PAGEOBJ_FORM, R.FPDF_PAGEOBJ_IMAGE):
            return
        fm = R.FS_MATRIX()
        own = (fm.a, fm.b, fm.c, fm.d, fm.e, fm.f) if R.FPDFPageObj_GetMatrix(obj, ctypes.byref(fm)) else (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        a, b, c, d, e, f = _mul(own, pm)
        if kind == R.FPDF_PAGEOBJ_IMAGE:
            out.append({"what": "picture", "box": box_of([(e, f), (a + e, b + f), (c + e, d + f), (a + c + e, b + d + f)])})
        elif depth < 15:
            for i in range(R.FPDFFormObj_CountObjects(obj)):
                walk(R.FPDFFormObj_GetObject(obj, i), (a, b, c, d, e, f), depth + 1)
    with PDFIUM_LOCK:
        raw = page._pg.raw
        for i in range(R.FPDFPage_CountObjects(raw)):
            walk(R.FPDFPage_GetObject(raw, i), (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), 0)
        for i in range(R.FPDFPage_GetAnnotCount(raw)):
            an = R.FPDFPage_GetAnnot(raw, i)
            if not an:
                continue
            try:
                flags = R.FPDFAnnot_GetFlags(an)
                if R.FPDFAnnot_GetSubtype(an) in (R.FPDF_ANNOT_LINK, R.FPDF_ANNOT_POPUP) or flags & (2 | 32) or not flags & 4:
                    continue
                if R.FPDFAnnot_GetAP(an, 0, None, 0) <= 2 and R.FPDFAnnot_GetSubtype(an) == R.FPDF_ANNOT_WIDGET:
                    continue
                r = R.FS_RECTF()
                if R.FPDFAnnot_GetRect(an, ctypes.byref(r)):
                    out.append({"what": "markup", "box": box_of([(r.left, r.bottom), (r.right, r.top), (r.left, r.top), (r.right, r.bottom)])})
            finally:
                R.FPDFPage_CloseAnnot(an)
    keep = []
    for o in out:
        x0, y0, x1, y1 = o["box"]
        if x1 <= 0 or y1 <= 0 or x0 >= page.width or y0 >= page.height or max(x1 - x0, y1 - y0) < 2.0:
            continue
        if o["what"] == "picture" and grey is not None:
            q = grey[max(int(y0 * PX), 0):int(math.ceil(y1 * PX)) + 1, max(int(x0 * PX), 0):int(math.ceil(x1 * PX)) + 1]
            if not q.size or float(q.min()) >= 0.985:                  # it paints nothing a person sees
                continue
        keep.append(o)
    return keep


__all__ = ["only", "pasted", "unread", "Shown"]
