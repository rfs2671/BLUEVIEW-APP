"""SET HEALTH: what the drawing set says about its own completeness.

Rulings (operator, 2026-10-26, PR 5). Each item is RECORDED, and refuses
only the claims that depend on what it names:

  family_not_reconciled   a schedule with no identifier column. Its rows
                          are no closed tag set, so nothing can be checked
                          against the plans. "schedule present, no
                          identifier column, not reconciled" - every claim
                          about that family refuses with this reason, and no
                          family is ever skipped silently. (On 588 Boyland:
                          the diffuser schedule - its A1/A2 come only from a
                          vision read, which is not schedule truth.)
  plan_tag_not_in_schedule  a tag printed on a mechanical plan that no
                          schedule lists. Only that tag's claims refuse.
  schedule_tag_not_located  a schedule tag no mechanical plan shows as a
                          symbol: "not located" (the DH-1 wording). Refuses
                          nothing else.
  mentioned_unlocated     a schedule tag inside a prose note ("DH-1. DUCT
                          HEATER"): recorded, bound to its schedule row,
                          never counted or placed.
  missing_referenced_sheet  a sheet referenced IN REFERENCE CONTEXT - "SEE X",
                          "REFER TO X", "ON X", a row of the set's drawing
                          list, or X inside a detail/section callout bubble -
                          that is not in the current set. A warning on the
                          referencing sheet; bare mentions (ASTM A-446, the
                          paint colour OC-152) count for nothing, and there is
                          no stoplist of codes.
  duplicate_sheet_number  two current pages of one track print one number.
  sheet_number_not_sure   several sheet numbers stand where a title block
                          would be and none is proven to be the sheet's own
                          (lib.plan_text.own_numbers): the one it is shown
                          under may be another sheet's. Also one that is known
                          to be another sheet's and is kept because a person's
                          answers are stored under it (`sheet_number_doubt`).
  two_plans_of_a_floor    two files' plans of one floor are both in use, because
                          the older one's number is not its own and so no new
                          issue replaces it (floors_on_two_plans).
  mechanical_without_architectural  a mechanical plan with no architectural
                          partner: its per-apartment placement is refused
                          (sheet-scope floor and building totals still bind -
                          ruling 2026-10-07; M-106.00 narrow, 2026-10-26).
  drawn_on_removal_layer  (queue item 25, ruling 2026-10-28) a door/window
                          tag whose drawn opening is on a REMOVAL LAYER - one
                          named TO REMOVE or ending -DEMO, never an existing
                          layer (ruling 38, lib.plan_space_layers.
                          is_removal_layer): the nearest drawn object to the
                          tag, with that layer's ink offered beside the
                          door/window layers', is the removal layer's. One
                          item per (sheet, track, layer), naming the tags. A
                          FLAG, NOT A BINDING: it refuses nothing, and no
                          glyph row and no gate reading changes with it
                          (lib.plan_openings.removal_layer_health).
  removal_layer_ink       (ruling 37, 2026-10-28) a plan's removal layer
                          draws ink no door/window tag names - the owner's
                          mezzanine's 80 objects on TO REMOVE. One item per
                          (sheet, track, layer), the count of those objects
                          (lib.plan_openings.removal_layer_ink_health). Both
                          removal items are written for every floor of the
                          openings pass and every plan read under a set
                          question (ruling 39), and neither refuses an answer
                          (ruling 40).

  sheet_not_read          a step of the pass failed on one sheet (lib.
                          plan_isolation): that sheet's part is refused and
                          the rest of the set is written.

Measured 2026-10-26 on 588 Boyland: the reference rule finds exactly the
seven real missing sheets (S-204, S-400, FO-101, FO-202, A-600, EN-003,
EN-004) and none of ASTM A-446 / C-955 / OC-152; no plan tag outside a
schedule; DH-1 the only schedule tag never located; prose mentions of DH-1,
EF-1 and EF-2.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from lib.plan_isolation import TWICE, drawn_twice
from lib.plan_text import SEVERAL_NUMBERS, looks_like_a_sheet_number, one_trade

COLLECTION = "plan_set_health"

FAMILY_NOT_RECONCILED = "family_not_reconciled"
PLAN_TAG_NOT_IN_SCHEDULE = "plan_tag_not_in_schedule"
SCHEDULE_TAG_NOT_LOCATED = "schedule_tag_not_located"
MENTIONED_UNLOCATED = "mentioned_unlocated"
MISSING_REFERENCED_SHEET = "missing_referenced_sheet"
DUPLICATE_SHEET_NUMBER = "duplicate_sheet_number"
SHEET_NUMBER_NOT_SURE = "sheet_number_not_sure"
TWO_PLANS_OF_A_FLOOR = "two_plans_of_a_floor"
MECHANICAL_WITHOUT_ARCHITECTURAL = "mechanical_without_architectural"
DRAWN_ON_REMOVAL_LAYER = "drawn_on_removal_layer"
REMOVAL_LAYER_INK = "removal_layer_ink"

SHEET_NOT_READ = "sheet_not_read"

NOT_RECONCILED = "schedule present, no identifier column, not reconciled"

# ── ABSENCE IS NEVER A CLEAN SET (ruling 2026-10-26) ──────────────────────
# A pass always writes at least one item: what it found, "nothing to report"
# when it found nothing, or "unavailable" when assembling it failed. No item
# at all means no pass has assessed the set - said so, never read as clean.
SET_HEALTH_UNAVAILABLE = "set_health_unavailable"
SET_HEALTH_CLEAN = "set_health_clean"
SET_HEALTH_NOT_ASSESSED = "set_health_not_assessed"


def unavailable(error: BaseException, when) -> dict:
    return {"kind": SET_HEALTH_UNAVAILABLE, "sheet": None, "subject": type(error).__name__,
            "detail": f"set health unavailable: {type(error).__name__}, as of {when:%Y-%m-%d %H:%M} UTC"}


def clean(when) -> dict:
    return {"kind": SET_HEALTH_CLEAN, "sheet": None, "subject": None,
            "detail": f"set health read: nothing to report, as of {when:%Y-%m-%d %H:%M} UTC"}


def not_assessed() -> dict:
    return {"kind": SET_HEALTH_NOT_ASSESSED, "sheet": None, "subject": None,
            "detail": "set health not yet assessed for this project (no glyph pass has written it)"}

# ── references in reference context ───────────────────────────────────────

_X = r"([A-Z]{1,3})-(\d{3})(?:\.(\d{2}))?(?![0-9])"
_PHRASE = re.compile(r"\b(?:SEE|REFER\s+TO|ON)\s+(?:SHEETS?\s+|DWGS?\.?\s+|DRAWINGS?\s+)?" + _X)
_LIST_HEAD = re.compile(r"\b(DRAWING\s+(LIST|INDEX)|SHEET\s+(LIST|INDEX)|LIST\s+OF\s+DRAWINGS)\b")
_LIST_ROW = re.compile(r"(?<![A-Z0-9.\-/])(\d{1,3})\s+" + _X + r"\b")
_TOKEN = re.compile(r"^" + _X + r"$")


def sheet_stem(sheet_number: Any) -> Optional[str]:
    """'S-101.00' -> 'S-101'; None for a page with no plan-shaped number."""
    m = re.match(r"^\s*([A-Z]{1,3})-(\d{3})", one_trade(sheet_number).upper())
    return f"{m.group(1)}-{m.group(2)}" if m else None


def text_references(text: str) -> Dict[str, str]:
    """{sheet stem: how it is referenced} from a page's text: "SEE X" /
    "REFER TO X" / "ON X" phrasing, and the rows of a drawing list.

    A DRAWING LIST IS A NUMBERED SEQUENCE: on a page headed as one, "n X"
    counts when the numbers run - n-1 or n+1 is another row. Line breaks
    are not relied on: the stored text puts each row on its own line, while
    a PDF text layer may run the whole list together."""
    t = (text or "").upper()
    out = {f"{m.group(1)}-{m.group(2)}": "phrase" for m in _PHRASE.finditer(t)}
    if _LIST_HEAD.search(t):
        rows = [(int(m.group(1)), f"{m.group(2)}-{m.group(3)}") for m in _LIST_ROW.finditer(t)]
        nums = {n for n, _s in rows}
        for n, s in rows:
            if n - 1 in nums or n + 1 in nums:
                out.setdefault(s, "drawing list")
    return out


def callout_bubbles(drawings: Iterable[dict]) -> List[Tuple[float, float, float, float]]:
    """Detail/section callout bubbles: closed paths of curves, roughly round,
    10-80 pt across (plan_page drawings)."""
    out = []
    for d in drawings or []:
        if sum(1 for it in d.get("items") or [] if it[0] == "c") < 4:
            continue
        x0, y0, x1, y1 = d["rect"]
        w, h = x1 - x0, y1 - y0
        if 10 <= w <= 80 and 10 <= h <= 80 and 0.75 <= w / h <= 1.33:
            out.append((x0, y0, x1, y1))
    return out


def bubble_references(words: Iterable[Tuple], drawings: Iterable[dict]) -> Set[str]:
    """Sheet stems printed INSIDE a callout bubble (directed_words)."""
    bubbles = callout_bubbles(drawings)
    out = set()
    for w in words or []:
        text, x, y = w[0], w[1], w[2]
        m = _TOKEN.match(str(text).strip().upper())
        if m and any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in bubbles):
            out.add(f"{m.group(1)}-{m.group(2)}")
    return out


logger = logging.getLogger(__name__)


def _make_pool(workers: int):
    """The worker pool: spawn (never fork - the parent is a multi-threaded server holding libpdfium and a few GB),
    each worker started fresh with only this module's imports (lib.plan_page, pdfplumber, pypdfium2)."""
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor
    # no max_tasks_per_child: on CPython 3.11 a worker that retires can leave the pool waiting for ever
    # (a measured 49-minute hang on a 110-page set); the pool lives one stage and the words cache is bounded
    return ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"),
                               initializer=_lower_priority)


