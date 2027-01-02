"""Daily renewal-digest computation.

Pure-function core: given a set of (project, permit, company) tuples
and today's date, return the list of alerts that crossed a threshold
TODAY. The cron in server.py groups results per company and sends one
email per company per day.

Cadences from spec §4 (locked, post-step-5 amendment):
  insurance:  T-30, T-14, T-7, T-5, T-0 (T-5 = "last call for auto-extension")
  gc_license: T-90, T-60, T-30, T-14
  permit_expiry: T-30, T-14, T-7, T-1, T-0, counted to the DATE DOB PRINTS
  hearing:    T-30, T-14, T-7, T-1, T-0  (ECB / OATH hearing, still open)
  permit_1yr: T-30, T-14, T-7  (ONLY a live permit DOB gives no date for)
  shed_90d:   T-60, T-30, T-14, T-7  (likewise, a shed with no date)

THE PERMIT DATE (2026-12-28). Every permit was counted from issue date + 365
days and the city's own expiration date was never read. A permit usually ends
sooner, with the contractor's insurance, so most would have had no email before
they expired.

Boundary semantics: an alert fires on the day `effective_expiry -
today_days == threshold`. Crossing the threshold the day before
(yesterday) does NOT re-fire today. Crossing AT threshold (today)
fires exactly once. This means:
  - days_left == 14 today → fires
  - days_left == 14 yesterday → fired yesterday, not today
  - days_left == 13 today → does not fire (threshold was 14)

permit_expiry and hearing are BANDS, not exact days: each is due from the day it
enters a threshold until it is sent once for that threshold. A run that did not
happen, a send that failed, or a hearing the city posts ten days out is told the
next morning, not skipped to the next threshold (CATCH_UP; the cron ignores the
sent date for these kinds).

Single-event-per-day semantics. The cron schedules at 7am ET; running
twice on the same day produces an idempotency check via the
`renewal_alert_sent` collection (one row per (company, alert_kind,
expiry_date, threshold)).

Opt-out semantics:
  - Company admins: default opt-IN. They can disable in user settings.
  - Non-admin PMs: default opt-OUT. Admin invites them with a toggle.
  - Mailbox alias: a company can route digests to a shared inbox via
    `companies.renewal_digest_alias_email`.
"""

from __future__ import annotations

import logging
from html import escape
from dataclasses import dataclass, field
from datetime import date, datetime, timezone, timedelta
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional, Tuple

from lib import dob_penalty, ecb_case, permit_dates, wa_alerts
from lib.insurance_expiry import (
    INSURANCE_DATE_UNREADABLE,
    quote as insurance_quote,
    read_expiry,
)


logger = logging.getLogger(__name__)


# ── Cadences ─────────────────────────────────────────────────────────

class AlertKind(str, Enum):
    INSURANCE = "insurance"
    GC_LICENSE = "gc_license"
    PERMIT_1YR = "permit_1yr"
    SHED_90D = "shed_90d"
    #: A permit's own expiration date, as DOB prints it.
    PERMIT_EXPIRY = "permit_expiry"
    #: An ECB / OATH hearing still to go to.
    HEARING = "hearing"
    #: An insurance record whose expiry cannot be read. NOT A THRESHOLD ALERT
    #: — there is no date to count down from, which is the whole problem — so
    #: it has no entry in CADENCES and does not go through
    #: `_crossed_threshold_today`. See the insurance loop below.
    INSURANCE_UNREADABLE = "insurance_unreadable"


CADENCES: Dict[AlertKind, List[int]] = {
    AlertKind.INSURANCE:  [30, 14, 7, 5, 0],
    AlertKind.GC_LICENSE: [90, 60, 30, 14],
    AlertKind.PERMIT_1YR: [30, 14, 7],
    AlertKind.SHED_90D:   [60, 30, 14, 7],
    AlertKind.PERMIT_EXPIRY: [30, 14, 7, 1, 0],
    AlertKind.HEARING:    [30, 14, 7, 1, 0],
    # INSURANCE_UNREADABLE is deliberately absent — a cadence is a list of
    # days-until-expiry, and this alert exists precisely because days-until
    # cannot be computed.
}


