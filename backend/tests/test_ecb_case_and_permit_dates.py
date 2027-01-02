"""A corrected summons still has its hearing; a permit ends the day DOB says.

2026-12-28 sweep. Each class is one defect that had reached a customer, run
through the real server functions. The rows are shaped like the city's own
(6bgk-3dad, rbx6-tga4, dm9a-ab7w); the numbers are made up.
"""

import asyncio
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")
os.environ.setdefault("JWT_SECRET", "test-secret-for-tests-only-0123456789")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server  # noqa: E402
from lib import (dob_penalty, dob_signal_templates, dob_site_bins, ecb_case, permit_dates,  # noqa: E402
                 renewal_digest, report_regulatory, wa_alerts, wa_brief)
from lib.renewal_digest import AlertKind  # noqa: E402

TODAY = date.fromisoformat(server.eastern_today())
_D = lambda n: TODAY + timedelta(days=n)                       # noqa: E731
ECB = lambda n: _D(n).strftime("%Y%m%d")                       # noqa: E731
DOB = lambda n, h="05": f"{_D(n).isoformat()}T{h}:00:00.000"   # noqa: E731


def summons(**kw):
    return {"_record_type": "violation", "ecb_violation_number": "39000001A", "ecb_violation_status": "RESOLVE",
            "certification_status": "CERTIFICATE ACCEPTED", "hearing_date": ECB(9), "hearing_time": "830",
            "penality_imposed": "2500", "balance_due": "2500", "issue_date": ECB(-100), **kw}


def stored(rec):
    sev = server._determine_severity(rec, "violation")
    row = {"record_type": "violation", "raw_dob_id": rec["ecb_violation_number"], "severity": sev,
           "next_action": server._generate_next_action(rec, "violation", sev),
           **server._extract_violation_fields(rec)}
    row["current_status"] = server._extract_dob_log_status(row)
    row["signal_kind"] = server._signal_kind_for(row)
    return row


