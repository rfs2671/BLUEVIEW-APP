"""One rule for a DOB permit's dates: is it finished, how many days are left,
and what to say about it.

THE LIVE DEFECTS (2026-12-28), each from a place that worked it out for itself:

  * the reminder email counted from issue date + 365 days and never read the
    city's expiration date, so most live permits would have had no warning;
  * "days left" was a UTC instant floored to whole days, so a permit good
    through Jan 15 read EXPIRED just after midnight on Jan 14, or the evening of
    the 13th when the city's date carries no hour;
  * a signed-off permit past its date said "Stop permitted work".

RULES. Days are New York calendar days. DOB's expiration date is the last valid
day: expired means today is AFTER it. The status is read before the date: work
that is signed off, cancelled or withdrawn has no deadline.

Pure: no DB, no HTTP; the clock is read only when `today` is omitted.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from lib import dob_penalty, wa_gc

SOON_DAYS = 30

#: The statuses the permit files write, all of them (counted 2026-12-28):
#:   rbx6-tga4  Permit Issued / Signed-off
#:   dm9a-ab7w  Permit Issued / Approved / Complete / Cancel / Cancelled /
#:              Filing Withdrawn / Abandoned / Inspections Complete / Withdrawn /
#:              Full Demolition Signed-off / Pending Payment ... / On Hold ...
#:   ipu4-2q9a  ISSUED / RE-ISSUED / IN PROCESS / REVOKED
_FINISHED = r"(^|[^a-z])(signed?[ -]*off|complete|cancel|cancell?ed|withdrawn|abandoned)([^a-z]|$)"
FINISHED_RE = re.compile(_FINISHED, re.IGNORECASE)
_NOT_FINISHED = re.compile(r"\b(not|never|un)\b[ -]*(yet[ -]*)?(signed|complete)", re.IGNORECASE)
_NOT_ISSUED = re.compile(r"^(approved|in process|pre-filing|pending|on hold - returned check)", re.IGNORECASE)

#: The same rule for a Mongo $match on `permit_status` (no negated form exists
#: in the files above): revoked is not live either.
MONGO_NOT_LIVE = {"$regex": _FINISHED + "|^revoked$", "$options": "i"}


def status(row: Dict[str, Any]) -> str:
    for k in ("permit_status", "filing_status", "job_status", "current_status", "status"):
        v = str((row or {}).get(k) or "").strip()
        if v:
            return v
    return ""


def finished(row: Dict[str, Any]) -> bool:
    """Signed off, complete, cancelled, withdrawn or abandoned: no deadline."""
    st = status(row)
    return bool(FINISHED_RE.search(st)) and not _NOT_FINISHED.search(st)


def revoked(row: Dict[str, Any]) -> bool:
    return "REVOKED" in status(row).upper()


def not_issued(row: Dict[str, Any]) -> bool:
    return bool(_NOT_ISSUED.search(status(row)))


def expiry(row: Dict[str, Any]) -> Optional[date]:
    for k in ("expiration_date", "permit_expiration_date", "expired_date"):
        d = wa_gc.parse_dob_date((row or {}).get(k))
        if d is not None:
            return d
    return None


def issued(row: Dict[str, Any]) -> Optional[date]:
    for k in ("issuance_date", "issued_date", "permit_issued_date", "permit_si_issuance_date"):
        d = wa_gc.parse_dob_date((row or {}).get(k))
        if d is not None:
            return d
    return None


def advice(row: Dict[str, Any], today: Optional[date] = None) -> Tuple[str, str]:
    """(severity, next_action) for a permit, raw or stored."""
    today = today or dob_penalty.ny_today()
    if finished(row):
        return "Good", f"DOB shows this permit as {status(row)}. Nothing to renew."
    if revoked(row):
        return "Action", "DOB revoked this permit. Stop the work it covers and contact your expediter."
    exp = expiry(row)
    if exp is not None:
        left = (exp - today).days
        day = f"{exp.strftime('%b')} {exp.day}, {exp.year}"
        if left < 0:
            return "Action", (f"EXPIRED: Permit expired {day}. Stop permitted work and file renewal immediately.")
        if left == 0:
            return "Action", f"Permit expires today ({day}). File renewal on DOB NOW."
        if left <= SOON_DAYS:
            return "Action", (f"Permit expires in {left} day{'s' if left != 1 else ''} ({day}). "
                              "File renewal on DOB NOW.")
    elif "EXPIRED" in status(row).upper():
        return "Action", "EXPIRED: Permit has expired. Stop permitted work and file renewal immediately."
    if not_issued(row):
        return "Good", f"Not an issued permit yet. DOB shows it as {status(row)}."
    return "Good", "Permit is active and current. No action needed."


# ── Which copy of one permit is the current one ─────────────────────────────
#
# A renewal keeps the permit's number and gets a new sequence number, a new
# issue date and a new expiration date -- and can be filed under the lot's OTHER
# building number. The sync kept whichever copy it read first, the project's own
# BIN, and told the contractor to stop work under a permit that was renewed.

def _int(v: Any) -> int:
    m = re.match(r"\s*(\d+)", str(v or ""))
    return int(m.group(1)) if m else 0


def rank(rec: Dict[str, Any]) -> Tuple[date, int, date]:
    """Later is newer: issue date, then sequence, then expiration."""
    return (issued(rec) or date.min,
            _int(rec.get("sequence_number") or rec.get("permit_sequence__")),
            expiry(rec) or date.min)


def newer(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """True when permit copy `a` supersedes copy `b`."""
    return rank(a) > rank(b)


def newest_rows(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One stored row per permit, the newest: dob_logs keeps a row per change."""
    from lib import wa_alerts
    rows = list(rows)
    return wa_alerts.latest_per_record(rows) + [r for r in rows if not r.get("raw_dob_id")]
