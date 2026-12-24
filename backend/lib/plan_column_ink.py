"""What is DRAWN on a plan sheet at a column's size. For lib.plan_columns_by_mark (lib.plan_column_views: in which drawing of it).

Everything here is judged by the ink on the paper, never by how the PDF grouped it: speckle drawn as one path or as two hundred,
a fill drawn as one polygon, as triangles, as a thick stroke or together with every other fill of the sheet reads the same.

  collect   one pass over the page: every closed outline (rectangle, circle, any other closed shape), every short mark (speckle),
            hatch strokes, and a picture of what is filled
  shapes    the outlines that could be a column, with the ink found INSIDE each; then every filled or speckled patch of a column's
            size that no outline accounts for
  scales    every scale the sheet prints, in every spelling

Pure: a PlanPage in, rows out.
"""
from __future__ import annotations

import math
import re
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_structural_concrete as SC

#: the sides a column can have, in inches: the smallest, and the largest the schedule's own size reader takes
SIDE_MIN_IN, SIDE_MAX_IN = 6.0, 96.0
#: concrete drawn on its own up to this length can still be a long column; from here on it is said as a wall
LONG_MAX_IN = 144.0
#: a plain outline is looked at as a column only within these (a filled, speckled or scheduled one within the whole range)
PLAIN_MAX_IN, PLAIN_ASPECT = 60.0, 5.0
BLADE_ASPECT = 8.0
#: with no scale, on paper (pt): a plain outline, and a filled or speckled one
PLAIN_MIN_PT, PLAIN_MAX_PT, INKED_MAX_PT = 4.0, 90.0, 290.0
SPECKLE_PT = 3.0
WHITE_MIN = 250.0
RASTER = 1.5                      # picture elements per point in the picture of what is filled
COVER_MIN = 0.6                   # this much of an outline's inside filled: it is a filled outline
THICK_PT = 3.0                    # a stroke this wide is a filled bar, not a line
SHADE_PT = 75.0                   # a fill thicker than this (twice its area over its perimeter) shades an area; it fills no column
HATCH_MIN = 3
JOIN_PT = 1.2                     # ends of strokes nearer than this meet
CELL_PX = 2.0                     # picture elements per point in the picture of the lines
STROKE_GAP_PT = 10.0              # strokes of one hatch stand no farther apart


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
        faint: List[tuple] = []
        hatch: List[tuple] = []
        pale: List[list] = []
        pieces: List[tuple] = []                                       # the strokes that close nothing by themselves: (points, curved, pale, hint)
        lines: Dict[tuple, List[tuple]] = {}                           # the same, dark and drawn one by one, the shortest too, by their pen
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
            hint = "COL" in str(d.get("layer") or "").split("|")[-1].upper()
            if filled and not (body or outlined):
                pale += [run for run in _strokes(d["items"]) if len(run) > 1 and 3.0 <= max(_size(_box_of(run))) <= INKED_MAX_PT]
            if not (body or outlined):
                if stroked and lum < WHITE_MIN:                        # drawn in a light tone: seen, and said as that
                    self._pale_lines(d, faint, hatch, pieces, hint)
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
                    if not body and len(run) == 1 and run[0][0] == "l" and max(w, h) >= 1.0:
                        lines.setdefault((round(d["width"] or 0, 2), d.get("colour")), []).append(((run[0][1], run[0][2]), False, False, hint))
                    continue
                if len(run) == 1 and run[0][0] == "l":
                    if not body:
                        lines.setdefault((round(d["width"] or 0, 2), d.get("colour")), []).append(((run[0][1], run[0][2]), False, False, hint))
                        (x1, y1), (x2, y2) = run[0][1], run[0][2]
                        if stroked and (d["width"] or 0) >= THICK_PT:
                            pen.line([(x1 * RASTER, y1 * RASTER), (x2 * RASTER, y2 * RASTER)], fill=1,
                                     width=max(1, int(round(d["width"] * RASTER))))
                        else:
                            if max(w, h) <= 140.0:
                                hatch.append((x1, y1, x2, y2, 0.0))
                            pieces.append((((x1, y1), (x2, y2)), False, False, hint))
                    continue
                closed = math.dist(run[0][1], run[-1][-1]) <= SC.CLOSE_PT
                if not body:
                    for it in run:
                        if it[0] == "l" and math.dist(it[1], it[2]) <= 140.0:
                            hatch.append((it[1][0], it[1][1], it[2][0], it[2][1], 0.0))
                    if not closed:
                        pieces.append((_points(run), any(it[0] == "c" for it in run), False, hint))
                    elif len(run) == 3 and max(w, h) <= 2.0 * SPECKLE_PT:
                        bits.append(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, w, h))        # the stones of the usual sign for concrete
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
                                      "tone": tone if body else None, "hint": hint})
            self._paint(pen, fills)
        self.bits = np.array(bits, dtype=float).reshape(-1, 4)
        self.bits = self.bits[np.argsort(self.bits[:, 0])] if len(self.bits) else self.bits
        self.faint = np.array(faint, dtype=float).reshape(-1, 4)
        self.hatch = np.array(hatch, dtype=float).reshape(-1, 5)
        mids = (self.hatch[:, 0] + self.hatch[:, 2]) / 2 if len(self.hatch) else np.zeros(0)
        order = np.argsort(mids)
        self.hatch, self.hatch_x = self.hatch[order], mids[order]
        # a pale fill with no line of its own is a background, unless dark lines drawn apart from it run round it
        lined = {tuple(round(v / 2.0) for v in o["box"]) for o in self.outlines if o["drawn"] and not o["body"]} if pale else set()
        for run in pale:
            vertices, samples, curved = _samples(run)
            b, a = _box_of(run), SC.area(samples)
            if a <= 1.0:
                continue
            ringed = tuple(round(v / 2.0) for v in b) in lined or self._ringed(vertices, b)
            if ringed:
                self._paint(pen, [(a, samples, b)])
            self.outlines.append({"vertices": vertices, "samples": samples, "curved": curved, "box": b, "area": a, "body": ringed,
                                  "dark": False, "drawn": 0, "hint": False, "pale": None if ringed else "fill"})
        self.filled = np.asarray(img, dtype=np.uint8)
        self.pieces = pieces
        self._join(pieces)
        # a hatch or a line of another pen may end at a corner: the strokes of one pen close their own loops
        for own in lines.values():
            self._join(own, 0.9, False)

    def _pale_lines(self, d: dict, faint: list, hatch: list, pieces: list, hint: bool) -> None:
        """One path stroked in a light tone: its closed runs are outlines like any other, and are marked as pale."""
        for run in _strokes(d["items"]):
            b = _box_of(run)
            w, h = _size(b)
            if max(w, h) <= SPECKLE_PT:
                faint.append(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, w, h))
                continue
            for it in run:
                if it[0] == "l" and math.dist(it[1], it[2]) <= 140.0:
                    hatch.append((it[1][0], it[1][1], it[2][0], it[2][1], 1.0))
            if len(run) < 2 or math.dist(run[0][1], run[-1][-1]) > SC.CLOSE_PT:
                pieces.append((_points(run), any(it[0] == "c" for it in run), True, hint))
                continue
            vertices, samples, curved = _samples(run)
            a = SC.area(samples)
            if a > 1.0:
                self.outlines.append({"vertices": vertices, "samples": samples, "curved": curved, "box": b, "area": a, "body": False, "dark": False,
                                      "drawn": 1, "hint": hint, "pale": "line"})

    def _join(self, pieces: Sequence[tuple], least: float = 2.0, boxes: bool = True) -> None:
        """The outlines whose sides are strokes of their own, in any path and any order: strokes whose ends meet, joined into closed
        loops, and every rectangle of four such strokes, whatever else touches its corners."""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        from scipy.spatial import cKDTree
        most = INKED_MAX_PT * 1.45
        got = []
        for p in pieces:
            xs, ys = [q[0] for q in p[0]], [q[1] for q in p[0]]
            if least <= max(max(xs) - min(xs), max(ys) - min(ys)) <= most:
                got.append(p)
        if len(got) < 2:
            return
        ends = np.array([(*p[0][0], *p[0][-1]) for p in got], dtype=float).reshape(-1, 2)
        near = cKDTree(ends).query_pairs(JOIN_PT, output_type="ndarray")
        n = len(ends)
        _c, node = connected_components(coo_matrix((np.ones(len(near)), (near[:, 0], near[:, 1])), shape=(n, n)), directed=False)
        a, b = node[0::2], node[1::2]
        at: Dict[int, List[tuple]] = {}
        for i, (p, q) in enumerate(zip(a.tolist(), b.tolist())):
            if p != q:
                at.setdefault(p, []).append((i, q))
                at.setdefault(q, []).append((i, p))
        have = {tuple(round(v / 2.0) for v in o["box"]) for o in self.outlines if o["drawn"]}

        def keep(pts, curved, ids):
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            box = (min(xs), min(ys), max(xs), max(ys))
            key = tuple(round(v / 2.0) for v in box)
            if key in have or min(_size(box)) < (2.0 if boxes else PLAIN_MIN_PT) or max(_size(box)) > most:
                return
            samples = [s for p, q in zip(pts, pts[1:] + pts[:1]) for s in (p, ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2))]
            area = SC.area(pts)
            if area <= 1.0:
                return
            have.add(key)
            self.outlines.append({"vertices": pts, "samples": samples, "curved": curved, "box": box, "area": area, "body": False, "dark": False,
                                  "drawn": 1, "hint": any(got[i][3] for i in ids), "pale": "line" if all(got[i][2] for i in ids) else None,
                                  "sides": [got[i][0] for i in ids]})
        # loops: from node to node while exactly two strokes meet at each
        seen = set()
        for start in list(at):
            if len(at[start]) != 2 or at[start][0][0] in seen:
                continue
            path, ids, here, by = [], [], start, at[start][0]
            while True:
                i, there = by
                if i in seen or len(at[there]) != 2:
                    seen.add(i)
                    ids = []
                    break
                seen.add(i)
                ids.append(i)
                pts = list(got[i][0]) if int(a[i]) == here else list(got[i][0])[::-1]
                path += pts[:-1]
                if there == start:
                    break
                here, by = there, next(t for t in at[there] if t[0] != i) if at[there][0][0] == i else at[there][0]
            if len(ids) >= 2 and len(path) >= 3:
                keep([(float(x), float(y)) for x, y in path], any(got[i][1] for i in ids), ids)
        if not boxes:
            return
        # rectangles: four straight strokes corner to corner
        straight = {i for i, p in enumerate(got) if len(p[0]) == 2}

        def far(i, k):
            p, q = got[i][0][0], got[i][0][-1]
            return (np.array(q) - np.array(p)) if int(a[i]) == k else (np.array(p) - np.array(q))
        done = set()
        for i in straight:
            p, q = int(a[i]), int(b[i])
            if p == q or len(at[p]) < 2 or len(at[q]) < 2 or len(at[p]) > 12 or len(at[q]) > 12:
                continue
            u = far(i, p)
            lu = math.hypot(*u)
            for j, r in at[q]:
                if j == i or j not in straight or len(at[r]) > 12:
                    continue
                v = far(j, q)
                lv = math.hypot(*v)
                if abs(u @ v) > 0.05 * lu * lv:
                    continue
                for k, s in at[r]:
                    if k in (i, j) or k not in straight:
                        continue
                    w = far(k, r)
                    if math.hypot(*(w + u)) > 2.0 * JOIN_PT:
                        continue
                    last = next((m for m, t in at[s] if t == p and m not in (i, j, k) and m in straight), None)
                    ids = frozenset((i, j, k, last))
                    if last is None or ids in done:
                        continue
                    done.add(ids)
                    mid = lambda *es: tuple(float(np.mean([e[x] for e in es])) for x in (0, 1))                 # noqa: E731
                    end = lambda e, n: got[e][0][0] if int(a[e]) == n else got[e][0][-1]                       # noqa: E731
                    keep([mid(end(last, p), end(i, p)), mid(end(i, q), end(j, q)), mid(end(j, r), end(k, r)), mid(end(k, s), end(last, s))],
                         False, sorted(ids))

    def strokes(self) -> List[tuple]:
        """Every stroke of the sheet as points; the sides of a straight outline one by one."""
        out: List[tuple] = []
        for pts in [p[0] for p in self.pieces] + [list(o["samples"] if o["curved"] else o["vertices"]) for o in self.outlines if o["drawn"]]:
            if len(pts) > 24:
                out.append(tuple(pts))
            else:
                out += [(p, q) for p, q in zip(pts, pts[1:])]
        for o in self.outlines:
            if o["drawn"] and len(o["vertices"]) > 2:
                out.append((o["vertices"][-1], o["vertices"][0]))
        return out

    # ── outlines no stroke closes by itself ───────────────────────────────
    def lines_picture(self) -> np.ndarray:
        """The sheet's lines, each drawn on by a hair at both ends, so that sides that nearly meet do."""
        from PIL import Image, ImageDraw
        img = Image.new("1", (int(self.page.width * CELL_PX) + 2, int(self.page.height * CELL_PX) + 2), 0)
        pen = ImageDraw.Draw(img)
        for pts, *_ in self.pieces:
            pts = list(pts)
            for i, j in ((0, 1), (-1, -2)):
                (x, y), (p, q) = pts[i], pts[j]
                n = max(math.dist((x, y), (p, q)), 1e-6)
                pts[i] = (x + (x - p) / n * 0.7, y + (y - q) / n * 0.7)
            pen.line([(x * CELL_PX, y * CELL_PX) for x, y in pts], fill=1)
        for o in self.outlines:
            if o["drawn"]:
                pts = o["samples"] if o["curved"] else o["vertices"]
                pen.line([(x * CELL_PX, y * CELL_PX) for x, y in list(pts) + [pts[0]]], fill=1)
        return np.asarray(img, dtype=bool)

    def cells(self, least: float, most: float, known: Sequence[tuple]) -> List[dict]:
        """Every closed cell of a column's size between the sheet's lines that is no outline of `known` boxes: {"polygon", "box",
        "sides", "runs_on" (no two of its corners are ones where both sides stop: it is a space between lines, and an outline that lies
        against a wall or in a corner of the slab still has two), "row" (how many alike stand side by side)}."""
        from scipy import ndimage
        ink = self.lines_picture()
        lab, _n = ndimage.label(~ink)
        found = []
        taken = {tuple(round(v / 2.0) for v in b) for b in known}
        areas = np.bincount(lab.ravel())
        for i, s in enumerate(ndimage.find_objects(lab), 1):
            w, h = (s[1].stop - s[1].start) / CELL_PX + 0.5, (s[0].stop - s[0].start) / CELL_PX + 0.5
            if min(w, h) < 0.7 * least or max(w, h) > 1.45 * most or areas[i] / CELL_PX ** 2 < 0.8 * least * least:
                continue
            b = (s[1].start / CELL_PX - 0.25, s[0].start / CELL_PX - 0.25, s[1].stop / CELL_PX + 0.25, s[0].stop / CELL_PX + 0.25)
            if areas[i] / CELL_PX ** 2 >= 0.88 * w * h - 1.0 * (w + h):
                poly, sides = [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])], (min(w, h), max(w, h))
            elif areas[i] / CELL_PX ** 2 < 0.3 * w * h:
                continue
            else:
                poly, sides, full = _turned_cell(lab[s] == i, b)
                if full < 0.88:
                    continue
            if sides[0] < least * 0.96 or sides[1] > most or sides[1] > BLADE_ASPECT * sides[0]:
                continue
            if any(tuple(round(v / 2.0) + k for v in b) in taken for k in (0,)) or _near(b, known):
                continue
            found.append({"polygon": poly, "box": b, "sides": sides})
        for c in found:
            p = c["polygon"]
            c["hatch"] = self._between_hatch(c)
            c["runs_on"] = sum(not self._carries_on(ink, p[k - 1], p[k]) and not self._carries_on(ink, p[(k + 1) % 4], p[k]) for k in range(4)) < 2
        _rows(found)
        return found

    def _between_hatch(self, c: dict) -> bool:
        """The space between two lines of a slanted hatch: at its own width from its sides stand more lines of the same slant."""
        p = c["polygon"]
        d = max(((p[k][0] - p[k - 1][0], p[k][1] - p[k - 1][1]) for k in range(4)), key=lambda v: math.hypot(*v))
        way = math.degrees(math.atan2(d[1], d[0])) % 180.0
        if min(way % 90, 90 - way % 90) <= 4 or not len(self.hatch):
            return False
        g = self.hatch[:, :4]
        turn = np.degrees(np.arctan2(g[:, 3] - g[:, 1], g[:, 2] - g[:, 0])) % 180.0
        n = np.hypot(g[:, 2] - g[:, 0], g[:, 3] - g[:, 1])
        w, m, u = c["sides"][0], (sum(q[0] for q in p) / 4, sum(q[1] for q in p) / 4), (math.cos(math.radians(way)), math.sin(math.radians(way)))
        g = g[(np.abs((turn - way + 90) % 180 - 90) <= 2.0) & (n >= 0.5 * w)]
        off = (g[:, 1] - m[1]) * u[0] - (g[:, 0] - m[0]) * u[1]
        a, b = ((g[:, i] - m[0]) * u[0] + (g[:, i + 1] - m[1]) * u[1] for i in (0, 2))
        near = (np.minimum(a, b) <= c["sides"][1]) & (np.maximum(a, b) >= -c["sides"][1])
        lines = [k for k in (-2.5, -1.5, -0.5, 0.5, 1.5, 2.5) if (near & (np.abs(off - k * w) <= 0.12 * w + 0.6)).any()]
        return len(lines) >= 4 and {-0.5, 0.5} <= set(lines)

    @staticmethod
    def _carries_on(ink, p, q) -> bool:
        """The line from p to q goes on past q."""
        n = max(math.dist(p, q), 1e-6)
        ux, uy = (q[0] - p[0]) / n, (q[1] - p[1]) / n
        hit = 0
        for t in (2.5, 3.5, 4.5, 5.5):
            x, y = int((q[0] + ux * t) * CELL_PX), int((q[1] + uy * t) * CELL_PX)
            hit += bool(ink[max(y - 1, 0):y + 2, max(x - 1, 0):x + 2].any())
        return hit == 4

    def hatchings(self, least: float, most: float, known: Sequence[tuple]) -> List[dict]:
        """Runs of three or more parallel strokes, evenly spaced, that together fill a patch of a column's size, and stand in no
        outline of `known` boxes: {"box", "n", "angle", "gap", "edge": the four sides are drawn}."""
        g = self.hatch
        n = np.hypot(g[:, 2] - g[:, 0], g[:, 3] - g[:, 1]) if len(g) else np.zeros(0)
        g = g[(n >= max(0.25 * least, 2.0)) & (n <= 1.45 * most)] if len(g) else g
        if len(g) < HATCH_MIN:
            return []
        ang = np.degrees(np.arctan2(g[:, 3] - g[:, 1], g[:, 2] - g[:, 0])) % 180.0
        out: List[dict] = []
        for th in range(0, 180, 3):
            sel = np.abs((ang - th + 90.0) % 180.0 - 90.0) <= 1.6
            if sel.sum() < HATCH_MIN:
                continue
            s = g[sel]
            c, k = math.cos(math.radians(th)), math.sin(math.radians(th))
            u = np.sort(np.stack([s[:, 0] * c + s[:, 1] * k, s[:, 2] * c + s[:, 3] * k], 1), axis=1)
            v = ((s[:, 1] + s[:, 3]) * c - (s[:, 0] + s[:, 2]) * k) / 2.0
            for ids in _runs_of(u, v):
                pts = s[ids]
                b = (pts[:, [0, 2]].min(), pts[:, [1, 3]].min(), pts[:, [0, 2]].max(), pts[:, [1, 3]].max())
                straight = th % 90 in (0, 1, 89)
                w, h = _size(b)
                if min(w, h) < 0.75 * least or max(w, h) > most * 1.05 or max(w, h) < least:
                    continue
                vs = np.unique(np.round(v[ids], 1))
                gaps = np.diff(vs)
                gaps = gaps[gaps > 0.5]
                if len(gaps) < HATCH_MIN - 1 or gaps.std() > 0.45 * gaps.mean():
                    continue
                gap = float(gaps.mean())
                # strokes along one line are the pieces of a broken line, and level or upright ones make a fill only when they all start
                # and stop together
                even = len(ids) <= 1.3 * len(vs) and (not straight or u[ids, 0].std() <= 1.0 and u[ids, 1].std() <= 1.0) and len(gaps) >= HATCH_MIN
                # slanted strokes that every one start and stop on the sides of one upright box are cut to it, however few they are
                x, y = pts[:, [0, 2]], pts[:, [1, 3]]
                cut = np.minimum.reduce([x - b[0], b[2] - x, y - b[1], b[3] - y])
                even = even or not straight and len(ids) == len(vs) and bool((cut <= 0.6).all())
                full = float((u[ids, 1] - u[ids, 0]).sum()) * gap / max(w * h, 1e-6)
                if not 0.55 <= full <= 1.6 + (0.8 if straight else 0.0):
                    continue
                if straight:                                              # the first and the last line stand a gap from the sides
                    b = (b[0], b[1] - gap, b[2], b[3] + gap) if w >= 0 and th % 180 in (0, 1, 179) else (b[0] - gap, b[1], b[2] + gap, b[3])
                b = tuple(float(x) for x in b)
                own = self._edges(b, 1.2 + (gap if straight else 0.4 * gap))
                if not own and not even:
                    continue
                if _near(own or b, known, inside=True):
                    continue
                out.append({"box": own or b, "n": len(ids), "angle": float(th), "gap": gap, "edge": bool(own)})
        keep: List[dict] = []
        for o in sorted(out, key=lambda o: (not o["edge"], -o["n"])):
            if not _near(o["box"], [q["box"] for q in keep], inside=True):
                keep.append(o)
        return keep

    def _edges(self, b, reach: float) -> Optional[tuple]:
        """The box of straight strokes right round a patch: each side drawn from corner to corner, by one line or several."""
        if not hasattr(self, "_flat"):
            segs = [(p[0], p[-1]) for p, *_r in self.pieces if len(p) == 2]
            segs += [(p, q) for o in self.outlines if o["drawn"] and not o["curved"]
                     for p, q in zip(o["vertices"], o["vertices"][1:] + o["vertices"][:1])]
            arr = np.array([(*p, *q) for p, q in segs], dtype=float).reshape(-1, 4)
            flat = arr[np.abs(arr[:, 1] - arr[:, 3]) < 0.3]
            up = arr[np.abs(arr[:, 0] - arr[:, 2]) < 0.3]
            self._flat = np.stack([(flat[:, 1] + flat[:, 3]) / 2, np.minimum(flat[:, 0], flat[:, 2]), np.maximum(flat[:, 0], flat[:, 2])], 1)
            self._up = np.stack([(up[:, 0] + up[:, 2]) / 2, np.minimum(up[:, 1], up[:, 3]), np.maximum(up[:, 1], up[:, 3])], 1)

        def side(lines, at, lo, hi):
            s = lines[(np.abs(lines[:, 0] - at) <= reach) & (lines[:, 2] >= lo) & (lines[:, 1] <= hi)]
            best = None
            for y in np.unique(np.round(s[:, 0], 1)):
                got, end = 0.0, lo
                for a, z in sorted((max(p[1], lo), min(p[2], hi)) for p in s if abs(p[0] - y) <= 0.3):
                    got += max(z - max(a, end), 0.0)
                    end = max(end, z)
                if got >= 0.93 * (hi - lo) and (best is None or abs(y - at) < abs(best - at)):
                    best = float(y)
            return best
        top, bot = side(self._flat, b[1], b[0] + 1, b[2] - 1), side(self._flat, b[3], b[0] + 1, b[2] - 1)
        left, right = side(self._up, b[0], b[1] + 1, b[3] - 1), side(self._up, b[2], b[1] + 1, b[3] - 1)
        if None in (top, bot, left, right) or bot - top < 2.0 or right - left < 2.0:
            return None
        return (left, top, right, bot)

    def _ringed(self, vertices, box) -> bool:
        """Dark straight strokes run along three quarters of the outline."""
        n = len(vertices)
        pts = np.array([(p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t) for p, q in zip(vertices, vertices[1:] + vertices[:1])
                        for t in (0.125, 0.375, 0.625, 0.875)]) if 3 <= n <= 60 else np.zeros((0, 2))
        lo, hi = np.searchsorted(self.hatch_x, (box[0] - 72.0, box[2] + 72.0))
        g = self.hatch[lo:hi]
        g = g[g[:, 4] == 0.0][:, :4]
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

    def _strewn(self, box, inside: int) -> bool:
        """A few specks in an outline are the slab's when the slab round it has them too."""
        w, h = _size(box)
        b = self.bits
        near = (b[:, 0] >= box[0] - 1.5 * w) & (b[:, 0] <= box[2] + 1.5 * w) & (b[:, 1] >= box[1] - 1.5 * h) & (b[:, 1] <= box[3] + 1.5 * h)
        return int(near.sum()) - inside >= 2 * inside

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

    def _across(self, poly, box) -> np.ndarray:
        """The straight strokes that run inside the outline from its edge to its edge: (direction in degrees, x and y of the middle)."""
        lo, hi = np.searchsorted(self.hatch_x, (box[0], box[2]))
        g = self.hatch[lo:hi, :4]
        t = 1.5
        g = g[(np.minimum(g[:, 0], g[:, 2]) >= box[0] - t) & (np.maximum(g[:, 0], g[:, 2]) <= box[2] + t)
              & (np.minimum(g[:, 1], g[:, 3]) >= box[1] - t) & (np.maximum(g[:, 1], g[:, 3]) <= box[3] + t)]
        g = g[np.hypot(g[:, 2] - g[:, 0], g[:, 3] - g[:, 1]) >= 0.35 * min(_size(box))]
        if not len(g):
            return np.zeros((0, 3))
        p = np.array(poly, dtype=float)
        q = np.roll(p, -1, axis=0)

        def off(xy):
            d = q - p
            u = np.clip(((xy[:, None] - p[None]) * d[None]).sum(2) / np.maximum((d * d).sum(1), 1e-9)[None], 0.0, 1.0)
            return np.linalg.norm(p[None] + u[..., None] * d[None] - xy[:, None], axis=2).min(axis=1)
        mid = (g[:, :2] + g[:, 2:]) / 2
        ok = (off(g[:, :2]) <= 2.0) & (off(g[:, 2:]) <= 2.0) & (off(mid) > 1.0) & SC.inside(poly, mid)
        g, mid = g[ok], mid[ok]
        return np.column_stack([np.degrees(np.arctan2(g[:, 3] - g[:, 1], g[:, 2] - g[:, 0])) % 180.0, mid])

    def hatched(self, poly, box) -> bool:
        """Three or more parallel strokes that run across the outline from side to side and stop at it, evenly spaced when they lie square
        to its sides (a slanted one is a hatch at any spacing)."""
        got = self._across(poly, box)
        if len(got) < HATCH_MIN:
            return False
        turn = lambda a, b: np.abs((a - b + 90.0) % 180.0 - 90.0)                                      # noqa: E731
        th = SC.rect_angle(poly) if len(poly) == 4 else None
        for a in got[:12, 0]:
            own = got[turn(got[:, 0], a) <= 2.0]
            if len(own) < HATCH_MIN:
                continue
            if th is None or turn(a, th) > 5.0 and turn(a, th + 90.0) > 5.0:
                return True
            c, k = math.cos(math.radians(a)), math.sin(math.radians(a))
            at = np.unique(np.round(own[:, 2] * c - own[:, 1] * k, 0))
            gaps = np.diff(at)
            if len(at) >= HATCH_MIN and gaps.std() <= 0.45 * gaps.mean():
                return True
        return False

    def crossed(self, poly, box) -> bool:
        """Two lines from corner to corner, and no other fill: the sign for an opening."""
        got = self._across(poly, box)
        if len(poly) != 4 or not 2 <= len(got) <= 4:
            return False
        p = np.array(poly, dtype=float)
        d1, d2 = (math.degrees(math.atan2(*(p[j] - p[i])[::-1])) % 180.0 for i, j in ((0, 2), (1, 3)))
        turn = lambda a, b: abs((a - b + 90.0) % 180.0 - 90.0)                                         # noqa: E731
        return any(turn(a, d1) <= 4.0 for a in got[:, 0]) and any(turn(a, d2) <= 4.0 for a in got[:, 0])

    def empty(self, poly, box) -> bool:
        """Nothing is drawn inside that could be a fill: no tone, no speck, no stroke that starts and ends in it."""
        bits = len(self.bits_in(poly, box))
        if self.cover(poly, box) > 0.1 or bits and (bits >= SC.SPECKLE_MIN or not self._strewn(box, bits)) or len(self._across(poly, box)) >= HATCH_MIN:
            return False
        if len(self.faint) and SC.inside(poly, self.faint[:, :2]).any():
            return False
        lo, hi = np.searchsorted(self.hatch_x, (box[0], box[2]))
        g = self.hatch[lo:hi, :4]
        n = np.hypot(g[:, 2] - g[:, 0], g[:, 3] - g[:, 1])
        g = g[n >= 0.2 * min(_size(box))]
        g = g[SC.inside(poly, g[:, :2]) & SC.inside(poly, g[:, 2:])] if len(g) else g
        return len(g) < 2


