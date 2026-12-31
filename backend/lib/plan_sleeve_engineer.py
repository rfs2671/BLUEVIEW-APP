"""ONE LIST FOR THE ENGINEER: every hole of a floor held against the frame and against every other hole, whatever trade it is for.

The pipes' sleeves (1, 2 ..), the outlets of fixtures (F-1 ..), the holes of ducts and risers (D-1 ..) and those a person placed (E-1 ..: lib.plan_sleeve_added)
are laid out on one deck, so they are checked together and what must be decided stands in one list with one run of numbers. A row's "trouble" is the lines of that list it stands in; a line of
kind "size" asks for a size and names its sleeves, and is no trouble of the place: it stands on no row, whose own words say that its size is to confirm.

    decided(doc) -> the document with "trouble" (the list) and each row's own line numbers, made anew each time

Pure: a document in, a document out."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

from lib import plan_clash_holes as H

#: two holes with less than this between them are one opening, or one of them moves (inches)
BETWEEN_IN = 1.0
_RANK = {"column": 0, "beam": 1, "shaft": 1.4, "edge": 1.6, "wall": 2, "post": 3, "hold-down": 3, "stair": 4, "sleeve": 5, "near_column": 6, "diagram": 7, "label": 8, "size": 9}


def order(no: Any) -> Tuple[int, str, int]:
    """1, 2, 10, then D-1, D-2, D-10, then E-1, then F-1: the order of the numbers of a floor."""
    m = re.fullmatch(r"([A-Z]+)-(\d+)", str(no))
    return (1, m.group(1), int(m.group(2))) if m else (0, "", int(no))


def runs(nos: Sequence[Any], mark: str = "") -> List[str]:
    """[1, 2, 3, 7] -> ["1 to 3", "7"]; with a mark "F-": ["F-1 to F-3", "F-7"]."""
    out: List[List[int]] = []
    for n in sorted({order(x)[2] for x in nos}):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return [t for a, b in out for t in ([f"{mark}{a}"] if a == b else [f"{mark}{a}", f"{mark}{b}"] if b == a + 1 else [f"{mark}{a} to {mark}{b}"])]


def _and(parts: Sequence[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def names(nos: Sequence[Any]) -> str:
    """Sleeves 1 to 3 and 7, outlet F-2 and hole D-1."""
    out = []
    for mark, one in (("", "sleeve"), ("F-", "outlet"), ("D-", "hole"), *((t.mark, t.one) for t in _added().values())):
        mine = [n for n in nos if (str(n).startswith(mark) if mark else order(n)[0] == 0)]
        if mine:
            out.append(one + ("s " if len(set(mine)) > 1 else " ") + _and(runs(mine, mark)))
    said = ", ".join(out[:-1]) + (" and " if len(out) > 1 else "") + out[-1]
    return said[0].upper() + said[1:]


def _added() -> Dict[str, Any]:
    from lib.plan_sleeve_added import TRADES
    return TRADES


class _Hole:
    """One hole on the plan: a circle, or a duct's outline."""
    __slots__ = ("no", "at", "r", "known", "tol", "poly", "duct", "riser", "row")

    def __init__(self, no, at, r, known, tol, row, poly=None, duct=False, riser=False):
        self.no, self.at, self.r, self.known, self.tol, self.row, self.poly, self.duct, self.riser = no, tuple(at), r, known, tol, row, poly, duct, riser