def _page_bubble_refs(path: str, page_number: int, cached_words=None, cache_dir=None):
    """ONE PAGE'S CALLOUT-BUBBLE SHEET STEMS, read in a worker process: exactly what the serial loop of
    `missing_references` does for a page it opened itself (PlanPage -> directed_words, drawings ->
    bubble_references). Returns (stems or None when the page could not be read, the page's RAW words when
    this worker had to parse them else None, seconds this page took). A page's words are a pdfplumber parse of its whole content
    stream - pure Python, one core - which is what made this stage take minutes; the words the parent
    already holds (lib.plan_page._WORDS) are handed in so a hit is still a hit."""
    import time
    t0 = time.perf_counter()
    from lib import plan_page as _pp
    key = _pp._words_key(path, page_number)
    if cached_words is not None:
        _pp._WORDS.put(key, cached_words)
    pg = None
    try:
        pg = _pp.PlanPage(path, page_number, cache_dir=cache_dir)
        stems = set(bubble_references(pg.directed_words, pg.drawings))
    except Exception as e:                      # not read HERE (it may be the worker's memory): the caller reads it again
        logger.warning("set_health bubble read: page %s was not read by a worker (%r)", page_number, e)
        stems = None
    finally:
        if pg is not None:
            try:
                pg.close()
            except Exception:
                pass
    fresh = None
    if cached_words is None and stems is not None:
        got = _pp._WORDS.get(key)
        fresh = list(got) if got is not None else None
    return stems, fresh, time.perf_counter() - t0


def _memory_headroom_bytes(root: str = "/sys/fs/cgroup", meminfo: str = "/proc/meminfo") -> Optional[int]:
    """Bytes this process can still allocate: the smallest of (cgroup limit - cgroup usage), when the
    container has a limit (v2 `memory.max`, v1 `memory.limit_in_bytes`; "max" or a huge value means none), and
    the host's MemAvailable (/proc/meminfo) or psutil's available memory. None when nothing can be read."""
    import os
    found: List[int] = []
    for lim_f, use_f in (("memory.max", "memory.current"),
                         ("memory/memory.limit_in_bytes", "memory/memory.usage_in_bytes")):
        try:
            raw = open(os.path.join(root, lim_f)).read().strip()
            if raw != "max" and int(raw) < (1 << 50):
                found.append(max(0, int(raw) - int(open(os.path.join(root, use_f)).read().strip())))
                break
        except (OSError, ValueError):
            continue
    try:
        for line in open(meminfo):
            if line.startswith("MemAvailable:"):
                found.append(int(line.split()[1]) * 1024)
                break
    except (OSError, ValueError, IndexError):
        try:
            import psutil
            found.append(int(psutil.virtual_memory().available))
        except Exception:
            pass
    return min(found) if found else None


def _lower_priority() -> None:
    """Worker start-up: below the web server's own threads (Unix nice; a no-op where it is not available)."""
    try:
        import os
        os.nice(10)
    except Exception:
        pass


#: One worker's peak on the heaviest Baily sheets (measured 4.1 GB: pdfplumber holds every char of a plan sheet),
#: with margin. Workers are bounded by what the container can hold if they all meet such a sheet together.
_WORKER_BUDGET_BYTES = int(4.5 * (1 << 30))
_RESERVE_BYTES = 2 << 30
#: with no memory reading at all
_UNKNOWN_MEMORY_WORKERS = 2


