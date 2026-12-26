"""The day a stored moment was, where the job is. Times are stored in UTC; an answer given at 11 PM in New York must not
print the next day's date. Every printed answer date goes through local_day()."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

NEW_YORK = "America/New_York"


def local_day(moment: Any, tz: Optional[str] = None) -> Optional[date]:
    """The calendar day of `moment` in `tz` (New York unless the project says otherwise), else None. A time with no zone is
    UTC (how it is stored); a day with no time is that day."""
    if isinstance(moment, str):
        text = moment.strip()
        try:
            moment = date.fromisoformat(text) if len(text) == 10 else datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if isinstance(moment, datetime):
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        try:
            zone = ZoneInfo(tz or NEW_YORK)
        except Exception:
            zone = ZoneInfo(NEW_YORK)
        return moment.astimezone(zone).date()
    return moment if isinstance(moment, date) else None


def day_words(moment: Any, tz: Optional[str] = None) -> str:
    """That day as a person reads it: "Dec 5, 2026"."""
    day = local_day(moment, tz)
    return day.strftime("%b %d, %Y").replace(" 0", " ") if day else str(moment or "")[:10]
