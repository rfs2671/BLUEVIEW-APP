"""ONE PLACE OF THE BUILDING, ONE LINE: the same thing at the same spot on several floors is one line that names its floors.

Every check makes its own places, floor by floor or sheet by sheet. Here, at the end and for all of them, the places of one kind that stand at
one spot of the building are joined: the spot is measured on the architect's plans, and two plans are laid over each other by the columns and
walls they share (`plan_clash_holes.shift_between`). Two plans that nothing lays over each other join nothing. The most serious result leads; a
floor where the result is milder, or where the numbers differ, is said with its own words. Nothing is dropped without a word."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

#: two places are one spot of the building when each of their outlines has its partner this near (in)
SPOT_IN = 27.0
_WORST = {"flag": 0, "within_tolerance": 1, "plan_difference": 2}
_NUMBER = re.compile(r"\d+(?:[./]\d+)?")


def _solid(r: dict, ppi: float) -> Tuple[str, Tuple[float, float], Tuple[float, float]]:
    xs, ys = [p[0] / ppi for p in r["polygon_a"]], [p[1] / ppi for p in r["polygon_a"]]
    return str(r.get("element")), ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2), (max(xs) - min(xs), max(ys) - min(ys))


def _few(a: Sequence[tuple], b: Sequence[tuple]) -> Optional[Dict[str, float]]:
    """The shift between two plans of only two or three columns and walls, which `shift_between` leaves open: every one of the shorter list has its
    partner of the same kind and size at ONE shift, and no other shift fits more than half of them. Good enough to call two lines one place; never
    used to measure."""
    stands = lambda s: [m for m in s if m[0] in ("column", "shear_wall", "braced_frame", "post")]          # noqa: E731
    a, b = stands(a), stands(b)
    small = min(len(a), len(b))
    if small < 2:
        return None
    kinds = {k: i for i, k in enumerate(dict.fromkeys(m[0] for m in a + b))}
    col = lambda s, f: np.array([f(m) for m in s], dtype=float)                                                    # noqa: E731
    alike = col(a, lambda m: kinds[m[0]])[:, None] == col(b, lambda m: kinds[m[0]])[None, :]
    for k in (0, 1):
        alike &= np.abs(col(a, lambda m: m[2][k])[:, None] - col(b, lambda m: m[2][k])[None, :]) <= 3.0
    X, Y = (col(b, lambda m: m[1][k])[None, :] - col(a, lambda m: m[1][k])[:, None] for k in (0, 1))
    mate, x, y = np.nonzero(alike)[0], X[alike], Y[alike]
    votes: List[Tuple[int, float, float]] = []
    for dx, dy in zip(X.ravel().tolist(), Y.ravel().tolist()):
        votes.append((len(set(mate[np.hypot(x - dx, y - dy) <= 3.0].tolist())), dx, dy))
    n, dx, dy = max(votes)
    if n < small or any(2 * v[0] > n and math.hypot(v[1] - dx, v[2] - dy) > 6.0 for v in votes):
        return None
    return {"dx": dx, "dy": dy}


class Frame:
    """Every architect's plan of one set in the inches of one of them, laid by the structural members drawn on both."""

    def __init__(self, structure: Iterable[dict], scales: Dict[str, float]):
        self.scales = {str(k): float(v) for k, v in (scales or {}).items() if v}
        self.solids: Dict[Tuple[Any, str], List[tuple]] = defaultdict(list)
        for r in structure or ():
            pid = str((r.get("a_sheet") or {}).get("page_id") or "")
            ppi = self.scales.get(pid) or r.get("scale_pt_per_in")
            if not pid or not ppi or len(r.get("polygon_a") or ()) < 3:
                continue
            self.scales.setdefault(pid, float(ppi))
            s = _solid(r, float(ppi))
            if s not in self.solids[(r.get("track"), pid)]:      # a plan of several floors holds each member once a floor
                self.solids[(r.get("track"), pid)].append(s)
        self._shift: Dict[Tuple, Optional[Tuple[float, float]]] = {}

    def shift(self, track: Any, a: str, b: str) -> Optional[Tuple[float, float]]:
        from lib.plan_clash_holes import shift_between
        if a == b:
            return 0.0, 0.0
        k = (track, a, b)
        if k not in self._shift:
            A, B = self.solids.get((track, a)) or [], self.solids.get((track, b)) or []
            got = shift_between(A, B) or _few(A, B)
            self._shift[k] = (got["dx"], got["dy"]) if got else None
            self._shift[(track, b, a)] = (-got["dx"], -got["dy"]) if got else None
        return self._shift[k]


