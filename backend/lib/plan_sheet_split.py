"""A SHEET THAT DRAWS THE PLANS OF SEVERAL FLOORS, READ AS THE SHEETS IT DRAWS.

Which plans it draws, and the title printed at each, is lib.plan_sheet_pieces' answer. Here each of them becomes a sheet of its own: the sheet's own row with
the title of that plan, an id that says which one it is ("<the page's id>~<its floors>"), and its part of the paper. Opened, such a row is the page
without what the other plans draw (lib.plan_sheet_roles.MaskedPage), in the page's own coordinates. Every step that reads a sheet of one floor then reads it
as it reads any other: its title says the floor, and its line-up with the architect's plan can only refuse it.

THE PROOF is the printed titles: every plan-sized drawing has one, they name different floors, and together they are the floors the sheet itself is titled for. A sheet
that does not pass stays whole, and is laid on no floor."""
from __future__ import annotations

import logging
import math
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

log = logging.getLogger(__name__)

_MARK = "~"
_ID = re.compile(r"~[a-z0-9_.+]+$")


def real(page_id: Any) -> str:
    """The id of the page itself."""
    return _ID.sub("", str(page_id))


def is_piece(page: dict) -> bool:
    return bool(page.get("piece"))


def one_title(page: dict) -> Tuple[Optional[str], Optional[str]]:
    """(the sheet's title, what is said of its two titles). A sheet that the title block and the drawing list name in different words has none of its own
    (lib.plan_index); for its floors one is as good as the other when both name the same."""
    if str(page.get("sheet_title") or "").strip():
        return str(page["sheet_title"]), None
    from lib import plan_sheet_pieces as PC
    read = page.get("title_read") or {}
    said = {k: v for k, v in (read.get("sources") or {}).items() if k != "caption" and isinstance(v, str) and v.strip()} if read.get("status") == "conflict" else {}
    if len(said) < 2 or len({PC.named(v) for v in said.values()}) != 1 or not PC.named(next(iter(said.values()))):
        return None, None
    words = {"title_block": "its title block", "drawing_list": "the drawing list"}
    title = said.get("title_block") or next(iter(said.values()))
    return title, "the drawings give this sheet two titles: " + ", ".join(f"{words.get(k, 'another place')} says {v}" for k, v in said.items()) + ". Both name the same floors"


def _looked_at(p: dict, title: Optional[str]) -> Optional[bool]:
    """Whether a sheet is one that may draw the plans of several floors and is read for the sleeves: True for a sheet of pipes or ducts, False for an
    architect's, None for any other."""
    from lib import plan_sheet_pieces as PC, plan_sleeve_ducts as DU, plan_stacks as ST
    if not title or len(PC.named(title)) < 2:
        return None
    row = dict(p, sheet_title=title)
    if ST._K_is_arch(row):
        return False if ST.is_plan(row) else None
    return True if ST._is_p(row) and ST.is_plan(row) or DU.trade_sheets([row]) else None


def pieces_of(page: dict, title: str, note: Optional[str], drawn: Sequence[dict]) -> List[dict]:
    """The rows of the plans a sheet draws, or [] when its titles do not prove them (one floor twice, or other floors than its own title names)."""
    from lib import plan_sheet_pieces as PC
    of = [tuple(q["floors"]) for q in drawn]
    every = [f for fs in of for f in fs]
    if len(drawn) < 2 or not all(of) or len(set(every)) != len(every) or set(every) != set(PC.named(title)):
        return []
    pid = str(page.get("page_id"))
    return [dict(page, page_id=f"{pid}{_MARK}{'+'.join(q['floors'])}", sheet_title=q["title"], title_read=None,
                 piece={"of": pid, "title": q["title"], "floors": list(q["floors"]), "box": list(q["box"]), "others": [list(o["box"]) for o in drawn if o is not q], "note": note}) for q in drawn]


def split(pages: Iterable[dict], open_page: Callable, fixed: Iterable[str] = ()) -> Dict[str, List[dict]]:
    """{page id: the rows of its plans} of every sheet that draws several. `fixed`: architect's sheets the framing plans are laid on as they are; they stay whole."""
    from lib import plan_sheet_pieces as PC
    fixed, out, seen = {str(v) for v in fixed}, {}, set()
    for p in pages:
        pid = str(p.get("page_id"))
        if pid in seen or pid in fixed:
            continue
        seen.add(pid)
        title, note = one_title(p)
        trade = _looked_at(p, title)
        if trade is None:
            continue
        pg = None

        def opened():
            nonlocal pg
            pg = open_page(p)
            return pg
        got = PC.look(opened, title, trade, "their holes")
        if pg is not None:
            try:
                pg.close()
            except Exception:
                pass
        rows = pieces_of(p, title, note, got["pieces"]) if got else []
        if rows:
            out[pid] = rows
    return out


