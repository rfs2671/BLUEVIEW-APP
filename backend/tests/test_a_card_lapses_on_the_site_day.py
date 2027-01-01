"""A safety card is judged by the day on the job site, in one place.

A card prints a date; it is stored as midnight UTC of that date. Held against the instant "now"
it read as expired from 19:00 (20:00 in summer) in New York on the evening before."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import server
from lib.cert_dates import days_to_expiry, expiring_window
from lib.logbook import ll196

NY = ZoneInfo("America/New_York")
BACKEND = Path(__file__).resolve().parents[1]


def _worker(exp):
    return {"_id": "w", "name": "A", "certifications": [{"type": "SST_FULL", "expiration_date": exp}]}


def _gate(exp, now, monkeypatch):
    class Any(type):
        def __instancecheck__(cls, x):          # (a stored date is an ordinary datetime, not this clock's kind)
            return isinstance(x, datetime)

    class Clock(datetime, metaclass=Any):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)
    monkeypatch.setattr(server, "datetime", Clock)
    try:
        out = server.validate_worker_certifications(_worker(exp))
    finally:
        monkeypatch.undo()
    return out["sst_state"], {w["type"] for w in out["warnings"]}


# winter (UTC-5) and summer (UTC-4): the card's printed day
DAYS = [(2027, 1, 1), (2026, 7, 15)]


@pytest.mark.parametrize("day", DAYS)
@pytest.mark.parametrize("hours, expired", [(-30, False), (-5, False), (-0.02, False), (0, True), (7, True), (23.9, True), (48, True)])
def test_gate_roster_and_report_agree_on_the_site_day(day, hours, expired, monkeypatch):
    exp = datetime(*day, tzinfo=timezone.utc)
    now = (datetime(*day, tzinfo=NY) + timedelta(hours=hours)).astimezone(timezone.utc)
    want = "expired" if expired else "expiring_soon"
    assert server._sst_from_worker(_worker(exp), now)[0] == want
    assert (server._sst_cert_state(_worker(exp)["certifications"][0], now) == "expired") is expired
    for form in (exp, exp.replace(tzinfo=None), exp.strftime("%Y-%m-%d"), exp.isoformat()):
        assert ll196._worker_sst_status(_worker(form), now=now) == (("expired", None) if expired else ("current", exp.strftime("%Y-%m-%d")))
    state, warned = _gate(exp, now, monkeypatch)
    assert (state == "expired") is expired
    assert ("EXPIRED_SST" in warned) is expired and ("CERT_EXPIRING_SOON" in warned) is not expired


def test_thirty_days_are_counted_from_the_site_day():
    now = datetime(2026, 12, 1, 23, 30, tzinfo=NY)          # already December 2 in UTC
    assert server._sst_from_worker(_worker(datetime(2026, 12, 31, tzinfo=timezone.utc)), now)[0] == "expiring_soon"
    assert server._sst_from_worker(_worker(datetime(2027, 1, 1, tzinfo=timezone.utc)), now)[0] == "valid"
    assert days_to_expiry(datetime(2026, 12, 31), now.astimezone(timezone.utc).replace(tzinfo=None)) == 30


@pytest.mark.parametrize("hour", [0, 2, 12, 19, 20, 23])
@pytest.mark.parametrize("day", DAYS)
def test_the_nightly_sweep_asks_for_the_days_the_gate_counts(day, hour):
    now = datetime(*day, hour, 30, tzinfo=NY)
    start, end = expiring_window(now, 30)
    for d in range(-2, 34):
        exp = datetime(*day, tzinfo=timezone.utc) + timedelta(days=d)
        assert (start <= exp < end) is (0 < days_to_expiry(exp, now) <= 30), d


def test_no_other_line_holds_a_cards_date_against_the_clock():
    """The gate, the roster and the report ask days_to_expiry; none compares for itself again."""
    src = (BACKEND / "server.py").read_text(encoding="utf-8")
    for name in ("_sst_cert_state", "validate_worker_certifications", "_sst_from_worker"):
        body = re.search(rf"\ndef {name}\(.*?(?=\n(?:async )?def |\nclass )", src, re.S).group(0)
        assert "days_to_expiry(" in body, name
        assert not re.search(r"\bexp\w*\s*(<=|>=|<|>)\s*(now|thirty_days)\b|\bnow\s*(<=|>=|<|>)\s*exp", body), name
    assert not re.search(r"expiry\s*(<=|>=|<|>)\s*cur_now", (BACKEND / "lib/logbook/ll196.py").read_text(encoding="utf-8"))
