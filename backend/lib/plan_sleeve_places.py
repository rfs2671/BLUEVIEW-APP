"""WHERE A FLOOR'S SLEEVES GO: one floor's sleeve data (the `sleeve_floor` document), made from what a reading stored.

A sleeve stands where the plumbing plan draws a pipe that goes through THAT floor's slab, moved to the architect's plan by the sheet's own proven
line-up, and nowhere else. Which slab a pipe goes through:
  - the plan of floor N says it goes down (DN): it goes through slab N;
  - the plan of the floor below draws the same pipe at the same place going up, and plan N draws it too: it goes through slab N;
  - a floor or roof drain goes through the slab of the floor it is drawn on; a vent through roof (VTR) goes through the roof.
Everything else the plans draw is listed as NOT PLACED with the reason, or asked. Nothing is moved to clear a column or to fit a grid.

The job's own sleeve sheets are never read here (lib.plan_sleeve_compare compares afterwards): `build_floors` refuses rows that come from one.

Pure: rows in, plain data out, the same answer for the same input."""
from __future__ import annotations

import hashlib
import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_holes as H
from lib import plan_grid_lines as G
from lib import plan_sheet_kind as K
from lib import plan_sleeve_sizes as Z
from lib.plan_stacks import BELOW_SLAB, to_arch

CONTRACT_VERSION = 1
DRAFT = "DRAFT FOR ENGINEER REVIEW"
#: the same pipe on two floors stands within this (real inches; stacks are drawn plumb, sheets a little off)
SAME_PIPE_IN = 6.0
#: pipes drawn on two floors from one background agree this closely; and how far apart two such pipes must stand to prove it
SAME_DRAWING_IN, FAR_APART_IN = 0.25, 120.0
#: two marks of one service nearer than this are one pipe
ONE_PIPE_IN = 1.0
#: a hole within this of a concrete column is in the zone where it weakens the slab at the column (the slab's thickness is not read)
NEAR_COLUMN_IN = 36.0
#: the smallest hole that is formed: what a sleeve without a size takes up at least (inches)
LEAST_HOLE_IN = Z.FORMED[0]
#: a floor drain farther than this outside the columns and walls of its floor stands in a yard; and how many of them show where the floor ends
YARD_IN, YARD_MEMBERS = 60.0, 6
#: what a drawn point can be read to (points)
DRAWN_PT = 0.35
_BLOCKING = {"column": "column", "shear_wall": "wall", "wall": "wall", "bearing_wall": "wall", "beam": "beam", "transfer_beam": "beam", "post": "post", "hold_down": "hold-down",
             "stair": "stair"}
_WORD = {"hot water return": "hot water return", "drain": "floor drain"}


def feet(v: float) -> str:
    """Inches as a drawing writes them, to the nearest 1/4: 12'-3 1/4\"."""
    q = int(round(abs(v) * 4))
    ft, rest = divmod(q, 48)
    whole, part = divmod(rest, 4)
    frac = {0: "", 1: " 1/4", 2: " 1/2", 3: " 3/4"}[part]
    return f"{ft}'-{whole}{frac}\""


def _up_eighth(v: float) -> float:
    return math.ceil(v * 8 - 1e-9) / 8


def _page(row: dict) -> Optional[str]:
    a = row.get("a_sheet") or {}
    v = a.get("page_id") or row.get("arch_page_id")
    return str(v) if v else None


def _lineup_in(reg: Optional[dict], ppi: float) -> Tuple[Optional[float], Optional[float]]:
    """(usual, worst) error of a sheet's line-up on the plan, real inches."""
    from lib.plan_sheet import PT_PER_INCH
    out = []
    for k in ("rms_in", "max_in"):
        v = (reg or {}).get(k)
        out.append(None if v is None else float(v) * PT_PER_INCH / ppi)
    return out[0], out[1]


def of_a_sleeve_sheet(row: dict) -> bool:
    """A row read from the job's sleeve sheet: the answer sheet, never an input."""
    return (row.get("record_type") in ("sleeve", "sleeve_sheet") or (row.get("attrs") or {}).get("source") == "sleeve_sheet_redraw"
            or bool(re.search(r"\bSLEEVES?\b", str((row.get("s_sheet") or {}).get("sheet_title") or ""), re.I)))


class _Mark:
    """One pipe or drain as one plan draws it."""
    __slots__ = ("floor", "page", "at", "sheet_at", "service", "group", "group_at", "tags", "ways", "rows", "kind", "sheet", "reg", "through_roof", "through", "size_text", "shared", "some",
                 "aside", "aside_how")

    def __init__(self, **k):
        for n in self.__slots__:
            setattr(self, n, k.get(n))


def _service(row: dict) -> Optional[str]:
    if row.get("row_index") is not None:
        return row.get("system")
    ps, tag = list(row.get("pipe_systems") or ()), row.get("tag_system")
    return ps[0] if len(ps) == 1 else tag if tag and (not ps or tag in ps) else None


def _floors_of_sheet(row: dict, titles: Dict[str, str]) -> List[str]:
    """The floors the plumbing sheet is titled for (its own title first: one architect's plan may serve three of them)."""
    if row.get("level") == BELOW_SLAB:
        return [BELOW_SLAB]
    own = K.floor_keys(titles.get(str(row.get("plumbing_page_id"))) or row.get("sheet_title"))
    if own:
        return own
    if row.get("typical_floors"):
        return [str(f) for f in row["typical_floors"]]
    return K.floor_keys((row.get("a_sheet") or {}).get("sheet_title"))


