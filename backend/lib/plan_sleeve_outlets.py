"""THE OUTLETS OF THE FIXTURES: the holes a floor's toilets, tubs, showers and floor drains need through its slab.

A list of its own ("outlets", numbered F-1, F-2 ..), never mixed into the pipes. An outlet stands only on what the job's own plans draw, in this order:
  1. the pipe end the plumbing plan draws at the fixture;
  2. the drain mark drawn in the fixture (a tub, a shower, a floor drain);
  3. a toilet: the point on the bowl's middle line 12 in from the wall drawn behind it. That one always says so and asks to be confirmed.
A fixture with none of these is listed with the reason. A lavatory, a sink and a washer drain into the wall: no hole, and the notes say so. A toilet drawn
without a tank may hang on the wall: a person is asked. The lowest slab lies on the ground, as far as the plans show: no hole there.

    look(page, ppi, strokes) -> what one page draws (the only step that needs the page), in the page's own points
    claim(S, floor, frame, ppi, ends) -> the pipe ends without a tag that are no fixture's outlet
    rows(S, floor, ...) -> {"outlets", "outlets_not_placed", "outlet_notes", "outlet_counts", "questions"}

Pure but for `look`: plain data in and out, the same answer for the same input."""
from __future__ import annotations

import hashlib
import math
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_holes as H
from lib import plan_grid_lines as G
from lib import plan_sleeve_looks as LK
from lib import plan_sleeve_numbers as NO
from lib import plan_sleeve_said as SD
from lib import plan_sleeve_sizes as Z
from lib.plan_lineup import scale_of
from lib.plan_stacks import to_arch

#: a floor-mounted toilet's outlet stands this far from the finished wall behind it, as a rule (inches)
ROUGH_IN = 12.0
#: two marks of one kind nearer than this are one fixture: two could not stand there (inches)
ONE = {"toilet": 14.0, "tub": 20.0, "shower": 14.0, "floor drain": 12.0}
#: two sheets that draw one outlet farther apart than this do not agree on its place
APART_IN = 2.0
#: a pipe end belongs to a toilet up to this far off its middle line, and to a tub or shower up to this far from its drain mark
END_OFF, END_DRAIN = 5.0, 6.0
#: a pipe end farther than this from the usual rough-in is said
ROUGH_OFF = 1.5
#: a tag names the fixture of its kind that stands within this (inches)
TAG_REACH = 60.0
#: a floor drain's mark stands within this of its tag, and is this wide (inches)
FD_REACH, FD_WIDE = 30.0, (2.0, 9.6)
#: a basin without a tag is a tub only with a toilet within this (inches)
SAME_ROOM = 120.0
#: what stands farther than this outside the walls and columns is no part of the plan (inches)
MARGIN = 120.0
#: floors that lie on the ground by their name
_LOW = ("subcellar", "sub_cellar", "cellar", "basement")

CONFIRM_ROUGH = "place by the usual 12 in rough-in, confirm with the fixture's sheet"
CONFIRM_SIZE = "the opening for a toilet varies with the fixture and the way it is set: the plumber confirms it"
CONFIRM_TUB = "the opening for a tub usually runs from the drain toward the end wall, for the trap and the overflow, and varies with the tub: the plumber confirms its place and size"
LEGEND = "outlet of a fixture: place and size to confirm by the plumber"
_ORDER = {"toilet": 0, "tub": 1, "shower": 2, "floor drain": 3}


def feet(v: float) -> str:
    from lib.plan_sleeve_places import feet as f
    return f(v)


# ── the pages ───────────────────────────────────────────────────────────────

def look(page, ppi: float, strokes: bool) -> Dict[str, Any]:
    """What one page draws of fixtures, small enough to keep. `strokes`: whether lettering drawn in strokes is read too (the plumbing sheets)."""
    from lib import plan_fixture_shapes as F, plan_fixture_tags as T
    got = F.read(page.drawings, ppi)
    said = T.read(page.drawings if strokes else (), page.directed_word_boxes)
    at = [t["at"] for t in said["tags"] if t["kind"] == "floor drain"]
    rings = [r for r in got.pop("rings") if FD_WIDE[0] * ppi <= r[2] <= FD_WIDE[1] * ppi and any(math.dist(r[:2], a) <= FD_REACH * ppi for a in at)]
    return _short({"ppi": ppi, **got, "rings": rings, **said})


