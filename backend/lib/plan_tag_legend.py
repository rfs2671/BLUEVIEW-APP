"""WHICH OUTLINE IS WHOSE: the tag each kind of thing carries, as the set's own legend draws it.

    kinds(pages)                 {"door": {"look", "label", "sheet"}, "window": ..., "wall": ...}; a kind drawn two ways is left out
    told_apart(kind, found, mark)   None, or why this kind's tag cannot be told from another kind's for this mark
    read_by_legend(pages, legends, fams)   settles each door and window mark's outline on the plans by it, before they are proven
    without_samples(pages)       takes the legend's own samples out of the pages' tags
    another_kinds(page, mark, x, y)   a printed place that stands in the outline the legend gives another kind of thing

A door numbered by room (DOOR 201) prints a bare number, and a bare number is also a room's, an apartment's and a dimension's;
W1 is a window type and a wall type on one plan. What tells them apart on the drawing is the outline, and a legend says it in
words: an outline with a sample mark in it, and beside it DOOR TAG, WINDOW TAG, WALL TAG. Only such a row is taken: the words
are a closed list, and the outline is the one directly to the left of them.

A LOOK is measured, not named: the shape (lib.plan_tag_symbols.shape_of), and for a box whether it is long or even and
whether its ends are round, so a door's pill, an apartment's rounded square and a room's plain box are three looks.
Pure: no database, no model."""
from __future__ import annotations

import logging
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

log = logging.getLogger(__name__)

_KIND = {"DOOR": "door", "DOORS": "door", "WINDOW": "window", "WINDOWS": "window", "WALL": "wall", "WALLS": "wall", "PARTITION": "wall",
         "PARTITIONS": "wall", "ROOM": "room", "ROOMS": "room", "SPACE": "room", "APARTMENT": "apartment", "APT": "apartment",
         "UNIT": "apartment", "DWELLING": "apartment", "COLUMN": "column", "GRID": "grid", "FLOOR": "floor", "CEILING": "ceiling",
         "EQUIPMENT": "equipment", "FIXTURE": "equipment", "APPLIANCE": "equipment", "LOUVER": "louver", "STOREFRONT": "storefront",
         "KEYNOTE": "note", "NOTE": "note", "REVISION": "revision", "STAIR": "stair", "FINISH": "finish", "ACCESSORY": "equipment"}
_SAYS_TAG = {"TAG", "TAGS", "NUMBER", "NUMBERS", "NO", "MARK", "MARKS", "SYMBOL", "SYMBOLS", "TYPE", "TYPES", "DESIGNATION", "ID",
             "IDENTIFICATION", "INDICATOR", "KEY", "BUBBLE", "REFERENCE", "LABEL"}
_ALSO = {"NEW", "EXISTING", "INTERIOR", "EXTERIOR", "TYPICAL", "PROPOSED", "UNIT", "SEE", "REFER", "TO", "THE", "SCHEDULE", "SCHEDULES", "FOR",
         "ASSEMBLY", "AND", "&", "OR", "SHEET", "DETAILS"}
#: points: a sample stands this near the words that explain it
REACH_PT = 60.0
#: a box at least this many times as long as it is high is long; one filling less than this of its frame has round ends
LONG, ROUND_FILL = 1.3, 0.955

Look = Tuple[str, ...]
Box = Tuple[float, float, float, float]


def kind_said(text: str) -> Optional[str]:
    """The kind of thing a legend's words name a tag of ("DOOR TAG", "WALL TYPE, SEE SCHEDULE"); None for any other words."""
    toks = [t for t in re.split(r"[\s,.:;()/\-]+", text.upper()) if t]
    kinds = [_KIND[t] for t in toks if t in _KIND]
    if not toks or len(toks) > 8 or not kinds or not any(t in _SAYS_TAG for t in toks):
        return None
    if any(t not in _KIND and t not in _SAYS_TAG and t not in _ALSO for t in toks):
        return None
    head = [k for k in kinds if not (k == "apartment" and len(set(kinds)) > 1)]
    return head[0] if len(set(head)) == 1 else None


