"""A TAG THAT IS THE END OF A LONGER ONE ("HP-1" and "PTHP-1"): WHICH OF THE TWO STANDS AT A PLACE.

Where tags are read off the picture, "PTHP-1" with its first letters lost is "HP-1". Three things can stand at such a place, and
only evidence at that very place says which:

  the short tag, whole            it is counted as itself
  a second look at a longer tag   the longer tag is located there already: the place is counted once, as the longer tag
  a longer tag that was cut       nothing located the longer tag there: the place is one of the longer tag's

TWO KINDS OF EVIDENCE.
  at_reading()  the print itself, looked at once more while the drawings are read (`payload.tag_end`): blank paper before the first
                letter proves the short tag whole; the longer tag read there proves it cut.
  settle()      that, and for a reading made before it: what is stored of the place. A second look stands on the longer tag's own
                print and points at the same symbol. A cut one has the longer tag's rating printed with it AND the longer tag's symbol
                beside it, and neither the rating nor the symbol the short tag has where no longer tag stands on the sheet.

Anything less settles nothing: the place stays in doubt and lib.plan_search._cut_short says so. Pure over rows; at_reading() opens
the sheets that carry such a tag.
"""
from __future__ import annotations

import logging
import re
from collections import Counter
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

log = logging.getLogger(__name__)

WHOLE = "whole"
#: this many places of a tag have to agree on its rating and its symbol before they say what the tag looks like
LIKE_MIN = 3
SHORT_MIN = 2
#: two drawn symbols of one type differ by no more than this share of their size, two types by at least OTHER_SIZE
SAME_SIZE, OTHER_SIZE = 0.03, 0.10
#: blank paper before a tag's first letter, in letter heights: letters of one word stand far closer
BLANK = 0.7
#: the print is read again from this far before the tag and this far over and under it (in letter heights: the picture reader breaks
#: a line up in a picture no higher than the line), and a reading looks at this many places
BEFORE, ROUND, MOST = 5.0, 2.0, 300

Box = Sequence[float]


def _p(r: Dict[str, Any]) -> Dict[str, Any]:
    return r.get("payload") if isinstance(r.get("payload"), dict) else {}


def _mechanical(r: Dict[str, Any]) -> bool:
    return bool(r.get("glyph_status") == "resolved" and r.get("label") and _p(r).get("kind") != "opening"
                and re.match(r"[A-Z]", str(r["label"])))


def longer_of(tag: Any, tags: Iterable[Any]) -> List[str]:
    return sorted({str(x) for x in tags if str(x) != str(tag) and str(x).endswith(str(tag))})


def _ratings(r: Dict[str, Any]) -> set:
    """the figures printed with the tag ("(0.75-TON)"), the tag's own number left out"""
    said = str(r.get("quote") or "").upper().replace(str(r["label"]).upper(), " ")
    return {m.lstrip("0") or "0" for m in re.findall(r"\d+\.\d+|\d{2,}", said)}


def _size(r: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    b = _p(r).get("symbol_bbox")
    return tuple(sorted((abs(b[2] - b[0]), abs(b[3] - b[1])))) if b else None


def _same(a: Tuple[float, float], b: Tuple[float, float], share: float) -> bool:
    return all(abs(x - y) <= share * max(x, y, 1.0) for x, y in zip(a, b))


def _look(rows: Sequence[Dict[str, Any]], least: int) -> Tuple[Optional[str], Optional[Tuple[float, float]]]:
    """(the rating, the symbol's size) most places of a tag have, each None where they do not agree"""
    said = Counter(v for r in rows for v in _ratings(r)).most_common(1)
    rating = said[0][0] if said and said[0][1] >= least and said[0][1] * 2 > len(rows) else None
    sizes = [s for s in map(_size, rows) if s]
    size = max(sizes, key=lambda s: sum(_same(s, o, SAME_SIZE) for o in sizes), default=None)
    n = sum(_same(size, o, SAME_SIZE) for o in sizes) if size else 0
    return rating, size if n >= least and n * 2 > len(rows) else None


def _second_look(r: Dict[str, Any], x: Dict[str, Any]) -> bool:
    """`r` stands on the print of `x` (one line each, from the middle of it to its end) and points at the same drawn symbol"""
    a, b, sa, sb = r.get("bbox"), x.get("bbox"), _p(r).get("symbol_bbox"), _p(x).get("symbol_bbox")
    if not (a and b and sa and sb) or any(abs(u - v) > 1.0 for u, v in zip(sa, sb)):
        return False
    plain = lambda t: re.sub(r"\s", "", str(t or "").upper())  # noqa: E731
    if plain(r.get("quote")) != str(r["label"]) or plain(x.get("quote")) != str(x["label"]):
        return False
    h, w = a[3] - a[1], b[2] - b[0]
    level = abs((a[1] + a[3]) - (b[1] + b[3])) <= 0.7 * h and max(h, b[3] - b[1]) <= 1.3 * max(0.1, min(h, b[3] - b[1]))
    return level and a[0] > b[0] + 0.1 * w and b[2] - 0.25 * w <= a[2] <= b[2] + 0.4 * w


def _near(r: Dict[str, Any], x: Dict[str, Any]) -> bool:
    """the longer tag is located at this place already: the same symbol, or its label within one label's reach"""
    sa, sb = _p(r).get("symbol_bbox"), _p(x).get("symbol_bbox")
    if sa and sb and all(abs(u - v) <= 1.0 for u, v in zip(sa, sb)):
        return True
    a, b = r.get("bbox"), x.get("bbox")
    return not a or not b or (min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1]))


