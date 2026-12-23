"""VENTS AND DRAINS THAT CARRY NO ROUND TAG, in the clash list (the hook of lib.plan_clash_more).

lib.plan_stacks_symbols reads them from each plumbing plan ("pipe_symbols" rows). Here each one that passes through its floor is put beside
the three other drawings, as a tagged pipe is:

    the concrete     columns, shear walls and beams of that floor (plan_clash_concrete.vertical_entry, the rule for a riser: the middle of a
                     drawn symbol is what is measured, never its size)
    the sleeves      the floor's sleeve plan: is there a hole of its kind at it (one hole for one pipe, MATCH_IN / NEAR_MAX_IN of
                     plan_clash_concrete)
    the architect    the drains the floor plan prints by name

One item per PLACE: a roof drain and its overflow drain are one place, the vents of a roof are one item. What has no name on the plumbing
plan, and every sheet that could not be compared, is a "not compared" line with the places."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_clash as C
from lib import plan_clash_concrete as X
from lib import plan_clash_more as M
from lib import plan_stacks_symbols as Y

KIND = "unread_pipe_symbols"

#: the sleeve plan's names for a hole one of these pipes may use. A floor drain runs to the sanitary or the storm drain: the plan does not say
HOLES_FOR = {"vent": ("vent",), "storm": ("storm", "cd drain"), "drain": ("sanitary", "storm", "cd drain")}
HOLE_WORD = {"vent": "vent", "storm": "storm", "drain": "drain"}
DRAINS = (Y.ROOF_DRAIN, Y.OVERFLOW, Y.FLOOR_DRAIN, Y.AREA_DRAIN, Y.DRAIN)

#: drains whose middles are within this are one place (a roof drain and its overflow drain stand side by side)
ONE_PLACE_IN = 24.0
#: the architect's printed word stands beside its symbol, not on it: only a drain further than this from every such word is said to differ
ARCH_WORD_IN = 60.0
#: a drain's body is not wider than this on the building: a wider round outline is not compared as one
DRAIN_MAX_IN = 24.0
#: more places than this on one plan with the same difference are one item for the plan: its drains were moved, not each of them
PLACES_BEFORE_ONE_ITEM = 6
#: which of the architect's printed drains is the same drain as the plumbing plan's: a roof's drain is often called an area drain, a
#: floor drain never is, and a drain in the ground is not the roof's
SAME_DRAIN = {Y.ROOF_DRAIN: (Y.ROOF_DRAIN, Y.OVERFLOW, Y.AREA_DRAIN, Y.DRAIN), Y.OVERFLOW: (Y.ROOF_DRAIN, Y.OVERFLOW, Y.AREA_DRAIN, Y.DRAIN),
              Y.AREA_DRAIN: (Y.AREA_DRAIN, Y.DRAIN), Y.FLOOR_DRAIN: (Y.FLOOR_DRAIN, Y.DRAIN), Y.DRAIN: DRAINS}
#: a room name further than this does not say where a place is
NEAR_ROOM_IN = 192.0
#: the same place on the next floor: middles within this, on plans of one paper size drawn in one frame
SAME_PLACE_IN = 6.0
#: what stands within this of a place is worth showing beside it (twice this for the one nearest sleeve or printed drain)
PICTURE_IN = 240.0
#: places named in one line before "and N more"
PLACES_SAID = 6


def _s(n: int, one: str, many: Optional[str] = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _no(sheet: Any) -> str:
    return re.sub(r"\.00$", "", str(sheet or "")) or "the plumbing plan"


def _feet(inches: float) -> str:
    """A distance as somebody says it on site: whole feet from 3 ft on, else inches."""
    return f"about {round(inches / 12)} ft" if inches >= 36 else f"about {round(inches)} in"


def _pid(ref: Optional[dict]) -> Optional[str]:
    v = (ref or {}).get("page_id")
    return str(v) if v is not None else None


def _rooms(ctx, a_pid) -> List[dict]:
    return [l for l in ((ctx.facts or {}).get("labels") or {}).get(str(a_pid)) or [] if not str(l.get("text")).startswith(("APT", "UNIT"))]


def _near(ctx, a_pid, x, y, ppi) -> Optional[str]:
    near = min(((math.hypot(l["x"] - x, l["y"] - y) / ppi, str(l["text"])) for l in _rooms(ctx, a_pid)), default=None)
    return near[1].capitalize() if near and near[0] <= NEAR_ROOM_IN else None


def _part(x, y, box) -> str:
    """Which part of the plan, when no room name is near: thirds of the box round everything read on the sheet."""
    x0, y0, x1, y1 = box
    col = "left" if x < x0 + (x1 - x0) / 3 else "right" if x > x1 - (x1 - x0) / 3 else "middle"
    row = "upper" if y < y0 + (y1 - y0) / 3 else "lower" if y > y1 - (y1 - y0) / 3 else "middle"
    return "middle of the plan" if row == col == "middle" else f"{row} {col} of the plan" if row != "middle" else f"{col} of the plan"


def _names(symbols: Sequence[dict]) -> str:
    c = Counter(s["kind"] for s in symbols)
    word = {Y.VENT: ("vent through the roof", "vents through the roof"), Y.SCUPPER: ("scupper", "scuppers"), Y.CLEANOUT: ("cleanout", "cleanouts"),
            Y.LEADER: ("rain leader", "rain leaders")}
    return ", ".join(_s(n, *word.get(k, (k, k + "s"))) for k, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0])))


def _floors(row: dict) -> List[str]:
    if row.get("typical_floors"):
        return [X.floor_of_level(str(f)) for f in row["typical_floors"]]
    return X.floors_of((row.get("a_sheet") or {}).get("sheet_title")) or X.floors_of(row.get("sheet_title"))


def _clusters(symbols: Sequence[dict], reach: float) -> List[List[dict]]:
    out: List[List[dict]] = []
    for s in symbols:
        hit = [g for g in out if any(math.dist(s["at_arch"], o["at_arch"]) <= reach for o in g)]
        out = [g for g in out if not any(g is h for h in hit)] + [[s] + [o for g in hit for o in g]]
    return out


def _middle(symbols: Sequence[dict]) -> Tuple[float, float]:
    return (sum(s["at_arch"][0] for s in symbols) / len(symbols), sum(s["at_arch"][1] for s in symbols) / len(symbols))


# ── the three drawings ─────────────────────────────────────────────────────

def _elements(ctx, track, a_pid, floor) -> List[dict]:
    """The floor's concrete that a pipe can stand in, as the riser check takes it: not a beam drawn below, not an opening."""
    def ok(e):
        return e.get("element") in X.TINTED and e.get("polygon_a") and X.is_concrete_row(e) and e.get("track") == track \
            and _pid(e.get("a_sheet")) == a_pid and not (e["element"] == "beam" and (e.get("attrs") or {}).get("drawn_as") == "below")
    real = [e for e in ctx.gated.get("structure") or () if ok(e)]
    if real:
        return [e for e in real if e.get("level") is None or str(e["level"]) == X.level_name(floor)]
    return [e for e in ctx.redraw if e.get("element") in X.TINTED and e.get("polygon_a") and e.get("track") == track
            and _pid(e.get("a_sheet")) == a_pid and str(e.get("level")) == str(floor)]


