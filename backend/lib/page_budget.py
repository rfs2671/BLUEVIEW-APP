"""How many drawing pages a company may have read in a day.

Every indexed page is a paid vision (and sometimes OCR) call and the number of
files is unlimited, so a company has a daily page limit:
PLAN_DAILY_PAGE_LIMIT, default 1500; 0 or less means no limit. A page is
counted once, at the moment its first paid call is made (never from the
index rows, which a re-index deletes). The day is New York's.

    plan_page_usage   one row per (day, company): one page is reserved on it, in
                      one conditional write, before the page's first paid call
    plan_page_limits  a platform operator's lift for one company, until a day

Over the limit nothing is refused: the file is kept and its indexing waits.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from pymongo.errors import DuplicateKeyError

from lib.vision_meter import eastern_day

USAGE = "plan_page_usage"
LIFTS = "plan_page_limits"
DEFAULT_DAILY_PAGES = 1500
WAIT_REASON = "daily_page_limit"


def default_limit() -> Optional[int]:
    raw = os.environ.get("PLAN_DAILY_PAGE_LIMIT", "").strip()
    try:
        n = int(raw) if raw else DEFAULT_DAILY_PAGES
    except ValueError:
        n = DEFAULT_DAILY_PAGES
    return n if n > 0 else None


async def limit_for(db, company_id: str) -> Optional[int]:
    """Today's limit for the company; None is no limit."""
    lift = await db[LIFTS].find_one({"_id": str(company_id or "")})
    if lift and str(lift.get("until_day") or "") >= eastern_day():
        return lift.get("limit")
    return default_limit()


async def used_today(db, company_id: str) -> int:
    row = await db[USAGE].find_one({"_id": f"{eastern_day()}:{company_id or ''}"})
    return int((row or {}).get("pages") or 0)


async def pages_left(db, company_id: str) -> Optional[int]:
    limit = await limit_for(db, company_id)
    if limit is None:
        return None
    return max(0, limit - await used_today(db, company_id))


async def reserve_page(db, company_id: str) -> Optional[str]:
    """Take one page of today's limit: the row it was taken from, or None when
    none is left. Looking and taking are one write, so two processes that
    overlap (a deploy) cannot both take the last one."""
    limit = await limit_for(db, company_id)
    day = eastern_day()
    key = f"{day}:{company_id or ''}"
    room = {"_id": key} if limit is None else {"_id": key, "pages": {"$lt": limit}}
    take = {"$inc": {"pages": 1}}
    if (await db[USAGE].update_one(room, take)).matched_count:
        return key
    try:                    # the day's first page of this company
        await db[USAGE].insert_one(
            {"_id": key, "pages": 1, "date": day, "company_id": str(company_id or "")})
        return key
    except DuplicateKeyError:
        return key if (await db[USAGE].update_one(room, take)).matched_count else None


async def release_page(db, key: str) -> None:
    """The reserved page's call never went out."""
    await db[USAGE].update_one({"_id": key, "pages": {"$gt": 0}}, {"$inc": {"pages": -1}})


async def lift(db, company_id: str, *, limit: Optional[int], days: int, by: str) -> None:
    now = datetime.now(timezone.utc)
    until = eastern_day(now + timedelta(days=max(1, days) - 1))
    await db[LIFTS].update_one(
        {"_id": str(company_id)},
        {"$set": {"limit": limit, "until_day": until, "lifted_by": by, "lifted_at": now}},
        upsert=True)


def new_york():
    from zoneinfo import ZoneInfo
    return ZoneInfo("America/New_York")


def next_day_start(now: Optional[datetime] = None) -> datetime:
    """Just after the next midnight in New York, as UTC."""
    now = now or datetime.now(timezone.utc)
    try:
        local = now.astimezone(new_york()) + timedelta(days=1)
        return local.replace(hour=0, minute=1, second=0, microsecond=0).astimezone(timezone.utc)
    except Exception:
        return now + timedelta(days=1)


def wait_for(need: int, room: Optional[int], limit: Optional[int], now: datetime) -> Optional[datetime]:
    """From when on the last of `need` pages may be read, with `room` left today and `limit` each day after it; None: today."""
    if room is None or not limit or need <= room:
        return None
    at = next_day_start(now)
    for _ in range(-(-(need - room) // limit) - 1):
        at = next_day_start(at)
    return at


def waiting_words(limit: int, done: int, total: Optional[int], *, rereading: bool = False) -> str:
    if rereading:
        return (f"Your company's limit of {limit} drawing pages a day has no room for this file today. "
                "It waits until after midnight (New York time); the earlier reading is still used. "
                "If you need it sooner, ask the LeveLog office.")
    read = f"{done} of {total} pages of this file are read. " if total else ""
    return (f"Your company has reached today's limit of {limit} drawing pages. {read}"
            "The file is saved. Reading goes on by itself after midnight (New York time). "
            "If you need it sooner, ask the LeveLog office.")
