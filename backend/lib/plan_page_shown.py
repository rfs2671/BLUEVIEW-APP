"""What of a page a person can see. For the counting readers (lib.plan_columns_by_mark).

PlanPage lists every painted path and every word of a page, also those on a layer that is off, outside their clip, or under an opaque
patch drawn later. `only` gives the page with just what shows on its rendered picture: the picture is the second, independent witness of
everything that is counted. `pasted` lists what shows and is no path or word: pictures and markups, which no reader here looks into.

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


class Shown:
    """A page whose `drawings` and `directed_word_boxes` are what shows. `veiled`: the boxes of things that show only in part;
    `pasted`: [{"what", "box"}]."""

    def __init__(self, page, drawings, words, veiled, pasted_):
        self._page, self.drawings, self.directed_word_boxes, self.veiled, self.pasted = page, drawings, words, veiled, pasted_

    @property
    def directed_words(self):
        return [(t, (x0 + x1) / 2, (top + bot) / 2, d) for t, x0, top, x1, bot, d in self.directed_word_boxes]

    @property
    def words(self):
        return [(t, x, y) for t, x, y, _d in self.directed_words]

    def __getattr__(self, name):
        return getattr(self._page, name)


def only(page) -> Any:
    """The page with only what shows on its picture."""
    if isinstance(page, Shown):
        return page
    if not hasattr(page, "_pg"):
        return Shown(page, page.drawings, page.directed_word_boxes, [], [])
    img = page.render((0.0, 0.0, page.width, page.height), int(72 * PX)).convert("L")
    grey = np.asarray(img, dtype=np.uint8).astype(np.float32) / 255.0
    from scipy import ndimage
    low = ndimage.minimum_filter(grey, 3)
    spread = ndimage.maximum_filter(grey, 7) - ndimage.minimum_filter(grey, 3)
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
        return Shown(page, drawings, page.directed_word_boxes, [], pasted(page, grey))
    i, j, ok = at(pts)
    seen = ok & (spread[i, j] >= CONTRAST) & (low[i, j] < 0.985)
    own_ = np.array(own)
    total = np.bincount(own_, minlength=len(drawings))
    share = np.bincount(own_, weights=seen, minlength=len(drawings)) / np.maximum(total, 1)
    keep = []
    for n, d in enumerate(drawings):
        r = d["rect"]
        w, h = r[2] - r[0], r[3] - r[1]
        tone = _tone(d)
        if d.get("filled") and tone is not None and tone >= 0.985 and (d.get("width") is None or _lum(d.get("colour")) >= 0.985):
            keep.append(d)                                             # a white patch shows by what it hides
            continue
        s = float(share[n])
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
    return Shown(page, keep, words, veiled, pasted(page, grey))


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


__all__ = ["only", "pasted", "Shown"]
