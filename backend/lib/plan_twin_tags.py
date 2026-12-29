"""TWO TAGS OF ONE TYPE STANDING CLOSE TOGETHER: two units, or one.

The picture reader looks at a sheet in overlapping pictures and reads many tags twice, so every read of a tag near another read of
the same tag is one label (lib.plan_symbols.labels_in). Two units standing side by side, each with its tag, came out as one that way.

A second tag is a second unit only when all of it is seen:
  its own print      the whole tag, on paper the first tag's print does not touch (one tag read twice stands on itself)
  its own symbol     a drawn symbol as near to it as the first tag's is to that one, of the same size, and no other tag's

Offices do print one unit's tag twice, one over the other, beside the one symbol: that is one unit, and it stays one. Whatever is not
proven stays one as well, and the count is "at least" as any other.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

Box = Tuple[float, float, float, float]
#: two prints of one tag stand clear of each other by this share of their height
CLEAR = 0.25
#: two symbols of one type differ by no more than this share of their size
SAME_SIZE = 0.05


def _plain(t: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(t).upper())


def _touch(a: Sequence[float], b: Sequence[float], pad: float = 0.0) -> bool:
    return min(a[2], b[2]) + pad > max(a[0], b[0]) and min(a[3], b[3]) + pad > max(a[1], b[1])


def _mid(b: Sequence[float]) -> Tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def prints(reads: Sequence[Any], tag: str) -> List[List[Box]]:
    """the places the whole tag is printed, each with the boxes of the reads of it"""
    out: List[List[Box]] = []
    whole = re.compile(r"\W*" + r"\W*".join(map(re.escape, re.findall(r"[A-Z]+|\d+", str(tag).upper()))) + r"(?![A-Z0-9])")
    for text, _x, _y, b in reads:
        if not whole.match(str(text).upper()) or _plain(text).count(_plain(tag)) != 1:
            continue
        pad = CLEAR * min(b[2] - b[0], b[3] - b[1])
        mine = [p for p in out if any(_touch(b, o, pad) for o in p)]
        out = [p for p in out if not any(p is m for m in mine)] + [[tuple(b)] + [o for m in mine for o in m]]
    return out


def _gap(a: Sequence[float], b: Sequence[float]) -> float:
    return max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3], 0.0)


def _size(b: Sequence[float]) -> Tuple[float, float]:
    return tuple(sorted((b[2] - b[0], b[3] - b[1])))


def extra(labels: Sequence[Tuple[str, float, float]], reads: Sequence[Any],
          symbol: Callable[[Tuple[float, float], Sequence[Box]], Optional[Box]], reach: float) -> List[Tuple[str, float, float]]:
    """The labels to add to `labels`: the second tags that are proven a unit of their own. `symbol(at, boxes)` finds the drawn symbol
    beside a place, never inside `boxes`; `reach`: how near two reads are one label."""
    out: List[Tuple[str, float, float]] = []
    found: Dict[Tuple[float, float], Optional[Box]] = {}
    for tag in sorted({t for t, _x, _y in labels}):
        at = [(x, y) for t, x, y in labels if t == tag]
        there = prints(reads, tag)
        if len(there) < 2:
            continue
        mine = [p for p in there if any(o[0] <= x <= o[2] and o[1] <= y <= o[3] for o in p for x, y in at)]
        rest = [p for p in there if not any(p is m for m in mine)]
        every = [o for p in there for o in p]

        def box_at(c):
            return min(every, key=lambda o: (_mid(o)[0] - c[0]) ** 2 + (_mid(o)[1] - c[1]) ** 2)

        def near(c):
            return [tuple(r[3]) for r in reads if abs(r[1] - c[0]) <= 2 * reach and abs(r[2] - c[1]) <= 2 * reach]

        def drawn(c):
            if c not in found:
                found[c] = symbol(c, near(c))
            return found[c]
        taken = list(at)
        for p in sorted(rest, key=lambda p: (_mid(p[0])[1], _mid(p[0])[0])):
            c = _mid(p[0])
            close = [q for q in taken if abs(q[0] - c[0]) <= reach and abs(q[1] - c[1]) <= reach]
            own = drawn(c)
            if not close or not own:
                continue
            b = box_at(c)
            if all((o := drawn(q)) and not _touch(own, o, 1.0) and all(abs(u - v) <= SAME_SIZE * max(u, v, 1.0) for u, v in zip(_size(own), _size(o)))
                   and _gap(own, b) <= _gap(o, box_at(q)) + min(b[2] - b[0], b[3] - b[1]) for q in close) \
                    and not any(_touch(own, o) for _t, x, y in labels if max(abs(x - c[0]), abs(y - c[1])) <= 8 * reach and (o := drawn((x, y)))):
                taken.append(c)
                out.append((tag, *c))
    return out


def nearest(at: Tuple[float, float], added: Sequence[Tuple[str, float, float]], labels: Sequence[Tuple[str, float, float]], tag: str) -> Callable[[Any], bool]:
    """whether a read belongs to the label at `at`, where a second one of its tag stands close by"""
    if not any(t == tag for t, _x, _y in added):
        return lambda _r: True
    all_ = [(x, y) for t, x, y in labels if t == tag]
    d = lambda r, q: (r[1] - q[0]) ** 2 + (r[2] - q[1]) ** 2  # noqa: E731
    return lambda r: d(r, at) <= min(d(r, q) for q in all_)
