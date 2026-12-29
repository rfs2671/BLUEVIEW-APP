"""GC group alerts, every kind, every source — the pure parts.

What a project's GC WhatsApp group is told, each item once ever (the ledger),
never a backlog (each kind is baselined on first sight), inside the project's
send window, with the group's bot on and that kind switched on.

  DOB  new violation · new DOB complaint · stop-work order issued /
       rescinded · violation status change DOB marks Action · permit status
       change (issued / expired / revoked) · permit expiring (30/14/7/1)
  DOT  new DOT violation / summons · DOT permit expiring (30/14/7/1) or
       expired · holiday embargo: an active permit exposed to Nov 15 - Jan 2
       with no waiver (lib/dot_embargo.py; Nov 1, Nov 12, first sight)

ONE FORMAT, every alert:

    🔴 588 Thomas S Boyland St
    <what happened, plain English>
    Violation #35123456 · Oct 7, 2026 · ACTIVE
    Source: DOB · https://…

The number, date, status and link are copied from the record. The "what
happened" line is either a fixed template built from record values, or an AI
sentence that passed wa_gc.check_summary against the record's facts (no
number, date, code or amount the record does not carry); otherwise the
template. Nothing here invents a fine, a deadline or a cure date.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from lib import dob_penalty, dot_embargo, ecb_case, dot_summons, dot_sync, wa_gc

# ── The kinds and their switches ────────────────────────────────────────────

# kind -> the per-project switch (whatsapp_project.<switch>) that gates it.
KIND_SWITCH = {
    "violation": "violation_alerts",
    "permit": "permit_reminders",
    "complaint": "complaint_alerts",
    "swo": "swo_alerts",
    "swo_rescinded": "swo_alerts",
    "violation_status": "violation_status_alerts",
    "permit_status": "permit_status_alerts",
    "dot_violation": "dot_violation_alerts",
    "dot_permit": "dot_permit_alerts",
    # The holiday embargo is about a DOT permit: the DOT permit switch.
    "dot_embargo": "dot_permit_alerts",
    # DOT Phase 1 A (lib/dot_summons): hearing reminders 14/7/1, the one post
    # for a block match whose hearing is near, and a summons that defaulted
    # or was docketed. All about a DOT summons: the DOT summons switch.
    "dot_hearing": "dot_violation_alerts",
    "dot_hearing_pending": "dot_violation_alerts",
    "dot_default": "dot_violation_alerts",
    # An update that issued a Stop Work Order or vacate order, and the one
    # summary for a newly added BIN (lib/dob_alert_gate, ruling 2026-10-22).
    "order": "swo_alerts",
    "order_lifted": "swo_alerts",
    "bin_added": "violation_alerts",
}
SWITCHES = tuple(dict.fromkeys(KIND_SWITCH.values()))
# "violation" and "permit" were baselined by the original GC alerts under one
# marker; every later kind gets its own, so switching it on for a project that
# already has history never posts that history.
LEGACY_KINDS = ("violation", "permit")
NEW_KINDS = tuple(k for k in KIND_SWITCH if k not in LEGACY_KINDS)
# Fed by the DOT sync, not DOB: they wait for the project's first DOT pass.
DOT_KINDS = ("dot_violation", "dot_permit", "dot_embargo",
             "dot_hearing", "dot_hearing_pending", "dot_default")

#: Kinds posted as ONE group post per project per day: every item of these
#: kinds due that day, in ONE post (operator rulings 2026-10-23, 2026-10-28:
#: one DOT post per project per day -- holiday embargo, permit expiry and
#: hearing reminders together, a section each). Each item keeps its own
#: ledger row; the day's post is `gc:<project>:dot_digest:digest:<date>`.
DIGEST_KINDS = ("dot_embargo", "dot_permit", "dot_hearing")
DIGEST_KIND = "dot_digest"

RED, ORANGE, GREEN = "🔴", "🟠", "🟢"

# Wording that marks a violation critical: vacate only. A violation's words
# naming a stop-work order never make it one (operator ruling 2026-11-11).
_CRITICAL_TEXT = re.compile(r"\bvacate\b", re.IGNORECASE)


_SUMMONS_DATASETS = ("6bgk-3dad", "bis-ecb")


def is_summons(rec: Dict[str, Any]) -> bool:
    """An ECB/OATH summons: a penalty notice, never itself a stop-work or
    vacate order, even when its text cites one ("work contrary to SWO") -- and
    even when an older scan stored it typed 'swo' (two production rows,
    39550534Y and 39543624M). A row from the stop-work dataset (it carries a
    stop_work_order_number) is an order."""
    r = rec or {}
    if r.get("stop_work_order_number"):
        return False
    return (bool(r.get("ecb_violation_number"))
            or str(r.get("dataset") or r.get("_dataset") or "") in _SUMMONS_DATASETS
            or str(r.get("violation_subtype") or "").upper() == "ECB")


def is_critical(it: Dict[str, Any]) -> bool:
    """A Stop Work Order or a Vacate order: what may still post on Shabbos
    when the company says so. A rescinded order is not."""
    rec = it.get("rec") or {}
    if it.get("kind") in ("swo", "violation") and is_summons(rec):
        return False
    if it.get("kind") in ("swo", "order"):
        return True
    if it.get("kind") not in ("violation", "complaint"):
        return False
    if it.get("kind") == "complaint":
        # Only DOB's disposition puts a complaint under an order; its text
        # ("work contrary to stop work order") is an allegation.
        from lib.complaint_watch import ORDER_DISPOSITIONS
        return str(rec.get("disposition_code") or "").strip().upper() in ORDER_DISPOSITIONS
    sub = str(rec.get("violation_subtype") or "").upper()
    if sub.startswith(("SWO", "VACATE")):
        return True
    text = " ".join(str(rec.get(k) or "") for k in (
        "violation_type", "violation_category", "description", "category",
        "complaint_category", "summary", "record_type"))
    return bool(_CRITICAL_TEXT.search(text))
CLOSED_WORDS = ("certified", "dismissed", "paid", "resolved", "closed",
                "rescind", "lifted", "complied", "withdrawn")

# ── Is a status text a closed one? ──────────────────────────────────────────
#
# DEFECT MEASURED (2026 audit): is_closed() did SUBSTRING matching over
# CLOSED_WORDS, so 'UNPAID' ('paid'), 'UNRESOLVED' ('resolved'), 'NOT CERTIFIED'
# ('certified') and 'NOT COMPLIED' ('complied') all read as CLOSED. Those are
# the OPEN states of a violation, so an unpaid/unresolved violation was dropped
# from the new-violation alerts and from every "open" count built on it.
#
# RULE: tokenise the NORMALISED status (upper-case, every non-alphanumeric run is
# a separator, so 'UN-RESOLVED' -> UN RESOLVED) and look for WHOLE WORDS from the
# closed vocabulary. A closed word directly preceded by a negator (NOT / NO /
# NON / UN / NEVER / WITHOUT / NOT-YET) is NOT closed. Words that merely CONTAIN
# a closed word (UNPAID, UNRESOLVED, UNCERTIFIED, NONCOMPLIED) are different
# tokens and never match. OPEN / ACTIVE / PENDING carry no closed word and so
# are open by construction.
#
# The vocabulary adds the BARE forms BIS really writes ('V-DOB VIOLATION -
# RESOLVE' / '... DISMISS': see server._classify_resolution_state), which the
# old substring test could not match either ('resolved' is not in 'resolve').
_CLOSED_TOKENS = frozenset({
    "CERTIFIED", "DISMISSED", "DISMISS", "PAID", "RESOLVED", "RESOLVE",
    "CLOSED", "CLOSE", "RESCINDED", "RESCIND", "LIFTED", "COMPLIED",
    "WITHDRAWN",
})
_NEGATORS = frozenset({"NOT", "NO", "NON", "UN", "NEVER", "WITHOUT"})
_TOKEN_SPLIT = re.compile(r"[^A-Z0-9]+")


def status_tokens(status: Any) -> List[str]:
    return [t for t in _TOKEN_SPLIT.split(str(status or "").upper()) if t]


def status_is_closed(status: Any) -> bool:
    """True when the status TEXT names a closed outcome (whole words, with
    negation handled - see the block comment above).

    "CERTIFICATE ACCEPTED" (a violation's certificate of correction was
    accepted: it is resolved) is closed; found on a real job, where the report
    called it OPEN and HIGH. ACCEPTED alone is not a closed word (a filing can
    be accepted and still be live), so it counts only right after CERT*, and a
    negator before either word keeps it open ("NOT ACCEPTED", "CERTIFICATE
    NOT ACCEPTED")."""
    toks = status_tokens(status)
    for i, t in enumerate(toks):
        before = toks[i - 1] if i > 0 else ""
        if t in _CLOSED_TOKENS and before not in _NEGATORS:
            return True
        if t == "ACCEPTED" and before not in _NEGATORS and before.startswith("CERT"):
            if i < 2 or toks[i - 2] not in _NEGATORS:
                return True
    return False


def kind_baseline_id(project_id: str, kind: str) -> str:
    return f"gc:{project_id}:baseline:{kind}"


# ── Reading records ─────────────────────────────────────────────────────────

def _t(v: Any) -> str:
    return str(v).strip() if v is not None else ""


def _stamp(r: Dict[str, Any]) -> datetime:
    v = r.get("status_changed_at") or r.get("detected_at")
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    return datetime.min.replace(tzinfo=timezone.utc)


def latest_per_record(rows: Iterable[Dict[str, Any]], key: str = "raw_dob_id"
                      ) -> List[Dict[str, Any]]:
    best: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        rid = _t(r.get(key))
        if rid and (rid not in best or _stamp(r) > _stamp(best[rid])):
            best[rid] = r
    return [best[k] for k in sorted(best)]


def is_closed(r: Dict[str, Any]) -> bool:
    if _t(r.get("resolution_state")).lower() in ecb_case.OPEN_CASE_STATES:
        # An ECB summons whose correction DOB accepted ("CERTIFICATE ACCEPTED"
        # reads closed below) while the hearing or the money is still open.
        return False
    for k in ("resolution_state", "complaint_status", "status", "current_status",
              "hearing_status"):
        if status_is_closed(r.get(k)):
            return True
    return bool(_t(r.get("closed_date")))


# ── Open violations: one rule for the app, the DM facts and the brief ───────
#
# A DOB violation or stop-work order is OPEN when its record's NEWEST row
# (latest_per_record) has a resolution_state outside RESOLVED_STATES; a
# missing resolution_state counts as open (conservative). resolution_state
# is classified at ingestion from DOB's own status words
# (server._classify_resolution_state / _swo_resolution_state). The app's
# open-violation tile (/api/dob-logs/summary) applies the same rule in its
# aggregation, over the same record types.
#
# A DOT summons (dot_logs) is open when is_closed() says not: its stored
# status is dot_sync.closed_reason() (PAID IN FULL / DISMISSED / COMPLIED)
# once the summons is settled, else the hearing's status -- the rule
# Upcoming's OATH hearings use.

RESOLVED_STATES = ("certified", "dismissed", "paid", "resolved")
OPEN_VIOLATION_TYPES = ("violation", "swo")


def open_dob_violations(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The open DOB violations and stop-work orders among dob_logs rows:
    the newest row of each, by raw_dob_id."""
    return [r for r in latest_per_record(
                r for r in rows if _t(r.get("record_type")).lower() in OPEN_VIOLATION_TYPES)
            if _t(r.get("resolution_state")).lower() not in RESOLVED_STATES]


def open_dot_summonses(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The open DOT summonses among dot_logs rows (one row per record)."""
    return [r for r in rows
            if _t(r.get("record_type")).lower() == "dot_violation"
            and _t(r.get("number")) and not is_closed(r)]


def record_number(r: Dict[str, Any]) -> str:
    """The record's own number. The keys are the field names the dob_logs
    extractors (server._extract_*_fields) STORE - not the dataset's names.
    DEFECT MEASURED: job_status / cofo / boiler / elevator / facade_fisp fell
    through to ("number",), which none of them has, so they returned '' and
    postable() dropped them."""
    rt = _t(r.get("record_type")).lower()
    order = {
        "violation": ("violation_number",),
        "complaint": ("complaint_number",),
        "swo": ("stop_work_order_number", "violation_number"),
        "permit": ("job_number", "permit_number"),
        "job_status": ("job_filing_number", "job_number"),
        "cofo": ("co_number",),
        "boiler": ("tracking_number", "boiler_id", "device_number"),
        "elevator": ("device_number", "tracking_number"),
        "facade_fisp": ("filing_number", "tracking_number"),
        "dot_violation": ("number",),
        "dot_permit": ("number",),
    }.get(rt, ("number",))
    for k in order:
        v = _t(r.get(k))
        if v:
            return v
    return ""


def record_issue_date(r: Dict[str, Any]) -> Optional[date]:
    rt = _t(r.get("record_type")).lower()
    order = {
        "violation": ("violation_date",),
        "complaint": ("complaint_date",),
        "swo": ("violation_date",),
        "permit": ("issuance_date", "filing_date"),
        "job_status": ("filing_date",),
        "cofo": ("issuance_date",),
        "boiler": ("filing_date", "inspection_date"),
        "elevator": ("filing_date", "inspection_date"),
        "facade_fisp": ("filing_date",),
        "dot_violation": ("issue_date",),
        "dot_permit": ("issue_date",),
    }.get(rt, ("issue_date",))
    for k in order:
        d = wa_gc.parse_dob_date(r.get(k))
        if d:
            return d
    return None


def record_status(r: Dict[str, Any]) -> str:
    for k in ("current_status", "status", "complaint_status", "permit_status",
              "filing_status", "resolution_state"):
        v = _t(r.get(k))
        if v:
            return v
    return ""


# ── What a record's status WAS on a date ────────────────────────────────────
#
# For reports that must say what the regulatory status was on the day they
# describe, not what it is now. Reads the `status_history` contract of
# lib/status_history.py; pure, no database.

def _utc(v: Any) -> Optional[datetime]:
    if not isinstance(v, datetime):
        return None
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)


def _status_events(rows: List[Dict[str, Any]]) -> List[Any]:
    """[(at, order, status)] for every dated status fact the rows carry.

    A row WITH status_history contributes each of its entries. A row WITHOUT
    one (legacy, or a permit/311 diff row written before the field existed)
    contributes ONE fact: its stored status, dated by detected_at (falling
    back to status_changed_at). A diff row's status_changed_at equals its
    detected_at, so for a permit timeline this is "the latest row whose
    status_changed_at/detected_at <= when". Rows with no usable date add
    nothing: a status we cannot date is never claimed for a date.

    THE ORDER KEY BREAKS A TIMESTAMP TIE BY WRITE ORDER: the row's _id (an
    ObjectId grows with insertion), then the entry's place in its history
    array. It used to be the row's position in the caller's list -- the
    order of a find() with no sort, which Mongo does not promise. A row with
    no _id sorts before any row that has one, then by list position."""
    events: List[Any] = []
    for pos, r in enumerate(rows):
        if not isinstance(r, dict):
            continue
        rid = r.get("_id")
        row_key = (1, str(rid), pos) if rid is not None else (0, "", pos)
        hist = r.get("status_history")
        if isinstance(hist, list) and hist:
            for i, e in enumerate(hist):
                at = _utc(e.get("at")) if isinstance(e, dict) else None
                if at is not None:
                    events.append((at, (row_key, i), e.get("status")))
            continue
        at = _utc(r.get("detected_at")) or _utc(r.get("status_changed_at"))
        if at is None:
            continue
        stored = r["current_status"] if "current_status" in r else (
            r.get("status") if "status" in r else r.get("permit_status"))
        events.append((at, (row_key, 0), stored))
    return events


def status_as_of(row_or_rows: Any, when_utc: datetime) -> Optional[str]:
    """The status string a record had at `when_utc`, or None.

    `row_or_rows`: one dob_logs/dot_logs row, or the list of rows that share
    one raw_dob_id (a permit's diff-row timeline). Result is the status of the
    LATEST dated fact at or before `when_utc` (an entry stamped exactly at
    `when_utc` counts; ties go to the later-written fact). Facts are:

      * every `status_history` entry of a row that has one;
      * for a row without history, its stored current_status (status for
        dot_logs) dated by detected_at - so a legacy row is believed ONLY
        from the moment it was first seen: before that, None. Its later
        (unrecorded) changes are unknowable and are not guessed.

    None means "unknown at that time": the record was not yet seen, or the
    status then was empty. Naive datetimes (pymongo's default) are UTC.
    Statuses are returned as stored (history entries are normalised upper
    case already).
    """
    when = _utc(when_utc)
    if when is None:
        raise ValueError("when_utc must be a datetime")
    rows = row_or_rows if isinstance(row_or_rows, (list, tuple)) else [row_or_rows]
    best = None
    for at, order, status in _status_events(list(rows)):
        if at <= when and (best is None or (at, order) >= (best[0], best[1])):
            best = (at, order, status)
    if best is None:
        return None
    return None if best[2] is None else str(best[2])


def closed_as_of(row_or_rows: Any, when_utc: datetime) -> Optional[bool]:
    """Whether the record was CLOSED at `when_utc` by its status text
    (status_is_closed). None when the status then is unknown (see
    status_as_of) - the report layer must say "unknown", not "open"."""
    st = status_as_of(row_or_rows, when_utc)
    return None if st is None else status_is_closed(st)


# ── What a project has to say now ───────────────────────────────────────────

def collect(dob_rows: List[Dict[str, Any]], dot_rows: List[Dict[str, Any]],
            today: date) -> List[Dict[str, Any]]:
    """Every alertable item a project has today: [{kind, item, rec, exp?,
    prev?}]. `item` is the ledger key part — once ever per item."""
    out: List[Dict[str, Any]] = []
    latest = latest_per_record(dob_rows)

    for r in latest:
        rt = _t(r.get("record_type")).lower()
        rid = _t(r.get("raw_dob_id"))
        if rt == "violation" and not is_closed(r):
            out.append({"kind": "violation", "item": rid, "rec": r})
        elif rt == "complaint" and _t(r.get("source")).lower() != "311" \
                and _t(r.get("complaint_source")).lower() != "311" and not is_closed(r):
            out.append({"kind": "complaint", "item": rid, "rec": r})
        elif rt == "swo":
            status = _t(r.get("current_status") or r.get("status")).upper()
            if "RESCIND" in status or "LIFTED" in status:
                if r.get("previous_status") is not None and not r.get("is_seed_transition"):
                    out.append({"kind": "swo_rescinded", "item": f"{rid}:rescinded", "rec": r})
            elif not is_closed(r):
                out.append({"kind": "swo", "item": rid, "rec": r})
        elif rt == "permit":
            if _t(r.get("permit_status")).upper() == "REVOKED":
                continue
            exp = wa_gc.parse_dob_date(r.get("expiration_date"))
            t = wa_gc.permit_threshold_due(exp, today)
            if t is not None:
                out.append({"kind": "permit", "item": f"{rid}:{t}", "rec": r, "exp": exp})

    # Status changes: every change row, not only the latest.
    for r in dob_rows:
        rt = _t(r.get("record_type")).lower()
        prev, cur = _t(r.get("previous_status")), _t(r.get("current_status"))
        if not prev or not cur or prev == cur or r.get("is_seed_transition"):
            continue
        rid, row_id = _t(r.get("raw_dob_id")), _t(r.get("_id"))
        if not rid or not row_id:
            continue
        if rt == "violation" and _t(r.get("severity")) == "Action":
            # A violation is refreshed IN PLACE (one row, status_history grows),
            # so `rid:row_id` names the row, not the transition: a second real
            # change on the same row would be swallowed by the once-ever ledger.
            # From the third history entry on, the entry count is part of the
            # key; the first change keeps the original key shape so nothing
            # already posted is posted again.
            n = len(r.get("status_history") or [])
            item = f"{rid}:{row_id}" if n <= 2 else f"{rid}:{row_id}:{n}"
            out.append({"kind": "violation_status", "item": item,
                        "rec": r, "prev": prev})
        elif rt == "permit" and any(w in cur.upper() for w in ("ISSUED", "EXPIRED", "REVOKED")):
            out.append({"kind": "permit_status", "item": f"{rid}:{row_id}",
                        "rec": r, "prev": prev})

    for r in latest_per_record(dot_rows, key="raw_id"):
        rt = _t(r.get("record_type")).lower()
        rid = _t(r.get("raw_id"))
        if rt == "dot_violation" and not is_closed(r):
            # DOT Phase 1 A, the email's rules: only a summons that is the
            # project's on its own evidence (BBL / address / permit). A block
            # match never posts as new -- not while pending, and not after it
            # is accepted. (The 2-day rule is dob_alert_gate.gc_refusal.)
            if not dot_sync.record_confirmed(r) or dot_summons.how(r) not in (
                    dot_sync.OWN_MATCHES + ("",)):
                continue
            out.append({"kind": "dot_violation", "item": rid, "rec": r})
        elif rt == "dot_permit":
            # Only an active permit ("ISSUED & PRINTED"). A row DOT already
            # shows as EXPIRED / VOIDED / DELINQUENT gets nothing; "expired"
            # below is an active permit whose end date has passed.
            if not dot_sync.permit_is_active(r.get("status")):
                continue
            # A permit by another permittee on the project's block is not the
            # project's until a person says so (dot_sync.permit_confirmed):
            # pending and rejected permits post nothing.
            if not dot_sync.permit_confirmed(r):
                continue
            exp = wa_gc.parse_dob_date(r.get("expiration_date"))
            if exp is None:
                continue
            days = (exp - today).days
            t = wa_gc.permit_threshold_due(exp, today)
            if t is not None:
                out.append({"kind": "dot_permit", "item": f"{rid}:{t}", "rec": r, "exp": exp,
                            "threshold": t, "days": days})
            elif -30 <= days < 0:
                out.append({"kind": "dot_permit", "item": f"{rid}:expired", "rec": r, "exp": exp})

    # Holiday embargo: the same due dates as the email (dot_embargo.due_sends).
    # The item names the permit, season and send date: once ever each.
    permits = [r for r in latest_per_record(dot_rows, key="raw_id")
               if _t(r.get("record_type")).lower() == "dot_permit"]
    for d in dot_embargo.due_sends(permits, today):
        rid = _t(d["row"].get("raw_id")) or f"dotpermit:{d['permit']}"
        out.append({"kind": "dot_embargo", "rec": d["row"], "season": d["season"],
                    "item": f"{rid}:embargo:{d['season'].year}:{d['send_date'].isoformat()}"})

    # DOT Phase 1 A: the summons emails' rules, for the group too.
    latest_dot = latest_per_record(dot_rows, key="raw_id")
    for d in dot_summons.hearing_due(latest_dot, today):
        rid = _t(d["row"].get("raw_id"))
        out.append({"kind": "dot_hearing", "rec": d["row"], "days": d["days"],
                    "hearing": d["hearing"], "threshold": d["threshold"],
                    "item": f"{rid}:hearing:{d['threshold']}:{d['hearing'].isoformat()}"})
    for d in dot_summons.pending_hearing_due(latest_dot, today):
        rid = _t(d["row"].get("raw_id"))
        out.append({"kind": "dot_hearing_pending", "rec": d["row"], "hearing": d["hearing"],
                    "item": f"{rid}:pending:{d['hearing'].isoformat()}"})
    for d in dot_summons.default_due(latest_dot, today):
        rid = _t(d["row"].get("raw_id"))
        out.append({"kind": "dot_default", "rec": d["row"], "result": d["result"],
                    "item": f"{rid}:default"})
    return out


def higher_threshold_items(it: Dict[str, Any]) -> List[tuple]:
    """[(threshold, item key)] of the same record's HIGHER thresholds -- where
    an earlier CATCH-UP post of it would be (dot_permits.catchup_skipped)."""
    t = it.get("threshold")
    if not isinstance(t, int):
        return []
    if it.get("kind") == "dot_permit":
        base = str(it.get("item") or "").rsplit(":", 1)[0]
        return [(x, f"{base}:{x}") for x in wa_gc.PERMIT_THRESHOLDS if x > t]
    if it.get("kind") == "dot_hearing" and isinstance(it.get("hearing"), date):
        rid = _t((it.get("rec") or {}).get("raw_id"))
        h = it["hearing"].isoformat()
        return [(x, f"{rid}:hearing:{x}:{h}") for x in dot_summons.HEARING_THRESHOLDS if x > t]
    return []


def baseline_items(items: List[Dict[str, Any]], kind: str, today: date) -> List[str]:
    """What to record as seen when `kind` is first switched on for a project:
    everything of that kind that exists now — and, for permits, every
    threshold already passed — so nothing old is ever posted."""
    keys = []
    for it in items:
        if it["kind"] != kind:
            continue
        if kind in ("dot_embargo", "dot_hearing", "dot_hearing_pending"):
            # Dated reminders, each due on its own day: there is no backlog to
            # hide, so a project baselined on Nov 1 still gets Nov 1's post.
            continue
        if kind in ("permit", "dot_permit") and it.get("exp") is not None:
            base = it["item"].rsplit(":", 1)[0]
            keys += [f"{base}:{t}" for t in wa_gc.thresholds_passed(it["exp"], today)]
            if it["item"].endswith(":expired"):
                keys.append(it["item"])
        else:
            keys.append(it["item"])
    return list(dict.fromkeys(keys))


# ── The message ─────────────────────────────────────────────────────────────

LABEL = {
    "violation": "Violation", "violation_status": "Violation",
    "complaint": "Complaint", "swo": "Stop-work order",
    "swo_rescinded": "Stop-work order", "permit": "Permit",
    "permit_status": "Permit", "dot_violation": "DOT summons",
    "dot_permit": "DOT permit", "dot_embargo": "DOT permit", "bin_added": "BIN",
    "dot_hearing": "DOT summons", "dot_hearing_pending": "DOT summons",
    "dot_default": "DOT summons",
}
ICON = {
    "violation": RED, "complaint": RED, "swo": RED, "dot_violation": RED,
    "swo_rescinded": ORANGE, "violation_status": ORANGE, "permit_status": ORANGE,
    "permit": ORANGE, "dot_permit": ORANGE, "dot_embargo": ORANGE,
    "order": RED, "bin_added": ORANGE,
    "order_lifted": GREEN,
    "dot_hearing": ORANGE, "dot_hearing_pending": ORANGE, "dot_default": RED,
}
# Kinds whose "what happened" line may be an AI sentence (checked). The others
# are status or date changes, said exactly by a template.
AI_KINDS = ("violation", "complaint", "swo", "dot_violation")

FACT_FIELDS = (
    "violation_number", "violation_type", "violation_category", "violation_date",
    "description", "penalty_amount", "status", "respondent", "notice_type",
    "complaint_number", "complaint_date", "complaint_status", "category_label",
    "stop_work_order_number", "number", "issue_date", "charge", "agency",
)


def facts(rec: Dict[str, Any]) -> Dict[str, str]:
    """The fields the AI line may state. A penalty whose hearing has not
    happened is LEFT OUT: the checker then refuses any amount, so the line can
    never show a pending penalty without its "(hearing pending)" note
    (lib/dob_penalty); the template line is used instead."""
    out = {k: _t(rec.get(k)) for k in FACT_FIELDS if _t(rec.get(k))}
    if "penalty_amount" in out and dob_penalty.hearing_pending(rec):
        del out["penalty_amount"]
    return out


def nice_date(d: Optional[date]) -> str:
    return f"{d:%b} {d.day}, {d.year}" if d else ""


def template_line(kind: str, rec: Dict[str, Any], *, today: date,
                  exp: Optional[date] = None, prev: str = "") -> str:
    """The fixed 'what happened' line: record values only."""
    desc = _t(rec.get("description")) or _t(rec.get("category_label")) \
        or _t(rec.get("charge"))
    if kind == "violation":
        return f"New DOB violation: {desc}." if desc else "New DOB violation issued."
    if kind == "complaint":
        return f"New DOB complaint: {desc}." if desc else "New DOB complaint filed."
    if kind == "swo":
        return f"DOB issued a stop-work order: {desc}." if desc else "DOB issued a stop-work order."
    if kind == "swo_rescinded":
        return "DOB rescinded the stop-work order."
    if kind == "violation_status":
        return f"Violation status changed: {prev} → {record_status(rec)}."
    if kind == "permit_status":
        work = _t(rec.get("work_type"))
        return (f"{work + ' p' if work else 'P'}ermit status changed: "
                f"{prev} → {record_status(rec)}.")
    if kind in ("permit", "dot_permit"):
        what = (_t(rec.get("work_type")) + " permit").strip() if kind == "permit" \
            else "DOT permit"
        what = what[0].upper() + what[1:]
        days = (exp - today).days if exp else None
        if days is None:
            return f"{what} expiring."
        if days < 0:
            return f"{what} expired on {nice_date(exp)}."
        lead = ("expires today" if days == 0 else "expires tomorrow" if days == 1
                else f"expires in {days} days")
        return f"{what} {lead} ({nice_date(exp)})."
    if kind == "dot_violation":
        return f"New DOT summons: {desc}." if desc else "New DOT summons issued."
    if kind == "dot_embargo":
        start, end = dot_embargo.work_dates(rec)
        work = (f" (work {nice_date(start)} - {nice_date(end)})" if start and end else "")
        return (f"Holiday embargo: this DOT permit has no waiver{work}. "
                f"{dot_embargo.ACTION_EN}\n"
                f"Embargo navideño: este permiso del DOT no tiene exención. "
                f"{dot_embargo.ACTION_ES}")
    if kind == "dot_hearing":
        hd = dot_summons.hearing_day(rec)
        n = (hd - today).days if hd else None
        if n is None:
            return "DOT hearing coming up on this summons.\nAudiencia del DOT próxima de esta citación."
        return (f"DOT hearing {dot_summons.days_label(n, 'en') if n == 0 else 'in ' + dot_summons.days_label(n, 'en')}"
                f" ({nice_date(hd)}) on this summons.\n"
                f"Audiencia del DOT {dot_summons.days_label(n, 'es') if n == 0 else 'en ' + dot_summons.days_label(n, 'es')}"
                f" ({dot_summons.date_label(hd, 'es')}) de esta citación.")
    if kind == "dot_hearing_pending":
        hd = dot_summons.hearing_day(rec)
        return (dot_summons.COPY["en"]["intro_pending"].format(date=nice_date(hd)) + "\n"
                + dot_summons.COPY["es"]["intro_pending"].format(date=dot_summons.date_label(hd, "es")))
    if kind == "dot_default":
        res = dot_sync.default_result(rec) or "DEFAULTED"
        return (f"This DOT summons was marked {res}.\n"
                f"Esta citación del DOT fue marcada como {dot_summons.RESULT_ES.get(res, res)}.")
    if kind == "order":
        which = _t((rec.get("order_issued") or {}).get("kind"))
        if which == "swo_full":
            return "DOB changed the partial stop-work order to a FULL one. All work must stop."
        if which == "vacate_full":
            return "DOB changed the partial vacate order to a FULL one."
        return "DOB issued a vacate order." if which == "vacate" else "DOB issued a stop-work order."
    return "DOB record updated."


AI_SYSTEM_PROMPT = (
    "You write ONE short plain-English sentence for a construction crew's "
    "WhatsApp group saying what happened, from a NYC agency record. Use ONLY "
    "the facts given. Do not add any number, date, dollar amount, code, law, "
    "deadline or fine. Do not include the record number or a link (they are "
    "added separately)."
)


def what_line(kind: str, rec: Dict[str, Any], ai_text: Optional[str], *,
              today: date, exp: Optional[date] = None, prev: str = "") -> str:
    """The AI sentence if it passed the record check, else the template."""
    if kind in AI_KINDS and ai_text:
        text = " ".join(ai_text.split())
        if text and wa_gc.check_summary(text, facts(rec)):
            return text
    return template_line(kind, rec, today=today, exp=exp, prev=prev)


def record_line(kind: str, rec: Dict[str, Any]) -> str:
    """'<record type> #<number> · <issue date> · <status>' — each part from
    the record, left out when the record does not carry it."""
    label_kind = _t(rec.get("record_type")).lower() if kind in ("order", "order_lifted") else kind
    parts = [f"{LABEL.get(label_kind, 'Record')} #{record_number(rec)}"]
    d = record_issue_date(rec)
    if d:
        parts.append(nice_date(d))
    st = record_status(rec)
    if st:
        parts.append(st)
    return " · ".join(parts)


def source_line(kind: str, rec: Dict[str, Any]) -> str:
    src = "DOT" if kind.startswith("dot_") else "DOB"
    link = _t(rec.get("dob_link") or rec.get("link"))
    return f"Source: {src}" + (f" · {link}" if link else "")


#: Under a NEW violation or stop-work order the city published late (the sync
#: stamps `posted_late`), whoever wrote the line above it.
LATE_POST_LINES = ("Posted late by the city.", "Publicado tarde por la ciudad.")


def alert_message(kind: str, rec: Dict[str, Any], *, address: str,
                  what: str) -> str:
    late = LATE_POST_LINES if kind in ("violation", "swo") and rec.get("posted_late") else ()
    return "\n".join([f"{ICON.get(kind, ORANGE)} {address}", what, *late,
                      record_line(kind, rec), source_line(kind, rec)])


_ES_MON = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def _es_date(d: date) -> str:
    return f"{d.day} {_ES_MON[d.month - 1]} {d.year}"


def _days_en(n: int) -> str:
    return "today" if n == 0 else ("tomorrow" if n == 1 else f"in {n} days")


def _days_es(n: int) -> str:
    return "hoy" if n == 0 else ("mañana" if n == 1 else f"en {n} días")


def _digest_lines(kind: str, items: List[Dict[str, Any]], today: date,
                  lang: Optional[str] = None) -> List[str]:
    """The date lines of one kind's items. `lang` None: "EN / ES" on one
    line (the one-kind post); "en" / "es": that language only."""
    key = "hearing" if kind == "dot_hearing" else "exp"
    groups: Dict[Any, List[Dict[str, Any]]] = {}
    for it in items:
        groups.setdefault(it.get(key), []).append(it)
    lines = []
    for d in sorted(groups, key=lambda x: (x is None, x or date.max)):
        nums = ", ".join(f"#{record_number(it['rec'])}" for it in
                         sorted(groups[d], key=lambda it: record_number(it["rec"])))
        if d is None:
            lines.append(nums)
            continue
        days = (d - today).days
        if kind == "dot_permit" and days < 0:
            en, es = f"Expired on {nice_date(d)}", f"Venció el {_es_date(d)}"
        elif kind == "dot_hearing":
            en, es = (f"Hearing {nice_date(d)} ({_days_en(days)})",
                      f"Audiencia el {_es_date(d)} ({_days_es(days)})")
        else:
            en, es = (f"Ends {nice_date(d)} ({_days_en(days)})",
                      f"Termina el {_es_date(d)} ({_days_es(days)})")
        lines.append(f"{en} / {es}: {nums}" if lang is None else f"{en if lang == 'en' else es}: {nums}")
    return lines


#: The sections of the one DOT post, in order: (kind, English, Spanish).
DIGEST_SECTIONS = (("dot_embargo", "Holiday embargo", "Embargo navideño"),
                   ("dot_permit", "Permit expiring", "Permiso por vencer"),
                   ("dot_hearing", "Hearing reminders", "Recordatorios de audiencia"))


def _nums(items: List[Dict[str, Any]]) -> str:
    return ", ".join(f"#{record_number(it['rec'])}"
                     for it in sorted(items, key=lambda it: record_number(it["rec"])))


def _mixed_digest(items: List[Dict[str, Any]], *, address: str, today: date) -> str:
    """The one DOT post of a day with more than one kind: English, then
    Spanish, a section per kind."""
    by = {k: [it for it in items if it["kind"] == k] for k, _e, _s in DIGEST_SECTIONS}
    kinds = [k for k, _e, _s in DIGEST_SECTIONS if by[k]]

    def count(k, lang):
        n = len(by[k])
        s = "s" if n != 1 else ""
        return {("dot_embargo", "en"): f"{n} permit{s} without a holiday embargo waiver",
                ("dot_permit", "en"): f"{n} permit{s} expiring",
                ("dot_hearing", "en"): f"{n} hearing{s} coming up",
                ("dot_embargo", "es"): f"{n} permiso{s} sin exención del embargo navideño",
                ("dot_permit", "es"): f"{n} permiso{s} por vencer",
                ("dot_hearing", "es"): f"{n} audiencia{s} próxima{s}"}[(k, lang)]
    out = [f"{ORANGE} {address}"]
    for lang in ("en", "es"):
        out.append(("DOT today: " if lang == "en" else "DOT hoy: ")
                   + ", ".join(count(k, lang) for k in kinds) + ".")
        for k, en, es in DIGEST_SECTIONS:
            if not by[k]:
                continue
            out.append(f"{en if lang == 'en' else es}:")
            if k == "dot_embargo":
                out.append(("No waiver (Nov 15 - Jan 2): " if lang == "en" else
                            "Sin exención (15 nov - 2 ene): ") + _nums(by[k]))
                out.append(dot_embargo.ACTION_EN if lang == "en" else dot_embargo.ACTION_ES)
            else:
                out += _digest_lines(k, by[k], today, lang)
    return "\n".join(out + ["Source: DOT"])


def digest_message(kind: str, items: List[Dict[str, Any]], *, address: str, today: date) -> str:
    """ONE group post for every DIGEST item due today. One kind: grouped by
    date, each line English / Spanish. More than one kind (the day's one DOT
    post, DIGEST_KIND): English then Spanish, a section per kind."""
    kinds = {it["kind"] for it in items}
    if len(kinds) > 1:
        return _mixed_digest(items, address=address, today=today)
    if kinds:
        kind = next(iter(kinds))
    n = len(items)
    if kind == "dot_permit":
        head = [f"{n} DOT permits: expiry reminders.", f"{n} permisos del DOT: avisos de vencimiento."]
    elif kind == "dot_hearing":
        head = [f"{n} DOT hearings coming up.", f"{n} audiencias del DOT próximas."]
    elif kind == "dot_embargo":
        return "\n".join([f"{ICON.get(kind, ORANGE)} {address}",
                          f"{n} DOT permits: no holiday embargo waiver (Nov 15 - Jan 2).",
                          f"{n} permisos del DOT: sin exención del embargo navideño (15 nov - 2 ene).",
                          _nums(items), dot_embargo.ACTION_EN, dot_embargo.ACTION_ES, "Source: DOT"])
    else:
        head = [f"{n} DOT records.", f"{n} registros del DOT."]
    return "\n".join([f"{ICON.get(kind, ORANGE)} {address}"] + head
                     + _digest_lines(kind, items, today) + ["Source: DOT"])


def postable(kind: str, rec: Dict[str, Any]) -> bool:
    """An item without its record number is not posted (omit if unsure). A
    BIN summary names the BIN, not a record."""
    if kind == "bin_added":
        return bool(_t(rec.get("site_bin")))
    return bool(record_number(rec))
