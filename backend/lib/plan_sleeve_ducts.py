"""THE HOLES OF DUCTS, SPRINKLER AND STANDPIPE RISERS, floor by floor, beside the pipes' sleeves and never counted with them.

`read_sheets` opens the mechanical and sprinkler plans once and keeps what they draw going up or down (lib.plan_duct_marks) with each sheet's own line-up on
the architect's plan of its floors. `add` puts them on the floors' documents: "ducts" (D-1, D-2 ..) and "duct_info" (what was read, what is not placed and
why, what an engineer must decide).

Which slab a duct goes through:
  - the plan of floor N says it goes DN: slab N;
  - the plan of the floor below says it goes UP, and plan N draws it at the same place, with a note of its own or with none: slab N;
  - the plan of the floor below says UP and plan N draws nothing there: a person is asked;
  - it only starts here (UP): not this slab.
A register, a damper or a unit has no size with a direction and is never a hole. A duct inside an opening the framing plan draws has its hole there already.
A size is the one printed for the way the duct crosses the slab; where the two plans print two sizes, it is to confirm.

Pure but for `read_sheets`."""
from __future__ import annotations

import hashlib
import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash_holes as H
from lib import plan_duct_marks as D
from lib import plan_grid_lines as G
from lib import plan_sheet_kind as K
from lib import plan_sleeve_places as P
from lib import plan_sleeve_sizes as Z
from lib.plan_stacks import to_arch

MECHANICAL, SPRINKLER = "mechanical", "sprinkler"
#: what a printed size and the drawn outline may differ by and still be one (real inches)
DRAWN_IN = 1.25
#: a hole nearer than this to another leaves too little slab between them
BETWEEN_IN = 1.0
#: the least a hole for a duct without a printed size takes up when it is held against columns and walls
LEAST_DUCT_IN = 6.0
#: a pipe this large or larger gets the larger gap of the sprinkler standard
LARGE_PIPE_IN = 4.0
#: how much larger than a duct the app suggests its hole (one inch on every side), and the question that asks
SUGGESTED_IN, DUCT_RULE = 2.0, "duct_rule"
#: corners this near lie on each other (points); how far beside the lined-up part of a sheet a mark may still stand, as a share of its size
ON_PT, AROUND = 1.5, 0.12
#: a duct of one size that one plan ends and the next begins within this is likely one duct drawn at two places (real inches)
STEP_IN = 120.0
MAKER = "confirm the size of the hole with the maker of the fire damper"
QUAKE = "the sprinkler standard asks for a hole 4 in larger than a pipe of 4 in and up (2 in for smaller pipes) where the building must resist earthquakes: confirm with the sprinkler contractor"

_NOT_A_PLAN = re.compile(r"\bENERGY\b|\bRISER\b|\bDIAGRAMS?\b|\bSCHEDULES?\b|\bNOTES?\b|\bPLOT\b|\bDETAILS?\b|\bSPECIFICATIONS?\b|\bLEGENDS?\b|\bSECTIONS?\b|\bELEVATIONS?\b|\bSITE\b|\bCOVER\b|\bINDEX\b|\bENLARGED\b|\bPARTIAL\b")


# ── which sheets ───────────────────────────────────────────────────────────

def trade_sheets(pages: Sequence[dict]) -> List[Dict[str, Any]]:
    """The mechanical and sprinkler sheets that are, or may be, the plan of a floor: [{page_id, sheet, title, trade, floors, ref}]. `floors` is [] for a sheet
    without a title: what it is, the sheet itself must say."""
    def prefix(p):
        m = re.match(r"[A-Z]+", str(p.get("sheet_number") or "").upper())
        return m.group(0) if m else ""
    sprinkler = any(prefix(p) == "SD" and (str(p.get("discipline") or "").upper() == "SP" or re.search(P._TRADE_TITLE[0][1], str(p.get("sheet_title") or "").upper())) for p in pages)
    out = []
    for p in pages:
        title, pre = str(p.get("sheet_title") or "").upper(), prefix(p)
        if K.is_discipline(p, "P") or re.search(r"\bSLEEVES?\b", title) or pre in ("A", "S", "EN", "FA", "G", "T"):
            continue
        trade = next((t for t, w in P._TRADE_TITLE if re.search(w, title)), None) or (P._TRADE.get(pre) if pre != "SD" or sprinkler else None)
        if trade not in (MECHANICAL, SPRINKLER) or _NOT_A_PLAN.search(title):
            continue
        fs = _floors_said(title)
        if title and not fs:
            fs = None
        out.append({"page_id": str(p.get("page_id")), "sheet": p.get("sheet_number"), "title": p.get("sheet_title"), "trade": trade, "floors": fs or [], "named": bool(fs), "ref": p})
    return out


def _floors_said(title: Optional[str]) -> List[str]:
    t = str(title or "").upper()
    return K.floor_keys(title) or (["roof"] if re.search(r"\bROOF\b", t) else [])


def _titles_on(pg) -> List[Tuple[str, List[str], Tuple[float, float]]]:
    """The titles printed under the plans of a sheet: [(words, floors, place)]. One title is counted once however often it is printed."""
    out: Dict[Tuple[str, ...], Tuple[str, List[str], Tuple[float, float]]] = {}
    for q in D._word_lines(pg):
        t = D.norm(q["text"])
        if len(t) <= 90 and re.search(r"\bPLANS?\b", t) and not _NOT_A_PLAN.search(t):
            fs = _floors_said(t)
            if fs:
                b = q["box"]
                out.setdefault(tuple(fs), (q["text"], fs, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)))
    return list(out.values())


# ── the only step that opens pages ─────────────────────────────────────────

