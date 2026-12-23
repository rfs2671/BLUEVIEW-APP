"""A PRINTED PLACE THAT IS NOT A TAG, PROVEN - excused without a question (ruling 2026-12-23).

The census (lib.plan_openings.layered_census) takes every printed place of a scheduled mark. A place nothing counted is
asked about, unless TWO INDEPENDENT FACTS prove it is not a tag. The closed list:

  legend   the whole text beside it is a legend entry, or it stands under a LEGEND heading,
           AND no door or window is drawn there;
  other    its outline differs from the shape this family's read tags are drawn in,
           AND no opening is drawn within the reach the family's read tags have to theirs,
           OR AND the legend of the same set names that outline as another kind of tag (WALL TAG, ROOM TAG);
  table    it stands in a ruled table or a row of 3 or more aligned columns,
           AND no outline of the family's shape is round it,
           AND no door or window is drawn there;
  note     it is part of a longer line of words (or one letter of a longer word),
           AND no outline of the family's shape is round it,
           AND no door or window is drawn there.

One fact alone asks. A family whose shape is not learned is asked (legend excepted: its second fact is not the shape).
On a plan with no door and window layers the app cannot see that no opening is drawn, so nothing is excused there. An excused place is named with its picture and a person can say it IS a door or window (lib.plan_sheet_check)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

from lib import plan_openings as op

LEGEND_HEADING = re.compile(r"(?i)^LEGENDS?:?$")
ROOM_WORD = re.compile(r"(?i)^(?:ROOM|AREA|LIVING|KITCHEN|BEDROOM|BATH|CORRIDOR|LOBBY|CLOSET|OFFICE|DINING|HALL|STAIR)$")


def openings_drawn(page) -> Optional[List[Any]]:
    """Every segment of door and window ink, or None on a page whose openings cannot be told from its other lines."""
    if not op.is_layered(page):
        return None
    from lib.plan_sheet import symbol_objects
    segs = []
    for o in symbol_objects(page):
        layer = o.get("layer") or ""
        if not (op._symbol_kind(layer) and o.get("points")) or op.is_removal_layer(layer) or op.IDEN_LAYER.search(layer):
            continue
        pts = [tuple(p) for p in o["points"]]
        segs += list(zip(pts, pts[1:])) or [(pts[0], pts[0])]
    return segs or None


def _dist(x: float, y: float, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    k = 0.0 if not n else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / n))
    return ((x - a[0] - k * dx) ** 2 + (y - a[1] - k * dy) ** 2) ** 0.5


def no_opening(segs, x: float, y: float, reach: Optional[float]) -> bool:
    return segs is not None and reach is not None and all(_dist(x, y, a, b) > reach for a, b in segs)


def reaches(gots: Sequence[Dict[str, Any]]) -> Dict[str, float]:
    """{family: the farthest one of its read tags stands from its own door or window}, over every plan."""
    out: Dict[str, float] = {}
    for got in gots:
        if got.get("tag_symbols"):                      # no layers: a record's symbol is the tag itself, not an opening
            continue
        for fam, recs in (got.get("records") or {}).items():
            for r in recs:
                b, at = r.get("symbol_bbox"), r.get("label_at")
                if r.get("tag") and b and at:
                    d = op._dist_to_box(at[0], at[1], b)
                    out[fam] = max(d, out.get(fam, 0.0))
    return {f: round(d + 6.0, 2) for f, d in out.items()}


def _line(words, x: float, y: float) -> List[Any]:
    """the words of the text line through (x, y): neighbours on its baseline no farther apart than a letter's height"""
    row = sorted((w for w in words if abs((w[2] + w[4]) / 2 - y) <= 3), key=lambda w: w[1])
    at = next((i for i, w in enumerate(row) if w[1] - 2 <= x <= w[3] + 2), None)
    if at is None:
        return []
    near = lambda a, b: b[1] - a[3] <= max(a[4] - a[2], b[4] - b[2])
    i = j = at
    while i > 0 and near(row[i - 1], row[i]):
        i -= 1
    while j + 1 < len(row) and near(row[j], row[j + 1]):
        j += 1
    return row[i:j + 1]


def _in_table(page, words, x: float, y: float) -> bool:
    from lib import plan_tag_symbols as pts
    if pts.in_proven_region(("", x, y, x, y, "ltr"), pts.proven_schedule_regions(page)):
        return True
    rows: Dict[int, List[Any]] = {}
    for w in words:
        if abs((w[2] + w[4]) / 2 - y) <= 45:
            rows.setdefault(round((w[2] + w[4]) / 4), []).append(w)
    mine = min(rows.values(), key=lambda r: abs((r[0][2] + r[0][4]) / 2 - y), default=[])
    here = next((w for w in mine if w[1] - 2 <= x <= w[3] + 2), None)
    if here is None:
        return False
    cols = lambda r: [w[1] for i, w in enumerate(sorted(r, key=lambda w: w[1]))
                      if i == 0 or w[1] - sorted(r, key=lambda w: w[1])[i - 1][3] > 6]
    a = cols(mine)
    if len(a) < 3 or not any(abs(c - here[1]) <= 3 for c in a):
        return False
    return any(r is not mine and sum(any(abs(c - d) <= 3 for d in cols(r)) for c in a) >= 3 for r in rows.values())


