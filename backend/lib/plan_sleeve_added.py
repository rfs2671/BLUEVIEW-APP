"""THE HOLES NO DRAWING SHOWS: an electric riser, a riser of the fire alarm or of low voltage cables, a refrigerant pipe. A person puts each where it goes; the app
puts none.

ELECTRIC FIRST. No electrical drawing is read, so the electric risers are never "none": every floor says that they are not in the drawing and why
(`electric` of a floor's document). Sheets that show power and risers are named as not read yet, lighting plans as what they are (lib.plan_electric_sheets), and it
is never said that there is no electrical drawing where one of either stands in the set.

A PERSON'S RISER is kept with the answers of the job (lib.plan_sleeve_store.ANSWERS, "added"), one record for one riser on all its floors:

    {"id", "set", "trade", "no": "E-1", "what", "size_in", "count", "way", "from", "to", "floors", "places": {floor: place}, "not_carried": {floor: why},
     "by", "by_id", "at", "was": [what it was before], "removed"}

Its number is its own: the next that was never given in this set and trade, a removed one is not used again, and no other hole's number is touched.

ITS PLACE ON A FLOOR is a point of that floor's plan together with the two lines it was measured from and where these stood. While the plan and those lines are
as they were, the hole stands. When the drawings are read again and they are not, the hole is not drawn there and is ASKED ABOUT AGAIN ("added_open"),
with the place its distances give now as a proposal. A riser goes straight up: the places on its other floors are carried over once, when a person puts it,
by the grid lines both plans name or by the columns both draw; where neither shows it, the person is asked to show it there.

A ROOM THE ARCHITECT NAMES for electric is a question, and by itself never a hole.

    add(docs, held, person, sheets)          the floors with "added", "added_open" and "electric"
    carried(held, docs, floor, at, span)     the places on the other floors
    with_added / with_change / with_removed  the person's document

Pure: dicts in, dicts out."""
from __future__ import annotations

import hashlib
import logging
import math
import re
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from lib import plan_electric_sheets as ES
from lib import plan_sleeve_looks as LK
from lib import plan_sleeve_sizes as Z

log = logging.getLogger(__name__)


class Trade(NamedTuple):
    mark: str           # what its numbers begin with
    one: str
    many: str
    head: str           # the heading of its table
    who: str            # who confirms it


TRADES: Dict[str, Trade] = {
    "electric": Trade("E-", "electric riser", "electric risers", "ELECTRIC", "the electrical engineer"),
    "fire_alarm": Trade("FA-", "fire alarm riser", "fire alarm risers", "FIRE ALARM", "the fire alarm engineer"),
    "low_voltage": Trade("LV-", "low voltage riser", "low voltage risers", "LOW VOLTAGE", "the engineer of the low voltage cables"),
    "refrigerant": Trade("MP-", "refrigerant or condensate riser", "refrigerant or condensate risers", "MECHANICAL PIPES", "the mechanical engineer"),
    "other": Trade("X-", "other riser", "other risers", "OTHER HOLES", "the engineer"),
}
#: a round pipe or conduit a person may name (inches), and how many side by side
LEAST_IN, MOST_IN, MOST_COUNT = 0.5, 12.0, 12
#: clear inches between the holes of one riser: the app's own spacing, said so
GAP_IN = 2.0
#: a line or a zero point that stands this near to where it stood is where it was (points on the sheet)
SAME_PT = 1.0
#: two ways to carry a place to another floor that differ by more than this do not agree (inches)
AGREE_IN = 3.0
#: a room of the same name whose distances from the same lines differ by no more than this stands over the other (inches)
OVER_IN = 24.0
#: how many earlier states of a riser its record keeps
KEEP = 20
ROOM = "electric_room"


# ── a place, and whether it still is one ───────────────────────────────────

def dims_of(at, doc) -> Tuple[Optional[Dict[str, Dict[str, Any]]], Optional[str]]:
    from lib.plan_sleeve_ducts import _dims
    return _dims(at, doc["grids"], doc["frame"]["ppi"])


def _line_of(doc: dict, name: str) -> Optional[dict]:
    got = [ln for ln in doc["grids"].get("lines") or () if ln["name"] == name]
    return got[0] if len(got) == 1 else None


def mark_of(doc: dict, at: Sequence[float]) -> Dict[str, Any]:
    """What a place on this floor's plan is known again by: the plan, its scale, and the two lines (or the zero point) it is measured from."""
    fr, g = doc["frame"], doc["grids"]
    out: Dict[str, Any] = {"page_id": str(fr.get("a_page_id")), "sheet": fr.get("a_sheet"), "page": [fr.get("page_w_pt"), fr.get("page_h_pt")], "ppi": fr["ppi"], "datum": None, "lines": None, "dims": None}
    dims, _why = dims_of(at, doc)
    if dims and g.get("datum"):
        out["datum"] = [float(v) for v in g["datum"]["at_pt"]]
    elif dims:
        out["lines"] = {k: {"name": d["grid"], "p1": list(ln["p1_pt"]), "p2": list(ln["p2_pt"])} for k, d in dims.items() for ln in [_line_of(doc, d["grid"])] if ln}
    if dims:
        out["dims"] = {k: {"grid": d["grid"], "side": d["side"], "distance_in": d["distance_in"]} for k, d in dims.items()}
    return out


