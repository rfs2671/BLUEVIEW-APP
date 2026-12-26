"""THE HOOK: where another check adds its places and its coverage lines to the clash list.

A check is one module of its own, named in MODULES, with one function:

    def clash_more(ctx) -> {"items": [item(...), ...], "lines": [compared(...), not_compared(...), ...]}

`ctx` is Ctx below: every row the pass has read, the rows the title gate kept, and `open_page`. A module that is not there is
skipped; one that fails, or that finds nothing it could compare, never sinks the list, and its kinds stay "not compared".
Nothing else has to be edited: storing, ordering, the short list, the "not compared" list, the pictures and the workbook read
what these three helpers build.

KINDS OF COMPARISON (`KINDS`): every comparison somebody would expect, with the words the reader sees when it was NOT done. A
module says `compared(kind, ...)` for a kind it did do, per track, and the "not compared" words for that kind go away. A kind
nobody claims is named to the reader. That is what keeps a check nobody built from being silent."""
from __future__ import annotations

import hashlib
import importlib
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

#: the modules that add to the list (backend/lib/<name>.py); one that does not exist is skipped
MODULES = ("plan_clash_open", "plan_clash_holes", "plan_clash_symbols", "plan_clash_boxes", "plan_clash_steel", "plan_clash_lifts")

FLAG, SITE, DIFFERENCE = "flag", "within_tolerance", "plan_difference"

# what a place is ranked by: its consequence, never how sure the drawing is
EXIT, STRUCTURE, FIXTURE, OTHER = 0, 1, 2, 3

#: kind -> (what the reader is told was not compared). In the order they are said
KINDS: Dict[str, str] = {
    "pipes_in_open_floor": "pipes that stand in a corridor, a doorway or an open room instead of a wall",
    "pipes_in_openings": "pipes against duct openings, stair openings and elevator openings",
    "ceiling_pipes_beams": "pipes hung under a ceiling against the beams of the floor above",
    "unread_pipe_symbols": "drains, vents and other pipe symbols that carry no round tag",
    "big_openings": "big floor openings against the openings on the structural plan",
    "openings_without_shaft": "structural floor openings against the shafts, stairs and elevators on the floor plans",
    "holes_floor_to_floor": "whether a hole lines up with the same hole on the next floor",
    "holes_without_pipe": "holes with no pipe drawn at them",
    "holes_in_rooms": "holes against the architect's rooms, shafts and closets",
    "roof_holes": "roof holes against roof stairs, equipment and the fire access path",
    "exit_width": "how much width the concrete leaves in corridors and exit routes",
    "elevator_openings": "the concrete walls against the elevator doors drawn on the floor plans",
    "columns_in_shafts": "columns that stand inside a shaft",
    "equipment": "heating, cooling and other equipment against the columns",
    "floor_equipment": "pits, traps and other plumbing equipment drawn on the floor against the meters, boilers and other equipment of the architect's plans",
    "floor_heights": "the floor heights printed on the structural drawings against the architect's sections",
}


@dataclass
class Ctx:
    """What the pass has read. Rows are the stored shapes of their own modules; do not change them.
    `gated` are the concrete rows whose sheets are shown to be the same floor and lined up: {"structure", "plumbing",
    "sleeves"}. Use those for anything said as a fact; the full lists also hold refused sheets."""
    structure: List[dict] = field(default_factory=list)          # plan_structural rows, polygon_a in the architect page's points
    plumbing: List[dict] = field(default_factory=list)           # plan_stacks rows: "stack" (one circle) and "pipe_segments"
    sleeves: List[dict] = field(default_factory=list)            # plan_sleeves rows, footprint_arch in the architect page's points
    redraw: List[dict] = field(default_factory=list)
    sleeve_sheets: List[dict] = field(default_factory=list)
    pages: List[dict] = field(default_factory=list)              # every page of every track's index
    page_tracks: Dict[str, Any] = field(default_factory=dict)    # page id -> track
    scales: Dict[str, float] = field(default_factory=dict)       # architect page id -> paper points per real inch
    facts: Dict[str, Any] = field(default_factory=dict)          # dates, notes, labels (room names by page), openings (by track)
    skips: List[dict] = field(default_factory=list)
    walls: List[dict] = field(default_factory=list)              # plan_walls rows
    areas: List[dict] = field(default_factory=list)              # plan_areas rows
    doors: List[dict] = field(default_factory=list)              # plan_model3d door rows
    gated: Dict[str, List[dict]] = field(default_factory=dict)
    result: Dict[str, Any] = field(default_factory=dict)         # check_gated's result
    structure_results: Dict[str, Any] = field(default_factory=dict)
    by_track: Sequence[Tuple[str, List[dict]]] = ()
    open_page: Optional[Callable[[dict], Any]] = None            # page row -> PlanPage; close it after use. May be None
    page_scale: Dict[str, float] = field(default_factory=dict)   # page id -> k of a page a check read at the architect's scale (its points times k)


