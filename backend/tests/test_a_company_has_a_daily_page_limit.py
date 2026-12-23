"""Every indexed page is a paid vision call and nothing capped it. A company
has a daily page limit (PLAN_DAILY_PAGE_LIMIT), counted where the call is
made; above it files are kept and indexing waits; an operator of ours can
lift it. A re-upload of identical bytes is not paid for again."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server
from test_plan_runs_queue import _Case


class _Limit(_Case):

    def setUp(self):
        super().setUp()
        self.db, self.r2, self.paid = H.YieldingDB(), H.FakeR2(), H.PaidCalls()
        self.sizes = {}
        for p in H.indexer_patches(self.paid, self.r2, self.sizes):
            p.start()
            self.addCleanup(p.stop)

    def file(self, data, pages, company="co-a", project="proj-a", name="AR.pdf"):
        self.sizes[data] = pages
        return H.add_file(self.db, self.r2, project, company, data, name)

    async def queue(self, fid, source="upload"):
        rec = next(d for d in self.db.project_files.docs if str(d["_id"]) == fid)
        await server._enqueue_plan_index(rec["project_id"], rec["company_id"], dict(rec), source=source)

    def job(self, fid):
        return next(j for j in self.db[server.PLAN_INDEX_JOBS].docs if j["_id"] == fid)

    def record(self, fid):
        return next(d for d in self.db.project_files.docs if str(d["_id"]) == fid)


class OverTheLimit(_Limit):

    def test_the_file_is_kept_indexing_waits_and_says_what_happens(self):
        a = self.file(b"five", 5)
        b = self.file(b"other", 2, company="co-b", project="proj-b")

        async def go(_c):
            await self.queue(a)
            await self.queue(b)
            await H.drain_index()
        self.drive(self.db, go, env={"PLAN_DAILY_PAGE_LIMIT": "3"})
        self.assertEqual(len(self.paid.posts), 3 + 2)
        job = self.job(a)
        self.assertEqual((job["status"], job["pages_done"], job["wait_reason"]), ("queued", 3, "daily_page_limit"))
        self.assertGreater(job["not_before"], datetime.now(timezone.utc))
        self.assertEqual(job["attempts"], 0)
        status = self.record(a)["index_status"]
        self.assertEqual(status["state"], "waiting_daily_limit")
        self.assertIn("3 of 5 pages", status["reason"])
        self.assertIn("saved", status["reason"])
        self.assertEqual(self.job(b)["status"], "done", "another company waited")

    def test_an_operator_lifts_it_and_the_rest_is_read(self):
        H.add_user(self.db, "op@t.test", None, operator=True, role="owner")
        H.add_user(self.db, "co-a@t.test", "co-a")
        a = self.file(b"five", 5)
        url = "/api/admin/plan-page-limit/lift"

        async def go(c):
            await self.queue(a)
            await H.drain_index()
            theirs = await c.request("co-a@t.test", "POST", url, json={"company_id": "co-a"})
            ours = await c.request("op@t.test", "POST", url, json={"company_id": "co-a"})
            await H.drain_index()
            return theirs, ours
        theirs, ours = self.drive(self.db, go, env={"PLAN_DAILY_PAGE_LIMIT": "3"})
        self.assertEqual(theirs.status_code, 404, theirs.text)
        self.assertEqual(ours.status_code, 200, ours.text)
        self.assertEqual(ours.json()["used_today"], 3)
        self.assertEqual(len(self.paid.posts), 5, "the finished pages were paid for again")
        self.assertEqual(self.job(a)["status"], "done")
        self.assertNotIn("index_status", self.record(a))

    def test_the_default_is_1500_and_it_is_counted_from_real_calls(self):
        a = self.file(b"four", 4)

        async def go(_c):
            await self.queue(a)
            await H.drain_index()
        self.drive(self.db, go)
        self.assertEqual(len(self.paid.posts), 4)
        rows = self.db["plan_page_usage"].docs
        self.assertEqual([r["pages"] for r in rows], [4])
        from lib import page_budget
        with patch.dict("os.environ", {}, clear=False):
            import os
            os.environ.pop("PLAN_DAILY_PAGE_LIMIT", None)
            self.assertEqual(page_budget.default_limit(), 1500)


class TheSameBytesAgain(_Limit):

    def test_a_second_upload_is_not_paid_for_twice(self):
        first = self.file(b"three", 3, name="AR.pdf")

        async def go(_c):
            await self.queue(first)
            await H.drain_index()
            again = self.file(b"three", 3, name="AR-20261222.pdf")
            await self.queue(again)
            await H.drain_index()
            return again
        again = self.drive(self.db, go)
        self.assertEqual(len(self.paid.posts), 3, "the same bytes were paid for twice")
        rows = [r for r in self.db.document_page_index.docs if r["file_id"] == again]
        self.assertEqual(sorted(r["page_number"] for r in rows), [1, 2, 3])
        self.assertTrue(all(r["page_complete"] and r["file_name"] == "AR-20261222.pdf" for r in rows))
        for r in rows:
            self.assertIn(again, r["page_jpeg_r2_key"], "the copy points at the first file's image")
            self.assertIn(r["page_jpeg_r2_key"], self.r2.objects)
        self.assertEqual(self.job(again)["status"], "done")

    def test_another_companys_copy_is_never_borrowed(self):
        first = self.file(b"three", 3)

        async def go(_c):
            await self.queue(first)
            await H.drain_index()
            other = self.file(b"three", 3, company="co-b", project="proj-b")
            await self.queue(other)
            await H.drain_index()
        self.drive(self.db, go)
        self.assertEqual(len(self.paid.posts), 6)


if __name__ == "__main__":
    unittest.main()
