"""A schedule mark standing in the same outline as the proven marks of its family is a tag.

lib.plan_tag_symbols reads an outline from its own linework, and misses one when the label's font box is wider than
the outline, when another line or a stacked second tag joins it, or when its curve reads as another shape. Here the
outlines already read for a family are the TEMPLATE: a printed place of a schedule mark is a tag when the same
outline is drawn round it (nearly every point of the template has ink under it), whatever else crosses it."""
from __future__ import annotations

import logging
import math
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

log = logging.getLogger(__name__)

#: ink within this of a template point covers it (points)
NEAR_PT = 0.9
#: this much of the outline must be there, and of each quarter of it
COVER = 0.95
QUARTER = 0.85
#: the outline's centre is looked for this far from the word's (a font box runs past its letters)
SEEK_X, SEEK_Y, STEP = 7.0, 3.0, 0.5
#: an outline must be seen this many times before it is a family's
SEEN_MIN = 2

Point = Tuple[float, float]


def _pieces(d) -> List[List[Point]]:
    """Each straight or curved item of a drawing as points about 0.7pt apart."""
    out = []
    for it in d.get("items") or []:
        if it[0] == "l":
            p, q = it[1], it[2]
            n = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) / 0.7) + 1)
            out.append([(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n) for k in range(n + 1)])
        elif it[0] == "c":
            p0, c1, c2, p3 = it[1], it[2], it[3], it[4]
            n = max(8, int(math.hypot(p3[0] - p0[0], p3[1] - p0[1]) / 0.5) + 1)
            pts = []
            for k in range(n + 1):
                t = k / n
                u = 1 - t
                pts.append(tuple(u ** 3 * p0[i] + 3 * u * u * t * c1[i] + 3 * u * t * t * c2[i] + t ** 3 * p3[i]
                                 for i in (0, 1)))
            out.append(pts)
    return out