def holes(doc: dict) -> List[_Hole]:
    from lib.plan_sleeve_places import LEAST_HOLE_IN, _radius
    out = []
    for s in doc.get("sleeves") or ():
        r = _radius(s)
        out.append(_Hole(s["no"], s["at_pt"], r or LEAST_HOLE_IN / 2, r is not None, s["tolerance_in"], s))
    for o in doc.get("outlets") or ():
        d = o["size"].get("d_in") or o["size"].get("pipe_in")
        out.append(_Hole(o["no"], o["at_pt"], (d or LEAST_HOLE_IN) / 2, bool(d), o["tolerance_in"], o))
    for r in doc.get("ducts") or ():
        out.append(_Hole(r["no"], r["at_pt"], 0.0, bool(r["size"].get("text")), r["tolerance_in"], r, np.array(r["outline_pt"], float), r["kind"] == "duct", r["kind"] != "duct"))
    for r in doc.get("added") or ():                        # what a person placed is held as every other hole is; a row of pipes by its outline
        d = r["hole"].get("d_in") or r["size"].get("in")
        out.append(_Hole(r["no"], r["at_pt"], (d or LEAST_HOLE_IN) / 2, bool(d), r["tolerance_in"], r, np.array(r["outline_pt"], float) if len(r["each_pt"]) > 1 else None))
    return out


# ── distances ───────────────────────────────────────────────────────────────

