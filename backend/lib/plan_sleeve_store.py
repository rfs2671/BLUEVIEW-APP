"""THE SLEEVE DRAWING BETWEEN THE READING AND THE SCREEN: what a reading keeps, where it is worked out, and what the screen is given.

THE READING (`make`) opens the sheets once and keeps, for each set of drawings, everything a drawing is made of: the rows it was made from, the grid lines,
notes and scales read from the sheets, and the lines that lie under the sleeves. After that no drawing is opened: a floor is built from the kept rows in a
second or two, again whenever a person picks a rule or answers a question (`floors`).

A PERSON'S RULE AND ANSWERS are in a document of their own (ANSWERS) with who and when: a new reading replaces the first collection and never those.

THE JOB'S OWN SLEEVE SHEET is kept apart from the rest, and is laid beside a floor only after that floor is made: nothing of the drawing comes from it.

Pure but for `make`, which runs in a process of its own at a lower priority, as the clash comparison does (lib.plan_clash_run)."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import pickle
import time
import zlib
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

COLLECTION = "plan_sleeve_drawings"
ANSWERS = "plan_sleeve_answers"
R_INPUT, R_UNDER, R_BESIDE, R_FAILED = "sleeve_input", "sleeve_underlay", "sleeve_beside", "sleeve_failed"
#: the numbers the holes were given, one document a set of drawings: a new reading never deletes it (lib.plan_sleeve_numbers)
R_NUMBERS = "sleeve_numbers"
VERSION = 2
#: said on the sleeve screen of a job whose drawings were read by an app that read less of them
READ_AGAIN = "The app reads more pipe sizes now. Read the drawings again to get them."
#: no measured set took a quarter of this
CEILING_S = 1800.0
#: the ducts and sprinkler pipes of the 3D view, read after it: the longest one sheet may take, all of them, and how long past that a process without news is
#: waited for
SHEET_S, LINES_S, GRACE_S = 120.0, 600.0, 60.0
#: and one sheet of notes, for the legend
LEGEND_S = 30.0
TOO_DENSE = "this sheet is too dense to read"
NO_TIME = "the time given to the ducts and sprinkler pipes was used up by the sheets before it"
#: a document may hold 16 MB
MOST_BYTES = 15_000_000
#: how much larger than the pipe a hole may be asked to be (inches)
LEAST_ADD, MOST_ADD = 0.5, 6.0


# ── kept small ─────────────────────────────────────────────────────────────

def _plain(v: Any) -> Any:
    import datetime
    if isinstance(v, datetime.datetime):
        return v.isoformat()
    if hasattr(v, "tolist"):
        return v.tolist()
    if isinstance(v, (set, frozenset)):
        return sorted(v)
    return str(v)


def pack(v: Any) -> bytes:
    return zlib.compress(json.dumps(v, default=_plain, separators=(",", ":")).encode("utf-8"), 6)


def unpack(b: bytes) -> Any:
    return json.loads(zlib.decompress(bytes(b)).decode("utf-8"))


# ── the reading ────────────────────────────────────────────────────────────

def job_of(by_track: Sequence[Tuple[str, List[dict]]], stacks: Sequence[dict], structure: Sequence[dict], sleeve_read: Optional[dict],
           split: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """What the reading hands over: {"tracks": [{track, plumbing, structure, holes}], "pages"}. The rows of the job's own sleeve sheets go
    into `holes` and nowhere else; not even a scale read beside them is handed on. `lines_only`: the sets without plumbing that have a mechanical or a
    sprinkler plan. Nothing of them is drawn or asked on the sleeve screen: they are read for the 3D view's ducts and sprinkler pipes alone.

    `split`: the sheets that draw the plans of several floors, as the plans they draw (lib.plan_sheet_split): {"pieces", "rows", "again"}. Each plan takes its
    sheet's place, and the rows read of it that of the sheet's; "whole" keeps the sheets themselves for the 3D view, which tells their plans apart by itself."""
    from lib.plan_sleeve_places import of_a_sleeve_sheet
    from lib import plan_floor_names as FN
    from lib.plan_floors_by_the_set import spelled_for
    from lib import plan_sheet_kind as K, plan_sleeve_ducts as DU
    whole: Dict[str, dict] = {}
    if split and split["pieces"]:
        from lib import plan_sheet_split as SP
        whole = {str(p.get("page_id")): p for _t, ps in by_track for p in ps if str(p.get("page_id")) in split["pieces"]}
        by_track, before = SP.with_pieces(by_track, split["pieces"]), [r for r in stacks if str(r.get("plumbing_page_id")) in split["again"]]
        stacks = [r for r in stacks if str(r.get("plumbing_page_id")) not in split["again"]] + list(split["rows"])
    out, lines_only, spelled = [], [], spelled_for(by_track)
    for track, pages in by_track:
        plumbing = [r for r in stacks if (r.get("track") or "filed") == track and not of_a_sleeve_sheet(r)]
        # the stack step writes one row of the whole job, or of its failure, whether or not there is a pipe (lib.plan_stacks.crosscheck_row, unavailable)
        if all(r.get("record_type") in ("stack_crosscheck", "stack_pass") for r in plumbing) and not any(K.is_discipline(p, "P") for p in pages):
            plumbing = []
        if not plumbing and not DU.trade_sheets(spelled[track]):
            continue
        framing = [r for r in structure if (r.get("track") or "filed") == track]
        used = {str(p.get("page_id")) for p in pages} | {str(r.get("plumbing_page_id")) for r in plumbing} | {str((r.get("s_sheet") or {}).get("page_id")) for r in framing}
        # another set's sheet is titled as this set names its floors, and what each floor's sheets print goes along with it
        (out if plumbing else lines_only).append({"track": track, "page_ids": [str(p.get("page_id")) for p in pages], "plumbing": plumbing, "structure": framing,
                    "titles": {str(p.get("page_id")): p.get("sheet_title") for p in spelled[track]}, "floor_names": FN.of_pages(p for p in spelled[track] if str(p.get("page_id")) in used),
                    "holes": [r for r in (sleeve_read or {}).get("sleeves") or () if (r.get("track") or "filed") == track],
                    **({"as_sheets": {"rows": [r for r in before if (r.get("track") or "filed") == track and not of_a_sleeve_sheet(r)], "of": sorted(split["again"])}} if whole else {})})
    each: Dict[str, dict] = {}
    for p in (p for _t, ps in by_track for p in ps):
        each.setdefault(str(p.get("page_id")), p)                 # a sheet that two sets share stands in both of them, and is one sheet of the job
    return {"tracks": out, "pages": list(each.values()), **({"lines_only": lines_only} if lines_only else {}), **({"whole": whole} if whole else {})}


def _read_set(t: Dict[str, Any], job: Dict[str, Any], open_page: Callable[[dict], Any], progress=None) -> Tuple[Dict[str, Any], List[dict]]:
    """What is read of one set's sheets, and the set's own pages."""
    from lib import plan_sleeve_ducts as DU, plan_sleeve_places as P
    mine = set(t.get("page_ids") or (str(p.get("page_id")) for p in job["pages"]))            # another set's grid sheet or mechanical plan is not this set's
    named = t.get("titles") or {}
    pages = [dict(p, sheet_title=named[str(p.get("page_id"))]) if named.get(str(p.get("page_id")), p.get("sheet_title")) != p.get("sheet_title") else p for p in job["pages"]]
    got = P.read_sheets(plumbing=t["plumbing"], structure=t["structure"], scales={}, pages=pages, open_page=open_page, progress=progress, mine=mine)
    got["shifts"] = [[a, b, v] for (a, b), v in got["shifts"].items()]
    held = {"plumbing": t["plumbing"], "structure": t["structure"], **got}
    if t.get("floor_names"):
        held["floor_names"] = t["floor_names"]
    two = {str(p["page_id"]): p["piece"]["note"] for p in pages if str(p.get("page_id")) in mine and (p.get("piece") or {}).get("note")}
    if two:
        held["two_titles"] = two
    own = [p for p in pages if str(p.get("page_id")) in mine]
    held["trades"] = DU.read_sheets(held, own, open_page, progress)
    return held, own


def _sheets(own: Sequence[dict], whole: Dict[str, dict]) -> List[dict]:
    """The sheets themselves, each once, where some were read plan by plan."""
    from lib.plan_sheet_split import real
    return list({real(p.get("page_id")): whole.get(real(p.get("page_id")), p) for p in own}.values())


def _for_the_lines(t: Dict[str, Any], held: Dict[str, Any], own: List[dict], whole: Dict[str, dict], open_page: Callable[[dict], Any]) -> Dict[str, Any]:
    """What `sideways` is given of a set. It tells the plans of a sheet apart by itself (lib.plan_run_plans): a sheet that was read here plan by plan is given to it as the
    one sheet it is, under the id of its page."""
    from lib import plan_sheet_split as SP, plan_sleeve_ducts as DU
    if not any(SP.is_piece(p) for p in own):
        return {"track": t["track"], "held": dict(held), "pages": own}
    pages = _sheets(own, whole)
    got = SP.whole({k: v for k, v in held.items() if k not in ("trades", "plumbing")})
    # one sheet's plans lie on several architect's plans, and the lines ask which page is a floor's: they get the rows of the sheet itself, as a job without this split
    got["plumbing"] = [r for r in held["plumbing"] if SP.real(r.get("plumbing_page_id")) not in t["as_sheets"]["of"]] + list(t["as_sheets"]["rows"])
    got["titles"] = {**(got.get("titles") or {}), **{k: p.get("sheet_title") or "" for k, p in ((str(p.get("page_id")), p) for p in pages) if k in whole}}
    said: Dict[str, set] = {}
    for k, v in (held.get("scales") or {}).items():
        said.setdefault(SP.real(k), set()).add(v)
    got["scales"] = {k: v for k, v in got["scales"].items() if len(said.get(k) or ()) < 2}        # its plans are drawn to two scales: none is the sheet's
    mine = [s for s in held["trades"]["sheets"] if SP.real(s["page_id"]) == str(s["page_id"])]
    once = [p for p in pages if str(p.get("page_id")) in {SP.real(s["page_id"]) for s in held["trades"]["sheets"]} - {str(s["page_id"]) for s in mine}]
    again = DU.read_sheets(got, once, open_page)["sheets"] if once else []
    at = {str(p.get("page_id")): i for i, p in enumerate(pages)}
    got["trades"] = dict(held["trades"], sheets=sorted(mine + again, key=lambda s: at.get(str(s["page_id"]), len(at))))
    return {"track": t["track"], "held": got, "pages": pages}


def _nothing_read(t: Dict[str, Any], job: Dict[str, Any]) -> Dict[str, Any]:
    """What `sideways` is given of a set of `lines_only` until it is read, and when it cannot be: each of its sheets says that it was not."""
    from lib import plan_sleeve_ducts as DU
    named, mine = t["titles"], set(t["page_ids"])
    own = _sheets([dict(p, sheet_title=named.get(str(p.get("page_id")))) for p in job["pages"] if str(p.get("page_id")) in mine], job.get("whole") or {})
    sheets = [{**{k: s[k] for k in ("page_id", "sheet", "title", "trade", "floors")}, "regs": {}, "marks": [], "lost": [], "boxes": [], "rings": [], "joined": [], "plans": [],
               "why_not": "the sheet could not be read", "file_name": s["ref"].get("file_name"), "page_number": s["ref"].get("page_number")} for s in DU.trade_sheets(own)]
    return {"track": t["track"], "held": {"plumbing": [], "structure": [], "scales": {}, "trades": {"sheets": sheets}}, "pages": own}


def _without_plumbing(job: Dict[str, Any], open_page: Callable[[dict], Any]) -> List[dict]:
    """The sets of `lines_only`, for `sideways`: read as any set is, so a plan's scale and its place on the architect's plan are proven as they are beside the pipes."""
    from lib.plan_sheet_split import opener
    out, open_page = [], opener(open_page, job["pages"])
    for t in job.get("lines_only") or ():
        try:
            held, own = _read_set(t, job, open_page)
            out.append(_for_the_lines(t, held, own, job.get("whole") or {}, open_page))
        except Exception as e:
            logger.exception("the mechanical and sprinkler plans of %s were not read: %r", t["track"], e)
            out.append(_nothing_read(t, job))
    return out


def read(job: Dict[str, Any], open_page: Callable[[dict], Any], progress=None, after: Optional[List[dict]] = None) -> List[Dict[str, Any]]:
    """The documents of one reading: for each set an input, its underlays, and the job's own sleeve sheet when there is one.

    `after` is filled with what `sideways` reads the ducts and sprinkler pipes of the 3D view from, once these documents are made: [{"track", "held", "pages"}]."""
    from lib import plan_electric_sheets as ES, plan_sleeve_added as AD, plan_sleeve_under as U
    from lib.plan_sheet_split import opener
    from lib.plan_sleeve_sheet import walls_unread
    refs, open_page = {str(p.get("page_id")): p for p in job["pages"]}, opener(open_page, job["pages"])
    out: List[Dict[str, Any]] = []
    for t in job["tracks"]:
        held, own = _read_set(t, job, open_page, progress)
        if after is not None:
            after.append(_for_the_lines(t, held, own, job.get("whole") or {}, open_page))
        docs = floors(held)
        if not docs and not held.get("unnamed"):         # with plumbing plans whose titles name no floor the screen says which
            continue
        held["electric_sheets"] = ES.of_pages(job["pages"])     # of the whole job: what stands in another set is no "no electrical drawing"
        held["shafts"] = {}
        held["electric_rooms"] = AD.read_rooms(docs, open_page, held["shafts"])
        out.append({"record_type": R_INPUT, "track": t["track"], "version": VERSION, "data": pack(held), **({"floor_names": t["floor_names"]} if t.get("floor_names") else {})})
        if len(out[-1]["data"]) > MOST_BYTES:            # said as a failure, never as "nothing to draw"
            raise ValueError("what the sleeve drawing is made from is too large to keep")
        want: Dict[str, Dict[str, dict]] = {"plumbing": {}, "framing": {}}
        for d in docs:
            for s in d["sheets_used"]:
                if s["lineup"].get("usable") and s.get("page_id"):
                    want[s["role"]][str(s["page_id"])] = refs.get(str(s["page_id"])) or dict(s, page_id=str(s["page_id"]))
            if d["frame"].get("ppi") and not any(s["role"] == "plumbing" and s["lineup"].get("usable") for s in d["sheets_used"]):
                for s in backgrounds(d):                 # no plumbing sheet to show the rooms: the duct or sprinkler plan draws them too
                    if refs.get(str(s["page_id"])):
                        want["plumbing"][str(s["page_id"])] = refs[str(s["page_id"])]
        plans = {p: refs[p] for p in dict.fromkeys(str(d["frame"].get("a_page_id")) for d in docs if d["frame"].get("ppi") and walls_unread(d)) if p in refs and not any(p in w for w in want.values())}
        for pid, data in U.read(list(want["plumbing"].values()), list(want["framing"].values()), open_page, progress, list(plans.values())).items():
            if len(data) <= MOST_BYTES:
                out.append({"record_type": R_UNDER, "track": t["track"], "page_id": pid, "data": data})
        if t["holes"]:
            out.append({"record_type": R_BESIDE, "track": t["track"], "data": pack(t["holes"])})
    return [d for d in out if len(d["data"]) <= MOST_BYTES]


class _Kept:
    """What was read of each sheet, in the reading's own folder: a process that is stopped at one sheet loses that sheet alone."""

    def __init__(self, folder: str):
        self.at = lambda key: os.path.join(folder, f"line_{key[0]}_{key[1]}")

    def start(self, key: Tuple[int, Any]) -> None:
        open(self.at(key) + ".begun", "wb").close()

    def begun(self, key) -> bool:
        return os.path.exists(self.at(key) + ".begun")

    def put(self, key, run: Optional[dict]) -> None:
        with open(self.at(key) + ".tmp", "wb") as fh:
            pickle.dump(run, fh, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(self.at(key) + ".tmp", self.at(key) + ".pkl")

    def done(self, key) -> bool:
        return os.path.exists(self.at(key) + ".pkl")

    def get(self, key) -> Optional[dict]:
        with open(self.at(key) + ".pkl", "rb") as fh:
            return pickle.load(fh)


def _not_read(why: str) -> Dict[str, Any]:
    return {"lines": [], "heads": [], "unread": [], "orders": [], "why": why, "failed": True}


def _sheets_of(after: Sequence[dict]) -> List[Tuple[Tuple[int, int], dict]]:
    return [((t, i), sh) for t, s in enumerate(after) for i, sh in enumerate(s["held"]["trades"]["sheets"])]


def sideways(after: Sequence[dict], open_page: Callable[[dict], Any], seconds: float, kept: Optional[_Kept] = None) -> List[dict]:
    """The 3D view's rows of the ducts and sprinkler pipes that run sideways (lib.plan_run_lines), of every set. A sheet that takes longer than SHEET_S, and
    those left when `seconds` are over, have none and say so. `kept`: where what was read of each sheet is laid down, and found again."""
    from lib import plan_run_lines as RL, plan_run_plans as RP, plan_sleeve_ducts as DU
    from lib.plan_run_clock import TooLong, within
    end, out = time.monotonic() + seconds, []
    runs: List[Dict[str, dict]] = [{} for _s in after]
    plans: Dict[int, Any] = {}
    for (t, i), sh in _sheets_of(after):
        if kept and kept.done((t, i)):
            got = kept.get((t, i))
        else:
            if kept:
                kept.start((t, i))
            if t not in plans:
                plans = {t: RP.Plans(after[t]["held"], DU._set_of(after[t]["held"]), after[t]["pages"], open_page)}
            left = end - time.monotonic()
            try:
                if left <= 0:
                    raise TooLong
                with within(min(left, SHEET_S)):
                    got = RP.of_sheet(sh, plans[t])
            except TooLong:
                got = _not_read(TOO_DENSE if left >= SHEET_S else NO_TIME)
                logger.warning("the ducts or sprinkler pipes of %s were not read: %s", sh.get("sheet"), got["why"])
            except Exception as e:
                logger.exception("the ducts or sprinkler pipes of %s were not read: %r", sh.get("sheet"), e)
                got = _not_read(f"its lines could not be read ({type(e).__name__})")
            if kept:
                kept.put((t, i), got)
        if got is not None:
            runs[t][sh["page_id"]] = got
    plans.clear()
    if kept:
        kept.start(ROWS)
    for s, r in zip(after, runs):
        try:
            with within(SHEET_S):
                out += _sideways(s["track"], s["held"], r, s["pages"], open_page)
        except TooLong:
            out += RL.unread(s["track"], s["held"]["trades"]["sheets"])
    return out


#: the step after the last sheet: the rows are made of what was read
ROWS = (0, "rows")


def _sideways(track: str, held: Dict[str, Any], runs: Dict[str, dict], pages: Sequence[dict], open_page) -> List[dict]:
    """One set's rows for the 3D view. When they cannot be made each sheet says so, and the sleeve drawing goes on without them."""
    from lib import plan_run_lines as RL, plan_sleeve_ducts as DU
    from lib.plan_run_clock import TooLong, within
    try:
        each = [r for v in runs.values() for r in ([p["run"] for p in v["plans"] if p["run"]] if v.get("plans") else [v])]
        letters = {t for r in each for q in r["lines"] for t in q.get("letters") or ()}
        legend: Dict[str, str] = {}
        for i, p in enumerate(RL.legend_pages(pages) if letters else ()):
            try:
                pg = open_page(p)
                try:
                    with within(LEGEND_S):
                        legend = {**RL.legend_of(pg, letters, strokes=i == 0), **legend}
                finally:
                    pg.close()
            except (Exception, TooLong) as e:            # the ducts stand without the air they carry
                logger.warning("the legend of the mechanical plans was not read: %r", e)
            if letters <= set(legend):
                break
        page_of = DU._set_of(held).page_of
        return RL.rows(track, held["trades"]["sheets"], runs, page_of, held["scales"], lambda sh, pid: DU.drawn_on(sh, pid, page_of), legend,
                       {str(p.get("page_id")): p for p in pages})
    except Exception as e:
        logger.exception("the sideways ducts and sprinkler pipes were not kept: %r", e)
        return RL.unread(track, held["trades"]["sheets"])


def _opener(job_file: str) -> Tuple[Dict[str, Any], Callable[[dict], Any], set, set]:
    """IN THE PROCESS: the job read back, its pages opened from the files on this disk: (what was handed over, open_page, the pages opened, the files missing)."""
    from lib import plan_page as pp
    with open(job_file, "rb") as fh:
        held = pickle.load(fh)
    for key, words in held["words"]:
        pp._WORDS.put(key, words)
    from lib import plan_clash_run as R
    opened, unfetched, tell = set(), set(), R.tells(held["cache_dir"])

    def open_page(page):
        path = held["paths"].get(str(page.get("file_id")))
        opened.add(str(page.get("page_id")))
        tell(page)
        if not path:
            unfetched.add(str(page.get("file_id")))
            raise FileNotFoundError(f"no file for {page.get('file_name')}")
        return pp.PlanPage(path, int(page["page_number"]), cache_dir=held["cache_dir"])
    return held, open_page, opened, unfetched


def _after_file(job_file: str) -> str:
    return os.path.join(os.path.dirname(job_file), "lines_job.pkl")


def _in_process(job_file: str) -> Dict[str, Any]:
    """IN THE PROCESS: {"docs", "opened", "unfetched"}, as `make` gives them. What the ducts and sprinkler pipes are read from is laid beside the job."""
    held, open_page, opened, unfetched = _opener(job_file)
    after: List[dict] = []
    docs = read(held["job"], open_page, after=after)
    try:
        _lay_after(job_file, after + [_nothing_read(t, held["job"]) for t in held["job"].get("lines_only") or ()])
    except Exception as e:
        logger.warning("the ducts and sprinkler pipes will not be read: %r", e)
    return {"docs": docs, "opened": sorted(opened), "unfetched": sorted(unfetched)}


def _lay_after(job_file: str, after: List[dict]) -> None:
    with open(_after_file(job_file) + ".tmp", "wb") as fh:
        pickle.dump(after, fh, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(_after_file(job_file) + ".tmp", _after_file(job_file))


def _without_plumbing_in_process(job_file: str) -> Dict[str, Any]:
    """IN THE PROCESS, once the documents of the sleeve drawing are with the server: the sets of `lines_only` read, and laid beside the others."""
    held, open_page, opened, unfetched = _opener(job_file)
    more = _without_plumbing(held["job"], open_page)
    _lay_after(job_file, _after(job_file)[:-len(more)] + more)
    return {"opened": sorted(opened), "unfetched": sorted(unfetched)}


def _after(job_file: str) -> List[dict]:
    with open(_after_file(job_file), "rb") as fh:
        return pickle.load(fh)


def _lines_in_process(job_file: str, seconds: float) -> Dict[str, Any]:
    """IN THE PROCESS, once the documents of the sleeve drawing are with the server: {"lines", "opened", "unfetched"}."""
    _held, open_page, opened, unfetched = _opener(job_file)
    rows = sideways(_after(job_file), open_page, seconds, _Kept(os.path.dirname(job_file)))
    return {"lines": rows, "opened": sorted(opened), "unfetched": sorted(unfetched)}


async def _heard(work, folder: str, saw: Optional[Callable[[dict], None]], told: int, quiet_s: float):
    """The answer of `work`, asyncio.TimeoutError when no sheet was begun or finished for `quiet_s`. `saw` hears of each drawing opened after the first `told`."""
    from lib import plan_clash_run as R
    news = lambda: sum(n.startswith("line_") for n in os.listdir(folder))                                         # noqa: E731
    clock = asyncio.get_running_loop().time
    seen, last, done = -1, clock(), set()
    try:
        while not done:
            done, _ = await asyncio.wait({work}, timeout=R.LOOK_S)
            n = await asyncio.to_thread(news)
            if n != seen:
                seen, last = n, clock()
            elif not done and clock() - last > quiet_s:
                raise asyncio.TimeoutError
            for pid in (await asyncio.to_thread(R._told, folder))[told:] if saw is not None else ():
                saw({"page_id": pid})
                told += 1
        return work.result()
    finally:
        if not work.done():
            work.cancel()


async def _sets_without_plumbing(job_file: str, folder: str, pools: List[Any], new_pool: Callable, stop: Callable, saw) -> Dict[str, Any]:
    """`_without_plumbing_in_process` for as long as LINES_S. Never raises: when it does not finish, the sheets of those sets say that they were not read."""
    from lib import plan_clash_run as R
    try:
        told = len(await asyncio.to_thread(R._told, folder))
        return await _heard(asyncio.get_running_loop().run_in_executor(pools[-1], _without_plumbing_in_process, job_file), folder, saw, told, LINES_S)
    except Exception as e:
        logger.warning("the plans of a set without plumbing were not read: %r", e)
        try:
            await stop(pools.pop())
        except Exception as e2:
            logger.warning("the process that read them could not be stopped: %r", e2)
        try:
            pools.append(new_pool())
        except Exception as e2:                     # no process can be made now: `_lines_after` tries once more, and the documents are made
            logger.warning("no new process for the ducts and sprinkler pipes: %r", e2)
        return {}


async def _lines_after(job_file: str, folder: str, pools: List[Any], new_pool: Callable, stop: Callable, saw) -> Dict[str, Any]:
    """`_lines_in_process` for as long as LINES_S. A process that hangs at a sheet, or dies at one, is stopped; a new one goes on with the sheet after it.
    `pools`: the pool in use, the last of them. Never raises: rows that say they were not read stand for what was not."""
    from lib import plan_clash_run as R
    kept, end = _Kept(os.path.dirname(job_file)), time.monotonic() + LINES_S
    try:
        while True:
            told = len(await asyncio.to_thread(R._told, folder))
            if not pools:
                pools.append(new_pool())
            try:
                return await _heard(asyncio.get_running_loop().run_in_executor(pools[-1], _lines_in_process, job_file, end - time.monotonic()), folder, saw, told, SHEET_S + GRACE_S)
            except Exception as e:
                after = await asyncio.to_thread(_after, job_file)
                at = next((k for k, _sh in _sheets_of(after) if kept.begun(k) and not kept.done(k)), None)
                logger.warning("the ducts and sprinkler pipes: the process was stopped at sheet %s: %r", at, e)
                if at is None:
                    raise
                kept.put(at, _not_read(TOO_DENSE if isinstance(e, asyncio.TimeoutError) else "its lines could not be read"))
                await stop(pools.pop())
                pools.append(new_pool())
    except Exception as e:
        logger.exception("the ducts and sprinkler pipes were not read: %r", e)
        try:
            after = await asyncio.to_thread(_after, job_file)
        except Exception:
            after = []
        return {"lines": _all_unread(after), "lines_failed": True}


async def make(job: Dict[str, Any], open_page: Callable[[dict], Any], folder: str, *, look: Callable[[dict], Any],
               make_pool: Optional[Callable] = None, saw: Optional[Callable[[dict], None]] = None) -> Dict[str, Any]:
    """`read`, off the web server's own work: in one process at a lower priority, or in a thread when there is no memory for a second reader.

    {"docs", "lines"} (`read`) and WHICH PAGES IT USED, as the clash comparison says it (lib.plan_clash_run.run): a reading is judged only by those, so the process
    says which it opened ("opened", and "unfetched": the files it wanted and did not get). Handing the files over is no use of a page: `look`
    opens one without counting it. In a thread `open_page` counts them itself. `saw(page)` hears of each drawing as it is opened, wherever the
    drawing is read (the progress bar).

    The ducts and sprinkler pipes of the 3D view ("lines") are read after the documents are made and are here: no sheet, however dense, and no failure of theirs
    costs the sleeve drawing anything. "lines_failed": they could not be read at all.

    A job with no plumbing in any set has no sleeve drawing, and so none that failed: whatever happens, only its lines are not read."""
    if job["tracks"]:
        return await _make(job, open_page, folder, look, make_pool, saw)
    if not job.get("lines_only"):
        return {"docs": [], "lines": []}
    try:
        return await _make(job, open_page, folder, look, make_pool, saw)
    except Exception as e:
        logger.exception("the ducts and sprinkler pipes were not read: %r", e)
        return {"docs": [], "lines": _all_unread([_nothing_read(t, job) for t in job["lines_only"]]), "lines_failed": True}


def _all_unread(after: Sequence[dict]) -> List[dict]:
    from lib import plan_run_lines as RL
    return [r for s in after for r in RL.unread(s["track"], s["held"]["trades"]["sheets"])]


async def _make(job, open_page, folder, look, make_pool, saw) -> Dict[str, Any]:
    from lib import plan_clash_run as R, plan_set_health as H, work_memory
    job_file = None
    if H.room_for_a_reader():
        try:
            job_file = await asyncio.to_thread(R._hand_over, job, look, folder, what="sleeve drawing")
        except Exception as e:
            logger.warning("sleeve drawing: read in the web process, the job could not be handed over: %r", e)
    if job_file is None:
        after: List[dict] = []
        docs = await asyncio.to_thread(read, job, R.seen_by(open_page, saw), None, after)
        try:
            after += await asyncio.to_thread(_without_plumbing, job, R.seen_by(open_page, saw)) if job.get("lines_only") else []
            return {"docs": docs, "lines": await asyncio.to_thread(sideways, after, R.seen_by(open_page, saw), LINES_S)}
        except Exception as e:
            logger.exception("the ducts and sprinkler pipes were not read: %r", e)
            return {"docs": docs, "lines": [], "lines_failed": True}
    pools, fine = [], False
    new_pool = lambda: (make_pool or H._make_pool)(1)                                                             # noqa: E731
    try:
        work_memory.promise("sleeves", H._WORKER_BUDGET_BYTES)
        pools.append(new_pool())
        out = await R.followed(asyncio.get_running_loop().run_in_executor(pools[-1], _in_process, job_file), CEILING_S, folder, saw)
        stop = lambda p: asyncio.to_thread(H._stop_pool, p, False)                                                # noqa: E731
        also = await _sets_without_plumbing(job_file, folder, pools, new_pool, stop, saw) if job.get("lines_only") else {}
        more = await _lines_after(job_file, folder, pools, new_pool, stop, saw)
        fine = not more.get("lines_failed")
        return {**out, **more, **{k: sorted({*out.get(k, ()), *also.get(k, ()), *more.get(k, ())}) for k in ("opened", "unfetched")}}
    except asyncio.TimeoutError:
        raise RuntimeError("the sleeve drawing did not finish in the time it is given")
    finally:
        try:
            for pool in pools:
                await asyncio.to_thread(H._stop_pool, pool, fine)
        except Exception as e:                      # what was read is handed back all the same
            logger.warning("the process of the sleeve drawing could not be stopped: %r", e)
        finally:
            work_memory.give_back("sleeves")


# ── a person's rule and answers ────────────────────────────────────────────

def with_rule(doc: Optional[dict], add_in: Optional[float], by: str, at: str) -> Dict[str, Any]:
    """The answers document with another rule; None goes back to the drawings' own. ValueError says what is wrong in plain words."""
    from lib.plan_sleeve_sizes import SUGGESTED
    d = dict(doc or {})
    rule = None
    if add_in is not None:
        v = float(add_in)
        if not (LEAST_ADD <= v <= MOST_ADD) or abs(v * 4 - round(v * 4)) > 1e-9:
            raise ValueError(f"The hole can be 1/2 inch to {MOST_ADD:g} inches larger than the pipe, in steps of a quarter inch")
        rule = {"add_in": v, "by": by, "at": at, "suggested_by_app": v == SUGGESTED["add_in"]}
    d["history"] = (list(d.get("history") or ()) + [{"what": "rule", "value": add_in, "by": by, "at": at}])[-200:]
    d["rule"], d["changed_at"] = rule, at
    return d


def own_sheets(rows: Sequence[dict]) -> List[Dict[str, Any]]:
    """The job's own sleeve sheets, as the clash check read them (record_type clash_sleeve_sheet): [{"name": the file, "floors": [..]}]."""
    out: Dict[str, List[str]] = {}
    for r in rows:
        name, f = str((r.get("sheet") or {}).get("file_name") or "").strip(), str(r.get("floor") or "")
        if name and f and f not in out.setdefault(name, []):
            out[name].append(f)
    return [{"name": k, "floors": sorted(v, key=lambda f: (not f.isdigit(), int(f) if f.isdigit() else 0, f))} for k, v in sorted(out.items())]


def asked(doc: Optional[dict], own: Sequence[dict] = ()) -> bool:
    """Whether a person asked for the drawing. A rule or an answer from before there was a button is asking too, unless the job has sheets of its own."""
    d = doc or {}
    return bool(d.get("asked_at") or (not own and (d.get("rule") or d.get("answers"))))


def no_rule_said(docs: Sequence[dict]) -> bool:
    """No note of the drawings speaks of the size of the holes, and nobody picked one: only then may the app's own go in with the asking."""
    rule = docs[0]["hole_rule"] if docs else {}
    return bool(docs) and rule.get("source") == "none" and not rule.get("notes")


def with_ask(doc: Optional[dict], by: str, at: str, suggest: bool = False) -> Dict[str, Any]:
    """The answers document of a person who asked for the drawing. `suggest`: no note gives a rule, and the button this person pressed said the size the
    holes get: pipe size + SUGGESTED. A rule somebody picked is never replaced."""
    from lib.plan_sleeve_sizes import SUGGESTED
    d = dict(doc or {})
    if not d.get("asked_at"):
        d.update(asked_at=at, asked_by=by, changed_at=at)
    if suggest and not d.get("rule"):
        d = with_rule(d, SUGGESTED["add_in"], by, at)
    return d


#: a person looked and cannot tell: nothing is drawn or left out for it, the place stays "to confirm", and it is not put again unless asked for
NOT_SURE = "not_sure"


def with_answer(doc: Optional[dict], question: Optional[dict], qid: str, value: Any, by: str, at: str, floor: Any = None, looked: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """The answers document with one question answered, changed, or (None) open again. `question`: as the floor asks it now, None when it is answered already.
    `looked`: of the pipes marked DROP, those whose picture was on the screen. A yes to them all needs every one; what is said of some is not said of one
    that nobody opened: it is not among the places of the answer, and is asked about again."""
    d = dict(doc or {})
    held = {a["id"]: a for a in d.get("answers") or ()}
    old = held.get(qid)
    if question is None and old is None:
        raise ValueError("That question is not asked for this floor any more")
    if value is None:
        held.pop(qid, None)
    else:
        choices = (question or old).get("choices") or []
        if qid.startswith("ends:"):
            ids = [c["id"] for c in choices]
            if isinstance(value, (list, tuple)):
                value = [i for i in ids if i in set(map(str, value))]
                value = "all" if len(value) == len(ids) else value or "none"
            elif str(value).lower() not in ("all", "none"):
                raise ValueError("Pick all of them, none of them, or their numbers")
        elif qid.split(":")[0] == "drops":                          # yes: they all end at their fixtures; else the ones that go through
            if isinstance(value, (list, tuple)):
                value = [i for i in (c["id"] for c in choices) if i in set(map(str, value))]
            if not value or not isinstance(value, list) and str(value).lower() not in ("yes", NOT_SURE):
                raise ValueError("The answer is yes, not sure, or the numbers of the pipes that go through the floor")
        elif str(value).lower() not in ("yes", "no", NOT_SURE):
            raise ValueError("The answer is yes, no or not sure")
        unseen: List[str] = []
        if qid.split(":")[0] == "drops" and looked is not None and value != NOT_SURE:
            ids = [c["id"] for c in choices]
            unseen = [i for i in ids if i not in {*map(str, looked), *(value if isinstance(value, list) else ())}]
            if unseen and not isinstance(value, list):
                raise ValueError(f"{len(ids) - len(unseen)} of {len(ids)} looked at. Look at the others before you say yes to all of them")
        held[qid] = {"id": qid, "value": value if isinstance(value, list) else str(value).lower(), "text": (question or old).get("text"), "choices": choices, "floor": (old or {}).get("floor") if question is None else str(floor), "by": by, "at": at}
        places = (old or {}).get("places") if question is None else question.get("places")
        if (old or {}).get("first_floor"):                          # its id is made of the key the floor had then (lib.plan_floor_names)
            held[qid]["first_floor"] = old["first_floor"]
        if places:                                                  # what the answer is about: a place that comes later is not (lib.plan_sleeve_said)
            held[qid]["places"] = [p for p in places if p.get("id") not in unseen] if unseen else places
        if unseen:
            held[qid]["not_looked_at"] = len(unseen)
        # one look on several floors is answered for each of the floors its question names
        for s in (question or {}).get("same") or () if str(value).lower() in ("yes", "no", NOT_SURE) else ():
            if s["id"] != qid:
                held[s["id"]] = dict(held[qid], id=s["id"], floor=str(s["floor"]), text=s["text"])
        for s in (question or {}).get("same") or ():
            if s["id"] == qid:
                held[qid]["text"] = s["text"]
    d["history"] = (list(d.get("history") or ()) + [{"what": qid, "value": value, "by": by, "at": at}])[-200:]
    d["answers"], d["changed_at"] = list(held.values()), at
    return d


def of_set(person: Optional[dict], track: str) -> Dict[str, Any]:
    """What people said of ONE set of drawings, with the rule for the holes, which is the job's. The filed set and the post-CO set are two drawings: a pipe
    of the one is not a pipe that a person saw on the other. An answer that does not say its set holds for none, and is asked for again."""
    d = dict(person or {})
    d["answers"] = [a for a in d.get("answers") or () if a.get("set") == track]
    if d.get("added"):                                              # the holes people placed (lib.plan_sleeve_added) are of one set too
        n: Dict[str, int] = {}
        for r in d["added"]:
            if r.get("set") != track and not r.get("removed"):
                n[str(r.get("set"))] = n.get(str(r.get("set")), 0) + 1
        d["added"] = [r for r in d["added"] if r.get("set") == track]
        d["added_elsewhere"] = n                                    # how many stand on the others: it is said here
    return d


class TakenError(ValueError):
    """Somebody else answered this first."""


def first_words(held: Optional[dict]) -> str:
    """What the second of two people reads."""
    who = str((held or {}).get("by") or "Somebody else")
    return f"{who} answered this just before you. Look at it, then change it if you need to." if held else "Somebody else just changed this. Look again and answer once more."


def with_answer_of_set(doc: Optional[dict], track: str, question: Optional[dict], qid: str, value: Any, by: str, at: str, floor: Any = None, more: Optional[dict] = None,
                       looked: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """`with_answer` for one set of drawings; what was said of the others stays as it is. `more`: kept with the answer (who by his account, and the mark of what
    the screen showed), so that a second tap is known as one."""
    others = [a for a in (doc or {}).get("answers") or () if a.get("set") != track]
    d = with_answer(of_set(doc, track), question, qid, value, by, at, floor, looked)
    d.pop("added_elsewhere", None)                                  # counted when it is asked for, never kept
    if more:
        mine = {qid, *(s["id"] for s in (question or {}).get("same") or ())}
        d["answers"] = [dict(a, **more) if a["id"] in mine and a.get("at") == at else a for a in d["answers"]]
    d["answers"] = others + [dict(a, set=track) for a in d["answers"]]
    if (doc or {}).get("added"):                                    # of every set, as they were
        d["added"] = list(doc["added"])
    d["history"][-1]["set"] = track
    return d


# ── the floors ─────────────────────────────────────────────────────────────

def floors(held: Dict[str, Any], person: Optional[dict] = None, holes: Optional[Sequence[dict]] = None, given: Optional[Sequence[dict]] = None, electric: Optional[dict] = None, walls: Optional[dict] = None, **base) -> List[Dict[str, Any]]:
    """The `sleeve_floor` documents from what a reading kept and what a person said; then, and only then, the job's own sleeve sheet beside each.
    `given`: the numbers the holes were given before (lib.plan_sleeve_numbers). `electric`: what the job's sheets show of electric today
    (lib.plan_electric_sheets.of_pages); without it what the reading saw. `walls`: {page: the architect's walls} (lib.plan_sleeve_walls.of_pages): shafts, stairs and
    the edge of the building are outlined by them."""
    from lib import plan_sleeve_added as AD, plan_floor_names as FN, plan_sleeve_ducts as DU, plan_sleeve_lacks as LA, plan_sleeve_numbers as NO, plan_sleeve_places as P, plan_sleeve_said as SD, plan_sleeve_shafts as SF
    person = person or {}
    said = {a["id"]: a["value"] for a in person.get("answers") or () if a["value"] != NOT_SURE}
    said[SD.KEY] = SD.records(person)
    if given:
        said[NO.KEY] = NO.by_floor(given, held.get("floor_names"))
    if person.get("answers"):
        said[FN.KEY] = FN.older(person, held.get("floor_names"))
    docs = P.build_floors(plumbing=held["plumbing"], structure=held["structure"], scales=held["scales"], titles=held["titles"], grids=held["grids"],
                          shifts={(a, b): v for a, b, v in held.get("shifts") or ()}, rules=held["rules"], rule=person.get("rule"),
                          answers=said, page_sizes=held["page_sizes"], proofs=held["proofs"], others=held.get("others"), named=held.get("named") or (),
                          unnamed=held.get("unnamed") or (), unused=held.get("unused"), several=held.get("several"), beams=held.get("beams"), opening_notes=held.get("opening_notes"), scale_notes=held.get("scale_notes"), more_marks=held.get("more_marks"), crossed=held.get("crossed"), fixtures=held.get("fixtures"),
                          riser_sheets=held.get("risers"), pipe_names=held.get("pipe_names"), drain_marks=held.get("drain_marks"), walls=walls, **base)
    docs = AD.add(SF.add(DU.add(docs, held, said), held, walls), held, person, electric)
    for d in docs if held.get("two_titles") else ():
        its = {str(s.get("page_id")): s for s in [*d["sheets_used"], *((d.get("duct_info") or {}).get("sheets") or ())]}
        d["notes"] = [*(d.get("notes") or ()), *(f"{its[k].get('sheet_number') or its[k].get('sheet')}: {v}." for k, v in held["two_titles"].items() if k in its)]
    marks = [q for d in docs for q in d["questions"] if q["id"].split(":")[0] == "fd_mark"]
    every = {i: [p for q in marks if q["id"] == i for p in q["places"]] for i in {q["id"] for q in marks}}
    for q in marks:                                                 # one answer for this mark on every floor: it is kept with the places of them all
        q["places"] = every[q["id"]]
    if holes:
        from lib import plan_sleeve_compare as C
        for d in docs:
            try:
                d["comparison"] = C.compare(d, holes, dates=held.get("dates"))
            except Exception as e:                                  # the drawing stands without it, and says that it was not compared
                logger.exception("%s could not be held against the job's sleeve sheet", d["floor"]["key"])
                said_ = f"This floor was NOT compared with the job's own sleeve sheet: the app failed on it ({type(e).__name__}), which is a fault of the app and not of the drawings. Compare them by hand."
                d.update(comparison=None, notes=[*(d.get("notes") or ()), said_], broke=[*(d.get("broke") or ()), {"trade": "compare", "name": "the comparison with the job's own sleeve sheet", "text": said_}])
    return LA.mark(docs)


def not_used(held: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The plumbing sheets that no drawing at all was made from, each with why: [{sheet, title, why}]."""
    from lib import plan_sleeve_ducts as DU
    return [dict(u, why=u.get("why") or DU.why_no_floor(u["title"])) for u in held.get("unused") or held.get("unnamed") or () if u.get("why") != DU.BELOW_ONLY]


def date_of(*stamps: Any) -> str:
    """The latest of the times, as the title block writes it: the day it was in New York."""
    from lib import plan_sleeve_sheet as H
    best = max((str(s) for s in stamps if s), default="")
    return H.day_words(best) if H.day_of(best) else ""


# ── what the screen is given ───────────────────────────────────────────────

def _left(person: Optional[dict]) -> set:
    """The questions a person looked at and could not tell."""
    return {a["id"] for a in (person or {}).get("answers") or () if a["value"] == NOT_SURE}


def list_payload(docs: Sequence[dict], person: Optional[dict], *, sets: Sequence[dict], track: str, made_at: Any, date: str, unnamed: Sequence[dict] = ()) -> Dict[str, Any]:
    from lib import plan_sleeve_added_sheet as AS, plan_sleeve_ducts as DU, plan_sleeve_lacks as LA, plan_sleeve_sheet as H
    from lib.plan_sleeve_sizes import SUGGESTED
    rule = docs[0]["hole_rule"] if docs else {}
    needs = any(s["pipe_size"]["status"] == "printed" for d in docs for s in d["sleeves"])
    return {"status": "ready", "draft": H.DRAFT, "made_at": made_at, "date": date, "sets": list(sets), "set": track,
            "rule": {"project_note": _note_of(rule), "notes": list(rule.get("notes") or ())[:3], "why": rule.get("why"), "source": rule.get("source"), "add_in": rule.get("add_in"), "words": H.rule_words(rule) if rule else "", "suggested_add_in": SUGGESTED["add_in"],
                     "needed": bool(needs and rule.get("source") == "none"), "by": rule.get("chosen_by"), "at": H.day_words(rule["chosen_at"]) if rule.get("chosen_at") else None},
            "floors": [{"key": d["floor"]["key"], "label": d["floor"]["label"], "number": H.number_of(d["floor"]), "placed": len(d["sleeves"]), **missing_of(d), "not_placed": d["counts"]["not_placed"],
                        "decide": len(d["trouble"]), "confirm": sum(1 for s in d["sleeves"] if s.get("doubt")), "ducts": (d.get("duct_info") or {}).get("counts"), "checked": bool((d.get("checked") or {}).get("framing")) and _has_holes(d), "questions": sum(q["id"] != "hole_rule" and q["id"] not in _left(person) for q in d["questions"]), "dimensions": d["grids"]["status"] == "proven" and _has_holes(d),
                        "outlets": len(d.get("outlets") or ()), "outlets_not_placed": (d.get("outlet_counts") or {}).get("not_placed", 0),
                        "lacks": LA.first_words(d), "added": len(d.get("added") or ()), "added_open": len(d.get("added_open") or ()), "electric": ((d.get("electric") or {}).get("placed") or 0),
                        "can_place": bool(d["frame"].get("ppi") and d["frame"].get("a_page_id")), "drops": d["counts"].get("drops", 0), "drawn": bool(d["frame"].get("ppi") and (_has_holes(d) or d["counts"].get("drops")))} for d in docs],
            "electric": next(({"status": d["electric"]["status"], "head": AS.NOT_IN, "text": f"{AS.seen_words(d['electric']['status'], d['electric'])} The electrician must give the place and size of each."} for d in docs if d.get("electric")), None),
            "lacks": [x["text"] for x in (docs[0].get("lacks_set") or ())] if docs else [],
            "trades": [{"key": k, "one": t.one, "many": t.many} for k, t in AS.TRADES.items()],
            "sheets_not_used": [DU.unused_said(u) for u in unnamed],
            # a phone that still runs the screen of before knows the list by this name, and says itself that their titles name no floor
            "sheets_without_a_floor": [f"{u['sheet']}, {u['title']}" if u.get("sheet") and str(u.get("title") or "").strip() else DU.unused_said(u) for u in unnamed]}


def _has_holes(doc: dict) -> bool:
    return any(doc.get(k) for k in ("sleeves", "ducts", "outlets", "added"))


def missing_of(doc: dict) -> Dict[str, int]:
    """What a crew cannot drill by yet: how many sleeves of a floor have no pipe size, and how many no known service."""
    return {"no_size": sum(1 for s in doc["sleeves"] if not s["pipe_size"].get("inches")), "no_service": sum(1 for s in doc["sleeves"] if str(s["service"]).startswith("one of "))}


def _still_open(a: dict, person: Optional[dict], docs: Sequence[dict]) -> int:
    """How many of the places nobody had opened when this answer was given are still asked about: not those that somebody answered since, or a later reading settled."""
    from lib.plan_sleeve_said import SAME_IN
    if not a.get("not_looked_at"):
        return 0
    seen, left = {p.get("id") for p in a.get("places") or ()}, _left(person)
    ppi = {d["floor"]["key"]: float(d["frame"].get("ppi") or 1.0) for d in docs}
    now = {c["id"]: c for d in docs for q in d["questions"] if _drops(q) and q["id"] not in left for c in q["choices"]}.values()
    return sum(any(c["floor"] == p.get("floor") and c.get("service") == p.get("service") and math.dist(c["at_pt"], p["at_pt"]) <= SAME_IN * ppi.get(c["floor"], 1.0) for c in now)
               for p in a.get("choices") or () if p.get("id") not in seen)


def _note_of(rule: dict) -> Optional[Dict[str, Any]]:
    """The project's own rule, whether it is used or a person picked another: with it the screen can offer the way back."""
    own = rule if rule.get("source") == "project_note" else rule.get("project_note")
    return {k: own.get(k) for k in ("text", "sheet", "note", "quote")} if own else None


def floor_payload(doc: dict, person: Optional[dict], docs: Sequence[dict] = ()) -> Dict[str, Any]:
    """`docs`: the set's floors, for a question about places on more than one of them."""
    from lib.plan_sleeve_said import shown
    from lib import plan_sleeve_added_sheet as AS, plan_sleeve_drop_sheet as DP, plan_sleeve_duct_sheet as DS, plan_sleeve_lacks as LA, plan_sleeve_looks as LK, plan_sleeve_outlet_sheet as O, plan_sleeve_sheet as H, plan_sleeve_spread as SP
    datum = doc["grids"].get("datum")
    c = doc.get("comparison")
    key = doc["floor"]["key"]
    at = {q["id"]: i for i, q in enumerate(_one_place(doc), 1)}
    asked = [{"id": q["id"], "n": at.get(q["id"]), "text": q["text"], "why": q.get("why"), "kind": "ends" if q["id"].startswith("ends:") else "drops" if _drops(q) else "yes_no", "shown": shown(q), **({"picture": "riser"} if q.get("piece") else {}),
              "choices": [{"id": x["id"], "n": i, "service": H.service_word(x.get("service") or "pipe"), **({"riser": x.get("tag"), "note": x["line"], "sheet": x["sheet"], "floor": x["label"]} if _drops(q) else {})}
                          for i, x in enumerate(q.get("choices") or (), 1)],
              "pages": LK.listed(LK.pages(q, docs, doc))}
             for q in doc["questions"] if q["id"] != "hole_rule" and q["id"] not in _left(person)]
    said = [{"id": a["id"], "text": a.get("text"), "value": a["value"], "by": a.get("by"), "at": a.get("at"), "of": len(a.get("choices") or ()), **({"open": n} if (n := _still_open(a, person, docs or [doc])) else {}),
             **({"aside": w} if (w := (doc.get("drops_aside") or {}).get(a["id"])) else {})}
            for a in (person or {}).get("answers") or () if a["id"] in ("row_order", "row_pattern", "riser_corner", "duct_rule") or _drops(a) or str(a.get("floor")) == str(key)]
    return {"key": key, "label": doc["floor"]["label"], "title": H.title_of(doc), "number": H.number_of(doc["floor"]), "draft": H.DRAFT,
            "lacks": LA.lines(doc), "reason": doc.get("reason") if not _has_holes(doc) else None, "dims_why": None if doc["grids"]["status"] == "proven" else doc["grids"].get("why"),
            "tolerance": (doc.get("tolerance") or {}).get("text"), **({"spread": " ".join(SP.words(doc))} if SP.done(doc) else {}),
            "checked": {"framing": bool((doc.get("checked") or {}).get("framing")), "text": " ".join([H.clear_words(doc)[0], *H.not_held(doc)]), "not_held": H.not_held(doc)}, "opening_notes": list(doc.get("opening_notes") or ()), "not_in": list(doc["not_read"]), "grids_left_out": doc["grids"].get("left_out") or [],
            "confirm": [{"sleeves": nos, "text": t} for nos, t in H.doubts(doc)], "settled": H.not_placed_groups(doc, True),
            "decide": [{"no": t["no"], "text": t["text"], "sleeves": t["of"], "certain": bool(t.get("certain"))} for t in doc["trouble"]],
            "ducts": DS.payload(doc), "not_placed": H.not_placed_groups(doc), "questions": asked, "answered": said,
            "sleeves": [{"no": s["no"], "service": H.service_word(s["service"]), "code": H.code_of(s["service"]), "riser": s.get("tag") or s.get("tag_list") or ("tag not read" if s.get("tag_unread") else None), "pipe": H.pipe_words(s), "pipe_from": H.size_from(s), "hole": H.hole_words(s),
                         "x": H.dim_words((s.get("dims") or {}).get("x"), s["tolerance_in"], datum), "y": H.dim_words((s.get("dims") or {}).get("y"), s["tolerance_in"], datum),
                         "decide": s["trouble"], "confirm": s.get("doubt") or [], **({"moved": s["moved"]["text"]} if s.get("moved") else {}),
                         **({"beside": c["rows"][str(s["no"])]} if c and str(s["no"]) in (c.get("rows") or {}) else {})} for s in doc["sleeves"]],
            **O.screen(doc), **DP.screen(doc), **AS.payload(doc),
            "comparison": None if not c else {"text": c["text"], "older": c.get("older"), "disagree": [x["text"] for x in c.get("disagree") or ()], "same": len(c["same"]), "place_only": len(c.get("place_only") or ()), "moved": len(c["moved"]), "missing": len(c["missing"]), "extra": len(c["extra"]), "wrong_size": len(c["wrong_size"]),
                                                      "not_compared": len(c.get("not_compared") or ()), "other_trades": len(c.get("other_trades") or ()),
                                                      "outlets": len(c.get("outlets") or ()), "perhaps": len(c.get("perhaps") or ()), "ducts": len(c.get("ducts") or ())}}


def places_of(doc: dict, kind: str) -> List[dict]:
    """The places a question's picture numbers: the ends of one question (`ends`), or one place for each yes or no question (`yes_no`), in the order of the screen;
    the kept piece of a riser diagram (`riser`)."""
    if kind == "riser":
        return [q["piece"] for q in doc["questions"] if q.get("piece")][:1]
    if kind == "ends":
        return next((q["choices"] for q in doc["questions"] if q["id"].startswith("ends:")), [])
    return [{"at_pt": q["at_pt"], "at_pts": q.get("at_pts"), "service": ""} for q in _one_place(doc)]


def _drops(q: dict) -> bool:
    return str(q["id"]).split(":")[0] == "drops"


def pages_of(docs: Sequence[dict], doc: dict, view: str, qid: str = "") -> List[dict]:
    """What the picture of one question pages through (lib.plan_sleeve_looks). The question of the drops is one for the whole set, and is found by its kind."""
    from lib import plan_sleeve_looks as LK
    q = next((q for q in doc["questions"] if (str(q["id"]) == qid if qid else view == "drops" and _drops(q))), None)
    return LK.pages(q, docs, doc) if q else []


def _one_place(doc: dict) -> List[dict]:
    return [q for q in doc["questions"] if not q["id"].startswith("ends:") and q.get("at_pt")]


def nothing_to_draw(doc: dict) -> bool:
    """A floor whose sheet would be empty: no sleeve, and no mark that could be shown on a plan of it. It is a line on the cover list instead."""
    return not _has_holes(doc) and (bool(doc.get("no_plan")) or not (doc["frame"].get("ppi") and any(n.get("at_pt") and (n.get("mark") or n.get("drop")) for n in doc["not_placed"])))


def cover(docs: Sequence[dict], meta: dict) -> bytes:
    from lib import plan_sleeve_sheet as H
    from lib.plan_sleeve_pdf import write
    return write([H.cover_page(docs, meta)], f"Sleeve shop drawing, floors without a drawing, {meta.get('project') or 'project'}", H.DRAFT)


def backgrounds(doc: dict) -> List[dict]:
    """The duct and sprinkler sheets of a floor that lie on its plan: they draw the rooms in grey as a plumbing sheet does."""
    return [s for s in (doc.get("duct_info") or {}).get("sheets") or () if s.get("used") and s.get("lineup") and s.get("page_id")]


def under_ids(doc: dict) -> List[str]:
    """The pages whose kept lines may lie under a floor's sleeves."""
    from lib.plan_sleeve_sheet import walls_unread
    own = [str(doc["frame"]["a_page_id"])] if doc["frame"].get("a_page_id") and walls_unread(doc) else []       # the architect's own plan, where no wall was read
    return [str(s["page_id"]) for s in list(doc["sheets_used"]) + backgrounds(doc) if s.get("page_id")] + own


def drawn(doc: dict, under: Dict[str, bytes], meta: dict) -> Dict[str, Any]:
    """One floor's sheets: {"pdf", "titles", "plan"} where `plan` is the box of the plan on the first sheet, None when it has none."""
    from lib import plan_sleeve_sheet as H
    from lib.plan_sleeve_pdf import write
    s = H.sheets(doc, under, meta)
    box = None
    if s["plan"] is not None:
        x0, y0, x1, y1 = s["plan"].on
        p = s["pages"][0]
        box = (max(x0 - H.AROUND, H.EDGE), max(y0 - H.AROUND, H.EDGE + H.BAND), min(x1 + H.AROUND, p.w - H.EDGE - H.STRIP), min(y1 + H.AROUND, p.h - H.EDGE))
    return {"pdf": write(s["pages"], f"Sleeve shop drawing, {doc['floor']['label']}, {meta.get('project') or 'project'}", H.DRAFT), "titles": s["titles"], "plan": box, "moved": (s["plan"].dx, s["plan"].dy, s["plan"].k) if box else None, "conflicts": len(s["conflicts"])}


def joined(pdfs: Iterable[bytes]) -> bytes:
    """Several floors' files as one."""
    import io
    import pypdfium2 as pdfium
    from lib.pdfium_lock import PDFIUM_LOCK
    with PDFIUM_LOCK:
        out = pdfium.PdfDocument.new()
        try:
            for b in pdfs:
                f = pdfium.PdfDocument(b)
                try:
                    out.import_pages(f)
                finally:
                    f.close()
            buf = io.BytesIO()
            out.save(buf)
            return buf.getvalue()
        finally:
            out.close()


__all__ = ["COLLECTION", "ANSWERS", "R_INPUT", "R_UNDER", "R_BESIDE", "R_FAILED", "job_of", "read", "make", "floors", "under_ids", "with_rule", "with_answer", "of_set", "with_answer_of_set", "TakenError", "first_words", "list_payload", "floor_payload",
           "drawn", "pages_of", "joined", "nothing_to_draw", "cover", "pack", "unpack", "date_of"]