class _Set:
    """Everything the floors are made from."""

    def __init__(self, plumbing, structure, scales, titles, shifts=None, proofs=None):
        self.titles, self.scales = titles, {str(k): float(v) for k, v in (scales or {}).items() if v}
        self.plumbing = [r for r in plumbing if not of_a_sleeve_sheet(r)]
        self.structure = [r for r in structure if not of_a_sleeve_sheet(r)]
        self.pages: Dict[str, dict] = {}
        self.page_of: Dict[str, str] = {}
        self.marks: Dict[str, List[_Mark]] = defaultdict(list)
        self.loose: Dict[str, List[dict]] = defaultdict(list)
        self.sheets: Dict[str, Dict[str, dict]] = defaultdict(dict)
        self.members: Dict[str, List[dict]] = defaultdict(list)
        self._shift: Dict[Tuple[str, str], Optional[dict]] = {}
        #: the plumbing sheets whose marks without a tag were looked for, and how many round marks on them are no riser by the drawing's own word
        self.looked: Dict[str, set] = defaultdict(set)
        self.round_marks: Dict[str, int] = defaultdict(int)
        self._given = dict(shifts or {})
        #: a sheet whose second look at its line-up FAILED is not used, whatever the first said
        self.bad = {str(k): next(p["text"] for p in v if p.get("ok") is False) for k, v in (proofs or {}).items() if any(p.get("ok") is False for p in v)}
        self._read_structure()
        self._read_plumbing()
        self._shared()
        for f, ms in self.marks.items():                # framing and plumbing laid on two architect's plans: the pipes' own, when none stands on the framing's
            if ms and f in self.page_of and not any(m.page == self.page_of[f] for m in ms):
                pages = [m.page for m in ms if m.page]
                self.page_of[f] = max(sorted(set(pages)), key=pages.count) if pages else self.page_of[f]
        order = []
        for r in sorted(self.plumbing, key=lambda r: (str(r.get("plumbing_file")), str(r.get("plumbing_sheet")))):
            fs = _floors_of_sheet(r, titles)
            if fs and fs != [BELOW_SLAB] and (r.get("plumbing_sheet"), fs) not in order:
                order.append((r.get("plumbing_sheet"), fs))
        self.mezz = self._mezz(order)
        self.floors = sorted({f for f in list(self.marks) + list(self.sheets) + list(self.members) if f != BELOW_SLAB}, key=self.rank)
        self._aside()

    @staticmethod
    def _mezz(order) -> Optional[float]:
        by: Dict[str, List] = defaultdict(list)                       # one trade's run of sheets: P-100.. and P-200.. are two
        for s, fs in order:
            m = re.match(r"([A-Za-z\-]*\d)", str(s))
            by[m.group(1) if m else ""].append((s, fs))
        got = {H._mezzanine(v) for v in by.values()} - {None}
        return got.pop() if len(got) == 1 else None

    def rank(self, f: str) -> float:
        return self.mezz if f == "mezzanine" and self.mezz is not None else H.floor_rank(f)

    def _read_structure(self):
        for r in self.structure:
            lv = str(r.get("level") or "")
            f = lv[6:] if lv.startswith("FLOOR_") else lv.lower()
            if not f:
                continue
            self.members[f].append(r)
            pid = _page(r)
            if pid:
                self.pages.setdefault(pid, r["a_sheet"])
                self.page_of.setdefault(f, pid)

    def _read_plumbing(self):
        for r in self.plumbing:
            kind = r.get("record_type")
            if kind not in ("stack", "pipe_symbols", "stack_sheet", "pipe_segments"):
                continue
            fs, pid = _floors_of_sheet(r, self.titles), _page(r)
            if not fs:
                continue
            for f in fs:
                if pid:
                    self.pages.setdefault(pid, r["a_sheet"])
                    if f != BELOW_SLAB:
                        self.page_of.setdefault(f, pid)
                sh = self.sheets[f].setdefault(str(r.get("plumbing_page_id")), {"sheet": r.get("plumbing_sheet"), "file": r.get("plumbing_file"), "page": r.get("plumbing_page"),
                                                                              "a_page": pid, "reg": r.get("registration"), "why_not": None, "tags": 0})
                if r.get("plumbing_file"):
                    sh["file"], sh["page"] = r["plumbing_file"], r.get("plumbing_page")
                sh["reg"] = sh["reg"] or r.get("registration")
                bad = self.bad.get(str(r.get("plumbing_page_id")))
                if bad and not r.get("placement_refused"):
                    r = dict(r, placement_refused=bad, at_arch=None, symbols=[dict(s, at_arch=None) for s in r.get("symbols") or ()])
                if r.get("placement_refused"):
                    sh["why_not"] = r["placement_refused"]
                if kind == "stack":
                    sh["tags"] += 1
                    self._stack(f, pid, r)
                elif kind == "pipe_symbols":
                    self._symbols(f, pid, r)

    def _stack(self, f, pid, r):
        if r.get("status") != "located" or not r.get("at_arch"):
            self.loose[f].append({"row": r, "service": r.get("tag_system"), "why":
                                  ("the plan could not be lined up with the architect's plan: " + str(r["placement_refused"])) if r.get("placement_refused") else
                                  r.get("reason") or "the tag's pipe was not found on the plan"})
            return
        sv = _service(r)
        self.marks[f].append(_Mark(floor=f, page=pid, at=tuple(r["at_arch"]), sheet_at=tuple(r["stack_at"]), service=sv, group=r.get("group_systems") if sv is None else None,
                                   group_at=(r.get("row_index"), r.get("row_size")), tags=[r["tag_id"]] if r.get("tag_id") else [], ways=Z.ways_of(r, sv), rows=[r], kind="riser",
                                   some=Z.row_ways(r)[1] if sv is None and r.get("group_systems") else (),
                                   sheet=r.get("plumbing_sheet"), reg=r.get("registration"), through_roof=any(p.get("through_roof") for p in Z.note_lines(r))))

    def _symbols(self, f, pid, r):
        if r.get("status") != "failed":
            self.looked[f].add(str(r.get("plumbing_page_id")))
        self.round_marks[f] += int(r.get("other_round") or 0)
        lost = r.get("tags_lost")
        for kind, say in (("unread", "a pipe is drawn here and {why}"), ("unproven", "a round mark is drawn here, and {why}"), ("labels_alone", "the plan letters {text} here, and {why}"),
                          ("tags_lost", "a riser tag is drawn here, and {why}")):
            for u in (lost if isinstance(lost, (list, tuple)) else ()) if kind == "tags_lost" else r.get(kind) or ():
                if not isinstance(u, dict) or u.get("x") is None:
                    continue
                self.loose[f].append({"row": dict(r, tag_id=u.get("text") if kind == "labels_alone" else None, stack_at=(u["x"], u["y"])), "service": u.get("system"), "mark": True,
                                      "at_arch": None if r.get("placement_refused") else u.get("at_arch"),
                                      "why": say.format(why=u.get("why") or "what it is could not be read", text=u.get("text") or "a drain") + ": check it on the plan"})
        for s in r.get("symbols") or ():
            if not s.get("at_arch"):
                self.loose[f].append({"row": dict(r, tag_id=None, stack_at=(s.get("x"), s.get("y"))), "service": s.get("system"),
                                      "why": "the plan could not be lined up with the architect's plan: " + str(r.get("placement_refused") or "no line-up")})
                continue
            self.marks[f].append(_Mark(floor=f, page=pid, at=tuple(s["at_arch"]), sheet_at=(s["x"], s["y"]), service=s.get("system"), tags=[], ways=None, rows=[], kind=s.get("kind") or "pipe",
                                       sheet=r.get("plumbing_sheet"), reg=r.get("registration"), through=s.get("through"), size_text=s.get("size"), through_roof=False))

    def _shared(self):
        """One tag with one note and two marks of one service: the riser steps aside on this floor, one mark comes from below and the other goes on up. The
        note's UP & DN is said of the two together."""
        for ms in self.marks.values():
            by = defaultdict(list)
            for m in ms:
                if m.kind == "riser" and m.service and m.tags:
                    r = m.rows[0]
                    by[(m.sheet, m.tags[0], tuple(r.get("tag_at") or ()), m.service)].append(m)
            for g in by.values():
                if len({m.at for m in g}) > 1:
                    for m in g:
                        m.shared = True

    def below(self, floor: str) -> Optional[str]:
        """The floor whose plan shows what comes up through this one's slab; None when the plan next below was not read."""
        order = [f for f in self.floors if f in self.sheets]
        if floor not in order:
            return None
        i = order.index(floor)
        low = order[i - 1] if i else (BELOW_SLAB if BELOW_SLAB in self.sheets else None)
        if low and str(floor).isdigit() and str(low).isdigit() and int(floor) - int(low) != 1:
            return None
        return low

    def _aside(self):
        """Of two marks under one tag, the one that comes through this floor's slab ("comes") and the one that goes on up from here ("goes"). The plan
        below settles it when a pipe goes up under one of them only, floor after floor from the bottom; else the plan above; else the marks themselves, when one
        is drawn open (a pipe that turns down) and the other closed. What none of these settles stays open."""
        order = [f for f in self.floors if f in self.sheets]
        groups = {f: self._groups(f) for f in order}

        def over(m, others, a, b):
            sh = self.shift(a, b) if a and b and others else None
            reach = (SAME_PIPE_IN + (sh or {}).get("err_in", 0.0)) * (self.scales.get(a) or 0.0)
            return bool(sh) and any(_alike(m, q) and math.hypot(q.at[0] - sh["dx"] - m.at[0], q.at[1] - sh["dy"] - m.at[1]) <= reach for q in others if q.page == b)

        def settle(g, hits, how, comes):
            if len(hits) == 1 and (comes or len(g) == 2):
                for m in g:
                    m.aside, m.aside_how = ("comes" if (m is hits[0]) == comes else "goes"), how
        for f in order:
            b = self.below(f)
            for g in groups[f] if b else ():
                lows = [q for q in self.marks.get(b, ()) if (Z.UP in (q.ways or ()) or q.ways is None and q.kind != "riser") and q.aside != "comes"]
                for p in {q.page for q in lows}:
                    settle(g, [m for m in g if over(m, lows, m.page, p)], "the plan below", True)
        for f, up in list(zip(order, order[1:]))[::-1]:
            for g in groups[f] if self.below(up) == f else ():
                if g[0].aside is None:
                    ups = [q for q in self.marks.get(up, ()) if Z.DOWN in (q.ways or ()) and q.aside != "goes"]
                    for p in {q.page for q in ups}:
                        settle(g, [m for m in g if over(m, ups, m.page, p)], "the plan above", False)
        for gs in groups.values():
            for g in gs:
                opened = [m for m in g if m.rows[0].get("pipe_drawn") == "open"]
                if g[0].aside is None and len(opened) == 1 and all(m.rows[0].get("pipe_drawn") == "closed" for m in g if m is not opened[0]):
                    settle(g, opened, "the open mark", True)

    def _groups(self, floor: str) -> List[List["_Mark"]]:
        by = defaultdict(list)
        for m in self.marks.get(floor, ()):
            if m.shared and m.ways and Z.DOWN in m.ways and Z.UP in m.ways:
                by[(m.sheet, m.tags[0], tuple(m.rows[0].get("tag_at") or ()), m.service)].append(m)
        out = []
        for g in by.values():
            seen = list({m.at: m for m in g}.values())
            if len(seen) == len(g) > 1:
                out.append(g)
        return out

    # ── one plan over another ───────────────────────────────────────────────
    def shift(self, a: str, b: str) -> Optional[dict]:
        """How far plan `b` is drawn from plan `a` (points of `a`'s scale): a point of `b` less (dx, dy) is the point on `a`. None when nothing proves it."""
        if a == b:
            return {"dx": 0.0, "dy": 0.0, "err_in": 0.0, "how": "the two floors are drawn on one plan"}
        if (a, b) not in self._shift:
            self._shift[(a, b)] = self._shifted(a, b)
        return self._shift[(a, b)]

    def _shifted(self, a, b) -> Optional[dict]:
        pa, pb = self.scales.get(a), self.scales.get(b)
        if not pa or not pb or abs(pa - pb) > 1e-6:
            return None
        cols = {p: [H._member(r["element"], np.array(r["polygon_a"], float) / pa) for r in self.structure
                    if _page(r) == p and r.get("polygon_a") and r.get("placement") == "placed" and r.get("element") in ("column", "shear_wall", "bearing_wall", "post")] for p in (a, b)}
        cols = {p: list(dict.fromkeys(v)) for p, v in cols.items()}
        got = H.shift_between(cols[a], cols[b])
        if got:
            return {"dx": got["dx"] * pa, "dy": got["dy"] * pa, "err_in": got["err"], "how": f"{got['n']} columns and walls stand at the same places on both plans"}
        tag = {p: defaultdict(set) for p in (a, b)}
        for f, ms in self.marks.items():
            for m in ms:
                if m.page in tag and len(m.tags) == 1 and m.service:
                    tag[m.page][(m.tags[0], m.service)].add(m.at)
        d = [(q[0] - p[0], q[1] - p[1]) for k in sorted(set(tag[a]) & set(tag[b])) if len(tag[a][k]) == len(tag[b][k]) == 1 for p in tag[a][k] for q in tag[b][k]]
        given = self._given.get((a, b))
        back = self._given.get((b, a))
        if given is None and back:
            given = dict(back, dx=-back["dx"], dy=-back["dy"])
        if given:
            return dict(given)
        # two or three pipes of the same tags are enough only when every one of them says the same shift to a hair, and they stand well apart: then the
        # floors were drawn on one another
        if 2 <= len(d) < 4:
            P = np.array(d)
            at = [p for k in sorted(set(tag[a]) & set(tag[b])) if len(tag[a][k]) == len(tag[b][k]) == 1 for p in tag[a][k]]
            if np.ptp(P, axis=0).max() <= SAME_DRAWING_IN * pa and max(math.dist(p, q) for p in at for q in at) >= FAR_APART_IN * pa:
                mean = P.mean(0)
                return {"dx": float(mean[0]), "dy": float(mean[1]), "err_in": SAME_DRAWING_IN, "how": f"the {len(d)} pipes with the same tag on both plans stand at exactly the same place"}
        if len(d) < 4:
            return None
        P = np.array(d)
        best = max(range(len(P)), key=lambda i: int((np.hypot(*(P - P[i]).T) <= 2.0 * pa).sum()))
        near = np.hypot(*(P - P[best]).T) <= 2.0 * pa
        if near.sum() < 4 or near.mean() < 0.6:
            return None
        mean = P[near].mean(0)
        return {"dx": float(mean[0]), "dy": float(mean[1]), "err_in": float(np.hypot(*(P[near] - mean).T).max()) / pa,
                "how": f"{int(near.sum())} of the {len(P)} pipes with the same tag stand at the same place on both plans"}


# ── the pipes of one slab ───────────────────────────────────────────────────

