"""The room-area oracle for walls read from an unlayered drawing.

A wall measured from two face lines and a fill is a claim about the drawing.
The sheet itself prints a second, independent measurement: the area of each
room, on the plan next to the room's name and again in the Light & Air table.
Where a room's printed figure appears TWICE and the two agree, it is the sheet's
own answer. Close the room with the walls just measured and measure it: if the
walls are right, the room's area is the printed figure.

  THE ROOM IS CLOSED BY WHAT WAS MEASURED. Every wall piece fills its full
  rectangle (face line to face line). A gap between the ends of two collinear
  pieces no wider than the widest door is a doorway: bridged (bridges()).
  Nothing is closed that the walls did not close, and no door is closed from
  the room's name.

  THE AREA IS TO THE FACE LINE. Cells are a third of a point; a gap under
  CLOSE_PT is a rendering seam and is closed for the flood and given back
  after, so the room is neither bigger nor smaller for the seam.

  A ROOM COUNTS WHEN IT MATCHES. matched = the closed room's area is within
  AREA_TOL of the printed figure. A room that does not close (the flood ran
  into the rest of the floor), that holds two printed figures, or that
  disagrees, is listed with its reason and counts as not matched. Nothing is
  rounded to make it match.

Pure of the database and of R2. Nothing here writes.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: printed against measured: the product's own area tolerance (plan_areas)
AREA_TOL = 0.02
#: cells per point
CELLS_PER_PT = 3.0
#: a gap this narrow (points) is a seam, closed for the flood and given back
CLOSE_PT = 1.7
#: a room that floods past this many square feet is the outside, not a room
MAX_ROOM_SF = 2500.0

DOORWAY_MAX_IN = 120.0


# ── what the sheet prints ──────────────────────────────────────────────────

_FIGURE_NAME = re.compile(r"^(?:[\d.,\s/]*(?:SF|S\.F\.|SQ\.?\s*FT\.?)?|(?:TOTAL\s+)?WINDOW(?:\s+AREA)?)$", re.I)


def is_figure_name(name: str) -> bool:
    """A 'name' that is only a number (with SF), or a window-area heading, is a cell of a schedule, not a room."""
    return bool(name) and bool(_FIGURE_NAME.match(str(name).strip()))


def printed_rooms(boxes: Sequence[tuple]) -> Dict[str, Any]:
    """{"labels": [PrintedArea], "rows": [TableRow], "oracle": [(label, row)],
    "single": [label]}. A label is a room's name and its figure on the plan;
    `oracle` pairs it with the Light & Air row of the same name and the SAME
    figure (a row is used once); `single` is a label with no such row."""
    from lib import plan_areas as pa
    labels = [p for p in pa.printed_room_labels(boxes) if not is_figure_name(p.name)]
    seen = {tuple(round(v) for v in p.box) for p in labels}
    for p in pa.printed_areas(boxes):
        if p.kind == "room" and p.name and not is_figure_name(p.name) and tuple(round(v) for v in p.box) not in seen:
            labels.append(p)
    rows = pa.light_air_rows(boxes)
    avail = Counter((r.name, round(r.value, 2)) for r in rows)
    oracle, single = [], []
    for p in sorted(labels, key=lambda p: (p.box[1], p.box[0])):
        k = (p.name, round(p.value, 2))
        if avail[k] > 0:
            avail[k] -= 1
            oracle.append(p)
        else:
            single.append(p)
    return {"labels": labels, "rows": rows, "oracle": oracle, "single": single}


# ── the raster ─────────────────────────────────────────────────────────────

class Grid:
    def __init__(self, bbox: Sequence[float], s: float = CELLS_PER_PT):
        self.s = float(s)
        self.x0, self.y0 = float(bbox[0]), float(bbox[1])
        self.w = int((bbox[2] - bbox[0]) * s) + 2
        self.h = int((bbox[3] - bbox[1]) * s) + 2
        self.a = np.zeros((self.h, self.w), bool)

    def cell(self, x: float, y: float) -> Tuple[int, int]:
        return int((y - self.y0) * self.s), int((x - self.x0) * self.s)

    def rect(self, r: Sequence[float]) -> None:
        """Fill the cells whose CENTRE lies in the rectangle: a wall edge is then neither
        rounded out nor in, and a room's area carries no bias from the cell size."""
        c0 = int(math.ceil((r[0] - self.x0) * self.s - 0.5))
        c1 = int(math.floor((r[2] - self.x0) * self.s - 0.5))
        r0 = int(math.ceil((r[1] - self.y0) * self.s - 0.5))
        r1 = int(math.floor((r[3] - self.y0) * self.s - 0.5))
        self.a[max(r0, 0):max(r1 + 1, 0), max(c0, 0):max(c1 + 1, 0)] = True

    def mask(self, m, x0: float, y0: float, pixels_per_pt: float) -> None:
        """OR in a boolean raster `m` whose origin is (x0, y0) at `pixels_per_pt`."""
        from PIL import Image
        im = Image.fromarray(m.astype(np.uint8) * 255)
        w = int(round(m.shape[1] * self.s / pixels_per_pt))
        h = int(round(m.shape[0] * self.s / pixels_per_pt))
        a = np.asarray(im.resize((w, h), Image.NEAREST)) > 0
        r0, c0 = int(round((y0 - self.y0) * self.s)), int(round((x0 - self.x0) * self.s))
        hh, ww = min(h, self.h - r0), min(w, self.w - c0)
        if hh > 0 and ww > 0:
            self.a[r0:r0 + hh, c0:c0 + ww] |= a[:hh, :ww]

    def polys(self, quads) -> None:
        """Fill [[(x, y) x4]] quadrilaterals into the grid."""
        from PIL import Image, ImageDraw
        if not quads:
            return
        im = Image.fromarray(self.a.astype(np.uint8) * 255)
        dr = ImageDraw.Draw(im)
        for q in quads:
            dr.polygon([((x - self.x0) * self.s, (y - self.y0) * self.s) for x, y in q], fill=255)
        self.a = np.asarray(im) > 0

    def segs(self, items) -> None:
        """Draw [(p, q, width_pt)] thick lines into the grid (one conversion)."""
        from PIL import Image, ImageDraw
        if not items:
            return
        im = Image.fromarray(self.a.astype(np.uint8) * 255)
        dr = ImageDraw.Draw(im)
        for p, q, w in items:
            dr.line([((p[0] - self.x0) * self.s, (p[1] - self.y0) * self.s),
                     ((q[0] - self.x0) * self.s, (q[1] - self.y0) * self.s)],
                    fill=255, width=max(1, int(round(w * self.s))))
        self.a = np.asarray(im) > 0


