"""ONE SHEET, SEVERAL FLOORS (the 3D's part of it).

An office can draw the plans of two floors on one sheet, one over the other. The pass reads each plan by itself and gives its rows the
sheet's number with the floor behind it ("A-101 [level 2]", plan_glyph_pass.resolve_arch_only), but both stand on ONE page, in that page's
own coordinates. So a page is not a floor: what is lined up on the other floors is one PLAN of a page.

  key       the name of a plan: the page, and the floor where the page draws several
  own_ink   what of an open page is that plan's and no other's
  Views     opens a plan by itself: the page less the ink of its other plans
  Places    which stored line-up a row stands by
  beside    where a plan stands that no proof lays over the others: clear of the building, never over it."""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

log = logging.getLogger(__name__)

_VIEW = re.compile(r"\s*\[level ([^\]]+)\]\s*$")
#: a plan that is not lined up stands this far from the building, in feet
CLEAR_FT = 20.0
#: why a plan of a shared sheet has no line-up of its own: it was stored before each had one
OLD_READING = "the plans were read before each plan of a sheet had a place of its own; read the plans again"

Box = Tuple[float, float, float, float]


def view_of(sheet_number: Any) -> Optional[str]:
    """The floor a row's sheet number names behind it, where the sheet draws several: "2" for "A-101 [level 2]"."""
    m = _VIEW.search(str(sheet_number or ""))
    return m.group(1) if m else None


def bare(sheet_number: Any) -> str:
    return _VIEW.sub("", str(sheet_number or ""))


def key(page_id: Any, sheet_number: Any) -> str:
    v = view_of(sheet_number)
    return f"{page_id}#{v}" if v else str(page_id)


def drawn_on(page) -> List[Dict[str, Any]]:
    """[{"level", "bbox", "title", "others"}] of a sheet that draws several floors, or its floor more than once, told apart by the proof the reading
    itself asks for; [] otherwise. `others`: where the drawings stand that are not this plan."""
    from lib import plan_scale, plan_sheet_roles as R
    vps = list(plan_scale.read_sheet(page).viewports)
    named = lambda vs: [v for v in vs if (getattr(v, "title", "") or "").strip() and getattr(v, "note", None) is not None and R.title_levels(v.title)]      # noqa: E731
    names = sorted({lv for v in named(vps) for lv in R.title_levels(v.title)})
    again = R.drawn_again(names, vps, page.width, page.height)[0]          # (not told apart: the sheet was read whole)
    left = [v for v in vps if not any(v is x for x in again)]
    if len(names) < 2:
        mine = named(left)
        plans = [{"level": names[0], "bbox": tuple(mine[0].drawing_bbox), "title": mine[0].title}] if again and len(mine) == 1 else []
    else:
        plans = R.separate_viewports({"levels": names}, left, page.width, page.height)[0] or []
    return [dict(p, others=[q["bbox"] for q in plans if q is not p] + [tuple(v.drawing_bbox) for v in again]) for p in plans]


def own_ink(page) -> Any:
    """The lines of this plan alone. What stands outside every plan of a sheet (its frame, its title block, its notes) is kept with each of them, and it
    is at one place on the paper: two plans of one sheet must not be lined up by it."""
    if not hasattr(page, "beyond"):
        return page
    from lib.plan_sheet_roles import MaskedPage

    class Own(MaskedPage):
        @property
        def drawings(self):
            return [d for d in page.drawings if not self.beyond((d["rect"][0] + d["rect"][2]) / 2, (d["rect"][1] + d["rect"][3]) / 2)]
    return Own(page, page.keep_bbox, ())