#: Kinds told ONCE per threshold, on the first run inside it (see the module
#: doc). The cron's sent-already check leaves the sent date out for these.
CATCH_UP = frozenset({AlertKind.PERMIT_EXPIRY, AlertKind.HEARING})


# ── Result shapes ────────────────────────────────────────────────────

@dataclass
class RenewalAlert:
    """One row in a company's daily digest. The cron groups by
    company_id, sorts by urgency, formats the email."""
    company_id: str
    company_name: str
    kind: AlertKind
    threshold_days: int             # 30/14/7/5/0/etc.
    expiry_date: str                # ISO string for stable idempotency keys
    expiry_label: str               # human "GC License" / "Workers' Comp" / etc.
    permit_id: Optional[str] = None
    permit_job_number: Optional[str] = None
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)
    #: The real days left. A CATCH_UP alert can be sent inside its band, when
    #: this is fewer than threshold_days; None means they are the same.
    days_left: Optional[int] = None

    @property
    def days(self) -> int:
        return self.threshold_days if self.days_left is None else self.days_left

    def idempotency_key(self) -> Dict[str, Any]:
        """One alert per (company, kind, expiry, threshold) per day.
        Sending again same-day is a no-op; sending tomorrow with a
        different threshold (T-7 after yesterday's T-14) is a new row."""
        key = {
            "company_id": self.company_id,
            "kind": self.kind.value,
            "expiry_date": self.expiry_date,
            "threshold_days": self.threshold_days,
            "permit_id": self.permit_id,
        }
        if self.kind in CATCH_UP:
            # These carry DOB's own record id, which two jobs on one building
            # share: each job is told on its own.
            key["project_id"] = self.project_id
        return key


# ── Threshold logic ──────────────────────────────────────────────────

def _days_between(today: datetime, target: datetime) -> int:
    """Calendar-day difference, rounded by floor. UTC-aware on both
    sides; caller normalizes."""
    return (target.date() - today.date()).days


def _utc(dt) -> Optional[datetime]:
    """Coerce strings or naive datetimes to UTC-aware. None passes through.
    Mirrors the same helper in eligibility_v2 — kept local to avoid a
    cross-module import cycle."""
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            from dateutil import parser as dp
            parsed = dp.parse(dt)
            return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
        except Exception:
            return None
    if isinstance(dt, datetime):
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return None


def _crossed_threshold_today(
    days_left: int,
    cadence: List[int],
) -> Optional[int]:
    """Returns the threshold value if today's days_left equals one of
    the cadence values, else None. Exact-equality semantics: T-14 fires
    only on the day days_left == 14, not 13 or 15. Avoids re-firing
    over a multi-day window."""
    if days_left in cadence:
        return days_left
    return None


def _band(days_left: int, cadence: List[int]) -> Optional[int]:
    """The threshold `days_left` is inside: the smallest one not below it. None
    before the first threshold and once the day has passed."""
    if days_left < 0:
        return None
    return min((t for t in cadence if t >= days_left), default=None)


# ── Per-company alert computation ────────────────────────────────────

