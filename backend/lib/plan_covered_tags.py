"""A TAG WHOSE OUTLINE IS HIDDEN, PROVEN BY ITS DOOR (operator, 2026-12-21: "covered tags need no person").

Baily 3846, A-102: the text layer prints "S 36" at a place, a door leaf with its swing is drawn beside it and
"36" x 84"" is printed along it, but part of the tag's oval is hidden by a callout diamond or a room name, so the ring
does not close and the symbol reader refuses the place. A person can see the answer in one glance, and so can the
drawing: the door is drawn, its printed size is the size the schedule gives that tag.

A place is PROVEN (and is read as a tag symbol, `covered: True`) only when ALL of these hold:

  1  the text layer prints exactly a mark of the schedule's closed set there (a word, or a letter word beside a digit
     word), not in a table row and not inside a line of ordinary words (a note);
  2  part of a tag outline of the RIGHT SIZE is visible round it (the size and shape of the same tag read elsewhere on
     the sheet), or what hides it is identified (a callout symbol, a room name);
  3  exactly ONE drawn door belongs to it: a door leaf (lib.plan_doors.leaf_pairs, the door reader's own leaf finder,
     unchanged) that the door reader itself reads as a door (real_leaves: wall-end attachment, a wall piece at the
     leaf's width; two parallel lines on no wall are not a door) of the schedule's width within reach, or the two halves of a folding leaf; and no other place claims
     that door (each door serves ONE tag);
  4  the size printed beside that door (lib.plan_doors.opening_size_labels) is the size the schedule gives the tag,
     and no other claimed door takes that printed size.

Anything less stays refused and is put to a person exactly as before. A schedule that gives no size for a tag cannot
meet 4: the tag is left alone and the reason is returned.

WHAT IS NOT DONE, said plainly: windows (a window draws no swing, there is no leaf to find); a door drawn square to
its wall (a quarter turn is not told from a fixture by the leaf finder); a plan with no scale note (no inches).

Pure: reads a page, writes nothing, calls nothing but the door reader's leaf and label finders.
"""
from __future__ import annotations

import math
import re
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_tag_symbols as pts

BASIS = "tag partly covered; the door and its printed size agree"

#: a size label belongs to a tag bubble when it is printed this close to it on the schedule sheet (points)
SIZE_NEAR_PT = 14.0
#: share of the tag outline that must be visible when the cover is not identified
INK_MIN = 0.2
#: how far (points) the ring may sit from the word's centre
SHIFT_PT = 3.0
#: a door leaf is the schedule's width, within this much (share of the width)
LEAF_FULL = (0.88, 1.10)
LEAF_HALF = (0.40, 0.58)
#: the door is within this many door widths of the label
REACH_WIDTHS = 1.0
#: a printed size is this close to the door (door widths)
LABEL_WIDTHS = 1.6
#: the two halves of a folding leaf meet within this many door widths
FOLD_WIDTHS = 0.2


# ── what the schedule says each tag measures ─────────────────────────────────

def schedule_sizes(boxes: Sequence[tuple], symbols: Sequence[Dict[str, Any]], marks: Sequence[str]
                   ) -> Dict[str, Tuple[float, float]]:
    """{mark: (width_in, height_in)} from an ELEVATION-STYLE schedule sheet (a panel per type): the size label
    printed beside the type's own bubble ("36" x 84"" next to the bubble that holds the mark). A mark with several
    bubbles keeps a size only when every one that has a label agrees; a mark with none has no size and is absent."""
    from lib import plan_doors as PD
    labels = PD.opening_size_labels(boxes)
    seen: Dict[str, set] = {}
    for s in symbols:
        t = s.get("text")
        if t not in marks or s.get("table") or s.get("grid"):
            continue
        near = [(math.hypot(s["x"] - lx, s["y"] - ly), (w, h)) for lx, ly, w, h in labels
                if math.hypot(s["x"] - lx, s["y"] - ly) <= SIZE_NEAR_PT]
        if near:
            seen.setdefault(t, set()).add(min(near)[1])
    return {t: next(iter(v)) for t, v in seen.items() if len(v) == 1}


def page_ppi(boxes: Sequence[tuple]) -> Optional[float]:
    """Paper points per real inch from the plan's scale note, only when every scale note on the page agrees."""
    from lib import plan_scale as PS
    vals = {round(n.pt_per_in, 4) for n in PS.find_scale_notes(boxes) if n.pt_per_in}
    return next(iter(vals)) if len(vals) == 1 else None


# ── the pieces of a proof ───────────────────────────────────────────────────