def _no(sheet: Any) -> str:
    return re.sub(r"\.00$", "", str(sheet or ""))


def picture(page_id: Any, sheet: Any, x: float, y: float, *, half: Tuple[float, float] = (190.0, 140.0),
            marks: Sequence[Sequence[float]] = (), hits: Sequence = (), member: Sequence = (), members: Sequence = (),
            tint: Sequence = (), runs: Sequence = ()) -> dict:
    """The picture of a place, cut from page `page_id` round (x, y), everything in THAT page's points. `marks` [x, y, r] rings
    (magenta), `hits` outlines (magenta), `member` one outline filled light red with a red edge, `members` red outlines, `tint` light red fills: the structural plan's,
    `runs` lines (blue). Any page of the set may be cut, not only an architect's."""
    r1 = lambda poly: [[round(float(q[0]), 1), round(float(q[1]), 1)] for q in poly]
    return {"page_id": str(page_id), "sheet": _no(sheet),
            "box": [round(x - half[0], 1), round(y - half[1], 1), round(x + half[0], 1), round(y + half[1], 1)],
            "member": r1(member), "members": [r1(p) for p in members], "tint": [r1(p) for p in tint], "hits": [r1(p) for p in hits],
            "marks": [[round(float(v), 2) for v in m] for m in marks], "runs": [r1(p) for p in runs]}


def own_scale(crop: Optional[dict], page_scale: Dict[str, float]) -> Optional[dict]:
    """A picture made in the points of a page read at another scale, back in that page's own points."""
    k = page_scale.get(str((crop or {}).get("page_id")))
    if not k or k == 1.0:
        return crop
    pt = lambda v: [round(float(c) / k, 2) for c in v]
    return dict(crop, box=pt(crop["box"]), member=[pt(q) for q in crop.get("member") or []], marks=[pt(m) for m in crop.get("marks") or []],
                **{n: [[pt(q) for q in poly] for poly in crop.get(n) or []] for n in ("members", "tint", "hits", "runs")})


def item(*, kind: str, key: Sequence[Any], track: Any, floors: Sequence[str], sheets: Sequence[Any], title: str, place: str,
         story: Sequence[str], status: str, rank: int, crop: Optional[dict], detail: Sequence[Tuple[str, str]] = (),
         tag: Optional[str] = None) -> dict:
    """ONE PLACE of the list. `key` is what makes it this place and stays the same on the next run (sheet, tag, rounded
    position); `floors` as "1", "2", "roof"; `title` a few words; `place` where it is (room names as printed, never an apartment
    letter that is not proven) without the floors, which are added; `story` at most two plain sentences; `status` FLAG (ask the
    engineer) or SITE (check on site: sheets not proven to line up, or an overlap below the line-up error); `rank` EXIT,
    STRUCTURE, FIXTURE or OTHER. One item per place over all its floors, never one per pipe or per floor."""
    from lib.plan_clash import floors_words
    if status not in (FLAG, SITE, DIFFERENCE) or rank not in (EXIT, STRUCTURE, FIXTURE, OTHER):
        raise ValueError(f"unknown status or rank: {status!r}, {rank!r}")
    fl = [str(f) for f in floors]
    ft = floors_words(fl)
    cap = ft[:1].upper() + ft[1:]
    sh = [_no(s) for s in sheets if s]
    where = f"{place.strip().rstrip('.')}. {cap}." if cap else f"{place.strip().rstrip('.')}."
    rows = [{"label": "Floors", "value": cap + "."}] if cap else []
    if tag:
        rows.append({"label": "Pipe tag", "value": str(tag)})
    if sh:
        rows.append({"label": "Sheets", "value": ", ".join(dict.fromkeys(sh))})
    rows += [{"label": str(a), "value": str(b)} for a, b in detail]
    ident = "more-" + hashlib.sha256("|".join(str(p) for p in (kind, track, *key)).encode("utf-8")).hexdigest()[:20]
    return {"record_type": "clash_more_item", "id": ident, "kind": kind, "track": track, "level": None, "floors": fl, "floors_text": ft,
            "title": title, "a": title, "place": where, "b": where, "where": where, "story": [str(s) for s in story][:2],
            "detail": rows, "note": " ".join([str(s) for s in story] + [r["label"] + ": " + r["value"] for r in rows]),
            "status": status, "rank": rank, "crop": crop, "sheets": list(dict.fromkeys(sh)), "tag": tag, "per_floor": [],
            "less_certain_floors": [], "label": None, "overlap_in": None, "residual_in": None, "counts": {}, "pair_basis": None}