class Views:
    """open_page, but a plan of a sheet that draws several opens without the others' ink."""

    def __init__(self, open_page: Callable[[dict], Any]):
        self.open_page, self._of = open_page, {}

    def on(self, pg: dict) -> List[Dict[str, Any]]:
        k = str(pg.get("page_id"))
        if k not in self._of:
            op = self.open_page(pg)
            try:
                self._of[k] = drawn_on(op)
            finally:
                op.close()
        return self._of[k]

    def __call__(self, pg: dict) -> Any:
        v = view_of(pg.get("sheet_number"))
        if v is None:
            return self.open_page(pg)
        from lib.plan_sheet_roles import MaskedPage
        plans = self.on(pg)
        mine = [p for p in plans if p["level"] == v]
        if len(mine) != 1:
            raise ValueError("the plans of this sheet could not be told apart")
        return MaskedPage(self.open_page(pg), mine[0]["bbox"], mine[0]["others"])

    def apart(self, pages: Dict[Tuple[str, str], dict], floor_of: Callable[[Any], Optional[str]]) -> Dict[Tuple[str, str], dict]:
        """The pages with each plan of a shared sheet by itself. A page only the engineers' parts stand on names its floors in its title and was never split."""
        out: Dict[Tuple[str, str], dict] = {}
        for (track, k), pg in pages.items():
            plans: List[Dict[str, Any]] = []
            if pg.pop("shared", False):
                try:
                    plans = self.on(pg)
                except Exception as e:                         # it is lined up whole, as before
                    log.warning("the plans of sheet %s were not told apart: %r", pg.get("sheet_number"), e)
            for p in plans:
                q = dict(pg, sheet_number=f"{pg.get('sheet_number')} [level {p['level']}]", sheet_title=p["title"], level=floor_of(p["title"]))
                out[(track, key(pg["page_id"], q["sheet_number"]))] = q
            if not plans:
                out[(track, k)] = pg
        return out


class Places:
    """The stored line-ups of one set of drawings: `regs` {key: row}, and which of them a row stands by."""

    def __init__(self, rows: Iterable[dict], same_floor: Dict[str, str]):
        self.regs = {key(r.get("page_id"), r.get("sheet_number")): r for r in rows}
        self._same = lambda lv: same_floor.get(lv, lv)
        self._pages: Dict[str, List[str]] = defaultdict(list)
        for k, r in self.regs.items():
            self._pages[str(r.get("page_id"))].append(k)
        self.shared = {p for p, ks in self._pages.items() if any(view_of(self.regs[k].get("sheet_number")) for k in ks)}

    def missing(self, rows: Iterable[dict], level_of: Callable[[dict], Optional[str]]) -> None:
        """A plan of a shared sheet that no line-up was stored for, while another plan of that sheet has one: it is not that one's."""
        for r in rows:
            pid, k = str(r.get("page_id")), key(r.get("page_id"), r.get("sheet_number"))
            if pid in self._pages and k not in self.regs and k != pid:
                self._without(pid, k, r.get("sheet_number"), level_of(r))

    def _without(self, pid: str, k: str, sheet_number: Any, level: Optional[str]) -> None:
        first = self.regs[self._pages[pid][0]]
        self.regs[k] = {"record_type": first.get("record_type"), "track": first.get("track"), "page_id": pid, "sheet_number": sheet_number, "level": level,
                        "is_base": False, "usable": False, "dx": None, "dy": None, "refused": OLD_READING}
        self._pages[pid].append(k)
        self.shared.add(pid)

    def strangers(self, boxes: Iterable[Tuple[Any, Any, Optional[str], Sequence[Sequence[float]]]], lines: Iterable[Tuple[Any, Sequence[str]]]) -> None:
        """A second plan on a page whose rows do not name the plans: another floor's walls that stand on a part of the page where the lined-up floor has none, or
        lines an engineer's sheet draws over a part of the page of its own (`lines`: the page and the floors of each). One plan for several floors has them all on
        the same place, and stays one plan. `boxes`: (page, sheet, floor, what stands there)."""
        on: Dict[str, Dict[Any, List[Sequence[float]]]] = defaultdict(lambda: defaultdict(list))
        for page_id, sheet, level, its in boxes:
            pid = str(page_id or "")
            if level and view_of(sheet) is None and pid in self._pages and pid not in self.shared:
                on[pid][self._same(level)] += its
        lost = {}
        for pid, by in on.items():
            own = _around(by.get(self._same(self.regs[pid].get("level"))) or [])
            for level, its in by.items():
                b = _around(its)
                if own and b and level != self._same(self.regs[pid].get("level")) and (b[0] >= own[2] or b[2] <= own[0] or b[1] >= own[3] or b[3] <= own[1]):
                    lost[pid, level] = True
        for page_id, levels in lines:
            pid, names = str(page_id or ""), [self._same(lv) for lv in levels if lv]
            if names and pid in self._pages and pid not in self.shared and self._same(self.regs[pid].get("level")) not in names:
                lost.update({(pid, lv): True for lv in names})
        for pid, level in lost:
            self._without(pid, f"{pid}#{level}", f"{bare(self.regs[pid].get('sheet_number'))} [level {level}]", level)

    def at(self, page_id: Any, sheet_number: Any = None, level: Optional[str] = None) -> Optional[str]:
        """The key of the line-up of what stands on this page, sheet and floor; None when none is stored."""
        pid = str(page_id or "")
        if pid not in self.shared:
            return pid if pid in self.regs else None
        v = view_of(sheet_number)
        if v is not None:
            k = f"{pid}#{v}"
            return k if k in self.regs else None
        mine = [k for k in self._pages[pid] if level and self._same(self.regs[k].get("level")) == self._same(level)]
        return mine[0] if len(mine) == 1 else None

    def number(self, page_id: Any) -> str:
        ks = self._pages.get(str(page_id or "")) or ()
        return bare(self.regs[ks[0]].get("sheet_number")) if ks else ""