def _words_at(boxes, mark: str, x: float, y: float):
    letters = mark.rstrip("0123456789")
    digits = mark[len(letters):]
    parts = {mark, letters, digits} - {""}
    return [w for w in boxes if w[0] in parts and abs((w[1] + w[3]) / 2 - x) < 12 and abs((w[2] + w[4]) / 2 - y) < 12]


def _in_a_note(boxes, own, x: float, y: float) -> bool:
    """True when the mark stands inside a line of ordinary words (a note that happens to carry "S 36"): a word of
    three or more letters printed on the same line within a few points of it."""
    if not own:
        return False
    vertical = own[0][5] in ("btt", "ttb")
    for w in boxes:
        if w in own or not re.search(r"[A-Za-z]{3,}", w[0]):
            continue
        cx, cy = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
        if w[5] != own[0][5]:
            continue
        # a word lying ON the mark is what hides it (a room name), not a note the mark is part of
        if any(min(w[3], o[3]) - max(w[1], o[1]) > 0 and min(w[4], o[4]) - max(w[2], o[2]) > 0 for o in own):
            continue
        along, across = (abs(cy - y), abs(cx - x)) if vertical else (abs(cx - x), abs(cy - y))
        if across < 3.0 and along < 30.0:
            return True
    return False


def _small_dark(drawings):
    """[(p, q)] every dark stroked segment of a small drawing (the pieces tags are drawn from)."""
    out = []
    for d in drawings:
        r = d.get("rect")
        if not r or not pts._is_dark(d.get("colour")) or max(r[2] - r[0], r[3] - r[1]) > pts.MAX_SYMBOL_PT:
            continue
        if d.get("filled") and (d.get("width") or 0) <= 0:
            continue
        for it in d["items"]:
            if it[0] == "l":
                out.append((it[1], it[2]))
            elif it[0] == "c":
                out.append((it[1], it[4]))
    return out


def _stadium_samples(cx, cy, long_, short_, vertical: bool, step: float = 1.0):
    """Points along the outline of a pill (a rectangle with round ends) centred on (cx, cy)."""
    r = short_ / 2.0
    half = max(long_ / 2.0 - r, 0.0)
    out = []
    n = max(int(half * 2 / step), 1)
    for k in range(n + 1):
        t = -half + 2 * half * k / n
        out += [(t, r), (t, -r)]
    m = max(int(math.pi * r / step), 3)
    for k in range(m + 1):
        a = math.pi * k / m
        out += [(half + r * math.sin(a), r * math.cos(a)), (-half - r * math.sin(a), r * math.cos(a))]
    return [((cx + b, cy + a) if vertical else (cx + a, cy + b)) for a, b in out]


def ink_share(drawings, x: float, y: float, long_: float, short_: float, vertical: bool, *, segs=None) -> float:
    """The share of a pill outline of this size (best of a few points off the word's centre) that is drawn in dark
    ink within 1 pt of it."""
    segs = segs if segs is not None else _small_dark(drawings)
    near = [(p, q) for p, q in segs if min(p[0], q[0]) < x + long_ and max(p[0], q[0]) > x - long_
            and min(p[1], q[1]) < y + long_ and max(p[1], q[1]) > y - long_]
    if not near:
        return 0.0
    best = 0.0
    shifts = [(dx, dy) for dx in (-SHIFT_PT, -1.5, 0.0, 1.5, SHIFT_PT) for dy in (-SHIFT_PT, -1.5, 0.0, 1.5, SHIFT_PT)]
    for dx, dy in shifts:
        samples = _stadium_samples(x + dx, y + dy, long_, short_, vertical)
        hit = sum(1 for sx, sy in samples if any(pts._dist_seg(sx, sy, p, q) <= 1.0 for p, q in near))
        best = max(best, hit / len(samples))
    return best


def reference_size(symbols: Sequence[Dict[str, Any]], mark: str) -> Optional[Tuple[float, float]]:
    """(long, short) of this mark's own tag outline as read elsewhere on the sheet (median), or None."""
    dims = []
    for s in symbols:
        if s.get("text") != mark or s.get("table") or s.get("grid") or s.get("covered"):
            continue
        b = s["box"]
        w, h = b[2] - b[0], b[3] - b[1]
        dims.append((max(w, h), min(w, h)))
    if not dims:
        return None
    return (statistics.median(d[0] for d in dims), statistics.median(d[1] for d in dims))