def compute_company_alerts(
    *,
    company: dict,
    permits: List[dict],
    today: datetime,
    summonses: Iterable[dict] = (),
) -> List[RenewalAlert]:
    """Given a company doc, its permits (with denormalized project info),
    and today's date, return all alerts that fire today.

    `permits` items must have at minimum:
      _id, project_id, project_name, job_number, issuance_date,
      permit_class, filing_system
    and carry expiration_date + permit_status: the reminder counts to DOB's own
    date, and a finished permit (lib/permit_dates) has none. Pass ONE row per
    permit, the newest. `summonses` are the company's newest violation rows; the
    open ones with a hearing ahead are reminded of it.

    The function reads insurance + license dates straight off `company`
    and computes per-permit annual/shed dates inline. It does NOT call
    the eligibility evaluator — alerts are independent of the
    renewal-strategy resolution because the digest is informational,
    not a hard gate.
    """
    alerts: List[RenewalAlert] = []
    company_id = str(company.get("_id"))
    company_name = company.get("name") or "Your company"

    # ── Insurance alerts ──
    for ins_type, label in [
        ("general_liability", "General Liability"),
        ("workers_comp",      "Workers' Comp"),
        ("disability",        "Disability"),
    ]:
        rec = _find_insurance(company, ins_type)
        if not rec:
            continue
        # ── AN EXPIRY NOBODY CAN READ IS A DIGEST ROW OF ITS OWN ────────────
        #
        # This used to be `exp = _utc(...)` followed by `if not exp: continue`,
        # and `None` came back for BOTH an absent date and an unparseable one.
        # The absent case is right to skip — there is nothing to remind anyone
        # about. The unparseable case meant this company NEVER received a
        # T-30/T-14/T-7/T-5/T-0 alert for that policy, for the life of the
        # record, and the run said nothing. Silence is the one outcome a digest
        # must not have: it is the only thing that reaches an admin who is not
        # looking at the app.
        #
        # So it becomes a row, and a row with no countdown in it. `read_expiry`
        # has already logged the error and named the record.
        read = read_expiry(
            rec.get("expiration_date"),
            where=f"company={company_id} {ins_type}",
        )
        if read.unreadable:
            alerts.append(RenewalAlert(
                company_id=company_id,
                company_name=company_name,
                kind=AlertKind.INSURANCE_UNREADABLE,
                # ZERO IS NOT "EXPIRED TODAY" HERE, and the two places that
                # would read it that way — `digest_subject` and
                # `_alert_row_html` — branch on the KIND before they look at
                # this number. It is 0 so the alert sorts to the top of a
                # digest, which is where "we cannot tell whether your
                # insurance is valid" belongs.
                threshold_days=0,
                # THE RAW STRING IS THE IDEMPOTENCY KEY, not a date. One row
                # per (company, kind, this value, 0, sent_date), so the alert
                # repeats DAILY until the value is fixed and stops the day it
                # is — and correcting one typo into another still alerts,
                # because the key changed.
                expiry_date=insurance_quote(read.raw),
                expiry_label=label,
                extra={"insurance_type": ins_type, "unreadable_raw": insurance_quote(read.raw)},
            ))
            continue
        exp = read.at
        if not exp:
            continue
        days_left = _days_between(today, exp)
        threshold = _crossed_threshold_today(days_left, CADENCES[AlertKind.INSURANCE])
        if threshold is None:
            continue
        alerts.append(RenewalAlert(
            company_id=company_id,
            company_name=company_name,
            kind=AlertKind.INSURANCE,
            threshold_days=threshold,
            expiry_date=exp.date().isoformat(),
            expiry_label=label,
            extra={"insurance_type": ins_type},
        ))

    # ── GC License alert ──
    license_exp = _utc(company.get("gc_license_expiration"))
    if license_exp:
        days_left = _days_between(today, license_exp)
        threshold = _crossed_threshold_today(days_left, CADENCES[AlertKind.GC_LICENSE])
        if threshold is not None:
            alerts.append(RenewalAlert(
                company_id=company_id,
                company_name=company_name,
                kind=AlertKind.GC_LICENSE,
                threshold_days=threshold,
                expiry_date=license_exp.date().isoformat(),
                expiry_label="GC License",
            ))

    # ── Hearings ──
    ny_day = today.date()
    for row in summonses:
        day = ecb_case.hearing_day(row)
        if day is None or not dob_penalty.hearing_pending(row, ny_day) or wa_alerts.is_closed(row):
            continue
        days_left = (day - ny_day).days
        threshold = _band(days_left, CADENCES[AlertKind.HEARING])
        if threshold is None:
            continue
        number = str(row.get("violation_number") or row.get("raw_dob_id") or "")
        alerts.append(RenewalAlert(
            company_id=company_id, company_name=company_name,
            kind=AlertKind.HEARING, threshold_days=threshold, days_left=days_left,
            expiry_date=day.isoformat(), expiry_label="Hearing",
            permit_id=f"summons:{number}", permit_job_number=number,
            project_id=row.get("project_id"), project_name=row.get("project_name"),
            extra={"when": ecb_case.when_text(row),
                   "amount": ecb_case.amount_text(row.get("balance_due") or row.get("penalty_amount")),
                   "corrected": row.get("resolution_state") == ecb_case.CORRECTION_ACCEPTED},
        ))

    # ── Permit-side alerts ──
    for permit in permits:
        if permit_dates.finished(permit) or permit_dates.revoked(permit):
            continue            # nothing to renew
        city = permit_dates.expiry(permit)
        if city is not None:
            days_left = (city - ny_day).days
            threshold = _band(days_left, CADENCES[AlertKind.PERMIT_EXPIRY])
            if threshold is not None:
                alerts.append(RenewalAlert(
                    company_id=company_id, company_name=company_name,
                    kind=AlertKind.PERMIT_EXPIRY, threshold_days=threshold, days_left=days_left,
                    expiry_date=city.isoformat(),
                    expiry_label=str(permit.get("work_type") or "Permit"),
                    # The DOB permit, not the row: a change of status writes a
                    # new row, and the same reminder must not go twice.
                    permit_id=str(permit.get("raw_dob_id") or permit.get("_id")),
                    permit_job_number=permit.get("job_number"),
                    project_id=permit.get("project_id"),
                    project_name=permit.get("project_name"),
                ))
            continue
        if permit_dates.not_issued(permit):
            continue            # approved, not issued: no permit to expire

        # DOB prints no expiration date (DOB NOW Electrical). The one-year mark
        # is OUR estimate, and the email says so.
        # Skip permits where issuance_date is missing — eligibility
        # already flags those via blocking_reasons.
        issuance = _utc(permit.get("issuance_date"))
        if not issuance:
            continue

        permit_class = (permit.get("permit_class") or "standard").lower()

        if permit_class == "sidewalk_shed":
            shed_expiry = issuance + timedelta(days=90)
            days_left = _days_between(today, shed_expiry)
            threshold = _crossed_threshold_today(days_left, CADENCES[AlertKind.SHED_90D])
            if threshold is not None:
                alerts.append(RenewalAlert(
                    company_id=company_id,
                    company_name=company_name,
                    kind=AlertKind.SHED_90D,
                    threshold_days=threshold,
                    expiry_date=shed_expiry.date().isoformat(),
                    expiry_label="Sidewalk shed (90-day cap)",
                    permit_id=str(permit.get("_id")),
                    permit_job_number=permit.get("job_number"),
                    project_id=permit.get("project_id"),
                    project_name=permit.get("project_name"),
                ))
            continue

        # Standard permit — 1-year-since-issuance ceiling.
        ceiling = issuance + timedelta(days=365)
        days_left = _days_between(today, ceiling)
        threshold = _crossed_threshold_today(days_left, CADENCES[AlertKind.PERMIT_1YR])
        if threshold is not None:
            alerts.append(RenewalAlert(
                company_id=company_id,
                company_name=company_name,
                kind=AlertKind.PERMIT_1YR,
                threshold_days=threshold,
                expiry_date=ceiling.date().isoformat(),
                expiry_label="Permit: one year from issue (DOB lists no expiration date)",
                permit_id=str(permit.get("_id")),
                permit_job_number=permit.get("job_number"),
                project_id=permit.get("project_id"),
                project_name=permit.get("project_name"),
            ))

    return alerts


