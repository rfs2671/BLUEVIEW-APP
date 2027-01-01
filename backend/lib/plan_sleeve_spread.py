"""A SUGGESTED SPREAD: the pipes of a riser, which the plan draws side by side as symbols nearer to one another than their holes fit, laid out along their
own row with room between the holes. A person asks for it; it is never made by itself.

The plan's own places stay the record. What this gives is a copy of a floor's document with the moved places in it, every moved sleeve carrying where the
plan draws it ("plan_at_pt") and how far it was moved ("moved"), and the document as it was ("as_drawn"). Every sheet, list and file made of the copy says
SUGGESTED, NOT ON THE PLANS. The engineer's line about these risers stays, with every riser named, and says what was done about each.

    rows(doc)               the risers whose pipes stand too near: [{"riser", "of"}], from the engineer's list
    spread(doc, gap_in)     the copy; the same document when nothing of it is to be spread
    as_drawn(doc)           the document with the plan's own places
    done(doc) / words(doc)  whether anything was moved / what the notes of the sheet say of it

A row is laid along its own direction, in its own order, about its own middle. A row with a hole within 3 ft of a concrete column is laid out AWAY from it:
the hole nearest the column stays, the others go away from that one, and no hole within 3 ft of a concrete column comes nearer to it than the plan draws it.
A row is left as drawn, with the reason, when a hole has no size, when its pipes do not stand in one row, or when a hole would come to a column, a wall, a
beam, a stair, the edge of an opening or another hole; or, on the architect's plan, into a door opening, out of its wall or past one (lib.plan_sleeve_walls).

Pure: a document in, a document out."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_sleeve_engineer as E
from lib import plan_sleeve_walls as W

#: clear inches between the edges of two holes
GAP_IN = 2.0
MARK = "SUGGESTED, NOT ON THE PLANS"
#: pipes whose middles stand no further than this off one line are one row (inches), or this share of the row's length when that is more
OFF_ROW_IN, OFF_ROW = 1.0, 0.08
#: two pipes nearer than this along the row do not say which is first (inches)
SAME_IN = 0.25
#: a row laid out may reach a pipe of the same riser that stood clear of it before; so often is it laid again with that one in it
AGAIN = 6
#: a clear distance to a column that shrinks by no more than this is the rounding of a place, not a step nearer (inches)
ROUNDING_IN = 0.01
#: the questions about the whole set whose answer can give a hole its size
SIZE_QUESTIONS = ("hole_rule", "riser_corner", "row_order", "row_pattern")


def rows(doc: dict) -> List[Dict[str, Any]]:
    out = []
    for t in doc.get("trouble") or ():
        if t.get("rows"):
            out += [{"riser": r["riser"], "of": list(r["of"]), "line": t["no"]} for r in t["rows"]]
        elif t.get("riser"):
            out.append({"riser": t["riser"], "of": list(t["of"]), "line": t["no"]})
    return out


def as_drawn(doc: dict) -> dict:
    return doc.get("as_drawn") or doc


def done(doc: dict) -> bool:
    """Whether a hole of this floor stands where the plans do not draw it."""
    return bool((doc.get("spread") or {}).get("moved"))


# ── one row ────────────────────────────────────────────────────────────────

class _No(Exception):
    """Why a row is left as it is drawn, in words; `blind`: the sleeves whose hole has no size, when that is why."""

    def __init__(self, why: str, blind: Sequence[Any] = ()):
        super().__init__(why)
        self.blind = list(blind)


def _line(P: np.ndarray, ppi: float) -> Tuple[np.ndarray, np.ndarray]:
    """(the middle, the direction) of the line a row of pipes stands on."""
    mid = P.mean(0)
    _u, _s, v = np.linalg.svd(P - mid)
    u = v[0]
    if u[0] < -1e-9 or abs(u[0]) <= 1e-9 and u[1] < 0:
        u = -u
    along, off = (P - mid) @ u, np.abs((P - mid) @ np.array([-u[1], u[0]]))
    if np.ptp(along) < SAME_IN * ppi:
        raise _No("the plan draws them at one place, so they stand in no row")
    if off.max() > max(OFF_ROW_IN * ppi, OFF_ROW * np.ptp(along)):
        raise _No("they do not stand in one row on the plan")
    return mid, u


def _laid(hs: Sequence[Any], gap_in: float, ppi: float, stays: Any = None) -> Tuple[List[Any], np.ndarray, np.ndarray]:
    """(the holes in their order, their new places, the direction). `stays`: the number of the hole that keeps its place, the others going away from it only;
    without it the row is laid about its middle."""
    P = np.array([h.at for h in hs], float)
    mid, u = _line(P, ppi)
    t = (P - mid) @ u
    order = np.argsort(t, kind="stable")
    if (np.diff(t[order]) < SAME_IN * ppi).any():
        raise _No("two of them stand beside one another across the row, so their order is not drawn")
    hs = [hs[i] for i in order]
    P, t, r = P[order], t[order], np.array([h.r * ppi for h in hs])
    step = r[:-1] + r[1:] + gap_in * ppi
    if stays is not None:
        at = np.concatenate([[0.0], np.cumsum(np.maximum(step, np.diff(t)))])
        k = next(i for i, h in enumerate(hs) if h.no == stays)
        return hs, P + ((at - at[k] + t[k]) - t)[:, None] * u, u
    at = np.concatenate([[0.0], np.cumsum(step)])
    was, now = ((t - r).min() + (t + r).max()) / 2, ((at - r).min() + (at + r).max()) / 2
    return hs, P + ((at - now + was) - t)[:, None] * u, u


def _concrete(members) -> List[np.ndarray]:
    """The outlines of the concrete columns, on this slab and under it."""
    return [poly for m, word, poly in members if word == "column" and m.get("material") == "concrete"]


def _nearest(hs: Sequence[Any], members, ppi: float) -> Any:
    """The number of the hole that stands nearest to a concrete column, when it is within 3 ft of it; None for a row that is clear of them all."""
    from lib.plan_sleeve_places import NEAR_COLUMN_IN
    got = [(E._to_poly(h, c, ppi)[0], E.order(h.no), h.no) for c in _concrete(members) for h in hs if not _far(np.array(h.at), c, (h.r + NEAR_COLUMN_IN + 1.0) * ppi)]
    best = min(got, key=lambda x: x[:2], default=None)
    return best[2] if best and best[0] <= NEAR_COLUMN_IN else None


def _far(at, poly: np.ndarray, reach: float) -> bool:
    """Whether an outline is surely further than this from a place (points): most of a floor is, and is not measured."""
    return bool((poly.min(0) - at > reach).any() or (at - poly.max(0) > reach).any())


def _in_the_way(old, new, members, doc, others, gap_in, ppi) -> Optional[str]:
    """What a hole would come to at its new place; None when it stands free there."""
    from lib.plan_sleeve_places import NEAR_COLUMN_IN, _BLOCKING, _dist
    for m, word, poly in members:
        edge = max(new.tol, m.get("tolerance_in") or 0.0)
        if _far(np.array(new.at), poly, (new.r + max(edge, NEAR_COLUMN_IN) + 1.0) * ppi):
            continue
        gap, inside, _d = E._to_poly(new, poly, ppi)
        name = (f"{word} {m['tag']}" if m.get("tag") else f"a {word}") + (" under this slab" if m.get("under") else "")
        if gap <= edge:
            return f"sleeve {new.no} would stand in {name} or at its edge"
        if word == "column" and m.get("material") == "concrete" and gap <= NEAR_COLUMN_IN:
            was, col, ft = E._to_poly(old, poly, ppi)[0], name.replace("a column", "a concrete column"), f"within {NEAR_COLUMN_IN / 12:.0f} ft of"
            if gap < was - ROUNDING_IN:
                return f"sleeve {new.no} would come {ft} {col}" if was > NEAR_COLUMN_IN else f"sleeve {new.no} would come nearer to {col}, and it is {ft} it already"
    for o in doc.get("openings") or ():
        poly = np.array(o["polygon_pt"], float)
        (d, inside), (_d0, was) = _dist(poly, new.at), _dist(poly, old.at)
        if inside != was or d / ppi - new.r <= new.tol:
            return f"sleeve {new.no} would stand across the edge of an opening"
    for _sheet, areas in doc.get("crossed") or ():
        for x0, y0, x1, y1 in areas:
            q = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], float)
            (d, inside), (_d0, was) = _dist(q, new.at), _dist(q, old.at)
            if inside != was or d / ppi - new.r <= 0:
                return f"sleeve {new.no} would stand across the edge of an area the framing plan crosses out"
    for h in others:
        if math.dist(new.at, h.at) > (new.r + gap_in + 1.0) * ppi + E._reach(h, ppi):
            continue
        gap = E._apart(new, h, ppi)
        if gap < gap_in - 1e-6 and not (gap > E.BETWEEN_IN and gap >= E._apart(old, h, ppi) - 1e-6):
            return f"there is no room beside {E.names([h.no])[0].lower() + E.names([h.no])[1:]}"
    return None


def _side(v: np.ndarray) -> str:
    """Which way on the plan as it is seen, y down."""
    a = abs(math.degrees(math.atan2(v[1], v[0])))
    level, upright = "right" if v[0] > 0 else "left", "down" if v[1] > 0 else "up"
    return level if min(a, 180 - a) <= 10 else upright if abs(a - 90) <= 10 else f"{upright} and {level}"


def _try(row: dict, holes: Dict[Any, Any], laid, members, doc: dict, gap_in: float, ppi: float, arch: Optional[W.Page] = None) -> Dict[Any, Tuple[Any, np.ndarray]]:
    """{number: (the hole at its new place, the step)} of a row; _No with the reason when it stays as drawn."""
    of = list(row["of"])
    for _ in range(AGAIN):
        hs = [holes[n] for n in of]
        blind = [h.no for h in hs if not h.row["hole"].get("d_in")]
        if blind:
            raise _No(f"the hole{'s' if len(blind) > 1 else ''} of {E.names(blind).lower()} {'have' if len(blind) > 1 else 'has'} no size yet", blind)
        stays = _nearest(hs, members, ppi)
        order, at, u = _laid(hs, gap_in, ppi, stays)
        new = [E._Hole(h.no, p, h.r, h.known, h.tol, h.row) for h, p in zip(order, at)]
        rest = [h for n, h in holes.items() if n not in of]
        # a pipe of the same riser that stands on in the row and is reached now is laid with the others
        mid = np.array([h.at for h in hs], float).mean(0)
        more = [h.no for h in rest if h.no not in laid and h.poly is None and h.row.get("tag") == row["riser"] and E.order(h.no)[0] == 0 and any(E._apart(n, h, ppi) < gap_in - 1e-6 for n in new)
                and abs(float((np.array(h.at) - mid) @ np.array([-u[1], u[0]]))) <= OFF_ROW_IN * ppi]
        if more:
            of += more
            continue
        for h, n in zip(order, new):
            why = _in_the_way(h, n, members, doc, rest, gap_in, ppi) or W.in_the_way(h, n, arch, ppi)
            if why:
                raise _No(why)
        row["of"] = sorted(of, key=E.order)
        row["stays"] = stays
        return {h.no: (n, np.array(n.at) - np.array(h.at)) for h, n in zip(order, new)}
    raise _No("it runs on into more pipes than one row")


# ── the floor ──────────────────────────────────────────────────────────────

def spread(doc: dict, gap_in: float = GAP_IN, arch: Optional[Dict[str, W.Page]] = None) -> dict:
    """`arch`: the architect's walls and doors by page (lib.plan_sleeve_walls.of_pages)."""
    from lib import plan_sleeve_places as P
    todo, ppi = rows(doc), (doc.get("frame") or {}).get("ppi")
    if not todo or not ppi:
        return doc
    from lib.plan_sheet_split import real
    page = (arch or {}).get(real(doc["frame"].get("a_page_id")))       # (of a sheet read plan by plan, the page itself)
    holes = {h.no: h for h in E.holes(doc)}
    members = [(m, P._BLOCKING[m["kind"]], np.array(m["polygon_pt"], float)) for m in doc.get("frame_members") or () if P._BLOCKING.get(m["kind"])]
    step: Dict[Any, np.ndarray] = {}
    left = list(todo)
    for _ in range(3):                                       # a row that made room lets the one beside it be laid too
        still = []
        for row in left:
            row.pop("why", None)
            if any(n in step for n in row["of"]):            # laid with another bunch of the same riser already
                row["why"] = "its pipes were laid with the rest of the riser"
                continue
            try:
                got = _try(row, holes, step, members, doc, gap_in, ppi, page)
            except _No as e:
                row["why"], row["blind"] = str(e), e.blind
                still.append(row)
                continue
            for n, (h, d) in got.items():
                holes[n], step[n] = h, d
        if len(still) == len(left):
            break
        left = still
    ok = [r for r in todo if not r.get("why") or any(n in step for n in r["of"])]
    no = [r for r in todo if not any(n in step for n in r["of"])]
    sleeves = []
    for s in doc["sleeves"]:
        d = step.get(s["no"])
        if d is None or math.hypot(*d) < 1e-6:
            sleeves.append(s)
            continue
        at = [round(float(v), 2) for v in holes[s["no"]].at]
        dims, why = P.dims_at(at, doc["grids"], ppi)
        far = math.hypot(*d) / ppi
        sleeves.append(dict(s, at_pt=at, dims=dims, dims_why=why, plan_at_pt=s["at_pt"], plan_dims=s.get("dims"), moved={"in": round(far, 2), "side": _side(d), "text": f"{_inches(far)} {_side(d)}"}))
    moved = [s["no"] for s in sleeves if s.get("moved")]
    out = dict(doc, sleeves=sleeves, as_drawn=doc, spread={"gap_in": gap_in, "moved": moved, "walls_held": page is not None, "done": [{"riser": r["riser"], "of": r["of"], "stays": r.get("stays")} for r in ok],
                                                         "left": [{"riser": r["riser"], "of": r["of"], "why": r["why"], "blind": r.get("blind") or []} for r in no]})
    line = {r["line"] for r in todo}
    out["trouble"] = [dict(t, text=f"{t['text']} {_said(out['spread'], [r for r in ok if r['line'] == t['no']], [r for r in no if r['line'] == t['no']])}") if t["no"] in line else t for t in doc["trouble"]]
    return out