def _off_line(ln: dict, p) -> float:
    (x0, y0), (x1, y1) = ln["p1"], ln["p2"]
    return abs((p[0] - x0) * (y1 - y0) - (p[1] - y0) * (x1 - x0)) / (math.dist((x0, y0), (x1, y1)) or 1.0)


def why_moved(place: dict, doc: dict) -> Optional[str]:
    """Why a place that was given on this floor's plan is not known to be there any more; None when it is."""
    fr, g = doc["frame"], doc["grids"]
    if not fr.get("ppi") or not fr.get("a_page_id"):
        return "no architect's plan of this floor could be used in the last reading"
    was, now = place.get("page") or [None, None], [fr.get("page_w_pt"), fr.get("page_h_pt")]
    if abs(float(place["ppi"]) - float(fr["ppi"])) > 1e-6 or all(was) and all(now) and max(abs(a - b) for a, b in zip(was, now)) > SAME_PT:
        return "the architect's plan of this floor is drawn at another size now"
    same_page = place["page_id"] == str(fr["a_page_id"])
    if not place.get("datum") and not place.get("lines"):
        return None if same_page else "the architect's plan of this floor was read again, and no grid line shows that it is the same"
    if g.get("status") != "proven":
        return "the grid lines it was measured from could not be read this time"
    if place.get("datum"):
        if not g.get("datum") or math.dist(place["datum"], g["datum"]["at_pt"]) > SAME_PT:
            return "the zero point it was measured from is not where it was"
    else:
        for ln in place["lines"].values():
            now_ = _line_of(doc, ln["name"])
            if now_ is None:
                return f"grid line {ln['name']}, which it was measured from, is not on the plan now"
            if max(_off_line(ln, now_["p1_pt"]), _off_line(ln, now_["p2_pt"])) > SAME_PT:
                return f"grid line {ln['name']}, which it was measured from, is not where it was"
    return None if same_page or place.get("sheet") == fr.get("a_sheet") else "another plan of the architect is used for this floor now"


def at_dims(dims: Optional[dict], doc: dict) -> Optional[List[float]]:
    """The point that stands so far from the lines of these names on this floor's plan; None when it has them not."""
    g, ppi = doc["grids"], doc["frame"].get("ppi")
    if not dims or not ppi or g.get("status") != "proven" or not {"x", "y"} <= set(dims):
        return None
    x, y = dims["x"], dims["y"]
    if g.get("datum"):
        if x["grid"] != "X" or y["grid"] != "Y":
            return None
        z = g["datum"]["at_pt"]
        return [z[0] + (1 if x["side"] == "right" else -1) * x["distance_in"] * ppi, z[1] + (1 if y["side"] == "below" else -1) * y["distance_in"] * ppi]
    a, b = _line_of(doc, x["grid"]), _line_of(doc, y["grid"])
    if not a or not b:
        return None

    def aside(ln, d, toward):
        (x0, y0), (x1, y1) = ln["p1_pt"], ln["p2_pt"]
        n = math.dist((x0, y0), (x1, y1)) or 1.0
        nx, ny = (y1 - y0) / n, -(x1 - x0) / n
        if nx * toward[0] + ny * toward[1] < 0:
            nx, ny = -nx, -ny
        return x0 + nx * d, y0 + ny * d, (x1 - x0) / n, (y1 - y0) / n
    p = aside(a, x["distance_in"] * ppi, (1 if x["side"] == "right" else -1, 0))
    q = aside(b, y["distance_in"] * ppi, (0, 1 if y["side"] == "below" else -1))
    det = p[2] * q[3] - p[3] * q[2]
    if abs(det) < 0.3:
        return None
    t = ((q[0] - p[0]) * q[3] - (q[1] - p[1]) * q[2]) / det
    return [p[0] + p[2] * t, p[1] + p[3] * t]


def shown(doc: dict) -> str:
    """A short mark of the plan a person puts a riser on: a place from a screen that showed another plan, or its lines elsewhere, is not taken."""
    fr, g = doc["frame"], doc["grids"]
    lines = [[ln["name"], *(round(v, 1) for p in (ln["p1_pt"], ln["p2_pt"]) for v in p)] for ln in g.get("lines") or ()] if g.get("status") == "proven" else []
    return hashlib.sha1(repr((str(fr.get("a_page_id")), fr.get("ppi"), fr.get("page_w_pt"), fr.get("page_h_pt"), lines, [round(v, 1) for v in (g.get("datum") or {}).get("at_pt") or ()])).encode()).hexdigest()[:12]


def page_of(doc: dict) -> Tuple[float, float]:
    """The size of the floor's plan (points); a large sheet where the reading did not keep it."""
    return float(doc["frame"].get("page_w_pt") or 5000.0), float(doc["frame"].get("page_h_pt") or 5000.0)


