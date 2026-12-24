"""THE DRAWING OBJECTS OF ONE PAGE, as they are painted: every path with its pen, its two colours and its dashes, in
the order the file draws them, and beside them the pictures, the shadings and the printed text.

lib.plan_page gives the readers the paths' lines. What is under a pipe can be drawn by any painting operator, so this
walk keeps all of them. Everything is in the page's display space (points, origin top left, y down)."""
from __future__ import annotations

import ctypes
import math
from typing import List, Optional, Tuple

import numpy as np

from lib.pdfium_lock import PDFIUM_LOCK

#: one curve is read as this many straight pieces
CURVE_STEPS = 6
_T = np.arange(1, CURVE_STEPS + 1) / CURVE_STEPS
_B = np.stack([(1 - _T) ** 3, 3 * (1 - _T) ** 2 * _T, 3 * (1 - _T) * _T ** 2, _T ** 3], axis=1)


#: the colour of paint that is not one colour (a pattern)
UNKNOWN = (127, 127, 127, 255)


class Obj:
    """One painted object. `subs`: [(N x 2 points, closed, curved)]; `fill` / `stroke`: (r, g, b) or None; `text`: what a
    printed text says."""
    __slots__ = ("z", "kind", "subs", "fill", "stroke", "pen", "dash", "box", "text")

    def __init__(self, z, kind, subs, fill=None, stroke=None, pen=0.0, dash=0, box=None, text=""):
        self.z, self.kind, self.subs, self.text = z, kind, subs, text
        self.fill, self.stroke, self.pen, self.dash = fill, stroke, pen, dash
        if box is not None:
            self.box = box
            return
        lo = np.min([s[0].min(axis=0) for s in subs], axis=0)
        hi = np.max([s[0].max(axis=0) for s in subs], axis=0)
        self.box = (float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))


def _mul(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D, e * A + f * C + E, e * B + f * D + F)


def _display(page) -> Tuple[np.ndarray, np.ndarray]:
    """(2x2, offset) of user space -> display space, read off the page's own transform."""
    o = np.array(page._to_display(0.0, 0.0))
    return np.array([np.array(page._to_display(1.0, 0.0)) - o, np.array(page._to_display(0.0, 1.0)) - o]), o


