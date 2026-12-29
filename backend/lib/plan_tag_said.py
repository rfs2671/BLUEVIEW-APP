"""WHAT IS SAID ONCE (2026-12-29). Pure: the stored wall rows of one sheet in, the rows with something left to say out.

A TAG ON A WALL THAT HAS ITS TYPE. A leader that crosses a corner and ends in the END of a wall is stored as a tag that names no
wall: it could name either of two. Where that wall carries the same type by a tag of its own, and nothing else is drawn across the
leader's line, both readings say the same: the wall is measured, it has this type, and the tag has nothing left to settle. It was
listed as "a tag that names no wall that was measured", which is not so.

  the wall it ends in   the ONE wall that stands end-on in the tag's own line, within an inch of paper; with one in a second
                        direction it is not known where the leader goes. Where the leader itself is stored, it must end in that wall
  across the line       a wall that runs across between the tag and that end, or goes on past it on both sides, may be the one the
                        tag names: unless it has the same type by its own tag, the tag stays listed

THE FACE OF A WALL AT A COLUMN. Over a column a wall is drawn by its outer face alone. The stretch is listed with its feet as a wall
at a column; the same line was listed again as a wall with one face.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib.plan_walls import EPS_PT, NOT_MEASURED, UNATTACHED_TAG, WALL

CROSSES = "its leader crosses one wall and ends in the end of another"
#: from the middle of a tag to the end of the wall its leader ends in, on paper (points)
REACH_PT = 90.0
#: rounding slack of a stored line (points)
TOL_PT = 1.0
#: a wall broken where another meets it is drawn to within this of that wall's sides (points)
JOINT_PT = 6.0
ONE_FACE, AT_COLUMN = "one face only", "wall at a column"


def _own(p: Dict[str, Any], tag: str) -> bool:
    """The wall has this type by its own tag, and no other tag stands on it."""
    said = {str(t).upper() for t in p.get("tags") or ()}
    return said == {tag.upper()} and str(p.get("wall_type") or tag).upper() == tag.upper()


def _ends_in(at: Sequence[float], walls: Sequence[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], str, float, float]]:
    """The first wall that stands end-on in the tag's line, each way: [(wall, its axis, from, to)] with the stretch between them."""
    out = []
    for axis, i in (("v", 0), ("h", 1)):
        u, w = float(at[i]), float(at[1 - i])
        for way in (-1, 1):
            best = None
            for p in walls:
                r = p["rect"]
                if p.get("axis") != axis or not r[i] - TOL_PT <= u <= r[i + 2] + TOL_PT:
                    continue
                end = r[3 - i] if way < 0 else r[1 - i]
                off = (end - w) * way
                if 0 <= off <= REACH_PT and (best is None or off < best[0]):
                    best = (off, p, end)
            if best:
                out.append((best[1], axis, min(w, best[2]), max(w, best[2])))
    return out


def _across(end: Dict[str, Any], axis: str, u: float, lo: float, hi: float, walls: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The walls that run across the tag's line in lo..hi: over it, or up to both sides of the wall `end` in one band (one wall,
    broken where `end` meets it). A wall that only stops at one side of it is not crossed."""
    i = 0 if axis == "v" else 1
    s, e = end["rect"][i] - JOINT_PT, end["rect"][i + 2] + JOINT_PT
    near = [p for p in walls if p.get("axis") not in (axis, None) and p["rect"][3 - i] >= lo - TOL_PT and p["rect"][1 - i] <= hi + TOL_PT]
    over = [p for p in near if p["rect"][i] + TOL_PT < u < p["rect"][i + 2] - TOL_PT]
    left, right = [p for p in near if s <= p["rect"][i + 2] <= u + TOL_PT], [p for p in near if u - TOL_PT <= p["rect"][i] <= e]
    both = [(a, b) for a in left for b in right if min(a["rect"][3 - i], b["rect"][3 - i]) - max(a["rect"][1 - i], b["rect"][1 - i]) > EPS_PT]
    return over + [p for pair in both for p in pair]


def _leader_ends_in(p: Dict[str, Any], leaders: Sequence[Sequence[float]]) -> bool:
    r = p["rect"]
    return all((abs(q[0] - q[2]) < 0.1 or abs(q[1] - q[3]) < 0.1)
               and r[0] - TOL_PT <= q[2] <= r[2] + TOL_PT and r[1] - TOL_PT <= q[3] <= r[3] + TOL_PT for q in leaders)


def on_its_wall(tag_row: Dict[str, Any], walls: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The measured wall a stored "names no wall" tag stands on, when that wall has the tag's type by its own tag; or None."""
    p = tag_row.get("payload") or {}
    tag, at = str(p.get("tag") or ""), p.get("at") or ()
    if not tag or len(at) != 2 or p.get("names_others") or not str(p.get("why") or "").startswith(CROSSES):
        return None
    ends = _ends_in(at, walls)
    if len(ends) != 1:
        return None
    wall, axis, lo, hi = ends[0]
    if not _own(wall, tag) or (p.get("leaders") and not _leader_ends_in(wall, p["leaders"])):
        return None
    return wall if all(_own(o, tag) for o in _across(wall, axis, float(at[0 if axis == "v" else 1]), lo, hi, walls)) else None


def _face_once(r: Dict[str, Any], columns: Sequence[Sequence[float]], ppi_of) -> Optional[Dict[str, Any]]:
    """The row of one-face lines without those that are the face of a wall listed at a column; None when none is left."""
    p = r["payload"]
    at, ppi = list(p.get("places") or ()), ppi_of(p.get("scale_text"))
    if not columns or not ppi or not at or len(at) != int(p.get("n") or 0):
        return r
    inside = lambda b, c: all(c[k] - 2 * TOL_PT <= b[k] and b[k + 2] <= c[k + 2] + 2 * TOL_PT for k in (0, 1))      # noqa: E731
    left = [b for b in at if not any(inside(b, c) for c in columns)]
    if len(left) == len(at):
        return r
    gone = sum(max(b[2] - b[0], b[3] - b[1]) for b in at if b not in left) / ppi / 12.0
    lf = round(float(p.get("lf") or 0.0) - gone, 2)
    return dict(r, payload=dict(p, places=left, n=len(left), lf=lf)) if left and lf > 0 else None


def once(rows: Sequence[Dict[str, Any]], ppi_of) -> List[Dict[str, Any]]:
    """One sheet's wall rows without a tag that stands on a wall of its type, and without a face listed twice. `ppi_of`: paper points
    per inch of a stored scale."""
    pay = [r.get("payload") or {} for r in rows]
    walls = [p for p in pay if p.get("kind") == WALL and len(p.get("rect") or ()) == 4 and not p.get("quads")]
    columns = [b for p in pay if p.get("kind") == NOT_MEASURED and p.get("what") == AT_COLUMN for b in p.get("places") or ()]
    out = []
    for r, p in zip(rows, pay):
        if p.get("kind") == UNATTACHED_TAG and on_its_wall(r, walls) is not None:
            continue
        if p.get("kind") == NOT_MEASURED and p.get("what") == ONE_FACE:
            r = _face_once(r, columns, ppi_of)
            if r is None:
                continue
        out.append(r)
    return out
