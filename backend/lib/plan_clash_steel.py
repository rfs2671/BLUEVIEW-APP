"""STEEL: every place where a pipe, a window or a door meets the steel the structural plan draws, as one item a place.

THREE COMPARISONS, on the rows the title gate kept (`ctx.gated`):
  1. pipes in a braced wall or frame. lib.plan_clash.check measures them piece by piece, floor by floor, and stores one flag per floor, system
     and end post. A person has ONE place there: the wall. Here they become one item over all its floors, with its pipe tags; `replaces`
     names the flags it stands for, and the reader's list leaves those out (the stored flags and the review queue stay as they are).
  2. pipes that go up and down, against the steel beams, posts and bearing walls of the same floor.
       a beam   carries this floor from below, so a pipe that goes down through the floor is in it. For the engineer when the circle reaches
                into the beam by more than the two line-ups can be off AND the pipe is shown to go down (its note says so, or a lower
                floor's plan draws the same tag at the same place). Otherwise to check on site.
       a post   stands on this floor: the same, without the question which way the pipe goes.
       a bearing wall  is where pipes often stand, between two studs, but its top and bottom track is cut: always to check on site.
  3. windows and doors of the architect's plan in the way of a post or a braced wall. A post at the edge of an opening is how openings are
     built, so only an overlap larger than the line-up error counts.
One item per place over all its floors. Only what is drawn is said: no size, no height."""
from __future__ import annotations

import logging
import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_more as M
from lib import plan_riser_tags as RT

logger = logging.getLogger(__name__)

KIND_FRAME, KIND_MEMBER, KIND_OPENING = "pipes_in_steel_frame", "steel_members", "steel_openings"

#: pipes in one member of one floor, this near one another, are one place; the same place on another floor stands within SAME_IN (in)
TOGETHER_IN, SAME_IN = 48.0, 24.0
#: a pipe within this of a circle that carries a tag is that circle, drawn twice (page points)
SAME_CIRCLE_PT = 3.0
#: a window: how long its frame is, how far apart its outer lines are, and how near together its lines start and end (in)
WINDOW_LONG_IN, WINDOW_DEEP_IN, WINDOW_END_IN = (18.0, 180.0), (3.0, 20.0), 2.5
#: lines this far apart are the treads of a stair, not the lines of a window: no building stair has a shallower tread (in)
TREAD_IN = 8.0
#: an overlap of a post or a braced wall with an opening under this is how a jamb is built, whatever the line-up (in)
JAMB_IN = 2.0

_ELEMENT = {"beam": "beam", "header": "beam", "post": "post", "bearing_wall": "wall"}
_WORD = {"beam": "steel beam", "post": "steel post", "wall": "steel bearing wall"}
_KIND_WORDS = {"sanitary": "drain", "vent": "vent", "storm": "storm drain", "cold water": "cold water", "hot water": "hot water",
               "hot water return": "hot water return", "domestic water": "water", "water": "water", "gas": "gas", "drain": "drain"}


# ── helpers ────────────────────────────────────────────────────────────────

def _material(r: dict) -> Any:
    return (r.get("attrs") or {}).get("material")


def is_steel(r: dict) -> bool:
    return bool(r.get("polygon_a")) and _material(r) != "concrete" and (r.get("attrs") or {}).get("drawn_as") != "below"


def _floors(fl: Iterable[str]) -> List[str]:
    from lib import plan_floor_order as FO
    return FO.ordered(list(fl))


def _said(fl: Iterable[str]) -> str:
    from lib.plan_clash import floors_words
    return floors_words(_floors(fl))


def _list(xs: Sequence[str]) -> str:
    xs = list(dict.fromkeys(x for x in xs if x))
    return "" if not xs else xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _natural(tags: Iterable[str]) -> List[str]:
    return sorted(set(tags), key=lambda t: [int(v) if v.isdigit() else v for v in re.split(r"(\d+)", str(t))])


