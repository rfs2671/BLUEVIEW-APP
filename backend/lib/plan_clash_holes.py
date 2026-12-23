"""HOLES IN THE FLOOR SLABS: do the drawings agree where the concrete is left open.

Three comparisons, each over every floor of a track, each one place per item (never one per pipe or per floor):

  big_openings            an opening on the sleeve plan, bigger than the size the engineer's notes say is left off the structural
                          plan, with no opening drawn on the structural plan of the same slab
  openings_without_shaft  an opening on the structural plan with no shaft, stair, elevator or opening drawn at it on a floor it joins;
                          and an opening the structural plan still draws inside a change cloud
  holes_floor_to_floor    pipe holes that have no hole of their kind under them on the next floor down, with no sideways pipe drawn

WHICH SLAB A PLAN SHOWS is proven from the set, never assumed (`shown_slab`): a set that has a plan of this kind for the ROOF draws each
floor's OWN slab (no other slab lies over a roof); one that starts at the lowest floor and stops under the roof draws the slab
ABOVE. When neither holds the hole is looked for on both, and is listed only when it is on neither.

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
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_more as M
from lib import plan_sheet_kind as K

logger = logging.getLogger(__name__)

#: with no printed limit only an opening at least this big on BOTH sides is listed, and the item says the app chose the size
ASSUMED_LARGE_IN = 24.0
#: an opening this big on both sides is its own item; the others over the limit are one item together
OWN_ITEM_IN = 24.0
#: a hole that stands further than this from every hole of its kind on the next floor does not continue
MOVE_IN = 6.0
#: holes that do not continue are one group while neighbours are this close (one bathroom or kitchen wall)
GROUP_IN = 96.0
#: a group of at least this many is its own item; the smaller ones between the same two floors are one item together
OWN_GROUP = 3
#: a duct opening that ends on one floor and one that starts on the next are the same duct moved only within this
DUCT_REACH_IN = 120.0
#: a hole further than one slab bay from every member the app read is outside the part of the structural plan it knows
BAY_IN = 300.0
#: one opening on several floors
SAME_PLACE_IN = 12.0
#: two outlines of members are the same member when their centres agree this well after the shift between the sheets
ANCHOR_IN = 1.5
ANCHOR_MIN, ANCHOR_SHARE = 4, 0.6
#: a sideways pipe joins two holes when it comes this close to both
RUN_REACH_IN = 12.0
#: how far round an opening the architect's words, treads and walls are looked for
WORDS_IN, SIDE_WALL_IN = 30.0, 12.0
#: a room name this near names the place
PLACE_IN = 120.0

PIPE_KINDS = ("sanitary", "vent", "storm", "cd drain", "dcw", "dhw", "dhwr", "gas", "sprinkler")
KIND_WORDS = {"sanitary": "drain", "vent": "vent", "storm": "storm drain", "cd drain": "condensate drain", "dcw": "cold water",
              "dhw": "hot water", "dhwr": "hot water return", "gas": "gas", "sprinkler": "sprinkler",
              "duct openings": "duct opening", "elec. lines": "electrical opening"}
_SHAFT = re.compile(r"\b(SHAFT|CHASE|CHUTE|DUCT|MECH|MECHANICAL|VOID|O\.?T\.?B\.?|ATRIUM|HOIST|HOISTWAY|DUMBWAITER|SKYLIGHT|HATCH|COMPACTOR|RAMP|OPENING|OPNG)\b")
_STAIR = re.compile(r"\bSTAIRS?(WAY|WELL)?\b")
_LIFT = re.compile(r"\b(ELEV|ELEVATORS?|LIFT)\b")
_CHUTE = re.compile(r"\b(CHUTE|TRASH|REFUSE|COMPACTOR|GARBAGE|SHAFT|RECYCL\w*)\b")
_ROOM = re.compile(r"^(BED ?ROOM|BATH ?ROOM|KITCHEN|KITCHENETTE|LIVING|DINING|CORRIDOR|HALL|HALLWAY|LOBBY|VESTIBULE|REFUSE|TRASH|LAUNDRY|STORAGE|CLOSET|"
                   r"MECHANICAL|MECH|ELECTRICAL|ELECTRIC|ELEC|METER|BOILER|OFFICE|RECREATION|GYM|FITNESS|TERRACE|STAIRS?|STAIR|ELEVATOR|ELEV|PARKING|GARAGE|"
                   r"BIKE|BICYCLE|PACKAGE|COMPACTOR|SHAFT|PUMP|WATER|GAS|TOILET|STUDIO|FOYER|ENTRY|COMMUNITY|LOUNGE)$")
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
    if not str(f).isdigit():
        return str(f).replace("_", " ")
    n = int(f)
    return f"{n}" + ("th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")) + " floor"


# ── the floors of a set ─────────────────────────────────────────────────────────────────────────────────

_LOW = {"subcellar": -4, "sub_cellar": -4, "cellar": -3, "basement": -2, "ground": 0}
_HIGH = {"mezzanine": 1.5, "attic": 900, "roof": 1000, "main_roof": 1000, "bulkhead": 1001, "upper_roof": 1002, "elevator_bulkhead": 1003}


def floor_rank(f: str) -> float:
    s = str(f).lower().replace(" ", "_").replace("-", "_")
    return float(s) if s.isdigit() else float(_LOW.get(s, _HIGH.get(s, 2000)))


def shown_slab(floors_with_a_plan: Sequence[str], all_floors: Sequence[str]) -> Optional[str]:
    """"own" when the plans of one kind draw each named floor's own slab, "above" when they draw the slab over it, None when the set
    does not show which. A plan for the roof can only be the roof's own slab. Plans that begin at the lowest floor of the building and
    end at the floor under the roof are of the slabs above."""
    have = {str(f) for f in floors_with_a_plan}
    every = sorted({str(f) for f in all_floors} | have, key=floor_rank)
    if not have or not every:
        return None
    if "roof" in have:
        return "own"
    under = [f for f in every if floor_rank(f) < _HIGH["roof"]]
    if "roof" in every and len(under) > 1 and under[0] in have and under[-1] in have:
        return "above"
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


def read_floors(ctx: M.Ctx, track: Any) -> Dict[str, Floor]:
    out: Dict[str, Floor] = {}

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
        for key in [_level_key(r.get("level"))] if r.get("level") else K.floor_keys((r.get("a_sheet") or {}).get("sheet_title")):
            f = at(key, r.get("a_sheet") or {})
            if f is None:
                continue
            f.s_sheet = f.s_sheet or dict(r.get("s_sheet") or {})
            if f.s_err is None:
                f.s_err = _reg_err(r.get("registration"), f.ppi)
            poly = _arr(r["polygon_a"]) / f.ppi
            if r.get("polygon_s") and len(r["polygon_s"]) == len(r["polygon_a"]):
                fits[key] += list(zip(_arr(r["polygon_a"]), _arr(r["polygon_s"])))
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
            if f is not None:
                f.redraw.append(_member(r["element"], _arr(r["polygon_a"]) / f.ppi))
    for r in ctx.gated.get("sleeves") or []:
        if r.get("track") != track or not r.get("footprint_arch"):
            continue
        f = at(str(r.get("floor")), r.get("a_sheet") or {})
        if f is None:
            continue
        f.sl_sheet = f.sl_sheet or dict(r.get("sheet") or {})
        if f.sl_err is None:
            f.sl_err = _reg_err(r.get("registration"), f.ppi)
        fp, size = r["footprint_arch"], r.get("printed_size_in")
        if fp.get("polygon"):
            poly = _arr(fp["polygon"]) / f.ppi
            x0, y0, x1, y1 = _box(poly)
            sides = tuple(float(v) for v in size) if isinstance(size, (list, tuple)) and len(size) == 2 else (x1 - x0, y1 - y0)
        elif fp.get("x") is not None:
            c, d = (float(fp["x"]) / f.ppi, float(fp["y"]) / f.ppi), float(size) if isinstance(size, (int, float)) else 2 * float(fp.get("r") or 0) / f.ppi
            sides = (d, d)
            poly = _arr([(c[0] + d / 2 * math.cos(t), c[1] + d / 2 * math.sin(t)) for t in np.arange(0, 2 * math.pi, math.pi / 12)])
        else:
            continue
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
            for _kind, _i, pts, system in C._pieces(r):
                f.runs.append((str(system or ""), [(float(p[0]) / f.ppi, float(p[1]) / f.ppi) for p in pts]))
    return out


# ── one sheet on another, by the members both draw ──────────────────────────────────────────────────────

def shift_between(a: Sequence[tuple], b: Sequence[tuple]) -> Optional[Dict[str, Any]]:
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
    if best is None or n < ANCHOR_MIN or n < ANCHOR_SHARE * small:
        return None
    mean = P[best].mean(0)
    away = np.hypot(*(P - mean).T) > 3 * ANCHOR_IN
    second = max((int((away & near(i)).sum()) for c in ranked[:60] for i in cells[c][:1] if away[i]), default=0)
    if second > 0.75 * n:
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
        self.floors = read_floors(ctx, track)
        mine = [p for p in ctx.pages if (ctx.page_tracks or {}).get(str(p.get("page_id")), p.get("track", track)) == track]
        named = {k for p in mine if K.is_discipline(p, "A") and K.floor_plan_info(p) for k in K.floor_keys(p.get("sheet_title"))}
        self.order = sorted(named | set(self.floors), key=floor_rank)
        # does any sheet of the set, of any trade, name a floor under the lowest one known here?
        self.lower_named = bool(self.order) and any(floor_rank(k) < floor_rank(self.order[0]) for p in mine for k in K.floor_keys(p.get("sheet_title")))
        self.pages = {str(p.get("page_id")): p for p in ctx.pages}
        self._shift: Dict[Tuple[str, str, bool], Optional[dict]] = {}
        self._read: Dict[str, Any] = {}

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
        return g

    def shift(self, a: str, b: str, sleeves: bool = False) -> Optional[dict]:
        """Plan of floor `a` to plan of floor `b`, in inches. For two sleeve plans the members they themselves redraw are used first."""
        fa, fb = self.floors.get(a), self.floors.get(b)
        if fa is None or fb is None:
            return None
        k = (a, b, sleeves)
        if k not in self._shift:
            got = None
            if sleeves:
                got = shift_between(fa.redraw, fb.redraw)
            if got is None:
                got = {"dx": 0.0, "dy": 0.0, "err": 0.0, "n": 0} if str(fa.a.get("page_id")) == str(fb.a.get("page_id")) \
                    else shift_between(fa.solids, fb.solids)
                if got is not None and sleeves:           # each sleeve plan was then put on its own plan: both errors count
                    got = dict(got, err=got["err"] + (fa.sl_err or 0.0) + (fb.sl_err or 0.0))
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


def drawn_at(st: dict, box: Sequence[float], ppi: float) -> bool:
    """Whether the structural sheet's own ink draws a box or a cross at this place (sheet points): something an opening could be."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    B = st["boxes"]
    if len(B):
        ix = np.minimum(B[:, 2], x1) - np.maximum(B[:, 0], x0)
        iy = np.minimum(B[:, 3], y1) - np.maximum(B[:, 1], y0)
        inter = np.clip(ix, 0, None) * np.clip(iy, 0, None)
        union = w * h + (B[:, 2] - B[:, 0]) * (B[:, 3] - B[:, 1]) - inter
        if (inter / np.maximum(union, 1e-9) >= 0.3).any():
            return True
    S = st["segs"]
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


