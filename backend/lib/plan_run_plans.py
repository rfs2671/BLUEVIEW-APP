"""THE PLANS A MECHANICAL OR SPRINKLER SHEET DRAWS, EACH ON THE ARCHITECT'S PLAN OF ITS OWN FLOOR, for the lines of the 3D view (lib.plan_run_lines) and for
nothing else: the sleeve drawing keeps what it says of such a sheet.

The usual sheet is one plan, laid on the plan the pipes of its floor stand on: that line-up is lib.plan_sleeve_ducts.read_sheets' own and nothing here is asked.
Here come the sheets it cannot serve: one that draws several plans (lib.plan_sheet_pieces), one whose architect's sheet draws several, and one whose floor no pipe
and no frame was read for, or whose architect's plan has no scale read: the architect's plan is then the one titled for the floor (lib.plan_sheet_kind, the
pairing every step uses) and its scale the one its own dimensions or its own note proves.

A plan without a title of its own, without an architect's plan of its floor or without a line-up that stands has no lines, and says why. A line is read from its
own plan's ink alone, so none runs from one plan into another."""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib.plan_run_clock import TooLong, tick, within

log = logging.getLogger(__name__)

NO_PLAN = "no architect's plan of this floor could be used"
NO_SCALE = "the scale of the architect's plan was not read"
#: the longest one architect's plan is looked at (seconds), and how many are held at once
VIEW_S, HELD = 60.0, 3


def _only_a_floor(p: dict) -> bool:
    """An architect's sheet titled with a floor and no word of what is drawn of it ("PROPOSED 4TH FLOOR"): asked only for a floor no sheet says it is the
    plan of. A title with any word that is not read, or of a detail or a schedule, is none; whether it is the plan, the line-up of its walls tells."""
    from lib import plan_sheet_kind as K, plan_title_floors as TF
    num, title = p.get("sheet_number"), p.get("sheet_title")
    return bool(K.is_discipline(p, "A") and K.floors_of(title) and TF.sheet_role(str(title or "")) == "unsure"
                and not K.not_whole_why(num, title) and not K.other_purpose_why(num, title))