def _points(run: list) -> List[Tuple[float, float]]:
    """A run of strokes as points: a curve by eight of them."""
    pts = [(float(run[0][1][0]), float(run[0][1][1]))]
    for it in run:
        if it[0] == "c":
            for k in range(1, 8):
                t = k / 8.0
                w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
                pts.append(tuple(float(sum(w[i] * it[i + 1][a] for i in range(4))) for a in (0, 1)))
        pts.append((float(it[-1][0]), float(it[-1][1])))
    return pts


def _near(b, boxes: Sequence[tuple], inside: bool = False, tol: float = 2.0) -> bool:
    """One of the boxes is this one, or with `inside` holds it without being much larger."""
    if not len(boxes):
        return False
    q = np.asarray(boxes, dtype=float).reshape(-1, 4)
    b = np.asarray(b, dtype=float)
    if (np.abs(q - b) <= tol).all(axis=1).any():
        return True
    if not inside:
        return False
    holds = (q[:, 0] <= b[0] + tol) & (q[:, 1] <= b[1] + tol) & (q[:, 2] >= b[2] - tol) & (q[:, 3] >= b[3] - tol)
    return bool((holds & ((q[:, 2] - q[:, 0]) * (q[:, 3] - q[:, 1]) <= 2.0 * max((b[2] - b[0]) * (b[3] - b[1]), 1.0))).any())


