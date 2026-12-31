"""VENTS AND DRAINS THAT CARRY NO ROUND TAG, in the clash list (the hook of lib.plan_clash_more).

lib.plan_stacks_symbols reads them from each plumbing plan ("pipe_symbols" rows). Here each one that passes through its floor is put beside
the three other drawings, as a tagged pipe is:

    the concrete     columns, shear walls and beams of that floor (plan_clash_concrete.vertical_entry, the rule for a riser: the middle of a
                     drawn symbol is what is measured, never its size)
    the sleeves      the floor's sleeve plan: is there a hole of its kind at it (one hole for one pipe, the pipes with round tags included).
                     Within MATCH_IN it is there; up to NEAR_MAX_IN it is off, and said with its distance; further, there is none
    the architect    the drains the floor plan prints by name

A pipe known by its layer alone, and a rain leader, may end at this floor: the drawing does not say. They are put beside the concrete and the
sleeves too, and those with no hole at them are one item for the building, to check on site.

One item per PLACE: a roof drain and its overflow drain are one place, the vents of a roof are one item. What has no name on the plumbing
plan, and every sheet that could not be compared, is a "not compared" line with the places."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_clash as C
from lib import plan_clash_concrete as X
from lib import plan_clash_match
from lib import plan_clash_more as M
from lib import plan_stacks_symbols as Y
from lib.plan_parts import whose_words
from lib.plan_sheet_pieces import apart_of, told as draws_two_floors

KIND = "unread_pipe_symbols"

#: the sleeve plan's names for a hole one of these pipes may use. A floor drain runs to the sanitary or the storm drain: the plan does not say
HOLES_FOR = {"vent": ("vent",), "storm": ("storm", "cd drain"), "drain": ("sanitary", "storm", "cd drain")}
HOLE_WORD = {"vent": "vent", "storm": "storm", "drain": "drain"}
#: said of a pipe that is known by its layer alone
NO_TAG = "without a round tag"
SMALL_OVERLAP = "smaller than the drawings can prove."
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
#: a sanitary hole this wide or wider may be cored for a toilet, and it is when a toilet is drawn this near it (in)
TOILET_HOLE_IN, TOILET_NEAR_IN = 8.0, 30.0
TOILET_WORD = re.compile(r"(?:W\.?C\.?|TOILET|WATERCLOSET)-?\d{0,2}[A-Z]?")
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
    if not near or near[0] > NEAR_ROOM_IN:
        return None
    # (a label the drawing breaks over two lines may end in the word that joins them: "ELECTRIC FURNACES AND")
    return re.sub(r"(?:\s+(?:and|or|&|with|of|for)|[\s,;:/-]+)+$", "", near[1], flags=re.I).capitalize().replace(
        "Living kitchen", "Living room and kitchen") or None


def _part(x, y, box) -> str:
    """Which part of the plan, when no room name is near: thirds of the box round everything read on the sheet."""
    x0, y0, x1, y1 = box
    col = "left" if x < x0 + (x1 - x0) / 3 else "right" if x > x1 - (x1 - x0) / 3 else "middle"
    row = "upper" if y < y0 + (y1 - y0) / 3 else "lower" if y > y1 - (y1 - y0) / 3 else "middle"
    return "middle of the plan" if row == col == "middle" else f"{row} {col} of the plan" if row != "middle" else f"{col} of the plan"


def _names(symbols: Sequence[dict]) -> str:
    c = Counter(s["kind"] for s in symbols)
    word = {Y.VENT: ("vent through the roof", "vents through the roof"), Y.SCUPPER: ("scupper", "scuppers"), Y.CLEANOUT: ("cleanout", "cleanouts"),
            Y.LEADER: ("rain leader", "rain leaders"), Y.PIPE: (f"pipe {NO_TAG}", f"pipes {NO_TAG}")}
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


def _refused_concrete(ctx, track, a_pid, floor) -> Optional[Tuple[str, str]]:
    """(the framing sheet, why it is not compared) where a sheet draws this floor's concrete and is not used on the plan; None where none does."""
    for e in ctx.structure or ():
        if e.get("refused") and not e.get("polygon_a") and e.get("track") == track and str(e.get("level")) == X.level_name(floor) \
                and e.get("element") in X.TINTED and X.is_concrete_row(e) and _pid(e.get("a_sheet")) == a_pid:
            sheet = re.sub(r"\.00$", "", str((e.get("s_sheet") or {}).get("sheet_number") or "the structural drawing"))
            return sheet, whose_words(e["refused"]) or "it could not be lined up with the architect's plan"
    return None


def _holes(ctx, track, a_pid, floor) -> List[dict]:
    return [r for r in (ctx.gated.get("sleeves") or ()) if r.get("track") == track and _pid(r.get("a_sheet")) == a_pid
            and str(r.get("floor")) == str(floor) and r.get("footprint_arch") and r.get("kind") != "opening"]


def _openings(ctx, track, a_pid, floor) -> List[Any]:
    """The rectangular openings of the floor's sleeve plan and the floor openings of its structural plan, as outlines."""
    out = [r["footprint_arch"]["polygon"] for r in (ctx.gated.get("sleeves") or ()) if r.get("track") == track and _pid(r.get("a_sheet")) == a_pid
           and str(r.get("floor")) == str(floor) and r.get("kind") == "opening" and (r.get("footprint_arch") or {}).get("polygon")
           and not plan_clash_match.kind_unread(r.get("system"))]          # an opening nobody could read never stands for a pipe's own hole
    return out + [e["polygon_a"] for e in ctx.gated.get("structure") or () if e.get("element") == "slab_opening" and e.get("polygon_a") and e.get("track") == track
                  and _pid(e.get("a_sheet")) == a_pid and (e.get("level") is None or str(e["level"]) == X.level_name(floor))]


def _maybe_holes(ctx, track, a_pid, floor, ppi) -> List[dict]:
    """[{"poly" or "at", "what", "system"}]: what the floor's sleeve plan draws that may be a hole for a pipe, and nobody could read as one: an opening
    whose purpose the legend does not tell, and a mark left out by lib.plan_sleeves. Near a pipe it lowers "no hole" to "check on site"."""
    out = [{"poly": r["footprint_arch"]["polygon"], "what": X.opening_words(r, ppi) + " whose purpose could not be read", "system": None}
           for r in ctx.gated.get("sleeves") or () if r.get("track") == track and _pid(r.get("a_sheet")) == a_pid and str(r.get("floor")) == str(floor)
           and r.get("kind") == "opening" and (r.get("footprint_arch") or {}).get("polygon") and plan_clash_match.kind_unread(r.get("system"))]
    out += [{"at": (r["footprint_arch"]["x"], r["footprint_arch"]["y"]), "what": X.opening_words(r, ppi).replace("opening", "round hole") + " whose kind could not be read", "system": None}
            for r in ctx.gated.get("sleeves") or () if r.get("track") == track and _pid(r.get("a_sheet")) == a_pid and str(r.get("floor")) == str(floor)
            and r.get("kind") != "opening" and r.get("footprint_arch") and plan_clash_match.kind_unread(r.get("system"))]
    return out + [{"at": o["at_arch"], "what": "mark in the colour of these pipes that could not be read as a hole", "system": o.get("system")}
                  for sr in ctx.sleeve_sheets if sr.get("status") == "read" and sr.get("track") == track and _pid(sr.get("a_sheet")) == a_pid
                  and str(sr.get("floor")) == str(floor) for o in sr.get("left_out") or () if o.get("at_arch")]


def _maybe_hole(s: dict, some: Sequence[dict], ppi: float) -> Optional[dict]:
    """The nearest of `_maybe_holes` that may be this pipe's, within NEAR_MAX_IN: {"in", "what", "inside"}."""
    kinds, best = hole_kinds(s), None
    for m in some:
        if m["system"] is not None and kinds and m["system"] not in kinds:
            continue
        inside = "poly" in m and C.point_in_poly(tuple(s["at_arch"]), m["poly"])
        d = 0.0 if inside else (C.boundary_dist(tuple(s["at_arch"]), m["poly"]) if "poly" in m else math.dist(s["at_arch"], m["at"])) / ppi
        if d <= X.NEAR_MAX_IN and (best is None or d < best["in"]):
            best = {"in": d, "what": m["what"], "inside": inside, "poly": m.get("poly")}
    return best


