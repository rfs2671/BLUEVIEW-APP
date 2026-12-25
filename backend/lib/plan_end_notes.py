"""THE NOTE OF A PIPE END THAT HAS NO TAG: "UP TO RD/ORD (51 GPM)" with an arrow to the ring it speaks of.

lib.plan_stacks reads a pipe from its round tag, lib.plan_stacks_symbols finds the rings no tag points at. Where a plan prints a direction beside such a ring's
own leader, it has said where the pipe goes, and nobody needs to be asked. The leader is followed back from the arrowhead at the ring to its other end, and the
note is what is lettered there, in words or in strokes. A note counts only when a line of it says a direction that is read whole; one line that may say another
direction and could not be read, and the end stays without a note.

Page in, plain data out. Nothing here knows a project."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

Pt = Tuple[float, float]
#: how far beside a leader's end its note may begin, and how far a block of lettering is looked at (points)
BEGIN_PT, WIDE_PT, HIGH_PT = 16.0, 420.0, 40.0
#: lettering is no larger than this (points)
LETTER_PT = 26.0
MOST_BENDS, MOST_STEPS, MOST_FORKS, MOST_ENDS = 6, 200, 4, 12
#: the strokes of one note lie no further apart than this, sideways and up or down (points), and a note has no more of them: what goes on for longer is hatching
APART_PT, LINE_PT, MOST_STROKES = 14.0, 9.0, 700


def _arrow(corners: Sequence[Pt]) -> Tuple[Pt, Pt, Tuple[float, float], float]:
    """(point, middle of the back, direction, length) of an arrowhead."""
    k = min(range(3), key=lambda i: math.dist(corners[(i + 1) % 3], corners[(i + 2) % 3]))
    a, b, tip = corners[(k + 1) % 3], corners[(k + 2) % 3], corners[k]
    back = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    n = math.dist(back, tip) or 1e-9
    return tip, back, ((tip[0] - back[0]) / n, (tip[1] - back[1]) / n), n


def _far_ends(sheet, corners: Sequence[Pt], back: Pt, layer: str) -> List[Tuple[Pt, Pt]]:
    """[(the far end of the leader that carries this arrowhead, the point before it)]: an end at another arrowhead is not one."""
    from lib import plan_stacks as PS
    grid, out, forks, steps, met = PS._seg_grid(sheet), [], [], 0, 0
    todo = [(p, [p]) for p in [back, *corners]]
    seen: set = set()
    while todo and steps < MOST_STEPS:
        e, path = todo.pop()
        fwd = []
        for j in PS._segs_near(grid, e):
            if j in seen or j in sheet.arrow_segs or sheet.segs[j][2] != layer:
                continue
            p, q, _l = sheet.segs[j]
            f = q if PS._near(p, e) else p if PS._near(q, e) else None
            if f is not None and math.dist(e, f) > PS.JOIN_PT and not any(PS._near(f, x) for x in path):
                fwd.append((j, f))
        steps += 1
        if not fwd:
            if len(path) > 1:
                if PS.arrowhead_at(sheet, e, layer) is None:
                    out.append((e, path[-2]))
                else:
                    met += 1
                if len(out) + met > MOST_ENDS:                    # no leader: lines of the plan itself
                    return []
            continue
        if len(path) > MOST_BENDS:
            return []
        if len(path) > 1:
            forks.append((e, path[-2]))
        for j, f in fwd:
            seen.add(j)
            todo.append((f, path + [f]))
    # two leaders that begin at one point: following the one back leads to the arrowhead of the other, and the note stands where they part
    return out or (forks if met and len(forks) <= MOST_FORKS else [])


def _of_one_note(a, near, e: Pt, side: int) -> List[int]:
    """The strokes of `near` that hang together with what begins beside a leader's end; [] when nothing does, or more than a note has."""
    import numpy as np
    k = np.asarray(near, dtype=int)
    if not len(k):
        return []
    x0, x1, y0, y1 = (a[n][k] for n in ("x0", "x1", "y0", "y1"))
    gap = side * ((x0 if side > 0 else x1) - e[0])
    new = (gap <= BEGIN_PT) & (y0 - LETTER_PT / 2 <= e[1]) & (e[1] <= y1 + LETTER_PT / 2)
    got = new.copy()
    while new.any():
        if int(got.sum()) > MOST_STROKES:
            return []
        w = np.nonzero(new)[0]
        reach = ((x0[None, :] - x1[w, None] <= APART_PT) & (x0[w, None] - x1[None, :] <= APART_PT) & (y0[None, :] - y1[w, None] <= LINE_PT) & (y0[w, None] - y1[None, :] <= LINE_PT)).any(axis=0)
        new = reach & ~got
        got |= new
    return k[got].tolist()