def rulers(doc: dict) -> Dict[str, Any]:
    """What the screen measures a place by, so that a person sees the two distances while he moves it: the engineer's zero point, or the lines that say a place
    (lib.plan_grid_lines.to_grid leaves out a name that two lines have). {"kind": "zero" | "lines" | "none", ...}"""
    from lib import plan_grid_lines as G
    g = doc["grids"]
    if g.get("status") != "proven":
        return {"kind": "none", "why": g.get("why")}
    if g.get("datum"):
        return {"kind": "zero", "at_pt": g["datum"]["at_pt"], "y_up": bool(g["datum"].get("y_up"))}
    twins = set(G.twice(g["lines"], g.get("left_out") or ()))
    return {"kind": "lines", "past_pt": G.PAST_END_PT, "lines": [{"name": ln["name"], "family": ln["family"], "angle": ln["angle_deg"], "p1": ln["p1_pt"], "p2": ln["p2_pt"]} for ln in g["lines"] if ln["name"] not in twins]}


def placed(held: Dict[str, Any], docs: Sequence[dict], floor: str, at: Optional[Sequence[float]], span: Sequence[str], old: Optional[dict] = None, only: bool = False) -> Tuple[Dict[str, dict], Dict[str, str]]:
    """The places of a riser on all the floors of `span` when a person puts it on `floor`. `only`: on this floor alone; the places the other floors have stay, and
    a floor without one is given one from here where that can be shown. `at` None: it stays where it is (its size, count or floors change)."""
    by = {str(d["floor"]["key"]): d for d in docs}
    keep = {f: p for f, p in ((old or {}).get("places") or {}).items() if f in span and f in by and not why_moved(p, by[f])} if only or at is None else {}
    if at is None:
        if floor not in keep:
            raise ValueError("Show the place of the riser on this floor first")
        if set(span) <= set(keep):
            return keep, {}
        at = keep[floor]["at"]
    w, h = page_of(by[floor])
    if not (0 <= at[0] <= w and 0 <= at[1] <= h):                # (NaN is on no plan)
        raise ValueError("That place is not on the plan")
    places, why = carried(held, docs, floor, at, span, keep.get(floor) if at is keep.get(floor, {}).get("at") else None)
    if floor in keep and keep[floor]["at"] == places[floor]["at"]:
        places[floor] = keep[floor]
    places.update({f: p for f, p in keep.items() if f != floor})
    return places, {f: w for f, w in why.items() if f not in places}


# ── from floor to floor ────────────────────────────────────────────────────

_BY_HAND = "put there by a person"


def carried(held: Dict[str, Any], docs: Sequence[dict], floor: str, at: Sequence[float], span: Sequence[str], start: Optional[dict] = None) -> Tuple[Dict[str, dict], Dict[str, str]]:
    """({floor: its place}, {floor: why its place there is not known}) of a riser that a person put on `floor` and that goes through `span`. A place is carried
    by the lines both plans name, or by the columns and pipes both draw; where the two ways do not agree it is not carried. `start`: the place it has on `floor`
    already, which may itself have been carried there: how far off that one may be goes on to the next floors."""
    from lib.plan_sleeve_ducts import _set_of
    S = _set_of(held)
    by = {str(d["floor"]["key"]): d for d in docs}
    at = [round(float(v), 2) for v in at]
    out = {floor: dict(start) if start else dict(mark_of(by[floor], at), at=at, err_in=0.0, how=_BY_HAND)}
    why: Dict[str, str] = {}
    i = list(span).index(floor)
    for way in (span[i + 1:], span[:i][::-1]):
        last = floor
        for f in way:
            d = by[f]
            if not d["frame"].get("ppi") or not d["frame"].get("a_page_id"):
                why[f] = "no architect's plan of this floor could be used"
                continue
            got = said = None
            for start in dict.fromkeys((floor, last)):       # from where the person put it when that can be shown, else floor by floor
                got, said = _carry(S, by[start], d, out[start])
                if got:
                    break
            if got:
                out[f], last = dict(mark_of(d, got["at"]), **got), f
            else:
                why[f] = said
    return out, why


def _carry(S, a: dict, b: dict, place: dict) -> Tuple[Optional[dict], Optional[str]]:
    at, err0 = place["at"], place.get("err_in") or 0.0
    fa, fb = a["frame"], b["frame"]
    if str(fa["a_page_id"]) == str(fb["a_page_id"]):
        return {"at": list(at), "err_in": err0, "how": "the two floors are drawn on one plan"}, None
    grid = at_dims(dims_of(at, a)[0], b)
    sh = S.shift(str(fb["a_page_id"]), str(fa["a_page_id"]))
    drawn = [at[0] - sh["dx"], at[1] - sh["dy"]] if sh else None
    if grid and drawn and math.dist(grid, drawn) / fb["ppi"] > max(AGREE_IN, sh["err_in"]):
        return None, f"the grid lines and the columns of {fa.get('a_sheet')} and {fb.get('a_sheet')} give two places for it"
    if not grid and not drawn:
        return None, f"nothing on {fa.get('a_sheet')} and {fb.get('a_sheet')} shows how the two floors stand over one another"
    err = _rms(a) + _rms(b) if grid else sh["err_in"]
    return {"at": [round(v, 2) for v in (grid or drawn)], "err_in": round(math.hypot(err0, err), 2), "how": f"by the {'zero point' if b['grids'].get('datum') else 'grid lines'} both plans have" if grid else sh["how"]}, None


def _rms(doc) -> float:
    """How far off the lines of a floor may stand on its plan (inches)."""
    return next((3 * s["lineup"]["rms_in"] for s in doc["sheets_used"] if s["role"] == "framing" and s["lineup"].get("usable") and s["lineup"].get("rms_in") is not None), 0.0)