def _maybe_words(got: Sequence[dict]) -> str:
    """"A 24 x 24 in opening whose purpose could not be read is 3 in away and may be meant for it." of the pipes that have one near."""
    near = [g["maybe"] for g in got if g.get("maybe")]
    if not near:
        return ""
    what = list(dict.fromkeys(m["what"] for m in sorted(near, key=lambda m: m["in"])))[0]
    lo, hi = round(min(m["in"] for m in near)), round(max(m["in"] for m in near))
    return (f"A{'n' if what[0] in 'aeiou8' else ''} {what} is {lo if lo == hi else f'{lo} to {hi}'} in away and may be meant for {'it' if len(near) == 1 else 'them'}.")


def hole_kinds(s: dict) -> Tuple[str, ...]:
    """The sleeve plan's names for a hole this pipe may use; () when the drawing does not say what it carries: any hole counts then."""
    if s["kind"] != Y.PIPE:
        return HOLES_FOR.get(s["system"], ())
    return tuple(dict.fromkeys(k for v in s.get("systems") or [s["system"]] for k in X.RISER_TO_SLEEVE.get(v, ())))


def tagged_pipes(ctx, track, a_pid) -> List[dict]:
    """The pipes of this plan that a round tag points at, as match_holes takes them: each has the hole that stands at it."""
    return [{"at_arch": (r["footprint_arch"]["x"], r["footprint_arch"]["y"]),
             "holes": tuple(dict.fromkeys(k for v in r["systems"] for k in X.RISER_TO_SLEEVE.get(v, ())))}
            for r in X._risers([r for r in ctx.gated.get("plumbing") or () if r.get("track") == track and str(r.get("arch_page_id")) == str(a_pid)])
            if r["footprint_arch"].get("x") is not None]


def _wide_hole(h: dict) -> bool:
    v = h.get("printed_size_in")
    return h.get("system") == "sanitary" and isinstance(v, (int, float)) and not isinstance(v, bool) and v >= TOILET_HOLE_IN


def for_a_toilet(at: Sequence[float], h: dict, ppi: float, toilets: Optional[Sequence[Tuple[float, float]]]) -> bool:
    """A wide drain hole beside a small drain is a toilet's when a toilet is printed at it and the drain's middle stands outside its rim. Size alone
    never says so: where no toilet is printed on the sheet at all, such a hole MAY be one's, and is named instead of counted."""
    if not _wide_hole(h):
        return False
    c = (h["footprint_arch"]["x"], h["footprint_arch"]["y"])
    d = math.dist(at, c) / ppi
    if d <= h["printed_size_in"] / 2.0:
        return False                                        # it stands in the hole: the hole is its own
    if not toilets:
        return True
    return any(math.dist(c, t) / ppi <= TOILET_NEAR_IN for t in toilets)


def match_holes(symbols: Sequence[dict], holes: Sequence[dict], ppi: float, tagged: Sequence[dict] = (),
                toilets: Optional[Sequence[Tuple[float, float]]] = None) -> List[Dict[str, Any]]:
    """[{"in": distance or None, "hole": row or None, "nearest": inches or None}] beside `symbols`: the hole of its kind each pipe has within
    NEAR_MAX_IN. One hole serves one pipe, and as many pipes as possible get one (nearest first, then a pipe left over may move a
    neighbour to its second hole). `tagged` pipes take the hole that stands at them (MATCH_IN) as the others do: it is not free for a
    neighbour. "nearest" is to any hole of its kind, used or not. A hole whose kind is not told counts for every kind where it stands at
    the pipe: the plan has a hole there. Further off it is only a possible hole (`_maybe_holes`). "wide": (inches, size) of the nearest hole within NEAR_MAX_IN that is a toilet's and so was not counted for this drain."""
    def far(at, kinds, h, small=False):
        if kinds and h.get("system") and h["system"] not in kinds:
            return math.inf
        if small and for_a_toilet(at, h, ppi, toilets):
            return math.inf
        v = math.dist(at, (h["footprint_arch"]["x"], h["footprint_arch"]["y"])) / ppi
        return math.inf if v > X.MATCH_IN and plan_clash_match.kind_unread(h.get("system")) else v
    d = [[far(s["at_arch"], hole_kinds(s), h, s["kind"] in (Y.FLOOR_DRAIN, Y.AREA_DRAIN)) for h in holes] for s in symbols] + [[far(t["at_arch"], t["holes"], h) for h in holes] for t in tagged]
    options = [sorted((v, j) for j, v in enumerate(r) if v <= (X.NEAR_MAX_IN if i < len(symbols) else X.MATCH_IN)) for i, r in enumerate(d)]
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
    for i in sorted(range(len(d)), key=lambda i: options[i][0][0] if options[i] else math.inf):
        give(i, set())
    mine = {i: j for j, i in used.items()}
    out = []
    for i in range(len(symbols)):
        near = min(d[i], default=math.inf)
        out.append({"in": d[i][mine[i]] if i in mine else None, "hole": holes[mine[i]] if i in mine else None,
                    "nearest": near if near < math.inf else None})
        s = symbols[i]
        if s["kind"] in (Y.FLOOR_DRAIN, Y.AREA_DRAIN):
            wide = [(math.dist(s["at_arch"], (h["footprint_arch"]["x"], h["footprint_arch"]["y"])) / ppi, float(h["printed_size_in"])) for h in holes
                    if for_a_toilet(s["at_arch"], h, ppi, toilets)]
            if wide and min(wide)[0] <= X.NEAR_MAX_IN:
                out[-1]["wide"] = min(wide)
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
        return None, "the floor plan's lettering could not be read"
    return [{"text": l["text"], "kind": l["kind"], "x": (l["box"][0] + l["box"][2]) / 2, "y": (l["box"][1] + l["box"][3]) / 2}
            for l in labels if l["kind"] in DRAINS], None


# ── the items ──────────────────────────────────────────────────────────────

class _Sheet:
    """One placed plumbing plan, with what its floor's other drawings say."""

    def __init__(self, ctx, row, floors):
        self.ctx, self.row, self.floors = ctx, row, floors
        self.track, self.a_pid = row.get("track"), str(row.get("arch_page_id"))
        self.ppi = X._ppi(ctx.scales, self.a_pid) or X.PT_PER_INCH
        self._lines = None
        self.p_no, self.a_no = _no(row.get("plumbing_sheet")), _no(row.get("arch_sheet"))
        self.lined = all(M.lined_up(ctx, self.track, f) for f in floors) and bool(floors)
        self.through = [s for s in row["symbols"] if s.get("through") and s.get("at_arch")]
        #: what may end at this floor: the drawing does not say
        self.loose = [s for s in row["symbols"] if s.get("through") is None and s.get("at_arch")]
        pts = [s["at_arch"] for s in row["symbols"] + row["unread"] if s.get("at_arch")] + [(l["x"], l["y"]) for l in _rooms(ctx, self.a_pid)]
        self.box = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)) if pts else (0, 0, 1, 1)

    def where(self, x, y) -> str:
        n = _near(self.ctx, self.a_pid, x, y, self.ppi)
        return f"Near {n.lower()}, {_part(x, y, self.box)}" if n else _part(x, y, self.box).capitalize()

    def where_seen(self, x, y) -> str:
        """`where`, but a room is named only when nothing is drawn between its name and the place: the nearest name may be another room's."""
        part = _part(x, y, self.box).capitalize()
        if _near(self.ctx, self.a_pid, x, y, self.ppi) is None:
            return part
        from lib import plan_clash_rooms as R
        if self._lines is None:
            self._lines = False
            row = next((p for p in self.ctx.pages if str(p.get("page_id")) == self.a_pid), None)
            try:
                page = self.ctx.open_page(row)
                try:
                    self._lines = R.segments(page.drawings)
                finally:
                    if hasattr(page, "close"):
                        page.close()
            except Exception:                               # no lines: no room is named
                pass
        names = R.names_seen(self._lines, x, y, _rooms(self.ctx, self.a_pid), self.ppi) if self._lines is not False and len(self._lines) else []
        return f"Near {names[0].lower()}, {part[0].lower()}{part[1:]}" if len(names) == 1 else f"{part}, where the app could not tell the room"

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
        s = symbols[0]
        return s["kind"] if s["kind"] != Y.PIPE else f"{s['system']} pipe {NO_TAG}" if s.get("system") else f"pipe {NO_TAG}"
    return _names(symbols)


