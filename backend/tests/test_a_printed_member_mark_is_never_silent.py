"""A structural mark printed on the plan with no member of its own is an unread member (lib.plan_member_marks)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone


PPI = 1.125


def _marks():
    from lib import plan_member_marks as M
    return M


def box(x, y, w=20, h=20):
    return {"element": "column", "polygon": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]}


def mark(text, x, y):
    return {"text": text, "x": x, "y": y}


def test_a_leading_zero_and_a_missing_hyphen_are_the_same_mark():
    from lib import plan_member_marks as M
    assert M.parse_mark("CB-08") == M.parse_mark("cb 8") == ("CB", "CB-8")
    assert M.parse_mark("S-203.00") is None and M.parse_mark("12") is None and M.parse_mark("NOTE") is None


def test_a_mark_with_no_member_is_named_when_its_family_is_shown_to_be_members():
    from lib import plan_member_marks as M
    got = M.census([mark("CB-7", 110, 95), mark("CB-08", 600, 600), mark("PH-1", 900, 900)], [box(100, 100)], PPI)
    assert [f["mark"] for f in got["tied"]] == ["CB-7"] and [f["mark"] for f in got["untied"]] == ["CB-8"]
    assert got["printed"] == 2          # no member and no schedule has a PH: it is not a member family


def test_a_scheduled_family_counts_with_nothing_tied():
    from lib import plan_member_marks as M
    got = M.census([mark("B-3", 600, 600)], [], PPI, scheduled=["B-1", "B-2"])
    assert [f["mark"] for f in got["untied"]] == ["B-3"]


def test_one_member_answers_one_mark():
    from lib import plan_member_marks as M
    got = M.census([mark("C-1", 95, 100), mark("C-2", 135, 100)], [box(100, 100)], PPI)
    assert len(got["tied"]) == 1 and len(got["untied"]) == 1


def test_the_read_names_an_untied_mark_from_the_plan_s_own_text():
    from lib import plan_structural_concrete as SC
    els = [dict(box(100, 100), element="beam")]
    page = type("P", (), {"words": [("CB-7", 110, 95), ("CB-08", 600, 600)]})()
    assert SC._untied_marks(page, els, PPI) == [{"mark": "CB-8", "kind": "beam", "at": [600.0, 600.0]}]
    assert SC._untied_marks(type("Q", (), {"words": []})(), els, PPI) == []


def test_outlined_marks_are_cross_checked_after_and_the_pair_at_an_untied_one_is_an_obstacle(monkeypatch):
    from lib import plan_member_marks as M2, plan_structural_concrete as SC
    monkeypatch.setattr(M2, "read_outlined", lambda page, viewport, read=None: [{"text": "CB-7", "x": 110, "y": 95},
                                                                                {"text": "CB-08", "x": 600, "y": 620}])
    monkeypatch.setattr(SC, "_chains", lambda pieces: [{"a": (500, 600), "b": (800, 600)}, {"a": (500, 612), "b": (800, 612)}])
    monkeypatch.setattr(SC, "_dash_pieces", lambda page: [])
    monkeypatch.setattr(SC, "_ink", lambda page: {"segs": []})
    pair = {"s_sheet": {"page_id": "p", "sheet_number": "S-203.00"}, "marks_checked": False, "ppi": PPI,
            "viewport": [0, 0, 1000, 1000], "areas": [],
            "members": [["beam", [[100, 100], [120, 100], [120, 120], [100, 120]]]]}
    got, more = M2.cross_check([pair], [{"page_id": "p"}], lambda row: object())
    assert more and got[0]["marks_checked"] and [m["mark"] for m in got[0]["untied_marks"]] == ["CB-8"]
    assert got[0]["untied_marks"][0]["kind"] == "beam" and got[0]["areas"][0]["box"] == [500, 600, 800, 612]
    monkeypatch.setattr(M2, "read_outlined", lambda page, viewport, read=None: None)          # no engine: nothing claimed
    got, more = M2.cross_check([pair], [{"page_id": "p"}], lambda row: object())
    assert not more and got[0]["marks_checked"] is False


def test_schedule_marks_feed_the_census():
    from lib import plan_member_marks as M2
    pages = [{"extraction": {"schedules": [{"rows": [["B-1 12x24", ""], ["NOTE", "B-2"]]}]}}]
    assert M2.scheduled_marks(pages) == ["B-1", "B-2"]


def test_a_read_cut_short_of_the_same_lettering_is_one_mark():
    from lib import plan_member_marks as M
    got = M.census([mark("SW-1", 95, 112), mark("SW-1B", 94, 108)], [box(100, 100)], PPI)
    assert [f["mark"] for f in got["tied"]] == ["SW-1B"] and got["untied"] == []


# ── the switch, the worker, and writing the list twice ──────────────────────

def _server():
    import os
    os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
    os.environ.setdefault("DB_NAME", "smoke_test")
    os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
    os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")
    import server
    return server


def _db():
    from pymongo.errors import DuplicateKeyError
    from tests.async_fake_mongo import AsyncFakeCollection, AsyncFakeDB

    class Unique(AsyncFakeCollection):
        async def insert_one(self, doc, **kw):
            if any(d.get("_id") == doc.get("_id") for d in self.docs):
                raise DuplicateKeyError("dup")
            return await super().insert_one(doc, **kw)

    db = AsyncFakeDB()
    db._c["review_queue"] = Unique("review_queue")
    return db


def _first_write(server, C):
    """The pass's first write: the list stored and its flags queued, the sheet's marks not yet read."""
    from tests import test_clash_pairs_runs_sensitivity as P

    def again(skips):
        return C.check_gated(P.srows(s_max=0.5), P.plumbing(), P.pages(), skips=skips)

    skips = [{"marks_checked": False}]
    res = again([])
    rows = C.pass_rows(res, project_id="proj1", company_id="co_a", now=datetime(2026, 12, 23, tzinfo=timezone.utc))

    async def go():
        await server._write_clash_rows("proj1", rows, company_id="co_a")
        await server._queue_clash_flags("co_a", "proj1", res["flags"])
    return res, rows, skips, again, go


def _second(server, res, rows, skips, again):
    return server._plan_mark_cross_check("proj1", "co_a", skips, [], {}, again, res, rows[-1]["computed_at"])


def test_the_switch_is_off_by_default_and_nothing_is_read(monkeypatch):
    M = _marks()
    server, db = _server(), _db()
    from lib import plan_clash as C
    monkeypatch.delenv("PLAN_MARK_CROSS_CHECK", raising=False)
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(M, "cross_check_in_worker", lambda *a, **k: (_ for _ in ()).throw(AssertionError("read")))
    res, rows, skips, again, go = _first_write(server, C)

    async def run():
        await go()
        assert await _second(server, res, rows, skips, again) is None
    asyncio.run(run())
    assert not M.enabled()


def _switched_on(monkeypatch, server, db):
    M = _marks()

    async def worker(skips, pages, open_page, reads, **kw):
        return [dict(s, marks_checked=True) for s in skips], True
    monkeypatch.setenv("PLAN_MARK_CROSS_CHECK", "1")
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(M, "cross_check_in_worker", worker)


def test_the_second_write_loses_nothing_a_person_did_and_queues_no_flag_twice(monkeypatch):
    server, db = _server(), _db()
    from lib import plan_clash as C
    _switched_on(monkeypatch, server, db)
    res, rows, skips, again, go = _first_write(server, C)

    async def run():
        await go()
        queued = await db.review_queue.find({}).to_list(None)
        assert queued
        await db.review_queue.update_one({"_id": queued[0]["_id"]}, {"$set": {"status": "approved", "explanation": "real"}})
        before = await db.review_queue.find({}).to_list(None)
        got = await _second(server, res, rows, skips, again)
        assert got and got["written"]
        assert await db.review_queue.find({}).to_list(None) == before           # the decision kept, no flag queued twice
    asyncio.run(run())


def test_the_second_write_never_covers_a_newer_pass(monkeypatch):
    server, db = _server(), _db()
    from lib import plan_clash as C
    _switched_on(monkeypatch, server, db)
    res, rows, skips, again, go = _first_write(server, C)

    async def run():
        await go()
        await db[C.COLLECTION].update_one({"record_type": "clash_summary"}, {"$set": {"computed_at": "2026-12-24T00:00:00+00:00"}})
        assert await _second(server, res, rows, skips, again) is None
    asyncio.run(run())


def _fake_job(path, page_number, cache_dir, pr, scheduled, words=None):
    _fake_job.calls.append((page_number, words is None))
    return dict(pr, marks_checked=True), words or [{"text": "CB-1", "x": 1.0, "y": 2.0}]


def test_one_niced_worker_reads_sheet_by_sheet_and_a_sheet_is_read_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from tests.async_fake_mongo import AsyncFakeDB
    M = _marks()
    from lib import plan_set_health as H
    pool = M.worker_pool()
    assert pool._max_workers == 1 and pool._initializer is H._lower_priority and pool._mp_context.get_start_method() == "spawn"
    pool.shutdown()

    f = tmp_path / "s.pdf"
    f.write_bytes(b"sheet content")

    class Page:
        def __init__(self, n):
            self.path, self.page_number, self._cache_dir = str(f), n, None

        def close(self):
            pass

    pages = [{"page_id": "a", "page_number": 1}, {"page_id": "b", "page_number": 2}]
    skips = [{"s_sheet": {"page_id": p["page_id"]}, "marks_checked": False, "ppi": 1.0, "viewport": [0, 0, 1, 1]} for p in pages]
    from tests.async_fake_mongo import AsyncFakeCollection

    class Upserting(AsyncFakeCollection):                  # the fake ignores upsert; Mongo does not
        async def update_one(self, flt, update, upsert=False, **kw):
            if upsert and not await self.find_one(flt):
                await self.insert_one(dict(flt))
            return await super().update_one(flt, update)

    db = AsyncFakeDB()
    db._c[M.READS] = Upserting(M.READS)
    _fake_job.calls = []

    async def run():
        for _ in range(2):
            got, changed = await M.cross_check_in_worker(skips, pages, lambda row: Page(row["page_number"]), db[M.READS],
                                                         make_pool=lambda: ThreadPoolExecutor(1), job=_fake_job)
            assert changed and all(p["marks_checked"] for p in got)
    asyncio.run(run())
    assert _fake_job.calls == [(1, True), (2, True), (1, False), (2, False)]