SMALL_GAP_IN = 6.0         # a gap this small is a seam, closed without evidence
LABEL_REACH_PT = 60.0      # an opening's size label stands this near its centre
LABEL_WIDTH_TOL_IN = 14.0  # and names its width within this


OCCLUDED_MAX_IN = 30.0     # a wall hidden under an annotation: the longest stretch taken as continuing
ALIGN_PT = 1.0


def _occluded(pieces, ends, k, m, occluders) -> bool:
    """The two ends are one wall - same line, same thickness - and an annotation (a text word or a
    white-filled box) covers at least half of the gap between them."""
    i, ax, _s, al, c, t = ends[k]
    i2, _a, _s2, al2, c2, t2 = ends[m]
    if abs(c - c2) > ALIGN_PT or abs(t - t2) > 0.5:
        return False
    lo, hi = al, al2
    cov = 0.0
    for x0, y0, x1, y1 in occluders:
        if ax == "h":
            if y0 <= c + t / 2 and y1 >= c - t / 2:
                cov += max(0.0, min(hi, x1) - max(lo, x0))
        else:
            if x0 <= c + t / 2 and x1 >= c - t / 2:
                cov += max(0.0, min(hi, y1) - max(lo, y0))
    return cov >= 0.5 * (hi - lo)


def opening_labels(boxes: Sequence[tuple]) -> List[Tuple[float, float, float]]:
    """[(x, y, width_in)]: the size labels printed at every door and window
    (36" x 84", 60" x 60"): an `x` word between two inch figures, the first
    figure being the opening's width."""
    import re
    fig = [(b, float(b[0][:-1])) for b in boxes if re.match(r'^\d{1,3}"$', b[0])]
    out = []
    for b in boxes:
        if b[0].lower() != "x":
            continue
        cx, cy = (b[1] + b[3]) / 2, (b[2] + b[4]) / 2
        best = None
        for f, w in fig:
            fx, fy = (f[1] + f[3]) / 2, (f[2] + f[4]) / 2
            if f[5] != b[5]:
                continue
            if b[5] == "ltr":
                ok = abs(fy - cy) <= 4 and 0 < cx - fx <= 16
            elif b[5] == "btt":
                ok = abs(fx - cx) <= 4 and 0 < fy - cy <= 16      # reads bottom to top: the first figure is below
            else:
                ok = abs(fx - cx) <= 4 and 0 < cy - fy <= 16
            if ok and (best is None or abs(fx - cx) + abs(fy - cy) < best[0]):
                best = (abs(fx - cx) + abs(fy - cy), w)
        if best:
            out.append((cx, cy, best[1]))
    return out