class AcceptedIsNotResolved(unittest.TestCase):
    def test_hearing_ahead_stays_open_everywhere(self):
        row = stored(summons())
        self.assertEqual(row["resolution_state"], "correction_accepted")
        self.assertEqual(row["severity"], "Action")
        self.assertFalse(wa_alerts.is_closed(row))
        self.assertFalse(wa_brief._is_closed(row))
        self.assertEqual(wa_alerts.open_dob_violations([dict(row, detected_at=datetime.now(timezone.utc))])[0]
                         ["raw_dob_id"], "39000001A")
        self.assertTrue(report_regulatory._case_open(row))
        self.assertEqual(row["signal_kind"], "violation_ecb")
        for text in (row["next_action"], dob_signal_templates.render_signal(row["signal_kind"], row)["action_text"]):
            self.assertIn("8:30 AM", text)
            self.assertIn("$2,500", text)
            self.assertNotIn("No action needed", text)

    def test_it_is_on_the_calendar_with_its_time(self):
        ev, = server._upcoming_city_events([stored(summons())], [], TODAY)
        self.assertEqual((ev["kind"], ev["date"], ev["time"]), ("hearing", _D(9).isoformat(), "08:30"))

    def test_the_hearing_day_itself_still_counts(self):
        self.assertEqual(ecb_case.state(summons(hearing_date=ECB(0)), TODAY), "correction_accepted")

    def test_hearing_passed_with_no_decision_is_not_resolved(self):
        row = stored(summons(hearing_date=ECB(-19)))
        self.assertEqual(row["resolution_state"], "correction_accepted")
        self.assertIn("no decision is posted", row["next_action"])

    def test_the_states_of_every_shape_the_city_writes(self):
        A, D, Z = "CERTIFICATE ACCEPTED", "DEFAULT", "0"
        for want, kw in (
            ("certified", dict(hearing_status="IN VIOLATION", hearing_date=ECB(-60), balance_due=Z)),
            ("balance_due", dict(hearing_status="IN VIOLATION", hearing_date=ECB(-60))),
            ("balance_due", dict(hearing_status=D, hearing_date=ECB(-60))),
            ("correction_accepted", dict(hearing_status=D)),                 # reopened default
            ("correction_accepted", dict(balance_due=Z)),                    # $0 due, OATH still has it set
            ("dismissed", dict(certification_status="N/A - DISMISSED", hearing_status="DISMISSED")),
            ("dismissed", dict(hearing_status="DISMISSED", balance_due=Z)),
            ("resolved", dict(certification_status="CURE ACCEPTED", hearing_status="CURED/IN-VIO", balance_due=Z)),
            ("certified", dict(certification_status="COMPLIANCE-INSP/DOC", hearing_status="POP/IN-VIO",
                               hearing_date=ECB(-60), balance_due=Z)),
            ("hearing_scheduled", dict(ecb_violation_status="ACTIVE", certification_status=None)),
            ("hearing_scheduled", dict(ecb_violation_status="ACTIVE", hearing_status=D,
                                       certification_status="NO COMPLIANCE RECORDED")),
            ("hearing_past", dict(ecb_violation_status="ACTIVE", hearing_date=ECB(-9),
                                  certification_status="NO COMPLIANCE RECORDED")),
            ("correction_rejected", dict(ecb_violation_status="ACTIVE", certification_status="CERTIFICATE DISAPPROVED")),
            ("cure_pending", dict(ecb_violation_status="ACTIVE", certification_status="CERTIFICATE PENDING")),
        ):
            with self.subTest(want=want, **kw):
                got = ecb_case.state(summons(**{"certification_status": A, **kw}), TODAY)
                self.assertEqual(got, want)
                self.assertEqual(server._classify_resolution_state(summons(**{"certification_status": A, **kw})), want)

    def test_a_reopened_default_says_hearing_pending(self):
        self.assertTrue(dob_penalty.hearing_pending({"disposition_comments": "DEFAULT", "hearing_date": ECB(9)}))
        self.assertFalse(dob_penalty.hearing_pending({"disposition_comments": "DEFAULT", "hearing_date": ECB(-9)}))
        self.assertFalse(dob_penalty.hearing_pending({"disposition_comments": "CURED/IN-VIO", "hearing_date": ECB(9)}))

    def test_the_card_names_the_hearing_instead_of_TBD(self):
        row = stored(summons(ecb_violation_status="ACTIVE", certification_status=None))
        body = dob_signal_templates.render_signal("violation_ecb", row)["body"]
        self.assertIn(ecb_case.when_text(row), body)
        self.assertNotIn("TBD", body)

    def test_clock_times(self):
        for raw, want in (("830", "08:30"), ("1030", "10:30"), ("130", "13:30"), ("10", None), ("", None), ("1099", None)):
            self.assertEqual(ecb_case.hearing_time(raw), want, raw)


def permit(**kw):
    return {"_record_type": "permit", "_id_field": "job_filing_number", "job_filing_number": "B09000001-I1",
            "_collapsed_permit_id": "B09000001-I1", "permit_status": "Permit Issued", "work_type": "Sidewalk Shed",
            "sequence_number": "2", "issued_date": DOB(-127, "00"), "expired_date": DOB(-37), "bin": "3000001", **kw}


OLD = permit()
RENEWED = permit(sequence_number="3", issued_date=DOB(-42, "00"), expired_date=DOB(28), bin="3000002")


class TheNewestCopyOfAPermitWins(unittest.TestCase):
    def test_a_renewal_under_the_lots_other_bin(self):
        for have, extra in (([OLD], [RENEWED]), ([RENEWED], [OLD])):
            got, = dob_site_bins.merge_records(have, extra)
            self.assertEqual(got["sequence_number"], "3")

    def test_the_real_sync_merge_keeps_it(self):
        async def query(bin_, addr, answered=None):
            return [dict(RENEWED)]

        class _S:
            async def find_one(self, *a, **k):
                return None

        class _DB:
            def __getitem__(self, _):
                return _S()
        own = [dict(OLD), permit(job_filing_number="B09000001-S1", _collapsed_permit_id="B09000001-S1", bin="3000002")]
        with patch.object(server, "_query_dob_apis", query), patch.object(server, "db", _DB()):
            out = asyncio.run(server._with_site_bins("p", "3000001", own))
        shed, = [r for r in out if r["job_filing_number"] == "B09000001-I1"]
        self.assertEqual(shed["sequence_number"], "3")

    def test_one_query_reads_the_newest_not_the_first(self):
        a = {"job__": "300000001", "issuance_date": "11/20/2025", "expiration_date": "03/01/2026", "permit_status": "ISSUED"}
        b = {"job__": "300000001", "issuance_date": "02/25/2026", "expiration_date": "02/25/2027", "permit_status": "ISSUED"}

        async def records(client, ep):
            return 200, ([dict(a), dict(b)] if "ipu4-2q9a" in ep["url"] else []), True
        with patch.object(server, "_dob_get_records", records):
            got = asyncio.run(server._query_dob_apis("3000001", ""))
        self.assertEqual([r["issuance_date"] for r in got], ["02/25/2026"])


