"""Count one equipment type per apartment, from a mechanical sheet, the
architectural sheet under it, and the schedule's closed set of tags.

    run_takeoff(arch_page, mech_page, closed_set, corroborations, unit_tags,
                widest_door_in)

The sheet says where its equipment is by printing a tag beside it, so the
takeoff is LABEL-ANCHORED: an OCR sweep (lib.plan_ocr) finds reads that snap
to the schedule's closed set, the geometry beside each label is the symbol,
the symbol is carried onto the architectural sheet by corner registration,
and plan_space says which apartment holds it.

FAIL-SAFE, in order of priority:
  - a point in a region holding other than one unit tag is REFUSED;
  - outdoors / unenclosed space is never an answer (host-wall probe, else
    refuse); an unnamed, doorless non-unit region is never an answer;
  - no per-unit total is emitted unless the sheet is complete and every
    contributing point came from a single-tag region.

No database access. The caller supplies the pages and the schedule's tags.
"""
from __future__ import annotations

import io
import logging
import os
import queue
from concurrent.futures import ThreadPoolExecutor
from collections import Counter, deque
from typing import Dict, Optional, Sequence

import numpy as np
from PIL import Image

from lib import plan_align as PA
from lib import plan_ocr
from lib import plan_parts as PARTS
from lib import plan_symbols as psym
from lib import plan_tally as ptal
from lib import plan_twin_tags
from lib.plan_sheet import (PT_PER_INCH, _pts, load_sheet, plan_unit_tags,
                            register_offset, symbol_objects)
from lib.plan_space import build_space

log = logging.getLogger(__name__)

PPI = PT_PER_INCH
PROBE_MAX_IN = 24.0         # a wall-mounted unit sits IN the wall; further than
                            # any wall on the legend is thick
SWEEP_DPI = 400
SWEEP_STEP_PT = 140
LABEL_SEARCH_IN = 90.0      # how far a tag may sit from its symbol
SYMBOL_SPAN_IN = 60.0       # how far a symbol's own geometry may spread
LABEL_MERGE_IN = 24.0       # two reads this close are one printed label

def tag_only(text, tags, corr, exact_only=False):
    """Does this OCR line hold just a tag (plus its rating)?

    THE SAME TAG TEST AS labels_in (operator ruling 2026-09-21): a letter
    token is part of a tag only if its tag-shaped token snaps EXACTLY, or as a
    near miss corroborated by the line's own (rating) - or, with no rating
    column, as labels_in accepts it. Any other letter token of 2+ letters makes
    the line prose. The prefix-match version dropped 1B's kitchen fan read as
    `EE-2(100)` on M-100.00 while labels_in would have accepted it.
    """
    import re as _re
    t = psym.normalise(text)
    toks = _re.findall(r"[A-Z]{2,}", t)
    if not toks:
        return True
    ok = set()
    for m in psym._TAGLIKE.finditer(t):
        tag, d = psym.snap(m.group(0), tags)
        if not tag:
            continue
        if d == 0 or (not exact_only and (not corr or psym._printed_rating([text], corr) == tag)):
            ok.add(m.group(1))
    # labels_in's THIRD branch: a line that snaps to nothing but prints its
    # own (rating) naming one tag is that tag - `EF=2(100)`, `EF+1(50)` on
    # M-103.00, where `=`/`+` stand for the hyphen. Its letters count as the
    # tag's prefix if within one edit of it.
    if corr and not exact_only:
        rt = psym._printed_rating([text], corr)
        if rt:
            head = rt.upper().replace("-", "").rstrip("0123456789")
            ok |= {tok for tok in toks if psym._edit(tok, head) <= 1}
    return all(tok in ok for tok in toks)

#: how many sweep tiles are read at once, each on its own one-thread engine
SWEEP_OCR_WORKERS = 4
SWEEP_OCR_WORKERS_MAX = 16


