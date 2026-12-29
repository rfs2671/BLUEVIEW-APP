"""Which server reads drawings: this one, another one, or only this and nothing else.

ONE SETTING, read here and nowhere else: the environment variable PLAN_READING.

    unset / "web"   the web server answers people AND reads drawings, as it always did.
    "off"           the web server queues readings and shows how far they are, and never reads.
    "reader"        a server that ONLY reads: it takes readings from the same queue, answers one health address, and
                    starts none of the web app's jobs (no scheduler, WhatsApp, reminder, billing or mail).
    any other word  the server does not start: a misspelt "reader" would be a second whole web app.

Everything in this file is used in "off" and "reader" only. With the setting unset no line here writes or decides anything.

HOW SEVERAL READERS SHARE THE WORK (all of it in the database, so they need not know each other):

    plan_run_queue     a reading is taken by one filtered write (lib.run_queue.claim_next), for a time, and that time is
                       renewed. A reader that dies stops renewing: another one takes the reading.
    plan_run_slots     "lock:..." rows: who looks after the bars (one reader), who reads the sheets of a project (one
                       reader a project), who is choosing the next reading; "service:..." and "scan:..." rows: the calls
                       on their way to the paid services, together never more than SERVICE_CALLS.
    plan_readers       one row a reader: when it was last there and how many readings it takes at once.

A reader whose time ran out (it stood still, or lost the database) stops its reading and writes nothing: the reading is
somebody else's by then.
"""
from __future__ import annotations

import asyncio
import contextlib
import heapq
import logging
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from pymongo.errors import DuplicateKeyError

from lib import page_clock

logger = logging.getLogger(__name__)

SETTING = "PLAN_READING"
WEB, OFF, READER = "web", "off", "reader"

LOCKS = "plan_run_slots"
READERS = "plan_readers"
#: how a reader's name begins, in every row it owns: what it leaves behind when it dies is told apart by it
PREFIX = "reader:"

#: a reader's hold on a reading or a file. Longer than the web server's own (120 and 180 s): two servers live side by side
#: here for good, and one that stood still for two minutes is not dead
LEASE_SECONDS = 300
BEAT_SECONDS = 20
#: a reader not heard of for so long is not counted
GONE_SECONDS = 90
#: who looks after the bars and what was left behind
LEAD_SECONDS = 90
#: how often a reading may be left behind by readers that died, before it is stopped after all. It is not held against
#: the drawings, but a set that takes down every reader must not do so for ever
MAX_LOST = 5
#: ...and from the second time on it comes back later, so that it does not stand in everybody's way
LOST_WAIT_SECONDS = 300
#: calls on their way to a paid service at once, by all readers together: what ONE web server had before (a file's pages are
#: read three side by side, server.PLAN_INDEX_BATCH)
SERVICE_CALLS = 3
#: longer than the longest call (server.PLAN_INDEX_CALL_TIMEOUT)
SERVICE_LEASE_SECONDS = 300
#: one reading, when nothing better is known: the upper end of what they take (40 to 65 minutes)
READING_SECONDS = 65 * 60


class NotKnown(RuntimeError):
    """PLAN_READING says something else than its three words."""


def mode() -> str:
    said = os.environ.get(SETTING, "").strip().lower()
    if said not in ("", WEB, OFF, READER):
        raise NotKnown(f"{SETTING} is {said!r}, and that is not known. It must be web, off or reader, or not be there at all. "
                       "This server does not start until it is put right.")
    return said or WEB


def is_reader() -> bool:
    return mode() == READER


def web_reads() -> bool:
    """As it always was."""
    return mode() == WEB


def may_read(ready) -> bool:
    """Whether this server takes anything to read. `ready()`: (all is there, what is missing). A READER WITHOUT ITS STORAGE, ITS
    KEY OR PDFTOPPM TAKES NOTHING: it would fail one reading after the other that another one can do."""
    return web_reads() or (is_reader() and bool(ready()[0]))


def describe() -> str:
    return {WEB: "this server answers people and reads drawings",
            OFF: "this server never reads drawings: another one does",
            READER: "this server only reads drawings"}[mode()]


