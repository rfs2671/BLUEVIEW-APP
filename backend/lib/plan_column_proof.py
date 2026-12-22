"""WHEN A PAINTED CONCRETE BODY IS ON THE COLUMN COUNT (ruling 2026-12-22).

A count on the column line is a confirmed number, so a body read from the architect's paint (a plan_walls COLUMN row) is ON
it only when it is PROVEN a column:

  A   it stands free, or stands out past the faces of every wall it touches (the row's `stands`, plan_walls_ink.stands: a
      body that lies within a wall's thickness is that wall's end or a piece of it), AND at least one of
      (i)  it REGISTERS to a column of the structural plan of the same floor. The structural rows (lib.plan_structural, the
           clash lane's S~A pairing by title floor) are placed on ONE architectural page each (`a_sheet`) in that page's
           frame (`polygon_a`); a structural column drawn at this level and placed on this very page registers to the body
           when each outline holds the other's centre, both outlines grown by the registration's tolerance: the pair's
           worst anchor residual (`max_in`, in the shared rule's 1/4 in = 1 ft units: x REG_PT_PER_IN points) plus half
           the two pens (plan_structure_vs_arch.limits: the structural outline's pen and the architect's fill edge). A
           registration that is not confident (plan_takeoff_trades.registration_ok) or that records no residual matches
           nothing: then (i) cannot prove a column and the reason is said;
      (ii) its size is printed on the drawing as a column size (the row's `printed_size`,
           plan_walls_ink.printed_column_sizes: a size beside a column word, never a door's or a window's).
      Anything else is a "concrete piece, check on site", with the reason, and never on the count.

  B   THE CENSUS, per architectural page: the columns on the count against the structural plan's columns placed on that page
      inside the painted drawing's box. It is confirmed only when the numbers are equal AND every structural column there is
      one of the columns on the count. Else the count is not confirmed and says "N columns read, the structural plan shows
      M, check"; with no structural plan registered to the page it says that, and is not confirmed either.

  A structural column registered to a body the architect draws a different size (by more than the two pens) is the same
  column - the count holds - but the size, and with it the length around and the areas, is not confirmed: that is said.

Pure: rows in, verdicts out. Nothing here reads a drawing.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: the shared registration rule (plan_sheet.register_offset) states its residuals in inches of a 1/4" = 1'-0" sheet: this
#: many points each (plan_structure_vs_arch.REG_PT_PER_IN)
REG_PT_PER_IN = 1.5
#: the structural outline's pen and the architect's fill edge, in points (plan_structure_vs_arch.limits)
STRUCT_PEN_PT = 1.02
ARCH_EDGE_PT = 0.24

PIECE = "concrete piece, check on site"
WHY_IN_WALL = "it lies within the thickness of a wall it touches: that wall's end or a piece of it"
WHY_NO_STRUCTURE = ("no structural plan is registered to this floor, and its size is not printed on the drawing as a "
                    "column size")
WHY_NO_MATCH = ("no column of the structural plan of this floor stands at its place (within the registration's residual), "
                "and its size is not printed on the drawing as a column size")
WHY_NO_RESIDUAL = ("the structural plan's registration on this floor records no residual, so its columns cannot be matched "
                   "within it; and its size is not printed on the drawing as a column size")
WHY_NOT_READ = "the stored row does not say where it stands against the walls (read before this rule): read the plan again"


def _key_page(d: Dict[str, Any]) -> List[tuple]:
    """The ways a page is named: its page id, and its file and page number."""
    out = []
    if d.get("page_id"):
        out.append(("page", str(d["page_id"])))
    if d.get("file_id") is not None and d.get("page_number") is not None:
        out.append(("file", str(d["file_id"]), int(d["page_number"])))
    return out


def residual_pt(reg: Optional[Dict[str, Any]]) -> Optional[float]:
    """A registration's worst anchor residual in points of the architectural page, or None when it records none."""
    reg = reg or {}
    if reg.get("max_in") is not None:
        return float(reg["max_in"]) * REG_PT_PER_IN
    if reg.get("rms_in") is not None:
        return 2.0 * float(reg["rms_in"]) * REG_PT_PER_IN
    return None


def _centre(pts) -> Tuple[float, float]:
    return (sum(float(p[0]) for p in pts) / len(pts), sum(float(p[1]) for p in pts) / len(pts))


def _sides_pt(pts) -> Tuple[float, float]:
    from shapely.geometry import Polygon
    mr = Polygon([tuple(map(float, p)) for p in pts]).minimum_rotated_rectangle
    c = list(mr.exterior.coords)
    a, b = math.dist(c[0], c[1]), math.dist(c[1], c[2])
    return (min(a, b), max(a, b))


