"""ONE BEAM READ TWICE ON THE SLEEVE DRAWING.

The structural reading stores the beams it could prove, and the sleeve drawing reads the beams of the framing plan itself. A beam both have is drawn once,
but no hole may lose its line for that: the outline that stays is grown until it holds BOTH readings, so a hole that either of them puts in the beam is in
it. Where the two readings end more than END_PIECE_IN apart, the notes say so. The same mark once more in line, or across, is another beam and stays one.

    joined(here, readings, reach, ppi)   -> the readings that are no beam of `here`; the outlines of `here` are grown in place, "two_ends" is what to say

Pure: outlines in, outlines out."""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

from lib.plan_scheduled_beams import name_of

#: two readings of one beam that end no further apart than this differ by an end piece: the hook of a bar, the half of a column (inches)
END_PIECE_IN = 12.0
#: the share of the shorter reading that lies along the other one when the two are one beam and not two that follow one another
ALONG = 0.5
#: an outline that stands out by no more than this is the rounding of a stored corner (page points)
ROUNDING_PT = 0.02
#: a stored outline that fills no less than this of its own box is a band, and can be grown as one
BAND = 0.97


def _axis(poly: np.ndarray) -> np.ndarray:
    """(2, 2): along the longest side of an outline, and across it."""
    side = np.roll(poly, -1, 0) - poly
    u = side[int(np.argmax(np.hypot(*side.T)))]
    u = u / (float(np.hypot(*u)) or 1.0)
    return np.array([u, (-u[1], u[0])])


def _span(poly: np.ndarray, ax: np.ndarray) -> np.ndarray:
    """[[from, to] along, [from, to] across]."""
    q = poly @ ax.T
    return np.array([q.min(0), q.max(0)]).T


def _band(poly: np.ndarray) -> bool:
    x, y = poly.T
    s = _span(poly, _axis(poly))
    return abs(float(x @ np.roll(y, -1) - y @ np.roll(x, -1))) / 2 >= BAND * float(np.prod(s[:, 1] - s[:, 0]))


def _one(a: np.ndarray, c: np.ndarray, reach: float) -> bool:
    """Whether two bands, as spans along and across one of them, are one beam."""
    both = min(a[0, 1], c[0, 1]) - max(a[0, 0], c[0, 0])
    return bool(np.abs(a[1] - c[1]).max() <= reach and both > 0 and both >= ALONG * min(a[0, 1] - a[0, 0], c[0, 1] - c[0, 0]))


def _grown(spans: Sequence[np.ndarray], c: np.ndarray) -> List[np.ndarray]:
    """The spans of one beam's stored pieces, in line, made to hold all of `c` between them."""
    out = [s.copy() for s in spans]
    order = sorted(range(len(out)), key=lambda k: (out[k][0, 0], out[k][0, 1]))
    out[order[0]][0, 0] = min(out[order[0]][0, 0], c[0, 0])
    for k, n in zip(order, order[1:]):
        out[k][0, 1] = max(out[k][0, 1], out[n][0, 0])
    last = max(order, key=lambda k: out[k][0, 1])
    out[last][0, 1] = max(out[last][0, 1], c[0, 1])
    for s in out:
        s[1] = min(s[1, 0], c[1, 0]), max(s[1, 1], c[1, 1])
    return out


def joined(here: Sequence[dict], readings: Sequence[Dict[str, Any]], reach: float, ppi: float, covers, said) -> List[Dict[str, Any]]:
    """`here`: the stored beams of the floor ({"tag", "polygon_pt", "tolerance_in"}); `readings`: [{"tag", "polygon_pt", "tolerance_in", "sheet"}].
    `covers(member, outline, reach)`: whether a member stands over an outline; `said(inches)`: a length in words."""
    was = [np.array(m["polygon_pt"], float) for m in here]
    left, met = [], {}                                                    # type: ignore[var-annotated]
    for r in readings:
        poly = np.array(r["polygon_pt"], float)
        ax = _axis(poly)
        c = _span(poly, ax)
        same = [k for k, m in enumerate(here) if r["tag"] and name_of(m.get("tag")) == name_of(r["tag"]) and _one(_span(was[k], ax), c, reach)]
        for k in same:
            met.setdefault(k, []).append(r)
        same = same or [k for k, q in enumerate(was) if covers({"polygon_pt": q}, poly, reach)][:1]
        if not same:
            left.append(r)
            continue
        now = [np.array(here[k]["polygon_pt"], float) for k in same]
        if any(covers({"polygon_pt": q}, poly, ROUNDING_PT) for q in now):
            pass
        elif not all(_band(q) for q in now):                              # no band that could be grown: the reading stays a beam of its own
            left.append(r)
            continue
        else:
            for k, s in zip(same, _grown([_span(q, ax) for q in now], c)):
                (a, b), (p, q) = s
                here[k]["polygon_pt"] = [[round(float(v), 2) for v in np.array(at) @ ax] for at in ((a, p), (b, p), (b, q), (a, q))]
        for k in same:
            here[k]["tolerance_in"] = max((t for t in (here[k].get("tolerance_in"), r.get("tolerance_in")) if t is not None), default=None)
    _tell(here, was, met, ppi, said)
    return left


def _tell(here: Sequence[dict], was: Sequence[np.ndarray], met: Dict[int, List[dict]], ppi: float, said) -> None:
    done = set()
    for k, rs in met.items():
        if k in done:
            continue
        group = {q for q, v in met.items() if any(x is y for x in v for y in rs)}
        done |= group
        reads = [r for r in rs] + [r for q in group for r in met[q] if not any(r is x for x in rs)]
        ax = _axis(was[k])
        ends = [np.array([f(_span(p, ax)[0, i] for p in ps) for i, f in ((0, min), (1, max))]) for ps in ([was[q] for q in group], [np.array(r["polygon_pt"], float) for r in reads])]
        far = float(np.abs(ends[0] - ends[1]).max()) / ppi
        if far > END_PIECE_IN:
            here[k]["two_ends"] = (f"Beam {here[k].get('tag')} of {reads[0].get('sheet')} was read twice, and the two readings end {said(far)} apart. It is drawn to the farther end, and every "
                                   "hole is checked against both. See the framing plan for where it ends.")


__all__ = ["joined", "END_PIECE_IN"]