def _fill(small: Sequence[Dict[str, Any]], box: Sequence[float]) -> Optional[float]:
    """How much of its frame the dark outline standing on the frame's own edge fills; None when nothing is drawn there."""
    from lib import plan_mark_outlines as pmo, plan_tag_symbols as pts
    x0, y0, x1, y1 = box
    ps = []
    for d in small:
        r = d["rect"]
        if r[0] < x0 - 0.6 or r[1] < y0 - 0.6 or r[2] > x1 + 0.6 or r[3] > y1 + 0.6:
            continue
        if r[0] > x0 + 0.6 and r[1] > y0 + 0.6 and r[2] < x1 - 0.6 and r[3] < y1 - 0.6:
            continue
        for piece in pmo._pieces(d):
            ps += piece
        for it in d.get("items") or []:
            if it[0] == "re":
                q = it[1]
                ps += [(q[0], q[1]), (q[2], q[1]), (q[2], q[3]), (q[0], q[3])]
    hull = pts._hull(ps)
    if len(hull) < 4:
        return None
    hx0, hx1 = min(p[0] for p in hull), max(p[0] for p in hull)
    hy0, hy1 = min(p[1] for p in hull), max(p[1] for p in hull)
    if hx1 - hx0 < 0.9 * (x1 - x0) or hy1 - hy0 < 0.9 * (y1 - y0):
        return None
    return pts._area(hull) / ((hx1 - hx0) * (hy1 - hy0))


def look_of(shape: str, box: Sequence[float], fill: float) -> Look:
    if shape != "rect":
        return (shape,)
    w, h = box[2] - box[0], box[3] - box[1]
    return ("rect", "long" if max(w, h) >= LONG * min(w, h) else "even", "round" if fill < ROUND_FILL else "square")


def look_words(look: Look) -> str:
    if look[0] != "rect":
        return look[0]
    return {("long", "round"): "long box with round ends", ("even", "round"): "round-cornered box", ("long", "square"): "long box",
            ("even", "square"): "square box"}[look[1:]]