def _on_a_run(ctx, sh: "_Sheet", e: dict, s: dict) -> bool:
    """Whether the list already has this pipe in this concrete, as the end of a pipe run that crosses it (plan_clash_concrete, "pipe")."""
    ref = X._centre(e["polygon_a"])
    for f in [*(ctx.result.get("flags") or ()), *(ctx.result.get("within_tolerance") or ())]:
        poly = (f.get("frame") or {}).get("polygon_a")
        if f.get("source") != "pipe" or not poly or f.get("track") != sh.track or _pid(f.get("a_sheet")) != sh.a_pid \
                or math.dist(X._centre(poly), ref) > X.DRAWN_LINE_PT:
            continue
        if any(C.point_seg_dist(tuple(s["at_arch"]), tuple(a), tuple(b)) <= float(s["r"]) + X.DRAWN_LINE_PT
               for ent in f.get("entries") or () for a, b in zip(ent.get("points") or (), (ent.get("points") or ())[1:])):
            return True
    return False


def _concrete_items(sh: _Sheet, floor: str) -> List[dict]:
    out: List[dict] = []
    view = C._margin_view(sh.row.get("registration"))
    for e in _elements(sh.ctx, sh.track, sh.a_pid, floor):
        hit = []
        for s in [*sh.through, *sh.loose]:
            t = {"source": "riser", "registration": view, "pipe": s["kind"] == Y.PIPE, "system": s.get("system"), "lettered_size": s.get("size"),
                 "footprint_arch": {"type": "circle", "x": s["at_arch"][0], "y": s["at_arch"][1], "r": s["r"], "size_confirmed": False}}
            ent = X.vertical_entry(t, e["polygon_a"], sh.ppi, X._pair_residual(t, e, e.get("registration"), sh.ppi))
            if ent and not (s["kind"] == Y.PIPE and _on_a_run(sh.ctx, sh, e, s)):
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
        unread = [ent for _s2, ent in hit if ent.get("size_unread")] if not sure and not inside else []
        # the same pipe at a column and at the beam that meets it is one place: both are named
        same = next((p for p in out if {id(s) for s in p["symbols"]} == {id(s) for s in symbols}), None)
        if same is not None:
            args = same["args"]
            args["detail"] = [*args["detail"], ("Also " + ("in" if inside else "at the edge of"), f"a concrete {member}")]
            args["crop"]["members"] = [*(args["crop"].get("members") or []), [[round(q[0], 1), round(q[1], 1)] for q in e["polygon_a"]]]
            if sure and sh.lined and args["status"] != M.FLAG:
                args["status"], args["story"] = M.FLAG, [args["story"][0], "Flag for engineer review before pouring."]
            continue
        out.append({"kind": what, "with": "concrete", "x": x, "y": y, "sheet": sh, "floors": [floor], "symbols": symbols, "member": member, "args": dict(
            title=f"{what[0].upper()}{what[1:]} {'in' if inside else 'against'} a concrete {X._STRUCT_WORD[e['element']]}",
            story=[f"{sh.p_no} draws {_a(what)} {'inside' if inside else 'close beside' if unread else 'at the edge of'} a concrete {member}."
                   + (" " + X.size_unread_words(unread, None) if unread else ""),
                   "Flag for engineer review before pouring." if sure and sh.lined else "Check on site before pouring"
                   + ("." if sure or unread else f": the overlap is {SMALL_OVERLAP}")],
            status=sh.status if sure else M.SITE, rank=M.STRUCTURE, crop=crop, sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet"), s_no],
            detail=[("Concrete", member), ("Printed on the plumbing plan", ", ".join(str(s["label"]) for s in symbols if s.get("label")) or (
                "nothing the app could read: the layer says what it is" if any(s["kind"] == Y.PIPE for s in symbols) else what))]
            + sh.why_site())})
    return out


def _sleeve_name(hole_rows: Sequence[dict]) -> str:
    refs = [(h.get("sheet") or {}) for h in hole_rows]
    names = list(dict.fromkeys(_no(r.get("sheet_number")) if r.get("sheet_number") else str(r.get("sheet_title") or "").strip() for r in refs))
    names = [n for n in names if n]
    return f"the sleeve plan ({', '.join(names[:2])})" if names else "the sleeve plan"


def _maybe_items(sh: _Sheet, floor: str) -> List[dict]:
    """Circles of the plumbing plan that the app could not read, with their middle inside a concrete column or wall: what they are is not known, so each
    concrete member gets one place to check on site. Without it a pipe drawn with another pen than its neighbours is lost without a word."""
    row = sh.row
    round_ = [s for k in ("unread", "unproven", "other_at") for s in row.get(k) or () if s.get("at_arch") and not s.get("kind") and 2 * float(s["r"]) <= DRAIN_MAX_IN * sh.ppi]
    known = [s["at_arch"] for s in row["symbols"] if s.get("at_arch")]
    round_ = [s for n, s in enumerate(round_) if not any(math.dist(s["at_arch"], q) <= Y.SAME_CENTRE_PT for q in known + [p["at_arch"] for p in round_[:n]])]
    out: List[dict] = []
    if not round_:
        return out
    for e in _elements(sh.ctx, sh.track, sh.a_pid, floor):
        if e["element"] not in ("column", "shear_wall"):
            continue
        poly = e["polygon_a"]
        xs, ys = [q[0] for q in poly], [q[1] for q in poly]
        hit = [s for s in round_ if min(xs) <= s["at_arch"][0] <= max(xs) and min(ys) <= s["at_arch"][1] <= max(ys) and C.point_in_poly(tuple(s["at_arch"]), poly)]
        for g in _clusters(hit, X.ONE_PLACE_IN * sh.ppi):
            n, noun = len(g), X._STRUCT_WORD[e["element"]]
            member = noun + (f" {e['tag']}" if e.get("tag") else "")
            x, y = _middle(g)
            crop = sh.picture(g)
            crop["member"] = [[round(q[0], 1), round(q[1], 1)] for q in poly]
            out.append({"kind": "unread circles", "with": "concrete", "x": x, "y": y, "sheet": sh, "floors": [floor], "symbols": g, "member": member, "args": dict(
                title=f"{_s(n, 'circle')} that may be {'a pipe' if n == 1 else 'pipes'}, drawn inside a concrete {noun}",
                story=[f"{sh.p_no} draws {'a circle' if n == 1 else f'{n} circles'} inside {'' if e.get('tag') else 'a '}concrete {member}. The app could not read what {'it is' if n == 1 else 'they are'}.",
                       f"Find out from the plumber whether {'it is a pipe' if n == 1 else 'they are pipes'}. If so, the engineer has to approve a hole there before pouring."],
                status=M.SITE, rank=M.STRUCTURE, crop=crop, sheets=[row.get("plumbing_sheet"), row.get("arch_sheet"), _no((e.get("s_sheet") or {}).get("sheet_number"))],
                detail=[("Concrete", member), ("Drawn", "with its middle inside the concrete" if n == 1 else "with their middles inside the concrete")] + sh.why_site())})
    return out


def _hole_word(symbols: Sequence[dict]) -> str:
    return " or ".join(dict.fromkeys(HOLE_WORD[s["system"]] for s in symbols))


def _span(inches: Sequence[float]) -> str:
    """"about 5 ft", "about 15 in to 3 ft"."""
    a, b = _feet(min(inches)), _feet(max(inches))
    return a if a == b else f"{a} to {b.replace('about ', '')}"