def _inches(v: float) -> str:
    """A step to the nearest quarter inch; a shorter one is said as that."""
    from lib.plan_sleeve_sizes import said
    q = round(v * 4) / 4
    return said(q) if q else 'under 1/4"'


def _names(rs: Sequence[dict]) -> str:
    by: Dict[str, List[Any]] = {}
    for r in rs:
        by.setdefault(r["riser"], []).extend(r["of"])
    return "; ".join(f"{k}: {E._no_word(E.names(v))}" for k, v in by.items())


def _said(sp: dict, ok: Sequence[dict], no: Sequence[dict]) -> str:
    """What was done about the risers of one line of the engineer's list."""
    from lib.plan_sleeve_sizes import said
    out = [f"{MARK}: this sheet shows {_names(ok)} spread along their row with {said(sp['gap_in'])} clear between the holes; the engineer still decides."] if ok else []
    by: Dict[str, List[dict]] = {}
    for r in no:
        by.setdefault(r["why"], []).append(r)
    out += [f"Left as the plan draws {'them' if sum(len(r['of']) for r in rs) > 1 else 'it'}, {_names(rs)}: {why}." for why, rs in by.items()]
    return " ".join(out)


def words(doc: dict) -> List[str]:
    """The notes of a sheet with moved holes."""
    from lib.plan_sleeve_sizes import said
    sp = doc.get("spread") or {}
    if not done(doc):
        return []
    n = len({r["riser"] for r in sp["done"]})
    by = [r for r in sp["done"] if r.get("stays") is not None]
    middle = "about the middle of the row the plan draws" if not by else "away from the column where a row has one within 3 ft" + (", and about the middle of the row the plan draws elsewhere" if len(by) < len(sp["done"]) else "")
    out = [f"{MARK}: the pipes of {n} riser{'s' if n > 1 else ''} are spread along their row, {said(sp['gap_in'])} clear between the edges of the holes, {middle}. {len(sp['moved'])} sleeve{'s stand' if len(sp['moved']) > 1 else ' stands'} where no plan draws them. "
           "A grey broken ring is where the plan draws the pipe; the schedule says how far each was moved. The places on the plans stay the record until the engineer agrees to others."]
    out.append("The suggested places were held against the columns, walls, beams and stairs of the framing plan, its openings and the other holes of this sheet. " + W.words(bool(sp.get("walls_held"))))
    if by:
        out.append(f"A row with a hole within 3 ft of a concrete column is laid out away from it ({_names(by)}): the hole nearest the column stays where the plan draws it, and no hole within 3 ft of a concrete column stands nearer to it than on the plan.")
    return out


