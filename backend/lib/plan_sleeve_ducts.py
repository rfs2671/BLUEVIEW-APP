"""THE HOLES OF DUCTS, SPRINKLER AND STANDPIPE RISERS, floor by floor, beside the pipes' sleeves and never counted with them.

`read_sheets` opens the mechanical and sprinkler plans once and keeps what they draw going up or down (lib.plan_duct_marks) with each sheet's own line-up on
the architect's plan of its floors. `add` puts them on the floors' documents: "ducts" (D-1, D-2 ..) and "duct_info" (what was read, what is not placed and
why, what an engineer must decide).

Which slab a duct goes through:
  - the plan of floor N says it goes DN: slab N;
  - the plan of the floor below says it goes UP, and plan N draws it at the same place, with a note of its own or with none: slab N;
  - the plan of the floor below says UP and plan N draws nothing there: a person is asked;
  - it only starts here (UP): not this slab;
  - a sprinkler or standpipe riser says UP/DN on the lowest floor of the set: the words are the riser's own on every floor, and nothing is under this one. No hole, and it is said.
  - it says DN on the lowest floor and on the floor above, at one place: the pipe comes down to the lowest floor. No hole, and it is said.
A register, a damper or a unit has no size with a direction and is never a hole. A duct inside an opening the framing plan draws has its hole there already.
A size is the one printed for the way the duct crosses the slab; where the two plans print two sizes, it is to confirm.

Pure but for `read_sheets`."""
from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter, defaultdict
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_duct_marks as D
from lib import plan_floor_names as FN
from lib import plan_grid_lines as G
from lib import plan_sheet_kind as K
from lib import plan_sheet_pieces as PC
from lib import plan_sleeve_engineer as E
from lib import plan_sleeve_looks as LK
from lib import plan_sleeve_numbers as NO
from lib import plan_sleeve_places as P
from lib import plan_sleeve_sizes as Z
from lib import plan_sleeve_titles as N
from lib.plan_align import to_sheet_point
from lib.plan_lineup import scale_of
from lib.plan_stacks import to_arch
from lib.plan_text import sheet_letters

log = logging.getLogger(__name__)

MECHANICAL, SPRINKLER = "mechanical", "sprinkler"
#: what a printed size and the drawn outline may differ by and still be one (real inches)
DRAWN_IN = 1.25
IN_A_STAIR = "it stands in the stair: confirm that the landing's slab is there and how it is framed"
#: the least a hole for a duct without a printed size takes up when it is held against columns and walls
LEAST_DUCT_IN = 6.0
#: a pipe this large or larger gets the larger gap of the sprinkler standard
LARGE_PIPE_IN = 4.0
#: how much larger than a duct the app suggests its hole (one inch on every side), and the question that asks
SUGGESTED_IN, DUCT_RULE = 2.0, "duct_rule"
#: corners this near lie on each other (points); how far beside the lined-up part of a sheet a mark may still stand, as a share of its size
ON_PT, AROUND = 1.5, 0.12
#: a crossed outline this wide or wider is no small register (real inches)
SHAFT_IN = 12.0
#: of two marks side by side the one this much nearer (inches) is the pipe's own
NEAREST_IN = 1.0
#: a duct of one size that one plan ends and the next begins within this is likely one duct drawn at two places (real inches)
STEP_IN = 120.0
#: where the numbers of the holes an entry speaks of are written in, once they have numbers
HOLES = "{holes}"
MAKER = "confirm the size of the hole with the maker of the fire damper"
QUAKE = "the sprinkler standard asks for a hole 4 in larger than a pipe of 4 in and up (2 in for smaller pipes) where the building must resist earthquakes: confirm with the sprinkler contractor"

_NOT_A_PLAN = re.compile(r"\bENERGY\b|\bRISER\b|\bDIAGRAMS?\b|\bSCHEDULES?\b|\bNOTES?\b|\bPLOT\b|\bDETAILS?\b|\bSPECIFICATIONS?\b|\bLEGENDS?\b|\bSECTIONS?\b|\bELEVATIONS?\b|\bSITE\b|\bCOVER\b|\bINDEX\b|\bENLARGED\b|\bPARTIAL\b")


# ── which sheets ───────────────────────────────────────────────────────────

#: why a sheet of ducts or sprinkler pipes that names a floor is not read
SLEEVES_WHY = "it is a sleeve plan, and the app reads sprinkler lines and ducts only from their own plans"
OTHERS_WHY = "it is numbered with the sheets of another trade, and the app reads sprinkler lines and ducts only from the sheets of their own"
BOTH_WHY = "it is read as a sprinkler plan, and the app does not read the ducts of such a sheet"
NO_FLOOR = "its title names no floor that could be read"
UNSURE_FLOOR = "the app could not tell for certain which floor its title names"
NO_TITLE = "no title was read for this sheet"
TWO_TITLES = "the drawings give this sheet two different titles, and the app used neither"
#: a sheet without a title that the index read as a page of notes: no plan of a floor is on it, and it is never said to be one
TEXT_PAGE = "the app takes it for a page of text, not a plan"
BELOW_ONLY = "the app read that sheet for what runs under the lowest slab only"
OTHER_NAME = "its title names a floor that the sleeve drawing does not have"
#: the same of several sheets
_OF_SEVERAL = {NO_FLOOR: "their titles name no floor that could be read", UNSURE_FLOOR: "the app could not tell for certain which floors their titles name", NO_TITLE: "no title was read for these sheets", TWO_TITLES: "the drawings give each of these sheets two different titles, and the app used neither", BELOW_ONLY: BELOW_ONLY.replace("that sheet", "those sheets"), OTHER_NAME: OTHER_NAME.replace("its title names", "their titles name").replace("a floor", "floors"),
               SLEEVES_WHY: SLEEVES_WHY.replace("it is a sleeve plan", "they are sleeve plans"), OTHERS_WHY: OTHERS_WHY.replace("it is", "they are"),
               BOTH_WHY: BOTH_WHY.replace("it is read as a sprinkler plan", "they are read as sprinkler plans").replace("such a sheet", "such sheets")}
#: a part of the building, and not what a mechanical plan draws: "ROOF AND MECHANICAL BULKHEAD PLAN"
_NO_TRADE = re.compile(r"\bMECH(?:ANICAL|\.)?\s+(?:BULKHEADS?|ROOMS?|PENTHOUSE|LEVEL|FLOOR|SPACE|MEZZANINE|SHAFTS?|EQUIPMENT|PADS?|DUNNAGE)\b")


def trade_sheets(pages: Sequence[dict]) -> List[Dict[str, Any]]:
    """The mechanical and sprinkler sheets that are, or may be, the plan of a floor: [{page_id, sheet, title, trade, floors, ref}]. `floors` is [] for a sheet
    without a title: what it is, the sheet itself must say. A title that names a floor and says PLAN is a plan's, whatever else is on the sheet."""
    return [s for s, why in _sorted(pages) if why is None]


def set_aside(pages: Sequence[dict]) -> List[Tuple[Dict[str, Any], str]]:
    """The sheets of these trades that are not read, as `trade_sheets` has them, each with why. "" for one whose title names no plan of a floor: notes, details,
    schedules, riser diagrams."""
    return [(s, why) for s, why in _sorted(pages) if why is not None]


def _sorted(pages: Sequence[dict]) -> List[Tuple[Dict[str, Any], Optional[str]]]:
    def prefix(p):
        return sheet_letters(p.get("sheet_number"))
    sprinkler = any(prefix(p) == "SD" and (str(p.get("discipline") or "").upper() == "SP" or re.search(P._TRADE_TITLE[0][1], str(p.get("sheet_title") or "").upper())) for p in pages)
    out = []
    for p in pages:
        title, pre = str(p.get("sheet_title") or "").upper(), prefix(p)
        trade = next((t for t, w in P._TRADE_TITLE if re.search(w, title)), None) or (P._TRADE.get(pre) if pre != "SD" or sprinkler else None)
        if trade not in (MECHANICAL, SPRINKLER):
            continue
        plan, why = N.plan_of_a_floor(title), None
        if re.search(r"\bSLEEVES?\b", title):
            if K.is_discipline(p, "P") or pre in ("A", "S", "EN", "FA", "G", "T") or not N.names_a_floor(title):
                continue
            why = SLEEVES_WHY
        elif K.is_discipline(p, "P") or pre in ("A", "S", "EN", "FA", "G", "T"):
            if not plan or not any(re.search(w, _NO_TRADE.sub(" ", title)) for t, w in P._TRADE_TITLE[:2]):
                continue
            why = OTHERS_WHY
        elif _NOT_A_PLAN.search(title) and not plan:
            why = ""
        fs = _floors_said(title)
        s = {"page_id": str(p.get("page_id")), "sheet": p.get("sheet_number"), "title": p.get("sheet_title"), "trade": trade, "floors": fs, "named": bool(fs), "ref": p}
        out.append((s, why))
        if why is None and plan and trade == SPRINKLER and re.search(P._TRADE_TITLE[1][1], _NO_TRADE.sub(" ", title)):
            out.append((dict(s, trade=MECHANICAL), BOTH_WHY))
    return out


_floors_said = N.floors_said


def why_no_floor(title: Any, page: Optional[dict] = None) -> str:
    """Why a sheet of which no floor is known has none, as it is true of its title. `page`: what the index holds of the sheet, for one without a title."""
    if not str(title or "").strip():
        return TEXT_PAGE if (page or {}).get("is_spec_page") else TWO_TITLES if ((page or {}).get("title_read") or {}).get("status") == "conflict" else NO_TITLE
    return UNSURE_FLOOR if N.names_a_floor(title) else NO_FLOOR


def _may_be_a_plan(s: dict, why: str) -> bool:
    """Whether a sheet that is not read may still be the plan of a floor: it is a plan, or one of a trade's plans without a floor in its title."""
    return bool(why) or bool(re.search(r"(?<!PLOT )(?<!SITE )(?<!KEY )\bPLANS?\b", str(s["title"] or "").upper()))


def _titled_plan(t: str) -> bool:
    """Whether a line lettered on a sheet is the title of a plan, and not of its notes or of a detail."""
    return not _NOT_A_PLAN.search(t) or N.plan_of_a_floor(t) and not _NOT_A_PLAN.search(N.less_the_part(N.less_the_rest(t)))


def _titles_on(pg) -> List[Tuple[str, List[str], Tuple[float, float]]]:
    """The titles printed under the plans of a sheet: [(words, floors, place)]. One title is counted once however often it is printed."""
    out: Dict[Tuple[str, ...], Tuple[str, List[str], Tuple[float, float]]] = {}
    for q in D._word_lines(pg):
        t = D.norm(q["text"])
        if len(t) <= 90 and re.search(r"\bPLANS?\b", t) and _titled_plan(t):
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
    sheets = trade_sheets(pages)
    aside = [{**{k: s[k] for k in ("page_id", "sheet", "title", "trade", "floors")}, "why_not": why or why_no_floor(s["title"])} for s, why in set_aside(pages) if _may_be_a_plan(s, why)]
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
        row.update(regs={}, marks=[], lost=[], boxes=[], rings=[], joined=[], plans=[], why_not=None, file_name=s["ref"].get("file_name"), page_number=s["ref"].get("page_number"))
        out.append(row)
        try:
            pg = open_page(s["ref"])
        except Exception:
            row["why_not"] = "the sheet could not be opened"
            continue
        try:
            piece = s["ref"].get("piece")                    # one of the plans of its sheet: the title printed at it is its own
            said = [(piece["title"], list(piece["floors"]), ((piece["box"][0] + piece["box"][2]) / 2, piece["box"][3]))] if piece else _titles_on(pg)
            row["plans"] = [{"title": t, "floors": fs, "at": [round(p[0], 1), round(p[1], 1)]} for t, fs, p in said]
            if not row["floors"] and len(said) == 1:
                row["floors"], row["title"] = said[0][1], said[0][0]
            elif not row["floors"] and not said:
                row["why_not"] = why_no_floor(row["title"], s["ref"])
            elif len(said) > 1 and not any(set(row["floors"]) == set(fs) for _t, fs, _p in said):
                row["why_not"] = f"it draws {len(said)} plans on one sheet ({'; '.join(t for t, _f, _p in said[:4])})"
                row["floors"] = row["floors"] or sorted({f for _t, fs, _p in said for f in fs}, key=lambda f: (P.floor_rank(f), f))
            ink = D._Page(pg)
            if row["why_not"] is None and not piece:
                row["several"] = PC.of_several_floors(pg, row["title"], ink)
            got = D.read(pg, s["trade"] == MECHANICAL, ink)
            row.update({k: got[k] for k in ("marks", "lost", "boxes", "rings")}, joined=got.get("joined") or [])
            if piece:
                from lib.plan_sheet_split import nearest
                row.update({k: [m for m in row[k] if nearest(piece, *m["at"][:2])] for k in ("marks", "lost")})
            if row["why_not"] is None:
                mine = load_sheet(pg)
                words = [tuple(w[:3]) for w in pg.words]
                for a_pid in sorted({S.page_of[f] for f in row["floors"] if S.page_of.get(f)}):
                    a = plan(a_pid)
                    if not a:
                        continue
                    row["regs"][a_pid] = line_up(a, mine, words, pg, lambda: open_page(refs.get(a_pid) or S.pages[a_pid]), held["scales"].get(a_pid))
        except Exception as e:
            row["why_not"] = f"the sheet could not be read ({type(e).__name__})"
        finally:
            try:
                pg.close()
            except Exception:
                pass
        if progress:
            progress(i + 1, len(sheets), f"{s['sheet'] or 'sheet'} read")
    return {"sheets": out, **({"aside": aside} if aside else {})}


