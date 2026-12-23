"""A structural mark printed on a plan with no member of its own is an unread member, never nothing.

A plan prints a mark (CB-8, SW-1A, B-3, C-12) beside every member it means. `census` takes every mark-shaped read of a plan,
keeps the families that are shown to be member marks (one of the family is tied to a member that was read, or the family is in a
schedule of the set: no list of prefixes), and says which marks are tied and which are not. An untied mark is a member the reader
did not read, named in the coverage."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: a mark stands this close to the member it names (from the middle of the lettering to the member's outline)
TIE_IN = 30.0

_MARK = re.compile(r"^([A-Z]{1,3})\s*-?\s*0*(\d{1,3})([A-Z]?)$")


def parse_mark(text: str) -> Optional[Tuple[str, str]]:
    """("CB", "CB-8") for a mark-shaped text ("CB-08", "CB 8"), else None."""
    m = _MARK.match(str(text or "").strip().upper())
    if not m or m.group(2) == "0":
        return None
    return m.group(1), f"{m.group(1)}-{int(m.group(2))}{m.group(3)}"


def _dist_to(poly: Sequence[Sequence[float]], x: float, y: float) -> float:
    pts = list(poly)
    inside, best = False, float("inf")
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1.0)))
        best = min(best, math.hypot(ax + t * dx - x, ay + t * dy - y))
    return 0.0 if inside else best


def census(marks: Sequence[dict], elements: Sequence[dict], ppi: Optional[float], scheduled: Sequence[str] = ()) -> Dict[str, Any]:
    """{"printed", "tied": [...], "untied": [...]}. `marks` are {"text", "x", "y"} in the elements' own page points;
    `scheduled` are marks the set's schedules list. A member answers to one mark: the nearest marks take the members first."""
    found: List[dict] = []
    # longest first: a read cut short ("SW-1" of "SW-1B", turned a quarter) is the same lettering, not a second mark
    for m in sorted(marks, key=lambda m: -len((parse_mark(m.get("text")) or ("", ""))[1])):
        p = parse_mark(m.get("text"))
        if not p or any(f["mark"].startswith(p[1]) and math.hypot(f["x"] - m["x"], f["y"] - m["y"]) < 14.0 for f in found):
            continue
        found.append({"family": p[0], "mark": p[1], "x": float(m["x"]), "y": float(m["y"])})
    reach = TIE_IN * ppi if ppi else 0.0
    pairs = sorted((_dist_to(e["polygon"], f["x"], f["y"]), i, j)
                   for i, f in enumerate(found) for j, e in enumerate(elements) if e.get("element") != "slab_opening")
    tied_marks, taken = set(), set()
    for d, i, j in pairs:
        if d <= reach and i not in tied_marks and j not in taken:
            tied_marks.add(i)
            taken.add(j)
    families = {found[i]["family"] for i in tied_marks}
    families |= {p[0] for p in (parse_mark(s) for s in scheduled) if p}
    kept = [(i, f) for i, f in enumerate(found) if f["family"] in families]
    return {"printed": len(kept), "tied": [f for i, f in kept if i in tied_marks],
            "untied": [f for i, f in kept if i not in tied_marks]}


# ── lettering drawn as outlines: read from the picture, once per sheet content ──

OCR_DPI, TILE_PX, OVERLAP_PX = 150, 1280, 200
NOT_CROSS_CHECKED = "printed beam and wall marks were not cross-checked on this sheet"


def read_outlined(page, viewport: Sequence[float], read=None) -> Optional[List[dict]]:
    """Every word of the plan area as {"text", "x", "y"}, read from the picture upright and turned a quarter. Each tile's
    read is kept by its own bytes (lib.plan_ocr_cache), so a sheet is read once. None when no engine can read."""
    import io

    import numpy as np
    from PIL import Image

    from lib import plan_ocr_cache
    if read is None:
        from lib.plan_takeoff import _read_engine as read
    s = OCR_DPI / 72.0
    x1, y1 = float(viewport[2]), float(viewport[3])
    out: List[dict] = []
    answered = False
    y = float(viewport[1])
    while y < y1:
        x = float(viewport[0])
        while x < x1:
            clip = (x, y, min(x + TILE_PX / s, x1), min(y + TILE_PX / s, y1))
            img = page.render(clip, OCR_DPI)
            a = np.where(np.asarray(img.convert("L")) < 140, 0, 255).astype(np.uint8)
            if (a == 0).mean() > 0.0005:
                for turned in (False, True):
                    b = np.ascontiguousarray(np.rot90(a, 3)) if turned else a
                    buf = io.BytesIO()
                    Image.fromarray(b).save(buf, "PNG")
                    res = plan_ocr_cache.read_through(buf.getvalue(), read, params="marks1")
                    answered = answered or res is not None
                    for box, text, _score in (res or []):
                        bx, by = float(np.mean([p[0] for p in box])), float(np.mean([p[1] for p in box]))
                        if turned:
                            bx, by = by, a.shape[0] - bx
                        out.append({"text": text, "x": clip[0] + bx / s, "y": clip[1] + by / s})
            x += (TILE_PX - OVERLAP_PX) / s
        y += (TILE_PX - OVERLAP_PX) / s
    return out if answered else None


