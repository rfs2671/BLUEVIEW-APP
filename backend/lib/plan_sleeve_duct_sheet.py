"""DUCT, SPRINKLER AND STANDPIPE HOLES ON THE SHEET: their mark, legend, schedule and lists, each apart from the pipes' (lib.plan_sleeve_sheet draws the rest).

`things` gives each row the form the sheet's tags and dimensions are placed with; the other functions give rows of writing. Pure."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib.plan_sheet_pieces import after_its_name
from lib.plan_sleeve_engineer import order, runs

LAYER = {"duct": ("MECHANICAL-DUCT-HOLE", 62), "sprinkler": ("SPRINKLER-HOLE", 134), "standpipe": ("STANDPIPE-HOLE", 134)}
KNOWN = {"both_floors": "both plans", "up_dn_note": "note on plan", "up_note": "plan below", "person": "a person"}
WORD = {"duct": "duct", "sprinkler": "sprinkler riser", "standpipe": "standpipe"}
#: the schedule's columns and their widths
SCHEDULE = (("No.", 32), ("What", 66), ("Riser", 48), ("Its size", 62), ("Hole", 72), ("Across the plan", 96), ("Up the plan", 96), ("Known from", 61), ("Decide", 36))


def nos(ns: Sequence[str]) -> str:
    """D-1, D-2, D-3 and D-7 -> 'D-1 to D-3, D-7'."""
    return ", ".join(runs(ns, "D-"))


def size_words(r: dict) -> str:
    return r["size"].get("text") or "to confirm"


def hole_words(r: dict) -> str:
    return r["hole"].get("text") or "to confirm"


def things(doc: dict) -> List[Dict[str, Any]]:
    """The rows as the sheet places its tags and dimensions: `rel` is the outline about its middle."""
    out = []
    for r in doc.get("ducts") or ():
        x, y = r["at_pt"]
        rel = [(p[0] - x, p[1] - y) for p in r["outline_pt"]]
        name = " ".join(t for t in (r.get("tag"), "DUCT" if r["kind"] == "duct" else r["service"]) if t)
        words = f"{name}  {r['hole']['text']} hole" if r["hole"].get("text") else f"{name}  {r['size']['text']}, hole to confirm" if r["size"].get("text") else f"{name}  size to confirm"
        out.append({"no": r["no"], "at_pt": r["at_pt"], "service": "duct" if r["kind"] == "duct" else "sprinkler", "kind": r["kind"], "tag": r.get("tag"), "trouble": r["trouble"], "doubt": r["doubt"], "dims": r.get("dims"),
                    "tolerance_in": r["tolerance_in"], "words": words + (" (?)" if r["doubt"] else ""), "rel": rel, "r_pt": max(math.hypot(*p) for p in rel), "sure": bool(r["hole"].get("text"))})
    return out


def mark(page, s: dict, x: float, y: float, c, paper=(1.0, 1.0, 1.0)):
    """The hole's own outline, a duct's with a cross in it; broken when only the duct's size is known and not its hole's."""
    q = [(x + a, y + b) for a, b in s["rel"]]
    page.polygon(q, tuple(0.82 + 0.18 * v for v in c) if s["sure"] else paper, c, 1.3 if s["sure"] else 1.0, *(() if s["sure"] else ((1.6, 1.1),)))
    if s["kind"] == "duct":
        n = len(q)
        page.line([q[0], q[n // 2]], c, 0.6)
        page.line([q[n // 4], q[3 * n // 4]], c, 0.6)
    else:
        k = s["r_pt"] + 2.4
        page.line([(x - k, y), (x + k, y)], c, 0.45)
        page.line([(x, y - k), (x, y + k)], c, 0.45)


def _sample(kind: str, sure: bool = True, trouble=()) -> dict:
    ring = [(5 * math.cos(i * math.tau / 24), 5 * math.sin(i * math.tau / 24)) for i in range(24)]
    rel = [(-7.0, -4.5), (7.0, -4.5), (7.0, 4.5), (-7.0, 4.5)] if kind == "duct" else ring
    return {"kind": kind, "rel": rel, "r_pt": 5.0, "sure": sure, "trouble": list(trouble), "service": "duct" if kind == "duct" else "sprinkler"}


#: the trades that share the numbers D-..: (the heading of the table, what it lists, the kinds, one, many)
TABLES = (("MECHANICAL", "DUCT SCHEDULE", ("duct",), "duct", "ducts"), ("SPRINKLER AND STANDPIPE", "RISER SCHEDULE", ("sprinkler", "standpipe"), "riser", "risers"))


def rows_of(doc: dict, kinds: Sequence[str]) -> List[dict]:
    return [r for r in doc.get("ducts") or () if r["kind"] in kinds]


def counted(doc: dict) -> List[Tuple[str, str]]:
    """[(the trade's heading, its count in words)]"""
    return [(head, f"{n} {one if n == 1 else many}") for head, _t, kinds, one, many in TABLES for n in [len(rows_of(doc, kinds))] if n]


def legend(doc: dict, kinds: Sequence[str] = ("duct", "sprinkler", "standpipe")) -> List[Tuple[dict, str]]:
    """[(a mark to draw, its words)] of the lines the legend gains for one trade."""
    rows = rows_of(doc, kinds)
    n = lambda kind: sum(1 for r in rows if r["kind"] == kind)
    out = [(_sample(k), t + f"  ({n(k)})") for k, t in (("duct", "D-..   hole for a duct"), ("sprinkler", "D-..   hole for a sprinkler riser"), ("standpipe", "D-..   hole for a standpipe")) if n(k)]
    if any(not r["hole"].get("text") for r in rows):
        out.append((_sample("duct" if any(r["kind"] == "duct" and not r["hole"].get("text") for r in rows) else "sprinkler", False), "Broken outline: the size of the hole is to confirm. The outline is the duct or the pipe itself, or to no scale when no size is known."))
    return out


def unread(doc: dict, settled: bool = False) -> List[Dict[str, Any]]:
    """The ducts and risers that are not placed, those with one reason together, most first."""
    g: Dict[tuple, List[dict]] = defaultdict(list)
    for n in (doc.get("duct_info") or {}).get("not_placed") or ():
        if bool(n["settled"]) == settled:
            g[(n["sheet"], n["reason"])].append(n)
    out = [{"count": sum(n["count"] for n in ns), "names": sorted({n["tag"] or n["service"] for n in ns}), "sheet": sheet, "reason": why} for (sheet, why), ns in g.items()]
    return sorted(out, key=lambda r: (-r["count"], str(r["sheet"]), r["reason"]))


def confirms(doc: dict) -> List[Tuple[List[str], str]]:
    """[(rows, what is to be confirmed of them)], the doubts of a place first."""
    by: Dict[Tuple[int, str], List[str]] = defaultdict(list)
    for r in doc.get("ducts") or ():
        for i, ts in enumerate((r["doubt"], r["confirm"])):
            for t in ts:
                by[(i, t)].append(r["no"])
    return [(v, t) for (_i, t), v in sorted(by.items(), key=lambda kv: (kv[0][0], order(kv[1][0])))]


def sources(doc: dict) -> List[Tuple[str, bool]]:
    """[(words, used)] of the mechanical and sprinkler sheets."""
    out = []
    for s in (doc.get("duct_info") or {}).get("sheets") or ():
        out.append((f"{s['sheet']}, {s['trade']} plan: " + ("lined up with the architect's plan" + (f", usual error {s['rms_in']:.2f} in" if s.get("rms_in") is not None else "") if s["used"] else f"NOT USED, {after_its_name(s['sheet'], s.get('why_not'))}"), s["used"]))
    return out


# ── the blocks of writing ──────────────────────────────────────────────────

def blocks(doc: dict, w: float, f: float) -> Dict[str, Any]:
    """{"schedules", "open", "settled"}: a table for each trade and the lists of the sheet, None for a list that has nothing to say."""
    from lib import plan_sleeve_sheet as H
    out: Dict[str, Any] = {"schedules": [_schedule(doc, t, w, f) for t in TABLES if rows_of(doc, t[2])], "open": None, "settled": None}
    for key, settled in (("open", False), ("settled", True)):
        g = unread(doc, settled)
        lines = [x for r in g for x in H._para(f"{', '.join(r['names'][:30])}{', ' + str(r['count']) + ' of them' if r['count'] > 1 else ''} ({r['sheet']}): {r['reason']}.", w, f, gap=3.5)]
        if lines:
            out[key] = H._Block("DUCTS AND RISERS NOT THROUGH THIS SLAB" if settled else f"DUCTS AND RISERS NOT PLACED   {sum(r['count'] for r in g)}", lines)
    return out


def _schedule(doc: dict, table: tuple, w: float, f: float):
    from lib import plan_sleeve_sheet as H
    from lib.plan_sleeve_pdf import wrap
    datum, total = doc["grids"].get("datum"), sum(c[1] for c in SCHEDULE)
    cols = [(n, cw * w / total) for n, cw in SCHEDULE]
    lead = f + 1.6

    def head(page, x, y, _w):
        page.rect(x, y - 3, x + w, y + f + 4, (0.90, 0.92, 0.94))
        for name, cw in cols:
            page.text(x + 3, y + f, name, f, H.INK, bold=True)
            x += cw
    rows = []
    for r in rows_of(doc, table[2]):
        d = r.get("dims") or {}
        cells = [r["no"], r["service"], r.get("tag") or "-", size_words(r), hole_words(r), H.dim_words(d.get("x"), r["tolerance_in"], datum) or "-", H.dim_words(d.get("y"), r["tolerance_in"], datum) or "-",
                 KNOWN[r["basis"]] + (" (?)" if r["doubt"] else ""), ", ".join(map(str, r["trouble"]))]
        lines = [wrap(c, f, cw - 5) or [""] for c, (_n, cw) in zip(cells, cols)]
        h = 3.8 + lead * max(len(ln) for ln in lines)

        def ink(page, x, y, _w, lines=lines, h=h, r=r, cells=cells):
            x0 = x
            for j, (ln, (_n, cw)) in enumerate(zip(lines, cols)):
                hot = j == 8 or j in (3, 4) and cells[j] == "to confirm" or j == 0 and r["trouble"]
                for k, t in enumerate(ln):
                    page.text(x + 3, y + f + 0.8 + lead * k, t, f, H.RED if hot else H.INK, bold=j == 0)
                x += cw
            page.line([(x0, y + h), (x0 + w, y + h)], H.PALE, 0.4)
        rows.append((h, ink))
    n = len(rows)
    return H._Block(f"{table[0]}: {table[1]}   {n} {table[3] if n == 1 else table[4]}, not counted with the sleeves", rows, (f + 5.5, head))


# ── the screen ─────────────────────────────────────────────────────────────

def payload(doc: dict) -> Optional[Dict[str, Any]]:
    """The ducts and risers of a floor for the screen: its own list and its own count. None for a reading that did not look for them."""
    info = doc.get("duct_info")
    if not info:
        return None
    from lib import plan_sleeve_sheet as H
    datum = doc["grids"].get("datum")
    rows = [{"no": r["no"], "service": r["service"], "kind": r["kind"], "riser": r.get("tag"), "size": size_words(r), "hole": hole_words(r), "x": H.dim_words((r.get("dims") or {}).get("x"), r["tolerance_in"], datum),
             "y": H.dim_words((r.get("dims") or {}).get("y"), r["tolerance_in"], datum), "how": r["place_basis"], "decide": r["trouble"], "confirm": r["doubt"]} for r in doc["ducts"]]
    return {"rows": rows, "counts": info["counts"], "not_placed": unread(doc), "settled": unread(doc, True), "confirm": [{"rows": nos(ns), "text": t} for ns, t in confirms(doc)],
            "sheets": [{"text": t, "used": ok} for t, ok in sources(doc)], "notes": list(info["notes"])}


__all__ = ["TABLES", "rows_of", "counted", "things", "mark", "legend", "blocks", "payload", "unread", "confirms", "sources", "order", "nos", "size_words", "hole_words", "KNOWN", "LAYER", "WORD"]