# ── the person's document ──────────────────────────────────────────────────

def _n(no: Any) -> int:
    return int(str(no).rsplit("-", 1)[-1])


def said_by_person(trade: Any, what: Any, size_in: Any, count: Any, way: Any) -> Dict[str, Any]:
    """What a person says of a riser, checked. ValueError says what is wrong in plain words."""
    if trade not in TRADES:
        raise ValueError("Say what goes through the hole")
    n = int(count or 1)
    if not 1 <= n <= MOST_COUNT:
        raise ValueError(f"A riser can have 1 to {MOST_COUNT} pipes. Add a second riser for more")
    size = None if size_in is None else float(size_in)
    if size is not None and (not LEAST_IN <= size <= MOST_IN or abs(size * 4 - round(size * 4)) > 1e-9):
        raise ValueError(f"A pipe can be 1/2 inch to {MOST_IN:g} inches, in steps of a quarter inch")
    words = " ".join(re.sub(r"[^\w .,/&'()-]", " ", str(what or "")).split())[:40]
    if trade == "other" and not words:
        raise ValueError("Say what goes through the hole")
    return {"trade": trade, "what": words or None if trade == "other" else None, "size_in": size, "count": n, "way": "up" if way == "up" else "across"}


def record(doc: Optional[dict], track: str, rid: str) -> Optional[dict]:
    return next((r for r in (doc or {}).get("added") or () if r["id"] == rid and r.get("set") == track), None)


def _put(doc: Optional[dict], rec: dict, do: str, by: str, at: str) -> Dict[str, Any]:
    d = dict(doc or {})
    had = [r for r in d.get("added") or ()]
    is_it = lambda r: r["id"] == rec["id"] and r.get("set") == rec["set"]      # noqa: E731
    d["added"] = [rec if is_it(r) else r for r in had] if any(map(is_it, had)) else had + [rec]
    d["history"] = (list(d.get("history") or ()) + [{"what": f"added:{rec['id']}", "value": f"{do} {rec['no']}", "by": by, "at": at, "set": rec["set"]}])[-200:]
    d["changed_at"] = at
    return d


def _through(said: Dict[str, Any], span: Sequence[str], places: Dict[str, dict], why: Dict[str, str], by: str, by_id: str, at: str) -> Dict[str, Any]:
    return {**said, "from": span[0], "to": span[-1], "floors": list(span), "places": places, "not_carried": why, "by": by, "by_id": by_id, "at": at}


def _same(old: dict, said: Dict[str, Any], span: Sequence[str], places: Dict[str, dict]) -> bool:
    """Whether a riser is already what is said: the thing, its size, how many, its floors and its places."""
    return all(old.get(k) == v for k, v in said.items()) and list(old["floors"]) == list(span) and {f: p["at"] for f, p in old["places"].items()} == {f: p["at"] for f, p in places.items()}


def with_added(doc: Optional[dict], track: str, rid: str, said: Dict[str, Any], span: Sequence[str], places: Dict[str, dict], why: Dict[str, str], by: str, by_id: str, at: str, turn: int = 0) -> Dict[str, Any]:
    """The person's document with one more riser. The same tap sent twice (`rid`) is one riser. Its number was never given to another of this trade in this set.

    The same `rid` with something else in it: the answer to the first save never came, the person moved the hole and saved again. What he said last is kept, under the
    same number, as a change of his. `turn`: which save of that screen this is, so that a first one that arrives last does not put the hole back. When the riser was
    changed from anywhere else since, he has not seen that: nothing is written and he is told."""
    from lib.plan_sleeve_store import TakenError
    old = record(doc, track, rid)
    if old:
        name = f"{old['no']}, {old.get('what') or TRADES[old['trade']].one}"
        if old.get("removed"):
            raise TakenError(f"{name}, was taken out of the drawing since your first save. Look at the list, then add it again if you need it.")
        if _same(old, said, span, places):
            return dict(doc or {})
        if old.get("by_id") != by_id or "turn" not in old and old.get("was") or turn < old.get("turn", 0):
            raise TakenError(f"{name}, is in the drawing already and was changed since your screen showed it. Look at it in the list, then change it if you need to.")
        if said["trade"] != old["trade"]:
            raise TakenError(f"Your first save came through: {name}, is in the drawing already, and it stays what it is. Take it out if it is wrong, then add the other one.")
        return with_change(doc, track, rid, said, span, places, why, by, by_id, at, turn=turn)
    no = TRADES[said["trade"]].mark + str(1 + max((_n(r["no"]) for r in (doc or {}).get("added") or () if r.get("set") == track and r["trade"] == said["trade"]), default=0))
    return _put(doc, {"id": rid, "set": track, "no": no, **_through(said, span, places, why, by, by_id, at), **({"turn": turn} if turn else {})}, "added", by, at)


def _taken(old: Optional[dict], seen: Any, by_id: str) -> None:
    from lib.plan_sleeve_store import TakenError
    if old is None or old.get("removed"):
        raise TakenError("Somebody took this riser out of the drawing. Look again.")
    if seen and old["at"] != seen and old.get("by_id") != by_id:
        raise TakenError(f"{old.get('by') or 'Somebody else'} changed {old['no']} just before you. Look at it, then change it if you need to.")