def _holes(ctx, track, a_pid, floor) -> List[dict]:
    return [r for r in (ctx.gated.get("sleeves") or ()) if r.get("track") == track and _pid(r.get("a_sheet")) == a_pid
            and str(r.get("floor")) == str(floor) and r.get("footprint_arch") and r.get("kind") != "opening"]


def match_holes(symbols: Sequence[dict], holes: Sequence[dict], ppi: float) -> List[Dict[str, Any]]:
    """[{"in": distance or None, "hole": row or None, "nearest": inches or None}] beside `symbols`: the hole of its kind each pipe has within
    NEAR_MAX_IN. One hole serves one pipe, and as many pipes as possible get one (nearest first, then a pipe left over may move a
    neighbour to its second hole). "nearest" is to any hole of its kind, used or not. A hole whose kind is not told counts for every kind:
    the plan has a hole there."""
    def want(s, h):
        return h.get("system") in HOLES_FOR.get(s["system"], ()) or not h.get("system")
    d = [[math.dist(s["at_arch"], (h["footprint_arch"]["x"], h["footprint_arch"]["y"])) / ppi if want(s, h) else math.inf for h in holes]
         for s in symbols]
    options = [sorted((v, j) for j, v in enumerate(r) if v <= X.NEAR_MAX_IN) for r in d]
    used: Dict[int, int] = {}

    def give(i, seen):
        for _v, j in options[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in used or give(used[j], seen):
                used[j] = i
                return True
        return False
    for i in sorted(range(len(symbols)), key=lambda i: options[i][0][0] if options[i] else math.inf):
        give(i, set())
    mine = {i: j for j, i in used.items()}
    out = []
    for i in range(len(symbols)):
        near = min(d[i], default=math.inf)
        out.append({"in": d[i][mine[i]] if i in mine else None, "hole": holes[mine[i]] if i in mine else None,
                    "nearest": near if near < math.inf else None})
    return out


def architect_drains(ctx, a_pid) -> Tuple[Optional[List[dict]], Optional[str]]:
    """([{text, x, y}], None): the drains the floor plan prints by name; (None, why) when its lettering could not be read."""
    if ctx.open_page is None:
        return None, "the floor plan was not open"
    page_row = next((p for p in ctx.pages if str(p.get("page_id")) == str(a_pid)), None)
    if page_row is None:
        return None, "the floor plan is not in the list of sheets"
    try:
        page = ctx.open_page(page_row)
        try:
            labels = Y.printed_labels(page.directed_word_boxes)
        finally:
            if hasattr(page, "close"):
                page.close()
    except Exception as e:                                  # said to the reader, never a failed list
        return None, f"the floor plan's lettering could not be read ({type(e).__name__})"
    return [{"text": l["text"], "kind": l["kind"], "x": (l["box"][0] + l["box"][2]) / 2, "y": (l["box"][1] + l["box"][3]) / 2}
            for l in labels if l["kind"] in DRAINS], None


# ── the items ──────────────────────────────────────────────────────────────

class _Sheet:
    """One placed plumbing plan, with what its floor's other drawings say."""

    def __init__(self, ctx, row, floors):
        self.ctx, self.row, self.floors = ctx, row, floors
        self.track, self.a_pid = row.get("track"), str(row.get("arch_page_id"))
        self.ppi = X._ppi(ctx.scales, self.a_pid) or X.PT_PER_INCH
        self.p_no, self.a_no = _no(row.get("plumbing_sheet")), _no(row.get("arch_sheet"))
        self.lined = all(M.lined_up(ctx, self.track, f) for f in floors) and bool(floors)
        self.through = [s for s in row["symbols"] if s.get("through") and s.get("at_arch")]
        pts = [s["at_arch"] for s in row["symbols"] + row["unread"] if s.get("at_arch")] + [(l["x"], l["y"]) for l in _rooms(ctx, self.a_pid)]
        self.box = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)) if pts else (0, 0, 1, 1)

    def where(self, x, y) -> str:
        n = _near(self.ctx, self.a_pid, x, y, self.ppi)
        return f"Near {n.lower()}, {_part(x, y, self.box)}" if n else _part(x, y, self.box).capitalize()

    def picture(self, symbols, holes=(), words=()):
        pts = [tuple(s["at_arch"]) for s in symbols] + [(h["footprint_arch"]["x"], h["footprint_arch"]["y"]) for h in holes] + list(words)
        x0, y0, x1, y1 = min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
        half = (max(190.0, (x1 - x0) / 2 + 40), max(140.0, (y1 - y0) / 2 + 40))
        hits = []
        for h in holes:
            f = h["footprint_arch"]
            r = max(float(f.get("r") or 0), 3.0)
            hits.append([[f["x"] - r, f["y"] - r], [f["x"] + r, f["y"] - r], [f["x"] + r, f["y"] + r], [f["x"] - r, f["y"] + r]])
        return M.picture(self.a_pid, self.a_no, (x0 + x1) / 2, (y0 + y1) / 2, half=half,
                         marks=[[s["at_arch"][0], s["at_arch"][1], max(float(s["r"]), 5.0)] for s in symbols], hits=hits)

    @property
    def status(self) -> str:
        return M.FLAG if self.lined else M.SITE

    def why_site(self) -> List[Tuple[str, str]]:
        return [] if self.lined else [("Why check on site", "The plumbing plan is not proven to line up with the floor plan by a second check.")]