def _door_of(leaves, x: float, y: float, w_in: float, ppi: float):
    """The doors that could be this place's: [(key, mid)] from full leaves and folds within reach. A full leaf is
    one door; two half leaves whose ends meet are one door. EVERY drawn leaf counts here, validated or not: a leaf
    the door reader cannot place is still a drawing someone may stand beside, so it keeps a place ambiguous and keeps
    a read tag's door spent (the validation is made on the ONE door that is left, in prove)."""
    W = w_in * ppi
    mid = lambda l: ((l["a"][0] + l["b"][0]) / 2, (l["a"][1] + l["b"][1]) / 2)    # noqa: E731
    near = [(i, l) for i, l in enumerate(leaves) if math.hypot(mid(l)[0] - x, mid(l)[1] - y) <= REACH_WIDTHS * W]
    full = [(i, l) for i, l in near if LEAF_FULL[0] * W <= l["len"] <= LEAF_FULL[1] * W]
    half = [(i, l) for i, l in near if LEAF_HALF[0] * W <= l["len"] <= LEAF_HALF[1] * W]
    doors = [((i,), mid(l)) for i, l in full]
    for a in range(len(half)):
        for b in range(a + 1, len(half)):
            (ia, la), (ib, lb) = half[a], half[b]
            gap = min(math.dist(pa, pb) for pa in (la["a"], la["b"]) for pb in (lb["a"], lb["b"]))
            if gap <= FOLD_WIDTHS * W:
                doors.append(((ia, ib), ((mid(la)[0] + mid(lb)[0]) / 2, (mid(la)[1] + mid(lb)[1]) / 2)))
    return doors, len(full), len(half)


def real_leaves(page, leaves, ppi: float, labels, wall_rects=()) -> set:
    """The indices of `leaves` that the door reader (lib.plan_doors.find_doors, unchanged) reads as a door: the leaf
    stands on a wall end at ONE end, its swing is free, and a wall piece closes the gap at the leaf's width. Two
    parallel lines that stand on no wall (a slanted fixture, a frame) are not doors. `wall_rects`: the page's wall
    pieces when they are known; the jamb bodies the reader finds in the drawing itself are always used."""
    from lib import plan_doors as PD
    got = PD.find_doors(page.drawings, list(wall_rects or ()), ppi, labels)
    free = [d["leaf_free"] for d in got["doors"] if d.get("leaf_free") and not d.get("frame_deg")]
    return {i for i, l in enumerate(leaves) if any(min(math.dist(l["a"], f), math.dist(l["b"], f)) <= 1.0 for f in free)}