def with_change(doc: Optional[dict], track: str, rid: str, said: Dict[str, Any], span: Sequence[str], places: Dict[str, dict], why: Dict[str, str], by: str, by_id: str, at: str, seen: Any = None, turn: Optional[int] = None) -> Dict[str, Any]:
    """The riser moved, sized again or sent through other floors: the same number, with what it was before on its record. `turn`: only from `with_added`."""
    old = record(doc, track, rid)
    _taken(old, seen, by_id)
    if said["trade"] != old["trade"]:
        raise ValueError(f"{old['no']} stays what it is. Take it out and add another one instead")
    was = {k: old.get(k) for k in ("what", "size_in", "count", "way", "from", "to", "floors", "places", "by", "at")}
    return _put(doc, {**{k: v for k, v in old.items() if k not in ("printed", "turn")}, **({} if turn is None else {"turn": turn}), **_through(said, span, places, why, by, by_id, at), "was": [*(old.get("was") or ()), was][-KEEP:]}, "changed", by, at)


def with_removed(doc: Optional[dict], track: str, rid: str, by: str, by_id: str, at: str, seen: Any = None) -> Dict[str, Any]:
    """The riser out of the drawing. Its record stays: nobody gets its number."""
    old = record(doc, track, rid)
    if old is None:
        raise ValueError("That riser is not in the drawing")
    if old.get("removed"):
        return dict(doc or {})
    _taken(old, seen, by_id)
    return _put(doc, {**old, "removed": {"by": by, "by_id": by_id, "at": at}}, "took out", by, at)


def span_of(order: Sequence[str], first: Any, last: Any) -> List[str]:
    """The floors from one to the other, whichever is said first."""
    if str(first) not in order or str(last) not in order:
        raise ValueError("Pick the floors from the list")
    i, j = sorted((list(order).index(str(first)), list(order).index(str(last))))
    return list(order)[i:j + 1]


def stamped(doc: Dict[str, Any], track: str, rid: str, names: Optional[dict]) -> Dict[str, Any]:
    """The document to be stored: this riser with what the sheets of its floors print, where that is not the floor's own key (lib.plan_floor_names)."""
    P = (names or {}).get("printed") or {}

    def one(r):
        p = {f: P[f] for f in r["floors"] if P.get(f) and P[f] != [f]}
        return dict(r, printed=p) if p and r["id"] == rid and r.get("set") == track else r
    return dict(doc, added=[one(r) for r in doc.get("added") or ()])


# ── the floors ─────────────────────────────────────────────────────────────

def add(docs: Sequence[dict], held: Dict[str, Any], person: Optional[dict] = None, sheets: Optional[Dict[str, List[str]]] = None) -> List[dict]:
    """Each floor with its "added" holes, those whose place is asked about again ("added_open"), and what it says of "electric". `sheets`: what the job's sheets
    show of electric (lib.plan_electric_sheets.of_pages), None when nobody looked."""
    from lib import plan_sleeve_engineer as E
    order = [str(d["floor"]["key"]) for d in docs]
    rows: Dict[str, List[dict]] = {k: [] for k in order}
    again: Dict[str, List[dict]] = {k: [] for k in order}
    by = dict(zip(order, docs))
    live = [today(r, held.get("floor_names")) for r in (person or {}).get("added") or () if not r.get("removed")]
    for r in sorted(live, key=lambda r: (list(TRADES).index(r["trade"]), _n(r["no"]))) if order else ():
        span, lost = _floors(r, order)
        for f in span:
            place = r["places"].get(f)
            why = why_moved(place, by[f]) if place else r.get("not_carried", {}).get(f) or "nobody has shown its place on this floor"
            if why:
                at = at_dims((place or next(iter(r["places"].values()), {})).get("dims"), by[f])
                again[f].append(dict(_said(r, span), why=why, at_pt=[round(v, 2) for v in at] if at else None))
                continue
            try:
                rows[f].append(_row(r, span, place, by[f]))
            except Exception as e:                           # a hole somebody put in is never lost without a word
                log.exception("an added hole of %s could not be worked out", f)
                again[f].append(dict(_said(r, span), why=f"the app failed on it ({type(e).__name__}), which is a fault of the app: it is not in this drawing", at_pt=None))
        if lost:
            again[span[0] if span else order[0]].append(dict(_said(r, span or [order[0]]), why=f"it was put through {_and([_the(f) for f in lost])} too, and the drawings have no such floor now", at_pt=None))
    known = sheets if sheets is not None else held.get("electric_sheets")      # {.., "not_read": [files and pages], "looked": False when today's sheets could not be asked}
    more = ES.of_pages([x for v in ((held.get("others") or {}).get("floors") or {}).values() for x in v if x.get("trade") == "electrical"])
    seen = {s for k in more for s in (known or {}).get(k) or ()}               # what today's look says of a sheet stands: the kept rows have no words of the sheet
    says = {k: sorted({*((known or {}).get(k) or ()), *(s for s in more[k] if s not in seen)}) for k in more}
    says["not_read"] = list((known or {}).get("not_read") or ())
    status = "sheets" if says["sheets"] else "maybe" if says["maybe"] else "lighting" if says["lighting"] else "not_read" if says["not_read"] else "none" if known is not None and known.get("looked", True) else "not_looked"
    elsewhere = _elsewhere((person or {}).get("added_elsewhere") or {})
    asked, out = _rooms(docs, held.get("electric_rooms") or {}, person), []
    for f, d in zip(order, docs):
        rooms, ask = asked.get(f, ([], []))
        d = dict(d, added=rows[f], added_open=again[f], questions=list(d["questions"]) + ask)
        d["electric"] = _electric(d, status, says, rooms, elsewhere)
        d["not_read"] = _notes(d)
        out.append(E.decided(d) if rows[f] else d)
    return out


