"""The day a worker's card is judged on. ONE definition, asked by everyone.

A card prints a DATE, and it is stored as midnight UTC of that date. Held against the
instant "now" it lapsed at 19:00 (20:00 in summer) in New York on the evening BEFORE.
So the printed date is read as it stands, never moved to another zone, and only "now"
is turned into the calendar day on the job site.

A card counts as expired from the morning of its printed date, as it always has.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Tuple
from zoneinfo import ZoneInfo

SITE_TZ = ZoneInfo("America/New_York")


def site_day(now: datetime) -> date:
    """The calendar day on the job site at this instant (a naive time is UTC)."""
    aware = now if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    return aware.astimezone(SITE_TZ).date()


def days_to_expiry(expires: datetime, now: datetime) -> int:
    """Whole days from today on the job site to the printed date. 0 or less is expired."""
    return (expires.date() - site_day(now)).days


def expiring_window(now: datetime, days: int) -> Tuple[datetime, datetime]:
    """[start, end) of the stored dates with 1..`days` days left: days_to_expiry as a query."""
    d = site_day(now)
    today = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    return today + timedelta(days=1), today + timedelta(days=days + 1)
