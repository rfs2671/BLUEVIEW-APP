"""One PDF page, read for the spatial plan reader - pypdfium2 + pdfplumber.

PyMuPDF is AGPL-3.0 and was ruled out for a hosted product
(test_plan_text.test_no_agpl_pdf_library). Everything the space and takeoff
steps need from a page comes from here instead, in DISPLAY space (the page's
/Rotate applied, origin top-left, y down - the frame a person reads):

    drawings  every painted path: {"layer", "items", "rect", "colour"}
              items are ("l", p, q) straight segments and ("c", p0, c1, c2, p3)
              cubic curves; "layer" is the optional-content (CAD layer) name
              the path is marked with, "" when none; "rect" its bounding box
    words     [(text, x, y)] - each word's centre
    render()  a crop of the page as a PIL image, for OCR

pypdfium2 (Apache-2.0/BSD) is the renderer pdfplumber already depends on;
pdfplumber (MIT) reads the words. Neither is new to requirements.txt.

A path's layer is the "OC" marked-content its object carries; a path inside
a form XObject with no mark of its own takes the form's.
"""
from __future__ import annotations

import ctypes
import functools
import logging
import math
import os
import pickle
import threading
from types import SimpleNamespace
from typing import Dict, List, Optional, Tuple

from lib.pdfium_lock import PDFIUM_LOCK

#: pdfium path segment types (fpdf_edit.h)
_LINETO, _BEZIERTO, _MOVETO = 0, 1, 2


def _u16(fn, *args) -> Optional[str]:
    ln = ctypes.c_ulong()
    buf = (ctypes.c_ushort * 512)()
    if not fn(*args, buf, ctypes.sizeof(buf), ctypes.byref(ln)):
        return None
    return bytes(buf)[:ln.value].decode("utf-16-le").rstrip("\x00")


@functools.lru_cache(maxsize=1)
def _pdfium() -> SimpleNamespace:
    """The few pdfium calls a sheet's paths are read with, hundreds of thousands a sheet: the same functions of the same
    library, with an object's handle passed as a plain number, and without handing the interpreter over at each call (a
    call takes less than a microsecond; the wait to get the interpreter back from a busy thread is thousands of them)."""
    import pypdfium2.raw as R
    P, I, U, F = ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_float)

    def of(name, res, *takes):
        return ctypes.PYFUNCTYPE(res, *takes)(ctypes.cast(getattr(R, name), P).value)
    ints = ctypes.POINTER(I)
    return SimpleNamespace(
        page_count=of("FPDFPage_CountObjects", I, P), page_at=of("FPDFPage_GetObject", P, P, I),
        form_count=of("FPDFFormObj_CountObjects", I, P), form_at=of("FPDFFormObj_GetObject", P, P, ctypes.c_ulong),
        kind=of("FPDFPageObj_GetType", I, P), matrix=of("FPDFPageObj_GetMatrix", I, P, ctypes.POINTER(R.FS_MATRIX)),
        marks=of("FPDFPageObj_CountMarks", I, P), mark_at=of("FPDFPageObj_GetMark", P, P, ctypes.c_ulong),
        mode=of("FPDFPath_GetDrawMode", I, P, ints, ints), width=of("FPDFPageObj_GetStrokeWidth", I, P, F),
        pen=of("FPDFPageObj_GetStrokeColor", I, P, U, U, U, U), fill=of("FPDFPageObj_GetFillColor", I, P, U, U, U, U),
        segments=of("FPDFPath_CountSegments", I, P), segment=of("FPDFPath_GetPathSegment", P, P, I),
        point=of("FPDFPathSegment_GetPoint", I, P, F, F), op=of("FPDFPathSegment_GetType", I, P),
        close=of("FPDFPathSegment_GetClose", I, P), FORM=R.FPDF_PAGEOBJ_FORM, PATH=R.FPDF_PAGEOBJ_PATH)


def _mul(m, n):
    """m then n, as (a, b, c, d, e, f)."""
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D,
            e * A + f * C + E, e * B + f * D + F)


log = logging.getLogger(__name__)

