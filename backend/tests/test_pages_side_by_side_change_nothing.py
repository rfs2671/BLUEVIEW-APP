"""Pages are read in a window of three (when one is done the next begins) instead of in threes (2026-12-24).

THE SAME RESULT AND NOT ONE CALL MORE. Whole files are read through the real index code and the real page writer,
with a stand-in service that answers after random delays, fails, turns away (429), and a server that stops in
the middle. What is stored is compared with the same file read strictly one page after the other.
"""
from __future__ import annotations

import asyncio
import contextlib
import copy
import random
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server
from pymongo.errors import AutoReconnect

CO = "co-a"
#: fields that say when, not what
WHEN = {"_id", "indexed_at", "created_at", "updated_at", "at", "file_id", "project_id", "read_at", "id", "page_id", "chunk_id"}


class Service:
    """Answers per page: a delay, and how many times it says no before it answers."""

    def __init__(self, seed, *, no=0.0, away=0.0, slowest=6, one_by_one=False):
        self.r = random.Random(seed)
        self.no, self.away, self.slowest, self.one = no, away, slowest, one_by_one
        self.posts, self.now, self.most = [], 0, 0
        self.plan = {}

    def _for(self, page):
        if page not in self.plan:
            r = random.Random(f"{page}-{self.no}-{self.away}")
            self.plan[page] = [429 if r.random() < self.away else 500 if r.random() < self.no else 200 for _ in range(6)]
        return self.plan[page]

    def client(self, *a, **k):
        svc = self

        class _Http:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def post(self, url, json=None, **kw):
                import base64
                url64 = json["messages"][0]["content"][0]["image_url"]["url"].split(",")[1]
                page = base64.b64decode(url64).decode()
                svc.posts.append(page)
                svc.now += 1
                svc.most = max(svc.most, svc.now)
                try:
                    for _ in range(svc.r.randint(0, svc.slowest)):
                        await asyncio.sleep(0)
                    code = svc._for(page).pop(0) if svc._for(page) else 200
                finally:
                    svc.now -= 1

                class _R:
                    status_code = code
                    headers = {}
                    text = "no"

                    def json(self):
                        return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
                return _R()
        return _Http()


def rows_of(db, coll="document_page_index"):
    out = []
    for d in sorted(copy.deepcopy(db[coll].docs), key=lambda d: (d.get("page_number") or 0, str(d.get("text") or ""), str(d.get("chunk_index")))):
        out.append({k: v for k, v in d.items() if k not in WHEN and not isinstance(v, datetime)
                    and k not in ("page_jpeg_r2_key", "page_base_r2_key", "page_thumb_r2_key", "r2_key")})
    return out


async def read(service, pages, *, window=3, stop_after=None, limit=None, turn=None, other=False):
    """Read one file to its end (through restarts and passes). -> (db, the ways it ended)."""
    db, r2 = H.YieldingDB(), H.FakeR2()
    H.add_user(db, "a@t.test", CO)
    pid = H.add_project(db, CO)
    data = b"%PDF one set"
    fid = H.add_file(db, r2, pid, CO, data)
    ends = []
    env = {"PLAN_OPEN_WORKERS": "0", **({"PLAN_DAILY_PAGE_LIMIT": str(limit)} if limit else {}),
           **({"PLAN_INDEX_TURN_PAGES": str(turn)} if turn else {})}
    with contextlib.ExitStack() as st:
        for p in H.indexer_patches(service, r2, {data: pages}):
            st.enter_context(p)
        st.enter_context(patch.object(server, "db", db))
        st.enter_context(patch.object(server, "PLAN_INDEX_BATCH", window))
        st.enter_context(patch.dict("os.environ", env))
        if other:
            st.enter_context(patch.object(server, "_another_company_waits", lambda c: asyncio.sleep(0, True)))
        rec = await db.project_files.find_one({})
        await server._enqueue_plan_index(pid, CO, rec, source="upload")
        stops = list(stop_after or [])
        for _ in range(80):
            for j in db["plan_index_jobs"].docs:
                if not (limit and j.get("wait_reason")):
                    j["not_before"] = None
            job = await server._claim_plan_index_job("w")
            if not job:
                break
            task = asyncio.create_task(server._run_plan_index_job(job, "w"))
            if stops:
                want = len(service.posts) + stops.pop(0)
                while not task.done() and len(service.posts) < want:
                    await asyncio.sleep(0)
                if not task.done():
                    await H.die(db)
                    H.age_leases(db)
                    ends.append("died")
                    continue
            ends.append(await task)
            if ends[-1] in ("done", "failed"):
                break
    return db, ends, fid


def run(*a, **k):
    return asyncio.run(read(*a, **k))


