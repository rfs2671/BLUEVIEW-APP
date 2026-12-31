"""The clash comparison of one plan reading, start to end, and where it runs.

On a real set it is minutes of pure Python, so the server runs it in one process of its own at a lower priority: the screens other people have
open are not slowed by it. The job is plain data; that process opens the same files the reading already fetched, with the words already read.

A small set, a computer without the memory for a second reader, or a job that cannot be handed over is compared in a thread, as before. A
process that died or never came back is a FAILURE that is said (the list is called out of date): the same work is not started again inside the
web server, which would then be the one to run out of memory."""
from __future__ import annotations

import asyncio
import logging
import os
import pickle
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

#: rows to compare from which a process of its own is worth its start (a few seconds)
WORTH_A_PROCESS = 300
#: the longest comparison measured, of a set of some 90 sheets, took 22 minutes on a slow machine
CEILING_S = 3600.0
#: PLAN_CLASH_WORKER=0 keeps the comparison in the web server's process
SWITCH = "PLAN_CLASH_WORKER"
#: a process of its own writes down each drawing it opens in this file of the reading's folder, and who waits for it looks this often: so the
#: progress bar moves, and a reading that works is not taken for one that hangs
TOLD, LOOK_S = "opened.txt", 5.0


def tells(folder: str) -> Callable[[dict], None]:
    """IN THE PROCESS: `tell(page)`, one line for a drawing opened."""
    def tell(page: dict) -> None:
        try:
            with open(os.path.join(folder, TOLD), "a", encoding="utf-8") as fh:
                fh.write(f"{page.get('page_id')}\n")
        except OSError:                                  # only the bar would have read it
            pass
    return tell


def _told(folder: str) -> List[str]:
    try:
        with open(os.path.join(folder, TOLD), encoding="utf-8") as fh:
            return [x[:-1] for x in fh if x.endswith("\n")]          # a line still being written is read the next time
    except OSError:
        return []


async def followed(work, ceiling_s: float, folder: str, saw: Optional[Callable[[dict], None]] = None):
    """The answer of `work` (a future of another process), asyncio.TimeoutError after `ceiling_s`. `saw(page)` hears of each drawing it opened."""
    clock = asyncio.get_running_loop().time
    end, heard, done = clock() + ceiling_s, 0, set()
    try:
        while not done:
            left = end - clock()
            if left <= 0:
                raise asyncio.TimeoutError
            done, _ = await asyncio.wait({work}, timeout=min(left, LOOK_S))
            if saw is not None:
                told = await asyncio.to_thread(_told, folder)
                for pid in told[heard:]:
                    saw({"page_id": pid})
                heard = len(told)
        return work.result()
    finally:
        if not work.done():
            work.cancel()


def _one_numbering(job: Dict[str, Any], *more):
    """The job with one way to count its floors (plan_sheet_kind.one_numbering); each stage gets the same floors by the same names."""
    from lib import plan_sheet_kind as K
    out = K.one_numbering([job, *more], [p.get("sheet_title") for p in job.get("pages") or []])
    return out if more else out[0]


def gated(job: Dict[str, Any], skips: Sequence[dict]) -> dict:
    """The pipes, holes and openings against the frame; `skips`: the shapes of the frame that could not be read. A set that counts in levels
    is told in levels."""
    from lib import plan_sheet_kind as K
    counted, skips = _one_numbering(job, skips)
    res = _gated(counted, skips)
    return res if counted is job else K.as_printed(res)


def _gated(job: Dict[str, Any], skips: Sequence[dict]) -> dict:
    """`gated` for a job whose floors are counted one way already."""
    from lib import plan_clash as C
    from lib import plan_hatch_meaning as HM
    from lib import plan_parts as P
    # the hatched bands the drawings or a person name are concrete like any other; the others stay on the list, with one question a style
    named = HM.settle(job["structure"], skips, job.get("hatch_legend"), job.get("hatch_answers"))
    skips = named["skips"]
    openings = P.openings_drawn(job.get("doors"))
    for o in job.get("told_openings") or ():
        openings.setdefault(o["page_id"], []).append(o)
    res = C.check_gated([*job["structure"], *named["rows"]], job["plumbing"], job["pages"], sleeves=job["sleeves"], scales=job["scales"], sleeve_sheets=job["sleeve_sheets"],
                        redraw=job["redraw"], facts=job["facts"], skips=skips, page_tracks=job["floor_tracks"], pair_refusals=job["pair_refusals"], openings=openings)
    asked = HM.questions(named, HM.crossings(res.get("not_checked") or ()), job.get("hatch_legend"))
    if asked:
        res["summary"]["hatch_questions"] = asked
        HM.cover(res.get("not_checked") or (), named)
    return res


def looked(known: Optional[Dict[str, Any]]):
    """The looks a comparison took at the plumbing plans, for the same comparison made again with no drawing open."""
    from lib.plan_clash_hung import OwnSheet
    return OwnSheet(known=known)