def sweep_workers() -> int:
    """How many tiles the sweep reads at once: env SWEEP_OCR_WORKERS, else SWEEP_OCR_WORKERS.
    Clamped to 1..SWEEP_OCR_WORKERS_MAX; a value that is not a whole number is the default,
    with a warning. Read at each sweep, so a changed variable needs a restart and no more."""
    raw = os.environ.get("SWEEP_OCR_WORKERS")
    if raw is None or not raw.strip():
        return SWEEP_OCR_WORKERS
    try:
        n = int(raw.strip())
    except ValueError:
        log.warning("SWEEP_OCR_WORKERS=%r is not a whole number; using %d", raw, SWEEP_OCR_WORKERS)
        return SWEEP_OCR_WORKERS
    return max(1, min(SWEEP_OCR_WORKERS_MAX, n))
_engines: "queue.LifoQueue" = queue.LifoQueue()
_engines_failed: list = []


def _read_engine(png: bytes):
    """The engine's raw result for one tile (None when it cannot read) -
    [(cx_px, cy_px, text, (x0, y0, x1, y1)_px)] is derived from it by _read -
    plan_ocr._boxes, keeping
    each read's box. The tags on these sheets are drawn as outlines, so the
    box is the only thing that says which geometry is the label's own (see
    plan_symbols.symbol_at_label). Same model, same bytes, same reads.

    ON AN ENGINE OF THIS MODULE'S OWN, ONE onnxruntime THREAD (intra and inter
    op), a session per concurrent read - as lib.plan_stacks.ocr_boxes does, and
    for the same reason. The shared engine runs one thread per core and the
    threads spin and wait for each other on every layer; on the loaded
    production host (load 60+, 48 cores seen, a 32-core quota) that wait is
    what a tile took: Baily's 1326 sweep tiles took 0.67 s each there against
    0.26 s on an idle machine, and sheet_scope 886 s -> 1194 s with the host.
    The sweep reads SWEEP_OCR_WORKERS tiles at a time."""
    if not png or _engines_failed:
        return None
    try:
        eng = _engines.get_nowait()
    except queue.Empty:
        try:
            from rapidocr_onnxruntime import RapidOCR
            eng = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
        except Exception as e:                       # pragma: no cover - environment
            _engines_failed.append(f"{type(e).__name__}: {e}")
            log.warning("sweep OCR unavailable: %s", _engines_failed[0])
            return None
    try:
        img = Image.open(io.BytesIO(png)).convert("RGB")
        res, _elapsed = eng(np.asarray(img))
    except Exception as e:
        log.warning("OCR read failed: %r", e)
        return None
    finally:
        _engines.put(eng)
    return res if res else []          # no text found is a read; None (above) is "could not read"


def _read(png: bytes):
    """_read_engine, through the persistent read cache (lib.plan_ocr_cache): the same
    bytes read by the same engine give the same answer, so a tile of an unchanged drawing
    is read once. The boxes below are derived from the raw read the same way either way."""
    from lib import plan_ocr_cache
    res = plan_ocr_cache.read_through(png, _read_engine, params="t1")
    out = []
    for item in (res or []):
        try:
            box, text = item[0], item[1]
            xs = [float(p[0]) for p in box]
            ys = [float(p[1]) for p in box]
            if text and text.strip():
                out.append((sum(xs) / len(xs), sum(ys) / len(ys), text.strip(),
                            (min(xs), min(ys), max(xs), max(ys))))
        except Exception:
            continue
    return out


#: A rotated page's sweep must land on the words its own text layer prints.
#: Measured 2026-10-26 on P-206.00 (/Rotate 270): of the text-layer words
#: (5+ letters, upright, inside the swept crop) some read carries, 12 sit
#: inside the box of a read carrying them (every PARAPET, both RECREATIONs, a
#: PASSIVE, STORM) and 2 were read only elsewhere (the other PASSIVE and
#: SANITARY, read as fragments). The same reads put in the unrotated frame:
#: 0 at their place, 14 elsewhere.
FRAME_PAD_PT = 12.0
FRAME_MIN_WORDS = 3


class SheetNotCounted(ValueError):
    """One sheet whose labels cannot be placed for certain: that sheet is not counted, and `plain` says why in a reader's words."""

    def __init__(self, message: str, plain: str):
        super().__init__(message)
        self.plain = plain


