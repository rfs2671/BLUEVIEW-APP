"""HOLES IN THE FLOOR SLABS: do the drawings agree where the concrete is left open.

Three comparisons, each over every floor of a track, each one place per item (never one per pipe or per floor):

  big_openings            an opening on the sleeve plan, bigger than the size the engineer's notes say is left off the structural
                          plan, with no opening drawn on the structural plan of the same slab
  openings_without_shaft  an opening on the structural plan with no shaft, stair, elevator or opening drawn at it on a floor it joins;
                          and an opening the structural plan still draws inside a change cloud
  holes_floor_to_floor    pipe holes, duct openings and electrical openings that do not stand over one of their kind on the next floor
                          down, with no sideways pipe of their kind drawn; openings that start or stop; storm and vent holes that stop

WHICH SLAB A PLAN SHOWS is proven from the set, never assumed (`shown_slab`): a set that has a plan of this kind for the ROOF, read or
not, draws each floor's OWN slab (no other slab lies over a roof). A roof plan that is not there proves nothing: the hole is then looked
for on the slab under AND the slab over the named floor, and is listed only when it is on neither.

THE LINE-UP. Two sheets are compared only where they share members: the columns and walls the sleeve plan redraws against the ones
the structural plan draws, and one floor's against the next floor's. Their own measured difference is the error used here. A floor
where that cannot be shown is "check on site", or is named as not compared.

A PLAN "DRAWS NO OPENING" is said only when the structural reader read openings somewhere in this set, the hole lies among the
members it read, and the sheet's own dark ink draws no box or cross at the hole. Anything drawn there makes it "check on site".

Everything is measured in inches on the building. Nothing here knows a project."""
from __future__ import annotations

import logging
import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_more as M
from lib import plan_floor_order as FO
from lib import plan_sheet_kind as K
from lib.plan_sleeves import SLEEVE_TITLE

logger = logging.getLogger(__name__)

#: with no printed limit only an opening at least this big on its longer side is listed, and the item says the app chose the size. It is for the
#: engineer only when both its sides are
ASSUMED_LARGE_IN = 24.0
#: an opening this big on both sides is its own item; the others over the limit are one item together
OWN_ITEM_IN = 24.0
#: a hole that stands further than this from every hole of its kind on the next floor does not continue
MOVE_IN = 6.0
#: holes that do not continue are one group while neighbours are this close (one bathroom or kitchen wall)
GROUP_IN = 96.0
#: a group of at least this many is its own item; the smaller ones between the same two floors are one item together
OWN_GROUP = 3
#: an opening that ends on one floor and one that starts on the next are the same duct moved only within this; a big one (OWN_ITEM_IN) of
#: the same size (SAME_SIZE_IN) is the same shaft or chute wherever it starts again
DUCT_REACH_IN = 120.0
SAME_SIZE_IN = 2.0
#: an opening's size is measured on the drawing to about this (in): so close to the notes' limit it is never said for certain to be over it
SIZE_ERR_IN = 1.5
#: a hole that ends under a listed one, this near, or the nearest one of its kind (within DUCT_REACH_IN), is drawn in the listed one's picture and is not named a second time
BELOW_IN = 60.0
#: a hole further than one slab bay from every member the app read is outside the part of the structural plan it knows
BAY_IN = 300.0
#: one opening on several floors
SAME_PLACE_IN = 12.0
#: two outlines of members are the same member when their centres agree this well after the shift between the sheets
ANCHOR_IN = 1.5
ANCHOR_MIN, ANCHOR_SHARE = 4, 0.6
#: a sideways pipe joins two holes when it comes this close to both
RUN_REACH_IN = 12.0
#: a structural sheet whose worst line-up error on the floor plan is more than this (in) proves nothing about a place on it
PLACED_IN = 3.0
#: how far round an opening the architect's words and treads are looked for, the walls that stand round it, and the walls of the space it is in
WORDS_IN, SIDE_WALL_IN, SPACE_IN = 30.0, 12.0, 60.0
#: a stroke of a cross runs within this of its diagonal (degrees), and never as far off it as half the way to the opening's own side
CROSS_DEG = 6.0
#: a line drawn over this share of the opening's short side, clear of its rim by RIM_IN (in), runs through the opening
THROUGH, RIM_IN = 0.5, 4.0
#: a closed box at least this wide and deep that stands clear of the walls round it is an elevator's car or a machine in its shaft
CAR_IN = 36.0
#: a room name this near names the place
PLACE_IN = 120.0

PIPE_KINDS = ("sanitary", "vent", "storm", "cd drain", "dcw", "dhw", "dhwr", "gas", "sprinkler", "ref. lines")
KIND_WORDS = {"sanitary": "drain", "vent": "vent", "storm": "storm drain", "cd drain": "condensate drain", "dcw": "cold water",
              "dhw": "hot water", "dhwr": "hot water return", "gas": "gas", "sprinkler": "sprinkler",
              "ref. lines": "refrigerant line", "duct openings": "duct opening", "elec. lines": "electrical opening"}
#: rain water and vents have to reach the roof: such a hole that stops is counted; any other pipe may end on a floor
TO_THE_ROOF = ("storm", "vent")
_SHAFT = re.compile(r"\b(SHAFT|CHASE|CHUTE|DUCT|MECH|MECHANICAL|VOID|O\.?T\.?B\.?|ATRIUM|HOIST|HOISTWAY|DUMBWAITER|SKYLIGHT|HATCH|COMPACTOR|RAMP|OPENING|OPNG)\b")
_STAIR = re.compile(r"\bSTAIRS?(WAY|WELL)?\b")
_LIFT = re.compile(r"\b(ELEV|ELEVATORS?|LIFT)\b")
_CHUTE = re.compile(r"\b(CHUTE|TRASH|REFUSE|COMPACTOR|GARBAGE|SHAFT|RECYCL\w*)\b")
_ROOM = re.compile(r"^(BED ?ROOM|BATH ?ROOM|KITCHEN|KITCHENETTE|LIVING|DINING|CORRIDOR|HALL|HALLWAY|LOBBY|VESTIBULE|REFUSE|TRASH|LAUNDRY|STORAGE|CLOSET|"
                   r"MECHANICAL|MECH|ELECTRICAL|ELECTRIC|ELEC|METER|BOILER|OFFICE|RECREATION|GYM|FITNESS|TERRACE|STAIRS?|STAIR|ELEVATOR|ELEV|PARKING|GARAGE|"
                   r"BIKE|BICYCLE|PACKAGE|COMPACTOR|SHAFT|PUMP|WATER|GAS|TOILET|STUDIO|FOYER|ENTRY|COMMUNITY|LOUNGE)$")
#: rooms people use: four walls round one of them are the room's, not a shaft's
_LIVED = re.compile(r"^(BED ?ROOM|BED|BR|BATH ?ROOM|BATH|TOILET|W\.?C\.?|POWDER|KITCHEN|KITCHENETTE|LIVING|DINING|CORRIDOR|HALL|HALLWAY|LOBBY|VESTIBULE|FOYER|ENTRY|"
                    r"LAUNDRY|STORAGE|CLOSET|CLO?\.?|W\.?I\.?C\.?|OFFICE|RECREATION|GYM|FITNESS|TERRACE|PARKING|GARAGE|BIKE|BICYCLE|PACKAGE|STUDIO|COMMUNITY|LOUNGE)$")
_FILL = ("ROOM", "RM", "/", "&", "AND", "AREA", "SHAFT")
FLAG_WORDS = "Flag for engineer review before pouring."
SITE_WORDS = "Check on site: "


# ── small geometry, in inches ───────────────────────────────────────────────────────────────────────────

def _arr(poly) -> np.ndarray:
    return np.asarray(poly, dtype=float).reshape(-1, 2)


def _box(poly) -> Tuple[float, float, float, float]:
    a = _arr(poly)
    return float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 0].max()), float(a[:, 1].max())


def _mid(poly) -> Tuple[float, float]:
    x0, y0, x1, y1 = _box(poly)
    return (x0 + x1) / 2, (y0 + y1) / 2


