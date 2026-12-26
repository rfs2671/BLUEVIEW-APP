"""A failed reading, a failed index and a failed question preparation used to
only log, and Sentry drops log events. Each now calls Sentry's explicit
capture and the operators' alert, once, with a project id and a step - no
file, customer or drawing text."""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server
from test_plan_runs_queue import _Case, _world
from test_questions_are_never_stuck_preparing import _Prepare, _pending

SECRET = "SECRET-client drawing.pdf"


class _Alerts(_Case):
    def setUp(self):
        super().setUp()
        self.sentry, self.mail = [], []
        outer = self

        class _Sentry:
            def capture_message(self, message, level=None, **kw):
                outer.sentry.append(message)

        async def mail(key, trigger_type, subject, text, metadata, tag="x"):
            outer.mail.append((key, subject, text, metadata))
        for p in (patch.object(server, "sentry_sdk", _Sentry()), patch.object(server, "_SENTRY_AVAILABLE", True),
                  patch.object(server, "_operator_alert", mail)):
            p.start()
            self.addCleanup(p.stop)

    def check(self, step, pid):
        self.assertEqual(len(self.sentry), 1, self.sentry)
        self.assertEqual(len(self.mail), 1, self.mail)
        for text in self.sentry + [self.mail[0][1], self.mail[0][2], str(self.mail[0][3])]:
            self.assertNotIn("SECRET", text)
        self.assertIn(step, self.sentry[0])
        self.assertIn(pid, self.sentry[0])


class AReading(_Alerts):

    def _run(self, fake):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.run_for(c, "co-a", pid)
            await c.request("co-a@t.test", "GET", f"/api/projects/{pid}/plan-glyphs/status")
            await H.tick()
        self.passes = fake
        self.drive(db, go)
        return pid

    def test_that_fails(self):
        async def boom(pid, actor=None, progress=None):
            raise RuntimeError(SECRET)
        self.check("read_failed", self._run(boom))

    def test_that_is_stopped(self):
        async def aborted(pid, actor=None, progress=None):
            return {"aborted": True, "reindex": [{"file_name": SECRET}]}
        self.check("read_stopped", self._run(aborted))

    def test_whose_count_of_a_set_stopped(self):
        """The rest was read and stored, so the reading is "ok"; the office is told all the same."""
        async def went_on(pid, actor=None, progress=None):
            return {"written": 1, "count_failed": "ValueError"}
        self.check("count_failed", self._run(went_on))

    def test_that_the_restarts_give_up_on(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.run_for(c, "co-a", pid)
            for _ in range(3):
                self.passes.gates.pop(pid, None)
                await H.die(db)
                H.age_leases(db)
                await H.tick()
            await H.tick()
        self.drive(db, go)
        steps = [m.split()[1] for m in self.sentry]
        self.assertEqual(steps, ["read_restarting_repeatedly", "read_gave_up"])


class AnIndex(_Alerts):

    def test_that_fails(self):
        db = H.YieldingDB()
        r2 = H.FakeR2()
        fid = H.add_file(db, r2, "proj9", "co-a", b"x", SECRET)
        db[server.PLAN_INDEX_JOBS].docs.append(
            {"_id": fid, "project_id": "proj9", "company_id": "co-a", "status": "running", "attempts": 1,
             "file_name": SECRET, "enqueued_at": datetime.now(timezone.utc)})

        async def fails(*a, **k):
            raise RuntimeError(SECRET)

        async def go(_c):
            with patch.object(server, "_index_pdf_file", fails):
                job = await db[server.PLAN_INDEX_JOBS].find_one({"_id": fid})
                await server._run_plan_index_job(job, "w1")
        self.drive(db, go)
        self.check("index_failed", "proj9")


class AQuestionPreparation(_Alerts):

    def test_that_fails(self):
        db, pids = _world()
        pid = pids["co-a"][0]
        _pending(db, pid)

        async def blockers(_pid):
            return {}

        async def go(c):
            await c.request("co-a@t.test", "POST", f"/api/projects/{pid}/spot-questions/prepare")
            await H.settle()
            await H.tick()
        with patch.object(server, "_spot_prepare", _Prepare(fail=True)), \
                patch.object(server, "_spot_blockers", blockers):
            self.drive(db, go)
        self.check("questions_failed", pid)


if __name__ == "__main__":
    unittest.main()