def new_name(rest: str) -> str:
    return PREFIX + rest if is_reader() else rest


def is_a_readers(owner: Any) -> bool:
    return str(owner or "").startswith(PREFIX)


def lease(web_seconds: int) -> int:
    return max(LEASE_SECONDS, web_seconds) if is_reader() else web_seconds


def _number(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, "").strip() or default))
    except ValueError:
        return default


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── holds ───────────────────────────────────────────────────────────────────

async def hold(db, name: str, owner: str, seconds: float) -> bool:
    """Take `name` for so long, or renew it. One write, so two never both have it."""
    now = _now()
    mine = {"owner": owner, "lease_until": now + timedelta(seconds=seconds)}
    got = await db[LOCKS].update_one(
        {"_id": name, "$or": [{"owner": None}, {"owner": owner}, {"lease_until": {"$lt": now}}]}, {"$set": mine})
    if got.matched_count:
        return True
    try:
        await db[LOCKS].insert_one({"_id": name, **mine})
        return True
    except DuplicateKeyError:
        return False


async def let_go(db, name: str, owner: str) -> None:
    await db[LOCKS].delete_many({"_id": name, "owner": owner})


async def hold_soon(db, name: str, owner: str, seconds: float, within: float, look: float = 0.2) -> bool:
    until = time.monotonic() + within
    while not await hold(db, name, owner, seconds):
        if time.monotonic() >= until:
            return False
        await asyncio.sleep(look)
    return True


class Both:
    """The lock of this process, and one that every server sees. After WAIT seconds the work goes on without the second:
    what it guards can be done twice (a switch to a new drawing is finished from what is written down), and a person may be
    waiting."""
    WAIT, HOLD = 20.0, 300.0

    def __init__(self, local: asyncio.Lock, db, name: str):
        self.local, self.db, self.name, self.owner = local, db, f"lock:{name}", uuid.uuid4().hex

    async def __aenter__(self):
        await self.local.acquire()
        try:
            if not await hold_soon(self.db, self.name, self.owner, self.HOLD, self.WAIT):
                logger.warning("%s was held for %ds by another server: going on", self.name, self.WAIT)
        except BaseException:
            self.local.release()
            raise

    async def __aexit__(self, *exc):
        try:
            await let_go(self.db, self.name, self.owner)
        except Exception as e:                      # what was done under it is done; it frees itself after HOLD seconds
            logger.warning("%s was not given back: %r", self.name, e)
        finally:
            self.local.release()


def shared(local: asyncio.Lock, db, name: str):
    return local if web_reads() else Both(local, db, name)


# ── how many readings a reader takes ────────────────────────────────────────

#: owner -> the places in use. In this process only: nobody else gives them out
_IN_USE: Dict[str, Set[str]] = {}


def places_here() -> int:
    """How many readings this reader may take at once: PLAN_RUN_CONCURRENCY (default 1), while the memory allows it."""
    return _number("PLAN_RUN_CONCURRENCY", 1)


def _room_for_one_more() -> bool:
    from lib import plan_set_health
    return plan_set_health.room_for_a_reader()


def take_place(owner: str, kind: str) -> Optional[str]:
    """A place for one more run, or None. The first is always given (a reader that is small reads one page after the
    other); one more only when its memory fits beside what the others were promised."""
    used = _IN_USE.setdefault(owner, set())
    most = places_here() if kind == "read" else 1
    going = [p for p in used if p.startswith(f"{kind}:")]
    if len(going) >= most or (going and not _room_for_one_more()):
        return None
    place = next(p for p in (f"{kind}:{i}" for i in range(most)) if p not in used)
    used.add(place)
    return place


def leave_place(owner: str, place: str) -> None:
    _IN_USE.get(owner, set()).discard(place)


def reading_now(owner: str) -> int:
    return sum(1 for p in _IN_USE.get(owner, ()) if p.startswith("read:"))


# ── who is there ────────────────────────────────────────────────────────────

async def say_here(db, owner: str, **more: Any) -> None:
    await db[READERS].update_one({"_id": owner}, {"$set": {
        "at": _now(), "places": places_here(), "reading": reading_now(owner), **more}}, upsert=True)


