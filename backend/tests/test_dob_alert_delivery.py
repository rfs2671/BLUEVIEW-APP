"""DOB alerts reach the people they are for, once, and a failed one is retried.

What was measured in the 2026-12-28 sweep, each pinned below:
  - an alert was marked sent whatever the mail service answered;
  - a site manager on "Same as admin" got none of these emails;
  - a partial stop-work order that became a FULL one said nothing;
  - an order put back within a day of being lifted said nothing;
  - a summons the city published more than 2 days late said nothing;
  - one failed BIS read let yesterday's file put a lifted order back in force;
  - the first violation ever on a job with an empty record said nothing;
  - complaints and summonses BIS showed first emailed for fewer cases than the
    same record found a day later in the city file.

Everything runs through the real sync, throttle, email builder and recipient
rules; only the database, the city's answers and send_notification are fakes.
"""
from __future__ import annotations

import asyncio
import itertools
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from tests import test_dob_alert_rules as rules  # sets the environment first
import server  # noqa: E402
from lib import dob_alert_gate as gate  # noqa: E402
from tests import test_bis_complaint_watch_flow as flow  # noqa: E402

UTC = timezone.utc
OWN = rules.OWN
TODAY = date.fromisoformat(rules.TODAY)
DATASETS = ("3h2n-5cm9", "6bgk-3dad", "eabe-havv", "855j-jady")


class World:
    """A job scanned for months. `mail` says what the mail service answers."""

    def __init__(self, scanned=True, datasets=DATASETS, last_read=datetime(2026, 10, 22, 14, tzinfo=UTC)):
        self.db = rules._DB()
        old = datetime(2026, 3, 1, tzinfo=UTC)
        self.db.projects.docs.append(rules._project())
        self.db.users.docs += [{"_id": "u1", "company_id": "c1", "role": "admin", "email": "admin@x.test"}]
        if scanned:
            self.db.system_config.docs += [{"key": "initial_scan_done:dob:p588"},
                                           {"key": gate.scan_key("p588", OWN)}]
            self.db.source_sync_state.docs.append(
                {"_id": "p588", "datasets": {d: {"first_synced_at": old, "synced_at": last_read}
                                             for d in datasets}})
        self.mail, self.sent, self.tries, self.answers = "sent", [], [], []
        self.answered = {"violation": True, "complaint": True}

    async def _send(self, db, **kw):
        k = (kw["permit_renewal_id"], kw["recipient"])
        self.tries.append(k)
        if k in {(s["permit_renewal_id"], s["recipient"]) for s in self.sent}:
            return {"status": "suppressed_idempotent"}
        answer = self.mail(kw["recipient"]) if callable(self.mail) else self.mail
        if answer == "sent":
            self.sent.append(kw)
        return {"status": answer}

    def _do(self, coro_fn):
        async def query(bin_, address="", answered=None):
            if answered is not None:
                answered.update(self.answered)
            return [dict(r) for r in self.answers]

        async def go():
            return await coro_fn()
        with patch.object(server, "db", self.db), patch.object(server, "RESEND_API_KEY", "k"), \
                patch.object(server, "_query_dob_apis", side_effect=query), \
                patch.object(server, "eastern_today", lambda: rules.TODAY), \
                patch("lib.notifications.send_notification", self._send):
            return asyncio.run(go())

    def sync(self, *records):
        self.answers = list(records)
        self._do(lambda: server.run_dob_sync_for_project(rules._project()))
        return self

    def retry(self, minutes=15):
        return self._do(lambda: server._retry_owed_dob_alerts(datetime.now(UTC) + timedelta(minutes=minutes)))

    @property
    def subjects(self):
        return [s["subject"] for s in self.sent]

    @property
    def owed(self):
        return [d for d in self.db.dob_alert_outbox.docs if d["status"] == "owed"]


def violation(days_old, num="901"):
    return rules._dob_violation(num, f"{TODAY - timedelta(days=days_old):%Y%m%d}")


def complaint(code="", status="ACTIVE", day="10/21/2026"):
    r = rules._complaint("3A00001", "10/21/2026", status=status, disposition=code, category="8A")
    if code:
        r["disposition_date"] = day
    return r