def outlined(page) -> List[Dict[str, Any]]:
    """[{"text", "x", "y", "box", "shape", "look"}]: every printed word of the page inside an outline that is DRAWN round it. A
    white patch laid under a tag's number is no outline. Read once a page."""
    kept = getattr(page, "_outlined_words", None)
    if kept is not None:
        return kept
    from lib import plan_openings as popen, plan_tag_symbols as pts
    boxes = pts.word_frame(page)[0] or []
    small = [d for d in page.drawings if d.get("rect") and pts._is_dark(d.get("colour"))
             and max(d["rect"][2] - d["rect"][0], d["rect"][3] - d["rect"][1]) <= pts.MAX_SYMBOL_PT]
    cells: Dict[Tuple[int, int], List[Any]] = {}
    for d in small:
        r = d["rect"]
        for i in range(int(r[0] // 40), int(r[2] // 40) + 1):
            for j in range(int(r[1] // 40), int(r[3] // 40) + 1):
                cells.setdefault((i, j), []).append(d)
    out: List[Dict[str, Any]] = []
    # (one level letter is taller than it is wide, and is no word turned on its side: its box is taken at its middle)
    level = [w if len(str(w[0])) != 1 or w[5] != "ltr" or w[3] - w[1] >= w[4] - w[2] else
             (w[0], w[1], (w[2] + w[4] - w[3] + w[1]) / 2, w[3], (w[2] + w[4] + w[3] - w[1]) / 2, *w[5:]) for w in boxes]
    rings = pts._ring_symbols(page.drawings, level)
    whole = popen.tag_symbols_of(page)["symbols"]
    for s in list(rings) + [s for s in whole if s.get("shape")]:
        b = s["box"]
        if any(o["text"] == s["text"] and math.hypot(o["x"] - s["x"], o["y"] - s["y"]) < 8 for o in out):
            continue
        near = {id(d): d for i in range(int(b[0] // 40), int(b[2] // 40) + 1) for j in range(int(b[1] // 40), int(b[3] // 40) + 1)
                for d in cells.get((i, j), ())}
        fill = _fill(list(near.values()), b)
        if fill is not None:
            shape = s.get("drawn") or s["shape"]
            out.append({"text": s["text"], "x": s["x"], "y": s["y"], "box": tuple(b), "shape": shape, "look": look_of(shape, b, fill)})
    try:
        page._outlined_words = out
    except AttributeError:
        pass
    return out


def _samples(page) -> List[Tuple[str, Dict[str, Any]]]:
    """[(kind, the outlined word)] of the rows of a page's legend."""
    from lib import plan_legend_samples as pls, plan_tag_symbols as pts
    boxes = pts.word_frame(page)[0] or []
    if not any(str(w[0]).upper().strip(".:,") in _SAYS_TAG for w in boxes):
        return []
    if not any(kind_said(t) or kind_said(t.partition(" ")[2]) for t, _b in pls._lines(boxes)):
        return []
    drawn = outlined(page)
    # (the sample's own label is no word of the line beside it)
    within = lambda w: any(s["box"][0] <= (w[1] + w[3]) / 2 <= s["box"][2] and s["box"][1] <= (w[2] + w[4]) / 2 <= s["box"][3] for s in drawn)
    said = [(k, b) for t, b in pls._lines([w for w in boxes if not within(w)]) if (k := kind_said(t))]
    out = []
    for kind, (x0, y0, x1, y1) in said:
        cy, tall = (y0 + y1) / 2, y1 - y0
        left = [s for s in drawn if s["box"][2] <= x0 + 1 and x0 - s["box"][2] <= REACH_PT
                and abs(s["y"] - cy) <= max(0.35 * (s["box"][3] - s["box"][1]), 0.5 * tall)]
        if left:
            s = max(left, key=lambda s: s["box"][2])
            out.append((kind, s))
    return out


def kinds(pages: Sequence[Any]) -> Dict[str, Dict[str, Any]]:
    """What the legends of these pages say. A kind they draw in two looks is `None` under "look": it proves nothing."""
    out: Dict[str, Dict[str, Any]] = {}
    for pg in pages:
        try:
            got = _samples(pg)
        except Exception as e:                      # a legend not read proves nothing
            log.exception("tag legend not read: %r", e)
            continue
        for kind, sample in got:
            look = sample["look"]
            k = out.setdefault(kind, {"look": look, "labels": set()})
            k["labels"].add(str(sample["text"]).upper())
            if k["look"] != look:
                k["look"] = None
    return out


def _letters(mark: str) -> str:
    return re.match(r"[A-Z]*", str(mark).upper()).group(0)


def told_apart(kind: str, found: Dict[str, Dict[str, Any]], mark: str) -> Optional[str]:
    """None when the legend's outline for `kind` is no other kind's that could print this mark; else why not, in words."""
    mine = (found.get(kind) or {}).get("look")
    for other, k in sorted(found.items()):
        if other != kind and mine and k["look"] == mine and any(_letters(s) == _letters(mark) for s in k["labels"]):
            return f"the legend draws a {kind}'s tag and a {other}'s tag in the same outline ({look_words(mine)})"
    return None


#: the word after a number that makes it a measured amount, in no tag ("104 SF"). Closed.
_AMOUNT = {"SF", "S.F.", "SQ", "SQ.", "SQFT", "CF", "CFM", "GSF", "NSF", "ZFA", "PSF", "PSI", "LBS", "LB", "LF", "MM", "GAL", "GPM", "AMP", "AMPS", "KW", "BTU",
           "PERSONS", "OCC", "OCC.", "OCCUPANTS"}


def _sits(s: Dict[str, Any], x: float, y: float) -> bool:
    return s["box"][0] - 1 <= x <= s["box"][2] + 1 and s["box"][1] - 1 <= y <= s["box"][3] + 1


def another_kinds(page, mark: str, x: float, y: float) -> Optional[str]:
    """The kind of thing whose outline, as the set's legend draws it, the mark is printed in at (x, y), when the mark's own kind
    has another outline there; "legend" for the legend's own sample, "amount" for a number with its unit after it. None for every
    other place, and always None on a set whose legend does not say: that place is asked about."""
    known, settled = shared(page)
    if not known or mark not in known["kind_of"]:
        return None
    mine = known["kind_of"][mark]
    if any(_sits(s, x, y) for s in known["samples"]):
        return "legend"
    if any(s["text"] == mark and s["shape"] == known["kinds"][mine]["look"][0] and _sits(s, x, y) for s in (settled or {}).get("symbols") or []):
        return None                                         # read in its own outline, however that was found
    for s in outlined(page):
        if s["text"] == mark and _sits(s, x, y):
            if s["look"] == known["kinds"][mine]["look"]:
                return None
            other = [k for k, v in sorted(known["kinds"].items()) if k != mine and v["look"] == s["look"]]
            return other[0] if other else None
    if mark.isdigit():
        from lib import plan_tag_symbols as pts
        words = pts.word_frame(page)[0] or []
        here = next((w for w in words if re.fullmatch(mark + r"(?:['\"\u2032\u2033].*)?", str(w[0])) and w[1] - 1 <= x <= w[3] + 1
                     and w[2] - 1 <= y <= w[4] + 1), None)
        if here is not None and str(here[0]) != mark:
            return "amount"                                 # 105'-6" of lot line
        if here is not None and any(str(w[0]).upper() in _AMOUNT and abs(w[2] - here[2]) < 2 and 0 < w[1] - here[3] < 1.2 * (here[4] - here[2])
                                    for w in words):
            return "amount"
    return None


def share(pages: Sequence[Any]) -> None:
    """The reading opens a sheet anew for each step (plan_glyph_pass.masked): what the legend settled on it goes with it."""
    for pg in pages:
        known, kept = getattr(pg, "_tag_legend", None), getattr(pg, "_tag_ocr_shared", None)
        if known and kept:
            kept[0][("tag legend", kept[1])] = (known, getattr(pg, "_tag_symbols_cache", None))


def shared(page) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """(what the legend settled on this sheet, its tag symbols as settled), or (None, None)."""
    known = getattr(page, "_tag_legend", None)
    if known:
        return known, getattr(page, "_tag_symbols_cache", None)
    kept = getattr(page, "_tag_ocr_shared", None)
    try:
        return kept[0].get(("tag legend", kept[1])) or (None, None) if kept else (None, None)
    except (TypeError, IndexError, AttributeError):
        return None, None


def without_samples(pages: Sequence[Any]) -> None:
    """The legend's own sample is no tag, by whatever reading it was found."""
    for pg in pages:
        known, got = getattr(pg, "_tag_legend", None), getattr(pg, "_tag_symbols_cache", None)
        if known and got and known["samples"]:
            pg._tag_symbols_cache = dict(got, symbols=[s for s in got["symbols"] if not any(_sits(p, s["x"], s["y"]) for p in known["samples"])])


def read_by_legend(pages: Sequence[Any], legends: Sequence[Any], fams: Dict[str, Dict[str, Any]]) -> None:
    """Where the set's legend draws a door's or a window's tag, each mark of those schedules is held to that outline:

      * a bare number (door 201) printed in the door's outline is that door's tag, and nowhere else;
      * W1 in the window's outline is the window, and W1 in the wall's is the wall type;
      * a kind whose outline another kind shares for such marks is left unproven, and the reason is said ("by_legend").

    Changes `fams` ("shapes" and "by_legend") and the pages' cached tag symbols. A shape the schedule itself draws stands as it
    is; a set with no such legend is not touched."""
    from lib import plan_openings as popen, plan_schedule_marks as psm
    found = kinds([*pages, *legends])
    fams_ = [(n, f) for n, f in sorted(fams.items()) if f.get("kind") in found and (f.get("tags") or f.get("numeric"))]
    if not fams_:
        return
    settled: Dict[str, str] = {}
    looks: Dict[str, Look] = {}
    for _name, f in fams_:
        kind, says = f["kind"], f.setdefault("by_legend", {})
        have = f.get("shapes") or {}
        look = found[kind]["look"]
        for t in [*(f.get("tags") or []), *(f.get("numeric") or [])]:
            if have.get(t):
                continue
            if look is None:
                says[t] = f"the legends of the set draw a {kind}'s tag in more than one outline"
                continue
            clash = told_apart(kind, found, t)
            if clash:
                says[t] = clash
                continue
            settled[t], looks[t] = kind, look
    others = {v["look"]: k for k, v in found.items() if v["look"]}
    samples = {id(pg): [s for _k, s in _samples(pg)] for pg in pages}
    drawn: Dict[str, set] = {}
    for pg in pages:
        for s in outlined(pg):
            if s["text"] in settled and not any(_sits(p, s["x"], s["y"]) for p in samples[id(pg)]):
                drawn.setdefault(s["text"], set()).add(s["look"])
    for _name, f in fams_:
        for t in [*(f.get("tags") or []), *(f.get("numeric") or [])]:
            if settled.get(t) != f["kind"]:
                continue
            seen = drawn.get(t) or set()
            only_others = bool(seen) and all(others.get(v) not in (None, f["kind"]) for v in seen)
            if looks[t] in seen or psm.is_numeric(t):
                f["shapes"] = {**(f.get("shapes") or {}), t: looks[t][0]}
            # (a lettered mark drawn in an outline that is no kind's in the legend is left to the plans' own proof; a number whose
            # outline something is drawn across has a second look: lib.plan_mark_outlines)
            if looks[t] not in seen:
                if psm.is_numeric(t) or only_others:
                    f["by_legend"][t] = f"the legend draws a {f['kind']}'s tag as a {look_words(looks[t])}, and no plan prints {t} in one" + (
                        f" (it is printed in the outline of a {others[next(iter(seen))]}'s tag)" if only_others and not psm.is_numeric(t) else "")
                if not psm.is_numeric(t):
                    settled.pop(t)
    for pg in pages:
        pg._tag_legend = {"kinds": found, "kind_of": dict(settled), "samples": samples[id(pg)]}
        got = popen.tag_symbols_of(pg)
        if got.get("why"):
            continue
        rings = [s for s in outlined(pg) if settled.get(s["text"]) and s["look"] == looks[s["text"]]
                 and not any(_sits(s, p["x"], p["y"]) for p in samples[id(pg)])]
        keep = []
        for s in got["symbols"]:
            t = s["text"]
            if any(_sits(p, s["x"], s["y"]) for p in samples[id(pg)]):
                continue                                    # the legend's own sample is no tag
            ring = next((r for r in rings if r["text"] == t and _sits(r, s["x"], s["y"])), None)
            if ring is not None:
                ring["was"] = s
                continue
            if t in settled and s["shape"] == looks[t][0]:  # a box, and not the box the legend gives it
                s = dict(s, shape="other outline", drawn=s["shape"])
            keep.append(s)
        for r in rings:
            was = r.pop("was", None) or {}
            keep.append({"lines": was.get("lines") or (), **{k: r[k] for k in ("text", "x", "y", "box", "shape")},
                         "table": bool(was.get("table")), **({"grid": True} if was.get("grid") else {})})
        # a door's number no schedule lists, in the door's own outline: it is named, not dropped
        door = (found.get("door") or {}).get("look")
        if door and any(psm.is_numeric(t) for t, k in settled.items() if k == "door"):
            for s in outlined(pg):
                if s["look"] == door and psm.is_numeric(s["text"]) and s["text"] not in settled \
                        and not any(_sits(p, s["x"], s["y"]) for p in samples[id(pg)]):
                    for k in keep:
                        if k["text"] == s["text"] and _sits(s, k["x"], k["y"]):
                            k["door_number"] = True
        pg._tag_symbols_cache = dict(got, symbols=keep)