def today(r: dict, names: Optional[dict]) -> dict:
    """The record under today's keys of its floors. A floor that is not shown to be one of today's keeps its old key."""
    from lib.plan_floor_names import now_of
    if not names:
        return r
    p = r.get("printed") or {}

    def now(f):
        return now_of(f, p.get(str(f)), names) or str(f)
    return dict(r, **{"from": now(r["from"]), "to": now(r["to"])}, floors=[now(f) for f in r["floors"]], places={now(f): v for f, v in r["places"].items()},
                not_carried={now(f): v for f, v in (r.get("not_carried") or {}).items()})


def _floors(r: dict, order: Sequence[str]) -> Tuple[List[str], List[str]]:
    lost = [f for f in r["floors"] if f not in order]
    if r["from"] in order and r["to"] in order:
        return span_of(order, r["from"], r["to"]), lost
    return [f for f in order if f in r["floors"]], lost


def _the(f: Any) -> str:
    from lib.plan_sleeve_places import the_floor
    return the_floor(str(f))


def _and(v: Sequence[str]) -> str:
    return v[0] if len(v) == 1 else ", ".join(v[:-1]) + " and " + v[-1]


def size_words(size_in: Optional[float], count: int) -> Optional[str]:
    return None if not size_in else Z.said(size_in) if count == 1 else f"{count} x {Z.said(size_in)}"


def _said(r: dict, span: Sequence[str]) -> Dict[str, Any]:
    return {"no": r["no"], "id": r["id"], "trade": r["trade"], "service": r.get("what") or TRADES[r["trade"]].one, "what": r.get("what"), "size_in": r.get("size_in"), "count": r["count"], "way": r.get("way") or "across", "floors": list(span),
            "floors_text": _the(span[0]) if len(span) == 1 else f"{_the(span[0])} to {_the(span[-1])}", "by": r.get("by"), "at": r["at"], "tag": None}


def tolerance(doc: dict, err_in: float) -> float:
    """How far off a place that a person gave may stand (inches). `err_in`: what carrying it from another floor adds."""
    from lib import plan_sleeve_places as P
    laid = 3 * ((doc["grids"].get("from") or {}).get("rms_in") or 0.0)
    return P._up_eighth(math.sqrt(_rms(doc) ** 2 + laid ** 2 + (3 * P.DRAWN_PT / doc["frame"]["ppi"]) ** 2 + err_in ** 2))


def _row(r: dict, span: Sequence[str], place: dict, doc: dict) -> Dict[str, Any]:
    """One riser on one floor, in the shape of a duct's hole (lib.plan_sleeve_ducts), with a place for each of its pipes ("each_pt")."""
    from lib import plan_sleeve_places as P
    T, ppi, rule = TRADES[r["trade"]], doc["frame"]["ppi"], doc["hole_rule"]
    x, y = place["at"]
    size, across = r.get("size_in"), (r.get("way") or "across") == "across"
    h = Z.hole_for({"status": "printed", "inches": size}, rule) if size else {"d_in": None, "why": None}
    n = r["count"] if size else 1                            # without a size the row has no length: one mark, to no scale
    d = h["d_in"] or size or Z.FORMED[0]
    step, rad = (d + GAP_IN) * ppi, d / 2 * ppi
    each = [(x + (i - (n - 1) / 2) * step * across, y + (i - (n - 1) / 2) * step * (not across)) for i in range(n)]
    if n == 1:
        outline = [(x + rad * math.cos(i * math.tau / 24), y + rad * math.sin(i * math.tau / 24)) for i in range(24)]
    else:
        (x0, y0), (x1, y1) = each[0], each[-1]
        outline = [(x0 - rad, y0 - rad), (x1 + rad, y0 - rad), (x1 + rad, y1 + rad), (x0 - rad, y1 + rad)]
    tol = tolerance(doc, place.get("err_in") or 0.0)
    dims, why = dims_of((x, y), doc)
    inside = any(P._dist(np.array(o["polygon_pt"], float), (x, y))[1] for o in doc["openings"])
    confirm = [f"put in the app by {r.get('by') or 'a person'} and on no drawing that was read: {T.who} confirms the place, the size and how many"]
    if not size:
        confirm.append("nobody has said its size" + (f"; it has {r['count']} pipes, and one mark stands for all of them" if r["count"] > 1 else "") + ". The mark is to no scale")
    elif h["why"]:
        confirm.append(h["why"])
    if n > 1:
        confirm.append(f"its {n} holes are drawn in a row {'across' if across else 'up'} the plan with {Z.said(GAP_IN)} between them. That distance is the app's own")
    if inside:
        confirm.append("it stands in an opening the framing plan already draws in the slab: no sleeve of its own may be needed")
    if place.get("how") != _BY_HAND:
        confirm.append(f"its place on this floor was carried over from the floor where it was put: {place['how']}")
    text = f"{Z.said(h['d_in'])} round" if h["d_in"] else None
    return dict(_said(r, span), kind=r["trade"], at_pt=[round(x, 2), round(y, 2)], each_pt=[[round(a, 2), round(b, 2)] for a, b in each], shape="round" if n == 1 else "row", turn_deg=0.0,
                size={"status": "person" if size else "to_confirm", "text": size_words(size, r["count"]), "basis": "a person" if size else None, "kind": "pipe", "in": size, "count": r["count"], "why": None if size else "nobody has said its size"},
                hole={"text": f"{n} holes, {text}" if text and n > 1 else text, "d_in": h["d_in"], "w_in": None, "h_in": None, "add_in": rule.get("add_in"), "why": h["why"]},
                outline_pt=[[round(a, 2), round(b, 2)] for a, b in outline], place_basis=f"placed by a person in the app, to confirm by {T.who}", basis="person", doubt=[], confirm=confirm, trouble=[], dims=dims, dims_why=why,
                tolerance_in=tol, in_opening=inside)