def _lettered(sheet, page_lines, in_tag, e: Pt, side: int) -> List[List[str]]:
    """The blocks of lettering that begin beside a leader's end, on one side of it and level with it: [[line, ...]]."""
    import numpy as np
    from lib import plan_stacks as PS, plan_stroke_text as T
    out = []

    def beside(b, h) -> bool:
        gap = side * ((b[0] if side > 0 else b[2]) - e[0])
        return -0.3 * h <= gap <= BEGIN_PT and b[1] - 0.6 * h <= e[1] <= b[3] + 0.6 * h
    a = sheet.stroke_arrays()
    x0, x1 = sorted((e[0] - side * 2.0, e[0] + side * WIDE_PT))
    near = np.nonzero(a["own"] & ~a["empty"] & (a["x0"] >= x0) & (a["x1"] <= x1) & (a["y0"] >= e[1] - HIGH_PT) & (a["y1"] <= e[1] + HIGH_PT)
                      & (a["x1"] - a["x0"] <= LETTER_PT) & (a["y1"] - a["y0"] <= LETTER_PT))[0].tolist()
    polys = [sheet.strokes[k][0] for k in _of_one_note(a, near, e, side) if not in_tag[k] and sheet.strokes[k][0] and not (len(sheet.strokes[k][0]) == 2 and any(PS._near(p, e) for p in sheet.strokes[k][0]))]
    if len(polys) >= 4:
        try:
            out += [ls for b, ls in T.blocks(polys) if beside(b, (b[3] - b[1]) / (1.6 * len(ls) - 0.6))]
        except Exception:                                    # lettering that cannot be read says nothing
            pass
    rows = [q for q in page_lines if beside(q["box"], q["box"][3] - q["box"][1])]
    for q in rows:
        b, h = q["box"], q["box"][3] - q["box"][1]
        block = [q] + [o for o in page_lines if o is not q and abs((o["box"][1] + o["box"][3] - b[1] - b[3]) / 2) <= 2.2 * h and (abs(o["box"][0] - b[0]) <= h or abs(o["box"][2] - b[2]) <= h)]
        out.append([o["text"] for o in sorted(block, key=lambda o: o["box"][1])])
    return out


def says(lines: Sequence[str]) -> Optional[List[str]]:
    """The lines of a note that say a direction; None when none does, when two of them say two, or when one of them may and could not be read."""
    from lib import plan_sleeve_sizes as Z
    got = [(t, Z.parse_line(t)) for t in lines]
    mine = [(t, p) for t, p in got if p]
    if not mine or len({p["ways"] for _t, p in mine}) != 1 or any(p is None and Z._may_say(t) for t, p in got):
        return None
    return [str(t).strip() for t, _p in mine]


def read(page, sheet, rings: Sequence[dict], tags: Sequence[dict] = ()) -> List[Dict[str, Any]]:
    """[{"x", "y", "lines"}] for the rings ({"x", "y", "r"}) an arrow points at whose leader begins at a note with a direction. `tags`: the round tags of the
    sheet; a leader that comes from one is that tag's."""
    from lib import plan_duct_marks as DM, plan_stacks as PS
    if not rings or not sheet.arrows:
        return []
    pipes = [{"x": c["x"], "y": c["y"], "r": c["r"], "layer": "", "system": None, "closed": True} for c in rings]
    in_tag = PS._strokes_in_a_tag(sheet, tags)
    words = None
    out: Dict[Pt, Optional[List[str]]] = {}
    for a in sheet.arrows:
        tip, back, u, n = _arrow(a["corners"])
        if min(math.dist(tip, (c["x"], c["y"])) - c["r"] for c in pipes) > n + PS.AIM_SLOP_PT:
            continue
        st, _why = PS.stack_at({"tip": tip, "dir": u, "arrow_len": n}, pipes)
        if not st:
            continue
        if words is None:
            try:
                words = [q for q in DM._word_lines(page, tags) if q["way"] == "ltr" and q["ring"] is None]
            except Exception:                                # no text layer
                words = []
        for e, before in _far_ends(sheet, a["corners"], back, a["layer"]):
            if any(math.dist(e, (t["x"], t["y"])) <= t["r"] * (1 + PS.LEADER_GAP_FRAC) for t in tags):
                continue
            way = 1 if e[0] - before[0] > 0.5 else -1 if e[0] - before[0] < -0.5 else 0
            blocks = [b for s in ((way,) if way else (1, -1)) for b in _lettered(sheet, words, in_tag, e, s)]
            got = [ls for ls in map(says, blocks) if ls]
            if len(got) == 1 or got and all(g == got[0] for g in got):
                k = (round(st["x"], 2), round(st["y"], 2))
                out[k] = got[0] if out.get(k, got[0]) == got[0] else None        # two arrows with two notes: neither is told
    return [{"x": x, "y": y, "lines": ls} for (x, y), ls in sorted(out.items()) if ls]


def attach(found: Dict[str, Any], notes: Sequence[dict]) -> Dict[str, Any]:
    """The named symbols of a sheet, each pipe with the note its arrow comes from ("note")."""
    def near(s):
        return next((n["lines"] for n in notes if math.dist((n["x"], n["y"]), (s["x"], s["y"])) <= 0.5), None)
    return dict(found, **{k: [dict(s, note=ls) if ls else s for s in found[k] for ls in [near(s)]] for k in ("symbols", "turned", "unread", "unproven") if notes and found.get(k)})


__all__ = ["read", "attach", "says"]
