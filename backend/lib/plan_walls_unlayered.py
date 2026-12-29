"""Wall faces on a drawing set that carries NO layers (Baily 3846, Legion 109).

lib.plan_walls reads walls from the CAD wall layer. A PDF printed without
layers has none, so every wall record is refused ("no wall layer on this
sheet"). This module is the other source: the same two-face model, read from
what the sheet DRAWS.

  A WALL IS TWO BLACK FACE LINES WITH A FILL BETWEEN THEM. On these sets the
  fill is a pale tan (a solid fill on Baily, an image on Legion: so it is read
  from the RENDERED sheet, never from a path's fill) or, for concrete, a grey
  stipple of tiny marks. A pair of black lines a legend thickness apart with
  NO fill between them is a text underline, a counter, a dimension - not a
  wall, and is dropped.

  ONLY A LEGEND THICKNESS. A band is kept when its drawn thickness is within
  THICK_SNAP_IN of a thickness the sheet's legend (or the set's wall-type
  table) prints. Everything else is listed as refused, with its length.

  THE TAG IS A DIAMOND. The words inside four diagonal strokes on any layer
  (there are none) that spell a wall type - W-1, P1A, S-1 - and the leader
  the diamond draws, if it draws one.

  PROOF BY ROOMS. A floor's walls are accepted only where the rooms they
  enclose match the areas the sheet prints (plan_walls_oracle). A wall no
  matched room closes against is refused, never counted.

Pure of the database and of R2. Nothing here writes.
"""
from __future__ import annotations

import copy
import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_walls_dims as pwd

#: A drawn wall thickness is a legend thickness when within this many inches
#: (Baily draws the 4" partition 4.0", the 6" 6.0", the 12" 12.0": measured
#: spread under a quarter inch).
THICK_SNAP_IN = 0.75
#: with no legend on the sheet, the thicknesses a wall may be (inches, half-inch steps)
DRAWN_RANGE_IN = (3.0, 14.0)
#: Pixels per point of the rendered evidence raster.
PPP = 2.0
#: A face line must have fill on one side along at least this share of it.
FACE_FILL_SHARE = 0.5
#: A band is a wall when at least this share of its interior is fill.
BAND_FILL_SHARE = 0.6
#: How far either side of a face line fill is looked for (points).
FILL_REACH_PT = 1.4
#: Shortest face (inches of real wall) read at all.
MIN_FACE_IN = 2.0
#: A line is "black" when no channel is above this.
DARK = 70

WALL_TAG = re.compile(r"^(?:[WPSC]|CMU|FW)-?\d{1,2}[A-Z]?$")


def is_wall_tag(text: str) -> bool:
    return bool(WALL_TAG.match(re.sub(r"\s+", "", text.upper())))


#: what a set may name a wall type (E1, A3, 2, 12A): taken for a tag only where the legend prints it in the wall-type
#: diamond on a row of its own with a thickness (legend_types)
MARK_WORD = re.compile(r"^(?:[A-Z]{1,3}-?)?\d{1,2}[A-Z]?$")


def norm_tag(text: str) -> str:
    """W-1 and W1 are one type."""
    t = re.sub(r"\s+", "", text.upper())
    return re.sub(r"^([A-Z]+)-(\d)", r"\1\2", t)


# ── the rendered evidence ──────────────────────────────────────────────────

class Evidence:
    """Fill classes of one drawing, rasterised at PPP pixels per point.
    tan: the pale wall fill. dots: grey stipple (vector marks, dilated)."""

    def __init__(self, bbox, tan, dots, vtan=None):
        self.x0, self.y0 = float(bbox[0]), float(bbox[1])
        self.tan, self.dots = tan, dots
        self.fill = tan | dots
        # what a BAND is tested against: the fill also read from the paths that paint it (a strip a point wide is
        # lost under its black faces in the render). It is not what closes a room: `fill` is.
        self.bfill = self.fill | vtan if vtan is not None else self.fill

    def _ix(self, x, y):
        return ((np.asarray(y) - self.y0) * PPP).astype(int), ((np.asarray(x) - self.x0) * PPP).astype(int)

    def share(self, name: str, x, y) -> np.ndarray:
        """The mask `name` at points (x, y), False off the raster."""
        m = getattr(self, name)
        r, c = self._ix(x, y)
        ok = (r >= 0) & (r < m.shape[0]) & (c >= 0) & (c < m.shape[1])
        out = np.zeros(np.shape(r), bool)
        out[ok] = m[r[ok], c[ok]]
        return out

    def _sat(self, name: str) -> np.ndarray:
        """The mask's summed-area table: a rectangle's share is then four lookups."""
        cache = self.__dict__.setdefault("_sats", {})
        if name not in cache:
            m = getattr(self, name).astype(np.int32)
            t = np.zeros((m.shape[0] + 1, m.shape[1] + 1), np.int64)
            t[1:, 1:] = m.cumsum(0).cumsum(1)
            cache[name] = t
        return cache[name]

    def rect_share(self, name: str, rect) -> float:
        m = getattr(self, name)
        x0, y0, x1, y1 = rect
        r0, c0 = int((y0 - self.y0) * PPP), int((x0 - self.x0) * PPP)
        r1, c1 = int(math.ceil((y1 - self.y0) * PPP)), int(math.ceil((x1 - self.x0) * PPP))
        r0, c0 = max(r0, 0), max(c0, 0)
        r1, c1 = max(r1, r0 + 1), max(c1, c0 + 1)
        r1, c1 = min(r1, m.shape[0]), min(c1, m.shape[1])
        if r1 <= r0 or c1 <= c0:
            return 0.0
        t = self._sat(name)
        return float(t[r1, c1] - t[r0, c1] - t[r1, c0] + t[r0, c0]) / ((r1 - r0) * (c1 - c0))


    def rect_share_many(self, name: str, rects: np.ndarray) -> np.ndarray:
        """rect_share for an (N, 4) array of rectangles, in one pass."""
        m = getattr(self, name)
        R = np.asarray(rects, dtype=float).reshape(-1, 4)
        r0 = np.maximum(((R[:, 1] - self.y0) * PPP).astype(int), 0)
        c0 = np.maximum(((R[:, 0] - self.x0) * PPP).astype(int), 0)
        r1 = np.ceil((R[:, 3] - self.y0) * PPP).astype(int)
        c1 = np.ceil((R[:, 2] - self.x0) * PPP).astype(int)
        r1 = np.minimum(np.maximum(r1, r0 + 1), m.shape[0])
        c1 = np.minimum(np.maximum(c1, c0 + 1), m.shape[1])
        t = self._sat(name)
        area = np.maximum((r1 - r0) * (c1 - c0), 1)
        got = (t[r1, c1] - t[r0, c1] - t[r1, c0] + t[r0, c0]) / area
        return np.where((r1 > r0) & (c1 > c0), got, 0.0)


INSET_PT = 0.8
CONCRETE_MARKS = 12


def inner(rect, axis: str, inset: float = INSET_PT):
    """The band's interior: inset across the wall by the face lines' own width."""
    x0, y0, x1, y1 = rect
    if axis == "h":
        y0, y1 = y0 + inset, y1 - inset
    else:
        x0, x1 = x0 + inset, x1 - inset
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else (rect[0], rect[1], rect[2] + 0.01, rect[3] + 0.01)


def _is_tan(a: np.ndarray) -> np.ndarray:
    r, g, b = a[..., 0].astype(int), a[..., 1].astype(int), a[..., 2].astype(int)
    return (r >= 225) & (g >= 212) & (b >= 140) & (b <= 232) & (r - b >= 22) & (r - g <= 28) & (g - b >= 8)


def subpath_rects(d) -> List[Tuple[float, float, float, float]]:
    """The bounding rectangle of every closed subpath (or `re` rectangle) of a drawing: a PDF path that fills two strips
    is ONE drawing, and its `rect` is their union."""
    out: List[Tuple[float, float, float, float]] = []
    pts: List[Tuple[float, float]] = []
    for it in d["items"]:
        if it[0] == "re":
            q = it[1]
            out.append((q[0], q[1], q[2], q[3]))
            continue
        if it[0] != "l":
            pts = []
            continue
        p0, p1 = (it[1][0], it[1][1]), (it[2][0], it[2][1])
        if pts and math.hypot(p0[0] - pts[-1][0], p0[1] - pts[-1][1]) > 0.05:
            pts = []
        if not pts:
            pts = [p0]
        pts.append(p1)
        if len(pts) >= 4 and math.hypot(p1[0] - pts[0][0], p1[1] - pts[0][1]) < 0.05:
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            out.append((min(xs), min(ys), max(xs), max(ys)))
            pts = []
    return out


def read_evidence(page, bbox: Sequence[float]) -> Evidence:
    """Render `bbox` (display points) at PPP and classify its fills."""
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = bbox
    x0, y0 = max(x0, 0.0), max(y0, 0.0)
    x1, y1 = min(x1, page.width), min(y1, page.height)
    im = page.render((x0, y0, x1, y1), 72.0 * PPP)
    tan = _is_tan(np.asarray(im))
    vtan = None
    if VECTOR_TAN:
        # a wall fill only a point or two wide, between black face lines, is all but lost under them in the render: the
        # fill is also read from the paths that PAINT it
        tv = Image.new("L", im.size, 0)
        td = ImageDraw.Draw(tv)
        for d in page.drawings:
            c = d.get("colour")
            if not (d.get("filled") and c and len(c) == 3 and _is_tan(np.array([[c]], dtype=np.uint8))[0, 0]):
                continue
            for a_, b_, c_, e_ in subpath_rects(d):
                if c_ >= x0 and a_ <= x1 and e_ >= y0 and b_ <= y1 and max(c_ - a_, e_ - b_) <= 400:
                    td.rectangle([(a_ - x0) * PPP, (b_ - y0) * PPP, max((c_ - x0) * PPP - 1, (a_ - x0) * PPP), max((e_ - y0) * PPP - 1, (b_ - y0) * PPP)], fill=255)
        vtan = np.asarray(tv) > 0
    mask = Image.new("L", im.size, 0)
    dr = ImageDraw.Draw(mask)
    for d in page.drawings:
        if d.get("colour") not in ((76, 76, 76), (161, 161, 161)):
            continue
        a, b, c, e = d["rect"]
        if c - a < 4 and e - b < 4 and a >= x0 - 2 and c <= x1 + 2 and b >= y0 - 2 and e <= y1 + 2:
            dr.rectangle([(a - x0) * PPP - 2, (b - y0) * PPP - 2, (c - x0) * PPP + 2, (e - y0) * PPP + 2], fill=255)
    # concrete drawn as a grey-filled body with black stipple marks inside it (Baily's columns and
    # piers): the body, if it holds at least CONCRETE_MARKS marks, is wall
    marks = np.array([((d["rect"][0] + d["rect"][2]) / 2, (d["rect"][1] + d["rect"][3]) / 2)
                      for d in page.drawings
                      if d.get("colour") == (0, 0, 0) and not d.get("filled") and len(d["items"]) <= 3
                      and d["rect"][2] - d["rect"][0] < 5 and d["rect"][3] - d["rect"][1] < 5], dtype=float
                     ).reshape(-1, 2)
    for d in page.drawings:
        c = d.get("colour")
        if not (d.get("filled") and c and c[0] == c[1] == c[2] and 150 <= c[0] <= 235):
            continue
        a, b, c2, e = d["rect"]
        if not (c2 - a <= 200 and e - b <= 200 and c2 - a >= 6 and e - b >= 6):
            continue
        if len(marks) and int(((marks[:, 0] >= a) & (marks[:, 0] <= c2) & (marks[:, 1] >= b) & (marks[:, 1] <= e)).sum()) >= CONCRETE_MARKS:
            dr.rectangle([(a - x0) * PPP, (b - y0) * PPP, (c2 - x0) * PPP, (e - y0) * PPP], fill=255)
    dots = np.asarray(mask) > 0
    if dots.any():
        from scipy import ndimage
        dots = ndimage.binary_closing(dots, iterations=2)     # a stippled block is one body, not a scatter
    return Evidence((x0, y0), tan, dots, vtan)


# -- concrete bodies (stair, elevator and shear walls; columns) -------------

#: a stippled concrete body whose longer side is under this many inches is a COLUMN or a pier (a free-standing post, a
#: pilaster in an exterior wall): it carries a load but it is not a run of wall and has no wall length. 12 x 24 in
#: (Baily's columns), 12 x 30 in and 14 x 31 in are all under it.
CONCRETE_COLUMN_MAX_IN = 36.0
#: a wall body's length must be this many times its thickness
CONCRETE_WALL_RATIO = 3.0
#: a squat body (under 3 thicknesses long, or not a legend thickness) up to this long is a pier; a bigger one is a field
CONCRETE_PIER_MAX_IN = 60.0


def concrete_bodies(page, bbox: Sequence[float]) -> List[Tuple[float, float, float, float]]:
    """The rectangle of every grey-filled body that holds at least CONCRETE_MARKS stipple marks, inside `bbox`: the
    architectural sheet's own drawing of concrete (read_evidence reads the same bodies, but only to 200 pt and as raster
    evidence; a stair core's wall runs longer). Only bodies drawn as ONE rectangle: an L or a hatch field is not read."""
    marks = np.array([((d["rect"][0] + d["rect"][2]) / 2, (d["rect"][1] + d["rect"][3]) / 2)
                      for d in page.drawings
                      if d.get("colour") == (0, 0, 0) and not d.get("filled") and len(d["items"]) <= 3
                      and d["rect"][2] - d["rect"][0] < 5 and d["rect"][3] - d["rect"][1] < 5], dtype=float).reshape(-1, 2)
    out: List[Tuple[float, float, float, float]] = []
    if not len(marks):
        return out
    for d in page.drawings:
        c = d.get("colour")
        if not (d.get("filled") and c and c[0] == c[1] == c[2] and 150 <= c[0] <= 235):
            continue
        a, b, c2, e = d["rect"]
        if not (bbox[0] <= (a + c2) / 2 <= bbox[2] and bbox[1] <= (b + e) / 2 <= bbox[3]):
            continue
        rs = subpath_rects(d)
        if not rs:
            continue
        # ONE rectangle, or several (a long wall painted as 2-3 strips in one path, Baily's parking-level walls: the gaps
        # between the strips are other bodies). Each strip is a body of its own and must hold the stipple itself; a
        # path of several subpaths whose strips are not rectangles (an L has a bounding box that is mostly air) is not read.
        for r_ in rs:
            ra, rb, rc, re_ = r_
            if min(rc - ra, re_ - rb) < 3.0:                 # a hairline strip is a face, not a body
                continue
            if len(rs) == 1 and (rc - ra) * (re_ - rb) < 0.95 * (c2 - a) * (e - b):
                continue
            if len(rs) > 1 and len(d["items"]) > 6 * len(rs):
                continue
            n_in = int(((marks[:, 0] >= ra) & (marks[:, 0] <= rc) & (marks[:, 1] >= rb) & (marks[:, 1] <= re_)).sum())
            if n_in >= CONCRETE_MARKS:
                out.append((float(ra), float(rb), float(rc), float(re_)))
    return out


def split_concrete(bodies: Sequence[Tuple[float, float, float, float]], ppi: float, legend_in: Sequence[float]):
    """(walls, columns): the bodies whose thickness is a legend thickness and whose length is a wall's, as Pieces; the
    short ones as plain rectangles (columns, piers). Bodies of one wall that abut end to end are ONE piece."""
    from lib.plan_walls import Piece
    walls, columns, runs_ = [], [], []
    for a, b, c, e in bodies:
        w, h = c - a, e - b
        ax = "h" if w >= h else "v"
        t_in, l_in = min(w, h) / ppi, max(w, h) / ppi
        if l_in < CONCRETE_COLUMN_MAX_IN:
            columns.append((a, b, c, e))
            continue
        if l_in < CONCRETE_WALL_RATIO * t_in or not any(abs(t_in - x) <= THICK_SNAP_IN for x in legend_in):
            if l_in <= CONCRETE_PIER_MAX_IN:               # a squat pier: no wall length; a large stippled field is neither
                columns.append((a, b, c, e))
            continue
        runs_.append((ax, (b, e) if ax == "h" else (a, c), (a, c) if ax == "h" else (b, e)))
    runs_.sort(key=lambda r: (r[0], round(r[1][0]), r[2][0]))
    merged: List[List[Any]] = []
    for ax, (s_, e_), (a_, b_) in runs_:
        for m in merged:
            if m[0] == ax and abs(m[1] - s_) <= 1.0 and abs(m[2] - e_) <= 1.0 and 0 <= a_ - m[4] <= 2.0:
                m[4] = max(m[4], b_)
                break
        else:
            merged.append([ax, s_, e_, a_, b_])
    # A SHORT BODY FLUSH WITH BOTH FACES OF A WALL AND TOUCHING ITS END IS THAT WALL (2026-12-25): the painted reading does the same
    # (plan_walls_ink._continue_wall); taken for a column its feet were in no figure and under no name
    more = True
    while more:
        more = False
        for c in list(columns):
            for m in merged:
                (s0, e0), (a0, b0) = ((c[1], c[3]), (c[0], c[2])) if m[0] == "h" else ((c[0], c[2]), (c[1], c[3]))
                if abs(m[1] - s0) <= 1.0 and abs(m[2] - e0) <= 1.0 and (-1.0 <= a0 - m[4] <= 2.0 or -1.0 <= m[3] - b0 <= 2.0):
                    m[3], m[4] = min(m[3], a0), max(m[4], b0)
                    columns.remove(c)
                    more = True
                    break
    for ax, s_, e_, a_, b_ in merged:
        walls.append(Piece(ax, s_, e_, a_, b_))
    return walls, columns