def _one_pipe(marks: List[_Mark], ppi: float) -> List[_Mark]:
    """Marks of one service at one point are one pipe (two tags pointing at it, or the water and the drain sheet both drawing it)."""
    out: List[_Mark] = []
    for m in marks:
        same = next((q for q in out if q.service == m.service and q.page == m.page and math.dist(q.at, m.at) <= ONE_PIPE_IN * ppi and (m.service or q.at == m.at)), None)
        if same is None:
            out.append(_Mark(**{n: getattr(m, n) for n in _Mark.__slots__}))
            continue
        same.tags = same.tags + [t for t in m.tags if t not in same.tags]
        same.rows = same.rows + m.rows
        same.ways = tuple(w for w in (Z.UP, Z.DOWN) if w in (same.ways or ()) + (m.ways or ())) or None
        if m.rows and len(same.rows) > len(m.rows):        # two tags at one pipe: one of them may be a riser that goes straight up
            same.shared, same.aside = bool(same.shared and m.shared), same.aside if same.aside == m.aside else None
        elif m.rows:                                       # the first was drawn without a tag: it says nothing of the riser
            same.shared, same.aside, same.aside_how = m.shared, m.aside, m.aside_how
        same.through, same.through_roof = same.through or m.through, same.through_roof or m.through_roof
        if same.kind == "pipe" and m.kind != "pipe":
            same.kind, same.size_text = m.kind, same.size_text or m.size_text
    return out


def _alike(a: _Mark, b: _Mark) -> bool:
    if a.service and b.service:
        return a.service == b.service
    if a.group and b.group:
        return bool(set(a.tags) & set(b.tags)) if a.tags and b.tags else bool(set(a.group) & set(b.group))
    return bool(a.service and a.service in (b.group or ()) or b.service and b.service in (a.group or ()))


def _pairs(up: List[_Mark], lo: List[_Mark], sh: dict, ppi: float) -> Dict[int, int]:
    """{index on this floor's plan: index on the plan below}: the same pipe on both, one to one, nearest first."""
    reach = (SAME_PIPE_IN + sh["err_in"]) * ppi
    if not up or not lo:
        return {}
    c = []
    for i, m in enumerate(up):
        for j, q in enumerate(lo):
            d = math.hypot(q.at[0] - sh["dx"] - m.at[0], q.at[1] - sh["dy"] - m.at[1])
            if d <= reach and _alike(m, q):
                c.append((d - (0.5 * ppi if set(m.tags) & set(q.tags) else 0.0), i, j))
    out, used = {}, set()
    for _d, i, j in sorted(c):
        row = up[i].group and lo[j].group                # two rows of one riser: the rows stand over each other, which pipe over which is not known
        if i not in out and (row or j not in used):
            out[i] = j
            used.add(j)
    return out


def _names(tag: str) -> Tuple[str, set]:
    """V-13-17 -> ("V", {13..17})."""
    m = re.fullmatch(r"([A-Z]+)\s*-?\s*(\d+)(?:\s*[-/]\s*(\d+))?", str(tag).upper())
    if not m:
        return str(tag).upper(), set()
    a, b = int(m.group(2)), int(m.group(3) or m.group(2))
    return m.group(1), set(range(a, b + 1)) if a <= b <= a + 60 else {a, b}


def _named_apart(m: _Mark, q: Optional[_Mark]) -> bool:
    """Both plans name the pipe at this place, and no name of the one can be one of the other."""
    if q is None or not m.tags or not q.tags:
        return False
    return not any(a == b or a[0] == b[0] and a[1] & b[1] for a in map(_names, m.tags) for b in map(_names, q.tags))


def _words(ways: Optional[Sequence[str]]) -> str:
    return {(Z.UP, Z.DOWN): "UP & DN", (Z.UP,): "UP", (Z.DOWN,): "DN"}.get(tuple(ways or ()), "no direction")


def _id(floor: str, m: _Mark, at) -> str:
    return hashlib.sha1(f"{floor}|{m.service or '/'.join(m.group or ())}|{'+'.join(sorted(m.tags))}|{round(at[0])}|{round(at[1])}".encode()).hexdigest()[:12]


def _name(m: _Mark) -> str:
    sv = _WORD.get(m.service, m.service) or ("one of " + ", ".join(m.group) if m.group else "pipe")
    return f"{sv} {'/'.join(m.tags)}".strip()


def _outside(outline, at, ppi: float) -> float:
    """How far (inches) a point stands outside the floor's columns and walls; 0 inside, or when too few of them were read to say where the floor ends."""
    if outline is None:
        return 0.0
    d, inside = _dist(outline, at)
    return 0.0 if inside else d / ppi


def _outline(members: Sequence[dict]):
    if len(members) < YARD_MEMBERS:
        return None
    from scipy.spatial import ConvexHull, QhullError
    P = np.array([p for m in members for p in m["polygon_pt"]], float)
    try:
        return P[ConvexHull(P).vertices]
    except (QhullError, ValueError):
        return None


def _through(S: _Set, floor: str, frame: str, ppi: float, answers: Dict[str, Any], members: Sequence[dict] = ()):
    """(the pipes that go through this slab, what is not placed, the questions, notes)"""
    below = S.below(floor)
    here = _one_pipe([m for m in S.marks.get(floor, ()) if m.page == frame], ppi)
    lows = _one_pipe([m for m in S.marks.get(below, []) if m.aside != "comes"], ppi) if below else []
    sh, notes = None, []
    low_name = "the underground plan" if below == BELOW_SLAB else f"the plan of the {H.ordinal(below)}" if below else None
    if lows:
        sh = S.shift(frame, lows[0].page)
        if sh is None:
            notes.append(f"{low_name[0].upper() + low_name[1:]} could not be laid under this one, so a pipe is judged by this floor's plan alone.")
    elif below is None:
        notes.append("No plan of what is below this floor was read, so a pipe is judged by this floor's plan alone.")
    pair = _pairs(here, lows, sh, ppi) if sh else {}
    go, no, ask, ends = [], [], [], []
    lowest = floor == S.floors[0]
    outline = _outline(members)
    unused = [f"{x['sheet']} was not used ({x['why_not']})" for x in S.sheets[floor].values() if x["why_not"]]

    def add(m, q, basis, text, at, far=None, doubt=None):
        go.append({"m": m, "low": q, "basis": basis, "text": text, "at": at, "id": _id(floor, m, at), "far": far, "doubt": doubt})

    def stays(m, reason, at_sheet=None, settled=False):
        """`settled`: the drawings show that no hole of this slab is missing by it (it starts here, or the pipe's own hole is on the plan)."""
        no.append({"tag": "/".join(m.tags) or None, "service": m.service or (", ".join(m.group) if m.group else None), "count": 1, "sheet": m.sheet,
                   "at_sheet_pt": [round(v, 2) for v in at_sheet or m.sheet_at], "at_pt": [round(v, 2) for v in m.at] if m.page == frame else None, "reason": reason, "settled": settled, "mark": False})

    def question(m, q, text, at):
        i = _id(floor, m, at)
        a = str(answers.get("pass:" + i) or "").lower()
        if a == "yes":
            add(m, q, "person", "a person said it goes through this floor's slab", at)
        elif a == "no":
            stays(m, "a person said it does not go through this floor's slab", settled=True)
        else:
            ask.append({"id": "pass:" + i, "text": f"Does the {_name(m)} go through the {_slab(floor)}?", "why": text, "sleeve_nos": [], "choices": None, "at_pt": [round(v, 2) for v in at], "answer": None})
            stays(m, text)

    here_words = f"the plan of the {H.ordinal(floor)}"
    def apart(m, others):
        """How far the same tag and service stands from here on the other floor's plan (in); None when that plan does not draw it."""
        d = [math.hypot(o.at[0] - sh["dx"] - m.at[0], o.at[1] - sh["dy"] - m.at[1]) / ppi for o in others if set(o.tags) & set(m.tags) and _alike(m, o)] if sh else []
        return min(d) if d else None
    def listed_below(i, m):
        """The mark below of another pipe of this one's riser group, when the note down there lists the whole group without this service."""
        r = m.rows[0] if m.rows and m.rows[0].get("riser_group") else None
        for k, x in enumerate(here if r else ()):
            o = x.rows[0] if x.rows else {}
            if k != i and k in pair and o.get("riser_group") and o.get("tag_at") == r.get("tag_at") and x.sheet == m.sheet:
                low = lows[pair[k]]
                if low.rows and low.rows[0].get("riser_group") and m.service not in (low.rows[0].get("group_systems") or ()):
                    return low
        return None
    under = []
    for i, m in enumerate(here):
        q = lows[pair[i]] if i in pair else None
        # this mark and the others the plan draws for the same tag
        others = [k for k, x in enumerate(here) if k != i and x.shared and set(x.tags) & set(m.tags) and x.service == m.service] if m.shared else []
        two = f"{m.sheet} draws {len(others) + 1} marks for {_name(m)} with one tag and one note, {_words(m.ways)}" if others else ""
        aside = f"{m.sheet} draws {len(others) + 1} marks with one tag and one note, {_words(m.ways)}: the riser steps aside on this floor, and its other mark is the one that stands over the pipe below"
        if m.kind in ("drain", "floor drain", "area drain", "roof drain") or m.through:
            what = {"drain": "floor drain", "pipe": "pipe"}.get(m.kind, m.kind if "drain" in str(m.kind) else "pipe")
            off = _outside(outline, m.at, ppi) if "drain" in str(m.kind) and m.kind != "roof drain" and floor not in H.ROOFS else 0.0
            if off > YARD_IN:
                question(m, None, f"{m.sheet} draws a {what} here, {feet(off)} outside the columns and walls of this floor: a drain in the yard or in the ground has no hole in the slab", m.at)
            else:
                add(m, q, "drain", f"{m.sheet} draws a {what} here: its outlet goes through the slab it stands on", m.at)
        elif m.group and Z.DOWN in (m.some or ()):
            stays(m, f"{m.sheet} draws a row of pipes side by side for {'/'.join(m.tags) or 'one riser'} and says that only some of them go down; which ones, the drawing does not say")
        elif m.aside == "goes" and others:
            stays(m, aside, settled=True)
        elif q is not None and m.ways == (Z.UP,) and q.ways == (Z.DOWN,):
            question(m, q, f"the two plans disagree: {m.sheet} says UP and {q.sheet}, below, says DN", m.at)
        elif q is not None and m.ways == (Z.UP,) and _named_apart(m, q):
            question(m, q, f"{m.sheet} says that {'/'.join(m.tags)} goes up, and {q.sheet}, the floor below, draws {'/'.join(q.tags)} at the same place with {_words(q.ways)}: "
                           "whether they are one pipe, the drawings do not say", m.at)
        elif q is not None and (m.ways and Z.DOWN in m.ways or q.ways and Z.UP in q.ways):
            open_ = others and m.aside is None
            add(m, q, "both_floors", f"{m.sheet} says {_words(m.ways)} and {q.sheet}, the floor below, draws it at the same place and says {_words(q.ways)}", m.at,
                doubt=two + ": if the riser only steps aside on this floor, one of them is no hole" if open_ else None)
        elif others and m.ways and Z.DOWN in m.ways:
            if m.aside == "comes":
                add(m, None, "up_dn_note", f"{two}; {m.aside_how} shows that it comes up here and goes on at the other", m.at,
                    doubt=f"{two}, and only {m.aside_how} shows that this one goes down")
            elif any(k in pair for k in others):
                stays(m, aside, settled=True)
            else:
                question(m, None, two + ": it does not say which of them goes down", m.at)
        elif m.ways and Z.DOWN in m.ways:
            far = apart(m, lows)
            tail = "" if not sh else (f"; {low_name} draws the same riser {feet(far)} away" if far is not None else
                                      f"; nothing of its kind stands within {SAME_PIPE_IN:.0f} in of it on {low_name}, so it turns below the slab")
            add(m, None, "up_dn_note", f"{m.sheet} says {_words(m.ways)}{tail}", m.at, far)
        elif m.ways == (Z.UP,) and floor in H.ROOFS and (m.through_roof or m.service == "vent"):
            add(m, q, "up_dn_note", f"{m.sheet} draws a vent that goes up from the roof: it comes through the roof's slab", m.at)
        elif m.ways == (Z.UP,):
            if q is not None and not m.group:
                question(m, q, f"{m.sheet} says UP, and {q.sheet}, below, draws it at the same place with {_words(q.ways)}", m.at)
            elif lowest and below is None and m.service in ("sanitary", "storm") and not m.group:
                under.append(m)
                stays(m, f"{m.sheet} says UP: it starts on this floor, on the lowest slab. A drain stack runs down to a main: if the main lies under the slab this one needs a hole, and no plan that could be used shows it")
            else:
                stays(m, f"{m.sheet} says UP: it starts on this floor and goes through the slab above, not this one", settled=True)
        elif m.ways is None and q is None and (base := listed_below(i, m)):
            stays(m, f"{base.sheet}, the floor below, lists the pipes of this riser and no {_WORD.get(m.service, m.service)} is among them: it starts on this floor", settled=True)
        elif not m.tags and m.kind != "riser":
            ends.append(m)
        elif m.group:
            stays(m, f"no UP or DN could be read beside it on {m.sheet}")
        else:
            question(m, q, f"no UP or DN could be read beside it on {m.sheet}" + (f", nor on {q.sheet} below" if q else ""), m.at)
    _ends(ends, answers, floor, add, stays, ask)
    if under:
        tags = sorted({t for m in under for t in m.tags})
        notes.append(f"CHECK THE LOWEST SLAB: {len(under)} drain stack{'s' if len(under) > 1 else ''} marked UP ({', '.join(tags) or 'no tag'}) may run down to a main under the slab. No plan that could be used "
                     "shows where, so no hole is drawn for them.")
    taken = set(pair.values())
    if sh:
        for j, q in enumerate(lows):
            if j in taken or Z.UP not in (q.ways or ()) + (q.some or ()):
                continue
            at = (q.at[0] - sh["dx"], q.at[1] - sh["dy"])
            if q.aside is None and q.shared and any(x.shared and set(x.tags) & set(q.tags) and x.service == q.service for k, x in enumerate(lows) if k in taken):
                continue                               # the riser steps aside down there: its other mark is the one that comes up here
            if q.through_roof and floor in H.ROOFS:
                add(q, None, "up_dn_note", f"{q.sheet}, the floor below, says VTR: a vent through the roof", at)
            elif any(set(x.tags) & set(q.tags) and _alike(x, q) for x in here):
                same = [x for x in here if set(x.tags) & set(q.tags) and _alike(x, q)]
                far = min(math.dist(x.at, at) for x in same) / ppi
                stays(q, f"{q.sheet}, the floor below, draws it here going up, but {here_words} draws the same riser {feet(far)} away: this floor's hole is where this floor's plan draws it",
                      settled=any(set(g["m"].tags) & set(q.tags) and _alike(g["m"], q) for g in go))
            elif unused:
                stays(q, f"{q.sheet}, the floor below, says it goes up here; {unused[0]}, so whether it comes through this slab could not be seen")
            else:
                stays(q, f"{q.sheet}, the floor below, says it goes up, but {here_words} draws nothing of its kind within {SAME_PIPE_IN:.0f} in of the place: it may turn below this slab")
    for m in S.marks.get(floor, ()):
        if m.page != frame:
            other, mine = S.pages.get(m.page) or {}, S.pages.get(frame) or {}
            stays(m, f"{m.sheet} is laid on another architect's plan ({other.get('sheet_number') or 'not named'}) than this drawing ({mine.get('sheet_number') or 'not named'}), and the two were not proven to lie over each other")
    no += _loose_rows(S, floor)
    return go, no, ask, notes, sh, below