def what_is_drawn(plan: dict, poly_pt, ppi: float) -> Dict[str, bool]:
    """What the architect's plan draws at an opening's place: a stair, an elevator, a shaft (by its word), a cross corner to corner, a
    box of the opening's own size, or walls on all four sides. Any one explains the opening."""
    from lib import plan_stairs as PS
    x0, y0, x1, y1 = box = _box(poly_pt)
    w, h = x1 - x0, y1 - y0
    text = " ".join(t for t, _d in _near_words(plan["words"], box, WORDS_IN * ppi))
    S = plan["segs"]
    pad = 24.0 * ppi
    if len(S):
        S = S[(S[:, [0, 2]].max(1) >= x0 - pad) & (S[:, [0, 2]].min(1) <= x1 + pad) & (S[:, [1, 3]].max(1) >= y0 - pad) & (S[:, [1, 3]].min(1) <= y1 + pad)]
    flights = [f for f in PS.find_flights([tuple(s) for s in S], ppi)
               if min(f["rect"][2], x1) - max(f["rect"][0], x0) > 0.25 * min(w, f["rect"][2] - f["rect"][0])
               and min(f["rect"][3], y1) - max(f["rect"][1], y0) > 0.25 * min(h, f["rect"][3] - f["rect"][1])]
    found = {"stair": bool(_STAIR.search(text)) or bool(flights and re.search(r"\b(UP|DN|DOWN)\b", text)), "elevator": bool(_LIFT.search(text)),
             "shaft": bool(_SHAFT.search(text)), "down": bool(re.search(r"\b(DN|DOWN)\b", text)), "cross": False, "box": False, "walls": False}
    if not len(S):
        return found
    # a cross: strokes of both slopes that lie on the two diagonals of a box about this size, together over most of each
    tol = max(6.0 * ppi, 0.06 * max(w, h))

    def along(p, q):
        d = np.array(q) - np.array(p)
        L = float(np.hypot(*d))
        n = np.array([-d[1], d[0]]) / L
        a, b = S[:, :2] - p, S[:, 2:] - p
        m = (np.abs(a @ n) <= tol) & (np.abs(b @ n) <= tol)
        cov = np.zeros(100, dtype=bool)
        for s, e in zip((a[m] @ d) / L / L, (b[m] @ d) / L / L):
            lo, hi = sorted((s, e))
            if hi > 0 and lo < 1 and hi - lo <= 1.3:
                cov[int(max(lo, 0) * 100):max(int(min(hi, 1) * 100), int(max(lo, 0) * 100) + 1)] = True
        return float(cov.mean())
    found["cross"] = min(along((x0, y0), (x1, y1)), along((x0, y1), (x1, y0))) >= 0.5

    def sides(outside: float, inner: float, longest: float) -> int:
        n = 0
        for horizontal, at, sign in ((True, y0, -1), (True, y1, 1), (False, x0, -1), (False, x1, 1)):
            lo, hi, L = (x0, x1, w) if horizontal else (y0, y1, h)
            c, u = (1, 0) if horizontal else (0, 1)
            off = (S[:, c] - at) * sign
            m = (np.abs(S[:, c] - S[:, c + 2]) <= 0.5) & (off >= -inner * ppi) & (off <= outside * ppi)
            a, b = np.minimum(S[:, u], S[:, u + 2]), np.maximum(S[:, u], S[:, u + 2])
            m &= (b - a) <= longest * L
            cov = np.zeros(100, dtype=bool)
            for s, e in zip(a[m], b[m]):
                i, j = (s - lo) / L, (e - lo) / L
                if j > 0 and i < 1:
                    cov[int(max(i, 0) * 100):max(int(min(j, 1) * 100), int(max(i, 0) * 100) + 1)] = True
            n += cov.mean() >= 0.7
        return n
    found["box"] = sides(3.0, 3.0, 1.15) == 4
    found["walls"] = sides(SIDE_WALL_IN, 3.0, 1e9) == 4
    return found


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
            best = (d, " ".join({"RM": "ROOM", "MECH": "MECHANICAL", "ELEC": "ELECTRICAL", "ELEV": "ELEVATOR"}.get(w, w) for w in words))
    return None if best is None else best[1].lower()