class Plans:
    """The architect's plans of one set, each read once. `S`: the floors' own pages (plan_sleeve_places._Set); `open_page(ref)`: a page."""

    def __init__(self, held: Dict[str, Any], S: Any, pages: Sequence[dict], open_page: Callable[[dict], Any]):
        self.S, self.scales, self.open_page = S, held.get("scales") or {}, open_page
        #: {page: why the scale it prints is not to be believed}: other sheets that lie on it line for line say otherwise
        self.no_scale = {str(k): v["text"] for k, v in (held.get("scale_notes") or {}).items() if v.get("ok") is False}
        self.refs = {str(p.get("page_id")): p for p in pages}
        self._pages = pages
        self._whole: Optional[List[dict]] = None
        self._short: List[dict] = []
        self._pictures: Dict[str, bool] = {}
        self._views: Dict[Tuple[str, Tuple[str, ...]], Dict[str, Any]] = {}
        self._drawn: Dict[str, Tuple[list, Optional[str], Any]] = {}

    def ref(self, pid: str) -> dict:
        return self.refs.get(pid) or self.S.pages[pid]

    def page_for(self, floor: str) -> Tuple[Optional[str], Optional[str]]:
        """(the architect's page of a floor, None), or (None, why): the one its pipes and frames stand on, else the one plan titled for it."""
        if self.S.page_of.get(floor):
            return self.S.page_of[floor], None
        from lib import plan_run_lines as RL, plan_sheet_kind as K
        if self._whole is None:
            whole = K.whole_plans(self._pages)
            self._whole = K.without_copies(whole, K.number_contradicts(whole, whole))
            self._short = [p for p in self._pages if _only_a_floor(p)]
        got, left = K.partners([RL.level_of(floor)], self._whole, (), K.SAME_PLACE)
        if not got and not (left and left[0][1]):
            got, left = K.partners([RL.level_of(floor)], self._short, (), K.SAME_PLACE)
        if got:
            return str(got[0][0].get("page_id")), None
        return None, f"{len(left[0][1])} architect's plans are titled for this floor, and nothing says which one to use" if left and left[0][1] else NO_PLAN

    def several(self, pid: str) -> bool:
        """Whether the title of an architect's sheet names more floors than one: it may draw a plan of each, or one plan for all of them. Or the floor as it
        is and as it will be."""
        from lib import plan_clash_titles as CT, plan_sleeve_ducts as DU
        title = self.ref(pid).get("sheet_title")
        return len(DU._floors_said(title)) > 1 or bool(CT._EXISTING.search(str(title or "")) and CT._THE_WORK.search(str(title or "")))

    def serves(self, floor: str) -> bool:
        """Whether what was read already holds this floor's plan: its page, the page's scale, and one plan on the page."""
        pid = self.S.page_of.get(floor)
        return bool(pid and self.scales.get(pid)) and not (self.several(pid) and (self.view(pid, (floor,))["why"] or self.view(pid, (floor,))["box"]))

    def picture(self, pid: str) -> bool:
        """Whether an architect's sheet is a picture: no other step lays a sheet on it (lib.plan_picture_lines does)."""
        from lib.plan_tag_ocr import page_is_picture
        if pid not in self._pictures:
            pg = self.open_page(self.ref(pid))
            try:
                self._pictures[pid] = page_is_picture(pg)
            finally:
                pg.close()
        return self._pictures[pid]

    def view(self, pid: str, floors: Sequence[str]) -> Dict[str, Any]:
        """The architect's plan of these floors: {"sheet", "words", "ppi", "box", "why"}. `box`: its part of a sheet that draws several, else None."""
        key = (pid, tuple(floors) if self.several(pid) else ())
        if key not in self._views:
            try:
                with within(VIEW_S):
                    self._views[key] = self._read(pid, key[1])
            except Exception as e:
                log.warning("the architect's plan %s was not read for the lines: %r", pid, e)
                self._views[key] = {"why": f"the architect's plan could not be read ({type(e).__name__})"}
            except TooLong:                                              # said once, and not tried again for the next sheet
                self._views[key] = {"why": "the architect's sheet of this floor is too dense to read"}
                tick()
            held = [k for k, v in self._views.items() if v.get("sheet")]
            for k in held[:-HELD]:                                       # a large sheet is many megabytes: it is read once more when it is asked for again
                del self._views[k]
        return self._views[key]

    def open(self, pid: str, box, others) -> Any:
        from lib.plan_sheet_roles import MaskedPage
        pg = self.open_page(self.ref(pid))
        return MaskedPage(pg, box, others) if box else pg

    def _read(self, pid: str, floors: Tuple[str, ...]) -> Dict[str, Any]:
        from lib import plan_duct_marks as D, plan_sheet_pieces as PC, plan_sleeve_ducts as DU, plan_sleeve_places as P
        from lib.plan_run_lines import work_of
        from lib.plan_sheet import load_sheet
        from lib.plan_sheet_roles import MaskedPage
        from lib.plan_tag_ocr import page_is_picture
        pg = self.open_page(self.ref(pid))
        try:
            box, others, title, page = None, (), None, pg
            if floors:
                if pid not in self._drawn:
                    self._drawn[pid] = PC.pieces(pg, D._Page(pg), DU._floors_said(self.ref(pid).get("sheet_title")))
                drawn, why = self._drawn[pid]
                if why:
                    return {"why": f"the architect's sheet of this floor: {why}"}
                if drawn:
                    mine = [q for q in drawn if set(floors) <= set(q.floors)]
                    mine = next(filter(None, ([q for q in mine if work_of(q.title) == k] for k in (None, "mixed", "existing"))), [])
                    if len(mine) != 1:
                        return {"why": "the architect's sheet draws several plans, and not one of them alone is titled for this floor"}
                    box, others, title = mine[0].box, mine[0].others, mine[0].title
                    page = MaskedPage(pg, box, others)
            sheet = load_sheet(page)
            if page_is_picture(pg):
                from lib import plan_picture_lines as PL
                try:
                    sheet = _within(PL.with_lines(sheet, pg), page if box else None)
                except PL.TooMuch as e:
                    return {"why": f"the architect's sheet of this floor: {e}"}
            return {"sheet": sheet, "words": [tuple(w[:3]) for w in page.words], "box": box, "others": others, "title": title, **self._scale(pid, page), "printed": P._all_scales(page), "why": None}
        finally:
            pg.close()

    def _scale(self, pid: str, page: Any) -> Dict[str, Any]:
        """{"ppi": points per real inch, "only_printed"}: what the reading holds for the page, else what the plan's own dimensions prove, else the one scale it
        prints, which the sheet that is laid on it must not contradict (`_laid`)."""
        if self.scales.get(pid):
            return {"ppi": float(self.scales[pid]), "only_printed": False}
        from lib import plan_align as AL, plan_sleeve_places as P
        got = AL.one_plan_scale(page)
        return {"ppi": float(got[0]), "only_printed": False} if got else {"ppi": P._one_scale(page), "only_printed": True}


