""""Getting the questions ready" used to stay for good after a restart: the
pending rows are saved, the job ran in memory only, and the screen showed no
button."""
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


def _pending(db, pid, n=1, **kw):
    now = datetime.now(timezone.utc)
    for i in range(n):
        db["plan_spot_questions"].docs.append(dict(
            {"_id": f"g{i}-{pid}", "project_id": pid, "kind": "spot_count", "status": "pending",
             "track": "filed", "sheet_number": "A-101.00", "tag": "D36", "file_id": "f1",
             "page_number": i + 1, "created_at": now, "updated_at": now, "spots": [], "read_symbols": []}, **kw))


class _Prepare:
    def __init__(self, fail=False, hold=False):
        self.calls, self.fail, self.hold = [], fail, hold
        self.gate = None

    async def __call__(self, pid):
        self.calls.append(pid)
        if self.hold:
            self.gate = asyncio.Event()
            await self.gate.wait()
        if self.fail:
            raise RuntimeError("SECRET drawing name.pdf could not be read")
        await server.db["plan_spot_questions"].update_many(
            {"project_id": pid, "status": "pending"}, {"$set": {"status": "void"}})
        return {"pages": 1, "groups": 1}


class _Q(_Case):

    async def get(self, c, pid):
        r = await c.request("co-a@t.test", "GET", f"/api/projects/{pid}/spot-questions")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def go(self, prepare, body):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def blockers(_pid):
            return {}
        with patch.object(server, "_spot_prepare", prepare), patch.object(server, "_spot_blockers", blockers):
            return db, pid, self.drive(db, lambda c: body(c, db, pid))


class RowsPendingAndNothingRunning(_Q):

    def test_the_job_is_started_once_however_many_ask(self):
        prepare = _Prepare(hold=True)

        async def body(c, db, pid):
            _pending(db, pid, 2)
            await c.request("co-a@t.test", "GET", f"/api/projects/{pid}/plan-glyphs/status")
            got = await asyncio.gather(*[self.get(c, pid) for _ in range(5)])
            await H.settle()
            got.append(await self.get(c, pid))
            return got
        _db, pid, got = self.go(prepare, body)
        self.assertEqual(prepare.calls, [pid], "not started once")
        self.assertEqual({g["state"] for g in got}, {"preparing"})
        self.assertEqual(got[-1]["progress"]["pages_total"], 2)

    def test_after_a_restart_in_the_middle(self):
        prepare = _Prepare(hold=True)

        async def body(c, db, pid):
            _pending(db, pid)
            await c.request("co-a@t.test", "POST", f"/api/projects/{pid}/spot-questions/prepare")
            await H.settle()
            await H.die(db)
            H.age_leases(db)
            prepare.hold = False
            await H.tick()
            return await self.get(c, pid)
        _db, pid, got = self.go(prepare, body)
        self.assertEqual(prepare.calls, [pid, pid])
        self.assertNotEqual(got["state"], "preparing")

    def test_a_failed_preparation_gives_a_button_not_a_loop(self):
        prepare = _Prepare(fail=True)

        async def body(c, db, pid):
            _pending(db, pid)
            first = await self.get(c, pid)
            await H.settle()
            later = [await self.get(c, pid) for _ in range(3)]
            await H.settle()
            return first, later
        _db, pid, (first, later) = self.go(prepare, body)
        self.assertEqual(prepare.calls, [pid], "one automatic try, then the person decides")
        self.assertEqual({g["state"] for g in later}, {"needs_prepare"})
        self.assertTrue(later[-1]["problem"])
        self.assertNotIn("SECRET", later[-1]["problem"])

    def test_one_more_tap_tries_again(self):
        prepare = _Prepare(fail=True)

        async def body(c, db, pid):
            _pending(db, pid)
            await self.get(c, pid)
            await H.settle()
            prepare.fail = False
            await c.request("co-a@t.test", "POST", f"/api/projects/{pid}/spot-questions/prepare")
            await H.settle()
            return await self.get(c, pid)
        _db, pid, got = self.go(prepare, body)
        self.assertEqual(len(prepare.calls), 2)
        self.assertNotIn("problem", [k for k, v in got.items() if v])


class RowsNobodyWillRead(unittest.TestCase):
    """A pending row for a page that is no longer a refusal is never read: it
    must not hold the screen on "preparing"."""

    def test_the_real_preparation_retires_it(self):
        H.forget_memory()
        db, pids = _world()
        pid = pids["co-a"][0]
        _pending(db, pid)

        async def items(_pid):
            return [], {}, {}

        async def page_ids(_pid):
            return []

        async def schedules(*a, **k):
            return []
        with patch.object(server, "db", db), patch.object(server, "_spot_current_items", items), \
                patch.object(server, "_glyph_page_ids", page_ids), \
                patch.object(server, "_opening_schedules_for_questions", schedules):
            asyncio.run(server._spot_prepare(pid))
        self.assertEqual([g["status"] for g in db["plan_spot_questions"].docs], ["void"])


if __name__ == "__main__":
    unittest.main()
