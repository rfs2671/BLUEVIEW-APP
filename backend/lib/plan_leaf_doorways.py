"""THE DOORS OF THE 3D BUILDING WHOSE LEAF IS DRAWN HALF OPEN WITH NO SWING (the closet doors of most offices).

    at_their_doorways(found, frames, ppi, have, glass, labels, marks) -> [door, ...]      (the form lib.plan_wall_runs stores)

`found` is what the count of doors reads on the sheet (lib.plan_door_leaves.openings). Such a leaf has no swing to say which
of its ends is hinged and which way it closes, so the 3D left it out while the take-off listed it. The wall says it: ONE
doorway stands at the leaf, as wide as the leaf is long, one end of the leaf is at one of its jambs, and both of its ends
close on something that stands there.

It is left out, as before, when anything of that is not so: two doorways fit it, the opening is another width, an end of the
opening is open, a wall runs through it, no wall that was read ends or passes at it, the leaf lies in the wall's own line or
square to it, or a window or another door is there. And nothing is read here on a sheet whose lines are not understood (the count's own test,
lib.plan_plan_tags.understood): there a cabinet's and a window's lines pass for leaves. A door missing from the building is
better than a wrong one."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: the doorway and the leaf (or both leaves of a pair) are drawn one length, within this (inches)
SAME_IN = 1.0
#: an end of the leaf is at the jamb it hangs on, within this (inches)
AT_JAMB_IN = 2.0
#: a door's frame is no thicker than this (inches): what closes the doorway stands no further from either of its ends
FRAME_IN = 4.0
#: the line that ends a wall is as long as the thinnest wall is thick (inches), and drawn over this share of it
END_IN, END_DRAWN = 3.5, 0.8
#: the doorway is found along a face of its wall, and is in the wall's own line within this (inches)
LINE_IN = 3.0
#: the leaf is drawn at a slant, this far out of its wall's line and out of the line across it, degrees: a leaf drawn square
#: with no swing is also the end of a cross wall, a window's sash or the side of a cabinet, and is left out
OPEN_DEG = (20.0, 75.0)
#: a mark or a size stands this near the leaf it is told of, in leaf lengths
SAID_NEAR = 1.0
#: two ways to hang one leaf are one way when their ends are this near (inches)
ONE_WAY_IN = 2.0


def _ways(o: Dict[str, Any], ppi: float) -> List[Tuple[Any, Any, Any]]:
    """[(hinge, closed end, tip of the open leaf)]: every doorway found at the door that its leaves fit."""
    segs = ([o["way"]] if o.get("way") else []) + list(o.get("doorways") or [])
    leaves, out = o["leaves"], []
    long = sum(lf["len"] for lf in leaves)
    for a, b in segs:
        for h, s in ((a, b), (b, a)):
            if abs(math.dist(h, s) - long) > SAME_IN * ppi:
                continue
            for lf in leaves:
                near, tip = sorted((lf["a"], lf["b"]), key=lambda p: math.dist(p, h))
                rest = [x for x in leaves if x is not lf]
                if math.dist(near, h) <= AT_JAMB_IN * ppi and all(
                        min(math.dist(x["a"], s), math.dist(x["b"], s)) <= AT_JAMB_IN * ppi and abs(x["len"] - lf["len"]) <= SAME_IN * ppi for x in rest):
                    out.append((h, s, tip))
    return out


def _understood(found: Sequence[Dict[str, Any]], marks: Sequence[Sequence[float]]) -> bool:
    """The sheet's lines are understood: the count's own test, a door with a mark printed at it standing for one with its tag."""
    from lib import plan_plan_tags as ppt
    if not found:
        return False
    at = lambda o: any(math.dist(m[:2], o["centre"]) <= (0.5 + SAID_NEAR) * o["leaves"][0]["len"] for m in marks) if o["leaves"] else False      # noqa: E731
    return ppt.understood([dict(o, tags=o.get("tags") or ([{"text": "?"}] if at(o) else [])) for o in found])


def _walls_close_it(f, axis: str, lo: float, hi: float, c: float) -> bool:
    """A wall or a filled shape stands at either end of the doorway, no further off than a door's frame, or the end of the wall
    is drawn there across it (a short return no wall was read for); and a wall that was read stops by one of them at least."""
    from lib import plan_wall_runs as WR
    r, read, at = FRAME_IN * f.ppi, False, [False, False]
    for k, w in enumerate(f.walls):                         # (the walls that were read come first)
        a0, a1, c0, c1 = WR._span(w, axis)
        if not c0 - LINE_IN * f.ppi <= c <= c1 + LINE_IN * f.ppi:
            continue
        read = read or k < len(f.own) and min(abs(a1 - lo), abs(a0 - hi)) <= WR.FRAME_IN * f.ppi
        at = [at[0] or abs(a1 - lo) <= r, at[1] or abs(a0 - hi) <= r]
    # (the doorway's line may be either face of the wall, or its middle)
    b = END_IN * f.ppi
    ends = lambda e: any(f.lines.across(axis, e, c + u * b, c + (u + 1) * b, tol=1.5 * f.ppi) >= END_DRAWN for u in (-1.0, -0.5, 0.0))      # noqa: E731
    return read and all(shut or ends(e) for shut, e in zip(at, (lo, hi)))


def at_their_doorways(found: Sequence[Dict[str, Any]], frames: Sequence[Any], ppi: float, have: Sequence[Dict[str, Any]], glass, labels,
                      marks: Sequence[Sequence[float]] = (), all_marks: Optional[Sequence[Sequence[float]]] = None) -> List[Dict[str, Any]]:
    from lib import plan_wall_runs as WR
    out: List[Dict[str, Any]] = []
    if not _understood(found, marks if all_marks is None else all_marks):
        return out
    for o in found:
        if o.get("unread") or o["sliding"] or o.get("kind") or o.get("elevator") or o.get("removal") or o.get("window") \
                or o["n"] not in (1, 2) or len(o["leaves"]) != o["n"]:
            continue
        got: List[Dict[str, Any]] = []
        for h, s, tip in _ways(o, ppi):
            d = WR._doorway(frames, ppi, h, s, tip, o["leaves"][0]["len"], o["n"], have, out, glass, labels, marks, printed=o.get("width_in"), fits=True)
            if not d or not OPEN_DEG[0] <= d["open_deg"] <= OPEN_DEG[1]:
                continue
            f = min(frames, key=lambda x: abs(x.theta - d["frame_deg"]))
            if not _walls_close_it(f, d["axis"], d["a0"], d["a1"], d["c"]):
                continue
            d["arc"] = False                                  # (no swing was asked for)
            if not any(_same_way(d, g, ppi) for g in got):
                got.append(d)
        if len(got) == 1:
            out.append(got[0])
    return out


def _same_way(a: Dict[str, Any], b: Dict[str, Any], ppi: float) -> bool:
    r = ONE_WAY_IN * ppi
    return a["axis"] == b["axis"] and a["hinge"] == b["hinge"] and a["swing_side"] == b["swing_side"] and abs(a["frame_deg"] - b["frame_deg"]) < 0.5 \
        and abs(a["a0"] - b["a0"]) <= r and abs(a["a1"] - b["a1"]) <= r