#: A PAGE TOO DENSE TO READ. Parsing the text of a page with a million drawn paths takes gigabytes and minutes, and a
#: process that runs out of memory there dies with everything it was reading (Baily's zoning sheet: 942,974 paths,
#: 4.7 GB). Past this many objects a page is not parsed at all: no ink, no words, and the reason on the takeoff.
TOO_DENSE_OBJECTS = int(os.environ.get("PLAN_TOO_DENSE_OBJECTS", "600000"))
TOO_DENSE = "This page is too dense to read. Its doors, windows and walls are not counted"
#: the set-health kind the takeoff lists such a page by
TOO_DENSE_KIND = "page_too_dense"


def too_dense_health(page: dict, track: str) -> dict:
    sheet = str(page.get("sheet_number") or f"p{page.get('page_number')}")
    return {"kind": TOO_DENSE_KIND, "sheet": sheet, "subject": sheet, "track": track, "detail": TOO_DENSE}

#: THE DRAWINGS OF A PAGE ARE PARSED ONCE PER PASS, NOT ONCE PER STAGE. Reading a page's
#: paths through pdfium is the slowest single step of the glyph pass (5-13 s a plan sheet,
#: 890,000 paths over Baily's six floors) and every stage opened its own PlanPage and read
#: them again (floors, areas, walls, stairs, voids, openings, stacks, model3d: ten reads of
#: each sheet). A PlanPage given a `cache_dir` keeps the parsed list there, pickled: the next
#: PlanPage of the same file and page loads an EQUAL list (pickle keeps every float, tuple
#: and shared reference) in about a tenth of the time, and gets its OWN copy, as a fresh parse
#: gave, so no stage can change what another reads. The file is keyed on the PDF's size and
#: modification time; one that does not read back is parsed again. Bounded: past
#: PLAN_DRAWINGS_CACHE_MB a page is simply not cached (and parsed each time, as before).
_DRAWINGS_CACHE_VERSION = 2
_cache_lock = threading.Lock()
_cache_bytes: dict = {}                    # cache_dir -> bytes written


def _drawings_cache_limit() -> int:
    try:
        return int(float(os.environ.get("PLAN_DRAWINGS_CACHE_MB", "3072")) * 1024 * 1024)
    except ValueError:
        return 3072 * 1024 * 1024


