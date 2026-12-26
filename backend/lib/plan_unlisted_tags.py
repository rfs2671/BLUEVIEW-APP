"""A TAG THE DOOR SCHEDULE DOES NOT LIST, COUNTED FROM THE PLANS (operator, 2026-12-21).

Baily 3846: the plans tag a door S18 (2, 7, 7, 10 and 10 on A-101..A-105, and A-105 serves floors 5, 6 and 7: 56 doors),
a tag drawn exactly like the scheduled S36 and S24, but the door schedule (A-402) has no S18. Leaving them out of the
takeoff is not acceptable, and counting them as if the schedule listed them is not honest. The count is its OWN row, and
the schedule's silence is said beside it.

One other case is counted, with its size as "not shown" (2026-12-22, W1A): EVERY printed place of the mark is a READ
TAG SYMBOL (its own outline round the word, not a table row, not a gridline bubble, not a legend key), in one shape, and
the drawing prints no two different sizes at them. Nothing is claimed about the size.

Otherwise a page's unlisted mark is PROVEN only when ALL of these hold:

  1  the mark has the shape of the schedule's tags on that sheet (the pass's own orphan test: same letters, same shape
     as a proven tag) - never the shape of a wall type or a note;
  2  EVERY place the text layer prints it on the page (a word, or a letter word beside a digit word, not in a note) is
     proven the way a covered tag is (lib.plan_covered_tags): part of the tag outline visible, or its cover named, and
     exactly ONE drawn door of the printed width belongs to it, and no other place claims that door;
  3  a size is printed beside that door, and it is the same size at every place of the page and, in the takeoff, on every
     sheet of the set - one size, or the mark is not counted.

If any one place fails, nothing of the mark is counted on that page and the caller keeps the refusal it has always
written. The schedule is not asked for a size: there is none. The size comes from the drawing, and it is said so.

Pure: reads a page, writes nothing.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_covered_tags as pcov
from lib import plan_tag_symbols as pts

BASIS = "counted from the plans: each tag proven by its drawn door and the size printed beside it"
#: a printed size is looked for within this many inches of the tag (paper points / scale)
NEAR_IN = 90.0


def label_size_at(labels, ppi: float, x: float, y: float):
    """The size of the label printed NEAREST (x, y), unless a label of another size is about as close; None when no
    label is near."""
    ds = sorted((math.hypot(lx - x, ly - y), (w, h)) for lx, ly, w, h in labels)
    ds = [(d, sz) for d, sz in ds if d <= NEAR_IN * ppi]
    if not ds:
        return None
    d0, sz0 = ds[0]
    other = next((d for d, sz in ds if sz != sz0), None)
    return None if other is not None and other < max(2.0 * d0, d0 + 8.0) else sz0


def word_tags(page, boxes, ppi: float, labels, want: Dict[str, Sequence[Tuple[float, float]]],
              symbols: Sequence[Dict[str, Any]], claim_marks, label_size, sizes: Optional[Dict[str, Tuple[float, float]]] = None
              ) -> Dict[Tuple[str, float, float], Dict[str, Any]]:
    """{(mark, x, y): symbol} for each printed place that is a TAG BY ITS TEXT-LAYER WORD ALONE (ruling 2026-12-21,
    every mark, listed or not; the outline is supporting evidence, not required). ALL must hold: the word is exactly the
    mark and stands on its own (not in a line of ordinary words); it is in no table row (the real table detector, which
    does not fire on a tag turned a quarter) and no table or grid symbol stands on it; the size label printed NEAREST it is near
    and unambiguous (`label_size`; rotated labels are read by lib.plan_doors.opening_size_labels) and, when `sizes` is
    given (a listed mark), is the size the schedule gives it; and no other tag (a read symbol or a printed word of
    `claim_marks`) takes the same label. No door geometry is used."""
    plain = {m: [(round(x, 1), round(y, 1)) for x, y in ws]
             for m, ws in pts.printed_places(page, list(want), tables=False).items()}
    rows = {m: [(round(x, 1), round(y, 1)) for x, y in ws] for m, ws in pts.row_places(page, list(want)).items()}
    tag_at = [((s["box"][0] + s["box"][2]) / 2, (s["box"][1] + s["box"][3]) / 2) for s in symbols
              if not s.get("table") and not s.get("grid") and s.get("text") in claim_marks]
    tag_at += [(x, y) for ws in want.values() for x, y in ws]

    def nearest_label(x, y):
        ds = sorted((math.hypot(lx - x, ly - y), i) for i, (lx, ly, _w, _h) in enumerate(labels))
        return ds[0][1] if ds and ds[0][0] <= NEAR_IN * ppi else None

    # A PLACE IN A COLUMN THAT READS LIKE A SCHEDULE'S (three or more distinct marks of its own pattern, one under the
    # next) is never a tag by its word: the word may be a row (a schedule printed plainly on the plan sheet, with no
    # title and no grid to prove it), and a plan repeats the mark at its doors instead of listing distinct ones
    like = {m: [(round(x, 1), round(y, 1)) for x, y in ws] for m, ws in pts.schedule_like_places(page, list(want), boxes=boxes).items()}
    regions = pts.proven_schedule_regions(page)
    out: Dict[Tuple[str, float, float], Dict[str, Any]] = {}
    for m, ws in want.items():
        for x, y in ws:
            at = (round(x, 1), round(y, 1))
            if at not in plain.get(m, []) or at in rows.get(m, []) or at in like.get(m, []):
                continue
            if pts.in_proven_region((m, x, y, x, y, "ltr"), regions):
                continue                        # in a table-like region: never a tag by its word (the mark is asked, not counted)
            own = pcov._words_at(boxes, m, x, y)
            if not own or pcov._in_a_note(boxes, own, x, y):
                continue
            if any(s.get("text") == m and (s.get("grid") or s.get("table"))
                   and s["box"][0] - 3 <= x <= s["box"][2] + 3 and s["box"][1] - 3 <= y <= s["box"][3] + 3 for s in symbols):
                continue
            sz = label_size(x, y)
            li = nearest_label(x, y)
            if sz is None or li is None or (sizes is not None and tuple(sizes.get(m) or ()) != tuple(sz)):
                continue
            if any(math.hypot(tx - x, ty - y) > 6.0 and nearest_label(tx, ty) == li for tx, ty in tag_at):
                continue                        # another tag takes the same label
            out[(m, round(x, 1), round(y, 1))] = {
                "text": m, "x": float(x), "y": float(y), "printed_size": list(sz), "shape": "rect", "table": False,
                "box": (min(w[1] for w in own), min(w[2] for w in own), max(w[3] for w in own), max(w[4] for w in own))}
    return out


def prove_page(page, symbols: Sequence[Dict[str, Any]], marks: Sequence[str],
               sizes: Dict[str, Tuple[float, float]], *, boxes=None, cover_of=None) -> Dict[str, Dict[str, Any]]:
    """{mark: {"printed": n, "proven": n, "size": (w, h) | None, "places": [(x, y, box)], "why": str | None}}. A mark
    is counted (`why` is None) only when every printed place is proven and the printed sizes are one size.
    `symbols`: the page's symbols that stand for tags (read ones; used for the outline's size and the doors already
    spent on scheduled tags). `sizes`: the schedule's sizes of the LISTED tags."""
    if boxes is None:
        boxes, _n = pts.word_frame(page)
    out: Dict[str, Dict[str, Any]] = {}
    if not boxes or not marks:
        return {m: {"printed": 0, "proven": 0, "size": None, "places": [], "why": "the page has no readable text"}
                for m in marks}
    ppi = pcov.page_ppi(boxes)
    from lib import plan_doors as PD
    want = {m: [] for m in marks}
    for t, ws in pts.printed_places(page, list(marks), tables=True).items():
        want[t] = list(ws)
    if not ppi:
        out = {m: {"printed": len(want[m]), "proven": 0, "size": None, "places": [],
                   "why": "the plan prints no single scale"} for m in marks}
        for m in marks:
            out[m] = _read_tags_only(page, symbols, m, want[m], lambda _x, _y: None) or out[m]
        return out
    leaves = PD.leaf_pairs(page.drawings, ppi)
    labels = PD.opening_size_labels(boxes)

    def label_size(x, y):
        return label_size_at(labels, ppi, x, y)

    def size_of(_t, x, y):
        """The size of the label printed NEAREST the tag, when no label of another size is anywhere near as close (an
        18" leaf is also the half of a 36" folding door: the neighbouring tag's label must not decide it), and exactly
        one drawn door of that width is near."""
        ds = sorted((math.hypot(lx - x, ly - y), (w, h)) for lx, ly, w, h in labels)
        ds = [(d, sz) for d, sz in ds if d <= NEAR_IN * ppi]
        if not ds:
            return None
        d0, sz0 = ds[0]
        other = next((d for d, sz in ds if sz != sz0), None)
        if other is not None and other < max(2.0 * d0, d0 + 8.0):
            return None
        return sz0 if len(pcov._door_of(leaves, x, y, sz0[0], ppi)[0]) == 1 else None

    # A place a TAG SYMBOL stands on (the text layer prints the mark and the closed outline round it was read, not in a
    # table row or a grid bubble) is a tag, as for every other mark: it needs no door geometry. Its size is the label
    # printed nearest it. Only the places with NO symbol (an outline half hidden) go to the covered-tag proof, whose
    # door check is strict (the door reader must read the door).
    words = word_tags(page, boxes, ppi, labels, want, symbols, set(sizes) | set(marks), label_size)
    read_syms, rest = [], {}
    for m, ws in want.items():
        for x, y in ws:
            hit = next((s for s in symbols if s.get("text") == m and not s.get("table") and not s.get("grid")
                        and s["box"][0] - 3 <= x <= s["box"][2] + 3 and s["box"][1] - 3 <= y <= s["box"][3] + 3), None)
            sz_ = label_size(x, y) if hit is not None else None
            if hit is not None and sz_ is not None:
                read_syms.append({"text": m, "x": float(x), "y": float(y), "box": tuple(hit["box"]), "printed_size": list(sz_)})
                continue
            word = None if hit is not None else words.get((m, round(x, 1), round(y, 1)))
            if word is not None:
                read_syms.append(word)
            else:
                rest.setdefault(m, []).append((x, y))
    res = pcov.prove(page, list(symbols), rest, dict(sizes), boxes=boxes, ppi=ppi, cover_of=cover_of, size_of=size_of) \
        if rest else {"symbols": [], "refused": {}}
    res = {"symbols": list(res["symbols"]) + read_syms, "refused": res["refused"]}
    for m in marks:
        n = len(want[m])
        mine = [s for s in res["symbols"] if s["text"] == m]
        sz = {tuple(s["printed_size"]) for s in mine}
        why = None
        if not n:
            why = "the text layer prints it nowhere on this page"
        elif len(mine) != n:
            bad = [v for (t, _x, _y), v in res["refused"].items() if t == m]
            why = f"{n - len(mine)} of {n} printed places could not be proven ({bad[0] if bad else 'no reason given'})"
        elif len(sz) != 1:
            why = "the printed sizes beside its doors are not one size"
        elif len({s.get("shape") for s in symbols if s.get("text") == m and not s.get("table") and not s.get("grid")
                  and any(s["box"][0] - 3 <= x <= s["box"][2] + 3 and s["box"][1] - 3 <= y <= s["box"][3] + 3 for x, y in want[m])}) > 1:
            why = "its places are drawn in different shapes (one tag shape is the rule: a mixed set is not one kind of tag)"
        out[m] = {"printed": n, "proven": len(mine), "size": next(iter(sz)) if len(sz) == 1 and not why else None,
                  "places": [(s["x"], s["y"], tuple(s["box"])) for s in mine] if not why else [], "why": why}
        if why:
            out[m] = _read_tags_only(page, symbols, m, want[m], label_size) or out[m]
    return out