async def say_gone(db, owner: str) -> None:
    await db[READERS].delete_many({"_id": owner})


async def there(db) -> List[dict]:
    """The readers heard of lately, that can read."""
    return await db[READERS].find({"at": {"$gt": _now() - timedelta(seconds=GONE_SECONDS)}, "ready": {"$ne": False}}).to_list(200)


async def left_behind(db, job: dict) -> bool:
    """A run or a file that says "running", whose server is gone, with no reader there to take it again. (With one there it
    is taken again in a moment.) Never on a web server that reads: it does that itself."""
    if web_reads() or job.get("status") != "running":
        return False
    until = job.get("lease_until")
    if not isinstance(until, datetime) or (until if until.tzinfo else until.replace(tzinfo=timezone.utc)) >= _now():
        return False
    return not await there(db)


async def nobody_reads(db, project_id: Any) -> bool:
    """On a web server that never reads: no reader is there, and nothing of this project is at work (a server of before
    may still be). Only looks."""
    if mode() != OFF or await there(db):
        return False
    at_work = {"project_id": str(project_id), "status": "running", "lease_until": {"$gt": _now()}}
    for where in ("plan_run_queue", "plan_index_jobs"):
        if await db[where].find_one(at_work, {"_id": 1}):
            return False
    return True


async def places(db) -> int:
    """How many readings can run at once now, by all readers."""
    return sum(int(r.get("places") or 1) for r in await there(db))


def most_for_one_company(all_places: int) -> int:
    """ONE COMPANY NEVER HAS EVERY PLACE: with two or more, one is kept for whoever comes next, who would otherwise wait
    an hour behind five jobs of the same company."""
    return all_places - 1 if all_places >= 2 else 1


# ── how long until a place is free ──────────────────────────────────────────

def starts_in(running: Sequence[Tuple[float, float]], before: Sequence[Tuple[float, float]], at_once: int) -> Tuple[float, float]:
    """(seconds, variance) until the next in line begins: every place is taken again as soon as it is free, in order."""
    ends = [(max(0.0, s), v) for s, v in running]
    ends += [(0.0, 0.0)] * max(0, max(1, at_once) - len(ends))
    heapq.heapify(ends)
    # more run than there are places (one server just left): that many must end first
    for _ in range(len(ends) - max(1, at_once)):
        heapq.heappop(ends)
    for s, v in before:
        free, var = heapq.heappop(ends)
        heapq.heappush(ends, (free + max(0.0, s), var + v))
    return ends[0]


def nth(n: int) -> str:
    return f"{n}{'th' if n % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def place_words(place: int) -> str:
    return "Your drawings are next." if place <= 1 else f"Your drawings are {nth(place)} in line."


#: while no reader is there: nothing of it is the person's to put right
NOBODY_READS = "Your drawings are in line. The reading is paused on our side and goes on by itself."


# ── the paid services ───────────────────────────────────────────────────────

@contextlib.asynccontextmanager
async def service_place(db, service: str = "service", look: float = 0.5):
    """Around one call to a paid service: at most SERVICE_CALLS (PLAN_SERVICE_CALLS) of all readers are on their way at
    once. Yields the seconds it waited. Any server but a reader calls as it always did. When the database cannot say, the
    call is made: the service's own refusal is handled where it is made (lib.page_clock.Away)."""
    if not is_reader():
        yield 0.0
        return
    owner, began, mine = PREFIX + uuid.uuid4().hex, time.monotonic(), None
    try:
        while mine is None:
            for i in range(_number("PLAN_SERVICE_CALLS", SERVICE_CALLS)):
                name = f"{service}:{i}"
                if await hold(db, name, owner, SERVICE_LEASE_SECONDS):
                    mine = name
                    break
            else:
                await asyncio.sleep(look)
    except Exception as e:
        logger.warning("the calls of the other readers are not known: %r", e)
    stood = time.monotonic() - began
    page_clock.paused(stood)            # nor is it the page's own time, from which the time left is told
    try:
        yield stood
    finally:
        if mine is not None:
            try:
                await let_go(db, mine, owner)
            except Exception as e:                  # it frees itself after SERVICE_LEASE_SECONDS
                logger.warning("a place at the paid service was not given back: %r", e)