def _loose_rows(S: _Set, floor: str) -> List[dict]:
    out = []
    for x in S.loose.get(floor, ()):
        r = x["row"]
        at, there = r.get("stack_at") or r.get("tag_at"), x.get("at_arch")
        out.append({"tag": r.get("tag_id"), "service": x["service"], "count": 1, "sheet": r.get("plumbing_sheet"), "at_sheet_pt": [round(float(v), 2) for v in at] if at else None,
                    "at_pt": [round(float(v), 2) for v in there] if there and _page(r) == S.page_of.get(floor) else None, "reason": x["why"], "settled": False, "mark": bool(x.get("mark"))})
    return out


def _ends(ends: List[_Mark], answers: dict, floor: str, add, stays, ask) -> None:
    """The pipe ends a plan draws without a tag: a toilet's outlet, a branch that turns up in a wall. The drawing does not say which go through the slab,
    so one question holds them all, each with its place; the answer is "all", "none" or the ids of those that do."""
    if not ends:
        return
    ends = sorted(ends, key=lambda m: (str(m.service), m.at))
    a = answers.get("ends:" + floor)
    ids = [_id(floor, m, m.at) for m in ends]
    said = None if a is None else set(ids) if str(a).lower() in ("all", "yes") else set() if str(a).lower() in ("none", "no") else set(a) if isinstance(a, (list, tuple, set)) else None
    if said is None:
        ask.append({"id": "ends:" + floor, "text": f"The plan marks {len(ends)} pipe end{'s' if len(ends) > 1 else ''} without a tag (toilet outlets, branches in walls). Which of them go through the {_slab(floor)}?",
                    "why": "the plan does not say whether they go up or down", "sleeve_nos": [], "answer": None,
                    "choices": [{"id": i, "service": m.service, "at_pt": [round(v, 2) for v in m.at]} for i, m in zip(ids, ends)]})
    for i, m in zip(ids, ends):
        if said is not None and i in said:
            add(m, None, "person", "the plan draws a pipe end here without a tag; a person said it goes through this floor's slab", m.at)
        else:
            stays(m, "the plan draws a pipe end here without a tag, and does not say whether it goes up or down" if said is None else "a person said it does not go through this floor's slab", settled=said is not None)


def _slab(floor: str) -> str:
    return f"{H.ordinal(floor)} slab"


# ── one floor ───────────────────────────────────────────────────────────────

def _grids(S: _Set, floor: str, frame: str, grids: Dict[str, dict]) -> Dict[str, Any]:
    """The proven grid lines of this floor's framing plan on the architect's plan."""
    none = {"status": "none_printed", "why": None, "source_sheet": None, "lines": [], "checks": [], "left_out": [], "datum": None, "registration": None}
    rows = [r for r in S.members.get(floor, ()) if _page(r) == frame]
    if not rows:
        return dict(none, why="no framing plan of this floor was read")
    s = next((r["s_sheet"] for r in rows if str((r.get("s_sheet") or {}).get("page_id")) in grids), rows[0].get("s_sheet") or {})
    r = next(r for r in rows if (r.get("s_sheet") or {}).get("page_id") == s.get("page_id"))
    reg, sheet = r.get("registration") or {}, s.get("sheet_number")
    g = grids.get(str(s.get("page_id")))
    if g is None:
        return dict(none, status="not_proven", source_sheet=sheet, why=f"the grid of {sheet} was not read")
    if g["status"] != "proven" and g.get("datum") and reg.get("usable") and not reg.get("turned"):
        z = g["datum"]
        return dict(none, status="proven", source_sheet=sheet, registration=reg, why=f"{sheet} draws no grid lines; it prints X and Y at its columns, and "
                    f"{z['columns']} of the {z['of']} columns, each by its {z['names']}, give one zero point: places are given in that X and Y", datum=dict(z, at_pt=[round(v, 2) for v in to_arch(*z["at_pt"], reg)]))
    if g["status"] != "proven":
        return dict(none, status=g["status"], source_sheet=sheet, why=f"{sheet}: {g['why']}", checks=g.get("checks") or [], left_out=g.get("left_out") or [])
    if not reg.get("usable") or reg.get("turned"):
        return dict(none, status="not_proven", source_sheet=sheet, why=f"{sheet} prints a grid, but the sheet could not be lined up with the architect's plan"
                    + (f": {reg.get('refused')}" if reg.get("refused") else ""), checks=g.get("checks") or [])
    put = G.moved(g, lambda x, y: to_arch(x, y, reg))
    left = list(g["left_out"]) + [{"name": n, "why": "two lines of the sheet have this name: both are drawn, and no dimension runs to either"} for n in G.twice(put["lines"])]
    return dict(none, status="proven", source_sheet=sheet, lines=put["lines"], checks=g["checks"], left_out=left, registration=reg)