def _with_concrete(sh: _Sheet, place: dict, lost: Sequence[Tuple[dict, dict]], plan: str) -> None:
    """A pipe that already is a place of this list for its concrete: what the sleeve plan shows at it is said there, not as a second place."""
    symbols = [s for s, _g in lost]
    args, none, word = place["args"], [g for _s2, g in lost if g["in"] is None], _hole_word(symbols)
    near = [g["in"] if g["in"] is not None else g["nearest"] for _s2, g in lost if g["in"] is not None or g["nearest"] is not None]
    args["detail"] = [*args["detail"], ("Sleeve plan", f"{_what(symbols)}: no {word} sleeve within {X.MATCH_IN:g} in on {plan}"
                                       + (f"; the nearest is {_span(near)} away" if near else "") + ("; " + _maybe_words(none).lower().rstrip(".") if _maybe_words(none) else ""))]
    if not [g for g in none if not g.get("maybe")]:
        return
    small = args["story"][1].endswith(SMALL_OVERLAP)
    if small:
        args["detail"].append(("Overlap with the concrete", SMALL_OVERLAP))
    if sh.lined:
        args["status"] = M.FLAG
    args["story"] = [args["story"][0], "The sleeve plan shows no hole for it either. "
                     + ("Flag for engineer review" if sh.lined else "Check on site and ask the engineer") + " before pouring."]
    if small:                                                      # the missing hole is the engineer's; the concrete by itself would be a check on site
        args["title"] = args["title"].replace(" against ", ": no hole for it, close to ", 1) if len(symbols) == 1 else args["title"].replace(" against ", ": no hole for them, close to ", 1)
        args["story"][1] = (f"The sleeve plan shows no hole for {'it' if len(symbols) == 1 else 'them'}: " + ("flag for engineer review" if sh.lined else "check on site and ask the engineer")
                            + f" before pouring. Its overlap with the concrete is {SMALL_OVERLAP}")


def _sleeve_items(sh: _Sheet, floor: str, arch: Optional[List[dict]], at_concrete: Sequence[dict] = ()
                  ) -> Tuple[List[dict], List[dict], List[Tuple[dict, dict]]]:
    """(items, the symbols that are said, [(symbol, match)] of the loose pipes with no hole at them): the places whose pipe has no hole of its
    kind at it (MATCH_IN) on the floor's sleeve plan. `at_concrete` are the places already found in the concrete."""
    holes = _holes(sh.ctx, sh.track, sh.a_pid, floor)
    both = [*sh.through, *sh.loose]
    if not holes or not both:
        return [], [], []
    small = any(s["kind"] in (Y.FLOOR_DRAIN, Y.AREA_DRAIN) for s in both) and any(_wide_hole(h) for h in holes)
    got = match_holes(both, holes, sh.ppi, tagged_pipes(sh.ctx, sh.track, sh.a_pid), _toilets(sh) if small else None)
    plan = _sleeve_name(holes)
    # a pipe that stands in a drawn opening needs no hole of its own (what the opening is for is asked by plan_clash_boxes)
    boxes = _openings(sh.ctx, sh.track, sh.a_pid, floor)
    off = [(s, g) for s, g in zip(both, got) if (g["in"] is None or g["in"] > X.MATCH_IN) and not any(C.point_in_poly(tuple(s["at_arch"]), p) for p in boxes)]
    some = _maybe_holes(sh.ctx, sh.track, sh.a_pid, floor, sh.ppi)
    for s, g in off:
        g["maybe"] = _maybe_hole(s, some, sh.ppi)
    # a pipe in an opening nobody could read is one place of the list, that opening's (plan_clash_boxes): not a second one here
    from lib.plan_clash_boxes import _PIPES_OK                      # (there an opening the architect names a shaft is passed over: it is said here)
    names = [(str(l["text"]).upper(), (l["x"], l["y"])) for l in (sh.ctx.facts.get("labels") or {}).get(str(sh.a_pid)) or []]
    held = [s for s, g in off if (g["maybe"] or {}).get("inside") and sh.ctx.scales.get(sh.a_pid)
            and not any(_PIPES_OK.search(t) and C.point_in_poly(at, g["maybe"]["poly"]) for t, at in names)]
    off = [(s, g) for s, g in off if not any(s is h for h in held)]
    lost, loose = [p for p in off if p[0].get("through")], [p for p in off if not p[0].get("through")]
    said = [s for s, _g in lost]

    def concrete_of(symbols):
        return next((p for p in at_concrete if any(s is q for s in symbols for q in p["symbols"])), None)
    out = []
    vents = [(s, g) for s, g in lost if s["system"] == "vent"]
    alone = [p for p in vents if concrete_of([p[0]]) is None]
    for p in vents:
        if concrete_of([p[0]]) is not None:
            _with_concrete(sh, concrete_of([p[0]]), [p], plan)
    unsure = [p for p in alone if p[1]["in"] is None and p[1]["maybe"]]          # something near may be the hole: a place of its own, to check on site
    whole, in_box = alone, sum(1 for s in held if s.get("through") and s["system"] == "vent")
    for alone in ([p for p in whole if not any(p is q for q in unsure)], unsure):
        if not alone:
            continue
        every = [s for s in sh.through if s["system"] == "vent"]
        # the picture shows the sleeves round the vents: one far from every vent (a legend's sample) only makes the picture smaller
        mine = [h for h in holes if h.get("system") == "vent" and any(
            math.dist(s["at_arch"], (h["footprint_arch"]["x"], h["footprint_arch"]["y"])) <= PICTURE_IN * sh.ppi for s, _g in alone)]
        symbols = [s for s, _g in alone]
        x, y = _middle(symbols)
        far = [g["in"] if g["in"] is not None else g["nearest"] for _s2, g in alone if g["in"] is not None or g["nearest"] is not None]
        flag = sh.lined and alone is not unsure and any(g["in"] is None for _s2, g in vents if not g.get("maybe"))
        near_it = _maybe_words([g for _s2, g in alone])
        place = sh.where(x, y) if len(alone) == 1 else "All over " + sh.a_no
        have, other, rest = len(every) - len(vents) - in_box, len(vents) - len(whole), len(whole) - len(alone)
        out.append({"kind": "vents", "with": "sleeves", "x": x, "y": y, "sheet": sh, "floors": [floor], "place": place, "args": dict(
            title=(f"{len(alone if rest or in_box else vents)} of {len(every)} vents {'have' if len(alone if rest or in_box else vents) != 1 else 'has'} no sleeve where {'they are' if len(alone if rest or in_box else vents) != 1 else 'it is'} drawn" if len(every) > 1 else
                   "A vent has no sleeve where it is drawn"),
            story=[f"{sh.p_no} draws {_s(len(every), 'vent')} through this slab; "
                   + ("it has no" if len(every) == 1 else "none has a" if not have else f"only {_s(have, 'has', 'have')} a")
                   + f" vent sleeve within {X.MATCH_IN:g} in on {plan}." + (f" {near_it}" if near_it else ""),
                   "Flag for engineer review: which plan is right?" if flag else "Check on site and ask the engineer which plan is right."],
            status=M.FLAG if flag else M.SITE, rank=M.FIXTURE, crop=sh.picture(symbols, mine),
            sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet")],
            detail=([("Nearest vent sleeve", _span(far))] if far else [])
            + ([("Listed by itself", f"{other} of them, because it stands at concrete" if other == 1 else
                 f"{other} of them, because they stand at concrete")] if other else [])
            + ([("Also without a vent sleeve", " and ".join(([f"{rest} that {'have' if rest != 1 else 'has'} {'nothing near' if alone is unsure else 'something near that could not be read'}"] if rest else [])
                                                           + ([f"{in_box} inside an opening whose purpose could not be read"] if in_box else [])) + ": listed by itself")] if rest or in_box else [])
            + [("In the picture", "circles are the vents of the plumbing plan, squares the vent sleeves")] + sh.why_site())})
    drains = [(s, g) for s, g in lost if s["system"] != "vent"]
    for place in _clusters([s for s, _g in drains], ONE_PLACE_IN * sh.ppi):
        pairs = [p for p in drains if any(p[0] is s for s in place)]
        if concrete_of(place) is not None:
            _with_concrete(sh, concrete_of(place), pairs, plan)
            continue
        out.append(_drain_item(sh, floor, pairs, holes, plan, arch))
    left = []
    for p in loose:
        if concrete_of([p[0]]) is None:
            left.append(p)
        else:
            c = concrete_of([p[0]])
            c["args"]["detail"] = [*c["args"]["detail"], ("Sleeve plan", f"{_what([p[0]])}: no hole of its kind within {X.MATCH_IN:g} in on {plan}")]
    return out, said, left