# ── one file of drawings ────────────────────────────────────────────────────

def _of_project(project_id: Any) -> str:
    return f"lock:sheets:{project_id}"


async def take_project(db, project_id: Any, worker: str) -> bool:
    """THE SHEETS OF A PROJECT ARE READ BY ONE READER AT A TIME: which sheet replaces which is worked out file after
    file. Also not while a web server that reads (it takes no such hold) has a file of it."""
    if not await hold(db, _of_project(project_id), worker, LEASE_SECONDS):
        return False
    if await db["plan_index_jobs"].find_one(
            {"project_id": project_id, "status": "running", "lease_until": {"$gt": _now()}}, {"_id": 1}):
        await leave_project(db, project_id, worker)
        return False
    return True


async def leave_project(db, project_id: Any, worker: str) -> None:
    await let_go(db, _of_project(project_id), worker)


async def not_held(db, rows: List[dict], file_id: str = "") -> List[dict]:
    """The files somebody could take now. A reader gives way only to one of these: to a project that another reader has
    already it would give way for nothing, and open its own file again. The project of `file_id` is the asker's own."""
    if not is_reader() or not rows:
        return rows
    held = {str(d["_id"]) for d in await db[LOCKS].find({"lease_until": {"$gt": _now()}}).to_list(5000)}
    own = (await db["plan_index_jobs"].find_one({"_id": file_id}, {"project_id": 1}) or {}).get("project_id") if file_id else None
    return [r for r in rows if r.get("project_id") == own or _of_project(r.get("project_id")) not in held]


def claim_counts(row: dict) -> Dict[str, int]:
    """What taking this file counts as. A file a dead READER had is not one more try of the file."""
    left = row.get("status") == "running" and is_a_readers(row.get("worker")) and int(row.get("lost") or 0) < MAX_LOST
    return {"lost": 1} if left else {"attempts": 1}


async def _file_is_ours(db, job: dict, worker: str) -> bool:
    row = await db["plan_index_jobs"].find_one({"_id": job["_id"]}, {"worker": 1, "status": 1})
    # (deleted or cancelled: the reading of the file sees that itself, and clears what it wrote)
    return not row or row.get("worker") == worker or (row.get("status") not in ("running", "queued"))


async def read_file(db, job: dict, worker: str, run) -> Optional[str]:
    """run(job, worker), while the file is ours. Taken by somebody else meanwhile: stopped, and nothing more is written."""
    task = asyncio.create_task(run(job, worker))
    heard, lost = time.monotonic(), False
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=BEAT_SECONDS)
            if done:
                return task.result()
            try:
                lost = not (await hold(db, _of_project(job["project_id"]), worker, LEASE_SECONDS)
                            and await _file_is_ours(db, job, worker))
                heard = time.monotonic()
            except Exception as e:
                logger.warning("the hold on a file was not renewed: %r", e)
                lost = time.monotonic() - heard >= LEASE_SECONDS - BEAT_SECONDS
            if lost:
                logger.error("Plan index: %s is read by another reader now: stopped here", job.get("_id"))
                return None
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        try:
            await leave_project(db, job["project_id"], worker)
        except Exception as e:
            logger.warning("the hold on a project was not given back: %r", e)


# ── the server that only reads ──────────────────────────────────────────────

#: EVERYTHING a reader starts, and nothing else (tests/test_reading_server.py holds it to that)
READER_TASKS = ("_plan_index_worker", "_sheet_tile_worker", "_run_loop", "_reader_beat", "_load_plan_libraries_at_start")

_LAST_BEAT: Dict[str, float] = {}


