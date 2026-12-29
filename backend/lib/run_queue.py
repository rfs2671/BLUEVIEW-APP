"""One queue for plan-reading runs, kept in the database.

A run is a long, memory-heavy read of a project's drawings (kind "read", the
glyph pass) or the preparation of its picture questions (kind "questions").
The web process has one memory for every customer, so only
PLAN_RUN_CONCURRENCY readings (default 1) run at once, across all projects.
Question preparation is short and has one slot of its own beside them, so it
never stands behind another company's reading.

    plan_run_queue   one row per (kind, project). The row IS the reservation:
                     it is inserted (or re-armed from an ended state) in one
                     atomic write, so two taps cannot start two runs.
    plan_run_slots   "slot:0" .. "slot:N-1" for readings and "questions:0",
                     each held by one process on a lease. A process that dies stops renewing it.
    plan_run_turns   when each company was last served, so companies take
                     turns instead of queueing behind one company's projects.

Every claim is a single filtered write on one document, so it holds with two
processes running (a redeploy overlap). Nothing here reads a drawing; the
server runs the job (server._run_job).
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Tuple

from pymongo.errors import DuplicateKeyError

from lib import reading_server

logger = logging.getLogger(__name__)

QUEUE = "plan_run_queue"
SLOTS = "plan_run_slots"
TURNS = "plan_run_turns"

ACTIVE = ("queued", "running")
LEASE_SECONDS = 120
BEAT_SECONDS = 20
KINDS = ("read", "questions")
#: restarts after a process died or crashed with the run in it
MAX_CRASHES = 2
#: clean handovers (a deploy) a run survives; only so that nothing loops for ever
MAX_HANDOVERS = 10

_LONG_AGO = datetime(1970, 1, 1, tzinfo=timezone.utc)


def concurrency() -> int:
    """How many readings THIS server takes at once."""
    try:
        return max(1, int(os.environ.get("PLAN_RUN_CONCURRENCY", "").strip() or 1))
    except ValueError:
        return 1


def _turns(kind: str) -> str:
    """Each kind keeps its own turns: a company served a reading has not used
    its turn for questions."""
    return "runs" if kind == "read" else kind


def _slot_ids(kind: str) -> List[str]:
    if kind == "read":
        return [f"slot:{i}" for i in range(concurrency())]
    return [f"{kind}:0"]


def slots_for(kind: str) -> int:
    return len(_slot_ids(kind))


def job_id(kind: str, project_id: str) -> str:
    return f"{kind}:{project_id}"


def as_utc(ts: Any) -> Any:
    if isinstance(ts, datetime) and ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts


async def get(db, kind: str, project_id: str) -> Optional[dict]:
    return await db[QUEUE].find_one({"_id": job_id(kind, project_id)})


async def reserve(db, kind: str, project_id: str, *, company_id: str = "", by: Optional[str] = None,
                  auto: bool = False) -> bool:
    """True when this call put the run in the queue; False when one is already
    queued or running. One atomic write either way."""
    now = datetime.now(timezone.utc)
    fields = {"kind": kind, "project_id": str(project_id), "company_id": str(company_id or ""),
              "status": "queued", "requested_by": by, "auto": bool(auto), "enqueued_at": now,
              "updated_at": now, "starts": 0, "crashes": 0, "lost": 0, "handovers": 0, "owner": None, "slot": None, "lease_until": None,
              "not_before": None, "started_at": None, "finished_at": None, "error_type": None}
    jid = job_id(kind, project_id)
    try:
        await db[QUEUE].insert_one(dict(fields, _id=jid))
        return True
    except DuplicateKeyError:
        res = await db[QUEUE].update_one({"_id": jid, "status": {"$nin": list(ACTIVE)}}, {"$set": fields})
        return bool(res.matched_count)


async def withdraw(db, kind: str, project_id: str) -> None:
    """Take back a reservation nobody has started."""
    await db[QUEUE].delete_many({"_id": job_id(kind, project_id), "status": "queued"})


def service_order(jobs: Iterable[dict], turns: Dict[str, datetime], last=lambda j: False) -> List[dict]:
    """The queued jobs in the order they will be served: the company served
    longest ago first, its oldest job, then the next company. `last(job)`: it
    comes after the company's others."""
    waiting: Dict[str, List[dict]] = {}
    for j in jobs:
        waiting.setdefault(str(j.get("company_id") or ""), []).append(j)
    for rows in waiting.values():
        rows.sort(key=lambda j: (last(j), as_utc(j.get("enqueued_at")) or _LONG_AGO))
    served = {c: as_utc(turns.get(c)) or _LONG_AGO for c in waiting}
    clock = max([datetime.now(timezone.utc)] + list(served.values()))
    out: List[dict] = []
    while waiting:
        company = min(waiting, key=lambda c: (served[c], as_utc(waiting[c][0].get("enqueued_at")) or _LONG_AGO))
        out.append(waiting[company].pop(0))
        clock += timedelta(seconds=1)
        served[company] = clock
        if not waiting[company]:
            del waiting[company]
    return out