def _around(boxes: Sequence[Sequence[float]]) -> Optional[Box]:
    return (min(min(b[0], b[2]) for b in boxes), min(min(b[1], b[3]) for b in boxes), max(max(b[0], b[2]) for b in boxes), max(max(b[1], b[3]) for b in boxes)) if boxes else None


def beside(places: Places, boxes: Dict[str, List[Sequence[float]]], ppf: float, order: Callable[[Optional[str]], Any]) -> Dict[str, dict]:
    """{level: {"key", "sheet", "why"}} of the plans of shared sheets that no proof lays over the other floors. Each gets a place of its own in the row the
    parts stand by (`usable`, `alone`): clear of the building and of each other, on the same line. `boxes`: {key: what was read on that plan}. A floor that
    another sheet shows in its right place is not shown a second time."""
    regs = places.regs
    here = [(b[0] - float(r.get("dx") or 0.0), b[1] - float(r.get("dy") or 0.0), b[2] - float(r.get("dx") or 0.0), b[3] - float(r.get("dy") or 0.0))
            for k, r in regs.items() if r.get("usable") and (b := _around(boxes.get(k) or []))]
    whole = _around(here)
    stands = {places._same(r.get("level")) for r in regs.values() if r.get("usable")}
    out: Dict[str, dict] = {}
    if whole is None:
        return out
    x1, y1 = whole[2], whole[3]
    for k, r in sorted(regs.items(), key=lambda kv: (order(kv[1].get("level")), kv[0])):
        lv, box = places._same(r.get("level")), _around(boxes.get(k) or [])
        if r.get("usable") or str(r.get("page_id")) not in places.shared or not lv or lv in stands or lv in out or box is None:
            continue
        out[lv] = {"key": k, "sheet": bare(r.get("sheet_number")), "why": str(r.get("refused") or "")}
        regs[k] = dict(r, usable=True, alone=True, dx=box[0] - x1 - CLEAR_FT * ppf, dy=box[3] - y1)
        x1 += CLEAR_FT * ppf + box[2] - box[0]
    return out


def said(alone: Dict[str, dict], words: Callable[[str], str]) -> List[Dict[str, str]]:
    """What the screen says of each floor that stands by itself."""
    return [{"level": lv, "label": words(lv), "sheet": a["sheet"],
             "why": f"{words(lv)} stands beside the building, not in it: {a['sheet']} draws it on one sheet with another floor, and "
                    + (a["why"] if a["why"] == OLD_READING else "nothing on the drawings proves where it lies over the others") + ". Do not measure between it and the other floors."}
            for lv, a in alone.items()]


__all__ = ["view_of", "bare", "key", "drawn_on", "own_ink", "Views", "Places", "beside", "said", "CLEAR_FT", "OLD_READING"]