def line_up(a, mine, words, pg, open_arch, ppi) -> Dict[str, Any]:
    """One sheet laid on one architect's plan, as it is kept with the sheet: usable, or refused with the reason. `a`: the architect's plan (its corners, its
    words); `mine`, `words`, `pg`: the sheet's; `open_arch()`: the architect's page once more, for a sheet drawn at another scale."""
    from lib.plan_stacks import _reg_view, register_pair
    try:
        reg, ok, why = register_pair(a[0], mine)
        if not ok:                          # drawn at another scale than the architect's: the stack pass's own second look
            ap = open_arch()
            try:
                reg = _other_size(reg, ap, pg, a[0], mine)
            finally:
                ap.close()
            ok, why = bool(reg.get("usable")), [reg["refused"]] if reg.get("refused") else []
    except Exception as e:
        return {"usable": False, "refused": f"it could not be lined up ({type(e).__name__})"}
    v = dict(_reg_view(reg, ok, why), refused=reg.get("refused"), fitted=reg.get("fitted"), area=_area(a[0], mine, reg) if ok else None)
    if ok and (reg.get("turned") or reg.get("rotation")):          # a duct's two sides would change places
        v.update(usable=False, refused="it is drawn turned")
    proof = P.words_agree(a[1], words, reg, ppi) if ok and ppi else None
    if proof and not proof["ok"]:
        v.update(usable=False, refused=proof["text"])
    return v


def _area(A, B, reg) -> Optional[List[float]]:
    """The part of a sheet that really lies on this floor's plan: the box round its corners that fall on the architect's. A sheet may draw two plans, a detail and
    a table; the line-up speaks of the one part only."""
    from scipy.spatial import cKDTree
    a, b = np.asarray(A["corners"], float).reshape(-1, 2), np.asarray(B["corners"], float).reshape(-1, 2)
    if not len(a) or not len(b):
        return None
    k = scale_of(reg)
    hit = cKDTree(a).query(b * k - (reg["dx"], reg["dy"]), distance_upper_bound=ON_PT)[0] < ON_PT
    if hit.sum() < 20:
        return None
    lo, hi = np.percentile(b[hit], [2, 98], axis=0)
    return [round(float(v), 1) for v in (*lo, *hi)]


def _plan_of(sh) -> Callable[[Sequence[float]], Optional[List[str]]]:
    """Which plan of a sheet that draws several a point is on, by the titles printed under them (or over them, all alike): a function that gives the floors of
    that plan, or None when the titles do not say."""
    plans = [p for p in sh.get("plans") or () if set(p["floors"]) & set(sh["floors"])]
    marks = [m["at"] for m in list(sh["marks"]) + list(sh["lost"])]
    if len(plans) < 2 or not marks or len({tuple(p["floors"]) for p in plans}) < 2 or not set(sh["floors"]) <= {f for p in plans for f in p["floors"]}:
        return lambda p: None
    xs, ys = sorted(p["at"][0] for p in plans), sorted(p["at"][1] for p in plans)
    if ys[-1] - ys[0] < xs[-1] - xs[0]:                  # side by side: each mark is nearest its own title across the sheet
        if min(b - a for a, b in zip(xs, xs[1:])) < 100:
            return lambda p: None
        return lambda p: min(plans, key=lambda q: abs(q["at"][0] - p[0]))["floors"]
    if min(b - a for a, b in zip(ys, ys[1:])) < 100:
        return lambda p: None
    over, under = any(m[1] < ys[0] for m in marks), any(m[1] > ys[-1] for m in marks)
    if over == under:
        return lambda p: None
    order = sorted(plans, key=lambda q: q["at"][1], reverse=under)
    return lambda p: next((q["floors"] for q in order if (p[1] >= q["at"][1] if under else p[1] <= q["at"][1])), None)


def _nearest(pieces: Sequence[dict], p: Sequence[float]) -> dict:
    """The one of a sheet's drawings that a place is on, or nearest to."""
    off = lambda b: math.hypot(max(b[0] - p[0], 0.0, p[0] - b[2]), max(b[1] - p[1], 0.0, p[1] - b[3]))
    return min(pieces, key=lambda q: off(q["box"]))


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
    return P._Set(list(held["plumbing"]), list(held["structure"]), held["scales"], dict(held.get("titles") or {}), shifts, held.get("proofs"), held.get("named") or (), held.get("unnamed") or (), held.get("beams"), several=held.get("several"))


# ── one floor's marks ──────────────────────────────────────────────────────

class _Duct:
    __slots__ = ("trade", "sheet", "page", "at", "sheet_at", "w", "h", "d", "turn", "says", "tag", "note", "service", "alike", "reg", "short", "used", "more", "shape", "chute", "sizes", "unread", "loose", "also", "words", "which")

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
    return plain_reason(why) if is_program(N.title_refused(why)) else N.title_refused(why)


def _number(f: str) -> Optional[int]:
    n = P._numbered(f)
    return n[1] if n else None


def _letters(tag) -> str:
    m = re.match(r"[A-Z]+", str(tag or "").upper().replace(" ", ""))
    return m.group(0) if m else ""


def _own_name(tag) -> str:
    """A tag without the air it carries: KE 2-160 and KE 2-240 are one duct, whose air changes from floor to floor; KE 1 and KE 2 are two."""
    return re.sub(r"(?<=\d)\s*-\s*\d{2,4}$", "", re.sub(r"\s+", " ", str(tag or "").upper()).strip())


def _other_kind(a, b) -> bool:
    """Whether two tags name two services (KE and TE): their marks are never one duct, however near they stand."""
    p, q = _letters(a), _letters(b)
    return bool(p and q and p != q)


def _numbered(tag) -> str:
    """The name of a tag that says which duct it is (KE 1), or nothing: a tag of letters alone names a service, and one that could not be read whole names none."""
    n = _own_name(tag)
    return n if re.search(r"\d", n) and "?" not in n else ""


def _apart(a, b) -> bool:
    """Whether two tags are of two ducts: of two services, or of one with two numbers (TE 1 and TE 2)."""
    return _other_kind(a, b) or bool(_numbered(a) and _numbered(b) and _numbered(a) != _numbered(b))


def _place_of(m: dict, drawn: bool) -> Optional[Sequence[float]]:
    """Where on its sheet the outline of a note stands: known for a mark, and for a note that was not understood when its leader ends at one outline."""
    ends = m.get("ends") or ()
    return m["at"] if drawn else ends[0] if len(ends) == 1 else None


def _through(says, way):
    """The size a note prints for the way it goes through a slab. A note that calls it a riser and names no way stands for both."""
    return says.get(way) or says.get(D.OPEN)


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


def drawn_on(sh: dict, pid: str, page_of: Dict[str, str]) -> Callable[[Sequence[float]], Optional[bool]]:
    """Whether a place of a sheet is on the plan that lies on this architect's page. True: drawn there. False: on the plan of another floor of this sheet.
    None: on neither."""
    areas = {p: r["area"] for p, r in sh["regs"].items() if r.get("usable") and r.get("area")}

    def here(p) -> Optional[bool]:
        if pid not in areas:
            return True
        own = _off_area(areas[pid], p)
        if own > 0.02 and any(_off_area(v, p) < own - 0.02 for q, v in areas.items() if q != pid):
            return False
        return True if own <= AROUND else None if len(areas) == len({page_of.get(x) for x in sh["floors"]}) else False
    return here


def _one_floors(sh: dict, reg: dict, f: str) -> Tuple[Optional[str], Optional[Callable[[Sequence[float]], bool]]]:
    """(why nothing of the sheet is used on this floor, None), or (None, whether a place is on this floor's drawing) of a sheet that draws the plans of several
    floors: used where the title printed at a drawing gives the floor AND the line-up lies on that drawing."""
    said = lambda why: PC.of_sheet(sh["sheet"], why)
    apart = PC.given(sh.get("several"))
    mine = [q for q in apart["pieces"] if f in q["floors"]]
    if len(mine) != 1:
        return said(apart["why"]), None
    here = lambda p: _nearest(apart["pieces"], p) is mine[0]
    area = reg.get("area")
    if not area or not all(here(p) for p in ((area[0], area[1]), (area[2], area[3]), ((area[0] + area[2]) / 2, (area[1] + area[3]) / 2))):
        return said(f"{apart['why']}: the drawing titled for this floor is not shown to be the one that lies on the architect's plan"), None
    return None, here