async def beat_once(s) -> None:
    """Say that this reader is there, and how far its readings are: the screens ask a server that does not know."""
    owner = s._RUN_OWNER
    ready, why = s._plan_index_ready()
    await say_here(s.db, owner, commit=s._code_sha(), ready=ready, **({} if ready else {"cannot_read": _missing(why)}))
    _LAST_BEAT[owner] = time.monotonic()
    await s.db[READERS].delete_many({"at": {"$lt": _now() - timedelta(days=1)}})        # left by readers that died
    for pid in list(s._GLYPH_PASS_RUNNING):
        tracker = s._GLYPH_PASS_PROGRESS.get(pid)
        if tracker is None or tracker.finished:
            continue
        try:
            await s.db[s.GLYPH_PASS_RUNS].update_one({"project_id": pid, "result": "running"}, {"$set": {"live": {
                "progress": tracker.snapshot(), "estimate": await s._glyph_pass_estimate(pid, tracker), "at": _now()}}})
        except Exception as e:
            logger.warning("how far %s is was not told: %r", pid, e)


async def beat_loop(s) -> None:
    while True:
        try:
            await beat_once(s)
        except Exception as e:
            logger.warning("this reader could not say that it is there: %r", e)
        await asyncio.sleep(BEAT_SECONDS)


def live(recorded: Optional[dict]) -> dict:
    """What another server last said of its running reading; {} when that is old."""
    got = (recorded or {}).get("live") or {}
    at = got.get("at")
    if not isinstance(at, datetime):
        return {}
    at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    return got if (_now() - at).total_seconds() <= GONE_SECONDS else {}


async def leads(db, owner: str) -> bool:
    """One of the readers looks after the bars and what was left behind. True on a web server that reads."""
    return web_reads() or await hold(db, "lock:lead", owner, LEAD_SECONDS)


#: THE READER'S OWN HEALTH ADDRESS, and not the web app's. /api/health, which a web service is checked on, says 503 on a
#: reader: a web service that was given PLAN_READING=reader by mistake is then not put in the place of the one that works
HEALTH = "/reader/health"
WEB_HEALTH = ("/api/health", "/health")


def _missing(why: str) -> str:
    """What is missing, by name: no path, no value."""
    return re.sub(r"\(.*?\)", "", why).strip()


def health(s) -> Tuple[int, dict]:
    said = _LAST_BEAT.get(s._RUN_OWNER)
    ready, why = s._plan_index_ready()
    up = said is not None and time.monotonic() - said <= 5 * GONE_SECONDS
    return (200 if up and ready else 503), {
        "status": "cannot read" if not ready else "healthy" if up else "starting", "mode": READER,
        "reading": reading_now(s._RUN_OWNER), "places": places_here(), "commit": s._code_sha(),
        **({} if ready else {"cannot_read": _missing(why)})}


def make_app(s):
    """The whole of the reader's web side: one health address. The app's own routes and start-up are not in it."""
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    @contextlib.asynccontextmanager
    async def life(_app):
        tasks = await start(s)
        try:
            yield
        finally:
            await stop(s, tasks)

    app = FastAPI(title="LeveLog reader", docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)

    async def say():
        code, body = health(s)
        return JSONResponse(body, status_code=code)

    async def not_the_app():
        return JSONResponse({"status": "not the web app", "mode": READER, "message": f"This server only reads drawings "
                             f"({SETTING}=reader). Its own health address is {HEALTH}."}, status_code=503)
    app.add_api_route(HEALTH, say, methods=["GET", "HEAD"])
    for path in WEB_HEALTH:
        app.add_api_route(path, not_the_app, methods=["GET", "HEAD"])
    return app


async def start(s) -> List[asyncio.Task]:
    logger.warning("%s: %s", SETTING, describe())
    from lib import plan_ocr_cache
    plan_ocr_cache.register(s.db, asyncio.get_running_loop())
    s._r2_client = s._get_r2_client()
    s.POPPLER_OK, s.POPPLER_DETAIL = await asyncio.to_thread(s._check_poppler)
    if not s.POPPLER_OK:
        logger.error("POPPLER CHECK: FAILED: %s", s.POPPLER_DETAIL)
    ready, why = s._plan_index_ready()
    if not ready:
        logger.error("THIS READER CANNOT READ AND TAKES NOTHING: %s", why)
    try:                                # the first word before the work, so that a health check is not told "starting" for long
        await beat_once(s)
    except Exception as e:
        logger.warning("this reader could not say that it is there: %r", e)
    s._PLAN_INDEX_WORKER_TASK = asyncio.create_task(s._plan_index_worker(), name="_plan_index_worker")
    s._SHEET_TILE_WORKER_TASK = asyncio.create_task(s._sheet_tile_worker(), name="_sheet_tile_worker")
    s._RUN_LOOP_TASK = asyncio.create_task(s._run_loop(), name="_run_loop")
    s._PLAN_LIBRARIES_TASK = asyncio.create_task(s._load_plan_libraries_at_start(), name="_load_plan_libraries_at_start")
    return [asyncio.create_task(beat_loop(s), name="_reader_beat"), s._SHEET_TILE_WORKER_TASK, s._PLAN_LIBRARIES_TASK]


