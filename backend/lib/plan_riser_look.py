"""THE PIECE OF A RISER DIAGRAM A QUESTION IS ABOUT: the lines and words round a size that stands in the corner of a riser and its branch, kept by the reading
so that the person who is asked sees the place, and no drawing is opened for it.

    keep(page, reading)            puts "looks" into a reading of lib.plan_riser_sizes.read, one for each such size
    of(readings, sheet, at)        the kept piece for one size; None for a set that was read before pieces were kept
    page(look, words, draft)       the picture: the size in a red box, the riser drawn over in blue, both named

Pure but for the opened page `keep` is given."""
from __future__ import annotations

import base64
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_riser_tags as RT

#: how far the piece goes to each side and up and down, in heights of the size's own lettering, and never less than so many points
WIDE, HIGH, LEAST_PT = 20.0, 12.0, 70.0
#: a set asks one question of this sort: from here on more pieces would only take room
MOST = 80
#: more points than this in one piece is a hatch or a picture: it is left out, and the question stands without its picture
MOST_POINTS = 30000
RED, BLUE, INK, GREY, PAPER = (0.80, 0.05, 0.08), (0.05, 0.32, 0.78), (0.10, 0.12, 0.16), (0.42, 0.42, 0.42), (1.0, 1.0, 1.0)


def _clip(p, q, box) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """The part of a stroke inside a box."""
    t0, t1 = 0.0, 1.0
    dx, dy = q[0] - p[0], q[1] - p[1]
    for d, a, lo, hi in ((dx, p[0], box[0], box[2]), (dy, p[1], box[1], box[3])):
        if abs(d) < 1e-9:
            if not lo <= a <= hi:
                return None
            continue
        u, v = sorted(((lo - a) / d, (hi - a) / d))
        t0, t1 = max(t0, u), min(t1, v)
        if t0 >= t1:
            return None
    return (p[0] + t0 * dx, p[1] + t0 * dy), (p[0] + t1 * dx, p[1] + t1 * dy)


def _cut(runs: Iterable[Sequence[Tuple[float, float]]], box) -> List[List[Tuple[float, float]]]:
    """The lines inside a box, moved so that its corner is zero."""
    out: List[List[Tuple[float, float]]] = []
    for r in runs:
        run: List[Tuple[float, float]] = []
        for p, q in zip(r, r[1:]):
            got = _clip(p, q, box)
            if got is None:
                run = []
                continue
            a, b = ((x - box[0], y - box[1]) for x, y in got)
            if run and abs(run[-1][0] - a[0]) < 1e-6 and abs(run[-1][1] - a[1]) < 1e-6:
                run.append(b)
            else:
                run = [a, b]
                out.append(run)
    return out


def keep(page, reading: Dict[str, Any]) -> None:
    """The pieces of one riser sheet, for its sizes in a corner. A sheet without one is left as it is."""
    from lib import plan_sleeve_under as U
    asked, seen = [], set()
    for d in reading.get("diagrams") or ():
        for q in d["risers"]:
            for z in q["doubt"]:
                at = tuple(z["at"])
                if z.get("corner") and z.get("pipe") and (q["tag"], at) not in seen and len(asked) < MOST:
                    seen.add((q["tag"], at))
                    asked.append((q, z))
    if not asked:
        return
    drawn = [(d["rect"], d) for d in page.drawings if d.get("rect")]
    words = list(page.directed_word_boxes)
    out = []
    for q, z in asked:
        x0, y0, x1, y1 = z["at"]
        x, lo, hi = z["pipe"]
        h = min(x1 - x0, y1 - y0)
        cx, cy = (min(x0, x) + max(x1, x)) / 2, (y0 + y1) / 2
        w, t = max(WIDE * h, LEAST_PT), max(HIGH * h, 0.6 * LEAST_PT)
        box = (max(cx - w, 0.0), max(cy - t, 0.0), min(cx + w, page.width), min(cy + t, page.height))
        near = [d for r, d in drawn if r[0] <= box[2] and r[2] >= box[0] and r[1] <= box[3] and r[3] >= box[1]]
        lines = _cut(U._runs(near), box)
        if not lines or sum(map(len, lines)) > MOST_POINTS:
            continue
        said = [[str(b[0]), *(round(v - o, 1) for v, o in zip(b[1:5], (box[0], box[1], box[0], box[1]))), str(b[5])] for b in words
                if box[0] <= b[1] and b[3] <= box[2] and box[1] <= b[2] and b[4] <= box[3] and str(b[0]).strip()]
        out.append({"tag": q["tag"], "at": list(z["at"]), "size": z["text"], "wide": round(box[2] - box[0], 1), "high": round(box[3] - box[1], 1),
                    "mark": [round(x0 - box[0], 1), round(y0 - box[1], 1), round(x1 - box[0], 1), round(y1 - box[1], 1)],
                    "pipe": [round(x - box[0], 1), round(max(lo, box[1]) - box[1], 1), round(min(hi, box[3]) - box[1], 1)],
                    "lines": base64.b64encode(U.pack(lines)).decode("ascii"), "words": said})
    if out:
        reading["looks"] = out