def _workers_for_headroom(headroom: Optional[int]) -> int:
    if headroom is None:
        return _UNKNOWN_MEMORY_WORKERS
    return max(0, int((headroom - _RESERVE_BYTES) // _WORKER_BUDGET_BYTES))


def room_for_a_reader() -> bool:
    """Whether one more process that reads drawings fits beside what is promised to the others."""
    from lib import work_memory
    free = _memory_headroom_bytes()
    return _workers_for_headroom(free if free is None else free - work_memory.promised()) >= 1


def _worker_count(n_pages: int) -> int:
    """Processes for the bubble read: SET_HEALTH_WORKERS if set (0 or 1 = the serial loop; an operator's
    choice, taken as given), else the cores this process may use, capped, by the page count, and by the memory
    the container has left (each worker may hold ~4.5 GB on the heaviest sheets)."""
    import os
    raw = os.environ.get("SET_HEALTH_WORKERS")
    if raw is not None and raw.strip() != "":
        try:
            return max(0, min(int(raw), n_pages))
        except ValueError:
            pass
    try:
        cores = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cores = os.cpu_count() or 1
    from lib import work_memory
    free = _memory_headroom_bytes()
    if free is not None:
        free -= work_memory.promised(but="set_health")
    return max(0, min(cores - 1, _MAX_WORKERS, n_pages, _workers_for_headroom(free)))


_MAX_WORKERS = 4
#: a page read that has not come back in this long means the pool is stuck. The slowest page measured is 167 s
#: on an idle PC (Baily, index 45); a 300 s limit fired under load, 600 s is 3.6x the idle figure
_PAGE_TIMEOUT_S = 600
#: and the whole worker read may take no longer than this, then what is unread goes to the serial loop. WORST CASE:
#: the ceiling plus today's serial read of every page (Baily prod 683-1376 s) - about 1.8x today, never a hang
_STAGE_CEILING_S = 600
_MIN_PAGES_FOR_WORKERS = 4


def _bubble_refs_parallel(pages: Sequence[dict], open_page: Callable[[dict], Any]):
    """Per page (in order): the callout-bubble stems, UNREAD for a page no worker read or that could not be opened (the
    caller reads it once more, alone, and names it when that fails too); or None
    when the pages cannot be read in worker processes at all (the caller then runs the serial loop, which
    is the code this replaces). `open_page` is still called in THIS process, once per page and in page
    order, as the serial loop did - it is what fetches a file - and only the page's path and number go
    to a worker."""
    workers = _worker_count(len(pages))
    if workers < 2 or len(pages) < _MIN_PAGES_FOR_WORKERS:
        logger.info("set_health bubble read: serial (workers=%d, pages=%d: %s)", workers, len(pages),
                    "SET_HEALTH_WORKERS or the core count allows fewer than 2" if workers < 2 else "too few pages")
        return None
    from lib import plan_page as _pp
    from lib import work_memory
    try:
        pool = _make_pool(workers)
    except Exception as e:
        logger.warning("set_health bubble read: serial (the worker pool could not start: %r)", e)
        return None
    work_memory.promise("set_health", workers * _WORKER_BUDGET_BYTES)
    futures: List[Any] = []
    keys: List[Any] = []
    out: List[Any] = []
    started = time.monotonic()
    slowest = (0.0, None)
    failed = None
    try:
        for p in pages:
            pg = None
            try:
                pg = open_page(p)
                path, number = getattr(pg, "path", None), getattr(pg, "page_number", None)
                cache_dir = getattr(pg, "_cache_dir", None)
            except Exception:                   # a page that cannot be opened: left to the serial loop
                futures.append(None)
                keys.append(None)
                continue
            finally:
                if pg is not None and hasattr(pg, "close"):
                    try:
                        pg.close()
                    except Exception:
                        pass
            if not isinstance(path, str) or number is None:
                logger.info("set_health bubble read: serial (the page objects are not PlanPages)")
                _stop_pool(pool)
                return None                     # not a PlanPage: only the serial loop knows how to read it
            number = int(number)
            key = _pp._words_key(path, number)
            keys.append(key)
            try:
                futures.append(pool.submit(_page_bubble_refs, path, number, _pp._WORDS.get(key), cache_dir))
            except Exception as e:              # a worker died while the pages were still being handed out: read serially
                failed = failed or e
                futures.append(None)
        for i, (f, key) in enumerate(zip(futures, keys)):
            if f is None:                        # it could not be opened: the serial loop tries it once more, and names it
                out.append(UNREAD)
                continue
            if failed is None:
                left = _STAGE_CEILING_S - (time.monotonic() - started)
                try:
                    stems, fresh, took = f.result(timeout=max(1.0, min(_PAGE_TIMEOUT_S, left)))
                except Exception as e:           # a worker died, hung, or the ceiling passed
                    failed = e
            if failed is not None:               # keep every page that DID finish; the rest are read serially
                got = _finished(f)
                if got is None:
                    out.append(UNREAD)
                    continue
                stems, fresh, took = got
            if took > slowest[0]:
                slowest = (took, i)
            if fresh is not None:
                _pp._WORDS.put(key, fresh)      # the cache the serial loop would have filled
            out.append(UNREAD if stems is None else stems)
        if failed is None:
            logger.info("set_health bubble read: %d worker processes, %d pages, slowest page %.1fs (index %s), "
                        "%.1fs in all", workers, len(pages), slowest[0], slowest[1], time.monotonic() - started)
            _stop_pool(pool, wait=True)
        else:
            n_left = sum(1 for o in out if o is UNREAD)
            logger.warning("set_health bubble read: a worker failed (%r); %d of %d pages read by workers, "
                           "the other %d are read serially", failed, len(pages) - n_left, len(pages), n_left)
            _stop_pool(pool)
        return out
    except BaseException:
        _stop_pool(pool)
        raise
    finally:
        work_memory.give_back("set_health")


class _Unread:
    def __repr__(self):
        return "UNREAD"


#: a page whose worker read did not finish: the serial loop reads it
UNREAD = _Unread()


def _finished(f):
    """A future's result if it is already done and clean, else None."""
    try:
        if f.done() and not f.cancelled() and f.exception() is None:
            return f.result()
    except Exception:
        pass
    return None


def _stop_pool(pool, wait: bool = False) -> None:
    """End the pool and every worker process IT started (never another process): on a normal finish they have
    nothing left to do and are joined; after a failure a stuck worker is terminated, not left holding RAM and CPU."""
    procs = list((getattr(pool, "_processes", None) or {}).values())   # started lazily: read them now
    try:
        pool.shutdown(wait=wait, cancel_futures=True)
    except Exception:
        pass
    for pr in procs:
        try:
            if pr.is_alive():
                if wait:
                    pr.join(timeout=10)
                if pr.is_alive():
                    pr.terminate()
            pr.join(timeout=10)
        except Exception:
            pass


def missing_references(pages: Sequence[dict], present: Set[str],
                       open_page: Optional[Callable[[dict], Any]] = None,
                       tick: Optional[Callable[[int, int], Any]] = None) -> List[dict]:
    """A warning per (referencing sheet, missing sheet). `pages` carry
    raw_text; `open_page` (when given) lets callout bubbles be read from the
    page's geometry - a page that cannot be opened is read by its text alone.

    The pages are independent, and each one's words are a pure-Python pdfplumber parse: when the page
    objects expose their path (lib.plan_page.PlanPage) they are read by a pool of worker processes
    (`_bubble_refs_parallel`), the same function on the same page, and the result is what the serial
    loop below gives, page for page. Anything that stops the pool leaves the serial loop to do it."""
    found: Dict[Tuple[str, str], str] = {}
    unread: List[dict] = []                     # pages whose bubbles failed twice: said to the person, never only logged
    pages = list(pages)
    prefetched = _bubble_refs_parallel(pages, open_page) if open_page is not None else None
    for n, p in enumerate(pages, 1):
        if tick is not None:                     # pages read of the total: the stage's progress bar
            try:
                tick(n - 1, len(pages))
            except Exception:
                pass
        src = p.get("sheet_number") or f"{p.get('file_name')} p{p.get('page_number')}"
        own = sheet_stem(p.get("sheet_number"))
        refs = dict(text_references(p.get("raw_text") or ""))
        if prefetched is not None and prefetched[n - 1] is not UNREAD:
            for s in prefetched[n - 1] or ():
                refs.setdefault(s, "callout bubble")
        elif open_page is not None:
            pg = None
            try:
                pg = open_page(p)
                for s in bubble_references(pg.directed_words, pg.drawings):
                    refs.setdefault(s, "callout bubble")
            except Exception as e:              # a page that cannot be read: text only
                logger.warning("set_health bubble read: %s is read by its text alone (%r)", src, e)
                unread.append({"kind": SHEET_NOT_READ, "sheet": str(src), "subject": f"callouts {p.get('file_name')} p{p.get('page_number')}",
                               "file": p.get("file_name"), "reason": NOTES["callouts"], "floors": [], "structural": False,
                               "trades": [], "own": [], "can_hold": False, "detail": f"{src}: {NOTES['callouts'][0].lower()}{NOTES['callouts'][1:]}"})
            finally:
                if pg is not None and hasattr(pg, "close"):
                    pg.close()
        for s, how in refs.items():
            if s != own and s not in present:
                found.setdefault((str(src), s), how)
    return [{"kind": MISSING_REFERENCED_SHEET, "sheet": src, "subject": s,
             "detail": f"{src} refers to {s} ({how}); {s} is not in the current set"}
            for (src, s), how in sorted(found.items())] + unread


# ── tags read on the mechanical plans ─────────────────────────────────────

_STANDALONE_TAG = re.compile(r"^([A-Z]{1,5}-\d{1,3}[A-Z]?)(?:\(\d+\))?\.?$")
_INNER_TAG = re.compile(r"(?<![A-Z0-9])([A-Z]{1,5}-\d{1,3}[A-Z]?)(?![0-9A-Z])")


def tag_reads(sheet: str, reads: Iterable[Tuple], families: Dict[str, dict]) -> List[dict]:
    """From one mechanical plan's sweep: tags printed there that no schedule
    lists (standalone, tag-shaped reads), and schedule tags inside prose -
    a read that carries a tag and at least two other words."""
    owner = {t: (n, f.get("sheet")) for n, f in families.items() for t in f.get("tags") or []}
    orphans: Dict[str, int] = {}
    out = []
    for r in reads or []:
        text = str(r[0]).strip().upper()
        m = _STANDALONE_TAG.match(text)
        if m:
            if m.group(1) not in owner:
                orphans[m.group(1)] = orphans.get(m.group(1), 0) + 1
            continue
        words = re.findall(r"[A-Z]{2,}", text)
        for t in _INNER_TAG.findall(text):
            if t in owner and len([w for w in words if w not in t]) >= 2:
                name, sched = owner[t]
                out.append({"kind": MENTIONED_UNLOCATED, "sheet": sheet, "subject": t,
                            "family": name, "schedule_sheet": sched,
                            "at": [round(float(r[1]), 1), round(float(r[2]), 1)],
                            "detail": f"{t} is mentioned in a note on {sheet} "
                                      f"({str(r[0]).strip()!r}); a mention, never counted"})
    joined = {part: tag for n, f in families.items() for tag in f.get("tags") or []
              if "/" in tag for part in tag.split("/")}
    for t, n in sorted(orphans.items()):
        if t in joined:
            # the schedule prints it, joined to another mark: that is not "no schedule lists it"
            out.append({"kind": PLAN_TAG_NOT_IN_SCHEDULE, "sheet": sheet, "subject": t,
                        "detail": f"{t} is printed {n} time(s) on {sheet}; the schedule lists it only joined "
                                  f"as {joined[t]!r}, so it is not counted on its own"})
            continue
        out.append({"kind": PLAN_TAG_NOT_IN_SCHEDULE, "sheet": sheet, "subject": t,
                    "detail": f"{t} is printed {n} time(s) on {sheet} but no schedule lists it"})
    return out


def unreconciled(families: Dict[str, dict]) -> List[dict]:
    """A schedule with no identifier column: never skipped silently."""
    return [{"kind": FAMILY_NOT_RECONCILED, "sheet": f.get("sheet"), "subject": n,
             "detail": f"{n}: {NOT_RECONCILED}"
                       + (f" - {f['why_not']}" if f.get("why_not") else "")}
            for n, f in sorted(families.items()) if not f.get("tags") and not f.get("ambiguous")]


def not_located(families: Dict[str, dict], located: Set[str]) -> List[dict]:
    """Schedule tags no mechanical plan shows as a symbol."""
    return [{"kind": SCHEDULE_TAG_NOT_LOCATED, "sheet": f.get("sheet"), "subject": t,
             "family": n, "detail": f"{t} ({n}): the schedule lists it; its symbols "
                                    f"were not located"}
            for n, f in sorted(families.items()) for t in f.get("tags") or [] if t not in located]


def duplicates(track: str, pages: Sequence[dict]) -> List[dict]:
    seen: Dict[str, List[str]] = {}
    for p in pages:
        sn = str(p.get("sheet_number") or "").strip().upper()
        if sn:
            seen.setdefault(sn, []).append(f"{p.get('file_name')} p{p.get('page_number')}")
    return [{"kind": DUPLICATE_SHEET_NUMBER, "sheet": sn, "subject": sn, "track": track,
             "detail": f"{sn} is current twice on the {track} track: {', '.join(v)}"}
            for sn, v in sorted(seen.items()) if len(v) > 1]


def not_sure_numbers(track: str, pages: Sequence[dict]) -> List[dict]:
    return [{"kind": SHEET_NUMBER_NOT_SURE, "sheet": p["sheet_number"], "subject": f"{p.get('file_name')} p{p.get('page_number')}", "track": track,
             "detail": f"{p.get('file_name')} p{p.get('page_number')} is shown as {p['sheet_number']}, and that is not sure: "
                       f"{p.get('sheet_number_doubt') or SEVERAL_NUMBERS}"}
            for p in pages if p.get("sheet_number_sure") is False and p.get("sheet_number")]


def floors_on_two_plans(tracks: Iterable[Tuple[str, Sequence[dict]]]) -> List[dict]:
    """TWO FILES' PLANS OF ONE FLOOR, BOTH IN USE, because a new issue replaces a sheet by its NUMBER and the older page's number
    is not its own: it is printed under a number that other pages of its file carry too, or that is not sure. Which of the two
    counts is not known, so both sheets are named; nothing is dropped. Two plans of one floor also belong together (its east and
    its west half, building A and building B, the partition plan and the dimension plan): two titles are asked about when they name
    the same FLOORS, read by the one reader of titles, and neither has a word for a part or for another plan that the other lacks."""
    from lib import plan_sheet_ledger as ledger
    from lib.plan_sheet_roles import title_levels

    out: List[dict] = []
    for track, pages in tracks:
        named: Dict[tuple, int] = {}
        for p in pages:
            k = (str(p.get("file_id")), sheet_stem(p.get("sheet_number")) or str(p.get("sheet_number") or ""))
            named[k] = named.get(k, 0) + 1
        plans = []
        for p in pages:
            title = re.sub(r"\bFLR?\b\.?", "FLOOR", _DATED.sub(" ", str(p.get("sheet_title") or "").upper()))      # "2026-01-02" names no floor
            floors = frozenset(title_levels(title))
            if not floors or not re.search(ledger._FLOOR_PLAN, title) or ledger.not_its_floors_plan(title):
                continue
            number = str(p.get("sheet_number") or "")
            loose = p.get("sheet_number_sure") is False or not looks_like_a_sheet_number(number) \
                or named[(str(p.get("file_id")), sheet_stem(number) or number)] > 1
            plans.append((p, floors, loose, _which_plan(title)))
        for i, (a, fa, la, (wa, ta)) in enumerate(plans):
            for b, fb, lb, (wb, tb) in plans[:i]:
                if not (fa & fb and (la or lb)) or str(a.get("file_id")) == str(b.get("file_id")) or a.get("discipline") != b.get("discipline"):
                    continue
                if fa != fb or wa != wb or ta and tb and ta != tb:
                    continue
                told = " and ".join(f"{p.get('sheet_number') or 'a sheet with no number'} ({p.get('file_name')} p{p.get('page_number')})" for p in (b, a))
                what = (f"Two plans of {floors_said(sorted(fa & fb))} are in use, and it is not sure which one counts: {told}. "
                        f"Is the older one replaced?")
                where = f"{a.get('file_name')} p{a.get('page_number')} / {b.get('file_name')} p{b.get('page_number')}"
                out.append({"kind": SHEET_NOT_READ, "sheet": str((a if la else b).get("sheet_number") or "no number"), "track": track, "subject": f"twice {where}",
                            "file": (a if la else b).get("file_name"), "reason": what, "floors": sorted(fa & fb), "structural": False,
                            "trades": [], "own": sorted(ledger.sheet_trades(b if la else a) or ()), "only": [], "can_hold": False, "detail": what})
    return out


_MONTH = r"(?:JAN|FEB|MAR|APR|MAY|JUNE?|JULY?|AUG|SEPT?|OCT|NOV|DEC)[A-Z]*\.?"
_DATED = re.compile(r"(?:\b(?:DATED?|AS\s+OF)\b[:.\s]*)?(?:\b\d{1,2}([./-])\d{1,2}\1(?:\d{4}|\d{2})\b|\b(?:19|20)\d\d-\d\d-\d\d\b|"
                    r"\b" + _MONTH + r"\s*\d{1,2}(?:ST|ND|RD|TH)?,?\s*(?:19|20)\d\d\b|\b\d{1,2}\s+" + _MONTH + r",?\s*(?:19|20)\d\d\b)")


#: words that make a plan another plan of the same floor, or a part of it: two titles are asked about only when they have the same of them.
#: Every other word ("REVISED", "ISSUED FOR PERMIT", "CONSTRUCTION") leaves it the same plan: asked once too often is better than two
#: plans of one floor in silence.
_OTHER_PLAN = frozenset("""EXISTING PARTITION DIMENSION DIMENSIONED SIGNAGE SLAB EDGE EQUIPMENT DUCT DUCTWORK PIPING SANITARY WASTE VENT WATER GAS STORM
    DRAINAGE STANDPIPE ALARM FRAMING FOUNDATION REINFORCING REINFORCEMENT REBAR SHORING FORMWORK COLUMN WALL INSULATION WATERPROOFING FLOORING TILE MILLWORK
    DOOR WINDOW HARDWARE SECURITY DATA TELECOM ACOUSTIC GROUNDING LANDSCAPE PLANTING PAVING LAYOUT FIXTURE
    EAST WEST NORTH SOUTH FRONT REAR LEFT RIGHT PARTIAL HALF CORE MATCHLINE STAIR ELEVATOR LOBBY APARTMENT RETAIL GARAGE PARKING COMMERCIAL RESIDENTIAL
    PODIUM ANNEX COURTYARD TERRACE COLOR COLOUR AMENITY AMENITIES""".split())
_TRADE_PLAN = {"MECHANICAL": "ME", "HVAC": "ME", "PLUMBING": "PL", "SPRINKLER": "SP", "ELECTRICAL": "EL", "STRUCTURAL": "ST"}
#: "BUILDING A", "PART 2", "AREA C", "SITE 1", "LOT 12"; "PLAN A" ("PLAN A-101" is a sheet, "PLAN 1/4" a scale); "1 OF 2" (of a plan: the
#: sheets of a set are numbered the same way); a fire protection plan
_PART_OF = re.compile(r"\b(BUILDING|BLDG|TOWER|WING|PART|AREA|ZONE|SECTOR|SEGMENT|SITE|PHASE|OPTION|ALTERNATE|TYPE|UNIT|SIDE)S?\b\.?(?:\s*(?:NO\b\.?|#))?(?:\s*([A-Z]|\d{1,2}|I{2,3})\b)?")
_MORE_PARTS = (re.compile(r"\b(LOT)S?\b\.?\s*(?:NO\b\.?|#)?\s*(\d{1,4})\b"), re.compile(r"\b(PLAN)(?:\s*[-–—]\s*|\s+)(?:NO\b\.?|#)?\s*([A-Z]|\d)\b(?![-.]?\w|\s*[/:=\"'’])"),
               re.compile(r"(?<!\bSHEET )(?<!\bPAGE )(?<!\bDWG )(?<!\bDRAWING )\b(\d{1,2})\s+(OF\s+\d{1,2})\b"), re.compile(r"\b(FIRE)[\s-]+(PROTECTION)\b"))


def _which_plan(title: str) -> Tuple[frozenset, frozenset]:
    """(what the title says of the plan that another plan of the same floor would not say, the trades it names)"""
    words = {w for t in re.findall(r"[A-Z]+", title) for w in (t, t[:-1] if t.endswith("S") else t)}
    parts = {("BUILDING" if m[1] == "BLDG" else m[1], m[2] or "") for m in _PART_OF.finditer(title)} | {m.groups() for r in _MORE_PARTS for m in r.finditer(title)}
    return frozenset(words & _OTHER_PLAN | parts), frozenset(v for k, v in _TRADE_PLAN.items() if k in words)


def unpaired_mechanical(track: str, unpaired: Sequence[dict]) -> List[dict]:
    return [{"kind": MECHANICAL_WITHOUT_ARCHITECTURAL, "sheet": p.get("sheet_number"),
             "subject": p.get("sheet_number"), "track": track,
             "detail": (f"{p.get('sheet_number')} ({p.get('sheet_title')}) is numbered outside the "
                        "M-1xx.yy plan series and is read by its printed floor title: its tag symbols "
                        "are counted at building scope (count confirmed, placement not proven); no "
                        "per-apartment figure"
                        + (f"; its title names floors {', '.join((p.get('sheet_reading') or {}).get('levels'))}"
                           ": counted once for each only when one drawing carries that title (a typical "
                           "floor), else refused"
                           if len((p.get("sheet_reading") or {}).get("levels") or []) > 1 else "")
                        if p.get("generic_numbering") else
                        f"{p.get('sheet_number')} has no architectural partner: its symbols "
                        f"are counted at sheet scope; no per-apartment figure")}
            for p in unpaired or []]


SCHEDULE_ROW_MISSING = "schedule_identifier_not_in_rows"


def schedule_rows_missing(schedules: Sequence[dict]) -> List[dict]:
    """A SCHEDULE ROW THE TABLE READ LEFT OUT IS NEVER SILENT. Every identifier
    the sheet prints in a schedule's own region (plan_text.missing_row_ids,
    stored on the schedule as `missing_ids`) that is not in the rows is an
    item naming it: Baily's M-600.00 PTAC-15 (45 units) sat under the last
    ruled line and was dropped with nothing said."""
    out = []
    for s in schedules or []:
        for ident in s.get("missing_ids") or []:
            out.append({"kind": SCHEDULE_ROW_MISSING, "sheet": s.get("sheet_number"),
                        "subject": str(ident), "family": s.get("name"),
                        "detail": f"{ident} is printed in the {s.get('name') or 'schedule'} region of "
                                  f"{s.get('sheet_number')} but is not in the rows read from it: that "
                                  "row is missing, so nothing counts it"})
    return out


#: a family whose schedule was read from a picture of it (lib.plan_records.schedule_proven)
READ_FROM_PICTURE = "schedule_read_from_picture"
#: what one mark's row of a schedule's picture reading says, and what a picture copy of a proven schedule adds
PICTURE_READS = "schedule_picture_reads"
PICTURE_ALSO = "schedule_picture_lists_more"


def picture_says(noun: str) -> str:
    return f"The {noun} list was read from a picture of the schedule. Check it against the drawing."


def _picture_rows(name: str, f: dict) -> List[dict]:
    """The items a family's picture readings add, mark by mark: shown, never used."""
    reads, check = "The picture of the schedule reads ", " Check it against the drawing."
    out: List[dict] = []

    def item(kind: str, mark: str, detail: str) -> None:
        out.append({"kind": kind, "sheet": f.get("sheet"), "subject": mark, "family": name, "detail": detail})
    for mark, said in sorted((f.get("reads") or {}).items()):
        item(PICTURE_READS, mark, f"{reads}{said}.{check}")
    for mark in sorted(f.get("picture_marks") or []):
        item(PICTURE_READS, mark, f"{mark} was read from a picture of the schedule.{check}")
    for mark, (theirs, own) in sorted((f.get("differs") or {}).items()):
        item(PICTURE_READS, mark, f"{reads}{theirs}. The schedule's own text reads {own}.{check}")
    if f.get("other_table_lists"):
        item(PICTURE_ALSO, name, f"Another table under this heading also lists {', '.join(f['other_table_lists'])}, "
                                 f"which the table read does not.{check}")
    if f.get("also_listed"):
        item(PICTURE_ALSO, name, f"The picture of the schedule also lists {', '.join(f['also_listed'])}, which its "
                                 f"own text does not.{check}")
    return out


def picture_check(items: Sequence[dict], families: Dict[str, dict]) -> List[dict]:
    """The set's health where a schedule was read from a picture: it says so, shows what the picture reads, and
    nothing is said to be absent, complete or in disagreement - only to be checked."""
    picture = {n: f for n, f in families.items() if f.get("picture")}
    added: List[dict] = []
    for name, f in sorted(families.items()):
        noun = f.get("kind") or "equipment"
        if name in picture:
            added.append({"kind": READ_FROM_PICTURE, "sheet": f.get("sheet"), "subject": name, "family": name,
                          "kind_of": noun, "detail": picture_says(noun)})
        added += _picture_rows(name, f)
    openings = any(f.get("kind") for f in picture.values())
    equipment = any(not f.get("kind") for f in picture.values())
    out = list(added)
    for it in items:
        kind, mark, fam = it.get("kind"), it.get("subject"), it.get("family")
        if fam in picture or mark in ((families.get(fam) or {}).get("picture_marks") or ()):
            if kind == "schedule_qty_disagrees":        # no figure was taken off the picture to disagree with
                continue
            if kind in (SCHEDULE_TAG_NOT_LOCATED, "schedule_tag_not_proven"):
                it = dict(it, detail=f"{mark}: check the schedule against the drawing - no tag for it was read "
                                     f"on the plans")
        if kind == PLAN_TAG_NOT_IN_SCHEDULE:
            mech = str(it.get("sheet") or "").upper().startswith("M")
            if equipment if mech else openings:
                it = dict(it, detail=f"{mark} is printed on {it.get('sheet')} and was not read from the picture of "
                                     f"the schedule: check the schedule against the drawing")
        out.append(it)
    return out


def sheets_not_read(tracks: Dict[str, dict]) -> List[dict]:
    """One item per sheet step that failed, from the pass's track summaries."""
    return [{"kind": SHEET_NOT_READ, "sheet": f.get("sheet"), "track": track,
             "subject": f"{f.get('step')} {f.get('file_name')} p{f.get('page_number')}",
             "detail": f.get("why"), **{k: list(f[k]) for k in ("floors", "on") if f.get(k)}}
            for track, s in sorted((tracks or {}).items()) for f in (s or {}).get("sheet_failures") or []]


# ── ONE LIST OF THE SHEETS NOT READ ─────────────────────────────────────
# Every step's failed sheet (and the structure step's) is a sheet_not_read item. The takeoff and its exports, the clash
# list, the 3D model and the card's per-trade lines all read THAT list: a total never stands without the sheet's name.

#: a sheet whose floor is not known for sure, or that nothing uses; said in place of "could not be read"
NOTES = {"caption": "The sheet is used. Floor name read from the drawing's caption", "title": "Title could not be read",
         "conflict": "Its title is read two ways", "cut": "Part of its title could not be read",
         "failed": "The page could not be read", "unused": "Not used", "second": "A second set of floor plans",
         "floor": "Which floor it shows cannot be told", "one_set": "Its framing is not counted in every drawing set",
         "one_step": "Not every quantity is counted from it", "by_drawing": "Its floors are read from its drawings",
         "gap": "No plan is used for a floor", "twice": "Two plans of a floor are in use", "paper": "Papers, not drawings",
         "uncounted": "No fixture is counted from it", "later": "Not read for this drawing set yet",
         "callouts": "Its callout bubbles could not be read, so a missing sheet they point to may not be named"}

#: said of a sheet that IS used
_USED_STEPS = ("twice", "caption", "callouts", "floor", "one_set", "one_step", "by_drawing")
_TRADE_WORD = {"A": "architectural", "M": "mechanical", "P": "plumbing", "S": "structural"}


#: the quantity a sheet is about, as the takeoff names it (lib.plan_takeoff_plain.TRADE_NAME)
_ONLY = {"fixtures": ["Plumbing"], "stacks": ["Plumbing pipes (stacks)"]}


_LEVEL_WORD = {"subcellar": "sub-cellar", "bulkhead_top": "roof of the bulkhead"}


def floors_said(floors: Sequence[str]) -> str:
    """"floors 3, 4 and the roof"."""
    nums = [f for f in floors if f.isdigit()]
    out = [("floor " if len(nums) == 1 else "floors ") + ", ".join(nums)] if nums else []
    out += [f if re.match(r"level \d", f) else f"the {_LEVEL_WORD.get(f, f.replace('_', ' '))}" for f in floors if not f.isdigit()]
    return out[0] if len(out) == 1 else ", ".join(out[:-1]) + " and " + out[-1]


def title_items(pages: Iterable[dict], tracks: Optional[Sequence] = None, levels: Sequence[str] = (),
                answered: Iterable[str] = (), included: Iterable[str] = (), fixture_rows: Optional[Sequence[dict]] = None) -> List[dict]:
    """What the ledger of sheets (lib.plan_sheet_ledger) says: one item per current sheet that is not read or not used
    (and a used one whose floor is named only by a drawing's caption), and one per trade that has no used plan for a
    floor the building has. With several drawing sets an item that is not true of all of them alike carries its set in
    "track": only that set's totals are "at least" for it."""
    from lib import plan_sheet_ledger as ledger

    out = []
    tracks = [(t, list(ps)) for t, ps in tracks] if tracks is not None else None
    entries, gaps = ledger.read(pages, tracks, levels, answered, included, fixture_rows)
    n_sets = len(tracks or ())
    for e in entries:
        step = e["step"]
        if not step:
            continue
        p = e["page"]
        where = f"{p.get('file_name')} p{p.get('page_number')}"
        what = e["what"]
        for lead in (f"{e['name']}: ", f"{e['name']} "):
            what = what[len(lead):] if what.startswith(lead) else what
        if step in ("caption", "title"):
            what, detail = NOTES[step], f"{e['name']}: {NOTES[step]}"
        elif step == "second":
            detail = what
        elif step == "paper":
            detail = f"{where}: {NOTES[step].lower()}"
        else:
            detail = f"{e['name']}: {what}." + ("" if step in _USED_STEPS else " Not used.")
        short = e["short"]
        alike = step == "paper" or n_sets < 2 or (len(short) == n_sets and len({tuple(v) for v in short.values()}) == 1)
        for track, trades in ([(None, e["trades"])] if alike or not short else short.items()):
            if step == "one_set" and track is not None and track not in e["not_in"]:
                continue               # nothing to say of the set that uses it
            out.append({"kind": SHEET_NOT_READ, "sheet": e["name"], "track": track, "subject": f"{step} {where}",
                        "file": p.get("file_name"), "reason": what, "floors": e["floors"], "structural": e["structural"],
                        "trades": trades, "own": sorted(e["own"] or ()), "only": _ONLY.get(e.get("only") or "", []), "can_hold": bool(trades), "detail": detail})
    alike_gaps = {(g["trade"], tuple(g["floors"]), g["roof"]) for g in gaps}
    alike_gaps = {k for k in alike_gaps if n_sets < 2 or sum((g["trade"], tuple(g["floors"]), g["roof"]) == k for g in gaps) == n_sets}
    seen = set()
    for g in gaps:
        t, floors, k = g["trade"], g["floors"], (g["trade"], tuple(g["floors"]), g["roof"])
        if k in alike_gaps and k in seen:
            continue
        seen.add(k)
        track = None if k in alike_gaps else g["track"]
        # a bulkhead with no plan of its own is said of every trade; only architectural and structural totals are "at
        # least" for it (what stands in a bulkhead for the others is drawn on the floors below and the roof)
        aside = [f for f in floors if f in ledger._ON_THE_ROOF and t not in ledger.BULKHEAD_SHORT]
        for part, short, name in (([f for f in floors if f not in aside], True, "plans"), (aside, False, "bulkhead plan")):
            if not part:
                continue
            word, said = _TRADE_WORD[t], floors_said(part)
            detail = f"No {word} plan is used for {said}: what is there is not counted"
            if not short and g["roof"]:       # a used roof plan may well draw it, in shapes no words name
                detail = f"No {word} plan is titled for {said}: check that the roof plan shows it"
            # another drawing set's sheet IS titled for it: named, so nobody is sent to look on the roof
            there = sorted({g["elsewhere"][f] for f in part if f in (g.get("elsewhere") or {})})
            if there:
                detail = (f"No {word} plan of this drawing set is used for {said}: {', '.join(there)} of another drawing set "
                          f"{'is' if len(there) == 1 else 'are'} titled for it")
            out.append({"kind": SHEET_NOT_READ, "sheet": f"the {word} {name}", "track": track,
                        "subject": f"gap {t} {name}", "file": None, "reason": f"no {word} plan is used for {said}",
                        "floors": part, "structural": t == "S", "trades": [t] if short else [], "own": [t],
                        "can_hold": short, "detail": detail})
    return out + floors_on_two_plans(tracks or ())


def later_items(pages: Iterable[dict], late: Dict[str, Dict[str, str]]) -> List[dict]:
    """One item per sheet a drawing set holds now that the last reading did not read for it ({set: {page id: sheet number}}). A
    floor's plan leaves its own trade's totals short in that set until the next reading takes it in; a notes or a schedule sheet none."""
    from lib import plan_sheet_kind as K
    from lib import plan_title_floors as TF
    from lib.plan_sheet_ledger import purpose_of
    by_id = {str(p.get("_id")): p for p in pages}
    said = NOTES["later"]
    # a plan of the trade holds equipment; a notes, schedule or detail sheet does not
    plan = {k: not p.get("sheet_title") or (TF.sheet_role(str(p["sheet_title"])) == "plan" and not K.part_why(p) and not purpose_of(p["sheet_title"]))
            for k, p in by_id.items()}
    return [{"kind": SHEET_NOT_READ, "sheet": sheet or _where(by_id[k]), "track": track, "file": by_id[k].get("file_name"),
             "subject": f"later {track} {_where(by_id[k])}", "trades": ["M"] if plan[k] else [], "own": ["M"], "can_hold": plan[k], "floors": [],
             "reason": said, "detail": f"{sheet or _where(by_id[k])}: {said[0].lower()}{said[1:]}"}
            for track, ids in sorted(late.items()) for k, sheet in ids.items() if k in by_id]


def _where(p: dict) -> str:
    return f"{p.get('file_name')} p{p.get('page_number')}"


#: what a sheet's own reason comes to, said of several sheets at once: (how the reason reads, the words for them all)
_ALIKE = ((r"which floor it shows cannot be told", "which floor each shows cannot be told from its title"),
          (r"its title says .*, which is no numbered floor", "their titles name floors by no number the app can place"),
          (r"^\d+ current .* sheets", "more than one current sheet carries the same number"),
          (r"is claimed by more than one architectural plan", "more than one architectural plan is titled for the same floor"),
          (r"is not shown to be (?:the floor's own|a) plan", "they are not shown to be their floors' own plans"),
          (r"its title says .* and whether the rest of its floor", "their titles count sheets, and whether each floor is whole cannot be told"),
          (r"names no (?:level|floor)", "their titles name no floor"),
          (r"^it shows only part of its floor$", "they show only parts of their floors"),
          (r"no architectural plan is used under its number", "no architectural plan is used under their numbers, and they are read only beside one"),
          (r"has no mechanical partner|with no mechanical partner", "no mechanical plan carries their numbers"),
          (r"titled as an? .* plan under an? .* sheet's number", "they are titled as one trade's plans under another trade's numbers: no step reads them"),
          (r"under an? \w+ sheet's number", "they are titled as floor plans under another trade's numbers: no step reads them"),
          (r"its title says [A-Z ]+, so it is not shown", "a word in their titles says they are no floor's plan"),
          (r"is a plan of a level but its number", "their numbers are not read as plan numbers"),
          (r"looks like a mechanical plan, but its number is not in the plan series",
           "they are titled as mechanical plans, but are numbered another way than the set's plans, so they are not counted"))


def _reason_of(u: dict) -> str:
    """What makes two sheets' troubles one, in words for several of them: a sheet's own title and number are no part of it."""
    said = str(u.get("reason") or u["note"])
    for rx, words in _ALIKE:
        if re.search(rx, said):
            return words
    return re.sub(r"^titled (?:'.*?'|\".*?\"): ", "", said)


def _listed(names: Sequence[str]) -> str:
    return ", ".join(names[:8]) + (f" and {len(names) - 8} more" if len(names) > 8 else "")


def _what(u: dict) -> str:
    """The label of a grouped line: papers are counted, their page marks name nothing."""
    n = len(u["sheets"])
    return f"{n} page{'s' if n != 1 else ''}" if u["step"] == "paper" else _listed(u["sheets"])


def grouped(unread: Sequence[dict]) -> List[dict]:
    """The lines a screen or a sheet says: the ledger's sheets one line per file and reason (papers, one line in all), so
    a set of 200 pages says a handful of lines. Each line keeps every sheet's name in "sheets". A sheet a step failed to
    read stays its own line."""
    by: Dict[tuple, dict] = {}
    out: List[dict] = []
    for u in unread:
        step = u["step"]
        if not u.get("note"):
            out.append(dict(u, sheets=[u["sheet"]]))
            continue
        if step == "paper":
            key: tuple = (step,)
        elif step in ("second", "twice"):
            key = (step, u.get("reason"), u.get("track"))
        elif step == "gap":
            key = (step, u["sheet"], u.get("track"))
        else:
            key = (step, u.get("file"), None if step == "conflict" else _reason_of(u),
                   u["sheet"] if step == "conflict" else None, tuple(u.get("trades") or ()), tuple(u.get("only") or ()), u["quantity"], u.get("track"))
        g = by.get(key)
        if g is None:
            g = by[key] = dict(u, sheets=[], reasons=[], trades=list(u.get("trades") or []), own=list(u.get("own") or []),
                               floors=list(u.get("floors") or []))
            out.append(g)
        g["sheets"].append(u["sheet"])
        g["reasons"].append(str(u.get("reason") or u["note"]))
        g["quantity"] = g["quantity"] or u["quantity"]
        for k in ("trades", "own", "floors"):
            g[k] += [v for v in u.get(k) or [] if v not in g[k]]
    # drawings sent one sheet to a file: what is one line in one file is one line here
    alone: Dict[tuple, dict] = {}
    for key, g in list(by.items()):
        if len(g["sheets"]) != 1 or key[0] in ("paper", "second", "gap", "conflict", "twice"):
            continue
        first = alone.setdefault((key[0],) + key[2:], g)
        if first is g or g["sheets"][0] in first["sheets"]:
            continue                       # two files' sheets of one number stay apart, each with its file
        first["sheets"] += g["sheets"]
        first["reasons"] += g["reasons"]
        first["file"] = None
        for k in ("trades", "own", "floors"):
            first[k] += [v for v in g[k] if v not in first[k]]
        out[:] = [x for x in out if x is not g]
        del by[key]
    for g in by.values():
        n = len(g["sheets"])
        if g["step"] == "paper":
            g["why"] = f"{NOTES['paper']} ({n} page{'s' if n != 1 else ''})"
        elif n > 1 and g["step"] not in ("second", "gap", "twice"):
            alike = _reason_of(g)          # words for several sheets not used, when there are any; else the reason they share
            names = _listed([str(s).replace(f"{g.get('file')} ", "", 1) for s in g["sheets"]])
            g["why"] = (f"{g['file']}: " if g.get("file") else "") + f"{n} sheets ({names}): " + (
                alike if len(set(g["reasons"])) > 1 or (alike in dict(_ALIKE).values() and g["step"] not in _USED_STEPS)
                else _of_several(g["reasons"][0]) if g["step"] == "uncounted" else re.sub(r"\bno step reads it$", "no step reads them", g["reasons"][0]))
            if g["step"] not in _USED_STEPS:       # its floor is read from its caption, and it IS used
                g["why"] += ". Not used."
    return out


def _of_several(why: str) -> str:
    """What is said of one sheet whose fixtures are not counted, said of several."""
    why = re.sub(r"\bfrom it$", "from them", re.sub(r"^its\b", "their", why))
    return re.sub(r"^it could not be read for its\b", "they could not be read for their", re.sub(r"^it (mark|print)s\b", r"they \1", why))


#: steps whose failure leaves no quantity short (they draw; they do not count)
_NO_QUANTITY = ("stairs", "level")


def structure_not_read(results: Dict[str, dict], error: Optional[BaseException] = None,
                       tracks: Sequence[str] = ()) -> List[dict]:
    """The structure step's items: its failed sheets per track, or (the whole step failed) one per track."""
    if error is not None:
        return [{"kind": SHEET_NOT_READ, "sheet": "the structural sheets", "track": t, "subject": "framing all sheets",
                 "detail": f"the structural sheets could not be read ({type(error).__name__})"} for t in tracks]
    return sheets_not_read({t: (r or {}).get("summary") or {} for t, r in (results or {}).items()})


def unread_list(items: Iterable[dict]) -> List[dict]:
    """[{"sheet", "step", "track", "why", "quantity"}], one per page, step and track, from stored health items. Two pages
    may carry one number, in two files or in one: each is named."""
    out, seen = [], set()
    for it in items or ():
        if it.get("kind") != SHEET_NOT_READ:
            continue
        step = (str(it.get("subject") or "").split() or ["plan"])[0]
        name = str(it.get("sheet") or "").strip() or " ".join(str(it.get("subject") or "a sheet").split()[1:])
        key = (name, str(it.get("subject") or ""), it.get("track"))
        if key not in seen:
            seen.add(key)
            out.append({"sheet": name, "step": step, "track": it.get("track"),
                        "why": str(it.get("detail") or f"{name} could not be read"),
                        "quantity": step not in _NO_QUANTITY and it.get("can_hold", True)})
            if step == TWICE:
                out[-1].update(floors=list(it.get("floors") or []), on=list(it.get("on") or it.get("floors") or []))
            if step in NOTES:
                out[-1].update(note=NOTES[step], floors=list(it.get("floors") or []), structural=bool(it.get("structural")),
                               trades=list(it.get("trades") or []), own=list(it.get("own") or []), only=list(it.get("only") or []), file=it.get("file"),
                               reason=it.get("reason"))
    return out


def _named(u: dict) -> str:
    """"sheet M-203.00", or what a line is about when that is no sheet: "the structural plans"."""
    w = _what(u)
    return w if w.startswith("the ") or u["step"] == "paper" else f"sheet {w}"


def _why_of(u: dict) -> str:
    """The reason beside the name: the name is not said again in it ("M-203.00: M-203.00: ...")."""
    why, lead = str(u["why"]), f"{_what(u)}: "
    return why[len(lead):len(lead) + 1].upper() + why[len(lead) + 1:] if why.startswith(lead) else why


def add_to_clash(payload: dict, items: Iterable[dict]) -> dict:
    """The clash list as it is served (lib.plan_clash.route_payload), naming every sheet not read among what was not checked: its
    own entries' keys, which the screen and the workbook read."""
    out = dict(payload)
    said = [str(n) for n in out.get("not_checked") or []]
    more = [{"what": _named(u), "why": _why_of(u), "track": u["track"], "level": None}
            for u in grouped(unread_list(items)) if u.get("note") or not any(u["sheet"] in n for n in said)]
    if more:
        out["not_checked"] = more + list(out.get("not_checked") or [])
        if "not_checked" in (out.get("summary") or {}):
            out["summary"] = dict(out["summary"], not_checked=len(out["not_checked"]))
    return out


def add_to_model(summary: dict, items: Iterable[dict]) -> dict:
    """The 3D model's answer, naming every sheet not read: on its track, or in the reason when no model is shown. A floor with two drawings on one sheet is
    in the model with both, and is said where a model says what it does with its floors (`typical`)."""
    unread = grouped(unread_list(items))
    both = [u for u in unread if u["step"] == TWICE]
    if both:
        unread = [u for u in unread if u["step"] != TWICE]
        said = lambda u: drawn_twice(u.get("floors") or [], then="it is shown twice here")      # noqa: E731
        say = lambda t: [f"Sheet {u['sheet']}: {said(u)[:1].upper()}{said(u)[1:]}." for u in both if u["track"] in (None, t.get("track"))]      # noqa: E731
        summary = dict(summary, tracks=[dict(t, typical=list(t.get("typical") or []) + say(t)) if say(t) else t for t in summary.get("tracks") or []])
    if not unread:
        return summary
    out = dict(summary, not_read=[{"what": _what(u), "why": u["why"]} for u in unread])
    out["tracks"] = [dict(t, refused=list(t.get("refused") or []) + [{"what": _what(u), "why": u["why"]}
                          for u in unread if u["track"] in (None, t.get("track"))]) for t in out.get("tracks") or []]
    if not out["tracks"]:
        out["reason"] = "; ".join([x.rstrip(".") for x in [out.get("reason")] if x] + [u["why"].rstrip(".") for u in unread])
    return out


def dedupe(items: Iterable[dict]) -> List[dict]:
    out, seen = [], set()
    for it in items:
        k = (it.get("kind"), str(it.get("sheet")), str(it.get("subject")), it.get("track"))
        if it.get("class") is not None:         # (a mark can have several lines on one sheet, each of another thing)
            k += (it["class"], it.get("page_id"), str(it.get("detail")), str(it.get("ledger") or ""))
        if k not in seen:
            seen.add(k)
            out.append(it)
    return out