def frame_check(page, reads, crop=None):
    """(ok, why): do the sweep's reads sit where the page's own text layer
    prints the same words? On a rotated page this is the evidence that the
    reads are in the display frame the rest of the reader uses.

    For every upright text-layer word of 5+ letters inside `crop` (x0, y0,
    x1, y1 - the swept area; the whole page when None) that some read
    carries: AT ITS PLACE when a read carrying it has a box
    (padded FRAME_PAD_PT) holding the word's centre. The frame holds when at
    least FRAME_MIN_WORDS are at their place and they are at least twice the
    words seen only elsewhere."""
    try:
        words = [(str(w[0]).upper(), float(w[1]), float(w[2]))
                 for w in page.directed_words if len(w) > 3 and w[3] == "ltr"]
    except Exception as e:                       # no text layer to check against
        return False, f"no text layer to check the frame against ({type(e).__name__})"
    x0, y0, x1, y1 = crop if crop is not None else (0, 0, page.width, page.height)
    words = [w for w in words if len(w[0]) >= 5 and w[0].isalpha()
             and x0 <= w[1] <= x1 and y0 <= w[2] <= y1]
    at, elsewhere = 0, 0
    pad = FRAME_PAD_PT
    for wt, wx, wy in words:
        carrying = [r for r in reads if wt in str(r[0]).upper().replace(" ", "")]
        if not carrying:
            continue
        if any(r[3][0] - pad <= wx <= r[3][2] + pad and r[3][1] - pad <= wy <= r[3][3] + pad
               for r in carrying):
            at += 1
        else:
            elsewhere += 1
    why = (f"{at} text-layer word(s) read at their place, {elsewhere} read only "
           f"elsewhere")
    return (at >= FRAME_MIN_WORDS and at >= 2 * elsewhere), why


def ink_only(img, ink_below: int):
    """The render with every pixel lighter than `ink_below` (0-255) made white.

    A LABEL CROSSED BY A LIGHTER PEN (the SLOPE DN fix, ruling 2026-10-26).
    On P-206.00 both RD-1 labels are crossed by the SLOPE DN arrows and their
    text, drawn in a grey pen (~160) over black labels (0); the drain symbols
    are a dark grey (~64-80). OCR read the crossed labels as `RD-` or not at
    all. With the grey pen removed it reads the label the sheet printed. The
    OCR engine is untouched (lib.plan_ocr): this is what it is handed."""
    from PIL import Image as _Image
    g = img.convert("L")
    lut = [0 if v < ink_below else 255 for v in range(256)]
    return _Image.merge("RGB", [g.point(lut)] * 3)


