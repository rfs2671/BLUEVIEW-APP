"""THE FLOOR PLAN PRINTED UNDER A 3D FLOOR.

The 3D model (lib/plan_model3d.py) is drawn in the base plan's own coordinates, so a floor's architectural plan can be laid under
its parts exactly where it belongs. This module says WHERE (which patch of which sheet, and which patch of the model that is, in
feet) and makes the clean picture of that patch.

  * `placements`  one row per floor of a built track. A floor gets a row ONLY when its sheet is the base plan or registers to it
                  (`usable`, the same test every part of that floor passed). Anything else gets none: a drawing laid down in
                  the wrong place would be worse than none.
  * `picture`     the patch cut from the page image the indexer already stored, loose small writing taken out, scaled down to a few
                  greys. The screen tints paper and ink itself, so one small file serves light and dark. No PDF is opened.
  * `lines_up`    the last word: the walls and columns the model drew on that floor are laid over the finished picture, and it is
                  shown only when they fit it best right where they are, not a foot or two to the side.

The picture is an illustration: nothing is ever measured from it, and the viewer says small writing is left out of it."""
from __future__ import annotations

import hashlib
import io
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: raised whenever `picture` would draw the same patch differently: it is part of the stored name, so an old one is never served
PICTURE_VERSION = 7
#: the longest side of the picture, in dots
MAX_EDGE = 2048
#: the patch reaches this far past the parts of the model, in feet
MARGIN_FT = 1.5
#: what was read of a building never says how far its plan goes on the sheet: the picture looks this many feet past it for the rest of the plan
SEARCH_FT = 30.0
#: and may be this many dots long, most of them empty paper the viewer cuts off
SEARCH_EDGE = 3072
#: loose marks smaller than this both ways (sheet points) are writing, ticks and dots: they are left out
SMALL_MARK_PT = 15.0
#: darker than this is ink. A counter's or a wall's light shading is lighter: it is left as it is, never taken for specks of writing
INK = 170
#: greys kept, paper and full ink among them: a line drawing needs no more, and it packs to a fraction
INKS = 7
#: a small mark with ink along at least this much of all four sides is a drawn box (a column standing on its own), not a letter
BOXED = 0.86
#: letters are this tall (sheet points); a mark beside a letter, in line with it and as tall, is the next letter of the word
LETTER_PT = (4.0, 13.0)
#: a loose outline up to this size both ways with writing in it is a tag's bubble: without its writing it says nothing, so it goes too
BUBBLE_PT = 40.0
#: a straight line longer than this (sheet points) is drawn, not written: it stays where it crosses a word
LINE_PT = 17.0


def pack_words(boxes: Sequence[Sequence[float]]) -> str:
    """Where a page's printed words stand, in whole sheet points, as one short string: a page has a couple of thousand of them."""
    return " ".join(f"{int(x0 // 1)},{int(y0 // 1)},{int(-(-x1 // 1))},{int(-(-y1 // 1))}" for x0, y0, x1, y1 in (b[:4] for b in boxes))


def unpack_words(packed: Any) -> List[Tuple[int, int, int, int]]:
    out = []
    for q in str(packed or "").split():
        v = q.split(",")
        if len(v) == 4 and all(p.lstrip("-").isdigit() for p in v):
            out.append(tuple(int(p) for p in v))
    return out


