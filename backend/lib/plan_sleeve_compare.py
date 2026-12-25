"""THE APP'S SLEEVES AGAINST THE JOB'S OWN SLEEVE SHEET, when the set has one: same, moved and by how much, missing, extra, another size.

Run only AFTER a floor's drawing is made (lib.plan_sleeve_places never sees the sheet): the comparison is laid beside the drawing and changes nothing in
it. Each of the app's sleeves is matched with one hole of the sheet at most, of a service it can be, so that the whole floor's distances are smallest.

Pure: rows in, plain data out."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from lib.plan_clash_match import holes_for
from lib.plan_sleeve_places import _lineup_in, feet

#: farther than this the two are not one sleeve moved (real inches)
MOVED_MAX_IN = 24.0
#: hole sizes that differ by less are one size (in)
SIZE_IN = 0.26


def _can_be(service: str, drawn: Sequence[str]) -> set:
    names = service[7:].split(", ") if str(service).startswith("one of ") else [str(service)]
    out = set()
    for n in names:
        out |= set(holes_for("storm" if n == "drain" else n, drawn)) | ({"sanitary"} if n == "drain" else set())
    return out


def _size(r: dict) -> Optional[str]:
    v = r.get("printed_size_in")
    if isinstance(v, (list, tuple)) and v:
        return " x ".join(f"{x:g}\"" for x in v)
    return f"{v:g}\"" if isinstance(v, (int, float)) else str(r["printed_text"]) if r.get("printed_text") else None


def _centre(r: dict):
    f = r.get("footprint_arch") or {}
    if f.get("x") is not None:
        return float(f["x"]), float(f["y"])
    p = f.get("polygon") or f.get("points") or r.get("polygon_a")
    return None if not p else (sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p))


def compare(doc: Dict[str, Any], holes: Sequence[dict], sheet: Optional[dict] = None) -> Optional[Dict[str, Any]]:
    """The `comparison` of one `sleeve_floor` document with the rows lib.plan_sleeves read from the job's sleeve sheet of the same floor; None when there is
    none or the two are not on one plan."""
    ppi, page = doc["frame"].get("ppi"), doc["frame"].get("a_page_id")
    mine = [h for h in holes if str(h.get("floor")) == doc["floor"]["key"] and _centre(h) and (h.get("a_sheet") or {}).get("page_id") in (None, page)]
    if not mine or not ppi:
        return None
    rms, _w = _lineup_in(mine[0].get("registration"), ppi)
    base = max((s["tolerance_in"] for s in doc["sleeves"]), default=1.0)
    same_in = round(math.hypot(base, 3 * (rms or 0.0)), 2)
    drawn = {str(h.get("system")) for h in mine}
    S, at = doc["sleeves"], [_centre(h) for h in mine]
    pair: Dict[int, int] = {}
    if S:
        far = 1e6
        cost = np.full((len(S), len(mine)), far)
        for i, s in enumerate(S):
            ok = _can_be(s["service"], drawn)
            for j, h in enumerate(mine):
                d = math.dist(s["at_pt"], at[j]) / ppi
                if d <= MOVED_MAX_IN and str(h.get("system")) in ok:
                    cost[i, j] = d - MOVED_MAX_IN * 4          # one more pair is worth more than any shorter distance
        from scipy.optimize import linear_sum_assignment
        for i, j in zip(*linear_sum_assignment(cost)):
            if cost[i, j] < 0:
                pair[int(i)] = int(j)
    same, place, moved, size = [], [], [], []           # `place`: a hole stands there too, but which of its services the pipe is was not known here
    for i, j in sorted(pair.items()):
        s, h = S[i], mine[j]
        d = math.dist(s["at_pt"], at[j]) / ppi
        dx, dy = (at[j][0] - s["at_pt"][0]) / ppi, (at[j][1] - s["at_pt"][1]) / ppi
        if d <= same_in:
            (place if str(s["service"]).startswith("one of ") else same).append(s["no"])
        else:
            moved.append({"no": s["no"], "by_in": round(d, 1), "dx_in": round(dx, 1), "dy_in": round(dy, 1), "service": h.get("system"),
                          "text": f"Sleeve {s['no']}: the sleeve sheet has it {feet(d)} away."})
        a, b = s["hole"]["d_in"], h.get("printed_size_in")
        if a and isinstance(b, (int, float)) and abs(a - b) > SIZE_IN:
            size.append({"no": s["no"], "ours_in": a, "sheet_in": b})
    used = set(pair.values())
    missing = [{"service": h.get("system"), "size_text": _size(h), "kind": h.get("kind"), "at_pt": [round(v, 2) for v in at[j]]} for j, h in enumerate(mine) if j not in used]
    extra = [s["no"] for i, s in enumerate(S) if i not in pair]
    sh = (sheet or mine[0]).get("sheet") or {}
    return {"sheet": {"sheet_number": sh.get("sheet_number"), "title": sh.get("sheet_title"), "file_name": sh.get("file_name"), "page_number": sh.get("page_number"), "page_id": sh.get("page_id")},
            "on_sheet": len(mine), "same": same, "place_only": place, "moved": moved, "missing": missing, "extra": extra, "wrong_size": size, "tolerance_in": same_in,
            "text": f"Of {len(mine)} holes on the job's sleeve sheet the app draws {len(same)} at the same place"
                    + (f", {len(place)} at a place where the app could not say which pipe it is," if place else "") + f" and {len(moved)} moved; {len(missing)} are not in the app's drawing, and "
                    f"{len(extra)} of the app's are not on the sheet."}


def by_group(rows: Sequence[dict], *keys: str) -> List[Dict[str, Any]]:
    """[{key.., count}], most first: missing holes said by service and size."""
    n: Dict[tuple, int] = {}
    for r in rows:
        k = tuple(r.get(x) for x in keys)
        n[k] = n.get(k, 0) + 1
    return [dict(zip(keys, k), count=c) for k, c in sorted(n.items(), key=lambda kv: (-kv[1], str(kv[0])))]


__all__ = ["compare", "by_group", "MOVED_MAX_IN"]
