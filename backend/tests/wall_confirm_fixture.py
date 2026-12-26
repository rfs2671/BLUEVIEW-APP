"""Synthetic stored plan_walls rows of a layerless set, for the wall-confirmation tests (no drawing, no database)."""
from __future__ import annotations

_n = [0]


def wall(page, x, y, *, status="unproven", lf=10.0, thick=4.0, wtype=None, measured=None, axis="h", w=40.0, **extra):
    _n[0] += 1
    rect = [x, y, x + (w if axis == "h" else 4), y + (4 if axis == "h" else w)]
    return {"_id": f"w{_n[0]}", "project_id": "P", "file_id": "F", "file_hash": "H", "page_id": f"pg{page}",
            "page_number": page, "sheet_number": f"A-{page}", "sheet_title": {15: "PROPOSED 2ND FLOOR PLAN", 18: "PROPOSED 5TH-7TH FLOOR PLAN"}[page],
            "record_type": "wall", "status": status, "ordinal": _n[0],
            "payload": {"kind": "wall", "track": "filed", "floor": "FLOOR_2" if page == 15 else None, "source": "unlayered",
                        "viewport": "PLAN", "scale_text": '1/8" = 1\'-0"', "lf": lf, "thick_in": thick, "axis": axis, "rect": rect, "pieces": [rect],
                        "wall_type": wtype, "measured_type": measured}}


def oracle(page, apartments):
    return {"_id": f"o{page}", "project_id": "P", "file_id": "F", "file_hash": "H", "page_id": f"pg{page}", "page_number": page,
            "sheet_number": f"A-{page}", "sheet_title": "", "record_type": "wall", "status": "proof", "ordinal": 0,
            "payload": {"kind": "oracle_proof", "track": "filed", "viewport": "PLAN", "source": "unlayered",
                        "apartments": [{"name": n[0], "names": n, "x": x, "y": y} for n, x, y in apartments]}}


def stamp(rows, floors=("5", "6", "7"), page=18):
    """payload.typical_levels on every row of the typical sheet, as a real pass writes it (plan_glyph_pass.mark_typical)."""
    for r in rows:
        if r["page_number"] == page:
            r["payload"]["typical_levels"] = list(floors)
    return rows


def rows(stamped=True):
    """2nd floor: apartment 2A (one wall unproven), 2B (every wall proven: never asked), the core (one unproven outer wall),
    a window frame. Typical plan: apartment 5A (covers 5, 6, 7), one unproven wall, and a proven core."""
    out = [
        oracle(15, [(["2A"], 100, 100), (["2B"], 700, 100)]),
        wall(15, 90, 90, status="unproven", lf=30.0, measured="P1A", wtype=None),
        wall(15, 90, 150, status="typed", lf=12.0, wtype="P1A"),
        wall(15, 690, 90, status="typed", lf=20.0, wtype="P1B"),
        wall(15, 690, 150, status="untyped", lf=5.0),
        wall(15, 1500, 90, status="unproven", lf=50.0, thick=12.0, measured="W1"),         # outer: the core
        wall(15, 60, 60, status="window", lf=0.7, thick=7.0),
        oracle(18, [(["5A", "6A", "7A"], 100, 100)]),
        wall(18, 90, 90, status="unproven", lf=40.0, measured="P1A"),
        wall(18, 1500, 90, status="typed", lf=60.0, thick=12.0, wtype="W1"),
    ]
    return stamp(out) if stamped else out