# ── a person's choice ──────────────────────────────────────────────────────

def with_choice(person: Optional[dict], track: str, run: Any, on: bool, by: str, at: str) -> Dict[str, Any]:
    """The answers document with the suggested spread shown or not, for one set of drawings as it was read in one reading: the drawings read again show their
    own places first."""
    d = dict(person or {})
    d["spread"] = [x for x in d.get("spread") or () if x.get("set") != track] + ([{"set": track, "run": run, "gap_in": GAP_IN, "by": by, "at": at}] if on else [])
    d["history"] = (list(d.get("history") or ()) + [{"what": "spread", "value": bool(on), "by": by, "at": at, "set": track}])[-200:]
    d["changed_at"] = at
    return d


def chosen(person: Optional[dict], track: str, run: Any) -> Optional[dict]:
    """The choice that holds for this reading of this set; None: the plan's own places."""
    return next((x for x in (person or {}).get("spread") or () if x.get("set") == track and x.get("run") == run), None)


def _helps(docs: Sequence[dict], skip) -> List[Dict[str, str]]:
    """The questions still open whose answer can give every hole of some row the size it lacks, the one that can do it for the most rows first, each with the
    first floor that asks it. Each question names the sleeves it is about; what the answer will be, and so whether the row then fits, is not known before."""
    n: Dict[str, int] = {}
    where: Dict[str, str] = {}
    for d in docs:
        of = {q["id"]: set(q.get("sleeve_nos") or ()) for q in d.get("questions") or () if q["id"] in SIZE_QUESTIONS and q["id"] not in skip}
        for r in (d.get("spread") or {}).get("left") or () if of else ():
            no = set(r["blind"])
            if no and no <= set().union(*of.values()):
                for i, about in of.items():
                    if no & about:
                        n[i] = n.get(i, 0) + 1
                        where.setdefault(i, str((d.get("floor") or {}).get("label") or ""))
    return [{"id": i, "floor": where[i]} for i in sorted(n, key=lambda i: (-n[i], i))]


def payload(docs: Sequence[dict], choice: Optional[dict], skip=(), arch: Optional[Dict[str, W.Page]] = None) -> Dict[str, Any]:
    """What the screen needs for its button: how many risers of the set stand too near, how many of them the spread moves (or would), and how many it leaves;
    when it can move none, the open questions that can change that. `skip`: the questions somebody looked at and could not tell."""
    risers = lambda ds, of: sum(len({r["riser"] for r in of(d)}) for d in ds)                               # noqa: E731
    plain = [as_drawn(d) for d in docs]
    docs = docs if choice else [spread(d, arch=arch) for d in docs]
    moved = sum(len((d.get("spread") or {}).get("moved") or ()) for d in docs)
    return {"on": bool(choice), "gap_in": (choice or {}).get("gap_in") or GAP_IN, "risers": risers(plain, rows), "floors": sum(bool(rows(d)) for d in plain), "by": (choice or {}).get("by"),
            "sleeves": moved, "left": risers(docs, lambda d: (d.get("spread") or {}).get("left") or ()), "helps": [] if moved else _helps(docs, skip)}


__all__ = ["GAP_IN", "MARK", "rows", "spread", "as_drawn", "done", "words", "with_choice", "chosen", "payload"]