# ── the rooms the architect names for electric ─────────────────────────────

def read_rooms(docs: Sequence[dict], open_page, shafts: Optional[Dict[str, dict]] = None) -> Dict[str, List[Dict[str, Any]]]:
    """{the architect's page: its rooms for electric} of the floors that have a plan; a page that does not open is left out. `shafts`: filled with what the same
    page says of elevators, stairs and shafts (lib.plan_sleeve_shafts.of_page), so that it is opened once."""
    from lib import plan_sleeve_shafts as SF
    out: Dict[str, List[Dict[str, Any]]] = {}
    for d in docs:
        fr = d["frame"]
        pid = str(fr.get("a_page_id") or "")
        if not pid or not fr.get("ppi") or pid in out:
            continue
        try:
            pg = open_page({"page_id": pid, "file_id": fr.get("file_id"), "file_name": fr.get("file_name"), "page_number": fr.get("page_number"), "sheet_number": fr.get("a_sheet")})
            try:
                out[pid] = ES.rooms_of(getattr(pg, "directed_word_boxes", None) or [])
                if shafts is not None:
                    shafts[pid] = SF.of_page(pg)
            finally:
                pg.close()
        except Exception:
            out.setdefault(pid, [])
    return {k: v for k, v in out.items() if v}


def _rooms(docs: Sequence[dict], held: Dict[str, List[dict]], person: Optional[dict]) -> Dict[str, Tuple[List[dict], List[dict]]]:
    """{floor: ([its rooms with what was said of them], [questions])}. A room that stands over one of the same name is asked about once, its floors named."""
    said = {a["id"]: a["value"] for a in (person or {}).get("answers") or ()}
    found = []
    for d in docs:
        f = str(d["floor"]["key"])
        for r in held.get(str(d["frame"].get("a_page_id"))) or () if d["frame"].get("ppi") else ():
            i = f"{ROOM}:{f}:" + hashlib.sha1(f"{r['text']}|{round(r['at_pt'][0] / 6)}|{round(r['at_pt'][1] / 6)}".encode()).hexdigest()[:10]
            found.append({"floor": f, "id": i, "text": r["text"], "at_pt": r["at_pt"], "dims": dims_of(r["at_pt"], d)[0], "answer": said.get(i), "page": d["frame"]["a_page_id"]})
    groups: List[List[dict]] = []
    for r in found:
        g = next((g for g in groups if all(x["floor"] != r["floor"] for x in g) and _over(g[-1], r)), None)
        if g:
            g.append(r)
        else:
            groups.append([r])
    out: Dict[str, Tuple[List[dict], List[dict]]] = {}
    for g in groups:
        def text(rs):
            return f"The architect's plan names a place \"{rs[0]['text']}\" on {_and([_the(x['floor']) for x in rs])}. Do the electric risers go through it?"
        same = [{"id": r["id"], "floor": r["floor"], "text": text([r])} for r in g]
        for r in g:
            rooms, ask = out.setdefault(r["floor"], ([], []))
            rooms.append({"text": r["text"], "at_pt": r["at_pt"], "answer": r["answer"]})
            if r["answer"] not in ("yes", "no"):
                ask.append({"id": r["id"], "text": text(g), "why": "no drawing that was read shows the electric risers. No hole is drawn from this answer: after a yes a person puts the riser in its place", "sleeve_nos": [], "choices": None,
                            "at_pt": r["at_pt"], "answer": None, "looks": [LK.look(None, [r["at_pt"]], LK.ROOM)], **({"same": same} if len(g) > 1 else {})})
    return out


def _over(a: dict, b: dict) -> bool:
    if a["text"] != b["text"]:
        return False
    if a["page"] == b["page"]:
        return math.dist(a["at_pt"], b["at_pt"]) < 1.0
    p, q = a["dims"], b["dims"]
    return bool(p and q) and all(p[k]["grid"] == q[k]["grid"] and p[k]["side"] == q[k]["side"] and abs(p[k]["distance_in"] - q[k]["distance_in"]) <= OVER_IN for k in "xy")


# ── what a floor says ──────────────────────────────────────────────────────

def _listed(v: Sequence[str]) -> str:
    return f"{', '.join(v[:12])}{f' and {len(v) - 12} more' if len(v) > 12 else ''}"