async def stop(s, others: Iterable[asyncio.Task]) -> None:
    """The stop signal: what is being read goes back in line at once (server._run_shutdown), as at every release."""
    try:
        await s._run_shutdown()
    except Exception as e:
        logger.warning("the readings were not all handed back: %r", e)
    for t in others:
        t.cancel()
    await asyncio.gather(*others, return_exceptions=True)
    for step in (say_gone(s.db, s._RUN_OWNER), let_go(s.db, "lock:lead", s._RUN_OWNER)):
        try:
            await step
        except Exception as e:
            logger.warning("this reader could not say that it left: %r", e)
    s.client.close()


# ── the web server that never reads ─────────────────────────────────────────

OFF_LOOK_SECONDS = 30
#: readings in line and no reader there for so long: the operators are told
NOBODY_SECONDS = 600


class OffWatch:
    """What the web server still does for the readings: the mails a reader may not send, the lists of a finished reading
    (they are kept in this server's memory), and a word to the operators when nobody reads."""

    def __init__(self, s):
        self.s, self.since, self.alone, self.made = s, _now(), None, {}

    async def look(self) -> None:
        s, db = self.s, self.s.db
        for row in await db[s.PLAN_ALERTS].find({"mail": True}).to_list(50):
            got = await db[s.PLAN_ALERTS].update_one({"_id": row["_id"], "mail": True}, {"$set": {"mail": False}})
            if got.matched_count:
                await s._mail_plan_alert(row["_id"], row.get("step") or "", row.get("project_id"), row.get("error_type"))
        await self._anybody_there()
        # looked back a little further than the last time: the clocks of two servers are not the same to the second
        done = await db["plan_run_queue"].find(
            {"kind": "read", "status": "done", "finished_at": {"$gte": self.since - timedelta(minutes=2)}}).to_list(50)
        self.since, made = _now(), self.made
        self.made = {j["_id"]: j["finished_at"] for j in done}
        for job in done:
            if made.get(job["_id"]) == job["finished_at"]:
                continue
            await s._warm_takeoff_summary(job["project_id"])
            await s._warm_model3d(job["project_id"])

    async def _waits(self) -> bool:
        """Anything a reader would take now: in line, or left behind by one that is gone."""
        db, now = self.s.db, _now()
        left = {"status": "running", "lease_until": {"$lt": now}}
        looks = [("plan_run_queue", [{"status": "queued"}, left]),
                 ("plan_index_jobs", [{"status": "queued", "not_before": None}, {"status": "queued", "not_before": {"$lte": now}}, left])]
        if not self.s.SHEET_TILES_OFF:
            looks.append((self.s.sheet_pipeline.JOBS, [{"status": "queued"}, left]))
        for where, either in looks:
            if await db[where].find_one({"$or": either}, {"_id": 1}):
                return True
        return False

    async def _anybody_there(self) -> None:
        db = self.s.db
        if not await self._waits() or await there(db):
            self.alone = None
            return
        self.alone = self.alone or time.monotonic()
        if time.monotonic() - self.alone >= NOBODY_SECONDS:
            await self.s._plan_alert("no_reading_server", None, f"no_reading_server:{_now():%Y-%m-%d-%H}")

    async def loop(self) -> None:
        while True:
            try:
                await self.look()
            except Exception as e:
                logger.error("the readings of the reading server were not looked at: %r", e)
            await asyncio.sleep(OFF_LOOK_SECONDS)
