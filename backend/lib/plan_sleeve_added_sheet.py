"""ELECTRIC AND THE OTHER HOLES A PERSON PLACED (lib.plan_sleeve_added), ON THE SHEET, IN THE FILES AND ON THE SCREEN; and what every sheet says of the electric
risers when they are not in the drawing.

Their mark is filled in its trade's own colour inside a dark ring, as an engineer's sleeve sheet fills the electric openings, so it is never taken for a pipe's
or a duct's hole; printed in black it still has its letters, E-1. Pure."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Sequence, Tuple

from lib.plan_sleeve_added import GAP_IN, NOT_IN, TRADES, seen_words
from lib.plan_sleeve_sizes import said

#: trade: (what its mark is filled with, the colour of its line and its broken ring, its layer, AutoCAD's colour)
LOOK: Dict[str, Tuple[tuple, tuple, str, int]] = {
    "electric": ((1.0, 0.80, 0.08), (0.36, 0.24, 0.0), "ELECTRIC", 2),
    "fire_alarm": ((1.0, 0.62, 0.68), (0.45, 0.05, 0.20), "FIRE-ALARM", 241),
    "low_voltage": ((0.60, 0.84, 1.0), (0.0, 0.25, 0.45), "LOW-VOLTAGE", 151),
    "refrigerant": ((0.66, 0.92, 0.62), (0.05, 0.32, 0.08), "MECHANICAL-PIPE", 81),
    "other": ((0.84, 0.84, 0.84), (0.15, 0.15, 0.15), "OTHER", 9)}
#: a ring smaller than this on the sheet (points) is hard to see by itself
NEAR_PT = 4.6


def rows_of(doc: dict, trade: str = "") -> List[dict]:
    return [r for r in doc.get("added") or () if not trade or r["trade"] == trade]


def _name(r: dict) -> str:
    return (r["what"] or TRADES[r["trade"]].head).upper() if r["trade"] != "refrigerant" else "REFRIGERANT"


def things(doc: dict) -> List[Dict[str, Any]]:
    """The rows as the sheet places its tags and dimensions (as lib.plan_sleeve_duct_sheet.things)."""
    out = []
    for r in rows_of(doc):
        x, y = r["at_pt"]
        rel = [(p[0] - x, p[1] - y) for p in r["outline_pt"]]
        words = f"{_name(r)}  {r['hole']['text']}" + ("" if "holes" in r["hole"]["text"] else " hole") if r["hole"].get("text") else f"{_name(r)}  {r['size']['text']}, hole to confirm" if r["size"].get("text") else f"{_name(r)}  size to confirm"
        out.append({"no": r["no"], "at_pt": r["at_pt"], "service": f"added {r['trade']}", "kind": r["trade"], "tag": None, "trouble": r["trouble"], "doubt": r["doubt"], "dims": r.get("dims"), "tolerance_in": r["tolerance_in"], "words": words,
                    "rel": rel, "each": [(p[0] - x, p[1] - y) for p in r["each_pt"]], "one_pt": _one(r), "r_pt": max(math.hypot(*p) for p in rel), "sure": bool(r["hole"].get("text"))})
    return out


def _one(r: dict) -> float:
    """How large one of its rings is on the plan (points): half the short side of its outline."""
    ys, xs = [p[1] for p in r["outline_pt"]], [p[0] for p in r["outline_pt"]]
    return min(max(xs) - min(xs), max(ys) - min(ys)) / 2


def mark(page, s: dict, x: float, y: float, c) -> None:
    """Each of its holes a ring filled in the colour of the trade; broken when only the pipe's size is known, or no size at all."""
    fill = LOOK[s["kind"]][0]
    r = s["one_pt"]
    if len(s["each"]) > 1:
        page.line([(x + s["each"][0][0], y + s["each"][0][1]), (x + s["each"][-1][0], y + s["each"][-1][1])], c, 0.6)
    if r < NEAR_PT:                                          # a small hole keeps its true size, and stands on a spot of its trade's colour that is seen
        for a, b in s["each"]:
            page.circle(x + a, y + b, NEAR_PT, fill)
    for a, b in s["each"]:
        page.circle(x + a, y + b, r, fill, c, 1.5 if s["sure"] else 1.1, *(() if s["sure"] else ((1.6, 1.1),)))
    k = 2.4
    x0, x1, y0, y1 = (f(v[i] for v in s["rel"]) for i, f in ((0, min), (0, max), (1, min), (1, max)))
    page.line([(x + x0 - k, y), (x + x1 + k, y)], c, 0.45)
    page.line([(x, y + y0 - k), (x, y + y1 + k)], c, 0.45)