def _find_insurance(company: dict, ins_type: str) -> Optional[dict]:
    for r in company.get("gc_insurance_records") or []:
        if isinstance(r, dict) and r.get("insurance_type") == ins_type:
            return r
    return None


# ── Email body composition ──────────────────────────────────────────

# Subject template per priority (T-0 today is most urgent).
def digest_subject(alerts: List[RenewalAlert], company_name: str) -> str:
    if not alerts:
        return f"LeveLog renewal digest — {company_name}"
    most_urgent = min(alerts, key=lambda a: a.days)
    # KIND BEFORE NUMBER. An unreadable-expiry alert carries threshold_days=0
    # so it sorts first, and the line below would then put "action expired
    # TODAY" on a policy that may well be valid for years. The subject is the
    # only part most people read, so it must not assert an expiry we could not
    # read in the first place.
    if most_urgent.kind == AlertKind.INSURANCE_UNREADABLE:
        return f"⚠ {company_name}: {INSURANCE_DATE_UNREADABLE}"
    if most_urgent.kind == AlertKind.HEARING and most_urgent.days <= 30:
        n = most_urgent.days
        when = "TODAY" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"
        return f"⚠ {company_name}: DOB hearing {when}"
    if most_urgent.kind == AlertKind.PERMIT_EXPIRY and most_urgent.days <= 7:
        n = most_urgent.days
        when = "TODAY" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"
        return f"⚠ {company_name}: DOB permit expires {when}"
    if most_urgent.days == 0:
        return f"⚠ {company_name}: action expired TODAY"
    if most_urgent.days <= 7:
        return f"⚠ {company_name}: renewal action in {most_urgent.days} days"
    return f"LeveLog renewal digest — {company_name} ({len(alerts)} item{'s' if len(alerts) != 1 else ''})"