def sweep(page, segs, ink_below: Optional[int] = None, region=None, *,
          past_title_block: bool = False):
    """[(text, x, y, box)] over the drawing, in display points.

    THE CROP IS THE SHEET'S OWN: everything but the title block's strip,
    where the sheet shows one (lib.plan_sheet_edge). It was a
    fixed 0.20-0.76 x 0.15-0.65 of the page - the same class as the 0.74
    viewport cut that once hid four PTAC units.

    ROTATION-AWARE (ruling 2026-10-26). Tiles are rendered in DISPLAY space
    (PlanPage.render takes a display-space clip; width and height are the
    rotated page's), so a read is placed where a person sees it. A rotated
    page used to be refused here. It is now read - and its frame is then
    checked against the page's own text layer (frame_check): reads that do
    not land on the words they share with it refuse the sheet, as before.
    Only the plain sweep of a whole sheet is checked - a caller that wants an
    ink-filtered or partial sweep of a rotated page checks the frame with a
    plain one first (plan_glyph_pass, plan-only families).

    `ink_below` keeps only pixels darker than it (ink_only); `region`
    (x0, y0, x1, y1), display space, sweeps part of the sheet.
    """
    W, H = page.width, page.height
    from lib.plan_sheet_edge import of_page
    where = of_page(page, segs)
    own = where.box
    rx0, ry0, rx1, ry1 = region if region is not None else own
    if past_title_block:
        rx1, ry1 = min(rx1, W), min(ry1, H)
    else:
        rx0, ry0, rx1, ry1 = max(rx0, own[0]), max(ry0, own[1]), min(rx1, own[2]), min(ry1, own[3])
    log.info(f"SWEEP CROP  x {rx0:.0f}..{rx1:.0f} of {W:.0f}   y {ry0:.0f}..{ry1:.0f}"
             f"   rotation {page.rotation}")
    workers = sweep_workers()
    out = []
    pending = deque()                   # (x0, y0, sx, sy, future), in the order the tiles are walked

    def collect(item):
        x0, y0, sx, sy, fut = item
        for cx, cy, text, (bx0, by0, bx1, by1) in fut.result():
            out.append((text, x0 + cx * sx, y0 + cy * sy,
                        (x0 + bx0 * sx, y0 + by0 * sy,
                         x0 + bx1 * sx, y0 + by1 * sy)))

    # the tiles are read `workers` at a time, and never more than twice that many
    # are rendered ahead of the read (a sheet is 200+ tiles of ~100 KB); the reads are
    # taken off the front, so they come back in tile order, as a tile-by-tile read gives
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for x0 in range(int(rx0), int(rx1), SWEEP_STEP_PT):
            for y0 in range(int(ry0), int(ry1), SWEEP_STEP_PT):
                x1, y1 = (min(x0 + SWEEP_STEP_PT + 20, rx1),
                          min(y0 + SWEEP_STEP_PT + 20, ry1))
                img = page.render((x0, y0, x1, y1), SWEEP_DPI)
                # A TILE OF BLANK PAPER READS NOTHING: one flat white, every pixel 255, has no
                # glyph for the engine to find, so it is not encoded and not read (the same
                # reads, without the 0.25 s a tile). Only pure white: a flat grey or black
                # tile is still handed to the engine, as before.
                if all(lo == hi == 255 for lo, hi in img.getextrema()):
                    continue
                if ink_below is not None:
                    img = ink_only(img, ink_below)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                pending.append((x0, y0, (x1 - x0) / max(img.width, 1),
                                (y1 - y0) / max(img.height, 1),
                                pool.submit(_read, buf.getvalue())))
                while len(pending) >= 2 * workers:
                    collect(pending.popleft())
        while pending:
            collect(pending.popleft())
    # THE FRAME IS CHECKED ON THE PLAIN SWEEP: an ink-filtered one drops the
    # lighter pens the text layer's words are often drawn in, and its tiles
    # are the same tiles, placed by the same arithmetic.
    if page.rotation and region is None and ink_below is None:
        ok, why = frame_check(page, out, own)
        if not ok and where.side:
            # AN OUTLINED DRAWING HAS NO WORDS OF ITS OWN TO CHECK AGAINST: the
            # title block's do, on the same page, placed by the same tiles. Its
            # reads are the check's only and are never counted as the drawing's.
            strip = {"right": (own[2], 0, W, H), "left": (0, 0, own[0], H), "bottom": (0, own[3], W, H), "top": (0, 0, W, own[1])}[where.side]
            beside = sweep(page, segs, region=strip, past_title_block=True)
            ok, why = frame_check(page, out + beside, (0, 0, page.width, H))
        if not ok and why.endswith(", 0 read only elsewhere"):
            # nothing is out of place: the sheet prints too few words of its own to tell by (its lettering is drawn as lines)
            raise SheetNotCounted(f"sweep: page rotation {page.rotation} - too few of the sheet's own words to check the reads against ({why})",
                                  "the sheet is turned and prints too few words that a program can read to be sure where its labels stand")
        if not ok:
            raise SheetNotCounted(f"sweep: page rotation {page.rotation} - the reads do not "
                                  f"land on the page's own words ({why})",
                                  "the sheet is turned and the labels read on its picture do not land where its own words stand")
    return out


def located_labels(reads, tags, corroborations=None, exact_only=False):
    """[(tag, x, y)]: the labels a mechanical sheet's sweep locates for one
    closed set. run_takeoff writes ONE RECORD PER LABEL, placed or not, so
    this is the sheet's symbol count before any architectural sheet is read
    - what each drawing track's rows are checked against (plan_glyph_pass,
    the two-track invariant)."""
    corr = dict(corroborations or {})
    kept = [r[:3] for r in reads if tag_only(r[0], tags, corr, exact_only)]
    return psym.labels_in(kept, tags, merge_pt=_pts(LABEL_MERGE_IN),
                          corroborations=corr, exact_only=exact_only)