def structure_by_page(structure_rows: Sequence[Dict[str, Any]]) -> Dict[tuple, Dict[str, Any]]:
    """The structural columns placed on each architectural page: {page name: {"columns": [{"poly", "centre", "label",
    "sheet"}], "residual_pt", "reg_ok", "reg_why", "sheets"}}. One column once, however many floors a typical structural
    plan gives it. A column drawn below this level (dashed: it stops under this slab) is not this floor's."""
    from lib.plan_takeoff_trades import registration_ok
    pages: Dict[tuple, Dict[str, Any]] = {}
    alias: Dict[tuple, tuple] = {}
    for r in structure_rows or []:
        if r.get("record_type") not in (None, "structure") or r.get("element") != "column":
            continue
        a = r.get("a_sheet") or {}
        names = _key_page(a)
        if not names:
            continue
        k = next((alias[n] for n in names if n in alias), names[0])
        for n in names:
            alias.setdefault(n, k)
        pg = pages.setdefault(k, {"columns": [], "seen": set(), "residual_pt": None, "reg_ok": True, "reg_why": "",
                                  "sheets": set(), "names": set()})
        pg["names"].update(names)
        s = (r.get("s_sheet") or {}).get("sheet_number")
        if s:
            pg["sheets"].add(str(s))
        ok, why = registration_ok(r.get("registration"))
        if not ok:
            pg["reg_ok"], pg["reg_why"] = False, why
        res = residual_pt(r.get("registration"))
        if res is not None:
            pg["residual_pt"] = max(pg["residual_pt"] or 0.0, res)
        if r.get("placement") != "placed" or not r.get("polygon_a") \
                or (r.get("attrs") or {}).get("drawn_as", "at_level") != "at_level":
            continue
        poly = [[float(x), float(y)] for x, y in r["polygon_a"]]
        sig = repr([[round(x, 1), round(y, 1)] for x, y in poly])
        if sig in pg["seen"]:
            continue
        pg["seen"].add(sig)
        pg["columns"].append({"poly": poly, "centre": _centre(poly), "label": r.get("label") or "", "sheet": s})
    for pg in pages.values():
        pg.pop("seen", None)
        pg["sheets"] = sorted(pg["sheets"])
    return pages


def _grown_covers(poly, pt, grow: float) -> bool:
    from shapely.geometry import Point, Polygon
    return Polygon([tuple(p) for p in poly]).buffer(grow, join_style=2).covers(Point(pt))


def _in_box(pt, boxes) -> bool:
    return any(b and b[0] <= pt[0] <= b[2] and b[1] <= pt[1] <= b[3] for b in boxes)