def digest_html(alerts: List[RenewalAlert], company_name: str) -> str:
    """Single-column HTML digest. Sectioned by alert kind."""
    if not alerts:
        return ""

    by_kind: Dict[AlertKind, List[RenewalAlert]] = {}
    for a in alerts:
        by_kind.setdefault(a.kind, []).append(a)

    sections = []
    section_titles = {
        AlertKind.INSURANCE:  "📋 Insurance",
        AlertKind.GC_LICENSE: "🪪 GC License",
        AlertKind.HEARING: "⚖️ Hearings · Audiencias",
        AlertKind.PERMIT_EXPIRY: "🏗️ Permits expiring · Permisos por vencer",
        AlertKind.PERMIT_1YR: "🏗️ Permits with no DOB expiration date",
        AlertKind.SHED_90D:   "🛠️ Sidewalk Shed (LL48)",
        AlertKind.INSURANCE_UNREADABLE: "❓ Insurance date unreadable",
    }

    # THE ORDER IS THE LIST, AND A KIND MISSING FROM IT IS DROPPED SILENTLY.
    # That is how this loop is built — `by_kind` is consulted per entry, never
    # iterated — so a new AlertKind that is not added here produces alerts
    # that pass idempotency, count towards the total, and appear nowhere in the
    # body. `tests/test_insurance_date_is_a_date.py` walks every member of the
    # enum through this function and fails on any kind that renders nowhere,
    # because the failure has no other symptom.
    # Unreadable goes FIRST: it is the one row the reader cannot act on by
    # renewing something.
    for kind in [AlertKind.INSURANCE_UNREADABLE, AlertKind.HEARING, AlertKind.INSURANCE,
                 AlertKind.GC_LICENSE, AlertKind.PERMIT_EXPIRY, AlertKind.PERMIT_1YR,
                 AlertKind.SHED_90D]:
        rows = by_kind.get(kind) or []
        if not rows:
            continue
        rows.sort(key=lambda a: (a.days, str(a.project_name or ""), str(a.permit_job_number or "")))
        items_html = "\n".join(_alert_row_html(a) for a in rows)
        sections.append(
            f"<h3 style='margin:24px 0 8px;font-size:15px;color:#0A1929'>"
            f"{section_titles[kind]}</h3>\n"
            f"<ul style='padding-left:18px;margin:0'>{items_html}</ul>"
        )

    return (
        "<div style='font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;"
        "max-width:600px;color:#0A1929;line-height:1.5'>"
        f"<h2 style='margin:0 0 8px'>Daily renewal digest — {escape(str(company_name))}</h2>"
        "<p style='color:#666;margin:0 0 16px;font-size:14px'>"
        # "crossing threshold today" was true of every alert until the
        # unreadable kind, which crosses nothing — it is here because a
        # threshold could not be computed at all. "needing attention" covers
        # both without claiming the wrong thing about either.
        f"{len(alerts)} item{'s' if len(alerts) != 1 else ''} needing attention today."
        + (" Update insurance/license at DOB NOW (use the licensee's NYC.ID) "
           "and the affected permits will auto-extend end-of-day."
           if by_kind.get(AlertKind.INSURANCE) or by_kind.get(AlertKind.GC_LICENSE) else "")
        + "</p>"
        + "\n".join(sections)
        + "</div>"
    )