def _legend(page, words, x: float, y: float, listed) -> bool:
    if op._is_legend_key(page, x, y):
        return True
    if any(l["box"][0] - 3 <= x <= l["box"][2] + 3 and l["box"][1] - 3 <= y <= l["box"][3] + 3 for l in listed):
        return True
    return any(LEGEND_HEADING.match(str(w[0])) and 0 < y - w[4] <= 220 and w[1] - 60 <= x <= w[3] + 60 for w in words)


def _without_leader(page, x: float, y: float) -> Optional[Dict[str, Any]]:
    """the outline round (x, y) of a legend sample drawn with its leader: the strokes that end nowhere taken off"""
    for d in page.drawings:
        r = d.get("rect")
        if not r or not (r[0] <= x <= r[2] and r[1] <= y <= r[3]) or max(r[2] - r[0], r[3] - r[1]) > 60:
            continue
        items = [it for it in d.get("items") or [] if it]
        if any(it[0] != "l" for it in items):
            continue
        while True:
            ends: Dict[Any, int] = {}
            for it in items:
                for p in it[1:3]:
                    k = (round(p[0]), round(p[1]))
                    ends[k] = ends.get(k, 0) + 1
            kept = [it for it in items if all(ends[(round(p[0]), round(p[1]))] > 1 for p in it[1:3])]
            if len(kept) == len(items):
                break
            items = kept
        pts = [p for it in items for p in it[1:3]]
        if len(items) >= 3:
            o = op._outline_of(dict(d, items=items, rect=(min(p[0] for p in pts), min(p[1] for p in pts),
                                                          max(p[0] for p in pts), max(p[1] for p in pts))))
            if o:
                return o
    return None


def legend_tags(page) -> List[Dict[str, Any]]:
    """[{"kind", "shape"}] of the page's tag legend: a sample mark inside its outline, then "<kind> TAG" on its line"""
    words = op._words_of(page)
    out = []
    for w in words:
        if str(w[0]).upper() not in ("TAG", "TAGS"):
            continue
        row = sorted((v for v in words if abs((v[2] + v[4]) / 2 - (w[2] + w[4]) / 2) <= 4 and v[3] <= w[1] + 1), key=lambda v: v[1])
        if len(row) < 2 or str(row[-1][0]).upper() not in op.LEGEND_KINDS:
            continue
        kind, sample = str(row[-1][0]).upper().rstrip("S"), row[-2]
        if w[1] - row[-1][3] > op.LEGEND_GAP_PT or row[-1][1] - sample[3] > op.LEGEND_GAP_PT + 12.0:
            continue
        cx, cy = (sample[1] + sample[3]) / 2, (sample[2] + sample[4]) / 2
        o = op.outline_round(page, cx, cy, str(sample[0])) or _without_leader(page, cx, cy)
        if o:
            out.append({"kind": kind, "shape": o["shape"]})
    return out


def _drawn_like(a, b) -> bool:
    """the same outline at a legend's own size: a key is often drawn smaller or larger than the tags on the plan"""
    k = a["long"] / b["long"] if b.get("long") else 0.0
    return 0.6 <= k <= 1.67 and op.same_shape(a, dict(b, long=b["long"] * k, short=b["short"] * k))


def another_kind(o, tagged) -> Optional[str]:
    """the other kind of tag the set's legend draws in this outline's shape, or None (also when it draws doors or windows so)"""
    kinds = {t["kind"] for t in tagged if o and _drawn_like(o["shape"], t["shape"])}
    return sorted(kinds)[0] if kinds and not kinds & {"DOOR", "WINDOW"} else None


def family_shaped(o, mine) -> bool:
    """an outline of the family's tag shape is round the place"""
    return bool(o) and any(op.same_shape(o["shape"], s["shape"]) for s in mine)


def longer_line(line, x: float) -> bool:
    """three words or more, one of the others a word and not only figures"""
    return len(line) >= 3 and any(re.search(r"[A-Za-z]{2}", str(w[0])) and not (w[1] - 2 <= x <= w[3] + 2) for w in line)


