"""THE BEAMS A FRAMING PLAN NAMES and what it says of openings, for the check of the sleeves.

The concrete reader (lib.plan_structural_concrete) takes a beam from dashes drawn as filled slivers and from closed boxes. Many offices draw a beam under a
slab as two broken pen lines and write its mark between them (2BM-9, TB-1). Such a beam is read here only when all of it is there: the mark stands between
the two lines, both run past it, and they are a beam's width apart. A mark that is printed on the plan without such lines is given back as not read, so that
the sheet can say by name which beams no sleeve was held against.

Pure: a page's lines and words in, plain data out."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: the marks of beams: 2BM-9, TB-1, GB3, B-12, CB1
MARK = re.compile(r"^(?:\d{1,2}|[A-Z]{1,2})?B(?:M|EAM)?[ -]?\d{1,3}[A-Z]?$")
_BM = re.compile(r"BM|BEAM|^(?:T|G|C|R|S|F|D|E|L|TR|WR)?B-?\d")
#: a beam is this wide (real inches); its lines are dark, and broken: pieces no longer than a dash, with gaps no longer than this (points)
WIDE_IN, GAP_PT, DASH_PT, PIECES = (6.0, 72.0), 16.0, 60.0, 3
#: the mark stands in this middle share of the width, and each line runs at least this far past the mark's middle (points)
MIDDLE, PAST_PT = 0.7, 6.0
_DARK = 110


def _dark(c) -> bool:
    return c is None or max(c[:3]) <= _DARK


def _lines(drawings: Sequence[dict]) -> Tuple[List[dict], List[dict]]:
    """(broken lines, whole lines), each {"deg", "u", "off", "a", "b"}: along `u`, from `a` to `b`. A broken line is straight pieces with gaps between them."""
    by: Dict[Tuple[int, int], List[Tuple[float, float, float]]] = defaultdict(list)
    for d in drawings:
        if d.get("filled") or not _dark(d.get("colour")):
            continue
        for it in d.get("items") or ():
            if it[0] != "l":
                continue
            (x0, y0), (x1, y1) = it[1][:2], it[2][:2]
            if math.hypot(x1 - x0, y1 - y0) < 3.0:
                continue
            deg = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180.0
            k = round(deg * 2) % 360
            r = math.radians(k / 2)
            u = (math.cos(r), math.sin(r))
            off = -(x0 + x1) / 2 * u[1] + (y0 + y1) / 2 * u[0]
            s = sorted((x0 * u[0] + y0 * u[1], x1 * u[0] + y1 * u[1]))
            by[(k, round(off))].append((s[0], s[1], off))
    out: Tuple[List[dict], List[dict]] = ([], [])
    for (k, o), ps in by.items():
        ps = ps + by.get((k, o + 1), [])                 # a line whose offset falls between two whole points
        off = sorted(p[2] for p in ps)[len(ps) // 2]
        r = math.radians(k / 2)
        for at, longest in enumerate((DASH_PT, math.inf)):
            run: List[Tuple[float, float]] = []

            def close():
                line = {"deg": k / 2, "u": (math.cos(r), math.sin(r)), "off": off, "a": run[0][0], "b": run[-1][1]}
                long, ink = line["b"] - line["a"], sum(b - a for a, b in run)
                if (len(run) >= PIECES and 0.3 * long <= ink <= 0.93 * long) if at == 0 else ink > 0.93 * long:
                    out[at].append(line)
            for a, b, q in sorted(ps):
                if abs(q - off) > 0.6 or b - a > longest:
                    continue
                if run and a - run[-1][1] > GAP_PT:
                    close()
                    run = []
                if run and a <= run[-1][1] + 0.5:        # pieces that touch or lie on one another are one piece
                    run[-1] = (run[-1][0], max(run[-1][1], b))
                else:
                    run.append((a, b))
            if run:
                close()
    return out


def marks(boxes: Sequence[tuple], named=None) -> List[Tuple[str, float, float, bool]]:
    """[(mark, x, y, whether it is written up the page)]. `named(text)`: what a mark is, for a sheet whose schedule lists them."""
    out = []
    for b in boxes:
        t = re.sub(r"\s+", "", str(b[0]).upper()).strip("().,")
        if named(t) if named else MARK.match(t) and _BM.search(t):
            out.append((t, (b[1] + b[3]) / 2, (b[2] + b[4]) / 2, str(b[5] if len(b) > 5 else "ltr") in ("btt", "ttb")))
    return out


def read_beams(page, ppi: Optional[float], members: Sequence[Sequence[Sequence[float]]] = (), named=None) -> Dict[str, Any]:
    """{"beams": [{"mark", "polygon_s", "width_in", "ends_apart": how far apart its two lines end at either end}], "unread": [marks the sheet prints whose lines were not
    read], "missed": [each such place: (mark, x, y)]}. `members`: the outlines the structural
    pass read on this page. A mark of which one place was read and that stands again far outside them all is a row of a schedule."""
    got = marks(page.directed_word_boxes, named)
    if not got:
        return {"beams": [], "unread": [], "missed": []}
    if not ppi:
        return {"beams": [], "unread": sorted({m[0] for m in got}), "missed": [m[:3] for m in got]}
    broken, whole = _lines(page.drawings)
    beams: List[Dict[str, Any]] = []
    missed: List[Tuple[str, float, float]] = []
    for name, x, y, tall in got:
        def beside(lines):
            out = []
            for ln in lines:
                u = ln["u"]
                if (abs(u[1]) > abs(u[0])) != tall:
                    continue
                s, off = x * u[0] + y * u[1], -x * u[1] + y * u[0]
                if ln["a"] + PAST_PT <= s <= ln["b"] - PAST_PT and abs(ln["off"] - off) <= WIDE_IN[1] * ppi:
                    out.append((ln["off"] - off, ln))
            return out

        def pair(ps, qs, edge):
            """The nearest two lines, one each side of the mark. `edge`: the second is a whole line (a slab's edge) and runs as far as the broken one."""
            best = None
            for do, p in ps:
                for eo, q in qs:
                    w = abs(eo - do)
                    if (do < 0) == (eo < 0) or p["deg"] != q["deg"] or not WIDE_IN[0] * ppi <= w <= WIDE_IN[1] * ppi or abs(do + eo) > MIDDLE * w:
                        continue
                    if edge and min(p["b"], q["b"]) - max(p["a"], q["a"]) < 0.9 * (p["b"] - p["a"]):
                        continue
                    if best is None or w < best[0]:
                        best = (w, p, q)
            return best
        lines = beside(broken)
        best = pair(lines, lines, False)
        end = best and _ends(best[1], best[2])
        if best is None:
            best = pair(lines, beside(whole), True)
            end = best and (best[1]["a"], best[1]["b"])
        if best is None:
            missed.append((name, x, y))
            continue
        w, p, q = best
        u = p["u"]
        poly = [[round(s * u[0] - o * u[1], 2), round(s * u[1] + o * u[0], 2)] for s, o in ((end[0], p["off"]), (end[1], p["off"]), (end[1], q["off"]), (end[0], q["off"]))]
        if not any(m["mark"] == name and max(min(math.dist(c, d) for d in poly) for c in m["polygon_s"]) <= 2.0 for m in beams):
            beams.append({"mark": name, "polygon_s": poly, "width_in": round(w / ppi, 1),
                          "ends_apart": None if q in whole else (abs(p["a"] - q["a"]), abs(p["b"] - q["b"]))})
    read = {m["mark"] for m in beams}
    on = [p for q in members for p in q] + [p for m in beams for p in m["polygon_s"]]
    unread, places = set(), []
    for name, x, y in missed:
        xs, ys = [p[0] for p in on] or [x], [p[1] for p in on] or [y]
        px, py = 0.04 * (max(xs) - min(xs)) + 20, 0.04 * (max(ys) - min(ys)) + 20
        if name not in read or min(xs) - px <= x <= max(xs) + px and min(ys) - py <= y <= max(ys) + py:
            unread.add(name)
            places.append((name, x, y))
    return {"beams": beams, "unread": sorted(unread), "missed": places}


def _ends(p: dict, q: dict) -> Tuple[float, float]:
    """Where a beam of two broken lines begins and ends: the farther of the two ends when they are near one another, else the nearer."""
    a, b = max(p["a"], q["a"]), min(p["b"], q["b"])
    a0, b1 = min(p["a"], q["a"]), max(p["b"], q["b"])
    return (a0 if a - a0 <= 2 * GAP_PT else a), (b1 if b1 - b <= 2 * GAP_PT else b)


# ── what a framing plan says of openings ────────────────────────────────────

_OPENING = re.compile(r"\bOPENINGS?\b|\bPENETRATIONS?\b|\bSLEEVES?\b|\bCOR(?:E|ING)\b")
_ASKS = re.compile(r"\bNOT ALLOWED\b|\bNOT PERMITTED\b|\bSHALL NOT\b|\bAPPROV|\bE\.?\s?O\.?\s?R\b|\bENGINEER\b|\bJOISTS?\b|\bCOORDINATE|\bREINFORC|\bSUBMIT|\bNO (?:OPENING|PENETRATION|SLEEVE|CORE|CORING)")


def opening_notes(text: str, most: int = 4) -> List[str]:
    """The notes of a framing plan about openings, sleeves and cores in the floor, as they are printed: what an engineer looks for first on a sleeve
    drawing. Sentences that belong to one numbered note stay together."""
    t = re.sub(r"\s+", " ", str(text or "").upper().replace("’", "'"))
    out = []
    for n in re.split(r"(?:(?<=[.;:)\"])|(?<=\b[A-Z]{4}))\s+(?=\d{1,2}[.)]\s+[A-Z])", t):
        m = re.match(r"(?:.*?\s)??(\d{1,2})[.)]\s+(.*)$", n)
        no, body = (m.group(1), m.group(2)) if m else (None, n)
        parts = [s.strip() for s in re.split(r"(?<=[A-Z0-9\")][A-Z0-9\")])[.;](?=\s+[A-Z(]|\s*$)", body) if s.strip()]
        hit = [i for i, s in enumerate(parts) if _OPENING.search(s) and _ASKS.search(s) and len(s) <= 420 and len(s.split()) >= 5]
        for i in hit:
            said = ". ".join(parts[i:i + 2] if i + 1 < len(parts) and re.search(r"\bOPENINGS?\b", parts[i + 1]) and i + 1 not in hit and len(parts[i + 1]) <= 200 else parts[i:i + 1]) + "."
            said = (f"{no}. " if no else "") + said
            if said not in out:
                out.append(said)
    return out[:most]


__all__ = ["read_beams", "opening_notes", "marks", "MARK"]
