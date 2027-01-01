"""THE APP'S SLEEVES AGAINST THE JOB'S OWN SLEEVE SHEET, when the set has one: same, moved and by how much, missing, extra, another size.

Run only AFTER a floor's drawing is made (lib.plan_sleeve_places never sees the sheet): the comparison is laid beside the drawing and changes nothing in
it. Each of the app's sleeves is matched with one hole of the sheet at most, so that the whole floor's distances are smallest, and like only with like:
  - at the same place: a hole of the pipe's own service (or, when the app does not know the service, of one it can be: a match by place alone);
  - "moved": the same service AND the same size of hole. The sheet does not print which hole is a riser's and which a fixture's, so without both a riser near
    a toilet's hole would be called moved to it. Without a service or a size the app says that it could not compare;
  - the outlets of fixtures (F-) are held against the holes that are left, by place alone: a hole where the app draws a toilet's outlet is not missing;
  - a hole near a sleeve that could not be compared is said apart: it may be that sleeve's;
  - every sleeve gets one line on what that sheet has at its place ("rows"), and what the two do not agree on is one list ("disagree"). The sheet never gives a pipe
    its size or a hole its place: it is a second look. When it is older than the plans the drawing is made from, that is said first;
  - the openings for ducts and other trades are never held against a pipe; those that stand where the app draws a duct or a sprinkler riser (D-) are counted.

Pure: rows in, plain data out."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_sleeve_drop_sheet as DP
from lib.plan_clash_match import holes_for
from lib.plan_sleeve_places import _lineup_in, feet

#: farther than this the two are not one sleeve moved (real inches)
MOVED_MAX_IN = 24.0
#: a hole for a fixture stands no farther than this from the outlet the app draws, and an opening no farther from the edge of the duct (real inches)
OUTLET_IN = 12.0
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


#: holes of the sheet that no pipe of a plumbing plan goes through, whatever stands near
OTHER_TRADES = {"duct openings", "elec. lines", "electrical", "sprinkler", "ducts", "duct"}


def _nearest(a: Sequence[Any], b: Sequence[Any], limit) -> Dict[int, int]:
    """Each place of `a` with one of `b` at most, by the smallest distances; `limit(i, j)`: how far the two may stand apart (points)."""
    d = sorted((math.dist(p, q), i, j) for i, p in enumerate(a) for j, q in enumerate(b) if math.dist(p, q) <= limit(i, j))
    out: Dict[int, int] = {}
    for _d, i, j in d:
        if i not in out and j not in out.values():
            out[i] = j
    return out


def _moves(s: dict, h: dict) -> bool:
    """Whether a sleeve and a hole that stand apart may be called one hole moved: one known service and one known size on both."""
    a, b = s["hole"]["d_in"], h.get("printed_size_in")
    return not str(s["service"]).startswith("one of ") and bool(a) and isinstance(b, (int, float)) and abs(a - b) <= SIZE_IN


def _day(t: Any) -> Tuple[int, int, int]:
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(t).strip())
    return (int(m.group(3)), int(m.group(1)), int(m.group(2))) if m else (0, 0, 0)


def _dated(doc: dict, holes: Sequence[dict], sh: dict, dates: Dict[str, str]) -> Tuple[str, Optional[str], Optional[str]]:
    """(the sheet by its number or title with its date, that date, how it is older than the plumbing plans of this floor)."""
    day = max((d for h in holes for d in h.get("revision_dates") or ()), key=_day, default=None)
    name = "the job's own sleeve drawing" + (f" {sh['sheet_number']}" if sh.get("sheet_number") else f" \u201c{sh['sheet_title']}\u201d" if sh.get("sheet_title") else "") + (f", dated {day}," if day else "")
    plans = [(dates[str(u.get("page_id"))], str(u.get("sheet_number") or u.get("sheet"))) for u in doc.get("sheets_used") or () if dates.get(str(u.get("page_id")))]
    late = [(d, s) for d, s in plans if day and _day(d) > _day(day)]
    if not late:
        return name, day, None
    return name, day, (f"The job's own sleeve drawing is dated {day} and is older than the plans of this floor ({', '.join(f'{s}, {d}' for d, s in late)}): "
                       "where the two do not agree, the plans may have changed since")


def _lines(doc: dict, mine: Sequence[dict], pair: Dict[int, int], same_in: float, near: Dict[int, Tuple[float, int]], at: Sequence, ppi: float, name: str, other: Dict[int, dict]) -> Dict[str, str]:
    """{a sleeve's number: what that sheet has at its place}. `other`: {sleeve: a hole there that is for something else}."""
    out = {}
    for i, s in enumerate(doc["sleeves"]):
        j = pair.get(i)
        if j is None and i in other:
            size = _size(other[i])
            out[str(s["no"])] = f"{name} has a {size + ' ' if size else ''}hole here, for {other[i].get('system') or 'something it does not name'}"
            continue
        if j is None and i not in near:
            out[str(s["no"])] = f"{name} has no hole here"
            continue
        d, j = (math.dist(s["at_pt"], at[j]) / ppi, j) if j is not None else near[i]
        size, ours = _size(mine[j]), s["hole"].get("d_in")
        v = mine[j].get("printed_size_in")
        t = f"{name} has a {size + ' ' if size else ''}hole {'here' if d <= same_in and i in pair else feet(d) + ' from here'}" + ("" if size else " and no size could be read at it")
        if i not in pair:
            t += ": nothing shows whether it is this pipe's"
        elif ours and isinstance(v, (int, float)) and abs(ours - v) > SIZE_IN:
            t += f", and this drawing a {ours:g}\" one"
        out[str(s["no"])] = t
    return out


def _disagree(doc: dict, size: Sequence[dict], moved: Sequence[dict], extra: Sequence[Any], missing: Sequence[dict], other: Dict[Any, dict]) -> List[Dict[str, Any]]:
    """[{"kind", "sleeves", "text"}]: what the two drawings do not agree on, one line for each kind and size."""
    from lib import plan_sleeve_engineer as E
    out: List[Dict[str, Any]] = []
    by: Dict[tuple, List[Any]] = {}
    for x in size:
        by.setdefault((x["ours_in"], x["sheet_in"]), []).append(x["no"])
    for (a, b), nos in sorted(by.items()):
        out.append({"kind": "size", "sleeves": nos, "text": f"{E.names(nos)}: {a:g}\" here, {b:g}\" on that sheet"})
    if moved:
        out.append({"kind": "moved", "sleeves": [x["no"] for x in moved], "text": f"{E.names([x['no'] for x in moved])}: that sheet has the hole at another place, " + ", ".join(f"{x['no']} by {feet(x['by_in'])}" for x in moved)})
    of: Dict[str, List[Any]] = {}
    for no, h in other.items():
        of.setdefault(str(h.get("system") or "something it does not name"), []).append(no)
    for word, nos in sorted(of.items()):
        out.append({"kind": "service", "sleeves": nos, "text": f"{E.names(nos)}: the hole of that sheet there is for {word}"})
    extra = [n for n in extra if n not in other]
    if extra:
        out.append({"kind": "extra", "sleeves": list(extra), "text": f"{E.names(extra)}: that sheet has no hole there"})
    for g in by_group(missing, "service", "size_text"):
        n = g["count"]
        out.append({"kind": "missing", "sleeves": [], "text": f"{n} hole{'s' if n > 1 else ''} of that sheet for {g['service'] or 'a pipe it does not name'}{', ' + g['size_text'] if g['size_text'] else ''}, {'have' if n > 1 else 'has'} no sleeve in this drawing"})
    return out


def compare(doc: Dict[str, Any], holes: Sequence[dict], sheet: Optional[dict] = None, dates: Optional[Dict[str, str]] = None) -> Optional[Dict[str, Any]]:
    """The `comparison` of one `sleeve_floor` document with the rows lib.plan_sleeves read from the job's sleeve sheet of the same floor; None when there is
    none or the two are not on one plan. `dates`: {plumbing page id: the latest date printed on it}."""
    ppi, page = doc["frame"].get("ppi"), doc["frame"].get("a_page_id")
    all_ = [h for h in holes if str(h.get("floor")) == doc["floor"]["key"] and _centre(h) and (h.get("a_sheet") or {}).get("page_id") in (None, page)]
    if not all_ or not ppi:
        return None
    mine = [h for h in all_ if h.get("kind") != "opening" and str(h.get("system")) not in OTHER_TRADES]
    rest = [h for h in all_ if not any(h is x for x in mine)]
    rms, _w = _lineup_in(all_[0].get("registration"), ppi)
    base = max((s["tolerance_in"] for s in doc["sleeves"]), default=1.0)
    same_in = round(math.hypot(base, 3 * (rms or 0.0)), 2)
    drawn = {str(h.get("system")) for h in mine}
    S, at = doc["sleeves"], [_centre(h) for h in mine]
    pair: Dict[int, int] = {}
    near: Dict[int, float] = {}                          # a sleeve that may be a hole of the sheet near it, and that nothing shows to be
    may: Dict[int, set] = {}                             # and those holes
    by_it: Dict[int, Tuple[float, int]] = {}             # the nearest of them
    if S and mine:
        far = 1e6
        cost = np.full((len(S), len(mine)), far)
        for i, s in enumerate(S):
            ok = _can_be(s["service"], drawn)
            for j, h in enumerate(mine):
                d = math.dist(s["at_pt"], at[j]) / ppi
                if d > MOVED_MAX_IN or str(h.get("system")) not in ok:
                    continue
                if d > same_in and not _moves(s, h):
                    if str(s["service"]).startswith("one of ") or not s["hole"]["d_in"] or not h.get("printed_size_in"):
                        near[i] = min(d, near.get(i, far))
                        may.setdefault(i, set()).add(j)
                        by_it[i] = min((d, j), by_it.get(i, (far, 0)))
                else:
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
    free = [j for j in range(len(mine)) if j not in used]
    F, D = list(doc.get("outlets") or ()), list(doc.get("ducts") or ())
    ours = [(k, o) for k, o in enumerate(free) if str(mine[o].get("system")) in _can_be("sanitary", drawn)]
    out_at = {ours[a][1]: F[b] for a, b in _nearest([at[j] for _k, j in ours], [o["at_pt"] for o in F], lambda _i, _j: OUTLET_IN * ppi).items()}
    perhaps = {j for i, js in may.items() if i not in pair for j in js} - used - set(out_at)
    row = lambda j: {"service": mine[j].get("system"), "size_text": _size(mine[j]), "kind": mine[j].get("kind"), "at_pt": [round(v, 2) for v in at[j]]}
    missing = [row(j) for j in free if j not in out_at and j not in perhaps]
    wide = lambda x: max((math.dist(p, x["at_pt"]) for p in x.get("outline_pt") or ()), default=0.0)
    of_ducts = _nearest([_centre(h) for h in rest], [x["at_pt"] for x in D], lambda _i, j: wide(D[j]) + OUTLET_IN * ppi)
    extra = [s["no"] for i, s in enumerate(S) if i not in pair and i not in near]
    unsaid = [s["no"] for i, s in enumerate(S) if i not in pair and i in near]
    sh = (sheet or all_[0]).get("sheet") or {}
    name, day, older = _dated(doc, all_, sh, dates or {})
    free_ = [h for j, h in enumerate(mine) if j not in used and j not in out_at] + rest
    alone = [i for i in range(len(S)) if i not in pair and i not in near]
    other = {alone[a]: free_[b] for a, b in _nearest([S[i]["at_pt"] for i in alone], [_centre(h) for h in free_], lambda _i, _j: same_in * ppi).items()}
    # a hole of that sheet where this drawing says that a drop ends: the one of the two that is wrong is wrong about a hole
    rings = [d for d in DP.rows_of(doc) if d["at_pt"]]
    drops = [(rings[a], free_[b]) for a, b in sorted(_nearest([d["at_pt"] for d in rings], [_centre(h) for h in free_], lambda _i, _j: same_in * ppi).items())]
    return {"date": day, "older": older, "rows": _lines(doc, mine, pair, same_in, by_it, at, ppi, name, other),
            "disagree": _disagree(doc, size, moved, extra, missing, {S[i]["no"]: h for i, h in other.items()})
            + [{"kind": "drop", "sleeves": [], "text": f"{d['no']}{' ' + d['tag'] if d['tag'] else ''}: that sheet has a {_size(h) + ' ' if _size(h) else ''}hole where this drawing ends the pipe marked DROP: check it"} for d, h in drops],
            "sheet": {"sheet_number": sh.get("sheet_number"), "title": sh.get("sheet_title"), "file_name": sh.get("file_name"), "page_number": sh.get("page_number"), "page_id": sh.get("page_id")},
            "on_sheet": len(all_), "pipes_on_sheet": len(mine), "other_trades": [{"service": h.get("system"), "size_text": _size(h), "at_pt": [round(v, 2) for v in _centre(h)]} for h in rest], "not_compared": unsaid, "outlets": [dict(row(j), no=o["no"]) for j, o in sorted(out_at.items())], "perhaps": [row(j) for j in sorted(perhaps)], "ducts": [D[j]["no"] for _i, j in sorted(of_ducts.items())],
            "same": same, "place_only": place, "moved": moved, "missing": missing, "extra": extra, "wrong_size": size, "tolerance_in": same_in,
            "text": f"The job's sleeve sheet has {len(mine)} round holes for pipes" + (f" (and {len(rest)} for ducts and other trades: {len(of_ducts)} of them stand where the app draws a duct or a sprinkler riser, D-)" if rest else "")
                    + f". The app draws {len(same)} of them at the same place" + (f", {len(place)} at a place where it could not say which pipe it is," if place else "")
                    + f" and {len(moved)} moved"
                    + (f"; {len(out_at)} stand where it draws the outlet of a toilet, tub or shower (F-)" if out_at else "") + (f"; {len(perhaps)} stand near sleeves that could not be compared and may be theirs" if perhaps else "")
                    + f"; {len(missing)} are not in the app's drawing."
                    + (f" {len(unsaid)} of the app's sleeves stand near a hole that could be theirs, and without a known service and size nothing shows that it is." if unsaid else "")
                    + f" {len(extra)} of the app's have no such hole on the sheet."}


def by_group(rows: Sequence[dict], *keys: str) -> List[Dict[str, Any]]:
    """[{key.., count}], most first: missing holes said by service and size."""
    n: Dict[tuple, int] = {}
    for r in rows:
        k = tuple(r.get(x) for x in keys)
        n[k] = n.get(k, 0) + 1
    return [dict(zip(keys, k), count=c) for k, c in sorted(n.items(), key=lambda kv: (-kv[1], str(kv[0])))]


__all__ = ["compare", "by_group", "MOVED_MAX_IN", "OTHER_TRADES"]
