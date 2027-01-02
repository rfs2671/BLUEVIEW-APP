"""One project's equipment placements, end to end: the rows plan_emit writes.

    run_pass(pages, open_page, schedules) -> {"rows", "summary"}

  pages      the project's CURRENT pages (a superseded sheet is dropped by the
             caller), each with its citation fields and sheet_number/title
  open_page  page -> lib.plan_page.PlanPage
  schedules  schedule records on mechanical sheets (plan_records rows)

Pure of the database and of R2, so the same code runs in the server and on
a workstation over the source PDFs - which is how a pass is reviewed by
render before it is ever written.

NOTHING IS GUESSED, in order:
  1. sheets are paired by number (plan_derive.pair_plan_sheets); a plan
     with no partner is one refusal row;
  2. a floor's units come from its own sheet (plan_derive.unit_tags); none
     derivable is one refusal row for the floor;
  3. the door width comes from a door schedule (plan_derive.widest_door_in);
     none means no doorway gap is closed and the space map falls back;
  4. an equipment family is a schedule with an identifier column, read at
     its BEST tier (plan_records.TIER_ORDER): a family whose best reading
     has no tag column is not run on a lower one.
"""
from __future__ import annotations

import copy
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Sequence

from lib.plan_isolation import FATAL, LEFT_OUT, TWICE, WHAT, PlanFileUnavailable, drawn_twice, sheet_failed, sheet_name
from lib import plan_align
from lib import plan_derive as derive
from lib import plan_emit as emit
from lib import plan_stairs
from lib import plan_schedule_marks as psm
from lib import plan_symbols as psym
from lib import plan_text_marks
from lib.plan_records import schedule_proven, schedule_rank

log = logging.getLogger(__name__)


def derive_legend_sheet(page: Dict[str, Any]) -> bool:
    """An architect's sheet whose title says it explains the symbols."""
    from lib import plan_sheet_kind
    return bool(re.search(r"(?i)\b(?:legends?|symbols?)\b", str(page.get("sheet_title") or ""))) and plan_sheet_kind.is_discipline(page, "A")


def _cells(s: Dict[str, Any], mark: str) -> Optional[set]:
    """What the table prints in the row of `mark`, letters and digits only; None when no single row carries it. A cell its two
    readings disagree about says nothing."""
    plain = lambda c: re.sub(r"[^A-Z0-9]", "", str(c or "").upper())
    rows = [r for r in s.get("rows") or [] if isinstance(r, (list, tuple)) and any(plain(c) == plain(mark) for c in r)]
    if len(rows) != 1:
        return None
    return {plain(c) for c in rows[0] if "DISAGREE" not in str(c).upper()} - {"", plain(mark)}


def _one_table(a: Dict[str, Any], b: Dict[str, Any], marks: Sequence[str]) -> bool:
    """Two readings are one printed table: the same sheet, two different readers, and for every one of `marks` most of what the row
    with less in it prints is in the other's row too (three cells or more). Two tables that only share marks do not pass."""
    sheet = [str(s.get("sheet_number") or s.get("sheet") or "").strip().upper() for s in (a, b)]
    if not sheet[0] or sheet[0] != sheet[1] or not marks or (a.get("tier") or "") == (b.get("tier") or ""):
        return False
    for m in marks:
        x, y = _cells(a, m), _cells(b, m)
        if x is None or y is None:
            return False
        both = len(x & y)
        if both < 3 or both * 3 < min(len(x), len(y)) * 2:
            return False
    return True


def _join_two_names(out: Dict[str, Dict[str, Any]], best: Dict[str, Dict[str, Any]]) -> None:
    """ONE TABLE READ UNDER TWO NAMES IS ONE SCHEDULE. An OCR grid reads "EXHAUST SCHEDULE" where the vision read says "EXHAUST FAN
    SCHEDULE": as two families every symbol of it was located twice, the sheet's own count was contradicted, and that refused every
    equipment count of the set. The reading that lists every mark of the other stays; the other's name is kept in `also_named`.
    Where the better reading lists fewer marks and is proven, nothing is joined: neither list may be shortened or filled."""
    names = [n for n in sorted(out) if out[n]["tags"]]
    for i, one in enumerate(names):
        for two in names[i + 1:]:
            if one not in out or two not in out:
                continue
            a, b = set(out[one]["tags"]), set(out[two]["tags"])
            if not (a <= b or b <= a):
                continue
            keep, drop = sorted((one, two), key=lambda n: (-len(set(out[n]["tags"])), schedule_rank(best[n]), n))
            if schedule_rank(best[drop]) < schedule_rank(best[keep]) and not out[drop].get("picture"):
                continue
            if _one_table(best[keep], best[drop], sorted(a & b)):
                out[keep]["also_named"] = sorted({drop, *(out[keep].get("also_named") or ()), *(out[drop].get("also_named") or ())})
                del out[drop]