def _dist(poly: np.ndarray, p: Tuple[float, float]) -> Tuple[float, bool]:
    a = np.array([p], float)
    return float(H._edge_dist(poly, a)[0]), bool(H._inside(poly, a)[0])


def _trouble(sleeves: List[dict], members: List[dict], ppi: float) -> List[dict]:
    """What an engineer must decide: a sleeve in or at a member, near a concrete column, or in another sleeve. One line for each member."""
    found: List[dict] = []
    for m in members:
        poly = np.array(m["polygon_pt"], float)
        x0, y0, x1, y1 = poly[:, 0].min(), poly[:, 1].min(), poly[:, 0].max(), poly[:, 1].max()
        word = _BLOCKING.get(m["kind"])
        if not word:
            continue
        pad = NEAR_COLUMN_IN * ppi if word == "column" else 24.0 * ppi
        at, near = [], []
        for s in sleeves:
            x, y = s["at_pt"]
            r = _radius(s) or LEAST_HOLE_IN / 2
            far = pad + r * ppi
            if not (x0 - far <= x <= x1 + far and y0 - far <= y <= y1 + far):
                continue
            d, inside = _dist(poly, (x, y))
            gap = (-d if inside else d) / ppi - r
            tol = max(s["tolerance_in"], m["tolerance_in"] or 0.0)      # the sleeve's own holds the line-up of both sheets
            if gap <= tol:
                at.append((s["no"], gap, tol, abs(gap) > tol and gap < 0 and _radius(s) is not None or inside and d / ppi > tol))
            elif word == "column" and m.get("material") == "concrete" and gap <= NEAR_COLUMN_IN:
                near.append((s["no"], gap, tol, True))
        name = f"{word} {m['tag']}" if m.get("tag") else word
        for kind, hits in ((word, at), ("near_column", near)):
            for sure in (True, False):
                hs = [h for h in hits if h[3] is sure]
                if not hs:
                    continue
                g = min(h[1] for h in hs)
                nos = [h[0] for h in hs]
                who = _nos(nos)
                one = len(nos) == 1
                a_name = name if m.get("tag") and name.endswith(str(m["tag"])) else f"a {name}"
                if kind == "near_column":
                    text = f"{who} {'is' if one else 'are'} within {NEAR_COLUMN_IN / 12:.0f} ft of a concrete {name} (nearest {feet(g)}): a hole there weakens the slab at the column"
                elif sure:
                    text = f"{who} {'is' if one else 'are'} in {a_name}"
                else:
                    text = f"{who} {'is' if one else 'are'} at the edge of {a_name}, nearer than the drawings can be read ({feet(max(0.0, g))} clear, read to within {feet(max(h[2] for h in hs))})"
                found.append({"sleeve_nos": nos, "kind": kind, "member": m.get("id"), "overlap_in": round(-g, 2) if g < 0 else None, "gap_in": round(g, 2) if g >= 0 else None,
                              "tolerance_in": round(max(h[2] for h in hs), 2), "certain": sure, "text": text + "."})
    # sleeves in one another: a chain of them is one line
    n = len(sleeves)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i
    worst: Dict[Tuple[int, int], float] = {}
    for i in range(n):
        for j in range(i + 1, n):
            a, b = sleeves[i], sleeves[j]
            ra, rb = _radius(a) or LEAST_HOLE_IN / 2, _radius(b) or LEAST_HOLE_IN / 2
            gap = math.dist(a["at_pt"], b["at_pt"]) / ppi - ra - rb
            if gap <= 1.0:
                worst[(i, j)] = gap
                parent[find(i)] = find(j)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    for g in groups.values():
        if len(g) > 1:
            gap = min(v for (i, j), v in worst.items() if i in g)
            nos = [sleeves[i]["no"] for i in g]
            blind = [n for n in nos if _radius(sleeves[n - 1]) is None]
            text = (f"{_nos(nos)} overlap: one opening for all of them, or pipes moved apart" if gap < 0 else f"{_nos(nos)} stand less than 1 in apart: too little slab between the holes")
            if blind:
                text += f". The size of {', '.join(map(str, blind))} is not known: {'they were' if len(blind) > 1 else 'it was'} taken as the smallest hole that is formed, {Z.said(LEAST_HOLE_IN)}"
            found.append({"sleeve_nos": nos, "kind": "sleeve", "member": None, "overlap_in": round(-gap, 2) if gap < 0 else None, "gap_in": round(gap, 2) if gap >= 0 else None,
                          "tolerance_in": 0.0, "certain": not blind, "text": text + "."})
    rank = {"column": 0, "beam": 1, "wall": 2, "post": 3, "hold-down": 3, "stair": 4, "sleeve": 5, "near_column": 6}
    found.sort(key=lambda t: (not t["certain"], rank.get(t["kind"], 9), t["sleeve_nos"]))
    for k, t in enumerate(found, 1):
        t["no"] = k
    return found


def _nos(nos: Sequence[int]) -> str:
    nos = sorted(nos)
    if len(nos) == 1:
        return f"Sleeve {nos[0]}"
    runs, a = [], nos[0]
    for x, y in zip(nos, nos[1:] + [None]):
        if y != x + 1:
            runs += [f"{a}"] if a == x else [f"{a} to {x}"] if x - a > 1 else [f"{a}", f"{x}"]
            a = y
    return "Sleeves " + (", ".join(runs[:-1]) + " and " + runs[-1] if len(runs) > 1 else runs[0])


def _radius(s: dict) -> Optional[float]:
    """The hole's radius; the pipe's own when no hole is sized; None when nothing is."""
    d = s["hole"]["d_in"] or s["pipe_size"]["inches"]
    return None if d is None else d / 2


def _members(S: _Set, floor: str, frame: str, ppi: float) -> Tuple[List[dict], List[dict]]:
    out, openings = [], []
    for k, r in enumerate(S.members.get(floor, ())):
        if _page(r) != frame or r.get("placement") != "placed" or not r.get("polygon_a"):
            continue
        rms, _w = _lineup_in(r.get("registration"), ppi)
        at = r.get("attrs") or {}
        m = {"id": f"m{k}", "kind": r["element"], "tag": r.get("tag"), "polygon_pt": [[round(float(x), 2), round(float(y), 2)] for x, y in r["polygon_a"]], "material": at.get("material"),
             "sheet": (r.get("s_sheet") or {}).get("sheet_number"), "tolerance_in": rms}
        (openings if r["element"] == "slab_opening" else out).append(m)
    return out, openings


NOT_READ = ["Stud rails (shear studs) at columns are not read: check each hole near a column against them.",
            "PLUMBING ONLY. Ducts, sprinkler and standpipe risers, electrical and fire alarm are not in this drawing: their holes must be added.",
            "The floor outlets of toilets, tubs, showers and sinks are not in this drawing unless the plumbing plan marks the pipe itself.",
            "A floor drain that the plan only letters (FD) and does not draw with a drain mark that could be read is not in this drawing: check each FD on the plan."]

_TRADE = {"M": "mechanical", "H": "mechanical", "HVAC": "mechanical", "AC": "mechanical", "SP": "sprinkler", "FP": "sprinkler", "F": "sprinkler", "STP": "sprinkler", "SD": "sprinkler", "E": "electrical", "EL": "electrical"}
_TRADE_TITLE = (("sprinkler", r"SPRINKLER|STANDPIPE|FIRE PROTECTION"), ("mechanical", r"MECHANICAL|HVAC|DUCT|VENTILATION"), ("electrical", r"ELECTRICAL|LIGHTING PLAN|POWER PLAN"))


def other_sheets(pages: Sequence[dict]) -> Dict[str, Any]:
    """{"floors": {floor: [{sheet_number, title, trade}]}, "diagrams": [sheet]}: the plans of the other trades, floor by floor, and the plumbing riser diagrams. This
    drawing is made from none of them, and names them."""
    def prefix(p):
        m = re.match(r"[A-Z]+", str(p.get("sheet_number") or "").upper())
        return m.group(0) if m else ""
    sprinkler = any(prefix(p) == "SD" and (str(p.get("discipline") or "").upper() == "SP" or re.search(_TRADE_TITLE[0][1], str(p.get("sheet_title") or "").upper())) for p in pages)
    floors: Dict[str, List[dict]] = defaultdict(list)
    diagrams: List[str] = []
    for p in pages:
        title, pre = str(p.get("sheet_title") or "").upper(), prefix(p)
        if K.is_discipline(p, "P"):
            if re.search(r"\bRISERS?\b", title) and p.get("sheet_number") not in diagrams:
                diagrams.append(str(p.get("sheet_number")))
            continue
        trade = next((t for t, w in _TRADE_TITLE if re.search(w, title)), None) or (_TRADE.get(pre) if pre != "SD" or sprinkler else None)
        if not trade or pre in ("A", "S", "EN", "FA", "G", "T") or re.search(r"\bENERGY\b|\bRISER\b|\bDIAGRAM\b|\bSCHEDULE|\bNOTES?\b|\bPLOT\b", title):
            continue
        for f in K.floor_keys(p.get("sheet_title")) or (["roof"] if re.search(r"\bROOF\b", title) else []):
            if all(x["sheet_number"] != p.get("sheet_number") for x in floors[f]):
                floors[f].append({"sheet_number": p.get("sheet_number"), "title": p.get("sheet_title"), "trade": trade})
    return {"floors": {f: sorted(v, key=lambda x: str(x["sheet_number"])) for f, v in floors.items() if v}, "diagrams": sorted(diagrams)}


def _not_in(others: Optional[dict], floor: str) -> List[str]:
    """The notes of what is not in the drawing, with the sheets that hold it by name."""
    out = list(NOT_READ)
    by: Dict[str, List[str]] = defaultdict(list)
    for x in ((others or {}).get("floors") or {}).get(floor, ()):
        by[x["trade"]].append(str(x["sheet_number"]))
    if by:
        n = sum(map(len, by.values()))
        out[1] += f" {n} sheet{'s' if n > 1 else ''} of this floor {'were' if n > 1 else 'was'} not used: " + "; ".join(f"{', '.join(v)} ({t})" for t, v in sorted(by.items())) + "."
    d = (others or {}).get("diagrams") or []
    if d:
        out.append(f"Riser diagrams ({', '.join(d[:12])}{f' and {len(d) - 12} more' if len(d) > 12 else ''}) are not read: a size they print was not compared with the plan's, and a size the plan does not print is to confirm.")
    return out