def pair_at(lines: Sequence[Tuple], x: float, y: float, ppi: float) -> Optional[List[List[float]]]:
    """The strip between two parallel lines (6 to 36 in apart, side by side for 2 ft or more) that the mark stands at:
    a member's two faces that no reader closed. None when there is none."""
    reach, near = TIE_IN * ppi, []
    for ax, ay, bx, by in lines:
        L = math.hypot(bx - ax, by - ay)
        if L >= 24 * ppi and _dist_to([(ax, ay), (bx, by)], x, y) <= reach + 36 * ppi:
            near.append((ax, ay, bx, by, L))
    best = None
    for i, (ax, ay, bx, by, L) in enumerate(near):
        ux, uy = (bx - ax) / L, (by - ay) / L
        for cx, cy, dx, dy, M in near[i + 1:]:
            if abs(ux * (dy - cy) - uy * (dx - cx)) / M > math.sin(math.radians(3)):
                continue
            off = -uy * (cx - ax) + ux * (cy - ay)
            if not 6 * ppi <= abs(off) <= 36 * ppi:
                continue
            t0, t1 = sorted((ux * (cx - ax) + uy * (cy - ay), ux * (dx - ax) + uy * (dy - ay)))
            t0, t1 = max(t0, 0.0), min(t1, L)
            if t1 - t0 < 24 * ppi:
                continue
            poly = [[ax + ux * t - uy * o, ay + uy * t + ux * o] for t, o in ((t0, 0.0), (t1, 0.0), (t1, off), (t0, off))]
            d = _dist_to(poly, x, y)
            if d <= reach and (best is None or d < best[0]):
                best = (d, [[round(a, 1), round(b, 1)] for a, b in poly])
    return best[1] if best else None


def scheduled_marks(pages: Sequence[dict]) -> List[str]:
    """The marks the set's schedules list, from the index rows that carry them."""
    out = set()
    for p in pages:
        for t in ((p.get("extraction") or {}).get("schedules") or []):
            for row in t.get("rows") or []:
                for cell in row:
                    first = str(cell or "").split()
                    if first and parse_mark(first[0]):
                        out.add(parse_mark(first[0])[1])
    return sorted(out)


_KIND_WORD = {"column": "column", "shear_wall": "shear wall", "beam": "beam"}


def cross_check(skips: Sequence[dict], pages: Sequence[dict], open_page, read=None) -> Tuple[List[dict], bool]:
    """(the plan pairs with their printed marks cross-checked, whether anything new has to be said). A pair whose sheet
    had no text marks is read from the picture; an untied mark is named, and the unread pair of lines at it is tested as
    an obstacle like any unread area. A sheet that cannot be read stays "not cross-checked"."""
    from lib import plan_structural_concrete as SC
    by_id = {str(p.get("page_id")): p for p in pages}
    scheduled = scheduled_marks(pages)
    out, changed = [], False
    for pr in skips:
        row = by_id.get(str((pr.get("s_sheet") or {}).get("page_id")))
        if pr.get("marks_checked") is not False or not row or not pr.get("ppi") or not pr.get("viewport"):
            out.append(pr)
            continue
        page = open_page(row)
        words = read_outlined(page, pr["viewport"], read)
        if words is None:
            out.append(pr)
            continue
        ppi = float(pr["ppi"])
        members = [{"element": k, "polygon": poly} for k, poly in pr.get("members") or []]
        got = census(words, members, ppi, scheduled)
        kinds: Dict[str, str] = {}
        for f in got["tied"]:
            if members:
                near = min(members, key=lambda m: _dist_to(m["polygon"], f["x"], f["y"]))
                kinds.setdefault(f["family"], _KIND_WORD.get(near["element"], "member"))
        untied, areas = [], list(pr.get("areas") or [])
        lines = None
        for f in got["untied"]:
            untied.append({"mark": f["mark"], "kind": kinds.get(f["family"], "member"), "at": [round(f["x"], 1), round(f["y"], 1)]})
            if lines is None:
                lines = [(*c["a"], *c["b"]) for c in SC._chains(SC._dash_pieces(page))] + [tuple(s) for s in SC._ink(page)["segs"]]
            poly = pair_at(lines, f["x"], f["y"], ppi)
            if poly:
                xs, ys = [p[0] for p in poly], [p[1] for p in poly]
                box = [min(xs), min(ys), max(xs), max(ys)]
                areas.append({"box": box, "cells": [box], "poly": poly, "pieces": 0, "mark": f["mark"]})
        out.append(dict(pr, untied_marks=untied, areas=areas, marks_checked=True))
        changed = True
    return out, changed