def _what(symbols: Sequence[dict]) -> str:
    """"roof drain and its overflow drain", "floor drain", "vent through the roof"."""
    kinds = Counter(s["kind"] for s in symbols)
    if len(symbols) == 2 and set(kinds) == {Y.ROOF_DRAIN, Y.OVERFLOW}:
        return "roof drain and its overflow drain"
    if len(symbols) == 1:
        return symbols[0]["kind"]
    return _names(symbols)


def _concrete_items(sh: _Sheet, floor: str) -> List[dict]:
    out = []
    view = C._margin_view(sh.row.get("registration"))
    for e in _elements(sh.ctx, sh.track, sh.a_pid, floor):
        hit = []
        for s in sh.through:
            t = {"source": "riser", "registration": view,
                 "footprint_arch": {"type": "circle", "x": s["at_arch"][0], "y": s["at_arch"][1], "r": s["r"], "size_confirmed": False}}
            ent = X.vertical_entry(t, e["polygon_a"], sh.ppi, X._pair_residual(t, e, e.get("registration"), sh.ppi))
            if ent:
                hit.append((s, ent))
        if not hit:
            continue
        symbols = [s for s, _e in hit]
        sure = any(not ent["within_tolerance"] for _s2, ent in hit)
        member = X._STRUCT_WORD[e["element"]] + (f" {e['tag']}" if e.get("tag") else "")
        x, y = _middle(symbols)
        what = _what(symbols)
        crop = sh.picture(symbols)
        crop["member"] = [[round(q[0], 1), round(q[1], 1)] for q in e["polygon_a"]]
        s_no = _no((e.get("s_sheet") or {}).get("sheet_number"))
        inside = any(ent["centre_inside"] for _s2, ent in hit)
        out.append({"kind": what, "with": "concrete", "x": x, "y": y, "sheet": sh, "floors": [floor], "args": dict(
            title=f"{what[0].upper()}{what[1:]} {'in' if inside else 'against'} a concrete {X._STRUCT_WORD[e['element']]}",
            story=[f"{sh.p_no} draws {_a(what)} {'inside' if inside else 'at the edge of'} a concrete {member}.",
                   "Flag for engineer review before pouring." if sure and sh.lined else "Check on site before pouring"
                   + ("." if sure else ": the overlap is smaller than the drawings can prove.")],
            status=sh.status if sure else M.SITE, rank=M.STRUCTURE, crop=crop, sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet"), s_no],
            detail=[("Concrete", member), ("Printed on the plumbing plan", ", ".join(str(s["label"]) for s in symbols if s.get("label")) or what)]
            + sh.why_site())})
    return out