async def turns_for(db, queue: str) -> Dict[str, datetime]:
    rows = await db[TURNS].find({"queue": queue}).to_list(10000)
    return {str(r.get("company_id") or ""): r.get("last_at") for r in rows}


async def took_turn(db, queue: str, company_id: str) -> None:
    await db[TURNS].update_one(
        {"_id": f"{queue}:{company_id}"},
        {"$set": {"queue": queue, "company_id": str(company_id), "last_at": datetime.now(timezone.utc)}},
        upsert=True)


async def claim_slot(db, owner: str, kind: str) -> Optional[str]:
    if reading_server.is_reader():          # its places are its own: how many there are is a matter of its memory
        return reading_server.take_place(owner, kind)
    now = datetime.now(timezone.utc)
    until = now + timedelta(seconds=LEASE_SECONDS)
    for sid in _slot_ids(kind):
        res = await db[SLOTS].update_one(
            {"_id": sid, "$or": [{"owner": None}, {"lease_until": {"$lt": now}}]},
            {"$set": {"owner": owner, "lease_until": until}})
        if res.matched_count:
            return sid
        try:
            await db[SLOTS].insert_one({"_id": sid, "owner": owner, "lease_until": until})
            return sid
        except DuplicateKeyError:
            continue
    return None


async def free_slot(db, slot: str, owner: str) -> None:
    if reading_server.is_reader():
        return reading_server.leave_place(owner, slot)
    await db[SLOTS].update_one({"_id": slot, "owner": owner}, {"$set": {"owner": None, "lease_until": None}})


async def claim_next(db, owner: str, slot: str, kind: str,
                     ready: Callable[[dict], Awaitable[bool]]) -> Optional[dict]:
    """The next job of this kind, in turn order, that `ready` accepts, now
    running under `owner`."""
    if not reading_server.is_reader():
        return await _claim_next(db, owner, slot, kind, ready)
    # SEVERAL READERS CHOOSE ONE AFTER THE OTHER, so that the turns of the companies are counted right. Two that choose
    # at once all the same (the hold ran out) still never take one job: that is one write
    if not await reading_server.hold_soon(db, "lock:claim", owner, 30, within=5):
        return None                         # the next look, in a few seconds, tries again
    try:
        return await _claim_next(db, owner, slot, kind, ready, await _full_companies(db, kind))
    finally:
        await reading_server.let_go(db, "lock:claim", owner)


async def _full_companies(db, kind: str) -> frozenset:
    """The companies that have as many readings going as one company may have (reading_server.most_for_one_company)."""
    if kind != "read":
        return frozenset()
    most = reading_server.most_for_one_company(max(await reading_server.places(db), reading_server.places_here()))
    going: Dict[str, int] = {}
    for j in await db[QUEUE].find({"status": "running", "kind": kind}).to_list(500):
        company = str(j.get("company_id") or "")
        going[company] = going.get(company, 0) + 1
    return frozenset(c for c, n in going.items() if n >= most)


async def _claim_next(db, owner: str, slot: str, kind: str, ready: Callable[[dict], Awaitable[bool]],
                      full: frozenset = frozenset()) -> Optional[dict]:
    now = datetime.now(timezone.utc)
    queued = await db[QUEUE].find({"status": "queued", "kind": kind}).to_list(5000)
    due = [j for j in queued if int(j.get("handovers") or 0) <= MAX_HANDOVERS
           and (not j.get("not_before") or as_utc(j["not_before"]) <= now)]
    for job in service_order(due, await turns_for(db, _turns(kind))):
        if str(job.get("company_id") or "") in full:
            continue
        try:
            if not await ready(job):
                continue
        except Exception as e:      # one job's check holds that job and no other
            logger.warning("plan run %s: not checked: %r", job.get("_id"), e)
            continue
        res = await db[QUEUE].update_one(
            {"_id": job["_id"], "status": "queued"},
            {"$set": {"status": "running", "owner": owner, "slot": slot, "started_at": now,
                      "updated_at": now, "lease_until": now + timedelta(seconds=reading_server.lease(LEASE_SECONDS))},
             "$inc": {"starts": 1}})
        if res.matched_count:
            await took_turn(db, _turns(kind), str(job.get("company_id") or ""))
            return await db[QUEUE].find_one({"_id": job["_id"]})
    return None