def bridges(pieces: Sequence[Any], ppi: float, grid: "Grid", max_gap_in: float = DOORWAY_MAX_IN,
            labels: Optional[Sequence[Tuple[float, float, float]]] = None,
            occluders: Optional[Sequence[Sequence[float]]] = None):
    """[(axis, a0, a1, c0, c1, thick)] - the doorways: a free end of a piece
    (nothing of the walls drawn just past it) faces a free end of another
    piece of the same axis across a gap of 0.3pt to `max_gap_in`, their
    centres within 1.5 thicknesses; each end bridges to its nearest partner
    only. `grid` holds the pieces' rectangles."""
    ends = []
    for i, p in enumerate(pieces):
        c = (p.s + p.e) / 2
        for side, al in (("a", p.a), ("b", p.b)):
            d = -1.5 if side == "a" else 1.5
            px, py = (al + d, c) if p.axis == "h" else (c, al + d)
            r, cc = grid.cell(px, py)
            hit = 0 <= r < grid.h and 0 <= cc < grid.w and grid.a[r, cc]
            if not hit:
                ends.append((i, p.axis, side, al, c, p.e - p.s))
    cand = []
    for k, (i, ax, side, al, c, t) in enumerate(ends):
        if side != "b":
            continue
        for m, (i2, ax2, side2, al2, c2, t2) in enumerate(ends):
            if ax2 != ax or side2 != "a" or i2 == i:
                continue
            g = al2 - al
            if 0.3 < g <= max_gap_in * ppi and abs(c - c2) <= 1.5 * max(t, t2):
                cand.append((g, k, m))
    cand.sort()
    if labels is not None:
        # a bridge closes a seam (<= SMALL_GAP_IN) or an OPENING: the one a size label stands beside and
        # names the width of. Each label is spent on its nearest bridge. Nothing else is guessed.
        keep, claimed = set(), {}
        for ci, (g, k, m) in enumerate(cand):
            gin = g / ppi
            if gin <= SMALL_GAP_IN:
                keep.add(ci)
                continue
            if occluders and gin <= OCCLUDED_MAX_IN and _occluded(pieces, ends, k, m, occluders):
                keep.add(ci)             # the wall runs on under a label or a dimension's white box
                continue
            _i, ax, _s, al, c, _t = ends[k]
            mx, my = ((al + ends[m][3]) / 2, (c + ends[m][4]) / 2)
            if ax != "h":
                mx, my = my, mx
            for li, (lx, ly, w) in enumerate(labels):
                d = math.hypot(lx - mx, ly - my)
                if d <= g / 2 + LABEL_REACH_PT and abs(gin - w) <= LABEL_WIDTH_TOL_IN:
                    key = (d, abs(gin - w))
                    if li not in claimed or key < claimed[li][0]:
                        claimed[li] = (key, ci)
        keep.update(ci for _k, ci in claimed.values())
        cand = [c for i, c in enumerate(cand) if i in keep]
    used = set()
    out = []
    for g, k, m in cand:
        if ("b", k) in used or ("a", m) in used:
            continue
        used.add(("b", k))
        used.add(("a", m))
        i, ax, _s, al, c, t = ends[k]
        _i2, _a, _s2, al2, c2, t2 = ends[m]
        out.append((ax, al, al2, c, c2, max(t, t2)))
    return out


