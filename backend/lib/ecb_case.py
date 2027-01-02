"""Where an ECB / OATH summons stands: the CORRECTION and the CASE are two facts.

THE LIVE DEFECT (2026-12-28). When DOB accepted a summons's certificate of
correction, the app read "CERTIFICATE ACCEPTED" as the end of the matter:
"Violation resolved. No action needed." The hearing was taken off Upcoming while
OATH still had it scheduled with the whole penalty due. An accepted certificate settles DOB's side (the condition is
fixed); the penalty is OATH's, and it stands until a decision or a zero balance.

WHAT THE CITY'S FILE SAYS (6bgk-3dad, the 215,558 summonses issued since 2023,
a sample of each group checked ticket by ticket against OATH's own jz4z-kudi):

  accepted, no outcome, hearing ahead, money due   8,856   120/120 still set
  accepted, no outcome, hearing ahead, $0 due        216   120/120 still set
  accepted, no outcome, hearing passed, money due    417   120/120 undecided
  accepted, IN VIOLATION, money due               11,633   120/120 still owed
  DEFAULT with a hearing date still ahead          6,502   120/120 rescheduled

So: a hearing date still ahead is a hearing to go to, whatever the outcome word
says (a DEFAULT that was reopened keeps the word), unless the case was dismissed
or cured. And a balance above zero is not "resolved".

A CURE (CURE ACCEPTED) is different and really is the end: an admission with no
hearing and no penalty. "CERTIFICATE DISAPPROVED" / "CERTIFICATE PENDING" are
not acceptances; both contain the word CERTIFICATE and were read as one.

Pure: no DB, no HTTP; the clock is read only when `today` is omitted.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, Optional

from lib import dob_penalty

CORRECTION_ACCEPTED = "correction_accepted"   # fixed; the case is not decided
CORRECTION_REJECTED = "correction_rejected"   # DOB refused the certificate
BALANCE_DUE = "balance_due"                   # decided (or defaulted); money owed

#: Open states only this module gives. A row in one of them is OPEN even though
#: its DOB status text reads "CERTIFICATE ACCEPTED" (wa_alerts.is_closed).
OPEN_CASE_STATES = (CORRECTION_ACCEPTED, CORRECTION_REJECTED, BALANCE_DUE)

_ENDED = re.compile(r"DISMISS|WRITTEN OFF", re.IGNORECASE)
_CURED = re.compile(r"\bCURED\b|CURE ACCEPTED", re.IGNORECASE)
_ACCEPTED = re.compile(r"CERTIFICATE ACCEPTED|COMPLIANCE-INSP|VIOLATION GOOD|(?<!NOT )\bCERTIFIED\b|\bRESOLVED?\b",
                       re.IGNORECASE)


def _s(v: Any) -> str:
    return str(v).strip() if v is not None else ""


def is_ecb(rec: Dict[str, Any]) -> bool:
    """A 6bgk-3dad record, or the same summons read off BIS."""
    return bool(_s(rec.get("ecb_violation_number")) or _s(rec.get("ecb_violation_status")))


def money(v: Any) -> Optional[float]:
    """The amount, or None when the record states none."""
    s = _s(v).replace("$", "").replace(",", "")
    try:
        return float(s) if s else None
    except ValueError:
        return None


def balance(rec: Dict[str, Any]) -> Optional[float]:
    for k in ("balance_due", "penalty_balance_due"):
        n = money(rec.get(k))
        if n is not None:
            return n
    return None


def hearing_day(rec: Dict[str, Any]) -> Optional[date]:
    return dob_penalty.hearing_day(rec)


def hearing_time(v: Any) -> Optional[str]:
    """'830' -> '08:30', '1030' -> '10:30', '130' -> '13:30' (OATH sits by day:
    an hour before 7 is the afternoon). None for anything not a clock time."""
    s = _s(v)
    if not re.fullmatch(r"\d{3,4}", s):
        return None
    h, m = int(s[:-2]), int(s[-2:])
    if m > 59 or not 1 <= h <= 23:
        return None
    if h < 7:
        h += 12
    return f"{h:02d}:{m:02d}"


def _outcome(rec: Dict[str, Any]) -> str:
    """OATH's word for the hearing ('' while there is none)."""
    out = _s(rec.get("hearing_status")).upper()
    return "" if out in ("", "PENDING", "NEW ISSUANCE") or "RESCHEDUL" in out or "ADJOURN" in out else out