def _inside(poly, pts: np.ndarray) -> np.ndarray:
    p, inside = _arr(poly), np.zeros(len(pts), dtype=bool)
    x, y = pts[:, 0], pts[:, 1]
    for (xa, ya), (xb, yb) in zip(p, np.roll(p, -1, axis=0)):
        hit = (ya > y) != (yb > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            inside ^= hit & (x < (xb - xa) * (y - ya) / (yb - ya) + xa)
    return inside


def _edge_dist(poly, pts: np.ndarray) -> np.ndarray:
    p = _arr(poly)
    best = np.full(len(pts), np.inf)
    for a, b in zip(p, np.roll(p, -1, axis=0)):
        d = b - a
        L = float(d @ d)
        t = np.clip(((pts - a) @ d) / L, 0, 1) if L else np.zeros(len(pts))
        best = np.minimum(best, np.hypot(*(pts - (a + t[:, None] * d)).T))
    return best


def _grid(poly, step: float = 1.0) -> np.ndarray:
    """Points over an outline, its edges left out by half a step so that a shared edge is not outside."""
    x0, y0, x1, y1 = _box(poly)
    nx, ny = max(2, int(round((x1 - x0) / step))), max(2, int(round((y1 - y0) / step)))
    gx, gy = np.meshgrid(x0 + (np.arange(nx) + 0.5) * (x1 - x0) / nx, y0 + (np.arange(ny) + 0.5) * (y1 - y0) / ny)
    pts = np.stack([gx.ravel(), gy.ravel()], 1)
    m = _inside(poly, pts)
    return pts[m] if m.any() else pts


def ft_in(v: float) -> str:
    """Inches as a person says them: 7 in, 2 ft, 12 ft 5 in."""
    n = int(round(v))
    if n < 24:
        return f"{n} in"
    return f"{n // 12} ft" + (f" {n % 12} in" if n % 12 else "")


def _between(lo: float, hi: float) -> str:
    a, b = ft_in(lo), ft_in(hi)
    return f"about {a}" if a == b else f"{a} to {b}"


def ordinal(f: str) -> str:
    return FO.nth(f) if str(f).isdigit() else str(f).replace("_", " ")


# ── the floors of a set ─────────────────────────────────────────────────────────────────────────────────

def floor_rank(f: str) -> float:
    return FO.rank(f)


ROOFS = ("roof", "main_roof", "upper_roof")


def shown_slab(floors_with_a_plan: Sequence[str]) -> Optional[str]:
    """"own" when the plans of one kind draw each named floor's own slab, None when the set does not show it. A plan for the roof can only
    be the roof's own slab. A roof plan that is missing proves nothing: it may be unread, refused or never issued. So this is asked with
    every plan the set HAS, not only with those that could be used."""
    return "own" if {str(f).lower() for f in floors_with_a_plan} & set(ROOFS) else None


_MEZZ = ("mezzanine",)
_LEVELISH = re.compile(r"\b(GROUND|LOWER LEVEL|UPPER LEVEL|LOBBY|PENTHOUSE|P\.?H\.?|CONCOURSE|MAIN (?:FLOOR|LEVEL)|LL-?\d+|B-?\d|P-?\d|PARKING|GARAGE|PLAZA|PODIUM|AMENITY)\b", re.I)
_PART_OF = re.compile(r"\b(ENLARGED|PARTIAL|PART|DETAILS?|CEILING|SECTIONS?|ELEVATIONS?|SCHEDULES?|NOTES|FINISH|FURNITURE|LIGHTING|SITE|ZONING|STAIR|RAMP)\b", re.I)


def _level_without_a_number(title: Any) -> bool:
    """The title is of a plan of a whole level, in words that do not say which floor it is."""
    t = str(title or "")
    return bool(re.search(r"\b(PLAN|LEVEL|FLOOR)\b", t, re.I) and _LEVELISH.search(t) and not _PART_OF.search(t) and not K.floor_keys(t))


def _sheets_words(pages: Sequence[dict]) -> str:
    out = list(dict.fromkeys(M._no(p.get("sheet_number")) or str(p.get("sheet_title")) for p in pages))
    return out[0] if len(out) == 1 else ", ".join(out[:-1]) + " and " + out[-1]


def _mezzanine(plans: Sequence[Tuple[Any, Sequence[str]]], top: Optional[int] = None) -> Optional[float]:
    """Where the mezzanine stands, from the order of the floor plans of one trade in the set: between two consecutive floors, or between the
    highest numbered floor of the whole set (`top`) and the roof. None when their order does not show it."""
    seq = [k for _t, keys in plans for k in keys]
    at = [i for i, k in enumerate(seq) if k in _MEZZ]
    nums = [int(k) for k in seq if str(k).isdigit()]
    if len(at) != 1 or nums != sorted(nums):
        return None
    lo, hi = (seq[at[0] - 1] if at[0] else None), (seq[at[0] + 1] if at[0] + 1 < len(seq) else None)
    if lo and hi and lo.isdigit() and hi.isdigit() and int(hi) - int(lo) == 1:
        return int(lo) + 0.5
    if lo and hi and lo.isdigit() and hi in ROOFS and int(lo) == max(nums + ([] if top is None else [top])):
        return int(lo) + 0.5
    return None


class Floor:
    """What one floor's sheets say, in inches on the architect's plan the rows were placed on."""

    def __init__(self, key: str):
        self.key = key
        self.a: Dict[str, Any] = {}
        self.ppi: Optional[float] = None
        self.s_sheet: Dict[str, Any] = {}
        self.sl_sheet: Dict[str, Any] = {}
        self.solids: List[Tuple[str, Tuple[float, float], Tuple[float, float]]] = []
        self.redraw: List[Tuple[str, Tuple[float, float], Tuple[float, float]]] = []
        self.openings: List[dict] = []
        self.holes: List[dict] = []
        self.runs: List[Tuple[str, List[Tuple[float, float]]]] = []
        self.p_sheets: List[str] = []
        self.s_err = self.sl_err = None      # each sheet's own worst line-up error on the plan (in)
        self.s_fit: Optional[Tuple[float, float, float]] = None      # structural sheet point = k * plan point + t

    def pt(self, poly) -> List[List[float]]:
        """Inches back to the plan's own points (a picture's)."""
        return [[float(x) * self.ppi, float(y) * self.ppi] for x, y in _arr(poly)]


def _reg_err(reg: Optional[dict], ppi: float) -> Optional[float]:
    from lib.plan_sheet import PT_PER_INCH
    v = (reg or {}).get("max_in")
    return None if v is None else float(v) * PT_PER_INCH / ppi


def _member(kind: str, poly_in) -> Tuple[str, Tuple[float, float], Tuple[float, float]]:
    x0, y0, x1, y1 = _box(poly_in)
    return kind, ((x0 + x1) / 2, (y0 + y1) / 2), (x1 - x0, y1 - y0)


def _level_key(level: Any) -> str:
    s = str(level or "")
    return s[6:] if s.startswith("FLOOR_") else s.lower()


def _finite(*v) -> None:
    if not all(math.isfinite(float(x)) for x in v):
        raise ValueError("a place that is not a number")


def read_floors(ctx: M.Ctx, track: Any, bad: Optional[Dict[str, List[Optional[str]]]] = None) -> Dict[str, Floor]:
    """{floor: what its sheets say}. A row with no floor or no readable place is left out and its floor noted in `bad` ("structure",
    "sleeves", "plumbing"; None when it says no floor): one bad row never takes the others with it."""
    out: Dict[str, Floor] = {}
    bad = bad if bad is not None else {}

    def at(key: str, a: dict) -> Optional[Floor]:
        pid = str((a or {}).get("page_id") or "")
        ppi = (ctx.scales or {}).get(pid)
        if not key or not pid or not ppi:
            return None
        f = out.setdefault(key, Floor(key))
        if not f.a:
            f.a, f.ppi = dict(a), float(ppi)
        return f if str(f.a.get("page_id")) == pid else None

    fits: Dict[str, list] = defaultdict(list)
    for r in ctx.gated.get("structure") or []:
        at_ = r.get("attrs") or {}
        if r.get("track") != track or not r.get("polygon_a") or at_.get("material") != "concrete" or at_.get("source") == "sleeve_sheet_redraw":
            continue
        try:
            _finite(*np.ravel(_arr(r["polygon_a"])))
        except (TypeError, ValueError):
            bad.setdefault("structure", []).append(_level_key(r.get("level")) or None)
            if r.get("element") == "slab_opening":
                bad.setdefault("openings", []).append(_level_key(r.get("level")) or None)
            continue
        for key in [_level_key(r.get("level"))] if r.get("level") else K.floor_keys((r.get("a_sheet") or {}).get("sheet_title")):
            f = at(key, r.get("a_sheet") or {})
            if f is None:
                continue
            f.s_sheet = f.s_sheet or dict(r.get("s_sheet") or {})
            if f.s_err is None:
                f.s_err = _reg_err(r.get("registration"), f.ppi)
            poly = _arr(r["polygon_a"]) / f.ppi
            if r.get("polygon_s") and len(r["polygon_s"]) == len(r["polygon_a"]):
                try:
                    _finite(*np.ravel(_arr(r["polygon_s"])))
                    fits[key] += list(zip(_arr(r["polygon_a"]), _arr(r["polygon_s"])))
                except (TypeError, ValueError):
                    pass                                   # the member still stands on the plan; only the sheet's own fit does without it
            if r.get("element") == "slab_opening":
                f.openings.append({"poly": poly, "row": r})
            elif r.get("element") in ("column", "shear_wall") and at_.get("drawn_as", "at_level") == "at_level":
                f.solids.append(_member(r["element"], poly))
    for key, prs in fits.items():
        A, S = np.array([p[0] for p in prs]), np.array([p[1] for p in prs])
        da, ds = A - A.mean(0), S - S.mean(0)
        k = float((da * ds).sum() / max(float((da * da).sum()), 1e-9))
        t = S.mean(0) - k * A.mean(0)
        if float(np.abs(k * A + t - S).max()) <= 2.0:
            out[key].s_fit = (k, float(t[0]), float(t[1]))
    for r in ctx.redraw or []:
        if r.get("track") == track and r.get("polygon_a") and r.get("element") in ("column", "shear_wall"):
            f = at(_level_key(r.get("level")), r.get("a_sheet") or {})
            try:
                if f is not None:
                    _finite(*np.ravel(_arr(r["polygon_a"])))
                    f.redraw.append(_member(r["element"], _arr(r["polygon_a"]) / f.ppi))
            except (TypeError, ValueError):
                pass                                       # one member less to line the sheets up with
    for r in ctx.gated.get("sleeves") or []:
        if r.get("track") != track or r.get("one_version"):          # on only one of the floor's two sleeve drawings: said by plan_clash_versions
            continue
        try:
            fl = r.get("floor")
            if fl is None or not str(fl).strip() or not r.get("footprint_arch"):
                raise ValueError("no floor or no place")
            f = at(str(fl), r.get("a_sheet") or {})
            if f is None:
                continue
            fp, size = r["footprint_arch"], r.get("printed_size_in")
            if fp.get("polygon"):
                poly = _arr(fp["polygon"]) / f.ppi
                x0, y0, x1, y1 = _box(poly)
                sides = tuple(float(v) for v in size) if isinstance(size, (list, tuple)) and len(size) == 2 else (x1 - x0, y1 - y0)
            else:
                c, d = (float(fp["x"]) / f.ppi, float(fp["y"]) / f.ppi), float(size) if isinstance(size, (int, float)) else 2 * float(fp.get("r") or 0) / f.ppi
                sides = (d, d)
                poly = _arr([(c[0] + d / 2 * math.cos(t), c[1] + d / 2 * math.sin(t)) for t in np.arange(0, 2 * math.pi, math.pi / 12)])
            _finite(*np.ravel(poly), *sides)
        except (TypeError, ValueError, KeyError):
            bad.setdefault("sleeves", []).append(str(r["floor"]) if r.get("floor") else None)
            continue
        f.sl_sheet = f.sl_sheet or dict(r.get("sheet") or {})
        if f.sl_err is None:
            f.sl_err = _reg_err(r.get("registration"), f.ppi)
        f.holes.append({"system": r.get("system"), "c": _mid(poly), "poly": poly, "sides": (min(sides), max(sides)), "round": not fp.get("polygon")})
    for r in ctx.gated.get("plumbing") or []:
        if r.get("track") != track or r.get("record_type") != "pipe_segments" or r.get("level") == "BELOW_SLAB":
            continue
        for key in K.floor_keys((r.get("a_sheet") or {}).get("sheet_title")):
            f = at(key, r.get("a_sheet") or {})
            if f is None or (r.get("segments") is None and r.get("curves") is None):
                continue
            f.p_sheets.append(M._no(r.get("plumbing_sheet")))
            from lib import plan_clash as C
            try:
                for _kind, _i, pts, system in C._pieces(r):
                    f.runs.append((str(system or ""), [(float(p[0]) / f.ppi, float(p[1]) / f.ppi) for p in pts]))
            except (TypeError, ValueError, IndexError):
                bad.setdefault("plumbing", []).append(key)
    return out


# ── one sheet on another, by the members both draw ──────────────────────────────────────────────────────

def shift_between(a: Sequence[tuple], b: Sequence[tuple], share: float = ANCHOR_SHARE, rival: float = 0.75) -> Optional[Dict[str, Any]]:
    """How far the plan of `b` is shifted from the plan of `a` (in), from the columns and walls both draw at the same size:
    {"dx", "dy", "err", "n"}. None unless most of the shorter list agrees on ONE shift (a regular column grid agrees with itself one
    bay over: a second shift nearly as good is no proof)."""
    pairs = [(q[1][0] - p[1][0], q[1][1] - p[1][1]) for p in a for q in b
             if p[0] == q[0] and abs(p[2][0] - q[2][0]) <= 3.0 and abs(p[2][1] - q[2][1]) <= 3.0]
    if len(pairs) < ANCHOR_MIN:
        return None
    P = np.array(pairs)
    cells: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for i, (x, y) in enumerate(np.floor(P / ANCHOR_IN).astype(int)):
        cells[(x, y)].append(i)

    def near(i):
        return np.hypot(*(P - P[i]).T) <= ANCHOR_IN
    best, n = None, 0
    ranked = sorted(cells, key=lambda c: -sum(len(cells.get((c[0] + i, c[1] + j), ())) for i in (-1, 0, 1) for j in (-1, 0, 1)))
    for c in ranked[:12]:
        for i in cells[c][:4]:
            m = near(i)
            if int(m.sum()) > n:
                best, n = m, int(m.sum())
    small = min(len(a), len(b))
    if best is None or n < ANCHOR_MIN or n < share * small:
        return None
    mean = P[best].mean(0)
    away = np.hypot(*(P - mean).T) > 3 * ANCHOR_IN
    second = max((int((away & near(i)).sum()) for c in ranked[:60] for i in cells[c][:1] if away[i]), default=0)
    if second > rival * n:
        return None
    return {"dx": float(mean[0]), "dy": float(mean[1]), "err": float(np.hypot(*(P[best] - mean).T).max()), "n": n}


def _zero(a: Sequence[tuple], b: Sequence[tuple]) -> Optional[Dict[str, Any]]:
    """Two sheets already placed on ONE plan: how well the members they both draw agree there. The error is what nine in ten of the
    shared members stay within. None unless most of the shorter list stands within 3 in."""
    d = []
    for p in a:
        v = [math.hypot(p[1][0] - q[1][0], p[1][1] - q[1][1]) for q in b if p[0] == q[0]]
        if v and min(v) <= 12.0:
            d.append(min(v))
    good = [v for v in d if v <= 3.0]
    if len(good) < ANCHOR_MIN or len(good) < ANCHOR_SHARE * min(len(a), len(b)):
        return None
    return {"err": float(np.quantile(good, 0.9)), "n": len(good), "of": min(len(a), len(b))}


class Building:
    def __init__(self, ctx: M.Ctx, track: Any):
        self.ctx, self.track = ctx, track
        self.bad: Dict[str, List[Optional[str]]] = {}  # the floors of the rows left out because they say no floor or no place
        self.floors = read_floors(ctx, track, self.bad)
        mine = [p for p in ctx.pages if (ctx.page_tracks or {}).get(str(p.get("page_id")), p.get("track", track)) == track]
        named = {k for p in mine if K.is_discipline(p, "A") and K.floor_plan_info(p) for k in K.floor_keys(p.get("sheet_title"))}
        # a mezzanine stands where the set's own plans put it (its sheet between those of two consecutive floors), or its place is not known
        top = max((int(k) for p in mine for k in K.floor_keys(p.get("sheet_title")) if str(k).isdigit()), default=None)
        placed = {v for d in "ASP" for v in [_mezzanine([(f.get("sheet_title"), K.floor_keys(f.get("sheet_title"))) for f in mine if K.is_discipline(f, d) and K.floor_plan_info(f)], top)] if v is not None}
        self.mezz = placed.pop() if len(placed) == 1 else None     # two trades that disagree show nothing
        rank = lambda k: self.mezz if k in _MEZZ and self.mezz is not None else floor_rank(k)
        self.rank = rank
        self.order = sorted(named | set(self.floors), key=rank)
        # plans of a level whose title does not say which floor it is: what lies next to it is not known
        self.unplaced = [p for p in mine if any(K.is_discipline(p, d) for d in "AS") and _level_without_a_number(p.get("sheet_title"))]
        # does any sheet of the set, of any trade, name a floor under the lowest one known here?
        self.lower_named = bool(self.order) and any(floor_rank(k) < floor_rank(self.order[0]) for p in mine for k in K.floor_keys(p.get("sheet_title")))
        # every floor the set has a plan for, read or not, used or refused
        self.s_named = {k for p in mine if K.is_discipline(p, "S") and K.floor_plan_info(p) for k in K.floor_keys(p.get("sheet_title"))} \
            | {f.key for f in self.floors.values() if f.s_sheet}
        self.sl_named = {k for p in mine if SLEEVE_TITLE.search(str(p.get("sheet_title") or "")) for k in K.floor_keys(p.get("sheet_title"))} \
            | {str(r.get("floor")) for r in ctx.sleeve_sheets or [] if r.get("track") == track and r.get("floor")} | {f.key for f in self.floors.values() if f.holes}
        self.pages = {str(p.get("page_id")): p for p in ctx.pages}
        self._shift: Dict[Tuple[str, str, bool], Optional[dict]] = {}
        self._read: Dict[str, Any] = {}

    def lost(self, what: str, f: str) -> int:
        """How many rows of this kind may belong to this floor and could not be placed: nothing is said for certain to be missing there."""
        return sum(k is None or k == f for k in self.bad.get(what, ()))

    # the page behind a sheet, read once: words, strokes, arcs, dark ink
    def page(self, ref: dict, what: str) -> Optional[dict]:
        pid = str((ref or {}).get("page_id") or "")
        if (pid, what) in self._read:
            return self._read[(pid, what)]
        got = None
        row = self.pages.get(pid)
        if row is not None and self.ctx.open_page is not None:
            pg = None
            try:
                pg = self.ctx.open_page(row)
                got = _read_plan(pg) if what == "arch" else _read_struct(pg)
            except Exception as e:
                logger.warning("holes: %s could not be read: %r", M._no((ref or {}).get("sheet_number")), e)
            finally:
                try:
                    if pg is not None:
                        pg.close()
                except Exception:
                    pass
        self._read[(pid, what)] = got
        return got

    def adjacent(self, f: str, step: int) -> Optional[str]:
        """The next floor up (+1) or down (-1) in the building; None at an end, or when a numbered floor between is not in the set."""
        i = self.order.index(f) + step
        if not 0 <= i < len(self.order):
            return None
        g = self.order[i]
        if f.isdigit() and g.isdigit() and abs(int(f) - int(g)) != 1:
            return None
        if not (FO.placed(f) and FO.placed(g)):
            return None                                    # LEVEL n on a set that also counts in floors: how the two stand is not known
        if self.mezz is None and any(k in _MEZZ for k in self.order):
            return None                                    # it may stand between any two of the floors, the last one and the roof included
        if self.unplaced and not (f.isdigit() and g.isdigit()):
            return None                                    # a level nobody placed may stand between
        return g

    def gap_why(self, f: str, g: str) -> str:
        """Why these two floors, next to each other in the list, are not taken to be next to each other in the building."""
        if not (FO.placed(f) and FO.placed(g)):
            return "the set names some floors as levels and others as floors, and nothing shows how the two stand to each other"
        if self.mezz is None and any(k in _MEZZ for k in self.order) and not (self.unplaced and not (f.isdigit() and g.isdigit())):
            return "the set has a mezzanine, and nothing shows between which two floors it stands"
        if self.unplaced and not (f.isdigit() and g.isdigit()):
            return f"the app could not tell which floor {_sheets_words(self.unplaced)} is"
        return "a floor between them has no sleeve plan the app could use"

    def shift(self, a: str, b: str, sleeves: bool = False) -> Optional[dict]:
        """Plan of floor `a` to plan of floor `b`, in inches. For two sleeve plans the members they themselves redraw are used first; without
        those each sleeve plan stands where it was put on its own plan, and "proven" says whether that place is proven on both."""
        fa, fb = self.floors.get(a), self.floors.get(b)
        if fa is None or fb is None:
            return None
        k = (a, b, sleeves)
        if k not in self._shift:
            got = None
            if sleeves:
                got = shift_between(fa.redraw, fb.redraw)
                got = got and dict(got, proven=True)
            if got is None:
                got = {"dx": 0.0, "dy": 0.0, "err": 0.0, "n": 0} if str(fa.a.get("page_id")) == str(fb.a.get("page_id")) \
                    else shift_between(fa.solids, fb.solids)
                if got is not None and sleeves:           # each sleeve plan was then put on its own plan: both errors count
                    got = dict(got, err=got["err"] + (fa.sl_err or 0.0) + (fb.sl_err or 0.0), proven=all(self.struct_against_sleeves(f)[1] for f in (fa, fb)))
            self._shift[k] = got
        return self._shift[k]

    def moved(self, poly, a: str, b: str) -> Optional[np.ndarray]:
        s = self.shift(a, b)
        return None if s is None else _arr(poly) + (s["dx"], s["dy"])

    def struct_against_sleeves(self, f: Floor) -> Tuple[Optional[float], bool]:
        """(error in inches between a floor's structural and sleeve plans, whether it is proven)."""
        z = _zero(f.solids, f.redraw)
        if z is not None:
            return z["err"], True
        if f.s_err is None or f.sl_err is None:
            return None, False
        return f.s_err + f.sl_err, M.lined_up(self.ctx, self.track, f.key)


# ── what a sheet draws ──────────────────────────────────────────────────────────────────────────────────

def _read_plan(pg) -> dict:
    segs = []
    for d in pg.drawings:
        for it in d["items"]:
            if it[0] == "l":
                segs.append((it[1][0], it[1][1], it[2][0], it[2][1]))
    boxes = [(str(w[0]), float(w[1]), float(w[2]), float(w[3]), float(w[4])) for w in pg.directed_word_boxes]
    return {"segs": np.array(segs, dtype=float).reshape(-1, 4), "words": [(t, (a + c) / 2, (b_ + d) / 2) for t, a, b_, c, d in boxes], "boxes": boxes}


def _read_struct(pg) -> dict:
    from lib import plan_structural_concrete as SC
    ink = SC._ink(pg)
    arcs = []
    for d in pg.drawings:
        if d.get("filled"):
            continue
        for it in d["items"]:
            if it[0] == "c":
                a, b = it[1], it[-1]
                L = math.dist(a, b)
                if 4.0 <= L <= 90.0:
                    arcs.append((a[0], a[1], b[0], b[1], (it[2][0] + it[3][0]) / 2, (it[2][1] + it[3][1]) / 2, float(d.get("width") or 0), SC._lum(d.get("colour"))))
    boxes = [_box(p) for p, _w, _r in ink["outlines"]]
    # any closed shape in dark ink that the reader left unread (a pen it does not take as an outline)
    for u in ink["unread"]:
        bx = u[1] if isinstance(u, tuple) and len(u) > 1 else None
        if bx is not None:
            boxes.append(tuple(float(v) for v in bx))
    return {"segs": ink["segs"], "boxes": np.array(boxes, dtype=float).reshape(-1, 4), "arcs": np.array(arcs, dtype=float).reshape(-1, 8)}


def drawn_at(st: dict, box: Sequence[float], ppi: float, read: Sequence[Sequence[float]] = ()) -> bool:
    """Whether the structural sheet's own ink draws a box or a cross at this place (sheet points) that the app did not read: something an
    opening could be. `read` are the boxes of the openings it did read: their own ink is not counted."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    B, S = st["boxes"], st["segs"]
    for r in read:
        g = 3.0 * ppi
        if len(B):
            B = B[~((B[:, 0] >= r[0] - g) & (B[:, 1] >= r[1] - g) & (B[:, 2] <= r[2] + g) & (B[:, 3] <= r[3] + g))]
        if len(S):
            S = S[~((S[:, [0, 2]].min(1) >= r[0] - g) & (S[:, [1, 3]].min(1) >= r[1] - g) & (S[:, [0, 2]].max(1) <= r[2] + g) & (S[:, [1, 3]].max(1) <= r[3] + g))]
    if len(B):
        ix = np.minimum(B[:, 2], x1) - np.maximum(B[:, 0], x0)
        iy = np.minimum(B[:, 3], y1) - np.maximum(B[:, 1], y0)
        inter = np.clip(ix, 0, None) * np.clip(iy, 0, None)
        union = w * h + (B[:, 2] - B[:, 0]) * (B[:, 3] - B[:, 1]) - inter
        if (inter / np.maximum(union, 1e-9) >= 0.3).any():
            return True
    if not len(S):
        return False
    pad = 6.0 * ppi
    dx, dy = np.abs(S[:, 2] - S[:, 0]), np.abs(S[:, 3] - S[:, 1])
    inside = (S[:, [0, 2]].min(1) >= x0 - pad) & (S[:, [0, 2]].max(1) <= x1 + pad) & (S[:, [1, 3]].min(1) >= y0 - pad) & (S[:, [1, 3]].max(1) <= y1 + pad)
    slope = inside & (dx >= 0.5 * w) & (dy >= 0.5 * h)
    up = (S[:, 2] - S[:, 0]) * (S[:, 3] - S[:, 1]) > 0
    if (slope & up).any() and (slope & ~up).any():
        return True
    sides, tol = 0, 4.0 * ppi
    for horizontal, at in ((True, y0), (True, y1), (False, x0), (False, x1)):
        lo, hi, L = (x0, x1, w) if horizontal else (y0, y1, h)
        c, u = (1, 0) if horizontal else (0, 1)
        m = (np.abs(S[:, c] - at) <= tol) & (np.abs(S[:, c + 2] - at) <= tol)
        a, b = np.minimum(S[:, u], S[:, u + 2]), np.maximum(S[:, u], S[:, u + 2])
        # a bar or a wall that runs on past the hole is not the hole's side
        m &= (np.minimum(b, hi) - np.maximum(a, lo) >= 0.7 * L) & (b - a <= 1.6 * L)
        sides += bool(m.any())
    return sides >= 3


def cloud_round(st: dict, box: Sequence[float], ppi: float) -> bool:
    """Whether a revision cloud (a closed ring of at least eight arcs of one pen that bulge outward) is drawn round this place."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    A = st["arcs"]
    if len(A) < 8:
        return False
    reach = 96.0 * ppi
    mx, my = (A[:, 0] + A[:, 2]) / 2, (A[:, 1] + A[:, 3]) / 2
    near = (mx >= x0 - reach) & (mx <= x1 + reach) & (my >= y0 - reach) & (my <= y1 + reach) & ~((mx > x0) & (mx < x1) & (my > y0) & (my < y1))
    out = np.hypot(A[:, 4] - cx, A[:, 5] - cy) > np.hypot(mx - cx, my - cy)
    A = A[near & out]
    pens: Dict[Tuple[float, float], List[int]] = defaultdict(list)
    for i, a in enumerate(A):
        pens[(round(a[6], 2), round(a[7]))].append(i)
    for idx in pens.values():
        if len(idx) < 8:
            continue
        P = A[idx]
        parent = list(range(len(P)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        ends = np.concatenate([P[:, 0:2], P[:, 2:4]])
        for i in range(len(P)):
            for e in (P[i, 0:2], P[i, 2:4]):
                for j in np.nonzero(np.hypot(*(ends - e).T) <= 1.5)[0]:
                    parent[find(i)] = find(int(j) % len(P))
        groups: Dict[int, List[int]] = defaultdict(list)
        for i in range(len(P)):
            groups[find(i)].append(i)
        for g in groups.values():
            if len(g) < 8:
                continue
            seen = np.zeros(72, dtype=bool)
            for i in g:
                a = math.atan2(P[i, 1] - cy, P[i, 0] - cx)
                d = (math.atan2(P[i, 3] - cy, P[i, 2] - cx) - a + math.pi) % (2 * math.pi) - math.pi
                for t in np.linspace(0, 1, 24):
                    seen[int(((a + t * d) % (2 * math.pi)) / (2 * math.pi) * 72) % 72] = True
            if seen.mean() >= 0.9:
                return True
    return False


# ── what the architect draws at an opening ──────────────────────────────────────────────────────────────

def _near_words(words, box, pad: float) -> List[Tuple[str, float]]:
    x0, y0, x1, y1 = box
    out = []
    for t, x, y in words:
        d = math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1))
        if d <= pad:
            out.append((t.upper(), d))
    return out


def _names(words: Sequence[str]) -> Dict[str, bool]:
    text = " ".join(words)
    return {"stair": bool(_STAIR.search(text)), "elevator": bool(_LIFT.search(text)), "shaft": bool(_SHAFT.search(text) or _CHUTE.search(text))}


def what_is_drawn(plan: dict, poly_pt, ppi: float) -> Dict[str, Any]:
    """What the architect's plan draws at an opening's place: a stair, an elevator, a shaft (by its word), a cross corner to corner, a
    box of the opening's own size, or walls on all four sides. Any one explains the opening. A word counts when it is printed in the
    opening or in the same walled space; the walls of a room people use are that room's and explain nothing. "beside" is a word that
    stands near but outside: it proves nothing, and the reader is told of it.
    Each is PROVEN by the lines themselves: a cross by strokes that run the way of the two diagonals, cover most of each and meet near the
    middle; walls and a box by faces that join at the corners into one closed space with nothing drawn through the opening. Lines on all four
    sides without that proof explain nothing: "undecided" says why, and the opening is listed."""
    from lib import plan_stairs as PS
    x0, y0, x1, y1 = box = _box(poly_pt)
    w, h = x1 - x0, y1 - y0
    near = _near_words(plan["words"], box, WORDS_IN * ppi)
    text = " ".join(t for t, _d in near)
    S = plan["segs"]
    pad = (SPACE_IN + 24.0) * ppi
    if len(S):
        S = S[(S[:, [0, 2]].max(1) >= x0 - pad) & (S[:, [0, 2]].min(1) <= x1 + pad) & (S[:, [1, 3]].max(1) >= y0 - pad) & (S[:, [1, 3]].min(1) <= y1 + pad)]
    # a flight is looked for at the opening itself, not in the whole space round it
    g = 24.0 * ppi
    at_ = S[(S[:, [0, 2]].max(1) >= x0 - g) & (S[:, [0, 2]].min(1) <= x1 + g) & (S[:, [1, 3]].max(1) >= y0 - g) & (S[:, [1, 3]].min(1) <= y1 + g)] if len(S) else S
    flights = [f for f in PS.find_flights([tuple(s) for s in at_], ppi)
               if min(f["rect"][2], x1) - max(f["rect"][0], x0) > 0.25 * min(w, f["rect"][2] - f["rect"][0])
               and min(f["rect"][3], y1) - max(f["rect"][1], y0) > 0.25 * min(h, f["rect"][3] - f["rect"][1])]
    here = _names([t for t, d in near if d <= 0.0])
    found: Dict[str, Any] = dict(here, stair=here["stair"] or bool(flights and re.search(r"\b(UP|DN|DOWN)\b", text)), down=bool(re.search(r"\b(DN|DOWN)\b", text)),
                                 cross=False, box=False, walls=False, beside=None, undecided=None)

    def beside():
        return next((t.strip(".,:") for t, d in sorted(near, key=lambda w: w[1]) if d > 0.0 and any(_names([t]).values())), None)
    if not len(S):
        return dict(found, beside=beside())
    # a cross: strokes of both slopes that lie on the two diagonals of a box about this size, together over most of each
    tol = max(6.0 * ppi, 0.06 * max(w, h))

    lean = math.radians(min(CROSS_DEG, math.degrees(math.atan2(min(w, h), max(w, h))) / 2.0))
    runs_ = S[:, 2:] - S[:, :2]
    long_ = np.hypot(runs_[:, 0], runs_[:, 1])

    def along(p, q):
        d = np.array(q) - np.array(p)
        L = float(np.hypot(*d))
        n = np.array([-d[1], d[0]]) / L
        a, b = S[:, :2] - p, S[:, 2:] - p
        m = (np.abs(a @ n) <= tol) & (np.abs(b @ n) <= tol) & (np.abs(runs_ @ n) <= math.sin(lean) * long_)
        cov = np.zeros(100, dtype=bool)
        for s, e in zip((a[m] @ d) / L / L, (b[m] @ d) / L / L):
            lo, hi = sorted((s, e))
            if hi > 0 and lo < 1 and hi - lo <= 1.3:
                cov[int(max(lo, 0) * 100):max(int(min(hi, 1) * 100), int(max(lo, 0) * 100) + 1)] = True
        return float(cov.mean()) if cov[30:70].mean() >= 0.5 else 0.0      # the two strokes meet near the middle
    found["cross"] = min(along((x0, y0), (x1, y1)), along((x0, y1), (x1, y0))) >= 0.5
    if found["cross"] and _slanted_rows(S, box):                   # paving laid on the slant: any square on it has such a cross
        found["cross"], found["pattern"] = False, True

    def sides(outside: float, inner: float, longest: float) -> List[Optional[float]]:
        """For each side (top, bottom, left, right) how far outside it (points) the nearest line along it runs; None where none does."""
        out: List[Optional[float]] = []
        for horizontal, at, sign in ((True, y0, -1), (True, y1, 1), (False, x0, -1), (False, x1, 1)):
            lo, hi, L = (x0, x1, w) if horizontal else (y0, y1, h)
            c, u = (1, 0) if horizontal else (0, 1)
            off = (S[:, c] - at) * sign
            m = (np.abs(S[:, c] - S[:, c + 2]) <= 0.5) & (off >= -inner * ppi) & (off <= outside * ppi)
            a, b = np.minimum(S[:, u], S[:, u + 2]), np.maximum(S[:, u], S[:, u + 2])
            m &= ((b - a) <= longest * L) & (b > lo) & (a < hi)
            got = None
            # the wall nearest to the opening whose pieces, within a wall's thickness, run along most of this side
            for o in sorted(set(np.round(off[m], 1))):
                cov = np.zeros(100, dtype=bool)
                one = m & (np.abs(off - o) <= (SIDE_WALL_IN + 3.0) * ppi)
                for s, e in zip(a[one], b[one]):
                    i, j = (s - lo) / L, (e - lo) / L
                    cov[int(max(i, 0) * 100):max(int(min(j, 1) * 100), int(max(i, 0) * 100) + 1)] = True
                if cov.mean() >= 0.7:
                    got = float(o)
                    break
            out.append(got)
        return out

    def room_in(s4: Sequence[float]) -> bool:
        """Whether the space inside these four walls is a room people use, by the name printed in it."""
        t_, b_, l_, r_ = (max(v, 0.0) for v in s4)
        return any(_LIVED.match(t.upper().strip(",:")) for t, x, y in plan["words"] if x0 - l_ <= x <= x1 + r_ and y0 - t_ <= y <= y1 + b_)

    own = sides(3.0, 3.0, 1.15)
    found["box"] = None not in own and not room_in(own)
    wall = sides(SIDE_WALL_IN, 3.0, 1e9)
    found["walls"] = None not in wall and not room_in(wall)
    # tile, paving or stripes have a line near every side of any opening: they are lines of a floor, and prove no wall and no box
    if (found["walls"] or found["box"]) and any(_floor_rows(S, box, got, across, ppi) for got in (wall if None not in wall else own,) for across in (True, False)):
        found.update(walls=False, box=False, pattern=True)
    if found["walls"] or found["box"]:
        why = _not_one_space(S, box, ppi, lean)
        if why:
            found.update(walls=False, box=False, undecided=why)
    # the walls of the space are looked for only when a word near enough could stand in it and tells something not known yet
    told = _names([t for t, _d in _near_words(plan["words"], box, SPACE_IN * ppi)])
    space = sides(SPACE_IN, 3.0, 1e9) if any(v and not found[k] for k, v in told.items()) else [None]
    if None not in space and not room_in(space):
        t_, b_, l_, r_ = (max(v, 0.0) for v in space)
        inside = _names([t for t, x, y in plan["words"] if x0 - l_ <= x <= x1 + r_ and y0 - t_ <= y <= y1 + b_])
        for k, v in inside.items():
            found[k] = found[k] or v
    found["beside"] = beside()
    return found


def _car_in(Q: np.ndarray, w: float, h: float) -> Optional[Tuple[float, float, float, float]]:
    """The largest box of lines, CAR_IN or more both ways, that stands clear of at least three sides of a w x h opening round (0, 0): an elevator's car
    in its shaft. Its sides end at its corners: a line that runs on is a wall or a counter. Inches."""
    def rows(c, half):                                             # {offset: the pieces of the lines that run there}
        u, out = 1 - c, defaultdict(list)
        for q in Q[np.abs(Q[:, c] - Q[:, c + 2]) <= 0.6]:
            v = (q[c] + q[c + 2]) / 2
            if abs(v) <= half - 1.0:
                out[round(v)].append((min(q[u], q[u + 2]), max(q[u], q[u + 2])))
        return {v: p for v, p in out.items() if sum(b - a for a, b in p) >= 0.6 * CAR_IN}

    def side(p, lo, hi):
        on = np.zeros(max(int(hi - lo), 1), dtype=bool)
        for a, b in p:
            if a < lo - 8.0 and b > lo + 8.0 or b > hi + 8.0 and a < hi - 8.0:
                return False
            on[max(int(a - lo), 0):max(int(math.ceil(b - lo)), 0)] = True
        return on.mean() >= 0.8
    V, Z = rows(0, w / 2), rows(1, h / 2)
    if len(V) > 60 or len(Z) > 60:
        return None
    best = None
    for x0 in V:
        for x1 in V:
            if x1 - x0 < CAR_IN:
                continue
            tops = [y for y in Z if side(Z[y], x0, x1)]
            for y0 in tops:
                for y1 in tops:
                    if y1 - y0 >= CAR_IN and (best is None or (x1 - x0) * (y1 - y0) > best[0]) \
                            and (x0 + w / 2 >= 2.0) + (w / 2 - x1 >= 2.0) + (y0 + h / 2 >= 2.0) + (h / 2 - y1 >= 2.0) >= 3 \
                            and side(V[x0], y0, y1) and side(V[x1], y0, y1):
                        best = ((x1 - x0) * (y1 - y0), (float(x0), float(y0), float(x1), float(y1)))
    return best and best[1]


def _not_one_space(S: np.ndarray, box, ppi: float, lean: float) -> Optional[str]:
    """Why the lines on the four sides of an opening are not proven to be the walls of one shaft: a line runs through the opening, or the faces do
    not join into one closed space round it. None: they are."""
    from lib import plan_clash_rooms as R
    x0, y0, x1, y1 = box
    w, h, cx, cy = x1 - x0, y1 - y0, (x0 + x1) / 2, (y0 + y1) / 2
    g = min(RIM_IN * ppi, 0.2 * min(w, h))
    a, b = S[:, :2] - (cx, cy), S[:, 2:] - (cx, cy)
    d = b - a
    L = np.hypot(d[:, 0], d[:, 1])
    ok = L > 1e-6
    a, b, d, L = a[ok], b[ok], d[ok], L[ok]
    # the piece of each line inside the opening, its rim left out
    lo, hi = np.zeros(len(a)), np.ones(len(a))
    for c, half in ((0, w / 2 - g), (1, h / 2 - g)):
        with np.errstate(divide="ignore", invalid="ignore"):
            t0, t1 = (-half - a[:, c]) / d[:, c], (half - a[:, c]) / d[:, c]
        flat = np.abs(d[:, c]) < 1e-9
        out = flat & (np.abs(a[:, c]) > half)
        t0, t1 = np.where(flat, 0.0, t0), np.where(flat, 1.0, t1)
        lo, hi = np.maximum(lo, np.minimum(t0, t1)), np.where(out, -1.0, np.minimum(hi, np.maximum(t0, t1)))
    inside = np.clip(hi - lo, 0.0, None) * L
    ang = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180.0
    diag = math.degrees(math.atan2(h, w))
    off = np.minimum(np.abs((ang - diag + 90.0) % 180.0 - 90.0), np.abs((ang + diag + 90.0) % 180.0 - 90.0))
    m = (inside > 0.0) & (off > math.degrees(lean))
    square = np.minimum(np.abs((ang + 45.0) % 90.0 - 45.0), 90.0) <= 3.0
    # one line alone that runs on past the opening at both its ends, through the walls, is a measure or a centre line; a wall has two faces
    past_ = (SIDE_WALL_IN + 3.0) * ppi
    flat = square & (np.abs(d[:, 0]) >= np.abs(d[:, 1]))
    far = np.where(flat, (np.minimum(a[:, 0], b[:, 0]) <= -w / 2 - past_) & (np.maximum(a[:, 0], b[:, 0]) >= w / 2 + past_),
                   (np.minimum(a[:, 1], b[:, 1]) <= -h / 2 - past_) & (np.maximum(a[:, 1], b[:, 1]) >= h / 2 + past_)) & square & m
    for k in np.flatnonzero(far):
        c = 1 if flat[k] else 0
        same = far & (flat == flat[k])
        gap = np.abs((a[same, c] + b[same, c]) / 2 - (a[k, c] + b[k, c]) / 2) / ppi
        m[k] = bool(((gap >= R.WALL_THIN_IN) & (gap <= R.WALL_THICK_IN)).any())
    if m.any():                                                    # a car in its shaft: its own sides, and what is drawn in it, cross nothing
        car = _car_in(np.hstack([a, b])[square & m] / ppi, w / ppi, h / ppi)
        if car is not None:
            mid = (a + d * ((lo + hi) / 2.0)[:, None]) / ppi
            m &= ~((mid[:, 0] >= car[0] - 6.0) & (mid[:, 0] <= car[2] + 6.0) & (mid[:, 1] >= car[1] - 6.0) & (mid[:, 1] <= car[3] + 6.0))
    if m.any():                                                    # pieces of one line count together
        rows: Dict[Tuple[int, int], float] = defaultdict(float)
        for k in np.flatnonzero(m):
            way = int(round(ang[k] / 3.0)) % 60
            t = math.radians(way * 3.0)
            mid = a[k] + d[k] * (lo[k] + hi[k]) / 2.0
            rows[(way, int(round((-mid[0] * math.sin(t) + mid[1] * math.cos(t)) / ppi)))] += float(inside[k])
        if max(rows.values()) >= THROUGH * min(w, h):
            return "a line runs through the opening"
    # one space: from the middle of the opening nothing leads out between the faces
    bare = np.hstack([a, b])[~(inside > 0.0)]
    half_ = max(w, h) / 2 + (SIDE_WALL_IN + 12.0) * ppi
    got = R.closed_space(bare, 0.0, 0.0, ppi, limit_sf=(2 * half_ / ppi / 12.0) ** 2)
    if got is None:
        return "the lines round it do not join into one closed space"
    r, c = np.nonzero(got[1])
    n = got[1].shape[0] // 2
    past = max(-(c.min() - n) - w / 2 / ppi, (c.max() - n) - w / 2 / ppi, -(r.min() - n) - h / 2 / ppi, (r.max() - n) - h / 2 / ppi)
    return "the space round it is larger than the opening" if past > SIDE_WALL_IN + 3.0 else None


def _slanted_rows(S: np.ndarray, box) -> bool:
    """At least three more slanted lines beside each of the box's two diagonals, running the same way across it."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    L = np.hypot(S[:, 2] - S[:, 0], S[:, 3] - S[:, 1])
    ang = np.degrees(np.arctan2(S[:, 3] - S[:, 1], S[:, 2] - S[:, 0]))
    mx, my = (S[:, 0] + S[:, 2]) / 2, (S[:, 1] + S[:, 3]) / 2
    for a in (math.degrees(math.atan2(h, w)), -math.degrees(math.atan2(h, w))):
        m = (np.abs((ang - a + 90.0) % 180.0 - 90.0) <= 6.0) & (L >= 0.12 * math.hypot(w, h)) & (mx > x0 - w) & (mx < x1 + w) & (my > y0 - h) & (my < y1 + h)
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        off = np.abs(-(mx[m] - (x0 + x1) / 2) * s + (my[m] - (y0 + y1) / 2) * c)
        rows = sorted(set(np.round(off[off > 0.15 * min(w, h)] / (0.04 * min(w, h)))))
        if len(rows) < 3:
            return False
    return True


def _floor_rows(S: np.ndarray, box, got: Sequence[Optional[float]], across: bool, ppi: float) -> bool:
    """The two lines taken for the sides (top and bottom, or left and right) are lines of one row at one spacing, with at least four in the row and
    more than one of them past the opening or through it: a tiled, paved or striped floor."""
    x0, y0, x1, y1 = box
    a, b = (y0 - got[0], y1 + got[1]) if across else (x0 - got[2], x1 + got[3])
    c, u, lo, hi = (1, 0, x0, x1) if across else (0, 1, y0, y1)
    m = (np.abs(S[:, c] - S[:, c + 2]) <= 0.5) & (np.minimum(S[:, u], S[:, u + 2]) < hi) & (np.maximum(S[:, u], S[:, u + 2]) > lo)
    at = S[m, c]
    cover = np.minimum(np.maximum(S[m, u], S[m, u + 2]), hi) - np.maximum(np.minimum(S[m, u], S[m, u + 2]), lo)
    tol = max(0.5 * ppi, 0.6)
    full = lambda v: float(cover[np.abs(at - v) <= tol].sum()) >= 0.6 * (hi - lo)     # tol: as it is set for the spacing tried
    for n in range(1, 49):                                         # tile may be as small as 2 in
        g = (b - a) / n
        if g < 1.8 * ppi:
            break
        tol = min(max(0.5 * ppi, 0.6), 0.3 * g)
        if not all(full(a + k * g) for k in range(1, n)):
            continue
        run = n + 1
        for e, sg in ((a, -1), (b, 1)):
            k = 1
            while k <= 4 and full(e + sg * k * g):
                k += 1
            run += k - 1
        if run >= 4 and run > n + 1:
            return True
    return False


def place_name(plan: Optional[dict], c_pt: Tuple[float, float], ppi: float) -> Optional[str]:
    """The nearest printed room name (never an apartment's), or None."""
    best = None
    boxes = (plan or {}).get("boxes") or []
    for i, (t, x0, y0, x1, y1) in enumerate(boxes):
        if not _ROOM.match(t.upper().strip(".,:")):
            continue
        d = math.hypot((x0 + x1) / 2 - c_pt[0], (y0 + y1) / 2 - c_pt[1]) / ppi
        if d > PLACE_IN or best is not None and d >= best[0]:
            continue
        # the whole printed line, word by word while the gaps are a space wide, must be room words: "MECHANICAL" inside a sentence of a
        # note names no room
        h, lo, hi = y1 - y0, x0, x1
        line = {i}
        grew = True
        while grew:
            grew = False
            for j, (_t2, a0, b0, a1, b1) in enumerate(boxes):
                if j not in line and abs((b0 + b1) - (y0 + y1)) <= 0.8 * h and a0 <= hi + 0.9 * h and a1 >= lo - 0.9 * h:
                    line.add(j)
                    lo, hi, grew = min(lo, a0), max(hi, a1), True
        words = [boxes[j][0].upper().strip(".,:") for j in sorted(line, key=lambda j: boxes[j][1])]
        words = [w for w in words if re.search(r"[A-Z/&]", w) and not re.fullmatch(r"[\d.,]*\s*S\.?F", w)]
        if words and all(_ROOM.match(w) or w in _FILL for w in words):
            words = [w for i_, w in enumerate(words) if i_ == 0 or w != words[i_ - 1]]      # two rooms side by side: the name once
            best = (d, " ".join({"RM": "ROOM", "MECH": "MECHANICAL", "ELEC": "ELECTRICAL", "ELEV": "ELEVATOR"}.get(w, w) for w in words))
    return None if best is None else best[1].lower()


def _place(name: Optional[str]) -> str:
    return f"Near the {name}" if name else "Marked on the picture"


# ── 1. big openings of the sleeve plan that the structural plan does not draw ───────────────────────────

def _sleeve_words(f: Floor) -> str:
    return f"{ordinal(f.key)} sleeve plan" if f.key != "roof" else "roof sleeve plan"


def _slabs(f: str, shows: Optional[str], order: Sequence[str]) -> set:
    """The slabs (by the floor that stands on them) the plan named `f` may show: its own when that is proven, else also the one over it."""
    i = list(order).index(f)
    return {i} if shows == "own" else {i, i + 1}


def _join_places(rows: List[dict], b: Building) -> List[List[dict]]:
    """The same opening on several floors is one place: same kind, centres within SAME_PLACE_IN after the shift between the plans."""
    groups: List[List[dict]] = []
    for r in sorted(rows, key=lambda r: floor_rank(r["floor"])):
        for g in groups:
            q = g[-1]
            if q["floor"] == r["floor"] or q.get("system") != r.get("system"):
                continue
            s = b.shift(q["floor"], r["floor"])
            if s and math.hypot(q["c"][0] + s["dx"] - r["c"][0], q["c"][1] + s["dy"] - r["c"][1]) <= SAME_PLACE_IN:
                g.append(r)
                break
        else:
            groups.append([r])
    return groups


#: (part of it is read on the structural plan somewhere, nothing of it is somewhere) -> the title's words
NOT_THERE = {(False, True): "not on", (False, False): "not on", (True, False): "smaller or in another place on", (True, True): "not on, or only partly on,"}


def _limit(b: Building) -> Tuple[Optional[dict], float]:
    """(the size limit the structural notes print, or None; the size used in every check of openings, in on the longer side)."""
    limit = (((b.ctx.facts or {}).get("openings") or {}).get(b.track) or {}).get("small_opening")
    return limit, float(limit["limit_in"]) if limit else ASSUMED_LARGE_IN


def _limit_words(limit: Optional[dict], lim: float) -> str:
    return (f"{lim:g} in or less on a side, the size {M._no(limit.get('sheet'))} note {limit.get('note')} leaves off the structural plans" if limit else
            f"under {lim:g} in on the longer side (the app found no printed size limit in the structural notes: this size is the app's own choice)")


def big_openings(b: Building) -> Tuple[List[dict], List[dict]]:
    kind, items, lines, t = "big_openings", [], [], b.track
    with_holes = [f for f in b.floors.values() if f.holes]
    if not with_holes:
        return [], []
    limit, lim = _limit(b)
    is_big = (lambda s: s[1] > lim + 0.5) if limit else (lambda s: s[1] >= lim)
    s_floors = [f for f in b.floors.values() if len(f.solids) >= ANCHOR_MIN]
    if not any(f.openings for f in s_floors):
        return [], [M.not_compared(kind, track=t, what="Big floor openings against the structural plans",
                                   why="the app read no floor opening on any structural plan, so it cannot tell a missing one from one it did not read")]
    sl_shows, s_shows = shown_slab(b.sl_named), shown_slab(b.s_named)
    missing: List[dict] = []
    done, used, unproven = [], [], []
    gone = [k for k in sorted(b.sl_named, key=b.rank) if k not in {f.key for f in with_holes}]
    if gone:
        lines.append(M.not_compared(kind, track=t, what=f"Big openings of the sleeve plan of {_and([_floor_txt(k) for k in gone])}", why="the app read no hole on it that it could place"))
    for f in sorted(with_holes, key=lambda f: floor_rank(f.key)):
        mine = _slabs(f.key, sl_shows, b.order)
        cands = [g for g in s_floors if _slabs(g.key, s_shows, b.order) & mine]
        want = {i for i in range(len(b.order)) if _slabs(b.order[i], s_shows, b.order) & mine}
        have = {b.order.index(g.key) for g in cands}
        if not cands or not want <= have:
            lines.append(M.not_compared(kind, track=t, what=f"Big openings of the {_sleeve_words(f)}", why="no structural plan of that slab was read and lined up",
                                        page_id=f.sl_sheet.get("page_id")))
            continue
        todo = [h for h in f.holes if is_big(h["sides"])]
        outside = 0
        # the sleeve plan against the structural plan of its own floor, and that floor against the one whose structural plan is asked
        err0, proven = b.struct_against_sleeves(f)
        errs = {g.key: 0.0 if g is f else (b.shift(f.key, g.key) or {}).get("err") for g in cands}
        for h in todo:
            seen, near, sure, drawn, on = False, None, True, False, []
            for g in cands:
                poly = h["poly"] if g is f else b.moved(h["poly"], f.key, g.key)
                err = None if err0 is None or errs[g.key] is None else err0 + errs[g.key]
                if poly is None or err is None:
                    seen = None
                    break
                s_ = [p[1] for p in g.solids]
                x0, y0, x1, y1 = min(p[0] for p in s_), min(p[1] for p in s_), max(p[0] for p in s_), max(p[1] for p in s_)
                cx, cy = _mid(poly)
                if not (x0 <= cx <= x1 and y0 <= cy <= y1) and min(math.dist((cx, cy), p) for p in s_) > BAY_IN:
                    seen = None
                    break
                pts = _grid(poly)
                cov, deep = np.zeros(len(pts), dtype=bool), np.full(len(pts), np.inf)
                for o in g.openings:
                    in_ = _inside(o["poly"], pts)
                    cov |= in_
                    deep = np.minimum(deep, np.where(in_, 0.0, _edge_dist(o["poly"], pts)))
                worst = float(deep.max()) if len(deep) else np.inf
                if cov.mean() >= 0.98 or worst <= max(err, 1.0) or cov.mean() >= 0.5 and worst <= err + 2.0:
                    seen = True
                    break
                if cov.any():
                    near = (g, worst)
                sure = sure and proven and not b.lost("openings", g.key)
                on.append((g, poly, err))
                if g.s_fit:
                    st = b.page(g.s_sheet, "struct")
                    if st is None:
                        sure = False
                    else:
                        k, tx, ty = g.s_fit
                        q = _arr(poly) * g.ppi * k + (tx, ty)
                        drawn = drawn or drawn_at(st, _box(q), g.ppi * k, [_box(_arr(o["poly"]) * g.ppi * k + (tx, ty)) for o in g.openings])
                else:
                    sure = False
            if seen is None:
                outside += 1
            elif not seen:
                missing.append({"floor": f.key, "system": h["system"], "c": h["c"], "poly": h["poly"], "sides": h["sides"], "partly": near[1] if near else None,
                                "sure": sure and not drawn and (limit is not None or h["sides"][0] >= lim), "drawn": drawn, "on": on, "round": h["round"]})
        (done if proven else unproven).append(f.key)
        used += [f.sl_sheet.get("page_id")] + [g.s_sheet.get("page_id") for g in cands]
        if outside:
            lines.append(M.not_compared(kind, track=t, what=f"{outside} big opening{'s' if outside != 1 else ''} of the {_sleeve_words(f)}",
                                        why="they are outside the part of the structural plan the app read, or the two plans could not be lined up",
                                        page_id=f.sl_sheet.get("page_id")))
    if not done and not unproven:
        return [], lines
    from lib.plan_clash import floors_words
    if unproven:
        lines.append(M.not_compared(kind, track=t, what=f"Big openings of the sleeve plans of {floors_words(unproven)}", why="it is not proven that the sleeve plan and the "
                                    "structural plan line up there: what looks missing is listed as \"check on site\", and an opening that is not listed is not confirmed"))
    basis = (f"openings over {lim:g} in on a side (the size {M._no(limit.get('sheet'))} note {limit.get('note')} leaves off the structural plans)" if limit
             else f"openings of {lim:g} in or more on the longer side (the app found no printed size limit in the structural notes: this size is the app's own choice)")
    if done:
        lines.append(M.compared(kind, track=t, text=f"{basis}, sleeve plans against the structural plans, {floors_words(done)}", page_ids=[p for p in used if p]))
    if None in (sl_shows, s_shows):
        lines.append(M.not_compared(kind, track=t, what="Which slab each plan shows", why="the set has no roof plan of one of the two kinds, so it does not show whether a plan draws the slab "
                                    "under or over the floor it names: an opening is listed only when it is on neither"))
    places = _join_places(missing, b)
    own, rest = [], []
    for g in places:
        big = max(g, key=lambda r: (r["sure"], r["sides"][0] * r["sides"][1]))
        f = b.floors[big["floor"]]
        plan = b.page(f.a, "arch")
        c_pt = (big["c"][0] * f.ppi, big["c"][1] * f.ppi)
        words = " ".join(w for w, _d in _near_words(plan["words"], (*c_pt, *c_pt), 72.0 * f.ppi)) if plan else ""
        g_ = {"rows": g, "top": big, "name": place_name(plan, c_pt, f.ppi), "chute": bool(_CHUTE.search(words)), "sure": any(r["sure"] for r in g)}
        (own if big["sides"][0] >= OWN_ITEM_IN else rest).append(g_)
    own.sort(key=lambda g: (not g["chute"], -g["top"]["sides"][0] * g["top"]["sides"][1]))
    why2 = (f"The structural notes leave off only openings of {lim:g} in or less on a side ({M._no(limit.get('sheet'))} note {limit.get('note')})." if limit
            else f"No size limit was found in the structural notes; the app lists only openings of {lim:g} in or more on the longer side.")

    def size(r):
        return f"{r['sides'][0]:g} in round" if r["round"] else f"{r['sides'][0]:g} x {r['sides'][1]:g} in"

    def parts(gs):
        """(floors where the app read a structural opening over part of one of these, floors where it read none over it)."""
        rs = [r for x in gs for r in x["rows"]]
        return tuple(sorted({r["floor"] for r in rs if (r["partly"] is not None) is p}, key=floor_rank) for p in (True, False))

    def shots(gs):
        # the picture is cut from the structural plan the hole is missing on, the hole drawn where the sleeve plan puts it
        top = gs[0]["top"]
        g, poly, _e = top["on"][0] if top["on"] else (b.floors[top["floor"]], top["poly"], 0)
        polys = [r["on"][0][1] if r["on"] else r["poly"] for x in gs for r in x["rows"] if r["floor"] == top["floor"]]
        if g.s_fit:
            k, tx, ty = g.s_fit
            polys = [_arr(p) * g.ppi * k + (tx, ty) for p in polys]
            page, sheet = g.s_sheet.get("page_id"), g.s_sheet.get("sheet_number")
        else:
            polys, page, sheet = [_arr(g.pt(p)) for p in polys], g.a.get("page_id"), g.a.get("sheet_number")
        bx = _box(np.vstack(polys))
        c = ((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2)
        half = (max(190.0, (bx[2] - bx[0]) / 2 + 60), max(140.0, (bx[3] - bx[1]) / 2 + 60))
        return M.picture(page, sheet, *c, half=half, hits=polys)

    def sheets(gs):
        r = [x for g in gs for x in g["rows"]]
        return list(dict.fromkeys(str(q[0].s_sheet.get("sheet_number")) for x in r for q in x["on"]))
    for g in own:
        top, fl = g["top"], [r["floor"] for r in g["rows"]]
        less = [r["floor"] for r in g["rows"] if not r["sure"]] if g["sure"] else []
        no = M._no((top["on"][0][0] if top["on"] else b.floors[top["floor"]]).s_sheet.get("sheet_number"))
        part, none = parts([g])
        other = "a smaller opening, or one in another place, that covers only part of it"
        draws = (f"draws {other}." if not none else "draws no opening there." if not part else
                 f"draws no opening there on {floors_words(none)} and {other} on {floors_words(part)}.")
        say = f"The sleeve plan leaves a {size(top)} {'hole' if top['round'] else 'opening'} in the slab here. The structural plan {draws}"
        end = FLAG_WORDS if g["sure"] else (SITE_WORDS + (f"{no} draws something there that the app could not read." if any(r["drawn"] for r in g["rows"])
                                                         else "the app could not place every opening of the structural plan." if any(b.lost("openings", q[0].key) for r in g["rows"] for q in r["on"])
                                                         else "a smaller side is often left off a structural plan." if limit is None and top["sides"][0] < lim
                                                         else "the line-up of the two plans is not proven."))
        items.append(M.item(kind=kind, key=(b.floors[top["floor"]].a.get("page_id"), top["system"], round(top["c"][0] / 12), round(top["c"][1] / 12)), track=t, floors=fl,
                            sheets=sheets([g]) + [b.floors[top["floor"]].a.get("sheet_number")],
                            title=f"{size(top)} floor opening is {NOT_THERE[bool(part), bool(none)]} the structural plan", place=_place(g["name"]),
                            story=[say, f"{why2} {end}"], status=M.FLAG if g["sure"] else M.SITE, rank=M.STRUCTURE, crop=shots([g]),
                            detail=[("Drawn on", f"the sleeve plans of {floors_words(fl)}, as {KIND_WORDS.get(top['system'], top['system'] or 'an opening')}")]
                            + ([("Less certain", f"{floors_words(less)}: check on site, the line-up there is not proven, or the structural plan draws something the app could not read or place")] if less else [])
                            + [("In the picture", "The opening of the sleeve plan is drawn in magenta on the structural plan.")]))
    for sure in (True, False):
        gs = sorted([g for g in rest if g["sure"] is sure], key=lambda g: -g["top"]["sides"][0] * g["top"]["sides"][1])
        if not gs:
            continue
        # the picture and the first list are those of the floor with the most of them
        n_on = defaultdict(int)
        for g in gs:
            for f_ in {r["floor"] for r in g["rows"]}:
                n_on[f_] += 1
        show = max(sorted(n_on, key=floor_rank), key=lambda f_: n_on[f_])
        first = [dict(g, top=next(r for r in g["rows"] if r["floor"] == show)) for g in gs if any(r["floor"] == show for r in g["rows"])]
        fl = sorted(n_on, key=floor_rank)
        n = len(gs)
        half_ = [g for g in gs if parts([g])[0]]
        rows = [f"{size(g['top'])} {KIND_WORDS.get(g['top']['system'], '')}".strip() + (f" near the {g['name']}" if g["name"] else "") + f" ({floors_words([r['floor'] for r in g['rows']])}"
                + (f"; the structural plan opens only part of it on {floors_words(parts([g])[0])}" if parts([g])[0] else "") + ")" for g in gs]
        end = FLAG_WORDS if sure else SITE_WORDS + ("openings with a side this small are often left off a structural plan." if limit is None and all(g["top"]["sides"][0] < lim for g in gs)
                                                    else "the structural plan draws something there that the app could not read or place, or the line-up is not proven.")
        what = "opening" if any(not g["top"]["round"] for g in gs) else "hole"
        k_ = len(half_)
        draw = ("draw none there." if not k_ else "draw smaller ones, or in another place." if k_ == n else
                f"draw none at {n - k_} of them, and smaller ones or in another place at {k_}.")
        items.append(M.item(kind=kind, key=("rest", sure), track=t, floors=fl, sheets=sheets(gs), rank=M.STRUCTURE if own == [] else M.OTHER,
                            title=f"{n}{' more' if own else ''} floor {what}{'s' if n != 1 else ''} over {lim:g} in {'are' if n != 1 else 'is'} {NOT_THERE[k_ > 0, k_ < n]} the structural plans",
                            place=f"{len(first)} place{'s' if len(first) != 1 else ''} marked on the picture of the {b.floors[show].key if show == 'roof' else ordinal(show)}",
                            story=[f"The sleeve plans leave {'these openings' if n != 1 else 'this opening'} in the slabs, and the structural plans {draw}", f"{why2} {end}"],
                            status=M.FLAG if sure else M.SITE, crop=shots(first), detail=[("Openings", "; ".join(rows)),
                            ("In the picture", "The openings of the sleeve plan are drawn in magenta on the structural plan.")]))
    return items, lines


# ── 2. structural openings with nothing drawn at them ───────────────────────────────────────────────────

def openings_without_shaft(b: Building) -> Tuple[List[dict], List[dict]]:
    kind, items, lines, t = "openings_without_shaft", [], [], b.track
    from lib.plan_clash import floors_words
    fs = [f for f in b.floors.values() if f.openings]

    def placed_well(f):
        return bool(f.s_err is not None and f.s_err <= PLACED_IN)
    if not fs:
        return [], []
    none_read = [k for k in sorted(b.s_named, key=b.rank) if k not in {f.key for f in fs}]
    if none_read:
        lines.append(M.not_compared(kind, track=t, what=f"Floor openings of the structural plan of {_and([_floor_txt(k) for k in none_read])}", why="the app read no opening on it that it could place"))
    if b.ctx.open_page is None:
        return [], [M.not_compared(kind, track=t, what="Structural floor openings against the shafts on the floor plans", why="the plans could not be opened")]
    shows = shown_slab(b.s_named)
    lacking, clouds, done, used, not_done, unproven = [], [], [], [], defaultdict(list), []
    limit, lim = _limit(b)
    small: List[dict] = []
    one_plan: List[dict] = []
    looked: Dict[tuple, Dict[str, Any]] = {}
    for f in sorted(fs, key=lambda f: floor_rank(f.key)):
        i = b.order.index(f.key)
        if i == 0 and b.unplaced and f.openings:
            lines.append(M.not_compared(kind, track=t, what=f"Openings in the slab of the {ordinal(f.key)} against the floor below", page_id=b.unplaced[0].get("page_id"), sheet=b.unplaced[0].get("sheet_number"),
                                        why=f"the app could not tell which floor {_sheets_words(b.unplaced)} is, so it does not say what is under this slab"))
        up = b.adjacent(f.key, 1)
        down = b.adjacent(f.key, -1)
        lowest = i == 0 and not b.unplaced
        # (rooms the slab lies between) for each reading of "which slab"
        reads = [[f.key, down]] if shows == "own" else [[f.key, down], [f.key, up]]
        st = b.page(f.s_sheet, "struct")
        for o in f.openings:
            box = _box(o["poly"])
            c = _mid(o["poly"])
            sides = sorted((box[2] - box[0], box[3] - box[1]))
            if st is not None and f.s_fit:
                k, tx, ty = f.s_fit
                if cloud_round(st, _box(_arr(o["poly"]) * f.ppi * k + (tx, ty)), f.ppi * k):
                    clouds.append({"floor": f.key, "system": None, "c": c, "poly": o["poly"], "sides": sides})
            state: Dict[str, Optional[dict]] = {}
            for g in {x for r in reads for x in r if x}:
                fl = b.floors.get(g)
                poly = o["poly"] if g == f.key else (b.moved(o["poly"], f.key, g) if fl else None)
                plan = b.page(fl.a, "arch") if fl and poly is not None else None
                # a typical plan stands for several floors: one place on one page is looked at once
                k_ = None if plan is None else (str(fl.a.get("page_id")), *(round(v * fl.ppi, 1) for v in _box(poly)))
                if k_ is not None and k_ not in looked:
                    looked[k_] = what_is_drawn(plan, fl.pt(poly), fl.ppi)
                state[g] = None if k_ is None else dict(looked[k_], _poly=poly)
            seen_ = [g for g in dict.fromkeys(x for r in reads for x in r if x) if state[g] is not None]
            empty = [g for g in seen_ if not any(v for k_, v in state[g].items() if k_ not in ("_poly", "down", "beside", "pattern", "undecided"))]
            for g in {x for r in reads for x in r if x and state[x] is None}:
                not_done[g].append(f.key)
            here = {"floor": f.key, "system": None, "c": c, "poly": o["poly"], "sides": sides, "gone": empty}
            # NO SHAFT IS DRAWN AT IT only when neither of the floors the slab lies between draws one: a shaft that starts at this slab is drawn on
            # one of the two plans. But a hole in the floor of a storey is seen on that storey: when the floor's OWN plan draws plain floor over the
            # opening, the two plans of one slab differ, whatever the plan of the floor below says or does not say
            plain = shows == "own" and f.key in empty
            if empty and len(empty) < len(seen_) and all(set(r) & set(empty) for r in reads) and not plain:
                one_plan.append(dict(here, drawn=[g for g in seen_ if g not in empty]))
            if empty and (len(empty) == len(seen_) or plain):
                here["ends"] = [g for g in seen_ if g not in empty]
                here["unread"] = [x for r in reads for x in r if x and state[x] is None]
                here["gone"] = sorted(empty if shows else [g for g in empty if g == f.key] or empty, key=floor_rank)
                here["at"] = {g: state[g]["_poly"] for g in here["gone"]}
                here["beside"] = {g: state[g]["beside"] for g in here["gone"] if state[g].get("beside")}
                here["pattern"] = any(state[g].get("pattern") for g in here["gone"])
                here["undecided"] = next((state[g]["undecided"] for g in here["gone"] if state[g].get("undecided")), None)
                # at or under the size the notes leave off, a plan that does not show it is no disagreement; close to that size it is not certain
                (small if (sides[1] <= lim + 0.5 if limit else sides[1] < lim - 0.5) else lacking).append(dict(here, near=limit is not None and sides[1] <= lim + SIZE_ERR_IN))
            elif lowest and shows == "own" and state.get(f.key) and not state[f.key]["elevator"] and state[f.key]["stair"]:
                # the lowest slab of the set: a stair that starts on it needs no opening, unless a floor below exists that nobody drew
                if state[f.key]["down"] or b.lower_named:
                    lines.append(M.not_compared(kind, track=t, what=f"The stair opening in the slab of the {ordinal(f.key)}", page_id=f.a.get("page_id"), sheet=f.a.get("sheet_number"),
                                                why="the stairs go down here, or a sheet names a floor below, and no plan of that floor was read"))
                else:
                    lacking.append(dict(here, gone=[], lowest=True, at={f.key: o["poly"]}))
        (done if placed_well(f) else unproven).append(f.key)
        used += [f.s_sheet.get("page_id"), f.a.get("page_id")]
    n = len(_join_places(small, b))
    tiny = f"{n} opening{'s' if n != 1 else ''} with no shaft drawn at {'them, each' if n != 1 else 'it,'} {_limit_words(limit, lim)}, {'are' if n != 1 else 'is'} not listed" if n else ""
    if tiny and not done:
        lines.append(M.not_compared(kind, track=t, what="Small floor openings", why=tiny))
    if unproven:
        lines.append(M.not_compared(kind, track=t, what=f"Structural floor openings of {floors_words(unproven)}", why="it is not proven that the structural plan and the floor plan line "
                                    "up there: what looks missing is listed as \"check on site\", and an opening that is not listed is not confirmed"))
    if done:
        lines.append(M.compared(kind, track=t, text=f"structural floor openings against the shafts, stairs, elevators and walls on the floor plans, {floors_words(done)}" + (f"; {tiny}" if tiny else ""), page_ids=[p for p in used if p]))
    if shows is None:
        lines.append(M.not_compared(kind, track=t, what="Which slab each structural plan shows", why="the set has no structural roof plan, so it does not show whether a plan draws the slab "
                                    "under or over the floor it names: an opening is listed only when nothing explains it either way"))
    for g, fl in not_done.items():
        lines.append(M.not_compared(kind, track=t, what=f"Openings in the slab of {floors_words(sorted(set(fl), key=floor_rank))} against the plan of the {ordinal(g)}",
                                    why="that plan could not be read or lined up"))
    if one_plan:
        rows = []
        for g in _join_places(one_plan, b):
            r = g[0]
            no = lambda x: M._no(b.floors[x].a.get("sheet_number"))
            rows.append(f"{ft_in(r['sides'][1])} x {ft_in(r['sides'][0])} in the slab of {floors_words([q['floor'] for q in g])}, drawn on {_and([no(x) for x in r['drawn']])} and not on {_and([no(x) for x in r['gone']])}")
        lines.append(M.not_compared(kind, track=t, what=f"{len(rows)} floor opening{'s' if len(rows) != 1 else ''} with a shaft, stair or opening on one of the two floor plans only",
                                    why="a shaft that starts or ends at the slab looks the same as one a plan forgets: " + "; ".join(rows[:12]) + (f"; and {len(rows) - 12} more" if len(rows) > 12 else "")))
    cloud_at = {(r["floor"], round(r["c"][0]), round(r["c"][1])) for r in clouds}

    def size(r):
        return f"{ft_in(r['sides'][1])} x {ft_in(r['sides'][0])}"
    for g in _join_places(lacking, b):
        top = g[0]
        f = b.floors[top["floor"]]
        fl = [r["floor"] for r in g]
        low = top.get("lowest")
        at = f if low else b.floors[top["gone"][0]]
        poly = top["at"][at.key]
        plan = b.page(at.a, "arch")
        name = place_name(plan, tuple(np.array(_mid(poly)) * at.ppi), at.ppi)
        a_no = M._no(at.a.get("sheet_number"))
        slab = "the roof slab" if top["floor"] == "roof" else f"the {ordinal(top['floor'])} slab"
        proven = placed_well(f)
        beside = sorted(set(top.get("beside", {}).values()))
        pat = any(r.get("pattern") for r in g)
        near = all(r.get("near") for r in g)
        ends = next((r["ends"] for r in g if r.get("ends")), [])
        unread = [] if low else sorted({x for r in g for x in r.get("unread") or []}, key=floor_rank)
        odd = top["undecided"] if all(r.get("undecided") for r in g) else None
        if low:
            title = "Stair opening in the lowest floor slab"
            story = [f"{M._no(f.s_sheet.get('sheet_number'))} leaves a {size(top)} opening in {slab} under the stairs. No floor below is drawn, and {a_no} starts the stairs here.",
                     "Ask the engineer whether this slab is solid. " + FLAG_WORDS]
        else:
            others = " and ".join(f"the {ordinal(x)} plan ({M._no(b.floors[x].a.get('sheet_number'))})" for x in top["gone"])
            title = f"Floor opening {size(top)} with no shaft drawn at it"
            story = [f"{M._no(f.s_sheet.get('sheet_number'))} leaves this opening in {slab if shows == 'own' else 'the slab'}. On {others} no shaft, stair, elevator or opening is found "
                     + (f"there; the {_and([ordinal(x) for x in ends])} plan ({_and([M._no(b.floors[x].a.get('sheet_number')) for x in ends])}) draws one." if ends else f"at it; the word {' or '.join(beside)} is printed beside it." if beside else "there; the lines round it are tile or paving." if pat else
                        f"there. Lines are drawn on all its sides, but {odd}." if odd else f"there; the {_and([ordinal(x) for x in unread])} plan could not be read there." if unread else "there."),
                     "Ask the engineer and the architect whether it stays. " + (SITE_WORDS + "the line-up of the two plans is not proven." if not proven else
                                                                                SITE_WORDS + "the shaft may end under this slab." if ends else
                                                                                SITE_WORDS + "what that word names may be this opening." if beside else
                                                                                SITE_WORDS + "a shaft's walls would be hard to tell from the floor's own lines there." if pat else
                                                                                SITE_WORDS + "the app could not tell whether those lines are the walls of a shaft." if odd else
                                                                                SITE_WORDS + f"it is about the {lim:g} in the structural notes leave off ({M._no(limit.get('sheet'))} note {limit.get('note')})." if near else
                                                                                SITE_WORDS + f"the plan of the {_and([ordinal(x) for x in unread])} may draw one." if unread and shows != "own" else FLAG_WORDS)]
        cl = any((r["floor"], round(r["c"][0]), round(r["c"][1])) in cloud_at for r in g)
        det = [("Change cloud", f"{M._no(f.s_sheet.get('sheet_number'))} draws a change cloud round this opening: it may not be final.")] if cl else []
        items.append(M.item(kind=kind, key=(f.a.get("page_id"), round(top["c"][0] / 12), round(top["c"][1] / 12), "low" if low else "none"), track=t, floors=fl,
                            sheets=[f.s_sheet.get("sheet_number"), at.a.get("sheet_number")], title=title, place=_place(name),
                            story=story, status=M.FLAG if proven and not beside and not pat and not odd and not near and not ends and not (unread and shows != "own") else M.SITE, rank=M.STRUCTURE,
                            crop=_shot(at.a, _box(at.pt(poly)), hits=[at.pt(poly)]),
                            detail=det + [("In the picture", f"The structural opening is drawn in magenta on {a_no}.")]))
        used_here = {(r["floor"], round(r["c"][0]), round(r["c"][1])) for r in g}
        clouds = [r for r in clouds if (r["floor"], round(r["c"][0]), round(r["c"][1])) not in used_here]
    for g in _join_places(clouds, b):
        top = g[-1]
        f = b.floors[top["floor"]]
        fl = [r["floor"] for r in g]
        k, tx, ty = f.s_fit
        q = _arr(top["poly"]) * f.ppi * k + (tx, ty)
        plan = b.page(f.a, "arch")
        name = place_name(plan, tuple(np.array(top["c"]) * f.ppi), f.ppi)
        items.append(M.item(kind=kind, key=(f.a.get("page_id"), round(top["c"][0] / 12), round(top["c"][1] / 12), "cloud"), track=t, floors=fl,
                            sheets=list(dict.fromkeys(str(b.floors[r["floor"]].s_sheet.get("sheet_number")) for r in g)),
                            title=f"Floor opening {size(top)} is inside a change cloud", place=_place(name),
                            story=["The structural plan draws a change cloud round this opening, so it may not be final.", "Read the note at the cloud and ask the engineer whether the opening stays. " + FLAG_WORDS],
                            status=M.FLAG, rank=M.STRUCTURE, crop=_shot(f.s_sheet, _box(q), hits=[q.tolist()]),
                            detail=[("In the picture", "The opening is drawn in magenta on the structural plan.")]))
    return items, lines


# ── 3. holes that do not continue from floor to floor ───────────────────────────────────────────────────

def _nearest(h: dict, others: Sequence[dict], dx: float, dy: float, kinds: Sequence[str]) -> Tuple[float, Optional[dict]]:
    best: Tuple[float, Optional[dict]] = (math.inf, None)
    for o in others:
        if o["system"] in kinds:
            d = math.hypot(o["c"][0] + dx - h["c"][0], o["c"][1] + dy - h["c"][1])
            if d < best[0]:
                best = (d, o)
    return best


class _Pipes:
    """Drawn sideways pipe, made once into the pieces that hang together (piece touching piece within 2 in)."""

    def __init__(self, runs: Sequence[Tuple[str, List[Tuple[float, float]]]]):
        self.n = len(runs)
        segs, own = [], []
        for i, (_s, r) in enumerate(runs):
            for a, b in zip(r, r[1:]) if len(r) > 1 else [(r[0], r[0])] if r else []:
                segs.append((a[0], a[1], b[0], b[1]))
                own.append(i)
        self.S, self.own = np.array(segs, dtype=float).reshape(-1, 4), np.array(own, dtype=int)
        lab = list(range(len(runs)))

        def root(i):
            while lab[i] != i:
                lab[i] = lab[lab[i]]
                i = lab[i]
            return i
        for i, (_s, r) in enumerate(runs):
            for e in (r[0], r[-1]) if r else ():
                for j in set(self.own[self._d(e) <= 2.0].tolist()):
                    lab[root(j)] = root(i)
        self.lab = np.array([root(i) for i in self.own], dtype=int) if len(self.own) else np.zeros(0, dtype=int)

    def _d(self, p) -> np.ndarray:
        S = self.S
        if not len(S):
            return np.zeros(0)
        dx, dy = S[:, 2] - S[:, 0], S[:, 3] - S[:, 1]
        t = np.clip(((p[0] - S[:, 0]) * dx + (p[1] - S[:, 1]) * dy) / np.maximum(dx * dx + dy * dy, 1e-12), 0.0, 1.0)
        return np.hypot(S[:, 0] + t * dx - p[0], S[:, 1] + t * dy - p[1])

    def joins(self, p, q) -> bool:
        near = lambda v: set(self.lab[self._d(v) <= RUN_REACH_IN].tolist())
        a = near(p)
        return bool(a and a & near(q))


def _joined(runs: Sequence[Tuple[str, List[Tuple[float, float]]]], p, q) -> bool:
    """Whether drawn sideways pipe, piece touching piece, leads from near `p` to near `q` (inches, one plan)."""
    return _Pipes(runs).joins(p, q)


def _clusters(hs: Sequence[dict], reach: float) -> List[List[dict]]:
    out: List[List[dict]] = []
    for h in hs:
        mine = [g for g in out if any(math.dist(h["c"], o["c"]) <= reach for o in g)]
        out = [g for g in out if g not in mine] + [sum(mine, []) + [h]]
    return out


def _shot(ref: dict, box: Sequence[float], **k) -> dict:
    """The picture round everything drawn on it, never smaller than the usual one."""
    x0, y0, x1, y1 = (float(v) for v in box)
    return M.picture(ref.get("page_id"), ref.get("sheet_number"), (x0 + x1) / 2, (y0 + y1) / 2,
                     half=(max(190.0, (x1 - x0) / 2 + 40), max(140.0, (y1 - y0) / 2 + 40)), **k)


def sticks_out(p, q) -> float:
    """How far (in) the smaller of two openings reaches outside the larger one: 0 when it lies inside it. This is the move of an opening:
    for two of one size it is the move of the centre, and an opening that only grows or shrinks around its place has not moved."""
    a, c = _box(p), _box(q)

    def out(u, v):
        return math.hypot(max(v[0] - u[0], u[2] - v[2], 0.0), max(v[1] - u[1], u[3] - v[3], 0.0))
    return min(out(a, c), out(c, a))


def _run_kinds(systems: Sequence[str]) -> set:
    """The names the plumbing sheets give the pipes that go through holes of these kinds."""
    from lib.plan_clash_concrete import RISER_TO_SLEEVE
    return set(systems) | {k for k, v in RISER_TO_SLEEVE.items() if set(v) & set(systems)}


def _kinds_under(system: str) -> Tuple[str, ...]:
    """The kinds of hole a hole of this kind may stand over. A drain that has no fixture above it goes on up as a vent."""
    return ("vent", "sanitary") if system == "vent" else (system,)


def _what(systems: Sequence[str]) -> str:
    """The plural word for a mix of holes."""
    op = {k for k in systems if k not in PIPE_KINDS}
    if not op:
        return "pipe holes"
    if len(op) < len(set(systems)):
        return "pipe holes and openings"
    return f"{KIND_WORDS.get(next(iter(op)), 'opening')}s" if len(op) == 1 else "duct and electrical openings"


def _and(ws: Sequence[str]) -> str:
    return ws[0] if len(ws) == 1 else ", ".join(ws[:-1]) + " and " + ws[-1]


def _floor_txt(f: str) -> str:
    return FO.one(f)


def _size(h: dict) -> str:
    return f"{h['sides'][0]:g} in" if h["round"] else f"{h['sides'][0]:g} x {h['sides'][1]:g} in"


def _step(b: Building, lo: Floor, hi: Floor, s: dict) -> Dict[str, Any]:
    """One floor against the next one down: which holes and openings of `hi` do not stand over one of their kind, which start there, and
    which of `lo` stop. Everything of `lo` is given on the plan of `hi`."""
    lim = MOVE_IN + s["err"]
    d = (s["dx"], s["dy"])
    L = [dict(o, i=i, c=(o["c"][0] + d[0], o["c"][1] + d[1]), poly=_arr(o["poly"]) + d) for i, o in enumerate(lo.holes) if o["system"] is not None]
    # a hole whose kind the legend does not say may be the one that is looked for: over it nothing is called missing
    dark = [(o["c"][0] + d[0], o["c"][1] + d[1]) for o in lo.holes if o["system"] is None]
    unsaid = 0
    off: List[dict] = []
    stands: List[dict] = []
    joined = 0
    taken: set = set()                                  # holes of `lo` that a hole of `hi` stands over, or was moved from
    made: Dict[Any, _Pipes] = {}

    def pipes_of(fl, kinds, dark_too=False):
        k = (fl.key, tuple(sorted(kinds)), dark_too)
        if k not in made:
            made[k] = _Pipes([r for r in fl.runs if r[0] in kinds or dark_too and not r[0]])
        return made[k]
    for h in hi.holes:
        if h["system"] not in PIPE_KINDS:
            continue
        kinds = _kinds_under(h["system"])
        away, o = _nearest(h, L, 0.0, 0.0, kinds)
        if away <= lim:
            stands.append(h)
            continue
        if any(math.dist(h["c"], q) <= lim for q in dark):
            unsaid += 1
            continue
        here = (h["c"][0] - d[0], h["c"][1] - d[1])     # the upper hole on the lower floor's plan
        ends = [lo.holes[q["i"]] for q in L if q["system"] in kinds and math.dist(h["c"], q["c"]) <= DUCT_REACH_IN]
        own = _run_kinds(kinds)
        # the pipe between the two slabs: some offices draw it on the plan of the floor it hangs in, some on the plan of the floor above
        up = lambda q: (q["c"][0] + d[0], q["c"][1] + d[1])
        to = next((q for q in ends if pipes_of(lo, own).joins(here, q["c"])), None) or next((q for q in ends if pipes_of(hi, own).joins(h["c"], up(q))), None)
        if to is not None:
            joined += 1
            taken.add(id(to))
            continue
        off.append(dict(h, away=away, frm=o["i"] if o is not None and away <= DUCT_REACH_IN else None,
                        unknown_pipe=any(pipes_of(fl, own, True).n > pipes_of(fl, own).n and any(pipes_of(fl, own, True).joins(at, to_(q)) for q in ends)
                                         for fl, at, to_ in ((lo, here, lambda q: q["c"]), (hi, h["c"], up)))))
    opens = [h for h in hi.holes if h["system"] is not None and h["system"] not in PIPE_KINDS]
    under = [o for o in L if o["system"] not in PIPE_KINDS]
    goes_on = {o["i"] for o in under if any(h["system"] == o["system"] and sticks_out(o["poly"], h["poly"]) <= lim for h in opens)}
    starts: List[dict] = []
    moved_from: set = set()
    free = [o for o in under if o["i"] not in goes_on]
    todo = []
    for h in opens:
        if any(o["system"] == h["system"] and sticks_out(o["poly"], h["poly"]) <= lim for o in under):
            stands.append(h)
        elif any(math.dist(h["c"], q) <= lim for q in dark):
            unsaid += 1
        else:
            todo.append(h)
    # each opening that ends is the start of ONE that begins: the nearest pair first
    pairs = sorted(((math.dist(h["c"], o["c"]), i, o["i"]) for i, h in enumerate(todo) for o in free if o["system"] == h["system"]
                    and (math.dist(h["c"], o["c"]) <= DUCT_REACH_IN or h["sides"][0] >= OWN_ITEM_IN and all(abs(x - y) <= SAME_SIZE_IN for x, y in zip(h["sides"], o["sides"])))))
    got: Dict[int, int] = {}
    for _d, i, j in pairs:
        if i not in got and j not in moved_from:
            got[i] = j
            moved_from.add(j)
    for i, h in enumerate(todo):
        away = _nearest(h, L, 0.0, 0.0, (h["system"],))[0]
        # over the same place but reaching outside the one under it: turned, or of another shape
        out_ = sticks_out(next(o for o in free if o["i"] == got[i])["poly"], h["poly"]) if i in got and away <= lim else None
        (off if i in got else starts).append(dict(h, away=away, frm=got.get(i), unknown_pipe=False, turned=out_))
    stops = [o for o in free if o["i"] not in moved_from]
    pipes = [o for o in L if o["system"] in TO_THE_ROOF and id(lo.holes[o["i"]]) not in taken and _nearest(o, hi.holes, 0.0, 0.0, (o["system"],))[0] > lim]
    # what stands on the floor below with nothing of its kind over it: drawn in blue beside the listed ones
    below = [o for o in L if (o["i"] not in goes_on if o["system"] not in PIPE_KINDS else
                              _nearest(o, hi.holes, 0.0, 0.0, (o["system"], "vent") if o["system"] == "sanitary" else (o["system"],))[0] > lim)]
    return {"lo": lo, "hi": hi, "s": s, "lim": lim, "off": off, "stands": stands, "joined": joined, "unsaid": unsaid, "starts": starts, "stops": stops, "pipe_stops": pipes, "below": below}


def _again(b: Building, steps: List[dict]) -> None:
    """A hole that is there on one floor, not on the next, and there again on the one after is ONE place: the hole that is missing between
    them. It is told where it comes back, and not a second time where it stops."""
    for a, c in zip(steps, steps[1:]):
        if a["hi"] is not c["lo"]:
            continue
        d = (c["s"]["dx"], c["s"]["dy"])

        def back(o, lim=a["lim"] + c["s"]["err"], d=d, c=c):
            p = _arr(o["poly"]) + d
            for h in c["off"] + c["starts"]:
                if h["system"] == o["system"] and (math.dist(_mid(p), h["c"]) <= lim if o["system"] in PIPE_KINDS else sticks_out(p, h["poly"]) <= lim):
                    return h
            return None
        for k in ("stops", "pipe_stops"):
            keep = []
            for o in a[k]:
                h = back(o)
                if h is None:
                    keep.append(o)
                    continue
                if any(h is x for x in c["starts"]):
                    c["starts"] = [x for x in c["starts"] if x is not h]
                    c["off"].append(h)
                h["again_on"] = a["lo"].key
            a[k] = keep
        # a hole that stands over nothing AND under nothing is one place: it is told where it starts
        start = {h["c"]: h for h in a["off"]}
        keep = []
        for o in c["pipe_stops"]:
            h = start.get(c["lo"].holes[o["i"]]["c"])
            if h is None:
                keep.append(o)
            else:
                h["alone"] = c["hi"].key
        c["pipe_stops"] = keep


def holes_floor_to_floor(b: Building) -> Tuple[List[dict], List[dict]]:
    kind, items, lines, t = "holes_floor_to_floor", [], [], b.track
    fs = sorted([f for f in b.floors.values() if f.holes], key=lambda f: b.rank(f.key))
    gone = [k for k in sorted(b.sl_named, key=b.rank) if k not in {f.key for f in fs}]
    if gone:                                                       # a sleeve plan that is in the set and gave no hole
        lines.append(M.not_compared(kind, track=t, what=f"Holes of the sleeve plan of {_and([_floor_txt(k) for k in gone])} against the floors next to it", why="the app read no hole on it that it could place"))
    if len(fs) < 2:
        return [], lines
    done, unproven, used, steps = [], [], [], []
    unread = sum(h["system"] is None for f in fs for h in f.holes)
    for lo, hi in zip(fs, fs[1:]):
        words = f"Holes of the {_sleeve_words(hi)} against the {_sleeve_words(lo)}"
        if b.adjacent(lo.key, 1) != hi.key:
            lines.append(M.not_compared(kind, track=t, what=words, why=b.gap_why(lo.key, hi.key)))
            continue
        s = b.shift(lo.key, hi.key, sleeves=True)
        if s is None:
            lines.append(M.not_compared(kind, track=t, what=words, why="the two plans share too few columns and walls to prove how they line up"))
            continue
        used += [lo.sl_sheet.get("page_id"), hi.sl_sheet.get("page_id")]
        if s["proven"]:
            done.append((lo.key, hi.key))
        else:
            unproven.append((lo.key, hi.key))
            lines.append(M.not_compared(kind, track=t, what=words, why="it is not proven how the two plans line up: what looks moved is listed as \"check on site\", and a hole "
                                        "that is not listed is not confirmed"))
        steps.append(_step(b, lo, hi, s))
    _again(b, steps)
    for st in steps:
        items += _moved_items(b, st)
    got, said = _ends(b, steps)
    items += got
    lines += said
    if done:
        lines.append(M.compared(kind, track=t, text="each pipe hole and each duct or electrical opening of the sleeve plans with those of its kind on the next floor down, floor "
                                + ", ".join(f"{b_} to {a_}" for a_, b_ in done) + f" (a move over {MOVE_IN:g} in is listed; an opening that only gets bigger or smaller has not moved). "
                                "Openings that start or stop, and storm drain and vent holes that stop, are named; any other pipe hole that stops is not, because a pipe may end on a floor",
                                page_ids=[p for p in used if p]))
    unread += sum(st["unsaid"] for st in steps)
    if unread and steps:
        lines.append(M.not_compared(kind, track=t, what=f"{unread} hole{'s' if unread != 1 else ''} from floor to floor", why="the sleeve plan's legend does not say what goes through them, or through the hole under them"))
    return items, lines


def _moved_items(b: Building, st: dict) -> List[dict]:
    """The holes of one floor that do not stand over one of their kind, one item per group."""
    kind, items, t = "holes_floor_to_floor", [], b.track
    lo, hi, off = st["lo"], st["hi"], st["off"]
    proven = st["s"]["proven"]
    lost = b.lost("sleeves", lo.key)
    sure = proven and not lost
    # rain water that starts on a floor may come from a terrace there, with or without storm holes over it: such a hole is never called a mistake
    rain = [h for h in off if h["system"] == "storm" and h["frm"] is None and not h.get("again_on")]
    off = [h for h in off if not any(h is r for r in rain)]
    groups = _clusters(off, GROUP_IN)

    def inside(h, bx):
        return bx[0] - 12 <= h["c"][0] <= bx[2] + 12 and bx[1] - 12 <= h["c"][1] <= bx[3] + 12

    def big(h):
        return h["system"] not in PIPE_KINDS and h["sides"][0] >= OWN_ITEM_IN
    # an opening that starts among holes that moved belongs to them: the reader must not take it for one that lines up
    for g in groups:
        if len(g) >= OWN_GROUP:
            bx = _box(np.vstack([h["poly"] for h in g]))
            mine = [h for h in st["starts"] if inside(h, bx)]
            g += mine
            st["starts"] = [h for h in st["starts"] if not any(h is m for m in mine)]
    if rain:
        items.append(_rain_item(b, st, rain, sure))
    own = [g for g in groups if len(g) >= OWN_GROUP or any(big(h) for h in g)]
    rest = [h for g in groups if g not in own for h in g]
    plan = b.page(hi.a, "arch") if groups else None
    low_txt = _floor_txt(hi.key)
    used: set = set()
    for g, small in [(g, False) for g in own] + ([(rest, True)] if rest else []):
        n = len(g)
        bx = _box(np.vstack([h["poly"] for h in g]))
        good = [] if small else [h for h in st["stands"] if inside(h, bx)]
        kinds: Dict[str, int] = defaultdict(int)
        for h in g:
            kinds[h["system"]] += 1
        turned = [h["turned"] for h in g if h.get("turned") is not None]
        far = [h["away"] for h in g if math.isfinite(h["away"]) and h.get("turned") is None]
        nowhere = n - len(far) - len(turned)
        again, alone = defaultdict(int), defaultdict(int)
        for h in g:
            if h.get("again_on"):
                again[h["again_on"]] += 1
            if h.get("alone"):
                alone[h["alone"]] += 1
        c = _mid(np.vstack([h["poly"] for h in g]))
        what = _what(list(kinds))
        one = _what([g[0]["system"]])[:-1]
        it, their = ("it", "its") if n == 1 else ("them", "their")
        noun = "hole" if all(k in PIPE_KINDS for k in kinds) else "opening" if all(k not in PIPE_KINDS for k in kinds) else "hole or opening"
        many = "holes" if noun == "hole" else "openings" if noun == "opening" else "holes and openings"
        say = (f"This {_size(g[0])} {one} on the {_sleeve_words(hi)} has" if n == 1 else
               f"{n} of the {n + len(good)} {many} compared here on the {_sleeve_words(hi)} have" if good else f"{n} {many} {'' if small else 'here '}on the {_sleeve_words(hi)} have") \
            + f" no {noun} of {their} kind straight under {it} on the {_sleeve_words(lo)}."
        if turned:
            say += (f" The one under it stands at the same place, turned or of another shape: it does not cover {_between(min(turned), max(turned))} of this one." if n == 1 else
                    f" {len(turned)} of them {'stands' if len(turned) == 1 else 'stand'} over one that is turned or of another shape.")
        if far:
            say += f" The nearest {'is' if n == 1 else 'are'} {_between(min(far), max(far))} away."
        sh = ", ".join(sorted(set(lo.p_sheets) | set(hi.p_sheets if hi.runs else ())))
        pipes = any(k in PIPE_KINDS for k in kinds)
        odd = sum(bool(h["unknown_pipe"]) for h in g)
        runs = ("" if not pipes else
                f"A sideways pipe is drawn between {'the two places' if n == 1 else f'the places of {odd} of them'} on {sh}, but the app could not read what it carries." if odd
                else f"No sideways pipe of {their} kind that joins {'it to one' if n == 1 else 'them'} was read on {sh}." if lo.runs or hi.runs
                else f"The app could not read any sideways pipe on {sh}: look there for one that joins {'the two places' if n == 1 else 'them'}." if sh
                else f"The {ordinal(lo.key)} plumbing plan was not read, so a sideways pipe there would not be seen.")
        frm = {h["frm"] for h in g}
        below = [o for o in st["below"] if o["i"] in frm or any(math.dist(o["c"], h["c"]) <= BELOW_IN for h in g)]
        # nothing under it that moved, and the pipes that could explain it were not read: that is a pipe nobody followed, not yet a mistake
        blind = pipes and not below and not odd and not (lo.runs or hi.runs) and all(k in PIPE_KINDS for k in kinds)
        firm = sure and not blind
        end = (FLAG_WORDS if firm else SITE_WORDS + ("the line-up of the two sleeve plans is not proven." if not proven else
                                                     f"no hole under {it} was moved, so the pipe may start or turn under this slab." if not lost else
                                                     f"the app could not place {lost} hole{'s' if lost != 1 else ''} of the {_sleeve_words(lo)}."))
        marks = [[*(np.array(h["c"]) * hi.ppi), max(h["sides"][1] / 2, 3.0) * hi.ppi + 3.0] for h in g]
        used |= {o["i"] for o in below}
        rings = [np.vstack([o["poly"], o["poly"][:1]]) * hi.ppi for o in below]
        pb = _box(np.vstack([np.array([m[:2] for m in marks])] + rings))
        title = (f"A {(_size(g[0]) + ' ') if big(g[0]) else ''}{one} does not line up from {_floor_txt(lo.key)} to {low_txt}" if n == 1
                 else f"{n}{' more' if small and own else ''} {what} do not line up from {_floor_txt(lo.key)} to {low_txt}")
        if n == 1 and not big(g[0]) and one[0] in "aeiou":
            title = "An" + title[1:]
        sizes: Dict[str, int] = defaultdict(int)
        for h in g:
            if h["system"] not in PIPE_KINDS:
                sizes[_size(h)] += 1
        items.append(M.item(kind=kind, key=(hi.a.get("page_id"), lo.key, "rest") if small else (hi.a.get("page_id"), lo.key, round(c[0] / 24), round(c[1] / 24)),
                            track=t, floors=[lo.key, hi.key], sheets=[_sleeve_words(lo), _sleeve_words(hi), hi.a.get("sheet_number")], title=title,
                            place=_place(place_name(plan, (c[0] * hi.ppi, c[1] * hi.ppi), hi.ppi)) if n == 1 or not small else f"{n} places marked on the picture",
                            story=[say, f"{runs} {end}".strip()], status=M.FLAG if firm else M.SITE,
                            # a big opening is a shaft or a chute in the slab; under a roof pipes are often turned to one place: that is asked
                            # after the floors where a fixture depends on it
                            rank=M.STRUCTURE if any(big(h) for h in g) else M.OTHER if hi.key == "roof" or small else M.FIXTURE,
                            crop=_shot(hi.a, pb, marks=marks, runs=rings),
                            detail=[("Kinds", ", ".join(f"{v} {KIND_WORDS.get(k_, k_)}" for k_, v in sorted(kinds.items(), key=lambda kv: -kv[1])))]
                            + ([("Openings", ", ".join(f"{v} of {k_}" for k_, v in sizes.items()))] if sizes else [])
                            + ([("No hole of the kind at all", f"{nowhere} on the floor below")] if nowhere else [])
                            + [("Missing in between", f"{v} of these {'is' if v == 1 else 'are'} there again on the sleeve plan of {_floor_txt(f_)}, and not on {_floor_txt(lo.key)}: "
                                "the hole may have been forgotten there") for f_, v in again.items()]
                            + [("Nothing over them either" if v != 1 else "Nothing over it either", f"{v} of these {'have' if v != 1 else 'has'} no hole of the kind on the sleeve plan of {_floor_txt(f_)}")
                               for f_, v in alone.items()]
                            + [("In the picture", f"Magenta rings: the holes of the {_sleeve_words(hi)}. Blue outlines: holes of the {_sleeve_words(lo)} that do not go on up.")]))
    for k in ("stops", "pipe_stops"):
        st[k] = [o for o in st[k] if o["i"] not in used]
    if not items or st["joined"] == 0:
        return items
    return [dict(i, detail=i["detail"] + [{"label": "Explained by a pipe", "value": f"{st['joined']} more hole{'s' if st['joined'] != 1 else ''} between these two floors "
                                           f"moved, with a sideways pipe of the kind drawn to {'the new place' if st['joined'] == 1 else 'the new places'}: not listed"}]) for i in items]


def _rain_item(b: Building, st: dict, rain: List[dict], sure: bool) -> dict:
    lo, hi, n = st["lo"], st["hi"], len(rain)
    d = (st["s"]["dx"], st["s"]["dy"])
    marks = [[*(np.array(h["c"]) * hi.ppi), max(h["sides"][1] / 2, 3.0) * hi.ppi + 3.0] for h in rain]
    near = [(_nearest(h, [dict(o, c=(o["c"][0] + d[0], o["c"][1] + d[1]), poly=_arr(o["poly"]) + d) for o in lo.holes], 0.0, 0.0, ("storm",))) for h in rain]
    rings = [np.vstack([o["poly"], o["poly"][:1]]) * hi.ppi for _a, o in near if o is not None]
    far = [a for a, _o in near if math.isfinite(a)]
    pb = _box(np.vstack([np.array([m[:2] for m in marks])] + rings))
    name = place_name(b.page(hi.a, "arch"), tuple(marks[0][:2]), hi.ppi) if n == 1 else None
    return M.item(kind="holes_floor_to_floor", key=(hi.a.get("page_id"), lo.key, "rain"), track=b.track, floors=[lo.key, hi.key], sheets=[_sleeve_words(lo), _sleeve_words(hi), hi.a.get("sheet_number")],
                  title=f"{n} storm drain holes start on {_floor_txt(hi.key)}" if n != 1 else f"A storm drain hole starts on {_floor_txt(hi.key)}",
                  place=_place(name) if n == 1 else f"{n} places marked on the picture",
                  story=[f"The {_sleeve_words(lo)} has no storm drain hole under {'it' if n == 1 else 'them'}" + (f"; the nearest is {_between(min(far), max(far))} away" if far else "") + ", and no sideways storm pipe that leads to one was read.",
                         SITE_WORDS + "rain water from a terrace may start here, and it has to go on down. Look for the pipe under this slab: if there is none, a hole is missing in the slab below."],
                  status=M.SITE, rank=M.OTHER, crop=_shot(hi.a, pb, marks=marks, runs=rings),
                  detail=[("In the picture", f"Magenta rings: the storm drain holes of the {_sleeve_words(hi)}." + (f" Blue outlines: the nearest ones of the {_sleeve_words(lo)}." if rings else ""))]
                  + [("Nothing over them either" if v != 1 else "Nothing over it either", f"{v} of these {'have' if v != 1 else 'has'} no hole of the kind on the sleeve plan of {_floor_txt(f_)}")
                     for f_, v in sorted(Counter(h["alone"] for h in rain if h.get("alone")).items())]
                  + ([] if sure else [("Line-up", "it is not proven how the two sleeve plans line up")]))


def _ends(b: Building, steps: Sequence[dict]) -> Tuple[List[dict], List[dict]]:
    """What starts or stops between two floors: (items, lines). A duct or a vent may begin or end on a floor, so openings and vent holes that
    do are counted and named in a line, never listed as a mistake. A storm drain hole that stops is one item: rain water comes from the roof."""
    kind, t, items, lines = "holes_floor_to_floor", b.track, [], []
    # a hole that stops is shown on its own floor's plan
    stop = lambda st, o: dict(st["lo"].holes[o["i"]], on=st["lo"].key, how="stop", other=st["hi"].key)
    ends = [dict(h, on=st["hi"].key, how="start", other=st["lo"].key) for st in steps for h in st["starts"]] + [stop(st, o) for st in steps for o in st["stops"]]
    pipes = [stop(st, o) for st in steps for o in st["pipe_stops"]]
    storm, vents = [r for r in pipes if r["system"] == "storm"], [r for r in pipes if r["system"] != "storm"]

    def told(rows, places: bool) -> str:
        out = []
        for f in sorted({r["on"] for r in rows}, key=floor_rank):
            F = b.floors[f]
            for how in ("start", "stop"):
                rs = [r for r in rows if r["on"] == f and r["how"] == how]
                if not rs:
                    continue
                each: Dict[str, int] = defaultdict(int)
                for r in rs if places else []:
                    where = place_name(b.page(F.a, "arch"), (r["c"][0] * F.ppi, r["c"][1] * F.ppi), F.ppi)
                    each[f"{_size(r)} {KIND_WORDS.get(r['system'], r['system'])}" + (f" near the {where}" if where else "")] += 1
                other = " and ".join(_floor_txt(o) for o in sorted({r["other"] for r in rs}, key=floor_rank))
                out.append(f"{_floor_txt(f)}: {len(rs)} {how}{'s' if len(rs) == 1 else ''}, none {'under' if how == 'start' else 'over'} {'it' if len(rs) == 1 else 'them'} on {other}"
                           + (" (" + ", ".join((f"{v} of " if v > 1 else "") + k for k, v in each.items()) + ")" if each else ""))
        return "; ".join(out)
    if ends:
        n, what = len({(r["on"], r["c"]) for r in ends}), _what([r["system"] for r in ends])
        lines.append(M.not_compared(kind, track=t, what=f"{n} {what if n != 1 else what[:-1]} that start{'s' if n == 1 else ''} or stop{'s' if n == 1 else ''} between two floors",
                                    why=f"a duct or a cable may start or end on a floor, so the app does not say whether {'this is' if n == 1 else 'these are'} right. {told(ends, True)}"))
    if vents:
        n = len(vents)
        lines.append(M.not_compared(kind, track=t, what=f"{n} vent hole{'s' if n != 1 else ''} with no vent hole over {'it' if n == 1 else 'them'} on the next floor",
                                    why=f"vents may join under a slab, and no sideways vent pipe was read that shows where {'it goes' if n == 1 else 'they go'}. {told(vents, False)}"))
    if storm:
        n = len(storm)
        away = [d for d in (min((math.dist((r["c"][0] + s_["dx"], r["c"][1] + s_["dy"]), h["c"]) for h in b.floors[r["other"]].holes if h["system"] == "storm"), default=math.inf)
                            for r in storm for s_ in [b.shift(r["on"], r["other"], sleeves=True)]) if math.isfinite(d)]
        fl = sorted({r["on"] for r in storm}, key=floor_rank)
        show = max(fl, key=lambda f: sum(r["on"] == f for r in storm))
        F = b.floors[show]
        marks = [[*(np.array(r["c"]) * F.ppi), max(r["sides"][1] / 2, 3.0) * F.ppi + 3.0] for r in storm if r["on"] == show]
        name = place_name(b.page(F.a, "arch"), tuple(marks[0][:2]), F.ppi) if len(storm) == 1 else None
        items.append(M.item(kind=kind, key=("storm stops",), track=t, floors=fl, sheets=[_sleeve_words(b.floors[f]) for f in fl] + [F.a.get("sheet_number")],
                            title=f"{n} storm drain holes stop below the next floor" if n != 1 else "A storm drain hole stops below the next floor",
                            place=_place(name) if n == 1 else f"{len(marks)} place{'s' if len(marks) != 1 else ''} marked on the picture of {_floor_txt(show)}",
                            story=[f"{'These holes have' if n != 1 else 'This hole has'} no storm drain hole over {'them' if n != 1 else 'it'} on the next sleeve plan"
                                   + (f"; the nearest {'is' if n == 1 else 'are'} {_between(min(away), max(away))} away" if away else "") + ". No sideways storm pipe was read that leads to one.", SITE_WORDS + "rain water comes from the roof. A drain on a terrace may start here; if not, a hole is missing in the slab above."],
                            status=M.SITE, rank=M.OTHER, crop=_shot(F.a, _box([m[:2] for m in marks]), marks=marks),
                            detail=[("Floor by floor", told(storm, True)), ("In the picture", f"Magenta rings: the storm drain holes of the {_sleeve_words(F)} that stop.")]))
    return items, lines


# ── the hook ────────────────────────────────────────────────────────────────────────────────────────────

CHECKS = (("big_openings", big_openings, "Big floor openings"), ("openings_without_shaft", openings_without_shaft, "Structural floor openings against shafts"),
          ("holes_floor_to_floor", holes_floor_to_floor, "Holes from floor to floor"))


def _left_out(b: Building) -> List[dict]:
    """The rows that say no floor or no place, named with the checks that lost them."""
    out = []
    for src, what, kinds in (("sleeves", "of the sleeve plans", ("big_openings", "holes_floor_to_floor")), ("structure", "of the structural plans", ("big_openings", "openings_without_shaft")),
                             ("plumbing", "of sideways pipes", ("holes_floor_to_floor",))):
        n = len(b.bad.get(src, ()))
        if n:
            noun = {"sleeves": "hole", "structure": "member or opening", "plumbing": "sheet"}[src]
            many = {"sleeves": "holes", "structure": "members or openings", "plumbing": "sheets"}[src]
            out += [M.not_compared(k, track=b.track, what=f"{n} {noun if n == 1 else many} {what}", why="the app could not read the floor or the place") for k in kinds]
    return out


def clash_more(ctx: M.Ctx) -> Dict[str, List[dict]]:
    items: List[dict] = []
    lines: List[dict] = []
    tracks = sorted({r.get("track") for k in ("structure", "sleeves") for r in ctx.gated.get(k) or []}, key=str)
    for t in tracks:
        try:
            b = Building(ctx, t)
        except Exception as e:                          # one set that cannot be read never takes the others with it
            logger.exception("holes: %r could not be read: %r", t, e)
            lines += [M.not_compared(kind, track=t, what=words, why="the floors of these plans could not be read together") for kind, _c, words in CHECKS]
            continue
        for kind, check, words in CHECKS:
            try:
                got, said = check(b)
            except Exception as e:                      # one check that fails never takes the others with it, and is named
                logger.exception("holes: %s failed: %r", kind, e)
                got, said = [], [M.not_compared(kind, track=t, what=words, why="the app could not finish this check")]
            items += got
            lines += said
        lines += _left_out(b)
    return {"items": items, "lines": lines}


__all__ = ["clash_more", "Building", "Floor", "shown_slab", "shift_between", "read_floors", "big_openings", "openings_without_shaft", "holes_floor_to_floor",
           "what_is_drawn", "cloud_round", "drawn_at", "ft_in", "sticks_out"]