def _sample(trade: str, sure: bool = True) -> dict:
    ring = [(5 * math.cos(i * math.tau / 24), 5 * math.sin(i * math.tau / 24)) for i in range(24)]
    return {"kind": trade, "rel": ring, "each": [(0.0, 0.0)], "one_pt": 5.0, "r_pt": 5.0, "sure": sure, "trouble": [], "service": f"added {trade}"}


def legend(doc: dict, trade: str) -> List[Tuple[dict, str]]:
    rows, T = rows_of(doc, trade), TRADES[trade]
    out = [(_sample(trade), f"{T.mark}..   {T.one}, placed by a person in the app  ({len(rows)})")] if rows else []
    if any(not r["hole"].get("text") for r in rows):
        out.append((_sample(trade, False), "Broken ring: the size of the hole is to confirm"))
    return out


def confirms(doc: dict) -> List[Tuple[List[str], str]]:
    by: Dict[str, List[str]] = defaultdict(list)
    for r in rows_of(doc):
        for t in [*r["doubt"], *r["confirm"]]:
            by[t].append(r["no"])
    return [(v, t) for t, v in by.items()]


def open_lines(doc: dict, trade: str = "") -> List[str]:
    """The risers that go through this floor and are not drawn on it, each with the reason."""
    return [f"{r['no']}, {r['service']}{', ' + _size(r) if r.get('size_in') else ''}: {r['why']}. Its place on this floor must be shown again. No hole is drawn for it here." for r in doc.get("added_open") or () if not trade or r["trade"] == trade]


def _size(r: dict) -> str:
    from lib.plan_sleeve_added import size_words
    return size_words(r.get("size_in"), r["count"]) or "size to confirm"


def counted(doc: dict) -> List[Tuple[str, str]]:
    """[(the trade's heading, its count in words)] of the holes people placed."""
    out = []
    for k, T in TRADES.items():
        n = len(rows_of(doc, k))
        if n:
            out.append((T.head, f"{n} {'riser' if n == 1 else 'risers'} placed by a person"))
    return out


# ── the blocks of writing ──────────────────────────────────────────────────

COLUMNS = (("No.", 34), ("What", 74), ("Pipes", 58), ("Hole", 82), ("Across the plan", 96), ("Up the plan", 96), ("Through", 90), ("Decide", 39))


def blocks(doc: dict, w: float, f: float) -> List[Any]:
    """The table of each trade a person placed holes for, ELECTRIC first and always there: without a riser it says that they are not in the drawing."""
    from lib import plan_sleeve_sheet as H
    e = doc.get("electric")
    out = []
    for k, T in TRADES.items():
        rows = rows_of(doc, k)
        lost = [r for t in open_lines(doc, k) for r in H._para(t, w, f, colour=H.RED, bold=True, gap=3.5)]
        say = H._para(e["text"], w, f, colour=H.RED, bold=True, gap=4.0) if k == "electric" and e else []
        if rows:
            made, head = _table(doc, rows, w, f)
            if say:                                          # what is said under a table goes with its last line, to whatever column that comes
                made[-1:] = [_together(made[-1:] + say)]
            out.append(H._Block(f"{T.head}: RISER SCHEDULE   {len(rows)} placed by a person in the app, on no drawing that was read", made + lost, head))
        elif k == "electric" and e:
            out.append(H._Block(e['head'], say + lost, colour=H.RED))
        elif lost:
            out.append(H._Block(f"{T.head}: RISER SCHEDULE   none drawn on this floor", lost))
    return out