def _short(v):
    if isinstance(v, dict):
        return {k: _short(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_short(x) for x in v]
    return round(v, 5) if isinstance(v, float) else v


def look_into(out: Dict[str, Any], pid: str, page, ppi: Optional[float], strokes: bool) -> None:
    """`look` for the reading: kept in out["fixtures"]. A page that cannot be read is kept with the reason, never as a page without fixtures."""
    if not ppi:
        return
    try:
        out.setdefault("fixtures", {})[pid] = look(page, ppi, strokes)
    except Exception as e:                                          # one page never sinks the drawing
        out.setdefault("fixtures", {})[pid] = {"ppi": ppi, "error": repr(e)[:200]}


def look_again(S, out: Dict[str, Any], refs: Dict[str, dict], open_page) -> None:
    """The architect's plans and the plumbing sheets whose scale became known, or changed, after they were first opened."""
    for pid, ppi, strokes in wanted(S, out["scales"]):
        have = (out.get("fixtures") or {}).get(pid)
        if have and abs(have["ppi"] - ppi) <= 1e-3 * ppi:
            continue
        try:
            page = open_page(refs.get(pid) or {"page_id": pid})
        except Exception as e:
            out.setdefault("fixtures", {})[pid] = {"ppi": ppi, "error": repr(e)[:200]}
            continue
        try:
            look_into(out, pid, page, ppi, strokes)
        finally:
            try:
                page.close()
            except Exception:
                pass


def wanted(S, scales: Dict[str, float]) -> List[Tuple[str, float, bool]]:
    """[(page id, points per real inch, whether it is a plumbing sheet)]: the pages fixtures are read from."""
    got: Dict[str, Tuple[str, float, bool]] = {}
    for f in S.sheets:
        for pid, sh in S.sheets[f].items():
            a, reg = str(sh["a_page"] or ""), sh["reg"] or {}
            if not scales.get(a):
                continue
            got.setdefault(a, (a, float(scales[a]), False))
            if reg.get("usable"):
                got[str(pid)] = (str(pid), float(scales[a]) / scale_of(reg), True)
    return sorted(got.values())


# ── one floor's fixtures ────────────────────────────────────────────────────

class _Fixture:
    __slots__ = ("kind", "seen", "tag", "end", "at", "sheet", "basis", "how", "doubt", "why", "ask", "asked", "settled")

    def __init__(self, kind: str):
        self.kind, self.seen, self.tag, self.end, self.at, self.sheet, self.basis, self.how, self.doubt, self.why, self.ask = kind, [], None, None, None, None, None, None, [], None, None
        self.asked: Optional[str] = None                              # the question a person looked at and could not tell
        self.settled = False

    @property
    def mid(self) -> Tuple[float, float]:
        return self.seen[0]["at"]


class _Floor:
    """What the sheets of one floor draw, on the architect's plan."""

    def __init__(self, S, floor: str, frame: str, ppi: float):
        self.S, self.floor, self.frame, self.ppi = S, floor, frame, ppi
        self.lowest = floor == S.storeys[0]
        held = getattr(S, "fixtures", None)
        self.read_ = held is not None
        held = held or {}
        self.notes: List[str] = []
        self.box = self._box()
        self.views: List[Dict[str, Any]] = []
        for pid, sh in sorted(S.sheets[floor].items(), key=lambda kv: str(kv[1]["sheet"])):
            g, reg = held.get(str(pid)), sh["reg"] or {}
            if sh["a_page"] != frame or sh["why_not"] or not reg.get("usable") or reg.get("turned"):
                continue                                            # the drawing already says that this sheet was not used
            self._view(g, sh["sheet"], lambda x, y, reg=reg: to_arch(x, y, reg), scale_of(reg), True)
        a = S.pages.get(frame) or {}
        self._view(held.get(str(frame)), a.get("sheet_number") or "the architect's plan", lambda x, y: (x, y), 1.0, False)
        self.fixtures = self._merged()
        self._tagged()

    def _box(self) -> Optional[Tuple[float, float, float, float]]:
        ps = [q for r in self.S.members.get(self.floor, ()) if r.get("polygon_a") and r.get("placement") == "placed" for q in r["polygon_a"]]
        if len(ps) < 24:
            return None
        P, m = np.array(ps, float), MARGIN * self.ppi
        return P[:, 0].min() - m, P[:, 1].min() - m, P[:, 0].max() + m, P[:, 1].max() + m

    def _in(self, p) -> bool:
        b = self.box
        return b is None or b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]

    def _view(self, g: Optional[dict], sheet: str, to, k: float, plumbing: bool) -> None:
        if g is None:
            if self.read_:
                self.notes.append(f"{sheet} was not looked at for fixtures: its scale or its page could not be read.")
            return
        if g.get("error"):
            self.notes.append(f"The fixtures of {sheet} could not be read, so what only that sheet shows is missing here.")
            return
        put = lambda p: None if p is None else tuple(float(v) for v in to(*p))
        v: Dict[str, Any] = {"sheet": sheet, "plumbing": plumbing, "sizes": g["sizes"], "hung": g["hung"], "rings": [(*put(r[:2]), r[2] * k) for r in g["rings"]],
                             "drain_marks": [(*put(r[:2]), r[2] * k) for r in g.get("drain_marks") or () if self._in(put(r[:2]))],
                             "tags": [dict(t, at=put(t["at"]), high=t["high"] * k) for t in g["tags"] if self._in(put(t["at"]))]}
        for kind, name in (("toilet", "toilets"), ("tub", "tubs"), ("shower", "showers")):
            v[kind] = [dict(x, at=put(x["at"]), sheet=sheet, plumbing=plumbing, sheet_at=x["at"], **({"drain": put(x.get("drain"))} if kind != "toilet" else {})) for x in g[name] if self._in(put(x["at"]))]
        inside = lambda t, x: _inside(t["at"], x, self.ppi)
        tags = [t for t in v["tags"] if t["kind"] == "tub"]
        near = lambda x: any(math.dist(x["at"], t["at"]) <= SAME_ROOM * self.ppi for t in v["toilet"])
        v["tub"] = [x for x in v["tub"] if any(inside(t, x) for t in tags) or (x["round"] or x["nested"]) and near(x) and (x["drain"] or x["drains"] or x["round"] and not tags)]      # a counter with a sink in it has square corners and nothing round it
        v["shower"] = [x for x in v["shower"] if all(math.dist(x["at"], b["at"]) > ONE["tub"] * self.ppi for b in v["tub"])]
        self.views.append(v)

    def _merged(self) -> List[_Fixture]:
        """Each fixture once, with every sheet that draws it. The nearest pairs first: a neighbour's place is never taken."""
        out: List[_Fixture] = []
        for v in self.views:
            for kind in ("toilet", "tub", "shower"):
                old = [f for f in out if f.kind == kind]
                pairs = sorted((math.dist(x["at"], f.mid), i, j) for i, x in enumerate(v[kind]) for j, f in enumerate(old) if math.dist(x["at"], f.mid) <= ONE[kind] * self.ppi)
                used_x, used_f = set(), set()
                for _d, i, j in pairs:
                    if i not in used_x and j not in used_f:
                        used_x.add(i)
                        used_f.add(j)
                        old[j].seen.append(v[kind][i])
                for i, x in enumerate(v[kind]):
                    if i not in used_x:
                        f = _Fixture(kind)
                        f.seen.append(x)
                        out.append(f)
        out.sort(key=lambda f: (_ORDER[f.kind], f.mid))
        return out

    def _tagged(self) -> None:
        """Which tag names which fixture, sheet by sheet, one to one; `lone`: the tags near which no fixture was read."""
        self.lone: List[Dict[str, Any]] = []
        for v in self.views:
            named: set = set()
            left: List[dict] = []
            for kind in ("toilet", "tub", "shower"):
                tags = [t for t in v["tags"] if t["kind"] == kind]
                fx = [j for j, f in enumerate(self.fixtures) if f.kind == kind]
                got = self._pairs(tags, fx, TAG_REACH)
                named |= set(got.values())
                for i, j in got.items():
                    self.fixtures[j].tag = self.fixtures[j].tag or tags[i]
                left += [t for i, t in enumerate(tags) if i not in got]
            # a tag beside a fixture of another kind that has none of its own on this sheet: the sheet names it wrong, or its shape was read wrong
            got = self._pairs(left, [j for j in range(len(self.fixtures)) if j not in named], TAG_REACH)
            for i, j in got.items():
                self.fixtures[j].doubt.append(f"{v['sheet']} tags it {_tag_text(left[i])}, and it is drawn as a {self.fixtures[j].kind}")
            if v["plumbing"]:                                       # on an architect's plan the letters WC are a room's name
                for t in (t for i, t in enumerate(left) if i not in got):
                    if all(o["kind"] != t["kind"] or o["sheet"] == v["sheet"] or math.dist(o["at"], t["at"]) > TAG_REACH / 2 * self.ppi for o in self.lone):
                        self.lone.append(dict(t, sheet=v["sheet"]))

    def _pairs(self, tags: Sequence[dict], fx: Sequence[int], reach: float) -> Dict[int, int]:
        """{index of the tag: index of the fixture}: the nearest pairs first, one to one."""
        out: Dict[int, int] = {}
        for d, i, j in sorted((math.dist(t["at"], self.fixtures[j].mid), i, j) for i, t in enumerate(tags) for j in fx):
            if d <= reach * self.ppi and i not in out and j not in out.values():
                out[i] = j
        return out

    # ── the pipe ends ───────────────────────────────────────────────────────
    def take(self, ends: List[Any]) -> List[Any]:
        """The ends that are no fixture's outlet; each fixture keeps its own (`end`)."""
        pairs = []
        for i, m in enumerate(ends):
            if m.service not in (None, "sanitary"):
                continue
            for j, f in enumerate(self.fixtures):
                d = min((x for x in (_off(m.at, s, f.kind, self.ppi) for s in f.seen) if x is not None), default=None)
                if d is not None:
                    pairs.append((d, i, j))
        mine: Dict[int, int] = {}
        for _d, i, j in sorted(pairs):
            if i not in mine and self.fixtures[j].end is None:
                mine[i] = j
                self.fixtures[j].end = ends[i]
        return [m for i, m in enumerate(ends) if i not in mine]