def _wording(R, o, tp) -> str:
    n = R.FPDFTextObj_GetText(o, tp, None, 0)
    if n <= 2:
        return ""
    buf = (ctypes.c_ushort * (n // 2 + 1))()
    R.FPDFTextObj_GetText(o, tp, buf, n)
    return bytes(buf)[:n].decode("utf-16-le", "ignore").replace("\x00", "")


def is_wording(t: str) -> bool:
    """Printed text that says something. A row of points, or one letter over and over, is a pattern drawn with a font."""
    t = "".join(t.split())
    return not t or not (len(set(t)) == 1 and len(t) >= 3 or not any(c.isalnum() for c in t) and len(set(t)) <= 2)


def read(page) -> List[Obj]:
    """Every painted object. Printed text that is no wording comes as kind "glyphs", one ring to a letter."""
    import pypdfium2.raw as R
    A, off = _display(page)
    out: List[Obj] = []
    fx, fy = ctypes.c_float(), ctypes.c_float()
    rx, ry = ctypes.byref(fx), ctypes.byref(fy)
    ints = [ctypes.c_uint() for _ in range(4)]
    refs = [ctypes.byref(v) for v in ints]
    fl, st, pw = ctypes.c_int(), ctypes.c_int(), ctypes.c_float()
    fm = R.FS_MATRIX()
    seg_of, pt_of, type_of, close_of = (R.FPDFPath_GetPathSegment, R.FPDFPathSegment_GetPoint, R.FPDFPathSegment_GetType,
                                        R.FPDFPathSegment_GetClose)

    def matrix(o):
        if not R.FPDFPageObj_GetMatrix(o, ctypes.byref(fm)):
            return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        return (fm.a, fm.b, fm.c, fm.d, fm.e, fm.f)

    def show(raw, m):
        q = np.asarray(raw, dtype=float).reshape(-1, 2)
        u = np.stack([m[0] * q[:, 0] + m[2] * q[:, 1] + m[4], m[1] * q[:, 0] + m[3] * q[:, 1] + m[5]], axis=1)
        return u @ A + off

    def subpaths(o, m):
        subs, cur, curved, hold = [], [], False, []
        xs, ys = [], []
        a, b = m[0] * A[0, 0] + m[1] * A[1, 0], m[0] * A[0, 1] + m[1] * A[1, 1]
        c, d = m[2] * A[0, 0] + m[3] * A[1, 0], m[2] * A[0, 1] + m[3] * A[1, 1]
        e, f = m[4] * A[0, 0] + m[5] * A[1, 0] + off[0], m[4] * A[0, 1] + m[5] * A[1, 1] + off[1]
        a, b, c, d, e, f = float(a), float(b), float(c), float(d), float(e), float(f)

        def flush(closed):
            nonlocal cur, curved
            if len(cur) > 1:
                gap = math.dist(cur[0], cur[-1])
                p = np.array(cur + cur[:1] if closed and gap > 1e-3 else cur)
                subs.append((p, closed or gap < 0.05, curved))
                xs.extend(q[0] for q in cur)
                ys.extend(q[1] for q in cur)
            cur, curved = cur[:1] if closed else [], False
        for i in range(R.FPDFPath_CountSegments(o)):
            s = seg_of(o, i)
            pt_of(s, rx, ry)
            u, v, k = fx.value, fy.value, type_of(s)
            q = (a * u + c * v + e, b * u + d * v + f)
            if k == 2:                                   # move
                flush(False)
                cur = [q]
            elif k == 0:                                 # line
                cur.append(q)
            else:                                        # one point of a curve
                hold.append(q)
                if len(hold) == 3 and cur:
                    cur.extend(map(tuple, (_B @ np.array([cur[-1], *hold])).tolist()))
                    curved = True
                if len(hold) == 3:
                    hold = []
            if close_of(s):
                flush(True)
        flush(False)
        return subs, (min(xs), min(ys), max(xs), max(ys)) if xs else None

    def colour(get, o):
        if not get(o, *refs):
            return UNKNOWN
        c = tuple(int(v.value) for v in ints)
        return c if c[3] else UNKNOWN                       # a pattern has no colour of its own; the printed sheet shows it

    def walk(o, pm, depth):
        k = R.FPDFPageObj_GetType(o)
        if k == R.FPDF_PAGEOBJ_FORM:
            if depth < 15:
                m = _mul(matrix(o), pm)
                for i in range(R.FPDFFormObj_CountObjects(o)):
                    walk(R.FPDFFormObj_GetObject(o, i), m, depth + 1)
            return
        z = len(out)
        if k == R.FPDF_PAGEOBJ_PATH:
            R.FPDFPath_GetDrawMode(o, ctypes.byref(fl), ctypes.byref(st))
            if not fl.value and not st.value:
                return
            m = _mul(matrix(o), pm)
            subs, box = subpaths(o, m)
            if not subs:
                return
            f = colour(R.FPDFPageObj_GetFillColor, o) if fl.value else None
            s = colour(R.FPDFPageObj_GetStrokeColor, o) if st.value else None
            pen = 0.0
            if s and R.FPDFPageObj_GetStrokeWidth(o, ctypes.byref(pw)):
                pen = float(pw.value) * math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))
            out.append(Obj(z, "path", subs, f and f[:3], s and s[:3], pen, int(R.FPDFPageObj_GetDashCount(o)) if s else 0, box))
        elif k == R.FPDF_PAGEOBJ_IMAGE:
            out.append(Obj(z, "picture", [(show([(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)], _mul(matrix(o), pm)), True, False)]))
        elif k in (R.FPDF_PAGEOBJ_SHADING, R.FPDF_PAGEOBJ_TEXT):
            quad = R.FS_QUADPOINTSF()
            if k == R.FPDF_PAGEOBJ_TEXT and R.FPDFPageObj_GetRotatedBounds(o, ctypes.byref(quad)):
                c = [(quad.x1, quad.y1), (quad.x2, quad.y2), (quad.x3, quad.y3), (quad.x4, quad.y4), (quad.x1, quad.y1)]
                said = " ".join(_wording(R, o, tp).split())
                t = said.replace(" ", "")
                q = show(c, pm)
                if is_wording(t):
                    out.append(Obj(z, "text", [(q, True, False)], text=said))
                    return
                long = 0 if math.dist(q[0], q[1]) >= math.dist(q[1], q[2]) else 1      # cut along its length, a piece to a letter
                a, b, c_, d = np.roll(q[:4], -long, axis=0)
                k = np.linspace(0, 1, len(t) + 1)
                out.append(Obj(z, "glyphs", [(np.array([a + (b - a) * u, a + (b - a) * v, d + (c_ - d) * v, d + (c_ - d) * u, a + (b - a) * u]), True, False)
                                             for u, v in zip(k, k[1:])], fill=(0, 0, 0)))
                return
            b = [ctypes.c_float() for _ in range(4)]
            if R.FPDFPageObj_GetBounds(o, *[ctypes.byref(v) for v in b]):
                l, lo, r, hi = [v.value for v in b]
                out.append(Obj(z, "shading" if k == R.FPDF_PAGEOBJ_SHADING else "text",
                               [(show([(l, lo), (r, lo), (r, hi), (l, hi), (l, lo)], pm), True, False)]))

    with PDFIUM_LOCK:
        pg = page._pg.raw
        tp = R.FPDFText_LoadPage(pg)
        for i in range(R.FPDFPage_CountObjects(pg)):
            walk(R.FPDFPage_GetObject(pg, i), (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), 0)
        R.FPDFText_ClosePage(tp)
    return out


def picture(page, per_pt: float) -> np.ndarray:
    """The page as printed but for its printed text, in grey (0 black, 255 paper), `per_pt` pixels to a point."""
    import pypdfium2.raw as R
    hidden = []

    def hide(o, depth):
        k = R.FPDFPageObj_GetType(o)
        if k == R.FPDF_PAGEOBJ_TEXT and is_wording(_wording(R, o, tp)):
            hidden.append((o, R.FPDFTextObj_GetTextRenderMode(o)))
            R.FPDFTextObj_SetTextRenderMode(o, R.FPDF_TEXTRENDERMODE_INVISIBLE)
        elif k == R.FPDF_PAGEOBJ_FORM and depth < 15:
            for i in range(R.FPDFFormObj_CountObjects(o)):
                hide(R.FPDFFormObj_GetObject(o, i), depth + 1)
    with PDFIUM_LOCK:
        pg = page._pg.raw
        tp = R.FPDFText_LoadPage(pg)
        try:
            for i in range(R.FPDFPage_CountObjects(pg)):
                hide(R.FPDFPage_GetObject(pg, i), 0)
            bm = page._pg.render(scale=per_pt, grayscale=True, draw_annots=False, may_draw_forms=False)
            try:
                a = bm.to_numpy()
                return np.array(a[:, :, 0] if a.ndim == 3 else a)
            finally:
                bm.close()
        finally:
            for o, mode in hidden:
                R.FPDFTextObj_SetTextRenderMode(o, mode)
            R.FPDFText_ClosePage(tp)


__all__ = ["Obj", "read", "picture", "CURVE_STEPS"]