def lay_floors(items: Iterable[dict], frame: Frame) -> None:
    """Marks each item of the concrete check with where its architect's plan lies in the building: item["laid"] = [dx, dy, plan it is laid on] (in).
    The sheets of a set may put the same plan in different places; without this one wall would be a line of its own on every floor."""
    by: Dict[Any, Dict[str, List[dict]]] = defaultdict(lambda: defaultdict(list))
    for i in items:
        pid = str((i.get("a_sheet") or {}).get("page_id") or "")
        if pid and i.get("scale_pt_per_in"):
            by[i.get("track")][pid].append(i)
    for track, pages in by.items():
        every = set(pages) | {p for t, p in frame.solids if t == track}
        left = sorted(every, key=lambda p: (-len(frame.solids.get((track, p)) or []), p))
        while left:
            base = left.pop(0)
            at, todo = {base: (0.0, 0.0)}, [base]
            while todo:
                a = todo.pop(0)
                for b in list(left):
                    s = frame.shift(track, b, a)                   # a = b + s
                    if s is not None:
                        at[b] = (s[0] + at[a][0], s[1] + at[a][1])
                        left.remove(b)
                        todo.append(b)
            if len(at) > 1:
                for p, (dx, dy) in at.items():
                    for i in pages.get(p) or []:
                        i["laid"] = [round(dx, 2), round(dy, 2), base]


def _spots(i: dict, frame: Frame) -> Optional[Tuple[str, List[Tuple[float, float]]]]:
    """(architect's page, the middles of the outlines this place shows, in inches on it). None when it shows none on an architect's plan."""
    if i.get("_spot"):
        pid, x, y = i["_spot"]
        ppi = frame.scales.get(str(pid))
        return (str(pid), [(x / ppi, y / ppi)]) if ppi else None
    c = i.get("crop") or {}
    pid = str(c.get("page_id") or "")
    ppi = frame.scales.get(pid)
    if not ppi:
        return None
    shapes = [p for p in [c.get("member"), *(c.get("members") or [])] if p] or [p for p in c.get("hits") or [] if p]
    mids = [((min(q[0] for q in p) + max(q[0] for q in p)) / 2 / ppi, (min(q[1] for q in p) + max(q[1] for q in p)) / 2 / ppi) for p in shapes]
    mids = mids or [(m[0] / ppi, m[1] / ppi) for m in c.get("marks") or []]
    return (pid, mids) if mids else None


def _one_spot(track: Any, a: Optional[tuple], b: Optional[tuple], frame: Frame) -> bool:
    if a is None or b is None or len(a[1]) != len(b[1]):
        return False
    s = frame.shift(track, a[0], b[0])
    if s is None:
        return False
    left = list(b[1])
    for x, y in a[1]:
        near = min(left, key=lambda q: math.hypot(q[0] - x - s[0], q[1] - y - s[1]))
        if math.hypot(near[0] - x - s[0], near[1] - y - s[1]) > SPOT_IN:
            return False
        left.remove(near)
    return True


def _said_floors(i: dict) -> str:
    return next((str(d.get("value") or "") for d in i.get("detail") or [] if d.get("label") == "Floors"), "")


def _bare(i: dict) -> str:
    """The place words without the floors that end them."""
    place, said = str(i.get("place") or ""), _said_floors(i)
    return place[:-len(said)].rstrip() if said and place.endswith(said) else place