def build_floors(*, plumbing: Sequence[dict], structure: Sequence[dict] = (), scales: Dict[str, float], titles: Optional[Dict[str, str]] = None, grids: Optional[Dict[str, dict]] = None, shifts: Optional[Dict[Tuple[str, str], dict]] = None,
                 rules: Sequence[dict] = (), rule: Optional[dict] = None, answers: Optional[Dict[str, Any]] = None, page_sizes: Optional[Dict[str, Any]] = None,
                 proofs: Optional[Dict[str, List[dict]]] = None, others: Optional[Dict[str, Any]] = None, project_id: Any = None, company_id: Any = None, track: str = "filed", made_at: Any = None) -> List[Dict[str, Any]]:
    """One `sleeve_floor` document for each floor the plumbing plans name, lowest first.

    `plumbing`: the stack pass's rows. `structure`: the structural pass's. `scales`: {architect's page id: points per real inch}. `titles`: {plumbing page id:
    its title}. `grids`: {framing page id: lib.plan_grid_lines.read_grids}. `shifts`: {(plan's page id, other plan's page id):
    {dx, dy, err_in, how}} two architect's plans lined up with each other. `rules`: lib.plan_sleeve_sizes.rules_in of the note sheets. `rule`: the rule a person
    picked. `answers`: {question id: answer}. `proofs`: {plumbing page id: [{by, ok, text}]} a second look at each line-up. `others`: `other_sheets` of the set. A row of a sleeve sheet is dropped."""
    S = _Set(list(plumbing), list(structure), scales, dict(titles or {}), shifts, proofs)
    answers = dict(answers or {})
    if str(answers.get("row_order") or "").lower() == "yes":
        for ms in S.marks.values():
            for m in ms:
                i, n = m.group_at or (None, None)
                if m.group and i is not None and n == len(m.group):
                    m.service, m.group = m.group[i], None
                    m.ways, m.some = Z.ways_of(m.rows[0], m.service), ()
    hole = Z.rule_for(rules, rule)
    return [_floor(S, f, hole, grids or {}, answers, page_sizes or {}, proofs or {}, others, dict(project_id=project_id, company_id=company_id, track=track, made_at=made_at))
            for f in S.floors if f in S.sheets]


def _floor(S: _Set, floor: str, rule: dict, grids: dict, answers: dict, page_sizes: dict, proofs: dict, others: Optional[dict], base: dict) -> Dict[str, Any]:
    frame = S.page_of.get(floor)
    a = S.pages.get(frame) or {}
    ppi = S.scales.get(frame or "")
    lowest = floor == S.floors[0]
    doc: Dict[str, Any] = {"contract_version": CONTRACT_VERSION, "record_type": "sleeve_floor", **base, "draft_label": DRAFT,
                           "floor": {"key": floor, "label": H.ordinal(floor), "slab": _slab(floor), "on_grade": lowest, "typical_of": K.floor_keys(a.get("sheet_title")) or None},
                           "frame": {"a_page_id": frame, "a_sheet": a.get("sheet_number"), "a_title": a.get("sheet_title"), "file_id": a.get("file_id"), "file_name": a.get("file_name"),
                                     "page_number": a.get("page_number"), "ppi": ppi, **(page_sizes.get(frame) or {})},
                           "sheets_used": _sheets_used(S, floor, ppi, proofs), "hole_rule": rule, "comparison": None}
    empty = {"tolerance": None, "grids": {"status": "not_proven", "why": None, "lines": [], "checks": [], "datum": None}, "sleeves": [], "frame_members": [], "openings": [], "trouble": [],
             "not_placed": [], "not_read": _not_in(others, floor), "other_sheets": ((others or {}).get("floors") or {}).get(floor) or [], "questions": [], "notes": [],
             "checked": _checked(S, floor, [])}
    if not frame or not ppi:
        why = "no architect's plan of this floor could be paired with the plumbing plan" if not frame else "the scale of the architect's plan was not read"
        no = [{"tag": m.tags[0] if m.tags else None, "service": m.service, "count": 1, "sheet": m.sheet, "at_sheet_pt": list(m.sheet_at), "at_pt": None, "reason": why, "settled": False, "mark": False} for m in S.marks.get(floor, ())]
        no += [dict(x, at_pt=None) for x in _loose_rows(S, floor)]
        return _counted(dict(doc, **empty, status="refused", reason=why[0].upper() + why[1:] + "."), no)
    members, openings = _members(S, floor, frame, ppi)
    go, no, ask, notes, sh, below = _through(S, floor, frame, ppi, answers, members)
    grid = _grids(S, floor, frame, grids)
    # top to bottom in bands of 5 ft, left to right: a crew walks the sheet in the order of the numbers
    go.sort(key=lambda g: (math.floor(g["at"][1] / (60.0 * ppi)), round(g["at"][0], 1), round(g["at"][1], 1), g["id"]))
    g_rms, _x = _lineup_in(grid["registration"], ppi) if grid["registration"] else (None, None)
    sleeves, tols = [], []
    for k, x in enumerate(go, 1):
        m, q = x["m"], x["low"]
        p_rms, _y = _lineup_in(m.reg, ppi)
        moved_err = (sh or {}).get("err_in", 0.0) if m.page != frame else 0.0
        parts = [3 * p_rms if p_rms is not None else 3.0, 3 * g_rms if g_rms is not None else 0.0, 3 * DRAWN_PT / ppi, moved_err]
        tol = _up_eighth(math.sqrt(sum(v * v for v in parts)))
        tols.append((parts, tol))
        size = _size(m, q)
        dims, why = None, None
        if grid["datum"]:
            dims = G.to_datum(x["at"], grid["datum"]["at_pt"], grid["datum"]["y_up"], ppi)
            for k_, d in dims.items():
                neg = d["side"] in (("left",) if k_ == "x" else ("below",) if grid["datum"]["y_up"] else ("above",))
                d["text"] = f"{d['grid']} {'-' if neg else ''}{feet(d['distance_in'])}"
        elif grid["status"] == "proven":
            dims = G.to_grid(x["at"], grid, ppi)
            why = None if dims else "no proven grid line runs beside it in both directions"
            for d in (dims or {}).values():
                d["text"] = f"{feet(d['distance_in'])} {d['side']}{' of' if d['side'] in ('left', 'right') else ''} {d['grid']}"
        else:
            why = grid["why"]
        doubt = _doubts(m, q, x)
        apart = f"the plan of the floor below draws this riser {feet(x['far'])} from here: the two plans do not agree on its place" if x["far"] is not None else None
        inside = [o for o in openings if _dist(np.array(o["polygon_pt"], float), x["at"])[1]]
        hole = Z.hole_for(size, rule)
        confirm = [c for c in (size.get("why") if size["status"] != "printed" else None, hole["why"] if size["status"] == "printed" else None,
                               "it stands in an opening the framing plan already draws in the slab: no sleeve of its own may be needed" if inside else None,
                               apart, *doubt, None if m.service else "which of these services it is, the drawing does not say") if c]
        sleeves.append({"no": k, "id": x["id"], "shape": "round", "service": m.service or "one of " + ", ".join(m.group or ["the services in its note"]),
                        "service_basis": ("the drain mark on the plan" if x["basis"] == "drain" else _basis(m) if m.service and m.rows and m.rows[0].get("pipe_systems") else
                                          "the note beside its tag" if m.service else "not known: the note names the row's services, not which pipe is which"),
                        "tag": "/".join(m.tags) or None, "at_pt": [round(x["at"][0], 2), round(x["at"][1], 2)], "pipe_size": dict(size, basis="the note beside its tag" if size["status"] == "printed" else None),
                        "hole": hole, "passes": {"status": "asked" if x["basis"] == "person" else "proven", "basis": x["basis"], "text": x["text"],
                                                  "from_above": floor, "from_below": below if q is not None else None},
                        "dims": dims, "dims_why": why, "tolerance_in": tol, "source": {"sheet": m.sheet, "at_sheet_pt": [round(v, 2) for v in m.sheet_at], "below_sheet": q.sheet if q else None},
                        "in_opening": bool(inside), "trouble": [], "confirm": confirm, "doubt": [c for c in ([apart] if apart else []) + doubt]})
    trouble = _trouble(sleeves, members, ppi)
    by_no = {s["no"]: s for s in sleeves}
    for t in trouble:
        for n in t["sleeve_nos"]:
            by_no[n]["trouble"].append(t["no"])
    ask = _questions(ask, sleeves, rule, S, floor)
    notes += _unlooked(S, floor)
    worst = max(tols, key=lambda v: v[1]) if tols else None
    tol = None if not worst else {"lineup_in": round(math.hypot(worst[0][0], worst[0][1]), 2), "scale_in": round(worst[0][2], 2), "total_in": worst[1],
                                  "how": "three times the usual error of the line-up of the plumbing plan" + (" and of the framing plan" if g_rms is not None else "")
                                  + " with the architect's plan, and what the scale of the plan can show, added as squares",
                                  "text": f"Places are read from the drawings to within {feet(worst[1])}."}
    refused = [s for s in S.sheets[floor].values() if s["why_not"]]
    status = "refused" if not sleeves and refused else "ready" if sleeves and not refused and grid["status"] == "proven" and not ask and all(s["hole"]["d_in"] for s in sleeves) else "partial"
    why = []
    if refused:
        why.append("; ".join(f"{s['sheet']} was not used: " + str(s['why_not']).removeprefix(f"{s['sheet']}: ") for s in refused))
    if grid["status"] != "proven":
        why.append(f"no dimensions: {grid['why']}")
    if not sleeves and not refused:
        why.append("no pipe on this floor's plumbing plans could be shown to go through its slab")
    grid.pop("registration")
    if lowest:
        notes.append("This is the lowest slab the plans draw: pipes through it go into the ground or the space below, and it is taken as the floor these plans call "
                     f"the {H.ordinal(floor)}.")
    return _counted(dict(doc, status=status, reason=". ".join(w[0].upper() + w[1:] for w in why) + "." if why else None, tolerance=tol, grids=grid, sleeves=sleeves, frame_members=members, openings=openings,
                         trouble=trouble, not_read=empty["not_read"], other_sheets=empty["other_sheets"], checked=_checked(S, floor, members), questions=ask, notes=notes), no)