def _sleeve_name(hole_rows: Sequence[dict]) -> str:
    refs = [(h.get("sheet") or {}) for h in hole_rows]
    names = list(dict.fromkeys(_no(r.get("sheet_number")) if r.get("sheet_number") else str(r.get("sheet_title") or "").strip() for r in refs))
    names = [n for n in names if n]
    return f"the sleeve plan ({', '.join(names[:2])})" if names else "the sleeve plan"


def _sleeve_items(sh: _Sheet, floor: str, arch: Optional[List[dict]]) -> Tuple[List[dict], Dict[str, int]]:
    """The places whose pipe has no hole of its kind within NEAR_MAX_IN on the floor's sleeve plan."""
    holes = _holes(sh.ctx, sh.track, sh.a_pid, floor)
    if not holes or not sh.through:
        return [], {}
    got = match_holes(sh.through, holes, sh.ppi)
    n = {"compared": len(got), "at": sum(1 for g in got if g["in"] is not None and g["in"] <= X.MATCH_IN),
         "near": sum(1 for g in got if g["in"] is not None and g["in"] > X.MATCH_IN), "none": sum(1 for g in got if g["in"] is None)}
    plan = _sleeve_name(holes)
    lost = [(s, g) for s, g in zip(sh.through, got) if g["in"] is None]
    out = []
    vents = [(s, g) for s, g in lost if s["system"] == "vent"]
    if vents:
        every = [s for s in sh.through if s["system"] == "vent"]
        # the picture shows the sleeves round the vents: one far from every vent (a legend's sample) only makes the picture smaller
        mine = [h for h in holes if h.get("system") == "vent" and any(
            math.dist(s["at_arch"], (h["footprint_arch"]["x"], h["footprint_arch"]["y"])) <= PICTURE_IN * sh.ppi for s, _g in vents)]
        symbols = [s for s, _g in vents]
        x, y = _middle(symbols)
        far = [g["nearest"] for _s2, g in vents if g["nearest"] is not None]
        place = sh.where(x, y) if len(vents) == 1 else "All over " + sh.a_no
        have = len(every) - len(vents)
        out.append({"kind": "vents", "with": "sleeves", "x": x, "y": y, "sheet": sh, "floors": [floor], "place": place, "args": dict(
            title=(f"{len(vents)} of {len(every)} vents have no sleeve where they are drawn" if len(every) > 1 else
                   "A vent has no sleeve where it is drawn"),
            story=[f"{sh.p_no} draws {_s(len(every), 'vent')} through this slab; "
                   + ("none has" if not have else f"only {_s(have, 'has', 'have')}") + f" a vent sleeve within {X.NEAR_MAX_IN:g} in on {plan}.",
                   "Flag for engineer review: which plan is right?" if sh.lined else "Check on site and ask the engineer which plan is right."],
            status=sh.status, rank=M.FIXTURE, crop=sh.picture(symbols, mine), sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet")],
            detail=([("Nearest vent sleeve", f"{_feet(min(far))} to {_feet(max(far)).replace('about ', '')}" if len(far) > 1 else _feet(far[0]))] if far else [])
            + [("In the picture", "circles are the vents of the plumbing plan, squares the vent sleeves")] + sh.why_site())})
    drains = [(s, g) for s, g in lost if s["system"] != "vent"]
    for g_ in _clusters([s for s, _g in drains], ONE_PLACE_IN * sh.ppi):
        x, y = _middle(g_)
        what = _what(sorted(g_, key=lambda s: s["kind"] == Y.OVERFLOW))
        word = HOLE_WORD[g_[0]["system"]]
        kin = [h for h in holes if h.get("system") in HOLES_FOR[g_[0]["system"]]]
        near = min((math.dist((x, y), (h["footprint_arch"]["x"], h["footprint_arch"]["y"])) / sh.ppi for h in kin), default=None)
        closest = sorted(kin, key=lambda h: math.dist((x, y), (h["footprint_arch"]["x"], h["footprint_arch"]["y"])))[:len(g_)]
        a_word = _nearest_drain(sh, g_, arch)
        one = f"{sh.p_no} draws {_a(what)} here; " + (f"the nearest {word} sleeve on {plan} is {_feet(near)} away." if near is not None else
                                                  f"{plan} has no {word} sleeve on this floor.")
        two = ("Flag for engineer review" if sh.lined else "Check on site and ask the engineer") + " before pouring"
        if a_word and a_word["d"] > ARCH_WORD_IN:
            two += f": the nearest drain the architect prints (\"{a_word['text']}\") is {_feet(a_word['d'])} away too."
        else:
            two += ": the hole may be missing or in the wrong place."
        pic_words = [(a_word["x"], a_word["y"])] if a_word and a_word["d"] <= PICTURE_IN * 2 else []
        out.append({"kind": what, "with": "sleeves", "x": x, "y": y, "sheet": sh, "floors": [floor], "args": dict(
            title=f"{what[0].upper()}{what[1:]}: no sleeve where {'they are' if len(g_) > 1 else 'it is'} drawn", story=[one, two],
            status=sh.status, rank=M.FIXTURE,
            crop=sh.picture(g_, [h for h in closest if math.dist((x, y), (h["footprint_arch"]["x"], h["footprint_arch"]["y"])) / sh.ppi <= PICTURE_IN * 2], pic_words),
            sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet")],
            detail=[("Printed on the plumbing plan", ", ".join(str(s["label"]) for s in g_ if s.get("label")) or what)]
            + ([(f"Nearest {word} sleeve", _feet(near))] if near is not None else [])
            + ([("Architect's drain", f"\"{a_word['text']}\", {_feet(a_word['d'])}")] if a_word else [])
            + [("In the picture", "circles are the drains of the plumbing plan, squares the nearest sleeves")] + sh.why_site())})
    return out, n