def _toilets(sh: _Sheet) -> Optional[List[Tuple[float, float]]]:
    """Where the plumbing sheet and the architect's plan print a toilet, in the architect's frame; None when neither could be read."""
    if getattr(sh, "toilets", False) is not False:
        return sh.toilets
    pages = {str(p.get("page_id")): p for p in sh.ctx.pages}
    reg = sh.row.get("registration") or {}
    out: Optional[List[Tuple[float, float]]] = None
    from lib.plan_align import to_arch_point
    own = {"dx": 0.0, "dy": 0.0}
    for pid, at in ((str(sh.row.get("plumbing_page_id")), dict(reg, dx=float(reg.get("dx") or 0.0), dy=float(reg.get("dy") or 0.0))), (sh.a_pid, own)):
        try:
            pg = sh.ctx.open_page(pages[pid]) if sh.ctx.open_page is not None and pid in pages else None
            if pg is None:
                continue
            try:
                words = [(str(t).strip().upper(), float(x), float(y)) for t, x, y in pg.words]
            finally:
                pg.close()
        except Exception:
            continue
        out = (out or []) + [to_arch_point(x, y, at) for t, x, y in words if TOILET_WORD.fullmatch(t)]
    sh.toilets = out
    return out


def _drain_item(sh: _Sheet, floor: str, pairs: Sequence[Tuple[dict, dict]], holes: Sequence[dict], plan: str, arch: Optional[List[dict]]) -> dict:
    """ONE PLACE where drains have no sleeve at them, or have it 12 to 30 in off."""
    pairs = sorted(pairs, key=lambda p: p[0]["kind"] == Y.OVERFLOW)
    g_ = [s for s, _g in pairs]
    x, y = _middle(g_)
    what, word = _what(g_), _hole_word(g_)
    kinds = {k for s in g_ for k in hole_kinds(s)}
    kin = sorted((math.dist((x, y), (h["footprint_arch"]["x"], h["footprint_arch"]["y"])) / sh.ppi, i) for i, h in enumerate(holes)
                 if h.get("system") in kinds)
    none = [g for _s2, g in pairs if g["in"] is None]
    a_word = _nearest_drain(sh, g_, arch)
    if none:
        near = min((g["nearest"] for g in none if g["nearest"] is not None), default=None)
        if near is not None and near > X.NEAR_MAX_IN:
            near = kin[0][0]                                # said from the middle of the place, as it is measured on the picture
        off = None if near is None else _feet(near)
        one = f"{plan} has no {word} sleeve on this floor{' that could be read' if any(g.get('maybe') for g in none) else ''}." if near is None else \
            f"{plan} has fewer {word} sleeves within {X.NEAR_MAX_IN:g} in than there are pipes for them." if near <= X.NEAR_MAX_IN else \
            f"the nearest {word} sleeve on {plan} is {off} away."
        wide = min((g["wide"] for g in none if g.get("wide")), default=None)
        title = f"no sleeve where {'they are' if len(g_) > 1 else 'it is'} drawn" if wide is None else "no hole of its own where it is drawn" if len(g_) == 1 else "no holes of their own where they are drawn"
        if wide:
            one = f"the nearest {word} hole on {plan}, {wide[1]:g} in wide, is {_feet(wide[0])} away and may be a toilet's."
        reason = "the hole may be missing or in the wrong place"
    else:
        near = max(g["in"] for _s2, g in pairs)
        off = _span([g["in"] for _s2, g in pairs])
        one = f"the nearest free {word} sleeve{' on' if len(g_) == 1 else 's on'} {plan} {'is' if len(g_) == 1 else 'are'} {off} away."
        title = f"the sleeve is drawn {_feet(near)} off"
        reason = "the hole may be in the wrong place"
    near_it = _maybe_words([g for _s2, g in pairs])
    if near_it:
        one += f" {near_it}"
    flag = sh.lined and any(not g.get("maybe") for g in none) and not any(g.get("wide") for g in none)
    two = ("Flag for engineer review" if flag else "Check on site and ask the engineer") + " before pouring"
    if a_word and a_word["d"] > ARCH_WORD_IN:
        two += f": the nearest drain the architect prints (\"{a_word['text']}\") is {_feet(a_word['d'])} away{' too' if none else ''}."
    else:
        two += f": {reason}."
    pic_words = [(a_word["x"], a_word["y"])] if a_word and a_word["d"] <= PICTURE_IN * 2 else []
    return {"kind": what, "with": "sleeves" if none else "sleeves off", "x": x, "y": y, "sheet": sh, "floors": [floor], "args": dict(
        title=f"{what[0].upper()}{what[1:]}: {title}", story=[f"{sh.p_no} draws {_a(what)} here; {one}", two],
        status=M.FLAG if flag else M.SITE, rank=M.FIXTURE,
        crop=sh.picture(g_, [holes[i] for v, i in kin[:len(g_)] if v <= PICTURE_IN * 2], pic_words),
        sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet")],
        detail=[("Printed on the plumbing plan", ", ".join(str(s["label"]) for s in g_ if s.get("label")) or what)]
        + ([(f"Nearest {word} sleeve", off)] if off else [])
        + ([("Architect's drain", f"\"{a_word['text']}\", {_feet(a_word['d'])}")] if a_word else [])
        + [("In the picture", "circles are the drains of the plumbing plan, squares the nearest sleeves")] + sh.why_site())}


def _loose_items(ctx, found: Sequence[Tuple[_Sheet, str, List[Tuple[dict, dict]]]]) -> List[dict]:
    """The pipes that may end at their floor and have no hole at them: one item for the building, its plans listed, the plan with most in the picture."""
    out = []
    by: Dict[Any, Dict[int, Tuple[_Sheet, List[str], List[dict]]]] = defaultdict(dict)
    for sh, floor, off in found:
        if off:
            _sh, floors, symbols = by[sh.track].setdefault(id(sh), (sh, [], []))
            floors.append(floor)
            symbols += [s for s, _g in off if not any(s is q for q in symbols)]
    for plans in by.values():
        plans = sorted(plans.values(), key=lambda p: -len(p[2]))
        sh, _floors2, mine = plans[0]
        every, drawn = [s for p in plans for s in p[2]], [s for p in plans for s in p[0].loose]
        x, y = _middle(mine)
        one = len(every) == 1
        holes = [h for h in _holes(ctx, sh.track, sh.a_pid, _floors2[0]) if any(
            math.dist(s["at_arch"], (h["footprint_arch"]["x"], h["footprint_arch"]["y"])) <= PICTURE_IN * sh.ppi for s in mine)]
        names = _names(every)
        out.append({"kind": "loose", "with": "sleeves", "x": x, "y": y, "sheet": sh, "floors": list(dict.fromkeys(f for p in plans for f in p[1])),
                    "place": sh.where(x, y) if one else "All over " + ", ".join(p[0].a_no for p in plans), "args": dict(
            title=f"{names} {'has' if one else 'have'} no sleeve where {'it is' if one else 'they are'} drawn",
            story=[(f"{sh.p_no} draws" if len(plans) == 1 else f"{len(plans)} plumbing plans draw") + f" {_names(drawn)}; "
                   + (f"{len(every)} of them {'has' if one else 'have'}" if len(drawn) > 1 else "it has")
                   + f" no hole of {'its' if one else 'their'} kind within {X.MATCH_IN:g} in on the sleeve plan{'s' if len(plans) > 1 else ''}.",
                   f"The drawings do not say whether {'it goes' if one else 'they go'} through this floor. Check on site before pouring."],
            status=M.SITE, rank=M.OTHER, crop=sh.picture(mine, holes),
            sheets=[v for p in plans for v in (p[0].row.get("plumbing_sheet"), p[0].row.get("arch_sheet"))],
            detail=[(f"{p[0].p_no}, {C.floors_words(p[1])}", f"{len(p[2])}: {_places(ctx, p[0].row, p[2])}") for p in plans]
            + [("In the picture", f"circles are these pipes on {sh.p_no}, squares the sleeves near them")] + sh.why_site())})
    return out