class _Ink:
    def __init__(self, drawings):
        from lib import plan_tag_symbols as pts
        self.cells: Dict[Tuple[int, int], List[Point]] = defaultdict(list)
        self.draws = [d for d in drawings if d.get("rect") and pts._is_dark(d.get("colour"))]
        self.small = [d for d in self.draws
                      if max(d["rect"][2] - d["rect"][0], d["rect"][3] - d["rect"][1]) <= pts.MAX_SYMBOL_PT]
        for d in self.draws:
            for piece in _pieces(d):
                for x, y in piece:
                    self.cells[(int(x // 2), int(y // 2))].append((x, y))

    def covered(self, x, y) -> bool:
        i, j = int(x // 2), int(y // 2)
        return any((a - x) ** 2 + (b - y) ** 2 <= NEAR_PT ** 2
                   for di in (-1, 0, 1) for dj in (-1, 0, 1) for a, b in self.cells.get((i + di, j + dj), ()))


def outline_points(ink: _Ink, box: Sequence[float]) -> List[Point]:
    """The outline of a read symbol, about its centre: the ink of the small pieces that reach the box's own edge (the
    label's letters stand inside and reach no edge)."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    out = []
    for d in ink.small:
        r = d["rect"]
        if r[0] < x0 - 0.6 or r[1] < y0 - 0.6 or r[2] > x1 + 0.6 or r[3] > y1 + 0.6:
            continue
        if r[0] > x0 + 0.6 and r[1] > y0 + 0.6 and r[2] < x1 - 0.6 and r[3] < y1 - 0.6:
            continue
        for piece in _pieces(d):
            out += [(x - cx, y - cy) for x, y in piece[::2]]
    return out


def match(ink: _Ink, template: Sequence[Point], x: float, y: float) -> Optional[Point]:
    """The centre near (x, y) at which the template outline is drawn, or None."""
    quarters = defaultdict(list)
    for p in template:
        quarters[(p[0] >= 0, p[1] >= 0)].append(p)
    if len(quarters) < 4:
        return None
    probe = list(template)[::7]
    best = None
    for i in range(int(2 * SEEK_X / STEP) + 1):
        cx = x - SEEK_X + i * STEP
        for j in range(int(2 * SEEK_Y / STEP) + 1):
            cy = y - SEEK_Y + j * STEP
            if sum(ink.covered(cx + a, cy + b) for a, b in probe) < 0.8 * len(probe):
                continue
            score = sum(ink.covered(cx + a, cy + b) for a, b in template) / len(template)
            if score >= COVER and (best is None or score > best[0]) and all(
                    sum(ink.covered(cx + a, cy + b) for a, b in q) >= QUARTER * len(q) for q in quarters.values()):
                best = (score, cx, cy)
    return (best[1], best[2]) if best else None


def _only_in_repeating_columns(mark: str, box: Sequence[float], regions: Sequence[Dict[str, Any]]) -> bool:
    """The place is inside at least one claimed schedule column, and every such column repeats a value."""
    from lib import plan_tag_symbols as pts
    word = (mark,) + tuple(box) + ("ltr",)
    mine = [r for r in regions if pts.in_proven_region(word, [r])]
    return bool(mine) and all(len({c[0] for c in r["cells"]}) < len(r["cells"]) for r in mine)


def extend(pages: Sequence[Any], fams: Dict[str, Dict[str, Any]]) -> Dict[str, int]:
    """Add to each page's tag symbols the places of a family's marks that carry that family's outline. Returns
    {mark: places added}. The page's cached read is replaced by a new dict; nothing else is changed."""
    from lib import plan_openings as po
    from lib import plan_tag_symbols as pts

    # (a bare number is a tag's only in the outline the legend gives it: lib.plan_tag_legend)
    mine = {t: name for name, f in fams.items() for t in [*(f.get("tags") or []), *(
        n for n in f.get("numeric") or [] if (f.get("shapes") or {}).get(n) and "by_legend" in f)]}
    if not mine:
        return {}
    added: Counter = Counter()
    try:
        reads, inks = [], []
        for pg in pages:
            got = po.tag_symbols_of(pg)
            reads.append(got)
            inks.append(None if got["why"] or not got["symbols"] else _Ink(pg.drawings))
        # each family's outlines: (width, height, shape) seen often enough among its own read marks
        seen: Dict[str, Counter] = defaultdict(Counter)
        example: Dict[Tuple[str, Tuple[int, int, str]], List[Point]] = {}
        for got, ink in zip(reads, inks):
            if ink is None:
                continue
            for s in got["symbols"]:
                name = mine.get(s["text"])
                if name is None or s.get("table") or s.get("grid"):
                    continue
                want = (fams[name].get("shapes") or {}).get(s["text"])
                if want and want != s["shape"]:
                    continue
                b = s["box"]
                key = (round(b[2] - b[0]), round(b[3] - b[1]), s["shape"])
                seen[name][key] += 1
                if (name, key) not in example:
                    pt = outline_points(ink, b)
                    if len(pt) >= 24:
                        example[(name, key)] = pt
        for pg, got, ink in zip(pages, reads, inks):
            if got["why"]:
                continue
            ink = ink or _Ink(pg.drawings)
            boxes, _note = pts.word_frame(pg)
            if boxes is None:
                continue
            regions = None
            extra: List[Dict[str, Any]] = []
            places = pts.printed_places(pg, sorted(mine), tables=True)
            for t, ws in places.items():
                name = mine.get(t)
                if name is None:
                    continue
                family = sorted(((n, k) for k, n in seen[name].items() if n >= SEEN_MIN and (name, k) in example),
                                reverse=True)
                if not family:
                    continue
                main = family[0][1][2]
                want = (fams[name].get("shapes") or {}).get(t) or main
                for x, y in ws:
                    here = [s for s in got["symbols"] if s["text"] == t
                            and s["box"][0] - 3 <= x <= s["box"][2] + 3 and s["box"][1] - 3 <= y <= s["box"][3] + 3]
                    drawn = [s for s in here if s["shape"] == want]
                    if drawn:
                        # in its family's outline, and held back only by a "column" that repeats a value: a
                        # schedule's mark column lists each mark once, so that is linework on the plan
                        held = [s for s in drawn if s.get("table") and not s.get("grid")]
                        if held and len(held) == len(drawn):
                            if regions is None:
                                regions = pts.proven_schedule_regions(pg)
                            if _only_in_repeating_columns(t, held[0]["box"], regions):
                                extra.append(dict(held[0], table=False, family_outline=True))
                                added[t] += 1
                        continue
                    for _n, key in family:
                        if key[2] != want:              # (a family's letters in a second outline are another thing's)
                            continue
                        at = match(ink, example[(name, key)], x, y)
                        if at is None:
                            continue
                        w, h = key[0] / 2, key[1] / 2
                        box = (at[0] - w, at[1] - h, at[0] + w, at[1] + h)
                        if any(e["text"] == t and math.hypot(e["x"] - at[0], e["y"] - at[1]) < 3 for e in extra):
                            break
                        if regions is None:
                            regions = pts.proven_schedule_regions(pg)
                        extra.append({"text": t, "x": at[0], "y": at[1], "box": box, "shape": want,
                                      "table": pts.in_proven_region((t,) + box + ("ltr",), regions),
                                      "family_outline": True})
                        added[t] += 1
                        break
            if extra:
                kept = [s for s in got["symbols"] if not any(
                    s["text"] == e["text"] and (math.hypot(s["x"] - e["x"], s["y"] - e["y"]) < 8
                                                 or (s["box"][0] <= e["x"] <= s["box"][2] and s["box"][1] <= e["y"] <= s["box"][3]))
                    for e in extra)]
                pg._tag_symbols_cache = dict(got, symbols=kept + extra)
    except Exception as e:                      # a second look never sinks the proof
        log.exception("family outlines not read: %r", e)
    return dict(added)


def fold_pairs(page, recs: Dict[str, List[Dict[str, Any]]], fams: Dict[str, Dict[str, Any]],
               table: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
    """ONE DOUBLE DOOR TAGGED OVER EACH LEAF IS ONE DOOR. Where two tags of one door mark stand on a drawn pair of
    swung leaves and the schedule's width is the two leaves together, the second tag's row is dropped. Anything else
    is left as read."""
    rows = [(name, r) for name, rl in recs.items() if fams.get(name, {}).get("kind") == "door"
            for r in rl if r.get("tag") and r.get("label_at")]
    counts: Dict[str, int] = defaultdict(int)
    for name, r in rows:
        if (fams[name].get("widths") or {}).get(r["tag"]):
            counts[r["tag"]] += 1
    if not any(n > 1 for n in counts.values()):
        return
    from lib import plan_door_leaves as dl
    from lib import plan_tag_symbols as pts
    boxes, _note = pts.word_frame(page)
    ppi = dl.page_scale(page, boxes) if boxes else None
    if not ppi:
        return
    found = dl.openings(page, boxes, ppi)
    dl.claim(found, [{"text": r["tag"], "x": r["label_at"][0], "y": r["label_at"][1], "row": r, "family": n}
                  for n, r in rows], ppi)
    for o in found:
        if o["n"] != 2 or len(o["tags"]) != 2 or o["tags"][0]["text"] != o["tags"][1]["text"] \
                or not all(lf.get("hinge") for lf in o["leaves"]):
            continue
        t, name = o["tags"][0]["text"], o["tags"][0]["family"]
        width = (fams[name].get("widths") or {}).get(t)
        if width and abs(width - 2 * o["drawn_in"]) <= 2 * dl.WIDTH_TOL_IN:
            second = o["tags"][1]["row"]
            recs[name] = [r for r in recs[name] if r is not second]
            if table and t in table:            # the census line says the same number as the rows
                table[t]["counted"] -= 1
                table[t]["paired"] = table[t].get("paired", 0) + 1
