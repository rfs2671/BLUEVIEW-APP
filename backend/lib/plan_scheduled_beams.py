"""CONCRETE BEAMS PROVEN BY THE BEAM SCHEDULE.

A framing plan draws a concrete beam that hangs under its slab as two broken lines and writes the beam's mark between them; the BEAM SCHEDULE of the sheet,
or of the set, has a row for that mark with its width. Two broken lines alone prove nothing: a step in the slab, a wall below and a strip of reinforcing
are drawn the same way. So a band is a beam only when all of this is there:

    the mark     it stands between the two lines, and it is a row of the schedule
    the width    the lines are as far apart as that row says
    both ends    each end reaches a column, a wall or another such beam, or both lines stop together there

Anything else is no beam, and its mark is given back with the reason, so that the sheet can say which beams nothing was held against. The two lines at a
mark are found by lib.plan_sleeve_beams, which the sleeve drawing uses too. Pure: a page's lines and words in, plain data out."""
from __future__ import annotations

import logging
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_sleeve_beams as SB

log = logging.getLogger(__name__)

#: the drawn width and the schedule's agree to this (real in)
WIDTH_IN = 1.0
#: an end is ON a member or another beam when it is this near its outline (page points)
ON_PT = 4.0
#: both lines of a band stop together when their ends are this near one another (page points): the gap of a broken line, once
TOGETHER_PT = SB.GAP_PT
#: a beam is at least this many times as long as it is wide, or a shorter one that reaches from member to member
LONG = 2.0

_MARK_HEAD = {"MARK", "BEAM", "TAG", "NO", "NO.", "BM", "BEAM NO", "BEAM NO.", "BEAM MARK"}
_WIDE_HEAD = {"WIDTH", "B", "W", "B (IN)", "WIDTH (IN)", "W (IN)", "BREADTH"}
_DEEP_HEAD = {"DEPTH", "D", "H", "D (IN)", "DEPTH (IN)", "H (IN)", "HEIGHT"}
_SIZE_HEAD = {"SIZE", "SIZE (IN)", "BXD", "B X D", "WXD", "W X D", "BXH", "B X H"}
_NAME = re.compile(r"^(?=.*[A-Z])[A-Z0-9]{1,5}(?:[ -]?\d{1,3}[A-Z]?)$")
_QUOTES = str.maketrans({"”": '"', "“": '"', "″": '"', "’": "'", "‘": "'", "′": "'"})


def _plain(t: Any) -> str:
    return re.sub(r"\s+", " ", str(t or "").upper().translate(_QUOTES)).strip()


def _head(t: str) -> str:
    return _plain(t).replace('"', "").strip(" .:")


def inches(t: Any) -> Optional[float]:
    """12" -> 12, 1'-6" -> 18, 10 1/2" -> 10.5; None for every other text."""
    s = _plain(t)
    m = re.fullmatch(r"(?:(\d{1,2})'\s*-?\s*)?(?:(\d{1,3})(?:\s+(\d)/(\d{1,2}))?\s*\"?)?", s)
    if not m or not s or not (m.group(1) or m.group(2)):
        return None
    v = 12.0 * int(m.group(1) or 0) + int(m.group(2) or 0) + (int(m.group(3)) / int(m.group(4)) if m.group(3) and int(m.group(4)) else 0.0)
    return v if 0 < v <= 120 else None


def name_of(t: Any) -> str:
    """A mark as it is compared: 5BM-9, "5BM - 9" and 5BM9 are one."""
    return re.sub(r"[\s-]+", "", _plain(t)).strip("().,")


def _family(k: str) -> str:
    """The letters of a mark: 5BM9 and 6BM9 are one family, B12 (a bath, a window) is another."""
    return re.sub(r"[^A-Z]", "", k)