#: a wall's band never runs through the figure a room prints inside itself: a piece whose band lies within this many
#: points (12 in at Baily's 13.5 pt / ft) of the centre of a printed room-area figure is a rail, a nosing or a fixture
#: drawn under the label, not a wall. (Baily's 4th floor: the two bars across the stair flights lie 8 and 9 pt under the
#: "STAIRS 68SF" figures, and one of them was proven by an 11'-11" dimension string.)
LABEL_CLEAR_PT = 14.0
LABEL_RULE = True
#: a sheet whose legend samples are painted and whose plan paints its walls is read from the paint (plan_walls_ink)
INK = True


def drop_through_labels(pieces: Sequence[Any], figures: Sequence[Tuple[float, float]]):
    """(kept, dropped): `pieces` less those whose band passes within LABEL_CLEAR_PT of a printed room figure."""
    kept, dropped = [], []
    for p in pieces:
        r = p.rect()
        hit = any(math.hypot(max(r[0] - x, 0.0, x - r[2]), max(r[1] - y, 0.0, y - r[3])) <= LABEL_CLEAR_PT for x, y in figures)
        (dropped if hit else kept).append(p)
    return kept, dropped


#: an UNPROVEN piece shorter than this, thin, and touching no other wall, window or column at either end is a counter, a
#: fixture or a chase edge drawn in the wall pen, not a wall. It is taken out of the walls and listed in not_walls.
FIXTURE_MAX_IN = 36.0
FIXTURE_THICK_IN = 6.5
FIXTURE_TOUCH_PT = 3.0
FIXTURE_RULE = True


def drop_fixtures(walls: Sequence[Dict[str, Any]], extra: Sequence[Sequence[float]] = ()):
    """(kept, dropped): `walls` less the unproven short thin free-standing ones (see FIXTURE_MAX_IN). `extra` are the
    rectangles of windows and columns, which a wall may stand against."""
    allr = [(i, list(r)) for i, w in enumerate(walls) for r in w["pieces"]]
    gone = set()
    for i, w in enumerate(walls):
        if w["status"] != UNPROVEN or w.get("quads") or w["lf"] * 12.0 >= FIXTURE_MAX_IN or w["thick_in"] > FIXTURE_THICK_IN:
            continue
        mine = [list(r) for r in w["pieces"]]

        def touches(r, q):
            return (min(r[2], q[2]) - max(r[0], q[0]) >= -FIXTURE_TOUCH_PT and min(r[3], q[3]) - max(r[1], q[1]) >= -FIXTURE_TOUCH_PT)
        if not any(touches(r, q) for r in mine for j, q in allr if j != i) and not any(touches(r, q) for r in mine for q in extra):
            gone.add(i)
    return ([w for i, w in enumerate(walls) if i not in gone], [w for i, w in enumerate(walls) if i in gone])


def concrete_first(pieces: Sequence[Any], cwalls: Sequence[Any]) -> List[Any]:
    """The stippled body IS the wall: every other reading of the same band (a leaf, a fragment between the stipple's own
    outline strokes, a twin the dedupe kept instead of the whole body) is replaced by the body, once, whole. A piece
    that only touches the body (a parallel finish layer beside it) is another wall and stays."""
    out = []
    for p in pieces:
        gone = False
        for c in cwalls:
            if p.axis == c.axis and min(p.e, c.e) - max(p.s, c.s) >= 0.5 * min(p.t, c.t) \
                    and min(p.b, c.b) - max(p.a, c.a) > 0:
                gone = True
                break
        if not gone:
            out.append(p)
    return out + list(cwalls)


SHORT_CONCRETE_WHY = ("a concrete body as thick as a wall of the legend and too short to be known for a wall: a column, a pier or a "
                      "wall's end")


def short_concrete(columns: Sequence[Dict[str, Any]], walls: Sequence[Dict[str, Any]], legend_in: Sequence[float], ppi: float,
                   title: Optional[str]) -> List[Dict[str, Any]]:
    """A SHORT CONCRETE BODY AS THICK AS A WALL IS NAMED WITH ITS FEET (2026-12-25): the painted reading lists every column as a row
    of its own, here they stood on the proof only, and a pier of a 10" wall was in no row at all."""
    got: List[Tuple[float, List[float]]] = []
    for c in columns:
        r = c["rect"]
        w, h = r[2] - r[0], r[3] - r[1]
        if not any(abs(min(w, h) / ppi - t) <= THICK_SNAP_IN for t in legend_in):
            continue
        in_wall = sum(max(0.0, min(r[2], q[2]) - max(r[0], q[0])) * max(0.0, min(r[3], q[3]) - max(r[1], q[1])) for x in walls for q in x["pieces"])
        if in_wall < 0.5 * w * h:
            got.append((max(w, h) / ppi / 12, list(r)))
    return [{"what": "short concrete body", "why": SHORT_CONCRETE_WHY, "lf": round(sum(f for f, _r in got), 2), "n": len(got),
             "places": [r for _f, r in got], "viewport": title}] if got else []


def drop_columns(pieces: Sequence[Any], columns: Sequence[Tuple[float, float, float, float]]):
    """(kept, dropped): a piece whose rectangle lies at least 60% inside a column's body (grown a point) is the column's
    outline traced as a wall, not a wall."""
    kept, dropped = [], []
    for p in pieces:
        r = p.rect()
        area = max((r[2] - r[0]) * (r[3] - r[1]), 1e-6)
        hit = False
        for a, b, c, e in columns:
            ix = max(0.0, min(r[2], c + 1.0) - max(r[0], a - 1.0))
            iy = max(0.0, min(r[3], e + 1.0) - max(r[1], b - 1.0))
            if ix * iy >= 0.6 * area:
                hit = True
                break
        (dropped if hit else kept).append(p)
    return kept, dropped


# ── faces ──────────────────────────────────────────────────────────────────

def pen_width(page, bbox: Sequence[float]) -> float:
    """The sheet's wall-face pen, in points: the median width of the black
    strokes at least 0.3pt wide inside `bbox` (Baily draws a partition's faces 0.43pt,
    an exterior wall's 0.79pt); 0 when there are none."""
    ws = [d["width"] for d in page.drawings
          if d.get("width") and d["width"] >= 0.3 and not d.get("filled") and d.get("colour")
          and max(d["colour"]) <= DARK and bbox[0] <= (d["rect"][0] + d["rect"][2]) / 2 <= bbox[2]
          and bbox[1] <= (d["rect"][1] + d["rect"][3]) / 2 <= bbox[3]]
    return float(np.median(ws)) if ws else 0.0


def image_cover(page, bbox: Sequence[float]) -> float:
    """The share of `bbox` (display points) that image objects cover. A plan
    exported as a raster (Legion's A-300: 24 tiles under the vector notes) has
    its walls in pixels, not in strokes."""
    import ctypes
    import pypdfium2.raw as R
    from lib.plan_page import PDFIUM_LOCK
    x0, y0, x1, y1 = bbox
    area = max((x1 - x0) * (y1 - y0), 1e-6)
    got = 0.0
    with PDFIUM_LOCK:
        pg = page._pg.raw
        for i in range(R.FPDFPage_CountObjects(pg)):
            o = R.FPDFPage_GetObject(pg, i)
            if R.FPDFPageObj_GetType(o) != R.FPDF_PAGEOBJ_IMAGE:
                continue
            l, b, r, t = (ctypes.c_float() for _ in range(4))
            if not R.FPDFPageObj_GetBounds(o, l, b, r, t):
                continue
            (ax, ay), (bx, by) = page._to_display(l.value, b.value), page._to_display(r.value, t.value)
            ix = max(0.0, min(max(ax, bx), x1) - max(min(ax, bx), x0))
            iy = max(0.0, min(max(ay, by), y1) - max(min(ay, by), y0))
            got += ix * iy
    return min(1.0, got / area)


#: A wall face may be a FILLED strip instead of a stroked line: Baily draws many partitions (bathroom backs, closets,
#: chases, the kitchen walls) as a tan body between two grey strips under a point thick, and strokes nothing. A grey
#: fill from STRIP_GREY, thinner than STRIP_MAX_PT, is read as a face line along its middle. It is only a candidate:
#: a wall still needs tan fill BETWEEN two faces a legend thickness apart, so a fixture's grey outline is not a wall.
STRIP_GREY = (150, 215)
STRIP_MAX_PT = 1.2
#: how deep the fill hard against each face of a cavity wall is looked for (points); a leaf is about 1 pt of tan
CAVITY_SKIN_PT = 1.5
EXTENDED = True         # the counted walls are read with the extended evidence (see floor_walls)
VECTOR_TAN = True        # the wall fill is read from its paths as well as from the render
TOUCH_AIR_IN = 2.0
CORNER_DOORS = True      # a door at a corner (a partition that stops short of a perpendicular wall) is bridged when its size label names it
SEAL = True              # a drawn door / opening / window found in a gap closes the gap for the ROOM-AREA test only (plan_walls_seal)
CONCRETE = True          # stippled concrete bodies: walls read as pieces, columns kept out of the walls
STRIP_FACES = True       # read the strip-faced walls too (the two kinds of face are never mixed in one band)


def strip_faces(page, bbox: Optional[Sequence[float]] = None) -> Dict[str, List[Tuple[float, float, float]]]:
    """{"h": [(y, x0, x1)], "v": [(x, y0, y1)]}: the middle line of every thin grey filled rectangle (one per closed
    subpath of a filled drawing)."""
    out: Dict[str, List[Tuple[float, float, float]]] = {"h": [], "v": []}

    def emit(x0, y0, x1, y1):
        if bbox is not None and not (bbox[0] <= (x0 + x1) / 2 <= bbox[2] and bbox[1] <= (y0 + y1) / 2 <= bbox[3]):
            return
        w, h = x1 - x0, y1 - y0
        if h <= STRIP_MAX_PT and w > h:
            out["h"].append(((y0 + y1) / 2, x0, x1))
        elif w <= STRIP_MAX_PT and h > w:
            out["v"].append(((x0 + x1) / 2, y0, y1))
    for d in page.drawings:
        c = d.get("colour")
        if not (d.get("filled") and c and c[0] == c[1] == c[2] and STRIP_GREY[0] <= c[0] <= STRIP_GREY[1]):
            continue
        r = d["rect"]
        if min(r[2] - r[0], r[3] - r[1]) > STRIP_MAX_PT:
            continue
        for q in subpath_rects(d):
            emit(*q)
    return out


def merge_new(have: List[Any], cands: Sequence[Any]) -> List[Any]:
    """`cands` less what `have` already covers: a candidate piece loses the stretches (along the wall) that a piece of
    the same wall - same axis, bands overlapping by half the thinner - already holds, and what is left (a stretch the
    candidate alone reads) is returned. Nothing is read twice, so no length is counted twice."""
    from lib.plan_walls import Piece
    out: List[Any] = []
    for c in cands:
        cuts = []
        for p in list(have) + out:
            if p.axis != c.axis:
                continue
            if min(c.e, p.e) - max(c.s, p.s) >= 0.5 * min(c.t, p.t) and min(c.b, p.b) > max(c.a, p.a):
                cuts.append((max(c.a, p.a), min(c.b, p.b)))
        cuts.sort()
        at = c.a
        for x, y in cuts + [(c.b, c.b)]:
            if x - at >= 1.0:
                out.append(Piece(c.axis, c.s, c.e, at, x, vp=c.vp))
            at = max(at, y)
    return out


#: a piece shorter than this many thicknesses is a stub (a jamb's return, a column), not a wall run
STUB_RATIO = 1.3
#: a piece standing ALONE (no run of its own, nothing collinear to join) shorter than this many thicknesses is a jamb,
#: a column or a post, not a wall
ALONE_STUB_RATIO = 2.0


def dedupe_pieces(pieces: Sequence[Any], ppi: float = 1.125) -> List[Any]:
    """Every wall once. The base reading and the extended readings can both draw the same wall (a leaf and a face, two
    faces of one 8 inch wall 1.5 inch apart): longest first, each piece keeps only the stretches no kept piece of the same
    wall (merge_new's test) already covers."""
    out: List[Any] = []
    for p in sorted(pieces, key=lambda p: -(p.b - p.a)):
        out += merge_new(out, [p])
    # parallel pieces whose bands touch (or leave under TOUCH_AIR_IN of air) and that run the same way are ONE wall (a
    # wall drawn as two leaves): the longer is kept, the other is dropped where it runs beside it
    kept: List[Any] = []
    for p in sorted(out, key=lambda p: -(p.b - p.a)):
        twin = False
        for q in kept:
            if q.axis != p.axis:
                continue
            gap = max(p.s, q.s) - min(p.e, q.e)
            ov = min(p.b, q.b) - max(p.a, q.a)
            if gap <= TOUCH_AIR_IN * ppi and ov >= 0.7 * (p.b - p.a):
                twin = True
                break
        if not twin:
            kept.append(p)
    return kept


#: walls drawn off the axes (Baily's southeast wing, about 5 degrees) are counted too, as quads
SKEW_WALLS = True

#: a word that names a shaft-like room (an elevator, a shaft, the refuse room and its chute, mechanical, electrical): printed
#: WITHOUT an area, so no room label carries it; its walls are the core's
SHAFT_WORD = re.compile(r"^(ELEVATORS?|ELEV\.?|SHAFTS?|REFUSE|CHUTE|TRASH|MECH(ANICAL)?\.?|ELECTRIC(AL)?|METERS?)$", re.I)


def skew_walls(sk: Sequence[Dict[str, Any]], ppi: float, viewport: str) -> List[Dict[str, Any]]:
    """Wall dicts (the shape pw._wall makes) for the skewed bands skew_bands found: each carries its `quads` (the four
    corners) and `skew_deg`; its `pieces` entry is the quad's bounding box, which is only a place to cite and to sort the
    wall into an apartment - never its extent. A stub (shorter than STUB_RATIO thicknesses) is no wall. A band another
    band of the same angle already covers (bands touching or under TOUCH_AIR_IN of air, spans overlapping) is the same
    wall: the longer is kept."""
    from lib.plan_walls import UNTYPED
    cand = []
    for q in sk:
        t_in = float(q["thick_in"])
        ln = abs(float(q["length_pt"]))
        if ln < ALONE_STUB_RATIO * t_in * ppi or ln <= 0:
            continue
        th = math.radians(q["angle"])
        co, si = math.cos(th), math.sin(th)
        uv = [(x * co + y * si, -x * si + y * co) for x, y in q["quad"]]
        us, ns = [p[0] for p in uv], [p[1] for p in uv]
        cand.append({"q": q, "u0": min(us), "u1": max(us), "n0": min(ns), "n1": max(ns), "ang": q["angle"]})
    kept: List[Dict[str, Any]] = []
    for c in sorted(cand, key=lambda c: -(c["u1"] - c["u0"])):
        twin = False
        for k in kept:
            if abs(k["ang"] - c["ang"]) > 0.5:
                continue
            gap = max(c["n0"], k["n0"]) - min(c["n1"], k["n1"])
            ov = min(c["u1"], k["u1"]) - max(c["u0"], k["u0"])
            if gap <= TOUCH_AIR_IN * ppi and ov >= 0.7 * (c["u1"] - c["u0"]):
                twin = True
                break
        if not twin:
            kept.append(c)
    walls = []
    for c in kept:
        q = c["q"]
        xs, ys = [p[0] for p in q["quad"]], [p[1] for p in q["quad"]]
        rect = [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)]
        vert = (rect[3] - rect[1]) > (rect[2] - rect[0])
        lf = round(abs(float(q["length_pt"])) / ppi / 12, 2)
        walls.append({"axis": "v" if vert else "h",
                      "center_pt": round(((rect[0] + rect[2]) if vert else (rect[1] + rect[3])) / 2, 1),
                      "from_pt": rect[1] if vert else rect[0], "to_pt": rect[3] if vert else rect[2],
                      "thick_in": round(float(q["thick_in"]), 2), "pieces": [rect],
                      "quads": [[[round(x, 1), round(y, 1)] for x, y in q["quad"]]], "skew_deg": q["angle"],
                      "drawn_lf": lf, "joint_lf": 0.0, "opening_lf": 0.0, "lf": lf, "tags": [], "viewport": viewport,
                      "status": UNTYPED, "type": None, "why": "no wall-type tag reaches this wall"})
    return walls


#: a wing turned this many degrees (or more) off the axes is traced on its own, turned square
SKEW_WING_MIN_DEG = 1.0
TURN_SLOPE = 0.002           # a line 400 pt long may be 0.8 pt off square in the turned frame (the turn is a mean)
SKEW_WING_MAX_DEG = 15.0     # hatch and 30/45 degree diagonals are not a wing
SKEW_WING_MIN_LF = 8.0
SKEW_WING_PAD_PT = 45.0


