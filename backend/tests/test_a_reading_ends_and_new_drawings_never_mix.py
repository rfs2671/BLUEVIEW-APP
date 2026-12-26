"""Plan readings: every job ends having paid at most three times a page, a
death part way pays nothing again, a new version of a drawing never shows
beside the old one, one hung reading stops nobody else, and a second tap or a
file waiting for tomorrow holds nothing up."""
from __future__ import annotations

import asyncio
import base64
import copy
import os
import random
import sys
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H  # noqa: E402
from plan_run_harness import server  # noqa: E402
from test_plan_runs_queue import _Passes  # noqa: E402

from lib import plan_extract  # noqa: E402


class Reader:
    """What the model says of a page; every call is paid for."""

    def __init__(self):
        self.says, self.broken, self.unidentified, self.read = "OLD", set(), set(), []
        self.before = None

    async def __call__(self, *, image_b64, vlm_call, **kw):
        n = int(base64.b64decode(image_b64).decode().split("-")[1])
        if self.before:
            await self.before(n)
        self.read.append((self.says, n))
        if n in self.broken:
            raise TimeoutError()
        await vlm_call(image_b64, "x", 16)
        fields, flags = copy.deepcopy(plan_extract.EMPTY_FIELDS), {}
        if n in self.unidentified:
            flags = {"title_block": ["call_failed:ReadTimeout:x"]}
        else:
            fields["sheet_title"] = f"{self.says} {n}"
            fields["sheet_number"] = f"A-{100 + n}.00"
        return {"fields": fields, "flags": flags, "number_flags": [], "raw_vlm": {}, "vlm_calls": 1}


class World:
    def __init__(self, db, r2, paid, reader):
        self.db, self.r2, self.paid, self.reader = db, r2, paid, reader
        self.cos = {}

    def company(self, co, data):
        H.add_user(self.db, f"{co}@t.test", co)
        pid = H.add_project(self.db, co)
        self.cos[co] = (pid, H.add_file(self.db, self.r2, pid, co, data))
        return self.cos[co]

    def file(self, fid):
        return next(d for d in self.db.project_files.docs if str(d["_id"]) == fid)

    def rows(self, fid):
        return sorted((r for r in self.db["document_page_index"].docs if r["file_id"] == fid),
                      key=lambda r: r["page_number"])

    def job(self, fid):
        return next(j for j in self.db[server.PLAN_INDEX_JOBS].docs if j["_id"] == fid)

    async def index(self, co, fid=None, source="upload", resume=True):
        pid, own = self.cos[co]
        await server._enqueue_plan_index(pid, co, dict(self.file(fid or own)), source=source, resume=resume)

    async def new_version(self, co, data, says="NEW"):
        _pid, fid = self.cos[co]
        rec = self.file(fid)
        rec["r2_key"] = rec["r2_key"] + "-" + says
        rec["content_changed_at"] = datetime.now(timezone.utc)
        self.r2.objects[rec["r2_key"]] = data
        self.reader.says = says
        await self.index(co, source="dropbox_sync")

    def due(self):
        """Time passes: whatever was put off is due now."""
        for j in self.db[server.PLAN_INDEX_JOBS].docs:
            j["not_before"] = None

    async def until_idle(self, limit=200):
        for _ in range(limit):
            self.due()
            if not await H.drain_index(limit=1):
                return
        raise AssertionError("the index queue never ran dry")


@contextmanager
def world(pages, env=None):
    H.forget_memory()
    db, r2, paid, reader = H.YieldingDB(), H.FakeR2(), H.PaidCalls(), Reader()
    patches = H.indexer_patches(paid, r2, pages) + [
        patch.object(plan_extract, "extract_page", reader),
        patch.object(server, "_plan_index_ready", lambda: (True, "")),
        patch.object(server, "db", db),
        patch.dict(os.environ, {"PLAN_DAILY_PAGE_LIMIT": "0", **(env or {})}),
    ]
    for p in patches:
        p.start()
    try:
        yield World(db, r2, paid, reader)
    finally:
        for p in reversed(patches):
            p.stop()


def play(body, pages, env=None):
    with world(pages, env) as w:
        async def main():
            try:
                await body(w)
            finally:
                await H.die(w.db)
        asyncio.run(main())


