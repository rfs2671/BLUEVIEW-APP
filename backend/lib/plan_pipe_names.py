"""WHAT A PLUMBING PLAN SAYS OF THE PIPES OF A ROW, beside the row's note.

A plan draws the pipes of a riser as a row of circles with one note, and the note does not say which circle is which. Two things on the same sheet may:
  - the line that runs from a circle. Followed end to end (over the gaps of its line type, round its corners, to the line it joins) it comes to a name printed
    along it: CW (CLG.). The circle is of that service;
  - the riser's tag, lettered in strokes inside its ring, for the rows whose tag was not read before.

Nothing is named from what is left over, and a line that comes to two names says nothing. Pure but for the page it is given; read for the sleeve drawings
alone: no other reading is changed by it."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_riser_sizes as RS
from lib import plan_sleeve_sizes as Z

#: the ends of two lines that meet, points; a name stands beside its line within this many of its letters' heights, and any other pipe this much farther off
MEET_PT, BESIDE, FARTHER = 1.1, 1.3, 1.6
#: a circle's line is followed over so many joints to the first line with a name on it; a name farther along a net of pipes may be of another
JOINTS = 6


def _runs(page, rows: Sequence[dict]):
    """The straight lines of the sheet drawn like the pipes that end at the rows' circles: [(p, q)], each joined over the gaps of its line type."""
    near = RS._Near([(k, (r["stack_at"][0] - r["stack_radius_pt"] - 1.5, r["stack_at"][1] - r["stack_radius_pt"] - 1.5, r["stack_at"][0] + r["stack_radius_pt"] + 1.5, r["stack_at"][1] + r["stack_radius_pt"] + 1.5)) for k, r in enumerate(rows)])
    segs: Dict[tuple, List[tuple]] = defaultdict(list)
    ends: Dict[tuple, int] = defaultdict(int)
    for d in page.drawings:
        if d.get("filled"):
            continue
        style = (round(float(d.get("width") or 0), 2), d.get("layer") or "", d.get("colour"))
        its = [it for it in d["items"] if it[0] == "l"]
        for it in its:
            p, q = tuple(it[1]), tuple(it[2])
            if math.dist(p, q) < 0.8:
                continue
            if any(max(math.dist(p, rows[k]["stack_at"]), math.dist(q, rows[k]["stack_at"])) <= rows[k]["stack_radius_pt"] + 0.6 for k in near.look(p[0], p[1], p[0], p[1])):
                continue                                         # the ring itself: rings that touch are not one pipe
            segs[style].append((p, q))
            for a, b in ((p, q), (q, p)):
                if any(_leaves(rows[k], a, b) for k in near.look(a[0], a[1], a[0], a[1])):
                    ends[style] += 1
    out = []
    for style, n in ends.items():
        if len(segs[style]) > 60000:
            continue
        out += _joined(segs[style])
    return out


def _leaves(r: dict, a, b) -> bool:
    """Whether a line starts at a circle's edge and goes away from it."""
    c, rad = r["stack_at"], float(r["stack_radius_pt"] or 0)
    return abs(math.dist(a, c) - rad) <= 1.0 and math.dist(b, c) >= rad + 0.8 and (b[0] - a[0]) * (a[0] - c[0]) + (b[1] - a[1]) * (a[1] - c[1]) >= 0.7 * math.dist(a, b) * math.dist(a, c)


def _joined(segs: Sequence[tuple]) -> List[tuple]:
    out = []
    for along in (0, 1):
        flat = sorted(((s[0][1 - along] + s[1][1 - along]) / 2, min(s[0][along], s[1][along]), max(s[0][along], s[1][along])) for s in segs if abs(s[0][1 - along] - s[1][1 - along]) <= 0.2)
        cols: List[List[tuple]] = []
        for s in flat:
            if cols and s[0] - cols[-1][-1][0] <= 0.15 and s[0] - cols[-1][0][0] <= 0.4:
                cols[-1].append(s)
            else:
                cols.append([s])
        for col in cols:
            col.sort(key=lambda s: s[1])
            lo, hi, at = None, None, col[0][0]
            for s in col + [None]:
                if s is not None and lo is not None and s[1] - hi <= RS.GAP_PT:
                    hi = max(hi, s[2])
                    continue
                if lo is not None:
                    out.append(((lo, at), (hi, at)) if along == 0 else ((at, lo), (at, hi)))
                if s is not None:
                    lo, hi = s[1], s[2]
    return out + [s for s in segs if abs(s[0][0] - s[1][0]) > 0.2 and abs(s[0][1] - s[1][1]) > 0.2]


def _names(page) -> List[Tuple[str, tuple, bool]]:
    """(service, box, whether it reads up the sheet) of each word that is the name of a service and stands alone or before a word in brackets."""
    ws = [w for w in page.directed_word_boxes if str(w[0]).strip()]
    near = RS._Near([(k, w[1:5]) for k, w in enumerate(ws)])
    out = []
    for k, w in enumerate(ws):
        s = Z._SERVICE.get(str(w[0]).strip().upper())
        if not s:
            continue
        up = w[5] != "ltr"
        see = (lambda b: RS._turn(b) if w[5] == "btt" else (b[1], -b[2], b[3], -b[0])) if up else (lambda b: b)
        me = see(w[1:5])
        h = me[3] - me[1]
        x0, y0, x1, y1 = w[1:5]
        alone = True
        for o in near.look(x0 - 1.2 * h, y0 - 1.2 * h, x1 + 1.2 * h, y1 + 1.2 * h):
            if o == k:
                continue
            b = see(ws[o][1:5])
            if min(b[3], me[3]) - max(b[1], me[1]) < 0.5 * h or max(b[0] - me[2], me[0] - b[2]) > 0.9 * h:
                continue
            if not (b[0] >= me[2] - 0.2 * h and str(ws[o][0]).startswith("(")) and not (b[2] <= me[0] + 0.2 * h and Z.inches(str(ws[o][0]).strip("\"”“'")) in Z.NOMINAL):
                alone = False
        if alone:
            out.append((s, tuple(w[1:5]), up))
    return out