def _cells(boxes: Sequence[tuple]) -> List[Tuple[str, float, float, float, float]]:
    """The words written across the page, those of one line that stand together joined: [(text, x0, y0, x1, y1)]."""
    ws = sorted(((_plain(b[0]), float(b[1]), float(b[2]), float(b[3]), float(b[4])) for b in boxes if (b[5] if len(b) > 5 else "ltr") not in ("btt", "ttb") and _plain(b[0])),
                key=lambda w: (round((w[2] + w[4]) / 2), w[1]))
    lines: List[List[tuple]] = []
    for w in sorted(ws, key=lambda w: (w[2] + w[4]) / 2):
        h = w[4] - w[2]
        if lines and abs((w[2] + w[4]) / 2 - sum((q[2] + q[4]) / 2 for q in lines[-1]) / len(lines[-1])) <= 0.35 * h:
            lines[-1].append(w)
        else:
            lines.append([w])
    out = []
    for ln in lines:
        run: List[tuple] = []
        for w in sorted(ln, key=lambda w: w[1]):
            if run and w[1] - run[-1][3] > 0.7 * min(w[4] - w[2], run[-1][4] - run[-1][2]):
                out.append(run)
                run = []
            run.append(w)
        if run:
            out.append(run)
    return [(" ".join(q[0] for q in r), min(q[1] for q in r), min(q[2] for q in r), max(q[3] for q in r), max(q[4] for q in r)) for r in out]


def _both(old: dict, new: dict) -> dict:
    """One row of two that carry the same mark. Two widths, or two depths, are none; `depths`: what was printed, when it is more than one."""
    printed = list(dict.fromkeys(d for r in (old, new) for d in r.get("depths") or [r["depth_in"]] if d is not None))
    out = {k: v for k, v in old.items() if k != "depths"}
    out.update(width_in=old["width_in"] if old["width_in"] == new["width_in"] else None, depth_in=printed[0] if len(printed) == 1 and not isinstance(printed[0], str) else None)
    return dict(out, depths=printed) if len(printed) > 1 or printed and isinstance(printed[0], str) else out


def two_depths(row: dict) -> Optional[str]:
    """Why a row of the schedule gives no depth although it prints one; None when that is not so."""
    ds = row.get("depths") or []
    if len(ds) < 2:
        return None
    return f"the beam schedule prints {'two' if len(ds) == 2 else 'several'} depths for this mark (" + " and ".join(d if isinstance(d, str) else f"{d:g} in" for d in ds) + ")"


def schedule(boxes: Sequence[tuple]) -> Dict[str, Any]:
    """{"rows": {mark: {"mark", "width_in", "depth_in"}}, "areas": [the tables' boxes], "unread": why a table that is titled so gave nothing}.
    A table is read only under its own title and its own column heads; a mark that two rows give different widths has none, and so has one with two depths ("depths": both)."""
    cells = _cells(boxes)
    rows: Dict[str, dict] = {}
    areas: List[Tuple[float, float, float, float]] = []
    why = None
    for t, x0, y0, x1, y1 in cells:
        if not re.search(r"\bBEAMS? SCHED(?:ULE|\.)?$", t) or re.search(r"\bSEE\b|\bPER\b|\bAND\b|\bREFER\b|LIGHT GAUGE|\bGAUGE\b|STEEL|LINTEL|LINK", t):
            continue
        h, cx = y1 - y0, (x0 + x1) / 2
        under = [c for c in cells if 0 < c[2] - y0 <= 14 * h and c[2] >= y1 - 0.3 * h]
        heads = [(k, c) for c in under for k, ws in (("mark", _MARK_HEAD), ("wide", _WIDE_HEAD), ("deep", _DEEP_HEAD), ("size", _SIZE_HEAD)) if _head(c[0]) in ws]
        best = None
        for _k, m in [q for q in heads if q[0] == "mark"]:
            near = {k: min((c for q, c in heads if q == k and c[1] > m[1] and abs(c[2] - m[2]) <= 6 * h and c[1] - m[3] <= 40 * h), key=lambda c: c[1], default=None) for k in ("wide", "deep", "size")}
            if near["wide"] or near["size"]:
                off = abs(cx - m[1])
                if best is None or off < best[0]:
                    best = (off, m, near)
        if best is None:
            why = why or "its column heads (mark and width) could not be read"
            continue
        _off, m, near = best
        head_y = max(c[4] for c in (m, near["wide"], near["size"]) if c)
        mid = lambda c: (c[1] + c[3]) / 2                                 # noqa: E731
        got = 0
        last = head_y
        half = max((m[3] - m[1]) / 2 + 2 * (m[4] - m[2]), 3 * (m[4] - m[2]))
        for c in sorted((c for c in cells if c[2] >= head_y - 1 and abs(mid(c) - mid(m)) <= half), key=lambda c: c[2]):
            if c[2] - last > 12 * h:                                      # the table has ended
                break
            if not _NAME.match(c[0]):
                continue
            line = [q for q in cells if q is not c and min(q[4], c[4]) - max(q[2], c[2]) > -0.9 * (c[4] - c[2]) and q[1] > c[3] - 1]
            under_head = lambda hd: min((q for q in line if abs(mid(q) - mid(hd)) <= max(hd[3] - hd[1], 4 * (hd[4] - hd[2]))), key=lambda q: abs(mid(q) - mid(hd)) + abs(q[2] - c[2]), default=None)      # noqa: E731
            wide = deep = said = None                                     # `said`: a depth cell that prints something else than a length
            if near["wide"]:
                q = under_head(near["wide"])
                wide = inches(q[0]) if q else None
                q = under_head(near["deep"]) if near["deep"] else None
                deep, said = (inches(q[0]), q[0]) if q else (None, None)
            elif near["size"]:
                q = under_head(near["size"])
                p = re.split(r"\s*X\s*", q[0]) if q else []
                if len(p) == 2:
                    wide, deep, said = inches(p[0]), inches(p[1]), p[1]
            last = c[4]
            if wide is None:
                continue
            k, got = name_of(c[0]), got + 1
            row = {"mark": c[0], "width_in": wide, "depth_in": deep, **({"depths": [said]} if deep is None and re.search(r"\d", said or "") else {})}
            rows[k] = _both(rows[k], row) if k in rows else row
        if got:
            areas.append((min(m[1], x0) - 2 * h, y0 - h, max(c[3] for c in cells if y0 <= c[2] <= last and c[1] <= x1 + 40 * h and c[1] >= m[1] - h), last + h))
        else:
            why = why or "none of its rows could be read"
    return {"rows": rows, "areas": areas, "unread": None if rows else why}