def _inside(p, x: dict, ppi: float, more: float = 3.0) -> bool:
    """Whether a place lies in a tub's or a shower's outline."""
    d = np.subtract(p, x["at"]) / ppi
    if "axis" not in x:
        return bool(np.abs(d).max() <= max(x["size_in"]) / 2 + more)
    u = np.array(x["axis"])
    return bool(abs(d @ u) <= x["size_in"][0] / 2 + more and abs(d @ np.array([-u[1], u[0]])) <= x["size_in"][1] / 2 + more)


def _off(at, x: dict, kind: str, ppi: float) -> Optional[float]:
    """How far a pipe end stands from where the fixture's outlet would be (inches); None when it is not the fixture's."""
    if kind == "toilet":
        d = np.subtract(at, x["at"]) / ppi
        u = np.array(x["back"])
        a, b = float(d @ u), float(d @ np.array([-u[1], u[0]]))
        wall = x["wall_in"] if x["wall_in"] is not None else x["tank_in"]
        if wall is None or abs(b) > END_OFF or not -4.0 <= a <= wall - 3.0:
            return None
        return math.hypot(a - (wall - ROUGH_IN), b)
    if not _inside(at, x, ppi, 0.0):
        return None
    if x.get("drain"):
        d = math.dist(at, x["drain"]) / ppi
        return d if d <= END_DRAIN else None
    if kind == "tub":                                               # at one of its ends, near its middle line
        d, u = np.subtract(at, x["at"]) / ppi, np.array(x["axis"])
        off = abs(float(d @ np.array([-u[1], u[0]])))
        return off if off <= END_OFF and x["size_in"][0] / 2 - abs(float(d @ u)) <= 18.0 else None
    return math.dist(at, x["at"]) / ppi