_HOT = {"hot water", "hot water return"}


def _against(m: _Mark) -> List[Tuple[str, str]]:
    """The tags of a pipe that name another service than the one its line is drawn as: [(tag, the service the tag says)]."""
    out = []
    for r in m.rows:
        t = r.get("tag_system")
        if t and m.service and t != m.service and not {t, m.service} <= _HOT and (str(r.get("tag_id")), t) not in out:
            out.append((str(r.get("tag_id")), t))
    return out


def _basis(m: _Mark) -> str:
    bad = _against(m)
    return f"the layer its line is drawn on; its tag says {bad[0][1]}" if bad else "the pipe's layer and its tag"


def _doubts(m: _Mark, q: Optional[_Mark], x: dict) -> List[str]:
    """What is not sure of a sleeve that is drawn, beside its size: printed on the sheet, in the list and on the screen."""
    out = [x["doubt"]] if x.get("doubt") else []
    out += [f"its tag says {t} ({tag}) and its line is drawn as {m.service}" for tag, t in _against(m)]
    if _named_apart(m, q):
        out.append(f"{m.sheet} tags it {'/'.join(m.tags)}, and {q.sheet}, the floor below, tags the pipe at this place {'/'.join(q.tags)}")
    return out


def _checked(S: _Set, floor: str, members: Sequence[dict]) -> Dict[str, Any]:
    """What the sleeves of a floor were held against: {"framing": whether a framing plan could be used, "sheets", "kinds": {kind: how many}, "text"}."""
    n: Dict[str, int] = defaultdict(int)
    for m in members:
        w = _BLOCKING.get(m["kind"])
        if w:
            n[w] += 1
    sheets = sorted({str(m["sheet"]) for m in members if m.get("sheet")})
    if not n:
        had = [r for r in S.members.get(floor, ())]
        return {"framing": False, "sheets": [], "kinds": {}, "text": "NOT CHECKED against columns, walls, beams or stairs: "
                + ("the framing plan of this floor could not be used" if had else "no framing plan of this floor could be used")}
    said = [f"{k} {w}{'s' if k > 1 else ''}" for w, k in sorted(n.items(), key=lambda kv: -kv[1])]
    none = [w + "s" for w in ("column", "wall", "beam", "stair") if w not in n]
    return {"framing": True, "sheets": sheets, "kinds": dict(n), "text": f"Checked against {', '.join(said)} of {', '.join(sheets)}" + (f"; no {' and no '.join(none)} could be read there" if none else "")}


def _unlooked(S: _Set, floor: str) -> List[str]:
    out = []
    blind = sorted(str(s["sheet"]) for pid, s in S.sheets[floor].items() if pid not in S.looked[floor])
    if blind and not S.looked[floor]:
        out.append(f"Pipe marks and drains without a tag were not read on {', '.join(blind)}: check that sheet for them, or read the drawings again.")
    if S.round_marks[floor]:
        n = S.round_marks[floor]
        out.append(f"{n} more round mark{'s' if n > 1 else ''} on the plumbing plans of this floor (valves, meters, fixture outlets) carr{'y' if n > 1 else 'ies'} no pipe tag and {'are' if n > 1 else 'is'} not drawn.")
    return out


def _size(m: _Mark, q: Optional[_Mark]) -> Dict[str, Any]:
    got = []
    for mark, way in ((m, Z.DOWN), (q, Z.UP)):
        for r in (mark.rows if mark else ()):
            if m.page != mark.page and way == Z.DOWN:
                continue
            s = Z.pipe_size(r, m.service, way)
            if s["status"] != "printed" and way == Z.DOWN and m.ways == (Z.UP,):
                continue
            got.append(dict(s, sheet=r.get("plumbing_sheet")))
    if not m.rows and m.size_text:
        v = Z.inches(re.sub(r"[\"”]", "", str(m.size_text)))
        if v in Z.NOMINAL:
            got.append({"status": "printed", "inches": v, "text": Z.said(v), "quote": str(m.size_text), "why": None, "sheet": m.sheet})
    if m.through_roof and not q:
        got = [dict(Z.pipe_size(r, m.service, Z.UP), sheet=r.get("plumbing_sheet")) for r in m.rows]
    if m.service is None and m.group:
        return {"status": "to_confirm", "inches": None, "text": None, "quote": None, "sheet": m.sheet, "why": "the plan prints no size beside it, and does not say which pipe of the row it is"}
    out = Z.agreed(got)
    out.setdefault("sheet", m.sheet)
    if out["status"] == "printed" and _named_apart(m, q):          # two names at one place: the size must stand on both plans
        own = sorted({p["inches"] for r in m.rows for p in Z.note_lines(r) if p["inches"] and Z.DOWN in p["ways"]})
        if own != [out["inches"]]:
            return dict(out, status="to_confirm", inches=None, text=None, why=(f"{m.sheet} prints {' and '.join(map(Z.said, own))} at {'/'.join(m.tags)}, and " if own else "")
                        + f"{q.sheet}, the floor below, {Z.said(out['inches'])} at {'/'.join(q.tags)}")
    return out


def _questions(ask: List[dict], sleeves: List[dict], rule: dict, S: _Set, floor: str) -> List[dict]:
    out = []
    if rule["source"] == "none" and sleeves:
        out.append({"id": "hole_rule", "text": "How much larger than the pipe is the hole? The app suggests: " + Z.SUGGESTED["text"] + " (the app's suggestion, not the engineer's).",
                    "why": rule["why"], "sleeve_nos": [s["no"] for s in sleeves if s["pipe_size"]["status"] == "printed"], "answer": None})
    rows = [s["no"] for s in sleeves if s["service"].startswith("one of ")]
    if any(m.group for m in S.marks.get(floor, ())):
        ex = next((m for m in S.marks[floor] if m.group and m.tags), None) or next(m for m in S.marks[floor] if m.group)
        out.append({"id": "row_order", "text": f"{ex.sheet} draws the pipes of riser {'/'.join(ex.tags) or 'with no tag'} side by side with one note ({', '.join(ex.group)}), and other risers the same way. "
                    "Do the pipes stand in the order of the note, on every floor?",
                    "why": "the drawing does not say which pipe of the row is which. If you are not sure, leave it open: a wrong yes gives pipes the wrong service and size", "sleeve_nos": rows, "answer": None,
                    "at_pt": [round(v, 2) for v in ex.at] if ex.page == S.page_of.get(floor) else None})
    return out + ask


def _sheets_used(S: _Set, floor: str, ppi: Optional[float], proofs: dict) -> List[dict]:
    from lib.plan_sheet import PT_PER_INCH
    k = PT_PER_INCH / ppi if ppi else 1.0

    def view(reg, why):
        reg = reg or {}
        return {"usable": bool(reg.get("usable")) and not why, "scale": reg.get("scale") or 1.0, "dx": reg.get("dx"), "dy": reg.get("dy"),
                "rms_in": None if reg.get("rms_in") is None else round(reg["rms_in"] * k, 2), "max_in": None if reg.get("max_in") is None else round(reg["max_in"] * k, 2),
                "margin": reg.get("margin"), "anchor_fraction": reg.get("anchor_fraction"), "why_not": why, "proofs": []}
    out = []
    for pid, s in sorted(S.sheets.get(floor, {}).items(), key=lambda kv: str(kv[1]["sheet"])):
        lu = view(s["reg"], s["why_not"])
        if lu["usable"]:
            lu["proofs"].append({"by": "corners", "ok": True, "text": f"{(s['reg'] or {}).get('anchors')} corners of the architect's walls fall on this sheet's"})
        lu["proofs"] += proofs.get(pid) or []
        out.append({"role": "plumbing", "sheet_number": s["sheet"], "title": S.titles.get(pid), "file_name": s["file"], "page_number": s["page"], "page_id": pid, "lineup": lu})
    seen = set()
    for r in S.members.get(floor, ()):
        sh = r.get("s_sheet") or {}
        if sh.get("page_id") in seen:
            continue
        seen.add(sh.get("page_id"))
        reg = r.get("registration") or {}
        out.append({"role": "framing", "sheet_number": sh.get("sheet_number"), "title": sh.get("sheet_title"), "file_name": sh.get("file_name"), "page_number": sh.get("page_number"),
                    "page_id": sh.get("page_id"), "lineup": view(reg, None if reg.get("usable") else reg.get("refused") or r.get("refused") or "it could not be lined up")})
    return out


def _counted(doc: dict, no: List[dict]) -> dict:
    no = sorted(no, key=lambda n: (str(n["reason"]), str(n["sheet"]), str(n["tag"]), n["at_sheet_pt"] or [0, 0]))
    s = doc["sleeves"]
    return dict(doc, not_placed=no, counts={"placed": len(s), "sized": sum(1 for x in s if x["hole"]["d_in"]), "to_confirm": sum(1 for x in s if x["confirm"]),
                                            "trouble": len({n for t in doc["trouble"] for n in t["sleeve_nos"]}), "not_placed": sum(1 for n in no if not n["settled"]), "settled": sum(1 for n in no if n["settled"])})


# ── what the sheets themselves must say (the only step that opens pages) ────

#: a printed word of the architect's plan found again on the plumbing sheet's underlay: how near (real inches), how many, what share
WORD_IN, WORDS_MIN, WORDS_SHARE = 6.0, 5, 0.8


def words_agree(a_words: Sequence[tuple], p_words: Sequence[tuple], reg: dict, ppi: float) -> Optional[Dict[str, Any]]:
    """A second look at a line-up, by print: the room names both sheets print must stand at the same places. {by, ok, text}; None when too few names are on
    both to say. Words are (text, x, y)."""
    def names(ws):
        out = defaultdict(list)
        for t, x, y, *_ in ws:
            if re.fullmatch(r"[A-Z][A-Z/&.\-]{3,}", str(t).upper()):
                out[str(t).upper()].append((x, y))
        return out
    A, B = names(a_words), names([(w[0], *to_arch(w[1], w[2], reg)) for w in p_words])
    reach, near, off = 120.0 * ppi, [], 0
    for t in sorted(set(A) & set(B)):
        for q in B[t]:
            d = min(math.dist(q, p) for p in A[t])
            if d <= reach:
                near.append(d / ppi)
            else:
                off += 1
    if len(near) < WORDS_MIN:
        return None
    n = sum(1 for d in near if d <= WORD_IN)
    if n >= WORDS_SHARE * len(near):
        return {"by": "room names", "ok": True, "text": f"{n} of {len(near)} words both sheets print stand at the same place (within {WORD_IN:.0f} in)"}
    # words written by the plumber at his own places prove nothing against the line-up; words that all stand off by ONE step do
    return None if n >= 3 else _stepped(A, B, reach, ppi)


