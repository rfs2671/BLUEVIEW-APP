"""ONE LEDGER FOR EVERY STRUCTURAL COLUMN AND WALL: each one of each floor ends in exactly one state, and the counts add up to the members drawn.

    same                    size and place agree within what the two drawings can show
    off                     it stands so many inches from where the architect draws it, or reaches so far out of his concrete
    other size              the sides differ (for a wall: its thickness, or how much of it he draws)
    turned                  the long side runs the other way
    none                    the architect draws no concrete there
    untold                  could not be told: the reason, and what to do

and, the other way round, every body of a column's size that only the architect draws ("only architect").

A member that is on the structural plan and not in the ledger is a fault of the comparison: its drawing is then not called compared
(`missing`). Pure: rows and findings in, dicts out. The measuring is lib.plan_member_fit's, the reading lib.plan_structure_vs_arch's."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SAME, OFF, SIZE, TURNED, NONE, UNTOLD, ONLY_ARCH = "same", "off", "other size", "turned", "none", "untold", "only architect"
STATES = (SAME, OFF, SIZE, TURNED, NONE, UNTOLD)

#: the structural members the ledger holds (a stud wall, a post and a bearing wall too: they are named, with the reason, where they are not compared)
COLUMNS, WALLS = ("column", "post"), ("shear_wall", "wall", "bearing_wall")

ASK = "Ask the engineer and the architect which plan is right."
ON_SITE = "Measure on site from the dimensions of the structural plan before the forms are set."

INSIDE = "the architect draws them inside a longer piece of concrete that hides where they end"
PART_SHOWN = "another symbol is drawn over the architect's column, and only pieces of it show"
HIDDEN_WALL = "the architect draws them inside a wider piece of concrete that hides both of their faces"
DOTTED = "the architect draws concrete there with a dotted pattern and not with the fill of his other concrete, and the app cannot measure it"
LEFT_OUT = "the comparison left it out"
NOT_SHOWN = "the architect's plan shows no column or wall of that shape there"


def drawn(rows: Iterable[dict]) -> List[dict]:
    """The columns and walls the structural plans draw as members of their own floor. One drawn dashed as standing on the floor below is that floor's."""
    return [r for r in rows or () if r.get("element") in COLUMNS + WALLS and (r.get("attrs") or {}).get("drawn_as") in (None, "at_level")]


def key(row: dict) -> int:
    return id(row)


def _no(sheet: Any) -> str:
    return re.sub(r"\.00$", "", str(sheet or ""))


def entry(row: dict, state: str, *, reason: str = "", do: str = "", **more: Any) -> dict:
    at = row.get("attrs") or {}
    return {"element": "column" if row.get("element") in COLUMNS else "wall", "of": row.get("element"), "level": row.get("level"), "tag": row.get("tag") or at.get("wall_mark"),
            "a_sheet": _no((row.get("a_sheet") or {}).get("sheet_number")), "s_sheet": _no((row.get("s_sheet") or {}).get("sheet_number")),
            "a_page_id": str((row.get("a_sheet") or {}).get("page_id")), "s_page_id": str((row.get("s_sheet") or {}).get("page_id")),
            "size_in": [round(float(at[k]), 1) for k in ("thickness_in", "length_in") if at.get(k)] or None, "polygon_a": row.get("polygon_a"),
            "state": state, "reason": reason, "do": do, **more}


def state_of(c: dict) -> str:
    """The one state of a compared column (plan_structure_vs_arch.compare_member) or wall (compare_wall)."""
    d = c.get("differences") or []
    if "same" in d:
        return SAME
    if "not_drawn" in d:
        return NONE
    if "turned" in d:
        return TURNED
    if "shifted" in d or "stands_out" in d or "one_face" in d:
        return OFF
    if any(x in d for x in ("larger", "smaller", "different_size", "thickness", "partly")):
        return SIZE
    return UNTOLD