def proof(page, t: str, x: float, y: float, family: str, shapes, reach: Optional[float], segs, words,
          listed=(), own_reach: float = 70.0, marks=(), tagged=()) -> Optional[Dict[str, str]]:
    """{"kind", "why"} when two facts prove the printed place (x, y) of mark `t` is not a tag, else None: ask. `why` is
    read by a builder, on the screen and in the spreadsheet: whole sentences, his words."""
    from lib.plan_spot_questions import noun
    it = noun(family)                                  # door | window
    none_near = "No door or window is drawn there."
    if _legend(page, words, x, y, listed) and no_opening(segs, x, y, reach or own_reach):
        return {"kind": "legend", "why": f"It's in the drawing's legend, not a real {it}. {none_near}"}
    mine = shapes.get(family) or []
    if not mine:
        return None
    o = op.outline_round(page, x, y, t)
    if family_shaped(o, mine):
        return None
    kind = another_kind(o, tagged)
    if kind:
        a = "an" if kind[0] in "AEIOU" else "a"
        return {"kind": "other_symbol", "why": f"The drawing's legend shows this shape as {a} {kind.lower()} tag. This set draws "
                                               f"its {it} tags in another shape."}
    if o and no_opening(segs, x, y, reach):
        theirs = [f for f in op.shapes_of(o, shapes) if f != family]
        room = [str(w[0]) for w in words if abs((w[1] + w[3]) / 2 - x) <= 50 and abs((w[2] + w[4]) / 2 - y) <= 30
                and ROOM_WORD.match(str(w[0]))]
        other = noun(theirs[0]) if theirs else it
        said = (f"It's drawn like a {other} tag, not a {it} tag" if other != it
                else f"It's in another shape than this set's {it} tags")
        if room:
            said += f", and it stands on a room name ({' '.join(dict.fromkeys(room))})"
        return {"kind": "other_symbol", "why": f"{said}. {none_near}"}
    # words round a place prove nothing by themselves: a real tag stands beside a note or among dimension figures
    if not no_opening(segs, x, y, reach):
        return None
    if len(t) == 1:                                # one letter of a longer word ("SLOPE DN" set one letter at a time)
        from lib import plan_tag_symbols as pts
        here = [w for w in words if str(w[0]) == t and abs((w[1] + w[3]) / 2 - x) < 2 and abs((w[2] + w[4]) / 2 - y) < 2]
        if here and not pts._whole_word(here[0], words, set(marks)):
            return {"kind": "note", "why": f"It's one letter of a longer word, not a {it} tag. {none_near}"}
    if _in_table(page, words, x, y):
        return {"kind": "table", "why": f"It's a line in a table on the sheet, not a real {it}. {none_near}"}
    line = _line(words, x, y)
    if longer_line(line, x):
        return {"kind": "note", "why": f"It's a word in a written note (\"{' '.join(str(w[0]) for w in line)[:80]}\"), "
                                       f"not a {it} tag. {none_near}"}
    return None


def excuse(page, got: Dict[str, Any], family_of: Dict[str, str], shapes, reach: Dict[str, float],
           tagged: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """Take the proven places out of this read's census (in place). A mark with none left open is no longer refused and
    its tags are confirmed again. Returns [{"x", "y", "mark", "family", "kind", "why"}]. A check that fails asks."""
    from lib.plan_openings import LAYERLESS_COUNT_CONFIRMED
    table = got.get("census") or {}
    if not any(row.get("uncounted_at") for row in table.values()):
        return []
    segs, words = openings_drawn(page), op._words_of(page)
    out: List[Dict[str, Any]] = []
    for t, row in table.items():
        fam = family_of.get(t)
        left = []
        for x, y in row.get("uncounted_at") or []:
            p = proof(page, t, x, y, fam, shapes, reach.get(fam), segs, words, got.get("legend") or [],
                      marks=family_of, tagged=tagged)
            if p is None:
                left.append((x, y))
            else:
                out.append(dict(p, x=x, y=y, mark=t, family=fam))
        if len(left) == len(row.get("uncounted_at") or []):
            continue
        row["uncounted_at"] = left
        row["aside"] = [a for a in row.get("aside") or [] if any(abs(a[0] - x) < 1 and abs(a[1] - y) < 1 for x, y in left)]
        row["uncounted"] = len(left)
        row["refused"] = int(bool(left or row.get("records_without_a_printed_place")))
        rest = [c for c in got.get("count_refused") or [] if c["tag"] != t]
        nums = dict(got.get("count_numbers") or {})
        nums.pop(t, None)
        if row["refused"]:
            rest.append({"tag": t, "printed_unseated": len(left) + row.get("records_without_a_printed_place", 0)})
            nums[t] = {"symbols_read": row["counted"], "printed": row["counted"] + len(left)}
        else:
            for recs in (got.get("records") or {}).values():
                for r in recs:
                    if r.get("tag") == t and "count_confirmed" in r:
                        r["count_confirmed"] = not got.get("tag_symbols") or LAYERLESS_COUNT_CONFIRMED
        got["count_refused"], got["count_numbers"] = sorted(rest, key=lambda c: c["tag"]), nums
    return out
