"""A PRINTED DIMENSION AND THE MEASURED RUN AGREE (2026-12-23, walls on any set): an instrument, nothing counted.

Where a plan prints a wall's dimension and the reader measured the same run, the two must agree within the drawing's
tolerance. This finds every such pair on a page and says where they differ.

  * THE DIMENSION. Its two ends along its line (lib.plan_scale.dimension_span). Only a dimension that agrees with the
    drawing's own verified scale is used (its ends DIM_TOL of the printed length apart): a string the drafter edited,
    or one read wrongly, says nothing of a wall.
  * THE SAME RUN. The counted walls on ONE line (one axis, one centre within LINE_TOL_IN) whose first end and last end
    stand on the dimension's two ends within END_TOL_IN, and that lie within it. The line nearest the dimension's own
    line is the one it dimensions. A wall the run was read in more than one piece of (12 + 16 for one printed 28'-4")
    is reported with its pieces: the reader split what the plan prints as one.
  * AGREE. The run as drawn between the dimension's ends - each wall's span, and each gap between two walls that a
    counted wall crosses, a pier stands in, a drawn opening fills or a column stands in - within max(AGREE_MIN_IN, DIM_TOL x the printed length) of the
    printed inches, and no gap that NOTHING explains (a run counted short). The walls' counted feet past the
    dimension's ends (a corner square the run takes, its ends) are reported, beyond_in, never a disagreement.

Pure: a page (drawings, directed_word_boxes), its sheet, and floor_walls' result.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

import numpy as np

DIM_TOL = 0.015            # the dimension agrees with the scale: its ends within 1.5% of the printed length
END_TOL_IN = 1.5           # a run's end stands on a dimension's end within this
LINE_TOL_IN = 1.0          # walls on one line: centres within this
AGREE_MIN_IN = 1.0         # a printed and a measured length agree within this, or DIM_TOL of the length
REACH_FT = 40.0            # a dimension lies this near the line it dimensions
CHECK_MIN_IN = 3.0         # a disagreement this large or more is a line for the person (ruled 2026-12-23)


def printed_dimensions(page, sheet) -> List[Dict[str, Any]]:
    """[{text, inches, axis, a, b, line, viewport, ppi}] - every dimension whose ends agree with its viewport's scale."""
    from lib import plan_scale as ps
    boxes = getattr(page, "directed_word_boxes", None)
    if not boxes:
        return []                                  # no words on the page: no printed dimension
    boxes = ps.join_dimensions(boxes)              # 5' - 6" printed in pieces is one dimension
    S, lay = ps._segments(page)
    if not len(S):
        return []
    pieces = {True: ps._axis_pieces(S, True), False: ps._axis_pieces(S, False)}
    out = []
    for i, text, inches in ps.dimension_words(boxes):
        b = boxes[i]
        cx, cy = (b[1] + b[3]) / 2, (b[2] + b[4]) / 2
        vp = next((v for v in sheet.viewports if v.verified and v.pt_per_in and
                   v.drawing_bbox[0] <= cx <= v.drawing_bbox[2] and v.drawing_bbox[1] <= cy <= v.drawing_bbox[3]), None)
        if vp is None or inches <= 0:
            continue
        span, _why = ps.dimension_span(b, S, lay, pieces)
        if not span:
            continue
        lo, hi, line, horiz = span
        if abs((hi - lo) / (inches * vp.pt_per_in) - 1.0) > DIM_TOL:
            continue
        out.append({"text": text, "inches": float(inches), "axis": "h" if horiz else "v", "a": lo, "b": hi,
                    "line": line, "viewport": vp.title, "ppi": float(vp.pt_per_in)})
    return out


def _run(w) -> tuple:
    """The run the wall COUNTS along its axis (its corner squares and absorbed ends in), else its pieces' extent."""
    if w.get("from_pt") is not None:
        return float(w["from_pt"]), float(w["to_pt"])
    return _span(w)