def _together(rows: Sequence[tuple]) -> tuple:
    def ink(page, x, y, w):
        for h, draw in rows:
            draw(page, x, y, w)
            y += h
    return sum(h for h, _d in rows), ink


def _table(doc: dict, them: Sequence[dict], w: float, f: float):
    from lib import plan_sleeve_sheet as H
    from lib.plan_sleeve_pdf import wrap
    datum, total = doc["grids"].get("datum"), sum(c[1] for c in COLUMNS)
    cols, lead = [(n, cw * w / total) for n, cw in COLUMNS], f + 1.6

    def head(page, x, y, _w):
        page.rect(x, y - 3, x + w, y + f + 4, (0.90, 0.92, 0.94))
        for name, cw in cols:
            page.text(x + 3, y + f, name, f, H.INK, bold=True)
            x += cw
    rows = []
    for r in them:
        cells = cells_of(r, datum)
        lines = [wrap(c, f, cw - 5) or [""] for c, (_n, cw) in zip(cells, cols)]
        h = 3.8 + lead * max(len(ln) for ln in lines)

        def ink(page, x, y, _w, lines=lines, h=h, r=r, cells=cells):
            x0 = x
            for j, (ln, (_n, cw)) in enumerate(zip(lines, cols)):
                hot = j == 7 or j in (2, 3) and "to confirm" in cells[j] or j == 0 and r["trouble"]
                for i, t in enumerate(ln):
                    page.text(x + 3, y + f + 0.8 + lead * i, t, f, H.RED if hot else H.INK, bold=j == 0)
                x += cw
            page.line([(x0, y + h), (x0 + w, y + h)], H.PALE, 0.4)
        rows.append((h, ink))
    return rows, (f + 5.5, head)


def cells_of(r: dict, datum) -> List[str]:
    from lib import plan_sleeve_sheet as H
    d = r.get("dims") or {}
    return [r["no"], r["service"], _size(r), r["hole"].get("text") or "to confirm", H.dim_words(d.get("x"), r["tolerance_in"], datum) or "-", H.dim_words(d.get("y"), r["tolerance_in"], datum) or "-", r["floors_text"], ", ".join(map(str, r["trouble"]))]


# ── the files ───────────────────────────────────────────────────────────────

def sheets_xlsx(sheet, docs: Sequence[dict], inches) -> None:
    """ELECTRIC first and always; then a sheet for the holes of every other trade that people placed. `sheet`: the workbook's way to add one, `inches`: its
    figure of a dimension."""
    from lib import plan_sleeve_sheet as H
    cols = [("Floor", 14), ("No.", 9), ("What", 24), ("Pipes", 16), ("Hole", 22), ("Across the plan, to the middle", 26), ("Up the plan, to the middle", 26), ("Across, inches", 13), ("Up, inches", 13), ("Read to within, inches", 13), ("Through", 30),
            ("How its place is known", 60), ("Engineer must decide, line", 16), ("To confirm", 90)]

    def of(d, r):
        q, datum = r.get("dims") or {}, d["grids"].get("datum")
        c = cells_of(r, datum)
        return [d["floor"]["label"], r["no"], r["service"], c[2], c[3], c[4] if q else "no dimension", c[5] if q else "no dimension", inches(q.get("x"), r), inches(q.get("y"), r), round(r["tolerance_in"], 2), r["floors_text"], r["place_basis"], c[7], "; ".join(r["confirm"])]
    red = lambda r: [k for k, v in ((4, "to confirm" in str(r[3])), (5, r[4] == "to confirm"), (2, r[12]), (13, r[12]), (3, r[1] == ""), (14, r[1] == "")) if v]      # noqa: E731
    say = lambda d, t: [d["floor"]["label"], "", t] + [""] * 11      # noqa: E731

    def about(d, k):
        rows = [of(d, r) for r in rows_of(d, k)]
        if k == "electric" and d.get("electric"):
            rows = [[d["floor"]["label"], "", d["electric"]["head"]] + [""] * 10 + [d["electric"]["text"]]] + rows
        return rows + [say(d, f"{r['no']} is not drawn here")[:13] + [f"{r['why']}. Its place on this floor must be shown again"] for r in d.get("added_open") or () if r["trade"] == k]
    if any(d.get("electric") for d in docs):
        sheet("Electric", cols, [r for d in docs for r in about(d, "electric")], red)
    more = [k for k in TRADES if k != "electric" and any(rows_of(d, k) or any(r["trade"] == k for r in d.get("added_open") or ()) for d in docs)]
    for k in more:
        sheet(TRADES[k].head.capitalize(), cols, [r for d in docs for r in about(d, k)], red)