def of_member(row: dict, c: dict) -> dict:
    st = state_of(c)
    more = {k: c[k] for k in ("arch_in", "way", "from_wall", "side_hidden") if c.get(k)}
    one = c.get("one_face") if "one_face" in (c.get("differences") or []) else None
    off = one["in"] if one else c.get("shift_in") if "stands_out" not in (c.get("differences") or []) else c.get("out_in")
    if off is not None and st not in (SAME, UNTOLD, NONE):
        more["off_in"] = off
    if st == UNTOLD:
        why = DOTTED if c.get("dotted") else PART_SHOWN if c.get("part_drawn") else INSIDE if row.get("element") in COLUMNS else HIDDEN_WALL
        return entry(row, st, reason=why, do=ON_SITE, **more)
    said = {SAME: "", OFF: "the architect draws it in another place", SIZE: "the architect draws it another size", TURNED: "the architect draws it turned",
            NONE: "the architect draws no concrete there"}[st]
    if "stands_out" in (c.get("differences") or []):
        said = "it reaches out of the concrete the architect draws there"
    if one:
        said = "one face of it stands in another place than the architect draws it"
    if "partly" in (c.get("differences") or []) and st == SIZE:
        said = f"the architect draws no concrete along about {round(c['bare_in']):g} in of it"
    return entry(row, st, reason=said, do="" if st == SAME else ASK, **more)


def of_body(body: dict, ref: dict, s_ref: Optional[dict], level: str, state: str = ONLY_ARCH, reason: str = "the app read no column or wall there on the structural plan", element: str = "column") -> dict:
    return {"element": element, "of": f"architect's {element}", "level": level, "tag": None, "a_sheet": _no(ref.get("sheet_number")), "s_sheet": _no((s_ref or {}).get("sheet_number")),
            "a_page_id": str(ref.get("page_id")), "s_page_id": str((s_ref or {}).get("page_id")), "size_in": None, "arch_in": [round(body["short_in"]), round(body["long_in"])],
            "polygon_a": body["polygon"], "state": state, "reason": reason, "do": ASK}


def missing(rows: Iterable[dict], done: Dict[int, dict]) -> List[dict]:
    return [r for r in rows if key(r) not in done]


def counts(entries: Iterable[dict]) -> Dict[str, Dict[str, int]]:
    """{"column": {state: n}, "wall": {...}} of the members of the structural plans (what only the architect draws is not one of them)."""
    out: Dict[str, Counter] = defaultdict(Counter)
    for e in entries:
        if e["state"] != ONLY_ARCH:
            out[e["element"]][e["state"]] += 1
    return {k: dict(v) for k, v in out.items()}


def _n(k: int, one: str, many: str) -> str:
    return f"{k:,} {one if k == 1 else many}"


def _list(xs: Sequence[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def how_many(entries: Sequence[dict]) -> str:
    """"12 columns and 3 pieces of wall"; "" for none."""
    cols, walls = (sum(1 for e in entries if e["element"] == k) for k in ("column", "wall"))
    said = [w for w in (_n(cols, "column", "columns") if cols else "", _n(walls, "piece of wall", "pieces of wall") if walls else "") if w]
    return _list(said) if said else ""


def words(entries: Sequence[dict]) -> str:
    """The counts in one plain line. Each member is counted once on each floor it is drawn on, and the parts add up to the whole."""
    c = Counter(e["state"] for e in entries if e["state"] != ONLY_ARCH)
    who = how_many([e for e in entries if e["state"] != ONLY_ARCH])
    if not who:
        return ""
    say = ((SAME, "drawn alike on both plans"), (OFF, "in another place or reaching out of the architect's concrete"), (SIZE, "of another size"), (TURNED, "turned"),
           (NONE, "not drawn by the architect"), (UNTOLD, "could not be told"))
    more = how_many([e for e in entries if e["state"] == ONLY_ARCH])
    hid = sum(1 for e in entries if e["state"] == SAME and e.get("side_hidden"))
    unseen = f" ({hid:,} of them with a side that runs into other concrete, so that side was not measured)" if hid else ""
    return f"{who}, counted on each floor: " + _list([f"{c[s]:,} {w}{unseen if s == SAME else ''}" for s, w in say if c[s]]) + (
        f"; {more} more only on the architect's plans" if more else "")


__all__ = ["SAME", "OFF", "SIZE", "TURNED", "NONE", "UNTOLD", "ONLY_ARCH", "STATES", "drawn", "entry", "of_member", "of_body", "state_of", "missing", "counts", "how_many", "words", "key"]