def _span(w) -> tuple:
    """The wall as DRAWN along its axis: a printed dimension runs to drawn faces."""
    rs = w["pieces"]
    if w["axis"] == "h":
        return min(r[0] for r in rs), max(r[2] for r in rs)
    return min(r[1] for r in rs), max(r[3] for r in rs)


def compare(page, sheet, res: Dict[str, Any], dims: Optional[Sequence[Dict[str, Any]]] = None,
            openings: Optional[Sequence[tuple]] = None) -> List[Dict[str, Any]]:
    """[{text, printed_in, measured_in, diff_in, agrees, walls: [lf...], types, axis, line, a, b}] - one per printed
    dimension that dimensions a run the reader measured (see the module note)."""
    dims = printed_dimensions(page, sheet) if dims is None else dims
    if openings is None:
        from lib import plan_walls as pw
        openings = list(pw.opening_boxes(page, plain=True)) + [
            tuple(n["rect"]) for n in res.get("not_counted") or [] if str(n.get("why", "")).startswith("window")]
    columns = column_boxes(page)
    walls = [w for w in res.get("walls") or [] if w.get("pieces") and w.get("status") != "not_counted"]
    out = []
    for d in dims:
        ppi = d["ppi"]
        end, ltol = END_TOL_IN * ppi, LINE_TOL_IN * ppi
        on = [w for w in walls if w["axis"] == d["axis"]]
        lines: Dict[float, List[Dict[str, Any]]] = {}
        for w in on:
            a, b = _span(w)
            if a < d["a"] - end or b > d["b"] + end or abs(w["center_pt"] - d["line"]) > REACH_FT * 12 * ppi:
                continue
            key = next((k for k in lines if abs(k - w["center_pt"]) <= ltol), w["center_pt"])
            lines.setdefault(key, []).append(w)
        best = None
        for c, ws in lines.items():
            a = min(_span(w)[0] for w in ws)
            b = max(_span(w)[1] for w in ws)
            if abs(a - d["a"]) > end or abs(b - d["b"]) > end:
                continue
            if best is None or abs(c - d["line"]) < abs(best[0] - d["line"]):
                best = (c, sorted(ws, key=lambda w: _span(w)[0]))
        if best is None:
            continue
        ws = best[1]
        # THE RUN AS DRAWN between the dimension's ends: each wall's own span (its joints, bridged doorways and
        # windows inside it are the wall's), then each gap between two walls - a counted wall crossing it (the square
        # is that wall's), an opening drawn in it (a door or a window, never wall), or NOTHING: a run counted short
        lo, hi = d["a"], d["b"]
        spans = [(max(_run(w)[0], lo), min(_run(w)[1], hi)) for w in ws]
        covered = sum(max(0.0, y - x) for x, y in spans) / ppi
        crossed = opened = columned = unexplained = 0.0
        holes = []
        band = _band(ws[0], d["axis"])
        # ... and the stretches between the dimension's ends and the run's: a wall that took the corner square there
        # (the run was cut back to its face) stands in it
        edges = [(lo, lo)] + sorted(spans) + [(hi, hi)]
        for (x0, x1), (y0, _y1) in zip(edges, edges[1:]):
            if y0 - x1 <= 0.5:
                continue
            g = (y0 - x1) / ppi
            if any(x["axis"] != d["axis"] and _crosses(x, d["axis"], x1, y0, band) for x in walls) \
                    or _in_line(walls, ws, d["axis"], x1, y0, band):
                crossed += g
            elif _opened(openings, d["axis"], x1, y0, band):
                opened += g
            elif _opened(columns, d["axis"], x1, y0, band):
                columned += g                       # a column in the wall: the columns lane's, never wall
            else:
                unexplained += g
                holes.append((round(x1, 1), round(y0, 1)))
        measured = covered + crossed + opened + columned
        diff = measured - d["inches"]
        tol = max(AGREE_MIN_IN, DIM_TOL * d["inches"])
        counted = sum(w["lf"] + (w.get("opening_lf") or 0.0) for w in ws) * 12
        out.append({"text": d["text"], "printed_in": round(d["inches"], 2), "measured_in": round(measured, 2),
                    "diff_in": round(diff, 2), "agrees": abs(diff) <= tol and unexplained <= tol,
                    "uncounted_gap_in": round(unexplained, 2), "opening_gap_in": round(opened, 2),
                    "crossed_in": round(crossed, 2), "column_gap_in": round(columned, 2),
                    # the walls' counted feet past the dimension's ends: corner squares and ends the run takes
                    "beyond_in": round(counted - covered, 2),
                    "split": len(ws) > 1, "walls": [w["lf"] for w in ws], "types": [w.get("type") for w in ws],
                    "axis": d["axis"], "line": round(best[0], 1), "a": round(lo, 1), "b": round(hi, 1),
                    "viewport": d["viewport"], "uncounted_at": holes, "band": [round(band[0], 1), round(band[1], 1)],
                    "ppi": ppi,
                    "drawn_in_gaps": sorted(drawn_in(page, d["axis"], band, holes))})
    return out