async def killed(coro):
    try:
        await coro
    except asyncio.CancelledError:
        return True
    return False


async def one_job():
    job = await server._claim_plan_index_job("w1")
    return await server._run_plan_index_job(job, "w1")


class EveryJobEndsAndPaysAtMostThreeTimesAPage(unittest.TestCase):

    def check(self, w, pages_of):
        counted = {}
        for says, n in w.reader.read:
            counted[(says, n)] = counted.get((says, n), 0) + 1
        total = sum(counted.values())
        self.assertLessEqual(total, 3 * sum(pages_of))
        for fid in [f for _p, f in w.cos.values()]:
            self.assertIn(w.job(fid)["status"], ("done", "failed"), w.job(fid))

    def test_pages_the_model_cannot_identify_do_not_go_round_again(self):
        for unidentified, turn in (({1, 2, 3}, "3"), ({1}, "3"), (set(range(1, 31)), "")):
            async def body(w, unidentified=unidentified):
                for co in ("co-a", "co-b"):
                    w.company(co, co.encode())
                    await w.index(co)
                w.reader.unidentified = unidentified
                await w.until_idle()
                self.check(w, [40, 40])
                self.assertLessEqual(len(w.reader.read), 2 * 40 * 3)
            play(body, {b"co-a": 40, b"co-b": 40}, {"PLAN_INDEX_TURN_PAGES": turn})

    def test_any_mix_of_failures_turns_and_restarts(self):
        for seed in range(12):
            rnd = random.Random(seed)
            pages = [rnd.randint(1, 9), rnd.randint(1, 9)]

            async def body(w, rnd=rnd, pages=pages):
                for co in ("co-a", "co-b"):
                    w.company(co, co.encode())
                    await w.index(co)
                every = range(1, 10)
                w.reader.broken = {n for n in every if rnd.random() < 0.3}
                w.reader.unidentified = {n for n in every if rnd.random() < 0.3}
                deaths = rnd.randint(0, 2)

                async def die_sometimes(n):
                    nonlocal deaths
                    if deaths and rnd.random() < 0.15:
                        deaths -= 1
                        raise asyncio.CancelledError()
                w.reader.before = die_sometimes
                for _ in range(80):
                    w.due()
                    H.age_leases(w.db)
                    try:
                        if not await H.drain_index(limit=1):
                            break
                    except asyncio.CancelledError:
                        pass
                self.check(w, pages)
            play(body, {b"co-a": pages[0], b"co-b": pages[1]}, {"PLAN_INDEX_TURN_PAGES": "2"})


class ADeathInTheCopyOfAnIdenticalFile(unittest.TestCase):

    def test_no_page_is_done_without_its_records_and_nothing_is_paid_again(self):
        async def body(w):
            pid, fid = w.company("co-a", b"same")
            await w.index("co-a")
            await w.until_idle()
            for n in (1, 2, 3):
                w.db[server.PLAN_RECORDS].docs.append(
                    {"_id": f"r{n}", "file_id": fid, "page_number": n, "record_type": "tag"})
            second = H.add_file(w.db, w.r2, pid, "co-a", b"same", name="AR copy.pdf")
            records = w.db[server.PLAN_RECORDS]
            real = records.insert_many

            async def die(*a, **k):
                raise asyncio.CancelledError()
            records.insert_many = die
            await w.index("co-a", second)
            self.assertTrue(await killed(one_job()))
            self.assertFalse([r for r in w.rows(second) if r.get("page_complete")])
            records.insert_many = real
            H.age_leases(w.db)
            before = len(w.paid.posts)
            await w.until_idle()
            self.assertEqual(len(w.paid.posts), before)
            self.assertEqual([r.get("page_complete") for r in w.rows(second)], [True] * 3)
            self.assertEqual(len([r for r in records.docs if r["file_id"] == second]), 3)
        play(body, {b"same": 3})


def titles(w, fid):
    return [r.get("sheet_title") for r in w.rows(fid)]


OLD6 = [f"OLD {n}" for n in range(1, 7)]
NEW6 = [f"NEW {n}" for n in range(1, 7)]