def claim(S, floor: str, frame: str, ppi: float, ends: List[Any]) -> List[Any]:
    """The pipe ends without a tag that no fixture of this floor owns. On the lowest slab none is taken: no outlet is drawn there."""
    if getattr(S, "fixtures", None) is None:
        return ends
    F = _Floor(S, floor, frame, ppi)
    S.fixture_floors[floor] = F
    return ends if on_ground(S, floor) is not False else F.take(ends)


def on_ground(S, floor: str) -> Optional[bool]:
    """Whether the slab lies on the ground: by its name, or the lowest the plans draw unless a person said there is a space below it. None: not known, taken
    as on the ground."""
    if floor != S.storeys[0]:
        return False
    if str(floor).lower() in _LOW:
        return True
    a = str((S.answers or {}).get("under:" + floor) or "").lower()
    return False if a == "yes" else True if a == "no" else None


# ── where each one's outlet is ─────────────────────────────────────────────

def _place(f: _Fixture, F: _Floor) -> None:
    """Sets the outlet's place with how it is known, or why there is none."""
    ppi = F.ppi
    said_ = SD.of(F.S.answers, "hung:" + F.floor, [_spot(f, F.floor)], ppi)[0] if f.kind == "toilet" and f.end is None else None
    hung = said_[0] if said_ else ""
    f.asked = said_[1] if hung == SD.NOT_SURE else None
    walls = [(x, x["wall_in"]) for x in f.seen if f.kind == "toilet" and x["wall_in"] is not None]
    rough = [(x["sheet"], tuple(np.add(x["at"], np.array(x["back"]) * (w - ROUGH_IN) * ppi))) for x, w in walls]
    drains = [(x["sheet"], x["drain"]) for x in f.seen if x.get("drain")]
    marks = rough if f.kind == "toilet" else drains
    # the place most of the sheets agree on; the plumbing sheets come first
    marks = sorted(marks, key=lambda m: -sum(math.dist(m[1], q[1]) <= APART_IN * ppi for q in marks))
    if f.end is not None:
        f.at, f.sheet, f.basis = tuple(f.end.at), f.end.sheet, "pipe_end"
        f.how = f"{f.end.sheet} draws a pipe end at the {f.kind}"
        for sheet, p in marks[:1]:
            d = math.dist(p, f.at) / ppi
            if f.kind == "toilet" and d > ROUGH_OFF:
                f.doubt.append(f"it stands {feet(d)} from the usual 12 in rough-in")
            elif f.kind != "toilet" and d > APART_IN:
                f.doubt.append(f"it stands {feet(d)} from the drain mark {sheet} draws in the {f.kind}")
        return
    if f.kind == "toilet":
        if not any(x["tank"] for x in f.seen) and hung != "no":
            f.why = "a person said that the toilets drawn without a tank hang on the wall: the outlet goes into the wall" if hung == "yes" else \
                "it is drawn without a tank: it may hang on the wall, and then its outlet goes into the wall. A question asks"
            f.ask, f.settled = hung != "yes", hung == "yes"
            return
        if not rough:
            f.why = f"no wall is drawn behind the toilet where it could be read on {_and(sorted({x['sheet'] for x in f.seen}))}, and no pipe end at it"
            return
        f.basis, f.how = "rough_in", "on the bowl's middle line, 12 in from the wall drawn behind it: the usual rough-in, no pipe end is drawn"
    else:
        many = [x["sheet"] for x in f.seen if x.get("drains", 1) > 1]
        if not drains:
            f.why = f"{many[0]} draws more than one circle in the {f.kind} where a drain could be: which one is the drain, the drawing does not say" if many else \
                f"no drain mark is drawn in the {f.kind} on {_and(sorted({x['sheet'] for x in f.seen}))}, and no pipe end at it: " + (
                    "a tub as a rule drains at the end where its faucet is, and the app does not read which end that is" if f.kind == "tub" else "where in it the drain is, the app could not read")
            return
        f.basis, f.how = "drain_mark", f"the drain mark drawn in the {f.kind} on {drains[0][0]}"
    f.sheet, f.at = marks[0][0], tuple(float(v) for v in marks[0][1])
    for sheet, p in marks[1:]:
        d = math.dist(p, f.at) / ppi
        if d > APART_IN:
            f.doubt.append(f"{sheet} puts it {feet(d)} from here: the plans do not agree")
            break