def _place(name: Optional[str]) -> str:
    return f"Near the {name}" if name else "Marked on the picture"


# ── 1. big openings of the sleeve plan that the structural plan does not draw ───────────────────────────

def _sleeve_words(f: Floor) -> str:
    return f"{ordinal(f.key)} sleeve plan" if f.key != "roof" else "roof sleeve plan"


def _slabs(f: str, shows: Optional[str], order: Sequence[str]) -> set:
    i = list(order).index(f)
    return {"own": {i}, "above": {i + 1}}.get(shows or "", {i, i + 1})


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


def big_openings(b: Building) -> Tuple[List[dict], List[dict]]:
    kind, items, lines, t = "big_openings", [], [], b.track
    with_holes = [f for f in b.floors.values() if f.holes]
    if not with_holes:
        return [], []
    limit = (((b.ctx.facts or {}).get("openings") or {}).get(t) or {}).get("small_opening")
    lim = float(limit["limit_in"]) if limit else ASSUMED_LARGE_IN
    is_big = (lambda s: s[1] > lim + 0.5) if limit else (lambda s: s[0] >= lim)
    s_floors = [f for f in b.floors.values() if len(f.solids) >= ANCHOR_MIN]
    if not any(f.openings for f in s_floors):
        return [], [M.not_compared(kind, track=t, what="Big floor openings against the structural plans",
                                   why="the app read no floor opening on any structural plan, so it cannot tell a missing one from one it did not read")]
    # a sleeve plan that was read counts for "which floors have one" also when no hole on it could be used
    sl_shows = shown_slab([f.key for f in with_holes] + [str(r.get("floor")) for r in b.ctx.sleeve_sheets or [] if r.get("track") == t and r.get("floor")], b.order)
    s_shows = shown_slab([f.key for f in s_floors], b.order)
    missing: List[dict] = []
    done, used = [], []
    for f in sorted(with_holes, key=lambda f: floor_rank(f.key)):
        mine = _slabs(f.key, sl_shows, b.order)
        cands = [g for g in s_floors if _slabs(g.key, s_shows, b.order) & mine]
        want = {b.order.index(f.key)} if sl_shows == s_shows and sl_shows else {i for i in range(len(b.order)) if any(
            _slabs(b.order[i], s_shows, b.order) & {m} for m in mine)}
        have = {b.order.index(g.key) for g in cands}
        if not cands or not want <= have:
            lines.append(M.not_compared(kind, track=t, what=f"Big openings of the {_sleeve_words(f)}", why="no structural plan of that slab was read and lined up",
                                        page_id=f.sl_sheet.get("page_id")))
            continue
        todo = [h for h in f.holes if is_big(h["sides"])]
        outside = 0
        for h in todo:
            seen, near, sure, drawn, on = False, None, True, False, []
            for g in cands:
                poly = h["poly"] if g is f else b.moved(h["poly"], f.key, g.key)
                err, proven = b.struct_against_sleeves(f if g is f else g)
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
                sure = sure and proven
                on.append((g, poly, err))
                if g.s_fit:
                    st = b.page(g.s_sheet, "struct")
                    if st is None:
                        sure = False
                    else:
                        k, tx, ty = g.s_fit
                        q = _arr(poly) * g.ppi * k + (tx, ty)
                        drawn = drawn or drawn_at(st, _box(q), g.ppi * k)
                else:
                    sure = False
            if seen is None:
                outside += 1
            elif not seen:
                missing.append({"floor": f.key, "system": h["system"], "c": h["c"], "poly": h["poly"], "sides": h["sides"], "partly": near[1] if near else None,
                                "sure": sure and not drawn, "drawn": drawn, "on": on, "round": h["round"]})
        done.append(f.key)
        used += [f.sl_sheet.get("page_id")] + [g.s_sheet.get("page_id") for g in cands]
        if outside:
            lines.append(M.not_compared(kind, track=t, what=f"{outside} big opening{'s' if outside != 1 else ''} of the {_sleeve_words(f)}",
                                        why="they are outside the part of the structural plan the app read, or the two plans could not be lined up",
                                        page_id=f.sl_sheet.get("page_id")))
    if not done:
        return [], lines
    from lib.plan_clash import floors_words
    basis = (f"openings over {lim:g} in on a side (the size {M._no(limit.get('sheet'))} note {limit.get('note')} leaves off the structural plans)" if limit
             else f"openings of {lim:g} in or more on both sides (the app found no printed size limit in the structural notes: this size is the app's own choice)")
    lines.append(M.compared(kind, track=t, text=f"{basis}, sleeve plans against the structural plans, {floors_words(done)}", page_ids=[p for p in used if p]))
    if None in (sl_shows, s_shows):
        lines.append(M.not_compared(kind, track=t, what="Which slab each plan shows", why="the set does not show whether a plan draws the slab under or over the floor it names: "
                                    "an opening is listed only when it is on neither"))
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
            else f"No size limit was found in the structural notes; the app lists only openings of {lim:g} in or more on both sides.")

    def size(r):
        return f"{r['sides'][0]:g} in round" if r["round"] else f"{r['sides'][0]:g} x {r['sides'][1]:g} in"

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
        say = (f"The sleeve plan leaves a {size(top)} {'hole' if top['round'] else 'opening'} in the slab here, and the structural plan draws "
               + ("only part of it." if top["partly"] is not None else "no opening there."))
        end = FLAG_WORDS if g["sure"] else (SITE_WORDS + (f"{no} draws something there that the app could not read." if any(r["drawn"] for r in g["rows"])
                                                         else "the line-up of the two plans is not proven."))
        items.append(M.item(kind=kind, key=(b.floors[top["floor"]].a.get("page_id"), top["system"], round(top["c"][0] / 12), round(top["c"][1] / 12)), track=t, floors=fl,
                            sheets=sheets([g]) + [b.floors[top["floor"]].a.get("sheet_number")],
                            title=f"{size(top)} floor opening is not on the structural plan", place=_place(g["name"]),
                            story=[say, f"{why2} {end}"], status=M.FLAG if g["sure"] else M.SITE, rank=M.STRUCTURE, crop=shots([g]),
                            detail=[("Drawn on", f"the sleeve plans of {floors_words(fl)}, as {KIND_WORDS.get(top['system'], top['system'] or 'an opening')}")]
                            + ([("Less certain", f"{floors_words(less)}: check on site, the line-up there is not proven or something is drawn there that the app could not read")] if less else [])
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
        rows = [f"{size(g['top'])} {KIND_WORDS.get(g['top']['system'], '')}".strip() + (f" near the {g['name']}" if g["name"] else "") + f" ({floors_words([r['floor'] for r in g['rows']])})"
                for g in gs]
        end = FLAG_WORDS if sure else SITE_WORDS + "the structural plan draws something there that the app could not read, or the line-up is not proven."
        what = "opening" if any(not g["top"]["round"] for g in gs) else "hole"
        items.append(M.item(kind=kind, key=("rest", sure), track=t, floors=fl, sheets=sheets(gs), rank=M.STRUCTURE if own == [] else M.OTHER,
                            title=f"{n}{' more' if own else ''} floor {what}{'s' if n != 1 else ''} over {lim:g} in {'are' if n != 1 else 'is'} not on the structural plans",
                            place=f"{len(first)} place{'s' if len(first) != 1 else ''} marked on the picture of the {b.floors[show].key if show == 'roof' else ordinal(show)}",
                            story=[f"The sleeve plans leave {'these openings' if n != 1 else 'this opening'} in the slabs, and the structural plans draw none there.", f"{why2} {end}"],
                            status=M.FLAG if sure else M.SITE, crop=shots(first), detail=[("Openings", "; ".join(rows)),
                            ("In the picture", "The openings of the sleeve plan are drawn in magenta on the structural plan.")]))
    return items, lines


# ── 2. structural openings with nothing drawn at them ───────────────────────────────────────────────────

def openings_without_shaft(b: Building) -> Tuple[List[dict], List[dict]]:
    kind, items, lines, t = "openings_without_shaft", [], [], b.track
    from lib.plan_clash import floors_words
    fs = [f for f in b.floors.values() if f.openings]
    if not fs:
        return [], []
    if b.ctx.open_page is None:
        return [], [M.not_compared(kind, track=t, what="Structural floor openings against the shafts on the floor plans", why="the plans could not be opened")]
    shows = shown_slab([f.key for f in b.floors.values() if f.solids], b.order)
    lacking, clouds, done, used, not_done = [], [], [], [], defaultdict(list)
    for f in sorted(fs, key=lambda f: floor_rank(f.key)):
        i = b.order.index(f.key)
        up = b.adjacent(f.key, 1)
        down = b.adjacent(f.key, -1)
        lowest = i == 0
        # (rooms the slab lies between) for each reading of "which slab"
        reads = {"own": [[f.key, down]], "above": [[f.key, up]]}.get(shows or "", [[f.key, down], [f.key, up]])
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
                state[g] = None if plan is None else dict(what_is_drawn(plan, fl.pt(poly), fl.ppi), _poly=poly)
            bad = []
            for r in reads:
                gone = [g for g in r if g and state[g] is not None and not any(v for k_, v in state[g].items() if k_ not in ("_poly", "down"))]
                bad.append(gone)
            for g in {x for r in reads for x in r if x and state[x] is None}:
                not_done[g].append(f.key)
            here = {"floor": f.key, "system": None, "c": c, "poly": o["poly"], "sides": sides, "gone": bad[0] if bad else []}
            if all(bad):
                gone = max(bad, key=len) if shows else [g for g in {x for r in bad for x in r} if g == f.key] or sorted({x for r in bad for x in r}, key=floor_rank)
                here["gone"] = sorted(set(gone), key=floor_rank)
                here["at"] = {g: state[g]["_poly"] for g in here["gone"]}
                lacking.append(here)
            elif lowest and shows == "own" and state.get(f.key) and not state[f.key]["elevator"] and state[f.key]["stair"]:
                # the lowest slab of the set: a stair that starts on it needs no opening, unless a floor below exists that nobody drew
                if state[f.key]["down"] or b.lower_named:
                    lines.append(M.not_compared(kind, track=t, what=f"The stair opening in the slab of the {ordinal(f.key)}", page_id=f.a.get("page_id"), sheet=f.a.get("sheet_number"),
                                                why="the stairs go down here, or a sheet names a floor below, and no plan of that floor was read"))
                else:
                    lacking.append(dict(here, gone=[], lowest=True, at={f.key: o["poly"]}))
        done.append(f.key)
        used += [f.s_sheet.get("page_id"), f.a.get("page_id")]
    lines.append(M.compared(kind, track=t, text=f"structural floor openings against the shafts, stairs, elevators and walls on the floor plans, {floors_words(done)}", page_ids=[p for p in used if p]))
    for g, fl in not_done.items():
        lines.append(M.not_compared(kind, track=t, what=f"Openings in the slab of {floors_words(sorted(set(fl), key=floor_rank))} against the plan of the {ordinal(g)}",
                                    why="that plan could not be read or lined up"))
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
        proven = bool(f.s_err is not None and f.s_err <= 3.0)
        if low:
            title = "Stair opening in the lowest floor slab"
            story = [f"{M._no(f.s_sheet.get('sheet_number'))} leaves a {size(top)} opening in {slab} under the stairs. No floor below is drawn, and {a_no} starts the stairs here.",
                     "Ask the engineer whether this slab is solid. " + FLAG_WORDS]
        else:
            others = " and ".join(f"the {ordinal(x)} plan ({M._no(b.floors[x].a.get('sheet_number'))})" for x in top["gone"])
            title = f"Floor opening {size(top)} with no shaft drawn at it"
            story = [f"{M._no(f.s_sheet.get('sheet_number'))} leaves this opening in {slab if shows == 'own' else 'the slab'}. On {others} no shaft, stair, elevator or opening is found there.",
                     "Ask the engineer and the architect whether it stays. " + (FLAG_WORDS if proven else SITE_WORDS + "the line-up of the two plans is not proven.")]
        cl = any((r["floor"], round(r["c"][0]), round(r["c"][1])) in cloud_at for r in g)
        det = [("Change cloud", f"{M._no(f.s_sheet.get('sheet_number'))} draws a change cloud round this opening: it may not be final.")] if cl else []
        items.append(M.item(kind=kind, key=(f.a.get("page_id"), round(top["c"][0] / 12), round(top["c"][1] / 12), "low" if low else "none"), track=t, floors=fl,
                            sheets=[f.s_sheet.get("sheet_number"), at.a.get("sheet_number")], title=title, place=_place(name),
                            story=story, status=M.FLAG if proven else M.SITE, rank=M.STRUCTURE,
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


def _joined(runs: Sequence[Tuple[str, List[Tuple[float, float]]]], p, q) -> bool:
    """Whether drawn sideways pipe, piece touching piece, leads from near `p` to near `q` (inches, one plan)."""
    def d(pt, pts):
        return float(_edge_dist(np.array(list(pts) + list(pts)[::-1]), np.array([pt]))[0]) if len(pts) > 1 else math.dist(pt, pts[0])
    todo = [i for i, (_s, r) in enumerate(runs) if r and d(p, r) <= RUN_REACH_IN]
    seen = set(todo)
    while todo:
        i = todo.pop()
        if d(q, runs[i][1]) <= RUN_REACH_IN:
            return True
        for j, (_s, r) in enumerate(runs):
            if j not in seen and r and min(min(d(e, runs[i][1]) for e in (r[0], r[-1])), min(d(e, r) for e in (runs[i][1][0], runs[i][1][-1]))) <= 2.0:
                seen.add(j)
                todo.append(j)
    return False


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


def holes_floor_to_floor(b: Building) -> Tuple[List[dict], List[dict]]:
    kind, items, lines, t = "holes_floor_to_floor", [], [], b.track
    fs = sorted([f for f in b.floors.values() if f.holes], key=lambda f: floor_rank(f.key))
    if len(fs) < 2:
        return [], []
    done, used, unread = [], [], 0
    for lo, hi in zip(fs, fs[1:]):
        words = f"Holes of the {_sleeve_words(hi)} against the {_sleeve_words(lo)}"
        if b.adjacent(lo.key, 1) != hi.key:
            lines.append(M.not_compared(kind, track=t, what=words, why="a floor between them has no sleeve plan the app could use"))
            continue
        s = b.shift(lo.key, hi.key, sleeves=True)
        if s is None:
            lines.append(M.not_compared(kind, track=t, what=words, why="the two plans share too few columns and walls to prove how they line up"))
            continue
        lim = MOVE_IN + s["err"]
        used += [lo.sl_sheet.get("page_id"), hi.sl_sheet.get("page_id")]
        done.append((lo.key, hi.key))
        off = []
        for h in hi.holes:
            if h["system"] not in PIPE_KINDS:
                unread += h["system"] is None
                continue
            # a drain that has no fixture above it goes on up as a vent: a vent hole may stand over a drain hole
            d, o = _nearest(h, lo.holes, s["dx"], s["dy"], (h["system"], "sanitary") if h["system"] == "vent" else (h["system"],))
            if d <= lim:
                continue
            here = (h["c"][0] - s["dx"], h["c"][1] - s["dy"])                # the upper hole on the lower floor's plan
            if any(math.dist(here, q["c"]) <= DUCT_REACH_IN and _joined(lo.runs, here, q["c"]) for q in lo.holes if q["system"] == h["system"]):
                continue
            off.append(dict(h, away=d, to=o))
        d_lo = [o for o in lo.holes if o["system"] == "duct openings" and _nearest({"c": (o["c"][0] + 2 * s["dx"], o["c"][1] + 2 * s["dy"])}, hi.holes, s["dx"], s["dy"], ("duct openings",))[0] > lim
                and not any(_overlap(o["poly"] + (s["dx"], s["dy"]), q["poly"]) for q in hi.holes if q["system"] == "duct openings")]
        for h in hi.holes:
            if h["system"] != "duct openings" or any(_overlap(o["poly"] + (s["dx"], s["dy"]), h["poly"]) for o in lo.holes if o["system"] == "duct openings"):
                continue
            d, o = _nearest(h, d_lo, s["dx"], s["dy"], ("duct openings",))
            if lim < d <= DUCT_REACH_IN:
                off.append(dict(h, away=d, to=o))
        groups = _clusters(off, GROUP_IN)
        own = [g for g in groups if len(g) >= OWN_GROUP]
        rest = [h for g in groups if len(g) < OWN_GROUP for h in g]
        plan = b.page(hi.a, "arch") if groups else None
        low_txt = "the roof" if hi.key == "roof" else f"floor {hi.key}"
        # what stands on the floor below, on the upper floor's plan: the holes no hole of their kind continues
        under = [o for o in lo.holes if (o["system"] in PIPE_KINDS or o["system"] == "duct openings")
                 and _nearest({"c": (o["c"][0] + s["dx"], o["c"][1] + s["dy"])}, hi.holes, 0.0, 0.0,
                              (o["system"], "vent") if o["system"] == "sanitary" else (o["system"],))[0] > lim]
        for g, small in [(g, False) for g in own] + ([(rest, True)] if rest else []):
            n = len(g)
            bx = _box(np.vstack([h["poly"] for h in g]))
            near = [h for h in hi.holes if bx[0] - 12 <= h["c"][0] <= bx[2] + 12 and bx[1] - 12 <= h["c"][1] <= bx[3] + 12
                    and (h["system"] in PIPE_KINDS or h["system"] == "duct openings")]
            kinds: Dict[str, int] = defaultdict(int)
            for h in g:
                kinds[h["system"]] += 1
            far = [h["away"] for h in g if math.isfinite(h["away"])]
            nowhere = n - len(far)
            c = _mid(np.vstack([h["poly"] for h in g]))
            it, their = ("it", "its") if n == 1 else ("them", "their")
            say = (f"This hole on the {_sleeve_words(hi)} has" if n == 1 else f"{n} holes on the {_sleeve_words(hi)} have" if small
                   else f"{n} of the {len(near)} holes here on the {_sleeve_words(hi)} have") + f" no hole of {their} kind under {it} on the {_sleeve_words(lo)}."
            if far:
                say += f" The nearest {'is' if n == 1 else 'are'} {_between(min(far), max(far))} away."
            sh = ", ".join(sorted(set(lo.p_sheets)))
            runs = (f"No sideways pipe that joins them was read on {sh}." if lo.runs
                    else f"The app read no sideways pipe at all on {sh}: look there for one." if sh
                    else f"The {ordinal(lo.key)} plumbing plan was not read, so a sideways pipe there would not be seen.")
            marks = [[*(np.array(h["c"]) * hi.ppi), max(h["sides"][1] / 2, 3.0) * hi.ppi + 3.0] for h in g]
            x0, y0, x1, y1 = bx
            below = [o for o in under if any(math.dist((o["c"][0] + s["dx"], o["c"][1] + s["dy"]), h["c"]) <= 60.0 for h in g)]
            rings = [(np.vstack([o["poly"], o["poly"][:1]]) + (s["dx"], s["dy"])) * hi.ppi for o in below]
            pb = _box(np.vstack([np.array([m[:2] for m in marks])] + rings))
            what = "pipe and duct holes" if "duct openings" in kinds and len(kinds) > 1 else "duct openings" if "duct openings" in kinds else "pipe holes"
            title = (f"A {what[:-1]} does not line up from floor {lo.key} to {low_txt}" if n == 1
                     else f"{n}{' more' if small and own else ''} {what} do not line up from floor {lo.key} to {low_txt}")
            items.append(M.item(kind=kind, key=(hi.a.get("page_id"), lo.key, "rest") if small else (hi.a.get("page_id"), lo.key, round(c[0] / 24), round(c[1] / 24)),
                                track=t, floors=[lo.key, hi.key], sheets=[_sleeve_words(lo), _sleeve_words(hi), hi.a.get("sheet_number")], title=title,
                                place=_place(place_name(plan, (c[0] * hi.ppi, c[1] * hi.ppi), hi.ppi)) if n == 1 or not small else f"{n} places marked on the picture",
                                story=[say, f"{runs} {FLAG_WORDS}"], status=M.FLAG,
                                # under a roof pipes are often turned to one place: it is asked, after the floors where a fixture depends on it
                                rank=M.OTHER if hi.key == "roof" or small else M.FIXTURE,
                                crop=_shot(hi.a, pb, marks=marks, runs=rings),
                                detail=[("Kinds", ", ".join(f"{v} {KIND_WORDS.get(k_, k_)}" for k_, v in sorted(kinds.items(), key=lambda kv: -kv[1])))]
                                + ([("No hole of the kind at all", f"{nowhere} on the floor below")] if nowhere else [])
                                + [("In the picture", f"Magenta rings: the holes of the {_sleeve_words(hi)}. Blue outlines: holes of the {_sleeve_words(lo)} that do not go on up.")]))
    if done:
        lines.append(M.compared(kind, track=t, text="each pipe hole with the holes of its kind on the next floor down, floor " + ", ".join(f"{b_} to {a_}" for a_, b_ in done)
                                + f" (a move over {MOVE_IN:g} in is listed)", page_ids=[p for p in used if p]))
        if unread:
            lines.append(M.not_compared(kind, track=t, what=f"{unread} hole{'s' if unread != 1 else ''} from floor to floor", why="the sleeve plan's legend does not say what goes through them"))
    return items, lines


def _overlap(p, q) -> bool:
    a, b_ = _box(p), _box(q)
    return min(a[2], b_[2]) > max(a[0], b_[0]) and min(a[3], b_[3]) > max(a[1], b_[1])


# ── the hook ────────────────────────────────────────────────────────────────────────────────────────────

CHECKS = (("big_openings", big_openings, "Big floor openings"), ("openings_without_shaft", openings_without_shaft, "Structural floor openings against shafts"),
          ("holes_floor_to_floor", holes_floor_to_floor, "Holes from floor to floor"))


def clash_more(ctx: M.Ctx) -> Dict[str, List[dict]]:
    items: List[dict] = []
    lines: List[dict] = []
    tracks = sorted({r.get("track") for k in ("structure", "sleeves") for r in ctx.gated.get(k) or []}, key=str)
    for t in tracks:
        b = Building(ctx, t)
        for kind, check, words in CHECKS:
            try:
                got, said = check(b)
            except Exception as e:                      # one check that fails never takes the others with it, and is named
                logger.exception("holes: %s failed: %r", kind, e)
                got, said = [], [M.not_compared(kind, track=t, what=words, why=f"this check failed ({type(e).__name__})")]
            items += got
            lines += said
    return {"items": items, "lines": lines}


__all__ = ["clash_more", "Building", "Floor", "shown_slab", "shift_between", "read_floors", "big_openings", "openings_without_shaft", "holes_floor_to_floor",
           "what_is_drawn", "cloud_round", "drawn_at", "ft_in"]