class NewAndOldDrawingsNeverMix(unittest.TestCase):

    async def first(self, w):
        _pid, fid = w.company("co-a", b"v1")
        await w.index("co-a")
        await w.until_idle()
        self.assertEqual(titles(w, fid), OLD6)
        return fid

    def test_over_days_under_the_daily_limit(self):
        async def body(w):
            fid = await self.first(w)
            w.db["plan_page_usage"].docs.clear()
            os.environ["PLAN_DAILY_PAGE_LIMIT"] = "3"
            await w.new_version("co-a", b"v2")
            await H.drain_index()
            self.assertEqual(titles(w, fid), OLD6)
            state = server.drawing_files.read_state(w.file(fid), w.job(fid), 6)
            self.assertIn("A newer version of AR.pdf is being read. The numbers still use the version of",
                          state["label"])
            self.assertIn("after midnight", state["next_step"])
            w.db["plan_page_usage"].docs.clear()
            w.due()
            await H.drain_index()
            self.assertEqual(titles(w, fid), NEW6)
            self.assertNotIn("next_hash", w.file(fid))
            self.assertEqual(w.file(fid)["read_hash"], w.rows(fid)[0]["file_hash"])
        play(body, {b"v1": 6, b"v2": 6}, {"PLAN_DAILY_PAGE_LIMIT": "100"})

    def test_a_page_that_fails_is_named_and_the_old_one_of_it_is_not_counted(self):
        async def body(w):
            fid = await self.first(w)
            w.reader.broken = {2}
            await w.new_version("co-a", b"v2")
            await H.drain_index()
            self.assertEqual(titles(w, fid), OLD6, "switched before page 2 had used up its tries")
            await w.until_idle()
            self.assertEqual([t for t in titles(w, fid) if t], [t for t in NEW6 if t != "NEW 2"])
            self.assertEqual(sum(1 for r in w.reader.read if r == ("NEW", 2)), 3)
            self.assertEqual(w.job(fid)["status"], "done")
        play(body, {b"v1": 6, b"v2": 6})

    def test_rows_with_no_hash_from_before(self):
        async def body(w):
            fid = await self.first(w)
            for r in w.rows(fid):
                r.pop("file_hash", None)
            for r in w.db["document_page_index"].docs:
                r.pop("file_hash", None)
                r.pop("tries_hash", None)
                r.pop("read_tries", None)
            for name in ("read_hash", "read_at", "read_version_at", "read_r2_key"):
                w.file(fid).pop(name, None)
            os.environ["PLAN_DAILY_PAGE_LIMIT"] = "9"
            w.db["plan_page_usage"].docs.clear()
            w.db["plan_page_usage"].docs.clear()
            os.environ["PLAN_DAILY_PAGE_LIMIT"] = "3"
            await w.new_version("co-a", b"v2")
            await H.drain_index()
            self.assertEqual(titles(w, fid), OLD6)
            os.environ["PLAN_DAILY_PAGE_LIMIT"] = "0"
            await w.until_idle()
            self.assertEqual(titles(w, fid), NEW6)
        play(body, {b"v1": 6, b"v2": 6})

    def test_the_switch_waits_for_a_reading_and_survives_a_death(self):
        async def body(w):
            fid = await self.first(w)
            pid = w.cos["co-a"][0]
            w.db["plan_run_queue"].docs.append(
                {"_id": f"read:{pid}", "kind": "read", "project_id": pid, "status": "running"})
            await w.new_version("co-a", b"v2")
            await H.drain_index()
            self.assertEqual(titles(w, fid), OLD6, "switched under a running reading")
            w.db["plan_run_queue"].docs.clear()
            # dies after the old pages are gone, before the new ones are moved
            pages = w.db["document_page_index"]
            real = pages.update_one

            async def die(flt, update, *a, **k):
                if (update.get("$set") or {}).get("file_id") == fid:
                    raise asyncio.CancelledError()
                return await real(flt, update, *a, **k)
            pages.update_one = die
            w.due()
            self.assertTrue(await killed(one_job()))
            self.assertIn("switching", w.file(fid))
            pages.update_one = real
            paid = len(w.paid.posts)
            await server._live_plan_file_ids(pid)          # any read of the pages
            self.assertEqual(titles(w, fid), NEW6)
            self.assertNotIn("switching", w.file(fid))
            H.age_leases(w.db)
            await w.until_idle()
            self.assertEqual(len(w.paid.posts), paid)
            self.assertEqual(titles(w, fid), NEW6)
        play(body, {b"v1": 6, b"v2": 6})