def _read_tags_only(page, symbols: Sequence[Dict[str, Any]], mark: str, places, label_size) -> Optional[Dict[str, Any]]:
    """The proof that needs no size: EVERY printed place of the mark is a read tag symbol of its own, all in one shape, none
    in a schedule or a legend, none on the layer of another kind of tag, and no two different sizes are printed at them.
    None when any part fails."""
    from lib import plan_openings as op
    if not places:
        return None
    regions = pts.proven_schedule_regions(page)
    used: List[int] = []
    shapes, sizes, out = set(), set(), []
    for x, y in places:
        hit = next((i for i, s in enumerate(symbols)
                    if i not in used and s.get("text") == mark and not s.get("table") and not s.get("grid")
                    and s.get("shape") and s["shape"] != "rect"
                    and s["box"][0] - 3 <= x <= s["box"][2] + 3 and s["box"][1] - 3 <= y <= s["box"][3] + 3), None)
        if (hit is None or pts.in_proven_region((mark, x, y, x, y, "ltr"), regions) or op._is_legend_key(page, x, y)
                or op._on_another_kind_of_tag_layer(page, x, y)):
            return None
        used.append(hit)
        shapes.add(symbols[hit]["shape"])
        sizes.add(label_size(x, y))
        out.append((float(x), float(y), tuple(symbols[hit]["box"])))
    if len(shapes) != 1 or len(sizes - {None}) > 1:
        return None
    return {"printed": len(places), "proven": len(places), "size": None, "places": out, "why": None}