def _alert_row_html(a: RenewalAlert) -> str:
    # THE UNREADABLE ROW SAYS WHAT IT DOES NOT KNOW. Every other row in this
    # digest counts days, and this one cannot: `expiry_date` holds the stored
    # STRING rather than a date, and threshold_days is 0 only for sorting. It
    # gets its own sentence, with the value quoted and the fix named, and it
    # never claims an expiry.
    if a.kind == AlertKind.INSURANCE_UNREADABLE:
        return (
            f"<li style='margin:6px 0'>"
            f"<strong style='color:#dc2626'>{escape(str(a.expiry_label))}</strong>: "
            f"<span style='color:#dc2626'>{INSURANCE_DATE_UNREADABLE}</span> "
            f"— stored as <code>{escape(str(a.expiry_date))}</code>. This is NOT the same "
            "as no insurance on file; the date is on the record and cannot be "
            "read, so no renewal reminder can be sent for it. Re-enter it in "
            "Settings &rarr; Insurance.</li>"
        )
    if a.kind in (AlertKind.HEARING, AlertKind.PERMIT_EXPIRY):
        return _deadline_row_html(a)
    days_phrase = (
        "EXPIRED TODAY" if a.threshold_days == 0
        else f"expires in {a.threshold_days} day{'s' if a.threshold_days != 1 else ''}"
    )
    color = "#dc2626" if a.threshold_days <= 7 else "#d97706" if a.threshold_days <= 14 else "#0A1929"
    permit_clause = ""
    if a.permit_job_number:
        permit_clause = f" — Job <code>{escape(str(a.permit_job_number))}</code>"
        if a.project_name:
            permit_clause += f" at {escape(str(a.project_name))}"
    return (
        f"<li style='margin:6px 0'>"
        f"<strong style='color:{color}'>{escape(str(a.expiry_label))}</strong>: "
        f"<span style='color:{color}'>{days_phrase}</span> ({escape(str(a.expiry_date))})"
        f"{permit_clause}</li>"
    )


_ES_MONTHS = ("ene", "feb", "mar", "abr", "may", "jun",
              "jul", "ago", "sep", "oct", "nov", "dic")


def _deadline_row_html(a: RenewalAlert) -> str:
    """A hearing or a permit's own expiration, English then Spanish."""
    n = a.days
    day = date.fromisoformat(a.expiry_date)
    en = "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"
    es = "hoy" if n == 0 else "mañana" if n == 1 else f"en {n} días"
    es_day = f"{day.day} {_ES_MONTHS[day.month - 1]} {day.year}"
    en_day = f"{day.strftime('%b')} {day.day}, {day.year}"
    color = "#dc2626" if n <= 7 else "#d97706" if n <= 14 else "#0A1929"
    num = escape(str(a.permit_job_number or ""))
    at_en = f" at {escape(str(a.project_name))}" if a.project_name else ""
    at_es = f" en {escape(str(a.project_name))}" if a.project_name else ""
    if a.kind == AlertKind.HEARING:
        money = escape(str(a.extra.get("amount") or ""))
        lead = f"Hearing {en}"
        line = (f"{escape(str(a.extra.get('when') or en_day))} · summons <code>{num}</code>{at_en}"
                + (f" · {money} at stake" if money else "") + "."
                + (" DOB accepted the correction, but the hearing still stands."
                   if a.extra.get("corrected") else "")
                + " Attend it, or settle it with OATH first.")
        spanish = (f"Audiencia {es} ({es_day}) · citación {num}{at_es}"
                   + (f" · {money} en juego" if money else "") + "."
                   + (" El DOB aceptó la corrección, pero la audiencia sigue en pie."
                      if a.extra.get("corrected") else "")
                   + " Asista o resuélvala antes con OATH.")
    else:
        work = escape(str(a.expiry_label))
        lead = f"Expires {en}"
        line = f"{en_day} · {work} <code>{num}</code>{at_en}. Renew it on DOB NOW."
        spanish = f"Vence {es} ({es_day}) · permiso {num}{at_es}. Renuévelo en DOB NOW."
    return (f"<li style='margin:8px 0'><strong style='color:{color}'>{lead}</strong>: {line}"
            f"<br><span style='color:#666;font-size:13px'>{spanish}</span></li>")