def _sheet(r: Dict[str, Any]) -> Tuple[str, str]:
    return str(r.get("page_id")), str(_p(r).get("track"))


def settle(rows: Sequence[Dict[str, Any]]) -> Dict[int, Tuple[str, Optional[str]]]:
    """{id(row): (WHOLE, None) | ("again", X) a second look at an X that is located | ("cut", X) an X nothing located}; a row that
    is in doubt, or in none, is not in it."""
    rows = [r for r in rows if _mechanical(r)]
    tags = {str(r["label"]) for r in rows}
    on: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in rows:
        on.setdefault(_sheet(r), []).append(r)
    out: Dict[int, Tuple[str, Optional[str]]] = {}
    looks: Dict[str, Tuple[Any, Any]] = {}
    for r in rows:
        t = str(r["label"])
        ink = _p(r).get("tag_end")
        longer = longer_of(t, tags | ({str(ink)} if ink and ink != WHOLE else set()))
        if not longer:
            continue
        here = on[_sheet(r)]
        if ink == WHOLE or _p(r).get("in_text"):
            out[id(r)] = (WHOLE, None)
            continue
        if ink in longer:
            there = any(str(x["label"]) == ink and _near(r, x) for x in here)
            out[id(r)] = ("again" if there else "cut", str(ink))
            continue
        again = {str(x["label"]) for x in here if str(x["label"]) in longer and _second_look(r, x)}
        if len(again) == 1:
            out[id(r)] = ("again", again.pop())
            continue
        beside = {x: [o for o in here if str(o["label"]) == x] for x in longer}
        beside = {x: os for x, os in beside.items() if os}
        if len(beside) != 1:
            continue
        (x, os), size, said = next(iter(beside.items())), _size(r), _ratings(r)
        if t not in looks:
            looks[t] = _look([o for o in rows if str(o["label"]) == t and not any(str(q["label"]) in longer for q in on[_sheet(o)])], SHORT_MIN)
        (xr, xs), (tr, ts) = _look(os, LIKE_MIN), looks[t]
        if not (size and xr and xs and tr and ts) or xr == tr or _same(xs, ts, OTHER_SIZE):
            continue                                     # the two tags do not look apart, or nothing shows how one of them looks
        if xr in said and tr not in said and _same(size, xs, SAME_SIZE) and not any(_near(r, o) for o in os):
            out[id(r)] = ("cut", x)
        elif tr in said and xr not in said and _same(size, ts, SAME_SIZE):
            out[id(r)] = (WHOLE, None)
    return out


def corrected(located: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]], family: str, tags: Sequence[str],
              settled: Dict[int, Tuple[str, Optional[str]]]) -> List[Dict[str, Any]]:
    """A family's located rows with each settled place under the tag that stands there: a second look is left out, and a cut tag is
    one of the longer tag's (once, however many schedules the short one was read under)."""
    if not settled:
        return list(located)
    out = [r for r in located if settled.get(id(r), (WHOLE, None))[0] == WHOLE]
    seen = set()
    for r in rows:
        what, x = settled.get(id(r), (WHOLE, None))
        at = (*_sheet(r), *(round(float(v)) for v in _p(r).get("label_at") or r.get("bbox") or ()))
        if what != "cut" or x not in tags or at in seen:
            continue
        seen.add(at)
        p = {k: v for k, v in _p(r).items() if k not in ("tag_printed", "in_text", "tag_end")}
        out.append(dict(r, label=x, payload=dict(p, family=family, read_as=str(r["label"]))))
    return out