def _and(names: Sequence[str]) -> str:
    names = [str(n) for n in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _compared(F: _Floor) -> None:
    """A fixture that only one of the two trades' plans draws is said. One that only the architect draws is not put on this drawing: the plumbing plan is what
    the pipes follow."""
    p = [v for v in F.views if v["plumbing"]]
    a = [v for v in F.views if not v["plumbing"]]
    drawn = lambda vs: any(v[k] for v in vs for k in ("toilet", "tub", "shower"))
    if not p or not a or not drawn(p) or not drawn(a):
        if drawn(a) and p:
            F.notes.append(f"No plumbing sheet of this floor draws a toilet, a tub or a shower that could be read: they are taken from {a[0]['sheet']}.")
        elif drawn(p) and a:
            F.notes.append(f"No toilet, tub or shower could be read on {a[0]['sheet']}: the fixtures are placed by the plumbing sheets alone.")
        return
    for f in F.fixtures:
        by_p, by_a = [x for x in f.seen if x["plumbing"]], [x for x in f.seen if not x["plumbing"]]
        if by_p and by_a:
            continue
        other = [g for g in F.fixtures if g.kind == f.kind and g is not f and bool([x for x in g.seen if x["plumbing"]]) != bool(by_p) and bool([x for x in g.seen if not x["plumbing"]]) != bool(by_a)]
        d = min((math.dist(f.mid, g.mid) for g in other), default=None)
        near = f"; the nearest one drawn there and not here is {feet(d / F.ppi)} away" if d is not None and d <= 2 * SAME_ROOM * F.ppi else ""
        if by_p:
            f.doubt.append(f"{by_p[0]['sheet']} draws this {f.kind} here and {a[0]['sheet']} does not" + near)
        elif f.at is not None:
            f.at, f.why = None, f"{by_a[0]['sheet']} draws a {f.kind} here and {_and([v['sheet'] for v in p])} {'do' if len(p) > 1 else 'does'} not{near}: which plan holds, a person decides"
            f.ask = False


def _floor_drains(F: _Floor, sleeves: Sequence[dict]) -> Tuple[List[_Fixture], List[dict], List[_Fixture]]:
    """(the floor drains a sheet marks with a tag drawn in strokes, the tags whose mark is not known, the marks without a tag). Those printed as words are
    pipes of the drawing already."""
    ppi = F.ppi
    out: List[_Fixture] = []
    lost: List[dict] = []
    bare: List[_Fixture] = []
    have = [s["at_pt"] for s in sleeves if "drain" in str(s["service"])]
    pipes = [m.at for m in F.S.marks.get(F.floor, ()) if m.page == F.frame]
    near = lambda p, ps, d: any(math.dist(p, q) <= d * ppi for q in ps)

    def made(p, v, t, how):
        f = _Fixture("floor drain")
        f.seen, f.tag, f.at, f.sheet, f.basis, f.how = [{"at": tuple(p[:2]), "sheet": v["sheet"], "plumbing": v["plumbing"]}], t, tuple(p[:2]), v["sheet"], "drain_mark", how
        return f
    for v in F.views:
        tags = [t for t in v["tags"] if t["kind"] == "floor drain" and not near(t["at"], have, TAG_REACH)]
        marks = {i: [] for i in range(len(tags))}
        for i, t in enumerate(tags):
            for r in sorted(v["drain_marks"] + [r for r in v["rings"] if not near(r[:2], pipes, 3.0)], key=lambda r: (math.dist(r[:2], t["at"]), r)):
                if math.dist(r[:2], t["at"]) <= FD_REACH * ppi and not near(r[:2], [q[:2] for q in marks[i]], 1.0):
                    marks[i].append(r)
        # the nearest pairs first, one mark to one tag; a tag between two marks as near as each other names neither
        used: List[tuple] = []
        for i in sorted(marks, key=lambda i: (math.dist(marks[i][0][:2], tags[i]["at"]) if marks[i] else 1e9, i)):
            t = tags[i]
            free = [r for r in marks[i] if not near(r[:2], used, 3.0)]
            sure = bool(free) and (len(free) == 1 or math.dist(free[1][:2], t["at"]) > 1.8 * math.dist(free[0][:2], t["at"]))
            old = next((f for f in out if f.seen[0]["sheet"] != v["sheet"] and (math.dist(f.at, free[0][:2]) <= ONE["floor drain"] * ppi if sure else math.dist(f.at, t["at"]) <= TAG_REACH * ppi)), None)
            if sure:
                used.append(free[0][:2])
            if old is not None:
                continue
            if sure:
                out.append(made(free[0], v, t, f"the drain mark {v['sheet']} draws beside the tag {t['letters']}"))
            else:
                why = "draws more than one circle beside the tag: which one is the drain, the drawing does not say" if free else "no drain mark could be read beside the tag"
                lost.append(dict(t, sheet=v["sheet"], reason=f"{v['sheet']} tags a floor drain here and {why}"))
    for v in (v for v in F.views if v["plumbing"]):
        for r in v["drain_marks"]:
            if not near(r[:2], have, TAG_REACH / 2) and not near(r[:2], [f.at for f in out + bare], ONE["floor drain"]):
                bare.append(made(r, v, None, f"a square with a circle in it on {v['sheet']}, the mark of a floor drain"))
    seen: List[dict] = []
    for x in lost:                                                  # one tag that two sheets print is one
        if not near(x["at"], [f.at for f in out], FD_REACH) and not any(o["sheet"] != x["sheet"] and math.dist(o["at"], x["at"]) <= TAG_REACH / 2 * ppi for o in seen):
            seen.append(x)
    return out, seen, bare


# ── the size ────────────────────────────────────────────────────────────────

def size_of(f: _Fixture, F: _Floor, rule: dict) -> Dict[str, Any]:
    """{"text", "basis", "d_in", "pipe_in"}: the hole by the picked rule over the drain size the sheets print for this fixture; else to confirm."""
    rows = [dict(s, sheet=v["sheet"]) for v in F.views for s in v["sizes"] if s["kind"] == f.kind]
    tag = f.tag or {}
    own = [s for s in rows if s["tag"] and tag.get("number") and s["tag"][0] == tag["letters"] and s["tag"][1] == tag["number"]]
    rest = [s for s in rows if not (s["tag"] and s["tag"][1] and tag.get("number") and s["tag"][1] != tag["number"])]
    if f.kind == "toilet" and any(x.get("tank") for x in f.seen) and any(s["flush"] == "tank" for s in rest):
        rest = [s for s in rest if s["flush"] != "valve"]
    use = own or rest
    none = {"text": "size to confirm", "d_in": None, "pipe_in": None}
    said = sorted({s["inches"] for s in use})
    if not said:
        return dict(none, basis="no drain size for it is printed where it could be read")
    if len(said) > 1:
        return dict(none, basis=f"the notes give more than one drain size for it: {_and([Z.said(v) for v in said])}")
    s = use[0]
    basis = f"{s['sheet']} prints: {s['quote'].rstrip('. ')}"
    hole = Z.hole_for({"status": "printed", "inches": said[0]}, rule)
    if not hole["d_in"]:
        return dict(none, pipe_in=said[0], text=f"{Z.said(said[0])} drain, hole to confirm", basis=f"{basis}. {hole['why'][0].upper() + hole['why'][1:]}")
    return {"text": f"{Z.said(hole['d_in'])} ({Z.said(said[0])} drain)", "d_in": hole["d_in"], "pipe_in": said[0], "basis": f"{basis}. The hole is by the drawing's rule for pipes"}


# ── the floor's lists ───────────────────────────────────────────────────────

def nothing(why: Optional[str] = None) -> Dict[str, Any]:
    return {"outlets": [], "outlets_not_placed": [], "outlet_notes": [why] if why else [], "outlet_counts": {"looked": False, "placed": 0, "not_placed": 0, "by_kind": {}, "listed_by_kind": {}}}


def _dims(at, grid: dict, ppi: float) -> Tuple[Optional[dict], Optional[str]]:
    """The same dimensions a sleeve has."""
    if grid["datum"]:
        dims = G.to_datum(at, grid["datum"]["at_pt"], grid["datum"]["y_up"], ppi)
        for k, d in dims.items():
            neg = d["side"] in (("left",) if k == "x" else ("below",) if grid["datum"]["y_up"] else ("above",))
            d["text"] = f"{d['grid']} {'-' if neg else ''}{feet(d['distance_in'])}"
        return dims, None
    if grid["status"] != "proven":
        return None, grid["why"]
    dims = G.to_grid(at, grid, ppi)
    for d in (dims or {}).values():
        d["text"] = f"{feet(d['distance_in'])} {d['side']}{' of' if d['side'] in ('left', 'right') else ''} {d['grid']}"
    return dims, None if dims else G.why_none(at, grid)


def rows(S, floor: str, frame: str, ppi: float, rule: dict, grid: dict, tolerance: float, sleeves: Sequence[dict], members: Sequence[dict], openings: Sequence[dict]) -> Dict[str, Any]:
    from lib import plan_sleeve_places as P
    F: Optional[_Floor] = S.fixture_floors.get(floor)
    if F is None or not F.read_:
        return dict(nothing("The fixtures of this set were not read when the drawings were last read. Read the drawings again to have the outlets of toilets, tubs and floor drains."), questions=[])
    if not F.views:
        return dict(nothing(" ".join(["No sheet of this floor could be looked at for fixtures, so none of their outlets is drawn.", *F.notes])), questions=[])
    ask: List[dict] = []
    notes = list(F.notes)
    count = Counter(f.kind for f in F.fixtures)
    ground = on_ground(S, floor)
    fds = {v["sheet"]: sum(t["kind"] == "floor drain" for t in v["tags"]) for v in F.views}
    if ground is not False:
        drawn = [s for s in sleeves if (s.get("passes") or {}).get("basis") == "drain" and "roof" not in str(s.get("service"))]
        what = [_many(k, count[k]) for k in ("toilet", "tub", "shower") if count[k]] + ([_many("floor drain", max(fds.values()))] if fds and max(fds.values()) else [])
        if what:
            one = sum(count.values()) + (max(fds.values()) if fds else 0) == 1
            notes.append(f"{_and(what)} {'stands' if one else 'stand'} on this slab. It is taken to lie on the ground, so no outlet is drawn as a hole: the pipes are laid before the slab is poured."
                         + (f" The {len(drawn)} drain{'s' if len(drawn) > 1 else ''} that the plumbing plan draws as a pipe of {'their' if len(drawn) > 1 else 'its'} own {'are' if len(drawn) > 1 else 'is'} drawn as sleeve{'s' if len(drawn) > 1 else ''} all the same "
                            f"({', '.join(str(s['no']) for s in drawn)}): on the ground {'they need' if len(drawn) > 1 else 'it needs'} none." if drawn else ""))
            if ground is None:
                ask.append({"id": "under:" + floor, "text": f"Is there an open space, a cellar or a crawl space, under the {H.ordinal(floor)}?",
                            "why": f"it is the lowest floor the plumbing plans draw. With a space below it, the outlets of {_and(what)} are holes in its slab", "sleeve_nos": [], "choices": None, "at_pt": None, "answer": None})
        none = nothing()
        return dict(none, outlet_counts=dict(none["outlet_counts"], looked=True), outlet_notes=notes, questions=ask)
    for f in F.fixtures:
        _place(f, F)
    _compared(F)
    drains, lost, bare = _floor_drains(F, sleeves)
    if bare:                                                        # a mark without a tag: a person says once, for the whole set, what it is
        said_of = SD.of(S.answers, "fd_mark", [_spot(f, floor) for f in bare], ppi)
        open_: Dict[Optional[str], List[_Fixture]] = defaultdict(list)
        for f, a in zip(bare, said_of):
            said = a[0] if a else ""
            if said not in ("yes", "no"):
                open_[a[1] if a else None].append(f)
            if said == "yes":
                f.how += ", and a person said that it is one"
            else:
                f.why = f"{f.sheet} draws a square with a circle in it here, the usual mark of a floor drain, and no tag beside it could be read" + ("; a person said that it is none" if said == "no" else ". A question asks")
                f.settled = said == "no"
        for k, fs in open_.items():
            ask.append({"id": k or SD.next_id(S.answers, "fd_mark"), "text": f"{fs[0].sheet} draws {'a square' if len(fs) == 1 else f'{len(fs)} squares'} with a circle in {'it' if len(fs) == 1 else 'them'} and no tag that could be read. "
                        f"{'Is it a floor drain' if len(fs) == 1 else 'Are they floor drains'}?", "why": "a floor drain needs a hole through the slab; the answer holds for this mark on every floor" + ("" if k else SD.again(S.answers, "fd_mark", len(fs))),
                        "sleeve_nos": [], "choices": None, "at_pt": [round(v, 2) for v in fs[0].at], "at_pts": [[round(v, 2) for v in f.at] for f in fs], "places": [_spot(f, floor) for f in fs], "answer": None,
                        "looks": [LK.look(s, [f.at for f in fs if f.sheet == s], LK.THING) for s in dict.fromkeys(f.sheet for f in fs)]})
        for f, a in zip(bare, said_of):
            if not a or a[0] != "yes":
                f.at = None
        drains = drains + bare
    outline = P._outline(members)
    for f in (f for f in drains if f.at is not None):
        off = P._outside(outline, f.at, ppi) if floor not in H.ROOFS else 0.0
        if off > P.YARD_IN:
            f.at, f.why = None, f"{f.sheet} draws a floor drain here, {feet(off)} outside the columns and walls of this floor: a drain in the yard has no hole in the slab"
    all_ = F.fixtures + drains
    # an outlet that is a pipe of the drawing already is not drawn twice
    same: List[Tuple[_Fixture, int]] = []
    for f in all_:
        if f.at is None or f.basis == "pipe_end":
            continue
        for s in sleeves:
            if s["service"] not in ("sanitary", "drain", "waste"):
                continue
            if f.kind == "floor drain":
                hit = math.dist(s["at_pt"], f.at) <= 3.0 * ppi
            else:
                hit = any(d is not None and d <= P.SAME_PIPE_IN for d in (_off(s["at_pt"], x, f.kind, ppi) for x in f.seen))
            if hit:
                same.append((f, s["no"]))
                break
    if same:
        notes.append(f"The outlet of {_and([_many(k, n) for k, n in sorted(Counter(f.kind for f, _n in same).items())])} is on this drawing already, as pipe {_and(sorted({str(n) for _f, n in same}, key=int))}.")
    gone = {id(f) for f, _n in same}
    put = sorted((f for f in all_ if f.at is not None and id(f) not in gone), key=lambda f: (math.floor(f.at[1] / (60.0 * ppi)), round(f.at[0], 1), round(f.at[1], 1), f.kind))
    out: List[dict] = []
    for k, f in enumerate(put, 1):
        size = size_of(f, F, rule)
        dims, why = _dims(f.at, grid, ppi)
        inside = any(P._dist(np.array(o["polygon_pt"], float), f.at)[1] for o in openings)
        confirm = [CONFIRM_ROUGH] if f.basis == "rough_in" else []
        confirm += [{"toilet": CONFIRM_SIZE, "tub": CONFIRM_TUB}[f.kind]] if f.kind in ("toilet", "tub") else []
        confirm += ["it stands in an opening the framing plan already draws in the slab: no hole of its own may be needed"] if inside else []
        out.append({"no": f"F-{k}", "id": "f:" + hashlib.md5(f"{floor}|{f.kind}|{f.at[0]:.0f}|{f.at[1]:.0f}".encode()).hexdigest()[:10], "kind": f.kind, "service": "sanitary",
                    "tag": _tag_text(f.tag), "at_pt": [round(f.at[0], 2), round(f.at[1], 2)], "shape": "round", "size": size, "place_basis": f.how, "basis": f.basis, "doubt": list(f.doubt), "confirm": confirm, "trouble": [], "marks": _marks_of(f, floor, P),
                    "dims": dims, "dims_why": why, "tolerance_in": tolerance, "source": {"sheet": f.sheet}, "in_opening": inside})
    out = NO.keep(out, S.answers, floor, ppi, "F-")
    listed = [_listed(f.kind, _tag_text(f.tag), f.seen[0]["sheet"], f.mid, f.why, settled=f.settled, marks=_marks_of(f, floor, P)) for f in all_ if f.at is None]
    listed += [_listed(t["kind"], _tag_text(t), t["sheet"], t["at"], f"{t['sheet']} tags a {t['kind']} here ({_tag_text(t)}), and no {t['kind']} could be read beside the tag") for t in F.lone]
    listed += [_listed("floor drain", _tag_text(t), t["sheet"], t["at"], t["reason"]) for t in lost]
    tankless = [f for f in F.fixtures if f.why and f.ask]
    groups: Dict[Optional[str], List[_Fixture]] = defaultdict(list)
    for f in tankless:
        groups[f.asked].append(f)
    for k, fs in groups.items():
        quote = next((q for v in F.views for q in v["hung"]), None)
        ask.append({"id": k or SD.next_id(S.answers, "hung:" + floor), "text": f"{_many('toilet', len(fs))} of this floor {'is' if len(fs) == 1 else 'are'} drawn without a tank. Do{'es it' if len(fs) == 1 else ' they'} hang on the wall?",
                    "why": "a toilet that hangs on the wall has no hole in the slab; one that stands on the floor has" + (f". The sheets say: {quote}" if quote else "") + ("" if k else SD.again(S.answers, "hung:" + floor, len(fs))), "sleeve_nos": [], "choices": None,
                    "at_pt": [round(v, 2) for v in fs[0].mid], "at_pts": [[round(v, 2) for v in f.mid] for f in fs], "places": [_spot(f, floor) for f in fs], "answer": None,
                    "looks": [LK.look(None, [f.mid for f in fs], LK.THING)]})
    if any(o["basis"] == "rough_in" for o in out):
        notes.append("A toilet placed by the rough-in is on the middle of the bowl as the plan draws it. Check it against the distance to the side wall the job asks for, above all in an accessible bathroom.")
    if F.fixtures or any(v["tags"] for v in F.views):
        notes += _wall_notes(F)
    else:                                                           # looked at and empty is not the same as not looked at
        notes.append(f"No toilet, tub or shower was found on {_and(sorted({str(v['sheet']) for v in F.views}))}. One that is drawn in another way than the usual is not known: look the plan over.")
    listed.sort(key=lambda n: (_ORDER.get(n["kind"], 9), n["reason"], n["at_pt"] or [0, 0]))
    return {"outlets": out, "outlets_not_placed": listed, "outlet_notes": notes, "questions": ask,
            "outlet_counts": {"looked": True, "placed": len(out), "not_placed": sum(1 for n in listed if not n["settled"]), "by_kind": dict(Counter(o["kind"] for o in out)), "listed_by_kind": dict(Counter(n["kind"] for n in listed if not n["settled"]))}}


def _spot(f: _Fixture, floor: str) -> dict:
    """The place an answer about this fixture is kept with."""
    return {"floor": str(floor), "service": f.kind, "at_pt": [round(float(v), 2) for v in f.mid]}


def _tag_text(t: Optional[dict]) -> Optional[str]:
    return None if not t else t["letters"] + (f"-{t['number']}" if t.get("number") else "")


def _many(kind: str, n: int) -> str:
    return f"{n} {kind}{'s' if n != 1 else ''}"


def _marks_of(f: _Fixture, floor: str, P) -> List[str]:
    """The pipe end of the plumbing plan this fixture took: its mark in the ledger."""
    return [] if f.end is None else [P._id(floor, f.end, f.end.at)]


def _listed(kind, tag, sheet, at, reason, settled=False, marks=()) -> dict:
    return {"tag": tag, "service": kind, "kind": kind, "count": 1, "sheet": sheet, "at_sheet_pt": None, "at_pt": [round(v, 2) for v in at], "reason": reason, "settled": settled, "mark": True, "marks": list(marks)}


def _wall_notes(F: _Floor) -> List[str]:
    """What drains into the wall, by the tags of the sheet that names most of them."""
    names = {"lavatory": "lavatories", "sink": "sinks", "urinal": "urinals", "washer": "washers"}
    best: Dict[str, int] = defaultdict(int)
    for v in F.views:
        for k, n in Counter(t["kind"] for t in v["tags"]).items():
            if k in names:
                best[k] = max(best[k], n)
    what = [f"{n} {k if n == 1 else names[k]}" for k, n in ((k, best[k]) for k in names) if n]
    return ["Toilets, tubs, showers and floor drains are known by their shape and their tag. One that is drawn in another way is not here: count them on the plumbing plan.",
            (f"The sheets tag {_and(what)}. " if what else "") + "A lavatory, a sink, a urinal and a washer are taken to drain into the wall behind them: no hole is drawn for them here. One that stands away from a wall, "
            "in an island, does need a hole, and the plumber adds it. A pipe end the plan draws at one of them is in the question about pipe ends."]


__all__ = ["look", "look_into", "look_again", "wanted", "claim", "rows", "nothing", "on_ground", "size_of", "LEGEND", "ROUGH_IN"]