def state(rec: Dict[str, Any], today: Optional[date] = None) -> str:
    """The summons's resolution_state, from the city's own fields."""
    today = today or dob_penalty.ny_today()
    cert = _s(rec.get("certification_status")).upper()
    ecb = _s(rec.get("ecb_violation_status")).upper()
    out = _outcome(rec)
    owed = balance(rec)
    day = hearing_day(rec)
    ahead = day is not None and day >= today

    if _ENDED.search(out) or "DISMISS" in cert or "DISMISS" in ecb:
        return "dismissed"
    corrected = "ACTIVE" not in ecb and (bool(_ACCEPTED.search(cert)) or "RESOLVE" in ecb or "CLOSED" in ecb)
    if _CURED.search(cert) or _CURED.search(out):
        return BALANCE_DUE if (owed or 0) > 0 else "resolved"
    if corrected:
        if ahead:
            return CORRECTION_ACCEPTED
        if (owed or 0) > 0:
            return BALANCE_DUE if out else CORRECTION_ACCEPTED
        return "certified" if _ACCEPTED.search(cert) else "resolved"
    if "DISAPPROVED" in cert:
        return CORRECTION_REJECTED
    if "PENDING" in cert:
        return "cure_pending"
    if ahead:
        return "hearing_scheduled"
    return "hearing_past" if day else "open"


# ── What to say ─────────────────────────────────────────────────────────────

def amount_text(v: Any) -> str:
    n = money(v)
    if n is None or n <= 0:
        return ""
    return f"${n:,.0f}" if n == int(n) else f"${n:,.2f}"


def when_text(rec: Dict[str, Any]) -> str:
    """'Jan 6, 2027 at 8:30 AM' ('' with no readable day)."""
    d = hearing_day(rec)
    if d is None:
        return ""
    text = f"{d.strftime('%b')} {d.day}, {d.year}"
    raw = _s(rec.get("hearing_time"))
    t = raw if re.fullmatch(r"\d{2}:\d{2}", raw) else hearing_time(raw)
    if t:
        h, m = int(t[:2]), int(t[3:])
        text += f" at {h % 12 or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"
    return text


def advice(rec: Dict[str, Any], today: Optional[date] = None) -> Optional[str]:
    """The next step for an open summons whose correction or decision is in, or
    that has a hearing ahead. None when the caller's own wording applies."""
    today = today or dob_penalty.ny_today()
    st = state(rec, today)
    day = hearing_day(rec)
    ahead = day is not None and day >= today
    owed = amount_text(balance(rec))
    if st == CORRECTION_ACCEPTED and ahead:
        return (f"DOB accepted the correction, but the case is still open. Hearing {when_text(rec)}"
                + (f", {owed} at stake" if owed else "") + ". Attend it, or settle it with OATH first.")
    if st == CORRECTION_ACCEPTED:
        return ("DOB accepted the correction, but the case is still open"
                + (f": the hearing was {when_text(rec)} and no decision is posted yet" if day else "")
                + (f". {owed} still shows as due" if owed else "") + ". Check the result with OATH.")
    if st == BALANCE_DUE:
        return (f"{owed} is still owed on this summons. Pay OATH or confirm it was paid."
                if owed else "Money is still owed on this summons. Pay OATH or confirm it was paid.")
    if st == CORRECTION_REJECTED:
        return ("DOB rejected the certificate of correction. Fix what DOB cited and file it again"
                + (f" before the hearing on {when_text(rec)}" if ahead else "") + ".")
    if ahead:
        return (f"Correct the condition and file the certificate of correction. Hearing {when_text(rec)}"
                + (f", {owed} at stake" if owed else "") + ".")
    return None