def _nearest_drain(sh: _Sheet, g: Sequence[dict], arch: Optional[Sequence[dict]]) -> Optional[dict]:
    """The architect's nearest printed drain of the same sort, with its distance "d" in inches."""
    x, y = _middle(g)
    return min((dict(a, d=math.dist((x, y), (a["x"], a["y"])) / sh.ppi) for a in arch or () if a["kind"] in SAME_DRAIN[g[0]["kind"]]),
               key=lambda a: a["d"], default=None)


def _a(what: str) -> str:
    if what[0].isdigit():
        return what
    return ("an " if what[0] in "aeiou" else "a ") + what


def drains_side_by_side(places: Sequence[Sequence[dict]], arch: Sequence[dict], ppi: float) -> List[List[dict]]:
    """For every place of the plumbing plan the architect's printed drains that are its own: of its kind, within ARCH_WORD_IN, and nearer to it than to any
    other place such a drain could belong to. A drain of the architect's belongs to one place."""
    mine: List[List[dict]] = [[] for _ in places]
    for a in arch:
        near = [(math.dist(_middle(g), (a["x"], a["y"])) / ppi, n) for n, g in enumerate(places) if any(a["kind"] in SAME_DRAIN[s["kind"]] for s in g)]
        # a drain without a sort of its own takes one only when no drain that has one stands there
        near = [(d, places[n][0]["kind"] == Y.DRAIN, n) for d, n in near if d <= ARCH_WORD_IN]
        if near:
            mine[min(near, key=lambda q: (q[1], q[0]))[2]].append(a)
    return mine


def _fewer_drains(sh: _Sheet, floor: str, places: Sequence[Sequence[dict]], own: Sequence[Sequence[dict]]) -> List[dict]:
    """The places where the plumbing plan draws more roof drains side by side than the architect prints, as one item."""
    got = [(g, a) for g, a in zip(places, own) if a and all(s["kind"] == Y.ROOF_DRAIN for s in g) and len(g) > len(a)]
    if not got:
        return []
    symbols, words = [s for g, _a2 in got for s in g], [(w["x"], w["y"]) for _g, a in got for w in a]
    x, y = _middle(symbols)
    n, m = sorted({len(g) for g, _a2 in got}), sorted({len(a) for _g, a in got})
    some = lambda v: str(v[0]) if len(v) == 1 else f"{v[0]} to {v[-1]}"
    at = "here" if len(got) == 1 else f"at each of {len(got)} places"
    text = " or ".join(dict.fromkeys(f'"{w["text"]}"' for _g, a in got for w in a))
    return [{"kind": "roof drains", "with": "architect's number", "x": x, "y": y, "sheet": sh, "floors": [floor],
             "place": sh.where_seen(x, y) if len(got) == 1 else f"At {len(got)} places of {sh.a_no}", "args": dict(
        title="The two plans show a different number of roof drains",
        story=[f"{sh.p_no} draws {some(n)} roof drains side by side {at}; {sh.a_no} prints {some(m)} ({text}).",
               "Ask the plumber and the architect which is right before the roof is framed: one of them may be the overflow drain."],
        status=M.SITE, rank=M.FIXTURE, crop=sh.picture(symbols, (), words), sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet")],
        detail=[("In the picture", "circles are the drains of the plumbing plan")] + sh.why_site())}]


def _one_count(sh: _Sheet, floor: str, out: List[dict], every: Sequence[Sequence[dict]], others: Sequence[Sequence[dict]], arch: Sequence[dict]) -> List[dict]:
    """Roof drains that stand at several places away from the architect's, on a roof where the two plans do not even draw the same number of them: that
    is one difference, said with the two numbers and every place, not one line for each place."""
    roof = (Y.ROOF_DRAIN, Y.OVERFLOW)
    away = [f for f in out if f["with"] == "architect" and all(s["kind"] in roof for s in f["_g"])]
    fewer = [f for f in out if f["with"] == "architect's number"]
    symbols = [s for g in [*every, *others] for s in g if s["kind"] in roof]
    words = [a for a in arch if a["kind"] in roof]
    if len(away) + len(fewer) < 2 or not away or len(symbols) == len(words):
        return out
    marks = [s for f in away for s in f["_g"]]
    x, y = _middle(marks)
    far = [f["_a"]["d"] for f in away if f["_a"]]
    what = "roof drains" if all(s["kind"] == Y.ROOF_DRAIN for s in symbols) and all(a["kind"] == Y.ROOF_DRAIN for a in words) else "roof and overflow drains"
    n = len(away)
    near = "" if not far else f"; the nearest one stands {_feet(min(far))} away" if len(far) == 1 else f"; the nearest ones stand {_feet(min(far))} to {_feet(max(far))} away" if _feet(min(far)) != _feet(max(far)) else f"; the nearest ones stand {_feet(min(far))} away"
    one = {"kind": "roof drains", "with": "architect's count", "x": x, "y": y, "sheet": sh, "floors": [floor], "place": f"At {n} places of {sh.a_no}" if n > 1 else away[0]["place"], "args": dict(
        title=f"The two plans show a different number of {what}",
        story=[f"{sh.p_no} draws {len(symbols)} {what} here and {sh.a_no} prints {len(words)}. At {_s(n, 'place')} of {sh.p_no} the architect prints none within {ARCH_WORD_IN / 12:g} ft{near}.",
               "Flag for engineer review: which plan is right?" if sh.lined else "Check on site and ask the engineer which plan is right."],
        status=sh.status, rank=M.FIXTURE, crop=sh.picture(marks), sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet")],
        detail=[("Places", "; ".join(f"{len(f['_g'])} at {f['place'][0].lower()}{f['place'][1:]}" + (f" ({_feet(f['_a']['d'])} from \"{f['_a']['text']}\")" if f["_a"] else "") for f in away))]
        + [("Side by side", f["args"]["story"][0]) for f in fewer] + [("In the picture", "circles are the drains of the plumbing plan")] + sh.why_site())}
    return [one] + [f for f in out if not any(f is q for q in away + fewer)]