def decide(wall_rows: Sequence[Dict[str, Any]], structure_rows: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """-> {"columns": {id(row): verdict}, "pages": {page name: census}}.

    verdict: {"on_count", "proof" ("structural" | "printed" | None), "why", "structural": {"label", "sheet", "size_in"} | None,
              "size_differs": bool}
    census:  {"sheet", "read" (on the count), "structural" (M, or None), "confirmed", "sentence", "unmatched" (structural
              columns in the box that no column on the count is)}"""
    from lib.plan_takeoff_trades import pt_per_inch
    from lib.plan_walls_ink import STANDS_IN_WALL
    S = structure_by_page(structure_rows)
    alias = {n: k for k, pg in S.items() for n in pg["names"]}
    by_page: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    boxes: Dict[tuple, List[List[float]]] = defaultdict(list)
    sheet_of: Dict[tuple, str] = {}
    names_of: Dict[tuple, set] = defaultdict(set)
    for r in wall_rows or []:
        p = r.get("payload") or {}
        if (r.get("record_type") or "wall") != "wall" or not p.get("unlayered_version"):
            continue
        names = _key_page(r)
        if not names:
            continue
        k = names[0]
        names_of[k].update(names)
        sheet_of[k] = str(r.get("sheet_number") or "")
        if p.get("viewport_box") and p["viewport_box"] not in boxes[k]:
            boxes[k].append(p["viewport_box"])
        rows_k = by_page.setdefault(k, [])
        if p.get("kind") == "column" and p.get("perimeter_in") is not None:
            rows_k.append(r)
    verdicts: Dict[int, Dict[str, Any]] = {}
    census: Dict[tuple, Dict[str, Any]] = {}
    for k, rows in by_page.items():
        sk = next((alias[n] for n in [k] + sorted(names_of[k]) if n in alias), None)
        pg = S.get(sk) if sk is not None else None
        ppi = None
        for r in rows:
            ppi = ppi or pt_per_inch((r.get("payload") or {}).get("scale_text"))
        tol = None
        if pg is not None and pg["reg_ok"] and pg["residual_pt"] is not None:
            tol = pg["residual_pt"] + (STRUCT_PEN_PT + ARCH_EDGE_PT) / 2.0
        # every structural column against every standing body: each outline holds the other's centre (grown by `tol`)
        cands = []
        if tol is not None:
            for i, r in enumerate(rows):
                p = r["payload"]
                q = p.get("quad") or []
                if len(q) < 3:
                    continue
                c = _centre(q)
                for j, s in enumerate(pg["columns"]):
                    if _grown_covers(s["poly"], c, tol) and _grown_covers(q, s["centre"], tol):
                        cands.append((math.dist(c, s["centre"]), i, j))
        cands.sort()
        got_r: Dict[int, int] = {}
        got_s: Dict[int, int] = {}
        for _d, i, j in cands:
            if i in got_r or j in got_s:
                continue
            got_r[i], got_s[j] = j, i
        n_on = 0
        for i, r in enumerate(rows):
            p = r["payload"]
            st = p.get("stands")
            v = {"on_count": False, "proof": None, "why": "", "structural": None, "size_differs": False}
            if i in got_r:
                s = pg["columns"][got_r[i]]
                sz = None
                if ppi:
                    a, b = _sides_pt(s["poly"])
                    sz = [round(a / ppi, 1), round(b / ppi, 1)]
                v["structural"] = {"label": s["label"], "sheet": s["sheet"], "size_in": sz}
                if sz and ppi:
                    tol_in = (STRUCT_PEN_PT + ARCH_EDGE_PT) / ppi
                    mine = sorted(float(x) for x in p.get("size_in") or (0.0, 0.0))
                    v["size_differs"] = abs(sz[0] - mine[0]) > tol_in or abs(sz[1] - mine[1]) > tol_in
            if st is None:
                v["why"] = WHY_NOT_READ
            elif st == STANDS_IN_WALL:
                v["why"] = WHY_IN_WALL
            elif i in got_r:
                v.update(on_count=True, proof="structural")
            elif p.get("printed_size"):
                v.update(on_count=True, proof="printed")
            elif pg is None:
                v["why"] = WHY_NO_STRUCTURE
            elif tol is None:
                v["why"] = WHY_NO_RESIDUAL if pg["reg_ok"] else (
                    f"the structural plan's registration on this floor is not confident ({pg['reg_why']}); and its size is "
                    "not printed on the drawing as a column size")
            else:
                v["why"] = WHY_NO_MATCH
            if v["on_count"]:
                n_on += 1
            verdicts[id(r)] = v
        # B: the census
        bx = boxes.get(k) or []
        sheet = sheet_of.get(k, "")
        read = _n(n_on, "column") + " read"
        if pg is None:
            c = {"sheet": sheet, "read": n_on, "structural": None, "confirmed": False, "unmatched": [], "has_plan": False,
                 "sentence": f"{read}; no structural plan is registered to this floor to check the count against: check"}
        elif not pg["reg_ok"]:
            c = {"sheet": sheet, "read": n_on, "structural": None, "confirmed": False, "unmatched": [], "has_plan": True,
                 "sentence": f"{read}; the structural plan's registration on this floor is not confident ({pg['reg_why']}), "
                             f"so its columns cannot be counted on this drawing: check"}
        elif not bx:
            c = {"sheet": sheet, "read": n_on, "structural": None, "confirmed": False, "unmatched": [], "has_plan": True,
                 "sentence": f"{read}; the stored rows do not say where the drawing is on the sheet, so the structural plan's "
                             f"columns cannot be counted inside it: read the plan again"}
        else:
            inside = [j for j, s in enumerate(pg["columns"]) if _in_box(s["centre"], bx)]
            on_ids = {i for i, r in enumerate(rows) if verdicts[id(r)]["on_count"]}
            unmatched = [j for j in inside if not (j in got_s and got_s[j] in on_ids)]
            M = len(inside)
            sh = "/".join(pg["sheets"]) or "the structural plan"
            ok = n_on == M and not unmatched
            if ok:
                sent = f"{read}; the structural plan ({sh}) shows {M}, each one of them"
            elif n_on == M:
                sent = (f"{read}, the structural plan shows {M}, but {len(unmatched)} of its columns stand where no column "
                        f"is read: check")
            else:
                sent = f"{read}, the structural plan shows {M}, check"
            c = {"sheet": sheet, "read": n_on, "structural": M, "confirmed": ok, "sentence": sent, "has_plan": True,
                 "structural_sheets": pg["sheets"],
                 "unmatched": [{"label": pg["columns"][j]["label"], "centre": [round(v, 1) for v in pg["columns"][j]["centre"]]}
                               for j in unmatched]}
        census[k] = c
    return {"columns": verdicts, "pages": census}


def _n(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def page_of(row: Dict[str, Any]) -> Optional[tuple]:
    """The page name `decide` keys a wall row's census by."""
    names = _key_page(row)
    return names[0] if names else None


__all__ = ["REG_PT_PER_IN", "STRUCT_PEN_PT", "ARCH_EDGE_PT", "PIECE", "WHY_IN_WALL", "WHY_NO_STRUCTURE", "WHY_NO_MATCH",
           "WHY_NO_RESIDUAL", "WHY_NOT_READ", "residual_pt", "structure_by_page", "decide", "page_of"]