class DaysAreNewYorkCalendarDays(unittest.TestCase):
    def test_good_through_its_last_day(self):
        for hour in ("00", "04", "05"):
            for left, words in ((2, "expires in 2 days"), (1, "expires in 1 day "), (0, "expires today"), (-1, "EXPIRED")):
                sev, text = permit_dates.advice({"permit_status": "Permit Issued", "expiration_date": DOB(left, hour)}, TODAY)
                self.assertEqual(sev, "Action")
                self.assertIn(words, text, (hour, left))

    def test_a_finished_permit_is_never_told_to_stop_work(self):
        for st in ("Signed-off", "Complete", "Cancelled", "Filing Withdrawn", "Full Demolition Signed-off"):
            rec = permit(permit_status=st)
            self.assertEqual(server._determine_severity(rec, "permit"), "Good", st)
            text = server._generate_next_action(rec, "permit", "Good")
            self.assertNotIn("Stop permitted work", text)
            self.assertIn(st, text)
        self.assertFalse(permit_dates.finished({"permit_status": "Not signed off"}))
        self.assertIn("Not an issued permit", permit_dates.advice({"permit_status": "Approved"}, TODAY)[1])

    def test_the_expiry_pass_uses_the_same_words_and_has_no_row_cap(self):
        rows = [{"_id": i, "record_type": "permit", "expiration_date": DOB(-3), "permit_status": "Permit Issued"}
                for i in range(1200)]
        rows[5]["permit_status"] = "Signed-off"
        writes = {}

        class _Logs:
            def find(self, q):
                async def gen():
                    for r in rows:
                        yield r
                return gen()

            async def update_one(self, q, u):
                writes[q["_id"]] = u["$set"]
        with patch.object(server, "db", type("D", (), {"dob_logs": _Logs()})()):
            asyncio.run(server.check_permit_expirations())
        self.assertEqual(len(writes), 1200)
        self.assertIn("Nothing to renew", writes[5]["next_action"])
        self.assertIn("EXPIRED", writes[1199]["next_action"])


NOW = datetime(TODAY.year, TODAY.month, TODAY.day, tzinfo=timezone.utc)


def alerts(permits=(), summonses=(), day=0):
    return renewal_digest.compute_company_alerts(company={"_id": "c", "name": "Acme"}, permits=list(permits),
                                                 today=NOW + timedelta(days=day), summonses=list(summonses))


def row(**kw):
    return {"_id": "r", "raw_dob_id": "permit:B09000001-I1", "project_id": "p", "project_name": "12 Test St",
            "job_number": "B09000001-I1", "permit_status": "Permit Issued", "work_type": "Plumbing",
            "issuance_date": DOB(-160, "00"), "expiration_date": DOB(22), **kw}