def joined(tables: Sequence[Dict[str, Any]]) -> Dict[str, dict]:
    """The rows of all the set's schedules. A mark that two sheets give different widths, or depths, has none."""
    out: Dict[str, dict] = {}
    for t in tables:
        for k, r in (t.get("rows") or {}).items():
            out[k] = _both(out[k], r) if k in out else dict(r)
    return out


class _Plan:
    """The page as the finder of the two lines wants it: its pen lines, the dashes some offices draw as filled slivers put as pen lines, and its words
    without those of the schedule."""

    def __init__(self, page, areas: Sequence[Sequence[float]]):
        from lib.plan_structural_concrete import _dash_pieces
        out = lambda b: not any(a[0] <= (b[1] + b[3]) / 2 <= a[2] and a[1] <= (b[2] + b[4]) / 2 <= a[3] for a in areas)      # noqa: E731
        self.directed_word_boxes = [b for b in getattr(page, "directed_word_boxes", None) or [] if out(b)]
        self.drawings = list(page.drawings)
        for x, y, th, ln, _w in _dash_pieces(page):
            c, s = math.cos(math.radians(th)) * ln / 2, math.sin(math.radians(th)) * ln / 2
            self.drawings.append({"filled": False, "colour": None, "items": [("l", (x - c, y - s), (x + c, y + s))]})


def _gap(p: Sequence[float], q: Sequence[float], poly: Sequence[Sequence[float]]) -> float:
    """How far the line p-q is from an outline (0 when it touches it or lies in it)."""
    from lib.plan_member_marks import _dist_to
    return min(_dist_to(poly, p[0] + (q[0] - p[0]) * k / 8, p[1] + (q[1] - p[1]) * k / 8) for k in range(9))


def _end(p, q, inward: Tuple[float, float], width: float, solid: Sequence[Tuple[str, Sequence]], beams: Sequence[Sequence], apart: Optional[float]) -> Optional[str]:
    """What proves this end of a band: the member or the beam it reaches, or that both its lines stop there. None: nothing does."""
    for name, poly in solid:
        # a column that stands in the beam's last stretch holds it as well as one its end comes up to
        inner = (p[0] + inward[0] * width, p[1] + inward[1] * width), (q[0] + inward[0] * width, q[1] + inward[1] * width)
        if _gap(p, q, poly) <= ON_PT or name == "column" and _gap(*inner, poly) <= ON_PT:
            return name
    if any(_gap(p, q, poly) <= ON_PT for poly in beams):
        return "beam"
    return "line" if apart is not None and apart <= TOGETHER_PT else None