def compared(kind: str, *, track: Any, text: str, page_ids: Sequence[Any] = ()) -> dict:
    """A kind of KINDS (or a new one, with its own words in `text`) that WAS compared on this track. `page_ids` are the pages it
    really used: a page nobody else could use is then not named as "not compared"."""
    return {"record_type": "clash_line", "state": "compared", "kind": kind, "track": track, "text": text,
            "page_ids": [str(p) for p in page_ids]}


def not_compared(kind: str, *, track: Any, what: str, why: str, page_id: Any = None, sheet: Any = None) -> dict:
    """Something this check could not compare, with the reason ("P-306: 8 vents and 5 drains were not read"). Said beside a
    `compared` of the same kind when part of the work was done: each is shown."""
    return {"record_type": "clash_line", "state": "not_compared", "kind": kind, "track": track, "what": what, "why": why,
            "page_id": str(page_id) if page_id else None, "sheet": _no(sheet) or None}


def lined_up(ctx: Ctx, track: Any, floor: Any) -> bool:
    """Whether this floor's pipe or sleeve drawing is PROVEN to lie where it was put on the plan (a second proof beside the
    line-up itself). False: a place found from them is SITE, never FLAG, unless both things are drawn on one sheet."""
    return any(str(f.get("floor")) == str(floor) and f.get("track") == track and f.get("status") != "not_checked"
               and not f.get("unconfirmed") for f in (ctx.result or {}).get("floors") or [])


def gather(ctx: Ctx, modules: Sequence[Any] = MODULES) -> List[dict]:
    """Every module's items and lines, as rows to store. `modules` are names under lib or module objects (tests)."""
    out: List[dict] = []
    for m in modules:
        name = m if isinstance(m, str) else getattr(m, "__name__", "a check")
        try:
            if isinstance(m, str):
                try:
                    m = importlib.import_module("lib." + m)
                except ModuleNotFoundError as e:
                    if e.name == "lib." + name:
                        continue                                   # not built (yet): its kinds stay "not compared"
                    raise
            got = m.clash_more(ctx) or {}
            rows = list(got.get("items") or []) + list(got.get("lines") or [])
            bad = [r for r in rows if r.get("record_type") not in ("clash_more_item", "clash_line")]
            if bad:
                raise ValueError("a row was not built with item(), compared() or not_compared()")
            out += rows
        except Exception as e:                                     # its kinds stay "not compared", which the reader is told
            logger.exception("clash check %s failed: %r", name, e)
    return out


def missing_kinds(rows: Sequence[dict], track: Any) -> List[str]:
    """The words of every kind nobody compared on this track."""
    done = {r["kind"] for r in rows if r.get("record_type") == "clash_line" and r.get("state") == "compared"
            and str(r.get("track")) == str(track)}
    return [w for k, w in KINDS.items() if k not in done]


__all__ = ["MODULES", "KINDS", "Ctx", "FLAG", "SITE", "DIFFERENCE", "EXIT", "STRUCTURE", "FIXTURE", "OTHER", "picture", "item",
           "compared", "not_compared", "lined_up", "gather", "missing_kinds"]