def layer(s: dict) -> Tuple[str, int]:
    _f, _c, name, colour = LOOK[s["kind"]]
    return f"{name}-RISER-HOLE" if s["kind"] != "other" else "OTHER-HOLE", colour


def dxf(f, doc: dict, on, ppi: float, red) -> None:
    """Each trade on a layer of its own. `on`: a place of the plan in real inches; `red`: whether a row is red."""
    for s in things(doc):
        base, colour = layer(s)
        name = f.layer(base if s["sure"] else base + "-SIZE-TO-CONFIRM", colour, "CONTINUOUS" if s["sure"] else "DASHED")
        c, r = 1 if red(s) else None, s["one_pt"] / ppi
        x, y = on(s["at_pt"])
        for a, b in s["each"]:
            f.circle(name, (x + a / ppi, y - b / ppi), r, c)
            f.circle(name, (x + a / ppi, y - b / ppi), r * 0.6, c)      # a second ring inside: a CAD layer has no fill
        wide, high = max(abs(p[0]) for p in s["rel"]) / ppi + 1.5, max(abs(p[1]) for p in s["rel"]) / ppi + 1.5
        f.line(name, (x - wide, y), (x + wide, y), c)
        f.line(name, (x, y - high), (x, y + high), c)


def text_lines(doc: dict) -> List[str]:
    e = doc.get("electric")
    return ([f"{e['head']}. {e['text']}"] if e else []) + open_lines(doc) + [f"TO CONFIRM, {', '.join(n)}: {t}." for n, t in confirms(doc)]


# ── the screen ─────────────────────────────────────────────────────────────

def payload(doc: dict) -> Dict[str, Any]:
    """What the screen shows of the holes people placed, and what it says of electric."""
    datum = doc["grids"].get("datum")
    keys = ("no", "id", "trade", "service", "what", "size_in", "count", "way", "floors", "floors_text", "by", "at", "at_pt")
    out = []
    for r in rows_of(doc):
        c = cells_of(r, datum)
        out.append({**{k: r.get(k) for k in keys}, "pipes": c[2], "hole": c[3], "x": c[4] if c[4] != "-" else "", "y": c[5] if c[5] != "-" else "", "decide": r["trouble"], "confirm": r["confirm"]})
    again = [{**{k: r.get(k) for k in keys}, "pipes": _size(r), "why": r["why"]} for r in doc.get("added_open") or ()]
    e = doc.get("electric") or {}
    return {"electric": {k: e.get(k) for k in ("status", "head", "text", "placed", "rooms")} if e else None, "added": out, "added_open": again, "gap_words": said(GAP_IN)}


__all__ = ["TRADES", "NOT_IN", "seen_words", "LOOK", "rows_of", "things", "mark", "legend", "confirms", "open_lines", "counted", "blocks", "cells_of", "sheets_xlsx", "layer", "dxf", "text_lines", "payload"]