class PlanPage:
    """A page of a PDF, opened by path and 1-based page number.
    `cache_dir`, when given, is a directory this page may keep its parsed drawings in
    (see _DRAWINGS_CACHE_VERSION); a caller that owns a scratch directory passes it."""

    def __init__(self, path: str, page_number: int, cache_dir: Optional[str] = None):
        import pypdfium2 as pdfium
        self.path, self.page_number = str(path), int(page_number)
        self._cache_dir = str(cache_dir) if cache_dir else None
        with PDFIUM_LOCK:                # libpdfium is not thread-safe (lib/pdfium_lock.py)
            self._doc = pdfium.PdfDocument(self.path)
            self._pg = self._doc[self.page_number - 1]
            self.rotation = int(self._pg.get_rotation()) % 360
            l, b, r, t = self._pg.get_cropbox()
            import pypdfium2.raw as R
            self.too_dense = R.FPDFPage_CountObjects(self._pg) > TOO_DENSE_OBJECTS
        self._box = (l, b, r, t)
        uw, uh = r - l, t - b
        self.width, self.height = ((uh, uw) if self.rotation in (90, 270)
                                   else (uw, uh))
        self._drawings = None
        self._words = None
        self._word_boxes = None
        self._frame_shift = None
        self._frame_refusal = None

    # ── frames ────────────────────────────────────────────────────────────
    def _to_display(self, x: float, y: float) -> Tuple[float, float]:
        """PDF user space -> display space (rotation applied, y down)."""
        l, b, r, t = self._box
        u, v = x - l, t - y                       # unrotated, top-left origin
        W, H = r - l, t - b
        if self.rotation == 90:
            return H - v, u
        if self.rotation == 180:
            return W - u, H - v
        if self.rotation == 270:
            return v, W - u
        return u, v

    # ── drawings ──────────────────────────────────────────────────────────
    @property
    def drawings(self) -> List[dict]:
        if self.too_dense:
            return []
        if self._drawings is None:
            got = self._load_cached_drawings()
            if got is None:
                with PDFIUM_LOCK:
                    got = self._read_drawings()
                self._store_cached_drawings(got)
            self._drawings = got
        return self._drawings

    def _drawings_cache_file(self) -> Optional[Tuple[str, Tuple[int, int]]]:
        """(cache file, (size, mtime_ns) of the PDF), or None when this page keeps none."""
        if not self._cache_dir:
            return None
        try:
            st = os.stat(self.path)
        except OSError:
            return None
        name = f"{os.path.basename(self.path)}.p{self.page_number}.drawings.pkl"
        return os.path.join(self._cache_dir, name), (st.st_size, st.st_mtime_ns)

    def _load_cached_drawings(self) -> Optional[List[dict]]:
        where = self._drawings_cache_file()
        if where is None:
            return None
        path, key = where
        try:
            with open(path, "rb") as fh:
                got = pickle.load(fh)
        except (OSError, EOFError, pickle.UnpicklingError, AttributeError, ValueError):
            return None
        if (not isinstance(got, tuple) or len(got) != 3 or got[0] != _DRAWINGS_CACHE_VERSION
                or got[1] != key):
            return None
        return got[2]

    def _store_cached_drawings(self, drawings: List[dict]) -> None:
        where = self._drawings_cache_file()
        if where is None:
            return
        path, key = where
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            blob = pickle.dumps((_DRAWINGS_CACHE_VERSION, key, drawings), protocol=5)
            with _cache_lock:
                used = _cache_bytes.get(self._cache_dir, 0)
                if used + len(blob) > _drawings_cache_limit():
                    return
                _cache_bytes[self._cache_dir] = used + len(blob)
            with open(tmp, "wb") as fh:
                fh.write(blob)
            os.replace(tmp, path)
        except Exception as e:                      # a cache that cannot be written is no cache
            log.info("drawings of %s p%s not cached: %r", self.path, self.page_number, e)
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def _read_drawings(self) -> List[dict]:
        """Every painted path of the page. Hundreds of thousands of calls into pdfium a sheet, so the few numbers it writes
        its answers into are made once, and a layer's name is asked once per mark: every object drawn under one mark carries
        the same mark, which stays where it is while the page is open."""
        import pypdfium2.raw as R
        out: List[dict] = []
        L = _pdfium()
        fm, fill, stroke, pen = R.FS_MATRIX(), ctypes.c_int(), ctypes.c_int(), ctypes.c_float()
        fm_, fill_, stroke_, pen_ = (ctypes.byref(v) for v in (fm, fill, stroke, pen))
        rgba = [ctypes.c_uint() for _ in range(4)]
        rgba_ = [ctypes.byref(v) for v in rgba]
        point = (ctypes.c_float(), ctypes.c_float())
        layers: Dict[Optional[int], Optional[str]] = {}         # a mark -> the layer it names, None when it is no layer's

        def layer_of(obj) -> Optional[str]:
            for i in range(L.marks(obj)):
                k = L.mark_at(obj, i)
                if k not in layers:
                    m = ctypes.cast(k, R.FPDFPageObj_GetMark.restype)
                    layers[k] = ((_u16(R.FPDFPageObjMark_GetParamStringValue, m, b"Name") or "")
                                 if _u16(R.FPDFPageObjMark_GetName, m) == "OC" else None)
                if layers[k] is not None:
                    return layers[k]
            return None

        def matrix(obj):
            if not L.matrix(obj, fm_):
                return (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
            return (fm.a, fm.b, fm.c, fm.d, fm.e, fm.f)

        def colour(obj, stroked) -> Optional[Tuple[int, int, int]]:
            """(r, g, b) the path is drawn in - its stroke, or its fill when it is
            only filled. Its drawing pass: the M sheets carry no layers, and the
            architectural background under the mechanical work is drawn in
            another colour (plan_symbols.symbol_at_label, same_pass)."""
            return (rgba[0].value, rgba[1].value, rgba[2].value) if (L.pen if stroked else L.fill)(obj, *rgba_) else None

        def stroke_width(obj, stroked, m) -> Optional[float]:
            """The pen width in page points (the path's own width times the
            scale of its matrix), or None when the path is not stroked."""
            if not stroked or not L.width(obj, pen_):
                return None
            a, b, c, d = m[0], m[1], m[2], m[3]
            return round(float(pen.value) * math.sqrt(abs(a * d - b * c)), 3)

        def walk(obj, parent_m, parent_layer, depth):
            kind = L.kind(obj)
            own = layer_of(obj)
            layer = own if own is not None else parent_layer
            if kind == L.FORM:
                if depth >= 15:
                    return
                m = _mul(matrix(obj), parent_m)
                for i in range(L.form_count(obj)):
                    walk(L.form_at(obj, i), m, layer, depth + 1)
                return
            if kind != L.PATH:
                return
            fill.value = stroke.value = 0
            L.mode(obj, fill_, stroke_)
            filled, stroked = fill.value, stroke.value
            if not filled and not stroked:
                return                            # an unpainted path draws nothing
            m = _mul(matrix(obj), parent_m)
            d = self._path_items(obj, m, point)
            if d:
                d["layer"] = layer or ""
                d["filled"] = bool(filled)
                d["colour"] = colour(obj, stroked)
                if filled and stroked:                          # "colour" is then its pen: what it is filled with is said too
                    d["fill_colour"] = colour(obj, 0)
                d["width"] = stroke_width(obj, stroked, m)
                out.append(d)

        pg = ctypes.cast(self._pg.raw, ctypes.c_void_p).value
        for i in range(L.page_count(pg)):
            walk(L.page_at(pg, i), (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
                 None, 0)
        return out

    def _path_items(self, obj, m, point=None) -> Optional[dict]:
        """One path's lines and curves in display space (_to_display). `point`: the two numbers pdfium writes a point into."""
        a, b, c, d, e, f = m
        L = _pdfium()
        get_segment, get_point, type_of, is_close = L.segment, L.point, L.op, L.close
        x, y = point or (ctypes.c_float(), ctypes.c_float())
        x_, y_ = ctypes.byref(x), ctypes.byref(y)
        l, _b, _r, t = self._box
        W, H, turned = _r - l, t - _b, self.rotation

        def pt(i):
            seg = get_segment(obj, i)
            get_point(seg, x_, y_)
            rx, ry = x.value, y.value
            u, v = a * rx + c * ry + e - l, t - (b * rx + d * ry + f)       # _to_display, once per point of the sheet
            return seg, (rx, ry), ((H - v, u) if turned == 90 else (W - u, H - v) if turned == 180
                                   else (v, W - u) if turned == 270 else (u, v))

        n = L.segments(obj)
        items, pts = [], []
        start = cur = cur_raw = None
        last = None                               # previous op kind
        i = 0
        while i < n:
            seg, raw, p = pt(i)
            kind = type_of(seg)
            if kind == _MOVETO:
                start, cur, cur_raw = p, p, raw
                pts.append(p)
            elif kind == _LINETO:
                # MuPDF's rule, and the ink's: a lineto to the current point
                # draws nothing unless it follows a moveto (then it is a dot).
                if cur is not None and not (raw == cur_raw and last != _MOVETO):
                    items.append(("l", cur, p))
                cur, cur_raw = p, raw
                pts.append(p)
            elif kind == _BEZIERTO and i + 2 < n:
                p1 = p
                _s2, _r2, p2 = pt(i + 1)
                seg, raw3, p3 = pt(i + 2)
                if cur is not None:
                    items.append(("c", cur, p1, p2, p3))
                cur, cur_raw = p3, raw3
                pts += [p1, p2, p3]
                i += 2
            last = kind
            if (is_close(seg) and start is not None
                    and cur is not None and math.dist(cur, start) > 1e-3):
                items.append(("l", cur, start))
                cur = start
            i += 1
        if not items:
            return None
        xs = [q[0] for q in pts]
        ys = [q[1] for q in pts]
        return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys))}

    # ── words ─────────────────────────────────────────────────────────────
    @property
    def words(self) -> List[Tuple[str, float, float]]:
        """[(text, x, y)], each word's centre in display space.

        A CAD sheet prints dimension strings along the dimension line, so a
        rotated sheet carries text running in all four directions. pdfplumber
        reads non-upright text in ONE assumed direction (top-to-bottom by
        default), which reversed every bottom-to-top string on A-103.00
        (2'-7" -> "7-'2) and split short ones into letters. So each char's
        reading direction is taken from its own matrix, and each direction
        is read as its own group with that direction.

        IN THE ORDER THE SHEET WROTE IT (use_text_flow): a stacked two-line
        tag (SD over CM, 5.6pt apart, boxes overlapping by 1pt) is split into
        letters when chars are re-sorted by position; the content stream
        writes each line whole.
        """
        return [(t, x, y) for t, x, y, _d in self.directed_words]

    @property
    def directed_words(self) -> List[Tuple[str, float, float, str]]:
        """[(text, x, y, direction)] - `words`, keeping which way each one
        reads (ltr / rtl / ttb / btt). A door elevation dimensions its width
        horizontally and its height vertically; the direction is what tells
        the two apart (plan_derive.widest_door_in)."""
        if self._words is None:
            self._words = [(t, (x0 + x1) / 2, (top + bottom) / 2, d)
                           for t, x0, top, x1, bottom, d in self.directed_word_boxes]
        return self._words

    @property
    def directed_word_boxes(self) -> List[Tuple[str, float, float, float, float, str]]:
        """[(text, x0, top, x1, bottom, direction)] - the same words as
        `directed_words`, keeping each one's box. A dimension string sits ON
        its dimension line, and which edge of the box faces the line depends
        on the direction (lib.plan_scale)."""
        if self.too_dense:
            self._frame_refusal = TOO_DENSE
            return []
        if self._word_boxes is None:
            key = _words_key(self.path, self.page_number)
            got = _WORDS.get(key)
            if got is None:
                import pdfplumber
                with pdfplumber.open(self.path) as pdf:
                    from lib.plan_text import text_only
                    page = text_only(pdf.pages[self.page_number - 1])      # words need no drawn path
                    try:
                        got = _word_boxes_by_direction(page)
                    finally:
                        page.close()
                _WORDS.put(key, got)
            # the cache holds the RAW words; the frame shift is made here, per page, into a new list
            # (never into the cached list or its tuples), so a hit can neither return shifted words nor shift twice
            self._word_boxes = self._reconcile_frame(list(got))
        return self._word_boxes

    def letters(self) -> List[Tuple[str, float, float, float, float]]:
        """[(letter, x0, top, x1, bottom)] of every printed letter, by its own shape and in the ink's frame. A word's box does
        not say that one of its digits is small and raised (lib.plan_printed_widths.spelled_raised). A page that is closed is
        opened once more for it; one whose file is gone has no letters."""
        if self.too_dense:
            return []
        out = []
        with PDFIUM_LOCK:
            doc, pg = None, self._pg
            if pg.raw is None:
                import pypdfium2 as pdfium
                try:
                    doc = pdfium.PdfDocument(self.path)
                    pg = doc[self.page_number - 1]
                except (OSError, pdfium.PdfiumError):
                    return []
            tp = pg.get_textpage()
            try:
                for i in range(tp.count_chars()):
                    ch = tp.get_text_range(i, 1)
                    if ch and not ch.isspace():
                        l, b, r, t = tp.get_charbox(i)
                        (xa, ya), (xb, yb) = self._to_display(l, b), self._to_display(r, t)
                        out.append((ch, min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)))
            finally:
                tp.close()
                if doc is not None:
                    pg.close()
                    doc.close()
        return out

    # -- one frame for words and ink ---------------------------------------
    @property
    def frame_shift(self) -> Optional[Tuple[float, float]]:
        """(dx, dy) that `directed_word_boxes` were moved by to share the ink's
        frame, or None when none was needed or none was proven."""
        self.directed_word_boxes
        return self._frame_shift

    @property
    def frame_refusal(self) -> Optional[str]:
        """Why this page's words and ink are NOT in one frame (a plain reason),
        or None when they are (page box at (0, 0), or the shift was proven)."""
        self.directed_word_boxes
        return self._frame_refusal

    def _words_agree_with_pdfium(self, raw, dx, dy):
        """(tested, agreeing) left-to-right words: the characters pdfium reports
        inside the shifted word's box spell the word, whatever else stands among them."""
        with PDFIUM_LOCK:
            tp = self._pg.get_textpage()
            try:
                chars = []
                for i in range(tp.count_chars()):
                    ch = tp.get_text_range(i, 1)
                    if not ch or ch.isspace():
                        continue
                    l, b, r, t = tp.get_charbox(i)
                    cx, cy = self._to_display((l + r) / 2, (b + t) / 2)
                    chars.append((cx, cy, ch))
            finally:
                tp.close()
        grid = {}
        for c in chars:
            grid.setdefault((int(c[0] // 24), int(c[1] // 24)), []).append(c)
        tested = agree = 0
        for t, x0, y0, x1, y1, d in raw:
            if d != "ltr" or not t.strip():
                continue
            x0, x1, y0, y1 = x0 + dx - 1.5, x1 + dx + 1.5, y0 + dy - 1.5, y1 + dy + 1.5
            got = []
            for gx in range(int(x0 // 24), int(x1 // 24) + 1):
                for gy in range(int(y0 // 24), int(y1 // 24) + 1):
                    got += [c for c in grid.get((gx, gy), ()) if x0 <= c[0] <= x1 and y0 <= c[1] <= y1]
            tested += 1
            # (its letters, in their order: a neighbour's letter that reaches into the box does not move the word)
            there = iter([c[2] for c in sorted(got, key=lambda c: c[0])])
            if all(ch in there for ch in "".join(t.split())):
                agree += 1
        return tested, agree

    def _reconcile_frame(self, raw):
        """Words (pdfplumber) and ink (pdfium, display space) agree on a page
        whose box starts at (0, 0) and are a whole sheet apart on one that does
        not (Baily AR.pdf: box -1296,-864 .. 1296,864; words at x = -948 beside
        ink at x = 348). The shift (-left, +bottom) is applied ONLY when all of
        this holds, else the words stay as read and `frame_refusal` says why:
          1. the page is not rotated;
          2. the page has words;
          3. unshifted, fewer than half the words lie on the page;
          4. shifted, at least 98% of the words lie on the page;
          5. shifted, at least 90% of the left-to-right words (at least 10) are found, letter for letter,
             at the same place in pdfium's own text layer - the engine that reads the ink."""
        self._frame_shift = None
        self._frame_refusal = None
        l, b = self._box[0], self._box[1]
        if abs(l) < 1e-6 and abs(b) < 1e-6:
            return raw
        head = f"the page box starts at ({l:g}, {b:g}), not (0, 0): its words and its drawing are in different frames"
        if self.rotation != 0:
            self._frame_refusal = f"{head}, and the page is rotated {self.rotation} degrees, so no shift is proven"
            return raw
        if not raw:
            self._frame_refusal = f"{head}, and the page has no words to prove a shift on"
            return raw
        dx, dy = -l, b
        W, H, n = self.width, self.height, len(raw)

        def on_page(ox, oy):
            return sum(1 for w in raw if -2 <= w[1] + ox and w[3] + ox <= W + 2 and -2 <= w[2] + oy and w[4] + oy <= H + 2)
        if on_page(0.0, 0.0) >= 0.5 * n or on_page(dx, dy) < 0.98 * n:
            self._frame_refusal = f"{head}, and shifting the words by the page origin does not put them on the page"
            return raw
        tested, agree = self._words_agree_with_pdfium(raw, dx, dy)
        if tested < 10 or agree < 0.9 * tested:
            self._frame_refusal = (f"{head}; the shift puts the words on the page but the page's own text layer agrees "
                                   f"with only {agree} of {tested} words tested, so it is not proven")
            return raw
        self._frame_shift = (dx, dy)
        return [(t, x0 + dx, y0 + dy, x1 + dx, y1 + dy, d) for t, x0, y0, x1, y1, d in raw]

    # ── rendering ─────────────────────────────────────────────────────────
    def render(self, clip: Tuple[float, float, float, float], dpi: int):
        """The display-space rectangle `clip` as an RGB PIL image."""
        x0, y0, x1, y1 = clip
        s = dpi / 72.0
        crop = (max(x0, 0.0), max(self.height - y1, 0.0),
                max(self.width - x1, 0.0), max(y0, 0.0))
        with PDFIUM_LOCK:
            bm = self._pg.render(scale=s, crop=crop, draw_annots=False,
                                 may_draw_forms=False)
            try:
                return bm.to_pil().convert("RGB")
            finally:
                bm.close()

    def close(self):
        with PDFIUM_LOCK:
            try:
                self._pg.close()
            finally:
                self._doc.close()


class _WordsCache:
    """The words of pages already read, kept for the process's next reader.

    The text of a page is a pdfplumber parse of its whole content stream -
    31 s of a Baily plan sheet's 37 s load - and the glyph pass reads the
    same sheet again in every stage (the floors, the stacks, the structure,
    the model) through a new PlanPage each time. Keyed by the file's own
    identity (path, size, modification time) and page, so a file that is
    written again is read again; bounded by the number of words held, the
    least recently used page going first. A page's words are plain tuples
    and each PlanPage copies the list it is handed."""

    def __init__(self, max_words: int = 400_000):
        import threading
        from collections import OrderedDict
        self._max = max_words
        self._held = 0
        self._d = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key):
        if key is None:
            return None
        with self._lock:
            got = self._d.get(key)
            if got is not None:
                self._d.move_to_end(key)
            return got

    def put(self, key, boxes) -> None:
        if key is None or len(boxes) > self._max:
            return
        with self._lock:
            old = self._d.pop(key, None)
            if old is not None:
                self._held -= len(old)
            self._d[key] = list(boxes)
            self._held += len(boxes)
            while self._held > self._max and self._d:
                _k, dropped = self._d.popitem(last=False)
                self._held -= len(dropped)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()
            self._held = 0


_WORDS = _WordsCache()


def _words_key(path: str, page_number: int):
    """The cache key of one page of one file as it is on disk now, or None
    when the file cannot be statted (then nothing is cached)."""
    import os
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (os.path.abspath(path), int(page_number), st.st_size, st.st_mtime_ns)


#: reading direction -> (char_dir, line_dir) for pdfplumber
_DIRS = {"ltr": ("ltr", "ttb"), "rtl": ("rtl", "ttb"),
         "ttb": ("ttb", "rtl"), "btt": ("btt", "ltr")}


def _char_dir(c) -> str:
    """Display-space reading direction of one char, from its matrix.

    pdfminer's char matrix is in its rotated device space (y up), so the
    baseline (a, b) points (a, -b) on the page as displayed (y down)."""
    a, b = float(c["matrix"][0]), float(c["matrix"][1])
    dx, dy = a, -b
    if abs(dx) >= abs(dy):
        return "ltr" if dx >= 0 else "rtl"
    return "ttb" if dy > 0 else "btt"


def _words_by_direction(page) -> List[Tuple[str, float, float, str]]:
    return [(t, (x0 + x1) / 2, (top + bottom) / 2, d)
            for t, x0, top, x1, bottom, d in _word_boxes_by_direction(page)]


def _word_boxes_by_direction(page) -> List[Tuple[str, float, float, float, float, str]]:
    # a glyph the page's text layer cannot name reads "(cid:N)": read it from the embedded font's own tables
    # when they name it (exact, no guess); a glyph they do not name stays "(cid:N)" (lib.plan_glyph_text)
    try:
        from lib import plan_glyph_text
        plan_glyph_text.decode_chars_by_font(page)
    except Exception:
        pass
    groups = {}
    for c in page.chars:
        groups.setdefault(_char_dir(c), set()).add(id(c))
    out = []
    for d, ids in groups.items():
        char_dir, line_dir = _DIRS[d]
        sub = page.filter(lambda o, ids=ids: o.get("object_type") != "char"
                          or id(o) in ids)
        for w in sub.extract_words(char_dir=char_dir, line_dir=line_dir,
                                   char_dir_rotated=char_dir,
                                   line_dir_rotated=line_dir,
                                   use_text_flow=True):
            out.append((w["text"], w["x0"], w["top"], w["x1"], w["bottom"], d))
    return out


def open_page(path: str, page_number: int) -> PlanPage:
    return PlanPage(path, page_number)


def seg_length(s) -> float:
    return math.hypot(s[2] - s[0], s[3] - s[1])