def _architect_items(sh: _Sheet, floor: str, arch: Optional[List[dict]], told: Sequence[dict], unknown: Optional[List[dict]] = None,
                     nosort: Optional[List[Tuple[dict, str]]] = None) -> List[dict]:
    """Drains that stand far from every drain the architect prints, where the sleeve plan did not already make the place an item. A printed drain that is
    another plumbing drain's own is no answer: a drain with no sort, where every printed drain is another's, goes to `unknown`;
    a drain with no sort, where the nearest free one far away is of a named sort, goes to `nosort` with that word: they may be two different things."""
    if not arch:
        return []
    every = _clusters([s for s in sh.through if s["kind"] in DRAINS], ONE_PLACE_IN * sh.ppi)
    # the roof's drains are on the drain plan and its water plan draws only some of them: a printed drain may be another sheet's
    others = _clusters([s for r in sh.ctx.plumbing if r.get("record_type") == Y.RECORD_TYPE and r is not sh.row and r.get("track") == sh.track
                        and str(r.get("arch_page_id")) == sh.a_pid and not r.get("placement_refused") and r.get("plumbing_page_id") != sh.row.get("plumbing_page_id")
                        for s in r.get("symbols") or () if s.get("through") and s.get("at_arch") and s["kind"] in DRAINS], ONE_PLACE_IN * sh.ppi)
    others = [g for g in others if all(math.dist(_middle(g), _middle(e)) > ONE_PLACE_IN * sh.ppi for e in every)]      # the same drain on both sheets is one
    own = drains_side_by_side([*every, *others], arch, sh.ppi)
    free = [a for a in arch if not any(a is q for v in own for q in v)]
    out = _fewer_drains(sh, floor, every, own)
    for whole, mine in zip(every, own):
        g = [s for s in whole if not any(s is t for t in told)]
        if mine or not g or _nearest_drain(sh, g, arch) is None:
            continue
        x, y = _middle(g)
        a = _nearest_drain(sh, g, free)
        if a is not None and a["d"] <= ARCH_WORD_IN:
            continue
        if a is not None and a["kind"] != Y.DRAIN and all(s["kind"] == Y.DRAIN for s in g):
            a = _nearest_drain(sh, g, [v for v in free if v["kind"] == Y.DRAIN])
            if a is None:
                if nosort is not None:
                    nosort += [(s, _nearest_drain(sh, g, free)["text"]) for s in g]
                continue
        what = _what(sorted(g, key=lambda s: s["kind"] == Y.OVERFLOW))
        if a is None:
            if all(s["kind"] == Y.DRAIN for s in g):
                if unknown is not None:
                    unknown += g
                continue
            out.append({"kind": what, "with": "architect", "_g": g, "_a": None, "x": x, "y": y, "sheet": sh, "floors": [floor], "place": sh.where_seen(x, y), "args": dict(
                title=f"{what[0].upper()}{what[1:]}: the architect shows none here",
                story=[f"{sh.p_no} draws {_a(what)} here; every drain of that sort {sh.a_no} prints stands at another drain of the plumbing plans.",
                       "Flag for engineer review: which plan is right?" if sh.lined else "Check on site and ask the engineer which plan is right."],
                status=sh.status, rank=M.FIXTURE, crop=sh.picture(g), sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet")],
                detail=[("Printed on the plumbing plan", ", ".join(str(s["label"]) for s in g if s.get("label")) or what)] + sh.why_site())})
            continue
        out.append({"kind": what, "with": "architect", "_g": g, "_a": a, "x": x, "y": y, "sheet": sh, "floors": [floor], "place": sh.where_seen(x, y), "args": dict(
            title=f"{what[0].upper()}{what[1:]}: the architect shows another place",
            story=[f"{sh.p_no} draws {_a(what)} here; the nearest drain {sh.a_no} prints is \"{a['text']}\", {_feet(a['d'])} away.",
                   "Flag for engineer review: which plan is right?" if sh.lined else "Check on site and ask the engineer which plan is right."],
            status=sh.status, rank=M.FIXTURE, crop=sh.picture(g, (), [(a["x"], a["y"])] if a["d"] <= PICTURE_IN * 2 else []),
            sheets=[sh.row.get("plumbing_sheet"), sh.row.get("arch_sheet")],
            detail=[("Printed on the plumbing plan", ", ".join(str(s["label"]) for s in g if s.get("label")) or what)] + sh.why_site())})
    return _one_count(sh, floor, out, every, others, arch)


