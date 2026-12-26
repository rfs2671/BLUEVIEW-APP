"""TWO SLEEVE DRAWINGS OF ONE FLOOR. A revised sleeve file often stands beside the old one, and nothing on the sheets says which is current. Read
together every hole would count twice, so one hole would serve two pipes and a hole the revision removed would still be there.

So: a hole both drawings show, of the same kind at the same place, is ONE hole. When the two show the same part of the floor (most of the smaller
one's holes are on the other) they are two versions, and a hole missing from one of them is marked `one_version`: it is never counted as a pipe's
hole and never taken as missing; the place is named, and the reader is told that the two drawings differ. Two drawings of different parts of a floor share almost
no hole: their holes are simply all the holes of the floor."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: the same hole on two drawings of one floor: the same kind, the centres this close (in)
SAME_HOLE_IN = 3.0
#: two drawings show the same part of a floor when this share of the smaller one's holes is on the other too
SAME_PART = 0.5


def _xy(r: dict) -> Tuple[float, float]:
    return r["footprint_arch"]["x"], r["footprint_arch"]["y"]


def _name(rows: Sequence[dict]) -> str:
    s = rows[0].get("sheet") or {}
    dates = sorted({d for r in rows for d in r.get("revision_dates") or []}, key=lambda d: [int(x) if x.isdigit() else 0 for x in str(d).replace("-", "/").split("/")][::-1])
    t = f"\u201c{s.get('sheet_title') or s.get('sheet_number') or 'a sleeve drawing'}\u201d"
    return t + (f" dated {dates[-1]}" if dates else "")


def one_drawing_a_floor(sleeves: Sequence[dict], scales: Optional[Dict[str, float]]) -> Tuple[List[dict], List[dict]]:
    """(the rows with each hole once, [{"track", "floor", "a_sheet", "names", "only", "why"}] for each floor with two versions of its drawing)."""
    by: Dict[Tuple, Dict[str, List[dict]]] = defaultdict(lambda: defaultdict(list))
    out: List[dict] = []
    for r in sleeves:
        if not r.get("footprint_arch"):
            out.append(r)
            continue
        by[(r.get("track"), str((r.get("a_sheet") or {}).get("page_id")), str(r.get("floor")))][str((r.get("sheet") or {}).get("page_id"))].append(r)
    said: List[dict] = []
    for (track, a_pid, floor), sheets in by.items():
        ppi = (scales or {}).get(a_pid)
        if len(sheets) < 2 or not ppi:
            out += [r for rows in sheets.values() for r in rows]
            continue
        kept: List[dict] = []
        met: Dict[int, set] = {}                                    # id of a kept hole -> the drawings that show it
        for pid, rows in sheets.items():
            cell = SAME_HOLE_IN * ppi
            at: Dict[Tuple[int, int], List[dict]] = defaultdict(list)
            for q in kept:
                at[(int(_xy(q)[0] // cell), int(_xy(q)[1] // cell))].append(q)
            for r in rows:
                (x, y), k = _xy(r), (r.get("kind"), str(r.get("system")))
                near = [(math.hypot(_xy(q)[0] - x, _xy(q)[1] - y), n, q) for a in (-1, 0, 1) for b in (-1, 0, 1)
                        for n, q in enumerate(at.get((int(x // cell) + a, int(y // cell) + b), ()))
                        if (q.get("kind"), str(q.get("system"))) == k and pid not in met[id(q)]]
                best = min(near, default=None, key=lambda t: t[:2])
                if best and best[0] <= cell:
                    met[id(best[2])].add(pid)
                else:
                    kept.append(r)
                    met[id(r)] = {pid}
        same_part: set = set()
        rival: Dict[str, set] = defaultdict(set)                    # a drawing -> the other versions of the same part
        pids = list(sheets)
        for i, a in enumerate(pids):
            for b in pids[i + 1:]:
                both = sum(1 for q in kept if a in met[id(q)] and b in met[id(q)])
                if both >= SAME_PART * min(len(sheets[a]), len(sheets[b])):
                    same_part |= {a, b}
                    rival[a].add(b)
                    rival[b].add(a)
        # not on some version of the very part every drawing that shows it is of (a sheet of another part says nothing about it)
        only = [q for q in kept if set.intersection(*(rival[p] for p in met[id(q)])) - met[id(q)]]
        out += [dict(q, one_version=True, versions=len(same_part)) if any(q is o for o in only) else q for q in kept]
        if same_part:
            names = [_name(sheets[p]) for p in pids if p in same_part]
            n = len(only)
            said.append({"track": track, "floor": floor, "a_sheet": rows[0].get("a_sheet"), "names": names, "only": n,
                         "why": f"the set holds {len(names)} sleeve drawings of this floor ({' and '.join(names)}) and nothing on them says which one is current. A hole {'both' if len(names) == 2 else 'all of them'} show is "
                                + ("counted once; they show the same holes" if not n else f"counted once; {n} hole{'s are' if n != 1 else ' is'} {'on only one of them' if len(names) == 2 else 'missing from at least one of them'}, "
                                   "so a pipe that has only such a hole is listed to check on site, and such a hole is not compared with the floor above or below")})
    return out, said


__all__ = ["one_drawing_a_floor", "SAME_HOLE_IN", "SAME_PART"]