def read_sheets(held: Dict[str, Any], pages: Sequence[dict], open_page, progress=None) -> Dict[str, Any]:
    """{"sheets": [{page_id, sheet, title, trade, floors, regs: {architect's page id: line-up}, marks, lost, boxes, rings, why_not}]}: what the mechanical and
    sprinkler plans draw, kept with the reading. A sheet that cannot be used is in the list with the reason."""
    from lib.plan_sheet import load_sheet
    from lib.plan_stacks import _reg_view, register_pair
    sheets = trade_sheets(pages)
    if not sheets:
        return {"sheets": []}
    S = _set_of(held)
    refs = {str(p.get("page_id")): p for p in pages}
    arch: Dict[str, Any] = {}

    def plan(pid):
        if pid not in arch:
            try:
                pg = open_page(refs.get(pid) or S.pages[pid])
                try:
                    arch[pid] = (load_sheet(pg), [tuple(w[:3]) for w in pg.words])
                finally:
                    pg.close()
            except Exception:
                arch[pid] = None
        return arch[pid]
    out = []
    for i, s in enumerate(sheets):
        row = {k: s[k] for k in ("page_id", "sheet", "title", "trade", "floors")}
        row.update(regs={}, marks=[], lost=[], boxes=[], rings=[], why_not=None, file_name=s["ref"].get("file_name"), page_number=s["ref"].get("page_number"))
        out.append(row)
        try:
            pg = open_page(s["ref"])
        except Exception:
            row["why_not"] = "the sheet could not be opened"
            continue
        try:
            said = _titles_on(pg)
            if not row["floors"] and len(said) == 1:
                row["floors"], row["title"] = said[0][1], said[0][0]
            elif not row["floors"] and not said:
                row["why_not"] = "its title names no floor that could be read"
            elif len(said) > 1 and not any(set(row["floors"]) == set(fs) for _t, fs, _p in said):
                row["why_not"] = f"it draws {len(said)} plans on one sheet ({'; '.join(t for t, _f, _p in said[:4])})"
                row["floors"] = row["floors"] or sorted({f for _t, fs, _p in said for f in fs}, key=lambda f: (P.floor_rank(f), f))
            got = D.read(pg, s["trade"] == MECHANICAL)
            row.update({k: got[k] for k in ("marks", "lost", "boxes", "rings")})
            if row["why_not"] is None:
                mine = load_sheet(pg)
                words = [tuple(w[:3]) for w in pg.words]
                for a_pid in sorted({S.page_of[f] for f in row["floors"] if S.page_of.get(f)}):
                    a = plan(a_pid)
                    if not a:
                        continue
                    try:
                        reg, ok, why = register_pair(a[0], mine)
                        if not ok:                          # drawn at another scale than the architect's: the stack pass's own second look
                            ap = open_page(refs.get(a_pid) or S.pages[a_pid])
                            try:
                                reg = _other_size(reg, ap, pg, a[0], mine)
                            finally:
                                ap.close()
                            ok, why = bool(reg.get("usable")), [reg["refused"]] if reg.get("refused") else []
                    except Exception as e:
                        row["regs"][a_pid] = {"usable": False, "refused": f"it could not be lined up ({type(e).__name__})"}
                        continue
                    v = dict(_reg_view(reg, ok, why), refused=reg.get("refused"), fitted=reg.get("fitted"), area=_area(a[0], mine, reg) if ok else None)
                    ppi = held["scales"].get(a_pid)
                    if ok and reg.get("turned"):
                        v.update(usable=False, refused="it is drawn turned")
                    proof = P.words_agree(a[1], words, reg, ppi) if ok and ppi else None
                    if proof and not proof["ok"]:
                        v.update(usable=False, refused=proof["text"])
                    row["regs"][a_pid] = v
        except Exception as e:
            row["why_not"] = f"the sheet could not be read ({type(e).__name__})"
        finally:
            try:
                pg.close()
            except Exception:
                pass
        if progress:
            progress(i + 1, len(sheets), f"{s['sheet'] or 'sheet'} read")
    return {"sheets": out}


def _area(A, B, reg) -> Optional[List[float]]:
    """The part of a sheet that really lies on this floor's plan: the box round its corners that fall on the architect's. A sheet may draw two plans, a detail and
    a table; the line-up speaks of the one part only."""
    from scipy.spatial import cKDTree
    a, b = np.asarray(A["corners"], float).reshape(-1, 2), np.asarray(B["corners"], float).reshape(-1, 2)
    if not len(a) or not len(b):
        return None
    k = float(reg.get("scale") or 1.0)
    hit = cKDTree(a).query(b * k - (reg["dx"], reg["dy"]), distance_upper_bound=ON_PT)[0] < ON_PT
    if hit.sum() < 20:
        return None
    lo, hi = np.percentile(b[hit], [2, 98], axis=0)
    return [round(float(v), 1) for v in (*lo, *hi)]


def _off_area(area, p) -> float:
    """How far a point stands outside the part of the sheet a line-up speaks of, as a share of that part's size."""
    x0, y0, x1, y1 = area
    return math.hypot(max(x0 - p[0], 0.0, p[0] - x1) / max(x1 - x0, 1.0), max(y0 - p[1], 0.0, p[1] - y1) / max(y1 - y0, 1.0))


def _other_size(reg, arch_page, page, A, B) -> dict:
    """The line-up of a sheet that does not lie on the architect's plan as drawn: at the scales the two print, else at the size it is really printed (a plan
    fitted to its paper is not at the scale it states). A size chosen freely must fit clearly better than the usual rule asks."""
    from lib import plan_fit_scale as FS
    from lib.plan_lineup import ScaledPage, at_one_scale
    from lib.plan_sheet import load_sheet
    from lib.plan_stacks import register_pair
    again = lambda q: register_pair(A, load_sheet(q))[0]
    got = at_one_scale(dict(reg, turned=None), arch_page, page, again)
    if got.get("usable"):
        return got
    k = FS.fit(A["corners"], B["corners"])
    if k:
        fit = dict(again(ScaledPage(page, k)), scale=k)
        if FS.proven(fit):
            return dict(fit, fitted=_stated(arch_page, page, k))
    return reg if reg.get("turned") else got


def _stated(arch_page, page, k: float) -> str:
    """How the size a sheet is printed at compares with the scale it states."""
    from lib.plan_structural_concrete import printed_scales
    try:
        a, o = (sorted(printed_scales(p)) for p in (arch_page, page))
    except Exception:
        a = o = []
    if len(a) == 1 and len(o) == 1 and abs(a[0] / o[0] / k - 1.0) > 0.005:
        off = a[0] / o[0] / k - 1.0
        return f"is printed {abs(off) * 100:.0f} % {'smaller' if off < 0 else 'larger'} than the scale it states: do not measure it with a ruler. Its places here come from laying it on the architect's plan at its real size"
    return "was laid on the architect's plan at the size it is really printed, not at a scale it states"


def _set_of(held: Dict[str, Any]) -> "P._Set":
    shifts = held.get("shifts") or {}
    shifts = shifts if isinstance(shifts, dict) else {(a, b): v for a, b, v in shifts}
    return P._Set(list(held["plumbing"]), list(held["structure"]), held["scales"], dict(held.get("titles") or {}), shifts, held.get("proofs"), held.get("named") or (), held.get("unnamed") or (), held.get("beams"))


# ── one floor's marks ──────────────────────────────────────────────────────

class _Duct:
    __slots__ = ("trade", "sheet", "page", "at", "sheet_at", "w", "h", "d", "turn", "says", "tag", "note", "service", "alike", "reg", "short", "used", "more", "shape", "chute", "sizes", "unread", "loose")

    def __init__(self, **k):
        for n in self.__slots__:
            setattr(self, n, k.get(n))

    @property
    def name(self) -> str:
        what = {"standpipe": "standpipe", "combined": "combined standpipe and sprinkler riser", "sprinkler": "sprinkler riser"}.get(self.service, "sprinkler pipe") if self.trade == SPRINKLER else "duct"
        return f"{what} {self.tag}" if self.tag else what


def _plain(why: str) -> str:
    """A reason of the line-up, said for somebody who builds."""
    from lib.plan_clash_pages import is_program, plain_reason
    return plain_reason(why) if is_program(why) else why