class _Trades:
    """The marks of every floor on that floor's own plan."""

    def __init__(self, S: "P._Set", sheets: Sequence[dict], aside: Sequence[dict] = ()):
        self.S, self.sheets, self.aside = S, sheets, aside
        self.marks: Dict[Tuple[str, str], List[_Duct]] = defaultdict(list)
        self.lost: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        #: every ring and crossed outline of a mechanical plan: (shape, sizes in inches, place, sheet, the far ends of the lines that join it to a ring like it)
        self.bare: Dict[Tuple[str, str], List[tuple]] = defaultdict(list)
        self.spots: Dict[Tuple[str, str], List[Tuple[Tuple[float, float], Tuple[float, ...], str]]] = defaultdict(list)
        self.used: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        self.unused: Dict[Tuple[str, str], List[Tuple[dict, str]]] = defaultdict(list)
        self.traced: Dict[str, List[dict]] = {}
        self.shared: Dict[str, set] = {}                     # by trade: the tags that stand at more than one duct of a sheet
        for sh in sheets:
            for f in sh["floors"]:
                try:
                    self._floor(sh, f)
                except Exception as e:                       # this sheet is not used on this floor, and that is said there
                    log.exception("the sheet %s could not be laid on %s", sh["sheet"], f)
                    key = (f, sh["trade"])
                    for by in (self.marks, self.lost, self.bare, self.spots):
                        by[key] = [x for x in by[key] if sh["sheet"] not in ((x["sheet"],) if isinstance(x, dict) else (x.sheet,) if isinstance(x, _Duct) else x)]
                    self.used[key] = [s for s in self.used[key] if s is not sh]
                    self.unused[key].append((sh, f"the app failed on it ({type(e).__name__}), which is a fault of the app and not of the sheet"))

    def _floor(self, sh, f):
        key, pid = (f, sh["trade"]), self.S.page_of.get(f)
        ppi, reg = self.S.scales.get(pid or ""), sh["regs"].get(pid or "") or {}
        apart, titled = self.S.several.get(str(pid)), None
        why = sh["why_not"] or apart or (None if reg.get("usable") else str(reg.get("refused") or ("; ".join(reg.get("why_not") or ())) or "it could not be lined up with the architect's plan") if reg else
                                "no architect's plan of this floor could be used")
        if why is None and not ppi:
            why = P.no_scale(f, (self.S.pages.get(pid) or {}).get("sheet_number"))
        why = why if why == apart else _plain(why) if why else None
        if why is None and sh.get("several"):
            why, titled = _one_floors(sh, reg, f)
        if why:
            self.unused[key].append((sh, why))
            drawn = PC.given(sh.get("several"))["pieces"]
            on = _plan_of(sh) if not drawn else lambda p: _nearest(drawn, p)["floors"]
            for i, m in enumerate(list(sh["marks"]) + list(sh["lost"])):
                says = _said_of(m["says"], f)
                if says and f in (on(m["at"]) or (f,)):
                    self.lost[key].append({"place": _place_of(m, i < len(sh["marks"])), "sheet": sh["sheet"], "tag": m.get("tag"), "note": " / ".join(m["lines"]), "says": says, "at_sheet": m["at"], "at": None, "service": m.get("service"), "also": _named_too(m),
                                           "why": f"{sh['sheet']} was not used: {PC.after_its_name(sh['sheet'], str(why).removeprefix(str(sh['sheet']) + ': '))}"})
            return
        self.used[key].append(sh)
        laid = drawn_on(sh, pid, self.S.page_of)
        here = laid if titled is None else lambda p: laid(p) and titled(p)
        for w, m in ((w, m) for w in ("marks", "lost") for m in sh[w]) if titled else ():
            says = _said_of(m["says"], f)
            if says and laid(m["at"]) is not None and bool(laid(m["at"])) != titled(m["at"]):
                self.lost[key].append({"place": _place_of(m, w == "marks"), "sheet": sh["sheet"], "tag": m.get("tag"), "note": " / ".join(m["lines"]), "says": says, "at_sheet": m["at"], "at": None, "service": m.get("service"), "also": _named_too(m),
                                       "why": f"{PC.of_sheet(sh['sheet'], PC.given(sh['several'])['why'])}: here the title of the drawing and the place where the sheet lies on the architect's plan do not give the same floor"})
        away = [(m, w) for w in ("marks", "lost") for m in sh[w] if here(m["at"]) is None and _said_of(m["says"], f)]
        for m, w in away:
            self.lost[key].append({"place": _place_of(m, w == "marks"), "sheet": sh["sheet"], "tag": m.get("tag"), "note": " / ".join(m["lines"]), "says": _said_of(m["says"], f), "at_sheet": m["at"], "at": None, "service": m.get("service"), "also": _named_too(m),
                                   "why": "it is drawn beside the part of the sheet that lies on the architect's plan of this floor"})
        k = scale_of(reg) / ppi
        put = lambda x, y: to_arch(x, y, reg)
        if sh["trade"] == MECHANICAL:
            ends = defaultdict(list)
            for i, j in sh.get("joined") or ():
                ends[i].append(j)
                ends[j].append(i)
            self.bare[key] += [("round", (2 * r[2] * k,), put(r[0], r[1]), sh["sheet"], [put(*sh["rings"][j][:2]) for j in ends.get(i, ())]) for i, r in enumerate(sh["rings"]) if here(r[:2])]
            self.bare[key] += [("rect", (b["w"] * k, b["h"] * k), put(*b["at"]), sh["sheet"], []) for b in sh["boxes"] if here(b["at"])]
        for b in (b for b in sh["boxes"] if here(b["at"])):
            self.spots[key].append((put(*b["at"]), (b["w"] * k, b["h"] * k), sh["sheet"]))
        for r in (r for r in sh["rings"] if here(r[:2])) if sh["trade"] == SPRINKLER else ():
            self.spots[key].append((put(r[0], r[1]), (2 * r[2] * k,), sh["sheet"]))
        got: List[_Duct] = []
        for m in (m for m in sh["marks"] if here(m["at"])):
            got.append(self._mark(sh, f, reg, k, _at_its_size(m, sh["boxes"], k), None))
        for m in (m for m in sh["lost"] if here(m["at"])):
            near = m.get("near")
            says = _said_of(m["says"], f)
            if not says:
                continue
            if near and m["why"].startswith("its leader ends at no") and any(v and _same_size((v[0], v[1]), ("rect", (near["w"] * k, near["h"] * k))) for v in says.values()):
                got.append(self._mark(sh, f, reg, k, dict(m, **{x: near[x] for x in ("at", "shape", "w", "h", "turn")}), near["off"] * k))
                continue
            self.lost[key].append({"place": _place_of(m, False), "sheet": sh["sheet"], "tag": m.get("tag"), "note": " / ".join(m["lines"]), "says": says, "at_sheet": m["at"], "at": put(*m["at"]), "why": m["why"], "service": m.get("service"), "also": _named_too(m), "ends": [put(*p) for p in m.get("ends") or ()]})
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
                same.also = same.also + [a for a in m.also if a not in same.also]

    def _mark(self, sh, f, reg, k, m, short) -> _Duct:
        return _Duct(trade=sh["trade"], sheet=sh["sheet"], page=self.S.page_of[f], at=to_arch(*m["at"], reg), sheet_at=tuple(m["at"]), w=(m.get("w") or 0) * k or None, h=(m.get("h") or 0) * k or None,
                     d=(m.get("d") or 0) * k or None, turn=float(m.get("turn") or 0.0), says=_said_of(m["says"], f), tag=m.get("tag"), note=" / ".join(m["lines"]), service=m.get("service"),
                     alike=[to_arch(*p, reg) for p in m.get("alike") or ()], reg=reg, short=short, more=m.get("more"), shape=m.get("shape"), chute=m.get("chute"),
                     sizes=[(x["kind"], tuple(x["size"])) for x in m["says"] if x.get("size")], also=_named_too(m), words=_goes_on(m), which=m.get("which"),
                     loose=len(sh["floors"]) > 1 and all(not x["floors"] for x in m["says"]),
                     unread={x["way"] for x in m["says"] if x["kind"] == D.SMUDGED and (not x["floors"] or _number(f) in x["floors"])})


def _named_too(m: dict) -> List[tuple]:
    """The other pipes a note names: [(kind, size, its words)]."""
    return [(a["kind"], tuple(a["size"]), a["text"]) for a in m.get("also") or ()]


def _goes_on(m: dict) -> str:
    """What a note says behind the riser it is read for."""
    return " ".join(x for x in (str(m.get("more") or "").strip(), " ".join(m.get("rest") or ())) if x)


def _at_its_size(m: dict, boxes: Sequence[dict], k: float) -> dict:
    """A mark whose outline is not drawn at any size its note prints, while one crossed outline that it covers in part is: the leader ended at the outline with a
    fitting over it, and the duct is the one of the printed size."""
    if m.get("shape") != "rect" or not m.get("w"):
        return m
    sizes = [(s["kind"], tuple(s["size"])) for s in m["says"] if s.get("size") and s["kind"] == "rect"]
    drawn = lambda b: ("rect", (b["w"] * k, b["h"] * k))
    if not sizes or any(_same_size(s, drawn(m)) for s in sizes):
        return m
    reach = math.hypot(m["w"], m["h"]) / 2
    fit = [b for b in boxes if math.dist(b["at"], m["at"]) <= reach and any(_same_size(s, drawn(b)) for s in sizes)]
    if not fit or max(math.dist(a["at"], b["at"]) for a in fit for b in fit) * k > 1.0:
        return m
    b = min(fit, key=lambda b: math.dist(b["at"], m["at"]))
    return dict(m, at=b["at"], w=b["w"], h=b["h"], turn=b["turn"])


def _same_size(a, b, off: float = DRAWN_IN) -> bool:
    x, y = sorted(a[1]), sorted(b[1])
    return (a[0] == "rect") == (b[0] == "rect") and len(x) == len(y) and all(abs(p - q) <= off for p, q in zip(x, y))


def _say(size) -> str:
    if not size:
        return "no size"
    kind, v = size
    return f"{v[0]:g} x {v[1]:g} in" if kind == "rect" else f"{v[0]:g} in round" if kind == "round" else Z.said(v[0])


def _ways(says) -> str:
    said = " and ".join(f"{_say(v) + ' ' if v else ''}{'UP' if w == D.UP else 'DN'}" for w, v in sorted(says.items()) if w != D.OPEN)
    return said or f"{_say(says.get(D.OPEN)) + ' ' if says.get(D.OPEN) else ''}riser, without UP or DN,"


# ── one floor ──────────────────────────────────────────────────────────────

def add(docs: Sequence[dict], held: Dict[str, Any], answers: Optional[Dict[str, Any]] = None) -> List[dict]:
    """Each floor's document with its "ducts" and "duct_info". A reading made before these sheets were read (`held` without "trades") keeps its documents as
    they are, with two empty lists."""
    trades = held.get("trades")
    if not trades or not trades.get("sheets"):
        return [dict(d, ducts=d.get("ducts") or [], duct_info=d.get("duct_info")) for d in docs]
    S = _set_of(held)
    # (a reading of before the app told these reasons apart keeps the one it was given: it is said again as it is)
    T = _Trades(S, [dict(sh, why_not=why_no_floor(sh["title"])) if sh["why_not"] == NO_FLOOR else sh for sh in trades["sheets"]], trades.get("aside") or ())
    return _one_look([_add(d, S, T, dict(answers or {})) for d in docs])


def _one_look(docs: List[dict]) -> List[dict]:
    """A row that is drawn without a word on floor after floor is one look: it is asked about once, its floors named, and the answer is kept for each of them.
    A person may still change it for one floor."""
    rows: Dict[tuple, List[Tuple[dict, dict]]] = defaultdict(list)
    for d in docs:
        for q in d["questions"]:
            if q.get("look"):
                rows[q["look"]].append((d, q))
    for got in rows.values():
        if len({d["floor"]["key"] for d, _q in got}) == len(got) > 1:
            names = [P.the_floor(d["floor"]["key"]) for d, _q in got]
            q0, slab = got[0][1], got[0][0]["floor"]["slab"]
            text = q0["text"].replace(f"the {slab}", f"the slabs of {', '.join(names[:-1])} and {names[-1]}", 1)
            same = [{"id": q["id"], "floor": d["floor"]["key"], "text": q["text"]} for d, q in got]
            for _d, q in got:
                q.update(text=text, same=same, why=f"{q['why']}. The plans of these {len(got)} floors draw it the same way: one answer counts for each of them")
    for d in docs:
        for q in d["questions"]:
            q.pop("look", None)
    return docs


def _add(doc: dict, S, T: _Trades, answers: dict) -> dict:
    f = doc["floor"]["key"]
    go, no, ask, notes, broke = [], [], [], [], list(doc.get("broke") or ())
    for trade in (MECHANICAL, SPRINKLER):
        mine: Tuple[list, list, list, list] = ([], [], [], [])
        try:
            _cross(doc, S, T, f, trade, *mine, answers)
        except Exception as e:                               # the other trade, the pipes and the other floors stand without it
            log.exception("the %s plans of %s could not be worked out", trade, f)
            why = P.failed_words(f"The {trade} plans", f, e)
            mine = ([], [_lost_row(trade, T, f, why)], [], [why])
            broke.append({"trade": trade, "text": why})
        for to, x in zip((go, no, ask, notes), mine):
            to += x
    ppi = doc["frame"].get("ppi")
    rows: List[dict] = []
    if ppi:
        go.sort(key=lambda g: (math.floor(g["at"][1] / (60.0 * ppi)), round(g["at"][0], 1), round(g["at"][1], 1)))
        made = []
        for g in go:
            try:
                made.append((g, _row(doc, S, g, ppi, no, answers)))
            except Exception as e:
                log.exception("a hole of %s could not be worked out", f)
                x = g["m"] or g["q"]
                why = P.failed_words(f"The hole of a {x.name} on {x.sheet}", f, e)
                broke.append({"trade": "hole", "name": f"a hole of {x.sheet}", "text": why})
                no.append(dict(_lost_row(x.trade, T, f, why), tag=x.tag, service=x.name, sheet=x.sheet, at_pt=[round(v, 2) for v in g["at"]]))
                made.append((g, None))
        rows = [r for _g, r in made if r]
        rows = NO.keep(rows, answers, f, ppi, "D-")
        number = {id(g): r["no"] if r else None for g, r in made}
        for n in no:                                     # an entry whose hole is already drawn names it
            held_ = [number.get(x) for x in n.pop("holes", ())]
            n["reason"] = n["reason"].replace(HOLES, " and ".join(x for x in held_ if x) or "in the opening the engineer already draws")
    wants = [r["no"] for r in rows if r["kind"] == "duct" and r["size"]["text"] and not r["hole"]["text"]]
    if wants and DUCT_RULE not in answers:
        ask.append({"id": DUCT_RULE, "text": "Is the hole for a duct 1 in larger than the duct on every side, on every floor?", "why": "no note that could be read says how much larger than a duct its hole is. 1 in on every side is the app's "
                    "suggestion, not the engineer's; the maker of the fire damper may ask for more", "sleeve_nos": [], "choices": None, "at_pt": None, "answer": None})
    if rows:
        _in_a_stair(rows, doc, ppi)
    no = sorted(no, key=lambda n: (n["settled"], str(n["reason"]), str(n["sheet"]), str(n["tag"]), n["at_sheet_pt"] or [0, 0]))
    sheets = []
    for trade in (MECHANICAL, SPRINKLER):
        sheets += [{"sheet": sh["sheet"], "title": sh["title"], "trade": trade, "page_id": sh["page_id"], "used": True, "why_not": None, "rms_in": _rms(sh["regs"][S.page_of[f]], ppi), "lineup": sh["regs"][S.page_of[f]]} for sh in T.used[(f, trade)]]
        sheets += [{"sheet": sh["sheet"], "title": sh["title"], "trade": trade, "page_id": sh["page_id"], "used": False, "why_not": why, "rms_in": None} for sh, why in T.unused[(f, trade)]]
    maybe = {trade: got for trade in (MECHANICAL, SPRINKLER) if not T.used.get((f, trade)) and not T.unused.get((f, trade)) for got in [_maybe(T, f, trade)] if got}
    info = {"sheets": sheets, **({"maybe": maybe} if maybe else {}), "not_placed": no, "notes": notes, "unnamed": [{"sheet": sh["sheet"], "title": sh["title"], "why": sh["why_not"]} for sh in T.sheets if not sh["floors"]],
            "counts": {"placed": len(rows), "ducts": sum(1 for r in rows if r["kind"] == "duct"), "risers": sum(1 for r in rows if r["kind"] != "duct"), "sized": sum(1 for r in rows if r["hole"]["text"]),
                       "no_size": sum(1 for r in rows if not r["size"].get("text")), "no_hole": sum(1 for r in rows if r["size"].get("text") and not r["hole"]["text"]),
                       "not_placed": sum(n["count"] for n in no if not n["settled"]), "settled": sum(1 for n in no if n["settled"])}}
    return E.decided(dict(doc, ducts=rows, duct_info=info, questions=list(doc["questions"]) + ask, not_read=[*(w["text"] for w in broke if w["text"] not in doc["not_read"]), *_not_read(doc, f, T, rows, info)], **({"broke": broke} if broke else {})))