class AFailedEmailIsRetried(unittest.TestCase):
    def test_it_goes_out_on_a_later_scan_and_only_once(self):
        w = World()
        w.mail = "failed"
        w.sync(violation(0))
        self.assertEqual((w.sent, len(w.owed)), ([], 1))
        w.retry()
        self.assertEqual((w.sent, len(w.owed)), ([], 1))
        w.mail = "sent"
        w.retry(30)
        w.retry(45)
        w.sync(violation(0))
        self.assertEqual((len(w.sent), w.owed), (1, []))

    def test_only_the_person_who_missed_it_gets_the_retry(self):
        w = World()
        w.db.users.docs.append({"_id": "u2", "company_id": "c1", "role": "admin", "email": "second@x.test"})
        w.mail = lambda r: "failed" if r.startswith("second") else "sent"
        w.sync(violation(0))
        w.mail = "sent"
        w.retry()
        self.assertEqual(sorted(s["recipient"] for s in w.sent), ["admin@x.test", "second@x.test"])

    def test_a_retry_that_stopped_being_true_is_dropped(self):
        w = World()
        w.sync(complaint())
        w.sent.clear()
        w.mail = "failed"
        w.sync(complaint("A3"))
        self.assertEqual([d["event"] for d in w.owed], ["swo"])
        w.mail = "sent"
        w.sync(complaint("L2", "CLOSED", "10/22/2026"))
        w.retry()
        self.assertEqual(len(w.sent), 1)
        self.assertIn("lifted", w.subjects[0])

    def test_the_scan_reads_dob_before_it_retries(self):
        """Failed on the last scan, lifted by this one: only the lift goes out."""
        w = World()
        w.db.projects.docs[0]["track_dob_status"] = True
        w.sync(complaint())
        w.sent.clear()
        w.mail = "failed"
        w.sync(complaint("A3"))
        for d in w.owed:
            next(x for x in w.db.dob_alert_outbox.docs if x["_id"] == d["_id"])["first_at"] -= timedelta(minutes=15)
        w.mail, w.answers = "sent", [complaint("L2", "CLOSED", "10/22/2026")]
        with patch.object(server, "unattended_project_filter", AsyncMock(side_effect=lambda q: {})), \
                patch.object(server, "check_permit_expirations", AsyncMock()):
            w._do(server.nightly_dob_scan)
        self.assertEqual(["lifted" in s for s in w.subjects], [True])
        self.assertEqual(w.owed, [])

    def test_after_22_hours_it_stops_and_says_so(self):
        w = World()
        w.mail = "failed"
        w.sync(violation(0))
        w.mail = "sent"
        with self.assertLogs(server.logger, "ERROR") as log:
            out = w.retry(23 * 60)
        self.assertEqual((out["gave_up"], w.sent), (1, []))
        self.assertIn("NEVER DELIVERED", "".join(log.output))

    def test_a_switched_off_mailer_is_a_choice_not_a_failure(self):
        for status in ("suppressed_kill_switch", "suppressed_flag_off", "suppressed_field_role"):
            w = World()
            w.mail = status
            w.sync(violation(0))
            self.assertEqual(w.owed, [], status)

    def test_nobody_to_email_is_owed_until_somebody_is_there(self):
        w = World()
        w.db.users.docs.clear()
        w.sync(violation(0))
        self.assertEqual(len(w.owed), 1)
        w.db.users.docs.append({"_id": "u9", "company_id": "c1", "role": "admin", "email": "new@x.test"})
        w.retry()
        self.assertEqual([s["recipient"] for s in w.sent], ["new@x.test"])

    def test_reminders_count_only_the_people_reached(self):
        w = World()
        w.mail = lambda r: "failed" if r == "b@x.test" else "sent"
        with patch.object(server.asyncio, "sleep", AsyncMock()):
            got = w._do(lambda: server._send_renewal_digest_email(["a@x.test", "b@x.test"], "s", "h", company_id="c1"))
            self.assertEqual(got, ["a@x.test"])
            w.mail, w.sent = "failed", []
            with self.assertRaises(RuntimeError):
                w._do(lambda: server._send_renewal_digest_email(["a@x.test"], "s", "h", company_id="c1"))