def _nearest_drain(sh: _Sheet, g: Sequence[dict], arch: Optional[Sequence[dict]]) -> Optional[dict]:
    """The architect's nearest printed drain of the same sort, with its distance "d" in inches."""
    x, y = _middle(g)
    return min((dict(a, d=math.dist((x, y), (a["x"], a["y"])) / sh.ppi) for a in arch or () if a["kind"] in SAME_DRAIN[g[0]["kind"]]),
               key=lambda a: a["d"], default=None)


def _a(what: str) -> str:
    if what[0].isdigit():
        return what
    return ("an " if what[0] in "aeiou" else "a ") + what


def _architect_items(sh: _Sheet, floor: str, arch: Optional[List[dict]], told: Sequence[dict]) -> List[dict]:
    """Drains that stand far from every drain the architect prints, where the sleeve plan did not already make the place an item."""
    if not arch:
        return []
    left = [s for s in sh.through if s["kind"] in DRAINS and not any(s is t for t in told)]
    out = []
    for g in _clusters(left, ONE_PLACE_IN * sh.ppi):
        x, y = _middle(g)
        a = _nearest_drain(sh, g, arch)
        if a is None or a["d"] <= ARCH_WORD_IN:
            continue
        what = _what(sorted(g, key=lambda s: s["kind"] == Y.OVERFLOW))
        out.append({"kind": what, "with": "architect", "x": x, "y": y, "sheet": sh, "floors": [floor], "args": dict(
            title=f"{what[0].upper()}{what[1:]}: the architect shows another place",
            story=[f"{sh.p_no} draws {_a(what)} here; the nearest drain {sh.a_no} prints is \"{a['text']}\", {_feet(a['d'])} away.",
                   "Flag for engineer review: which plan is right?" if sh.lined else "Check on site and ask the engineer which plan is right."],
            status=sh.status, rank=M.FIXTURE, crop=sh.picture(g, (), [(a["x"], a["y"])] if a["d"] <= PICTURE_IN * 2 else []),
            sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet")],
            detail=[("Printed on the plumbing plan", ", ".join(str(s["label"]) for s in g if s.get("label")) or what)] + sh.why_site())})
    return out