def of_pages(pages: Sequence[dict], open_page) -> Any:
    """What `read` asks for the rows of the set's other schedules: the structural sheets titled SCHEDULE, opened once and only when a plan prints a beam mark that its
    own schedule does not have."""
    kept: List[Dict[str, dict]] = []

    def rows() -> Dict[str, dict]:
        if not kept:
            from lib import plan_sheet_kind as K
            got = []
            for p in pages:
                if not (K.is_discipline(p, "S") and "SCHEDULE" in str(p.get("sheet_title") or "").upper()):
                    continue
                try:
                    pg = open_page(p)
                    try:
                        got.append(schedule(getattr(pg, "directed_word_boxes", None) or []))
                    finally:
                        pg.close()
                except Exception as e:                                    # noqa: BLE001 - one sheet that does not open: its marks stay refused, by name
                    log.warning("a schedule sheet could not be opened for its beams (%s)", type(e).__name__)
            kept.append(joined(got))
        return kept[0]
    return rows


def read(page, ppi: Optional[float], members: Sequence[dict] = (), of_set: Any = None) -> Dict[str, Any]:
    """{"beams": [{"mark", "polygon", "width_in", "depth_in", "length_in", "ends"}], "refused": [{"mark", "why", "polygon"?}], "schedule": the sheet's own}.
    `members`: the columns and walls read on this page; `of_set`: the rows of the other sheets' schedules, or a function that gives them, for a mark this sheet's own does not have."""
    own = schedule(getattr(page, "directed_word_boxes", None) or [])
    rows = dict(own["rows"])
    plan = _Plan(page, own["areas"])
    printed = {name_of(m[0]): m for m in SB.marks(plan.directed_word_boxes)}
    if set(printed) - set(rows):
        rows = dict((of_set() if callable(of_set) else of_set) or {}, **rows)
    no_row = [{"mark": m[0], "why": "the beam schedule has no row for it that the app could read" if rows else "no beam schedule was read, so its width could not be checked",
               "at": [round(m[1], 1), round(m[2], 1)]} for k, m in sorted(printed.items()) if k not in rows and (re.search("BM|BEAM", k) or _family(k) in {_family(q) for q in rows})]
    named = {name_of(b[0]) for b in plan.directed_word_boxes} & set(rows)
    if not named:
        return {"beams": [], "refused": no_row, "schedule": own}
    if not ppi:
        return {"beams": [], "refused": [{"mark": rows[k]["mark"], "why": "the sheet prints no single scale, so its width could not be measured"} for k in sorted(named)] + no_row, "schedule": own}
    got = SB.read_beams(plan, ppi, [e["polygon"] for e in members], named=lambda t: name_of(t) in rows)
    refused, bands = no_row, []
    for b in got["beams"]:
        r = rows[name_of(b["mark"])]
        P = b["polygon_s"]
        if r["width_in"] is None:
            refused.append({"mark": r["mark"], "why": "the beam schedule gives it two different widths", "polygon": P})
        elif abs(b["width_in"] - r["width_in"]) > WIDTH_IN:
            refused.append({"mark": r["mark"], "why": f"it is drawn {b['width_in']:g} in wide and the beam schedule says {r['width_in']:g} in", "polygon": P})
        else:
            bands.append((b, r))
    solid = [(str(e["element"]), e["polygon"]) for e in members if e.get("element") in ("column", "shear_wall")]
    beams = []
    for n, (b, r) in enumerate(bands):
        P = [np.array(p, float) for p in b["polygon_s"]]                  # (start, end) along one line, (end, start) along the other
        u = (P[1] - P[0]) / max(float(np.hypot(*(P[1] - P[0]))), 1e-9)
        long_, wide = float(np.hypot(*(P[1] - P[0]))), float(np.hypot(*(P[2] - P[1])))
        others = [o["polygon_s"] for k, (o, _r) in enumerate(bands) if k != n]
        off = b.get("ends_apart") or (None, None)
        ends = [_end(P[0], P[3], tuple(u), wide, solid, others, off[0]), _end(P[1], P[2], tuple(-u), wide, solid, others, off[1])]
        if None in ends:
            refused.append({"mark": r["mark"], "why": "where it " + ("begins and ends" if ends == [None, None] else "ends") + " could not be told: no column, wall or beam stands there and its two lines do not stop together",
                            "polygon": b["polygon_s"]})
        elif long_ < LONG * wide and not all(e in ("column", "shear_wall", "beam") for e in ends):
            refused.append({"mark": r["mark"], "why": "its lines are too short for a beam", "polygon": b["polygon_s"]})
        else:
            beams.append({"mark": r["mark"], "polygon": [tuple(p) for p in b["polygon_s"]], "width_in": r["width_in"], "drawn_in": b["width_in"], "depth_in": r["depth_in"], "depth_why": two_depths(r),
                          "length_in": round(long_ / ppi, 1), "ends": ends})
    from lib.plan_member_marks import _dist_to
    for m, x, y in got["missed"]:                                        # a mark that stands on a band of its own name is that one's, written twice
        if not any(name_of(q["mark"]) == name_of(m) and _dist_to(q.get("polygon") or [(x + 1e6, y)] * 3, x, y) == 0.0 for q in [*beams, *refused]):
            refused.append({"mark": rows[name_of(m)]["mark"], "why": "no two broken lines of a beam were found at its mark", "at": [round(x, 1), round(y, 1)]})
    return {"beams": beams, "refused": refused, "schedule": own}


