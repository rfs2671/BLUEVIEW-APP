"""A re-index never removes a good page before its replacement is written.

It used to delete every row of the file first, so a stop at the daily page
limit, a failed page or a dead process left the project with less than it had.
"""
from __future__ import annotations

import asyncio
import base64
import copy
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server
from test_plan_runs_queue import _Case

from lib import plan_extract  # noqa: E402


class _Reader:
    """The page reading, faked: what each page says now, and which pages fail."""

    def __init__(self):
        self.says, self.broken, self.silent, self.read = "OLD", set(), set(), []

    async def __call__(self, *, image_b64, vlm_call, **kw):
        n = int(base64.b64decode(image_b64).decode().split("-")[1])
        self.read.append(n)
        if n in self.broken:
            raise TimeoutError("transient")
        await vlm_call(image_b64, "read the sheet", 16)
        fields = copy.deepcopy(plan_extract.EMPTY_FIELDS)
        flags = {}
        if n in self.silent:          # every call of the page timed out: nothing was read
            flags = {"title_block": ["call_failed:ReadTimeout:transient"]}
        else:
            fields["sheet_title"] = f"{self.says} {n}"
        return {"fields": fields, "flags": flags, "number_flags": [], "raw_vlm": {}, "vlm_calls": 1}


class _Reindex(_Case):

    PAGES = 3

    def setUp(self):
        super().setUp()
        self.db, self.r2, self.paid, self.reader = H.YieldingDB(), H.FakeR2(), H.PaidCalls(), _Reader()
        H.add_user(self.db, "co-a@t.test", "co-a")
        self.pid = H.add_project(self.db, "co-a")
        self.fid = H.add_file(self.db, self.r2, self.pid, "co-a", b"set")

    def go(self, body, env=None, pages=None):
        counts = {b"set": pages or self.PAGES}
        patches = H.indexer_patches(self.paid, self.r2, counts) + [
            patch.object(plan_extract, "extract_page", self.reader),
            patch.object(server, "_plan_index_ready", lambda: (True, ""))]

        async def main(c):
            rec = await self.db.project_files.find_one({"name": "AR.pdf"})
            await server._enqueue_plan_index(self.pid, "co-a", rec, source="upload")
            await H.drain_index()
            self.reader.says, self.reader.read = "NEW", []
            return await body(c, counts)
        for p in patches:
            p.start()
        try:
            return self.drive(self.db, main, env=env)
        finally:
            for p in reversed(patches):     # one name patched twice: last first
                p.stop()

    async def reindex(self, c, every=False):
        url = f"/api/projects/{self.pid}/" + ("reindex-all" if every else "reindex-document")
        r = await c.request("co-a@t.test", "POST", url, **({} if every else {"json": {"file_id": self.fid}}))
        self.assertEqual(r.status_code, 200, r.text)

    def titles(self):
        rows = self.db["document_page_index"].docs
        return [r.get("sheet_title") for r in sorted(rows, key=lambda r: r["page_number"])]

    def file_status(self):
        return self.db.project_files.docs[0].get("index_status") or {}


class NothingIsRemovedFirst(_Reindex):

    def test_the_rows_are_there_after_the_request(self):
        async def body(c, counts):
            await self.reindex(c)
            single = self.titles()
            await self.reindex(c, every=True)
            return single, self.titles()
        single, every = self.go(body)
        self.assertEqual(single, ["OLD 1", "OLD 2", "OLD 3"])
        self.assertEqual(every, ["OLD 1", "OLD 2", "OLD 3"])

    def test_every_page_is_read_again(self):
        async def body(c, counts):
            await self.reindex(c)
            await H.drain_index()
        self.go(body)
        self.assertEqual(sorted(self.reader.read), [1, 2, 3])
        self.assertEqual(self.titles(), ["NEW 1", "NEW 2", "NEW 3"])

    def test_pages_the_file_no_longer_has_are_dropped_at_the_end(self):
        async def body(c, counts):
            counts[b"set"] = 2
            await self.reindex(c)
            await H.drain_index()
        self.go(body)
        self.assertEqual(self.titles(), ["NEW 1", "NEW 2"])