def _cross_edges(a, b) -> bool:
    A, B = np.roll(a, -1, 0) - a, np.roll(b, -1, 0) - b
    w = b[None] - a[:, None]
    den = A[:, None, 0] * B[None, :, 1] - A[:, None, 1] * B[None, :, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (w[..., 0] * B[None, :, 1] - w[..., 1] * B[None, :, 0]) / den
        u = (w[..., 0] * A[:, None, 1] - w[..., 1] * A[:, None, 0]) / den
    return bool(((t > 0) & (t < 1) & (u > 0) & (u < 1)).any())


def between(a: np.ndarray, b: np.ndarray) -> float:
    """The clear distance between two outlines (points); how deep one stands in the other, below zero, when they touch."""
    ia, ib = H._inside(a, b), H._inside(b, a)
    da, db = H._edge_dist(a, b), H._edge_dist(b, a)
    if ia.any() or ib.any():
        return -max(float(da[ia].max()) if ia.any() else 0.0, float(db[ib].max()) if ib.any() else 0.0, 1e-6)
    return -1e-6 if _cross_edges(a, b) else min(float(da.min()), float(db.min()))


def _to_poly(h: _Hole, poly: np.ndarray, ppi: float) -> Tuple[float, bool, float]:
    """(clear inches between a hole and an outline, whether the hole's middle is in it, how far the middle is from its edge)"""
    from lib.plan_sleeve_places import _dist
    d, inside = _dist(poly, h.at)
    if h.poly is not None:
        return between(h.poly, poly) / ppi, inside, d / ppi
    return (-d if inside else d) / ppi - h.r, inside, d / ppi


def _apart(a: _Hole, b: _Hole, ppi: float) -> float:
    """Clear inches between two holes."""
    if a.poly is None and b.poly is None:
        return math.dist(a.at, b.at) / ppi - a.r - b.r
    if a.poly is not None and b.poly is not None:
        return between(a.poly, b.poly) / ppi
    a, b = (a, b) if a.poly is None else (b, a)
    return _to_poly(a, b.poly, ppi)[0]


def _reach(h: _Hole, ppi: float) -> float:
    """How far a hole goes from its middle (points)."""
    return h.r * ppi if h.poly is None else float(np.hypot(*(h.poly - np.array(h.at)).T).max())


# ── the list ────────────────────────────────────────────────────────────────

def _members(hs: List[_Hole], doc: dict, ppi: float) -> List[dict]:
    """The holes in, at the edge of, or beside what stands on or under the slab."""
    from lib.plan_sleeve_places import NEAR_COLUMN_IN, _BLOCKING, _where
    found: List[dict] = []
    beside: set = set()                                  # holes already named beside a column that stands on this floor
    for m in sorted(doc.get("frame_members") or (), key=lambda m: bool(m.get("under"))):
        word = _BLOCKING.get(m["kind"])
        if not word:
            continue
        poly = np.array(m["polygon_pt"], float)
        lo, hi = poly.min(0), poly.max(0)
        pad = (NEAR_COLUMN_IN if word == "column" else 24.0) * ppi
        at, near = [], []
        for h in hs:
            far = pad + _reach(h, ppi)
            if not (lo[0] - far <= h.at[0] <= hi[0] + far and lo[1] - far <= h.at[1] <= hi[1] + far) or word == "stair" and h.riser:
                continue                                 # a riser in a stair is where it belongs: its row says what to confirm there
            gap, inside, d = _to_poly(h, poly, ppi)
            tol = max(h.tol, m.get("tolerance_in") or 0.0)      # the hole's own holds the line-up of both sheets
            if gap <= tol:
                at.append((h.no, gap, tol, gap < -tol and (h.known or h.poly is not None) or inside and d > tol))
            elif word == "column" and m.get("material") == "concrete" and gap <= NEAR_COLUMN_IN and not (m.get("under") and h.no in beside):
                near.append((h.no, gap, tol, True))
        beside |= {x[0] for x in near + at} if word == "column" and not m.get("under") else set()
        name = (f"{word} {m['tag']}" if m.get("tag") else word) + (" under this slab" if m.get("under") else "")
        for kind, hits in ((word, at), ("near_column", near)):
            for sure in (True, False):
                got = [x for x in hits if x[3] is sure]
                if got:
                    g = min(x[1] for x in got)
                    found.append({"of": [x[0] for x in got], "kind": kind, "member": m.get("id"), "gap": g, "tol": max(x[2] for x in got), "certain": sure, "name": name if m.get("tag") else f"a {name}",
                                  "plain": name, "where": _where(m, doc.get("grids"), ppi), "sheet": m.get("sheet"), "tagged": bool(m.get("tag"))})
    return [_said_once(g) for g in _alike(found)]


def _shafts(hs: List[_Hole], doc: dict) -> List[dict]:
    """The holes where the floor has no slab: in an elevator shaft, a stair or an opening, or past the edge of the building (lib.plan_sleeve_shafts)."""
    from lib import plan_sleeve_shafts as SF
    by: Dict[tuple, List[Tuple[Any, dict]]] = {}
    for h in hs:
        for t in SF.holds(h, doc):
            alone = h.no if t["of"] != "area" and h.row.get("basis") == "person" else None         # past the edge each stands at a distance of its own
            by.setdefault((t["of"], (t["area"] or {}).get("id"), t["how"], alone), []).append((h.no, t))
    out = []
    for (of, _a, how, _alone), hits in by.items():
        nos, t = [n for n, _t in hits], min((t for _n, t in hits), key=lambda t: t["gap"])
        out.append(_line(nos, "shaft" if of == "area" else "edge", SF.said(t, names(nos), "is" if len(nos) == 1 else "are"), how != "at", t["gap"], t["tol"], (t["area"] or {}).get("id")))
    return out


def _said_once(g: List[dict]) -> dict:
    """One line for what the same holes stand in or at."""
    from lib.plan_sleeve_places import NEAR_COLUMN_IN, feet
    g = sorted(g, key=lambda t: _RANK.get(t["kind"], 9))
    t = g[0]
    who, is_ = names(t["of"]), "is" if len(t["of"]) == 1 else "are"
    gap, tol = min(x["gap"] for x in g), max(x["tol"] for x in g)
    n: Dict[str, int] = {}
    for x in g:
        n[x["name"]] = n.get(x["name"], 0) + 1
    what = _and([k if v == 1 or not k.startswith("a ") else f"{v} {_many(k[2:])}" for k, v in n.items()])
    if t["kind"] == "near_column":
        text = f"{who} {is_} within {NEAR_COLUMN_IN / 12:.0f} ft of {'a concrete ' + t['plain'] if len(g) == 1 else f'{len(g)} concrete ' + _many('column')} (nearest {feet(gap)}): a hole there weakens the slab at the column"
    elif t["certain"]:
        text = f"{who} {is_} in {what}"
    else:
        text = f"{who} {is_} at the edge of {what}, nearer than the drawings can be read ({feet(max(0.0, gap))} clear, read to within {feet(tol)})"
    text += t["where"] if len(g) == 1 else f" ({', '.join(sorted({str(x['sheet']) for x in g if x['sheet']}))})" if any(x["sheet"] for x in g) else ""
    return _line(t["of"], t["kind"], text, t["certain"], gap, tol, t["member"])


def _many(plain: str) -> str:
    return re.sub(r"^(\S+)", r"\1s", plain)


def _alike(found: List[dict]) -> List[List[dict]]:
    """The findings said in one line together: those of the very same holes that are equally sure. A wall is drawn as several outlines, with a post and a
    hold-down at its end: one thing to decide, and a list that says it once for each is not read."""
    by: Dict[tuple, List[dict]] = {}
    for t in found:
        by.setdefault((t["kind"] == "near_column", t["certain"], tuple(t["of"])), []).append(t)
    return list(by.values())


def _line(of, kind, text, certain, gap, tol, member=None) -> dict:
    return {"of": list(of), "sleeve_nos": [n for n in of if order(n)[0] == 0], "kind": kind, "member": member, "overlap_in": round(-gap, 2) if gap is not None and gap < 0 else None, "gap_in": round(gap, 2) if gap is not None and gap >= 0 else None,
            "tolerance_in": round(tol, 2) if tol is not None else None, "certain": bool(certain), "text": text if text.endswith("?") else text + "."}


def _together(hs: List[_Hole], ppi: float) -> List[dict]:
    """The holes in one another, or with too little between them: a chain of them is one line."""
    from lib import plan_sleeve_sizes as Z
    from lib.plan_sleeve_places import LEAST_HOLE_IN
    n = len(hs)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i
    worst: Dict[Tuple[int, int], float] = {}
    if n > 1:
        P, R = np.array([h.at for h in hs], float), np.array([_reach(h, ppi) for h in hs])
        far = np.hypot(P[:, None, 0] - P[None, :, 0], P[:, None, 1] - P[None, :, 1]) - R[:, None] - R[None, :]
        for i, j in zip(*np.nonzero(np.triu(far <= BETWEEN_IN * ppi, 1))):
            i, j = int(i), int(j)
            gap = _apart(hs[i], hs[j], ppi)
            if gap <= BETWEEN_IN:
                worst[(i, j)] = gap
                parent[find(i)] = find(j)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    out = []
    for g in groups.values():
        if len(g) < 2:
            continue
        gap = min(v for (i, j), v in worst.items() if i in g)
        of = [hs[i].no for i in g]
        pipes = all(order(x)[0] == 0 for x in of)
        text = f"{names(of)} overlap: one opening for all of them, or {'pipes' if pipes else 'some of them'} moved apart" if gap < 0 else f"{names(of)} stand less than 1 in apart: too little is left between the holes"
        blind = [hs[i].no for i in g if not hs[i].known and hs[i].poly is None]
        if blind:
            text += f". The size of {', '.join(map(str, blind))} is not known: {'they were' if len(blind) > 1 else 'it was'} taken as the smallest hole that is formed, {Z.said(LEAST_HOLE_IN)}"
        t = _line(of, "sleeve", text, not blind, gap, 0.0)
        tags = {hs[i].row.get("tag") for i in g}
        if pipes and len(tags) == 1 and None not in tags:
            t["riser"], t["blind"] = tags.pop(), blind
        out.append(t)
    return _side_by_side(out)


def _side_by_side(found: List[dict]) -> List[dict]:
    """A plumbing plan draws the pipes of a riser as symbols in a row, whatever their holes need. Where that is so at several risers it is one thing to decide,
    said once with every riser and sleeve named; a riser's pipes in the way of anything else keep their own line."""
    rows = [t for t in found if t.get("riser")]
    if len({t["riser"] for t in rows}) < 2:
        return found
    rows.sort(key=lambda t: [order(n) for n in t["of"]])
    of = [n for t in rows for n in t["of"]]
    by: Dict[str, List[Any]] = {}
    for t in rows:
        by.setdefault(t["riser"], []).extend(t["of"])
    blind = sorted((n for t in rows for n in t["blind"]), key=order)
    text = (f"At {len(by)} risers the plan draws the pipes closer together than their holes fit ("
            + "; ".join(f"{k}: {_no_word(names(v))}" for k, v in by.items()) + "). Spread the pipes of each along its wall, or make one opening for them")
    if blind:
        text += f". The size of {', '.join(map(str, blind))} is not known: {'they were' if len(blind) > 1 else 'it was'} taken as the smallest hole that is formed"
    one = _line(of, "row", text, True, min(-(t["overlap_in"] or 0.0) if t["overlap_in"] is not None else t["gap_in"] for t in rows), 0.0)
    one["rows"] = [{"riser": t["riser"], "of": t["of"]} for t in rows]
    return [t for t in found if not t.get("riser")] + [one]


def _no_word(t: str) -> str:
    return re.sub(r"^Sleeves? ", "", t)


def only_side_by_side(row: dict) -> bool:
    """The one thing to decide about this hole is how the pipes of its riser are spread: it keeps the colour of its service."""
    return bool(row.get("trouble")) and bool(row.get("side_by_side"))


def _sheets_disagree(hs: List[_Hole], doc: dict) -> List[dict]:
    """What two sheets of the plumber say against each other about these holes (lib.plan_drops.for_the_engineer)."""
    out = []
    for x in doc.get("disagree") or ():
        of = [h.no for h in hs if h.row.get("id") in x["ids"]]
        if of:
            out.append(_line(of, x["kind"], f"{names(of)}: {x['text'][0].upper()}{x['text'][1:]}", False, None, None))
    return out


def _sizes(hs: List[_Hole], doc: dict) -> List[dict]:
    """The sizes the engineer is asked for, one line for each kind of question (lib.plan_sleeve_size_asks)."""
    out = []
    for x in doc.get("size_asks") or ():
        of = [h.no for h in hs if h.row.get("id") in x["ids"]]
        if of:
            out.append(_line(of, "size", f"{names(of)}: {x['text']}", False, None, None))
    return out


def decided(doc: dict) -> dict:
    """The document with its one list. The rows' own line numbers are written anew: a document may gain rows and be decided again."""
    hs = holes(doc)
    for h in hs:
        h.row["trouble"] = []
        h.row.pop("side_by_side", None)
    ppi = (doc.get("frame") or {}).get("ppi")
    if not hs or not ppi:
        return _said(doc, [])
    found = _members(hs, doc, ppi) + _shafts(hs, doc) + _together(hs, ppi) + _sheets_disagree(hs, doc) + _sizes(hs, doc)
    found.sort(key=lambda t: (not t["certain"], _RANK.get(t["kind"], 9), [order(n) for n in t["of"]]))
    by = {h.no: h.row for h in hs}
    for k, t in enumerate(found, 1):
        t["no"] = k
        for n in t["of"] if t["kind"] != "size" else ():
            by[n]["trouble"].append(k)
    for h in hs:
        if h.row["trouble"] and all(found[k - 1]["kind"] == "row" for k in h.row["trouble"]):
            h.row["side_by_side"] = True
    return _said(doc, found)


def _said(doc: dict, found: List[dict]) -> dict:
    """`counts` speaks of the pipes only."""
    more = {"counts": dict(doc["counts"], trouble=sum(1 for s in doc["sleeves"] if s["trouble"]))} if doc.get("counts") else {}
    return dict(doc, trouble=found, **more)


__all__ = ["decided", "only_side_by_side", "names", "runs", "order", "holes", "between", "BETWEEN_IN"]
