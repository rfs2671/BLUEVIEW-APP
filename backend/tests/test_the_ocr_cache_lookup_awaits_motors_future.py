"""THE OCR READ CACHE LOOKUP RAISED TypeError ON EVERY READ IN PRODUCTION (2026-12-20).

Prod log, during a real plan pass:
    OCR read cache off for 120 s: lookup: TypeError('A coroutine object is required')
lookup() passed motor's find_one(...) straight to asyncio.run_coroutine_threadsafe.
motor 3.3.1 (motor/metaprogramming.py asynchronize -> motor/frameworks/asyncio
get_future = loop.create_future) returns an asyncio Future, NOT a coroutine, so
run_coroutine_threadsafe raised. The earlier tests used an `async def find_one`
fake (a coroutine) and, with no loop, the asyncio.run path, so they passed.

This fake's find_one returns a Future created on the store's loop, like motor, and
lookup runs from a worker thread while the loop runs in another thread, like prod.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_ocr_cache as C  # noqa: E402


class _MotorLikeCollection:
    def __init__(self, docs, loop):
        self.docs, self.loop = docs, loop

    def find_one(self, flt=None, *a, **k):          # plain def returning a Future, as motor does
        fut = self.loop.create_future()
        fut.set_result(self.docs.get(flt["_id"]))
        return fut

    async def insert_many(self, docs, ordered=False):
        for d in docs:
            self.docs[d["_id"]] = d

    async def create_index(self, *a, **k):
        return "ocr_read_ttl"


class _MotorLikeDB:
    def __init__(self, docs, loop):
        self.col = _MotorLikeCollection(docs, loop)

    def __getitem__(self, name):
        return self.col


class TheLookupAwaitsMotorsFuture(unittest.TestCase):
    def setUp(self):
        self.loop = asyncio.new_event_loop()
        self.t = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.t.start()
        self.docs = {}
        C.set_store(_MotorLikeDB(self.docs, self.loop), self.loop)
        C._indexed.clear()

    def tearDown(self):
        C.set_store(None)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.t.join(5)
        self.loop.close()

    def test_the_fake_returns_a_future_not_a_coroutine(self):
        async def probe():
            r = self.col().find_one({"_id": "x"})
            return asyncio.isfuture(r), asyncio.iscoroutine(r)
        self.assertEqual(asyncio.run_coroutine_threadsafe(probe(), self.loop).result(5), (True, False))

    def col(self):
        return C._store_override[0]["c"]

    def test_motors_find_one_returns_a_future(self):
        try:
            from motor.motor_asyncio import AsyncIOMotorClient
        except ImportError:
            self.skipTest("motor not installed")

        async def probe():
            client = AsyncIOMotorClient("mongodb://127.0.0.1:1", serverSelectionTimeoutMS=1)
            r = client["d"]["c"].find_one({"_id": "x"})
            out = (asyncio.isfuture(r), asyncio.iscoroutine(r))
            try:
                await r
            except Exception:
                pass                                # nothing listens there
            client.close()
            return out
        self.assertEqual(asyncio.run_coroutine_threadsafe(probe(), self.loop).result(20), (True, False))

    def test_a_hit_comes_back_and_the_cache_does_not_switch_off(self):
        raw = [([[1, 1], [9, 1], [9, 5], [1, 5]], "T1", 0.9)]
        calls = []

        def compute(b):
            calls.append(b)
            return raw
        first = C.read_through(b"tile bytes", compute, "p")        # a miss: reads, then stores
        self.assertTrue(C.flush())
        self.assertEqual(len(self.docs), 1)
        with self.assertNoLogs("lib.plan_ocr_cache", level=logging.WARNING):
            for _ in range(C.FAIL_LIMIT + 2):                      # enough to trip the backoff
                self.assertEqual(C.read_through(b"tile bytes", compute, "p"), first)
        self.assertEqual(len(calls), 1, "a stored read must not reach the engine again")
        self.assertEqual(C.lookup(b"tile bytes", "p"), first)      # lookup itself raises on a bad store

    def test_a_miss_is_none(self):
        self.assertIsNone(C.lookup(b"never stored", "p"))


if __name__ == "__main__":
    unittest.main()
