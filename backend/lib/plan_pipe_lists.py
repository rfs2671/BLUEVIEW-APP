"""A RISER TAG THAT PRINTS A LIST ("14,16", "2,5", "11-17,19") AND A TAG WITH SOMETHING DRAWN ACROSS IT.

Two or more risers run together into one pipe, and the ring beside it prints the numbers of all of them. That is no riser more, and it is not one of them either: it is
said as printed, and each number of it is looked for among the risers that carry their own tag. A number of a list that no tag of its own shows is named, never matched
to anything.

    read(page, rows)            {"tags": [{"at", "tag"}], "lists": [{"at", "letters", "printed", "members"}]} for the rows whose tag nobody read
    of(names)                   {(plumbing page id, where the tag stands): the list} of what the reading kept
    said(x)                     "S 14,16"
    alone(x, services, known)   the numbers of a list that no tag of their own shows

The tags that are read already are not looked at. Only the ink drawn as the ring itself is drawn is lettering of the tag: a hatch, or the name of a room, that runs
through the ring is drawn with another pen. A ring is read when every sign in it is; the figures of a long list are squeezed to fit, so they are held against the
alphabet as wide as they are drawn and wider, and two widths that read two different things say nothing."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_riser_sizes as RS
from lib import plan_riser_tags as RT
from lib import plan_stroke_text as T

#: how much wider squeezed figures may be than they are drawn
WIDER = (1.0, 1.4, 1.8)
_LIST = RT.LIST
_TAG = re.compile(r"\d{1,3}(?:\.[A-Z])?")
#: "11-17,19" -> [11, ..., 17, 19]
members = RT.members


def _figures(polys: Sequence[Any], wider: float) -> Optional[str]:
    """One line of figures, a dash, a full stop and a comma among them; None when a sign of it is not read."""
    ps = [[(x * wider, y) for x, y in pl] for pl in polys]
    pieces = T.joined(ps)
    if not pieces:
        return None
    tall = max(b[3] - b[1] for b in map(T.box, pieces))
    full = [T.box(p) for p in pieces if T.box(p)[3] - T.box(p)[1] >= 0.8 * tall]
    top, foot = sorted(b[1] for b in full)[len(full) // 2], sorted(b[3] for b in full)[len(full) // 2]
    h = foot - top
    if h <= 0:
        return None
    out = []
    for parts in T._apart(pieces, 0.0):
        flat = [pl for p in parts for pl in p]
        x0, y0, x1, y1 = T.box(flat)
        w, t = x1 - x0, y1 - y0
        if abs(y0 - top) <= 0.12 * h and abs(y1 - foot) <= 0.12 * h:
            got = T.letter(flat)[0]
            # "1" and "I", "0" and "O" are one shape in this lettering, and before the full stop there are figures only
            got = {"I": "1", "O": "0", "Q": "0", "D": "0"}.get(got, got) if "." not in out else got
        elif t <= 0.06 * h and w >= 0.15 * h and top + 0.3 * h <= (y0 + y1) / 2 <= top + 0.75 * h:
            got = "-"
        elif w <= 0.25 * h * wider and y0 >= top + 0.75 * h and y1 <= foot + 0.06 * h and t <= 0.22 * h:
            got = "."
        elif w <= 0.25 * h * wider and y0 >= top + 0.7 * h and foot + 0.08 * h <= y1 <= foot + 0.45 * h:
            got = ","                                                          # it hangs under the foot of the figures
        else:
            got = None
        if not got:
            return None
        out.append(got)
    return "".join(out)


def _number(polys: Sequence[Any]) -> Optional[str]:
    got = {s for s in (_figures(polys, w) for w in WIDER) if s and (_LIST.fullmatch(s) or _TAG.fullmatch(s))}
    return got.pop() if len(got) == 1 else None


def _ring(ink: Sequence[dict], at: Tuple[float, float]) -> Optional[Tuple[str, str]]:
    """(the letters over the bar, what is printed under it) of the ring at a place; None when either is not read."""
    x, y = at
    rings = []
    for d in ink:
        x0, y0, x1, y1 = d["box"]
        r = (x1 - x0 + y1 - y0) / 4
        c = ((x0 + x1) / 2, (y0 + y1) / 2)
        pts = [p for pl in d["polys"] for p in pl]
        if 4.5 <= r <= 35.0 and abs((x1 - x0) - (y1 - y0)) <= 0.12 * r and math.dist(c, at) <= 0.5 * r and len(pts) >= 8 and all(abs(math.dist(p, c) - r) <= 0.08 * r for p in pts):
            rings.append((c, r, d))
    if len({(round(c[0]), round(c[1]), round(r)) for c, r, _d in rings}) != 1:
        return None
    (x, y), r, ring = rings[0]
    mine = [d for d in ink if d is not ring and d["style"] == ring["style"] and x - r <= d["box"][0] and d["box"][2] <= x + r and y - r <= d["box"][1] and d["box"][3] <= y + r]
    bars = [d for d in ink if d["style"] == ring["style"] and d["box"][3] - d["box"][1] <= 0.6 and abs(d["box"][1] - y) <= 0.25 * r and 1.5 * r <= d["box"][2] - d["box"][0] <= 2.6 * r]
    if not bars:
        return None
    bar = bars[0]["box"][1]
    half = [[pl for d in mine if d["box"][3] - d["box"][1] > 0 or d["box"][2] - d["box"][0] < 1.5 * r for pl in d["polys"]
             if (d["box"][3] <= bar - 0.2 if up else d["box"][1] >= bar + 0.2)] for up in (True, False)]
    over = T.read_line(T.joined(half[0])).replace(" ", "") if half[0] else ""
    under = _number(half[1]) if half[1] else None
    return (over, under) if re.fullmatch(r"[A-Z]{1,4}", over) and under else None


def read(page, rows: Sequence[dict], had: Iterable[dict] = ()) -> Dict[str, List[Dict[str, Any]]]:
    """`rows`: the stack rows of the sheet; `had`: what lib.plan_pipe_names.tags read of them."""
    known = {tuple(t["at"]) for t in had}
    want = sorted({tuple(r["tag_at"]) for r in rows if r.get("tag_at") and not r.get("tag_id")} - known)
    out: Dict[str, List[Dict[str, Any]]] = {"tags": [], "lists": []}
    for x, y in want:
        class Part:
            drawings = [d for d in page.drawings if d["rect"][0] >= x - 45 and d["rect"][2] <= x + 45 and d["rect"][1] >= y - 45 and d["rect"][3] <= y + 45]
        got = _ring(RS._polys(Part), (x, y))
        if got is None:
            continue
        ns = members(got[1])
        if ns:
            out["lists"].append({"at": [x, y], "letters": got[0], "printed": got[1], "members": ns})
        elif _TAG.fullmatch(got[1]):
            out["tags"].append({"at": [x, y], "tag": f"{got[0]}-{got[1]}"})
    return out


# ── what a reading kept ────────────────────────────────────────────────────

def of(names: Optional[Dict[str, dict]]) -> Dict[tuple, dict]:
    return {(str(p), tuple(x["at"])): x for p, v in (names or {}).items() for x in v.get("lists") or ()}


def put_on(S: Any, names: Optional[Dict[str, dict]]) -> None:
    """Every pipe of a set (lib.plan_sleeve_places._Set) whose tag only this reading read gets its name: `read_tag`, or `list_tag` as it is printed when it names several risers. A tag whose
    pipe was not found gets it too ("printed"): it stands on its floor all the same."""
    one, many = {(str(p), tuple(t["at"])): t["tag"] for p, v in (names or {}).items() for t in v.get("tags") or ()}, of(names)
    at = lambda r: (str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or ()))                              # noqa: E731
    for m in (m for ms in S.marks.values() for m in ms if m.rows and not m.tags):
        k = at(m.rows[0])
        m.read_tag = one.get(k) if k[1] else None
        m.list_tag = said(many[k]) if not m.read_tag and k in many else None
    for x in (x for xs in S.loose.values() for x in xs if x["row"].get("tag_at") and not x["row"].get("tag_id")):
        k = at(x["row"])
        got = one.get(k) or (said(many[k]) if k in many else None)
        if got:
            x["printed"] = got


def said(x: dict) -> str:
    return f"{x['letters']} {x['printed']}"


def alone(x: dict, services: Sequence[str], known: Iterable[Tuple[str, str]]) -> List[str]:
    """`known`: (tag, service) of every riser with a tag of its own. The numbers of the list that are none of them."""
    known = {(RT.number(t), s) for t, s in known}
    has = lambda t: all((RT.number(t), s) in known for s in services) if services else any(k == RT.number(t) for k, _s in known)       # noqa: E731
    return [t for t in (f"{x['letters']}-{n}" for n in x["members"]) if not has(t)]


__all__ = ["read", "members", "of", "put_on", "said", "alone"]
