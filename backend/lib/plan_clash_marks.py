"""The printed column number a place is found by. A superintendent walks to "column 14"; "the middle of sheet P-202" is no place on a floor.

Only a number the structural plan prints at a column (the member's own tag) is named, with how far away that column stands, and only on the
architect's plan the place itself is measured on. Nothing here decides anything about a place."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

#: a column farther away than this (ft, from its outline) does not help to find the place
REACH_FT = 16.0


def _gap(p: Sequence[float], poly: Sequence[Sequence[float]]) -> float:
    """From a point to an outline (0 inside it)."""
    x, y, on, best = p[0], p[1], False, math.inf
    for (x1, y1), (x2, y2) in zip(poly, [*poly[1:], poly[0]]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            on = not on
        L = (x2 - x1) ** 2 + (y2 - y1) ** 2
        t = 0.0 if not L else min(1.0, max(0.0, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / L))
        best = min(best, math.hypot(x - x1 - t * (x2 - x1), y - y1 - t * (y2 - y1)))
    return 0.0 if on else best


class Columns:
    """The numbered columns of a set, by the architect's plan they are laid on."""

    def __init__(self, structure: Iterable[dict], scales: Dict[str, float]):
        self.scales = {str(k): float(v) for k, v in (scales or {}).items() if v}
        self.by: Dict[Tuple[Any, str], List[Tuple[str, Sequence]]] = defaultdict(list)
        #: the marks printed at the walls (plan_structural_concrete.wall_marks), by plan and floor
        self.walls: Dict[Tuple[Any, str], List[Tuple[str, Sequence]]] = defaultdict(list)
        for r in structure or ():
            tag, pid = str(r.get("tag") or "").strip(), str((r.get("a_sheet") or {}).get("page_id") or "")
            mark = str((r.get("attrs") or {}).get("wall_mark") or "")
            if r.get("element") == "shear_wall" and mark and pid and r.get("polygon_a"):
                self.walls[(r.get("track"), pid)].append((mark, r["polygon_a"]))
            if r.get("element") == "column" and tag and pid and r.get("polygon_a"):
                self.by[(r.get("track"), pid)].append((tag, r["polygon_a"]))
                if r.get("scale_pt_per_in"):
                    self.scales.setdefault(pid, float(r["scale_pt_per_in"]))

    def wall(self, track: Any, pid: Any, poly: Optional[Sequence[Sequence[float]]]) -> Optional[str]:
        """The mark printed at this very wall of that plan, None when none is, or when two floors on the plan print another."""
        got = {m for m, p in self.walls.get((track, str(pid)), ()) if poly and len(p) == len(poly) and all(math.dist(a, b) <= 1.0 for a, b in zip(p, poly))}
        return got.pop() if len(got) == 1 else None

    def near(self, track: Any, pid: Any, at: Optional[Sequence[float]]) -> Optional[dict]:
        """{"tag", "ft"} of the numbered column nearest to a point of that plan, None when none is within REACH_FT."""
        ppi = self.scales.get(str(pid))
        if at is None or not ppi:
            return None
        best = min(((_gap(at, poly) / ppi / 12.0, tag) for tag, poly in self.by.get((track, str(pid)), ())), default=None)
        return {"tag": best[1], "ft": best[0]} if best and best[0] <= REACH_FT else None


def words(near: Optional[dict]) -> str:
    """"about 5 ft from column 14"; "" when there is none."""
    if not near:
        return ""
    ft = near["ft"]
    away = "at" if ft < 0.25 else f"about {max(1, round(ft * 12))} in from" if ft < 1.5 else f"about {round(ft)} ft from"
    return f"{away} column {near['tag']}"


def _own(text: str, tag: str) -> bool:
    return bool(re.search(rf"\bcolumns? (?:[\w-]+(?:, | and ))*{re.escape(tag)}\b", text, re.I))


def _middle(pts: Sequence[Sequence[float]]) -> Optional[Tuple[float, float]]:
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) if pts else None


def _spot(r: dict) -> Tuple[Optional[str], Optional[Tuple[float, float]]]:
    """(the architect's plan, the middle of the place on it) of a line of the list."""
    if r.get("at_arch"):
        pid = str(r["at_arch"][0][0])
        return pid, _middle([a[1:3] for a in r["at_arch"] if str(a[0]) == pid])
    c = r.get("crop") or {}
    pts = [m[:2] for m in c.get("marks") or ()] or [q for h in c.get("hits") or () for q in h] or [q for h in [c.get("member"), *(c.get("members") or ())] for q in h or ()]
    return str(c.get("page_id") or ""), _middle(pts)


def locate(result: Dict[str, Any], rows: Sequence[dict], columns: Columns) -> None:
    """Gives every place its nearest numbered column: a place in or at concrete keeps it apart (`near_column`: its words are made when the list is
    read), any other place gets it into its place line. A place that names that column already, or spreads over a floor, is left alone."""
    for i in list(result.get("flags") or []) + list(result.get("within_tolerance") or []):
        fr, pid = i.get("frame") or {}, (i.get("a_sheet") or {}).get("page_id")
        pts = [(e["x"], e["y"]) for e in i.get("entries") or [] if "x" in e] or [q for e in i.get("entries") or [] for q in e.get("points") or []]
        near = columns.near(i.get("track"), pid, _middle(pts)) if i.get("concrete") else None
        if near:
            own = fr.get("element") == "column" and bool(fr.get("polygon_a")) and columns.near(i.get("track"), pid, _middle(fr["polygon_a"]))
            i["near_column"] = {"tag": own["tag"], "ft": 0.0, "own": True} if own and own["ft"] == 0 else near
        mark = columns.wall(i.get("track"), pid, fr.get("polygon_a")) if fr.get("element") == "shear_wall" else None
        if mark:
            i["wall_mark"] = mark
    for r in rows:
        if r.get("record_type") != "clash_more_item" or not r.get("place") or str(r["place"]).startswith("All over"):
            continue
        near = columns.near(r.get("track"), *_spot(r))
        if not near or _own(f"{r.get('title')} {r['place']}", near["tag"]):
            continue
        ft = str(r.get("floors_text") or "")
        tail = f". {ft[:1].upper() + ft[1:]}." if ft else "."
        old = str(r["place"])
        if old.endswith(tail):
            new = f"{old[:-len(tail)]}, {words(near)}{tail}"
            for k in ("place", "where", "b"):
                if r.get(k) == old:
                    r[k] = new


__all__ = ["REACH_FT", "Columns", "words", "locate"]