def _one_per_plan(found: List[dict]) -> List[dict]:
    """More than PLACES_BEFORE_ONE_ITEM places of one plan and floor with the same difference become one item with every place marked."""
    by: Dict[Tuple, List[dict]] = defaultdict(list)
    for f in found:
        by[(id(f["sheet"]), f["with"], tuple(f["floors"]), f["args"]["status"]) if f["with"] != "concrete" and f["kind"] != "vents" else (id(f),)].append(f)
    out = []
    for fs in by.values():
        if len(fs) <= PLACES_BEFORE_ONE_ITEM:
            out += fs
            continue
        sh, first = fs[0]["sheet"], fs[0]
        marks = [m for f in fs for m in f["args"]["crop"]["marks"]]
        x, y = sum(f["x"] for f in fs) / len(fs), sum(f["y"] for f in fs) / len(fs)
        half = (max(190.0, max(abs(m[0] - x) for m in marks) + 40), max(140.0, max(abs(m[1] - y) for m in marks) + 40))
        crop = M.picture(sh.a_pid, sh.a_no, x, y, half=half, marks=marks, hits=[h for f in fs for h in f["args"]["crop"]["hits"]])
        other = "the sleeve plan has no sleeve of their kind within " + f"{X.NEAR_MAX_IN:g} in" if first["with"] == "sleeves" else \
            f"no drain that {sh.a_no} prints is within {ARCH_WORD_IN / 12:g} ft"
        out.append(dict(first, kind="drains", x=x, y=y, place="All over " + sh.a_no, args=dict(
            first["args"], title=f"Drains in {len(fs)} places are not where the {'sleeves' if first['with'] == 'sleeves' else 'architect shows them'}"
            + (" are" if first["with"] == "sleeves" else ""), crop=crop,
            story=[f"{sh.p_no} draws drains in {len(fs)} places where {other}.",
                   "Flag for engineer review: which plan is right?" if sh.lined else "Check on site and ask the engineer which plan is right."],
            detail=[("In the picture", "circles are the drains of the plumbing plan")] + sh.why_site())))
    return out


def _grouped(found: List[dict]) -> List[dict]:
    """The same thing at the same spot on another floor's plan is one place over its floors."""
    out: List[dict] = []
    for f in found:
        sh = f["sheet"]
        for o in out:
            if (o["kind"], o["with"], o["sheet"].track, o["args"]["title"], o["args"]["status"]) == \
                    (f["kind"], f["with"], sh.track, f["args"]["title"], f["args"]["status"]) and o["sheet"].ppi == sh.ppi \
                    and (o["sheet"] is sh or _one_frame(o["sheet"], sh)) \
                    and math.dist((o["x"], o["y"]), (f["x"], f["y"])) <= SAME_PLACE_IN * sh.ppi:
                o["floors"] += [v for v in f["floors"] if v not in o["floors"]]
                o["args"]["sheets"] = list(dict.fromkeys([*o["args"]["sheets"], *f["args"]["sheets"]]))
                break
        else:
            out.append(f)
    return out


def _one_frame(a: _Sheet, b: _Sheet) -> bool:
    """Two plans hold the building at one spot of the paper: a room name both print stands at the same place on both, for most such names."""
    pa = {l["text"]: (l["x"], l["y"]) for l in _rooms(a.ctx, a.a_pid)}
    pb = {l["text"]: (l["x"], l["y"]) for l in _rooms(b.ctx, b.a_pid)}
    both = [math.dist(pa[t], pb[t]) <= SAME_PLACE_IN * a.ppi for t in pa if t in pb]
    return bool(both) and 2 * sum(both) > len(both)


# ── what was not compared ──────────────────────────────────────────────────