class TurnedPage:
    """`page` as seen from a frame turned by `phi` degrees about (cx, cy): the same drawings (every point turned), the
    same words, and a render that is the original render resampled into the turned frame. A wing drawn five degrees off
    the axes lies ON the axes in it, so the ordinary tracer reads it as it reads any wall."""

    def __init__(self, page, phi: float, cx: float, cy: float):
        self._p = page
        self.phi = math.radians(phi)
        self.cx, self.cy = cx, cy
        self.width, self.height = page.width, page.height
        self._co, self._si = math.cos(self.phi), math.sin(self.phi)
        self._drawings = None

    def fwd(self, x, y):
        dx, dy = x - self.cx, y - self.cy
        return self.cx + self._co * dx - self._si * dy, self.cy + self._si * dx + self._co * dy

    def back(self, x, y):
        dx, dy = x - self.cx, y - self.cy
        return self.cx + self._co * dx + self._si * dy, self.cy - self._si * dx + self._co * dy

    @property
    def drawings(self):
        if self._drawings is None:
            out = []
            for d in self._p.drawings:
                items = []
                for it in d["items"]:
                    if it[0] == "re":
                        r = it[1]
                        q = [self.fwd(r[0], r[1]), self.fwd(r[2], r[1]), self.fwd(r[2], r[3]), self.fwd(r[0], r[3])]
                        items += [("l", q[i], q[(i + 1) % 4]) for i in range(4)]
                    elif it[0] == "l":
                        items.append(("l", self.fwd(it[1][0], it[1][1]), self.fwd(it[2][0], it[2][1])))
                    elif it[0] == "c":
                        items.append(("c",) + tuple(self.fwd(q[0], q[1]) for q in it[1:5]))
                    else:
                        items.append(("x",))
                r = d["rect"]
                cs = [self.fwd(r[0], r[1]), self.fwd(r[2], r[1]), self.fwd(r[2], r[3]), self.fwd(r[0], r[3])]
                xs, ys = [c[0] for c in cs], [c[1] for c in cs]
                nd = dict(d)
                nd["items"] = items
                nd["rect"] = (min(xs), min(ys), max(xs), max(ys))
                out.append(nd)
            self._drawings = out
        return self._drawings

    def __getattr__(self, name):
        return getattr(self._p, name)

    def render(self, clip, dpi):
        from PIL import Image
        x0, y0, x1, y1 = clip
        cs = [self.back(x0, y0), self.back(x1, y0), self.back(x1, y1), self.back(x0, y1)]
        ox0, oy0 = max(min(c[0] for c in cs) - 2, 0.0), max(min(c[1] for c in cs) - 2, 0.0)
        ox1, oy1 = min(max(c[0] for c in cs) + 2, self.width), min(max(c[1] for c in cs) + 2, self.height)
        src = self._p.render((ox0, oy0, ox1, oy1), dpi).convert("RGB")
        k = dpi / 72.0
        w, h = max(1, int(round((x1 - x0) * k))), max(1, int(round((y1 - y0) * k)))

        def at(u, v):
            bx, by = self.back(x0 + u / k, y0 + v / k)
            return (bx - ox0) * k, (by - oy0) * k
        (a0, b0), (a1, b1), (a2, b2) = at(0, 0), at(1, 0), at(0, 1)
        return src.transform((w, h), Image.AFFINE, (a1 - a0, a2 - a0, a0, b1 - b0, b2 - b0, b0),
                             resample=Image.BILINEAR, fillcolor=(255, 255, 255))


def wing_of(skew: Sequence[Tuple[float, float, float, float]], ppi: float):
    """(phi_degrees, (x0, y0, x1, y1)) of the heaviest direction of off-axis dark lines (the turn that puts them on
    the axes, and their bounding box), or None when no direction carries SKEW_WING_MIN_LF feet of line."""
    by: Dict[int, List[Tuple[float, float, float, float]]] = defaultdict(list)
    for x1, y1, x2, y2 in skew:
        if math.hypot(x2 - x1, y2 - y1) < SKEW_MIN_IN * ppi:         # hatch and fixtures are short; a wing's faces are not
            continue
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 90.0
        if ang > 45.0:
            ang -= 90.0
        if not SKEW_WING_MIN_DEG <= abs(ang) <= SKEW_WING_MAX_DEG:
            continue
        by[int(round(ang / 0.25))].append((x1, y1, x2, y2))
    best = None
    for key in by:
        segs = by[key] + by.get(key - 1, []) + by.get(key + 1, [])
        lf = sum(math.hypot(b[2] - b[0], b[3] - b[1]) for b in segs) / ppi / 12
        if lf >= SKEW_WING_MIN_LF and (best is None or lf > best[0]):
            best = (lf, key, segs)
    if best is None:
        return None
    _lf, key, segs = best
    xs = [x for b in segs for x in (b[0], b[2])]
    ys = [y for b in segs for y in (b[1], b[3])]
    # the turn that squares them: the length-weighted mean of their own angles (the bucket is a quarter degree wide,
    # and a face 400 pt long drifts a whole point across it)
    num = den = 0.0
    for x1, y1, x2, y2 in segs:
        ln = math.hypot(x2 - x1, y2 - y1)
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 90.0
        num += ln * (ang - 90.0 if ang > 45.0 else ang)
        den += ln
    return -num / den, (min(xs), min(ys), max(xs), max(ys))


def fill_edges(page, bbox, lines):
    """`lines` plus the axis-aligned edges of every tan-FILLED path in `bbox`: a facade whose one face is a dashed black
    line and whose other is only the edge of the tan fill still has two faces."""
    out = {ax: list(v) for ax, v in lines.items()}
    for d in page.drawings:
        c = d.get("colour")
        if not (d.get("filled") and c and len(c) == 3 and _is_tan(np.array([[c]], dtype=np.uint8))[0, 0]):
            continue
        r = d["rect"]
        if r[2] < bbox[0] or r[0] > bbox[2] or r[3] < bbox[1] or r[1] > bbox[3]:
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            tol = 0.1 + TURN_SLOPE * math.hypot(x2 - x1, y2 - y1)
            if abs(x2 - x1) < tol and abs(y2 - y1) > 4.0:
                out["v"].append((x1, min(y1, y2), max(y1, y2)))
            elif abs(y2 - y1) < tol and abs(x2 - x1) > 4.0:
                out["h"].append((y1, min(x1, x2), max(x1, x2)))
    return out


def turned_pieces(page, skew, ppi, legend_in, vp):
    """(phi, [Piece in the turned frame], TurnedPage): the wing's walls, read by the SAME detectors as every axis wall -
    the page turned square, the evidence and the two readings (bands, heavy-pen bands, strip bands) as in floor_walls -
    and kept only where they stand on the wing (a piece must touch a face line that was off-axis in the original)."""
    from lib.plan_walls import Piece
    wing = wing_of(skew, ppi)
    if wing is None:
        return None
    phi, box = wing
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    tp = TurnedPage(page, phi, cx, cy)
    cs = [tp.fwd(box[0], box[1]), tp.fwd(box[2], box[1]), tp.fwd(box[2], box[3]), tp.fwd(box[0], box[3])]
    pad = SKEW_WING_PAD_PT
    tb = (min(c[0] for c in cs) - pad, min(c[1] for c in cs) - pad, max(c[0] for c in cs) + pad, max(c[1] for c in cs) + pad)
    ev = read_evidence(tp, tb)
    lines, _sk = dark_lines(tp, tb)
    faces_x = face_lines(lines, ev, ppi, max(legend_in) + THICK_SNAP_IN)
    full = [Piece(ax, s, e, a, b, vp=vp) for ax in ("h", "v")
            for s, e, a, b, lt in bands_legend(faces_x[ax], ppi, legend_in, ev, ax, cavity=True)]
    full += merge_new(full, heavy_pieces(tp, tb, ppi, legend_in, ev, vp))
    if STRIP_FACES:
        full += merge_new(full, strip_pieces(tp, tb, ppi, legend_in, ev, vp))
    # what only the FILL shows (a face that is the edge of a tan path, not a black line): added where nothing is read yet,
    # so a pier or a wall already read keeps its own band
    lines_f = fill_edges(tp, tb, dark_lines(tp, tb, slope=TURN_SLOPE)[0])
    faces_f = face_lines(lines_f, ev, ppi, max(legend_in) + THICK_SNAP_IN)
    extra = [Piece(ax, s, e, a, b, vp=vp) for ax in ("h", "v")
             for s, e, a, b, lt in bands_legend(faces_f[ax], ppi, legend_in, ev, ax, cavity=True)]
    full += merge_new(full, extra)
    return phi, join_pieces(full, ev, ppi), tp


JOIN_GAP_PT = 3.0
JOIN_BAND_PT = 1.0
JOIN_FILL_GAP_IN = 12.0


def join_pieces(pieces, ev=None, ppi=1.125):
    """Pieces of one band (the same two faces, to JOIN_BAND_PT) that touch end to end (to JOIN_GAP_PT) are one piece: a
    wall whose faces are drawn in tiles reads as a string of short bands, each too short to be a wall on its own. With
    `ev`, a gap up to JOIN_FILL_GAP_IN wide is bridged too when the wall's own fill runs unbroken across it (a face
    drawn dashed - the street facade's - leaves its dashes' gaps with one face only); a doorway has no fill."""
    from lib.plan_walls import Piece
    out = []
    for ax in ("h", "v"):
        todo = sorted((p for p in pieces if p.axis == ax and p.length > 0), key=lambda p: (round(p.c, 0), p.a))
        for p in todo:
            for i in range(len(out) - 1, -1, -1):
                q = out[i]
                if q.axis != ax or abs(q.s - p.s) > JOIN_BAND_PT or abs(q.e - p.e) > JOIN_BAND_PT:
                    continue
                if p.a > q.b + JOIN_FILL_GAP_IN * ppi or p.b < q.a - JOIN_FILL_GAP_IN * ppi:
                    continue
                gap = max(p.a - q.b, q.a - p.b)
                if gap > JOIN_GAP_PT:
                    if ev is None:
                        continue
                    g0, g1 = (q.b, p.a) if p.a > q.b else (p.b, q.a)
                    rc = (g0, q.s + 0.5, g1, q.e - 0.5) if ax == "h" else (q.s + 0.5, g0, q.e - 0.5, g1)
                    if float(ev.rect_share_many("bfill", np.array([rc]))[0]) < 0.8:
                        continue
                out[i] = Piece(ax, min(q.s, p.s), max(q.e, p.e), min(q.a, p.a), max(q.b, p.b), vp=q.vp)
                break
            else:
                out.append(p)
    return out

def turned_bands(page, skew, ppi, legend_in, vp):
    """[{"angle", "quad", "length_pt", "thick_in"}] in the page's own frame - the wing's walls (see turned_pieces), each
    turned back: its four corners, and the direction its length runs in."""
    got = turned_pieces(page, skew, ppi, legend_in, vp)
    if got is None:
        return []
    phi, full, tp = got
    out = []
    for p in dedupe_pieces(join_pieces(full), ppi):
        x0, y0, x1, y1 = p.rect()
        quad = [tp.back(x0, y0), tp.back(x1, y0), tp.back(x1, y1), tp.back(x0, y1)]
        ang = (-phi) % 180.0 if p.axis == "h" else (90.0 - phi) % 180.0
        out.append({"angle": round(ang, 2), "quad": quad, "length_pt": p.length, "thick_in": p.t / ppi,
                    "legend_in": None})
    return out


def strip_pieces(page, bbox, ppi, legend_in, ev, vp):
    """The wall pieces of the strip-faced walls (see STRIP_GREY), read on their own - their faces are never mixed with the
    black stroked faces in one band."""
    from lib.plan_walls import Piece
    sf = strip_faces(page, bbox)
    faces = face_lines(sf, ev, ppi, max(legend_in) + THICK_SNAP_IN)
    return [Piece(ax, s_, e_, a_, b_, vp=vp) for ax in ("h", "v")
            for s_, e_, a_, b_, lt in bands_legend(faces[ax], ppi, legend_in, ev, ax, cavity=True)]


#: the wall-face pen (points): Baily's partitions are 0.43, an exterior wall 0.79; hatch, fixtures and cabinets 0.24
FACE_PEN_PT = 0.4


def heavy_pieces(page, bbox, ppi, legend_in, ev, vp):
    """The wall pieces read from the face-pen lines ALONE. A cabinet's or a counter's 0.24 pt outline beside a wall chains
    into the wall's own face group and makes the wall look a point thicker than any legend wall; the faces drawn in
    the face pen are the wall."""
    from lib.plan_walls import Piece
    lines, _sk = dark_lines(page, bbox, min_width=FACE_PEN_PT)
    faces = face_lines(lines, ev, ppi, max(legend_in) + THICK_SNAP_IN)
    return [Piece(ax, s_, e_, a_, b_, vp=vp) for ax in ("h", "v")
            for s_, e_, a_, b_, lt in bands_legend(faces[ax], ppi, legend_in, ev, ax, cavity=True)]


def dark_lines(page, bbox: Optional[Sequence[float]] = None, min_width: float = 0.0, slope: float = 0.0):
    """({"h": [(y, x0, x1)], "v": [(x, y0, y1)]}, [(x1, y1, x2, y2)] off-axis):
    every axis-aligned straight segment of a black stroked path, and the middle of every thin grey filled strip."""
    out: Dict[str, List[Tuple[float, float, float]]] = {"h": [], "v": []}
    skew: List[Tuple[float, float, float, float]] = []
    for d in page.drawings:
        c = d.get("colour")
        if d.get("filled") or not c or max(c) > DARK or (min_width and (d.get("width") or 0) < min_width):
            continue
        for it in d["items"]:
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            if bbox is not None and not (bbox[0] <= (x1 + x2) / 2 <= bbox[2] and bbox[1] <= (y1 + y2) / 2 <= bbox[3]):
                continue
            tol = 0.1 + slope * math.hypot(x2 - x1, y2 - y1)
            if abs(x2 - x1) < tol and abs(y2 - y1) > 0:
                out["v"].append((x1, min(y1, y2), max(y1, y2)))
            elif abs(y2 - y1) < tol and abs(x2 - x1) > 0:
                out["h"].append((y1, min(x1, x2), max(x1, x2)))
            elif math.hypot(x2 - x1, y2 - y1) > 0:
                skew.append((x1, y1, x2, y2))
    return out, skew


def face_lines(lines: Dict[str, Sequence[Tuple[float, float, float]]], ev: Evidence, ppi: float,
               reach_in: float) -> Dict[str, List[Tuple[float, float, float]]]:
    """The lines with fill within `reach_in` of them (the thickest legend
    wall): a line is kept when at least FACE_FILL_SHARE of eight points along
    it have fill within that reach. Lines shorter than MIN_FACE_IN are not
    read. This only prunes - a wall needs fill BETWEEN its two faces, which
    bands_legend tests."""
    from scipy import ndimage
    reach_px = int(reach_in * ppi * PPP) + 2
    near = ndimage.maximum_filter1d(ndimage.maximum_filter1d(ev.bfill, 2 * reach_px + 1, axis=0),
                                    2 * reach_px + 1, axis=1)
    out: Dict[str, List[Tuple[float, float, float]]] = {"h": [], "v": []}
    minlen = MIN_FACE_IN * ppi
    for ax, ls in lines.items():
        if not ls:
            continue
        arr = np.array(ls, dtype=float)
        arr = arr[arr[:, 2] - arr[:, 1] >= minlen]
        if not len(arr):
            continue
        k = np.linspace(0.0, 1.0, 8)
        along = arr[:, 1:2] + (arr[:, 2:3] - arr[:, 1:2]) * k[None, :]
        across = np.repeat(arr[:, 0:1], 8, axis=1)
        x, y = (along, across) if ax == "h" else (across, along)
        r = ((y - ev.y0) * PPP).astype(int)
        c = ((x - ev.x0) * PPP).astype(int)
        ok = (r >= 0) & (r < near.shape[0]) & (c >= 0) & (c < near.shape[1])
        hit = np.zeros(r.shape, bool)
        hit[ok] = near[r[ok], c[ok]]
        keep = hit.mean(axis=1) >= FACE_FILL_SHARE
        out[ax] = [(float(a), float(b), float(d)) for a, b, d in arr[keep]]
    return out