def _stepped(A, B, reach, ppi) -> Optional[Dict[str, Any]]:
    v = np.array([(q[0] - p[0], q[1] - p[1]) for t in sorted(set(A) & set(B)) for q in B[t] for p in A[t] if math.dist(p, q) <= reach])
    if not len(v):
        return None
    best = max((int((np.hypot(*(v - w).T) <= 2.0 * ppi).sum()), tuple(w)) for w in v)
    n = sum(len(B[t]) for t in set(A) & set(B))
    if best[0] >= max(WORDS_MIN, WORDS_SHARE * n) and math.hypot(*best[1]) > WORD_IN * ppi:
        return {"by": "room names", "ok": False, "text": f"the room names both sheets print stand {feet(math.hypot(*best[1]) / ppi)} apart when the sheets are laid over each other: the line-up is wrong"}
    return None


def read_sheets(*, plumbing: Sequence[dict], structure: Sequence[dict], scales: Dict[str, float], pages: Sequence[dict], open_page, progress=None) -> Dict[str, Any]:
    """What `build_floors` needs beside the stored rows, read once and stored with them: {"scales", "titles", "grids", "rules", "proofs", "shifts",
    "page_sizes"}. `pages`: the set's page references; `open_page(ref)`: the page (lib.plan_page.PlanPage's face). A page that will not open is left out.
    `progress(done, of, text)` after each page."""
    from lib.plan_structural_concrete import printed_scales
    refs = {str(p.get("page_id")): p for p in pages}
    titles = {k: str(p.get("sheet_title") or "") for k, p in refs.items()}
    S = _Set(list(plumbing), list(structure), scales, titles)
    out: Dict[str, Any] = {"scales": dict(S.scales), "titles": {}, "grids": {}, "rules": [], "proofs": {}, "shifts": {}, "page_sizes": {}, "others": other_sheets(pages)}
    frames = {pid: ref for pid, ref in S.pages.items()}
    framing = {str(r["s_sheet"]["page_id"]): r["s_sheet"] for r in S.structure if (r.get("s_sheet") or {}).get("page_id")}
    p_sheets = {pid: (f, sh) for f in S.sheets for pid, sh in S.sheets[f].items()}
    notes = {k: p for k, p in refs.items() if K.is_discipline(p, "P") and k not in p_sheets}
    notes.update({str(p.get("page_id")): p for p in K.structural_notes_pages(pages) if str(p.get("page_id")) not in framing})
    todo = [("a", k, refs.get(k, v)) for k, v in sorted(frames.items())] + [("s", k, refs.get(k, v)) for k, v in sorted(framing.items())]
    todo += [("p", k, refs.get(k) or {"page_id": k, "file_name": v[1]["file"], "page_number": v[1]["page"], "sheet_number": v[1]["sheet"]}) for k, v in sorted(p_sheets.items())]
    todo += [("n", k, v) for k, v in sorted(notes.items())]
    a_words: Dict[str, list] = {}
    printed: Dict[str, List[float]] = {}
    for i, (kind, pid, ref) in enumerate(todo):
        try:
            pg = open_page(ref)
        except Exception:
            pg = None
        if pg is not None:
            try:
                if kind == "a":
                    if pid not in out["scales"]:
                        v = _one_scale(pg)
                        if v:
                            out["scales"][pid] = v
                        else:
                            printed[pid] = _all_scales(pg)
                    a_words[pid] = [tuple(w[:3]) for w in pg.words]
                    out["page_sizes"][pid] = {"page_w_pt": round(float(pg.width), 2), "page_h_pt": round(float(pg.height), 2), "rotation": int(getattr(pg, "rotation", 0) or 0)}
                elif kind == "s":
                    g = G.read_grids(pg, sorted(printed_scales(pg)))
                    if g["status"] != "proven":
                        cols = [r["polygon_s"] for r in S.structure if r.get("element") == "column" and r.get("polygon_s") and str(r["s_sheet"].get("page_id")) == pid]
                        g["datum"] = G.read_datum(pg.directed_word_boxes, cols, _one_scale(pg))
                    out["grids"][pid] = g
                    k_ = g["ppi"] if g["status"] == "proven" else _one_scale(pg)
                    lined = {_page(r): r.get("registration") for r in S.structure if str((r.get("s_sheet") or {}).get("page_id")) == pid}
                    _by_lineup(out["scales"], [k_] if k_ else _all_scales(pg), lined.items(), printed)
                elif kind == "p":
                    sh = p_sheets[pid][1]
                    out["rules"] += Z.rules_in(Z.text_of_words(pg.directed_word_boxes), ref.get("sheet_number"))
                    if pid in titles:
                        out["titles"][pid] = titles[pid]
                    k_ = _one_scale(pg)
                    _by_lineup(out["scales"], [k_] if k_ else _all_scales(pg), [(sh["a_page"], sh["reg"])], printed)
                    if (sh["reg"] or {}).get("usable") and sh["a_page"] in a_words and out["scales"].get(sh["a_page"]):
                        got = words_agree(a_words[sh["a_page"]], [tuple(w[:3]) for w in pg.words], sh["reg"], out["scales"][sh["a_page"]])
                        if got:
                            out["proofs"][pid] = [got]
                else:
                    out["rules"] += Z.rules_in(Z.text_of_words(pg.directed_word_boxes), ref.get("sheet_number"))
            finally:
                try:
                    pg.close()
                except Exception:
                    pass
        if progress:
            progress(i + 1, len(todo), f"{ref.get('sheet_number') or 'sheet'} read")
    out["shifts"] = _plan_shifts(S, out["scales"], refs, open_page, printed)
    return out


def _one_scale(pg) -> Optional[float]:
    """Points per real inch of the one scale a sheet prints; None when it prints none, or two."""
    from lib.plan_sleeves import page_scale
    from lib.plan_structural_concrete import printed_scales
    sc = printed_scales(pg)
    return next(iter(sc)) if len(sc) == 1 else page_scale(pg)[0] if not sc else None


def _all_scales(pg) -> List[float]:
    """Every scale a sheet prints (its plan's, a detail's), in points per real inch."""
    from lib.plan_scale import find_scale_notes
    return sorted({round(n.pt_per_in, 4) for n in find_scale_notes(list(pg.directed_word_boxes)) if n.pt_per_in})


def _by_lineup(scales: Dict[str, float], ppis: Sequence[float], pairs, printed: Dict[str, List[float]]) -> None:
    """The scale of a plan whose own was not read, from the sheet lined up with it (times what that sheet had to be stretched by). When either prints
    several scales, the plan's is the one that both of them print; when that is not exactly one, it stays unread."""
    for pid, reg in pairs:
        if not pid or pid in scales or not (reg or {}).get("usable"):
            continue
        k = float(reg.get("scale") or 1.0)
        got = [v * k for v in ppis]
        if printed.get(pid):
            got = [v for v in printed[pid] if any(abs(v - g) <= 2e-3 * v for g in got)]
        if len(got) == 1:
            scales[pid] = round(got[0], 6)


def _plan_shifts(S: _Set, scales: Dict[str, float], refs: Dict[str, dict], open_page, printed: Dict[str, List[float]]) -> Dict[Tuple[str, str], dict]:
    """Two neighbouring floors' plans that neither columns nor tagged pipes tie together, lined up with each other by the walls they share."""
    from lib.plan_sheet import PT_PER_INCH, load_sheet, register_offset
    S.scales = {str(k): v for k, v in scales.items()}
    order = [f for f in S.floors if f in S.sheets and S.page_of.get(f)]
    pairs = [(S.page_of[b], S.page_of[a]) for a, b in zip(order, order[1:]) if S.page_of[a] != S.page_of[b]]
    if BELOW_SLAB in S.sheets and order:
        low = next((sh["a_page"] for sh in S.sheets[BELOW_SLAB].values() if sh["a_page"]), None)
        if low and low != S.page_of[order[0]]:
            pairs.append((S.page_of[order[0]], low))
    sheets: Dict[str, Any] = {}

    def sheet(pid):
        if pid not in sheets:
            try:
                pg = open_page(refs.get(pid) or S.pages[pid])
                try:
                    sheets[pid] = load_sheet(pg)
                finally:
                    pg.close()
            except Exception:
                sheets[pid] = None
        return sheets[pid]
    out: Dict[Tuple[str, str], dict] = {}
    for a, b in pairs:
        pa, pb = S.scales.get(a), S.scales.get(b)
        # a plan that prints two scales (its own and a detail's) has the one at which it lies on the next floor's plan line for line
        if not pa and pb and any(abs(v - pb) <= 1e-3 for v in printed.get(a, ())):
            pa = pb
        elif not pb and pa and any(abs(v - pa) <= 1e-3 for v in printed.get(b, ())):
            pb = pa
        if not pa or not pb or abs(pa - pb) > 1e-6:
            continue
        S.scales.update({a: pa, b: pb})
        S._shift.pop((a, b), None)
        if S.shift(a, b):
            scales.update({a: pa, b: pb})
            continue
        S.scales = dict(scales)
        if not sheet(a) or not sheet(b):
            continue
        try:
            reg = register_offset(sheet(a), sheet(b))
        except Exception:
            continue
        if reg.get("usable") and not reg.get("turned") and abs(float(reg.get("scale") or 1.0) - 1.0) < 1e-6:
            scales.setdefault(a, pa)
            scales.setdefault(b, pb)
            S.scales = dict(scales)
            out[(a, b)] = {"dx": float(reg["dx"]), "dy": float(reg["dy"]), "err_in": 3 * float(reg.get("rms_in") or 1.0) * PT_PER_INCH / pa,
                           "how": f"{reg.get('anchors')} corners of the walls stand at the same places on both plans"}
    return out


__all__ = ["build_floors", "read_sheets", "words_agree", "feet", "of_a_sleeve_sheet", "other_sheets", "CONTRACT_VERSION", "DRAFT"]