def _same(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> bool:
    """Two outlines of one beam: the middle of each lies in the other, and they are about as wide."""
    from lib.plan_member_marks import _dist_to
    A, B = np.array(a, float), np.array(b, float)
    return _dist_to(b, *A.mean(0)) == 0.0 and _dist_to(a, *B.mean(0)) == 0.0


def into(got: Dict[str, Any], page, ppi: Optional[float], dashed: List[dict], members: Sequence[dict], row, of_set: Any = None) -> None:
    """The beams of `read` put among the ones read from closed broken boxes (`dashed`, changed in place): one that is there already gets its mark, the others are new
    rows, made with `row(polygon, theta, length_in, width_in)`. `got["beams_refused"]`: the marks that are no beam here, and why; `got["beams_told"]`: every mark this module answered for, read or
    not, so that nothing else says of it that it could not be read."""
    out = read(page, ppi, members, of_set)
    for b in out["beams"]:
        same = next((e for e in dashed if _same(e["polygon"], b["polygon"])), None)
        P = b["polygon"]
        if same is None:
            th = math.degrees(math.atan2(P[1][1] - P[0][1], P[1][0] - P[0][0])) % 180.0
            same = row(P, th, b["length_in"], b["drawn_in"])
            dashed.append(same)
        same["tag"] = b["mark"]
        same["attrs"].pop("tag_reason", None)
        same["attrs"].update(width_in=b["width_in"], depth_in=b["depth_in"], ends=b["ends"], schedule="beam schedule", **({"depth_why": b["depth_why"]} if b["depth_why"] else {}))
    from lib.plan_member_marks import _dist_to
    for r in out["refused"]:                                              # a closed broken box is a beam by its own shape, whatever the schedule says of its mark
        at = r.get("at") or (np.mean(np.array(r["polygon"], float), axis=0) if r.get("polygon") else None)
        if at is not None and any(_dist_to(e["polygon"], float(at[0]), float(at[1])) == 0.0 for e in dashed):
            r["as_drawn"] = True
    got["beams_refused"] = out["refused"]
    got["beams_told"] = {name_of(b["mark"]) for b in [*out["beams"], *out["refused"]]}


def lines(refused: Sequence[dict], sheet: str) -> List[str]:
    """What the floor's list of things not checked says of them: one line a mark and reason."""
    return list(dict.fromkeys(f"{sheet}: beam {r['mark']} is " + ("checked as it is drawn: " if r.get("as_drawn") else "not checked: ") + r["why"] for r in refused))


__all__ = ["schedule", "joined", "of_pages", "read", "lines", "into", "inches", "name_of"]