def perp_bridges(pieces: Sequence[Any], ppi: float, grid: "Grid", labels: Sequence[Tuple[float, float, float]],
                 max_gap_in: float = DOORWAY_MAX_IN, taken: Sequence[Tuple[float, float, float, float]] = ()):
    """[(axis, a0, a1, c0, c1, thick)] - the doorways that stand at a CORNER: a free end of a piece (nothing of the
    walls drawn just past it) looks along its own line at the SIDE of a piece of the other axis (a partition that stops
    short of the bathroom wall it would meet, the door being the gap), across 0.3 pt to `max_gap_in`, and a size label
    (36" x 84") stands beside the gap naming a width within LABEL_WIDTH_TOL_IN of it. Each label is spent on its nearest
    gap, each end once. Nothing is guessed: with no label there is no bridge. `taken` are (x0, y0, x1, y1) boxes of
    bridges already made (collinear doorways): an end inside one is not bridged again."""
    out = []
    claimed: Dict[int, Tuple[Tuple[float, float], Any]] = {}
    cand = []
    for i, p in enumerate(pieces):
        c = (p.s + p.e) / 2
        for side, al in (("a", p.a), ("b", p.b)):
            d = -1.5 if side == "a" else 1.5
            px, py = (al + d, c) if p.axis == "h" else (c, al + d)
            r, cc = grid.cell(px, py)
            if 0 <= r < grid.h and 0 <= cc < grid.w and grid.a[r, cc]:
                continue                                    # something is drawn just past the end: not a free end
            for q in pieces:
                if q.axis == p.axis or not (q.a - 0.5 <= c <= q.b + 0.5):
                    continue
                near = q.s if side == "b" else q.e         # the face of q that the end looks at
                g = (near - al) if side == "b" else (al - near)
                if not (0.3 < g <= max_gap_in * ppi):
                    continue
                cand.append((g, i, side, al, near, c, p.e - p.s, p.axis))
    cand.sort()
    used_end = set()
    for g, i, side, al, near, c, t, ax in cand:
        if (i, side) in used_end:
            continue
        a0, a1 = (al, near) if side == "b" else (near, al)
        mx, my = ((a0 + a1) / 2, c) if ax == "h" else (c, (a0 + a1) / 2)
        if any(bx0 - 1 <= mx <= bx2 + 1 and by0 - 1 <= my <= by2 + 1 for bx0, by0, bx2, by2 in taken):
            continue
        gin = g / ppi
        best = None
        for li, (lx, ly, w) in enumerate(labels):
            d = math.hypot(lx - mx, ly - my)
            if d <= g / 2 + LABEL_REACH_PT and abs(gin - w) <= LABEL_WIDTH_TOL_IN and (best is None or d < best[0]):
                best = (d, li)
        if best is None:
            continue
        li = best[1]
        if li in claimed and claimed[li][0] <= (best[0], 0):
            continue
        claimed[li] = ((best[0], 0), (ax, a0, a1, c, c, t, (i, side)))
    for _k, (ax, a0, a1, c0, c1, t, endkey) in claimed.values():
        if endkey in used_end:
            continue
        used_end.add(endkey)
        out.append((ax, a0, a1, c0, c1, t))
    return out


def _edges(m) -> int:
    a = m.astype(np.int8)
    return int(np.abs(np.diff(a, axis=0)).sum() + np.abs(np.diff(a, axis=1)).sum()
               + a[0].sum() + a[-1].sum() + a[:, 0].sum() + a[:, -1].sum())