def _places(ctx, row, points: Sequence[dict]) -> str:
    """"near mech room (2), upper left of the plan": where unread symbols stand, by the architect's room names when the sheet is placed."""
    a_pid = str(row.get("arch_page_id"))
    ppi = X._ppi(ctx.scales, a_pid) or X.PT_PER_INCH
    on_plan = all(p.get("at_arch") for p in points)
    pts = [tuple(p["at_arch"]) if on_plan else (p["x"], p["y"]) for p in points]
    everything = [((s["at_arch"] or (s["x"], s["y"])) if on_plan else (s["x"], s["y"])) for s in row["symbols"] + row["unread"]]
    everything = [p for p in everything if p] + ([(l["x"], l["y"]) for l in _rooms(ctx, a_pid)] if on_plan else []) or pts
    box = (min(p[0] for p in everything), min(p[1] for p in everything), max(p[0] for p in everything), max(p[1] for p in everything))
    said = Counter()
    for x, y in pts:
        n = _near(ctx, a_pid, x, y, ppi) if on_plan else None
        said[f"near {n.lower()}" if n else _part(x, y, box)] += 1
    ranked = sorted(said.items(), key=lambda kv: (-kv[1], kv[0]))
    text = ", ".join(k + (f" ({n})" if n > 1 else "") for k, n in ranked[:PLACES_SAID])
    left = sum(n for _k, n in ranked[PLACES_SAID:])
    return text + (f" and {left} more" if left else "")


def _unread_lines(ctx, row) -> List[dict]:
    sheet, track, page = row.get("plumbing_sheet"), row.get("track"), row.get("plumbing_page_id")
    out = []

    def line(what, why):
        out.append(M.not_compared(KIND, track=track, what=f"{_no(sheet)}: {what}", why=why, page_id=page, sheet=sheet))
    if row.get("status") == "failed":
        line("vents, drains and pipes without a round tag", "the symbols on this sheet could not be read")
        return out
    un = row.get("unread") or []
    if un:
        why = "; ".join(f"{w}" + (f" ({n})" if len({u['why'] for u in un}) > 1 else "") for w, n in Counter(u["why"] for u in un).most_common())
        line(f"{_s(len(un), 'pipe or drain', 'pipes or drains')} on this sheet {'was' if len(un) == 1 else 'were'} not read",
             f"{why}. Where: {_places(ctx, row, un)}")
    small = row.get("other_round") or 0
    if small:
        line(f"{_s(small, 'other round symbol')} that may be {'a pipe, a valve or equipment' if small == 1 else 'pipes, valves or equipment'}",
             "drawn thinner, smaller or larger than the pipes of this set, with no round tag")
    lost = row.get("tags_lost") or []
    if lost:
        line(f"{_s(len(lost), 'round pipe tag')} whose pipe was not found", "the line from the tag could not be followed to a pipe")
    alone = row.get("labels_alone") or []
    if alone:
        line(f"{_s(len(alone), 'printed drain or vent name')} with no symbol the app could find", "Printed: " + ", ".join(
            f"{t}" + (f" ({n})" if n > 1 else "") for t, n in Counter(a["text"] for a in alone).most_common(PLACES_SAID)))
    return out


# ── the check ──────────────────────────────────────────────────────────────