def _box(poly) -> Tuple[float, float, float, float]:
    xs, ys = [float(p[0]) for p in poly], [float(p[1]) for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def _mid(poly) -> Tuple[float, float]:
    b = _box(poly)
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _floor(level: Any) -> str:
    from lib.plan_clash_concrete import floor_of_level
    return floor_of_level(level)


NO_SCALE = "one clear scale could not be read on this plan, so nothing on it is measured in inches"


def _scale(ctx: M.Ctx, a_pid: Any) -> Optional[float]:
    """Page points per real inch of an architect's plan: what the pass read on it, or what its door reader read. None when neither did: nothing is
    then measured in inches on it, and no width is printed."""
    v = ctx.scales.get(str(a_pid))
    if v:
        return float(v)
    for r in ctx.doors:
        if str(r.get("page_id")) == str(a_pid) and r.get("pt_per_ft"):
            return float(r["pt_per_ft"]) / 12.0
    return None


def _reach(ctx: M.Ctx, a_pid: Any) -> float:
    """Points per inch to look round a place with, when what is found is not measured: the plan's own scale, or the one the line-up is counted in."""
    from lib.plan_structure_vs_arch import REG_PT_PER_IN
    return _scale(ctx, a_pid) or REG_PT_PER_IN


def _error_pt(*regs: Optional[dict]) -> Optional[float]:
    """How far the line-ups together can have moved a thing, in page points; None when one of them does not say."""
    from lib.plan_structure_vs_arch import REG_PT_PER_IN
    got = [(r or {}).get("max_in") for r in regs]
    return None if any(v is None for v in got) else sum(float(v) for v in got) * REG_PT_PER_IN


def _near(ctx: M.Ctx, a_pid: Any, x: float, y: float) -> str:
    from lib.plan_clash_boxes import _near_rooms
    return _near_rooms((ctx.facts.get("labels") or {}).get(str(a_pid)) or [], x, y, _reach(ctx, a_pid)).lower()


def _kind_of(system: Any) -> str:
    return _KIND_WORDS.get(str(system or "").lower(), "")


def _pipes_said(tags: Sequence[str], kinds: Sequence[str]) -> str:
    """"the drain and vent pipes S-3, S-4 and V-3"."""
    k = _list([v for v in kinds if v])
    one = len(tags) == 1
    return f"the {k + ' ' if k else ''}pipe{'' if one else 's'}{' ' + _list(tags) if tags else ''}"


# ── one spot of the building on several floors' plans ──────────────────────

def frame_shifts(rows: Sequence[dict], stacks: Sequence[dict]) -> Dict[str, Tuple[float, float]]:
    """{architect page: how its points move onto the first page's}, from what the floors share: the tagged braced walls, and the pipe tags a
    sheet draws once. A page is left out unless two of them, or most of them, agree: its places are then never joined with another floor's."""
    spots: Dict[str, Dict[Any, List[Tuple[float, float]]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r.get("tag") and r.get("polygon_a") and r.get("element") in ("shear_wall", "braced_frame"):
            spots[str((r.get("a_sheet") or {}).get("page_id"))][("wall", r["tag"])].append(_mid(r["polygon_a"]))
    for r in stacks:
        f = r.get("footprint_arch")
        if f and r.get("tag_id"):
            spots[_page_of(r)][("pipe", str(r.get("plumbing_sheet"))[:4], RT.number(r["tag_id"]))].append((f["x"], f["y"]))
    single = {p: {k: v[0] for k, v in s.items() if len(v) == 1} for p, s in spots.items()}
    out: Dict[str, Tuple[float, float]] = {}
    for p in sorted(single, key=lambda p: (-len(single[p]), p)):
        if not out:
            out[p] = (0.0, 0.0)
            continue
        diffs = [(q[0] + out[o][0] - single[p][k][0], q[1] + out[o][1] - single[p][k][1]) for o in out for k, q in single[o].items() if k in single[p]]
        if not diffs:
            continue
        best = max(diffs, key=lambda d: sum(math.dist(d, e) <= 6.0 for e in diffs))
        same = [e for e in diffs if math.dist(best, e) <= 6.0]
        if len(same) >= 2 and 2 * len(same) > len(diffs):
            out[p] = (float(np.median([e[0] for e in same])), float(np.median([e[1] for e in same])))
    return out


def _page_of(r: dict) -> str:
    return str((r.get("a_sheet") or {}).get("page_id") or r.get("arch_page_id"))


def _moved(shifts: Dict[str, Tuple[float, float]], page: str, xy: Tuple[float, float]) -> Optional[Tuple[float, float]]:
    s = shifts.get(page)
    return None if s is None else (xy[0] + s[0], xy[1] + s[1])


# ── 1. pipes in a braced wall ──────────────────────────────────────────────

def frame_items(ctx: M.Ctx, track: Any, shifts: Dict[str, Tuple[float, float]]) -> List[dict]:
    """One item per braced wall or frame over all its floors, from check's flags and its places within the drawing error."""
    from lib import plan_clash as C
    rows = [dict(f, _sure=sure) for key, sure in (("flags", True), ("within_tolerance", False)) for f in ctx.result.get(key) or []
            if f.get("track") == track and not f.get("concrete") and (f.get("of_kind") or f.get("kind")) in C.KINDS and (f.get("frame") or {}).get("polygon_a")]
    groups: List[List[dict]] = []
    for f in rows:
        fr, page = f["frame"], str((f.get("a_sheet") or {}).get("page_id"))
        at, tol = _mid(fr["polygon_a"]), SAME_IN * _reach(ctx, page)
        for g in groups:
            q = g[0]
            qp = str((q.get("a_sheet") or {}).get("page_id"))
            qat = _mid(q["frame"]["polygon_a"])
            if q["frame"].get("tag") != fr.get("tag"):
                continue
            if page == qp:
                same = math.dist(at, qat) <= tol
            else:
                a, b = _moved(shifts, page, at), _moved(shifts, qp, qat)
                same = math.dist(a, b) <= tol if a and b else bool(fr.get("tag"))   # one tag on two floors is one wall when no shift can be told
            if same:
                g.append(f)
                break
        else:
            groups.append([f])
    out = []
    for g in groups:
        out.append(_frame_item(ctx, track, g))
    return out


def _pieces_of(fs: Sequence[dict]) -> List[List[List[float]]]:
    return [p["points"] for f in fs for p in f.get("pieces") or [] if len(p.get("points") or []) >= 2]


def _frame_item(ctx: M.Ctx, track: Any, g: List[dict]) -> dict:
    from lib.plan_structure_vs_arch import REG_PT_PER_IN
    fr0 = g[0]["frame"]
    tag = fr0.get("tag")
    wall = fr0.get("element") == "shear_wall"
    name = f"steel braced wall {tag}" if wall and tag else "steel braced wall" if wall else f"steel braced frame{' ' + str(tag) if tag else ''}"
    by: Dict[str, List[dict]] = defaultdict(list)
    for f in g:
        by[_floor(f.get("level"))].append(f)
    floors = _floors(by)
    sure = [fl for fl in floors if any(f["_sure"] for f in by[fl])]
    stacks = {fl: [s for f in by[fl] for s in f.get("stacks") or []] for fl in floors}
    # the reader's picture: the floor with the most pipes told by their tags, a sure one first
    pic = max(floors, key=lambda fl: (fl in sure, len(stacks[fl]), len(by[fl])))
    tags = _natural(str(s["tag_id"]) for v in stacks.values() for s in v if s.get("tag_id"))
    kinds = [k for k in dict.fromkeys([_kind_of(f.get("system")) for f in g] + [_kind_of(x) for v in stacks.values() for s in v for x in s.get("pipe_systems") or []]) if k]
    ends = [fl for fl in floors if any((f.get("of_kind") or f["kind"]) == "pipe_in_hold_down_zone" or any(s.get("hold_down_end") for s in f.get("stacks") or []) for f in by[fl])]
    rounds = {fl: list(dict.fromkeys(_kind_of(f.get("system")) or "" for f in by[fl] for p in f.get("pieces") or [] if p.get("piece") == "upright")) for fl in floors}
    upright = [fl for fl in floors if stacks[fl] or rounds[fl] and fl in sure]        # a circle under the line-up error is "at" the wall, not in it
    a = g[0].get("a_sheet") or {}
    page = {fl: (by[fl][0].get("a_sheet") or {}) for fl in floors}
    ppi = _scale(ctx, page[pic].get("page_id"))
    poly = by[pic][0]["frame"]["polygon_a"]
    b = _box(poly)
    x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    marks = [[s["x"], s["y"], max(float(s.get("r") or 2.0) * 1.5, 4.0)] for s in {(round(s["x"]), round(s["y"])): s for s in stacks[pic]}.values()]
    lines = _pieces_of(by[pic])
    if marks:
        x, y = sum(m[0] for m in marks) / len(marks), sum(m[1] for m in marks) / len(marks)
    elif lines:
        x, y = _mid([q for p in lines for q in p])
    half = (max(190.0, b[2] - x + 40, x - b[0] + 40), max(140.0, b[3] - y + 40, y - b[1] + 40))
    near = _near(ctx, page[pic].get("page_id"), x, y)
    p_sheets = list(dict.fromkeys(str(n) for f in g for n in str((f.get("plumbing") or {}).get("sheet_number") or "").split(", ") if n))
    s_sheets = list(dict.fromkeys(str((f["frame"].get("s_sheet") or {}).get("sheet_number") or "") for f in g))
    said = _pipes_said(tags, kinds)
    how = "in" if upright else "into" if sure else "at"            # a line drawn there may end in the wall: never "across"
    what = f"The plumbing plans draw {said} {how} this wall" if wall else f"The plumbing plans draw {said} {how} this frame"
    why = " The wall keeps the building from swaying, and a hole can cut its steel straps, studs or end posts." if wall else \
        " The frame keeps the building from swaying, and a hole can cut its steel."
    err = max((f["residual_in"] for f in g if f.get("residual_in") is not None), default=None)
    if sure:
        do = "Flag for engineer review before the wall is framed: ask where a pipe may pass."
        if len(sure) < len(floors):
            do += f" On {_said(set(floors) - set(sure))} the overlap is smaller than the line-up error: check on site."
    else:
        do = "The overlap is smaller than the line-up error of the drawings. Check on site that the pipes clear it."
    detail: List[Tuple[str, str]] = []
    for fl in floors:
        fs = by[fl]
        t = _natural(str(s["tag_id"]) for s in stacks[fl] if s.get("tag_id"))
        k = [v for v in dict.fromkeys(_kind_of(f.get("system")) for f in fs if not f.get("pieces") or any(p.get("piece") != "upright" for p in f["pieces"])) if v]
        up = [v for v in rounds[fl] if not t]              # a tagged pipe is named by its tag
        n = _no_list([str((f.get("plumbing") or {}).get("sheet_number") or "") for f in fs])
        deep = max((f.get("overlap_in") or 0.0) for f in fs) > 0
        inches = round(max((f.get("overlap_in") or 0.0) for f in fs) * REG_PT_PER_IN / ppi, 1) if ppi else 0.0
        bits = [f"{_list(t)} stand{'s' if len(t) == 1 else ''} in it" if t else "",
                (f"an upright {(up[0] + ' ') if up[0] else ''}pipe stands {'in' if fl in sure else 'at'} it" if len(up) == 1 else
                 f"upright {_list([v for v in up if v])} pipes stand {'in' if fl in sure else 'at'} it") if up else "", f"{_list(k)} lines are drawn {'in' if deep else 'at the face of'} it" if k else "",
                "some at an end post" if fl in ends else ""]
        detail.append((_cap(_said([fl])), f"{n}: " + "; ".join(v for v in bits if v) + (f"; up to {inches:.1f} in into it" if inches else "")))
    if ends:
        detail.append(("End posts", "The end posts of this wall hold it down: a pipe drawn at one of them is within 2 in of the post"))
    if err is not None:
        detail.append(("Line-up error", f"up to {err * REG_PT_PER_IN / ppi:.1f} in between the drawings") if ppi else ("Inches", NO_SCALE))
    off = list(dict.fromkeys((i.get("stack") or {}).get("tag_id") for i in ctx.result.get("inconsistencies") or []
                             if i.get("track") == track and not i.get("concrete") and i.get("kind") == "drawing_inconsistency" and (i.get("frame") or {}).get("tag") == tag
                             and any(math.dist(_mid(i["frame"]["polygon_a"]), _mid(f["frame"]["polygon_a"])) < 1.0 for f in g)))
    if any(off):
        detail.append(("Drawn in two places", f"{_list([str(v) for v in off if v])}: see the drawing differences"))
    if len(floors) > 1:
        detail.append(("Picture", f"the picture shows {_said([pic])}"))
    title = f"{'Pipes' if tags or len(kinds) != 1 else kinds[0].capitalize() + ' pipes'} drawn {how} {'a ' if not tag else ''}{name}"
    c = _mid(fr0["polygon_a"])
    it = M.item(kind=KIND_FRAME, key=(tag or "", _a_floorless(fr0), round(c[0] / 36), round(c[1] / 36)), track=track, floors=floors,
                sheets=[*p_sheets, *s_sheets, *(page[fl].get("sheet_number") for fl in floors)], tag=", ".join(tags) or None, title=title,
                place=f"{_cap(name)}{', by ' + near if near else ', marked on the picture'}", story=[f"{what} on {_said(floors)}.{why}", do],
                status=M.FLAG if sure else M.SITE, rank=M.STRUCTURE,
                crop=M.picture(page[pic].get("page_id") or a.get("page_id"), page[pic].get("sheet_number"), x, y, half=half, marks=marks, member=poly, runs=lines), detail=detail)
    return dict(it, replaces=[f["flag_id"] for f in g if f.get("flag_id")])


def _a_floorless(fr: dict) -> str:
    return str(fr.get("element"))


def _no_list(xs: Sequence[str]) -> str:
    return _list([M._no(v) for x in xs for v in x.split(", ") if v])


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ── 2. upright pipes against beams, posts and bearing walls ────────────────

def _says_down(r: dict) -> bool:
    from lib.plan_clash_rooms import way
    return way([r]) in ("down", "some")


def _uprights(ctx: M.Ctx, track: Any) -> Dict[str, List[dict]]:
    """{architect page: its upright pipes}: the circles a tag points at, then the read circles without a tag. {x, y, r, tag, kinds, sheet, reg, down}."""
    from lib import plan_clash as C
    out: Dict[str, List[dict]] = defaultdict(list)
    rows = [r for r in ctx.gated.get("plumbing") or [] if r.get("track") == track and r.get("level") != C.BELOW_SLAB_LEVEL]
    for r in rows:
        f = r.get("footprint_arch")
        if r.get("record_type", "stack") == "stack" and f:
            out[_page_of(r)].append({"x": f["x"], "y": f["y"], "r": float(f.get("r") or 2.0), "tag": r.get("tag_id"), "kinds": list(r.get("pipe_systems") or [r.get("system")] or []),
                                     "sheet": r.get("plumbing_sheet"), "p_page": str(r.get("plumbing_page_id")), "reg": r.get("registration"), "down": _says_down(r)})
    for r in rows:
        if r.get("record_type") != "pipe_symbols" or r.get("placement_refused"):
            continue
        have = [(p["x"], p["y"]) for p in out[_page_of(r)] if p["sheet"] == r.get("plumbing_sheet")]
        for s in r.get("symbols") or []:
            at = s.get("at_arch")
            if at and s.get("through") is not False and not any(math.dist(at, h) <= SAME_CIRCLE_PT for h in have):
                out[_page_of(r)].append({"x": float(at[0]), "y": float(at[1]), "r": float(s.get("r") or 2.0), "tag": None, "kinds": [s.get("system")], "sheet": r.get("plumbing_sheet"),
                                         "p_page": str(r.get("plumbing_page_id")), "reg": r.get("registration"), "down": s.get("through") is True})
    return out


def _hits(ctx: M.Ctx, track: Any, pipes: Dict[str, List[dict]], shifts: Dict[str, Tuple[float, float]]) -> Tuple[List[dict], Dict[str, set], int]:
    from lib import plan_clash as C
    out: List[dict] = []
    seen: Dict[str, set] = defaultdict(set)
    loose = 0
    members = [r for r in ctx.gated.get("structure") or [] if r.get("track") == track and r.get("element") in _ELEMENT and is_steel(r)]
    braced = defaultdict(list)
    for r in ctx.gated.get("structure") or []:
        if r.get("track") == track and r.get("element") in C.FRAME_ELEMENTS and is_steel(r):
            braced[_page_of(r)].append(r["polygon_a"])
    # a tag drawn at the same spot on a lower floor's plan: the pipe between them goes through this floor
    where: Dict[Any, List[Tuple[int, Tuple[float, float]]]] = defaultdict(list)
    level_of: Dict[str, str] = {}
    for r in members:
        level_of.setdefault(_page_of(r), _floor(r.get("level")))
    order = {f: n for n, f in enumerate(_floors(level_of.values()))}
    for page, ps in pipes.items():
        for p in ps:
            m = _moved(shifts, page, (p["x"], p["y"]))
            if p["tag"] and m and page in level_of:
                where[p["tag"]].append((order[level_of[page]], m))
    for r in members:
        page, what = _page_of(r), _ELEMENT[r["element"]]
        mine = pipes.get(page) or []
        if not mine:
            continue
        fl = _floor(r.get("level"))
        seen[what].add(fl)
        poly = r["polygon_a"]
        b, ppi = _box(poly), _reach(ctx, page)
        for p in mine:
            if not (b[0] - p["r"] < p["x"] < b[2] + p["r"] and b[1] - p["r"] < p["y"] < b[3] + p["r"]):
                continue
            deep = C.circle_penetration(p["x"], p["y"], p["r"], poly)
            if deep <= 0:
                continue
            if what == "post" and any(C.point_in_poly((p["x"], p["y"]), q) for q in braced[page]):
                continue                                           # an end post of a braced wall is said with the wall
            if what == "wall" and any(C.poly_poly_dist(poly, q) == 0 and C.point_in_poly((p["x"], p["y"]), q) for q in braced[page]):
                continue
            err = _error_pt(p["reg"], r.get("registration"))
            clear = err is not None and deep >= err
            if what == "wall" and (not p["tag"] or not clear):
                loose += 1                                         # fixture pipes in a stud wall: how such a wall is used
                continue
            m = _moved(shifts, page, (p["x"], p["y"]))
            down = p["down"] or bool(p["tag"] and m and any(n < order[fl] and math.dist(m, q) <= SAME_IN / 2 * ppi for n, q in where[p["tag"]]))
            out.append({"row": r, "what": what, "pipe": p, "floor": fl, "page": page, "deep_in": deep / ppi, "err_in": None if err is None else err / ppi, "ppi": ppi, "scaled": _scale(ctx, page) is not None,
                        "sure": clear and (what == "post" or what == "beam" and down), "clear": clear, "down": down, "at": m})
    return out, seen, loose


def _places(hits: List[dict]) -> List[List[dict]]:
    """The hits as places: on one floor the pipes of one member standing together, and one spot in two members; over the floors the same spot."""
    n = len(hits)
    up = list(range(n))

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    for i in range(n):
        a = hits[i]
        for j in range(i + 1, n):
            b = hits[j]
            if a["page"] == b["page"]:
                d = math.dist((a["pipe"]["x"], a["pipe"]["y"]), (b["pipe"]["x"], b["pipe"]["y"])) / a["ppi"]
                one = d <= (TOGETHER_IN if a["row"] is b["row"] else SAME_IN)
            else:
                one = bool(a["at"] and b["at"]) and a["floor"] != b["floor"] and a["pipe"]["tag"] == b["pipe"]["tag"] is not None and math.dist(a["at"], b["at"]) / a["ppi"] <= SAME_IN
            if one:
                up[root(i)] = root(j)
    by: Dict[int, List[dict]] = defaultdict(list)
    for i in range(n):
        by[root(i)].append(hits[i])
    return list(by.values())


def _member_item(ctx: M.Ctx, track: Any, g: List[dict]) -> dict:
    order = {"beam": 0, "post": 1, "wall": 2}
    main = min({h["what"] for h in g}, key=lambda w: (not any(h["sure"] for h in g if h["what"] == w), order[w]))
    mine = [h for h in g if h["what"] == main]
    sure = [h for h in mine if h["sure"]]
    floors = _floors(h["floor"] for h in mine)
    pic = max(floors, key=lambda fl: (sum(h["sure"] for h in mine if h["floor"] == fl), sum(1 for h in mine if h["floor"] == fl)))
    on = [h for h in mine if h["floor"] == pic]
    tags = _natural(str(h["pipe"]["tag"]) for h in g if h["pipe"]["tag"])
    kinds = [k for k in dict.fromkeys(_kind_of(k) for h in g for k in h["pipe"]["kinds"]) if k]
    n = max(len({(round(h["pipe"]["x"]), round(h["pipe"]["y"])) for h in mine if h["floor"] == fl}) for fl in floors)
    loose = max(len({(round(h["pipe"]["x"]), round(h["pipe"]["y"])) for h in mine if h["floor"] == fl and not h["pipe"]["tag"]}) for fl in floors)
    x, y = sum(h["pipe"]["x"] for h in on) / len(on), sum(h["pipe"]["y"] for h in on) / len(on)
    page = on[0]["row"].get("a_sheet") or {}
    near = _near(ctx, on[0]["page"], x, y)
    s_no = _no_list([str((h["row"].get("s_sheet") or {}).get("sheet_number") or "") for h in mine])
    p_no = _no_list([str(h["pipe"]["sheet"] or "") for h in mine])
    word = _WORD[main]
    said = _pipes_said(tags, kinds) if tags else (f"{n} pipes with no tag that could be read" if n > 1 else "a pipe with no tag that could be read")
    if tags and loose:
        said += f", and {loose} pipe{'' if loose == 1 else 's'} with no tag that could be read,"
    one = n == 1 and len(tags) <= 1
    if main == "beam":
        what = f"{p_no} draw{'' if ' and ' in p_no else 's'} {said} where {s_no} draw{'' if ' and ' in s_no else 's'} a steel beam under this floor. A pipe that goes down through the floor there goes through the beam."
    elif main == "post":
        what = f"{p_no} draw{'' if ' and ' in p_no else 's'} {said} where {s_no} draw{'' if ' and ' in s_no else 's'} a steel post. A pipe cannot stand in a post."
    else:
        what = f"{p_no} draw{'' if ' and ' in p_no else 's'} {said} inside a steel stud wall that carries the floor above ({s_no}). The hole cuts the wall's top and bottom track."
    if sure:
        do = f"Flag for engineer review before framing: the pipe or the {main} has to move, or the engineer has to approve the hole."
    elif main == "wall":
        do = "Check on site that the pipe fits between two studs, and ask the engineer before the track is cut."
    elif not all(h["clear"] for h in mine):
        do = f"The overlap is smaller than the line-up error of the drawings. Check on site that the pipe{'' if one else 's'} clear{'s' if one else ''} the {main}."
    else:
        do = f"The drawings do not say whether {'it goes' if one else 'they go'} down through this floor. Check on site before framing."
    known = [h for h in mine if h["scaled"]]
    detail: List[Tuple[str, str]] = [("How far into the " + main, f"up to {max(h['deep_in'] for h in known):.1f} in")] if known else []
    err = [h["err_in"] for h in mine if h["err_in"] is not None]
    detail.append(("Line-up error", "not known" if not err else f"up to {max(h['err_in'] for h in known if h['err_in'] is not None):.1f} in between the drawings"
                   if any(h["err_in"] is not None for h in known) else "smaller than the overlap" if all(h["clear"] for h in mine) else "larger than the overlap"))
    if len(known) < len(mine):
        detail.append(("Inches", NO_SCALE + ("" if not known else f" ({_no_list([str((h['row'].get('a_sheet') or {}).get('sheet_number')) for h in mine if not h['scaled']])})")))
    if len(floors) > 1 or len(tags) > 1:
        for fl in floors:
            t = _natural(str(h["pipe"]["tag"]) for h in mine if h["floor"] == fl and h["pipe"]["tag"])
            far = [h["deep_in"] for h in known if h["floor"] == fl]
            detail.append((_cap(_said([fl])), f"{_list(t) or 'no tag'}" + (f", up to {max(far):.1f} in into the {main}" if far else "")))
    for w in ("beam", "post", "wall"):
        also = _floors(h["floor"] for h in g if h["what"] == w)
        if w != main and also:
            detail.append(("Also at this place", f"it stands in a {_WORD[w]} on {_said(also)}"))
    if len(floors) > 1:
        detail.append(("Picture", f"the picture shows {_said([pic])}"))
    at = min(mine, key=lambda h: (floors.index(h["floor"]), h["pipe"]["x"], h["pipe"]["y"]))
    names = list(dict.fromkeys(str(q["pipe"]["tag"]) for q in g if q["pipe"]["tag"]))
    where = f"{'Pipe' if one else 'Pipes'} {', '.join(tags)}" if names else ("Pipe" if one else "Pipes") + " with no tag that could be read"
    return M.item(kind=KIND_MEMBER, key=(main, tags, round(at["pipe"]["x"] / 24), round(at["pipe"]["y"] / 24)), track=track, floors=floors,
                  sheets=[*(h["pipe"]["sheet"] for h in mine), *((h["row"].get("s_sheet") or {}).get("sheet_number") for h in mine), *((h["row"].get("a_sheet") or {}).get("sheet_number") for h in mine)],
                  tag=", ".join(tags) or None, title=f"{'Pipe' if one else 'Pipes'} drawn in a {word}", place=where + (f", by {near}" if near else ", marked on the picture"),
                  story=[what, do], status=M.FLAG if sure else M.SITE, rank=M.STRUCTURE if main != "wall" else M.OTHER,
                  crop=M.picture(on[0]["page"], page.get("sheet_number"), x, y, marks=[[h["pipe"]["x"], h["pipe"]["y"], max(h["pipe"]["r"] * 1.5, 4.0)] for h in on],
                                 member=on[0]["row"]["polygon_a"], members=[h["row"]["polygon_a"] for h in on[1:] if h["row"] is not on[0]["row"]]), detail=detail)


# ── 3. windows and doors in the way of a post or a braced wall ─────────────

def windows_along(S: np.ndarray, axis: int, at: float, lo: float, hi: float, ppi: float) -> List[Dict[str, float]]:
    """The windows drawn on the wall line `at` (axis 0: it runs in x at y = at; 1: in y at x = at) that reach into lo..hi.

    A window is drawn as its own frame: three lines or more along the wall that start and end together, the outer two a wall's thickness
    apart, closed by a line across at both ends, with nothing hatched between them (a piece of wall is hatched, or has no glass line).
    [{"a0", "a1", "c0", "c1", "lines"}] in page points."""
    if not len(S):
        return []
    a, c = (0, 1) if axis == 0 else (1, 0)
    reach, end = WINDOW_DEEP_IN[1] * ppi, WINDOW_END_IN * ppi
    lo_l, hi_l = WINDOW_LONG_IN[0] * ppi, WINDOW_LONG_IN[1] * ppi
    x0, x1 = np.minimum(S[:, a], S[:, a + 2]), np.maximum(S[:, a], S[:, a + 2])
    y0, y1 = np.minimum(S[:, c], S[:, c + 2]), np.maximum(S[:, c], S[:, c + 2])
    near = (y1 >= at - reach) & (y0 <= at + reach) & (x1 >= lo - hi_l) & (x0 <= hi + hi_l)
    x0, x1, y0, y1 = x0[near], x1[near], y0[near], y1[near]
    along = (y1 - y0 <= 0.25) & (x1 - x0 >= 0.8 * lo_l) & (x1 - x0 <= hi_l) & (x1 > lo) & (x0 < hi)
    R = sorted({(round(float(p), 1), round(float(q), 1), round(float(v), 1)) for p, q, v in zip(x0[along], x1[along], y0[along])})
    out: List[Dict[str, float]] = []
    outer = [r for r in R if r[1] - r[0] >= lo_l]
    for i, u in enumerate(outer):
        for v in outer[i + 1:]:
            if abs(u[0] - v[0]) > 0.5 * ppi or abs(u[1] - v[1]) > 0.5 * ppi:
                continue
            c0, c1 = min(u[2], v[2]), max(u[2], v[2])
            if not (WINDOW_DEEP_IN[0] * ppi <= c1 - c0 <= reach) or not (c0 - 0.5 <= at <= c1 + 0.5):
                continue
            a0, a1 = (u[0] + v[0]) / 2, (u[1] + v[1]) / 2
            glass = sorted({r[2] for r in R if c0 + 0.6 < r[2] < c1 - 0.6 and r[0] >= a0 - 0.5 and r[1] <= a1 + 0.5 and abs(r[0] - a0) <= 4 * end and abs(r[1] - a1) <= 4 * end})
            glass = [g for n, g in enumerate(glass) if n == 0 or g - glass[n - 1] > 0.5]
            if not glass or max(q - p for p, q in zip([c0, *glass], [*glass, c1])) >= TREAD_IN * ppi:
                continue
            across = lambda e: _cover([(max(p, c0), min(q, c1)) for p, q, r, s in zip(y0, y1, x0, x1) if s - r <= 0.25 and abs(r - e) <= 0.5 * ppi and q > c0 and p < c1]) >= 0.3 * (c1 - c0)
            if not (across(a0) and across(a1)):
                continue
            inside = (x0 > a0 + end) & (x1 < a1 - end) & (y1 > c0 + 0.6) & (y0 < c1 - 0.6) & (np.minimum(y1, c1) - np.maximum(y0, c0) >= 0.25 * (c1 - c0))
            if int(inside.sum()) > max(3, (a1 - a0) / (12.0 * ppi)):       # hatching, treads, a run of slats: not glass
                continue
            out.append({"a0": a0, "a1": a1, "c0": c0, "c1": c1, "lines": 2 + len(glass)})
    out.sort(key=lambda w: (-w["lines"], w["a1"] - w["a0"]))
    keep: List[Dict[str, float]] = []
    for w in out:
        if not any(min(k["a1"], w["a1"]) - max(k["a0"], w["a0"]) > 0 for k in keep):
            keep.append(w)
    return sorted(keep, key=lambda w: w["a0"])


def _cover(spans: Sequence[Tuple[float, float]]) -> float:
    got, end = 0.0, -math.inf
    for p, q in sorted(spans):
        if q > max(p, end):
            got += q - max(p, end)
            end = q
    return got


def _doors_on(plan: np.ndarray, poly, ppi: float) -> List[Dict[str, Any]]:
    """The doors whose shut leaf lies in this piece of wall."""
    from lib.plan_clash_rooms import clash_doors
    b = _box(poly)
    n = max(1, int(max(b[2] - b[0], b[3] - b[1]) / (36.0 * ppi)))
    out: List[Dict[str, Any]] = []
    for k in range(n + 1):
        t = k / n
        x, y = b[0] + (b[2] - b[0]) * t, b[1] + (b[3] - b[1]) * t
        if b[2] - b[0] >= b[3] - b[1]:
            y = (b[1] + b[3]) / 2
        else:
            x = (b[0] + b[2]) / 2
        for d in clash_doors(plan, plan, x, y, ppi):
            if all(math.dist(d["hinge"], q["hinge"]) > 8.0 * ppi for q in out):
                out.append(d)
    return out


def openings_at(S: np.ndarray, poly, ppi: float, skew: Optional[List[dict]] = None) -> List[Dict[str, Any]]:
    """The windows and doors this post or braced wall stands in: [{"what", "poly", "wide_in", "over_in", "left_in"}]. `over_in`: how much of the opening's
    width it takes, or how far it stands inside the opening, whichever is less. `skew` collects the doors read here whose opening could not be laid
    along a wall."""
    b = _box(poly)
    w, h = b[2] - b[0], b[3] - b[1]
    out: List[Dict[str, Any]] = []
    axes = (0,) if w > 1.6 * h else (1,) if h > 1.6 * w else (0, 1)
    for axis in axes:
        lo, hi, at = (b[0], b[2], (b[1] + b[3]) / 2) if axis == 0 else (b[1], b[3], (b[0] + b[2]) / 2)
        for q in windows_along(S, axis, at, lo, hi, ppi):
            over = min(hi - q["a0"], q["a1"] - lo)
            box = [[q["a0"], q["c0"]], [q["a1"], q["c0"]], [q["a1"], q["c1"]], [q["a0"], q["c1"]]]
            out.append({"what": "window", "poly": box if axis == 0 else [[y, x] for x, y in box], "wide_in": (q["a1"] - q["a0"]) / ppi, "over_in": over / ppi,
                        "part_in": (min(hi, q["a1"]) - max(lo, q["a0"])) / ppi})
    for d in _doors_on(S, poly, ppi):
        (x0, y0), (x1, y1) = d["hinge"], d["shut"]
        axis = 0 if abs(x1 - x0) >= abs(y1 - y0) else 1
        if abs((y1 - y0) if axis == 0 else (x1 - x0)) > 0.12 * d["leaf_in"] * ppi:
            if skew is not None and all(math.dist(d["hinge"], q["hinge"]) > 8.0 * ppi for q in skew):
                skew.append(d)                                     # its opening does not run along the plan's walls: read, not placed
            continue
        if axis not in axes:
            continue
        a0, a1 = sorted((x0, x1) if axis == 0 else (y0, y1))
        c = (y0 + y1) / 2 if axis == 0 else (x0 + x1) / 2
        lo, hi, c0, c1 = (b[0], b[2], b[1], b[3]) if axis == 0 else (b[1], b[3], b[0], b[2])
        if not (c0 - 4.0 * ppi <= c <= c1 + 4.0 * ppi):            # the leaf closes at a face of the wall or in it
            continue
        over = min(hi - a0, a1 - lo)
        box = [[a0, c0], [a1, c0], [a1, c1], [a0, c1]]
        out.append({"what": "door", "poly": box if axis == 0 else [[y, x] for x, y in box], "wide_in": (a1 - a0) / ppi, "over_in": over / ppi, "part_in": (min(hi, a1) - max(lo, a0)) / ppi})
    return [o for o in out if o["over_in"] > 0]


def opening_hits(ctx: M.Ctx, track: Any, doors_aside: Optional[Dict[str, List[str]]] = None) -> Tuple[List[dict], List[str], Dict[str, List[str]], List[str]]:
    """([a post or braced wall in an opening], [floors looked at], {reason: floors not looked at}, [pages read]). `doors_aside`: the doors read by the
    steel whose opening could not be laid along a wall, with their floors."""
    from lib import plan_clash as C
    from lib.plan_clash_rooms import segments
    pages = {str(p.get("page_id")): p for p in ctx.pages}
    by: Dict[str, List[dict]] = defaultdict(list)
    for r in ctx.gated.get("structure") or []:
        if r.get("track") == track and is_steel(r) and r.get("element") in ("post", *C.FRAME_ELEMENTS):
            by[_page_of(r)].append(r)
    out, done, bad, used, aside = [], [], defaultdict(list), [], defaultdict(list)
    for page, rows in by.items():
        floors = _floors(_floor(r.get("level")) for r in rows)
        if ctx.open_page is None or page not in pages:
            bad["the architect's plan could not be opened"] += floors
            continue
        try:
            pg = ctx.open_page(pages[page])
            try:
                S = segments(pg.drawings)
            finally:
                pg.close()
        except Exception as e:
            logger.exception("steel against openings: page %s failed: %r", page, e)
            bad["the architect's plan could not be read"] += floors
            continue
        ppi = _scale(ctx, page)
        if ppi is None:
            bad[NO_SCALE] += floors
            continue
        walls = [r["polygon_a"] for r in rows if r["element"] in C.FRAME_ELEMENTS]
        skew: List[dict] = []
        for r in rows:
            if r["element"] == "post" and any(C.point_in_poly(_mid(r["polygon_a"]), q) for q in walls):
                continue                                           # said with its braced wall
            err = _error_pt(r.get("registration"))
            for o in openings_at(S, r["polygon_a"], ppi, skew):
                if o["over_in"] <= max(JAMB_IN, (err or 0.0) / ppi) or o["part_in"] <= JAMB_IN:
                    continue
                out.append({"row": r, "o": o, "floor": _floor(r.get("level")), "page": page, "ppi": ppi, "err_in": None if err is None else err / ppi})
        done += floors
        used.append(page)
        if skew:
            n, no = len(skew), M._no(pages[page].get("sheet_number")) or "the architect's plan"
            aside[f"{n} door{'' if n == 1 else 's'} by the steel on {no}"] += floors
    if doors_aside is not None:
        doors_aside.update({k: _floors(v) for k, v in aside.items()})
    return out, _floors(done), {k: _floors(v) for k, v in bad.items()}, used


def _opening_items(ctx: M.Ctx, track: Any, hits: List[dict], shifts: Dict[str, Tuple[float, float]]) -> List[dict]:
    groups: List[List[dict]] = []
    for h in hits:
        at = _mid(h["o"]["poly"])
        for g in groups:
            q = g[0]
            if q["o"]["what"] != h["o"]["what"] or (q["row"]["element"] == "post") != (h["row"]["element"] == "post"):
                continue
            a, b = (at, _mid(q["o"]["poly"])) if q["page"] == h["page"] else (_moved(shifts, h["page"], at), _moved(shifts, q["page"], _mid(q["o"]["poly"])))
            if a and b and math.dist(a, b) <= SAME_IN * h["ppi"]:
                g.append(h)
                break
        else:
            groups.append([h])
    out = []
    for g in groups:
        f, o = g[0], g[0]["o"]
        post, floors = f["row"]["element"] == "post", _floors(h["floor"] for h in g)
        name = "steel post" if post else "steel braced wall" + (f" {f['row']['tag']}" if f["row"].get("tag") else "")
        s_no, a_no = _no_list([str((h["row"].get("s_sheet") or {}).get("sheet_number")) for h in g]), _no_list([str((h["row"].get("a_sheet") or {}).get("sheet_number")) for h in g])
        x, y = _mid(o["poly"])
        near = _near(ctx, f["page"], x, y)
        many = lambda s: "" if " and " in s else "s"
        size = f"a {o['what']} about {o['wide_in'] / 12:.1f}".rstrip("0").rstrip(".") + " ft wide"
        first = f"{a_no} draw{many(a_no)} {size} where {s_no} draw{many(s_no)} a {name}." + (
            " The post stands in the opening." if post else " Its steel straps cross the wall there, and the structural plan shows no opening in it.")
        sure = all(h["err_in"] is not None for h in g)
        do = "Flag for engineer review and ask the architect before the wall is framed: one of the two has to move." if sure else \
            "Check on site and ask the engineer and the architect which plan is right."
        detail = [("Of the opening's width", f"the {'post' if post else 'braced wall'} takes about {o['part_in']:.0f} in")]
        if f["err_in"] is not None:
            detail.append(("Line-up error", f"up to {max(h['err_in'] or 0 for h in g):.1f} in between the two drawings"))
        if len(floors) > 1:
            detail.append(("Picture", f"the picture shows {_said([f['floor']])}"))
        out.append(M.item(kind=KIND_OPENING, key=(o["what"], "post" if post else str(f["row"].get("tag") or "wall"), round(x / 24), round(y / 24)), track=track, floors=floors,
                          sheets=[(h["row"].get("s_sheet") or {}).get("sheet_number") for h in g] + [(h["row"].get("a_sheet") or {}).get("sheet_number") for h in g],
                          title=f"{o['what'].capitalize()} drawn where a {name} stands", place=f"{o['what'].capitalize()}{' by ' + near if near else ', marked on the picture'}", story=[first, do],
                          status=M.FLAG if sure else M.SITE, rank=M.EXIT if o["what"] == "door" else M.STRUCTURE,
                          crop=M.picture(f["page"], (f["row"].get("a_sheet") or {}).get("sheet_number"), x, y, member=f["row"]["polygon_a"], hits=[o["poly"]]), detail=detail))
    return out


# ── the hook ───────────────────────────────────────────────────────────────

def clash_more(ctx: M.Ctx) -> Dict[str, List[dict]]:
    from lib import plan_clash as C
    items: List[dict] = []
    lines: List[dict] = []
    steel = [r for r in ctx.structure if _material(r) != "concrete" and r.get("element") in (*_ELEMENT, *C.FRAME_ELEMENTS)]
    for track in dict.fromkeys(r.get("track") for r in steel):
        kept = [r for r in ctx.gated.get("structure") or [] if r.get("track") == track and is_steel(r)]
        pipes = _uprights(ctx, track)
        shifts = frame_shifts(kept, [r for r in ctx.gated.get("plumbing") or [] if r.get("track") == track and r.get("level") != C.BELOW_SLAB_LEVEL])
        items += frame_items(ctx, track, shifts)
        hits, seen, loose = _hits(ctx, track, pipes, shifts)
        items += [_member_item(ctx, track, g) for g in _places(hits)]
        if any(r.get("track") == track and r.get("element") in _ELEMENT for r in steel):
            every = _floors(f for v in seen.values() for f in v)
            if every:
                bits = [f"steel {w}s, {_said(seen[k])}" for k, w in (("beam", "beam"), ("post", "post"), ("wall", "bearing wall")) if seen.get(k)]
                text = "pipes that go up through the floors against the " + "; ".join(bits)
                if loose:
                    text += f" ({loose} small or untagged pipe{'' if loose == 1 else 's'} in or at bearing walls {'is' if loose == 1 else 'are'} not listed one by one: pipes stand between the studs there)"
                lines.append(dict(M.compared(KIND_MEMBER, track=track, text=text, page_ids=sorted({_page_of(r) for r in kept})), floors=every))
            left = _floors({_floor(r.get("level")) for r in steel if r.get("track") == track and r.get("element") in _ELEMENT} - set(every))
            # a floor whose two plans both lie on the architect's plan, and only the pipes on it could not be read, is said as that
            laid = {_page_of(r) for r in ctx.gated.get("plumbing") or [] if r.get("track") == track and r.get("level") != C.BELOW_SLAB_LEVEL}
            both = _floors({_floor(r.get("level")) for r in kept if r.get("element") in _ELEMENT and _page_of(r) in laid}) if laid else []
            for some, why in (([f for f in left if f in both], "no pipe that goes up through the floor could be read on the plumbing plan there"),
                              ([f for f in left if f not in both], "the structural plan or the plumbing plan could not be laid on the architect's plan there")):
                if some:
                    lines.append(M.not_compared(KIND_MEMBER, track=track, what=f"Pipes that go up through the floors against the steel beams, posts and bearing walls, {_said(some)}", why=why))
        if any(r.get("element") in ("post", *C.FRAME_ELEMENTS) for r in kept):
            aside: Dict[str, List[str]] = {}
            got, done, bad, used = opening_hits(ctx, track, aside)
            items += _opening_items(ctx, track, got, shifts)
            if done:
                lines.append(M.compared(KIND_OPENING, track=track, page_ids=used, text=f"windows and swinging doors of the architect's plans against the steel posts and braced walls, {_said(done)}"))
                lines.append(M.not_compared(KIND_OPENING, track=track, what=f"Sliding doors, openings without a door and windows drawn without a frame against the steel, {_said(done)}",
                                            why="the app reads only windows drawn with a frame and glass lines, and doors drawn with their swing. Windows and doors in bearing walls are not compared either"))
            for who, fl in aside.items():
                lines.append(M.not_compared(KIND_OPENING, track=track, what=f"{who[:1].upper()}{who[1:]}, {_said(fl)}, against the steel posts and braced walls",
                                            why="the swing was read, but not along which wall the opening runs"))
            for why, fl in bad.items():
                lines.append(M.not_compared(KIND_OPENING, track=track, what=f"Windows and doors against the steel posts and braced walls, {_said(fl)}", why=why))
    return {"items": items, "lines": lines}


__all__ = ["clash_more", "frame_items", "frame_shifts", "windows_along", "openings_at", "opening_hits", "is_steel", "KIND_FRAME", "KIND_MEMBER", "KIND_OPENING"]