async def beat(db, jid: str, owner: str, slot: str) -> bool:
    """Renew the hold on a running job. False when it is not ours any more."""
    until = datetime.now(timezone.utc) + timedelta(seconds=reading_server.lease(LEASE_SECONDS))
    got = await db[QUEUE].update_one({"_id": jid, "owner": owner, "status": "running"},
                                     {"$set": {"lease_until": until}})
    await db[SLOTS].update_one({"_id": slot, "owner": owner}, {"$set": {"lease_until": until}})
    return bool(got.matched_count)


async def finish(db, jid: str, owner: str, status: str, error_type: Optional[str] = None) -> None:
    now = datetime.now(timezone.utc)
    await db[QUEUE].update_one(
        {"_id": jid, "owner": owner, "status": "running"},
        {"$set": {"status": status, "finished_at": now, "updated_at": now, "owner": None,
                  "slot": None, "lease_until": None, "error_type": error_type}})


async def hand_back(db, jid: str, owner: str) -> None:
    """A clean shutdown: the job is queued again, keeping its place. It is not
    a restart; handovers are counted apart, with their own far limit."""
    await db[QUEUE].update_one(
        {"_id": jid, "owner": owner, "status": "running"},
        {"$set": {"status": "queued", "updated_at": datetime.now(timezone.utc), "owner": None,
                  "slot": None, "lease_until": None},
         "$inc": {"handovers": 1}})


async def reap(db, held_here: Iterable[str]) -> Tuple[List[dict], List[dict]]:
    """Runs whose process stopped renewing them: (queued again, given up). A READER that died is not held against the
    drawings (`crashes`): it is counted apart (`lost`), with its own far limit."""
    now = datetime.now(timezone.utc)
    held = set(held_here)
    again: List[dict] = []
    given_up: List[dict] = []
    stale = {"status": "running", "lease_until": {"$lt": now}}
    # ...and a run handed over once too often
    spent = {"status": "queued", "handovers": {"$gt": MAX_HANDOVERS}}
    for job in await db[QUEUE].find({"$or": [stale, spent]}).to_list(1000):
        if job["_id"] in held:
            continue
        died = job["status"] == "running"
        lost = died and reading_server.is_a_readers(job.get("owner"))
        stop = not died or (int(job.get("lost") or 0) >= reading_server.MAX_LOST if lost
                            else int(job.get("crashes") or 0) >= MAX_CRASHES)
        update = {"$set": {"status": "stopped" if stop else "queued", "updated_at": now, "owner": None,
                           "slot": None, "lease_until": None, "finished_at": now if stop else None}}
        if died:
            update["$inc"] = {"lost" if lost else "crashes": 1}
        if lost and not stop and job.get("lost"):
            update["$set"]["not_before"] = now + timedelta(seconds=reading_server.LOST_WAIT_SECONDS * int(job["lost"]))
        res = await db[QUEUE].update_one({"_id": job["_id"], **(stale if died else spent)}, update)
        if res.matched_count:
            (given_up if stop else again).append(job)
    return again, given_up


async def place_in_line(db, job: dict) -> Dict[str, Any]:
    """{ahead: projects before this one (running ones included), before: the
    queued jobs served first, running: the running jobs}."""
    kind = str(job.get("kind") or "read")
    queued = await db[QUEUE].find({"status": "queued", "kind": kind}).to_list(5000)
    order = service_order(queued, await turns_for(db, _turns(kind)))
    before: List[dict] = []
    for j in order:
        if j["_id"] == job["_id"]:
            break
        before.append(j)
    running = await db[QUEUE].find({"status": "running", "kind": kind}).to_list(100)
    mine = str(job.get("project_id"))
    others = lambda rows: {str(j.get("project_id")) for j in rows} - {mine}   # noqa: E731
    ahead = len(others(before) | others(running)) if others(before) else 0
    return {"ahead": ahead, "before": before, "running": running}


def line_words(ahead: int) -> str:
    if ahead <= 0:
        return "Your drawings are next."
    if ahead == 1:
        return "1 project is ahead of yours."
    return f"{ahead} projects are ahead of yours."