def of_sheet(row: Dict[str, Any], plans: Plans) -> Optional[Dict[str, Any]]:
    """What one mechanical or sprinkler sheet draws sideways: {"plans": [..]} of a sheet read plan by plan, plan_run_lines.of_sheet's of any other, None of one
    nothing can be read from. `row`: the sheet as lib.plan_sleeve_ducts.read_sheets keeps it, for the sleeves; nothing in it is changed."""
    from lib import plan_duct_marks as D, plan_run_lines as RL, plan_sleeve_ducts as DU
    from lib.plan_lineup import scale_of
    if str(row["why_not"] or "").startswith("the sheet could not be"):
        return None
    pg = plans.open_page(plans.ref(row["page_id"]))
    try:
        ink = D._Page(pg)
        each = read(pg, ink, row, row["marks"], plans)
        if each is not None:
            return {"plans": each}
        ks = [scale_of(v) / plans.scales[p] for p, v in row["regs"].items() if v.get("usable") and plans.scales.get(p)] if row["why_not"] is None else []
        return RL.of_sheet(pg, ink, row["trade"] == DU.MECHANICAL, row["marks"], ks[0]) if ks else None
    finally:
        pg.close()


def read(pg: Any, ink: Any, row: Dict[str, Any], marks: Sequence[dict], plans: Plans) -> Optional[List[Dict[str, Any]]]:
    """[{title, floors, box, regs, page_of, scales, view, why_not, run}], one for each plan of a sheet, or None where the sheet's own line-up serves it. A
    failure is a sheet without lines that says so; what the sleeve drawing keeps of the sheet never knows of it."""
    try:
        return _read(pg, ink, row, marks, plans)
    except Exception as e:
        log.exception("the plans of a sheet were not told apart: %r", e)
        return [dict(_plan(None, row["floors"], None, f"its plans could not be read ({type(e).__name__})"), failed=True)]


def _read(pg: Any, ink: Any, row: Dict[str, Any], marks: Sequence[dict], plans: Plans) -> Optional[List[Dict[str, Any]]]:
    from lib import plan_duct_marks as D, plan_sheet_kind as K, plan_sheet_pieces as PC
    from lib.plan_sheet_roles import MaskedPage
    # a title that is read as one floor's says so of the whole sheet; "4TH FLOOR AND PENTHOUSE PLAN" does not
    if row["why_not"] or len(row["floors"]) != 1 or len(row["plans"]) > 1 or len(K.floors_of(_one_plan(row["title"]))) != 1 or _two_kinds(pg):
        drawn, why = PC.pieces(pg, ink, row["floors"])
        if why and row["floors"]:                                        # (a sheet of diagrams or schedules, that names no floor, keeps the reason it has)
            return [_plan(None, row["floors"], None, why)]
        if drawn:
            out = []
            for q in drawn:
                page = MaskedPage(pg, q.box, q.others)
                on = [m for m in marks if not page._inside_other(*m["at"][:2]) and not page.beyond(*m["at"][:2])]
                out.append(_laid(page, D._Page(page), dict(row, floors=list(q.floors)), on, plans, q))
            return out
        if row["why_not"] or not row["floors"]:
            return None
    laid = any(v.get("usable") for v in row["regs"].values())
    if all(plans.serves(f) or not plans.page_for(f)[0] for f in row["floors"]) and (laid or not any(plans.picture(p) for p in row["regs"])):
        return None                                                      # one plan, and its own line-up is as good as it gets
    return [_laid(pg, ink, row, marks, plans, None)]


def _one_plan(title: Any) -> str:
    """A title less the part of the floor and what else it says is on the sheet."""
    from lib import plan_sleeve_titles as N
    t = str(title or "")
    return t if not N.PLAN.search(t.upper()) else N.less_the_part(N.less_the_rest(t.upper()))


def _two_kinds(pg: Any) -> bool:
    """Whether the sheet prints a plan's title of the new work and one that is not (an alternate, the existing building, a demolition plan): of one floor, it
    may be. Or, each over its scale, the title of a floor's plan and one of the same floor that says something else as well."""
    from lib import plan_run_lines as RL, plan_sheet_pieces as PC
    said = [t for t in PC._printed(pg) if t.floors]
    if len({RL.work_of(t.text) is None for t in said}) > 1:
        return True
    sure = [(set(t.floors), RL.proven(t.text) and not RL._area_of(RL._clean(t.text))) for t in said if t.scaled]
    return any(a & b for a, x in sure if x for b, y in sure if not y)