def label_boxes(reads, lx, ly):
    """The boxes of the reads that ARE the label at (lx, ly): kept reads
    within LABEL_MERGE_IN of it - the same reads labels_in merged."""
    m = _pts(LABEL_MERGE_IN)
    return [r[3] for r in reads
            if abs(r[1] - lx) <= m and abs(r[2] - ly) <= m]

class Units:
    """Point-in-polygon against the confirmed apartment fills (polys2).

    A POINT IN A WALL BELONGS TO NO APARTMENT - it is a barrier cell. That
    is where a wall-mounted unit's centroid sits, so such a point is probed
    outward along the four axes (the walls here are axis-aligned). Exactly
    one unit reached -> that unit. Two units (a point inside a demising
    wall) or none -> refused. Never the nearer one.
    """

    def __init__(self, regions, lo, cell_pt, refused=(), status=None,
                 tag_pos=None):
        """`regions`: single-tag units only. `refused`: [(mask, tags_held)]
        for regions holding other than one tag - every point in them is
        refused, never assigned (A-101.00 merged-region fail-safe)."""
        self.lo, self.c = lo, cell_pt
        self.lab = None
        shape = next((r.shape for r in regions.values() if r is not None),
                     next((m.shape for m, _h in refused), None))
        if shape is None:
            # A FLOOR WITH NO UNITS (A-105.01, the roof: a derived answer, not
            # a refusal). Nothing is labelled a unit; the grid still says
            # which named space a point is in.
            grid = (status or {}).get("closed_lab")
            if grid is None:
                grid = (status or {}).get("grid")
            shape = grid.shape if grid is not None else (0, 0)
        self.lab = np.full(shape, "", dtype=object)
        for m, h in refused:
            self.lab[m] = "!" + ",".join(h)
        for t, r in regions.items():
            if r is not None:
                self.lab[r] = t
        self.st = status or {}
        pts = list((tag_pos or {}).values())
        self.centre = (float(np.mean([p[0] for p in pts])),
                       float(np.mean([p[1] for p in pts]))) if pts else None

    def cell(self, x, y):
        return (int((y - self.lo[1]) / self.c), int((x - self.lo[0]) / self.c))

    def at(self, x, y):
        r, c = self.cell(x, y)
        h, w = self.lab.shape
        return self.lab[r, c] if 0 <= r < h and 0 <= c < w else ""

    def _space(self, r, c):
        """(unit key or None, how) for the free cell (r, c)."""
        u = self.lab[r, c]
        if u.startswith("!"):
            return None, f"refused: region holds tags [{u[1:]}]"
        if u:
            return u, None
        pub = self.st.get("public")
        if pub is not None and pub[r, c]:
            return "non-unit:PUBLIC", None
        cl = self.st.get("closed_lab")
        L = int(cl[r, c]) if cl is not None else 0
        name = self.st.get("names", {}).get(L) if cl is not None else None
        # SAFEGUARD (operator ruling 2026-09-22): a non-unit answer needs a
        # printed name or a doorway. An unnamed, doorless region is a gap in
        # the drawing, not a place an item serves -> refuse.
        if not name and L not in self.st.get("door_rooms", set()):
            return None, "refused: unnamed, doorless non-unit region"
        return f"non-unit:{name or 'unnamed'}", None

    def _outdoors(self, r, c):
        cl = self.st.get("closed_lab")
        return (cl is not None and not self.st["grid"][r, c]
                and not self.lab[r, c]
                and int(cl[r, c]) in self.st.get("outdoors", set()))

    def unit_of_normal(self, x, y):
        """HOST-WALL PROBE (operator ruling 2026-09-21).

        In a unit -> that unit. In free non-unit space -> that space, named.
        In a wall -> probe ONLY along the host wall's normal (the axis the
        barrier is thinnest along), toward the interior (the side facing the
        centroid of the unit tags). THE FIRST REGION REACHED WINS, unit or
        not. The old 4-axis probe skipped the bike room a PTAC faces and
        assigned it to 1A, 19in away across a partition.
        """
        g = self.st["grid"]
        r0, c0 = self.cell(x, y)
        h, w = g.shape
        if not (0 <= r0 < h and 0 <= c0 < w):
            return None, "off the grid"
        lim = int(PROBE_MAX_IN * PPI / self.c) + 1
        start_outdoors = False
        if not g[r0, c0]:
            if not self._outdoors(r0, c0):
                u, why = self._space(r0, c0)
                return u, why or ("inside" if not u.startswith("non-unit:") else "inside non-unit space")
            # OUTDOORS IS NEVER AN ANSWER (operator ruling 2026-09-21): a
            # point there - e.g. in a window opening whose glazing is one
            # unpartnered line - goes to the host-wall probe. The host wall
            # is the one owning the nearest barrier cell.
            start_outdoors = True
            best = None
            for k in range(1, lim + 1):
                for rr, cc in ((r0 + k, c0), (r0 - k, c0), (r0, c0 + k), (r0, c0 - k)):
                    if 0 <= rr < h and 0 <= cc < w and g[rr, cc]:
                        best = (rr, cc); break
                if best:
                    break
            if best is None:
                return None, "refused: outdoors, no wall within reach"
            r0w, c0w = best
        else:
            r0w, c0w = r0, c0
        def run(dr, dc):
            n = 0
            for s_ in (1, -1):
                k = 1
                while k <= 4 * lim:
                    rr, cc = r0w + s_ * dr * k, c0w + s_ * dc * k
                    if not (0 <= rr < h and 0 <= cc < w) or not g[rr, cc]:
                        break
                    k += 1
                n += k - 1
            return n
        along_x, along_y = run(0, 1), run(1, 0)
        # the wall runs along its longer extent; the normal is the other axis
        if along_x >= along_y:
            dr, dc, axis = 1, 0, "y"
        else:
            dr, dc, axis = 0, 1, "x"
        if self.centre is None:
            return None, "no unit tags to orient the probe"
        if axis == "y":
            sgn = 1 if self.centre[1] > y else -1
            dname = "S" if sgn > 0 else "N"
        else:
            sgn = 1 if self.centre[0] > x else -1
            dname = "E" if sgn > 0 else "W"
        for k in range(1, lim + 1):
            rr, cc = r0 + sgn * dr * k, c0 + sgn * dc * k
            if not (0 <= rr < h and 0 <= cc < w):
                break
            if not g[rr, cc]:
                if self._outdoors(rr, cc):
                    if start_outdoors:
                        continue          # still crossing the opening
                    return None, "refused: the wall normal ends outdoors"
                u, why = self._space(rr, cc)
                if why:
                    return None, why
                return u, f"wall-normal {dname} {k * self.c / PPI:.0f}in"
        return None, (f"refused: no region within {PROBE_MAX_IN:.0f}in along "
                      "the wall normal" + (" (started outdoors)" if start_outdoors else ""))