class WhoGetsThem(unittest.TestCase):
    PMS = [{"_id": "p1", "email": "assigned@x.test", "assigned_projects": ["p588"]},
           {"_id": "p2", "email": "elsewhere@x.test", "assigned_projects": ["other"]},
           {"_id": "p3", "email": "full@x.test", "pm_access": "full"},
           {"_id": "p4", "email": "limited@x.test", "pm_access": "assigned"},
           {"_id": "p5", "email": "gone@x.test", "pm_access": "full", "is_deleted": True},
           {"_id": "p6", "email": "stranger@x.test", "pm_access": "full", "company_id": "c2"}]

    def _world(self):
        w = World()
        w.db.users.docs += [{"company_id": "c1", "role": "pm", **p} for p in self.PMS]
        w.db.users.docs.append({"_id": "s1", "company_id": "c1", "role": "superintendent",
                                "pm_access": "full", "email": "super@x.test"})
        return w

    def test_a_same_as_admin_manager_gets_alerts_and_an_unassigned_one_does_not(self):
        w = self._world().sync(violation(0))
        self.assertEqual(sorted(s["recipient"] for s in w.sent),
                         ["admin@x.test", "assigned@x.test", "full@x.test"])

    def test_and_the_reminders_for_every_job(self):
        w = self._world()
        got = w._do(lambda: server._pm_digest_audiences("c1", {"p588", "other"}))
        self.assertEqual({a["email"]: a["project_ids"] for a in got},
                         {"assigned@x.test": {"p588"}, "elsewhere@x.test": {"other"},
                          "full@x.test": {"p588", "other"}})


class OrdersThatChange(unittest.TestCase):
    def test_partial_to_full_emails_as_a_full_stop(self):
        w = World().sync(complaint("L1"))
        w.sent.clear()
        w.sync(complaint("A3", day="10/22/2026"))
        self.assertEqual(w.subjects, ["FULL Stop Work Order on 588 Thomas S Boyland"])
        self.assertIn("suspensión TOTAL", w.sent[0]["html"])
        w.sync(complaint("A3", day="10/22/2026"))
        self.assertEqual(len(w.sent), 1)
        (row,) = [d for d in w.db.dob_logs.docs if d["raw_dob_id"] == "3A00001"]
        self.assertEqual(row["order_issued"]["kind"], "swo_full")
        (item,) = gate.gc_order_items(
            [dict(row, order_issued={"kind": "swo_full", "at": datetime(2026, 10, 22)})], TODAY)
        self.assertIn("FULL", server.wa_alerts.template_line("order", item["rec"], today=TODAY))

    def test_an_order_put_back_the_same_day_emails_again(self):
        w = World().sync(complaint())
        w.sent.clear()
        for step in (complaint("A3"), complaint("L2", "CLOSED"), complaint("A3")):
            w.sync(step)
        self.assertEqual(len(w.subjects), 3, w.subjects)
        self.assertEqual(["lifted" in s for s in w.subjects], [False, True, False])

    def test_every_change_of_disposition(self):
        """Any before, any after: an email exactly when crews must do something
        different, and never a "stop" for a lifted or smaller order."""
        kind = {"": None, "I2": None, "L2": None, "A3": "swo", "H5": "swo", "L1": "swo", "K6": "swo",
                "Y1": "vacate", "Y3": "vacate"}
        full = {"A3", "H5", "Y1"}
        for a, b in itertools.product(kind, kind):
            row = {"record_type": "complaint", "complaint_status": "ACTIVE"}
            got = gate.update_issues_order(dict(row, disposition_code=a), dict(row, disposition_code=b))
            want = None
            if kind[b] and kind[b] != kind[a]:
                want = kind[b]
            elif kind[b] and b in full and a not in full:
                want = kind[b] + "_full"
            self.assertEqual(got, want, (a, b))
            if got:
                self.assertIn(got, gate.EVENTS)
                for lang in ("en", "es"):
                    self.assertTrue(all(gate.headline(got, "Complaint", "Job", lang).values()))


