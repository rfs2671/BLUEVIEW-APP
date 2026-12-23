"""A page that failed is read again next time, and a failed re-read keeps the last good row. Invented rows."""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

import server  # noqa: E402
from tests.async_fake_mongo import AsyncFakeDB  # noqa: E402

BASE = {"file_id": "f", "file_name": "set.pdf", "file_hash": "h2"}


def run(monkeypatch, rows, page, fail=True):
    db = AsyncFakeDB()
    stored = db.document_page_index.update_one

    async def upserting(flt, update, upsert=False, **kw):
        got = await stored(flt, update)
        if upsert and not got.matched_count:
            await db.document_page_index.insert_one(dict(flt, **update["$set"]))
        return got
    db.document_page_index.update_one = upserting
    monkeypatch.setattr(server, "db", db)

    async def go():
        for r in rows:
            await db.document_page_index.insert_one(dict(r))

        async def process(_n):
            if fail:
                raise TimeoutError("transient")
        await server._index_page_or_mark(process, page, None, dict(BASE, page_number=page))
        row = await db.document_page_index.find_one({"file_id": "f", "page_number": page})
        return row, await server._pages_already_indexed("f", (row or {}).get("file_hash") or "h2")
    return asyncio.run(go())


def test_a_failure_marker_is_never_done(monkeypatch):
    row, done = run(monkeypatch, [], 2)
    assert row["index_state"] == "failed" and 2 not in done


def test_a_failed_re_read_keeps_the_last_good_row(monkeypatch):
    good = {"page_number": 3, "file_id": "f", "file_hash": "h1", "index_version": 1, "page_complete": True,
            "sheet_number": "A-103.00", "sheet_title": "3RD FLOOR PLAN", "superseded_by": None}
    row, done = run(monkeypatch, [good], 3)
    assert (row["sheet_number"], row["sheet_title"], row["file_hash"]) == ("A-103.00", "3RD FLOOR PLAN", "h1")
    assert row["index_state"] == "failed" and 3 not in done