def _turned_cell(mask: np.ndarray, b) -> Tuple[list, tuple, float]:
    """The turned rectangle round a cell: (its corners, its sides, how much of it the cell fills)."""
    whole = np.argwhere(mask).astype(float)[:, ::-1]
    if len(whole) < 12:
        return [], (0.0, 0.0), 0.0
    # its rim is enough to turn: the first and the last of every row
    rows = np.nonzero(np.diff(whole[:, 1]))[0]
    p = whole[np.unique(np.concatenate([[0], rows, rows + 1, [len(whole) - 1]]))]
    m = p.mean(axis=0)
    best = None
    for th in range(0, 90, 3):
        c, k = math.cos(math.radians(th)), math.sin(math.radians(th))
        r = (p - m) @ np.array([[c, -k], [k, c]])
        lo, hi = r.min(axis=0), r.max(axis=0)
        a = float(np.prod(hi - lo + 1.0))
        if best is None or a < best[0]:
            best = (a, c, k, lo - 0.5, hi + 0.5)
    a, c, k, lo, hi = best
    back = np.array([[c, k], [-k, c]])
    pts = np.array([(lo[0], lo[1]), (hi[0], lo[1]), (hi[0], hi[1]), (lo[0], hi[1])]) @ back + m + 0.5
    pts = [(float(x) / CELL_PX + b[0] + 0.25, float(y) / CELL_PX + b[1] + 0.25) for x, y in pts]
    w, h = (hi - lo) / CELL_PX + 0.5
    return pts, (float(min(w, h)), float(max(w, h))), len(whole) / a