class PostedLate(unittest.TestCase):
    def test_a_late_violation_emails_and_says_it_is_late_in_both_languages(self):
        w = World().sync(violation(5))
        self.assertEqual(len(w.sent), 1)
        self.assertIn("(posted late by the city)", w.sent[0]["subject"])
        for text in ("The city posted it late", "La ciudad lo publicó tarde"):
            self.assertIn(text, w.sent[0]["html"])
            self.assertIn(text, w.sent[0]["text"])

    def test_every_age(self):
        for days in range(0, 45):
            w = World().sync(violation(days))
            self.assertEqual(len(w.sent), int(days <= gate.LATE_MAX_DAYS), days)
            self.assertEqual(any("posted late" in s for s in w.subjects), 2 < days <= gate.LATE_MAX_DAYS, days)

    def test_history_stays_silent(self):
        for name, w in {"first scan of the job": World(scanned=False),
                        "a dataset never read in full": World(datasets=("eabe-havv",)),
                        "nothing known about datasets": World(datasets=())}.items():
            self.assertEqual(w.sync(violation(5)).sent, [], name)
        w = World()       # a corrected BIN: the job's old key answers, its own does not
        w.db.system_config.docs[:] = [{"key": "initial_scan_done:dob:p588"}]
        self.assertEqual(w.sync(violation(5)).sent, [])

    def test_rows_already_stored_never_email(self):
        w = World(scanned=False).sync(violation(5))
        w.db.system_config.docs.append({"key": "initial_scan_done:dob:p588"})
        w.db.source_sync_state.docs[:] = [{"_id": "p588", "datasets": {
            d: {"first_synced_at": datetime(2026, 3, 1, tzinfo=UTC)} for d in DATASETS}}]
        self.assertEqual(w.sync(violation(5)).sent, [])

    def test_a_reset_and_resync_emails_no_history(self):
        w = World()
        w.answers = [violation(d, str(900 + d)) for d in range(3, 30)]
        w._do(lambda: server.run_dob_sync_for_project(rules._project(), backfill=True))
        self.assertEqual((len(w.db.dob_logs.docs), w.sent), (27, []))

    def test_the_city_is_blamed_only_when_it_was_the_city(self):
        """Every age against every gap in our own reading."""
        for gap, days in itertools.product((0, 1, 3, 6, 7, 8, 20, 60), range(3, 31)):
            read = datetime(2026, 10, 22, 14, tzinfo=UTC) - timedelta(days=gap)
            got = gate.late_verdict({"record_type": "violation",
                                     "violation_date": f"{TODAY - timedelta(days=days):%Y%m%d}"},
                                    TODAY, server._ny_date(read))
            want = "city" if days - gap > 2 else "gap" if gap <= 7 else None
            self.assertEqual(got, want, (gap, days))

    def test_after_a_short_gap_of_ours_it_emails_without_blaming_the_city(self):
        w = World(last_read=datetime(2026, 10, 18, 14, tzinfo=UTC)).sync(violation(4))
        self.assertEqual(len(w.sent), 1)
        self.assertNotIn("posted late", w.subjects[0])

    def test_a_job_back_after_a_long_pause_is_silent(self):
        w = World(last_read=datetime(2026, 8, 1, 14, tzinfo=UTC)).sync(violation(5), violation(20, "902"))
        self.assertEqual((w.sent, len(w.db.dob_logs.docs)), ([], 2))

    def test_late_and_closed_is_silent(self):
        rec = dict(violation(5), violation_category="V*-DOB VIOLATION - DISMISSED")
        self.assertEqual(World().sync(rec).sent, [])

    def test_the_group_posts_it_only_while_it_is_news(self):
        rec = {"record_type": "violation", "violation_date": "20261017", "raw_dob_id": "1",
               "violation_category": "V-DOB VIOLATION - ACTIVE"}
        item = {"kind": "violation", "item": "1", "rec": rec}
        self.assertIsNotNone(gate.gc_refusal(item, TODAY))
        fresh = dict(rec, posted_late=True, detected_at=datetime(2026, 10, 22, 15, tzinfo=UTC))
        self.assertIsNone(gate.gc_refusal(dict(item, rec=fresh), TODAY))
        for ai in (None, "DOB wrote up work without a permit."):
            with patch.object(server, "_gc_ai_line", AsyncMock(return_value=ai)):
                late, plain = (asyncio.run(server._gc_alert_text(dict(item, rec=r), "1 Main St", TODAY))
                               for r in (fresh, dict(fresh, posted_late=False)))
            for line in ("Posted late by the city.", "Publicado tarde por la ciudad."):
                self.assertIn(line, late)
                self.assertNotIn(line, plain)
        old = dict(fresh, detected_at=datetime(2026, 10, 10, tzinfo=UTC))
        self.assertIsNotNone(gate.gc_refusal(dict(item, rec=old), TODAY))


