"""THE CLASH STEP SAYS WHY IT DID NOT RUN (Baily: no structural rows are read, so the clash cannot run).

Before: the glyph pass RAISED RuntimeError for "no structure rows" and caught it, logging
`plan clash <id> failed` with a traceback at the end of every pass. The stored marker was already
true; the log was an error for what is an expected refusal.

Now: a stated refusal. One WARNING line, no traceback, and the same clash_failed marker the route
serves, so the screen says "not run: no structure read on this set" and never shows a list that was
not computed. A structure step that itself threw says so instead, and a real clash crash still logs
its traceback.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import server  # noqa: E402
import tests.test_the_glyph_pass_says_where_it_is as G  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from lib import plan_set_health as H  # noqa: E402


class TheClashStepStatesItsRefusal(G._Route):
    #: memory left, in GB. With room, the sleeve drawing is handed the drawings' files too: what it says of them is its own
    ROOM = 64

    def _run(self, structure_pass, check_gated=None):
        async def go():
            await server.run_plan_glyph_pass(G.PID, current_user=G.ADMIN)
            for _ in range(1000):
                if G.PID not in server._GLYPH_PASS_RUNNING:
                    break
                await asyncio.sleep(0.01)
        with ExitStack() as st:
            self._server_pass(st)
            st.enter_context(patch.object(C, "structure_pass", structure_pass))
            st.enter_context(patch.object(H, "_memory_headroom_bytes", lambda *a: self.ROOM << 30))
            st.enter_context(patch.object(H, "_make_pool", lambda n: ThreadPoolExecutor(n)))
            st.enter_context(patch.object(H, "_stop_pool", lambda pool, fine: pool.shutdown()))
            if check_gated is not None:
                st.enter_context(patch.object(C, "check_gated", check_gated))
            with self.assertLogs(level="INFO") as logs:
                asyncio.run(go())
        stored = [dict(d) for d in self.db[C.COLLECTION].docs if d.get("project_id") == G.PID]
        return logs, stored, server._GLYPH_PASS_PROGRESS[G.PID].last_result()

    @staticmethod
    def _clash_records(logs):
        return [r for r in logs.records if "plan clash" in r.getMessage()]

    def test_no_structure_is_a_stated_refusal_not_a_logged_crash(self):
        def no_structure(tracks, open_page, *, project_id, company_id=None, tick=None):
            return {"rows": [], "by_track": {}, "clash_input": []}
        logs, stored, last = self._run(no_structure)
        recs = self._clash_records(logs)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].levelno, logging.WARNING)
        self.assertIsNone(recs[0].exc_info, "an expected refusal must not log a traceback")
        self.assertIn("not run: no structure read on this set", recs[0].getMessage())
        self.assertFalse(any(r.levelno >= logging.ERROR for r in recs))
        self.assertEqual(last["result"], "ok")

        marker = [d for d in stored if d["record_type"] == "clash_failed"]
        self.assertEqual(len(marker), 1)
        self.assertTrue(marker[0]["reason"].startswith("not run: no structure read on this set"))
        self.assertNotIn("RuntimeError", marker[0]["reason"])

        served = C.route_payload(stored)
        self.assertEqual(served["status"], "not_ready")          # never "ready": nothing was computed
        self.assertEqual(served["items"], [])
        self.assertIn("not run: no structure read on this set", served["reason"])
        # the screen's own match (frontend planTools.js) still fires on this text
        self.assertIn("nothing to compare plumbing with", served["reason"])

    def _with_pipes(self, structure_pass, row):
        from lib import plan_clash_run as RUN, plan_stacks as S
        jobs = []

        async def run(job, open_page, tmp, look=None, saw=None):
            jobs.append(job)
            return {"result": C.check_gated(job["structure"], job["plumbing"], job["pages"]), "trouble": []}
        with patch.object(RUN, "run", run), patch.object(S, "run_stacks", lambda *a, **k: {"rows": [row], "summary": {}}), patch.object(S, "crosscheck_row", lambda got: {"record_type": "stack_crosscheck"}):
            _logs, stored, _last = self._run(structure_pass)
        return jobs, stored

    def test_pipes_laid_on_the_plan_are_checked_without_any_structure(self):
        """A pipe in a doorway needs no structure to be found; the sheets that could not be compared are named one by one."""
        none = lambda *a, **k: {"rows": [], "by_track": {}, "clash_input": []}          # noqa: E731
        boom = lambda *a, **k: (_ for _ in ()).throw(ValueError("S-104 unreadable"))    # noqa: E731
        laid = {"record_type": "pipe_segments", "track": "filed", "plumbing_page_id": "P1", "arch_page_id": "A1", "segments": []}
        jobs, stored = self._with_pipes(none, laid)
        self.assertEqual(len(jobs), 1)
        self.assertFalse([d for d in stored if d["record_type"] == "clash_failed"])
        jobs, stored = self._with_pipes(none, dict(laid, arch_page_id=None))            # not laid on any plan: nothing to look at
        self.assertEqual((len(jobs), len([d for d in stored if d["record_type"] == "clash_failed"])), (0, 1))
        jobs, stored = self._with_pipes(boom, laid)                                     # the step that failed keeps the earlier list
        self.assertEqual((len(jobs), len([d for d in stored if d["record_type"] == "clash_failed"])), (0, 1))

    def test_a_structure_step_that_threw_says_so(self):
        def boom(*a, **k):
            raise ValueError("S-104 unreadable")
        logs, stored, _last = self._run(boom)
        marker = [d for d in stored if d["record_type"] == "clash_failed"]
        self.assertEqual(len(marker), 1)
        self.assertIn("structure step failed", marker[0]["reason"])
        self.assertNotIn("no structure read on this set", marker[0]["reason"])
        self.assertTrue(any("plan structure" in r.getMessage() and r.exc_info for r in logs.records))
        self.assertFalse(any(r.exc_info for r in self._clash_records(logs)))

    def test_a_clash_check_that_crashes_still_logs_its_traceback(self):
        def one_frame(tracks, open_page, *, project_id, company_id=None, tick=None):
            return {"rows": [], "by_track": {}, "clash_input": [{"x": 1}]}

        def crash(*a, **k):
            raise ValueError("pairing broke")
        logs, stored, _last = self._run(one_frame, check_gated=crash)
        recs = self._clash_records(logs)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].levelno, logging.ERROR)
        self.assertIsNotNone(recs[0].exc_info)
        marker = [d for d in stored if d["record_type"] == "clash_failed"]
        self.assertIn("ValueError: pairing broke", marker[0]["reason"])