def _scales(job: Dict[str, Any], open_page: Callable[[dict], Any]) -> Dict[str, float]:
    from lib import plan_sleeves as SL
    used = {str((r.get("a_sheet") or {}).get("page_id") or r.get("arch_page_id")) for k in ("structure", "plumbing", "sleeve_sheets", "skips") for r in job.get(k) or []}
    return SL.plan_scales(job["by_track"], used, open_page, job.get("scales"))


def compare(job: Dict[str, Any], open_page: Callable[[dict], Any]) -> Dict[str, Any]:
    """{"result", "trouble"}: check_gated, then the structure against the architect's plans, then every other check. The first may raise; a
    failure of the others is said in the list and in `trouble` [(what, error)] and never sinks it."""
    from lib import plan_clash as C
    trouble: List[Tuple[str, str]] = []
    given, job = job, _one_numbering(job)
    in_levels = job is not given
    # the scale each architect's plan prints, before anything is measured: a plan with pipes or shapes nobody could read on it is measured too, not
    # only one with concrete, and "its scale could not be read" is said only of a plan that prints none
    try:
        job = dict(job, scales=_scales(job, open_page))
    except Exception as e:
        logger.exception("plan clash scales failed: %r", e)
        trouble.append(("scales", repr(e)))
    # structural plan against the architect's plan (lib.plan_structure_vs_arch): its own group in the same list. First, because the doors it finds
    # in a wall say that the wall is not missing there
    differ = None
    try:
        differ = C.plan_differences(job["structure_results"], job["by_track"], open_page, job["facts"])
        from lib import plan_clash_parts as PT
        job = dict(job, told_openings=PT.told_openings(differ))
    except Exception as e:
        logger.exception("plan structure-vs-architect failed: %r", e)
        trouble.append(("structure-vs-architect", repr(e)))
    # what the legend of the set says of a hatching the sheets do not name themselves (lib.plan_hatch_meaning)
    try:
        from lib import plan_hatch_meaning as HM
        unnamed = HM.settle(job["structure"], job["skips"], None, job.get("hatch_answers"))
        job = dict(job, hatch_legend=HM.legend_of(unnamed, job["pages"], open_page) if unnamed["open"] else {})
    except Exception as e:
        logger.exception("plan hatch legend failed: %r", e)
        trouble.append(("hatch legend", repr(e)))
    # a pipe only just deeper in the concrete than the line-up error is looked at on the plumbing plan itself (lib.plan_clash_hung)
    from lib.plan_clash_hung import OwnSheet
    looks = OwnSheet(job["pages"], open_page)
    job = dict(job, facts=dict(job.get("facts") or {}, own_sheet=looks))
    res = _gated(job, job["skips"])
    res["own_sheet"] = looks.known                       # for the same comparison made again (server, clash_again)
    if job.get("hatch_legend"):                          # for the same comparison made again (server, clash_again)
        res["hatch_legend"] = job["hatch_legend"]
    if differ is not None:
        res["plan_differences"] = differ
    if job.get("told_openings"):                         # for the same comparison made again with more marks read (server, clash_again)
        res["told_openings"] = job["told_openings"]
    # what the other checks add, and every page and kind of comparison that was or was not made (lib.plan_clash_more)
    try:
        res["more"] = C.more_checks(
            res, structure=job["structure"], plumbing=job["plumbing"], sleeves=job["sleeves"], redraw=job["redraw"], sleeve_sheets=job["sleeve_sheets"],
            pages=job["pages"], page_tracks=job["page_tracks"], scales=job["scales"], facts=job["facts"], skips=job["skips"], walls=job["walls"],
            areas=job["areas"], doors=job["doors"], structure_results=job["structure_results"], by_track=job["by_track"], open_page=open_page)
    except Exception as e:
        logger.exception("plan clash coverage failed: %r", e)
        trouble.append(("coverage", repr(e)))
        res["more"] = C.more_failed([t for t, _ps in job["by_track"]])
    from lib import plan_clash_titles
    res["more"] = list(res["more"]) + plan_clash_titles.lines(job)
    if in_levels:
        from lib import plan_sheet_kind as K
        res = K.as_printed(res)                          # LEVEL 2 was counted as floor 2 to be compared: it is told as level 2
    try:                                                 # what the sheets print for each floor, so that an answer outlives another spelling of it (lib.plan_floor_names)
        from lib.plan_floor_names import of_tracks
        res["floor_names"] = of_tracks(given["by_track"])
    except Exception as e:
        logger.exception("plan clash floor names failed: %r", e)
        trouble.append(("floor names", repr(e)))
    return {"result": res, "trouble": trouble}