#: where a located symbol landed - kept apart from `glyph_status`, which is
#: plan_tally's vocabulary (resolved / unread / contested / unsupported_unit)
#: and says whether the GLYPH named itself, not where it is
PLACED, PLACED_NON_UNIT, REFUSED = "placed", "placed-non-unit", "refused"


def _union(boxes):
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def run_takeoff(arch_page, mech_page, closed_set: Sequence[str],
                corroborations: Optional[Dict[str, str]],
                unit_tags: Sequence[str], widest_door_in: Optional[float],
                force_geometry: bool = False, reads=None, space=None,
                unplaced_reason: Optional[str] = None,
                ink_below: Optional[int] = None,
                exact_only: bool = False, shared: Optional[dict] = None) -> dict:
    """The takeoff for one equipment type on one floor.

    `ink_below` (0-255): geometry drawn in a pen lighter than this is never
    the symbol - the SLOPE DN arrows and the architectural background on
    P-206.00 are grey (169) beside dark-grey drains (77). None, the default,
    keeps every object, as every mechanical sheet is read.

    `shared`, a dict a caller keeps for one mechanical sheet, holds what
    does not depend on the equipment family: the sheet (plan_sheet.load_sheet,
    "mech") and its symbol objects ("objects"). The first family reads them
    into it, the others find them there (plan_glyph_pass.sheet_scope). For a
    sheet laid over its plan it also holds the plan ("arch") and the
    "registration" of the two; a dict serves one pair of pages only.

    `reads` is the mechanical sheet's sweep, when the caller already has it:
    the sweep is most of the cost, and every equipment family on one sheet
    reads the same pixels. `space` likewise: the architectural sheet's
    membership map (plan_space.build_space) does not depend on the family.

    Each record: tag, unit, glyph_status (plan_tally's vocabulary), placement
    (placed / placed-non-unit / refused, None when no symbol was found), how,
    reason, label_at, label_box, label_text, symbol_at, symbol_bbox,
    at_arch."""
    ok, why = plan_ocr.probe()
    if not ok:
        return {"refused": f"no OCR engine ({why})"}
    tags, corr = list(closed_set), dict(corroborations or {})
    if not tags:
        return {"refused": "the schedule has no identifier column, so there "
                           "is no closed set to snap to"}
    # SHEET SCOPE (2026-10-07): with no architectural page - M-106.00 has
    # none, and A-104.00 names no units - the symbols are still located and
    # named on the mechanical sheet; only placement is refused, and
    # `unplaced_reason` says why. A located count needs no apartment map.
    shared = {} if shared is None else shared
    if "mech" not in shared:
        shared["mech"] = load_sheet(mech_page)
    mech = shared["mech"]
    if arch_page is None:
        arch = None
        reg_ = {"dx": 0.0, "dy": 0.0, "usable": False, "sheet_scope": True}
    else:
        if "arch" not in shared:
            shared["arch"] = PA.describe(load_sheet(arch_page), arch_page)
        arch = shared["arch"]
        # ONE OFFSET RULE FOR EVERY PAIR (ruling 63, 2026-10-28; moved here by
        # ruling 107): the offset is the exact census' single best peak with
        # >= MIN_ANCHORS anchors, the margin recorded on the row, no ratio
        # threshold. register() refused an offset holding under HALF the best
        # peak and judged spread against the wall layer - a different rule
        # from the one S->A and P->A pairs use.
        # - and its answer is checked against the drawings' own evidence
        # (plan_align.checked_shift). A position no second reading proves is
        # used for no apartment: the items are still found, named and counted,
        # and each says why it is in no apartment
        if "registration" not in shared:
            if "bubbles" not in mech:
                PA.describe(mech, mech_page)
            shared["registration"] = PA.proven_shift(arch, mech, census=register_offset, traces=True)
        reg_ = shared["registration"]
        if reg_.get("dx") is None or reg_.get("dy") is None:
            # the sheets could not be laid on each other at all (a scan, a page too dense to read): not proven, not used
            reg_ = dict(reg_, usable=False)
    laid = reg_.get("dx") is not None and reg_.get("dy") is not None
    dx, dy = (reg_["dx"], reg_["dy"]) if laid else (0.0, 0.0)
    unit_labels = plan_unit_tags(arch["corners"], arch["words"], unit_tags) \
        if reg_["usable"] else {}
    units, given = None, space
    space = {"incomplete": {}, "refused": [], "ratio": {},
             "method": None, "fallback_reason": None}
    if reg_["usable"]:
        space = given or build_space(arch_page, unit_tags, widest_door_in, arch,
                                     force_geometry)
        units = Units(space["units"], space["lo"], space["cell_pt"],
                      space["refused"], space, space["tags"])

    if reads is None:
        reads = sweep(mech_page, mech["segs"])
    kept_boxed = [r for r in reads if tag_only(r[0], tags, corr, exact_only)]
    if "objects" not in shared:
        shared["objects"] = psym.prepared(symbol_objects(mech_page))
    objects = shared["objects"]
    if ink_below is not None:
        objects = psym.prepared([o for o in objects if not o.get("colour")
                                 or sum(o["colour"][:3]) / 3.0 < ink_below])
    labels = located_labels(reads, tags, corr, exact_only)

    def symbol(at, boxes):                  # a second tag close to one of its type: a unit of its own, or not (lib.plan_twin_tags)
        got: dict = {}
        return got.get("bbox") if psym.symbol_at_label(at, objects, _pts(LABEL_SEARCH_IN), _pts(SYMBOL_SPAN_IN), label_boxes=boxes,
                                                       same_pass=True, report=got)[0] is not None else None
    twins = plan_twin_tags.extra(labels, kept_boxed, symbol, _pts(LABEL_MERGE_IN))
    labels = labels + twins
    recs = []
    for tag, lx, ly in sorted(labels, key=lambda l: (l[2], l[1])):
        # ONE CONNECTED OBJECT IN ONE DRAWING PASS, NEVER THE LABEL'S OWN
        # GLYPHS (plan_symbols, #657). The same_pass growth is ruled.
        boxes = label_boxes(kept_boxed, lx, ly)
        # THE LABEL AS PRINTED: the reads that make it, left to right. This is
        # the record's quote; `tag` is what it snapped to in the closed set.
        m_ = _pts(LABEL_MERGE_IN)
        own = plan_twin_tags.nearest((lx, ly), twins, labels, tag)
        printed = " ".join(r[0] for r in sorted(
            (r for r in kept_boxed if abs(r[1] - lx) <= m_ and abs(r[2] - ly) <= m_ and own(r)),
            key=lambda r: r[1]))
        mine = [r[3] for r in kept_boxed if abs(r[1] - lx) <= m_ and abs(r[2] - ly) <= m_ and own(r)] if twins else boxes
        rep = {}
        pos, n = psym.symbol_at_label(
            (lx, ly), objects, _pts(LABEL_SEARCH_IN), _pts(SYMBOL_SPAN_IN),
            label_boxes=boxes, same_pass=True, report=rep)
        if pos is None:
            recs.append({"tag": None, "unit": None, "glyph_status": ptal.UNREAD,
                         "placement": None, "how": f"no geometry ({n} pts)",
                         "reason": f"no symbol beside the label ({n} pts)",
                         "label_at": (lx, ly), "label_box": _union(mine),
                         "label_text": printed,
                         "symbol_at": None, "symbol_bbox": None,
                         "at_arch": None})
            continue
        back = (pos[0] - dx, pos[1] - dy)
        apart = PARTS.elsewhere_why(reg_, *back, str(mech.get("name") or "the sheet")) if units else None
        unit, how = (None, apart) if apart else units.unit_of_normal(*back) if units else (
            None, unplaced_reason or "refused: registration not usable"
            + (f" ({reg_['refused']})" if reg_.get("refused") else ""))
        recs.append({"tag": tag, "unit": unit, "glyph_status": ptal.RESOLVED,
                     "placement": (REFUSED if not unit else
                                   PLACED_NON_UNIT if unit.startswith("non-unit:")
                                   else PLACED),
                     "how": how,
                     "reason": None if unit else how,
                     "label_at": (lx, ly), "label_box": _union(mine),
                     "label_text": printed,
                     "symbol_at": tuple(pos),
                     "symbol_bbox": tuple(rep["bbox"]) if rep.get("bbox") else None,
                     "at_arch": back if arch is not None and laid else None})

    t = ptal.tally([{"tag": r["tag"], "unit": r["unit"],
                     "status": r["glyph_status"]} for r in recs],
                   sorted(unit_labels) if unit_labels else None)
    why_ = []
    if space["incomplete"]:
        why_.append("sheet incomplete: " + "; ".join(
            f"{k} {v}" for k, v in sorted(space["incomplete"].items())))
    ref = [r for r in recs if r.get("placement") == REFUSED
           and (r.get("reason") or "").startswith("refused: ")]
    if ref:
        why_.append(f"{len(ref)} item(s) refused")
    pu = None if why_ else ptal.per_unit(t)
    unavailable = "; ".join(why_) if why_ else (
        None if pu is not None else "tally withheld the split (unplaced items)")
    return {"records": recs, "total": t.total, "by_tag": t.by_tag,
            "per_unit": pu, "unavailable": unavailable,
            "incomplete": dict(space["incomplete"]),
            "ratio": dict(space["ratio"]), "statement": ptal.statement(t, "unit"),
            "method": space.get("method"),
            "fallback_reason": space.get("fallback_reason"),
            "registration": reg_,
            # units whose region was refused (it held other than one tag) or
            # incomplete: nothing in them can be answered, which the emitted
            # rows must say rather than leave as silence
            "refused_tags": sorted(({t_ for r_ in space.get("refused") or []
                                     for t_ in (r_[1] if isinstance(r_, (list, tuple))
                                                and len(r_) > 1 else [])}
                                    | set(space.get("incomplete") or {}))
                                   - {"UNKNOWN"}),
            "twins": len(twins),
            "labels_by_tag": dict(Counter(t_ for t_, _x, _y in labels))}