def _number(f: str) -> Optional[int]:
    n = P._numbered(f)
    return n[1] if n else None


def _said_of(says: Sequence[dict], floor: str) -> Dict[str, Optional[Tuple[str, Tuple[float, ...]]]]:
    """{way: (kind, size) or None} of the lines of a note that speak of this floor."""
    out: Dict[str, Any] = {}
    for s in says:
        if s["floors"] and _number(floor) not in s["floors"]:
            continue
        size = (s["kind"], tuple(s["size"])) if s.get("size") else None
        if s["way"] not in out or out[s["way"]] is None:
            out[s["way"]] = size
    return out


class _Trades:
    """The marks of every floor on that floor's own plan."""

    def __init__(self, S: "P._Set", sheets: Sequence[dict]):
        self.S, self.sheets = S, sheets
        self.marks: Dict[Tuple[str, str], List[_Duct]] = defaultdict(list)
        self.lost: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        self.spots: Dict[Tuple[str, str], List[Tuple[Tuple[float, float], Tuple[float, ...], str]]] = defaultdict(list)
        self.used: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        self.unused: Dict[Tuple[str, str], List[Tuple[dict, str]]] = defaultdict(list)
        for sh in sheets:
            for f in sh["floors"]:
                self._floor(sh, f)

    def _floor(self, sh, f):
        key, pid = (f, sh["trade"]), self.S.page_of.get(f)
        ppi, reg = self.S.scales.get(pid or ""), sh["regs"].get(pid or "") or {}
        why = sh["why_not"] or (None if reg.get("usable") else str(reg.get("refused") or ("; ".join(reg.get("why_not") or ())) or "it could not be lined up with the architect's plan") if reg else
                                "no architect's plan of this floor could be used")
        if why is None and not ppi:
            why = "the scale of the architect's plan was not read"
        why = _plain(why) if why else None
        if why:
            self.unused[key].append((sh, why))
            for m in list(sh["marks"]) + list(sh["lost"]):
                says = _said_of(m["says"], f)
                if says:
                    self.lost[key].append({"sheet": sh["sheet"], "tag": m.get("tag"), "note": " / ".join(m["lines"]), "says": says, "at_sheet": m["at"], "at": None, "service": m.get("service"),
                                           "why": f"{sh['sheet']} was not used: {str(why).removeprefix(str(sh['sheet']) + ': ')}"})
            return
        self.used[key].append(sh)
        areas = {p: r["area"] for p, r in sh["regs"].items() if r.get("usable") and r.get("area")}

        def here(p) -> Optional[bool]:
            """True: drawn on this floor's plan. False: on the plan of another floor of this sheet. None: on neither."""
            if pid not in areas:
                return True
            own = _off_area(areas[pid], p)
            if own > 0.02 and any(_off_area(v, p) < own - 0.02 for q, v in areas.items() if q != pid):
                return False
            return True if own <= AROUND else None if len(areas) == len({self.S.page_of.get(x) for x in sh["floors"]}) else False
        away = [m for m in list(sh["marks"]) + list(sh["lost"]) if here(m["at"]) is None and _said_of(m["says"], f)]
        for m in away:
            self.lost[key].append({"sheet": sh["sheet"], "tag": m.get("tag"), "note": " / ".join(m["lines"]), "says": _said_of(m["says"], f), "at_sheet": m["at"], "at": None, "service": m.get("service"),
                                   "why": "it is drawn beside the part of the sheet that lies on the architect's plan of this floor"})
        k = float(reg.get("scale") or 1.0) / ppi
        put = lambda x, y: to_arch(x, y, reg)
        for b in (b for b in sh["boxes"] if here(b["at"])):
            self.spots[key].append((put(*b["at"]), (b["w"] * k, b["h"] * k), sh["sheet"]))
        for r in (r for r in sh["rings"] if here(r[:2])) if sh["trade"] == SPRINKLER else ():
            self.spots[key].append((put(r[0], r[1]), (2 * r[2] * k,), sh["sheet"]))
        got: List[_Duct] = []
        for m in (m for m in sh["marks"] if here(m["at"])):
            got.append(self._mark(sh, f, reg, k, m, None))
        for m in (m for m in sh["lost"] if here(m["at"])):
            near = m.get("near")
            says = _said_of(m["says"], f)
            if not says:
                continue
            if near and m["why"].startswith("its leader ends at no") and any(v and _same_size((v[0], v[1]), ("rect", (near["w"] * k, near["h"] * k))) for v in says.values()):
                got.append(self._mark(sh, f, reg, k, dict(m, **{x: near[x] for x in ("at", "shape", "w", "h", "turn")}), near["off"] * k))
                continue
            self.lost[key].append({"sheet": sh["sheet"], "tag": m.get("tag"), "note": " / ".join(m["lines"]), "says": says, "at_sheet": m["at"], "at": put(*m["at"]), "why": m["why"], "service": m.get("service")})
        for m in got:
            if m is None or not m.says:
                continue
            same = next((o for o in self.marks[key] if math.dist(o.at, m.at) <= 1.0 * ppi), None)
            if same is None:
                self.marks[key].append(m)
            else:                                       # one outline with two notes: each says its own floors or its own way
                for w, v in m.says.items():
                    same.says[w] = same.says.get(w) or v
                same.unread = {w for w in same.unread | m.unread if not same.says.get(w)}
                same.tag = same.tag or m.tag
                same.sizes = same.sizes + m.sizes

    def _mark(self, sh, f, reg, k, m, short) -> _Duct:
        return _Duct(trade=sh["trade"], sheet=sh["sheet"], page=self.S.page_of[f], at=to_arch(*m["at"], reg), sheet_at=tuple(m["at"]), w=(m.get("w") or 0) * k or None, h=(m.get("h") or 0) * k or None,
                     d=(m.get("d") or 0) * k or None, turn=float(m.get("turn") or 0.0), says=_said_of(m["says"], f), tag=m.get("tag"), note=" / ".join(m["lines"]), service=m.get("service"),
                     alike=[to_arch(*p, reg) for p in m.get("alike") or ()], reg=reg, short=short, more=m.get("more"), shape=m.get("shape"), chute=m.get("chute"),
                     sizes=[(x["kind"], tuple(x["size"])) for x in m["says"] if x.get("size")],
                     loose=len(sh["floors"]) > 1 and all(not x["floors"] for x in m["says"]),
                     unread={x["way"] for x in m["says"] if x["kind"] == D.SMUDGED and (not x["floors"] or _number(f) in x["floors"])})


def _same_size(a, b, off: float = DRAWN_IN) -> bool:
    x, y = sorted(a[1]), sorted(b[1])
    return (a[0] == "rect") == (b[0] == "rect") and len(x) == len(y) and all(abs(p - q) <= off for p, q in zip(x, y))