def _lost_row(trade: str, T: _Trades, f: str, why: str) -> dict:
    """The row of a trade, or of one of its holes, that the app failed on: in the list of what is not placed, never as settled."""
    sheets = [str(s["sheet"]) for s in T.used.get((f, trade), ())] + [str(s["sheet"]) for s, _w in T.unused.get((f, trade), ())]
    return {"tag": None, "service": "ducts" if trade == MECHANICAL else "sprinkler and standpipe risers", "count": 1, "sheet": ", ".join(sheets) or None, "at_sheet_pt": None, "at_pt": None, "reason": why, "settled": False, "mark": False, "trade": trade}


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
    lows = [m for m in T.marks.get((b, trade), ()) if D.UP in m.says or D.OPEN in m.says] if b else []
    low_used = bool(b and T.used.get((b, trade)))
    here_used = bool(T.used.get((f, trade)))
    sh = S.shift(S.page_of[f], S.page_of[b]) if b and S.page_of.get(f) and S.page_of.get(b) else None
    outline = P._outline(doc["frame_members"])
    few = P._outline(doc["frame_members"], 3) if outline is None else None     # too few to say where the slab ends, enough to ask
    known = any(sh_["trade"] == trade for sh_ in T.sheets)
    if not known:
        return
    if not here_used and not T.unused.get((f, trade)):
        notes += maybe_said(_maybe(T, f, trade), trade, P.the_floor(f)) or [f"No {trade} plan of {P.the_floor(f)} was found in the set."]
    if b and not low_used and here_used:
        notes.append(f"No {trade} plan of {P.the_floor(b)}, the floor below, could be used: {word} are judged by this floor's plan alone.")

    def out(tag, service, sheet, at_sheet, at, reason, settled=False, count=1, holes=()):
        no.append({"tag": tag, "service": service, "count": count, "sheet": sheet, "at_sheet_pt": [round(v, 2) for v in at_sheet] if at_sheet else None, "at_pt": None if at is None else [round(v, 2) for v in at],
                   "reason": reason, "settled": settled, "mark": False, "trade": trade, **({"holes": [id(g) for g in holes]} if holes else {})})
    what = lambda m: m.name if trade == SPRINKLER else "duct"

    def row(m, places, up, spots_):
        """The plain marks in a row with the one a note is written at: a person says once whether they are the same."""
        size, n = _through(m.says, D.UP if up else D.DOWN), len(places)
        many = f"{n} more round mark{'s' if n > 1 else ''}"
        said_ = f"{m.sheet}{', the floor below,' if up else ''} draws {many} in a row with the one it calls \"{m.note}\", with no size or direction at {'them' if n > 1 else 'it'}"
        ident = FN.ident(answers, f, lambda f: f"duct:{f}:" + hashlib.sha1(f"{f}|{trade}|row|{m.sheet}|{m.note}|{sorted((round(p[0]), round(p[1])) for p in m.alike)}".encode()).hexdigest()[:10])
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
                        "choices": None, "at_pt": [round(v, 2) for v in places[len(places) // 2]], "at_pts": [[round(v, 2) for v in p] for p in places], "answer": None, "looks": _shown(T, m, [m.at, *m.alike])})
        out(None, what(m), m.sheet, None, places[0], said_ + ": whether they go through this slab too is asked" + (f" (this floor's plan draws a mark at {spots_} of them)" if spots_ else ""), False, n)
    down_to = lambda q: (q.at[0] - sh["dx"], q.at[1] - sh["dy"])

    def reach(m, q):
        """How far one duct's middle may stand from the other's: the drawings' own error, and half of what the two outlines differ by (they may lie flush)."""
        big = lambda x: max(x.w or 0, x.h or 0, x.d or 0)
        return P.SAME_PIPE_IN + sh["err_in"] + abs(big(m) - big(q)) / 2

    def where(m, q) -> str:
        """Where the plan of the floor below draws the duct of this one: the same place, or how far away."""
        d = math.dist(m.at, down_to(q)) / ppi if sh and ppi else 0.0
        return "at the same place" if d < P.ONE_PIPE_IN else f"{P.feet(d)} away"

    def from_above(m) -> Optional[_Duct]:
        """The mark of the floor above that is this pipe on its way down: the same size, DN alone there too, at this place; where the two plans can't be laid on
        one another, the only one of that size on both."""
        if D.DOWN not in m.says or D.UP in m.says or len(S.storeys) < 2:
            return None
        g, size = S.storeys[1], m.says[D.DOWN]
        # one that says UP too is the riser's own word of every floor (see above): under it, a mark that says DN alone does go down. Of two risers side by side the nearest counts, and where
        # none is clearly the nearest the hole stays
        every = [o for o in T.marks.get((g, trade), ()) if D.DOWN in o.says and o.says[D.DOWN] == size]
        a, b_ = S.page_of.get(f), S.page_of.get(g)
        lay = S.shift(a, b_) if a and b_ and ppi else None
        if lay:
            near = sorted(((math.dist(m.at, (o.at[0] - lay["dx"], o.at[1] - lay["dy"])) / ppi, i) for i, o in enumerate(every)))
            near = [every[i] for d, i in near if d <= P.SAME_PIPE_IN + lay["err_in"] and d < near[0][0] + NEAREST_IN]
            return near[0] if near and not any(D.UP in o.says for o in near) else None
        return every[0] if len(every) == 1 and D.UP not in every[0].says and sum(o.says.get(D.DOWN) == size for o in here) == 1 else None

    asked_here: List[dict] = []

    def query(x, at, says, rest, m, q, sh):
        """One yes or no of a person about one mark: does it come up through this slab."""
        ident = FN.ident(answers, f, lambda f: f"duct:{f}:" + hashlib.sha1(f"{f}|{trade}|{round(at[0])}|{round(at[1])}|{x.note}".encode()).hexdigest()[:10])
        off = P._outside(outline, at, ppi) if ppi and outline is not None else 0.0
        if off > 0:
            rest += f". The place is {P.feet(off)} outside the columns and walls the framing plan draws"
        said, size = str(answers.get(ident) or "").lower(), x.says.get(D.UP) or x.says.get(D.DOWN) or x.says.get(D.OPEN)
        if said == "yes":
            go.append({"m": m, "q": q, "at": at, "basis": "person", "text": f"{says}, and a person said that it goes through this slab here", "sh": sh, "doubt": []})
        elif said == "no":
            out(x.tag, what(x), x.sheet, x.sheet_at, at, f"{says}: a person said that it does not go through this slab here", True)
        else:
            ask.append({"id": ident, "text": f"Does the {_say(size) + ' ' if size else ''}{what(x)} come up through the {doc['floor']['slab']} here?", "why": says + rest, "sleeve_nos": [], "choices": None,
                        "at_pt": [round(v, 2) for v in at], "answer": None, "looks": _shown(T, x, [x.at])})
            out(x.tag, what(x), x.sheet, x.sheet_at, at, says + rest)
            if m is x:
                asked_here.append({"tag": x.tag, "size": size, "sheet": x.sheet, "at": at, "place": x.sheet_at})
    def one(m, q) -> Optional[bool]:
        """Whether two marks may be one duct: of one service, near; of two services, only where the two outlines cover one another by half, as two ducts cannot."""
        d = math.dist(m.at, down_to(q)) / ppi
        if d > reach(m, q):
            return None
        least = lambda x: min(v for v in (x.w, x.h, x.d, 2 * P.SAME_PIPE_IN) if v)
        return True if not _other_kind(m.tag, q.tag) else False if d <= min(least(m), least(q)) / 2 and _through(m.says, D.DOWN) == _through(q.says, D.UP) else None
    pair: Dict[int, int] = {}
    if sh and ppi:
        near = sorted((not same, math.dist(m.at, down_to(q)) / ppi, k, j) for k, m in enumerate(here) for j, q in enumerate(lows) for same in [one(m, q)] if same is not None)
        for _s, _d, k, j in near:
            if k not in pair and j not in pair.values():
                pair[k] = j
    for k, m in enumerate(here):
        q = lows[pair[k]] if k in pair else None
        if m.loose and len(m.says) == 1 and (any(o.sheet == m.sheet and o.sheet_at == m.sheet_at for o in T.marks.get((b, trade), ())) or any(o["sheet"] == m.sheet for o, _why in T.unused.get((b, trade), ()))):
            # one plan stands for both floors and its note names none: it goes one way only, and on which of the two it starts or ends, the plan cannot say
            if D.OPEN in m.says and q is not None:       # a riser with a note on both floors: it stands on both
                go.append({"m": m, "q": q, "at": m.at, "basis": "both_floors", "text": f"{m.sheet} is the plan of this floor and of the floor below, and draws the riser on both", "sh": sh, "doubt": []})
                continue
            query(m, m.at, f"{m.sheet} is one plan for this floor and the floor below, and says {_ways(m.says)} without naming a floor", ": on which of them it starts or ends, the plan does not say", m, q, sh)
        elif set(m.says) == {D.OPEN}:
            spot = _spot(T, (b, trade), (m.at[0] + sh["dx"], m.at[1] + sh["dy"]), ppi, sh, m.says[D.OPEN]) if q is None and sh and ppi else None
            if q is not None or spot:
                go.append({"m": m, "q": q, "at": m.at, "basis": "both_floors", "text": f"{m.sheet} says {_ways(m.says)} here, and {q.sheet if q else spot[2]}, the floor below, draws "
                           + (f"it {where(m, q)} and says {_ways(q.says)}" if q else "a riser mark at the same place, without a note"), "sh": sh, "doubt": []})
            else:
                query(m, m.at, f"{m.sheet} calls it a riser (\"{m.note}\") and does not say UP or DN", f", and {f'the {trade} plan of the floor below draws ' + _there(T, (b, trade), lows, (m.at[0] + sh['dx'], m.at[1] + sh['dy']), ppi, sh) if low_used and sh else f'no {trade} plan of the floor below could be used'}", m, q, sh)
        elif trade == SPRINKLER and i == 0 and q is None and D.UP in m.says and D.DOWN in m.says:
            out(m.tag, what(m), m.sheet, m.sheet_at, m.at, f"{m.sheet} says {_ways(m.says)} here, and {P.the_floor(f)} is the lowest floor this set draws. A sprinkler plan prints the same UP/DN at a riser on every floor, and no floor under this one is "
                "drawn that the pipe could go down to: no hole is drawn in this slab. If the pipe does go under it, the sprinkler contractor says where")
            continue
        elif trade == SPRINKLER and i == 0 and q is None and (over := from_above(m)):
            out(m.tag, what(m), m.sheet, m.sheet_at, m.at, f"{m.sheet} says {_ways(m.says)} here, and {over.sheet} says {_ways(over.says)} at it on the floor above: the pipe comes down to {P.the_floor(f)}, which is the lowest floor this "
                "set draws. No hole is drawn in this slab. If the pipe does go under it, the sprinkler contractor says where")
            continue
        elif D.DOWN in m.says:
            text = f"{m.sheet} says {_ways(m.says)}" + (f", and {q.sheet}, the floor below, draws it {where(m, q)} and says {_ways(q.says)}" if q else "")
            go.append({"m": m, "q": q, "at": m.at, "basis": "both_floors" if q else "up_dn_note", "text": text, "sh": sh,
                       "doubt": [f"{m.sheet} calls it {m.tag} and {q.sheet}, the floor below, {q.tag}: see which it is"] if q and _other_kind(m.tag, q.tag) else []})
        elif q is not None:
            go.append({"m": m, "q": q, "at": m.at, "basis": "both_floors", "text": f"{q.sheet}, the floor below, says {_ways(q.says)}, and {m.sheet} draws it {where(m, q)}", "sh": sh, "doubt": []})
        elif low_used and sh or not i:
            out(m.tag, what(m), m.sheet, m.sheet_at, m.at, f"{m.sheet} says {_ways(m.says)}: " + ("it is one plan for several floors and the note names none. On whichever of them it starts, it goes up from there, not through this slab" if m.loose else
                "it goes only up from here, through the slab above, not this one"), True)
        else:
            out(m.tag, what(m), m.sheet, m.sheet_at, m.at, f"{m.sheet} says {_ways(m.says)} here, and no {trade} plan of the floor below could be used: whether it comes up through this slab, the drawings do not show")
        if m.alike and D.DOWN in m.says:
            row(m, [tuple(p) for p in m.alike], False, 0)
    taken = set(pair.values())
    some: List[dict] = []                                # what goes up through this slab from the floor below at a place that is not known here
    if sh and ppi:                                      # the plan below ends a duct here and this plan begins one of its size a few feet away
        free = [j for j in range(len(lows)) if j not in taken]
        for g in [g for g in go if g["m"] is not None and g["q"] is None and g["m"].trade == trade]:
            near = sorted((math.dist(g["m"].at, down_to(lows[j])) / ppi, j) for j in free if _through(lows[j].says, D.UP) and _through(lows[j].says, D.UP) == _through(g["m"].says, D.DOWN) and not _apart(lows[j].tag, g["m"].tag))
            if near and near[0][0] <= STEP_IN and (len(near) == 1 or near[1][0] > 2 * near[0][0]):
                q = lows[near[0][1]]
                size = _say(_through(q.says, D.UP))
                g["doubt"].append(f"{q.sheet}, the floor below, draws a {size} {what(q)} going up {P.feet(near[0][0])} from here: if they are one, the two plans do not agree on its place")
                if sum(1 for o in go if o["m"] is not None and o["q"] is None and _through(o["m"].says, D.DOWN) == _through(q.says, D.UP) and not _apart(o["m"].tag, q.tag) and math.dist(o["at"], down_to(q)) / ppi <= STEP_IN) == 1:
                    # one riser that steps aside, with a tag or without: this floor's own plan says where it comes through, and the doubt stands at that hole
                    free.remove(near[0][1])
                    taken.add(near[0][1])
                    out(q.tag, what(q), q.sheet, q.sheet_at, down_to(q), f"{q.sheet}, the floor below, says {_ways(q.says)} at this place, and {g['m'].sheet} draws a {what(q)} of the same size coming up {P.feet(near[0][0])} "
                        f"away: its hole is drawn there, {HOLES}, with the doubt said on it", True, 1, [g])
    for j, q in enumerate(lows):
        at = down_to(q) if sh and ppi else None
        if q.alike:
            there = [(p[0] - sh["dx"], p[1] - sh["dy"]) if sh and ppi else None for p in q.alike]
            row(q, there, True, sum(1 for a in there if a and any(math.dist(a, s[0]) / ppi <= P.SAME_PIPE_IN for s in T.spots.get((f, trade), ()))))
        if j in taken:
            continue
        if at is None:
            some.append({"place": q.sheet_at, "tag": q.tag, "size": _through(q.says, D.UP), "name": what(q), "sheet": q.sheet, "at_sheet": q.sheet_at, "at": None, "says": f"{q.sheet}, the floor below, says {_ways(q.says)}",
                         "why": f"{q.sheet}, the floor below, says {_ways(q.says)}, and " + ("its plan could not be laid under this one" if ppi else "no plan of this floor could be used") + ": its place on this slab is not known"})
            continue
        spot = None
        if here_used:
            size = _through(q.says, D.UP)
            spot = _spot(T, (f, trade), at, ppi, sh, size)
            if not spot and size is not None and size[0] != "rect":      # a round duct is drawn as a plain ring: one of its size at its place is it
                near = [x for x in T.bare.get((f, trade), ()) if x[0] == "round" and _same_size(x[:2], size) and math.dist(x[2], at) / ppi <= P.SAME_PIPE_IN + sh["err_in"]]
                spot = (near[0][2], near[0][1], near[0][3]) if len(near) == 1 else None
        if spot:
            go.append({"m": None, "q": q, "at": at, "basis": "both_floors", "text": f"{q.sheet}, the floor below, says {_ways(q.says)}, and {spot[2]} draws a {'riser' if trade == SPRINKLER else 'round' if len(spot[1]) == 1 else 'crossed'} mark at the same place, without a note", "sh": sh, "doubt": []})
        elif not here_used and D.UP not in q.says:
            query(q, at, f"{q.sheet}, the floor below, calls it a riser (\"{q.note}\") and does not say UP or DN", f", and no {trade} plan of this floor could be used", None, q, sh)
        elif not here_used:
            off = P._outside(outline, at, ppi)
            if off > P.YARD_IN:                          # the slab of a bulkhead or of a floor that steps back does not reach there
                out(q.tag, what(q), q.sheet, q.sheet_at, at, f"{q.sheet}, the floor below, says {_ways(q.says)} at a place {P.feet(off)} outside the columns and walls of this floor: this slab may not reach there, and no {trade} plan of this floor "
                    "could be used to tell")
                continue
            if P._outside(few, at, ppi) > P.YARD_IN:
                query(q, at, f"{q.sheet}, the floor below, says {_ways(q.says)}", f", and no {trade} plan of this floor could be used. The few columns and walls read on this floor end {P.feet(P._outside(few, at, ppi))} from here, "
                      "so this slab may not reach there", None, q, sh)
                continue
            go.append({"m": None, "q": q, "at": at, "basis": "up_note", "text": f"{q.sheet}, the floor below, says {_ways(q.says)}", "sh": sh,
                       "doubt": [f"only {q.sheet}, the floor below, shows it: no {trade} plan of this floor could be used, and the {what(q)} may step aside above the ceiling"]
                       + ([f"it stands {P.feet(off)} outside the columns and walls of this floor: see that this slab reaches there"] if off > 0 else [])})
        elif (moved := _moved(q, lows, go, down_to, ppi)):
            g, off = moved
            out(q.tag, what(q), q.sheet, q.sheet_at, at, f"{q.sheet}, the floor below, draws it a second time going up, {P.feet(off)} from here, and this floor's plan draws that one coming up: it steps aside below this slab, and its hole is there, {HOLES}", True, 1, [g])
        elif (twin := _asked_aside(q, at, asked_here, lows, taken, down_to, ppi)):
            out(q.tag, what(q), q.sheet, q.sheet_at, at, f"{q.sheet}, the floor below, says {_ways(q.says)} at this place, and {twin['sheet']} draws one {what(q)} of that size {P.feet(math.dist(twin['at'], at) / ppi)} away and says neither UP nor DN there: "
                "it is asked about at that place, and not a second time here", True)
        else:
            query(q, at, f"{q.sheet}, the floor below, says {_ways(q.says)}", f" at this place, and the {trade} plan of this floor draws {_there(T, (f, trade), here, at, ppi, sh)}", None, q, sh)
    lost_as = "duct" if trade == MECHANICAL else "sprinkler or standpipe riser"
    for x in T.lost.get((b, trade), ()) if b else ():
        if D.UP in x["says"] or D.OPEN in x["says"]:
            some.append({"place": x["place"], "laid": x["at"] is not None, "tag": x["tag"], "size": _through(x["says"], D.UP), "name": lost_as, "sheet": x["sheet"], "at_sheet": x["at_sheet"], "at": None, "says": f"\"{x['note']}\" on {x['sheet']}, the floor below, goes up through this slab",
                         "why": f"\"{x['note']}\" on {x['sheet']}, the floor below, " + ("goes up through this slab" if D.UP in x["says"] else "calls it a riser") + f": {x['why']}"})
    own = [{"place": x["place"], "laid": x["at"] is not None, "tag": x["tag"], "size": _through(x["says"], D.DOWN), "name": lost_as, "sheet": x["sheet"], "at_sheet": x["at_sheet"], "at": x["at"], "says": f"\"{x['note']}\" on {x['sheet']} comes up through this slab", "why": f"\"{x['note']}\": {x['why']}"}
           for x in T.lost.get((f, trade), ()) if D.DOWN in x["says"] or D.OPEN in x["says"]]
    _same_things(some, own, go, trade, out, asked_here, _Proof(T, f, b, trade, sh, ppi))
    if sh and ppi and trade == MECHANICAL:
        _bare(doc, T, f, b, sh, go, ask, answers, out)
    if trade == MECHANICAL and here_used and b and ppi:
        _shafts(doc, T, f, b, sh, go, ask, answers, out)
    # every other pipe a note names: its arrow ends at the one riser, and no place is shown for the rest
    second = [(m, m.sheet, m.sheet_at, m.at, a, "", [g for g in go if g["m"] is m]) for m in here for a in m.also or ()]
    second += [(None, x["sheet"], x["at_sheet"], x["at"], a, "", []) for x in T.lost.get((f, trade), ()) for a in x["also"]]
    told = {(a[1], a[2]) for _m, _s, _p, _q, a, _b, _g in second}
    second += [(q, q.sheet, q.sheet_at, down_to(q) if sh and ppi else None, a, ", the floor below,", [g for g in go if g["q"] is q]) for q in lows for a in q.also or () if (a[1], a[2]) not in told]
    second += [(None, x["sheet"], x["at_sheet"], None, a, ", the floor below,", []) for x in (T.lost.get((b, trade), ()) if b else ()) for a in x["also"] if (a[1], a[2]) not in told and not ({D.DOWN} == set(x["says"]))]
    for m, sheet, at_sheet, at, (kind, size, text), low, holes in second:
        kind_ = "duct" if trade == MECHANICAL else "pipe"
        out(None, lost_as, sheet, at_sheet, at, f"the note of {sheet}{low} at {HOLES if holes else 'this place'} names one more {kind_}, \"{text}\"" + (f", and its arrow ends at the other {kind_} alone" if m is not None else "")
            + f": where the {_say((kind, size))} {kind_} goes through this slab, the plan does not show", False, 1, holes)
    for x in T.lost.get((f, trade), ()):
        if D.DOWN in x["says"] or D.OPEN in x["says"]:
            continue
        elif not i or low_used:
            out(x["tag"], word[:-1] if trade == MECHANICAL else "sprinkler or standpipe riser", x["sheet"], x["at_sheet"], x["at"], f"\"{x['note']}\" of {x['sheet']} says UP only: not this slab", True)


def _shafts(doc, T, f, b, sh, go, ask, answers, out) -> None:
    """The crossed outlines that neither plan writes a word at and both draw: at one place, or, where the plan below could not be laid under this one, the only one
    of its size on each. A shaft's duct is drawn so, and so is a register: a person says which."""
    ppi, S = doc["frame"]["ppi"], T.S
    here = [x for x in T.bare.get((f, MECHANICAL), ()) if x[0] == "rect"]
    noted = [m.at for m in T.marks.get((f, MECHANICAL), ())] + [p for x in T.lost.get((f, MECHANICAL), ()) if x["at"] for p in [x["at"]] + x.get("ends", [])] + [g["at"] for g in go] + [y["at"] for y in _traced(T, f)]
    clear = lambda x: all(math.dist(x[2], p) / ppi > max(P.SAME_PIPE_IN, max(x[1]) / 2) for p in noted)
    found = []
    if sh:
        r = P.SAME_PIPE_IN + sh["err_in"]
        low = [x for x in T.bare.get((b, MECHANICAL), ()) if x[0] == "rect"]
        found = [(x, y[3]) for x in here if clear(x) for y in [next((y for y in low if y[3] != x[3] and _same_size(x[:2], y[:2]) and math.dist((y[2][0] - sh["dx"], y[2][1] - sh["dy"]), x[2]) / ppi <= r), None)] if y]
    else:
        def silent(s):
            at = [m["at"] for m in list(s["marks"]) + list(s["lost"])] + [m["near"]["at"] for m in s["lost"] if m.get("near")] + [p for m in s["lost"] for p in m.get("ends") or ()]
            return [q for q in s["boxes"] if all(math.dist(q["at"], p) > max(q["w"], q["h"]) / 2 for p in at)]
        alike = lambda p, q: all(abs(u - v) <= 0.03 * v for u, v in zip(sorted((p["w"], p["h"])), sorted((q["w"], q["h"]))))
        for top in T.used.get((f, MECHANICAL), ()):
            for low in [s for s, _why in T.unused.get((b, MECHANICAL), ())] + T.used.get((b, MECHANICAL), []):
                reg = top["regs"][S.page_of[f]]
                for q in silent(top) if low is not top else ():
                    if sum(alike(q, p) for p in silent(top)) == 1 == sum(alike(q, p) for p in silent(low)):
                        at = to_arch(*q["at"], reg)
                        found += [(x, low["sheet"]) for x in here if x[3] == top["sheet"] and math.dist(x[2], at) < 0.5 and clear(x) and min(x[1]) >= SHAFT_IN]
    groups: Dict[tuple, List[tuple]] = defaultdict(list)
    for x, other in found:
        if not any(math.dist(x[2], y[2]) / ppi <= P.SAME_PIPE_IN for g in groups.values() for y, _o in g):
            groups[(x[3], other, *(round(v) for v in sorted(x[1], reverse=True)))].append((x, other))
    for (sheet, other, w, h), rows in sorted(groups.items()):
        n, at = len(rows), [x[2] for x, _o in rows]
        say = f"{sheet} draws {'a' if n == 1 else n} crossed outline{'' if n == 1 else 's'} of {w} x {h} in here with no size and no UP or DN that could be read, and {other}, the floor below, " + (
            f"draws {'one' if n == 1 else 'one of that size at each place'}{' of that size at the same place' if n == 1 else ''}" if sh else "which could not be laid under it, draws one of that size in the same way")
        ident = FN.ident(answers, f, lambda f: f"duct:{f}:" + hashlib.sha1(f"{f}|shaft|{sorted((round(p[0]), round(p[1])) for p in at)}".encode()).hexdigest()[:10])
        said = str(answers.get(ident) or "").lower()
        if said == "yes":
            for x, _o in rows:
                sh_ = next(s for s in T.used[(f, MECHANICAL)] if s["sheet"] == sheet)
                m = _Duct(trade=MECHANICAL, sheet=sheet, page=S.page_of[f], at=x[2], sheet_at=_back_on(sh_["regs"][S.page_of[f]], x[2]), w=x[1][0], h=x[1][1], turn=0.0, says={D.DOWN: None}, note="", alike=[], reg=sh_["regs"][S.page_of[f]], shape="rect",
                          sizes=[], unread=set())
                go.append({"m": m, "q": None, "at": x[2], "basis": "person", "text": f"{say}: a person said that {'they go' if n > 1 else 'it goes'} through this slab", "sh": sh, "doubt": []})
        elif said == "no":
            out(None, "duct", sheet, None, at[0], f"{say}: a person said that {'they do' if n > 1 else 'it does'} not go through this slab", True, n)
        else:
            ask.append({"id": ident, "text": f"Do these {n} crossed outlines ({w} x {h} in) go through the {doc['floor']['slab']}?" if n > 1 else f"Does the {w} x {h} in duct or shaft drawn here go through the {doc['floor']['slab']}?",
                        "why": say + ": a duct in its shaft is drawn so, and so is a register or a fan in a ceiling (a name such as EF-1 or a grille size beside it says which)", "sleeve_nos": [], "choices": None, "at_pt": [round(v, 2) for v in at[0]], "at_pts": [[round(v, 2) for v in p] for p in at], "answer": None, "looks": [LK.look(sheet, at, LK.THING)]})
            out(None, "duct", sheet, None, at[0], say + ": whether it is a duct through this slab, or a register or a fan in the ceiling, was not read. Asked", False, n)


def _shown(T, x: _Duct, at: Sequence[Tuple[float, float]]) -> List[dict]:
    """What a question about a mark shows: the mark on the sheet that draws it, which may be the floor below's, with its note. `at`: on the plan its sheet was laid on."""
    s = next((s for s in T.sheets if s["sheet"] == x.sheet and s["trade"] == x.trade and (s.get("regs") or {}).get(x.page)), None)
    if s is None or not x.reg:
        return []
    on = [to_sheet_point(*p, x.reg) for p in at]
    return [LK.look(x.sheet, on, LK.PIPE if x.trade == SPRINKLER else LK.THING, {"at": [round(v, 1) for v in x.sheet_at], "lines": [x.note]} if x.note else None, page=s["page_id"], title=s.get("title"))]


def _back_on(reg, p) -> Tuple[float, float]:
    """A place of the architect's plan on the sheet that was laid on it."""
    a, x, y = to_arch(0.0, 0.0, reg), to_arch(1.0, 0.0, reg), to_arch(0.0, 1.0, reg)
    M = np.array([[x[0] - a[0], y[0] - a[0]], [x[1] - a[1], y[1] - a[1]]])
    u = np.linalg.solve(M, np.array([p[0] - a[0], p[1] - a[1]]))
    return float(u[0]), float(u[1])


def _moved(q, lows, go, down_to, ppi):
    """The hole of a riser that one plan draws twice, once where it comes up to the floor and once where it goes on: (the hole, how far away)."""
    size = _through(q.says, D.UP)
    if D.DOWN not in q.says or not q.tag or not size:
        return None
    rest = [o for o in lows if o is not q and o.sheet == q.sheet and D.DOWN not in o.says and _through(o.says, D.UP) == size]
    hits = [(g, math.dist(down_to(q), down_to(g["q"])) / ppi) for g in go if g["m"] is not None and any(g["q"] is o for o in rest) and q.tag in (g["q"].tag, g["m"].tag)]
    alone = sum(1 for o in lows if o.tag == q.tag and D.DOWN in o.says and _through(o.says, D.UP) == size and not any(g["q"] is o for g in go)) == 1
    return hits[0] if len(hits) == 1 and alone else None


def _there(T, key, marks, at, ppi, sh) -> str:
    """What a plan draws at a place where no match was found, looked up before it is said: "nothing there", or what stands there instead."""
    near = lambda p: math.dist(p, at) / ppi <= P.SAME_PIPE_IN + sh["err_in"]
    got = [f"a {_say(size) + ' ' if size else ''}{m.name if m.trade == SPRINKLER else 'duct'} with the note \"{m.note}\"" for m in marks if near(m.at) for size in [_through(m.says, D.DOWN) or _through(m.says, D.UP) or m.says.get(D.OPEN)]]
    got += [f"a duct or riser whose note was not understood (\"{x['note']}\")" for x in T.lost.get(key, ()) if x["at"] and near(x["at"])] if not got else []
    got += [("a crossed outline of " + " x ".join(str(round(v)) for v in sorted(x[1], reverse=True)) + " in" if x[0] == "rect" else f"a ring of {round(x[1][0], 1):g} in") + " without a note" for x in T.bare.get(key, ()) if near(x[2])] if not got else []
    return "nothing there" if not got else "there only " + " and ".join(list(dict.fromkeys(got))[:2])


def _asked_aside(q, at, asked, lows, taken, down_to, ppi) -> Optional[dict]:
    """The question of this floor's own riser that is likely the one of the floor below, drawn a few feet aside: the only one of its size near, on both plans."""
    size = _through(q.says, D.UP)
    alike = lambda tag, v: size is not None and v == size and not _apart(tag, q.tag)
    near = [x for x in asked if alike(x["tag"], x["size"]) and math.dist(x["at"], at) / ppi <= STEP_IN]
    same = [o for j, o in enumerate(lows) if j not in taken and alike(o.tag, _through(o.says, D.UP)) and near and math.dist(down_to(o), near[0]["at"]) / ppi <= STEP_IN]
    return near[0] if len(near) == 1 == len(same) else None


def _spot(T, key, at, ppi, sh, size):
    """The one mark without a note that a plan draws at a place: a riser's ring or a duct's crossed outline."""
    near = sorted((math.dist(at, s[0]) / ppi, s) for s in T.spots.get(key, ()) if math.dist(at, s[0]) / ppi <= P.SAME_PIPE_IN + sh["err_in"] and (key[1] == SPRINKLER or size is None or size[0] == "round" or min(s[1]) >= min(size[1]) - DRAWN_IN))
    return near[0][1] if near and (len(near) == 1 or near[1][0] - near[0][0] > P.NEARER_IN or math.dist(near[0][1][0], near[1][1][0]) / ppi <= P.ONE_PIPE_IN) else None


class _Proof:
    """Whether a duct that one plan tells of is the one another plan draws: by the tag both print, else by its place among the other ducts of the two sheets."""

    def __init__(self, T, f, b, trade, sh, ppi):
        self.T, self.trade, self.sh, self.ppi, self.keys = T, trade, sh, ppi, {"m": (b, trade), "q": (f, trade)}       # the floor of a row, by the side its holes are known from
        self._shifts: Dict[tuple, Optional[Tuple[float, float]]] = {}

    def ducts(self, key, sheet, way) -> List[tuple]:
        """(place on the sheet, size, tag) of all that a sheet tells of going through this slab."""
        got = [(m.sheet_at, _through(m.says, way), m.tag) for m in self.T.marks.get(key, ()) if m.sheet == sheet]
        got += [(x["place"], _through(x["says"], way), x["tag"]) for x in self.T.lost.get(key, ()) if x["sheet"] == sheet and x["place"]]
        return [g for g in got if g[1] is not None]

    def says_which(self, name) -> bool:
        """Whether a tag is one duct's: a tag that stands at two ducts of any sheet of the set (KE 8 in two apartments) does not say which of them it is."""
        T = self.T
        if self.trade not in T.shared:
            T.shared[self.trade] = {n for s in T.sheets if s["trade"] == self.trade for n, k in Counter(n for n, _x, _y in {(_numbered(m.get("tag")), round(m["at"][0]), round(m["at"][1])) for m in list(s["marks"]) + list(s["lost"])}).items() if k > 1}
        return bool(name) and name not in T.shared[self.trade]

    def outlines(self, sheet) -> np.ndarray:
        s = next((s for s in self.T.sheets if s["sheet"] == sheet and s["trade"] == self.trade), None)
        return np.asarray([b["at"] for b in s["boxes"]] + [r[:2] for r in s["rings"]] if s else [], float).reshape(-1, 2)

    def reach(self, reg) -> Optional[float]:
        """How far on a sheet two marks of one duct may stand from each other; None when the scale of the floor, or how the sheet lies on it, is not known: then nothing of it can be compared."""
        return P.SAME_PIPE_IN * self.ppi / scale_of(reg) if self.ppi and reg else None

    def shift(self, side, a, b, reg) -> Optional[Tuple[float, float]]:
        """How far the plan on sheet b (the holes') stands from the plan on sheet a (the rows'), when the ducts of the two say so: three of them or more, each on one
        of its own size, and no other shift that brings nearly as many together, or as many of all the outlines the sheets draw."""
        if (side, a, b) in self._shifts:
            return self._shifts[(side, a, b)]
        from scipy.spatial import cKDTree
        low, up = self.ducts(self.keys["m"], a if side == "m" else b, D.UP), self.ducts(self.keys["q"], b if side == "m" else a, D.DOWN)
        A, B = (low, up) if side == "m" else (up, low)
        tol, got = self.reach(reg), None
        if tol is None:
            return None
        fits = np.array([[_same_size(p[1], q[1], 0.1) and not _apart(p[2], q[2]) for q in B] for p in A], bool).reshape(len(A), len(B))
        off = np.array([[(q[0][0] - p[0][0], q[0][1] - p[0][1]) for q in B] for p in A], float).reshape(len(A), len(B), 2)
        may = off[fits]
        may = may[np.hypot(*may.T) > tol] if a == b else may
        if len(may):
            n = np.array([((np.hypot(off[..., 0] - v[0], off[..., 1] - v[1]) <= tol) & fits).any(1).sum() for v in may])
            best = may[n.argmax()]
            other = np.hypot(*(may - best).T) > 2 * tol
            if n.max() >= 3 and (n[other] <= n.max() - 2).all():
                p, q = self.outlines(a), self.outlines(b)
                if a == b or not len(p) or not len(q):
                    got = tuple(best)
                else:
                    p, tree, vs = p[::len(p) // 300 + 1], cKDTree(q), np.unique(np.round(may[other] / tol), axis=0) * tol
                    on = lambda v, r: (tree.query((p[None] + v[:, None]).reshape(-1, 2))[0].reshape(len(v), -1) <= r).sum(1)
                    got = tuple(best) if not len(vs) or on(vs, 1.75 * tol).max() < on(best[None], tol)[0] else None
        self._shifts[(side, a, b)] = got
        return got

    def one_place(self, x, y) -> bool:
        """Whether a row of the floor below and one of this floor, neither of them drawn, are one mark, or stand at the same place among the others on their two sheets."""
        if not x["place"] or not y["place"]:
            return False
        if x["sheet"] == y["sheet"] and math.dist(x["place"], y["place"]) < 0.5:        # one plan of both floors: the one mark on it
            return True
        reg = next((r for s in self.T.sheets if s["sheet"] == y["sheet"] and s["trade"] == self.trade for r in s["regs"].values() if r.get("usable")), None)
        v = self.shift("m", x["sheet"], y["sheet"], reg)
        return v is not None and math.dist((x["place"][0] + v[0], x["place"][1] + v[1]), y["place"]) <= self.reach(reg)

    def by_place(self, x, g, side, rows) -> bool:
        """Whether a row stands where the hole's own plan draws it."""
        o = g[side]
        if x["place"]:
            v = self.shift(side, x["sheet"], o.sheet, o.reg)
            return v is not None and math.dist((x["place"][0] + v[0], x["place"][1] + v[1]), o.sheet_at) <= self.reach(o.reg)
        if not x.get("laid") or not self.sh or not self.ppi:
            return False
        # a note whose outline is not known: its sheet draws one without a note where the hole is, and the tag, or that no other is left, says it is the note's
        key, size, near = self.keys[side], x["size"], P.SAME_PIPE_IN + self.sh["err_in"]
        at = (g["at"][0] + self.sh["dx"], g["at"][1] + self.sh["dy"]) if side == "m" else g["at"]
        plain = [s for s in self.T.spots.get(key, ()) if not any(math.dist(m.at, s[0]) / self.ppi <= P.ONE_PIPE_IN for m in self.T.marks.get(key, ()))]
        if sum(math.dist(s[0], at) / self.ppi <= near for s in plain) != 1:
            return False
        if _numbered(x["tag"]) and _numbered(x["tag"]) == _numbered(o.tag):
            return True
        fit = [s for s in plain if _same_size(("rect", s[1]) if len(s[1]) == 2 else ("round", s[1]), size)]
        return len(fit) == 1 and math.dist(fit[0][0], at) / self.ppi <= near and sum(1 for y in rows if not y["place"] and y["size"] and _same_size(y["size"], size, 0.1)) == 1


def _same_things(some, own, go, trade, out, asked, proof: _Proof) -> None:
    """Risers whose place on this slab is not known, set against those that are drawn. Two plans tell of each riser twice, once from below and once from above. A
    riser is called drawn already where both plans print its tag, or where it stands at the same place among the others on both sheets. As many of one service and
    size prove nothing: the one that is drawn may be another, and then a hole is missing. The same holds of two that are not drawn: they are counted once with such a
    proof only, and without it each is listed, and says which it may be."""
    ducts = "ducts" if trade == MECHANICAL else "risers"

    def like(x, tag, size):
        return size is not None and x["size"] is not None and _same_size(size, x["size"], 0.1) and (not (x["tag"] and tag) or _own_name(x["tag"]) == _own_name(tag))

    def settle(rows, holes, side):
        """The rows that are none of the holes, as far as the plans prove it."""
        left, free = list(rows), list(holes)
        size = lambda g: _through(g[side].says, D.DOWN if side == "m" else D.UP)
        fits = lambda x, g: x["size"] is not None and size(g) is not None and _same_size(size(g), x["size"], 0.1) and not _apart(x["tag"], g[side].tag)

        def close(x, g, text):
            out(x["tag"], x["name"], x["sheet"], x["at_sheet"], x["at"], x["says"] + f": it is drawn already, {HOLES}: {text}", True, 1, [g])
            left[:] = [y for y in left if y is not x]
            free[:] = [h for h in free if h is not g]
        for x in rows:
            name = _numbered(x["tag"])
            those = [g for g in free if _numbered(g[side].tag) == name and fits(x, g)] if proof.says_which(name) else []
            if len(those) == 1:
                close(x, those[0], f"{those[0][side].sheet} prints the same tag, {name}, at it")
        for x in list(left):
            those = [g for g in free if fits(x, g) and proof.by_place(x, g, side, rows)]
            if len(those) == 1:
                close(x, those[0], f"{those[0][side].sheet} draws one of that size at the same place among the other {ducts}" if x["place"] else f"{x['sheet']} draws one there too, and {those[0][side].sheet} tells of the duct of that {'tag' if _numbered(x['tag']) else 'size'} at the same place")
        for x in left:                                   # as many are left as are drawn: said, since they are likely the same, and nothing proves it
            x["may"] = [g for g in free if fits(x, g)]
            x["may"] = x["may"] if len(x["may"]) == sum(1 for y in left if like(y, x["tag"], x["size"])) else []
        return left
    some = settle(some, [g for g in go if g["m"] is not None and g["q"] is None and g["m"].trade == trade], "m")
    own = settle(own, [g for g in go if g["m"] is None and g["q"] is not None and g["q"].trade == trade], "q")

    def named(x) -> str:
        """The reason of a row, with the holes of its size that it may be."""
        n = len(x["may"])
        return x["why"] + (f". {f'{n} {ducts}' if n > 1 else f'A {ducts[:-1]}'} of the same size {'are' if n > 1 else 'is'} drawn, {HOLES}, and neither a tag nor the place among the other {ducts} proves that {'one of them' if n > 1 else 'it'} is this one: a hole may be missing" if n else "")
    # told of from both sides, and drawn from neither
    here, low = own + list(asked), list(some)
    alike = lambda x, y: x["size"] is not None and y["size"] is not None and _same_size(x["size"], y["size"], 0.1) and not _apart(x["tag"], y["tag"])
    tagged = lambda x, y: _numbered(x["tag"]) == _numbered(y["tag"]) and proof.says_which(_numbered(x["tag"]))

    def twin(x) -> Tuple[Optional[dict], str]:
        """The one of this floor's own plan that a row of the floor below is, and what proves it."""
        for same, text in ((tagged, f"both print the tag {_numbered(x['tag'])}"), (proof.one_place, f"it stands at the same place among the other {ducts}")):
            got = [y for y in here if alike(x, y) and same(x, y)]
            if len(got) == 1 and sum(1 for z in low if alike(z, got[0]) and same(z, got[0])) == 1:
                return got[0], f"it is one mark on {x['sheet']}, which is the sheet of both floors" if same is not tagged and x["sheet"] == got[0]["sheet"] and x["place"] == got[0]["place"] else text
        return None, ""
    found = [(x, *twin(x)) for x in low]
    left = [x for x, y, _t in found if y is None]
    open_ = [y for y in here if not any(y is z for _x, z, _t in found)]

    def or_these(x, rows, way) -> str:
        """The rows of the other plan that a row may be."""
        by: Dict[tuple, int] = Counter((y["sheet"], y["tag"] or "") for y in rows if alike(x, y))
        each = [(f"the {_say(x['size'])} one" if n == 1 else f"one of the {n} {ducts} of {_say(x['size'])}") + (f" called {tag}" if tag else "") + f" that {sheet} {way}" for (sheet, tag), n in sorted(by.items(), key=str)]
        return f". It may be the same {ducts[:-1]} as {', or '.join(each)}: that is not proven, so each is listed" if each else ""
    for x in own:
        out(x["tag"], x["name"], x["sheet"], x["at_sheet"], x["at"], named(x) + or_these(x, left if any(x is y for y in open_) else (), "sends up from the floor below"), False, 1, x["may"])
    for x, y, text in found:
        if y is not None:
            out(x["tag"], x["name"], x["sheet"], x["at_sheet"], None, x["says"] + f": counted once, with the one that {y['sheet']} draws coming up through it, which is in this list: {text}", True)
        else:
            out(x["tag"], x["name"], x["sheet"], x["at_sheet"], None, named(x) + or_these(x, open_, "draws coming up through it"), False, 1, x["may"])


def _traced(T, f) -> List[dict]:
    """The outlines without a note on a floor's plan that a duct of the floors below comes up to: [{size, at, root, ends}]. A duct is noted where it begins, and
    often drawn on every floor above without a word."""
    S = T.S
    if f in T.traced:
        return T.traced[f]
    T.traced[f] = []
    i = S.storeys.index(f) if f in S.storeys else 0
    b = S.storeys[i - 1] if i and _right_on(S, S.storeys[i - 1], f) else None
    ppi = S.scales.get(S.page_of.get(f) or "")
    sh = S.shift(S.page_of[f], S.page_of[b]) if b and S.page_of.get(f) and S.page_of.get(b) else None
    noted = [(m.at, m) for m in T.marks.get((f, MECHANICAL), ())]
    out: List[dict] = []
    if ppi:
        plain = [x for x in T.bare.get((f, MECHANICAL), ()) if not any(math.dist(x[2], p) / ppi <= P.ONE_PIPE_IN for p, _m in noted)]
        starts = [(p, ("round", (m.d,)), m) for _a, m in noted if m.d for p in m.alike]
        for g in [("low", x) for x in (_traced(T, b) if sh else ())] + [("up", m) for m in (T.marks.get((b, MECHANICAL), ()) if sh else ()) if D.UP in m.says]:
            if g[0] == "low":
                for p in [g[1]["at"]] + g[1]["ends"]:
                    starts.append(((p[0] - sh["dx"], p[1] - sh["dy"]), g[1]["size"], g[1]["root"]))
            else:
                size = ("rect", (g[1].w, g[1].h)) if g[1].shape == "rect" and g[1].w else ("round", (g[1].d,)) if g[1].d else None
                if size:
                    starts += [((p[0] - sh["dx"], p[1] - sh["dy"]), size, g[1]) for p in [g[1].at] + list(g[1].alike or ())]
        for (_at, size, root), x in _one_to_one(starts, plain, (P.SAME_PIPE_IN + (sh["err_in"] if sh else 0.0)) * ppi):
            if not any(math.dist(p, x[2]) / ppi <= P.ONE_PIPE_IN for o in out for p in [o["at"]] + o["ends"]):         # the two ends of a line are one duct
                out.append({"size": size, "at": x[2], "root": root, "ends": list(x[4]), "sheet": x[3]})
    T.traced[f] = out
    return out


def _one_to_one(starts, plain, r) -> List[tuple]:
    """Each place of a row with the outline of its size that is its own on the next plan: a row drawn a little to one side is matched as a row."""
    from scipy.optimize import linear_sum_assignment
    if not starts or not plain:
        return []
    far = 1e6
    cost = np.full((len(starts), len(plain)), far)
    for i, (at, size, _root) in enumerate(starts):
        for j, x in enumerate(plain):
            if x[0] == size[0] and abs(x[2][0] - at[0]) <= r and math.dist(x[2], at) <= r and _same_size((x[0], x[1]), size):
                cost[i, j] = math.dist(x[2], at)
    return [(starts[i], plain[j]) for i, j in zip(*linear_sum_assignment(cost)) if cost[i, j] < far]


def _bare(doc, T, f, b, sh, go, ask, answers, out) -> None:
    """The ducts that both plans draw at one place and neither says a word of: one question for a row of them. A duct that is drawn at both ends of a line on the
    floor below may come up at either: that is asked end by end."""
    ppi = doc["frame"]["ppi"]
    r = (P.SAME_PIPE_IN + sh["err_in"]) * ppi
    asked = [p for m in T.marks.get((b, MECHANICAL), ()) if D.UP in m.says or D.OPEN in m.says for p in [m.at] + list(m.alike or ())]      # those have their own answer
    groups: Dict[int, List[Tuple[dict, List[Tuple[float, float]]]]] = defaultdict(list)
    here = _traced(T, f)
    for x in _traced(T, b):
        if any(math.dist(x["at"], p) <= r for p in asked):
            continue
        ends = [(p[0] - sh["dx"], p[1] - sh["dy"]) for p in [x["at"]] + x["ends"]]
        drawn = [p for p in ends if any(math.dist(p, y["at"]) <= r for y in here) and not any(math.dist(p, g["at"]) <= P.ONE_PIPE_IN * ppi for g in go)]
        if drawn:
            groups[id(x["root"])].append((x, drawn))
    for rows in groups.values():
        root, n = rows[0][0]["root"], len(rows)
        many = max(len(d) for _x, d in rows)
        one, two = rows[0][0]["sheet"], next(y["sheet"] for y in here if math.dist(rows[0][1][0], y["at"]) <= r)
        size = _through(root.says, D.UP) or _through(root.says, D.DOWN) or (rows[0][0]["size"][0], tuple(round(v) for v in rows[0][0]["size"][1]))
        what = f"{'the ' + str(n) + ' ducts' if n > 1 else 'the duct'} of the row {root.sheet} calls \"{root.note}\""
        both = f"{one}, the floor below, {'and ' + two if two != one else 'which is also this floor' + chr(39) + 's plan,'} {'draw' if two != one else 'draws'} {what} at the same place{'s' if n > 1 else ''}"
        done = False
        for k in range(many):
            at = [d[k] for _x, d in rows if len(d) > k]
            ident = FN.ident(answers, f, lambda f: f"duct:{f}:" + hashlib.sha1(f"{f}|bare|{sorted((round(p[0]), round(p[1])) for p in at)}".encode()).hexdigest()[:10])
            said = str(answers.get(ident) or "").lower()
            if said == "yes":
                for p in at:
                    q = _Duct(**{s: getattr(root, s) for s in _Duct.__slots__})
                    q.at, q.alike, q.says, q.tag, q.short, q.sheet, q.unread = (p[0] + sh["dx"], p[1] + sh["dy"]), [], {D.UP: size}, None, None, one, set()
                    go.append({"m": None, "q": q, "at": p, "basis": "person", "text": f"{both}, and a person said that {'they go' if n > 1 else 'it goes'} through this slab here", "sh": sh, "doubt": []})
                done = True
                break
            if said == "no":
                continue
            end = "" if many == 1 else ", at the end marked here" + (f" ({len(at)} of them drawn at two ends)" if n > 1 else "")
            ask.append({"id": ident, "text": f"Do {'the ' + str(n) + ' ducts' if n > 1 else 'the duct'} in the row go through the {doc['floor']['slab']}{end}, {'each ' if n > 1 else ''}{_say(size)}?" if n > 1 else f"Does the {_say(size)} duct go through the {doc['floor']['slab']} here{end}?",
                        "why": f"{both}, and neither says there whether {'they go' if n > 1 else 'it goes'} up or down" + (f"; a line joins two marks of each, so {'they' if n > 1 else 'it'} may come up at either end" if many > 1 else ""), "sleeve_nos": [], "choices": None,
                        "at_pt": [round(v, 2) for v in at[len(at) // 2]], "at_pts": [[round(v, 2) for v in p] for p in at], "answer": None, "looks": [LK.look(two, at, LK.THING)],
                        "look": ("row", root.sheet, root.note, tuple(round(v, 1) for v in root.at), str(size), n, len(at), k, many)})
            out(None, "duct", one, None, at[len(at) // 2], f"{both}, and neither says there whether {'they go' if n > 1 else 'it goes'} up or down: asked", False, n)
            done = True
            break
        if not done:
            out(None, "duct", one, None, rows[0][1][0], f"{both}: a person said that {'they do' if n > 1 else 'it does'} not go through this slab", True, n)


def _right_on(S, low, f) -> bool:
    a, b = P._numbered(low), P._numbered(f)
    return a[0] == b[0] and b[1] - a[1] == 1 if a and b else True


# ── a row ──────────────────────────────────────────────────────────────────

def _row(doc, S, g, ppi, no, answers) -> Optional[dict]:
    m, q, sh = g["m"], g["q"], g["sh"]
    x = m or q
    duct = x.trade == MECHANICAL
    down, up = (_through(m.says, D.DOWN) if m else None), (_through(q.says, D.UP) if q else None)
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
        why = next((k.which for k in (m, q) if k and k.which), None) or "no size is printed for the way it goes through this slab"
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
    if size and use.which:
        confirm.append(use.which)
    if duct:
        confirm.append(MAKER)
    elif size and size[1][0] >= LARGE_PIPE_IN:
        confirm.append(QUAKE)
    words = list(dict.fromkeys(k.words for k in (m, q) if k and k.words))
    if words:
        confirm.append("its note goes on: " + "; ".join(f"\"{w}\"" for w in words) + ". No hole is drawn for what these words name")
    if not duct and x.chute:
        confirm.append("its note says that it runs in the chute: where the slab is open for the chute it needs no sleeve of its own")
    g_rms = next((s["lineup"].get("rms_in") for s in doc["sheets_used"] if s["role"] == "framing" and s["lineup"].get("usable")), None)
    rms = P._lineup_in(use.reg, ppi)[0]
    laid = (doc["grids"].get("from") or {}).get("rms_in") or 0.0      # a grid of another sheet came over one more line-up
    parts = [3 * rms if rms is not None else 3.0, 3 * math.hypot(g_rms or 0.0, laid), 3 * P.DRAWN_PT / ppi, sh["err_in"] if sh and use is q else 0.0, off]
    tol = P._up_eighth(math.sqrt(sum(v * v for v in parts)))
    if m and q:
        apart = math.dist(m.at, (q.at[0] - sh["dx"], q.at[1] - sh["dy"])) / ppi
        if apart > max(tol, P.ONE_PIPE_IN):          # farther than the sheets can be read wrong: said, with the plan whose place the hole has
            doubt.append((f"{m.sheet} and {q.sheet}" if m.sheet != q.sheet else f"this floor's plan and the plan of the floor below, both on {m.sheet},") + f" draw it {P.feet(apart)} apart: the hole is drawn where "
                         + ("this floor's plan" if use is m else "the plan of the floor below") + " has it")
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
    return dims, None if dims else G.why_none(at, grid)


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


def _in_a_stair(rows: List[dict], doc: dict, ppi: float) -> None:
    """A riser in a stair is where risers are put: no trouble, but the landing's slab is to be looked at."""
    for m in doc["frame_members"]:
        if P._BLOCKING.get(m["kind"]) != "stair":
            continue
        b = np.array(m["polygon_pt"], float)
        for r in rows:
            if r["kind"] != "duct" and IN_A_STAIR not in r["confirm"] and E.between(np.array(r["outline_pt"], float), b) / ppi <= 0:
                r["confirm"].append(IN_A_STAIR)


# ── what the drawing says of these sheets ──────────────────────────────────

def _other_name(T: _Trades, g: str, f: str) -> bool:
    """Whether a floor that a title names and this drawing does not have (PENTHOUSE) may be a floor of it under another name (BULKHEAD): the names over the
    numbered floors stand for each other, and those under them; a numbered floor is meant only by the name next to it. Two that one sheet names are two."""
    if g in T.S.storeys or P._numbered(g) and P._numbered(f) or any({g, f} <= set(sh["floors"]) for sh in T.sheets):
        return False
    a, b = sorted((P.floor_rank(g), P.floor_rank(f)))
    return not any(a < P.floor_rank(s) < b for s in T.S.storeys if P._numbered(s) or P._numbered(f))


def _maybe(T: _Trades, f: str, trade: str) -> List[dict]:
    """The sheets of a trade that may be the plan of a floor for which none was used: [{sheet, title, why, plan}]. NO PLAN WAS FOUND is said only without one.
    `plan`: the title under which the sheet draws this floor beside others. Where a title has this floor in it, the sheets that say nothing of a floor are not
    named here: they are said by themselves."""
    its, may, blank = [], [], []
    for sh in T.sheets + list(T.aside):
        if sh["trade"] != trade or sh["why_not"] == TEXT_PAGE:
            continue
        title, fs = sh["title"], sh["floors"]
        own = next((p["title"] for p in sh.get("plans") or () if f in p["floors"]), None)
        named = N.floors_in(title) if N.names_a_floor(title) else None
        # ROOF is taken out of a title of which nothing else was understood
        part = fs == ["roof"] and not own and not N.floor_keys(title) and N.names_a_floor(re.sub(r"\bROOF\b", " ", str(title or "").upper()))
        why = f"the app read that sheet for {_and_floors(fs)} only" if fs and not any(sh is a for a in T.aside) else sh["why_not"]
        row = {"sheet": sh["sheet"], "title": title, "why": why, "plan": own}
        if own or f in (named or fs):
            its.append(row)
        elif (part or not fs) and named is None:
            (may if N.names_a_floor(title) else blank).append(row)
        elif any(_other_name(T, g, f) for g in fs or sorted(named or ())):
            may.append(dict(row, why=OTHER_NAME))
    return its + may + ([] if its else blank)


def unused_said(u: dict) -> str:
    """A plumbing sheet that no drawing was made from, and why, as the lists say it."""
    return f"{', '.join(str(x) for x in (u.get('sheet'), u.get('title')) if x) or 'a sheet without a number'}: {u.get('why') or why_no_floor(u.get('title'))}"


def plumbing_maybe(S, f: str) -> List[str]:
    """The plumbing sheets that may be the plan of a floor for which none was read, each with why it was not used, in sentences."""
    rows = [dict(u, trade="plumbing", floors=[], why_not=u.get("why") or why_no_floor(u["title"])) for u in S.unused]
    return maybe_said(_maybe(SimpleNamespace(S=S, sheets=rows, aside=()), f, "plumbing"), "plumbing", "this floor")


def _and_floors(fs: Sequence[str]) -> str:
    said = [P.the_floor(f) for f in fs]
    return said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]


def maybe_said(maybe: Sequence[dict], trade: str, where: str, quoted: bool = True) -> List[str]:
    """One sentence for the sheets with one reason: "M-302.00 may be the mechanical plan of this floor, and was not used: no title was read for this sheet."."""
    out, by = [], defaultdict(list)
    q = lambda t: ' ("' + " ".join(str(t).split()) + '")' if quoted and str(t or "").strip() else ""
    for m in maybe:
        if m["plan"]:
            out.append(f"{m['sheet']} has a plan of {where}{q(m['plan'])}, and was not used for it: {m['why']}.")
        elif f"{m['sheet']}{q(m['title'])}" not in by[m["why"]]:
            by[m["why"]].append(f"{m['sheet']}{q(m['title'])}")
    for why, names in by.items():
        one = len(names) == 1
        more = P._listed(names) if len(names) > 12 else names[0] if one else ", ".join(names[:-1]) + " and " + names[-1]
        out.append(f"{more} may be the {trade} plan of {where}, and {'was' if one else 'were'} not used: {why if one else _OF_SEVERAL.get(why, why)}.")
    return out


def _not_read(doc, f, T, rows, info) -> List[str]:
    """The floor's notes of what is not in the drawing, with the note on ducts and sprinkler said as it now is."""
    said = []
    for trade, what in ((MECHANICAL, "Ducts"), (SPRINKLER, "Sprinkler and standpipe risers")):
        used, un = [str(s["sheet"]) for s in T.used.get((f, trade), ())], T.unused.get((f, trade), ())
        n = 0 if used else info["counts"]["ducts" if trade == MECHANICAL else "risers"]          # known from the floor below alone
        rest = f"The {n} hole{'' if n == 1 else 's'} of {'ducts' if trade == MECHANICAL else 'risers'} drawn here {'is' if n == 1 else 'are'} known from the plan of the floor below only: any other must be added."
        if used:
            n = info["counts"]["ducts" if trade == MECHANICAL else "risers"]
            said.append(f"{what} are read from {', '.join(used)}: " + (f"{n} hole{'' if n == 1 else 's'} of theirs {'is' if n == 1 else 'are'} drawn, numbered D and counted apart from the pipes." if n else
                        "none of theirs could be shown to cross this slab, so no hole of theirs is drawn" + (": the list of what is not placed says why." if any(not r["settled"] and r["trade"] == trade for r in info["not_placed"]) else ".")))
        for sh in T.used.get((f, trade), ()):
            fit = next((r["fitted"] for r in sh["regs"].values() if r.get("fitted")), None)
            if fit:
                said.append(f"{sh['sheet']} {fit}.")
        for sh, why in un:
            said.append(f"{sh['sheet']} ({trade}) WAS NOT USED: {PC.after_its_name(sh['sheet'], str(why).removeprefix(str(sh['sheet']) + ': '))}. {'Its holes must be added.' if not n else rest}")
        found = maybe_said(info.get("maybe", {}).get(trade) or (), trade, "this floor")
        if found:
            said.append(f"{'' if n else what + ' are NOT in this drawing. '}{' '.join(found)} {rest if n else 'The holes for ' + what.lower() + ' must be added.'}")
        elif not used and not un:
            said.append(f"No {trade} plan of this floor was found. {rest}" if n else f"{what} are NOT in this drawing: no {trade} plan of this floor was found. Their holes must be added.")
    for u in info["unnamed"]:
        said.append(f"{u['sheet']} was not used on any floor: {u['why'] or NO_FLOOR}.")
    said.append("Electrical and fire alarm are not in this drawing: their holes must be added.")
    said.append("Registers, grilles, dampers and units that print no size with UP or DN are taken as no hole. A crossed outline without a note is asked about where this floor's plan and the plan of the floor below both draw it; "
                "one that only one of them draws is not in this drawing.")
    out = []
    for t in doc["not_read"]:
        out += said if t.startswith("PLUMBING ONLY.") else [t]
    return out


__all__ = ["read_sheets", "trade_sheets", "add", "MECHANICAL", "SPRINKLER"]