def families(schedules: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """name -> {"tags", "corroborations", "tier", "sheet"}, best tier first.

    One schedule is often read twice (an OCR grid and a vision read). The
    best-tier reading decides; a name whose best reading has no identifier
    column is reported as skipped, not filled from a worse one - on 588
    Boyland the diffuser schedule's vision read offers A1/A2, the same
    strings the light-and-air table uses for rooms."""
    from lib import plan_schedule_any as psa
    best: Dict[str, Dict[str, Any]] = {}
    for s in schedules:
        name = (s.get("name") or "").strip().upper()
        if not name or psm.is_title_block_table(name, s.get("columns") or []):
            continue                    # a title block / revision table is not a schedule: no family, no "skipped" line
        cur = best.get(name)
        if cur is None or schedule_rank(s) < schedule_rank(cur):
            best[name] = s
    out = {}
    for name, s in sorted(best.items()):
        tags, corr = psym.closed_set_from_schedule(s.get("columns") or [],
                                                   s.get("rows") or [])
        # THE FORMS OTHER OFFICES DRAW (lib.plan_schedule_marks): tried only
        # where the original reading finds no identifier column, so no
        # schedule read before reads differently; a cell that LISTS marks
        # ("TX-1, 2, 3") is expanded into them. A schedule that stays
        # unreadable says what was found and what is missing (`why_not`).
        form, why_not, qty = "header", None, {}
        if tags:
            tags = psm.expand_tags(tags)
        else:
            if psm.may_infer(name, s.get("tier")):
                pass                    # not a schedule to infer marks from: read as before
            else:
                read = psm.read_table(name, s.get("columns") or [], s.get("rows") or [])
                tags, form, qty = read["marks"], read["form"], read.get("qty") or {}
                why_not = None if tags else read["why_not"]
        out[name] = {"tags": tags, "corroborations": corr, "tier": s.get("tier"),
                     "sheet": s.get("sheet_number") or s.get("sheet"),
                     "form": form, "why_not": why_not, "qty": qty}
        if not schedule_proven(s.get("tier")):
            out[name].update(picture=True, qty={})      # marks to look for, and no figure
        psa.picture_copies(out[name], s, [o for o in schedules if (o.get("name") or "").strip().upper() == name],
                           lambda o: psm.expand_tags(psym.closed_set_from_schedule(o.get("columns") or [],
                                                                                   o.get("rows") or [])[0]))
        out[name].pop("other_table_lists", None)        # an equipment heading's other tables are legends as often
    _join_two_names(out, best)
    return out


#: The units a sheet counted at sheet scope carries: none, read - an empty
#: multi_level is an affirmative "no unit continues anywhere from here",
#: so the floor is not "unknown" to the gate; there is simply no unit scope.
SHEET_SCOPE_UNITS = {"tags": [], "method": "sheet_scope", "zero_units": False,
                     "multi_level": {}}


def run_pass(pages: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any],
             schedules: Sequence[Dict[str, Any]],
             door_pages: Sequence[Dict[str, Any]] = (), *, track: str = "filed",
             sweeps: Optional[Dict[Any, Any]] = None,
             plan_only: Optional[Dict[str, Dict[str, Any]]] = None,
             opening_schedules: Sequence[Dict[str, Any]] = (),
             set_answers: Optional[Dict[str, str]] = None,
             progress: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
             scale_sheets: Optional[Dict[Any, Any]] = None,
             layer_answers: Optional[Dict[str, str]] = None,
             set_pages: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """Every glyph row for the project's `track`, and what was done and
    refused.

    ONE PASS PER DRAWING TRACK (ruling 2026-10-24): the caller hands each
    track's own current pages (server._glyph_track_pages), and every row this
    pass writes says `track`. A mechanical sheet belongs to no track, so its
    sweep is read once and shared through `sweeps` (page id -> reads); each
    located row also carries `mech_count`, the labels that sweep locates for
    its family before any architectural sheet is read.

    `plan_only` is lib.plan_only.families() of the set's records: the
    plan-only families the set allows (a detail or note names the object).
    Each is located on its own plans in this track's pages (run_plan_only).

    DOORS AND WINDOWS (lib.plan_openings, 2026-10-26): the tags the
    architectural plans print, read against the door/window schedules
    (`opening_schedules`) on the SAME floors - their units, membership maps,
    stair links and voids - and returned apart, in "opening_rows", so the
    equipment rows are exactly what they were.

    `set_answers` are the stored answers to the project's drawing-set
    questions (lib.plan_set_questions, ruling 21): {question id: include |
    exclude | replaces}. Exclude and replaces already shaped `pages` (server.
    _glyph_pages applies them before this runs); a replaces still here means
    the replacement could not be applied, and the question's pages stay open.
    The questions this track raises come back in "set_questions".

    PROGRESS (2026-10-27): `progress`, when given, is called at every step -
    progress(kind, info), kind "plan" / "stage" / "sheet" / "done" (lib.
    plan_pass_progress, whose tracker the server hands in). It is called
    from this function's thread; one that raises is logged and ignored
    (plan_pass_progress.tell). It reads nothing the pass computes with, so
    the rows are the same with it or without it.

    WALL LAYERS A PERSON ANSWERED (lib.plan_layer_questions, 2026-12-23): `layer_answers` is {layer name: yes | no}
    for THIS track's set. A yes layer is read as a wall layer, a no layer is never asked about again; a layer
    outside the closed vocabulary that nobody answered is written as an unlisted_layer row and its floor waits.

    `set_pages`: the pages of the project's other drawing sets. A mark in a door tag's outline that no door schedule lists is
    looked for there too before it is counted (plan_openings.on_its_schedule); nothing else is read from them.

    MECHANICAL SCALES (ruling 5, 2026-10-28): every pair's mechanical plan's
    scale - its own, or borrowed from its architectural partner (mech_scale)
    - is in the summary's "mech_scales". No row reads it. `scale_sheets`
    (page id -> plan_scale.Sheet) lets a caller share the mechanical reads
    across tracks, as `sweeps` does."""
    from lib import plan_openings as popen
    from lib.plan_pass_progress import tell
    from lib.plan_sheet import load_sheet
    from lib.plan_space import build_space as _build_space
    from lib.plan_takeoff import Units, located_labels, run_takeoff, sweep

    rows: List[Dict[str, Any]] = []
    summary: Dict[str, Any] = {"track": track, "pairs": [], "refused_sheets": [],
                               "families": {}, "skipped_families": [], "door": None,
                               "floors": [], "mech_counts": {}, "sheet_failures": []}
    failures = summary["sheet_failures"]
    sweeps = {} if sweeps is None else sweeps
    scale_sheets = {} if scale_sheets is None else scale_sheets

    set_legend: List[Optional[float]] = []
    labels_read: Dict[Any, Any] = {}        # the equipment sheets of this track and their labels (plan_text_marks.prove)

    def build_space(page, tags, widest, sheet):
        """plan_space.build_space; a plan that prints no wall legend of its own is read with the one the set prints on another sheet."""
        try:
            return _build_space(page, tags, widest, sheet)
        except ValueError as e:
            if "no wall types found" not in str(e):
                raise
            if not set_legend:
                set_legend.append(set_wall_legend(pages, open_page))
            if not set_legend[0]:
                raise
            return _build_space(page, tags, widest, dict(sheet, legend_wall_in=set_legend[0]))

    def reads_of(mech_p, mech_pg, segs):
        """The sheet's labels, or None: the sheet cannot be read, `not_read` says why, and only this sheet is not counted."""
        k = mech_p.get("page_id") or (mech_p.get("file_id"), mech_p.get("page_number"))
        labels_read[k] = None
        if k in not_read:
            return None
        if k not in sweeps:
            try:
                # with the tags the picture reader missed and the file prints as text (lib.plan_text_marks)
                sweeps[k] = plan_text_marks.on_sheet(sweep(mech_pg, segs), mech_pg, segs,
                                                     [t for f in run_fams.values() for t in f["tags"]])
            except Exception as e:                  # one sheet never sinks the pass; a picture too large for the memory is that sheet's
                not_read[k] = sheet_failed(failures, mech_p, "symbols", e, fatal=(PlanFileUnavailable,))
                summary["refused_sheets"].append([mech_p.get("sheet_number"), not_read[k], derive.ROLE_MECHANICAL])
                return None
        labels_read[k] = sweeps[k]
        return sweeps[k]

    not_read: Dict[Any, str] = {}

    def why_not_read(mech_p):
        return not_read[mech_p.get("page_id") or (mech_p.get("file_id"), mech_p.get("page_number"))]

    def step(name, run, default):
        """One stage of the pass: a stage that fails is named in the summary and costs what it reads, never the stages after it."""
        try:
            return run()
        except FATAL:                               # no fault of the stage: the last good reading is kept (lib.plan_isolation)
            raise
        except Exception as e:
            log.exception("glyph pass stage %s failed: %r", name, e)
            summary.setdefault("failed_steps", []).append([name, type(e).__name__])
            return default

    def mech_count(mech_p, reads, name, fam):
        n = len(located_labels(reads, fam["tags"], fam["corroborations"],
                               bool(mech_p.get("generic_numbering"))))
        summary["mech_counts"][f"{mech_p.get('sheet_number')}|{name}"] = n
        return n

    paired = derive.pair_plan_sheets(pages)
    # SHEETS READ BY NUMBER AND TITLE (plan_sheet_roles): the architectural
    # plans of a set not numbered A-1xx.yy, each read alone; a sheet naming
    # several floors becomes one floor per proven viewport or is refused.
    open_page = masked(open_page, {})       # {} = this pass's tag-OCR reads, freed with the pass
    arch_only, paired, framed = resolve_arch_only(paired, open_page)
    typical = typical_pages([*arch_only, *(a for a, _m in paired["pairs"])])
    summary["sheet_readings"] = [
        {"sheet": p.get("sheet_number"), "printed": p.get("printed_sheet_number"),
         "title": p.get("sheet_title"), **(p.get("sheet_reading") or {})} for p in arch_only]
    if progress is not None:
        tell(progress, "plan", steps=sheet_steps(pages, schedules, plan_only, opening_schedules,
                                                 paired=paired))
    for page, why, role in paired["refused"]:
        rows += emit.refusal_rows([(page, why, role)])
        summary["refused_sheets"].append([page.get("sheet_number"), why, role])
    for page, what in paired.get("not_apart") or []:
        # a floors' own plan that none of them is read off, because its drawings are not told apart: every total it would
        # add to says so. A sheet refused for any other reason (part of a floor, a second plan of it) is named by the
        # ledger with that reason
        failures.append({"sheet": page.get("sheet_number"), "file_name": page.get("file_name"),
                         "page_number": page.get("page_number"), "step": what,
                         "why": f"{sheet_name(page)}: {WHAT[what]}", "error": None})

    for page, its, parts in paired.get("drawn_twice") or []:
        # a sheet that is read, and has a part of a floor on it twice: its numbers stand, and none of them is settled
        failures.append({"sheet": page.get("sheet_number"), "file_name": page.get("file_name"), "page_number": page.get("page_number"),
                         "step": TWICE, "floors": list(its), "parts": parts, "why": f"{sheet_name(page)}: {drawn_twice(its, parts=parts)}", "error": None})
    not_used: Dict[Any, tuple] = {}
    for page in (*arch_only, *(a for a, _m in paired["pairs"])):
        if page.get("drawn_again"):
            not_used.setdefault(page.get("page_id") or (page.get("file_id"), page.get("page_number")), (page, page["drawn_again"]))
    for page, titles in not_used.values():
        # A DRAWING THAT IS LEFT OUT IS NAMED, whatever the reason
        sheet, many = str(sheet_name(page)).split(" [level")[0], len(titles) > 1
        failures.append({"sheet": sheet, "file_name": page.get("file_name"), "page_number": page.get("page_number"), "step": LEFT_OUT, "error": None,
                         "why": f"{sheet}: the drawing{'s' if many else ''} titled {' and '.join(map(repr, titles))} {'are' if many else 'is'} not used. "
                                f"{'They show' if many else 'It shows'} a floor that is counted from its own plan on the same sheet"})

    door = {"inches": None, "doors": {}, "why": "no door schedule in the set"}
    tell(progress, "stage", stage="door")
    for p in door_pages:
        try:
            got = derive.widest_door_in(open_page(p).directed_words)
        except Exception as e:
            sheet_failed(failures, p, "door", e)
            continue
        if got["inches"] and (door["inches"] is None or got["inches"] > door["inches"]):
            door = dict(got, sheet=p.get("sheet_number"))
    summary["door"] = door

    fams = families(schedules)
    run_fams = {n: f for n, f in fams.items() if f["tags"]}
    summary["families"] = {n: f["tags"] for n, f in run_fams.items()}
    summary["skipped_families"] = sorted(n for n, f in fams.items() if not f["tags"])
    # ELEVATION-STYLE SCHEDULE SHEETS read off their own text (Baily's A-402:
    # one panel and one tag bubble per type), added to the stored schedule
    # records; the better tier wins a name, as everywhere
    page_scheds, sched_notes = popen.page_schedules(pages, open_page)
    if page_scheds:
        opening_schedules = list(opening_schedules) + page_scheds
    summary["schedule_sheet_notes"] = sched_notes
    ofams = popen.families(opening_schedules)
    if door["inches"] is None:                      # no schedule drawn door by door: the widths its door schedules state
        door = popen.widest_door(ofams, door)
        summary["door"] = door
    open_run = any(f["tags"] or f.get("numeric") for f in ofams.values())
    if page_scheds and progress is not None:         # found only now: the openings of these plans are steps of the reading too
        tell(progress, "plan", steps=sheet_steps(pages, schedules, plan_only, opening_schedules, paired=paired))

    def sheet_scope(mech_p, arch_p, why):
        """COUNT WHAT CANNOT BE PLACED (operator ruling 2026-10-07). The
        symbols on a mechanical sheet are located and named on that sheet
        alone; placement is refused, with `why`. M-106.00 (no architectural
        partner) and M-104.00 (whose partner names no units) are counted
        this way - a floor total binds, and no unit scope does."""
        m_sheet = mech_p.get("sheet_number")
        a_sheet = arch_p.get("sheet_number") if arch_p else None
        floor = {"arch": a_sheet, "mech": m_sheet, "units": dict(SHEET_SCOPE_UNITS),
                 "method": "sheet_scope", "why": why, "families": {}}
        summary["floors"].append(floor)
        if not run_fams:
            rows.append(emit.sheet_refusal(
                mech_p, "no equipment schedule with an identifier column",
                pass_key=f"{a_sheet}|{m_sheet}", role=derive.ROLE_MECHANICAL))
            return
        try:
            mech_pg = open_page(mech_p)
            # THE SHEET IS READ ONCE FOR EVERY FAMILY: its segments, words and symbol objects do
            # not depend on the family, and run_takeoff read them again for each one (`shared`)
            mech_sheet = load_sheet(mech_pg)
            shared = {"mech": mech_sheet}
            reads = reads_of(mech_p, mech_pg, mech_sheet["segs"])
        except Exception as e:
            why_ = sheet_failed(failures, mech_p, "symbols", e)
            floor["failed"] = why_
            rows.append(emit.sheet_refusal(mech_p, why_, pass_key=f"{a_sheet}|{m_sheet}",
                                           role=derive.ROLE_MECHANICAL))
            return
        if reads is None:
            rows.append(emit.sheet_refusal(mech_p, why_not_read(mech_p), pass_key=f"{a_sheet}|{m_sheet}", role=derive.ROLE_MECHANICAL))
            floor["refused"] = why_not_read(mech_p)
            return
        for name, fam in run_fams.items():
            key = f"{a_sheet}|{m_sheet}|{name}"
            try:
                res = run_takeoff(None, mech_pg, fam["tags"], fam["corroborations"],
                                  [], door["inches"], reads=reads,
                                  unplaced_reason=f"refused: {why}: counted at "
                                                  f"sheet scope, not placed",
                                  # a sheet read by its floor title has nothing that
                                  # corroborates a near-miss tag: only a tag that IS
                                  # one of the schedule's counts
                                  exact_only=bool(mech_p.get("generic_numbering")),
                                  shared=shared)
            except Exception as e:                  # one sheet never sinks the pass
                log.exception("glyph pass %s failed: %r", key, e)
                res = {"refused": f"takeoff failed: {type(e).__name__}"}
            got = emit.glyph_rows(res, mech=mech_p, arch=arch_p, family=name,
                                  pass_key=key, units=SHEET_SCOPE_UNITS,
                                  widest_door=door,
                                  mech_count=mech_count(mech_p, reads, name, fam) + (res.get("twins") or 0))
            rows.extend(got)
            floor["families"][name] = {"rows": len(got), "total": res.get("total"),
                                       "refused": res.get("refused"),
                                       "labels_by_tag": res.get("labels_by_tag")}

    unpaired = paired.get("unpaired_mech") or []
    for i, mech_p in enumerate(unpaired, 1):
        m_sheet = mech_p.get("sheet_number")
        tell(progress, "sheet", stage="sheet_scope", sheet=m_sheet, i=i, n=len(unpaired),
             sweep=_sweep_state(mech_p, sweeps) if run_fams else None)
        seq = (derive.PLAN_SHEET.match(str(m_sheet or "").upper()) or [None, None, "?"])[2]
        sheet_scope(mech_p, None, mech_p.get("sheet_scope_why")
                    or f"{m_sheet} has no architectural partner A-{seq}")

    # EVERY FLOOR'S UNITS AND MEMBERSHIP MAP FIRST: a stair on one floor may
    # carry its unit to another (rule (b), plan_derive.stair_target), so no
    # floor is placed before every floor has been read.
    floors_in: List[Dict[str, Any]] = []
    summary["arch_only"] = [a.get("sheet_number") for a in arch_only]
    todo = list(paired["pairs"]) + [(a, None) for a in arch_only]
    for i, (arch_p, mech_p) in enumerate(todo, 1):
        only = mech_p is None
        f: Dict[str, Any] = {"arch_p": arch_p, "mech_p": mech_p, "arch_only": only,
                             "a_sheet": arch_p.get("sheet_number"),
                             "m_sheet": None if only else mech_p.get("sheet_number")}
        tell(progress, "sheet", stage="floors", sheet=f["a_sheet"], i=i, n=len(todo))
        floors_in.append(f)
        if not only:
            summary["pairs"].append([f["a_sheet"], f["m_sheet"]])
            if not run_fams and not open_run:
                continue
        try:
            arch_pg = open_page(arch_p)
            f["data"] = plan_align.describe(load_sheet(arch_pg), arch_pg, arch_p)
            f["units"] = derive.unit_tags(f["data"]["words"], f["data"]["corners"])
        except Exception as e:
            f.pop("data", None)
            f["units"] = _no_units(sheet_failed(failures, arch_p, "plan", e))
            continue
        if f["units"]["tags"] is None:
            if only:
                _rooms_only(f, arch_pg, door["inches"], build_space)
            continue
        # one membership map per floor, whatever the family. A plan whose legend
        # lists no wall thickness is a normal plan with no room map, on a paired
        # floor as on one read alone (room_map_why says which it was).
        try:
            f["space"] = build_space(arch_pg, f["units"]["tags"], door["inches"], f["data"])
        except Exception as e:
            if isinstance(e, ValueError) and "no wall types found" in str(e):
                log.info("room map %s not built: %s", f["a_sheet"], e)
            else:
                sheet_failed(failures, arch_p, "rooms", e)
            f["units"] = dict(f["units"], tags=None, why=room_map_why(e))
            continue
        try:
            # WHICH UNITS CONTINUE ON ANOTHER SHEET, read by the membership map
            # the placements use (plan_derive.multi_level_units). Written on
            # every row so the gate can refuse a whole-apartment count it cannot
            # complete - and so a row that predates the reading says nothing.
            member = Units(f["space"]["units"], f["space"]["lo"], f["space"]["cell_pt"],
                           f["space"]["refused"], f["space"], f["space"]["tags"])
            f["member"] = member
            f["units"] = dict(f["units"], multi_level=derive.multi_level_units(
                arch_pg.directed_words, member.at, f["units"]["tags"]))
            f["stairs"] = derive.unit_stairs(arch_pg.directed_words, member.at,
                                             f["units"]["tags"])
        except Exception as e:
            f.pop("space", None)
            f["units"] = _no_units(sheet_failed(failures, arch_p, "rooms", e))
    tell(progress, "stage", stage="seeding")
    summary["stair_seeds"] = step("stair seeds", lambda: seed_from_stairs(floors_in, open_page, door["inches"], failures), [])
    # AREAS (lib.plan_areas, ruling 2026-10-26): every floor's apartment and
    # room areas, checked against what the plan prints - BEFORE a void joins
    # a unit (an open-to-below bay is no floor area of the unit beside it).
    # (only where the equipment pass prepared the floors, as before doors and
    # windows: a set with door schedules and no equipment one writes no areas)
    tell(progress, "stage", stage="areas")
    area_health: List[Dict[str, Any]] = []
    areas, summary["areas"] = step("areas", lambda: floor_area_rows(
        [f for f in floors_in if run_fams or f.get("arch_only")], open_page, track=track,
        health=area_health, set_levels=_set_levels(arch_only, paired)), ([], []))
    # a plan whose words and ink are in different frames states its room areas
    # (words alone) and is read no further
    for p in framed:
        try:
            got = plan_areas_stated(p, open_page, track)
        except Exception as e:                      # one plan never sinks the pass
            log.exception("stated areas %s failed: %r", p.get("sheet_number"), e)
            sheet_failed(failures, p, "rooms", e)
            continue
        areas += got
        summary["areas"].append(f"{p.get('sheet_number')}: {len(got)} stated, not checked (frame offset)")
    # WALLS (lib.plan_walls, ruling 62, 2026-10-28): every architectural plan
    # of this track - each paired floor, and each plan the pairing refused for
    # want of a mechanical partner - its walls by type, refused where the scale
    # does not verify. Like areas, read BEFORE a void joins a unit, and on
    # every floor whether or not the set has an equipment schedule: a wall
    # needs none. A floor with no membership map gets no apartments.
    # THE SET'S WALL LEGEND (lib.plan_wall_legend, 2026-12-23): every entry on every page of this track, keyed by tag.
    # Read BEFORE the walls: a plan whose own sheet prints no legend is bounded by the set's thickest wall. After the
    # walls, each tagged wall read from layers carries what its legend says (and whether its drawn thickness agrees
    # within 1/2"), and each contradiction or stud with no width is a row to ask. A failure leaves the walls as read.
    found = []
    try:
        from lib import plan_wall_legend as _wl
        tell(progress, "stage", stage="wall_legend")
        found = _wl.read_settled(pages, open_page)
    except Exception as e:                       # noqa: BLE001 - never sinks the pass
        summary["wall_legend"] = {"error": repr(e)[:200]}
    tell(progress, "stage", stage="walls")
    walls, summary["walls"] = step("walls", lambda: floor_wall_rows(
        floors_in, open_page, track=track, widest_door_in=door["inches"],
        others=[p for p, _why, role in paired["refused"]
                if role == derive.ROLE_ARCHITECTURAL and not p.get("sheet_reading")],
        layer_answers=layer_answers, set_legend=found, failures=failures), ([], []))
    if found:
        try:
            walls = _wl.apply(found, walls, track=track)
            summary["wall_legend"] = {"entries": len(found), "pages": sorted({e.page for e, _p in found})}
        except Exception as e:                   # noqa: BLE001 - never sinks the pass
            summary["wall_legend"] = {"error": repr(e)[:200]}
    # THE LAST GATE EVERY WALL ROW PASSES (lib.plan_wall_gate, 2026-12-24): a type is stated only when every tag that reaches
    # the wall, its drawn thickness and the legend agree
    from lib import plan_wall_gate
    walls = plan_wall_gate.check(found, walls, track=track, pages=pages, open_page=open_page)
    # STAIRS (lib.plan_stairs, 2026-12-16): each plan's stairs read from the drawing itself - outline, tread
    # lines, label. Read-only of every structure above and below (it adds rows, it moves none), its own
    # collection, and off entirely under STAIRS_ENABLED=0.
    stairs: List[Dict[str, Any]] = []
    if plan_stairs.enabled():
        tell(progress, "stage", stage="stairs")
        stairs, summary["stairs"] = step("stairs", lambda: plan_stairs.floor_stair_rows(
            floors_in, open_page, track=track,
            others=[p for p, _why, role in paired["refused"]
                    if role == derive.ROLE_ARCHITECTURAL and not p.get("sheet_reading")]), ([], []))
    else:
        summary["stairs"] = ["STAIRS_ENABLED is off: no stair was read"]
    tell(progress, "stage", stage="voids")
    summary["voids"] = step("voids", lambda: assign_voids(floors_in, failures), [])
    # THE MARKS ARE PROVEN ON THE PLANS' OWN TAG SYMBOLS before any is counted
    # (plans with door/window layers are read by their layers: nothing here)
    unpaired_arch = [(p, why) for p, why, role in paired["refused"] if role == derive.ROLE_ARCHITECTURAL]
    proof_pages = []
    for p in ([f["arch_p"] for f in floors_in] + popen.included_pages(unpaired_arch, track, set_answers) if open_run else []):
        try:
            proof_pages.append(open_page(p))
        except Exception as e:
            sheet_failed(failures, p, "tags", e)
    legends = []
    for p in pages if open_run else []:             # the sheets that say what each tag is drawn as
        if derive_legend_sheet(p) and not any(p is f["arch_p"] for f in floors_in):
            try:
                legends.append(open_page(p))
            except Exception as e:
                sheet_failed(failures, p, "tags", e)
    proof_health = popen.prove_marks(ofams, proof_pages, legends)
    opening = popen.run_openings(
        floors_in, open_page, ofams, track=track, widest_door=door,
        refused=unpaired_arch, answers=set_answers, progress=progress)
    summary["openings"] = opening["summary"]
    from lib import plan_size_questions
    summary["plan_floors"] = plan_size_questions.plan_floors(floors_in)
    opening["health"] = (list(opening["health"]) + proof_health + area_health
                         + typical_health([f["arch_p"] for f in floors_in], track)
                         + plan_size_questions.census(floors_in + list(opening.get("also_read") or []), open_page,
                                                      opening_schedules, ofams, track=track, pages=pages))
    popen.on_its_schedule(opening["health"], ofams, pages, open_page, [*schedules, *opening_schedules], set_pages)
    from lib import plan_sheet_check
    opening["health"] = plan_sheet_check.with_widths(opening["health"])
    from lib import plan_schedule_exact             # what the schedules say of their own counts, beside the sheets' checks
    try:
        plan_schedule_exact.put(opening["health"], plan_schedule_exact.facts(
            ofams, opening_schedules, opening.get("read") or [], [p for p, _why in unpaired_arch], pages), plan_sheet_check.HEALTH)
    except Exception as e:                          # without them a count stays "at least"
        log.exception("the schedules' own counts were not compared with the plans: %r", e)

    summary["mech_scales"] = []
    for i, f in enumerate(floors_in, 1):
        if f.get("arch_only"):                      # doors, windows, walls, areas only
            continue
        arch_p, mech_p, a_sheet, m_sheet = f["arch_p"], f["mech_p"], f["a_sheet"], f["m_sheet"]
        tell(progress, "sheet", stage="takeoff", sheet=f"{a_sheet}|{m_sheet}", i=i,
             n=len(floors_in), sweep=_sweep_state(mech_p, sweeps) if run_fams else None)
        if run_fams and "data" in f:
            got_scale = step(f"scale of {m_sheet}", lambda f=f: mech_scale(f, open_page, scale_sheets), None)
            if got_scale is not None:
                summary["mech_scales"].append(got_scale)
        if not run_fams:
            rows.append(emit.sheet_refusal(
                mech_p, "no equipment schedule with an identifier column",
                pass_key=f"{a_sheet}|{m_sheet}", role=derive.ROLE_MECHANICAL))
            continue
        units = f.get("units") or _no_units("the plan was not read")
        if units["tags"] is None:
            why_ = str(units.get("why") or "")
            sheet_scope(mech_p, arch_p, why_ if why_.startswith(f"{a_sheet}:") else f"{a_sheet}: {why_}")
            continue
        try:
            arch_pg, mech_pg = open_page(arch_p), open_page(mech_p)
            mech_sheet = f.get("mech_data") or load_sheet(mech_pg)
            reads = reads_of(mech_p, mech_pg, mech_sheet["segs"])
        except Exception as e:
            rows.append(emit.sheet_refusal(mech_p, sheet_failed(failures, mech_p, "symbols", e),
                                           pass_key=f"{a_sheet}|{m_sheet}", role=derive.ROLE_MECHANICAL))
            continue
        space = f["space"]
        floor = {"arch": a_sheet, "mech": m_sheet, "units": units, "families": {},
                 "method": space.get("method"),
                 "fallback_reason": space.get("fallback_reason")}
        if units.get("seeded"):
            floor["seeded"] = units["seeded"]
        if units.get("linked"):
            floor["linked"] = units["linked"]
        if units.get("voids"):
            floor["voids"] = units["voids"]
        summary["floors"].append(floor)
        if reads is None:
            rows.append(emit.sheet_refusal(mech_p, why_not_read(mech_p), pass_key=f"{a_sheet}|{m_sheet}", role=derive.ROLE_MECHANICAL))
            floor["refused"] = why_not_read(mech_p)
            continue
        shared = {"mech": mech_sheet}       # the two sheets, their registration and the symbols: read once for every family
        for name, fam in run_fams.items():
            key = f"{a_sheet}|{m_sheet}|{name}"
            try:
                res = run_takeoff(arch_pg, mech_pg, fam["tags"], fam["corroborations"],
                                  units["tags"], door["inches"], reads=reads,
                                  space=space, shared=shared)
            except Exception as e:                  # one floor never sinks the pass
                log.exception("glyph pass %s failed: %r", key, e)
                res = {"refused": f"takeoff failed: {type(e).__name__}"}
            got = emit.glyph_rows(res, mech=mech_p, arch=arch_p, family=name,
                                  pass_key=key, units=units, widest_door=door,
                                  mech_count=mech_count(mech_p, reads, name, fam) + (res.get("twins") or 0))
            rows += got
            floor["families"][name] = {
                "rows": len(got), "total": res.get("total"),
                "per_unit": res.get("per_unit"), "unavailable": res.get("unavailable"),
                "method": res.get("method"), "fallback_reason": res.get("fallback_reason"),
                "refused": res.get("refused"),
                "labels_by_tag": res.get("labels_by_tag")}
    step("printed tags", lambda: plan_text_marks.prove(rows, labels_read), None)
    from lib import plan_tag_ends                   # "HP-1" or the end of "PTHP-1": the print at the place says which
    step("tag ends", lambda: plan_tag_ends.at_reading(rows, labels_read, pages, [t for f in run_fams.values() for t in f["tags"]], open_page), None)
    summary["plan_only"] = {}
    n_plan_only = sum(1 for p in pages for name in (plan_only or {})
                      if _is_family_plan(p, name))
    for name, fam in sorted((plan_only or {}).items()):
        got, note = run_plan_only(name, fam, pages, open_page, door, progress=progress,
                                  steps_before=sum(len(n["plans"])
                                                   for n in summary["plan_only"].values()),
                                  steps=n_plan_only)
        rows += got
        summary["plan_only"][name] = note
    if typical:
        for group in (rows, areas, walls, stairs, opening["rows"]):
            mark_typical(group, typical)
    # (who counts these rows without the take-off's own words gives no number: plan_floor_once.drawn_twice)
    from lib.plan_floor_once import DRAWN_TWICE
    twice = {p.get("page_id") or (p.get("file_id"), p.get("page_number")): drawn_twice(its, f"sheet {sheet_name(p)}", parts) for p, its, parts in paired.get("drawn_twice") or []}
    for r in (*rows, *opening["rows"]) if twice else ():
        said = twice.get(r.get("page_id") or (r.get("file_id"), r.get("page_number")))
        if said and isinstance(r.get("payload"), dict):
            r["payload"][DRAWN_TWICE] = said
    for i, r in enumerate(rows):
        r["ordinal"] = i
        r.setdefault("payload", {})["track"] = track
    summary["rows"] = len(rows)
    tell(progress, "done")
    return {"rows": rows, "summary": summary, "areas": areas, "walls": walls, "stairs": stairs,
            "opening_rows": opening["rows"], "opening_health": opening["health"] + popen.two_width_health(pages, open_page, ofams),
            "opening_schedules_read": page_scheds,
            "set_questions": opening.get("questions") or []}


def masked(open_page: Callable[[Dict[str, Any]], Any],
           tag_reads: Optional[Dict[Any, Any]] = None) -> Callable[[Dict[str, Any]], Any]:
    """open_page, but a floor that is one viewport of a multi-floor sheet
    (page["viewport_bbox"]) opens with the sheet's OTHER viewports masked
    out (plan_sheet_roles.MaskedPage).

    `tag_reads`: the PASS's own dict of tag-OCR reads. open_page hands back a
    NEW page object on every call, so the read a page's tags got in the
    proof (prove_marks) was lost before the openings stage opened the same
    page and read it again - the slow picture OCR twice. Every page this
    opens is told the dict and its key (the sheet and its viewport), so the
    second stage finds the first's read. Only the read rows are kept, never
    an image."""
    from lib.plan_sheet_roles import MaskedPage

    def op(page):
        pg = open_page(page)
        if page.get("viewport_bbox"):
            pg = MaskedPage(pg, page["viewport_bbox"], page.get("viewport_others") or [])
        if tag_reads is not None:
            try:
                pg._tag_ocr_shared = (tag_reads, (_page_key(page), tuple(page.get("viewport_bbox") or ()),
                                                  tuple(tuple(b) for b in (page.get("viewport_others") or ()))))
            except Exception:
                pass
        return pg
    return op


def _page_key(p: Dict[str, Any]):
    return p.get("page_id") or (p.get("file_id"), p.get("page_number"))


def typical_pages(arch_only: Sequence[Dict[str, Any]]) -> Dict[Any, List[str]]:
    """{page key: floors} of the typical-floor sheets (resolve_arch_only)."""
    return {_page_key(p): list(p["typical_levels"]) for p in arch_only if p.get("typical_levels")}


def mark_typical(rows: Sequence[Dict[str, Any]], typical: Dict[Any, List[str]]) -> None:
    """Every row read off a typical-floor sheet says which floors it is
    counted for (payload.typical_levels). A figure is read ONCE; the takeoff
    (lib.plan_takeoff_export) writes it per floor, and a building total counts
    the sheet once per floor it names - never once more."""
    for r in rows:
        levels = typical.get(r.get("page_id") or (r.get("file_id"), r.get("page_number")))
        if levels and isinstance(r.get("payload"), dict):
            r["payload"]["typical_levels"] = list(levels)


def typical_health(arch_only: Sequence[Dict[str, Any]], track: str) -> List[Dict[str, Any]]:
    """One set-health item per typical-floor sheet, in the plain words every
    line read from it carries."""
    from lib.plan_sheet_roles import typical_label
    out = []
    for p in arch_only:
        if not p.get("typical_levels"):
            continue
        sheet = p.get("sheet_number")
        out.append({"kind": "typical_floor_sheet", "sheet": sheet, "subject": sheet, "track": track,
                    "detail": f"{sheet} ({p.get('sheet_title')}) is one drawing titled for floors "
                              f"{', '.join(p['typical_levels'])}: {typical_label(p['typical_levels'])}. "
                              "Its door and window tags, printed room areas and stairs are read once and "
                              "counted for each of those floors; a building total counts them once per floor"})
    return out


def _set_levels(arch_only: Sequence[Dict[str, Any]], paired: Dict[str, Any]) -> set:
    """Every numbered floor any architectural plan of the track names."""
    from lib.plan_sheet_roles import title_levels
    out: set = set()
    for p in list(arch_only) + [a for a, _m in paired.get("pairs") or []]:
        r = p.get("sheet_reading") or {}
        names = r.get("typical_levels") or r.get("levels") or title_levels(
            p.get("printed_sheet_title") or p.get("sheet_title"))
        out |= {str(l) for l in names if str(l).isdigit()}
    return out


def plan_areas_stated(p: Dict[str, Any], open_page, track: str) -> List[Dict[str, Any]]:
    from lib import plan_areas
    return plan_areas.area_rows(plan_areas.stated_only(open_page(p), p["frame_refusal"]), p, track=track)


def _own_levels(page: Dict[str, Any]) -> List[str]:
    """The floors a plan page is for: its reading's, else its title's. A drawing read by its own title for one level is that
    level's, whatever other floors the sheet's title names (a sheet with two floor plans)."""
    from lib.plan_sheet_roles import title_levels
    r = page.get("sheet_reading") or {}
    return list(r.get("typical_levels") or ([r["level"]] if r.get("level") else None) or r.get("levels")
                or title_levels(page.get("printed_sheet_title") or page.get("sheet_title")))


def _frame_why(pg) -> Optional[str]:
    """Why a page's words and ink cannot be read in one frame, or None. PlanPage
    moves the words onto the ink's frame itself when the shift is proven
    (PlanPage.frame_refusal); what it could not prove is refused here by name
    (found 2026-12-14 on the Baily AR set, box (-1296, -864); every 588 page
    starts at 0, 0)."""
    box = getattr(pg, "_box", None)
    if box is None or (abs(box[0]) < 1e-6 and abs(box[1]) < 1e-6):
        return None
    why = getattr(pg, "frame_refusal", False)
    if why is False:                          # a page object that cannot prove a shift
        return (f"the page box starts at ({box[0]:g}, {box[1]:g}), not (0, 0): its words and its drawing "
                "are read in different frames, so nothing that puts one against the other is run")
    return why


def _lines_of(pg) -> List[Dict[str, Any]]:
    """The page's words as lines, for the captions on it; none for a page that has no words to give."""
    from lib import plan_scale as ps
    return ps.text_lines(getattr(pg, "directed_word_boxes", None) or [])


def resolve_arch_only(paired: Dict[str, Any], open_page) -> "tuple[List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]]":
    """(the architectural plans to read alone, paired with the multi-floor
    sheets resolved). A sheet naming several floors is read for its
    viewports (plan_scale): one floor per titled drawing when each level has
    a drawing of its own (plan_sheet_roles.separate_viewports), else it is
    REFUSED BY NAME with the reason.

    THE ONE PLACE THAT SAYS WHICH FLOORS A PLAN STANDS FOR, whoever it is paired with (2027-01-01): a sheet of several floors whose
    partner has its number comes here as one without a partner does, and the two are put together again only when both are proven for
    the same floors. And one floor has one plan: a second drawing of it on the sheet is left out, or nothing counted on
    the sheet is settled (plan_sheet_roles.drawn_again)."""
    from lib import plan_scale as ps
    from lib import plan_sheet_roles as roles

    out: List[Dict[str, Any]] = []
    framed: List[Dict[str, Any]] = []
    refused = list(paired["refused"])
    not_apart: List[tuple] = []             # (sheet, the step that says why): its drawings are not told apart
    twice: List[tuple] = []                 # (sheet, floors, may be two parts of them): read, and part of them is on it twice

    mech_in = [*(paired.get("unpaired_mech") or []), *(m for _a, m in paired.get("pairs") or [])]
    floors_of = lambda q: (q.get("sheet_reading") or {}).get("levels") or roles.title_levels(q.get("sheet_title"))      # noqa: E731

    def one_plan(p, pg, whole, levels):
        """(the drawings of `p` that show its floor again, its drawings). Where which of them counts is not known, or they are not told apart, no
        drawing is left out: the sheet is read as it was, and nothing counted on it is settled (`drawn_twice`). `whole`: its reader takes the whole sheet."""
        captions = [n.title for n in ps.find_scale_notes(list(getattr(pg, "directed_word_boxes", None) or []))]
        if sum(map(bool, captions)) < 2:
            return [], []
        vps = list(ps.read_sheet(pg).viewports)
        again, why, floors, parts = roles.drawn_again(levels, vps, pg.width, pg.height, captions)
        if again and (whole or len(levels) == 1 and len(_plans_of(vps, again)) != 1):
            again, why = [], "it is read whole" if whole else "its own plan is not one drawing"
        if why:
            twice.append((p, floors, parts))
            log.info("%s: part of a floor is drawn twice, and nothing on it is settled: %s", p.get("sheet_number"), why)
        return again, vps

    def asked(p, whole=False):
        """`one_plan` of a sheet of one floor: `p`, or the part of it that is its floor's plan."""
        levels = list((p.get("sheet_reading") or {}).get("levels") or roles.title_levels(p.get("sheet_title")))
        try:
            again, vps = one_plan(p, open_page(p), whole, levels)
        except Exception as e:                      # the step that reads the sheet says what is wrong with it
            log.info("the drawings of %s were not looked at: %r", p.get("sheet_number"), e)
            return p
        return _without(p, _plans_of(vps, again)[0], again, level=levels[0]) if again else p

    def frame_ok(p, pg=None):
        try:
            why = _frame_why(pg if pg is not None else open_page(p))
        except Exception:
            why = None
        if why:
            refused.append((p, f"{p.get('sheet_number')} ({p.get('sheet_title')}): walls, doors and "
                               f"windows not read: {why}", derive.ROLE_ARCHITECTURAL))
            framed.append(dict(p, frame_refusal=why))
        return not why

    pairs = [(asked(a), asked(m, whole=True)) for a, m in paired.get("pairs") or []]
    walls_of = [p for p, _why, role in refused if role == derive.ROLE_ARCHITECTURAL and not p.get("sheet_reading")]      # (its walls are read all the same: run_pass)
    for p in walls_of:
        asked(p, whole=True)
    for p in paired.get("arch_only") or []:
        if frame_ok(p):
            out.append(asked(p))
    for p in paired.get("multi_level") or []:
        info = p["sheet_reading"]
        label = p.get("sheet_number")
        try:
            pg = open_page(p)
            if not frame_ok(p, pg):
                continue
            again, drawn = one_plan(p, pg, False, info["levels"])
            sheet_vps = [v for v in drawn or ps.read_sheet(pg).viewports if not any(v is x for x in again)]
            vps, why = roles.separate_viewports(info, sheet_vps, pg.width, pg.height)
            typical = one = None
            by_title = False
            step = "floors"
            if vps is None:
                typical, _tw = roles.typical_floors(info, sheet_vps)
                if not typical:
                    typical, tw = roles.one_uncaptioned_plan(info, p.get("printed_sheet_title") or p.get("sheet_title"), sheet_vps, _lines_of(pg))
                    by_title = bool(typical)
                    if not typical and not any((getattr(v, "title", "") or "").strip() for v in sheet_vps):
                        why = tw
            if vps is None and "roof" in info["levels"]:
                one, roof_why = roles.one_roof_drawing(info, sheet_vps)
                if not one and roles.roof_and_bulkhead(info["levels"]):
                    why, step = roof_why, "captions"
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("viewports %s failed: %r", label, e)
            vps, why, typical, one, step, again = None, f"its drawings could not be read ({type(e).__name__})", None, None, "plan", []
        if vps is None and one:
            # ONE DRAWING OF THE ROOF AND ITS BULKHEAD: read once, whole, on the roof; it is the plan of both
            q = _without(p, _plans_of(sheet_vps, again)[0], again) if again else dict(p)
            q["sheet_reading"] = dict(info, level=one, why=info["why"] + "; one drawing shows the roof and the bulkhead")
            out.append(q)
            continue
        if vps is None and typical:
            # A TYPICAL-FLOOR SHEET (operator ruling 2026-12-17, "count once
            # per floor"): one drawing whose own title names several floors is
            # read ONCE, whole, and every row it writes says it is counted for
            # each floor the title names (mark_typical).
            q = _without(p, _plans_of(sheet_vps, again)[0], again) if again else dict(p)
            q["typical_levels"] = list(typical)
            q["sheet_reading"] = dict(info, level=None, typical_levels=list(typical),
                                      why=info["why"] + "; " + roles.typical_label(typical)
                                      + (" (the sheet's title names them, and it has one plan)" if by_title else " (the one drawing's own title names them)"))
            out.append(q)
            continue
        if vps is None:
            refused.append((p, f"{label} ({p.get('printed_sheet_title') or p.get('sheet_title')}) "
                               f"names {len(info['levels'])} levels ({', '.join(info['levels'])}) and "
                               f"its drawings are not separated with proof: {why}",
                            derive.ROLE_ARCHITECTURAL))
            not_apart.append((p, step))
            continue
        for v in vps:
            if info.get("serves") and v["level"] not in info["serves"] and not ("bulkhead" in v["level"] and any("bulkhead" in x for x in info["serves"])):
                continue                    # that level has a plan of its own: it is read there
            q = dict(p)
            q["sheet_number"] = f"{label} [level {v['level']}]"
            q["printed_sheet_title"] = p.get("sheet_title")
            q["sheet_title"] = v["title"]
            q["viewport_bbox"] = [float(x) for x in v["bbox"]]
            q["viewport_others"] = [list(w["bbox"]) for w in vps if w is not v] + [list(w.drawing_bbox) for w in again]
            q["sheet_reading"] = dict(info, level=v["level"],
                                      why=info["why"] + f"; viewport {v['title']!r} for level {v['level']}")
            out.append(q)
    # A MECHANICAL PLAN READ BY ITS FLOOR TITLE (plan_sheet_roles.pair_generic)
    # that names several floors is counted for each floor only when ONE
    # drawing carries that title (typical_floors, the same proof as the
    # architectural twin); otherwise it is refused BY NAME, blocking every
    # building total it could have carried symbols for.
    unpaired: List[Dict[str, Any]] = []
    for p in paired.get("unpaired_mech") or []:
        info = p.get("sheet_reading")
        if not (info and len(info.get("levels") or []) > 1) or roles.roof_and_bulkhead(info["levels"]) and not p.get("generic_numbering"):
            unpaired.append(asked(p, whole=True))
            continue
        label = p.get("sheet_number")
        try:
            pg = open_page(p)
            sheet_vps = one_plan(p, pg, True, info["levels"])[1] or ps.read_sheet(pg).viewports
            typical, tw = roles.typical_floors(info, sheet_vps)
            by_title = False
            if not typical:
                twin = any(sorted(q.get("typical_levels") or ()) == sorted(info["levels"]) for q in out)
                typical, tw1 = roles.one_uncaptioned_plan(info, p.get("sheet_title"), sheet_vps, _lines_of(pg), twin=twin)
                by_title = bool(typical)
                if not any((getattr(v, "title", "") or "").strip() for v in sheet_vps):
                    tw = tw1
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("viewports %s failed: %r", label, e)
            typical, tw = None, f"its drawings could not be read ({type(e).__name__})"
        # SOME OF ITS FLOORS ARE ON ANOTHER MECHANICAL PLAN TOO, and not all of them: counted for each, both would be counted there
        own = [str(q.get("sheet_number")) for q in mech_in if q is not p and set(floors_of(q)) != set(info["levels"]) and set(floors_of(q)) & set(info["levels"])] if typical else []
        if own:
            typical, tw = None, f"{', '.join(own)} {'is a plan' if len(own) == 1 else 'are plans'} of some of these floors too"
        if typical:
            q = dict(p)
            q["typical_levels"] = list(typical)
            q["sheet_reading"] = dict(info, level=None, typical_levels=list(typical),
                                      why=info["why"] + "; " + roles.typical_label(typical)
                                      + (" (the sheet's title names them, and it has one plan)" if by_title else " (the one drawing's own title names them)"))
            unpaired.append(q)
        else:
            refused.append((p, f"{label} ({p.get('sheet_title')}) names {len(info['levels'])} floors "
                               f"({', '.join(info['levels'])}) and is not counted for each with proof: {tw}",
                            derive.ROLE_MECHANICAL))
            not_apart.append((p, "floors"))
    # TWO SHEETS OF ONE NUMBER, each proven to be one drawing for the same floors: the pair their number says
    for m in [m for m in unpaired if m.get("pair_number")]:
        mine = [a for a in out if a.get("pair_number") == m["pair_number"] and a.get("typical_levels") and a["typical_levels"] == m.get("typical_levels")]
        if len(mine) == 1:
            pairs.append((mine[0], {k: v for k, v in m.items() if k != "sheet_scope_why"}))
            out = [a for a in out if a is not mine[0]]
            unpaired = [x for x in unpaired if x is not m]
    return out, dict(paired, pairs=pairs, refused=refused, unpaired_mech=unpaired, not_apart=not_apart,
                     drawn_twice=[(p, f, parts) for p, f, parts in twice if any(p is q for q in walls_of) or not any(p is q for q, _w, _r in refused)]), framed


def _plans_of(vps: Sequence[Any], again: Sequence[Any] = ()) -> List[Any]:
    """The drawings of a sheet whose captions name a floor, without those that show one again."""
    from lib.plan_sheet_roles import title_levels
    return [v for v in vps if getattr(v, "note", None) is not None and title_levels(getattr(v, "title", "") or "") and not any(v is x for x in again)]


def _without(p: Dict[str, Any], own: Any, again: Sequence[Any], level: Optional[str] = None) -> Dict[str, Any]:
    """`p` read for its floor's own plan alone: the drawings that show the floor again are masked out (`masked`), and named."""
    said = ", ".join(repr(v.title) for v in again)
    q = dict(p, viewport_bbox=[float(x) for x in own.drawing_bbox], viewport_others=[list(v.drawing_bbox) for v in again],
             drawn_again=[str(v.title) for v in again], printed_sheet_title=p.get("printed_sheet_title") or p.get("sheet_title"))
    if level:
        q["sheet_number"] = f"{p.get('sheet_number')} [level {level}]"
    if p.get("sheet_reading"):
        q["sheet_reading"] = dict(p["sheet_reading"], why=p["sheet_reading"]["why"] + f"; read from {own.title!r} and not from {said}, which shows the floor again")
    return q


def _no_units(why: str) -> Dict[str, Any]:
    """A floor whose units are not known: its symbols are counted, not placed."""
    return {"tags": None, "why": why, "method": None, "zero_units": False, "multi_level": {}}


#: architect's sheets looked at for the set's wall legend, the likeliest first
LEGEND_SHEETS = 12
_LEGEND_TITLE = re.compile(r"\b(?:PARTITIONS?|WALL\s+TYPES?|WALLS?|LEGENDS?|SYMBOLS|ASSEMBL\w+)\b", re.I)


def set_wall_legend(pages, open_page) -> Optional[float]:
    """The thickest wall type (in) any of the architect's sheets lists; None when no sheet lists one."""
    from lib import plan_sheet_kind as K
    from lib.plan_sheet import legend_wall_thicknesses
    mine = [p for p in pages if str(p.get("discipline") or "").lower().startswith("arch") or K.is_discipline(p, "A")]
    mine.sort(key=lambda p: (not _LEGEND_TITLE.search(str(p.get("sheet_title") or "")), not re.search(r"NOTES|DETAILS", str(p.get("sheet_title") or ""), re.I)))
    for p in mine[:LEGEND_SHEETS]:
        try:
            got = legend_wall_thicknesses(open_page(p).words)
        except Exception as e:                      # one sheet never sinks the pass
            log.info("wall legend not read on %s: %r", p.get("sheet_number"), e)
            continue
        if got:
            return max(v for v, _w in got)
    return None


def room_map_why(e: BaseException) -> str:
    """The reason a plan has no room map, in plain words. It is stored on every
    printed-area row and shown to a contractor, so it never carries a Python
    class name or an error string ("ValueError: ..."): that went to the logs.
    Baily's 249 rows all read "(ValueError: no wall types found in the sheet
    legend)" - false once the legend's `12" 2HR` wall types were read, and
    unreadable before."""
    if isinstance(e, ValueError) and "no wall types found" in str(e):
        return ("the rooms on this plan were not outlined: its legend lists no wall "
                "thickness the program can read")
    return "the rooms on this plan could not be outlined by the program"


def _rooms_only(f: Dict[str, Any], arch_pg, door_in, build_space) -> None:
    """A plan that names no apartments still has rooms, and a room prints its
    area. Its closed-room map is built with no unit tags and kept apart
    (f["rooms_space"]): no placement reads it, only the area check. A map
    that cannot be built is no map: the plan writes no area rows."""
    try:
        f["rooms_space"] = build_space(arch_pg, [], door_in, f["data"])
    except Exception as e:
        log.info("rooms-only map %s not built: %r", f.get("a_sheet"), e)
        f["rooms_why"] = room_map_why(e)


def sheet_steps(pages: Sequence[Dict[str, Any]], schedules: Sequence[Dict[str, Any]] = (),
                plan_only: Optional[Dict[str, Dict[str, Any]]] = None,
                opening_schedules: Sequence[Dict[str, Any]] = (), *,
                paired: Optional[Dict[str, Any]] = None) -> List[tuple]:
    """[(stage, sheet)] - every sheet step run_pass takes on `pages`, in its
    order (lib.plan_pass_progress): each unpaired mechanical plan
    (sheet_scope), each pair's floor read (floors), its doors and windows
    when a door/window schedule has tags (openings), its placement
    (takeoff), and each plan-only family's plans (plan_only). From the page
    list alone, so the server counts every track's sheets before it runs."""
    from lib import plan_openings as popen

    paired = paired if paired is not None else derive.pair_plan_sheets(pages)
    pairs = paired.get("pairs") or []
    steps: List[tuple] = [("sheet_scope", m.get("sheet_number"))
                          for m in paired.get("unpaired_mech") or []]
    steps += [("floors", a.get("sheet_number")) for a, _m in pairs]
    steps += [("floors", a.get("sheet_number")) for a in paired.get("arch_only") or []]
    if any(f["tags"] for f in popen.families(opening_schedules).values()):
        steps += [("openings", a.get("sheet_number")) for a, _m in pairs]
    steps += [("takeoff", f"{a.get('sheet_number')}|{m.get('sheet_number')}") for a, m in pairs]
    if any(f["tags"] for f in popen.families(opening_schedules).values()):
        steps += [("openings", a.get("sheet_number")) for a in paired.get("arch_only") or []]
    for name in sorted(plan_only or {}):
        steps += [(ROLE_PLAN_ONLY, f"{p.get('sheet_number')} ({name})")
                  for p in pages if _is_family_plan(p, name)]
    return steps


def _is_family_plan(page: Dict[str, Any], name: str) -> bool:
    from lib import plan_only as _po
    return _po.is_family_plan(page, name)


def _sweep_state(mech_p: Dict[str, Any], sweeps: Dict[Any, Any]) -> str:
    """"reused" when an earlier track already swept this mechanical sheet
    (run_pass's reads_of key), else "read"."""
    k = mech_p.get("page_id") or (mech_p.get("file_id"), mech_p.get("page_number"))
    return "reused" if k in sweeps else "read"


def floor_area_rows(floors: List[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any], *,
                    track: str = "filed", health: Optional[List[Dict[str, Any]]] = None,
                    set_levels: Sequence[str] = ()) -> "tuple[List[Dict[str, Any]], List[str]]":
    """(area rows, a line per floor) - lib.plan_areas on every floor whose
    membership map was built. One floor that fails never sinks the pass: it
    is said, and writes no row.

    `set_levels`: the numbered floors the track's plans name. A Light & Air
    table line headed for apartments of ANOTHER floor of the set (Baily's
    A-104 table ends with the line "APT 5K,6K.7K  BEDROOM #2", the floors 5 to
    7 line, which A-105's own table prints too) is not this plan's: it is
    left out of its rows and said in `health`."""
    from lib import plan_areas

    rows: List[Dict[str, Any]] = []
    notes: List[str] = []

    def stated(f, pg, why):
        """plan_areas.stated_only on one floor's plan, a Light & Air table line headed
        for another floor of the set left out and said (table_for_floors)."""
        left_out: List[Dict[str, Any]] = []
        out = plan_areas.stated_only(pg, why, sheet_levels=_own_levels(f["arch_p"]),
                                     set_levels=set_levels, left_out=left_out)
        for d in left_out:
            notes.append(f"{f.get('a_sheet')}: table line left out - {d['text']} is for floor(s) "
                         f"{', '.join(d['floors'])}")
            if health is not None:
                health.append({
                    "kind": "table_line_for_other_floors", "sheet": f.get("a_sheet"),
                    "subject": f"APT {','.join(d['units'])}", "track": track,
                    "detail": f"{f.get('a_sheet')}: the Light & Air table's line \"APT "
                              f"{','.join(d['units'])}  {d['text']}\" is for floor(s) "
                              f"{', '.join(d['floors'])}, not this plan's floor: it is not read as "
                              f"{f.get('a_sheet')}'s room area (the plan for those floors prints it too)"})
        return out
    for f in floors:
        sp = f.get("space") or f.get("rooms_space")
        if f.get("arch_only") and (not sp or (
                (f.get("units") or {}).get("tags") is None and not f.get("rooms_space"))):
            # THE DRAWING STATES ITS ROOM AREAS whether or not a room map can be
            # built: each printed figure is a row, "not checked" with the reason
            try:
                got = plan_areas.area_rows(stated(
                    f, open_page(f["arch_p"]),
                    f.get("rooms_why") or (f.get("units") or {}).get("why")
                    or "no room map could be built for this plan"), f["arch_p"], track=track)
            except Exception as e:
                log.exception("stated areas %s failed: %r", f.get("a_sheet"), e)
                notes.append(f"{f.get('a_sheet')}: stated areas failed ({type(e).__name__}) - no area rows")
                continue
            rows += got
            notes.append(f"{f.get('a_sheet')}: " + (f"{len(got)} stated, not checked" if got else "no printed room area"))
            continue
        if not sp or ((f.get("units") or {}).get("tags") is None and not f.get("rooms_space")):
            continue
        try:
            pg_ = open_page(f["arch_p"])
            res = plan_areas.floor_areas(pg_, sp)
            if plan_areas.no_room_closed(res):
                # a room map that closes no room around any printed figure measures nothing:
                # the drawing's own statements are kept, with the true reason
                res = stated(f, pg_, plan_areas.NO_ROOM_CLOSES_WHY)
        except Exception as e:                      # one floor never sinks the pass
            log.exception("area check %s failed: %r", f.get("a_sheet"), e)
            notes.append(f"{f.get('a_sheet')}: area check failed ({type(e).__name__}) - no area rows")
            continue
        got = plan_areas.area_rows(res, f["arch_p"], track=track)
        rows += got
        tally = {}
        for r in got:
            tally[r["status"]] = tally.get(r["status"], 0) + 1
        notes.append(f"{f.get('a_sheet')}: " + ", ".join(f"{k} {v}" for k, v in sorted(tally.items())))
    for n in notes:
        log.info("glyph pass areas: %s", n)
    return rows, notes


def _layer_kwargs(layer_answers: Optional[Dict[str, str]]) -> Dict[str, Any]:
    """floor_walls' wall_layers / not_wall_layers from a track's answers; nothing when there are none (the call is
    exactly the one made before)."""
    if not layer_answers:
        return {}
    return {"wall_layers": sorted(k for k, v in layer_answers.items() if v == "yes"),
            "not_wall_layers": sorted(k for k, v in layer_answers.items() if v == "no")}


def _set_legend_kwargs(found: Sequence[Any], page: Dict[str, Any]) -> Dict[str, Any]:
    """floor_walls' set_legend for one plan: the thickest wall the set's legend prints for its floor; nothing when the
    set prints none (the call is exactly the one made before)."""
    if not found:
        return {}
    from lib import plan_wall_legend as _wl
    es = [e for e, _p in found]
    t = _wl.thickest_in(es, str(page.get("sheet_title") or ""))
    # every thickness it prints for the floor: what settles a wall drawn as overlapping bands (lib.plan_walls)
    th = _wl.thicknesses_in(es, str(page.get("sheet_title") or ""))
    # every tag it defines for the floor, with its thickness (None where it is open): a SYMBOL layer's diamonds of these
    # tags are the plan's tags where no wall-tag layer draws one, and prove a layer of walls (lib.plan_walls.prove_layers)
    tags = _wl.tags_in(es, str(page.get("sheet_title") or ""))
    return {**({"set_legend": t} if t else {}), **({"legend_thicknesses": th} if th else {}),
            **({"legend_tags": tags} if tags else {})}


def floor_wall_rows(floors: List[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any], *,
                    track: str = "filed", widest_door_in: Optional[float] = None,
                    others: Sequence[Dict[str, Any]] = (),
                    layer_answers: Optional[Dict[str, str]] = None,
                    set_legend: Sequence[Any] = (),
                    failures: Optional[List[dict]] = None) -> "tuple[List[Dict[str, Any]], List[str]]":
    """(wall rows, a line per plan) - lib.plan_walls on every floor's
    architectural plan (its membership map, when the pass built one, gives
    the apartments) and on each of `others` (plans the pairing refused: no
    apartments). Each plan once, and each drawing of a sheet that draws several floors. One plan that fails never sinks the pass: it
    is said, and writes no row."""
    from lib import plan_walls

    rows: List[Dict[str, Any]] = []
    notes: List[str] = []
    seen = set()
    todo = [(f["arch_p"], f.get("space")) for f in floors] + [(p, None) for p in others]
    titles = [p.get("sheet_title") for p, _space in todo]
    failures = [] if failures is None else failures
    results = []

    def failed(page, sheet, e) -> str:
        notes.append(f"{sheet}: walls failed ({type(e).__name__})")
        why = f"{sheet_name(page)}: the walls on this plan could not be read"
        failures.append({"sheet": sheet, "file_name": page.get("file_name"),
                         "page_number": page.get("page_number"), "step": "walls", "why": why,
                         "error": type(e).__name__})
        return why
    for page, space in todo:
        key = (_page_key(page), tuple(page.get("viewport_bbox") or ()))        # (a sheet of two floors is two plans)
        if key in seen:
            continue
        seen.add(key)
        sheet = page.get("sheet_number")
        try:
            pg, legend = open_page(page), _set_legend_kwargs(set_legend, page)
            res = plan_walls.floor_walls(pg, space=space, widest_door_in=widest_door_in, **_layer_kwargs(layer_answers), **legend)
            if not layer_answers:                   # the structure step checks its sheets against these very walls
                from lib import plan_structural
                plan_structural.keep_bodies(pg, legend, res)
        except Exception as e:                      # one plan never sinks the pass
            if isinstance(e, FATAL):
                raise
            log.exception("walls %s failed: %r", sheet, e)
            res = {"refusal": failed(page, sheet, e)}
        results.append((page, sheet, res))
    # a wall the drawing tags on one floor types its identical twin on another (painted sets only)
    painted_pg = [(pg, r) for pg, _s, r in results if any(w.get("proof_by") for w in r.get("walls") or [])]
    painted = [r for _pg, r in painted_pg]
    if len(painted) > 1:
        from lib import plan_walls_ink

        def _floor_words(pg):
            m = re.match(r"^FLOOR_(\d+)$", str(pg.get("level") or ""))
            if not m:
                return str(pg.get("sheet_title") or pg.get("sheet_number") or "") or None
            n = int(m.group(1))
            return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')} floor"
        as_read = [copy.deepcopy({k: r.get(k) for k in r if k != "space"}) for r in painted]
        try:
            # what the legend's look gives is a guess only while no plan of the set tags another type of that look
            painted[0].setdefault("types_taken_back", []).extend(plan_walls_ink.guess_among_the_tagged([r["walls"] for r in painted]))
            plan_walls_ink.infer_across_floors([r["walls"] for r in painted], legends=[r.get("legend") for r in painted],
                                               labels=[_floor_words(pg) for pg, _r in painted_pg])
            plan_walls_ink.infer_by_room([r["walls"] for r in painted])
            for r in painted:
                r.setdefault("types_taken_back", []).extend(plan_walls_ink.enforce_inference_rules(r["walls"], r.get("legend") or {}))
            from lib import plan_walls_unlayered
            for r in painted:
                plan_walls_unlayered.retotal(r)
        except Exception as e:                      # the types taken from another floor are left out: the walls stand as each plan was read
            log.exception("walls: types across floors failed: %r", e)
            notes.append(f"types from another floor failed ({type(e).__name__}): each floor's walls as read")
            for r, was in zip(painted, as_read):
                r.update(was)
    for page, sheet, res in results:
        try:
            got = plan_walls.wall_rows(res, page, track=track, beside=titles)
        except Exception as e:
            log.exception("walls %s failed: %r", sheet, e)
            got = plan_walls.wall_rows({"refusal": failed(page, sheet, e)}, page, track=track, beside=titles)
        rows += got
        kinds: Dict[str, int] = {}
        for r in got:
            k = r["payload"]["kind"] + ("" if r["payload"]["kind"] != plan_walls.WALL else f":{r['status']}")
            kinds[k] = kinds.get(k, 0) + 1
        notes.append(f"{sheet}: " + (", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) or "no rows"))
    for n in notes:
        log.info("glyph pass walls (%s): %s", track, n)
    return rows, notes


#: A refused plan-only sheet blocks its own family, never another's total:
#: it can carry no mechanical symbol (plan_search._blocking).
ROLE_PLAN_ONLY = "plan_only"


def run_plan_only(name: str, fam: Dict[str, Any], pages: Sequence[Dict[str, Any]],
                  open_page: Callable[[Dict[str, Any]], Any], door: Dict[str, Any], *,
                  progress: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
                  steps_before: int = 0, steps: Optional[int] = None):
    """(rows, summary) for one plan-only family (lib.plan_only, ruling
    2026-10-26) on every plan of it among `pages`.

    AT SHEET SCOPE: the labels its tags snap to are located on the plan and
    the symbol beside each is found, as a mechanical sheet's are
    (plan_takeoff.run_takeoff with no architectural page); nothing is placed.
    The plain sweep comes first - on a rotated page it is the frame check
    (plan_takeoff.sweep) - then the INK-ONLY sweep (plan_takeoff.ink_only:
    the SLOPE DN arrows crossing both RD-1 labels on P-206.00 are a lighter
    pen). A label counts when either sweep reads it EXACTLY
    (plan_only.exact_label_reads), and the symbol beside it is never drawn
    in the lighter pen. Neither sweep joins the mechanical sweeps the
    set-health read scans: that read is of mechanical plans."""
    from lib import plan_only as _po
    from lib.plan_pass_progress import tell
    from lib.plan_sheet import load_sheet
    from lib.plan_takeoff import located_labels, run_takeoff, sweep

    rows: List[Dict[str, Any]] = []
    note: Dict[str, Any] = {"plans": [], "named_by": fam.get("named_by"),
                            "tags": fam.get("tags"), "located": {}}
    for p in pages:
        if not _po.is_family_plan(p, name):
            continue
        sheet = p.get("sheet_number")
        note["plans"].append(sheet)
        tell(progress, "sheet", stage=ROLE_PLAN_ONLY, sheet=f"{sheet} ({name})",
             i=steps_before + len(note["plans"]), n=steps, sweep="read")
        lab = _po.label([sheet])
        key = f"plan-only|{sheet}|{name}"
        n = None
        try:
            pg = open_page(p)
            segs = load_sheet(pg)["segs"]
            plain = sweep(pg, segs)                 # and, on a rotated page, its frame
            ink = sweep(pg, segs, ink_below=_po.INK_BELOW)
            reads = _po.exact_label_reads(plain + ink, fam["tags"])
            n = len(located_labels(reads, fam["tags"], {}))
            res = run_takeoff(None, pg, fam["tags"], {}, [], door.get("inches"), reads=reads,
                              unplaced_reason=f"refused: plan-only family, {lab}: "
                                              f"counted at sheet scope, not placed",
                              ink_below=_po.INK_BELOW)
        except Exception as e:                      # one plan never sinks the pass
            log.exception("glyph pass %s failed: %r", key, e)
            res = {"refused": f"plan-only takeoff failed: {type(e).__name__}: {str(e)[:160]}"}
        got = emit.glyph_rows(res, mech=p, arch=None, family=name, pass_key=key,
                              units=SHEET_SCOPE_UNITS, widest_door=door, mech_count=n)
        for r in got:
            pl = r.setdefault("payload", {})
            if r.get("glyph_status") == "unsupported_unit":
                pl["role"] = ROLE_PLAN_ONLY
            pl["plan_only"] = {"label": lab, "named_by": fam.get("named_by"),
                               "tag_words": fam.get("tag_words"),
                               "printed": fam.get("printed")}
        rows += got
        note["located"][str(sheet)] = res.get("labels_by_tag") or res.get("refused")
    return rows, note


def seed_from_stairs(floors: List[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any],
                     door_in, failures: Optional[List[dict]] = None) -> List[str]:
    """A STAIR CARRIES ITS UNIT TO THE LEVEL IT REACHES (rule (b), rulings
    2026-10-11; plan_derive). For every unit holding exactly one stair label,
    the plan that stair reaches - the next in the series, confirmed against
    the title ordinals where both print one - is seeded with the unit at the
    stair's registered position, IF that plan names no units of its own and
    the two register. Its membership map is then built from the seeds as if
    they were printed tags. Both sheets' rows record the link: the source's
    stair evidence gains "reaches <sheet>", and the seeded unit's evidence
    is "seeded from <sheet>: ..." - which the gate needs to sum a duplex.

    Each seeded region's area is reported beside the unit's NET on its own
    floor (informational, as the existing ratios are); a seeded region is
    otherwise checked only by render.

    A plan that DOES name its own units is linked, not seeded (ruling
    2026-10-24): see link_refusal. Every stair between two sheets for one
    unit must pass, or there is no link - one end refusing is a
    contradiction, never outvoted by the other. Returns a line per
    decision."""
    from lib.plan_sheet import register
    from lib.plan_space import build_space

    notes: List[str] = []
    plans = [f["arch_p"] for f in floors]
    by_sheet = {f["a_sheet"]: f for f in floors}
    wanted: Dict[str, Dict[str, list]] = {}
    links: Dict[tuple, list] = {}
    regs: Dict[tuple, Dict[str, Any]] = {}

    def reg_of(a, b):
        if (a["a_sheet"], b["a_sheet"]) not in regs:
            regs[(a["a_sheet"], b["a_sheet"])] = plan_align.proven_shift(a["data"], b["data"], census=register, floors=True)
        return regs[(a["a_sheet"], b["a_sheet"])]
    failures = [] if failures is None else failures

    def follow(f):
        for u, labs in (f.get("stairs") or {}).items():
            if not labs:
                continue
            if len(labs) != 1:
                notes.append(f"{f['a_sheet']} {u}: {len(labs)} stair labels in the unit - "
                             f"one stair label or no seeding: not seeded")
                continue
            lab, x, y = labs[0]
            tgt_p, why = derive.stair_target(f["arch_p"], lab, plans)
            if tgt_p is None:
                notes.append(f"{f['a_sheet']} {u}: stair {lab} not followed - {why}")
                continue
            t = by_sheet.get(tgt_p.get("sheet_number"))
            if t is None or "data" not in t:
                notes.append(f"{f['a_sheet']} {u}: {tgt_p.get('sheet_number')} was not read")
                continue
            if (t.get("units") or {}).get("tags") is not None:
                why, lands = link_refusal(f, t, u, lab, x, y, reg_of, open_page)
                links.setdefault((*sorted((f["a_sheet"], t["a_sheet"])), u), []).append(
                    (f, t, lab, x, y, lands, why))
                continue
            reg_ = reg_of(f, t)
            if not reg_["usable"]:
                notes.append(f"{f['a_sheet']} {u}: {f['a_sheet']} -> {t['a_sheet']} does not "
                             f"register ({reg_.get('refused')}) - not seeded")
                continue
            wanted.setdefault(t["a_sheet"], {}).setdefault(u, []).append(
                (x + reg_["dx"], y + reg_["dy"], f, lab, x, y))

    for f in floors:
        try:
            follow(f)
        except Exception as e:
            notes.append(sheet_failed(failures, f["arch_p"], "stairs", e))

    for (_lo, _hi, u), evals in sorted(links.items(), key=lambda kv: kv[0]):
        bad = [(f, t, lab, why) for f, t, lab, _x, _y, _l, why in evals if why]
        if bad:
            for f, t, lab, why in bad:
                notes.append(f"{f['a_sheet']} {u}: {t['a_sheet']} names its own units - "
                             f"not seeded; stair {lab} not linked to its {u}: {why}")
            if len(bad) < len(evals):
                notes.append(f"{_lo} / {_hi} {u}: not linked - every stair between the two "
                             f"sheets must pass, and {len(bad)} of {len(evals)} refused")
            continue
        for f, t, lab, x, y, (lx, ly), _w in evals:
            key = f"stair label {lab} at ({round(x)}, {round(y)})"
            ml = f["units"]["multi_level"]
            ml[u] = [e + f" reaches {t['a_sheet']}" if e == key else e for e in ml.get(u, [])]
            t["units"].setdefault("multi_level", {}).setdefault(u, []).append(
                f"linked from {f['a_sheet']}: {key}")
            f["units"].setdefault("linked", {}).setdefault(u, []).append(
                {"to": t["a_sheet"], "stair": lab, "at": [round(x, 1), round(y, 1)],
                 "lands": [round(lx, 1), round(ly, 1)]})
            notes.append(f"{f['a_sheet']} {u}: linked to {t['a_sheet']}'s own {u} - stair "
                         f"{lab} at ({round(x)}, {round(y)}) lands at ({round(lx)}, "
                         f"{round(ly)}), inside it")

    for tgt, by_unit in wanted.items():
        t = by_sheet[tgt]
        one = {}
        for u, cands in sorted(by_unit.items()):
            if len(cands) != 1:
                notes.append(f"{tgt} {u}: seeded by {len(cands)} stairs - not seeded")
            else:
                one[u] = cands[0]
        if not one:
            continue
        tags = sorted(one)
        data = dict(t["data"], words=list(t["data"]["words"])
                    + [(u, sx, sy) for u, (sx, sy, *_r) in one.items()])
        try:
            space = build_space(open_page(t["arch_p"]), tags, door_in, data)
        except Exception as e:
            notes.append(sheet_failed(failures, t["arch_p"], "stairs", e))
            continue
        seeded: Dict[str, Any] = {}
        multi: Dict[str, List[str]] = {}
        for u, (sx, sy, src, lab, x, y) in one.items():
            area = (space.get("ratio") or {}).get(u, (None, None))[0]
            net = ((src.get("space") or {}).get("net") or {}).get(u)
            seeded[u] = {"from": src["a_sheet"], "stair": [round(x, 1), round(y, 1)],
                         "at": [round(sx, 1), round(sy, 1)],
                         "area_sf": None if area is None else round(area),
                         "net_sf_on_own_floor": net, "net_on": src["a_sheet"],
                         "ratio": (round(area / net, 2) if area and net else None)}
            multi[u] = [f"seeded from {src['a_sheet']}: stair label {lab} at "
                        f"({round(x)}, {round(y)})"]
            key = f"stair label {lab} at ({round(x)}, {round(y)})"
            ml = src["units"]["multi_level"]
            ml[u] = [e + f" reaches {tgt}" if e == key else e for e in ml.get(u, [])]
            notes.append(f"{tgt} {u}: seeded from {src['a_sheet']}'s stair {lab} at "
                         f"({round(x)}, {round(y)}); region {seeded[u]['area_sf']} sf "
                         f"(the unit's NET on {src['a_sheet']}: {net} sf"
                         f"{'' if seeded[u]['ratio'] is None else ', ratio ' + str(seeded[u]['ratio'])})"
                         " - informational")
        t["data"], t["space"] = data, space
        t["units"] = {"tags": tags, "method": "stair_seeded", "zero_units": False,
                      "why": None, "multi_level": multi, "seeded": seeded}
    for n in notes:
        log.info("glyph pass stair seeding: %s", n)
    return notes


def assign_voids(floors: List[Dict[str, Any]], failures: Optional[List[dict]] = None) -> List[str]:
    """A MARKED OPEN-TO-BELOW VOID JOINS THE UNIT BENEATH IT (ruling
    2026-10-24, lib.plan_voids). For every region of a floor's room map that
    no unit holds and that is marked open to below, the floor beneath - the
    next plan down the series, confirmed by the title ordinals as a stair's
    target is (plan_derive.stair_target) - must register usably, and of the
    region's cells carried onto it, those that land in a unit must all land
    in EXACTLY ONE. Cells over a wall or over space no unit holds are not a
    second unit: on the filed A-103.00 each bay's edge overhangs 4A's own
    bedroom closet by 14-16 of its ~4,000 cells - a closet whose bifold door
    the room map does not read as a doorway, so no unit holds it. That unit's
    region on THIS sheet then takes the void, so a symbol on its walls is
    that unit's.

    The unit must be one this sheet names: a void over a unit this sheet does
    not list would place a symbol in an apartment on a floor the apartment's
    other rows never reach, and its whole-apartment count would miss it.
    Returns a line per decision."""
    from lib.plan_sheet import register
    from lib import plan_voids as V

    notes: List[str] = []
    plans = [f["arch_p"] for f in floors]
    by_sheet = {f["a_sheet"]: f for f in floors}
    failures = [] if failures is None else failures

    def one_floor(f):
        sp = f.get("space")
        if not sp or (f.get("units") or {}).get("tags") is None:
            return
        found, why = V.marked_voids(sp, f["data"])
        notes.extend(f"{f['a_sheet']} {w}" for w in why)
        if not found:
            return
        tgt, why_t = derive.stair_target(f["arch_p"], "DN", plans)
        g = by_sheet.get((tgt or {}).get("sheet_number"))
        if g is None or not g.get("space"):
            notes.extend([f"{f['a_sheet']} void at {v['box'][:2]}: no floor below to read - "
                      f"{why_t or 'it was not read'} - not assigned" for v in found])
            return
        reg_ = plan_align.proven_shift(f["data"], g["data"], census=register, floors=True)
        if not reg_["usable"]:
            notes.extend([f"{f['a_sheet']} void at {v['box'][:2]}: {f['a_sheet']} -> {g['a_sheet']} "
                      f"does not register ({reg_.get('refused')}) - not assigned" for v in found])
            return
        lab = sp["closed_lab"]
        for v in found:
            hits, wall = V.beneath(lab, v["room"], sp["lo"], sp["cell_pt"], g["space"],
                                   reg_["dx"], reg_["dy"])
            units = sorted(u for u in hits if u)
            where = f"{f['a_sheet']} void at ({round(v['box'][0])}, {round(v['box'][1])})"
            if len(units) != 1:
                notes.append(f"{where}: beneath it on {g['a_sheet']} lie "
                             f"{', '.join(units) or 'no unit'} - exactly one unit or not assigned")
                continue
            (u,) = units
            if u not in (sp.get("units") or {}):
                notes.append(f"{where}: over {u} on {g['a_sheet']}, but {f['a_sheet']} names "
                             f"no {u} - not assigned")
                continue
            sp["units"][u] = sp["units"][u] | (lab == v["room"])
            share = round(100 * hits[u] / (sum(hits.values()) + wall))
            f["units"].setdefault("voids", {}).setdefault(u, []).append(
                {"box": v["box"], "marked_by": v["how"], "below": g["a_sheet"],
                 "beneath_pct": share})
            notes.append(f"{where}: marked open to below ({'an X on its BELOW layer' if v['how'] == 'x' else repr(v.get('mark'))}), "
                         f"over {u} on {g['a_sheet']} ({share}% of its cells; the rest over wall or space "
                         f"no unit holds) - joins {u}")

    for f in floors:
        try:
            one_floor(f)
        except Exception as e:
            notes.append(sheet_failed(failures, f["arch_p"], "voids", e))
    for n in notes:
        log.info("glyph pass voids: %s", n)
    return notes


def _level_words(f: Dict[str, Any], u: str) -> List[str]:
    """The LOWER / UPPER words printed inside unit u on floor f."""
    out = []
    for e in ((f.get("units") or {}).get("multi_level") or {}).get(u) or []:
        if e.startswith("level word "):
            w = e.split()[2]
            if w in ("LOWER", "UPPER"):
                out.append(w)
    return out


def mech_scale(f: Dict[str, Any], open_page, scale_sheets: Dict[Any, Any]) -> Dict[str, Any]:
    """The floor's mechanical plan's scale: its own where its drawing
    verifies, else BORROWED from the floor's architectural plan - only when
    their registration is usable by the one offset rule
    (plan_sheet.register_offset, ruling 63; its margin is recorded) and the
    architectural viewport verified on its own dimensions (plan_scale.borrow,
    ruling 5). A position no second reading proves lends no scale.
    The result names the lender and the registration's evidence, or why
    there is no scale. Recorded in the pass summary ("mech_scales"); a read
    that fails is said there and never sinks the pass."""
    from lib import plan_scale as ps
    from lib.plan_sheet import load_sheet, matched_anchors, register_offset
    a_sheet, m_sheet = f.get("a_sheet"), f.get("m_sheet")
    try:
        mech = f.get("mech_data") or _mech_sheet(f, open_page, load_sheet)
        reg_ = plan_align.proven_shift(f["data"], mech, census=register_offset, traces=True)
        if not reg_.get("usable"):          # refused before any sheet is read
            _v, res = ps.borrow(m_sheet, None, a_sheet, None, reg_, (), ())
        else:
            if "scale_sheet" not in f:
                f["scale_sheet"] = ps.read_sheet(open_page(f["arch_p"]))
            mech_p = f["mech_p"]
            k = mech_p.get("page_id") or (mech_p.get("file_id"), mech_p.get("page_number"))
            if k not in scale_sheets:
                scale_sheets[k] = ps.read_sheet(open_page(mech_p))
            a_pts, m_pts = matched_anchors(f["data"], mech, reg_)
            _v, res = ps.borrow(m_sheet, scale_sheets[k], a_sheet, f["scale_sheet"], reg_,
                                a_pts, m_pts)
    except Exception as e:                          # one floor never sinks the pass
        log.exception("mechanical scale %s / %s failed: %r", m_sheet, a_sheet, e)
        res = {"sheet": m_sheet, "status": "refused", "pt_per_in": None,
               "from": {"sheet": a_sheet, "viewport": None},
               "why": f"scale read failed: {type(e).__name__}"}
    log.info("glyph pass mechanical scale: %s %s%s", m_sheet, res["status"],
             f" from {a_sheet}" if res["status"] == "borrowed" else
             (f" - {res.get('why')}" if res.get("why") else ""))
    return res


def _mech_sheet(f: Dict[str, Any], open_page, load_sheet) -> Dict[str, Any]:
    pg = open_page(f["mech_p"])
    return plan_align.describe(load_sheet(pg), pg, f["mech_p"])


def _partner_registration(f: Dict[str, Any], open_page) -> Dict[str, Any]:
    """The floor's architectural sheet registered to its mechanical partner,
    read once; the partner sheet is kept for the placement that follows."""
    if "partner_reg" not in f:
        from lib.plan_sheet import load_sheet, register
        f["mech_data"] = _mech_sheet(f, open_page, load_sheet)
        f["partner_reg"] = plan_align.proven_shift(f["data"], f["mech_data"], census=register, traces=True)
    return f["partner_reg"]


def link_refusal(src: Dict[str, Any], tgt: Dict[str, Any], u: str, lab: str,
                 x: float, y: float, reg_of, open_page):
    """(None, (lx, ly)) when the stair labelled `lab` at (x, y) in unit u on
    `src` links u to the unit tagged u on `tgt` - else (why not, None).

    A STAIR LINKS ITS UNIT TO THE SAME UNIT ON A PLAN THAT NAMES IT (ruling
    2026-10-24). The filed mezzanine A-104.00 (AR 3.28.25) prints 4A-4D
    itself, so it is not seeded, and the whole-apartment count refused. The
    stair now links u to the unit tagged u there only if ALL hold:
      1. the target is the plan the stair reaches by the seeding rule (series
         + title ordinals; the caller's plan_derive.stair_target);
      2. exactly one unit is tagged u on the target - u has a region there,
         nothing refused or incomplete, and no label u lies in another unit;
      3. registration is usable on both sheets: source -> target (which
         carries the landing point), and each sheet to its mechanical partner;
      4. the stair's registered landing point falls inside u's region there;
      5. any LOWER / UPPER words agree: the lower level's unit says LOWER or
         nothing, the upper's UPPER or nothing (UP from the source makes the
         source the lower level, DN the upper). A contradiction refuses.
    Measured 2026-10-24 on the filed set: all four of 4A-4D pass every
    condition, from both ends (A-103's UP and A-104's DN); the landings sit
    30 pt (4A, 4B) and 15 pt (4C, 4D) inside the unit's wall by the public
    stair core, by render."""
    t_sheet = tgt["a_sheet"]
    tsp, member = tgt.get("space") or {}, tgt.get("member")
    if u not in ((tgt.get("units") or {}).get("tags") or []):
        return f"{t_sheet} names no unit {u}", None
    held = {t for r in tsp.get("refused") or []
            if isinstance(r, (list, tuple)) and len(r) > 1 for t in r[1]}
    if (u not in (tsp.get("units") or {}) or u in (tsp.get("incomplete") or {})
            or u in held or member is None):
        return f"{u} has no region of its own on {t_sheet}", None
    elsewhere = sorted({member.at(wx, wy) for w, wx, wy in tgt["data"].get("words") or []
                        if w == u} - {u, ""})
    if elsewhere:
        return (f"{t_sheet} prints {u} in more than one unit "
                f"({', '.join([u] + elsewhere)})"), None
    lower, upper = (src, tgt) if lab.upper() == "UP" else (tgt, src)
    for f, want in ((lower, "LOWER"), (upper, "UPPER")):
        bad = [w for w in _level_words(f, u) if w != want]
        if bad:
            return (f"{f['a_sheet']} calls {u} {bad[0]}, but the stair makes it the "
                    f"{want.lower()} level"), None
    reg_ = reg_of(src, tgt)
    if not reg_["usable"]:
        return (f"{src['a_sheet']} -> {t_sheet} does not register "
                f"({reg_.get('refused')})"), None
    for f in (src, tgt):
        pr = _partner_registration(f, open_page)
        if not pr.get("usable"):
            return (f"{f['a_sheet']} -> {f.get('m_sheet')} does not register "
                    f"({pr.get('refused')})"), None
    lx, ly = x + reg_["dx"], y + reg_["dy"]
    at = member.at(lx, ly)
    if at != u:
        return (f"the stair lands at ({round(lx)}, {round(ly)}) on {t_sheet}, in "
                f"{at or 'no unit'}, not {u}"), None
    return None, (lx, ly)