class OverTheDailyLimit(_Reindex):

    def test_a_file_that_does_not_fit_today_is_not_started(self):
        async def body(c, counts):
            paid = len(self.paid.posts)
            await self.reindex(c)
            await H.drain_index()
            return len(self.paid.posts) - paid
        spent = self.go(body, env={"PLAN_DAILY_PAGE_LIMIT": "5"})
        self.assertEqual(spent, 0, "part of a re-read was paid for")
        self.assertEqual(self.titles(), ["OLD 1", "OLD 2", "OLD 3"])
        said = self.file_status().get("reason") or ""
        self.assertIn("waits until after midnight", said)
        self.assertIn("the earlier reading is still used", said)
        self.assertEqual(self.db[server.PLAN_INDEX_JOBS].docs[0]["status"], "queued")

    def test_a_file_bigger_than_the_whole_limit_is_read_over_days(self):
        async def body(c, counts):
            os.environ["PLAN_DAILY_PAGE_LIMIT"] = "2"    # restored by the patch below
            self.db["plan_page_usage"].docs.clear()
            await self.reindex(c)
            await H.drain_index()
        self.go(body, env={"PLAN_DAILY_PAGE_LIMIT": "100"})
        rows = self.titles()
        self.assertEqual(rows.count(None), 0, rows)
        self.assertEqual(sorted(t.split()[0] for t in rows), ["NEW", "NEW", "OLD"], rows)


class APageThatFails(_Reindex):

    def test_it_keeps_its_earlier_reading_and_is_read_next_time(self):
        async def body(c, counts):
            self.reader.broken = {2}
            await self.reindex(c)
            await H.drain_index()
            after = self.titles()
            self.reader.broken, self.reader.read = set(), []
            r = await c.request("co-a@t.test", "POST", f"/api/projects/{self.pid}/reindex-document?resume=true",
                                json={"file_id": self.fid})
            self.assertEqual(r.status_code, 200, r.text)
            await H.drain_index()
            return after
        after = self.go(body)
        self.assertEqual(after, ["NEW 1", "OLD 2", "NEW 3"])
        self.assertEqual(self.reader.read, [2])
        self.assertEqual(self.titles(), ["NEW 1", "NEW 2", "NEW 3"])
        self.assertIn("index_pages_failed", [a["step"] for a in self.db["plan_alerts"].docs])

    def test_calls_that_never_answer_do_not_replace_a_reading(self):
        async def body(c, counts):
            self.reader.silent = {1, 2, 3}
            await self.reindex(c)
            await H.drain_index()
        self.go(body)
        self.assertEqual(self.titles(), ["OLD 1", "OLD 2", "OLD 3"])

    def test_it_is_not_tried_again_each_time_the_file_gives_way(self):
        others = [H.add_file(self.db, self.r2, "p-b", "co-b", b"other", f"B{n}.pdf") for n in (1, 2, 3, 4)]

        async def body(c, counts):
            counts[b"other"] = 1
            self.reader.broken = {2}                       # company B's files have one page
            await self.reindex(c)
            for n, fid in enumerate(others, 1):
                rec = await self.db.project_files.find_one({"name": f"B{n}.pdf"})
                await server._enqueue_plan_index("p-b", "co-b", rec, source="upload")
            with patch.object(server, "PLAN_INDEX_BATCH", 1):
                await H.drain_index()
        self.go(body, env={"PLAN_INDEX_TURN_PAGES": "1"})
        ours = next(j for j in self.db[server.PLAN_INDEX_JOBS].docs if j["_id"] == self.fid)
        self.assertGreaterEqual(ours.get("turn_yields") or 0, 2, "the file did not give way; nothing is tested")
        self.assertEqual(self.reader.read.count(2), 1, "a failing page was paid for again in the same pass")
        self.assertEqual(ours["status"], "done")

    def test_a_first_reading_where_every_page_fails_is_a_failed_file(self):
        self.reader.broken = {1, 2, 3}

        async def body(c, counts):
            return None
        self.go(body)
        self.assertEqual(self.db[server.PLAN_INDEX_JOBS].docs[0]["status"], "failed")


class TheProcessDiesPartWay(_Reindex):

    def test_every_page_still_has_a_row(self):
        async def body(c, counts):
            await self.reindex(c)
            real = server._index_single_page

            async def stops_at_the_second(**kw):
                if kw["page_number"] == 2:
                    await asyncio.Event().wait()
                return await real(**kw)
            with patch.object(server, "PLAN_INDEX_BATCH", 1), \
                    patch.object(server, "_index_single_page", stops_at_the_second):
                asyncio.create_task(H.drain_index())
                for _ in range(20):
                    await H.settle()
                    if self.titles()[0] == "NEW 1":
                        break
                await H.die(self.db)
            during = self.titles()
            H.age_leases(self.db)
            self.reader.read = []
            await H.drain_index()
            return during
        during = self.go(body)
        self.assertEqual(during, ["NEW 1", "OLD 2", "OLD 3"])
        self.assertEqual(sorted(self.reader.read), [2, 3], "a page already replaced was paid for again")
        self.assertEqual(self.titles(), ["NEW 1", "NEW 2", "NEW 3"])


if __name__ == "__main__":
    unittest.main()