def _say(size) -> str:
    if not size:
        return "no size"
    kind, v = size
    return f"{v[0]:g} x {v[1]:g} in" if kind == "rect" else f"{v[0]:g} in round" if kind == "round" else Z.said(v[0])


def _ways(says) -> str:
    return " and ".join(f"{_say(v) + ' ' if v else ''}{'UP' if w == D.UP else 'DN'}" for w, v in sorted(says.items()))


# ── one floor ──────────────────────────────────────────────────────────────

def add(docs: Sequence[dict], held: Dict[str, Any], answers: Optional[Dict[str, Any]] = None) -> List[dict]:
    """Each floor's document with its "ducts" and "duct_info". A reading made before these sheets were read (`held` without "trades") keeps its documents as
    they are, with two empty lists."""
    trades = held.get("trades")
    if not trades or not trades.get("sheets"):
        return [dict(d, ducts=d.get("ducts") or [], duct_info=d.get("duct_info")) for d in docs]
    S = _set_of(held)
    T = _Trades(S, trades["sheets"])
    return [_add(d, S, T, dict(answers or {})) for d in docs]


def _add(doc: dict, S, T: _Trades, answers: dict) -> dict:
    f = doc["floor"]["key"]
    go, no, ask, notes = [], [], [], []
    for trade in (MECHANICAL, SPRINKLER):
        _cross(doc, S, T, f, trade, go, no, ask, notes, answers)
    ppi = doc["frame"].get("ppi")
    rows: List[dict] = []
    if ppi:
        go.sort(key=lambda g: (math.floor(g["at"][1] / (60.0 * ppi)), round(g["at"][0], 1), round(g["at"][1], 1)))
        rows = [r for r in (_row(doc, S, g, ppi, no, answers) for g in go) if r]
    for i, r in enumerate(rows, 1):
        r["no"] = f"D-{i}"
    wants = [r["no"] for r in rows if r["kind"] == "duct" and r["size"]["text"] and not r["hole"]["text"]]
    if wants and DUCT_RULE not in answers:
        ask.append({"id": DUCT_RULE, "text": "Is the hole for a duct 1 in larger than the duct on every side, on every floor?", "why": "no note that could be read says how much larger than a duct its hole is. 1 in on every side is the app's "
                    "suggestion, not the engineer's; the maker of the fire damper may ask for more", "sleeve_nos": [], "choices": None, "at_pt": None, "answer": None})
    trouble = _trouble(rows, doc, ppi) if rows else []
    no = sorted(no, key=lambda n: (n["settled"], str(n["reason"]), str(n["sheet"]), str(n["tag"]), n["at_sheet_pt"] or [0, 0]))
    sheets = []
    for trade in (MECHANICAL, SPRINKLER):
        sheets += [{"sheet": sh["sheet"], "title": sh["title"], "trade": trade, "page_id": sh["page_id"], "used": True, "why_not": None, "rms_in": _rms(sh["regs"][S.page_of[f]], ppi)} for sh in T.used[(f, trade)]]
        sheets += [{"sheet": sh["sheet"], "title": sh["title"], "trade": trade, "page_id": sh["page_id"], "used": False, "why_not": why, "rms_in": None} for sh, why in T.unused[(f, trade)]]
    info = {"sheets": sheets, "not_placed": no, "trouble": trouble, "notes": notes, "unnamed": [{"sheet": sh["sheet"], "title": sh["title"], "why": sh["why_not"]} for sh in T.sheets if not sh["floors"]],
            "counts": {"placed": len(rows), "ducts": sum(1 for r in rows if r["kind"] == "duct"), "risers": sum(1 for r in rows if r["kind"] != "duct"), "sized": sum(1 for r in rows if r["hole"]["text"]),
                       "not_placed": sum(n["count"] for n in no if not n["settled"]), "settled": sum(1 for n in no if n["settled"]), "trouble": len(trouble)}}
    return dict(doc, ducts=rows, duct_info=info, questions=list(doc["questions"]) + ask, not_read=_not_read(doc, f, T, rows, info))


def _rms(reg, ppi):
    v = P._lineup_in(reg, ppi)[0] if ppi else None
    return None if v is None else round(v, 2)


