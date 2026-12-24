"""What is DRAWN on a plan sheet at a column's size, and which drawing of the sheet it stands in. For lib.plan_columns_by_mark.

Everything here is judged by the ink on the paper, never by how the PDF grouped it: speckle drawn as one path or as two hundred,
a fill drawn as one polygon, as triangles, as a thick stroke or together with every other fill of the sheet reads the same.

  collect   one pass over the page: every closed outline (rectangle, circle, any other closed shape), every short mark (speckle),
            hatch strokes, and a picture of what is filled
  shapes    the outlines that could be a column, with the ink found INSIDE each; then every filled or speckled patch of a column's
            size that no outline accounts for
  views     the separate drawings of one sheet, by their own printed titles and the white space between them
  scales    every scale the sheet prints, in every spelling

Pure: a PlanPage in, rows out.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from statistics import median
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_structural_concrete as SC

#: the sides a column can have, in inches: the smallest, and the largest the schedule's own size reader takes
SIDE_MIN_IN, SIDE_MAX_IN = 6.0, 96.0
#: a plain outline is looked at as a column only within these (a filled, speckled or scheduled one within the whole range)
PLAIN_MAX_IN, PLAIN_ASPECT = 60.0, 5.0
#: with no scale, on paper (pt): a plain outline, and a filled or speckled one
PLAIN_MIN_PT, PLAIN_MAX_PT, INKED_MAX_PT = 4.0, 90.0, 290.0
SPECKLE_PT = 3.0
WHITE_MIN = 250.0
RASTER = 1.5                      # picture elements per point in the picture of what is filled
COVER_MIN = 0.6                   # this much of an outline's inside filled: it is a filled outline
THICK_PT = 3.0                    # a stroke this wide is a filled bar, not a line
SHADE_PT = 75.0                   # a fill thicker than this (twice its area over its perimeter) shades an area; it fills no column
HATCH_MIN = 3


# ══════════════════════════════════════════════════════════════════════════
# one pass over the page
# ══════════════════════════════════════════════════════════════════════════

def _strokes(items: Sequence[tuple]) -> List[list]:
    """The connected runs of one path."""
    runs: List[list] = []
    end = None
    for it in items:
        if it[0] not in ("l", "c"):
            continue
        if end is None or math.dist(it[1], end) > SC.CLOSE_PT:
            runs.append([])
        runs[-1].append(it)
        end = it[-1]
    return runs


def _box_of(run: list) -> Tuple[float, float, float, float]:
    xs = [p[0] for it in run for p in it[1:]]
    ys = [p[1] for it in run for p in it[1:]]
    return min(xs), min(ys), max(xs), max(ys)


def _size(b) -> Tuple[float, float]:
    return b[2] - b[0], b[3] - b[1]


def _samples(run: list) -> Tuple[list, list, bool]:
    vertices, samples, curved = [], [], False
    for it in run:
        vertices.append((float(it[1][0]), float(it[1][1])))
        if it[0] == "l":
            samples += [vertices[-1], ((it[1][0] + it[2][0]) / 2.0, (it[1][1] + it[2][1]) / 2.0)]
        else:
            curved = True
            for k in range(8):
                t = k / 8.0
                w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
                samples.append(tuple(sum(w[i] * it[i + 1][a] for i in range(4)) for a in (0, 1)))
    return vertices, samples, curved


class Ink:
    """The page's ink, read once. `outlines` closed runs; `bits` short marks (x, y, w, h); `filled` a picture (rows, columns)."""

    def __init__(self, page):
        from PIL import Image, ImageDraw
        self.page = page
        self.outlines: List[dict] = []
        self.triangles: List[tuple] = []
        bits: List[tuple] = []
        hatch: List[tuple] = []
        pale: List[list] = []
        size = (int(page.width * RASTER) + 2, int(page.height * RASTER) + 2)
        img = Image.new("L", size, 0)
        pen = ImageDraw.Draw(img)
        words = [((b[1] + b[3]) / 2, (b[2] + b[4]) / 2) for b in page.directed_word_boxes]
        for d in page.drawings:
            stroked = d.get("width") is not None
            lum = SC._lum(d.get("colour"))
            outlined = stroked and lum < SC.UNDERLAY_MIN
            inside = d.get("fill_colour", d.get("colour"))
            # a fill with no colour of its own is a pattern: ink. Inside a dark outline any tone but white is a fill
            tone = SC._lum(inside) if inside else 0.0
            filled = bool(d.get("filled"))
            body = filled and (tone < SC.UNDERLAY_MIN or outlined and tone < WHITE_MIN)
            if filled and tone >= WHITE_MIN and not outlined:
                r = d["rect"]                                          # the white behind a word leaves its column a filled one
                if any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for x, y in words):
                    continue
                for run in _strokes(d["items"]):                       # a white mask over what was drawn before it
                    pts = _samples(run)[1]
                    if len(pts) >= 3:
                        pen.polygon([(x * RASTER, y * RASTER) for x, y in pts], fill=0)
                continue
            if filled and not (body or outlined):
                pale += [run for run in _strokes(d["items"]) if len(run) > 1 and 3.0 <= max(_size(_box_of(run))) <= INKED_MAX_PT]
            if not (body or outlined):
                continue
            runs = _strokes(d["items"])
            fills = []
            for run in runs:
                b = _box_of(run)
                w, h = _size(b)
                if max(w, h) <= SPECKLE_PT:
                    if body and len(run) > 1:                          # a sliver of a fill drawn in strips
                        pts = [p for it in run for p in it[1:]]
                        fills.append((SC.area(pts), pts, b))
                    bits.append(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, w, h))
                    continue
                if len(run) == 1 and run[0][0] == "l":
                    if not body:
                        (x1, y1), (x2, y2) = run[0][1], run[0][2]
                        if stroked and (d["width"] or 0) >= THICK_PT:
                            pen.line([(x1 * RASTER, y1 * RASTER), (x2 * RASTER, y2 * RASTER)], fill=1,
                                     width=max(1, int(round(d["width"] * RASTER))))
                        elif max(w, h) <= 140.0:
                            hatch.append((x1, y1, x2, y2))
                    continue
                if not body:
                    for it in run:
                        if it[0] == "l" and math.dist(it[1], it[2]) <= 140.0:
                            hatch.append((it[1][0], it[1][1], it[2][0], it[2][1]))
                closed = math.dist(run[0][1], run[-1][-1]) <= SC.CLOSE_PT
                if not (closed or body) or len(run) < 2:
                    continue
                vertices, samples, curved = _samples(run)
                a = SC.area(samples)
                if body:
                    fills.append((a, samples, b))
                if a <= 1.0:
                    continue
                if body:
                    if len(runs) == 1 and len(run) <= 4 and not curved and len(SC.simplify(vertices)) == 3:
                        self.triangles.append(b)
                self.outlines.append({"vertices": vertices, "samples": samples, "curved": curved, "box": b, "area": a,
                                      "body": body, "dark": body and tone <= SC.DARK_MAX, "drawn": 1 if closed else 0,
                                      "hint": "COL" in str(d.get("layer") or "").split("|")[-1].upper()})
            self._paint(pen, fills)
        self.bits = np.array(bits, dtype=float).reshape(-1, 4)
        self.bits = self.bits[np.argsort(self.bits[:, 0])] if len(self.bits) else self.bits
        self.hatch = np.array(hatch, dtype=float).reshape(-1, 4)
        mids = (self.hatch[:, 0] + self.hatch[:, 2]) / 2 if len(self.hatch) else np.zeros(0)
        order = np.argsort(mids)
        self.hatch, self.hatch_x = self.hatch[order], mids[order]
        # a pale fill with no line of its own is a background, unless dark lines drawn apart from it run round it
        lined = {tuple(round(v / 2.0) for v in o["box"]) for o in self.outlines if o["drawn"] and not o["body"]} if pale else set()
        for run in pale:
            vertices, samples, curved = _samples(run)
            b, a = _box_of(run), SC.area(samples)
            if a > 1.0 and (tuple(round(v / 2.0) for v in b) in lined or self._ringed(vertices, b)):
                self._paint(pen, [(a, samples, b)])
                self.outlines.append({"vertices": vertices, "samples": samples, "curved": curved, "box": b, "area": a, "body": True,
                                      "dark": False, "drawn": 0, "hint": False})
        self.filled = np.asarray(img, dtype=np.uint8)

    def _ringed(self, vertices, box) -> bool:
        """Dark straight strokes run along three quarters of the outline."""
        n = len(vertices)
        pts = np.array([(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for p, q in zip(vertices, vertices[1:] + vertices[:1])
                        for t in (0.125, 0.375, 0.625, 0.875)]) if 3 <= n <= 60 else np.zeros((0, 2))
        lo, hi = np.searchsorted(self.hatch_x, (box[0] - 72.0, box[2] + 72.0))
        g = self.hatch[lo:hi]
        g = g[(np.maximum(g[:, 0], g[:, 2]) >= box[0] - 1.5) & (np.minimum(g[:, 0], g[:, 2]) <= box[2] + 1.5)
              & (np.maximum(g[:, 1], g[:, 3]) >= box[1] - 1.5) & (np.minimum(g[:, 1], g[:, 3]) <= box[3] + 1.5)]
        if not len(pts) or not 0 < len(g) <= 400:
            return False
        a, d = g[:, None, :2], (g[:, 2:] - g[:, :2])[:, None, :]
        t = np.clip(((pts[None] - a) * d).sum(2) / np.maximum((d * d).sum(2), 1e-9), 0.0, 1.0)[..., None]
        return float((np.linalg.norm(a + t * d - pts[None], axis=2).min(axis=0) <= 1.2).mean()) >= 0.75

    @staticmethod
    def _paint(pen, fills: List[tuple]) -> None:
        """The fills of one path: a run inside another is a hole in it."""
        fills = sorted(fills, key=lambda f: -f[0])
        for i, (a, pts, b) in enumerate(fills):
            around = 2.0 * a / max(sum(math.dist(p, q) for p, q in zip(pts, pts[1:] + pts[:1])), 1e-6)
            if around > SHADE_PT:
                continue
            depth = 0
            if 1 < len(fills) <= 300:
                at = np.array([[sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]])
                depth = sum(1 for big, q, c in fills[:i] if a < 0.95 * big and c[0] <= b[0] and c[1] <= b[1] and c[2] >= b[2] and c[3] >= b[3]
                            and SC.inside(q, at)[0])
            pen.polygon([(x * RASTER, y * RASTER) for x, y in pts], fill=0 if depth % 2 else 1)

    # ── what is inside one outline ────────────────────────────────────────
    def bits_in(self, poly, box) -> np.ndarray:
        lo, hi = np.searchsorted(self.bits[:, 0], (box[0], box[2]))
        got = self.bits[lo:hi]
        got = got[(got[:, 0] > box[0]) & (got[:, 0] < box[2]) & (got[:, 1] > box[1]) & (got[:, 1] < box[3])]
        return got[SC.inside(poly, got[:, :2])] if len(got) else got

    def texture(self, poly, box) -> int:
        """How many short marks stand inside, when they are spread over it: a dotted line that crosses it is no speckle."""
        got = self.bits_in(poly, box)
        return len(got) if spread(got) else 0

    def of_area(self, poly, box, inside: int) -> bool:
        """The speckle in an outline is the shading of the area it stands in: as thick on all sides of it as inside."""
        w, h = _size(box)
        m = max(0.5 * min(w, h), 12.0)
        a = max(SC.area(poly), 1e-6)
        dense = inside / a
        sides = 0
        for b in ((box[0] - m, box[1], box[0], box[3]), (box[2], box[1], box[2] + m, box[3]),
                  (box[0], box[1] - m, box[2], box[1]), (box[0], box[3], box[2], box[3] + m)):
            lo, hi = np.searchsorted(self.bits[:, 0], (b[0], b[2]))
            g = self.bits[lo:hi]
            n = int(((g[:, 1] > b[1]) & (g[:, 1] < b[3])).sum())
            sides += n >= max(1.0, 0.4 * dense * (b[2] - b[0]) * (b[3] - b[1]))
        return sides == 4

    def cover(self, poly, box) -> float:
        n = 9
        xs = box[0] + (np.arange(n) + 0.5) * (box[2] - box[0]) / n
        ys = box[1] + (np.arange(n) + 0.5) * (box[3] - box[1]) / n
        gx, gy = np.meshgrid(xs, ys)
        pts = np.stack([gx.ravel(), gy.ravel()], 1)
        pts = pts[SC.inside(poly, pts)]
        if not len(pts):
            return 0.0
        i = np.clip((pts[:, 1] * RASTER).astype(int), 0, self.filled.shape[0] - 1)
        j = np.clip((pts[:, 0] * RASTER).astype(int), 0, self.filled.shape[1] - 1)
        return float(self.filled[i, j].mean())

    def hatched(self, box) -> bool:
        """Three or more parallel slanted strokes that run across the outline from side to side and stop at it."""
        short = min(_size(box))
        lo, hi = np.searchsorted(self.hatch_x, (box[0], box[2]))
        g = self.hatch[lo:hi]
        if len(g) < HATCH_MIN:
            return False
        t = 1.5
        ok = ((np.minimum(g[:, 0], g[:, 2]) >= box[0] - t) & (np.maximum(g[:, 0], g[:, 2]) <= box[2] + t)
              & (np.minimum(g[:, 1], g[:, 3]) >= box[1] - t) & (np.maximum(g[:, 1], g[:, 3]) <= box[3] + t))
        edge = lambda x, y: np.minimum(np.minimum(np.abs(x - box[0]), np.abs(x - box[2])),              # noqa: E731
                                       np.minimum(np.abs(y - box[1]), np.abs(y - box[3]))) <= 2.0
        g = g[ok]
        g = g[edge(g[:, 0], g[:, 1]) & edge(g[:, 2], g[:, 3])]
        dx, dy = g[:, 2] - g[:, 0], g[:, 3] - g[:, 1]
        g_ok = (np.hypot(dx, dy) >= 0.35 * short) & (np.abs(dx) > 0.5) & (np.abs(dy) > 0.5)
        ang = np.degrees(np.arctan2(dy[g_ok], dx[g_ok])) % 180.0
        return any(int((np.abs((ang - a + 90.0) % 180.0 - 90.0) <= 2.0).sum()) >= HATCH_MIN for a in ang[:12])


def spread(bits: np.ndarray, least: int = SC.SPECKLE_MIN) -> bool:
    if len(bits) < least:
        return False
    p = bits[:, :2] - bits[:, :2].mean(axis=0)
    return float(np.linalg.svd(p, compute_uv=False)[1]) / math.sqrt(len(bits)) > 0.4


# ══════════════════════════════════════════════════════════════════════════
# the outlines
# ══════════════════════════════════════════════════════════════════════════

def _sides_of(poly) -> Optional[Tuple[float, float]]:
    th = SC.rect_angle(poly)
    if len(poly) != 4 or th is None:
        return None
    r = SC._rot(poly, th)
    w = max(p[0] for p in r) - min(p[0] for p in r)
    h = max(p[1] for p in r) - min(p[1] for p in r)
    return (min(w, h), max(w, h)) if abs(SC.area(poly) - w * h) <= 0.05 * w * h else None


def _turned_box(pts) -> Tuple[float, float]:
    """The two sides of the smallest box round the points, square to one of their edges."""
    best = None
    for (x1, y1), (x2, y2) in zip(pts, list(pts[1:]) + [pts[0]]):
        if math.hypot(x2 - x1, y2 - y1) < 1.0:
            continue
        r = SC._rot(pts, math.degrees(math.atan2(y2 - y1, x2 - x1)) % 90.0)
        w, h = max(p[0] for p in r) - min(p[0] for p in r), max(p[1] for p in r) - min(p[1] for p in r)
        if best is None or w * h < best[0]:
            best = (w * h, min(w, h), max(w, h))
    return (best[1], best[2]) if best else (0.0, 0.0)


def raw_shapes(ink: Ink) -> List[dict]:
    """Every closed outline up to the largest size a column has at any scale, once, with the ink inside it."""
    out: Dict[tuple, dict] = {}
    for o in ink.outlines:
        w, h = _size(o["box"])
        if max(w, h) > INKED_MAX_PT * 1.45 or min(w, h) < 2.0:
            continue
        circ = SC._circle_of(o)
        if circ:
            cx, cy, rad = circ
            poly = [(cx + rad * math.cos(2 * math.pi * k / 24), cy + rad * math.sin(2 * math.pi * k / 24)) for k in range(24)]
            sides, shape = (2 * rad, 2 * rad), "round"
        else:
            poly = SC.simplify(o["vertices"]) if not o["curved"] else o["samples"]
            sides, shape = (_sides_of(poly), "rect") if not o["curved"] else (None, "rect")
            if not sides:
                if len(poly) < 4 or len(poly) > 400:
                    continue
                sides, shape = _turned_box(poly), "odd"
        box = SC._poly_box(poly)
        key = tuple(round(v / 2.0) for v in box) + (shape,)
        s = out.get(key)
        if s is None:
            s = out[key] = {"polygon": [list(p) for p in poly], "box": box, "shape": shape, "sides": sides, "dark": False,
                            "filled": False, "hint": False, "dashed": False, "draws": 0}
        s["draws"] += o["drawn"]
        s["dark"] |= o["dark"]
        s["filled"] |= o["body"] and o["area"] > 0 and shape != "odd"
        s["hint"] |= o["hint"]
    for s in out.values():
        s["texture"] = ink.texture(s["polygon"], s["box"])
        s["shaded"] = s["texture"] >= SC.SPECKLE_MIN and ink.of_area(s["polygon"], s["box"], s["texture"])
        # an outline another fill was drawn into, whatever path that fill is part of
        s["filled"] = s["filled"] or ink.cover(s["polygon"], s["box"]) >= COVER_MIN
        s["hatched"] = not s["filled"] and s["texture"] < SC.SPECKLE_MIN and s["shape"] != "odd" and ink.hatched(s["box"])
    return list(out.values())


def inked(s: dict) -> bool:
    """Filled, speckled or hatched: drawn as concrete, not as a plain outline."""
    return bool(s["texture"] >= SC.SPECKLE_MIN or s["dark"] or s.get("filled") or s.get("hatched"))


def fits(s: dict, ppi: Optional[float], scheduled: Callable[[dict], bool] = lambda s: False) -> bool:
    """Could this outline be a column at this scale: within the plain sizes, or anywhere a column can be when it is drawn as
    concrete or is of a scheduled size."""
    short, long_ = s["sides"]
    if ppi:
        a, b = short / ppi, long_ / ppi
        if a < SIDE_MIN_IN - 0.25 or b > SIDE_MAX_IN + 1.0:
            return False
        plain = b <= PLAIN_MAX_IN and long_ <= PLAIN_ASPECT * short
        return (inked(s) or plain and s["shape"] != "odd" or scheduled(s))
    if short < PLAIN_MIN_PT or long_ > INKED_MAX_PT:
        return False
    return inked(s) or s["shape"] != "odd" and long_ <= PLAIN_MAX_PT and long_ <= PLAIN_ASPECT * short


def is_long(s: dict, ppi: Optional[float]) -> bool:
    """Longer or thinner than an ordinary column: a blade column or a piece of wall."""
    short, long_ = s["sides"]
    return long_ > (PLAIN_MAX_IN * ppi if ppi else PLAIN_MAX_PT) or long_ > PLAIN_ASPECT * short


LETTER = "a letter of filled lettering"


def lettering(shapes: Sequence[dict]) -> set:
    """The filled shapes that are letters: three or more of one height side by side on one line, none a rectangle or a circle."""
    odd = [k for k, s in enumerate(shapes) if s["shape"] == "odd" and inked(s)]
    link = {k: {k} for k in odd}
    for i, a in enumerate(odd):
        for b in odd[i + 1:]:
            p, q = shapes[a]["box"], shapes[b]["box"]
            h = min(p[3] - p[1], q[3] - q[1])
            if (abs(p[3] - q[3]) <= 0.35 * h and max(p[3] - p[1], q[3] - q[1]) <= 1.4 * h
                    and max(p[0] - q[2], q[0] - p[2], 0.0) <= 0.6 * h and link[a] is not link[b]):
                link[a] |= link[b]
                for k in link[b]:
                    link[k] = link[a]
    return {k for k in odd if len(link[k]) >= 3}


def patches(ink: Ink, shapes: Sequence[dict], ppi: Optional[float], heights: float) -> Tuple[List[dict], List[dict], List[tuple]]:
    """(patches, set aside, walls): the filled and the speckled regions of a column's size that no outline in `shapes` accounts for;
    those that are an arrowhead or filled lettering, with why; and the boxes of the concrete that is longer than any column."""
    from scipy import ndimage
    unit = ppi or 1.0
    least = SIDE_MIN_IN * ppi if ppi else PLAIN_MIN_PT + 2.0
    most = SIDE_MAX_IN * ppi if ppi else INKED_MAX_PT
    found: List[dict] = []
    aside: List[dict] = []
    walls: List[tuple] = []
    own = [s for s in shapes if inked(s)]
    # ── filled ──
    lab, n = ndimage.label(ink.filled)
    if n:
        areas = np.bincount(lab.ravel(), minlength=n + 1)
        cand = []
        for i, sl in enumerate(ndimage.find_objects(lab), 1):
            b = (sl[1].start / RASTER, sl[0].start / RASTER, sl[1].stop / RASTER, sl[0].stop / RASTER)
            w, h = _size(b)
            if min(w, h) < 0.6 * least and max(w, h) < least:
                continue
            cand.append((b, float(areas[i]) / RASTER ** 2, i))
        tops = [(b, _size(b)[1]) for b, _a, _i in cand]
        for b, a, i in cand:
            w, h = _size(b)
            if max(w, h) > most * 1.05:
                if a / max(w, h) >= 0.5 * least:
                    walls.append(b)
                continue
            sides = _extent(lab[_cells_of(b, lab.shape)] == i)
            if sides[0] < least * 0.93 or a < 0.35 * least * least:
                continue
            inner = [s for s in own if _in_box(s["box"], b, 2.0)]
            if any(_in_box(b, s["box"], 2.0) for s in own) or sum(SC.area(s["polygon"]) for s in inner) >= 0.7 * a:
                continue
            at = _mid(b)
            if any(_in_box(t, b, 1.5) and _in_box(b, t, 1.5) for t in ink.triangles):
                aside.append({"box": b, "at": at, "why": "a filled triangle: an arrowhead or a section pointer"})
                continue
            line = sum(1 for c, ch in tops if c is not b and abs(c[3] - b[3]) <= 0.25 * h and 0.6 * h <= ch <= 1.6 * h
                       and max(c[0] - b[2], b[0] - c[2], 0.0) <= 0.9 * h)
            if line >= 2:
                aside.append({"box": b, "at": at, "why": LETTER})
                continue
            full = a >= 0.85 * sides[0] * sides[1]
            found.append(dict(_patch(b, "rect" if full else "odd", filled=True), sides=sides))
    # ── speckled ──
    free = ink.bits
    if len(free):
        dash = (np.minimum(free[:, 2], free[:, 3]) < 0.15 * np.maximum(free[:, 2], free[:, 3])) & (np.maximum(free[:, 2], free[:, 3]) >= 1.2)
        free = free[~dash]
        taken = np.zeros(len(free), dtype=bool)
        for o in ink.outlines:                                           # texture inside any closed outline is that outline's
            b = o["box"]
            if min(_size(b)) < least * 0.8:
                continue
            lo, hi = np.searchsorted(free[:, 0], (b[0] - 1.0, b[2] + 1.0))
            sel = np.arange(lo, hi)[(free[lo:hi, 1] >= b[1] - 1.0) & (free[lo:hi, 1] <= b[3] + 1.0) & ~taken[lo:hi]]
            if len(sel):
                keep = SC.inside(o["samples"], free[sel, :2])
                if keep.sum() >= SC.SPECKLE_MIN and not _shade(o):
                    taken[sel[keep]] = True
                    if max(_size(b)) > most:
                        walls.append(b)
        free = free[~taken]
        near = 8.0 * unit if ppi else 9.0
        # speckle strewn over an area far larger than any column is that area's shading
        strewn = np.zeros(len(free), dtype=bool)
        for g in _groups(free[:, :2], 4.0 * near):
            b = np.ptp(free[g][:, :2], axis=0)
            if len(g) >= 40 and b.max() > 2.0 * most and b.min() > 0.5 * most:
                strewn[g] = True
        if strewn.any():
            walls.append((free[strewn][:, 0].min(), free[strewn][:, 1].min(), free[strewn][:, 0].max(), free[strewn][:, 1].max()))
        for g in _groups(free[:, :2], near):
            if strewn[g].any() and not _denser(free, g, strewn):
                continue
            pts = free[g]
            if len(pts) < 5 or not spread(pts, 5):
                continue
            b = (pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max())
            w, h = _size(b)
            if max(w, h) > most:
                walls.append(b)
            elif min(w, h) >= 0.5 * least and max(w, h) >= least and not any(_in_box(b, s["box"], 2.0) for s in own):
                found.append(_patch(b, "odd", texture=len(pts)))
    return found, aside, walls


def _denser(bits: np.ndarray, g: np.ndarray, strewn: np.ndarray) -> bool:
    """Whether one cluster of speckle is several times thicker than the shading it stands in."""
    def per_area(p):
        w = np.ptp(p[:, :2], axis=0) + 2.0
        return len(p) / (w[0] * w[1])
    return len(g) >= 8 and per_area(bits[g]) > 8.0 * per_area(bits[strewn])


def _cells_of(b, shape) -> tuple:
    return (slice(max(int(b[1] * RASTER), 0), min(int(round(b[3] * RASTER)), shape[0])),
            slice(max(int(b[0] * RASTER), 0), min(int(round(b[2] * RASTER)), shape[1])))


def _extent(cells: np.ndarray) -> Tuple[float, float]:
    """The two sides, in points, of a filled region however it is turned."""
    p = np.argwhere(cells).astype(float)
    if len(p) < 3:
        return 0.0, 0.0
    best = tuple(sorted(float(v) for v in p.max(axis=0) - p.min(axis=0)))
    q = p - p.mean(axis=0)
    r = q @ np.linalg.svd(q.T @ q)[0]
    turned = tuple(sorted(float(v) for v in r.max(axis=0) - r.min(axis=0)))
    if turned[0] * turned[1] < 0.85 * best[0] * best[1]:
        best = turned
    return best[0] / RASTER, best[1] / RASTER


def _shade(o: dict) -> bool:
    """An outline so thick that what stands in it is not its own fill: a room, a slab, a whole plan."""
    pts = o["samples"]
    return 2.0 * o["area"] / max(sum(math.dist(p, q) for p, q in zip(pts, pts[1:] + pts[:1])), 1e-6) > SHADE_PT


def _patch(b, shape, filled=False, texture=0) -> dict:
    w, h = _size(b)
    b = tuple(float(v) for v in b)
    return {"polygon": [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]], "box": b, "shape": shape,
            "sides": (min(w, h), max(w, h)), "dark": False, "filled": filled, "hint": False, "dashed": False, "draws": 1,
            "texture": texture, "hatched": False, "patch": "speckle" if texture else "fill"}