def measure(boxes: Sequence[tuple], grid: "Grid", br: Sequence[tuple], ppi: float,
            extra_segments: Sequence[tuple] = (), grow_pt: float = 0.0) -> Dict[str, Any]:
    """Close the rooms (`grid` holds the walls' rectangles, `br` the doorways
    bridges() found) and measure each printed room.

    -> {"rooms": [{name, value, at, oracle, status, area, diff_pct, why}],
        "matched_mask": bool raster of the matched rooms (grid cells),
        "closed": the walls' raster}.
    status: matched | disagrees | open | shared | off_plan."""
    from scipy import ndimage
    pr = printed_rooms(boxes)
    g = Grid.__new__(Grid)
    g.__dict__.update(grid.__dict__)
    g.a = grid.a.copy()
    g.segs([((((a0, c0), (a1, c1)) if ax == "h" else ((c0, a0), (c1, a1)))[0],
             (((a0, c0), (a1, c1)) if ax == "h" else ((c0, a0), (c1, a1)))[1], t)
            for ax, a0, a1, c0, c1, t in br] + list(extra_segments))
    closed0 = g.a
    dil = int(math.ceil(CLOSE_PT * g.s))
    k = 2 * dil + 1
    closed = ndimage.maximum_filter1d(ndimage.maximum_filter1d(closed0, k, axis=0), k, axis=1)
    lab, n = ndimage.label(~closed)
    slices = ndimage.find_objects(lab)
    sizes = np.bincount(lab.ravel(), minlength=n + 1)
    cellsf = (1.0 / g.s) ** 2 / (ppi * ppi) / 144.0
    seeds = []
    for kind, plist in (("oracle", pr["oracle"]), ("single", pr["single"])):
        for p in plist:
            cx, cy = p.at
            r, c = g.cell(cx, cy)
            L = 0
            if 0 <= r < g.h and 0 <= c < g.w:
                L = int(lab[r, c])
                if not L:
                    for dr in range(-8, 9):
                        for dc in range(-8, 9):
                            rr, cc = r + dr, c + dc
                            if 0 <= rr < g.h and 0 <= cc < g.w and lab[rr, cc]:
                                L = int(lab[rr, cc])
                                break
                        if L:
                            break
            seeds.append((kind, p, L, (r, c)))
    held: Dict[int, List[Any]] = {}
    for kind, p, L, _rc in seeds:
        if L:
            held.setdefault(L, []).append((kind, p))
    rooms: List[Dict[str, Any]] = []
    mask = np.zeros_like(closed0)
    once = np.zeros_like(closed0)
    regions: List[Dict[str, Any]] = []
    done: Dict[int, Tuple[float, Any]] = {}
    for kind, p, L, rc in seeds:
        row = {"name": p.name, "value": p.value, "at": [round(v, 1) for v in p.at], "oracle": kind == "oracle",
               "status": None, "area": None, "diff_pct": None, "why": "", "group": 1}
        if not (0 <= rc[0] < g.h and 0 <= rc[1] < g.w):
            row.update(status="off_plan", why="its figure is outside the drawing")
        elif not L:
            row.update(status="open", why="the figure sits on a wall")
        elif sizes[L] * cellsf > MAX_ROOM_SF:
            row.update(status="open", why="the walls measured do not close this room: it runs into the rest of the floor")
        else:
            if L not in done:
                sl = slices[L - 1]
                r0, r1 = max(sl[0].start - dil - 1, 0), min(sl[0].stop + dil + 1, g.h)
                c0, c1 = max(sl[1].start - dil - 1, 0), min(sl[1].stop + dil + 1, g.w)
                R = lab[r0:r1, c0:c1] == L
                R2 = ndimage.maximum_filter1d(ndimage.maximum_filter1d(R, k, axis=0), k, axis=1) \
                    & ~closed0[r0:r1, c0:c1]
                # a face line is drawn ON the face, so the room reaches the line's CENTRE: half the
                # pen width, along the whole boundary, is given back (grow_pt, the sheet's own pen)
                cell_pt = 1.0 / g.s
                grown = float(R2.sum()) * cellsf + _edges(R2) * cell_pt * grow_pt / (ppi * ppi) / 144.0
                done[L] = (grown, (r0, r1, c0, c1, R2))
            area, R2 = done[L]
            members = held[L]
            # one closed room may hold several printed areas (a living room and its kitchenette
            # share one space): the room is then checked against their SUM - still the sheet's
            # own figures, still within AREA_TOL
            want = sum(m[1].value for m in members)
            diff = 100.0 * (area / want - 1.0)
            ok = abs(area / want - 1.0) <= AREA_TOL
            row["group"] = len(members)
            what = (f"{p.value:g} SF printed" if len(members) == 1 else
                    f"{want:g} SF printed ({' + '.join(f'{m[1].value:g}' for m in members)})")
            row.update(status="matched" if ok else ("disagrees" if len(members) == 1 else "shared"),
                       area=round(area, 1), diff_pct=round(diff, 2),
                       why="" if ok else (f"measured {area:.1f} SF against {what} ({diff:+.1f}%)"
                                          if len(members) == 1 else
                                          f"its closed room holds {len(members)} printed areas and measures "
                                          f"{area:.1f} SF against {what} ({diff:+.1f}%)"))
            if ok:
                # a 2% match proves the closure whether the figure is printed once or twice; a wrong
                # label can only cause a refusal, never a false accept
                r0, r1, c0, c1, sub = R2
                tgt = mask if any(m[0] == "oracle" for m in members) else once
                tgt[r0:r1, c0:c1] |= sub
                if not any(rg["label"] == L for rg in regions):
                    regions.append({"label": L, "box": (r0, r1, c0, c1), "mask": sub,
                                    "names": [m[1].name for m in members], "twice": tgt is mask})
        rooms.append(row)
    return {"rooms": rooms, "matched_mask": mask, "once_mask": once, "regions": regions, "closed": closed0}