def _in_process(job_file: str) -> Dict[str, Any]:
    """IN THE PROCESS: the job read back, its pages opened from the files on this disk."""
    from lib import plan_page as pp
    with open(job_file, "rb") as fh:
        held = pickle.load(fh)
    for key, words in held["words"]:
        pp._WORDS.put(key, words)
    paths, cache_dir = held["paths"], held["cache_dir"]
    opened, unfetched, tell = set(), set(), tells(cache_dir)

    def open_page(page):
        path = paths.get(str(page.get("file_id")))
        opened.add(str(page.get("page_id")))
        tell(page)
        if not path:
            unfetched.add(str(page.get("file_id")))
            raise FileNotFoundError(f"no file for {page.get('file_name')}")
        return pp.PlanPage(path, int(page["page_number"]), cache_dir=cache_dir)
    out = compare(held["job"], open_page)
    out["result"].pop("gated", None)                 # the rows it was given, which the caller has
    out["opened"], out["unfetched"] = sorted(opened), sorted(unfetched)
    return out


def _hand_over(job: Dict[str, Any], fetch, folder: str, *, what: str = "plan clash") -> str:
    """The job in one file of the reading's own folder; `fetch(page)` opens a page of each file. Raises when it cannot be written.
    `what`: the step it is for, as the log names it (the sleeve drawing hands its job over here too)."""
    from lib import plan_page as pp
    paths, words = {}, []
    for page in job["pages"]:
        fid = str(page.get("file_id"))
        if fid not in paths:
            try:
                pg = fetch(page)                     # fetches the file
                paths[fid] = pg.path
                pg.close()
            except Exception as e:                   # the checks say which drawing could not be opened
                logger.warning("%s: %s not fetched: %r", what, page.get("file_name"), e)
                paths[fid] = None
        key = pp._words_key(paths[fid], page["page_number"]) if paths[fid] else None
        got = pp._WORDS.get(key)
        if got is not None:
            words.append((key, got))
    if os.path.exists(os.path.join(folder, TOLD)):       # what the process before this one told
        os.remove(os.path.join(folder, TOLD))
    out = os.path.join(folder, "clash_job.pkl")
    with open(out, "wb") as fh:
        pickle.dump({"job": job, "paths": paths, "cache_dir": folder, "words": words}, fh, protocol=pickle.HIGHEST_PROTOCOL)
    return out


def own_process(job: Dict[str, Any]) -> bool:
    """Whether this job gets a process of its own: big enough, not switched off, and memory for one more reader of drawings."""
    if os.environ.get(SWITCH, "").strip().lower() in ("0", "false", "off", "no"):
        return False
    if len(job["structure"]) + len(job["plumbing"]) + len(job["sleeves"]) < WORTH_A_PROCESS:
        return False
    from lib import plan_set_health as H
    return H.room_for_a_reader()


def seen_by(open_page: Callable[[dict], Any], saw: Optional[Callable[[dict], None]]) -> Callable[[dict], Any]:
    """`open_page`, telling `saw` of each page it opened."""
    if saw is None:
        return open_page

    def opened(page):
        got = open_page(page)
        saw(page)
        return got
    return opened


async def run(job: Dict[str, Any], open_page: Callable[[dict], Any], folder: str, *, make_pool: Optional[Callable] = None,
              ceiling_s: Optional[float] = None, look: Optional[Callable[[dict], Any]] = None,
              saw: Optional[Callable[[dict], None]] = None) -> Dict[str, Any]:
    """`compare`, off the web server's own work. An error of the comparison itself is raised as it is.

    WHICH PAGES IT USED: a reading is judged only by those, so the process says which it opened ("opened", and "unfetched": the files it
    wanted and did not get). Handing over the files is no use of a page: `look` opens one without counting it. In a thread `open_page`
    counts them itself. `saw(page)` hears of each as it is opened, wherever the comparison runs (the progress bar)."""
    job_file = None
    if own_process(job):
        try:
            job_file = await asyncio.to_thread(_hand_over, job, look or open_page, folder)
        except Exception as e:
            logger.warning("plan clash: compared in the web process, the job could not be handed over: %r", e)
    if job_file is None:
        return await asyncio.to_thread(compare, job, seen_by(open_page, saw))
    from lib import plan_set_health as H, work_memory
    pool, fine = None, False
    try:
        work_memory.promise("compare", H._WORKER_BUDGET_BYTES)
        pool = (make_pool or H._make_pool)(1)
        out = await followed(asyncio.get_running_loop().run_in_executor(pool, _in_process, job_file), ceiling_s or CEILING_S, folder, saw)
        fine = True
        return out
    except asyncio.TimeoutError:
        raise RuntimeError("the comparison did not finish in the time it is given")
    finally:
        try:
            if pool is not None:
                await asyncio.to_thread(H._stop_pool, pool, fine)
        except Exception as e:                      # what was compared is handed back all the same
            logger.warning("plan clash: the process could not be stopped: %r", e)
        finally:
            work_memory.give_back("compare")