def _in_box(a, b, tol: float) -> bool:
    return a[0] >= b[0] - tol and a[1] >= b[1] - tol and a[2] <= b[2] + tol and a[3] <= b[3] + tol


def _mid(b) -> Tuple[float, float]:
    return (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0


def _groups(pts: np.ndarray, link: float) -> List[np.ndarray]:
    """The points grouped by nearness, on a grid (a sheet can hold a few hundred thousand of them)."""
    if len(pts) < 3:
        return []
    from scipy import ndimage
    cell = max(link / 3.0, 1.0)
    ij = np.floor((pts - pts.min(axis=0)) / cell).astype(int)
    grid = np.zeros(ij.max(axis=0) + 3, dtype=bool)
    grid[ij[:, 0] + 1, ij[:, 1] + 1] = True
    lab, _n = ndimage.label(ndimage.binary_dilation(grid, np.ones((3, 3), dtype=bool)), np.ones((3, 3)))
    which = lab[ij[:, 0] + 1, ij[:, 1] + 1]
    order = np.argsort(which, kind="stable")
    return [g for g in np.split(order, np.nonzero(np.diff(which[order]))[0] + 1) if len(g)]


# ══════════════════════════════════════════════════════════════════════════
# scales
# ══════════════════════════════════════════════════════════════════════════

_SCALE = re.compile(r"(?<![\d/])(?:(\d+)[ -]+)?(\d+)(?:\s*/\s*(\d+))?\s*\"\s*=\s*1\s*'(?:\s*-?\s*0\s*\"?)?(?![\d/])")


def _marks(t: str) -> str:
    return (t.upper().replace("\u201d", '"').replace("\u201c", '"').replace("''", '"').replace("\u2019", "'").replace("\u2032", "'")
            .replace("\u2033", '"').replace("\u2044", "/"))


def scales(page, phrases: Sequence[dict]) -> List[Tuple[float, tuple]]:
    """[(points per real inch, box)] of every scale the sheet prints, one parser for every spelling: run together, spaced, or in
    words that stand apart."""
    got: List[Tuple[float, tuple]] = []

    def take(text, box):
        for m in _SCALE.finditer(_marks(text)):
            whole, num, den = int(m.group(1) or 0), int(m.group(2)), int(m.group(3) or 1)
            if num and den:
                v = 72.0 * (whole + num / den) / 12.0
                if not any(abs(v - g) < 1e-6 and abs(box[0] - b[0]) < 60 and abs(box[1] - b[1]) < 20 for g, b in got):
                    got.append((v, box))
    for p in phrases:
        take(p["text"], p["box"])
    words = page.directed_word_boxes
    for i, w in enumerate(words):
        if re.match(r"^\d+(?:/\d+)?(?:\"|'')$", _marks(w[0])) and any(_marks(x[0]) == "=" for x in words[i + 1:i + 4]):
            run = words[i:i + 7]
            take(" ".join(x[0] for x in run), (w[1], w[2], w[3], w[4]))
    return got


def scale_at(found: Sequence[Tuple[float, tuple]], title: Optional[dict]) -> Optional[float]:
    """The scale printed with one drawing's title: beside it or on the line under it."""
    if not title:
        return None
    x0, y0, x1, y1 = title["box"]
    h = y1 - y0
    near = {round(v, 6) for v, b in found if -1.0 * h <= b[1] - y0 <= 3.5 * h and b[2] >= x0 - 6 * h and b[0] <= x1 + 6 * h}
    return near.pop() if len(near) == 1 else None


# ══════════════════════════════════════════════════════════════════════════
# the drawings of one sheet
# ══════════════════════════════════════════════════════════════════════════

_POINTS_AWAY = re.compile(r"\b(SEE|REFER|PER|SHOWN|NOTES?|DWGS?|DRAWINGS?|INDICATED|FOR|CALLED|ON|SHALL|WITH|AS|LIST)\b")
_SAMPLES = re.compile(r"\b(LEGENDS?|SYMBOLS?|ABBREVIATIONS?)\b")
_PIECE = re.compile(r"\b(PARTIAL|PART|ENLARGED|KEY|BLOW[- ]?UP|ALTERNATE)\b.*\bPLANS?\b|\bPLANS?\b.*\b(PARTIAL|ENLARGED|ALTERNATE)\b|\bKEY ?PLANS?\b")
_CUT = re.compile(r"\b(SECTIONS?|DETAILS?|ELEVATIONS?|DIAGRAMS?|ISOMETRICS?)\b")
_PLAN = re.compile(r"\bPLANS?\b|\bLAYOUTS?\b")
_EXPLAINS = re.compile(r"\b(INDICATES?|DENOTES?|REPRESENTS?|DESIGNATES?)\b")


def titles(page, phrases: Sequence[dict], found_scales: Sequence[Tuple[float, tuple]], edge: float) -> List[dict]:
    """The titles printed under (or over) the separate drawings of a sheet: {"text", "box", "kind"}; kind plan | piece (a part,
    enlarged, alternate or key plan) | samples (a legend) | cut (a section, detail or elevation)."""
    heights = [min(p["box"][3] - p["box"][1], p["box"][2] - p["box"][0]) for p in phrases if len(p["text"]) > 1]
    if not heights:
        return []
    usual = median(heights)
    out = []
    for p in phrases:
        t = re.sub(r"[^A-Z0-9&,\- ]", " ", p["text"].upper()).strip()
        if p["dir"] != "ltr" or len(t.split()) > 9 or _POINTS_AWAY.search(t) or _mid(p["box"])[0] >= edge:
            continue
        h = p["box"][3] - p["box"][1]
        if h < 1.15 * usual and scale_at(found_scales, p) is None:
            continue
        kind = ("samples" if _SAMPLES.search(t) else "piece" if _PIECE.search(t) else "cut" if _CUT.search(t)
                else "plan" if _PLAN.search(t) else None)
        if kind:
            out.append({"text": re.sub(r"\s+", " ", t), "box": p["box"], "kind": kind})
    return out


class Blocks:
    """The sheet's ink and words as blocks parted by white space."""
    #: half the white space that parts two blocks, in cells of 4 pt: tried widest first
    STEPS = (4, 3, 2, 1)

    def __init__(self, page, phrases: Sequence[dict]):
        from PIL import Image, ImageDraw
        W, H = page.width, page.height
        self.q = 0.25
        size = (int(W * self.q) + 2, int(H * self.q) + 2)
        ink = Image.new("1", size, 0)
        pen = ImageDraw.Draw(ink)
        for d in page.drawings:
            for it in d["items"]:
                pts = [it[1], it[-1]] if it[0] == "l" else list(it[1:])
                if max(abs(pts[0][0] - pts[-1][0]) / W, abs(pts[0][1] - pts[-1][1]) / H) >= 0.7:      # a border, a match line
                    continue
                pen.line([(x * self.q, y * self.q) for x, y in pts], fill=1)
        self.ink = np.asarray(ink, dtype=bool)
        for p in phrases:
            b = p["box"]
            pen.rectangle([b[0] * self.q, b[1] * self.q, b[2] * self.q, b[3] * self.q], fill=1)
        self.all = np.asarray(ink, dtype=bool).copy()
        self._labels: Dict[int, np.ndarray] = {}

    def labels(self, step: int) -> np.ndarray:
        if step not in self._labels:
            from scipy import ndimage
            self._labels[step] = ndimage.label(ndimage.binary_dilation(self.all, np.ones((2 * step + 1,) * 2, dtype=bool)),
                                               np.ones((3, 3)))[0]
        return self._labels[step]

    def at(self, step: int, x: float, y: float) -> int:
        lab = self.labels(step)
        i, j = int(y * self.q), int(x * self.q)
        return int(lab[min(max(i, 0), lab.shape[0] - 1), min(max(j, 0), lab.shape[1] - 1)])

    def of_title(self, step: int, title: dict) -> int:
        """The block a title belongs to: its own when that holds a drawing, else the nearest one right over it, else the one under."""
        own = self.at(step, *_mid(title["box"]))
        if own and self.has_ink(step, own):
            return own
        lab = self.labels(step)
        x0, y0, x1, y1 = title["box"]
        for rng in (range(int(y0 * self.q) - 1, max(int((y0 - 110) * self.q), 0), -1),
                    range(int(y1 * self.q) + 1, min(int((y1 + 60) * self.q), lab.shape[0]))):
            for i in rng:
                row = lab[i, int(max(x0, 0) * self.q):int(x1 * self.q) + 1]
                for v in np.unique(row[(row > 0) & (row != own)]):
                    if self.has_ink(step, int(v)):
                        return int(v)
        return 0

    def has_ink(self, step: int, k: int) -> bool:
        return bool(((self.labels(step) == k) & self.ink).any())


def explained(s: dict, phrases: Sequence[dict]) -> bool:
    """A sample in a legend: the words right of it on its line say what it indicates."""
    b = s["box"]
    cy = (b[1] + b[3]) / 2.0
    return any(_EXPLAINS.search(p["text"].upper()) and p["dir"] == "ltr" and -2 <= p["box"][0] - b[2] <= 110
               and p["box"][1] - 14 <= cy <= p["box"][3] + 14 for p in phrases)


def split_by_titles(points: Sequence[Tuple[float, float]], heads: Sequence[dict], blocks: Optional[Blocks]) -> Optional[List[int]]:
    """Which of the titled drawings each point stands in, or None when that cannot be shown. By the white space between the
    drawings when it parts them; else by the titles' own places: each under (or each over) its drawing, in rows."""
    if not points:
        return []
    if blocks is not None:
        for step in Blocks.STEPS:
            of = [blocks.of_title(step, t) for t in heads]
            if 0 in of or len(set(of)) < len(of):
                continue
            where = [blocks.at(step, x, y) for x, y in points]
            if set(where) <= set(of):
                return [of.index(k) for k in where]
    order = sorted(range(len(heads)), key=lambda i: _mid(heads[i]["box"])[1])
    rows: List[List[int]] = []
    for i in order:
        if rows and _mid(heads[i]["box"])[1] - _mid(heads[rows[-1][0]]["box"])[1] <= 60.0:
            rows[-1].append(i)
        else:
            rows.append([i])
    for under in (True, False):
        out = []
        for x, y in points:
            tops = [min(heads[i]["box"][1] for i in r) for r in rows]
            ends = [max(heads[i]["box"][3] for i in r) for r in rows]
            fit = [k for k in range(len(rows)) if (y < tops[k] if under else y > ends[k])]
            if not fit:
                break
            row = sorted(rows[fit[0] if under else fit[-1]], key=lambda i: heads[i]["box"][0])
            near = min(row, key=lambda i: abs(_mid(heads[i]["box"])[0] - x))
            after = [i for i in row if heads[i]["box"][0] - 12 <= x]
            if len(row) > 1 and near != (after[-1] if after else row[0]):
                return None
            out.append(near)
        else:
            return out
    return None


def two_groups(points: Sequence[Tuple[float, float]], marks: Sequence[str], page) -> bool:
    """Whether the marked columns stand in two groups far apart that carry much the same marks: a plan drawn twice."""
    if len(points) < 6:
        return False
    for ax, whole in ((0, page.width), (1, page.height)):
        order = sorted(range(len(points)), key=lambda i: points[i][ax])
        gaps = [points[b][ax] - points[a][ax] for a, b in zip(order, order[1:])]
        k = max(range(len(gaps)), key=lambda i: gaps[i])
        rest = sorted(gaps[:k] + gaps[k + 1:])
        one, two = [marks[i] for i in order[:k + 1]], [marks[i] for i in order[k + 1:]]
        if gaps[k] < 0.15 * whole or gaps[k] < 1.8 * rest[-1] or min(len(one), len(two)) < 3:
            continue
        both = set(one) & set(two)
        if len(both) >= 0.6 * max(len(set(one)), len(set(two))) and len(both) >= 2:
            return True
    return False


def by_block(points) -> Dict[Any, list]:
    out = defaultdict(list)
    for k, v in points:
        out[k].append(v)
    return out


__all__ = ["Ink", "raw_shapes", "patches", "inked", "fits", "is_long", "scales", "scale_at", "titles", "Blocks", "explained",
           "split_by_titles", "two_groups", "spread"]