def _rows(cells: Sequence[dict]) -> None:
    """How many cells of one size stand side by side, wall to wall, with each cell: the treads of a stair, the lines of a table, the
    spaces of a hatch over a yard."""
    for c in cells:
        p = c["polygon"]
        d = max(((p[k][0] - p[k - 1][0], p[k][1] - p[k - 1][1]) for k in range(4)), key=lambda v: math.hypot(*v))
        c["mid"], c["way"] = (sum(q[0] for q in p) / 4, sum(q[1] for q in p) / 4), math.degrees(math.atan2(d[1], d[0])) % 180.0
    for c in cells:
        w, th = c["sides"][0], math.radians(c["way"])
        off = [abs((q["mid"][1] - c["mid"][1]) * math.cos(th) - (q["mid"][0] - c["mid"][0]) * math.sin(th)) for q in cells]
        c["row"] = 1 + sum(1 for q, d in zip(cells, off) if q is not c and abs((q["way"] - c["way"] + 90) % 180 - 90) <= 4 and abs(q["sides"][0] - w) <= 1.5
                           and 0.8 * w <= d <= 3.3 * w and math.dist(q["mid"], c["mid"]) <= 3.3 * w + 0.5 * c["sides"][1]) if c["way"] % 90 > 4 and c["way"] % 90 < 86 else 1
    for axis in (0, 1):
        by: Dict[tuple, list] = {}
        for c in cells:
            b = c["box"]
            for k in (0, 1):
                by.setdefault((round(b[1 - axis] / 3.0), round((b[3 - axis] - b[1 - axis]) / 2.0 + 0.5 * k)), []).append(c)
        for run in by.values():
            run.sort(key=lambda c: c["box"][axis])
            chain = [run[0]]
            for c in run[1:] + [None]:
                last = chain[-1]["box"]
                if c is not None and c is not chain[-1] and abs(c["box"][axis] - last[2 + axis]) <= 2.0 \
                        and abs((c["box"][2 + axis] - c["box"][axis]) - (last[2 + axis] - last[axis])) <= 1.5:
                    chain.append(c)
                    continue
                for q in chain:
                    q["row"] = max(q["row"], len(chain))
                chain = [c]


