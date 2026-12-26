"""One start per tap, one queue for every project, companies take turns.

The run flag used to be set after an await, so two taps started two readings,
and every project could run at once in the one web process. Driven through
the real app (ASGI, real JWT) against a fake Mongo that interleaves.
"""
from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server


class _Passes:
    """The reading, faked: records each start and waits to be let go."""

    def __init__(self):
        self.started, self.gates = [], {}
        self.live = self.most = 0

    async def __call__(self, pid, actor=None, progress=None):
        self.started.append(pid)
        self.live += 1
        self.most = max(self.most, self.live)
        gate = self.gates.setdefault(pid, asyncio.Event())
        try:
            await gate.wait()
        finally:
            self.live -= 1
        return {}

    def let_go(self, pid):
        self.gates.setdefault(pid, asyncio.Event()).set()


def _world(companies=("co-a",), projects_each=1):
    db = H.YieldingDB()
    pids = {}
    for co in companies:
        H.add_user(db, f"{co}@t.test", co)
        pids[co] = [H.add_project(db, co) for _ in range(projects_each)]
    return db, pids


class _Case(unittest.TestCase):
    def setUp(self):
        H.forget_memory()
        self.passes = _Passes()

        async def nothing(_pid):
            return None
        # the lists made ahead after a reading are not what is looked at here, and building the first takes seconds
        for name in ("_warm_takeoff_summary", "_warm_model3d"):
            away = patch.object(server, name, nothing)
            away.start()
            self.addCleanup(away.stop)

    def drive(self, db, go, env=None):
        async def main():
            try:
                return await go(H.Client())
            finally:
                await H.die(db)
        with patch.object(server, "db", db), patch.object(server, "_plan_glyph_pass", self.passes), \
                patch.dict(os.environ, env or {}):
            return asyncio.run(main())

    async def run_for(self, client, co, pid):
        r = await client.request(f"{co}@t.test", "POST", f"/api/projects/{pid}/plan-glyphs/run")
        self.assertEqual(r.status_code, 200, r.text)
        await H.settle()
        return r.json()


