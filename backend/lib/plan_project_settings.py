"""Plan settings a project's own people confirm (pure: no database, no network).

Today one: `floor_to_floor_in`, the height from one finished floor to the next,
in inches, confirmed by a named person on a date. It is NOT a clear ceiling
height (the slab and the ceiling build-up lie between them) and no drawing
proves it. The takeoff NEVER makes a quantity from it (Roy, 2026-12-15: wall square
feet come from the ceiling height on the drawings, not the floor-to-floor); it is
kept for the record and for placing floors in the 3D model.

The stored shape (a `plan_settings` field on the project document):

    {"floor_to_floor_in": 120.0 | None, "confirmed_by": "name", "confirmed_at": iso,
     "history": [{"floor_to_floor_in", "confirmed_by", "confirmed_at", "replaced_at", "replaced_by"}]}

Setting a value keeps the one it replaces on `history`; setting null clears
the value (the old one is kept the same way).
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from lib.plan_dates import local_day

#: a floor-to-floor outside this is a typing slip, not a building (6'-0" .. 20'-0")
MIN_FLOOR_TO_FLOOR_IN = 72.0
MAX_FLOOR_TO_FLOOR_IN = 240.0
HISTORY_MAX = 50


def validate_floor_to_floor(value: Any) -> Optional[float]:
    """None clears the setting; a number must be a finite inch figure in range."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("floor_to_floor_in must be a number of inches or null")
    v = float(value)
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError("floor_to_floor_in must be a finite number")
    if not (MIN_FLOOR_TO_FLOOR_IN <= v <= MAX_FLOOR_TO_FLOOR_IN):
        raise ValueError(f"floor_to_floor_in must be between {MIN_FLOOR_TO_FLOOR_IN:g} and "
                         f"{MAX_FLOOR_TO_FLOOR_IN:g} inches (6'-0\" to 20'-0\")")
    return round(v, 3)


def feet_inches(inches: float) -> str:
    """120 -> 10'-0"; 121.5 -> 10'-1 1/2"."""
    whole = int(inches // 12)
    rest = inches - whole * 12
    n = int(rest)
    frac = rest - n
    halves = {0.0: "", 0.25: " 1/4", 0.5: " 1/2", 0.75: " 3/4"}
    f = halves.get(round(frac * 4) / 4)
    if f is None or abs(frac * 4 - round(frac * 4)) > 1e-6:
        return f"{whole}'-{rest:g}\""
    if round(frac * 4) == 4:
        n, f = n + 1, ""
    return f"{whole}'-{n}{f}\""


def current(doc: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    d = (doc or {}).get("plan_settings") if isinstance(doc, dict) and "plan_settings" in doc else (doc or {})
    d = d if isinstance(d, dict) else {}
    return {"floor_to_floor_in": d.get("floor_to_floor_in"),
            "confirmed_by": d.get("confirmed_by"),
            "confirmed_at": d.get("confirmed_at"),
            "history": list(d.get("history") or [])}


def apply_floor_to_floor(old: Optional[Dict[str, Any]], value: Any, *, by: str, at: str) -> Dict[str, Any]:
    """The new stored document: the new value, who and when, and the old
    value pushed on `history`. Raises ValueError on a value out of range."""
    v = validate_floor_to_floor(value)
    prev = current(old)
    history = prev["history"]
    if prev["floor_to_floor_in"] is not None:
        history.append({"floor_to_floor_in": prev["floor_to_floor_in"],
                        "confirmed_by": prev["confirmed_by"], "confirmed_at": prev["confirmed_at"],
                        "replaced_at": at, "replaced_by": by})
    return {"floor_to_floor_in": v,
            "confirmed_by": by if v is not None else None,
            "confirmed_at": at if v is not None else None,
            "history": history[-HISTORY_MAX:]}


def for_takeoff(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What the takeoff reads: None until a height is confirmed."""
    c = current(doc)
    if c["floor_to_floor_in"] is None:
        return None
    return {"inches": float(c["floor_to_floor_in"]), "by": c["confirmed_by"] or "(unnamed)",
            "at": str(local_day(c["confirmed_at"]) or c["confirmed_at"] or "")[:10]}
