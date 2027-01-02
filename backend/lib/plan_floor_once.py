"""A COUNT IS A SUM OVER FLOORS, EACH FLOOR ONCE.

One floor may stand on two sheets of a trade: a duct plan and a piping plan, the whole floor and an enlarged part of it. Adding
the sheets up then counts it twice, and a doubled number can even be the schedule's by chance (3 and 3, and the schedule says
6). So before a number of several sheets is confirmed, asked about or compared:

  the same ones on both   the duct plan and the piping plan of a floor, every place the same: one of them is counted (once(), split())
  anything else           nothing is added and nothing confirms the sum, and the reason names the sheets (not_once())

Used by the schedule's agreement (lib.plan_search: equipment, doors and windows), by the picture questions
(lib.plan_count_questions) and, for a floor drawn more than once, by the plumbing count (lib.plan_plumbing_fixtures).

Pure: rows and places in, answers out.
"""
from __future__ import annotations

import functools
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

Box = Sequence[float]


def _centre(b: Box) -> Tuple[float, float]:
    return (float(b[0]) + float(b[2])) / 2, (float(b[1]) + float(b[3])) / 2


def _and(xs: Sequence[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


#: the same thing on two plans of one floor stands this near, once the plans are laid over each other (drawing points)
SAME_PLACE = 36.0


def floors_of(p: Dict[str, Any]) -> Optional[frozenset]:
    """the floors a sheet's count is for, or None when they are not proven"""
    from lib.plan_sheet_roles import title_levels
    from lib.plan_takeoff_plain import floor_key
    if p.get("sure") is False or p.get("mixed"):
        return None
    out = set()
    for lv in p["levels"]:
        got = title_levels(str(lv)) or [k for k in [floor_key(str(lv))] if k != "Other"]
        if len(got) != 1:
            return None
        out.add(str(got[0]))
    return frozenset(out) or None


def same_places(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Each place of one drawing is a place of the other: where they stand, moved as their titles are (`at`, two drawings on one
    sheet), or (three or more) with one plan moved as a whole."""
    if len(a["boxes"]) != len(b["boxes"]):
        return False
    pa, pb = [_centre(x) for x in a["boxes"]], [_centre(x) for x in b["boxes"]]
    mid = lambda ps: (sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps))  # noqa: E731
    moves = [(0.0, 0.0)] + ([(b["at"][0] - a["at"][0], b["at"][1] - a["at"][1])] if a.get("at") and b.get("at") else []) + ([tuple(u - v for u, v in zip(mid(pb), mid(pa)))] if len(pa) >= 3 else [])
    for dx, dy in moves:
        left = list(pb)
        for x, y in pa:
            near = min(left, key=lambda q: math.dist(q, (x + dx, y + dy)))
            if math.dist(near, (x + dx, y + dy)) > SAME_PLACE:
                break
            left.remove(near)
        else:
            return True
    return False


def same_ones(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Two plans of one floor show the same things: their titles say that they are the whole floor for two different systems (the
    duct plan and the piping plan), and the places are the same. Neither alone is a proof: two wings, or twin buildings, laid out
    alike have the same places under one and the same title, and their things are to be added."""
    from lib.plan_tag_words import system_of
    x, y = system_of(a.get("sheet_title")), system_of(b.get("sheet_title"))
    return bool(x and y and x != y) and same_places(a, b)


def sheet_name(p: Dict[str, Any]) -> str:
    return str(p.get("sheet_number") or f"page {p.get('page_number')}")


def once(pages: List[Dict[str, Any]]) -> None:
    """A count is a sum over floors, each floor once. Every page gets the floors it is counted for (`levels`), and one of
      once      its floors are counted on the sheets named here, which show the same ones
      not_added why its number is not added to the others and not asked about: its floor is not known, or two sheets of one
                floor differ"""
    if len(pages) < 2:
        return
    from lib.plan_takeoff_plain import floors_phrase
    on = {id(p): floors_of(p) for p in pages}
    for p in pages:
        if on[id(p)] is None:
            p["not_added"] = (f"Not asked: the app cannot tell which floor sheet {sheet_name(p)} shows, so it may be a floor that another sheet shows too. "
                              "Count it by hand")
    known = [p for p in pages if on[id(p)]]
    groups: List[List[Dict[str, Any]]] = []
    for p in known:                                      # sheets that share a floor, also through a third one
        touch = [g for g in groups if any(on[id(p)] & on[id(q)] for q in g)]
        groups = [g for g in groups if not any(g is t for t in touch)] + [[q for g in touch for q in g] + [p]]
    for g in groups:
        if len(g) < 2:
            continue
        if any(on[id(a)] & on[id(b)] and not same_ones(a, b) for i, a in enumerate(g) for b in g[:i]):
            shared = {f for i, a in enumerate(g) for b in g[:i] for f in on[id(a)] & on[id(b)]}
            why = (f"Not asked: the app has {floors_phrase([f if f.isdigit() else f.capitalize() for f in shared])} on sheets {_and(sorted(map(sheet_name, g)))}, and it "
                   "cannot tell that they show the same ones, so their numbers are not added. Count that floor by hand")
            for p in g:
                p["not_added"] = why
            continue
        taken: Dict[str, Dict[str, Any]] = {}
        for p in sorted(g, key=lambda p: (-len(on[id(p)]), str(p.get("sheet_number")), p.get("page_number") or 0)):
            mine = on[id(p)] - set(taken)
            for q in g:
                if q is not p and on[id(q)] & on[id(p)]:
                    p.setdefault("also", []).append(sheet_name(q))
            if not mine:
                p["once"] = _and(sorted({sheet_name(taken[f]) for f in on[id(p)]}))
                continue
            p["levels"] = [lv for lv in p["levels"] if floors_of({"levels": [lv]}) & mine]
            taken.update({f: p for f in mine})


# ── the rows of a book (lib.plan_search) ───────────────────────────────────

def _row_page(r: Dict[str, Any]) -> tuple:
    return str(r.get("file_id")), str(r.get("page_number")), str(r.get("page_id"))


def _row_levels(r: Dict[str, Any]) -> Optional[frozenset]:
    """The floors one row's sheet is for: one drawing of several on the sheet names its own, a typical plan its own, else all
    the title names; None where nothing says."""
    from lib.plan_search import typical_levels
    return _levels(str(r.get("sheet_number") or ""), str(r.get("sheet_title") or ""), tuple(typical_levels(r)))


@functools.lru_cache(maxsize=4096)
def _levels(number: str, title: str, typical: Tuple[str, ...]) -> Optional[frozenset]:
    from lib.plan_sheet_roles import title_levels
    m = re.search(r"\[level ([^\]]+)\]\s*$", number)
    got = [m.group(1)] if m else typical or title_levels(title)
    return frozenset(str(x).strip().lower() for x in got) or None


def _pages(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The sheets these rows stand on, each with its floors (`on`), its places and the plan it was laid on (`arch`)"""
    out: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        k = _row_page(r)
        p = out.get(k)
        if p is None:
            arch = (r.get("payload") or {}).get("arch") if isinstance(r.get("payload"), dict) else None
            p = out[k] = {"key": k, "sheet_number": r.get("sheet_number"), "page_number": r.get("page_number"), "sheet_title": r.get("sheet_title"),
                          "arch": str((arch or {}).get("sheet_number") or "") if isinstance(arch, dict) else "", "on": set(), "boxes": [], "lost": False}
        lv = _row_levels(r)
        if lv:
            p["on"] |= lv
        if r.get("bbox"):
            p["boxes"].append(r["bbox"])
        else:
            p["lost"] = True
    return sorted(out.values(), key=lambda p: (-len(p["on"]), str(p["sheet_number"]), str(p["key"])))


def split(rows: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(the rows to count, the rows of sheets that show the same ones again) of ONE mark. A sheet is left out only when all its
    floors stand on one other sheet with every place the same."""
    if len({_row_page(r) for r in rows}) < 2:
        return list(rows), []
    kept: List[Dict[str, Any]] = []
    again = set()
    for p in _pages(rows):
        if p["on"] and not p["lost"] and any(p["on"] <= q["on"] and not q["lost"] and same_ones(q, p) for q in kept):
            again.add(p["key"])
        else:
            kept.append(p)
    return [r for r in rows if _row_page(r) not in again], [r for r in rows if _row_page(r) in again]


def not_once(rows: Sequence[Dict[str, Any]]) -> Tuple[str, set]:
    """("", none) when the rows of ONE mark hold each floor once; else (why their sum is no count, the sheets that share a
    floor). A sheet whose title names no floor is told from the others only by the plan its number goes with, and only when
    each of the others has one too."""
    if len({_row_page(r) for r in rows}) < 2:
        return "", set()
    from lib.plan_takeoff_plain import floors_phrase
    pages = _pages(rows)
    unknown = [p for p in pages if not p["on"] and (not p["arch"] or any(not q["arch"] for q in pages))]
    shared, sheets = set(), []
    for i, a in enumerate(pages):
        for b in pages[:i]:
            both = a["on"] & b["on"]
            if both or not (a["on"] and b["on"]) and a["arch"] and a["arch"] == b["arch"]:
                shared |= both
                sheets += [p for p in (a, b) if not any(p is q for q in sheets)]
    if sheets:
        floor = floors_phrase([f if f.isdigit() else f.capitalize() for f in shared]) if shared else "one floor"
        return (f"the app has {floor} on sheets {_and(sorted(map(sheet_name, sheets)))}, and it cannot tell that they show the same ones, "
                f"so {NOT_ADDED}"), {p["key"] for p in sheets}
    if unknown:
        return (f"the app cannot tell which floor sheet {_and(sorted(map(sheet_name, unknown)))} shows, so it may be a floor that another sheet "
                f"shows too, and {NOT_ADDED}"), set()
    return "", set()


#: on a row read from a sheet that has part of its floor on it twice (plan_sheet_roles.drawn_again): the sentence that says so. The take-off gives
#: such a number as "counted so far, not settled" and reads the rows `as_counted`; whoever does not know how to say that gives no number
#: (plan_search._not_once), so that it is never said as a count, nor as "at least".
DRAWN_TWICE = "drawn_twice"


def drawn_twice(rows: Sequence[Dict[str, Any]]) -> Tuple[str, set]:
    """(why the number of these rows is not settled, the pages that have part of a floor on them twice), ("", none) for none"""
    on = [r for r in rows if isinstance(r.get("payload"), dict) and r["payload"].get(DRAWN_TWICE)]
    return "; ".join(dict.fromkeys(str(r["payload"][DRAWN_TWICE]) for r in on)), {_row_page(r) for r in on}


def as_counted(records: Optional[Sequence[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """The records for the take-off, which holds such numbers itself (plan_takeoff_plain._drawn_twice)."""
    return [dict(r, payload={k: v for k, v in r["payload"].items() if k != DRAWN_TWICE}) if isinstance(r.get("payload"), dict) and DRAWN_TWICE in r["payload"] else r
            for r in records or []]


#: the end of every such reason
NOT_ADDED = "their numbers are not added"