class OneHungReadingStopsNobodyElse(unittest.TestCase):

    def test_it_is_stopped_alerted_and_said_and_the_next_company_starts(self):
        async def body(w):
            for co in ("co-a", "co-b"):
                w.company(co, co.encode())
            for co in w.cos:
                await w.index(co)
            await w.until_idle()
            passes, client = _Passes(), H.Client()
            with patch.object(server, "_plan_glyph_pass", passes), \
                    patch.dict(os.environ, {"PLAN_RUN_TIME_LIMIT_SECONDS": "0.2"}):
                for co, (pid, _f) in w.cos.items():
                    r = await client.request(f"{co}@t.test", "POST", f"/api/projects/{pid}/plan-glyphs/run")
                    self.assertEqual(r.status_code, 200, r.text)
                    await H.settle()
                await asyncio.sleep(0.3)
                for _ in range(5):
                    await H.tick()
                first, second = [w.cos[c][0] for c in ("co-a", "co-b")]
                jobs = {d["project_id"]: d for d in w.db["plan_run_queue"].docs}
                self.assertEqual(jobs[first]["status"], "failed")
                self.assertIn(second, passes.started)
                self.assertTrue(w.db["plan_alerts"].docs)
                r = await client.request("co-a@t.test", "GET", f"/api/projects/{first}/plan-glyphs/status")
                self.assertIn("was stopped", str(r.json()["last_result"].get("error")))
        play(body, {b"co-a": 1, b"co-b": 1})


class NothingIsPaidOrHeldTwice(unittest.TestCase):

    def test_a_second_tap_on_reindex_changes_nothing(self):
        async def body(w):
            pid, fid = w.company("co-a", b"a")
            await w.index("co-a")
            await w.until_idle()
            client, url = H.Client(), f"/api/projects/{pid}/reindex-document"
            before = len(w.paid.posts)
            await client.request("co-a@t.test", "POST", url, json={"file_id": fid})
            tapped = []

            async def tap(n):
                if n == 7 and not tapped:
                    tapped.append(await client.request("co-a@t.test", "POST", url, json={"file_id": fid}))
            w.reader.before = tap
            await w.until_idle()
            self.assertEqual(tapped[0].json()["status"], "already_running")
            self.assertEqual(len(w.paid.posts) - before, 9)
        play(body, {b"a": 9})

    def test_a_new_version_waiting_for_tomorrow_holds_no_reading(self):
        async def body(w):
            pid, fid = w.company("co-a", b"v1")
            await w.index("co-a")
            await w.until_idle()
            w.db["plan_page_usage"].docs.clear()
            os.environ["PLAN_DAILY_PAGE_LIMIT"] = "3"
            await w.new_version("co-a", b"v2")
            await H.drain_index()
            self.assertEqual(await server._reindex_in_flight(pid), [])
        play(body, {b"v1": 6, b"v2": 6}, {"PLAN_DAILY_PAGE_LIMIT": "100"})

    def test_a_first_reading_waiting_for_tomorrow_says_so_and_when(self):
        async def body(w):
            pid, _fid = w.company("co-a", b"v1")
            await w.index("co-a")
            await H.drain_index()
            client = H.Client()
            r = await client.request("co-a@t.test", "POST", f"/api/projects/{pid}/plan-glyphs/run")
            self.assertEqual(r.status_code, 409, r.text)
            said = r.json()["detail"]["reason"]
            self.assertIn("daily page limit", said)
            self.assertIn("after midnight (New York time) on ", said)
        play(body, {b"v1": 6}, {"PLAN_DAILY_PAGE_LIMIT": "3"})

    def test_the_waiting_time_is_not_made_from_another_company(self):
        async def body(w):
            for pid, took in (("p-other", 7.0), ("p-mine", 100.0)):
                w.db[server.GLYPH_PASS_RUNS].docs.append(
                    {"_id": pid, "project_id": pid, "result": "ok", "duration_s": took})
            ahead = lambda pid, co: {"kind": "read", "project_id": pid, "company_id": co}
            line = {"running": [], "before": [ahead("p-other", "co-b")]}
            self.assertEqual(await server._run_wait_estimate(line, "co-a"), server.RUN_GENERAL_SECONDS)
            line = {"running": [], "before": [ahead("p-mine", "co-a")]}
            self.assertEqual(await server._run_wait_estimate(line, "co-a"), 100)
        play(body, {})

    def test_outlined_titles_are_read_once_per_file_not_per_turn(self):
        async def body(w):
            asked = []

            def read_file(path, ctx, pages):
                asked.extend(pages)
                return {}
            for turn in range(3):
                await server._outlined_once(read_file, "x", {}, ("f", "h"), [1, 2, 3, 4])
            self.assertEqual(asked, [1, 2, 3, 4])
        play(body, {})