def clash_more(ctx) -> Dict[str, List[dict]]:
    rows = [r for r in ctx.plumbing if r.get("record_type") == Y.RECORD_TYPE]
    lined = {(r.get("track"), str(r.get("plumbing_page_id")), str(r.get("arch_page_id"))) for r in ctx.gated.get("plumbing") or ()
             if r.get("record_type") in ("stack", "pipe_segments")}
    found: List[dict] = []
    lines: List[dict] = []
    did: Dict[Any, List[str]] = defaultdict(list)
    used: Dict[Any, List[str]] = defaultdict(list)
    read: Dict[Any, int] = {}
    for row in sorted(rows, key=lambda r: (str(r.get("track")), str(r.get("plumbing_sheet")))):
        track, p_no = row.get("track"), _no(row.get("plumbing_sheet"))
        lines += _unread_lines(ctx, row)
        if row.get("status") == "failed":
            continue
        read[track] = read.get(track, 0) + len(row["symbols"])
        named = [s for s in row["symbols"] if s["kind"] != Y.PIPE]
        pipes = len(row["symbols"]) - len(named)
        if not row["symbols"] and not row.get("unread"):
            continue

        def not_done(what, why, row=row, track=track, p_no=p_no):
            lines.append(M.not_compared(KIND, track=track, what=f"{p_no}: {what}", why=why, page_id=row.get("plumbing_page_id"),
                                        sheet=row.get("plumbing_sheet")))
        through = [s for s in named if s.get("through")]
        # a whole plan that nothing can be put beside is said as that, whatever could be read on it
        whole = f"the pipes on this plan{f', with {_names(through)},' if through else ''} against walls, columns, footings and sleeves"
        if row.get("level") == C.BELOW_SLAB_LEVEL:
            not_done(whole, "it is the plan of the pipes under the lowest floor, and no sleeve or floor plan shows that level")
            continue
        if row.get("placement_refused") or not all(s.get("at_arch") for s in through):
            not_done(whole, "this plan could not be lined up with a floor plan")
            continue
        if (track, str(row.get("plumbing_page_id")), str(row.get("arch_page_id"))) not in lined:
            not_done(whole, "this plan and the floor plan are not proven to be the same floor")
            continue
        floors = _floors(row)
        if pipes and any(_elements(ctx, track, str(row.get("arch_page_id")), f) for f in floors):
            # their circles are among the sheet's pipe runs, which plan_clash_concrete puts beside the concrete
            did[track].append(f"{p_no}: {_s(pipes, 'pipe')} that no round tag was followed to, named by the drawing's layers, against the concrete")
        beside = [s for s in named if not s.get("through")]
        if beside:
            not_done(_names(beside), "read, but it does not go through this slab, so there is no hole to compare"
                     if len(beside) == 1 else "read, but they do not go through this slab, so there is no hole to compare")
        if not through:
            continue
        if not floors:
            not_done(_names(through), "read, but the sheet's title does not say which floor it is")
            continue
        sh = _Sheet(ctx, row, floors)
        wide = [s for s in through if s["kind"] in DRAINS and 2 * float(s["r"]) > DRAIN_MAX_IN * sh.ppi]
        if wide:
            not_done(_names(wide), f"drawn wider than {DRAIN_MAX_IN:g} in, so {'it is' if len(wide) == 1 else 'they are'} more likely equipment")
            through = sh.through = [s for s in through if not any(s is w for w in wide)]
            if not through:
                continue
        arch, arch_why = architect_drains(ctx, sh.a_pid) if any(s["kind"] in DRAINS for s in through) else ([], None)
        against = []
        concrete = [f for f in floors if _elements(ctx, track, sh.a_pid, f)]
        sleeved = [f for f in floors if _holes(ctx, track, sh.a_pid, f)]
        for f in floors:
            found += _concrete_items(sh, f)
            got, _n = _sleeve_items(sh, f, arch)
            found += got
            if not got or not any(g["with"] == "sleeves" and g["kind"] != "vents" for g in got):
                told: List[dict] = []
            else:
                told = [s for s in through for g in got if g["kind"] != "vents"
                        and math.dist(s["at_arch"], (g["x"], g["y"])) <= ONE_PLACE_IN * sh.ppi]
            found += _architect_items(sh, f, arch, told)
        if concrete:
            against.append("the concrete")
        if sleeved:
            against.append("the sleeve plan")
        drains = [s for s in through if s["kind"] in DRAINS]
        met = [s for s in drains if any(a["kind"] in SAME_DRAIN[s["kind"]] for a in arch or ())]
        if met:
            against.append("the architect's drains")
        alone = [s for s in drains if not any(s is m for m in met)]
        if alone and not arch_why:
            not_done(f"{_names(alone)} against the architect's drains", f"{sh.a_no} prints no drain of that sort by name")
        if against:
            used[track].append(str(row.get("plumbing_page_id")))
            did[track].append(f"{p_no}: {_names(through)} against " + (", ".join(against[:-1]) + " and " + against[-1] if len(against) > 1 else against[0]))
            used[track].append(sh.a_pid)
        gaps = [f for f in floors if f not in concrete]
        if gaps:
            not_done(f"{_names(through)} against concrete", "no concrete was read for " + C.floors_words(gaps))
        gaps = [f for f in floors if f not in sleeved]
        if gaps:
            not_done(f"{_names(through)} against sleeves", "no sleeve plan was read for " + C.floors_words(gaps))
        if arch_why:
            not_done(f"{_names(drains)} against the architect's drains", arch_why)
    items = []
    for f in _grouped(_one_per_plan(found)):
        sh = f["sheet"]
        items.append(M.item(kind=KIND, key=(sh.row.get("plumbing_page_id"), f["with"], f["kind"], round(f["x"] / 12), round(f["y"] / 12)),
                            track=sh.track, floors=f["floors"], place=f.get("place") or sh.where(f["x"], f["y"]), **f["args"]))
    for track, n in read.items():
        texts = did.get(track) or []
        if n and not texts:
            continue                                        # symbols were read and none could be compared: each is said above
        lines.append(M.compared(KIND, track=track, text="vents, drains and pipes that carry no round tag" + (": " + "; ".join(texts) if texts else ""),
                                page_ids=list(dict.fromkeys(used[track]))))
    return {"items": items, "lines": lines}


__all__ = ["clash_more", "match_holes", "architect_drains", "KIND"]
