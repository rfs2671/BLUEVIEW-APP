"""A deploy restarts the server in the middle of a reading. The queue starts it
again by itself, at most twice, then stops and says so.

"The process dies" is every task cancelled and the database put back to what
it held at that instant, so nothing cleans up after itself.
"""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server
from test_plan_runs_queue import _Case, _world


class AnInterruptedReading(_Case):

    async def status(self, c, pid):
        return (await c.request("co-a@t.test", "GET", f"/api/projects/{pid}/plan-glyphs/status")).json()

    def _with(self, go):
        db, pids = _world()
        pid = pids["co-a"][0]
        return db, pid, self.drive(db, lambda c: go(c, db, pid))

    def test_it_starts_again_by_itself(self):
        async def go(c, db, pid):
            await self.run_for(c, "co-a", pid)
            await H.die(db)
            H.age_leases(db)
            await H.tick()
            self.assertEqual(self.passes.started, [pid, pid], "the reading was lost with the process")
            st = await self.status(c, pid)
            self.assertTrue(st["running"], st)
            self.passes.let_go(pid)
            await H.settle()
            return await self.status(c, pid)
        _db, _pid, st = self._with(go)
        self.assertFalse(st["running"])
        self.assertIsNone(st["queue"])
        self.assertEqual(st["last_result"]["result"], "ok")

    def test_at_most_twice_then_it_stops_and_says_so(self):
        async def go(c, db, pid):
            await self.run_for(c, "co-a", pid)
            for _ in range(3):
                self.passes.gates.pop(pid, None)
                await H.die(db)
                H.age_leases(db)
                await H.tick()
            st = await self.status(c, pid)
            again = await self.run_for(c, "co-a", pid)
            return st, again
        _db, pid, (st, again) = self._with(go)
        self.assertEqual(self.passes.started[:3], [pid] * 3)
        self.assertEqual(len(self.passes.started), 4, "the fourth is the person's own tap, not a third retry")
        self.assertFalse(st["running"])
        self.assertIsNone(st["queue"])
        self.assertTrue(st["last_result"]["interrupted"], st["last_result"])
        self.assertTrue(st["last_result"]["gave_up"])
        self.assertEqual(again, {"started": True})

    def test_three_deploys_count_the_same_as_three_crashes(self):
        async def go(c, db, pid):
            await self.run_for(c, "co-a", pid)
            for _ in range(3):
                self.passes.gates.pop(pid, None)
                await server._run_shutdown()
                H.forget_memory()
                await H.tick()
            return await self.status(c, pid)
        _db, pid, st = self._with(go)
        self.assertEqual(self.passes.started, [pid] * 3, "a fourth automatic start")
        self.assertTrue(st["last_result"]["gave_up"], st)

    def test_the_process_dies_between_reserving_and_starting(self):
        async def go(c, db, pid):
            with patch.object(server, "_run_dispatch", lambda: asyncio.sleep(0), create=True):
                await c.request("co-a@t.test", "POST", f"/api/projects/{pid}/plan-glyphs/run")
            await H.die(db)
            self.passes.started.clear()
            await H.tick()
        _db, pid, _ = self._with(go)
        self.assertEqual(self.passes.started, [pid])

    def test_a_slot_held_by_a_dead_process_is_not_held_for_good(self):
        async def go(c, db, pid):
            await self.run_for(c, "co-a", pid)
            await H.die(db)
            await H.tick()
            early = list(self.passes.started)
            H.age_leases(db)
            await H.tick()
            return early
        _db, pid, early = self._with(go)
        self.assertEqual(early, [pid], "a live lease was taken over")
        self.assertEqual(self.passes.started, [pid, pid])

    def test_a_shutdown_hands_the_reading_back(self):
        async def go(c, db, pid):
            await self.run_for(c, "co-a", pid)
            await getattr(server, "_run_shutdown")()
            await H.settle()
            job = dict(db["plan_run_queue"].docs[0])
            H.forget_memory()
            self.passes.gates.pop(pid, None)
            await H.tick()
            return job
        _db, pid, job = self._with(go)
        self.assertEqual(job["status"], "queued")
        self.assertEqual(self.passes.started, [pid, pid], "no wait for a lease after a clean shutdown")


if __name__ == "__main__":
    unittest.main()