def checks(page, sheet, res: Dict[str, Any], pairs: Optional[Sequence[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """THE LINES TO CHECK (ruled 2026-12-23): each printed dimension the counted run disagrees with by CHECK_MIN_IN or
    more, once the drawing's own explanation is taken out - a gap between two walls in which nothing wall-like is drawn
    (no layer whose role is wall, no hatch) is OPEN: the dimension runs across an opening the reader rightly left out.
    A gap holding wall hatch or a wall layer is not open. -> the pairs (compare) with open_in, residual_in and `say`,
    the line for the person. Nothing here is counted or asked."""
    pairs = compare(page, sheet, res) if pairs is None else pairs
    out = []
    for q in pairs:
        if q["agrees"]:
            continue
        open_in, held = 0.0, []
        for h in q.get("uncounted_at") or ():
            lay = drawn_in(page, q["axis"], q["band"], [h])
            if any(_wall_like(x) for x in lay):
                held.append(((h[1] - h[0]) / q["ppi"], sorted(x for x in lay if _wall_like(x))))
            else:
                open_in += (h[1] - h[0]) / q["ppi"]
        residual = q["diff_in"] + open_in
        if abs(residual) < CHECK_MIN_IN:
            continue
        out.append({**q, "open_in": round(open_in, 2), "residual_in": round(residual, 2),
                    "say": _say_check(q, open_in, held)})
    return out


def _say_check(q: Dict[str, Any], open_in: float, held) -> str:
    """The line for the person: what the plan prints, what the app counts, what is open and what is drawn uncounted."""
    from lib.plan_wall_legend import _fi as fmt_in
    parts = [f"The plan prints {q['text']} here; the app counts {fmt_in(q['printed_in'] + q['diff_in'])} of wall and "
             f"opening on that line"]
    if open_in > 0:
        parts.append(f"{fmt_in(open_in)} of it is open (nothing wall-like drawn there)")
    for g, lay in held:
        parts.append(f"{fmt_in(g)} between walls holds {', '.join(lay)} and is not counted")
    return "; ".join(parts) + "; check."


def _wall_like(layer: str) -> bool:
    from lib import plan_walls as pw
    return pw.role_of(layer) == "wall" or "HATCH" in layer.upper() or "PATT" in layer.upper().split("-")


def drawn_in(page, axis: str, band, holes) -> set:
    """The layers drawn inside the uncounted gaps (each wholly in a gap's box): what the person is shown it holds."""
    from lib import plan_walls as pw
    got = set()
    s, e = band
    for d in getattr(page, "drawings", None) or ():
        x0, y0, x1, y1 = d["rect"]
        a0, a1, t0, t1 = (x0, x1, y0, y1) if axis == "h" else (y0, y1, x0, x1)
        for g0, g1 in holes:
            if a0 >= g0 + 1.0 and a1 <= g1 - 1.0 and t0 >= s - 0.5 and t1 <= e + 0.5:   # not the walls' own ends
                got.add(pw.own_layer_name(d.get("layer")))
    return got


def line_for_person(q: Dict[str, Any]) -> str:
    """The named line for a disagreement: what the plan prints, what the app counts there, what is drawn in the gap."""
    from lib.plan_wall_legend import _fi as fmt_in
    held = ", ".join(q.get("drawn_in_gaps") or ()) or "nothing"
    return (f"The plan prints {q['text']} here; the app counts {fmt_in(q['printed_in'] + q['diff_in'])} of wall and "
            f"opening on that line ({fmt_in(q['uncounted_gap_in'])} between walls holds {held}); check.")


def column_boxes(page) -> List[tuple]:
    """A column's box: a layer whose role is column (lib.plan_space_layers.role_of: decided once), or a dark solid fill."""
    from lib import plan_walls as pw
    out = list(pw.solid_boxes(page))
    for d in getattr(page, "drawings", None) or ():
        if pw.role_of(d.get("layer")) == "column":
            out.append(tuple(d["rect"]))
    return out


def _band(w: Dict[str, Any], axis: str) -> tuple:
    i0, i1 = (1, 3) if axis == "h" else (0, 2)
    return (min(min(r[i0], r[i1]) for r in w["pieces"]), max(max(r[i0], r[i1]) for r in w["pieces"]))


def _opened(openings: Sequence[tuple], axis: str, g0: float, g1: float, band: tuple) -> bool:
    """Do drawn openings (doors, windows) cover the gap g0..g1 of a run on `axis` (half of it, within a wall's
    thickness of its band)."""
    near = max(1.0, band[1] - band[0])
    cov = []
    for b in openings:
        a0, a1 = (b[0], b[2]) if axis == "h" else (b[1], b[3])
        c0, c1 = (b[1], b[3]) if axis == "h" else (b[0], b[2])
        if c0 <= band[1] + near and c1 >= band[0] - near and min(a1, g1) > max(a0, g0):
            cov.append((max(a0, g0), min(a1, g1)))
    cov.sort()
    tot, end = 0.0, None
    for x, y in cov:
        if end is None or x > end:
            tot += y - x
            end = y
        elif y > end:
            tot += y - end
            end = y
    return tot >= 0.5 * (g1 - g0)


def _in_line(walls, ws, axis: str, g0: float, g1: float, band: tuple) -> bool:
    """Do counted walls on this axis, other than the run's, overlapping its band (a pier, a column wrap - a thicker
    wall standing in line) cover the gap: those feet are that wall's."""
    cov = []
    for x in walls:
        if x["axis"] != axis or any(x is w for w in ws):
            continue
        b0, b1 = _band(x, axis)
        if min(b1, band[1]) - max(b0, band[0]) < 0.5 * (band[1] - band[0]):
            continue
        a0, a1 = _span(x)
        if min(a1, g1) > max(a0, g0):
            cov.append((max(a0, g0), min(a1, g1)))
    return sum(y - x for x, y in cov) >= 0.9 * (g1 - g0) if cov else False


def _crosses(x: Dict[str, Any], axis: str, g0: float, g1: float, band: tuple) -> bool:
    """Does counted wall `x` (the other axis) stand in the gap g0..g1 of a run on `axis` whose band is `band`."""
    lo, hi = _run(x)                                                    # what x counts, its corner squares in
    for r in x["pieces"]:
        a0, a1 = (r[0], r[2]) if axis == "h" else (r[1], r[3])          # x's thickness, along the run
        b0, b1 = (r[1], r[3]) if axis == "h" else (r[0], r[2])          # x's length, across the run
        b0, b1 = min(b0, lo), max(b1, hi)
        if a0 <= g0 + 1.0 and a1 >= g1 - 1.0 and b0 <= band[1] + 1.0 and b1 >= band[0] - 1.0:
            return True
    return False


def summary(pairs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    diffs = np.array([p["diff_in"] for p in pairs], dtype=float) if pairs else np.zeros(0)
    return {"pairs": len(pairs), "agree": sum(1 for p in pairs if p["agrees"]),
            "split": sum(1 for p in pairs if p["split"]),
            "worst_in": round(float(np.max(np.abs(diffs))), 2) if len(diffs) else 0.0}