def _runs_of(u: np.ndarray, v: np.ndarray) -> List[np.ndarray]:
    """Parallel strokes grouped: each with the nearest one over it that lies along at least a third of it."""
    order = np.argsort(v)
    n = len(order)
    root = list(range(n))

    def top(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i
    U, V = u[order], v[order]
    for i in range(n):
        for j in range(i + 1, min(i + 60, n)):
            d = V[j] - V[i]
            if d > STROKE_GAP_PT:
                break
            if d < 0.5:
                continue
            both = min(U[i, 1], U[j, 1]) - max(U[i, 0], U[j, 0])
            if both >= 0.33 * min(U[i, 1] - U[i, 0], U[j, 1] - U[j, 0]):
                root[top(j)] = top(i)
                break
    by: Dict[int, list] = {}
    for i in range(n):
        by.setdefault(top(i), []).append(order[i])
    return [np.array(k) for k in by.values() if len(k) >= HATCH_MIN]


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
                            "filled": False, "hint": False, "dashed": False, "draws": 0, "pale": o.get("pale"), "tone": None}
        s["draws"] += o["drawn"]
        s["pale"] = "fill" if "fill" in (s["pale"], o.get("pale")) and not o["body"] else s["pale"] and o.get("pale")
        if o.get("tone") is not None:
            s["tone"] = o["tone"]
        if o.get("sides"):
            s["joined"] = o["sides"]
        s["dark"] |= o["dark"]
        s["filled"] |= o["body"] and o["area"] > 0 and shape != "odd"
        s["hint"] |= o["hint"]
    for s in out.values():
        s["texture"] = ink.texture(s["polygon"], s["box"])
        s["shaded"] = s["texture"] >= SC.SPECKLE_MIN and ink.of_area(s["polygon"], s["box"], s["texture"])
        # an outline another fill was drawn into, whatever path that fill is part of
        s["filled"] = s["filled"] or ink.cover(s["polygon"], s["box"]) >= COVER_MIN
        s["hatched"] = not s["filled"] and s["texture"] < SC.SPECKLE_MIN and ink.hatched(s["polygon"], s["box"])
    return list(out.values())