def one_size(proofs) -> Tuple[bool, Optional[Tuple[float, float]]]:
    """(countable, size) for one mark over its sheets: two different printed sizes are not one tag; a sheet that prints no
    size leaves the size not shown."""
    sizes = [tuple(p["size"]) if p.get("size") else None for p in proofs]
    known = {s for s in sizes if s}
    if len(known) > 1:
        return False, None
    return True, (next(iter(known)) if known and None not in sizes else None)


# ── ONE source for the building number and its words (takeoff row and the disagreement item) ────────────────

def sheet_levels(rows, title: str = "") -> list:
    """The floors one sheet's count stands for: the floors its title names when it is a typical sheet, else its own
    floor. [] when no floor is known (the caller then keeps today's refusal)."""
    from lib import plan_search as S
    rows = list(rows)
    if not rows:
        return []
    typ = [tuple(S.typical_levels(r)) for r in rows]
    if typ[0] and all(t == typ[0] for t in typ):
        return [str(x) for x in typ[0]]
    lv = S._title_level(title) if title else None      # the floor the sheet's own title names ("PROPOSED 2ND FLOOR PLAN")
    if lv is not None:
        return [str(lv)]
    k = S._row_floor(rows[0])
    return [str(k)] if k else []


def building_total(per_sheet: dict, levels_of: dict) -> int:
    """Sum of (count on the sheet) x (floors the sheet stands for)."""
    return sum(int(n) * len(levels_of.get(s) or []) for s, n in per_sheet.items())


def floors_phrase(levels) -> str:
    nums = sorted({int(x) for x in levels if str(x).isdigit()})
    if nums and len(nums) == len(set(levels)):
        if len(nums) > 1 and nums == list(range(nums[0], nums[-1] + 1)):
            return f"floors {nums[0]} to {nums[-1]}"
        return ("floor " if len(nums) == 1 else "floors ") + ", ".join(str(n) for n in nums)
    return "the floors read"


def size_words(size) -> str:
    if not size:
        return "size not shown"
    n = lambda v: int(v) if float(v).is_integer() else v
    return f"{n(size[0])} x {n(size[1])}"


def sentence(tag: str, size, total: int, levels, kind: str = "door", minimum: bool = False) -> str:
    return (f"{tag} ({size_words(size)}): {'at least ' if minimum else ''}{total} {kind}s on {floors_phrase(levels)}, not in the {kind} schedule. "
            f"Ask the architect for the type before ordering.")