def prove(page, symbols: Sequence[Dict[str, Any]], places: Dict[str, Sequence[Tuple[float, float]]],
          sizes: Dict[str, Tuple[float, float]], *, boxes=None, ppi: Optional[float] = None,
          cover_of=None, size_of=None, wall_rects=()) -> Dict[str, Any]:
    """{"symbols": [one symbol per proven place], "refused": {(mark, x, y): why}}.

    `places`: {mark: [(x, y)]} the printed places no symbol was read for. `sizes`: schedule_sizes of the schedule
    that holds the marks. `symbols`: the page's read symbols (the right size of each tag comes from them, and the
    doors they already stand for are spent). A proven symbol has the shape of a read one, plus `covered`, `how`."""
    if boxes is None:
        boxes, _note = pts.word_frame(page)
    out: Dict[str, Any] = {"symbols": [], "refused": {}}
    if not boxes or not places:
        return out
    ppi = ppi or page_ppi(boxes)
    if not ppi:
        for t, ws in places.items():
            for x, y in ws:
                out["refused"][(t, round(x, 1), round(y, 1))] = "the plan prints no single scale"
        return out
    from lib import plan_doors as PD
    labels = PD.opening_size_labels(boxes)
    leaves = PD.leaf_pairs(page.drawings, ppi)
    real = real_leaves(page, leaves, ppi, labels, wall_rects)
    segs = _small_dark(page.drawings)
    # each place: the doors it could own, or why it cannot
    cands: Dict[Tuple[str, float, float], Dict[str, Any]] = {}
    ambiguous: List[Any] = []
    for t, ws in places.items():
        for x, y in ws:
            key = (t, round(float(x), 1), round(float(y), 1))
            sz = sizes.get(t)
            if not sz and size_of is not None:
                # a tag the schedule does not list: its size is the one printed beside the ONE door drawn there
                sz = size_of(t, x, y)
                if not sz:
                    out["refused"][key] = "no single drawn door with a printed size belongs to this place"
                    continue
            if not sz:
                out["refused"][key] = "the schedule gives no size for this tag"
                continue
            own = _words_at(boxes, t, x, y)
            if _in_a_note(boxes, own, x, y):
                out["refused"][key] = "the mark stands inside a line of text"
                continue
            vertical = bool(own) and own[0][5] in ("btt", "ttb")
            ref = reference_size(symbols, t)
            ink = ink_share(page.drawings, x, y, ref[0], ref[1], vertical, segs=segs) if ref else 0.0
            cover = cover_of(boxes, page.drawings, t, x, y) if cover_of else None
            if not ((ref and ink >= INK_MIN) or cover):
                out["refused"][key] = ("no part of the tag outline is visible and nothing that hides it is identified"
                                       if ref else "no tag of this mark is read on the sheet to give the outline's size")
                continue
            doors, n_full, n_half = _door_of(leaves, x, y, sz[0], ppi)
            if len(doors) > 1:
                ambiguous.extend(d_[0] for d_ in doors)   # a place that might own either: both are reserved
            if len(doors) != 1:
                out["refused"][key] = ("no drawn door of the scheduled width is near" if not doors
                                       else f"{len(doors)} drawn doors are near: which is this tag's is not proven")
                continue
            if not any(i in real for i in doors[0][0]):
                # a full leaf must be one the door reader reads as a door; a folding pair needs one of its halves to
                # be (the other half hangs on the first, not on a wall)
                out["refused"][key] = ("the drawn leaf beside it stands on no wall end and closes no doorway (the door "
                                       "reader does not read it as a door)")
                continue
            cands[key] = {"x": float(x), "y": float(y), "door": doors[0], "size": sz, "ink": ink, "cover": cover,
                          "vertical": vertical}
    # one door serves one place (against the tags already read as well: a door beside a read tag is spent)
    spent = {}
    for t_ in {s["text"] for s in symbols if s.get("text") in sizes and not s.get("table") and not s.get("grid")}:
        for s in symbols:
            if s.get("text") != t_ or s.get("table") or s.get("grid"):
                continue
            ds, _nf, _nh = _door_of(leaves, s["x"], s["y"], sizes[t_][0], ppi)
            for d_ in ds:                      # EVERY door that could be this read tag's is reserved (a fixture or a
                spent.setdefault(d_[0], []).append(("read", t_))     # second real door beside it leaves none free)
    for k_ in ambiguous:
        spent.setdefault(k_, []).append(("ambiguous", None))
    for key, c in cands.items():
        spent.setdefault(c["door"][0], []).append(key)
    # the printed size beside each claimed door: the nearest label, and each label is spent once
    taken: Dict[int, List[Tuple[str, float, float]]] = {}
    pick: Dict[Tuple[str, float, float], int] = {}
    for key, c in cands.items():
        dm = c["door"][1]
        W = c["size"][0] * ppi
        near = sorted((math.hypot(lx - dm[0], ly - dm[1]), li) for li, (lx, ly, _w, _h) in enumerate(labels))
        near = [(d, li) for d, li in near if d <= LABEL_WIDTHS * W]
        if not near:
            out["refused"][key] = "no size is printed beside the door"
            continue
        li = near[0][1]
        pick[key] = li
        taken.setdefault(li, []).append(key)
    for key, li in pick.items():
        c = cands[key]
        lw, lh = labels[li][2], labels[li][3]
        if (lw, lh) != tuple(c["size"]):
            out["refused"][key] = (f"the size printed beside the door is {lw:g}\" x {lh:g}\" and the schedule gives "
                                   f"{c['size'][0]:g}\" x {c['size'][1]:g}\"")
        elif len(spent.get(c["door"][0], [])) != 1:
            out["refused"][key] = "the same door is claimed by another tag"
        elif len(taken.get(li, [])) != 1:
            out["refused"][key] = "the printed size beside the door is claimed by another place"
        else:
            ref = reference_size(symbols, key[0])
            half_l, half_s = (ref[0] / 2, ref[1] / 2) if ref else (10.0, 4.0)
            hw, hh = (half_s, half_l) if c["vertical"] else (half_l, half_s)
            how = (f"{BASIS}" + (f" (hidden by {c['cover']})" if c["cover"] else
                                 f" ({round(c['ink'] * 100)}% of the outline is visible)"))
            out["symbols"].append({"text": key[0], "x": c["x"], "y": c["y"],
                                   "box": (c["x"] - hw, c["y"] - hh, c["x"] + hw, c["y"] + hh),
                                   "shape": "rect", "table": False, "covered": True, "how": how,
                                   "door": list(c["door"][0]), "printed_size": [lw, lh]})
    return out