def inked(s: dict) -> bool:
    """Filled in any tone, speckled or hatched: drawn as concrete, not as a plain outline."""
    return bool(s["texture"] >= SC.SPECKLE_MIN or s["dark"] or s.get("filled") or s.get("hatched") or s.get("pale") == "fill")


#: how a fill is said, by its class
FILLS = {"dark": "filled solid", "grey": "filled grey", "speckle": "speckled", "hatch": "hatched", "pale": "in light grey", "plain": "not filled"}


def fill_class(s: dict) -> str:
    """The way an outline is filled, as a legend tells it apart."""
    if s.get("pale"):
        return "pale"
    if s["dark"]:
        return "dark"
    if s["texture"] >= SC.SPECKLE_MIN:
        return "speckle"
    if s.get("filled"):
        return "dark" if (s.get("tone") if s.get("tone") is not None else 0.0) <= SC.DARK_MAX else "grey"
    return "hatch" if s.get("hatched") else "plain"


def fits(s: dict, ppi: Optional[float], scheduled: Callable[[dict], bool] = lambda s: False) -> bool:
    """Could this outline be a column at this scale: within the plain sizes, or anywhere a column can be when it is drawn as
    concrete or is of a scheduled size."""
    short, long_ = s["sides"]
    if ppi:
        a, b = short / ppi, long_ / ppi
        if a < SIDE_MIN_IN - 0.25 or b > LONG_MAX_IN + 1.0:
            return False
        return inked(s) or b <= SIDE_MAX_IN + 1.0 and long_ <= BLADE_ASPECT * short or scheduled(s)
    if short < PLAIN_MIN_PT or long_ > INKED_MAX_PT:
        return False
    return inked(s) or long_ <= PLAIN_MAX_PT and long_ <= PLAIN_ASPECT * short