class AnEmptyFirstScan(unittest.TestCase):
    def test_the_first_violation_ever_on_the_job_emails(self):
        w = World(scanned=False).sync()
        w.sync(violation(0))
        self.assertEqual(len(w.sent), 1)

    def test_a_scan_that_failed_is_not_a_first_scan(self):
        w = World(scanned=False)
        w.answered = {"violation": False, "complaint": True}
        w.sync()
        w.sync(violation(0))
        self.assertEqual(w.sent, [])


class TheWebsiteFoundItFirst(unittest.TestCase):
    ROW = {"record_type": "complaint", "bis": {"status": "RESOLVED", "disposition_code": "L2",
                                               "disposition_date": "2026-10-21"}}
    NOW = datetime(2026, 10, 22, 12, tzinfo=UTC)

    def _newer(self, theirs, seen_hours, mode="live", **bis):
        row = dict(self.ROW, bis=dict(self.ROW["bis"], **bis),
                   bis_last_seen_at=self.NOW - timedelta(hours=seen_hours))
        with patch.object(server, "_bis_watch_mode", lambda: mode):
            return server._bis_is_newer(row, theirs, self.NOW)

    def test_an_older_city_file_never_wins_and_a_newer_one_always_does(self):
        old = {"disposition_code": "A3", "disposition_date": "10/19/2026"}
        new = {"disposition_code": "A3", "disposition_date": "10/22/2026"}
        for hours in (0, 3, 40, 24 * 20):
            self.assertTrue(self._newer(old, hours), hours)
            self.assertFalse(self._newer(new, hours), hours)
        self.assertFalse(self._newer(old, 1, mode="off"))

    def test_without_dates_the_website_stands_for_two_days(self):
        self.assertTrue(self._newer({"disposition_code": "A3"}, 47))
        self.assertFalse(self._newer({"disposition_code": "A3"}, 49))

    def test_medium_risk_complaints_and_class_3_summonses_email(self):
        db, emails = flow._seed(), []
        db.source_sync_state.docs[0]["watch"] = {
            "bis_ecb": {"bins_first_synced": ["3255205", "3423445"]},
            "bis_complaints": {"bins_first_synced": ["3255205", "3423445"]}}
        real_c, real_s = server.complaint_watch.alert_decision, server.complaint_watch.summons_decision

        def normal(real):
            def f(*a, **k):
                d = real(*a, **k)
                return dict(d, priority="normal")
            return f
        with patch.object(server.complaint_watch, "alert_decision", normal(real_c)), \
                patch.object(server.complaint_watch, "summons_decision", normal(real_s)):
            flow._run(db, flow._BIS(), "live", emails=emails)
        got = {e[0] for e in emails}
        self.assertTrue({"3A88489", "3A88492", "39556258Y", "39556260N"} <= got, got)
        said = {d.get("complaint_number") or d.get("violation_number")
                for d in db.complaint_watch_ledger.docs if d["status"] == "alerting"}
        self.assertEqual(said - got, set(), "the ledger claims an email nobody was sent")


if __name__ == "__main__":
    unittest.main()