def with_pieces(tracks: Sequence[Tuple[str, List[dict]]], pieces: Dict[str, List[dict]]) -> List[Tuple[str, List[dict]]]:
    """The sets of drawings with the plans of a sheet in its place."""
    return [(t, [q for p in ps for q in pieces.get(str(p.get("page_id"))) or [p]]) for t, ps in tracks]


def opener(open_page: Callable, pages: Iterable[dict] = ()) -> Callable:
    """`open_page`, for the row of one plan of a sheet too. `pages`: the rows a page may be asked for by its id and its file alone."""
    from lib.plan_sheet_roles import MaskedPage
    known = {str(p["page_id"]): p["piece"] for p in pages if is_piece(p)}

    def open_(page):
        q = page.get("piece") or known.get(str(page.get("page_id")))
        return MaskedPage(open_page(dict(page, page_id=q["of"], piece=None)), q["box"], [tuple(b) for b in q["others"]]) if q else open_page(page)
    return open_


def nearest(piece: Optional[dict], x: float, y: float) -> bool:
    """Whether a place on the paper is on this plan of its sheet, or nearer to it than to another; True on a sheet that draws one plan."""
    if not piece:
        return True
    off = lambda b: math.hypot(max(b[0] - x, 0.0, x - b[2]), max(b[1] - y, 0.0, y - b[3]))                          # noqa: E731
    return off(piece["box"]) <= min((off(b) for b in piece["others"]), default=math.inf)


def stack_rows(tracks: Sequence[Tuple[str, List[dict]]], pieces: Dict[str, List[dict]], open_page: Callable, **how) -> Tuple[List[dict], set]:
    """(the rows of lib.plan_stacks of the plumbing sheets that are read plan by plan, the page ids of those sheets): every sheet that draws several plans, and
    where an architect's sheet does, every plumbing sheet of its set, since what lay on the whole sheet now lies on one of its plans."""
    from lib import plan_stacks as ST
    out, again = [], set()
    todo = []
    for t, ps in with_pieces(tracks, pieces):
        arch = any(is_piece(p) and ST._K_is_arch(p) for p in ps)
        mine = [p for p in ps if ST._is_p(p) and ST.is_plan(p) and (arch or is_piece(p))]
        again |= {real(p.get("page_id")) for p in mine}
        todo.append((t, [p for p in ps if not ST._is_p(p)] + mine))
    if again:
        on = {q["page_id"]: q["piece"] for qs in pieces.values() for q in qs}
        out = [r for r in (_its_own(r, on.get(str(r.get("plumbing_page_id")))) for r in ST.run_stacks(todo, opener(open_page), **how)["rows"]) if r is not None]
    return out, again


#: the marks of a sheet that a row of lib.plan_stacks_symbols lists, each with its place on the paper
_MARKS = ("symbols", "unread", "unproven", "other_at", "labels_alone", "tags_lost", "turned")


def _its_own(r: dict, piece: Optional[dict]) -> Optional[dict]:
    """A row read of one plan of a sheet without what stands nearer to another plan of it; None for a tag that found no pipe here and is another plan's."""
    if not piece:
        return r
    if r.get("record_type") == "stack":
        return r if r.get("status") == "located" or not r.get("tag_at") or nearest(piece, *r["tag_at"]) else None
    on = lambda u: not isinstance(u, dict) or u.get("x") is None or nearest(piece, u["x"], u["y"])                  # noqa: E731
    return dict(r, **{k: [u for u in r[k] if on(u)] for k in _MARKS if isinstance(r.get(k), list)})


def whole(v: Any) -> Any:
    """What was read plan by plan, with the ids of the pages themselves."""
    if isinstance(v, dict):
        return {(real(k) if isinstance(k, str) and _MARK in k else k): whole(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return type(v)(whole(x) for x in v)
    return real(v) if isinstance(v, str) and _MARK in v and _ID.search(v) else v


__all__ = ["real", "is_piece", "one_title", "split", "pieces_of", "with_pieces", "opener", "nearest", "stack_rows", "whole"]