def one_page_call(w, pid, co, fid, page=1):
    return server._index_single_page(
        project_id=pid, company_id=co, file_id=fid, file_name="AR.pdf", file_hash="h",
        page_number=page, discipline="architectural", page_text="", page_image_bytes=b"jpeg-1")


class TwoProcessesCannotBothTakeTheLastOne(unittest.TestCase):
    """During a deploy two server processes overlap."""

    def test_one_page_left_admits_exactly_one_worker(self):
        async def body(w):
            for name in ("a.pdf", "b.pdf"):
                pid, fid = w.cos.get("co-a") or w.company("co-a", b"a")
                if name == "b.pdf":
                    fid = H.add_file(w.db, w.r2, pid, "co-a", b"b", name=name)
                await w.index("co-a", fid)
            jobs = [await server._claim_plan_index_job(n) for n in ("w1", "w2")]
            with patch.object(server, "_PDF_INDEX_FILE_SEMAPHORE", asyncio.Semaphore(2)), \
                    patch.object(server, "_PLAN_PAGE_PREP_SEMAPHORE", asyncio.Semaphore(2)):
                await asyncio.gather(*[server._run_plan_index_job(j, n) for j, n in zip(jobs, ("w1", "w2"))])
            self.assertEqual(len(w.paid.posts), 1)
            self.assertEqual(sum(d["pages"] for d in w.db["plan_page_usage"].docs), 1)
            self.assertEqual(sorted(j.get("wait_reason") is not None
                                    for j in w.db[server.PLAN_INDEX_JOBS].docs), [False, True])
        play(body, {b"a": 1, b"b": 1}, {"PLAN_DAILY_PAGE_LIMIT": "1"})

    def test_one_try_left_admits_exactly_one_worker(self):
        async def body(w):
            pid, fid = w.company("co-a", b"a")
            w.reader.unidentified = {1}
            await one_page_call(w, pid, "co-a", fid)
            await one_page_call(w, pid, "co-a", fid)
            before = len(w.paid.posts)
            await asyncio.gather(one_page_call(w, pid, "co-a", fid), one_page_call(w, pid, "co-a", fid))
            self.assertEqual(len(w.paid.posts) - before, 1)
        play(body, {b"a": 1})

    def test_a_call_that_never_went_out_gives_the_page_back(self):
        async def body(w):
            pid, fid = w.company("co-a", b"a")

            class Down:
                def __init__(self, *a, **k):
                    pass

                async def __aenter__(self):
                    return self

                async def __aexit__(self, *a):
                    return False

                async def post(self, *a, **k):
                    raise httpx.ConnectError("no route")
            with patch.object(server, "ServerHttpClient", Down):
                await server._index_page_or_mark(
                    lambda n: one_page_call(w, pid, "co-a", fid), 1, None,
                    {"project_id": pid, "file_id": fid, "file_hash": "h", "page_number": 1})
            self.assertEqual(sum(d["pages"] for d in w.db["plan_page_usage"].docs), 0)
        play(body, {b"a": 1}, {"PLAN_DAILY_PAGE_LIMIT": "5"})

if __name__ == "__main__":
    unittest.main()