class TheSameAsOneByOne(unittest.TestCase):

    def test_any_delays_give_the_same_pages_and_the_same_calls(self):
        most = []
        for seed in range(12):
            pages = random.Random(seed).randint(1, 14)
            with self.subTest(seed=seed, pages=pages):
                one, many = Service(seed), Service(seed + 100, slowest=random.Random(seed).choice((1, 8, 40)))
                a, ends_a, _ = run(one, pages, window=1)
                b, ends_b, _ = run(many, pages)
                self.assertEqual((ends_a, ends_b), (["done"], ["done"]))
                for coll in ("document_page_index", "document_page_chunks", "plan_records"):
                    self.assertEqual(rows_of(a, coll), rows_of(b, coll), coll)
                self.assertEqual(sorted(one.posts), sorted(many.posts), "not one paid call more, nor one less")
                self.assertEqual(len(a.document_page_index.docs), pages)
                self.assertLessEqual(many.most, 3)
                most.append(many.most)
        # over all of them: on a busy machine one set's short waits can end before its next page is drawn
        self.assertGreaterEqual(max(most), 2)

    def test_failures_and_being_turned_away(self):
        for seed in range(10):
            pages = random.Random(seed).randint(3, 12)
            with self.subTest(seed=seed, pages=pages):
                one, many = Service(seed, no=.2, away=.2), Service(seed + 50, no=.2, away=.2, slowest=20)
                a, ends_a, _ = run(one, pages, window=1)
                b, ends_b, _ = run(many, pages)
                self.assertEqual(ends_a[-1], ends_b[-1])
                self.assertEqual(rows_of(a), rows_of(b))
                self.assertEqual(sorted(one.posts), sorted(many.posts))
                for coll in (a, b):
                    self.assertTrue(all((d.get("read_tries") or 0) <= 3 for d in coll.document_page_index.docs))

    def test_a_server_that_stops_pays_nothing_twice_for_a_finished_page(self):
        for seed in range(10):
            r = random.Random(seed)
            pages = r.randint(4, 14)
            with self.subTest(seed=seed, pages=pages):
                svc = Service(seed, slowest=15)
                db, ends, _ = run(svc, pages, stop_after=[r.randint(1, pages), r.randint(1, 4)])
                self.assertEqual(ends[-1], "done")
                self.assertEqual(len([d for d in db.document_page_index.docs if d.get("page_complete")]), pages)
                self.assertLessEqual(len(svc.posts), pages + 3 * ends.count("died"), "only pages under way are asked again")
                clean, _e, _f = run(Service(1), pages, window=1)
                drop = ("read_tries",)
                self.assertEqual([{k: v for k, v in d.items() if k not in drop} for d in rows_of(db)],
                                 [{k: v for k, v in d.items() if k not in drop} for d in rows_of(clean)])


class TheDatabaseIsAwayForAMoment(unittest.TestCase):
    """Control on 521c5e60: the pages under way were cancelled, paid for again, and a slow one was lost for good."""

    def test_the_pages_under_way_are_finished_and_kept(self):
        for look in range(1, 5):
            with self.subTest(look=look):
                svc, seen = Service(look, slowest=60), [0]

                def find(coll):
                    ask = coll.find

                    def away(*a, **k):
                        if a and "$in" in str((a[0] or {}).get("page_number")):
                            seen[0] += 1
                            if seen[0] == look:
                                raise AutoReconnect("away for a moment")
                        return ask(*a, **k)
                    return away

                async def go():
                    db, ends = None, []
                    make = H.YieldingDB

                    def made():
                        d = make()
                        d["document_page_index"].find = find(d["document_page_index"])
                        return d
                    with patch.object(H, "YieldingDB", made):
                        db, ends, fid = await read(svc, 9)
                        return db, ends, fid
                db, ends, _fid = asyncio.run(go())
                self.assertEqual(ends, ["failed"])
                kept = [d for d in db.document_page_index.docs if d.get("page_complete")]
                self.assertEqual(len(kept), len(svc.posts), "every page that was paid for is kept")
                self.assertGreaterEqual(len(kept), 3)


class TheLimitsHold(unittest.TestCase):

    def test_the_daily_limit_is_met_and_not_passed(self):
        for limit in (1, 2, 3, 4, 7):
            with self.subTest(limit=limit):
                svc = Service(limit, slowest=9)
                db, ends, _ = run(svc, 9, limit=limit)
                self.assertEqual(ends, ["queued"])
                self.assertEqual(len(svc.posts), limit)
                done = [d for d in db.document_page_index.docs if d.get("page_complete")]
                self.assertEqual(len(done), limit)
                self.assertTrue(all(not d.get("read_tries") for d in db.document_page_index.docs if not d.get("page_complete")))

    def test_a_turn_ends_after_its_pages_and_comes_back(self):
        svc = Service(2, slowest=9)
        db, ends, _ = run(svc, 11, turn=4, other=True)
        self.assertEqual(ends, ["queued", "queued", "done"])
        self.assertEqual(len(svc.posts), 11)

    def test_when_turned_away_fewer_are_asked_at_once(self):
        svc = Service(4, away=1.0, slowest=9)
        _db, _ends, fid = run(svc, 12, stop_after=[400])
        row = next(d for d in _db["plan_page_times"].docs if d["_id"] == fid)
        self.assertEqual(row.get("side"), 1)

    def test_out_of_memory_ends_the_file_after_the_others_finished(self):
        svc = Service(5, slowest=25)
        real = server._index_single_page

        async def page(**kw):
            if kw["page_number"] == 2:
                raise MemoryError()
            await real(**kw)
        with patch.object(server, "_index_single_page", page):
            db, ends, _ = run(svc, 3)
        self.assertEqual(ends[0], "failed")
        self.assertEqual({d["page_number"] for d in db.document_page_index.docs if d.get("page_complete")}, {1, 3},
                         "the pages already paid for are kept")


if __name__ == "__main__":
    unittest.main()