class TwoTapsAtOnce(_Case):

    def test_one_reading_starts(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await c.request("co-a@t.test", "GET", f"/api/projects/{pid}/plan-glyphs/status")
            got = await asyncio.gather(*[
                c.request("co-a@t.test", "POST", f"/api/projects/{pid}/plan-glyphs/run") for _ in range(2)])
            await H.settle()
            return [r.json() for r in got]
        bodies = self.drive(db, go)
        self.assertEqual(self.passes.started, [pid], "two taps started two readings")
        self.assertEqual(sorted(b["started"] for b in bodies), [False, True])


class OneQueueAcrossProjects(_Case):

    def test_one_at_a_time_and_the_waiting_person_is_told_where_he_is(self):
        db, pids = _world(("co-a",), 3)
        a, b, c_ = pids["co-a"]

        async def go(c):
            first = await self.run_for(c, "co-a", a)
            second = await self.run_for(c, "co-a", b)
            third = await self.run_for(c, "co-a", c_)
            st = (await c.request("co-a@t.test", "GET", f"/api/projects/{c_}/plan-glyphs/status")).json()
            self.assertEqual(self.passes.started, [a], "more than one reading at once")
            self.passes.let_go(a)
            await H.until(lambda: len(self.passes.started) == 2)
            self.assertEqual(self.passes.started, [a, b])
            self.passes.let_go(b)
            await H.until(lambda: len(self.passes.started) == 3)
            return first, second, third, st
        first, second, third, st = self.drive(db, go)
        self.assertEqual(first, {"started": True})
        self.assertEqual(second["message"], "Your drawings are next.")
        self.assertEqual(third["message"], "2 projects are ahead of yours.")
        self.assertEqual(st["queue"]["state"], "queued")
        # nothing measured: the general figure for each of the two ahead
        self.assertAlmostEqual(st["queue"]["eta_s"], 2 * server.RUN_GENERAL_SECONDS, delta=60)
        self.assertFalse(st["running"])
        self.assertEqual(self.passes.started, [a, b, c_])
        self.assertEqual(self.passes.most, 1)

    def test_an_estimate_uses_this_companys_own_measured_readings(self):
        db, pids = _world(("co-a",), 3)
        a, b, c_ = pids["co-a"]
        db["plan_glyph_pass_runs"].docs.append(
            {"_id": "r-b", "project_id": b, "result": "ok", "duration_s": 3600,
             "stage_seconds": {"floors": 10}})

        async def go(c):
            await self.run_for(c, "co-a", a)
            await self.run_for(c, "co-a", b)
            await self.run_for(c, "co-a", c_)
            return (await c.request("co-a@t.test", "GET",
                                    f"/api/projects/{c_}/plan-glyphs/status")).json()
        st = self.drive(db, go)
        self.assertAlmostEqual(st["queue"]["eta_s"], server.RUN_GENERAL_SECONDS + 3600, delta=60)

    def test_the_env_variable_raises_it(self):
        db, pids = _world(("co-a",), 3)

        async def go(c):
            for pid in pids["co-a"]:
                await self.run_for(c, "co-a", pid)
        self.drive(db, go, env={"PLAN_RUN_CONCURRENCY": "2"})
        self.assertEqual(self.passes.started, pids["co-a"][:2])

    def test_companies_take_turns(self):
        db, pids = _world(("co-a", "co-b"), 3)
        a1, a2, a3 = pids["co-a"]
        b1 = pids["co-b"][0]

        async def go(c):
            for pid in (a1, a2, a3):
                await self.run_for(c, "co-a", pid)
            await self.run_for(c, "co-b", b1)
            for n, pid in enumerate((a1, b1, a2, a3), 2):
                self.passes.let_go(pid)
                await H.until(lambda: len(self.passes.started) >= min(n, 4))
        self.drive(db, go)
        self.assertEqual(self.passes.started, [a1, b1, a2, a3])


class QuestionsHaveTheirOwnSlot(_Case):
    """Getting the questions ready is short. It does not stand behind other
    companies' readings, only behind its own project's."""

    def setUp(self):
        super().setUp()
        self.prepared, self.gates = [], {}
        self.live = self.most = 0

    async def _prepare(self, pid):
        self.prepared.append(pid)
        self.live += 1
        self.most = max(self.most, self.live)
        gate = self.gates.setdefault(pid, asyncio.Event())
        try:
            await gate.wait()
        finally:
            self.live -= 1
        return {}

    async def _no_blockers(self, _pid):
        return {}

    def drive(self, db, go, env=None):
        with patch.object(server, "_spot_prepare", self._prepare), \
                patch.object(server, "_spot_blockers", self._no_blockers):
            return super().drive(db, go, env)

    async def prepare(self, c, co, pid):
        r = await c.request(f"{co}@t.test", "POST", f"/api/projects/{pid}/spot-questions/prepare")
        self.assertEqual(r.status_code, 200, r.text)
        await H.settle()

    def test_it_does_not_wait_behind_another_companys_reading(self):
        db, pids = _world(("co-a", "co-b"))
        a, b = pids["co-a"][0], pids["co-b"][0]

        async def go(c):
            await self.run_for(c, "co-a", a)
            await self.prepare(c, "co-b", b)
            return list(self.prepared)
        self.assertEqual(self.drive(db, go), [b], "the questions waited behind a reading")

    def test_it_waits_for_its_own_projects_reading(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.run_for(c, "co-a", pid)
            await self.prepare(c, "co-a", pid)
            early = list(self.prepared)
            self.passes.let_go(pid)
            await H.until(lambda: self.prepared)
            return early
        self.assertEqual(self.drive(db, go), [], "questions prepared while the drawings were being read")
        self.assertEqual(self.prepared, [pid])

    def test_one_at_a_time_and_companies_take_turns(self):
        db, pids = _world(("co-a", "co-b"), 2)
        a1, a2 = pids["co-a"]
        b1 = pids["co-b"][0]

        async def go(c):
            await self.prepare(c, "co-a", a1)
            await self.prepare(c, "co-a", a2)
            await self.prepare(c, "co-b", b1)
            for n, pid in enumerate((a1, b1, a2), 2):
                self.gates.setdefault(pid, asyncio.Event()).set()
                await H.until(lambda: len(self.prepared) >= min(n, 3))
        self.drive(db, go)
        self.assertEqual(self.prepared, [a1, b1, a2])
        self.assertEqual(self.most, 1)

    def test_a_reading_is_not_told_that_questions_are_ahead_of_it(self):
        db, pids = _world(("co-a",), 3)
        a, b, c_ = pids["co-a"]

        async def go(c):
            await self.run_for(c, "co-a", a)
            await self.prepare(c, "co-a", b)
            return await self.run_for(c, "co-a", c_)
        self.assertEqual(self.drive(db, go)["message"], "Your drawings are next.")


class IndexingTakesTurns(_Case):

    def test_between_companies_file_by_file(self):
        db = H.YieldingDB()
        now = datetime.now(timezone.utc)
        for i, (fid, co) in enumerate((("a1", "co-a"), ("a2", "co-a"), ("a3", "co-a"), ("b1", "co-b"))):
            db[server.PLAN_INDEX_JOBS].docs.append(
                {"_id": fid, "project_id": f"p-{co}", "company_id": co, "status": "queued",
                 "not_before": None, "enqueued_at": now - timedelta(minutes=10 - i), "attempts": 0})

        async def go(_c):
            order = []
            for _ in range(4):
                job = await server._claim_plan_index_job("w1")
                order.append(job["_id"])
                await db[server.PLAN_INDEX_JOBS].update_one({"_id": job["_id"]}, {"$set": {"status": "done"}})
            return order
        self.assertEqual(self.drive(db, go), ["a1", "b1", "a2", "a3"])

    def test_one_big_file_gives_the_others_a_turn(self):
        db, r2, paid = H.YieldingDB(), H.FakeR2(), H.PaidCalls()
        big, small = b"big", b"small"
        a = H.add_file(db, r2, "p-a", "co-a", big, "500 pages.pdf")
        b = H.add_file(db, r2, "p-b", "co-b", small, "small.pdf")

        async def go(_c):
            for fid, pid, co in ((a, "p-a", "co-a"), (b, "p-b", "co-b")):
                rec = await db.project_files.find_one({"name": "500 pages.pdf" if fid == a else "small.pdf"})
                await server._enqueue_plan_index(pid, co, rec, source="upload")
            return await H.drain_index()
        patches = H.indexer_patches(paid, r2, {big: 8, small: 2})
        for p in patches:
            p.start()
        try:
            order = self.drive(db, go, env={"PLAN_INDEX_TURN_PAGES": "3"})
        finally:
            for p in reversed(patches):
                p.stop()
        self.assertEqual(order[:2], [(a, "queued"), (b, "done")], "company B waited for all of company A's file")
        self.assertEqual(len(paid.posts), 10, "a page was paid for twice")
        self.assertEqual({j["status"] for j in db[server.PLAN_INDEX_JOBS].docs}, {"done"})


if __name__ == "__main__":
    unittest.main()