def join_over_floors(items: Sequence[dict], frame: Frame, floors_words: Callable[[Sequence[str]], str]) -> List[dict]:
    """The list with one line for each kind of thing at one spot of the building. Two places of one floor are never joined here."""
    from lib import plan_floor_order as FO
    groups: List[List[int]] = []
    spots = [_spots(i, frame) for i in items]
    key = lambda i: (i.get("track"), i.get("kind"), _NUMBER.sub("#", str(i.get("title") or "")))
    seen: Dict[Tuple, List[List[int]]] = defaultdict(list)
    for n, i in enumerate(items):
        fl = {str(f) for f in i.get("floors") or []}
        home = None
        if fl and i.get("title") and spots[n] is not None and i.get("status") in _WORST:
            for g in seen[key(i)]:
                if any(fl & {str(f) for f in items[k].get("floors") or []} for k in g):
                    continue
                if any(_one_spot(i.get("track"), spots[k], spots[n], frame) for k in g):
                    home = g
                    break
            if home is None:
                home = []
                seen[key(i)].append(home)
                groups.append(home)
            home.append(n)
        else:
            groups.append([n])
    out = []
    for g in sorted(groups, key=lambda g: g[0]):
        out.append({k: v for k, v in (items[g[0]] if len(g) == 1 else _join([items[n] for n in g], floors_words, FO)).items() if k != "_spot"})
    return out


def _join(same: List[dict], floors_words, FO) -> dict:
    lead = min(same, key=lambda i: (_WORST.get(i["status"], 3), i.get("rank", 1), -len(i["floors"])))
    fl = sorted(dict.fromkeys(str(f) for i in same for f in i["floors"]), key=FO.rank)
    ft = floors_words(fl)
    cap = ft[:1].upper() + ft[1:]
    place = f"{_bare(lead)} {cap}.".strip()
    out = dict(lead, floors=fl, floors_text=ft, place=place, where=place, b=place, rank=min(i.get("rank", 1) for i in same), story=list(lead.get("story") or []),
               detail=[dict(d, value=cap + ".") if d.get("label") == "Floors" else dict(d) for d in lead.get("detail") or []],
               sheets=list(dict.fromkeys(s for i in [lead] + same for s in i.get("sheets") or [])), joined=[i.get("id") for i in same if i is not lead])
    mild = [i for i in same if lead["status"] == "flag" and i["status"] == "within_tolerance"]
    less = sorted({str(f) for i in mild for f in i["floors"]} | {str(f) for i in same for f in i.get("less_certain_floors") or []}, key=FO.rank)
    out["less_certain_floors"] = less
    if mild:
        words = floors_words(sorted({str(f) for i in mild for f in i["floors"]}, key=FO.rank))
        sure = floors_words(sorted({str(f) for i in same if i not in mild for f in i["floors"]}, key=FO.rank))
        said = f"This is for {sure}; on {words} the drawings do not settle it: check on site there."
        out["story"] = out["story"][:-1] + [f"{out['story'][-1]} {said}".strip()] if out["story"] else [said]
    tags = list(dict.fromkeys(t for i in [lead] + same for t in str(i.get("tag") or "").split(", ") if t))
    if tags:
        out["tag"] = ", ".join(tags)                               # another pipe on another floor is named too
    if any(i.get("replaces") for i in same):
        out["replaces"] = list(dict.fromkeys(r for i in same for r in i.get("replaces") or []))
    for i in same:
        if i is not lead and _bare(i) != _bare(lead):
            w = floors_words(i["floors"])
            out["detail"].append({"label": f"Where, {w}", "value": _bare(i)})
        differs = i is not lead and (i.get("story") != lead.get("story") or i.get("title") != lead.get("title") or i["status"] != lead["status"])
        if differs:
            w = floors_words(i["floors"])
            t = "" if i.get("title") == lead.get("title") else f"{str(i['title']).rstrip('.')}. "
            out["detail"].append({"label": w[:1].upper() + w[1:], "value": f"{t}{' '.join(i.get('story') or [])}".strip()})
        elif i is not lead:
            for d in i.get("detail") or []:                      # the same words on other floors: only a number that is not the same is said again
                if d.get("label") not in ("Floors", "Sheets", "In the picture") and d not in (lead.get("detail") or []):
                    w = floors_words(i["floors"])
                    out["detail"].append({"label": f"{d.get('label')}, {w}", "value": d.get("value")})
    out["note"] = " ".join(out["story"] + [f"{d['label']}: {d['value']}" for d in out["detail"]])
    return out