def services(page, rows: Sequence[dict]) -> List[Dict[str, Any]]:
    """[{"at": the circle on the sheet, "service", "name_at"}] for the circles of the rows whose own line comes to the name of one service, and only of one the
    row's note lists."""
    rows = [r for r in rows if r.get("group_systems") and not r.get("system") and r.get("stack_at") and r.get("stack_radius_pt")]
    if not rows:
        return []
    names = _names(page)
    runs = _runs(page, rows) if names else []
    if not runs:
        return []
    box = lambda s, m=0.0: (min(s[0][0], s[1][0]) - m, min(s[0][1], s[1][1]) - m, max(s[0][0], s[1][0]) + m, max(s[0][1], s[1][1]) + m)          # noqa: E731
    near = RS._Near([(k, box(s)) for k, s in enumerate(runs)])
    said: Dict[int, set] = defaultdict(set)
    for s, b, up in names:
        h = b[2] - b[0] if up else b[3] - b[1]
        by = []
        for k in near.look(b[0] - 4 * h, b[1] - 4 * h, b[2] + 4 * h, b[3] + 4 * h):
            p, q = runs[k]
            along = 1 if up else 0
            if abs(p[1 - along] - q[1 - along]) > 0.3 or abs(p[along] - q[along]) < 2 * h:
                continue
            at = p[1 - along]
            if min(max(p[along], q[along]), b[2 + along]) - max(min(p[along], q[along]), b[along]) < 0.7 * (b[2 + along] - b[along]):
                continue
            by.append((max(0.0, b[1 - along] - at, at - b[3 - along]), k))
        by.sort()
        if by and by[0][0] <= BESIDE * h and (len(by) < 2 or by[1][0] >= FARTHER * max(by[0][0], 0.35 * h)):
            said[by[0][1]].add((s, b))
    # which lines are one pipe: an end on another line, wherever along it
    on: Dict[int, set] = defaultdict(set)
    for k, s in enumerate(runs):
        for e in s:
            for o in near.look(e[0] - MEET_PT, e[1] - MEET_PT, e[0] + MEET_PT, e[1] + MEET_PT):
                if o != k and RS._to_seg(e, *runs[o]) <= MEET_PT:
                    on[k].add(o)
                    on[o].add(k)
    out = []
    for r in rows:
        c, rad = r["stack_at"], float(r["stack_radius_pt"])
        first = [k for k in near.look(c[0] - rad - 2, c[1] - rad - 2, c[0] + rad + 2, c[1] + rad + 2) for a, b in (runs[k], runs[k][::-1]) if _leaves(r, a, b)]
        seen, edge, got = set(first), set(first), set()
        for _ in range(JOINTS + 1):
            got = {g for k in edge for g in said.get(k, ())}
            if got:
                break
            edge = {o for k in edge for o in on[k]} - seen
            seen |= edge
        named = {s for s, _b in got}
        if len(named) == 1 and next(iter(named)) in r["group_systems"]:
            b = min(got, key=lambda g: math.dist(c, g[1][:2]))[1]
            out.append({"at": [round(v, 2) for v in c], "service": next(iter(named)), "name_at": [round(v, 1) for v in b]})
    return out


def tags(page, rows: Sequence[dict]) -> List[Dict[str, Any]]:
    """[{"at": the tag on the sheet, "tag"}] for the rows whose tag was not read, where the ring's own strokes or words say a letter over a number."""
    want = sorted({tuple(r["tag_at"]) for r in rows if r.get("tag_at") and not r.get("tag_id")})
    if not want:
        return []
    near = RS._Near([(k, (x - 45, y - 45, x + 45, y + 45)) for k, (x, y) in enumerate(want)])
    part = [d for d in page.drawings if d["rect"][2] - d["rect"][0] <= 80 and d["rect"][3] - d["rect"][1] <= 80 and near.look(*d["rect"])]

    class Part:
        drawings, directed_word_boxes = part, page.directed_word_boxes
    ink = RS._polys(Part)
    got = RS._tags(Part, ink, RS._Near([(i, d["box"]) for i, d in enumerate(ink)]), [])
    out = []
    for at in want:
        by = sorted((math.dist(t["at"], at), t["tag"]) for t in got if math.dist(t["at"], at) <= t["r"])
        if by and by[0][1]:
            out.append({"at": list(at), "tag": by[0][1]})
    return out


def read(page, rows: Sequence[dict]) -> Dict[str, Any]:
    """{"services", "tags"} of one plumbing plan. `rows`: the stack rows of the sheet. With "lists" when a tag prints several numbers (lib.plan_pipe_lists)."""
    from lib import plan_pipe_lists as PL
    got = tags(page, rows)
    more = PL.read(page, rows, got)
    return {"services": services(page, rows), "tags": got + more["tags"], **({"lists": more["lists"]} if more["lists"] else {})}


__all__ = ["read", "services", "tags"]