def bands_legend(lines: Sequence[Tuple[float, float, float]], ppi: float, legend_in: Sequence[float],
                 ev: Evidence, axis: str, gap_in: float = 1.0, share=None, cavity: bool = False
                 ) -> List[Tuple[float, float, float, float, float]]:
    """[(s, e, a, b, legend_in)] wall pieces along one axis.

    At every stretch where the set of covering lines is constant, the line
    coordinates are grouped (lines within gap_in are one face's skins - the
    stucco hatch lines of an exterior wall). A wall is a pair of groups whose
    OUTER distance is within THICK_SNAP_IN of a legend thickness AND whose
    interior is fill (BAND_FILL_SHARE of it). Of the pairs that qualify the
    one nearest a legend thickness is taken, and groups it uses are not used
    again in the stretch."""
    L = [(c, a, b) for c, a, b in lines if b - a >= MIN_FACE_IN * ppi - 0.05]
    if not L or not legend_in:
        return []
    arr = np.array(L, dtype=float)
    arr = arr[np.argsort(arr[:, 1], kind="stable")]
    starts = arr[:, 1]
    bps = np.unique(np.round(np.concatenate([arr[:, 1], arr[:, 2]]), 3))
    gap = gap_in * ppi
    tmax = max(legend_in) + THICK_SNAP_IN
    raw = []
    stretches: List[Tuple[float, float, list]] = []
    pairs_of: Dict[bytes, list] = {}       # the covering set -> its candidate face pairs (stretch-independent)
    for u, v in zip(bps[:-1], bps[1:]):
        if v - u < 0.05:
            continue
        k = int(np.searchsorted(starts, u + 0.05, side="right"))
        sub = arr[:k]
        m = sub[:, 2] >= v - 0.05
        cs = np.unique(np.round(sub[m, 0], 2))
        if len(cs) < 2:
            continue
        key = cs.tobytes()
        pairs = pairs_of.get(key)
        if pairs is None:
            groups: List[List[float]] = []
            for c in cs:
                if groups and c - groups[-1][1] < gap:
                    groups[-1][1] = float(c)
                else:
                    groups.append([float(c), float(c)])
            lo = np.array([g[0] for g in groups])
            hi = np.array([g[1] for g in groups])
            leg = np.asarray(legend_in, dtype=float)
            T = (hi[None, :] - lo[:, None]) / ppi                    # T[i, j]: group i's outer edge to j's
            dev = np.abs(T[..., None] - leg).min(axis=2)
            ok = (np.triu(np.ones_like(T, bool), 1) & (T <= tmax) & (T >= 2.0) & (dev <= THICK_SNAP_IN)
                  & ((lo[None, :] - hi[:, None]) >= 0.6))
            pairs = []
            for i, j in zip(*np.nonzero(ok)):
                lt = float(leg[np.abs(T[i, j] - leg).argmin()])
                pairs.append((float(dev[i, j]), int(i), int(j), float(lo[i]), float(hi[j]), lt,
                              float(hi[i]), float(lo[j])))
            pairs_of[key] = pairs
        if not pairs:
            continue
        stretches.append((float(u), float(v), pairs))
    # the fill share of every (stretch, pair) core
    if share is None:
        rects, owner = [], []
        for si, (u, v, pairs) in enumerate(stretches):
            for pi, (dev, i, j, s_, e_, lt, ci, cj) in enumerate(pairs):
                rc = (u, ci, v, cj) if axis == "h" else (ci, u, cj, v)
                rects.append(inner(rc, axis, 0.2))
                owner.append((si, pi))
        got_all = ev.rect_share_many("bfill", np.array(rects)) if rects else np.zeros(0)
        got_of = {o: g for o, g in zip(owner, got_all)}
        # a CAVITY wall (Baily's 10" P1D: two tan leaves with air between) has no fill across its middle, but fill
        # hard against BOTH faces: either skin counts as fill (CAVITY_SKIN_PT deep) when both do
        skin_a, skin_b, long_enough = [], [], []
        for si, (u, v, pairs) in enumerate(stretches):
            for pi, (dev, i, j, s_, e_, lt, ci, cj) in enumerate(pairs):
                long_enough.append(True)
                if axis == "h":
                    skin_a.append((u, ci, v, ci + CAVITY_SKIN_PT))
                    skin_b.append((u, cj - CAVITY_SKIN_PT, v, cj))
                else:
                    skin_a.append((ci, u, ci + CAVITY_SKIN_PT, v))
                    skin_b.append((cj - CAVITY_SKIN_PT, u, cj, v))
        if rects:
            ga = ev.rect_share_many("bfill", np.array(skin_a))
            gb = ev.rect_share_many("bfill", np.array(skin_b))
            for o, x, y, ok in zip(owner, ga, gb, long_enough):
                if cavity and ok and x >= BAND_FILL_SHARE and y >= BAND_FILL_SHARE and got_of[o] < BAND_FILL_SHARE:
                    got_of[o] = BAND_FILL_SHARE
    for si, (u, v, pairs) in enumerate(stretches):
        cand = []
        for pi, (dev, i, j, s_, e_, lt, ci, cj) in enumerate(pairs):
            g = got_of[(si, pi)] if share is None else share(u, v, ci, cj)
            if g >= BAND_FILL_SHARE:
                cand.append((dev, i, j, s_, e_, lt))
        used = set()
        for dev, i, j, s_, e_, lt in sorted(cand):
            if i in used or j in used:
                continue
            used.update((i, j))
            raw.append((s_, e_, u, v, lt))
    raw.sort(key=lambda r: (round(r[0], 1), round(r[1], 1), r[2]))
    out: List[List[float]] = []
    for s, e, u, v, lt in raw:
        if out and abs(out[-1][0] - s) < 0.1 and abs(out[-1][1] - e) < 0.1 and abs(u - out[-1][3]) <= 0.1:
            out[-1][3] = v
        else:
            out.append([s, e, u, v, lt])
    return [tuple(x) for x in out]


# ── walls drawn off the axes ───────────────────────────────────────────────

SKEW_MIN_IN = 36.0
SKEW_ANGLE_STEP = 0.25


def skew_bands(skew: Sequence[Tuple[float, float, float, float]], ppi: float, legend_in: Sequence[float],
               ev: Evidence) -> List[Dict[str, Any]]:
    """[{"angle", "quad", "length_pt", "thick_in", "legend_in"}] - walls
    whose faces are NOT axis-aligned (Baily's skewed street facade, 8 degrees):
    black lines of one direction (to SKEW_ANGLE_STEP degrees), turned onto the
    axis and read by bands_legend, with the fill tested along the turned
    band. They are MEASURED but never counted: a skewed piece has no
    axis-aligned rectangle to cite, so the caller lists their length as refused
    and uses `quad` only to close rooms."""
    minlen = SKEW_MIN_IN * ppi
    by: Dict[int, List[Tuple[float, float, float, float]]] = defaultdict(list)
    for x1, y1, x2, y2 in skew:
        ln = math.hypot(x2 - x1, y2 - y1)
        if ln < minlen:
            continue
        ang = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
        if min(ang % 90.0, 90.0 - ang % 90.0) < 1.0:
            continue
        by[int(round(ang / SKEW_ANGLE_STEP))].append((x1, y1, x2, y2))
    out: List[Dict[str, Any]] = []
    for key in sorted(by):
        segs = by[key] + by.get(key + 1, []) + by.get(key - 1, [])
        if len(by[key]) < 2:
            continue
        th = math.radians(key * SKEW_ANGLE_STEP)
        co, si = math.cos(th), math.sin(th)

        def uv(x, y):
            return x * co + y * si, -x * si + y * co
        lines = []
        for x1, y1, x2, y2 in segs:
            (u1, n1), (u2, n2) = uv(x1, y1), uv(x2, y2)
            if abs(n1 - n2) > 0.35:
                continue
            lines.append(((n1 + n2) / 2, min(u1, u2), max(u1, u2)))

        def share(u0, u1, n0, n1):
            us = np.linspace(u0 + 0.5, u1 - 0.5, max(2, int((u1 - u0) / 3.0)))
            ns = np.linspace(n0 + 0.3, n1 - 0.3, 2)
            uu, nn = np.meshgrid(us, ns)
            x, y = uu * co - nn * si, uu * si + nn * co
            return float(ev.share("fill", x, y).mean())
        for n0, n1, u0, u1, lt in bands_legend(lines, ppi, legend_in, ev, "h", share=share):
            quad = [(u0 * co - n0 * si, u0 * si + n0 * co), (u1 * co - n0 * si, u1 * si + n0 * co),
                    (u1 * co - n1 * si, u1 * si + n1 * co), (u0 * co - n1 * si, u0 * si + n1 * co)]
            out.append({"angle": round(key * SKEW_ANGLE_STEP, 2), "quad": quad, "length_pt": u1 - u0,
                        "thick_in": (n1 - n0) / ppi, "legend_in": lt})
    return out


# ── the legend: a type's thickness ─────────────────────────────────────────

_THICK = re.compile(r'^(\d{1,2}(?:\.\d+)?)"$')
LEGEND_ROW_DY = 20.0
LEGEND_REACH_PT = 170.0


_RATING = re.compile(r"^(?:\d(?:\.\d)?HRS?\.?|UNRATED|STUD|STUDS|CONCRETE|CMU|MASONRY|BRICK|BLOCK|METAL|MTL)$", re.I)