def _cross(doc, S, T, f, trade, go, no, ask, notes, answers) -> None:
    """The ducts of one trade that go through this slab, and why the others do not."""
    word = "ducts" if trade == MECHANICAL else "sprinkler and standpipe risers"
    here, ppi = T.marks.get((f, trade), []), doc["frame"].get("ppi")
    i = S.storeys.index(f) if f in S.storeys else None
    b = S.storeys[i - 1] if i else None
    if b is not None and not _right_on(S, b, f):
        b = None
    lows = [m for m in T.marks.get((b, trade), ()) if D.UP in m.says] if b else []
    low_used = bool(b and T.used.get((b, trade)))
    here_used = bool(T.used.get((f, trade)))
    sh = S.shift(S.page_of[f], S.page_of[b]) if b and S.page_of.get(f) and S.page_of.get(b) else None
    known = any(sh_["trade"] == trade for sh_ in T.sheets)
    if not known:
        return
    if not here_used and not T.unused.get((f, trade)):
        notes.append(f"No {trade} plan of {P.the_floor(f)} was found in the set.")
    if b and not low_used and here_used:
        notes.append(f"No {trade} plan of {P.the_floor(b)}, the floor below, could be used: {word} are judged by this floor's plan alone.")

    def out(tag, service, sheet, at_sheet, at, reason, settled=False, count=1):
        no.append({"tag": tag, "service": service, "count": count, "sheet": sheet, "at_sheet_pt": [round(v, 2) for v in at_sheet] if at_sheet else None, "at_pt": None if at is None else [round(v, 2) for v in at],
                   "reason": reason, "settled": settled, "mark": False, "trade": trade})
    what = lambda m: m.name if trade == SPRINKLER else "duct"

    def row(m, places, up, spots_):
        """The plain marks in a row with the one a note is written at: a person says once whether they are the same."""
        size, n = m.says.get(D.UP if up else D.DOWN), len(places)
        many = f"{n} more round mark{'s' if n > 1 else ''}"
        said_ = f"{m.sheet}{', the floor below,' if up else ''} draws {many} in a row with the one it calls \"{m.note}\", with no size or direction at {'them' if n > 1 else 'it'}"
        ident = f"duct:{f}:" + hashlib.sha1(f"{f}|{trade}|row|{m.sheet}|{m.note}|{sorted((round(p[0]), round(p[1])) for p in m.alike)}".encode()).hexdigest()[:10]
        said = str(answers.get(ident) or "").lower()
        if said == "yes" and places[0] is not None:
            for a, p in zip(m.alike, places):
                one = _Duct(**{k: getattr(m, k) for k in _Duct.__slots__})
                one.at, one.alike, one.says, one.tag, one.short = a, [], {D.UP if up else D.DOWN: size}, None, None
                go.append({"m": None if up else one, "q": one if up else None, "at": p, "basis": "person", "text": f"{said_}: a person said that {'they are' if n > 1 else 'it is'} the same", "sh": sh if up else None, "doubt": []})
            return
        if said == "no":
            out(None, what(m), m.sheet, None, places[0], f"{said_}: a person said that {'they do' if n > 1 else 'it does'} not go through this slab", True, n)
            return
        if places[0] is not None:
            ask.append({"id": ident, "text": f"Do the {many} in the row go through the {doc['floor']['slab']} too, {'each ' if n > 1 else ''}{_say(size)}?" if size else f"Do the {many} in the row go through the {doc['floor']['slab']} too?", "why": said_, "sleeve_nos": [],
                        "choices": None, "at_pt": [round(v, 2) for v in places[len(places) // 2]], "answer": None})
        out(None, what(m), m.sheet, None, places[0], said_ + ": whether they go through this slab too is asked" + (f" (this floor's plan draws a mark at {spots_} of them)" if spots_ else ""), False, n)
    down_to = lambda q: (q.at[0] - sh["dx"], q.at[1] - sh["dy"])

    def reach(m, q):
        """How far one duct's middle may stand from the other's: the drawings' own error, and half of what the two outlines differ by (they may lie flush)."""
        big = lambda x: max(x.w or 0, x.h or 0, x.d or 0)
        return P.SAME_PIPE_IN + sh["err_in"] + abs(big(m) - big(q)) / 2

    def query(x, at, says, rest, m, q, sh):
        """One yes or no of a person about one mark: does it come up through this slab."""
        ident = f"duct:{f}:" + hashlib.sha1(f"{f}|{trade}|{round(at[0])}|{round(at[1])}|{x.note}".encode()).hexdigest()[:10]
        said, size = str(answers.get(ident) or "").lower(), x.says.get(D.UP) or x.says.get(D.DOWN)
        if said == "yes":
            go.append({"m": m, "q": q, "at": at, "basis": "person", "text": f"{says}, and a person said that it goes through this slab here", "sh": sh, "doubt": []})
        elif said == "no":
            out(x.tag, what(x), x.sheet, x.sheet_at, at, f"{says}: a person said that it does not go through this slab here", True)
        else:
            ask.append({"id": ident, "text": f"Does the {_say(size) + ' ' if size else ''}{what(x)} come up through the {doc['floor']['slab']} here?", "why": says + rest, "sleeve_nos": [], "choices": None,
                        "at_pt": [round(v, 2) for v in at], "answer": None})
            out(x.tag, what(x), x.sheet, x.sheet_at, at, says + rest)
    pair: Dict[int, int] = {}
    if sh and ppi:
        near = sorted((math.dist(m.at, down_to(q)) / ppi, k, j) for k, m in enumerate(here) for j, q in enumerate(lows) if math.dist(m.at, down_to(q)) / ppi <= reach(m, q))
        for _d, k, j in near:
            if k not in pair and j not in pair.values():
                pair[k] = j
    for k, m in enumerate(here):
        q = lows[pair[k]] if k in pair else None
        if m.loose and len(m.says) == 1 and (any(o.sheet == m.sheet and o.sheet_at == m.sheet_at for o in T.marks.get((b, trade), ())) or any(o["sheet"] == m.sheet for o, _why in T.unused.get((b, trade), ()))):
            # one plan stands for both floors and its note names none: it goes one way only, and on which of the two it starts or ends, the plan cannot say
            query(m, m.at, f"{m.sheet} is one plan for this floor and the floor below, and says {_ways(m.says)} without naming a floor", ": on which of them it starts or ends, the plan does not say", m, q, sh)
        elif D.DOWN in m.says:
            text = f"{m.sheet} says {_ways(m.says)}" + (f", and {q.sheet}, the floor below, draws it at the same place and says {_ways(q.says)}" if q else "")
            go.append({"m": m, "q": q, "at": m.at, "basis": "both_floors" if q else "up_dn_note", "text": text, "sh": sh, "doubt": []})
        elif q is not None:
            go.append({"m": m, "q": q, "at": m.at, "basis": "both_floors", "text": f"{q.sheet}, the floor below, says {_ways(q.says)}, and {m.sheet} draws it at the same place", "sh": sh, "doubt": []})
        elif low_used and sh or not i:
            out(m.tag, what(m), m.sheet, m.sheet_at, m.at, f"{m.sheet} says {_ways(m.says)}: it goes only up from here, through the slab above, not this one", True)
        else:
            out(m.tag, what(m), m.sheet, m.sheet_at, m.at, f"{m.sheet} says {_ways(m.says)} here, and no {trade} plan of the floor below could be used: whether it comes up through this slab, the drawings do not show")
        if m.alike and D.DOWN in m.says:
            row(m, [tuple(p) for p in m.alike], False, 0)
    taken = set(pair.values())
    if sh and ppi:                                      # the plan below ends a duct here and this plan begins one of its size a few feet away
        free = [j for j in range(len(lows)) if j not in taken]
        for g in [g for g in go if g["m"] is not None and g["q"] is None and g["m"].trade == trade]:
            near = sorted((math.dist(g["m"].at, down_to(lows[j])) / ppi, j) for j in free if lows[j].says.get(D.UP) and lows[j].says.get(D.UP) == g["m"].says.get(D.DOWN))
            if near and near[0][0] <= STEP_IN and (len(near) == 1 or near[1][0] > 2 * near[0][0]):
                q = lows[near[0][1]]
                g["doubt"].append(f"{q.sheet}, the floor below, draws a {_say(q.says[D.UP])} {what(q)} going up {P.feet(near[0][0])} from here: if they are one, the two plans do not agree on its place")
    for j, q in enumerate(lows):
        at = down_to(q) if sh and ppi else None
        if q.alike:
            there = [(p[0] - sh["dx"], p[1] - sh["dy"]) if sh and ppi else None for p in q.alike]
            row(q, there, True, sum(1 for a in there if a and any(math.dist(a, s[0]) / ppi <= P.SAME_PIPE_IN for s in T.spots.get((f, trade), ()))))
        if j in taken:
            continue
        if at is None:
            up = q.says.get(D.UP)
            twin = [g for g in go if g["m"] is not None and g["q"] is None and q.tag and up and g["m"].tag == q.tag and g["m"].trade == trade and g["m"].says.get(D.DOWN) == up]
            if len(twin) == 1 and sum(o.tag == q.tag and o.says.get(D.UP) == up for o in lows) == 1:       # this floor's own plan draws the one duct of that tag and size
                out(q.tag, what(q), q.sheet, q.sheet_at, None, f"{q.sheet}, the floor below, says {_ways(q.says)}: {twin[0]['m'].sheet} draws the one of that name and size coming up, and its hole is drawn there", True)
                continue
            out(q.tag, what(q), q.sheet, q.sheet_at, None, f"{q.sheet}, the floor below, says {_ways(q.says)}, and " + ("its plan could not be laid under this one" if ppi else "no plan of this floor could be used") + ": its place on this slab is not known")
            continue
        spot = None
        if here_used:
            size = q.says.get(D.UP)
            r = P.SAME_PIPE_IN + sh["err_in"]
            near = sorted((math.dist(at, s[0]) / ppi, s) for s in T.spots.get((f, trade), ()) if math.dist(at, s[0]) / ppi <= r and (trade == SPRINKLER or size is None or size[0] == "round" or min(s[1]) >= min(size[1]) - DRAWN_IN))
            if near and (len(near) == 1 or near[1][0] - near[0][0] > P.NEARER_IN or math.dist(near[0][1][0], near[1][1][0]) / ppi <= P.ONE_PIPE_IN):
                spot = near[0][1]
        if spot:
            go.append({"m": None, "q": q, "at": at, "basis": "both_floors", "text": f"{q.sheet}, the floor below, says {_ways(q.says)}, and {spot[2]} draws a {'riser' if trade == SPRINKLER else 'crossed'} mark at the same place, without a note", "sh": sh, "doubt": []})
        elif not here_used:
            go.append({"m": None, "q": q, "at": at, "basis": "up_note", "text": f"{q.sheet}, the floor below, says {_ways(q.says)}", "sh": sh,
                       "doubt": [f"only {q.sheet}, the floor below, shows it: no {trade} plan of this floor could be used, and the {what(q)} may step aside above the ceiling"]})
        else:
            query(q, at, f"{q.sheet}, the floor below, says {_ways(q.says)}", f" at this place, and the {trade} plan of this floor draws nothing there", None, q, sh)
    for x in T.lost.get((f, trade), ()):
        if D.DOWN in x["says"]:
            out(x["tag"], word[:-1] if trade == MECHANICAL else "sprinkler or standpipe riser", x["sheet"], x["at_sheet"], x["at"], f"\"{x['note']}\": {x['why']}")
        elif not i or low_used:
            out(x["tag"], word[:-1] if trade == MECHANICAL else "sprinkler or standpipe riser", x["sheet"], x["at_sheet"], x["at"], f"\"{x['note']}\" of {x['sheet']} says UP only: not this slab", True)
    for x in T.lost.get((b, trade), ()) if b else ():
        if D.UP in x["says"]:
            out(x["tag"], word[:-1] if trade == MECHANICAL else "sprinkler or standpipe riser", x["sheet"], x["at_sheet"], None, f"\"{x['note']}\" on {x['sheet']}, the floor below, goes up through this slab: {x['why']}")


def _right_on(S, low, f) -> bool:
    a, b = P._numbered(low), P._numbered(f)
    return a[0] == b[0] and b[1] - a[1] == 1 if a and b else True


# ── a row ──────────────────────────────────────────────────────────────────

def _row(doc, S, g, ppi, no, answers) -> Optional[dict]:
    m, q, sh = g["m"], g["q"], g["sh"]
    x = m or q
    duct = x.trade == MECHANICAL
    down, up = (m.says.get(D.DOWN) if m else None), (q.says.get(D.UP) if q else None)
    confirm, doubt = [], list(g["doubt"])
    size, why = down or up, None
    if down and up and not _same_size(down, up, 0.3):
        size, why = None, f"{m.sheet} prints {_say(down)} coming up through this slab, and {q.sheet}, the floor below, {_say(up)} going up through it"
    unread = [k for k, w in ((m, D.DOWN), (q, D.UP)) if k and w in k.unread]
    if unread:
        said = " and ".join(f"\"{k.note}\" on {k.sheet}" for k in unread)
        if size:
            confirm.append(f"its note {said} could not be read in full: check the size there")
        elif not why:
            why = f"its note {said} could not be read in full: the size it has through this slab must be read there"
    elif size is None and not why:
        why = "no size is printed for the way it goes through this slab"
    src = m.sheet if m and down else q.sheet if q and up else x.sheet
    size_doc = {"status": "printed" if size else "to_confirm", "text": _say(size) if size else None, "basis": f"the note at it on {src}" if size else None, "kind": size[0] if size else None, "in": list(size[1]) if size else None, "why": why}
    # where: the outline drawn at the size that crosses this slab; the plans draw a duct at the size it goes on with
    drawn = lambda k: ("rect", (k.w, k.h)) if k.shape == "rect" and k.w else ("round", (k.d,)) if k.d else None
    fits = lambda k: bool(size and drawn(k) and _same_size(size, drawn(k)))
    use, at, off = x, tuple(g["at"]), 0.0
    if duct and size and m and not fits(m) and q and fits(q):
        use, at = q, (q.at[0] - sh["dx"], q.at[1] - sh["dy"])
    elif duct and size and not fits(use):
        o = drawn(use)
        off = max(0.0, (max(o[1]) - max(size[1])) / 2) if o else 0.0
        other = [v for v in use.sizes if o and _same_size(v, o)]          # drawn at the size it goes on with, here or on another floor of a typical plan
        if o and not other and (o[0] == "rect" or size[0] == "round"):
            doubt.append(f"{use.sheet} prints {_say(size)} and draws it {' x '.join(f'{v:.0f}' for v in o[1])} in")
    if use.short:
        doubt.append(f"the leader of its note on {use.sheet} stops {P.feet(use.short)} short of it; it is the only one near that is drawn at the printed size")
    if m and q:
        apart = math.dist(m.at, (q.at[0] - sh["dx"], q.at[1] - sh["dy"])) / ppi
        if apart > P.SAME_PIPE_IN / 2 + sh["err_in"] + max(0.0, max((m.w or 0), (m.h or 0)) - max((q.w or 0), (q.h or 0)), max((q.w or 0), (q.h or 0)) - max((m.w or 0), (m.h or 0))) / 2:
            doubt.append(f"{m.sheet} and {q.sheet} draw it {P.feet(apart)} apart")
    shape = "rect" if (size[0] == "rect" if size else use.shape == "rect") else "round"
    dims_in, turn = None, 0.0
    if shape == "rect":
        turn = use.turn
        if size:
            a, b = max(size[1]), min(size[1])
            w, h = (use.w or a), (use.h or b)
            if a != b and use.shape == "rect" and abs(w - h) <= 0.75 and not fits(use):
                doubt.append("which way its long side runs, the plan does not show")
            dims_in = (a, b) if w >= h else (b, a)
        else:
            dims_in = (use.w or LEAST_DUCT_IN, use.h or LEAST_DUCT_IN)
        turn = ((turn + 45.0) % 90.0) - 45.0 if abs((turn % 90.0)) < 0.5 or abs((turn % 90.0) - 90.0) < 0.5 else turn
        if abs(round(use.turn / 90.0) * 90.0 - use.turn) < 0.5 and round(use.turn / 90.0) % 2:
            dims_in, turn = (dims_in[1], dims_in[0]), 0.0
    hole = _hole(duct, shape, size, dims_in, doc["hole_rule"], answers)
    if why:
        confirm.append(why)
    elif hole["why"]:
        confirm.append(hole["why"])
    if duct:
        confirm.append(MAKER)
    elif size and size[1][0] >= LARGE_PIPE_IN:
        confirm.append(QUAKE)
    g_rms = next((s["lineup"].get("rms_in") for s in doc["sheets_used"] if s["role"] == "framing" and s["lineup"].get("usable")), None)
    rms = P._lineup_in(use.reg, ppi)[0]
    parts = [3 * rms if rms is not None else 3.0, 3 * g_rms if g_rms is not None else 0.0, 3 * P.DRAWN_PT / ppi, sh["err_in"] if sh and use is q else 0.0, off]
    tol = P._up_eighth(math.sqrt(sum(v * v for v in parts)))
    outline = _outline(shape, at, hole, dims_in, size, turn, ppi)
    inside = [o for o in doc["openings"] if P._dist(np.array(o["polygon_pt"], float), at)[1]]
    kind = "duct" if duct else "standpipe" if x.service in ("standpipe", "combined") else "sprinkler"
    if inside and duct:
        poly = np.array(inside[0]["polygon_pt"], float)
        if all(P._dist(poly, tuple(p))[1] or P._dist(poly, tuple(p))[0] <= tol * ppi for p in outline):
            no.append({"tag": x.tag, "service": "duct", "count": 1, "sheet": x.sheet, "at_sheet_pt": [round(v, 2) for v in x.sheet_at], "at_pt": [round(v, 2) for v in at],
                       "reason": f"inside the opening the engineer already draws ({inside[0].get('sheet')}): no hole of its own", "settled": True, "mark": False, "trade": x.trade})
            return None
        doubt.append(f"part of it stands in an opening that {inside[0].get('sheet')} already draws: one opening for both, or the duct moved")
    elif inside:
        confirm.append("it stands in an opening the framing plan already draws in the slab: no sleeve of its own may be needed")
    grid = doc["grids"]
    dims, dims_why = _dims(at, grid, ppi)
    return {"no": None, "id": "d" + hashlib.sha1(f"{doc['floor']['key']}|{x.trade}|{round(at[0])}|{round(at[1])}".encode()).hexdigest()[:10], "kind": kind, "service": {"duct": "duct"}.get(kind) or {"combined": "standpipe and sprinkler", "standpipe": "standpipe"}.get(x.service, "sprinkler"),
            "tag": x.tag, "at_pt": [round(at[0], 2), round(at[1], 2)], "shape": shape, "turn_deg": round(turn, 1), "size": size_doc, "hole": hole, "outline_pt": [[round(float(a), 2), round(float(b), 2)] for a, b in outline],
            "place_basis": g["text"], "basis": g["basis"], "doubt": doubt, "confirm": confirm, "trouble": [], "dims": dims, "dims_why": dims_why, "tolerance_in": tol, "in_opening": bool(inside),
            "source": {"sheet": x.sheet, "at_sheet_pt": [round(v, 2) for v in x.sheet_at], "below_sheet": q.sheet if q and m else None, "note": x.note}}


def _dims(at, grid, ppi):
    if grid.get("datum"):
        dims = G.to_datum(at, grid["datum"]["at_pt"], grid["datum"]["y_up"], ppi)
        for k, d in dims.items():
            neg = d["side"] in (("left",) if k == "x" else ("below",) if grid["datum"]["y_up"] else ("above",))
            d["text"] = f"{d['grid']} {'-' if neg else ''}{P.feet(d['distance_in'])}"
        return dims, None
    if grid["status"] != "proven":
        return None, grid.get("why")
    dims = G.to_grid(at, grid, ppi)
    for d in (dims or {}).values():
        d["text"] = f"{P.feet(d['distance_in'])} {d['side']}{' of' if d['side'] in ('left', 'right') else ''} {d['grid']}"
    return dims, None if dims else "no proven grid line runs beside it in both directions"


def _duct_add(rule, answers) -> Optional[float]:
    """How much larger than a duct its hole is: what a person said, or a note that speaks of ducts. A note on pipes is no rule for a duct."""
    if str(answers.get(DUCT_RULE) or "").lower() == "yes":
        return SUGGESTED_IN
    own = rule.get("source") == "project_note" and re.search(r"\bDUCT", str(rule.get("quote") or "").upper())
    if (rule.get("source") == "user_choice" or own) and rule.get("add_in") and not rule.get("steps") and rule.get("over") != "insulation":
        return float(rule["add_in"])
    return None


def _hole(duct, shape, size, dims_in, rule, answers) -> Dict[str, Any]:
    """The hole: the pipes' rule for a pipe; for a duct its size and the same clearance on every side."""
    none = {"text": None, "d_in": None, "w_in": None, "h_in": None, "add_in": None, "why": None}
    if not size:
        return dict(none, why="its size is to be confirmed")
    if size[0] == "pipe" or not duct:
        h = Z.hole_for({"status": "printed", "inches": size[1][0]}, rule)
        return dict(none, d_in=h["d_in"], text=Z.said(h["d_in"]) + " round" if h["d_in"] else None, add_in=rule.get("add_in"), why=h["why"])
    add_ = _duct_add(rule, answers)
    if add_ is None:
        return dict(none, why="how much larger than the duct its hole is, no note says and nobody has picked")
    if shape == "round":
        d = math.ceil((size[1][0] + add_) * 2 - 1e-9) / 2
        return dict(none, d_in=d, add_in=add_, text=f"{d:g} in round")
    w, h = (math.ceil((v + add_) * 2 - 1e-9) / 2 for v in dims_in)
    return dict(none, w_in=w, h_in=h, add_in=add_, text=f"{max(w, h):g} x {min(w, h):g} in")


def _outline(shape, at, hole, dims_in, size, turn, ppi) -> np.ndarray:
    if shape == "round":
        r = (hole["d_in"] or (size[1][0] if size else 0) or Z.FORMED[0]) / 2 * ppi
        a = np.arange(24) * math.tau / 24
        return np.c_[at[0] + r * np.cos(a), at[1] + r * np.sin(a)]
    w, h = (hole["w_in"] or dims_in[0]) * ppi / 2, (hole["h_in"] or dims_in[1]) * ppi / 2
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    return np.array([(at[0] + x * c - y * s, at[1] + x * s + y * c) for x, y in ((-w, -h), (w, -h), (w, h), (-w, h))])


# ── what an engineer must decide ───────────────────────────────────────────

def _gap(a: np.ndarray, b: np.ndarray) -> float:
    """The clear distance between two outlines (points); how deep one stands in the other, below zero, when they touch."""
    ia, ib = H._inside(a, b), H._inside(b, a)
    d = min(float(H._edge_dist(a, b).min()), float(H._edge_dist(b, a).min()))
    if ia.any() or ib.any():
        deep = max([float(H._edge_dist(a, b)[ia].max())] if ia.any() else [0.0], [float(H._edge_dist(b, a)[ib].max())] if ib.any() else [0.0])[0]
        return -max(deep, 1e-6)
    return -1e-6 if _cross_edges(a, b) else d


def _cross_edges(a, b) -> bool:
    A, B = np.roll(a, -1, 0) - a, np.roll(b, -1, 0) - b
    w = b[None] - a[:, None]
    den = A[:, None, 0] * B[None, :, 1] - A[:, None, 1] * B[None, :, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (w[..., 0] * B[None, :, 1] - w[..., 1] * B[None, :, 0]) / den
        u = (w[..., 0] * A[:, None, 1] - w[..., 1] * A[:, None, 0]) / den
    return bool(((t > 0) & (t < 1) & (u > 0) & (u < 1)).any())


def _trouble(rows: List[dict], doc: dict, ppi: float) -> List[dict]:
    found = []
    poly = {r["no"]: np.array(r["outline_pt"], float) for r in rows}
    for r in rows:
        a = poly[r["no"]]
        beside = []
        for m in doc["frame_members"]:
            word = P._BLOCKING.get(m["kind"])
            if not word:
                continue
            b = np.array(m["polygon_pt"], float)
            pad = (P.NEAR_COLUMN_IN if word == "column" else 24.0) * ppi
            if (a.min(0) > b.max(0) + pad).any() or (a.max(0) < b.min(0) - pad).any():
                continue
            gap = _gap(a, b) / ppi
            tol = max(r["tolerance_in"], m["tolerance_in"] or 0.0)
            name = (f"{word} {m['tag']}" if m.get("tag") else f"a {word}") + (" under this slab" if m.get("under") else "")
            if word == "stair" and r["kind"] != "duct":
                if gap <= 0:
                    r["confirm"].append("it stands in the stair: confirm that the landing's slab is there and how it is framed")
                continue
            if gap <= tol:
                sure = -gap > tol
                found.append({"row": r["no"], "kind": word, "name": name, "gap": gap, "certain": sure, "text": f"{r['no']} is in {name}." if sure else f"{r['no']} is at the edge of {name}, nearer than the drawings can be read ({P.feet(max(0.0, gap))} clear, read to within {P.feet(tol)})."})
            elif word == "column" and m.get("material") == "concrete" and gap <= P.NEAR_COLUMN_IN:
                beside.append((gap, name))
        if beside and not any(t["row"] == r["no"] and t["kind"] == "column" for t in found):
            g, name = min(beside)
            found.append({"row": r["no"], "kind": "near_column", "certain": True, "text": f"{r['no']} is within {P.NEAR_COLUMN_IN / 12:.0f} ft of a concrete column ({P.feet(g)} clear{', ' + name if name != 'a column' else ''}): a hole there weakens the slab at the column."})
        for s in doc["sleeves"]:
            rad = P._radius(s) or P.LEAST_HOLE_IN / 2
            gap = P._dist(a, tuple(s["at_pt"]))
            d = (-gap[0] if gap[1] else gap[0]) / ppi - rad
            if d < BETWEEN_IN:
                found.append({"row": r["no"], "kind": "sleeve", "name": str(s["no"]), "certain": True, "text": f"{r['no']} and sleeve {s['no']} " + ("overlap: one opening for both, or one of them moved." if d < 0 else "stand less than 1 in apart: too little is left between the holes.")})
    for i, r in enumerate(rows):
        for o in rows[i + 1:]:
            if math.dist(r["at_pt"], o["at_pt"]) > 200 * ppi:
                continue
            gap = _gap(poly[r["no"]], poly[o["no"]]) / ppi
            if gap < BETWEEN_IN:
                found.append({"row": r["no"], "with": o["no"], "kind": "duct", "certain": True, "text": f"{r['no']} and {o['no']} " + ("overlap" if gap < 0 else "stand less than 1 in apart") + ": one opening for both, or one of them moved."})
    once: Dict[tuple, dict] = {}                          # a wall is often read as several outlines: one line for a hole and a kind of member without a name
    for t in found:
        k = (t["row"], t["kind"], t.get("with"), t.get("name"))
        if k not in once or (t["certain"], -t.get("gap", 0.0)) > (once[k]["certain"], -once[k].get("gap", 0.0)):
            once[k] = t
    found = list(once.values())
    rank = {"column": 0, "beam": 1, "wall": 2, "post": 3, "stair": 4, "sleeve": 5, "duct": 6, "near_column": 7}
    found.sort(key=lambda t: (not t["certain"], rank.get(t["kind"], 9), int(t["row"][2:])))
    by = {r["no"]: r for r in rows}
    for k, t in enumerate(found, len(doc["trouble"]) + 1):   # the numbers go on after the pipes': one list for the engineer
        t["no"] = k
        for n in (t["row"], t.get("with")):
            if n:
                by[n]["trouble"].append(k)
    return found


# ── what the drawing says of these sheets ──────────────────────────────────

def _not_read(doc, f, T, rows, info) -> List[str]:
    """The floor's notes of what is not in the drawing, with the note on ducts and sprinkler said as it now is."""
    said = []
    for trade, what in ((MECHANICAL, "Ducts"), (SPRINKLER, "Sprinkler and standpipe risers")):
        used, un = [str(s["sheet"]) for s in T.used.get((f, trade), ())], T.unused.get((f, trade), ())
        if used:
            n = info["counts"]["ducts" if trade == MECHANICAL else "risers"]
            said.append(f"{what} are read from {', '.join(used)}: " + (f"{n} hole{'' if n == 1 else 's'} of theirs {'is' if n == 1 else 'are'} drawn, numbered D and counted apart from the pipes." if n else
                        "no size with UP or DN on them could be shown to cross this slab, so no hole of theirs is drawn."))
        for sh in T.used.get((f, trade), ()):
            fit = next((r["fitted"] for r in sh["regs"].values() if r.get("fitted")), None)
            if fit:
                said.append(f"{sh['sheet']} {fit}.")
        for sh, why in un:
            said.append(f"{sh['sheet']} ({trade}) WAS NOT USED: {str(why).removeprefix(str(sh['sheet']) + ': ')}. Its holes must be added.")
        if not used and not un:
            said.append(f"{what} are NOT in this drawing: no {trade} plan of this floor was found. Their holes must be added.")
    for u in info["unnamed"]:
        said.append(f"{u['sheet']} was not used on any floor: {u['why'] or 'its title names no floor that could be read'}.")
    said.append("Electrical and fire alarm are not in this drawing: their holes must be added.")
    said.append("Registers, grilles, dampers and units that print no size with UP or DN are taken as no hole; a duct drawn through the slab without a note is not in this drawing.")
    out = []
    for t in doc["not_read"]:
        out += said if t.startswith("PLUMBING ONLY.") else [t]
    return out


__all__ = ["read_sheets", "trade_sheets", "add", "MECHANICAL", "SPRINKLER"]