def is_long(s: dict, ppi: Optional[float]) -> bool:
    """Longer or thinner than an ordinary column: a blade column or a piece of wall."""
    short, long_ = s["sides"]
    return long_ > (PLAIN_MAX_IN * ppi if ppi else PLAIN_MAX_PT) or long_ > PLAIN_ASPECT * short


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


def patches(ink: Ink, shapes: Sequence[dict], ppi: Optional[float]) -> Tuple[List[dict], List[tuple]]:
    """(patches, walls): the filled and the speckled regions of a column's size that no outline in `shapes` accounts for, with
    "triangle" or "letter" on those of that form; and the boxes of the concrete that is longer than any column."""
    from scipy import ndimage
    unit = ppi or 1.0
    least = SIDE_MIN_IN * ppi if ppi else PLAIN_MIN_PT + 2.0
    most = LONG_MAX_IN * ppi if ppi else INKED_MAX_PT
    found: List[dict] = []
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
            line = sum(1 for c, ch in tops if c is not b and abs(c[3] - b[3]) <= 0.25 * h and 0.6 * h <= ch <= 1.6 * h
                       and max(c[0] - b[2], b[0] - c[2], 0.0) <= 0.9 * h)
            full = a >= 0.85 * sides[0] * sides[1]
            found.append(dict(_patch(b, "rect" if full else "odd", filled=True), sides=sides, letter=line >= 2,
                              triangle=any(_in_box(t, b, 1.5) and _in_box(b, t, 1.5) for t in ink.triangles)))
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
    return found, walls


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


__all__ = ["Ink", "raw_shapes", "patches", "inked", "fits", "is_long", "scales", "scale_at", "lettering", "spread"]