def placements(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """[{level, sheet, page_id, box_pt: (x0, y0, x1, y1) on that sheet, box_ft: {x0, z0, x1, z1} in the model, core_pt, core_ft}], one per
    floor whose sheet is proven to line up. `result` is build_track's; every floor gets the same patch of the building. The patch reaches
    well past the parts that were read (`core_pt`, `core_ft`), whatever they are: only the drawing says how far its plan goes, never the
    parts, which may have been read on some sheets and not on others. `picture` finds the plan there and leaves the rest paper."""
    o = result.get("origin_pt") or {}
    out = result.get("plan_ft") or result.get("outline_ft") or {}
    if not o.get("pt_per_ft") or not all(k in out for k in ("x0", "x1", "z0", "z1")):
        return []
    from lib.plan_model3d_views import view_of
    ppf = float(o["pt_per_ft"])
    parts: Dict[str, Counter] = {}
    for e in result.get("elements") or []:
        if e.get("level") and e.get("sheet") and e.get("kind") not in ("stair", "stair treads"):
            parts.setdefault(str(e["level"]), Counter())[str(e["sheet"])] += 1
    regs: Dict[str, List[dict]] = {}
    for r in result.get("registrations") or []:
        regs.setdefault(str(r.get("sheet_number")), []).append(r)
    reach = lambda by: {"x0": out["x0"] - by, "z0": out["z0"] - by, "x1": out["x1"] + by, "z1": out["z1"] + by}      # noqa: E731
    core, ft = reach(MARGIN_FT), reach(SEARCH_FT)
    stands = result.get("solids") or {}
    said: Dict[str, List[Tuple[int, int, int, int]]] = {}
    rows = []
    for level, sheets in parts.items():
        sheet = sheets.most_common(1)[0][0]
        got = [r for r in regs.get(sheet) or [r for r in result.get("registrations") or [] if r.get("level") == level and view_of(r.get("sheet_number"))]
               if r.get("usable") and r.get("page_id") and not r.get("alone")]
        if len(got) != 1 or got[0].get("dx") is None or got[0].get("dy") is None:
            continue                      # not proven to line up, or two pages carry the number: no picture
        dx, dy = float(got[0]["dx"]), float(got[0]["dy"])
        on_sheet = lambda r: (r["x0"] * ppf + o["x"] + dx, r["z0"] * ppf + o["y"] + dy, r["x1"] * ppf + o["x"] + dx, r["z1"] * ppf + o["y"] + dy)      # noqa: E731
        box = on_sheet(ft)
        pid = str(got[0]["page_id"])
        if pid not in said:
            said[pid] = unpack_words((result.get("writing") or {}).get(pid))
        rows.append({"words": [q for q in said[pid] if q[0] < box[2] and q[2] > box[0] and q[1] < box[3] and q[3] > box[1]], "level": level, "sheet": sheet, "page_id": pid, "solids": sorted(map(tuple, stands.get(level) or [])),
                     "box_pt": tuple(round(v, 1) for v in box), "box_ft": {k: round(v, 3) for k, v in ft.items()},
                     "ppf": ppf, "core_pt": tuple(round(v, 1) for v in on_sheet(core)), "core_ft": {k: round(v, 3) for k, v in core.items()}})
    # One sheet may be the plan of several floors: they share one picture, looked at with the parts of all of them.
    for p in rows:
        p["solids"] = sorted({q for o_ in rows if (o_["page_id"], o_["box_pt"]) == (p["page_id"], p["box_pt"]) for q in o_["solids"]})
    return rows


def digest(p: Dict[str, Any]) -> str:
    """What the picture and the look at it depend on, as a short name: another page, patch, set of parts or way of drawing gives
    another name, and the same ones give the same name after a new reading of the drawings."""
    said = "|".join([str(PICTURE_VERSION), p["page_id"], *(f"{v:.1f}" for v in p["box_pt"]),
                     *(f"{v:.2f}" for q in p.get("solids") or () for v in q)]
                    + (["core", *(f"{v:.1f}" for v in p["core_pt"])] if p.get("core_pt") else [])
                    + (["words", pack_words(p["words"])] if p.get("words") else []))
    return hashlib.sha256(said.encode()).hexdigest()[:16]


def address(project_id: str, p: Dict[str, Any]) -> str:
    """Where the viewer fetches a placement's picture. The name changes when the picture would, so it may be kept for good."""
    return f"/api/projects/{project_id}/plan-model3d/floor/{p['page_id']}.webp?v={digest(p)}"


def clean_name(v: Any) -> Optional[str]:
    """The `v` of an address when it is one of `digest`'s names, else None."""
    v = str(v or "")
    return v if len(v) == 16 and all(c in "0123456789abcdef" for c in v) else None


def _boxed(m) -> bool:
    """Ink along all four sides of a mark and in its four corners: a drawn box, not a letter (an O has no corners)."""
    return (all(side.any(axis=ax).mean() >= BOXED for side, ax in ((m[:3], 0), (m[-3:], 0), (m[:, :3], 1), (m[:, -3:], 1)))
            and all(c.any() for c in (m[:2, :2], m[:2, -2:], m[-2:, :2], m[-2:, -2:])))


def _grown(m, n: int):
    """The mask, `n` dots bigger up, down and to both sides."""
    for _ in range(n):
        out = m.copy()
        out[1:] |= m[:-1]
        out[:-1] |= m[1:]
        out[:, 1:] |= m[:, :-1]
        out[:, :-1] |= m[:, 1:]
        m = out
    return m


def _runs(m, n: int, axis: int):
    """What of the mask lies in a straight run of `n` dots or more along `axis`. Runs are doubled, not walked dot by dot: a whole
    sheet is looked at in a few steps."""
    import numpy as np
    cut = (lambda a, i, j: a[i:j]) if axis == 0 else (lambda a, i, j: a[:, i:j])      # noqa: E731
    out = np.zeros(m.shape, bool)
    size = m.shape[axis]
    if size < n:
        return out
    here, long_ = m.astype(bool, copy=False), 1
    while long_ < n:                             # here[i]: the `long_` dots from i on are all in the mask
        by = min(long_, n - long_)
        k = here.shape[axis]
        here = cut(here, 0, k - by) & cut(here, by, k)
        long_ += by
    if not here.any():
        return out
    cut(out, 0, size - n + 1)[...] = here
    long_ = 1
    while long_ < n:                             # and those dots are in the run
        by = min(long_, n - long_)
        cut(out, by, size)[...] |= cut(out, 0, size - by).copy()
        long_ += by
    return out


def _marks(dark):
    import numpy as np
    from scipy import ndimage
    lab, _ = ndimage.label(dark, np.ones((3, 3), bool))
    return lab, ndimage.find_objects(lab)


def _touching_letters(dark, gone, k: float):
    """Letters of a word that run into a drawn line (a door's number across its leaf): the word's other letters are `gone`, this one
    was kept with the line. The straight lines are lifted off, and what is left standing in line with the word, as tall as its letters
    and right beside them, is a letter. Anything else that touches a line stays. Returns where they are."""
    import numpy as np
    lo, hi, gap, run = LETTER_PT[0] * k, LETTER_PT[1] * k, max(2, int(4 * k)), max(3, int(LINE_PT * k))
    out = np.zeros_like(dark)
    left = dark & ~gone
    lines = np.zeros_like(dark)
    for ax in (0, 1):
        lines |= _runs(left, run, ax)
    left &= ~lines
    lab, found = _marks(left)
    words, letters = _marks(dark & gone)
    tall = [[s[ax].stop - s[ax].start for s in letters] for ax in (0, 1)]
    for _ in range(3):                       # one letter after another along the word
        more = False
        for i, s in enumerate(found, 1):
            if s is None:
                continue
            h, w = s[0].stop - s[0].start, s[1].stop - s[1].start
            for ax, (across, along) in enumerate(((h, w), (w, h))):       # a word read left to right, and one read upwards
                if not (lo <= across <= hi and along <= hi):
                    continue
                r = [slice(s[0].start, s[0].stop), slice(s[1].start, s[1].stop)]
                r[1 - ax] = slice(max(0, r[1 - ax].start - gap), r[1 - ax].stop + gap)
                ids = [j for j in np.unique(words[tuple(r)]) if j]
                ok = any(lo <= tall[ax][j - 1] <= hi and abs(tall[ax][j - 1] - across) <= 0.35 * across
                         and abs((letters[j - 1][ax].start + letters[j - 1][ax].stop) - (s[ax].start + s[ax].stop)) <= 0.5 * across for j in ids)
                if ok:
                    here = lab[s] == i
                    out[s] |= here
                    letters.append(s)
                    tall[0].append(h)
                    tall[1].append(w)
                    words[s][here] = len(letters)
                    found[i - 1], more = None, True
                    break
        if not more:
            break
    # the grey rim of the letter goes with it; the line it stood on does not
    return _grown(out, 2) & ~lines


def _tag_round(ink, word, most: float, stroke: int):
    """The small outline a word stands in the middle of (a wall type in its diamond, a door's mark in its pill), as a patch of `ink` to
    take out with it, or None. The outline is what shuts the word in: the letters may run into it, and a leader may join it to a wall."""
    import numpy as np
    from scipy import ndimage
    iy, ix, ey, ex = word
    lab, _ = ndimage.label(~ink)
    open_ = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
    ids = [j for j in np.unique(lab[max(0, iy):ey, max(0, ix):ex]) if j and j not in open_]
    if not ids:                                    # nothing shuts it in
        return None
    held = np.isin(lab, ids)
    ys, xs = np.where(held.any(axis=1))[0], np.where(held.any(axis=0))[0]
    y0, y1, x0, x1 = ys[0], ys[-1] + 1, xs[0], xs[-1] + 1
    off = stroke + 1
    if (y1 - y0 > min(most, 2.8 * (ey - iy)) or x1 - x0 > min(most, 1.8 * (ex - ix)) or x1 - x0 < 0.7 * (ex - ix) or y1 - y0 < 0.9 * (ey - iy)
            or abs(y0 + y1 - iy - ey) > 2 * off or abs(x0 + x1 - ix - ex) > 2 * off or held.sum() < 0.3 * (y1 - y0) * (x1 - x0)):
        return None
    out = np.zeros_like(ink)
    out[max(0, y0 - stroke):y1 + stroke, max(0, x0 - stroke):x1 + stroke] = True
    whole = ndimage.binary_closing(np.pad(held, stroke), iterations=stroke)[stroke:-stroke, stroke:-stroke]
    near = _grown(whole, stroke)
    round_ = _grown(near, 2 * stroke) & ~near
    if ink[round_].mean() > 0.35:                  # it stands in a shaded or hatched thing (a counter, a wall), not in an outline
        return None
    return out & near


def _runs_on(lines, patch):
    """The lines that go through `patch` and on past it on either side."""
    import numpy as np
    lab, found = _marks(lines)
    on = np.zeros(len(found) + 1, bool)
    for i in np.unique(lab[lines & ~patch]):
        on[i] = True
    return on[lab]


def _printed(dark, words, k: float):
    """The ink of the page's printed words, whose places (dots) the page itself gives: letters that touch each other, or a line, are one
    mark too big to be told from the drawing by looking. The straight lines are lifted off, and what lies inside a word's place goes.
    Whatever reaches out of it (a door's leaf, a wall, a hatch) is drawn and stays."""
    import numpy as np
    out = np.zeros_like(dark)
    short = max(3, int(7.5 * k))                   # longer than a letter's upright
    run, over, most = max(3, int(LINE_PT * k)), max(1, int(1.5 * k)), BUBBLE_PT * k
    for x0, y0, x1, y1 in words:
        a = (slice(max(0, y0 - run), max(0, y1 + run)), slice(max(0, x0 - run), max(0, x1 + run)))
        d = dark[a]
        if not d.any():
            continue
        iy, ix = y0 - a[0].start - over, x0 - a[1].start - over
        ey, ex = iy + (y1 - y0) + 2 * over, ix + (x1 - x0) + 2 * over
        inside = lambda s: s[0].start >= iy and s[0].stop <= ey and s[1].start >= ix and s[1].stop <= ex      # noqa: E731
        lines = np.zeros_like(d)
        for ax in (0, 1):
            if d.shape[ax] <= run:
                continue
            one = _runs(d, run, ax)
            if one.any():
                held, runs = _marks(one)               # a stroke that ends with the word is the word's own
                for i, s in enumerate(runs, 1):
                    if inside(s):
                        one[s] &= held[s] != i
                lines |= one
        left = d & ~lines
        lab, found = _marks(left)
        keep = np.zeros(len(found) + 1, bool)
        for i, s in enumerate(found, 1):
            keep[i] = inside(s)
        goes = _grown(keep[lab], 2) & ~lines & ~(left & ~keep[lab])
        tag = _tag_round(d & ~keep[lab], (iy, ix, ey, ex), most, over) if x1 - x0 <= most else None
        if tag is not None:
            tag &= _grown(d, 2)      # its ink: the shading of the counter it stands on is not its
            through = lines.copy()                              # nor is a line that runs on past the outline: a wall it stands across
            for ax in (0, 1):
                through |= _runs(d, short, ax)
            goes |= tag & ~_runs_on(through, tag)
        out[a] |= goes
    return out


def _bubbles(dark, gone, k: float):
    """The circles, diamonds and boxes that held a tag: loose, small, thin, with letters inside. A sink with its drain, a burner, a
    column drawn as an outline hold no letters: they stay."""
    import numpy as np
    from scipy import ndimage
    out = np.zeros_like(dark)
    lab, found = _marks(dark & ~gone)
    inked = dark & gone
    most, lo, hi = BUBBLE_PT * k, LETTER_PT[0] * k, LETTER_PT[1] * k
    for i, s in enumerate(found, 1):
        h, w = s[0].stop - s[0].start, s[1].stop - s[1].start
        if not (lo * 1.5 < h <= most and lo * 1.5 < w <= most):
            continue
        ring = lab[s] == i
        inside = ndimage.binary_fill_holes(ring) & ~ring
        if ring.mean() > 0.45 or inside.mean() < 0.3:
            continue
        _, held = _marks(inked[s] & inside)
        if any(lo <= q[0].stop - q[0].start <= hi or lo <= q[1].stop - q[1].start <= hi for q in held):
            out[s] |= ring
    return _grown(out, 2)


def _writing(dark, k: float, words: Sequence[Sequence[int]] = ()):
    """Where the loose small writing of `dark` (True = ink, `k` dots a point) is. A mark is writing when it is small both
    ways and not a box: a column standing on its own is as small, but it has ink all the way round, and it stays. The stroke
    under a room's name, with whatever letters touch it, goes with the name. Whatever touches a wall, a door or a long line
    stays. Worked in bands: a whole sheet's marks numbered at once would take a gigabyte of a small server."""
    import numpy as np
    from scipy import ndimage
    h, w = dark.shape
    gone = np.zeros((h, w), bool)
    printed = _printed(dark, words, k)
    small, longest, reach = SMALL_MARK_PT * k, 110.0 * k, int(12.0 * k)
    lap, step = int(longest) + reach + 2, max(1400, int(4 * longest))
    for y in range(0, h, step):
        y0, y1 = max(0, y - lap), min(h, y + step + lap)
        known = printed[y0:y1]
        band = dark[y0:y1] & ~known
        lab, n = ndimage.label(band, np.ones((3, 3), bool))
        if not n:
            gone[y0:y1] |= known
            continue
        found = ndimage.find_objects(lab)
        size = [(s[0].stop - s[0].start, s[1].stop - s[1].start) for s in found]
        drop = np.zeros(n + 1, bool)
        for i, (sh, sw) in enumerate(size, 1):
            drop[i] = sh < small and sw < small and not (min(sh, sw) >= 4.5 * k and _boxed(lab[found[i - 1]] == i))
        def under(marks):                          # the stroke under a name, with whatever letters touch it
            for i, (sh, sw) in enumerate(size, 1):
                if drop[i] or not ((sh < small and sw <= longest) or (sw < small and sh <= longest)):
                    continue
                s = found[i - 1]
                if sw >= sh:
                    near = marks[max(0, s[0].start - reach):s[0].stop, s[1]].any(axis=0)
                else:
                    near = marks[s[0], max(0, s[1].start - reach):s[1].stop + reach].any(axis=1)
                drop[i] = near.mean() > 0.3
        under(drop[lab] | known)
        touching = _touching_letters(dark[y0:y1], drop[lab] | known, k)
        under(drop[lab] | known | (touching & band))         # its letters may only now be known as letters
        for i, s in enumerate(found, 1):          # cut through by the band's own edge: the next band sees it whole
            if drop[i] and ((s[0].start == 0 and y0 > 0) or (s[0].stop == y1 - y0 and y1 < h)):
                drop[i] = False
        out = drop[lab]
        lost = _grown(out, 2) & (out | (lab == 0))
        lost |= touching | known
        lost |= _bubbles(dark[y0:y1], lost, k)
        # what the band's own edge cuts through is left to the next band, which sees it whole
        edge = int(BUBBLE_PT * k) + 2
        gone[y0:y1][(0 if y0 == 0 else edge):(None if y1 == h else -edge)] |= lost[(0 if y0 == 0 else edge):(None if y1 == h else -edge)]
    return gone


def _openings(wall, runs, piers):
    """The doorways between two pieces of wall that stand in one line: gaps up to ten feet (an inch a dot), as a mask, with the short
    piers at their ends. A shop's front or a garage is often joined to the rest of its building by nothing else. A pier (`piers`, a foot
    or more of wall) counts only where it is joined to a wall: a mark or a letter leads nowhere. Where a wall runs across at BOTH ends of
    the gap nothing is open: those are two buildings, or two drawings on one sheet, side by side."""
    import numpy as np
    from scipy import ndimage
    near = ndimage.maximum_filter(wall.view(np.uint8), 19, mode="constant").astype(bool)
    out = np.zeros_like(wall)
    for i, lay in ((0, 1), (1, 0)):                # the walls that run across the sheet, and those that run up it
        lab, _ = _marks(piers[i])
        ids = np.unique(lab[near])
        r = (runs[i] & wall) | np.isin(lab, ids[ids > 0])
        gap = ~r & ~_runs(~r, 121, lay)
        shut = _runs(runs[1 - i] & wall, 60, 1 - lay)
        size = wall.shape[lay]
        for s in _marks(gap)[1]:
            a, b = s[lay].start, s[lay].stop
            if a == 0 or b == size or b - a < 18 or s[1 - lay].stop - s[1 - lay].start > 30:
                continue
            ends = []
            for lo, hi in ((a - 20, a + 6), (b - 6, b + 20)):
                at = [slice(max(0, s[1 - lay].start - 6), s[1 - lay].stop + 6)] * 2
                at[lay] = slice(max(0, lo), hi)
                ends.append(shut[tuple(at)].any())
            if not all(ends):
                wide = list(s)
                wide[lay] = slice(max(0, a - 1), b + 1)
                out[tuple(wide)] |= gap[tuple(wide)]
        if i == 0:
            first = r
    return out, first | r


def whole_plan(grey, core: Sequence[float], per_ft: float, words: Sequence[Sequence[float]] = ()):
    """Where on a sheet the plan is that the `core` rectangle is a part of, as a mask over `grey` (paper white). A wall is two lines up to
    14 inches apart, or a filled strip: those are followed from the core on, across gaps up to a foot and a half and across the doorways in
    them, and what they stand round is the plan. A single line (the lot's edge, a dimension) leads nowhere; an area hatched or filled more than 30 inches each way
    (the house next door, a title's black box) is no wall; and another drawing on the sheet stands clear of this one. The walls are followed
    from what was read, not from the empty margin round it that the core carries: a table printed close by reaches into that. An arm that
    runs more than ten feet past what was read with no wall across it, and on past the rest of the plan, closes nothing: a pipe in the street, a
    lot line and its curb."""
    import numpy as np
    from PIL import Image
    q = 12.0 / per_ft                              # looked at small, an inch a dot
    h, w = max(8, round(grey.shape[0] * q)), max(8, round(grey.shape[1] * q))
    small = np.array(Image.fromarray(grey).resize((w, h), Image.BOX))
    for x0, y0, x1, y1 in words:
        small[max(0, int(y0 * q)):max(0, int(y1 * q) + 1), max(0, int(x0 * q)):max(0, int(x1 * q) + 1)] = 255
    return _plan_of(small < 205, [int(round(v * q)) for v in core]), q


def _plan_of(ink, c: Sequence[int]):
    """whole_plan, on the sheet's ink an inch a dot; `c` the core there."""
    import numpy as np
    from scipy import ndimage
    h, w = ink.shape
    ink = ink.astype(np.uint8)
    runs, piers = [], []                           # the walls that run across the sheet, and those that run up it; and the short ones
    for ax in (0, 1):
        shut = ndimage.minimum_filter1d(ndimage.maximum_filter1d(ink, 15, axis=ax, mode="constant"), 15, axis=ax, mode="constant")
        thick = _runs(shut, 4, ax)
        runs.append(_runs(thick, 30, 1 - ax))
        piers.append(_runs(thick, 12, 1 - ax))
    wall = runs[0] | runs[1]
    box = lambda m, n, f: f(m.view(np.uint8), n, mode="constant").astype(bool)      # noqa: E731
    solid = box(box(piers[0] | piers[1], 30, ndimage.minimum_filter), 37, ndimage.maximum_filter)      # a table, a title bar: no wall
    wall &= ~solid
    piers = [p & ~solid for p in piers]
    inside = np.zeros((h, w), bool)
    inside[max(0, c[1]):max(0, c[3]), max(0, c[0]):max(0, c[2])] = True
    m = int(round(MARGIN_FT * 12))
    read = np.zeros((h, w), bool)
    read[max(0, c[1] + m):max(0, c[3] - m), max(0, c[0] + m):max(0, c[2] - m)] = True
    doorways, pieces = _openings(wall, runs, piers)
    lab, _ = ndimage.label(box(wall | doorways | (pieces & box(doorways, 3, ndimage.maximum_filter)), 19, ndimage.maximum_filter) | read)
    ids = np.unique(lab[read])
    plan = np.isin(lab, ids[ids > 0])
    far = 120 - m                                  # ten feet, an inch a dot; looked at from outside the margin, clear of the building's own outer wall
    x0, y0, x1, y1 = (max(0, v) for v in c)
    loose = []
    for past_, ax, way in ((np.s_[:, :x0], 1, -1), (np.s_[:, x1:], 1, 1), (np.s_[:y0], 0, -1), (np.s_[y1:], 0, 1)):
        arms, found = _marks(plan[past_])
        across = runs[ax][past_] & wall[past_]
        for i, s in enumerate(found, 1):
            arm = arms[s] == i
            if s[ax].stop - s[ax].start > far and not (across[s] & arm).any():
                loose.append((past_, s, arm, ax, way))
    rest = plan.copy()
    for past_, s, arm, _ax, _way in loose:
        rest[past_][s] &= ~arm
    for past_, s, arm, ax, way in loose:           # one that ends where the rest of the plan ends is a wall of it, whatever closes it there
        ends = np.where(rest.any(axis=1 - ax))[0]
        off = {1: x1, 0: y1}[ax] if way > 0 else 0
        if not len(ends) or (off + s[ax].stop > ends[-1] + 18 if way > 0 else s[ax].start < ends[0] - 18):
            plan[past_][s] &= ~arm
    # a wall of ten feet or more that stands wholly within the plan's own length and width is a wall of it: only glass may join it to the rest
    ys, xs = (np.where((plan | read).any(axis=i))[0] for i in (1, 0))
    if len(ys) and len(xs):
        lab, found = _marks(box(wall, 5, ndimage.maximum_filter))
        for i, s in enumerate(found, 1):
            long_ = max(v.stop - v.start for v in s) >= 120
            if long_ and s[0].start >= ys[0] and s[0].stop <= ys[-1] + 1 and s[1].start >= xs[0] and s[1].stop <= xs[-1] + 1:
                plan[s] |= lab[s] == i
    plan = box(plan, 19, ndimage.maximum_filter) | inside
    # a room is not lost through its own open side: what stands between two walls of the plan, across or up and down, is inside
    past = lambda m, ax: np.maximum.accumulate(m, axis=ax) & np.flip(np.maximum.accumulate(np.flip(m, ax), axis=ax), ax)      # noqa: E731
    return past(plan, 0) | past(plan, 1)


def frame_round(page, core: Sequence[float]) -> Tuple[float, float, float, float]:
    """The part of a sheet the `core` rectangle (dots) stands in, bounded by the sheet's own frame: the lines that run its whole height or
    width, round the drawing and along the title block. What lies beyond one of them belongs to no plan."""
    import numpy as np
    small = np.asarray(page.reduce(4)) < 215
    out = []
    for ax, lo, hi, size in ((0, core[0], core[2], page.width), (1, core[1], core[3], page.height)):
        m = small if ax == 0 else small.T
        n = m.mean(axis=0) if m.shape[1] < 3 else (m[:, :-2] | m[:, 1:-1] | m[:, 2:]).mean(axis=0)
        at = [(int(i) + 1.5) * 4 for i in np.where(n >= 0.9)[0]]
        out.append((max([0.0] + [v + 8 for v in at if v < lo]), min([float(size)] + [v - 8 for v in at if v > hi])))
    return out[0][0], out[1][0], out[0][1], out[1][1]


def picture(page_image: bytes, dpi: float, box_pt: Sequence[float], *, max_edge: Optional[int] = None,
            words: Sequence[Sequence[float]] = (), core_pt: Optional[Sequence[float]] = None, ppf: Optional[float] = None) -> Optional[bytes]:
    """The patch `box_pt` (sheet points, top left origin) of a page image rendered at `dpi`, as a small lossless WebP of a few
    greys: paper is white, ink is dark. `words` are the places (sheet points) of the words printed on the page: their ink goes. A patch that reaches past the sheet's edge is paper there, so the picture always covers
    exactly the patch asked for. With `core_pt` (and the sheet's points a foot) the patch is wider than the plan: the plan is found by
    following its walls from that known part, and the rest of the patch is paper. None when nothing of the patch is on the page."""
    import numpy as np
    from PIL import Image
    img = Image.open(io.BytesIO(page_image))
    said = (img.info.get("dpi") or (0, 0))[0]       # the renderer writes its own dots per inch into the picture: that is the truth
    k = (float(said) if round(said) in (250, 300) else float(dpi)) / 72.0
    if img.format == "JPEG":
        img.draft("L", img.size)       # grey straight from the file. Never at half size: the letters of a word run together there
    img = img.convert("L")
    x0, y0, x1, y1 = (int(round(v * k)) for v in box_pt)
    in_ = [int(v) for v in frame_round(img, [v * k for v in core_pt])] if core_pt and ppf else [0, 0, img.width, img.height]
    cx0, cy0, cx1, cy1 = max(x0, in_[0]), max(y0, in_[1]), min(x1, in_[2]), min(y1, in_[3])
    if cx1 - cx0 < 8 or cy1 - cy0 < 8:
        return None
    a = np.full((y1 - y0, x1 - x0), 255, np.uint8)
    a[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0] = np.asarray(img.crop((cx0, cy0, cx1, cy1)))
    del img
    at = [(int(q[0] * k) - x0, int(q[1] * k) - y0, int(q[2] * k) + 1 - x0, int(q[3] * k) + 1 - y0) for q in words]
    at = [q for q in at if q[2] > 0 and q[3] > 0 and q[0] < a.shape[1] and q[1] < a.shape[0]]
    h, w = a.shape
    r = max(h, w) / float(max_edge or (SEARCH_EDGE if core_pt else MAX_EDGE))
    left = top = 0
    if core_pt and ppf:
        plan, q = whole_plan(a, [v * k - o for v, o in zip(core_pt, (x0, y0, x0, y0))], float(ppf) * k, at)
        ys, xs = np.where(plan.any(axis=1))[0], np.where(plan.any(axis=0))[0]
        if len(ys):
            # only the piece with the plan on it is worked on; its corner stands on a whole dot of the finished picture
            step = max(1.0, r)
            left, top = int(int(xs[0] / q) / step), int(int(ys[0] / q) / step)
            bx, by = int(round(left * step)), int(round(top * step))
            a = a[by:min(h, int((ys[-1] + 1) / q) + 1), bx:min(w, int((xs[-1] + 1) / q) + 1)]
            rows, cols = (np.minimum(((np.arange(n) + o) * q).astype(int), m - 1) for n, o, m in zip(a.shape, (by, bx), plan.shape))
            for i in range(0, a.shape[0], 512):
                a[i:i + 512][~plan[rows[i:i + 512]][:, cols]] = 255
            at = [(u0 - bx, v0 - by, u1 - bx, v1 - by) for u0, v0, u1, v1 in at if u1 > bx and v1 > by and u0 < bx + a.shape[1] and v0 < by + a.shape[0]]
    full = (max(1, round(w / r)), max(1, round(h / r))) if r > 1 else (w, h)
    a[_writing(a < INK, k, at)] = 255
    a[a > 235] = 255
    h, w = a.shape
    im = Image.fromarray(a)
    # a hairline thinner than a dot has gone grey in the scaling: it is brought back up, evenly for every line
    up = 1.9 if r > 1 else 1.0
    step = 255.0 / (INKS - 1)
    lut = [255 - int(round(round(255 * min(1.0, ((255 - v) / 255.0) * up) ** (0.8 if r > 1 else 1.0) / step) * step)) for v in range(256)]
    if r > 1:
        im = im.resize((max(1, round(w / r)), max(1, round(h / r))), Image.BOX)
    im = im.point(lut)
    if im.size != full:
        sheet = Image.new("L", full, 255)
        sheet.paste(im, (left, top))
        im = sheet
    buf = io.BytesIO()
    im.save(buf, format="WEBP", lossless=True, quality=60, method=4)
    return buf.getvalue()


def _edge_points(solids: Sequence[Sequence[float]]):
    """Eight points along each of the two long edges of every solid: (x, z, runs across?) as arrays."""
    import numpy as np
    q = np.asarray(solids, float).reshape(-1, 4)
    x0, z0, x1, z1 = q.T
    across = (x1 - x0) >= (z1 - z0)
    t = np.linspace(0.1, 0.9, 8)[None, :]
    along_x, along_z = x0[:, None] + (x1 - x0)[:, None] * t, z0[:, None] + (z1 - z0)[:, None] * t
    xs = np.concatenate([np.where(across[:, None], along_x, e[:, None]) for e in (x0, x1)], axis=1)
    zs = np.concatenate([np.where(across[:, None], e[:, None], along_z) for e in (z0, z1)], axis=1)
    return xs.ravel(), zs.ravel(), np.repeat(across, 16)


def _near_ink(shade, reach: int):
    """Where a drawn line is within `reach` dots: looking up and down, and looking left and right."""
    import numpy as np
    ink = (shade < 170).astype(np.int32)
    def near(a):
        c = np.cumsum(np.pad(a, ((reach + 1, reach), (0, 0))), axis=0)
        return (c[2 * reach + 1:] - c[:-(2 * reach + 1)]) > 0
    return near(ink), near(ink.T).T


def _share(near, box_ft, s: float, pts, shift_ft=(0.0, 0.0)) -> Optional[float]:
    import numpy as np
    xs, zs, across = pts
    up, side = near
    u = np.rint((xs + shift_ft[0] - box_ft["x0"]) * s).astype(int)
    v = np.rint((zs + shift_ft[1] - box_ft["z0"]) * s).astype(int)
    on = (u >= 0) & (u < up.shape[1]) & (v >= 0) & (v < up.shape[0])
    if not on.any():
        return None
    u, v, across = u[on], v[on], across[on]
    return float(np.where(across, up[v, u], side[v, u]).mean())


#: fewer solids than this cannot tell a good place from a bad one
FIT_MIN_SOLIDS = 6
#: the least share of edges on a line; and how far off (feet) the best place may be found
FIT_LEAST, FIT_OFF_FT = 0.6, 0.5


def lines_up(webp: bytes, box_ft: Dict[str, float], solids: Sequence[Sequence[float]]) -> Tuple[bool, Dict[str, Any]]:
    """Whether the picture sits under the parts drawn on it, by looking: the parts are tried where they are and up to 3 ft to
    every side, and the best place must be where they are. A plan full of lines catches many edges anywhere, so the share alone
    proves nothing; a wrong place is one where another place fits better. Too few parts to tell: the stored alignment stands."""
    import numpy as np
    from PIL import Image
    solids = [tuple(float(v) for v in q) for q in solids]
    if len(solids) < FIT_MIN_SOLIDS:
        return True, {"looked": len(solids)}
    shade = np.asarray(Image.open(io.BytesIO(webp)).convert("L"))
    s = shade.shape[1] / (box_ft["x1"] - box_ft["x0"])
    near, pts = _near_ink(shade, max(2, int(round(0.2 * s)))), _edge_points(solids)
    here = _share(near, box_ft, s, pts)
    if here is None:
        return True, {"looked": 0}
    best, at = here, (0.0, 0.0)
    steps = (-3, -2, -1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2, 3)
    for dx in steps:
        for dz in steps:
            got = _share(near, box_ft, s, pts, (dx, dz))
            if got is not None and got > best + 0.02:
                best, at = got, (dx, dz)
    ok = here >= FIT_LEAST and max(abs(at[0]), abs(at[1])) <= FIT_OFF_FT
    return ok, {"looked": len(solids), "here": round(here, 3), "best": round(best, 3), "best_at_ft": at}