def _plan(title, floors, box, why=None) -> Dict[str, Any]:
    return {"title": title, "floors": list(floors), "box": box, "regs": {}, "page_of": {}, "scales": {}, "view": {}, "arch_titles": {}, "why_not": why, "run": None, "failed": False}


def _laid(page: Any, ink: Any, row: Dict[str, Any], marks: Sequence[dict], plans: Plans, piece) -> Dict[str, Any]:
    """One plan of a sheet: laid on the architect's plan of each of its floors, and its lines read when one of them holds."""
    from lib import plan_run_lines as RL, plan_sleeve_ducts as DU, plan_sleeve_places as P
    from lib.plan_lineup import scale_of
    from lib.plan_sheet import load_sheet
    out = _plan(piece.title if piece else None, row["floors"], piece.box if piece else None)
    by: Dict[str, List[str]] = {}
    for f in row["floors"]:
        pid, why = plans.page_for(f)
        if pid:
            out["page_of"][f] = pid
            by.setdefault(pid, []).append(f)
        else:
            out["regs"][f"none:{f}"] = {"usable": False, "refused": why}
            out["page_of"][f] = f"none:{f}"
    mine = words = k = None
    for pid, floors in by.items():
        a = plans.view(pid, floors)
        if a["why"]:
            out["regs"][pid] = {"usable": False, "refused": a["why"]}
            continue
        if mine is None:
            mine, words = load_sheet(page), [tuple(w[:3]) for w in page.words]
        reg = out["regs"][pid] = DU.line_up((a["sheet"], a["words"]), mine, words, page, lambda: plans.open(pid, a["box"], a["others"]), a["ppi"])
        ppi = a["ppi"]
        if reg.get("usable") and a["only_printed"]:                      # as the sleeve pages hold a printed scale against what lies on the plan
            own = P._one_scale(page)
            if plans.no_scale.get(pid):
                reg.update(usable=False, refused=plans.no_scale[pid])
            elif ppi and own and abs(own * scale_of(reg) - ppi) > P.SCALE_OFF * ppi:
                reg.update(usable=False, refused="the scale printed on this sheet and the one printed on the architect's plan contradict each other, and nothing on them proves which is right")
        if reg.get("usable") and not ppi:                                # the scale both plans print, as the sleeve pages take it
            found: Dict[str, float] = {}
            P._by_lineup(found, P._all_scales(page), [(pid, reg)], {pid: a["printed"]})
            ppi = found.get(pid)
            proof = P.words_agree(a["words"], words, reg, ppi) if ppi else None
            if not ppi or (proof and not proof["ok"]):
                reg.update(usable=False, refused=proof["text"] if proof else NO_SCALE)
        if ppi:
            out["scales"][pid] = ppi
        if a["box"]:
            out["view"][pid] = [round(v, 1) for v in a["box"]]
            out["arch_titles"][pid] = a["title"]
        if reg.get("usable") and k is None:
            k = scale_of(reg) / ppi
    if k is not None:
        out["run"] = _own(RL.of_sheet(page, ink, row["trade"] == DU.MECHANICAL, marks, k), page if piece else None)
    return out


def _within(sheet: Dict[str, Any], page: Any) -> Dict[str, Any]:
    """The lines and corners of one plan of a sheet, where they were traced over all of it."""
    if page is None:
        return sheet
    on = lambda x, y: not page.beyond(x, y) and not page._inside_other(x, y)                                      # noqa: E731
    return dict(sheet, segs=[g for g in sheet["segs"] if on((g[0] + g[2]) / 2, (g[1] + g[3]) / 2)], corners=sheet["corners"][[on(x, y) for x, y in sheet["corners"]]])


def _own(run: Dict[str, Any], page: Any) -> Dict[str, Any]:
    """What was read, less what lies outside this plan's part of the sheet: a legend, a detail, the ink beside a neighbour. `beyond` counts the lines left out.
    A line that begins on the plan and goes on past its edge is the plan's, unless it goes into another."""
    if page is None:
        return run
    on = lambda p: not page.beyond(*p[:2]) and not page._inside_other(*p[:2])                                     # noqa: E731
    lines = [q for q in run["lines"] if any(on(p) for p in q["pts"]) and not any(page._inside_other(*p[:2]) for p in q["pts"])]
    return dict(run, lines=lines, beyond=len(run["lines"]) - len(lines), heads=[h for h in run.get("heads") or () if on((h["x"], h["y"]))],
                unread=[p for p in run["unread"] if on(p)])


__all__ = ["Plans", "of_sheet", "read"]
