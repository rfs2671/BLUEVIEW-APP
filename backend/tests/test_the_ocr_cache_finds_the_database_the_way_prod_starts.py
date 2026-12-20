"""THE OCR READ CACHE WAS OFF IN PRODUCTION AND SAID NOTHING (2026-12-20).

plan_ocr_cache found the database with sys.modules.get("server"). Production starts
`uvicorn backend.server:app`, so the app module is "backend.server" and "server" is
not in sys.modules: no store, no log, plan_ocr_reads stayed at 0 while Baily's sweep
ran its OCR in full. The app now registers its own database and running loop in
startup_event, and the cache says once, at INFO, whether it is on and why.

WRITTEN TO FAIL ON main (#1119): "server" is removed from sys.modules and the app
is present only as "backend.server", as under uvicorn; the cache must still find
the store after the startup handler has run.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("QWEN_API_KEY", "")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import server  # noqa: E402
from lib import plan_ocr_cache as C  # noqa: E402
from tests.async_fake_mongo import AsyncFakeDB  # noqa: E402


class TheCacheFindsTheDatabaseAsProdStarts(unittest.TestCase):
    def setUp(self):
        self._saved = {k: sys.modules.get(k) for k in ("server", "backend.server")}
        sys.modules.pop("server", None)
        sys.modules["backend.server"] = server          # uvicorn backend.server:app
        self._db, server.db = server.db, AsyncFakeDB()
        C.set_store(None)
        C._registered = None

    def tearDown(self):
        server.db = self._db
        for k, v in self._saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        C._registered = None
        C._status_logged = False

    def test_startup_gives_the_cache_the_app_database(self):
        async def go():
            try:
                await server.startup_event()
            except Exception:
                pass                                    # the rest of startup needs a real database
            return C._db_and_loop()
        db, loop = asyncio.run(go())
        self.assertIs(db, server.db, "the cache found no store when the app is 'backend.server'")
        self.assertIsNotNone(loop)

    def test_without_startup_the_cache_says_it_is_off_and_why(self):
        C._status_logged = False
        with self.assertLogs("lib.plan_ocr_cache", level=logging.INFO) as cm:
            C.read_through(b"", lambda b: [])
            C.read_through(b"x", lambda b: [])
        text = "\n".join(cm.output)
        self.assertEqual(text.count("OCR read cache off: no database registered"), 1, text)

    def test_the_switch_is_named_in_the_log(self):
        C._status_logged = False
        os.environ["PLAN_OCR_CACHE"] = "0"
        try:
            with self.assertLogs("lib.plan_ocr_cache", level=logging.INFO) as cm:
                C.read_through(b"x", lambda b: [])
        finally:
            del os.environ["PLAN_OCR_CACHE"]
        self.assertIn("PLAN_OCR_CACHE=0", "\n".join(cm.output))


if __name__ == "__main__":
    unittest.main()