# ── while the drawings are read: the print itself ──────────────────────────

def _line_of(reads: Sequence[Any], r: Dict[str, Any]) -> Optional[Box]:
    """the box of the picture's own read that begins with the tag, at the row's place"""
    at, tag = _p(r).get("label_at"), re.sub(r"[^A-Z0-9]", "", str(r["label"]))
    got = [q for q in reads if at and re.sub(r"[^A-Z0-9]", "", str(q[0]).upper()).startswith(tag)
           and abs(q[1] - at[0]) <= 36.0 and abs(q[2] - at[1]) <= 36.0]
    best = min(got, key=lambda q: abs(q[1] - at[0]) + abs(q[2] - at[1]), default=None)
    return best[3] if best else None


def look(page: Any, box: Box, tag: str, longer: Sequence[str], read: Callable[[bytes], Sequence[Any]]) -> Optional[str]:
    """WHOLE, the longer tag that is printed there, or None: `box` is the line of print the picture reader took for `tag`."""
    import io
    import numpy as np
    x0, y0, x1, y1 = (float(v) for v in box)
    h = y1 - y0
    if h <= 0 or x1 - x0 < 1.2 * h:
        return None                                      # written up the sheet: nothing is said of it
    clip = (max(0.0, x0 - BEFORE * h), max(0.0, y0 - ROUND * h), min(page.width, x1 + ROUND * h), min(page.height, y1 + ROUND * h))
    img = page.render(clip, 400)
    k = img.width / (clip[2] - clip[0])
    # ANY MARK IS INK HERE, a light background line too: a tag drawn in grey must not lose its first letters to a threshold
    inner = (np.asarray(img.convert("L")) < 215)[int((y0 - clip[1] + 0.1 * h) * k):int((y1 - clip[1] - 0.1 * h) * k)].any(axis=0)
    a, room = (x0 - clip[0]) * k, int(BLANK * h * k)
    for s in np.flatnonzero(inner):
        if a - 0.15 * h * k <= s <= a + 0.35 * h * k and s >= room and not inner[s - room:s].any():
            return WHOLE                                 # blank paper, and then the tag's first letter
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    plain = lambda t: re.sub(r"[^A-Z0-9]", "", str(t).upper())  # noqa: E731
    mid = (x0 + x1) / 2
    found = set()
    for q in read(buf.getvalue()) or ():
        left, right, level = clip[0] + q[3][0] / k, clip[0] + q[3][2] / k, clip[1] + (q[3][1] + q[3][3]) / 2 / k
        for x in longer:
            if plain(q[2]).startswith(plain(x)) and left < x0 - 0.2 * h and left <= mid <= right and abs(level - (y0 + y1) / 2) <= 0.5 * h:
                found.add(x)
    best = max(found, key=len, default=None)
    return best if best and all(best.endswith(f) for f in found) else None


def at_reading(rows: Sequence[Dict[str, Any]], reads_of: Dict[Any, Any], pages: Iterable[Dict[str, Any]], tags: Iterable[str],
               open_page: Callable[[Dict[str, Any]], Any], read: Optional[Callable[[bytes], Sequence[Any]]] = None) -> int:
    """payload["tag_end"] on every located row whose tag is the end of a longer one of the set's schedules, where the print says
    which it is. `reads_of`: {page id: the sheet's reads}. How many were settled."""
    if read is None:
        from lib.plan_takeoff import _read as read
    key = lambda p: p.get("page_id") or (p.get("file_id"), p.get("page_number"))  # noqa: E731
    by = {key(p): p for p in pages}
    tags, done, n = set(map(str, tags)), {}, 0
    for r in rows:
        if not _mechanical(r):
            continue
        longer = longer_of(r["label"], tags)
        if not longer or key(r) not in by:
            continue
        box = _line_of(reads_of.get(key(r)) or (), r)
        at = (key(r), str(r["label"]), tuple(round(v) for v in box) if box else None)
        if not box or (at not in done and len(done) >= MOST):
            continue
        if at not in done:
            try:
                done[at] = look(open_page(by[key(r)]), box, str(r["label"]), longer, read)
            except Exception as e:                       # one place that cannot be looked at stays in doubt, and costs nothing else
                log.warning("the print of %s on %s was not looked at: %r", r["label"], r.get("sheet_number"), e)
                done[at] = None
        if done[at]:
            r["payload"]["tag_end"] = done[at]
            n += 1
    return n