def legend_types(boxes: Sequence[tuple], plan_boxes: Sequence[Sequence[float]] = (), in_diamond=None) -> Dict[str, Any]:
    """{"by_tag": {tag: [inches]}, "thicknesses": [inches], "words": [(x, y)]}
    from the sheet's legend: a thickness word (NN") that a rating or a
    material follows on its row (`10" 3HRS`, `PROPOSED 4" UNRATED`, `6" STUD` -
    a dimension string 6" has neither) names the wall type whose word stands to
    its left (within LEGEND_REACH_PT, LEGEND_ROW_DY up or down), the nearest
    row. A tag listed more than once with different thicknesses (Baily's
    P1D: 10", 8" and 6", three assemblies) has all of them: its thickness is
    then not one number. `words` are the legend's own tag words, which are no
    wall on the plan.
    A SET NAMES ITS WALL TYPES AS IT LIKES (2026-12-24): a word of any name (MARK_WORD) on such a row is a type when it is
    printed in the wall-type diamond. `in_diamond(words) -> the word boxes that are`; None: only the usual names."""
    ltr = [b for b in boxes if b[5] == "ltr"]
    thick = []
    for b in ltr:
        m = _THICK.match(b[0])
        if not m:
            continue
        cy = (b[2] + b[4]) / 2
        nxt = sorted((c for c in ltr if abs((c[2] + c[4]) / 2 - cy) <= 3 and 0 <= c[1] - b[3] <= 14),
                     key=lambda c: c[1])
        if nxt and _RATING.match(nxt[0][0]):
            thick.append((float(m.group(1)), (b[2] + b[4]) / 2, b[1]))
    by_tag: Dict[str, List[float]] = defaultdict(list)
    words = []
    rows = []

    def beside(b):
        y = (b[2] + b[4]) / 2
        return sorted((abs(ty - y), t) for t, ty, tl in thick
                      if abs(ty - y) <= LEGEND_ROW_DY and 0 < tl - b[3] <= LEGEND_REACH_PT)
    odd = [b for b in ltr if in_diamond is not None and not is_wall_tag(b[0]) and MARK_WORD.match(norm_tag(b[0])) and beside(b)]
    odd = list(in_diamond(odd)) if odd else []

    def is_tag(b):
        return is_wall_tag(b[0]) or b in odd
    for b in ltr:
        if not is_tag(b):
            continue
        x, y = (b[1] + b[3]) / 2, (b[2] + b[4]) / 2
        cand = beside(b)
        if cand:
            by_tag[norm_tag(b[0])].append(cand[0][1])
            words.append((round(x, 1), round(y, 1)))
            # (the row's own words, left to right: what the legend says this wall is)
            say = sorted((c for c in ltr if c is not b and abs((c[2] + c[4]) / 2 - y) <= 4 and c[1] > b[3] and c[1] - b[3] <= 700),
                         key=lambda c: c[1])
            # (the legend's own description of the type: the words of its column from the tag down to the next tag word, which say
            # "EXT. WALL", "STUCCO" for an outside wall and "INTERIOR WALL" for an inside one)
            nxt_y = min([(c[2] + c[4]) / 2 for c in ltr if is_tag(c) and abs((c[1] + c[3]) / 2 - x) <= 12 and (c[2] + c[4]) / 2 > y + 6] or [y + 40.0])
            desc = " ".join(c[0] for c in sorted((c for c in ltr if y - 6 <= (c[2] + c[4]) / 2 < nxt_y - 4 and x + 10 <= c[1] <= x + 170),
                                                  key=lambda c: ((c[2] + c[4]) // 6, c[1])))
            up = desc.upper()
            rows.append({"tag": norm_tag(b[0]), "thickness_in": cand[0][1], "x": round(x, 1), "y": round(y, 1),
                         "text": " ".join(c[0] for c in say), "describes": desc,
                         "exterior": bool(re.search(r"\bEXT\b|EXTERIOR|STUCCO|OUTSIDE", up)) and "INTERIOR" not in up})
    by_tag = {k: sorted(set(v)) for k, v in by_tag.items()}
    from lib.plan_wall_evidence import legend_words
    return {**legend_words(boxes, rows), "by_tag": dict(sorted(by_tag.items())),
            "thicknesses": sorted({t for v in by_tag.values() for t in v}), "words": words, "rows": rows}


# ── the tags ───────────────────────────────────────────────────────────────

def window_labels(boxes: Sequence[tuple]) -> List[Tuple[float, float, float, str]]:
    """[(x, y, width_in, direction)]: the printed size of every WINDOW (60" x 60", 36" x 60"): an `x` word between two
    inch figures whose second figure (the height) is at most WINDOW_MAX_HEIGHT_IN. Doors print 84" and over."""
    fig = [(b, float(b[0][:-1])) for b in boxes if re.match(r'^\d{1,3}"$', b[0])]
    out = []
    for b in boxes:
        if b[0].lower() != "x":
            continue
        cx, cy = (b[1] + b[3]) / 2, (b[2] + b[4]) / 2
        before, after = None, None
        for f, v in fig:
            if f[5] != b[5]:
                continue
            fx, fy = (f[1] + f[3]) / 2, (f[2] + f[4]) / 2
            if b[5] == "ltr":
                ok_b, ok_a, off = abs(fy - cy) <= 4 and 0 < cx - fx <= 16, abs(fy - cy) <= 4 and 0 < fx - cx <= 16, abs(fx - cx)
            elif b[5] == "btt":
                ok_b, ok_a, off = abs(fx - cx) <= 4 and 0 < fy - cy <= 16, abs(fx - cx) <= 4 and 0 < cy - fy <= 16, abs(fy - cy)
            else:
                ok_b, ok_a, off = abs(fx - cx) <= 4 and 0 < cy - fy <= 16, abs(fx - cx) <= 4 and 0 < fy - cy <= 16, abs(fy - cy)
            if ok_b and (before is None or off < before[0]):
                before = (off, v)
            if ok_a and (after is None or off < after[0]):
                after = (off, v)
        if before and after and after[1] <= WINDOW_MAX_HEIGHT_IN:
            out.append((cx, cy, before[1], b[5]))
    return out


LOOK_FT = 3.0
LOOK_SAMPLES = (0.2, 0.5, 0.8)
LOOK_REACH_PT = 400.0
LOOK_RIM_PT = 3.0


def _top_vote(votes):
    """(label, candidates) for one face. `votes` are (name, x, y, dist). label = (name, x, y) of the winning label;
    candidates = [] normally, or, when the top vote is tied between labels of DIFFERENT names, every tied label (nearest
    first) so the confirm step can tell whether they are all rooms of one apartment (the tie is then harmless: the
    owner is the same whichever is meant) or of several / of a common room (the face's view is ambiguous and gives no
    owner). A tie between the SAME name at different places is not ambiguous: the nearest sighting wins, then x, y.
    The label of a tied face is the nearest candidate, then name, x, y. Nothing here depends on the order of the votes
    or on PYTHONHASHSEED (a set's iteration order followed it, so the same drawing gave another label after a server
    restart)."""
    count = {}
    near = {}
    for name, x, y, dist in votes:
        k = (name, x, y)
        count[k] = count.get(k, 0) + 1
        near[k] = min(dist, near.get(k, dist))
    top = max(count.values())
    tied = sorted((k for k, c in count.items() if c == top), key=lambda k: (near[k], k[0], k[1], k[2]))
    if len({k[0] for k in tied}) > 1:
        return tied[0], tied
    return tied[0], []


def piece_looks(rect, axis, occ, marks, ppi):
    """[lo, hi]: what each long face of a wall piece LOOKS ONTO. Straight out from the face, up to LOOK_FT, stopping at the
    first wall (another wall, stipple, fill); the open space reached is the room whose printed label can be SEEN from it
    (a straight line that crosses no wall), the nearest such label. Each face is [name, x, y] of that label, or [] when it
    looks onto a wall, onto nothing, or onto space no printed label can see. Several samples along the piece vote."""
    x0, y0, x1, y1 = rect
    horiz = axis == "h"
    a0, a1 = (x0, x1) if horiz else (y0, y1)
    faces = ((y0, -1.0), (y1, 1.0)) if horiz else ((x0, -1.0), (x1, 1.0))
    reach = LOOK_FT * 12.0 * ppi
    s = occ.s
    out = []
    for c, sign in faces:
        votes = []
        for f in LOOK_SAMPLES:
            along = a0 + (a1 - a0) * f
            hit = False
            free_at = None
            d = 1.0
            while d <= reach:
                px, py = (along, c + sign * d) if horiz else (c + sign * d, along)
                r, cc = occ.cell(px, py)
                if not (0 <= r < occ.h and 0 <= cc < occ.w):
                    hit = True
                    break
                if occ.a[r, cc]:
                    if d <= LOOK_RIM_PT:               # the wall's own rim (the raster rounds a cell or two out)
                        d += 1.0
                        continue
                    hit = True
                    break
                if free_at is None and d >= 2.0:
                    free_at = (px, py)
                d += 1.0
            if hit or free_at is None:
                continue
            best = None
            for name, mx, my in marks:
                dist = math.hypot(mx - free_at[0], my - free_at[1])
                if dist > LOOK_REACH_PT or (best is not None and dist >= best[0]):
                    continue
                n = max(2, int(dist / 2.0))
                xs = np.linspace(free_at[0], mx, n)
                ys = np.linspace(free_at[1], my, n)
                rr = ((ys - occ.y0) * s).astype(int)
                cs = ((xs - occ.x0) * s).astype(int)
                if rr.min() < 0 or cs.min() < 0 or rr.max() >= occ.h or cs.max() >= occ.w:
                    continue
                if occ.a[rr, cs].any():
                    continue
                best = (dist, name, mx, my)
            if best is not None:
                votes.append((best[1], round(best[2], 1), round(best[3], 1), best[0]))
        if votes:
            top, cands = _top_vote(votes)
            out.append(list(top) + ([[list(c) for c in cands]] if cands else []))
        else:
            out.append([])
    return out


OPEN_AIR_FT = 10.0


def piece_open_air(rect, axis, occ, ppi, looks):
    """[lo, hi]: True for a long face that looks onto NO printed room (see piece_looks) and onto clear space for OPEN_FT feet
    or off the drawn plan: a facade, a courtyard wall. A closet, a chase or a shaft face meets a wall within a few feet."""
    x0, y0, x1, y1 = rect
    horiz = axis == "h"
    a0, a1 = (x0, x1) if horiz else (y0, y1)
    faces = ((y0, -1.0), (y1, 1.0)) if horiz else ((x0, -1.0), (x1, 1.0))
    reach = OPEN_AIR_FT * 12.0 * ppi
    out = []
    for (c, sign), lk in zip(faces, looks):
        if lk:
            out.append(False)
            continue
        clear = 0
        for f in LOOK_SAMPLES:
            along = a0 + (a1 - a0) * f
            d, ok = LOOK_RIM_PT + 5.0, True        # (past the wall's own rim: the raster rounds it out a few points)
            while d <= reach:
                px, py = (along, c + sign * d) if horiz else (c + sign * d, along)
                r, cc = occ.cell(px, py)
                if not (0 <= r < occ.h and 0 <= cc < occ.w):
                    break
                if occ.a[r, cc]:
                    ok = False
                    break
                d += 2.0
            clear += ok
        out.append(clear >= 2)
    return out


def in_window(rect: Sequence[float], labels: Sequence[Tuple[float, float, float, str]], ppi: float) -> bool:
    """True when the centre of `rect` is inside a printed window's opening (mark_windows' test)."""
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    for lx, ly, width_in, d in labels:
        along, across = (abs(cy - ly), abs(cx - lx)) if d != "ltr" else (abs(cx - lx), abs(cy - ly))
        if across <= WINDOW_ACROSS_PT and along <= width_in * ppi / 2 + 10.0:
            return True
    return False


#: a wall piece of a PAINTED set that is this much covered by the set's core (stud / masonry) paint is a wall body: a window
#: label standing near it does not make it a window (a window opening has no core paint in it)
PAINTED_WALL_SHARE = 0.5


def mark_windows(walls: Sequence[Dict[str, Any]], labels: Sequence[Tuple[float, float, float, str]], ppi: float,
                 painted: Any = None) -> int:
    """Give every wall whose EVERY piece sits inside a window opening the status WINDOW. A piece is in one when its
    centre is within the window's half width (plus a jamb) along the label's own direction and within 30 pt across.
    A wall with any piece outside every window is left alone (a wall is never half a window). -> how many."""
    n = 0
    for w in walls:
        if not w.get("pieces") or w.get("thick_in", 99) >= WINDOW_MAX_THICK_IN:
            continue
        inside = True
        for p in w["pieces"]:
            cx, cy = (p[0] + p[2]) / 2, (p[1] + p[3]) / 2
            hit = False
            for lx, ly, width_in, d in labels:
                vert = d != "ltr"
                along, across = (abs(cy - ly), abs(cx - lx)) if vert else (abs(cx - lx), abs(cy - ly))
                if across <= WINDOW_ACROSS_PT and along <= width_in * ppi / 2 + 10.0:
                    hit = True
                    break
            if not hit:
                inside = False
                break
        if inside and painted is not None and w.get("pieces"):
            from shapely.geometry import Polygon as _Pg
            tot = cov = 0.0
            for k_, p in enumerate(w["pieces"]):
                q = _Pg(w["quads"][k_]) if w.get("quads") else _Pg([(p[0], p[1]), (p[2], p[1]), (p[2], p[3]), (p[0], p[3])])
                tot += q.area
                cov += q.intersection(painted).area
            if tot > 0 and cov / tot >= PAINTED_WALL_SHARE:
                inside = False
        if inside:
            w["_window"] = True
            n += 1
    return n


#: a legend swatch stands this far left of its row's wall-type word (Baily: swatch 5..85, tag word about 110)
LEGEND_SWATCH_REACH_PT = 130.0
LEGEND_SWATCH_ROW_DY = 25.0


def drop_legend_swatches(walls: List[Dict[str, Any]], legend_words: Sequence[Tuple[float, float]]) -> int:
    """Remove, IN PLACE, every wall whose pieces all sit in the legend's swatch column: the little wall drawings
    beside each row of the wall-type legend (a red box beside "PROPOSED 6" 2HRS FIRE RATED") are the legend's
    pictures of a wall, never a wall of the building. A swatch is left of a legend row's own type word (the words
    `legend_types` read: a tag with a thickness and a rating on its row). -> how many were removed."""
    def in_legend(p):
        cx, cy = (p[0] + p[2]) / 2, (p[1] + p[3]) / 2
        return any(0 < wx - cx <= LEGEND_SWATCH_REACH_PT and abs(wy - cy) <= LEGEND_SWATCH_ROW_DY for wx, wy in legend_words)
    keep = [w for w in walls if not (w.get("pieces") and all(in_legend(p) for p in w["pieces"]))]
    n = len(walls) - len(keep)
    walls[:] = keep
    return n


def apartment_marks(boxes: Sequence[tuple], bbox: Sequence[float]) -> List[Dict[str, Any]]:
    """The apartment names printed on the plan: [{name, names, x, y}]. A name is a word like 2B, or the typical sheet's
    5A,6A,7A, within 70 pt of a # word (the table's APT 2A has none) and inside the drawing's own box (the Light & Air table lists "APT 2A" too,
    beside the drawing, and is not a place)."""
    apt = [b for b in boxes if b[0] == "#"]
    words = [b for b in boxes if APT_WORD.match(str(b[0]).upper())]
    area = [b for b in boxes if APT_AREA_WORD.match(str(b[0]).upper())]

    def near(group, cx, cy, reach):
        return any(math.hypot((a[1] + a[3]) / 2 - cx, (a[2] + a[4]) / 2 - cy) <= reach for a in group)

    out = []
    for b in boxes:
        text = str(b[0])
        glued = text.startswith("#")                       # "#12C": the hash is written against the name
        text = text[1:] if glued else text
        if not text or not APT_TAG.match(text.upper()):
            continue
        cx, cy = (b[1] + b[3]) / 2, (b[2] + b[4]) / 2
        if not (bbox[0] <= cx <= bbox[2] and bbox[1] <= cy <= bbox[3]):
            continue
        if not glued and not near(apt, cx, cy, 70):
            continue
        names = [n.strip() for n in text.upper().split(",")]
        if any(_apt_floor(n) is None for n in names):
            continue
        # A BARE NUMBER can be a room number, an area figure, a dimension or a column. It is an apartment only when the #
        # is written directly before it AND an apartment word beside it or an area line UNDER it proves it; a number with
        # the area unit after it on its own line is the area
        if any(_bare(n) for n in names):
            line = lambda a: abs((a[2] + a[4]) / 2 - cy) <= APT_LINE_DY        # noqa: E731
            hash_before = glued or any(line(a) and 0 <= b[1] - a[3] <= APT_HASH_GAP_PT for a in apt)
            is_area = any(line(a) and 0 <= a[1] - b[3] <= APT_HASH_GAP_PT * 2 for a in area)
            under = any(APT_LINE_DY < (a[2] + a[4]) / 2 - cy <= APT_AREA_REACH_PT and abs((a[1] + a[3]) / 2 - cx) <= 120
                        for a in area)
            if not hash_before or is_area or not (near(words, cx, cy, APT_PROOF_REACH_PT) or under):
                continue
        out.append({"name": names[0], "names": names, "x": round(cx, 1), "y": round(cy, 1)})
    return out


def diamond_box(group: Sequence[Tuple[float, ...]], fallback: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    """The box of the DIAMOND in a group of connected strokes: the 45-degree sides only. A drawing that crosses the diamond (a
    bathtub's outline, a fixture's arcs) joins the group by touching it and stretches the box of every stroke (17 x 23 for a
    13 x 13 diamond), which puts the four corners - where the leader starts - in the wrong places."""
    sides = [q for q in group if q[4] == 1]
    if len(sides) < 4:
        return fallback
    xs = [v for q in sides for v in (q[0], q[2])]
    ys = [v for q in sides for v in (q[1], q[3])]
    b = (min(xs), min(ys), max(xs), max(ys))
    if b[2] - b[0] < 8 or b[3] - b[1] < 8:
        return fallback
    return b


#: a leader turns at most this many times, and its next stroke starts within this many points of where the last one ends
ELBOW_STROKES_MAX, ELBOW_JOIN_PT = 3, 0.6


def elbow(ld: Sequence[float], turns: Dict[Tuple[int, int], List[Tuple[float, float, float, float]]]
          ) -> List[Tuple[float, float, float, float]]:
    """A LEADER WITH AN ELBOW (2026-12-24): the strokes it goes on in past its first, each starting where the last ended and
    not turning back (an arrowhead's do). On a drawing with no layers a wall's line may start at that same place, so it is
    followed only while exactly ONE stroke goes on, and lib.plan_walls_ink.walls_its_leaders_reach takes it only for a
    leader whose first stroke reaches no wall."""
    out: List[Tuple[float, float, float, float]] = []
    last = tuple(ld)
    for _n in range(ELBOW_STROKES_MAX):
        bx, by = last[2], last[3]
        on = set()
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for q in turns.get((round(bx) + i, round(by) + j), ()):
                    a, b = (q[:2], q[2:]) if math.dist(q[:2], (bx, by)) <= math.dist(q[2:], (bx, by)) else (q[2:], q[:2])
                    n0, n1 = math.dist(last[:2], last[2:]), math.dist(a, b)
                    if math.dist(a, (bx, by)) > ELBOW_JOIN_PT or n1 < 1.0 or n0 <= 0:
                        continue
                    if ((bx - last[0]) * (b[0] - a[0]) + (by - last[1]) * (b[1] - a[1])) / (n0 * n1) < -0.25:
                        continue
                    on.add((*a, *b))
        if len(on) != 1:
            break
        last = on.pop()
        out.append(last)
    return out


def _drawing_of(boxes: Sequence[Sequence[float]]):
    """tag -> the number of the drawing it belongs to: the first whose bounds hold it, else the first one of its leaders ends
    in (2026-12-24: a tag printed in the margin beside a plan stands outside the drawing's bounds, and names its wall all
    the same). None: no drawing's."""
    def at(x: float, y: float) -> Optional[int]:
        return next((k for k, b in enumerate(boxes) if b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)

    def of(t: Dict[str, Any]) -> Optional[int]:
        k = at(t["x"], t["y"])
        lds = ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or [])
        for ld in lds if k is None else ():
            for s in [ld, *(t.get("elbows") or {}).get(tuple(ld), ())]:
                k = at(s[2], s[3]) if k is None else k
        return k
    return of


#: a curve this long (points, end to end) is no rounded corner of a diamond
SWING_MIN_PT = 8.0


def is_swing(ld: Sequence[float], more: Sequence[Sequence[float]]) -> bool:
    """Is a line and what follows it a curve drawn as short strokes: each about as long as the last and turning the same
    way by less than 45 degrees, three times running."""
    chain = [tuple(ld)] + [tuple(m) for m in more]
    if len(chain) < 4:
        return False
    turn = []
    for a, b in zip(chain, chain[1:]):
        u, w = (a[2] - a[0], a[3] - a[1]), (b[2] - b[0], b[3] - b[1])
        n0, n1 = math.hypot(*u), math.hypot(*w)
        if not 0.5 <= n1 / n0 <= 2.0:
            return False
        turn.append(math.degrees(math.atan2(u[0] * w[1] - u[1] * w[0], u[0] * w[0] + u[1] * w[1])))
    return all(1.0 < abs(t) < 45.0 for t in turn) and len({t > 0 for t in turn}) == 1


def in_diamonds(page, words: Sequence[tuple]) -> List[tuple]:
    """The words of `words` that stand in the wall-type diamond."""
    at = read_tags(page, words, {norm_tag(b[0]) for b in words})
    return [b for b in words if any(t["box"][0] <= (b[1] + b[3]) / 2 <= t["box"][2] and t["box"][1] <= (b[2] + b[4]) / 2 <= t["box"][3]
                                    for t in at)]


def read_tags(page, boxes: Sequence[tuple], known: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """[{"text", "x", "y", "box", "leader", "end"}] as plan_walls.read_tags
    gives them, from geometry alone: a wall-type word with four black
    diagonal strokes round it (the diamond), and the leader - the longest
    black straight stroke, at any angle, that starts at one of the diamond's corners and
    ends outside it. A word with no diamond (the oval window tag W1) is no
    wall tag. `known`: the names the sheet's own legend gives its wall types, whatever they are."""
    known = set(known)
    words = [b for b in boxes if b[5] == "ltr" and (is_wall_tag(b[0]) or norm_tag(b[0]) in known)]
    if not words:
        return []
    from scipy.spatial import cKDTree
    diag, axial = [], []
    curve_ends: List[Tuple[float, float]] = []
    for d in page.drawings:
        c = d.get("colour")
        if d.get("filled") or not c or max(c) > DARK:
            continue
        for it in d["items"]:
            if it[0] == "c" and math.dist(it[1], it[-1]) > SWING_MIN_PT:
                curve_ends += [tuple(it[1]), tuple(it[-1])]
            if it[0] != "l":
                continue
            (x1, y1), (x2, y2) = it[1], it[2]
            dx, dy = abs(x2 - x1), abs(y2 - y1)
            if dx > 2 and dy > 2 and abs(dx - dy) < 0.15 * max(dx, dy) and max(dx, dy) < 40:
                diag.append((x1, y1, x2, y2, 1))
            elif max(dx, dy) <= 6 and (dx >= 0.1 or dy >= 0.1):
                diag.append((x1, y1, x2, y2, 0))        # a rounded corner's arc piece: joins the diagonals
            elif (dx < 0.1) != (dy < 0.1) and max(dx, dy) > 1:
                axial.append((x1, y1, x2, y2))
            # A LEADER IS READ AT ANY ANGLE (2026-12-24): any line leaving a corner of the diamond (its own sides end inside
            # its box and are none)
            if dx >= 0.1 and dy >= 0.1 and max(dx, dy) > 6:
                axial.append((x1, y1, x2, y2))
    if not diag:
        return []
    # what a leader may turn into past its first stroke (its own strokes only: read by its ends)
    turns: Dict[Tuple[int, int], List[Tuple[float, float, float, float]]] = defaultdict(list)
    for q in sorted(set(axial) | {q[:4] for q in diag}):
        for pt in {(round(q[0]), round(q[1])), (round(q[2]), round(q[3]))}:
            turns[pt].append(q)
    D = np.array(diag, dtype=float)
    mid = np.c_[(D[:, 0] + D[:, 2]) / 2, (D[:, 1] + D[:, 3]) / 2]
    dtree = cKDTree(mid)
    A = np.array(axial, dtype=float).reshape(-1, 4)
    ends = np.vstack([A[:, :2], A[:, 2:]]) if len(A) else np.zeros((0, 2))
    etree = cKDTree(ends) if len(ends) else None
    out = []
    for b in words:
        cx, cy = (b[1] + b[3]) / 2, (b[2] + b[4]) / 2
        idx = dtree.query_ball_point([cx, cy], 16.0, p=np.inf)
        near = [diag[i] for i in idx]
        if sum(q[4] for q in near) < 4:
            continue
        parent = list(range(len(near)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        ends_ix = defaultdict(list)
        for i, q in enumerate(near):
            for pt in ((q[0], q[1]), (q[2], q[3])):
                ends_ix[(round(pt[0]), round(pt[1]))].append(i)
        for (kx, ky), ids in ends_ix.items():
            for ddx in (-1, 0, 1):
                for ddy in (-1, 0, 1):
                    for j in ends_ix.get((kx + ddx, ky + ddy), ()):
                        parent[find(j)] = find(ids[0])
        groups = defaultdict(list)
        for i in range(len(near)):
            groups[find(i)].append(near[i])
        best = None
        for g in groups.values():
            xs = [v for q in g for v in (q[0], q[2])]
            ys = [v for q in g for v in (q[1], q[3])]
            box = (min(xs), min(ys), max(xs), max(ys))
            if sum(q[4] for q in g) >= 4 and box[2] - box[0] >= 8 and box[3] - box[1] >= 8 \
                    and box[0] - 1 <= cx <= box[2] + 1 and box[1] - 1 <= cy <= box[3] + 1:
                box = diamond_box(g, box)
                if best is None or (box[2] - box[0]) < (best[2] - best[0]):
                    best = box
        if best is None:
            continue
        box = best
        mx, my = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        corners = [(mx, box[1]), (mx, box[3]), (box[0], my), (box[2], my)]
        leader = end = None
        ranked = []
        if etree is not None:
            hit = set()
            for vx, vy in corners:
                for k in etree.query_ball_point([vx, vy], 1.0, p=np.inf):
                    hit.add(k)
            n = len(A)
            # EVERY LEADER (2026-12-23): the longest line leaving the diamond in each direction from each corner, longest
            # first, ties by place - never by the order they are drawn in (lib.plan_walls_ink.walls_its_leaders_reach names every
            # wall a leader reaches)
            per: Dict[Tuple[int, int, int], Tuple[float, Tuple[float, float, float, float]]] = {}
            for k in hit:
                i, first = (k, True) if k < n else (k - n, False)
                x1, y1, x2, y2 = (float(z) for z in A[i])
                (px, py), (qx, qy) = ((x1, y1), (x2, y2)) if first else ((x2, y2), (x1, y1))
                if box[0] - 1 <= qx <= box[2] + 1 and box[1] - 1 <= qy <= box[3] + 1:
                    continue
                c_ = min(range(4), key=lambda j: (abs(px - corners[j][0]) + abs(py - corners[j][1]), j))
                key = (c_, (qx > px) - (qx < px) if abs(qx - px) >= 0.1 else 0,
                       (qy > py) - (qy < py) if abs(qy - py) >= 0.1 else 0)
                ln = abs(qx - px) + abs(qy - py)
                ld = (px, py, qx, qy)
                pl = tuple(round(z, 2) for z in ld)
                if key not in per or (ln, pl) > (per[key][0], tuple(round(z, 2) for z in per[key][1])):
                    per[key] = (ln, ld)
            ranked = [ld for _ln, ld in sorted(per.values(), key=lambda v: (-round(v[0], 3), tuple(round(z, 2) for z in v[1])))]
            # A DOOR'S LEAF IS NO LEADER (2026-12-24): a line that leaves the diamond where a door's swing also ends (a curve, or
            # one drawn as a chain of short strokes) is the leaf, however exactly it meets the diamond's corner
            swing = [ld[:2] for ld in ranked if is_swing(ld, elbow(ld, turns))] + [
                p for p in curve_ends if any(math.dist(p, ld[:2]) <= 1.0 for ld in ranked)]
            ranked = [ld for ld in ranked if not any(math.dist(ld[:2], p) <= 1.0 for p in swing)]
            if ranked:
                leader, end = ranked[0], (ranked[0][2], ranked[0][3])
        elbows = {ld: more for ld in ranked for more in [elbow(ld, turns)] if more}
        out.append({"text": norm_tag(b[0]), "x": mx, "y": my, "box": box, "leader": leader, "end": end,
                    "others": ranked[1:], **({"elbows": elbows} if elbows else {})})
    out.sort(key=lambda t: (round(t["y"], 1), round(t["x"], 1)))
    return out


# ── one plan ───────────────────────────────────────────────────────────────

UNPROVEN = "unproven"
#: a piece drawn INSIDE a window opening (a frame, jamb or sill line): not a wall, never counted, never asked about
WINDOW = "window"
WINDOW_WHY = "part of a window opening (a window frame or jamb is drawn here), not a wall"
#: a printed opening size is a window, not a door, when its HEIGHT is at most this (doors print 80 to 96)
WINDOW_MAX_HEIGHT_IN = 72.0
#: a window's jamb blocks are drawn as thick as the exterior wall they sit in (Baily: 10" to 13")
WINDOW_MAX_THICK_IN = 14.0
#: how far across the wall the printed size can stand from the frame it sizes (the label sits in the room, the frame in the wall)
WINDOW_ACROSS_PT = 60.0
#: the across extent (each side of the label) of a window's span kept for the picture
WINDOW_SPAN_ACROSS_PT = 40.0
#: an apartment's printed name: THE rule of lib.plan_wall_confirm, never a second pattern
from lib.plan_wall_confirm import APARTMENT_NAME as APT_TAG, apartment_floor as _apt_floor, is_bare_number as _bare  # noqa: E402
#: a bare apartment number ("101") is proven by an apartment word or an area line this near it
APT_PROOF_REACH_PT = 70.0
APT_AREA_REACH_PT = 40.0
#: one printed line: words whose centres are this near in height; the # stands at most this far before its number
APT_LINE_DY = 6.0
APT_HASH_GAP_PT = 15.0
APT_WORD = re.compile(r"^(?:APT\.?|APARTMENT|UNIT|D\.?U\.?)#?$")
APT_AREA_WORD = re.compile(r"^(?:SQ\.?|SQFT\.?|SQ\.FT\.?|S\.F\.|SF)$")
#: a wall is proven when at least this share of its length has a matched room beside it
PROOF_SHARE = 0.9
#: a drawing this much covered by images has its walls in pixels
RASTER_SHARE = 0.5
SAMPLE_IN = 6.0


def is_unlayered(page) -> bool:
    """True when NO path on the page carries a layer name: the drawing was
    printed without layers. A page with layers - 588 Boyland's roof plan has
    layers and no wall layer - is the layered reader's, never this one's."""
    return all(not d.get("layer") for d in page.drawings)


def _occluders(page, boxes, bbox):
    """Rectangles that hide what is drawn under them: every printed word, and every small
    white-filled box (a dimension's background)."""
    out = [(b[1], b[2], b[3], b[4]) for b in boxes]
    for d in page.drawings:
        c = d.get("colour")
        if d.get("filled") and c and min(c) >= 250:
            r = d["rect"]
            if r[2] - r[0] <= 60 and r[3] - r[1] <= 60:
                out.append(tuple(r))
    return [r for r in out if bbox[0] <= r[0] <= bbox[2] and bbox[1] <= r[1] <= bbox[3]]


OCCLUDED_CLOSE_PT = 9.0     # a wall hidden under an annotation is taken as continuing over this much


def _close_under_annotations(grid, occluders) -> None:
    """Where a printed word or a dimension's white box lies over a wall it hides the wall's fill and
    breaks its faces. The barrier is closed across such a gap - only INSIDE the annotation's own box -
    so a wall that runs under a label is one wall."""
    from scipy import ndimage
    occ = np.zeros_like(grid.a)
    for x0, y0, x1, y1 in occluders:
        r0, c0 = grid.cell(x0, y0)
        r1, c1 = grid.cell(x1, y1)
        occ[max(r0, 0):max(r1 + 1, 0), max(c0, 0):max(c1 + 1, 0)] = True
    rad = int(math.ceil(OCCLUDED_CLOSE_PT * grid.s))
    k = 2 * rad + 1
    dil = ndimage.maximum_filter1d(ndimage.maximum_filter1d(grid.a, k, axis=0), k, axis=1)
    clo = ndimage.minimum_filter1d(ndimage.minimum_filter1d(dil, k, axis=0), k, axis=1)
    grid.a |= clo & occ


def _concrete_outlines(faces, ev):
    """Segments (p, q, width) of the face lines that run along grey stipple."""
    segs = []
    for ax, ls in faces.items():
        for c, a, b in ls:
            rc = (a, c - 3.0, b, c + 3.0) if ax == "h" else (c - 3.0, a, c + 3.0, b)
            if ev.rect_share("dots", rc) >= 0.45:
                segs.append((((c, a), (c, b)) if ax == "v" else ((a, c), (b, c)))[0:2] + (0.3,))
    return segs


def _dimension_proof(w: Dict[str, Any], dims, ppi: float):
    """The agreeing dimension strings, chained tick to tick, that span this wall
    run end to end (lib.plan_walls_dims), or None."""
    xs = [r[0] for r in w["pieces"]] + [r[2] for r in w["pieces"]]
    ys = [r[1] for r in w["pieces"]] + [r[3] for r in w["pieces"]]
    if w["axis"] == "h":
        s, e, c = min(xs), max(xs), (min(ys) + max(ys)) / 2
    else:
        s, e, c = min(ys), max(ys), (min(xs) + max(xs)) / 2
    return pwd.chain_proves(dims, w["axis"], c, s, e, ppi)


def _region_note(w: Dict[str, Any], ppi: float, grid, regions) -> str:
    """Which matched room(s) stand beside this wall: 'LIVING ROOM' or, for a closed space that holds
    several printed areas and was matched on their sum, 'combined: LIVING ROOM + KITCHENETTE'."""
    best, hits = None, Counter()
    for rect in w["pieces"]:
        x0, y0, x1, y1 = rect
        horiz = (x1 - x0) >= (y1 - y0)
        t = (y1 - y0) if horiz else (x1 - x0)
        a, b = (x0, x1) if horiz else (y0, y1)
        c = (y0 + y1) / 2 if horiz else (x0 + x1) / 2
        n = max(1, int(math.ceil((b - a) / (SAMPLE_IN * ppi))))
        for k in range(n):
            m = a + (k + 0.5) * (b - a) / n
            for sgn in (-1, 1):
                off = c + sgn * (t / 2 + 2.0)
                r, cc = grid.cell(m, off) if horiz else grid.cell(off, m)
                for i, rg in enumerate(regions):
                    r0, r1, c0, c1 = rg["box"]
                    if r0 <= r < r1 and c0 <= cc < c1 and rg["mask"][r - r0, cc - c0]:
                        hits[i] += 1
    if not hits:
        return ""
    names = []
    for i, _n in hits.most_common():
        nm = regions[i]["names"]
        label = (" + ".join(dict.fromkeys(nm)) if len(nm) > 1 else nm[0])
        names.append(("combined: " + label) if len(nm) > 1 else label)
        if len(names) == 2:
            break
    return "; ".join(names)


def _proof_share(w: Dict[str, Any], ppi: float, grid, mask) -> float:
    """Of a wall's length, the share with a matched room beside it: sampled
    every SAMPLE_IN along each piece, two points past each face."""
    tot = hit = 0
    for rect in w["pieces"]:
        x0, y0, x1, y1 = rect
        horiz = (x1 - x0) >= (y1 - y0)
        t = (y1 - y0) if horiz else (x1 - x0)
        a, b = (x0, x1) if horiz else (y0, y1)
        c = (y0 + y1) / 2 if horiz else (x0 + x1) / 2
        n = max(1, int(math.ceil((b - a) / (SAMPLE_IN * ppi))))
        for k in range(n):
            m = a + (k + 0.5) * (b - a) / n
            tot += 1
            for sgn in (-1, 1):
                off = c + sgn * (t / 2 + 2.0)
                r, cc = grid.cell(m, off) if horiz else grid.cell(off, m)
                if 0 <= r < grid.h and 0 <= cc < grid.w and mask[r, cc]:
                    hit += 1
                    break
    return hit / tot if tot else 0.0


def retotal(out: Dict[str, Any]) -> None:
    """The result's totals from its walls: feet by type, untyped, ambiguous, unproven; for a painted set also the feet by
    thickness (what a wall with no type still tells the takeoff) and the stubs. Called again after a type is inferred."""
    from lib import plan_walls as pw
    from lib.plan_walls import TYPED, UNTYPED, AMBIGUOUS
    by_type: Counter = Counter()
    out["untyped_lf"] = out["ambiguous_lf"] = out["unproven_lf"] = 0.0
    for w in out["walls"]:
        lf = pw.wall_lf(w)                 # THE wall's length: with what it carries from column faces
        if w["status"] == TYPED:
            by_type[w["type"]] += lf
        elif w["status"] == UNTYPED:
            out["untyped_lf"] += lf
        elif w["status"] == AMBIGUOUS:
            out["ambiguous_lf"] += lf
        elif w["status"] == UNPROVEN:
            out["unproven_lf"] += lf
    out["by_type"] = {k: round(by_type[k], 2) for k in sorted(by_type)}
    for kk in ("untyped_lf", "ambiguous_lf", "unproven_lf"):
        out[kk] = round(out[kk], 2)
    out["figures"] = pw.figures(out["by_type"], out["untyped_lf"], out["ambiguous_lf"])
    if any(w.get("proof_by") for w in out["walls"]):
        from lib import plan_walls_ink as pink
        out["by_thickness"] = pink.by_thickness(out["walls"], out.get("legend") or {})
        st = [w for w in out["walls"] if w.get("stub") and w["status"] != "window"]
        out["stubs"] = {"count": len(st), "lf": round(sum(w["lf"] for w in st), 2), "included_in_totals": True,
                        "rule": f"a painted body shorter than {pink.STUB_MAX_IN:g} inches (a pier between windows, a closet return, a corner) "
                                "is a wall of its own length and is inside every total above; it is only never asked about"}


#: a pair of lines drawn at a legend thickness is a wall's two faces only when it runs at least this many thicknesses
DOUBLE_LINE_RATIO = 3.0


def double_lines_lf(lines: Dict[str, Sequence[Tuple[float, float, float]]], ppi: float, legend_in: Sequence[float]) -> float:
    """The feet of plain DOUBLE LINES as far apart as a legend's wall is thick, with nothing drawn between them: what a
    drawing whose walls are not filled shows. Each line is one face of one pair (nearest first). It is said beside a
    refusal, "about": never a wall's length."""
    lf = 0.0
    for ax in ("h", "v"):
        runs: List[List[float]] = []
        for c, a, b in sorted(lines.get(ax) or [], key=lambda q: (round(q[0], 1), q[1])):
            if runs and abs(runs[-1][0] - c) < 0.15 and a <= runs[-1][2] + 0.5:
                runs[-1][2] = max(runs[-1][2], b)
            else:
                runs.append([c, a, b])
        taken: Dict[int, List[Tuple[float, float]]] = defaultdict(list)
        cand = []
        for i, (c, a, b) in enumerate(runs):
            for j in range(i + 1, len(runs)):
                t = runs[j][0] - c
                if t > (max(legend_in) + 0.5) * ppi:
                    break
                ov = min(b, runs[j][2]) - max(a, runs[j][1])
                if t > 0 and ov >= DOUBLE_LINE_RATIO * t and any(abs(t / ppi - x) <= 0.5 for x in legend_in):
                    cand.append((t, i, j, max(a, runs[j][1]), min(b, runs[j][2])))
        for t, i, j, lo, hi in sorted(cand):
            free = [(lo, hi)]
            for x0, x1 in taken[i] + taken[j]:
                free = [(p, q) for f0, f1 in free for p, q in ((f0, min(f1, x0)), (max(f0, x1), f1)) if q > p]
            for p, q in free:
                if q - p >= DOUBLE_LINE_RATIO * t:
                    taken[i].append((p, q))
                    taken[j].append((p, q))
                    lf += (q - p) / ppi / 12
    return round(lf, 1)


def concrete_not_read(page, bbox: Sequence[float], ppi: float, walls: Sequence[Dict[str, Any]],
                      columns: Sequence[Dict[str, Any]], thick_max_in: float) -> List[Any]:
    """The concrete bodies (a grey fill carrying the dots) of a wall's form that no wall and no column of this drawing holds:
    a ring of concrete painted as one shape. What is left of each once the counted walls and columns are taken off."""
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union
    from lib import plan_walls_ink as pink
    marks = pink.stipple_marks(page)
    if not len(marks):
        return []
    grey = [s["poly"] for s in pink.fill_shapes(page, bbox)
            if s["colour"][0] == s["colour"][1] == s["colour"][2] and 150 <= s["colour"][0] <= 235
            and bbox[0] <= (s["rect"][0] + s["rect"][2]) / 2 <= bbox[2] and bbox[1] <= (s["rect"][1] + s["rect"][3]) / 2 <= bbox[3]
            and pink._stippled(s["poly"], marks)]
    if not grey:
        return []
    have = [Polygon(q) for w in walls for q in w.get("quads") or []]
    have += [box(*q) for w in walls if not w.get("quads") for q in w["pieces"]] + [box(*c["rect"]) for c in columns if c.get("rect")]
    left = [g.difference(unary_union(have).buffer(1.0)) for g in grey] if have else grey
    left = [p for g in left for p in (g.geoms if hasattr(g, "geoms") else [g]) if p.geom_type == "Polygon" and not p.is_empty]
    return pink.wall_form_bodies(left, ppi, thick_max_in)


CONCRETE_WHY = "a concrete body (grey with the concrete's dots) drawn as one shape that is not a plain rectangle: not measured"


#: A TAG THAT POINTS AT A SOLID STRIP NO ROW HOLDS (2026-12-25: a parapet drawn in solid dark strips) names it with its feet
SOLID_WHY = "drawn as a solid strip that was not read as a wall: in no figure"
#: a strip's thickness (inches) runs from STRIP_IN to this much over the legend's thickest wall, and two strips of one body touch
SOLID_OVER_IN, SOLID_TOUCH_PT, SOLID_WHITE = 6.0, 1.0, 235


FIGURE_WHY = ("its band runs through a printed room-area figure, where a rail or a fixture is drawn too: tagged, but not measured as a "
              "wall")


def _shares(a: Sequence[float], b: Sequence[float]) -> bool:
    """Do two boxes cover half of the first?"""
    x, y = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return x > 0 and y > 0 and x * y >= 0.5 * (a[2] - a[0]) * (a[3] - a[1])


def _goes_on(q: Sequence[float], b: Sequence[float], axis: str) -> bool:
    """Is a strip `b` drawn along inside the band of the wall piece `q`, over it or up to its end?"""
    i, j = (0, 1) if axis == "h" else (1, 0)
    return b[j] >= q[j] - 1.0 and b[j + 2] <= q[j + 2] + 1.0 and b[i] <= q[i + 2] + 3.0 and b[i + 2] >= q[i] - 3.0 \
        and b[i + 2] - b[i] > b[j + 2] - b[j]


def tagged_solids(page, bbox: Sequence[float], ppi: float, walls: Sequence[Dict[str, Any]], left: Sequence[tuple],
                  legend_in: Sequence[float]) -> List[Tuple[List[Any], float, List[Any]]]:
    """[(the strips, their feet, the tags' entries)]: every solid filled strip as thick as a wall that a leader of a tag which
    reaches no wall ends in, with the strips of its colour and thickness that touch it. `left`: (the tag's entry, its leaders'
    ends). What a wall's row holds of it is not told again, nor a strip that lies along a row's face (a layer of that wall)."""
    from shapely.geometry import Point, box
    from shapely.ops import unary_union
    from lib.plan_walls_ink import fill_shapes, _thickness_pt
    if not left:
        return []
    held = unary_union([box(*q) for w in walls for q in w["pieces"]]) if walls else None
    near = held.buffer(SOLID_TOUCH_PT, cap_style=3, join_style=2) if walls else None
    strips, seen = [], set()
    for s in fill_shapes(page, bbox):
        g = s["poly"]
        k = (s["colour"], tuple(round(z) for z in g.bounds), round(g.area))
        if k in seen or min(s["colour"]) >= SOLID_WHITE:
            continue
        seen.add(k)
        h = g.length / 2
        t = _thickness_pt(g) if len(g.interiors) else (h - math.sqrt(max(0.0, h * h - 4 * g.area))) / 2
        if t <= 0 or not 3.0 <= t / ppi <= max(legend_in) + SOLID_OVER_IN or g.area / t < 2 * t:
            continue
        free = g.area
        if held is not None:
            free = g.difference(held).area
            if free < 0.5 * g.area or g.boundary.intersection(near).length > 0.5 * g.area / t:
                continue
        strips.append((g, t, s["colour"], free))
    out, used = [], {}
    for u, ends in left:
        hit = [i for i, (g, _t, _c, _f) in enumerate(strips) if any(g.distance(Point(*e)) <= 1.5 for e in ends)]
        if not hit:
            continue
        n = next((used[i] for i in hit if i in used), None)
        if n is None:
            n, body, todo = len(out), [], list(hit[:1])
            while todo:
                i = todo.pop()
                if i in used:
                    continue
                used[i] = n
                body.append(i)
                todo += [j for j, (g, t, c, _f) in enumerate(strips) if j not in used and c == strips[i][2]
                         and abs(t - strips[i][1]) <= 1.0 * ppi and g.distance(strips[i][0]) <= SOLID_TOUCH_PT]
            out.append((body, []))
        out[n][1].append(u)
    return [([strips[i][0] for i in body], sum(strips[i][3] / strips[i][1] for i in body) / ppi / 12, us) for body, us in out]


def name_what_is_left(page, out: Dict[str, Any], v, ppi: float, legend_in: Sequence[float], tags: Sequence[Dict[str, Any]]) -> None:
    """EVERY WALL BODY RECOGNISED IS COUNTED OR NAMED (2026-12-24), on one drawing with no layers: concrete no wall holds is a
    line with its feet, and a tag whose leader ends in it says so; a drawing with no wall at all is refused by name, with
    the feet of its double lines and its concrete and the tags drawn in it."""
    from shapely.geometry import Point
    bbox = v.drawing_bbox
    mine = [w for w in out["walls"] if _inside(w["pieces"][0], bbox)]
    bodies = concrete_not_read(page, bbox, ppi, mine, [c for c in out["columns"] if c.get("rect") and _inside(c["rect"], bbox)],
                               max(legend_in) + 2.0)
    lfs = []
    for g in bodies:
        h, a = g.length / 2, g.area
        lfs.append(a / max((h - math.sqrt(max(0.0, h * h - 4 * a))) / 2, 1e-6) / ppi / 12)
    if bodies:
        out.setdefault("not_measured", []).append({
            "what": "concrete, not measured", "why": CONCRETE_WHY, "lf": round(sum(lfs), 2), "n": len(bodies),
            "places": [[round(float(z), 1) for z in g.bounds] for g in bodies], "viewport": v.title})
        for u in out["unattached"]:
            t = next((t for t in tags if t["text"] == u["text"] and round(t["x"], 1) == u["x"] and round(t["y"], 1) == u["y"]), None)
            lds = ([t["leader"]] if t and t.get("leader") else []) + list((t or {}).get("others") or [])
            if any(g.distance(Point(float(ld[2]), float(ld[3]))) <= 1.5 for ld in lds for g in bodies):
                u["why"] = "the wall it reaches is " + CONCRETE_WHY
    ends = []
    for u in out["unattached"]:
        t = next((t for t in tags if t["text"] == u["text"] and round(t["x"], 1) == u["x"] and round(t["y"], 1) == u["y"]), None)
        if t and "reaches no wall" in str(u.get("why")) and bbox[0] <= t["x"] <= bbox[2] and bbox[1] <= t["y"] <= bbox[3]:
            lds = ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or [])
            ends.append((u, [(float(z[2]), float(z[3])) for z in lds + [e for ld in lds for e in (t.get("elbows") or {}).get(tuple(ld), ())]]))
    solids = tagged_solids(page, bbox, ppi, mine, ends, legend_in)
    for gs, ft_, us in solids:
        said_, bx = sorted({u["text"] for u in us}), [tuple(float(z) for z in g.bounds) for g in gs]
        # (a wall read there and left out because a room's figure stands in its band is said to be that, never "a solid strip")
        thru = all(any("room-area figure" in str(n.get("why")) and n.get("viewport") == v.title and _shares(b, n["rect"]) for n in out["not_walls"])
                   for b in bx)
        what, why = ("tagged, a room's figure in it", FIGURE_WHY) if thru else ("tagged, drawn solid", SOLID_WHY)
        out.setdefault("not_measured", []).append({
            "what": what, "why": why, "lf": round(ft_, 2), "n": len(gs), "tags": said_,
            "places": [[round(z, 1) for z in b] for b in bx], "viewport": v.title})
        for u in us:
            u["why"] = f"the wall it reaches is not measured: {why}" if thru else "the wall it reaches is " + why
        for w in mine:
            # the end of it that WAS read: a tag does reach this wall
            if w["status"] == "untyped" and not w.get("tags") and len(gs) == 1 and any(_goes_on(q, bx[0], w["axis"]) for q in w["pieces"]):
                w["why"] = f"a tag {' or '.join(said_)} names the wall it is an end of, and the rest of that wall is not measured: type not chosen"
    if mine or any(_same_box(r["bbox"], bbox) for r in out["refused_viewports"]):
        return
    lines, _skew = dark_lines(page, bbox)
    ft = double_lines_lf(lines, ppi, legend_in) if (out.get("legend") or {}).get("source") == "legend" else 0.0
    said = []
    if ft:
        said.append(f"its walls are drawn as unfilled double lines (about {ft:g} ft of line pairs as far apart as a wall of the legend is thick)")
    if solids:
        said.append(f"{sum(f for _g, f, _u in solids):.1f} ft of tagged wall is drawn as solid strips that were not read as walls")
    if bodies:
        said.append(f"{sum(lfs):.1f} ft of concrete is drawn as one shape that is not a plain rectangle")
    out["refused_viewports"].append({
        "title": v.title, "bbox": [round(float(z), 1) for z in bbox], "wall_line_paper_pt": 0.0, "lf": round(ft, 1),
        "why": ("; ".join(said) + ": not measured") if said else
               "no wall could be read in this drawing: no filled wall body, and no two lines as far apart as a wall of the legend is thick"})


def _inside(r: Sequence[float], bbox: Sequence[float]) -> bool:
    return bbox[0] <= (r[0] + r[2]) / 2 <= bbox[2] and bbox[1] <= (r[1] + r[3]) / 2 <= bbox[3]


def _same_box(a: Sequence[float], b: Sequence[float]) -> bool:
    return all(abs(x - y) < 1.0 for x, y in zip(a, b))


def floor_walls(page, *, scale_sheet=None, space=None, widest_door_in: Optional[float] = None,
                legend_thickest_in: Optional[float] = None, _debug: Optional[dict] = None) -> Dict[str, Any]:
    """plan_walls.floor_walls' answer for a plan with no wall layer (see the
    module note): the same keys, plus "source": "unlayered", "legend",
    "oracle" and "unproven_lf". Each wall is typed / untyped / ambiguous as
    the layered reader says, or UNPROVEN: measured, but no printed room
    beside it matched its printed area (its why says so)."""
    from lib import plan_scale, plan_walls as pw
    from lib.plan_walls import Piece, TYPED, UNTYPED, AMBIGUOUS
    from lib import plan_walls_rooms as rooms

    out: Dict[str, Any] = {"refusal": None, "viewports": [], "walls": [], "by_type": {},
                           "untyped_lf": 0.0, "ambiguous_lf": 0.0, "unproven_lf": 0.0, "tags": [],
                           "unattached": [], "short_pieces": [], "refused_viewports": [],
                           "off_viewport_pt": 0.0, "source": "unlayered", "legend": {}, "oracle": [],
                           "skewed": [], "shaft_marks": [], "columns": [], "not_walls": [], "window_openings": []}
    sheet = scale_sheet if scale_sheet is not None else plan_scale.read_sheet(page)
    boxes = page.directed_word_boxes
    out["shaft_marks"] = [{"name": b[0], "x": round((b[1] + b[3]) / 2, 1), "y": round((b[2] + b[4]) / 2, 1)}
                          for b in boxes if b[5] == "ltr" and SHAFT_WORD.match(str(b[0]))]
    plan_boxes = [v.drawing_bbox for v in sheet.viewports]
    legend = legend_types(boxes, plan_boxes, lambda words: in_diamonds(page, words))
    if legend["thicknesses"]:
        legend["source"] = "legend"
        legend_in = legend["thicknesses"]
    else:
        # no legend on THIS sheet (Legion prints its assemblies on A-400, keyed by UL design, not by tag):
        # any thickness in a plausible wall range may be a wall - the FILL between the faces and the
        # room proof still have to hold. Said on the result, and on every row.
        legend["source"] = "drawn"
        if not rooms.printed_rooms(boxes)["labels"]:
            out["legend"] = legend
            out["refusal"] = "no wall legend on this sheet and no printed room areas to prove a wall's thickness by"
            return out
        legend_in = [x / 2 for x in range(int(DRAWN_RANGE_IN[0] * 2), int(DRAWN_RANGE_IN[1] * 2) + 1)]
    out["legend"] = legend
    legend_at = legend["words"]
    tags = [t for t in read_tags(page, boxes, legend["by_tag"])
            if not any(abs(t["x"] - lx) < 6 and abs(t["y"] - ly) < 6 for lx, ly in legend_at)]
    out["tags"] = [{"text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1)} for t in tags]
    claimed = set()
    in_drawing = _drawing_of([v.drawing_bbox for v in sheet.viewports])
    all_lines = None
    for k, v in enumerate(sheet.viewports):
        bbox = v.drawing_bbox
        cover = image_cover(page, bbox)          # first: a scale would not help a drawing whose walls are pixels
        if cover >= RASTER_SHARE:
            out["refused_viewports"].append({
                "title": v.title, "bbox": [round(z, 1) for z in bbox], "wall_line_paper_pt": 0.0, "picture": True,
                "why": f"this drawing is a raster image ({cover:.0%} of it is picture): its walls are pixels, "
                       "not lines, so no wall face can be measured from it"})
            continue
        if not v.verified or not v.pt_per_in:
            out["refused_viewports"].append({
                "title": v.title, "bbox": [round(z, 1) for z in bbox],
                "why": "scale not verified: " + (v.refusal or "no verified scale"),
                "wall_line_paper_pt": 0.0})
            continue
        ppi = v.pt_per_in
        ev = read_evidence(page, bbox)
        lines, skew = dark_lines(page, bbox)
        # TWO READINGS. The ROOMS are closed (and proven) by the first: the black-faced bands whose fill the render shows,
        # exactly as before. The WALLS that are counted are the second's: the same, plus what the render loses (a fill a
        # point wide under its black faces: read from the paths that paint it, a cavity wall's two leaves, the walls
        # drawn as grey strips). Closing rooms with the second moved rooms that matched to within 2% off it (a cavity
        # wall's air gap is inside the room as the sheet prints it), so it does not.
        ev0 = copy.copy(ev)
        ev0.bfill = ev0.fill
        faces = face_lines(lines, ev0, ppi, max(legend_in) + THICK_SNAP_IN)
        base = []
        for ax in ("h", "v"):
            for s, e, a, b, lt in bands_legend(faces[ax], ppi, legend_in, ev0, ax):
                base.append(Piece(ax, s, e, a, b, vp=k))
        # CONCRETE: the stair, elevator and shear walls the architectural sheet draws as stippled bodies (no black face
        # lines of the kind the bands need), and the columns it draws the same way. The walls are read as pieces; the
        # columns never are (they are listed in out["columns"]).
        cwalls, ccols = split_concrete(concrete_bodies(page, bbox), ppi, legend_in) if CONCRETE else ([], [])
        old_cols_k = []
        # (a stippled sill or head inside a printed window's opening is the window's, not a concrete wall)
        wl0 = window_labels(boxes)
        cwalls = [q for q in cwalls if not in_window(q.rect(), wl0, ppi)]
        for q in cwalls:
            q.vp = k
        base = base + merge_new(base, cwalls)
        pieces = base
        full = base
        if EXTENDED:
            faces_x = face_lines(lines, ev, ppi, max(legend_in) + THICK_SNAP_IN)
            full = []
            for ax in ("h", "v"):
                for s, e, a, b, lt in bands_legend(faces_x[ax], ppi, legend_in, ev, ax, cavity=True):
                    full.append(Piece(ax, s, e, a, b, vp=k))
            full += merge_new(full, heavy_pieces(page, bbox, ppi, legend_in, ev, k))
            if STRIP_FACES:
                full += merge_new(full, strip_pieces(page, bbox, ppi, legend_in, ev, k))
            full += merge_new(full, cwalls)
        paper = sum(p.length for p in pieces)
        out["viewports"].append({"title": v.title, "scale": v.scale_text, "verified": bool(v.verified),
                                 "refusal": v.refusal, "wall_line_paper_pt": round(paper, 1),
                                 "bbox": [round(float(z), 1) for z in bbox]})
        ink = None
        if INK:
            # WALLS PAINTED IN ANY COLOUR (2026-12-24): read by their paint whether or not the bands above found one
            from lib import plan_walls_ink as pink
            ink = pink.read_viewport(page, bbox, ppi, legend, boxes,
                                     [t for ti, t in enumerate(tags) if ti not in claimed and in_drawing(t) == k],
                                     v.title, legend_in)
        if not pieces and ink is None:
            # nothing read here: its tags are listed, and name_what_is_left refuses the drawing by name below
            for ti, t in enumerate(tags):
                if ti not in claimed and in_drawing(t) == k:
                    claimed.add(ti)
                    out["unattached"].append({"text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1),
                                              "why": "no wall could be read in this drawing"})
            continue
        grid = rooms.Grid(bbox)
        for p in pieces:
            grid.rect(p.rect())
        sk = skew_bands(skew, ppi, legend_in, ev)
        grid.polys([q["quad"] for q in sk])
        if sk:
            out["skewed"].append({
                "viewport": v.title, "walls": len(sk),
                "lf": round(sum(abs(q["length_pt"]) for q in sk) / ppi / 12, 2),
                "angles": sorted({q["angle"] for q in sk}),
                "why": "faces drawn off the axes: measured to close rooms, never counted"})
        br2 = rooms.bridges(pieces, ppi, grid, rooms.DOORWAY_MAX_IN)     # the relaxed reading's (see below)
        br = rooms.bridges(pieces, ppi, grid, rooms.DOORWAY_MAX_IN, labels=rooms.opening_labels(boxes),
                          occluders=_occluders(page, boxes, bbox))
        if CORNER_DOORS:
            taken = [((a0, c0 - t / 2, a1, c1 + t / 2) if ax == "h" else (c0 - t / 2, a0, c1 + t / 2, a1))
                     for ax, a0, a1, c0, c1, t in br]
            br = br + rooms.perp_bridges(pieces, ppi, grid, rooms.opening_labels(boxes), taken=taken)
        openings = [((a0, c0 - t / 2, a1, c1 + t / 2) if ax == "h" else (c0 - t / 2, a0, c1 + t / 2, a1))
                    for ax, a0, a1, c0, c1, t in br]
        # (the rooms above were closed by the base pieces; from here on, the walls that are COUNTED)
        pieces = dedupe_pieces(full, ppi) if EXTENDED else full
        if CONCRETE and cwalls:
            pieces = concrete_first(pieces, cwalls)
        if CONCRETE:
            pieces, col_drop = drop_columns(pieces, ccols)
            # (only those standing in the plan: the wall pieces' extent, plus a margin - not the sheet's legend and notes)
            ex = [min(q.rect()[0] for q in pieces) - 60, min(q.rect()[1] for q in pieces) - 60,
                  max(q.rect()[2] for q in pieces) + 60, max(q.rect()[3] for q in pieces) + 60] if pieces else bbox
            ccols = [c_ for c_ in ccols if ex[0] <= c_[0] and c_[2] <= ex[2] and ex[1] <= c_[1] and c_[3] <= ex[3]]
            old_cols = [{"rect": [round(z, 1) for z in c_], "viewport": v.title,
                         "why": "a stippled concrete body too short to be a wall run: a column or pier, not wall length"}
                        for c_ in ccols]
            out["columns"] += old_cols
            old_cols_k = old_cols
            out["columns_dropped"] = out.get("columns_dropped", 0) + len(col_drop)
        faces = {ax: list(faces[ax]) + list(faces_x[ax]) for ax in ("h", "v")} if EXTENDED else faces
        # a stub about as long as it is thick (a door jamb's return, a column, a post) is not a wall run: it joins the
        # run it stands in, or is reported as a short piece, and carries no length of its own
        if LABEL_RULE:
            pr_ = rooms.printed_rooms(boxes)
            pieces, thru = drop_through_labels(pieces, [q.at for q in pr_["oracle"] + pr_["single"]])
            out["not_walls"] += [{"axis": q.axis, "rect": [round(z, 1) for z in q.rect()], "viewport": v.title,
                                  "why": "its band runs through a printed room-area figure: a rail or a fixture drawn "
                                         "under the label, not a wall"} for q in thru]
        stub = STUB_RATIO if EXTENDED else 1.0
        short = [p for p in pieces if p.length < stub * p.t]
        pieces = [p for p in pieces if p.length >= stub * p.t]
        for p in pieces:
            p.jamb = False
        run_of, joints = pw.join_runs(pieces, ppi, openings, faces, max(legend_in) + pw.THICK_MARGIN_IN,
                                      rooms.DOORWAY_MAX_IN)
        ends, short = pw.absorb_short(short, pieces, run_of, ppi)
        out["short_pieces"] += [{"axis": q.axis, "rect": [round(z, 1) for z in q.rect()],
                                 "length_in": round(q.length / ppi, 1)} for q in short]
        tags_on: Dict[int, List[str]] = defaultdict(list)
        for ti, t in enumerate(tags):
            if ink is not None:
                if in_drawing(t) == k:
                    claimed.add(ti)
                continue
            if ti in claimed:
                continue
            if in_drawing(t) != k:
                continue
            claimed.add(ti)
            i, how = pw.attach(t, pieces)
            if i is None:
                out["unattached"].append({"text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1),
                                          "why": how})
                continue
            want = legend["by_tag"].get(t["text"])
            got = pieces[i].t / ppi
            if want and not any(abs(got - w) <= THICK_SNAP_IN + 0.25 for w in want):
                out["unattached"].append({
                    "text": t["text"], "x": round(t["x"], 1), "y": round(t["y"], 1),
                    "why": f"the legend gives {t['text']} as {'/'.join(f'{w:g}' for w in want)}\" and the wall "
                           f"it reaches measures {got:.1f}\""})
                continue
            tags_on[i].append(t["text"])
        runs: Dict[int, List[int]] = defaultdict(list)
        for i, r in enumerate(run_of):
            runs[r].append(i)
        walls = []
        if SKEW_WALLS and EXTENDED:
            walls += skew_walls(turned_bands(page, skew, ppi, legend_in, k), ppi, v.title)
        if EXTENDED:
            for r in list(runs):
                if len(runs[r]) == 1 and pieces[runs[r][0]].length < ALONE_STUB_RATIO * pieces[runs[r][0]].t:
                    out["short_pieces"].append({"axis": pieces[runs[r][0]].axis,
                                                "rect": [round(z, 1) for z in pieces[runs[r][0]].rect()],
                                                "length_in": round(pieces[runs[r][0]].length / ppi, 1)})
                    del runs[r]
        for r in sorted(runs, key=lambda r: (pieces[runs[r][0]].axis, round(pieces[runs[r][0]].c, 1),
                                             min(pieces[i].a for i in runs[r]))):
            for part, types in pw.split_types(runs[r], pieces, joints, tags_on):
                walls.append(pw._wall(part, types, pieces, joints, ends, ppi, v, space, tags_on))
        old_walls = walls
        if ink is not None:
            walls = ink["walls"]
            out["unattached"] += ink["unattached"]
            # (the painted reading lists its own columns: the stippled bodies the old reading listed are the same bodies, and
            # its bounding boxes of turned ones read as slivers beside the walls)
            for c_ in old_cols_k:
                if c_ in out["columns"]:
                    out["columns"].remove(c_)
            out["columns"] += ink["columns"]
        else:
            out.setdefault("not_measured", []).extend(short_concrete(old_cols_k, walls, legend_in, ppi, v.title))
        # the proof: printed rooms closed by these walls
        # the fill itself closes a room too (a window's jamb, a skewed wall's body): added AFTER the
        # doorways are found, so a jamb cap beside a gap does not hide the gap
        grid.mask(ev.fill, ev.x0, ev.y0, PPP)
        # the faces themselves: a concrete pier's outline closes a room though its stipple is sparse
        # ONLY the outlines of concrete (stippled) bodies: a face line with tile grid, a fixture or a
        # text underline beside it is not a wall and must not carve a room up
        grid.segs(_concrete_outlines(faces, ev))
        _close_under_annotations(grid, _occluders(page, boxes, bbox))
        pen = pen_width(page, bbox)
        seal = {"segments": [], "items": []}
        if SEAL:
            from lib import plan_walls_seal as pseal
            from lib import plan_doors as _pd
            seal = pseal.seal_segments(page.drawings, [q.rect() for q in pieces], ppi, _pd.opening_size_labels(boxes))
        meas = rooms.measure(boxes, grid, br, ppi, extra_segments=seal["segments"], grow_pt=pen / 2)
        meas["pen_pt"] = pen
        # a second reading, called RELAXED: every gap a free end faces is bridged whether or not a size
        # label stands beside it. Its rooms must match their printed areas to the same 2%.
        meas2 = rooms.measure(boxes, grid, br2, ppi, extra_segments=seal["segments"], grow_pt=pen / 2)
        for ra, rb in zip(meas["rooms"], meas2["rooms"]):
            if ra["status"] != "matched" and rb["status"] == "matched":
                ra.update({k: rb[k] for k in ("status", "area", "diff_pct", "why", "group")})
                ra["closure"] = "relaxed"
        meas["relaxed_mask"] = meas2["matched_mask"] | meas2["once_mask"]
        meas["relaxed_twice_mask"] = meas2["matched_mask"]
        if _debug is not None:
            _debug.update(grid=grid, br=br, br2=br2, seal=seal, meas=meas, pieces=pieces, ppi=ppi, bbox=bbox, faces=faces, ev=ev, sk=sk, boxes=boxes)
        dimset = pwd.read_dimensions(page, boxes, ppi, bbox)
        wl = window_labels(boxes)
        painted_u = None
        if ink is not None:
            from shapely.ops import unary_union as _uu
            _pp = [s_["poly"].buffer(0) for s_ in ink["tr"]["inside"] if s_["colour"] in ink["paint"]["core"]]
            painted_u = _uu(_pp) if _pp else None
        mark_windows(walls, wl, ppi, painted=painted_u)
        # every printed window is an OPENING IN A WALL LINE: its span along the wall, for the picture (an outside wall's blue
        # runs through it) - never a wall, never counted
        for lx, ly, width_in, dirn in wl:
            if not (bbox[0] <= lx <= bbox[2] and bbox[1] <= ly <= bbox[3]):
                continue
            half = width_in * ppi / 2
            r_ = ([lx - half, ly - WINDOW_SPAN_ACROSS_PT, lx + half, ly + WINDOW_SPAN_ACROSS_PT] if dirn == "ltr"
                  else [lx - WINDOW_SPAN_ACROSS_PT, ly - half, lx + WINDOW_SPAN_ACROSS_PT, ly + half])
            out["window_openings"].append({"rect": [round(z, 1) for z in r_], "width_in": width_in, "viewport": v.title})
        occ = copy.copy(grid)
        occ.a = grid.a.copy()
        if ink is not None:
            occ.a[:] = False
            grid_q = []
            for w_ in walls:
                for k_, r_ in enumerate(w_["pieces"]):
                    if w_.get("quads"):
                        grid_q.append(w_["quads"][k_])
                    else:
                        occ.rect(r_)
            occ.polys(grid_q)
            for c_ in ink["columns"]:
                occ.rect(c_["rect"])
        else:
            for p_ in pieces:
                occ.rect(p_.rect())
        marks = [(str(m["name"] or ""), float(m["at"][0]), float(m["at"][1])) for m in meas["rooms"] if m.get("at")]
        marks += [(m["name"], m["x"], m["y"]) for m in out["shaft_marks"]]
        for w in walls:
            if not w.get("quads"):
                w["looks"] = [piece_looks(q, w["axis"], occ, marks, ppi) for q in w["pieces"]]
                w["open_air"] = [piece_open_air(q, w["axis"], occ, ppi, lk) for q, lk in zip(w["pieces"], w["looks"])]
        drop_legend_swatches(walls, legend.get("words") or [])
        out["oracle"].append({"viewport": v.title, "rooms": meas["rooms"], "apartments": apartment_marks(boxes, bbox),
                              "pt_per_in": round(ppi, 4),
                              "dimensions": {"strings": len(dimset["dims"]),
                                             "agree": sum(1 for d in dimset["dims"] if d["agrees"])}})
        for w in walls:
            if w.pop("_window", False):
                w["status"], w["why"], w["proof_by"], w["proof_share"] = WINDOW, WINDOW_WHY, None, 0.0
                w["viewport"] = v.title
                continue
            if ink is not None:
                # PAINTED SET: the wall is proven by its paint; the printed rooms are a second check, kept beside it
                w["viewport"] = v.title
                if not w.get("quads") and w["kind"] != "leftover":
                    s2 = _proof_share(w, ppi, grid, meas["matched_mask"] | meas["once_mask"])
                    w["room_check"] = round(s2, 3)
                continue
            share = _proof_share(w, ppi, grid, meas["matched_mask"])
            w["proof_by"] = "rooms printed twice" if share >= PROOF_SHARE else None
            if share < PROOF_SHARE:
                share1 = _proof_share(w, ppi, grid, meas["matched_mask"] | meas["once_mask"])
                if share1 >= PROOF_SHARE:
                    share, w["proof_by"] = share1, "rooms printed once"
                else:
                    share = max(share, share1)
            if share < PROOF_SHARE:
                share2 = _proof_share(w, ppi, grid, meas["relaxed_mask"])
                if share2 >= PROOF_SHARE:
                    share = share2
                    w["proof_by"] = ("rooms printed twice (relaxed closure)"
                                     if _proof_share(w, ppi, grid, meas["relaxed_twice_mask"]) >= PROOF_SHARE
                                     else "rooms printed once (relaxed closure)")
            if share >= PROOF_SHARE and w.get("proof_by") and w["proof_by"].startswith("rooms"):
                note = _region_note(w, ppi, grid, meas["regions"] + meas2["regions"])
                if note:
                    w["proof_by"] += f" ({note})"
            w["proof_share"] = round(share, 3)
            w["viewport"] = v.title
            if share < PROOF_SHARE:
                texts = _dimension_proof(w, dimset["dims"], ppi)
                if texts:
                    w["proof_by"] = "printed dimensions: " + " + ".join(texts)
                    w["proof_share"] = 1.0
                    continue
            if share < PROOF_SHARE:
                w["measured_status"], w["measured_type"] = w["status"], w.get("type")
                w["status"] = UNPROVEN
                w["why"] = ("no room with a printed area that the walls reproduce borders this wall"
                            if share == 0 else
                            f"only {share:.0%} of this wall's length borders a room whose printed area the "
                            "walls reproduce within 2%")
        for w in walls:
            ts = legend["by_tag"].get(w.get("type") or "")
            if ts and len(ts) > 1:
                w["type_note"] = (f"{w['type']} is listed in the legend {len(ts)} times with different thicknesses "
                                  f"({', '.join(f'{t:g}' for t in ts)}\"): its thickness and assembly are refused as "
                                  "ambiguous; the length is measured")
        if ink is not None:
            from lib import plan_walls_ink as pink
            pink.finalize(walls, ink["leftovers"], ppi)
            out.setdefault("not_measured", []).extend(ink["not_measured"])
            pink.infer_same_line(walls, ppi, near_tags=[(norm_tag(t_["text"]), t_["x"], t_["y"]) for t_ in out["tags"]
                                                        if is_wall_tag(t_["text"]) or norm_tag(t_["text"]) in legend["by_tag"]],
                                 legend_in=legend["by_tag"])
            out.setdefault("types_taken_back", []).extend(pink.guess_among_the_tagged([walls]))
            out["types_taken_back"].extend(pink.enforce_inference_rules(walls, legend))
            acc = pink.accounting(ink, walls, ppi)
            out["touching_overlap_ft"] = round(out.get("touching_overlap_ft", 0.0) + pink.touching_overlap_ft(walls, ppi), 2)
            out.setdefault("paint", []).append({"viewport": v.title, "account": acc,
                                                "core": sorted(ink["paint"]["core"]), "concrete": sorted(ink["paint"]["concrete"]),
                                                "finish": sorted(ink["paint"]["finish"]),
                                                "leftovers": ink["leftovers"], "corner_pieces": ink["corner_pieces"]})
            # a pair of lines the old reading traced that carries no wall paint is not a wall: listed, never proven
            from shapely.geometry import Polygon as _P
            from shapely.ops import unary_union as _u
            cores = ink["paint"]["core"]
            pp = [s_["poly"] for s_ in ink["tr"]["inside"] if s_["colour"] in cores]
            pu = _u([q.buffer(1.0) for q in pp]) if pp else None
            for w_ in old_walls:
                for k_, r_ in enumerate(w_["pieces"]):
                    q_ = _P(w_["quads"][k_]) if w_.get("quads") else _P([(r_[0], r_[1]), (r_[2], r_[1]), (r_[2], r_[3]), (r_[0], r_[3])])
                    if q_.area > 0 and (pu is None or q_.intersection(pu).area / q_.area < 0.1) and w_.get("lf", 0) * 12 >= 6:
                        out["not_walls"].append({"axis": w_["axis"], "rect": [round(z, 1) for z in r_], "viewport": v.title,
                                                 "lf": round(w_["lf"], 2),
                                                 "why": "a pair of lines the drawing's faces make that carries no wall paint "
                                                        "between them: a grating, a shaft outline, a rail, a counter, not a wall"})
        elif FIXTURE_RULE:
            walls, fixtures = drop_fixtures(walls, [q for w_ in walls if w_["status"] == WINDOW for q in w_["pieces"]] + list(ccols))
            out["not_walls"] += [{"axis": w_["axis"], "rect": [min(r[0] for r in w_["pieces"]), min(r[1] for r in w_["pieces"]),
                                                              max(r[2] for r in w_["pieces"]), max(r[3] for r in w_["pieces"])],
                                  "viewport": v.title, "lf": w_["lf"],
                                  "why": "a short thin piece that touches no wall, window or column and that no room "
                                         "or dimension proves: a counter, a fixture or a chase edge, not a wall"}
                                 for w_ in fixtures]
        out["walls"] += walls
    for v in sheet.viewports:
        if v.verified and v.pt_per_in:
            name_what_is_left(page, out, v, v.pt_per_in, legend_in, tags)
    retotal(out)
    out["types_on_plan"] = sorted({t["text"] for t in tags if t["text"]})
    for i, w in enumerate(out["walls"], 1):
        w["id"] = i
    # where each tag's leaders run (lib.plan_wall_gate.facts)
    undone = {(u["text"], u["x"], u["y"]) for u in out["unattached"]}
    by_tag = legend.get("by_tag") or {}
    from lib.plan_walls_ink import norm_tag_text
    out["leaders"] = []
    for t in tags:
        me = {"tag": t["text"], "x": t["x"], "y": t["y"], "state":
              "unattached" if (t["text"], round(t["x"], 1), round(t["y"], 1)) in undone else
              "unknown" if by_tag and t["text"] not in by_tag and norm_tag_text(t["text"]) not in by_tag else "named"}
        lds = ([t["leader"]] if t.get("leader") else []) + list(t.get("others") or [])
        out["leaders"] += [dict(me, segs=[tuple(ld)] + [tuple(z) for z in (t.get("elbows") or {}).get(tuple(ld), ())]) for ld in lds]
        if not lds:
            out["leaders"].append(dict(me, segs=[], box=tuple(t["box"])))
    return out