class TheReminderCountsToTheCitysDate(unittest.TestCase):
    def test_an_early_expiry_is_told(self):
        a, = alerts([row()])
        self.assertEqual((a.kind, a.threshold_days, a.days, a.expiry_date),
                         (AlertKind.PERMIT_EXPIRY, 30, 22, _D(22).isoformat()))

    def test_every_threshold_over_its_life_and_nothing_after(self):
        seen = {}
        for d in range(0, 30):
            for a in alerts([row()], day=d):
                seen.setdefault(a.threshold_days, a.days)
        self.assertEqual(seen, {30: 22, 14: 14, 7: 7, 1: 1, 0: 0})

    def test_two_jobs_on_one_building_are_each_told(self):
        s = stored(summons())
        keys = [a.idempotency_key() for p in ("p", "q")
                for a in alerts([row(project_id=p)], [dict(s, project_id=p)])]
        self.assertEqual(len({str(sorted(k.items())) for k in keys}), 4)

    def test_finished_revoked_and_unissued_have_no_deadline(self):
        for st in ("Signed-off", "Cancelled", "Complete", "REVOKED"):
            self.assertEqual(alerts([row(permit_status=st)]), [], st)
        year = DOB(-335, "00")
        self.assertEqual(alerts([row(permit_status="Approved", expiration_date=None, issuance_date=year)]), [])
        self.assertEqual([a.kind for a in alerts([row(expiration_date=None, issuance_date=year)])], [AlertKind.PERMIT_1YR])

    def test_a_hearing_is_told_even_after_the_correction_is_accepted(self):
        s = dict(stored(summons()), project_name="12 Test St", project_id="p")
        a, = alerts(summonses=[s])
        html = renewal_digest.digest_html([a], "Acme")
        for words in ("Hearing in 9 days", "8:30 AM", "$2,500", "39000001A", "Audiencia en 9 días", "still stands"):
            self.assertIn(words, html)
        self.assertNotIn("auto-extend", html)
        self.assertIn("DOB hearing in 9 days", renewal_digest.digest_subject([a], "Acme"))
        for closed in (dict(certification_status="CURE ACCEPTED", hearing_status="CURED/IN-VIO", balance_due="0"),
                       dict(hearing_status="DISMISSED", balance_due="0"), dict(hearing_date=ECB(-1))):
            self.assertEqual(alerts(summonses=[stored(summons(**closed))]), [], closed)


class _Cur:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, n=None):
        return [dict(r) for r in self.rows]


class _Coll:
    def __init__(self, rows):
        self.rows = rows

    def find(self, q=None, proj=None):
        rt = (q or {}).get("record_type")
        return _Cur([r for r in self.rows if rt is None or r.get("record_type") == rt])

    async def find_one(self, q):
        return next((r for r in self.rows if all(r.get(k) == v for k, v in q.items())), None)

    async def insert_one(self, d):
        self.rows.append(d)


class TheRealCron(unittest.TestCase):
    def run_days(self, days, fail_on=()):
        sent = []
        old = dict(row(), _id="old", record_type="permit", expiration_date=DOB(3), detected_at=NOW - timedelta(days=90))
        new = dict(row(), _id="new", record_type="permit", detected_at=NOW - timedelta(days=9))
        hearing = dict(stored(summons()), _id="v", project_id="p", detected_at=NOW)
        ledger = _Coll([])
        db = type("D", (), {"companies": _Coll([{"_id": "c", "name": "Acme"}]), "projects": _Coll([{"_id": "p", "name": "12 Test St"}]),
                            "dob_logs": _Coll([old, new, hearing]), "renewal_alert_sent": ledger})()

        async def none(*a, **k):
            return []

        async def to(company):
            return ["admin@example.com"]
        for d in days:
            async def send(r, subject, html, company_id=None, d=d):
                if d in fail_on:
                    raise RuntimeError("down")
                sent.append((d, html))
            with patch.object(server, "db", db), patch.object(server, "test_company_ids", none), \
                    patch.object(server, "drop_test_companies", lambda c, t: c), \
                    patch.object(server, "_resolve_renewal_digest_recipients", to), \
                    patch.object(server, "_pm_digest_audiences", none), \
                    patch.object(server, "_send_renewal_digest_email", send), \
                    patch.object(server, "eastern_today", lambda d=d: _D(d).isoformat()):
                asyncio.run(server.renewal_digest_daily_cron())
        return sent

    def test_once_per_threshold_from_the_newest_row(self):
        sent = self.run_days(range(0, 24))
        self.assertEqual([d for d, _ in sent], [0, 2, 8, 9, 15, 21, 22])
        self.assertNotIn(ecb_case.when_text({"hearing_date": ECB(3)}), "".join(h for _, h in sent))

    def test_a_failed_send_goes_out_the_next_morning(self):
        self.assertEqual([d for d, _ in self.run_days([0, 1, 2], fail_on=(0,))][0], 1)


if __name__ == "__main__":
    unittest.main()
