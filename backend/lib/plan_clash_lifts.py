"""An elevator's door opening on the architect's plan that the structural plan draws as solid concrete.

An elevator has no swinging leaf, so the door checks do not see its doors. What the architect draws is a gap in the wall: two jambs across the wall's whole
thickness, the wall's faces running up to them from outside, one face at least open between them, the sliding doors as one or more lines along the wall,
and the word for the elevator on one side. Where a structural wall runs across the whole of that gap there is a line of its own. It is always a place to
check on site: a structural plan often draws the beam over the opening in the same way."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_more as M

KIND = "elevator_openings"
#: the clear width of an elevator's doors (in), and the thickness of the wall they stand in
WIDE_IN, THICK_IN = (28.0, 66.0), (4.0, 20.0)
#: how far the word for the elevator may stand from the middle of its doors, across the wall and along it (in)
WORD_ACROSS_IN, WORD_ALONG_IN = 110.0, 48.0
#: two lines are at one place across the wall when they are no further apart than this (in)
SAME_IN = 0.75
#: a face of the wall is drawn for at least this much beside a jamb (in)
FACE_IN = 4.0
SAME_PLACE_IN = 24.0
_LIFT = re.compile(r"\b(?:ELEVATORS?|ELEV|LIFT|HOISTWAY)\b", re.I)
_NO_LIFT = re.compile(r"\b(?:LOBBY|MACHINE|ROOM|RM|CONTROL|VESTIBULE|PIT|DETAILS?|SECTION|PLAN|EL)\b", re.I)


def lift_words(labels: Sequence[dict]) -> List[Tuple[float, float]]:
    """Where a plan prints the word for an elevator, and not for its lobby or its machine room."""
    return [(float(l["x"]), float(l["y"])) for l in labels or () if _LIFT.search(str(l.get("text") or "")) and not _NO_LIFT.search(str(l.get("text") or ""))]


def _covered(runs: Sequence[Tuple[float, float]], a: float, b: float) -> float:
    """How much of a..b the runs cover."""
    got, at = 0.0, a
    for p, q in sorted(runs):
        p, q = max(p, at), min(q, b)
        if q > p:
            got += q - p
            at = q
    return got


def door_gaps(S: np.ndarray, x: float, y: float, ppi: float) -> List[Dict[str, Any]]:
    """The elevator doors drawn round one word: [{"mid", "wide_in", "thick_in", "ends": the middles of the two jambs, "corners"}] in page points."""
    from lib import plan_clash_rooms as R
    reach = (max(WORD_ACROSS_IN, WORD_ALONG_IN) + WIDE_IN[1]) * ppi
    if not len(S):
        return []
    near = S[(np.minimum(S[:, 0], S[:, 2]) <= x + reach) & (np.maximum(S[:, 0], S[:, 2]) >= x - reach) & (np.minimum(S[:, 1], S[:, 3]) <= y + reach) & (np.maximum(S[:, 1], S[:, 3]) >= y - reach)]
    out: List[Dict[str, Any]] = []
    for deg in R._bases(near, 24.0, ppi, 4):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        a = np.stack([((near[:, 0] - x) * c + (near[:, 1] - y) * s) / ppi, (-(near[:, 0] - x) * s + (near[:, 1] - y) * c) / ppi], 1)
        b = np.stack([((near[:, 2] - x) * c + (near[:, 3] - y) * s) / ppi, (-(near[:, 2] - x) * s + (near[:, 3] - y) * c) / ppi], 1)
        back = lambda u, v: (x + (u * c - v * s) * ppi, y + (u * s + v * c) * ppi)
        level = np.abs(a[:, 1] - b[:, 1]) <= 0.3
        lv, l0, l1 = (a[level, 1] + b[level, 1]) / 2, np.minimum(a[level, 0], b[level, 0]), np.maximum(a[level, 0], b[level, 0])
        up = (np.abs(a[:, 0] - b[:, 0]) <= 0.3) & (np.abs(a[:, 1] - b[:, 1]) >= THICK_IN[0]) & (np.abs(a[:, 1] - b[:, 1]) <= THICK_IN[1])
        jambs = sorted({(round(float(u), 1), round(float(p), 1), round(float(q), 1)) for u, p, q in zip((a[up, 0] + b[up, 0]) / 2, np.minimum(a[up, 1], b[up, 1]), np.maximum(a[up, 1], b[up, 1]))
                        if abs(u) <= WORD_ALONG_IN + WIDE_IN[1] and abs((p + q) / 2) <= WORD_ACROSS_IN})

        def at(v):
            k = np.abs(lv - v) <= SAME_IN
            return list(zip(l0[k].tolist(), l1[k].tolist()))
        for i, (u0, p0, q0) in enumerate(jambs):
            for u1, p1, q1 in jambs[i + 1:]:
                w = u1 - u0
                if w > WIDE_IN[1]:
                    break
                if w < WIDE_IN[0] or abs(p0 - p1) > SAME_IN or abs(q0 - q1) > SAME_IN or abs((u0 + u1) / 2) > WORD_ALONG_IN or p0 - 2 <= 0 <= q0 + 2:
                    continue
                faces = [at(v) for v in ((p0 + p1) / 2, (q0 + q1) / 2)]
                if not all(_covered(f, u0 - FACE_IN, u0) >= FACE_IN - 1 and _covered(f, u1, u1 + FACE_IN) >= FACE_IN - 1 for f in faces):
                    continue                                # the wall does not run on from both jambs
                if min(_covered(f, u0, u1) for f in faces) > 0.1 * w:
                    continue                                # both faces run on across it: no gap
                rows = sorted({round(float(v), 1) for v in lv[(lv > p0 + SAME_IN) & (lv < q0 - SAME_IN)]} | {round((p0 + p1) / 2, 1), round((q0 + q1) / 2, 1)})
                if max((_covered(at(v), u0, u1) for v in rows), default=0.0) < 0.85 * w:
                    continue                                # nothing stands in it: an open way through, no doors
                inner = [z for z in jambs if u0 + 2 < z[0] < u1 - 2 and abs(z[1] - p0) <= SAME_IN and abs(z[2] - q0) <= SAME_IN]
                if inner:
                    continue
                vm = (p0 + q0 + p1 + q1) / 4
                g = {"mid": back((u0 + u1) / 2, vm), "wide_in": w, "thick_in": q0 - p0, "ends": [back(u0, vm), back(u1, vm)], "corners": [back(u0, p0), back(u1, p0), back(u1, q0), back(u0, q0)]}
                if all(math.dist(g["mid"], o["mid"]) > 6.0 * ppi for o in out):
                    out.append(g)
    return out


def solid_across(poly: Sequence[Sequence[float]], gap: Dict[str, Any], beyond_in: float, ppi: float) -> bool:
    """Whether the structural outline runs across the whole gap, and `beyond_in` further at both ends."""
    from lib import plan_structural_concrete as SC
    (x0, y0), (x1, y1) = gap["ends"]
    n = math.dist((x0, y0), (x1, y1)) or 1.0
    ux, uy = (x1 - x0) / n, (y1 - y0) / n
    e = beyond_in * ppi
    pts = np.array([(x0 + ux * t, y0 + uy * t) for t in np.linspace(-e, n + e, 25)])
    return bool(SC.inside([tuple(map(float, p)) for p in poly], pts).all())


def _told(ctx: M.Ctx, track: Any, page: str, gap: Dict[str, Any], ppi: float) -> bool:
    """The comparison of the two plans has a place on this sheet that marks this very opening."""
    from lib import plan_structural_concrete as SC
    at = np.array([gap["mid"]])
    for r in (ctx.result or {}).get("plan_differences") or []:
        crop = r.get("crop") or {}
        if r.get("track") == track and str(crop.get("page_id")) == page and r.get("status") in (M.FLAG, M.SITE, M.DIFFERENCE):
            if any(len(p) >= 3 and SC.inside([tuple(map(float, q)) for q in p], at)[0] for p in crop.get("hits") or []):
                return True
    return False


def clash_more(ctx: M.Ctx) -> Dict[str, List[dict]]:
    from lib import plan_clash as C
    from lib import plan_clash_concrete as X
    from lib import plan_clash_rooms as R
    from lib import plan_floor_order as FO
    walls: Dict[Tuple[Any, str], List[dict]] = defaultdict(list)
    for r in (ctx.gated or {}).get("structure") or []:
        if r.get("element") == "shear_wall" and r.get("polygon_a") and (r.get("attrs") or {}).get("material") == "concrete" and (r.get("attrs") or {}).get("drawn_as") != "below":
            walls[(r.get("track"), str((r.get("a_sheet") or {}).get("page_id")))].append(r)
    found: List[Dict[str, Any]] = []
    done: Dict[Any, Dict[str, List[str]]] = defaultdict(dict)
    lines: List[dict] = []
    for (track, pid), rows in walls.items():
        ppi = X._ppi(ctx.scales, pid)
        words = lift_words((ctx.facts.get("labels") or {}).get(pid))
        if not ppi or not words or ctx.open_page is None:
            continue
        box = lambda p: (min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p))
        reach = (WORD_ACROSS_IN + 24.0) * ppi
        words = [w for w in words if any(b[0] - reach <= w[0] <= b[2] + reach and b[1] - reach <= w[1] <= b[3] + reach for b in (box(r["polygon_a"]) for r in rows))]
        page_row = next((p for p in ctx.pages if str(p.get("page_id")) == pid), None)
        if not words or page_row is None:
            continue
        page = None
        try:
            page = ctx.open_page(page_row)
            S = R.segments(page.drawings)
        except Exception:                                   # that this sheet could not be opened is said by the checks that need all of it
            continue
        finally:
            if hasattr(page, "close"):
                page.close()
        gaps: List[Dict[str, Any]] = []
        for w in words:
            gaps += [g for g in door_gaps(S, *w, ppi) if all(math.dist(g["mid"], o["mid"]) > 6.0 * ppi for o in gaps)]
        if not gaps:
            continue
        for fl in sorted({X.floor_of_level(r.get("level")) for r in rows}, key=FO.rank):
            done[track].setdefault(pid, []).append(fl)
            for g in gaps:
                r = next((r for r in rows if X.floor_of_level(r.get("level")) == fl and solid_across(r["polygon_a"], g, max(1.0, R._err_in(r.get("registration"), ppi)), ppi)), None)
                if r is not None and not _told(ctx, track, pid, g, ppi):
                    found.append({"track": track, "floor": fl, "gap": g, "row": r, "page": page_row, "ppi": ppi})
    items: List[dict] = []
    left = list(found)
    while left:
        f = left.pop(0)
        g = [f] + [q for q in left if q["track"] == f["track"] and abs(q["ppi"] - f["ppi"]) < 0.01 and math.dist(q["gap"]["mid"], f["gap"]["mid"]) <= SAME_PLACE_IN * f["ppi"]]
        left = [q for q in left if not any(q is o for o in g)]
        floors = sorted({q["floor"] for q in g}, key=FO.rank)
        s_no = R._names(list(dict.fromkeys(M._no((q["row"].get("s_sheet") or {}).get("sheet_number")) for q in g)))
        a_no = R._names(list(dict.fromkeys(M._no(q["page"].get("sheet_number")) for q in g)))
        many_s, many_a = " and " in s_no, " and " in a_no
        lo, hi = min(q["gap"]["wide_in"] for q in g), max(q["gap"]["wide_in"] for q in g)
        wide = R._ft(lo) if hi - lo < 1.0 else f"{R._ft(lo)} to {R._ft(hi)}"
        items.append(M.item(
            kind=KIND, key=(str(f["page"].get("page_id")), round(f["gap"]["mid"][0] / 12), round(f["gap"]["mid"][1] / 12)), track=f["track"], floors=floors,
            sheets=[*dict.fromkeys((q["row"].get("s_sheet") or {}).get("sheet_number") for q in g), *dict.fromkeys(q["page"].get("sheet_number") for q in g)],
            title="Concrete wall drawn across an elevator's door opening", place="At the elevator",
            story=[f"{a_no} draw{'' if many_a else 's'} an opening {wide} wide for the elevator's doors here; {s_no} draw{'' if many_s else 's'} the concrete wall solid across it.",
                   "Ask the engineer to show the opening before the wall is formed: the structural plan may show only the beam over the doors."],
            status=M.SITE, rank=M.STRUCTURE, tag=f["row"].get("tag"),
            crop=M.picture(f["page"].get("page_id"), f["page"].get("sheet_number"), *f["gap"]["mid"], half=(150.0, 110.0), member=f["row"]["polygon_a"], hits=[f["gap"]["corners"]]),
            detail=[("In the picture", "the wall of the structural plan in orange, the opening of the floor plan in pink")]))
    for track, by in done.items():
        floors = sorted({f for v in by.values() for f in v}, key=FO.rank)
        lines.append(M.compared(KIND, track=track, text=f"the elevator door openings that could be read on the floor plans against the concrete walls, {C.floors_words(floors)}", page_ids=list(by)))
    return {"items": items, "lines": lines}


def said_once(rows: Sequence[dict], differences: Sequence[dict], scales: Dict[str, float]) -> List[dict]:
    """The places of the comparison of the two plans, without a wall core whose EVERY stretch with no concrete on the architect's plan is the doors of an
    elevator that has its own line here, on each of its floors. A core with any other such stretch, or on any other floor, stays."""
    from lib import plan_structural_concrete as SC
    lifts = [r for r in rows if r.get("kind") == KIND and r.get("record_type") == "clash_more_item" and (r.get("crop") or {}).get("hits")]

    def same(d: dict, at: dict) -> bool:
        page = str((d.get("crop") or {}).get("page_id"))
        ppi = scales.get(page)
        for r in lifts:
            box = r["crop"]["hits"][0]
            if ppi and r.get("track") == d.get("track") and str(r["crop"].get("page_id")) == page and {str(f) for f in d.get("floors") or []} <= {str(f) for f in r.get("floors") or []}:
                wide = math.dist(box[0], box[1]) / ppi
                if abs(wide - at["long_in"]) <= 6.0 and SC.inside([tuple(map(float, q)) for q in box], np.array([at["centre"]], dtype=float))[0]:
                    return True
        return False
    return [d for d in differences if not (d.get("bare_at") and d.get("status") == M.DIFFERENCE and all(same(d, at) for at in d["bare_at"]))]


__all__ = ["KIND", "clash_more", "door_gaps", "lift_words", "said_once", "solid_across"]