def _one_per_plan(found: List[dict]) -> List[dict]:
    """More than PLACES_BEFORE_ONE_ITEM places of one plan and floor with the same difference become one item with every place marked."""
    by: Dict[Tuple, List[dict]] = defaultdict(list)
    for f in found:
        by[(id(f["sheet"]), f["with"], tuple(f["floors"]), f["args"]["status"]) if f["with"] != "concrete" and f["kind"] not in ("vents", "loose") else (id(f),)].append(f)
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
        other = f"the sleeve plan has no sleeve of their kind within {X.NEAR_MAX_IN:g} in" if first["with"] == "sleeves" else \
            f"their sleeve is drawn {X.MATCH_IN:g} to {X.NEAR_MAX_IN:g} in off" if first["with"] == "sleeves off" else \
            f"no drain that {sh.a_no} prints is within {ARCH_WORD_IN / 12:g} ft"
        out.append(dict(first, kind="drains", x=x, y=y, place="All over " + sh.a_no, args=dict(
            first["args"], title=f"Drains in {len(fs)} places are not where the {'architect shows them' if first['with'] == 'architect' else 'sleeves are'}",
            crop=crop,
            story=[f"{sh.p_no} draws drains in {len(fs)} places where {other}.",
                   "Flag for engineer review: which plan is right?" if first["args"]["status"] == M.FLAG else
                   "Check on site and ask the engineer which plan is right."],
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

def _places(ctx, row, points: Sequence[dict], sh: Optional[_Sheet] = None) -> str:
    """"near mech room (2), upper left of the plan": where unread symbols stand, by the architect's room names when the sheet is placed."""
    a_pid = str(row.get("arch_page_id"))
    ppi = X._ppi(ctx.scales, a_pid) or X.PT_PER_INCH
    on_plan = all(p.get("at_arch") for p in points)
    pts = [tuple(p["at_arch"]) if on_plan else (p["x"], p["y"]) for p in points]
    everything = [((s["at_arch"] or (s["x"], s["y"])) if on_plan else (s["x"], s["y"])) for s in
                  row["symbols"] + row["unread"] + (row.get("unproven") or [])]
    everything = [p for p in everything if p] + ([(l["x"], l["y"]) for l in _rooms(ctx, a_pid)] if on_plan else []) or pts
    box = (min(p[0] for p in everything), min(p[1] for p in everything), max(p[0] for p in everything), max(p[1] for p in everything))
    said = Counter()
    for x, y in pts:
        if sh is not None and on_plan:
            w = sh.where_seen(x, y)
            said[w[0].lower() + w[1:]] += 1
            continue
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

    def whys(rows):
        c = Counter(u["why"] for u in rows)
        return "; ".join(w + (f" ({n})" if len(c) > 1 else "") for w, n in c.most_common())
    bare = [u for u in un if u.get("kind")]
    un = [u for u in un if not u.get("kind")]
    if un:
        line(f"{_s(len(un), 'round symbol')} the size of a pipe or larger {'was' if len(un) == 1 else 'were'} not read", f"{whys(un)}. Where: {_places(ctx, row, un)}")
    if bare:
        line(f"{_s(len(bare), 'drain symbol')} {'was' if len(bare) == 1 else 'were'} not compared", f"{whys(bare)}. Where: {_places(ctx, row, bare)}")
    unproven = row.get("unproven") or []
    if unproven:
        line(f"{_s(len(unproven), 'circle')} that may be {'a pipe, a drain' if len(unproven) == 1 else 'pipes, drains'} or something else "
             f"{'was' if len(unproven) == 1 else 'were'} not read",
             ("no round tag could be followed to a pipe on any plumbing plan, and no name could be read at one" if row.get("read_from") != "layers"
              else "the layers of this sheet do not say which circles are pipes or drains") + f". Where: {_places(ctx, row, unproven)}")
    small = row.get("other_round") or 0
    if small:
        line(f"{_s(small, 'other round symbol')} that may be {'a pipe, a valve or equipment' if small == 1 else 'pipes, valves or equipment'}",
             "drawn in another size, colour, line or layer than the pipes with round tags, or with a gap in the circle")
    lost = row.get("tags_lost") or []
    if lost:
        line(f"{_s(len(lost), 'round pipe tag')} whose pipe was not found", "the line from the tag could not be followed to a pipe"
             + (f". Their pipes may be among the {len(un)} round symbols above" if len(un) > 1 else ""))
    alone = row.get("labels_alone") or []
    if alone:
        by: Dict[str, Counter] = defaultdict(Counter)
        for a in alone:
            by[str(a.get("why") or "no symbol was found beside it")][a["text"]] += 1
        line(f"{_s(len(alone), 'printed drain or vent name')} {'was' if len(alone) == 1 else 'were'} not matched to a symbol", "; ".join(
            ", ".join(f"\"{t}\"" + (f" ({n})" if n > 1 else "") for t, n in c.most_common(PLACES_SAID))
            + (f" and {len(c) - PLACES_SAID} more" if len(c) > PLACES_SAID else "") + f": {w}" for w, c in sorted(by.items())))
    return out


# ── the check ──────────────────────────────────────────────────────────────

def clash_more(ctx) -> Dict[str, List[dict]]:
    rows = [r for r in ctx.plumbing if r.get("record_type") == Y.RECORD_TYPE]
    lined = {(r.get("track"), str(r.get("plumbing_page_id")), str(r.get("arch_page_id"))) for r in ctx.gated.get("plumbing") or ()
             if r.get("record_type") in ("stack", "pipe_segments")}
    found: List[dict] = []
    lines: List[dict] = []
    did: Dict[Any, List[str]] = defaultdict(list)
    read_on: Dict[Any, Dict[str, List[str]]] = defaultdict(dict)               # set -> floor -> the plumbing sheets whose loose pipes met concrete there
    used: Dict[Any, List[str]] = defaultdict(list)
    loose: List[Tuple[_Sheet, str, List[Tuple[dict, dict]]]] = []
    tracks: List[Any] = []
    for row in sorted(rows, key=lambda r: (str(r.get("track")), str(r.get("plumbing_sheet")))):
        track, p_no = row.get("track"), _no(row.get("plumbing_sheet"))
        lines += _unread_lines(ctx, row)
        if row.get("status") == "failed":
            continue
        if track not in tracks:
            tracks.append(track)
        strange = [s for k in ("unread", "unproven", "other_at") for s in row.get(k) or () if s.get("at_arch") and not s.get("kind")]
        if strange and not row.get("placement_refused") and (track, str(row.get("plumbing_page_id")), str(row.get("arch_page_id"))) in lined \
                and row.get("level") != C.BELOW_SLAB_LEVEL:
            on = _floors(row)
            loose_sheet = _Sheet(ctx, row, on)
            for f in on:
                found += _maybe_items(loose_sheet, f)
        if not row["symbols"] and not row.get("unread"):
            continue

        def not_done(what, why, row=row, track=track, p_no=p_no):
            lines.append(M.not_compared(KIND, track=track, what=f"{p_no}: {what}", why=why, page_id=row.get("plumbing_page_id"),
                                        sheet=row.get("plumbing_sheet")))
        through = [s for s in row["symbols"] if s.get("through")]
        maybe = [s for s in row["symbols"] if s.get("through") is None]          # the drawing does not say whether it goes through this floor
        # a whole plan that nothing can be put beside is said as that, whatever could be read on it
        whole = f"the pipes on this plan{f', with {_names(through)},' if through else ''} against walls, columns, footings and sleeves"
        if row.get("level") == C.BELOW_SLAB_LEVEL:
            not_done(whole, "it is the plan of the pipes under the lowest floor, and no sleeve or floor plan shows that level")
            continue
        if row.get("placement_refused") or not all(s.get("at_arch") for s in through + maybe):
            not_done(whole, draws_two_floors((apart_of(row) or {}).get("said") or row.get("placement_refused")) or "this plan could not be lined up with a floor plan")
            continue
        if (track, str(row.get("plumbing_page_id")), str(row.get("arch_page_id"))) not in lined:
            not_done(whole, "this plan and the floor plan are not proven to be the same floor")
            continue
        floors = _floors(row)
        beside = [s for s in row["symbols"] if s.get("through") is False]
        if beside:
            not_done(_names(beside), "read, but it does not go through this slab, so there is no hole to compare"
                     if len(beside) == 1 else "read, but they do not go through this slab, so there is no hole to compare")
        if not through and not maybe:
            continue
        if not floors:
            not_done(_names(through + maybe), "read, but the sheet's title does not say which floor it is")
            continue
        sh = _Sheet(ctx, row, floors)
        wide = [s for s in through if s["kind"] in DRAINS and 2 * float(s["r"]) > DRAIN_MAX_IN * sh.ppi]
        if wide:
            not_done(_names(wide), f"drawn wider than {DRAIN_MAX_IN:g} in, so {'it is' if len(wide) == 1 else 'they are'} more likely equipment")
            through = sh.through = [s for s in through if not any(s is w for w in wide)]
            if not through and not maybe:
                continue
        arch, arch_why = architect_drains(ctx, sh.a_pid) if any(s["kind"] in DRAINS for s in through) else ([], None)
        against = []
        lone: List[dict] = []
        nosort: List[Tuple[dict, str]] = []
        concrete = [f for f in floors if _elements(ctx, track, sh.a_pid, f)]
        sleeved = [f for f in floors if _holes(ctx, track, sh.a_pid, f)]
        for f in floors:
            in_concrete = _concrete_items(sh, f)
            got, told, off = _sleeve_items(sh, f, arch, in_concrete)
            found += in_concrete + got + _architect_items(sh, f, arch, told, lone, nosort)
            loose.append((sh, f, off))
        if concrete:
            against.append("the concrete")
            for f in concrete:
                read_on[track].setdefault(str(f), []).append(p_no)
        if sleeved:
            against.append("the sleeve plan")
        drains = [s for s in through if s["kind"] in DRAINS]
        lone = [s for n, s in enumerate(lone) if not any(s is q for q in lone[:n])]
        if lone:
            not_done(f"{_names(lone)} ({_places(ctx, row, lone, sh)}) against the architect's drains", f"every drain {sh.a_no} prints stands at another drain of the plumbing plans, so it shows none here")
        plain = [s for n, (s, _t) in enumerate(nosort) if not any(s is q for q, _t2 in nosort[:n])]
        if plain:
            words = " and ".join(dict.fromkeys(f'"{t}"' for _s, t in nosort))
            not_done(f"{_names(plain)} ({_places(ctx, row, plain, sh)}) against the architect's drains", f"the plumbing plan does not say which sort of drain {'it is' if len(plain) == 1 else 'they are'}, "
                     f"and {sh.a_no} prints only {words}, away from {'it' if len(plain) == 1 else 'them'}")
            lone = lone + plain
        met = [s for s in drains if not any(s is q for q in lone) and any(a["kind"] in SAME_DRAIN[s["kind"]] for a in arch or ())]
        measured = list(against)
        if met:
            against.append("the architect's drains")
        alone = [s for s in drains if not any(s is m for m in met + lone)]
        if alone and not arch_why:
            not_done(f"{_names(alone)} against the architect's drains", f"{sh.a_no} prints no drain of that sort by name")
        if against:
            used[track].append(str(row.get("plumbing_page_id")))
            did[track].append(f"{p_no}: " + ", and ".join(
                ([f"{_names(through + maybe)} against {' and '.join(measured)}"] if measured else []) + ([f"{_names(met)} against the architect's drains"] if met else [])))
            used[track].append(sh.a_pid)
        bare, gaps = [f for f in floors if f not in concrete], [f for f in floors if f not in sleeved]
        drawn = {f: got for f in bare if (got := _refused_concrete(ctx, track, sh.a_pid, f))}       # read, and not laid on the plan: not "no concrete was read"
        for sheet, why in dict.fromkeys(drawn.values()):
            at = [f for f in bare if drawn.get(f) == (sheet, why)]
            not_done(f"{_names(through + maybe)} against concrete", f"{sheet} draws the concrete of {C.floors_words(at)}, and it is not compared: {why}")
        bare = [f for f in bare if f not in drawn]
        if gaps and gaps == bare:
            not_done(f"{_names(through + maybe)} against concrete and sleeves", "no concrete and no sleeve plan was read for " + C.floors_words(gaps))
            bare = gaps = []
        if bare:
            not_done(f"{_names(through + maybe)} against concrete", "no concrete was read for " + C.floors_words(bare))
        if gaps:
            not_done(f"{_names(through + maybe)} against sleeves", "no sleeve plan was read for " + C.floors_words(gaps))
        if arch_why:
            not_done(f"{_names(drains)} against the architect's drains", arch_why)
    items = []
    for f in _grouped(_one_per_plan(found + _loose_items(ctx, loose))):
        sh = f["sheet"]
        items.append(M.item(kind=KIND, key=(sh.row.get("plumbing_page_id"), f["with"], f["kind"], round(f["x"] / 12), round(f["y"] / 12)),
                            track=sh.track, floors=f["floors"], place=f.get("place") or sh.where(f["x"], f["y"]), **f["args"]))
    for track in tracks:
        texts = did.get(track) or []
        if texts:                                           # nothing read, or nothing that could be put beside another plan: said above, never "compared"
            lines.append(dict(M.compared(KIND, track=track, text="vents, drains and pipes that carry no round tag: " + "; ".join(texts),
                                         page_ids=list(dict.fromkeys(used[track]))), read_on=dict(read_on.get(track) or {})))
    return {"items": items, "lines": lines}


__all__ = ["clash_more", "match_holes", "architect_drains", "KIND"]