def _unread(v: Sequence[str], which: str) -> str:
    return f"Some sheets were not read ({', '.join(v[:3])}{f' and {len(v) - 3} more files' if len(v) > 4 else f' and {v[3]}' if len(v) == 4 else ''}), so it is not known whether {which} shows the electric risers."


#: how a set is called in the middle of a sentence
SETS = {"filed": "filed", "post_co": "post-CO"}


def _elsewhere(n: Dict[str, int]) -> str:
    """The risers people put on the job's other sets of drawings: they are of those sets, and nobody shall look for them here in vain."""
    return " ".join(f"{k} {'riser was' if k == 1 else 'risers were'} added on the {SETS.get(t, t.replace('_', ' '))} set and {'is' if k == 1 else 'are'} not shown here." for t, k in sorted(n.items()) if k)


def seen_words(status: str, says: Dict[str, Sequence[str]]) -> str:
    """What is true of the set, in one sentence or two."""
    maybe = ES.maybe_words(says["maybe"]) if says.get("maybe") else ""
    if status == "sheets":
        return f"This set has electrical drawings ({_listed(says['sheets'])}) and the app has not read them yet." + (f" {maybe} too." if maybe else "")
    if status in ("lighting", "maybe"):
        n = len(says["lighting"])
        has = f"This set has {'a lighting plan' if n == 1 else 'lighting plans'} ({_listed(says['lighting'])})" if n else ""
        more = [*([f"{maybe}: {ES.NOT_YET}."] if maybe else ()), *([_unread(says["not_read"], "another sheet")] if says.get("not_read") else ())]
        return " ".join([*([f"{has}."] if has else ()), *more]) if more else f"{has} but no drawing that shows the electric risers."
    if status == "not_read":
        return _unread(says["not_read"], "one of them")
    return "No electrical drawing is in this set." if status == "none" else "No drawing that shows the electric risers was read."


NOT_IN = "ELECTRIC RISERS: NOT IN THIS DRAWING"


def _electric(doc: dict, status: str, says: Dict[str, Sequence[str]], rooms: Sequence[dict], elsewhere: str = "") -> Dict[str, Any]:
    """{"status", "sheets", "lighting", "maybe", "not_read", "placed", "elsewhere", "head", "text", "rooms"}: what every sheet says of the electric risers, in capitals and in sentences."""
    n = sum(1 for r in doc["added"] if r["trade"] == "electric")
    if n:
        head = f"ELECTRIC RISERS: {n} PLACED BY A PERSON, NOT TAKEN FROM A DRAWING"
        text = f"{seen_words(status, says)} The electrical engineer must confirm {'it' if n == 1 else 'them'}, and any other electric riser must be added."
    else:
        head, text = NOT_IN, f"{seen_words(status, says)} The electrician must give the place and size of each."
    lost = [r["no"] for r in doc["added_open"] if r["trade"] == "electric"]
    if lost:
        text += f" {_and(lost)}: the place on this floor must be shown again. No hole is drawn for {'it' if len(lost) == 1 else 'them'} here."
    yes = [r["text"] for r in rooms if r["answer"] == "yes"]
    if yes and not n:
        text += f" A person says that they go through \"{_and(yes)}\" here. Their holes still must be placed."
    if elsewhere:
        text += f" {elsewhere}"
    return {"status": status, "sheets": list(says["sheets"]), "lighting": list(says["lighting"]), "maybe": list(says["maybe"]), "not_read": list(says["not_read"]), "elsewhere": elsewhere, "placed": n, "head": head, "text": text, "rooms": list(rooms)}


#: what the notes say of the trades that are not in the drawing: the old line, and the ones that stand in its place
OLD_NOTE = "Electrical and fire alarm are not in this drawing: their holes must be added."
OTHERS_NOTE = "Fire alarm and low voltage cables are not in this drawing: their holes must be added."
PIPES_NOTE = "Refrigerant and condensate pipes are not read from the mechanical plans: where one goes through this slab its hole must be added."


def _notes(doc: dict) -> List[str]:
    e, kinds = doc["electric"], {r["trade"] for r in doc["added"]}
    more = [f"{e['head']}. {e['text']}", OTHERS_NOTE if not kinds & {"fire_alarm", "low_voltage"} else "Fire alarm and low voltage cables are here only where a person placed them: any other hole of theirs must be added.",
            PIPES_NOTE if "refrigerant" not in kinds else "Refrigerant and condensate pipes are here only where a person placed them: any other hole of theirs must be added."]
    out: List[str] = []
    for t in doc["not_read"]:
        if t == OLD_NOTE:
            out += more
        elif t.startswith("PLUMBING ONLY."):
            out += [t.replace("standpipe risers, electrical and fire alarm are not", "standpipe risers are not").replace("Ducts, sprinkler and", "Ducts and sprinkler and"), *more]
        else:
            out.append(t)
    return out


__all__ = ["TRADES", "Trade", "read_rooms", "dims_of", "mark_of", "why_moved", "at_dims", "carried", "placed", "shown", "page_of", "rulers", "said_by_person", "record", "with_added", "with_change", "with_removed", "span_of", "stamped", "today", "add", "size_words", "seen_words",
           "NOT_IN", "GAP_IN", "ROOM", "OTHERS_NOTE", "PIPES_NOTE"]