def of(readings: Optional[Iterable[dict]], sheet: Any, tag: Any, at: Any) -> Optional[Dict[str, Any]]:
    """The kept piece round a size: the sheet, the riser and the place must all be the question's own."""
    if not at:
        return None
    for r in readings or ():
        if str(r.get("sheet")) == str(sheet):
            for k in r.get("looks") or ():
                if RT.same(k["tag"], tag) and list(k["at"]) == list(at):
                    return dict(k, sheet=str(sheet))
    return None


def page(look: Dict[str, Any], draft: str):
    """The picture of one piece."""
    from lib import plan_sleeve_under as U
    from lib.plan_sleeve_pdf import Page, width
    k = 1000.0 / look["wide"]
    top, foot = 34.0, 62.0
    p = Page(1000.0, look["high"] * k + top + foot)
    at = lambda x, y: (x * k, top + y * k)                                               # noqa: E731
    p.clip(0, top, p.w, p.h - foot)
    pts, ends = U.unpack(base64.b64decode(look["lines"]))
    x, lo, hi = look["pipe"]
    p.line([at(x, lo), at(x, hi)], (0.62, 0.78, 1.0), 13.0)                              # under the diagram's own lines, so that they stay to be read
    p.lines([q * k + np.array([0.0, top]) for q in np.split(pts, ends[:-1]) if len(q) > 1], INK, 1.1)
    for t, x0, y0, x1, y1, way in look["words"]:
        up = way == "btt"
        long, tall = ((y1 - y0), (x1 - x0)) if up else ((x1 - x0), (y1 - y0))
        size = min(0.95 * tall, long / max(width(t, 1.0), 1e-6)) * k
        p.text(*(at(x1, y1) if up else at(x0, y1 - 0.12 * tall)), t, size, INK, angle=90.0 if up else 0.0)
    a, b, c, d = look["mark"]
    p.rect(*at(a - 2.0, b - 2.0), *at(c + 2.0, d + 2.0), None, RED, 3.2)
    p.unclip()
    p.rect(0, 0, p.w, top - 6, RED)
    p.text(p.w / 2, 20, draft, 15, PAPER, bold=True, anchor="middle")
    y = p.h - foot + 8
    p.line([(0, y - 6), (p.w, y - 6)], GREY, 0.8)
    p.rect(14, y + 2, 38, y + 18, None, RED, 3.0)
    p.text(48, y + 16, f"Red box: the size we ask about, {look['size']}", 16, INK, bold=True)
    p.line([(14, y + 38), (38, y + 38)], (0.62, 0.78, 1.0), 13.0)
    p.text(48, y + 43, f"Blue: riser {look['tag']} on {look['sheet']}", 16, BLUE, bold=True)
    return p


__all__ = ["keep", "of", "page"]
