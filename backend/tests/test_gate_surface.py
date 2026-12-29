"""What a gate answers, and to whom: the worker lookup, the card reader and
attendance."""

import asyncio
import base64
import os
import struct
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(BACKEND), str(Path(__file__).resolve().parent)]

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

import httpx  # noqa: E402
import pytest  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402

PROJ, WORKER = ObjectId(), ObjectId()
PHONE, CARD = "+15551234567", "SST1234567"
GATE = {"tag_id": "t1", "project_id": str(PROJ)}


LIMITERS = (server.lookup_miss_limiter, server.card_read_limiter)


@pytest.fixture
def db(monkeypatch):
    d = AsyncFakeDB()
    d.projects.docs.append({"_id": PROJ, "name": "Tower", "company_id": "co", "status": "active", "is_deleted": False})
    d.nfc_tags.docs.append({"_id": ObjectId(), "tag_id": "t1", "project_id": str(PROJ), "status": "active", "is_deleted": False})
    d.workers.docs.append({"_id": WORKER, "name": "Jane Worker", "phone": PHONE, "osha_number": CARD, "is_deleted": False})
    monkeypatch.setattr(server, "db", d)
    # The table of per-route limits has tests of its own.
    monkeypatch.setenv("RATE_LIMITS_DISABLED", "true")
    for limiter in LIMITERS:
        limiter.reset()
    yield d
    for limiter in LIMITERS:
        limiter.reset()


def call(method, path, **kw):
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
            return await c.request(method, path, **kw)
    return asyncio.run(go())


def lookup(**body):
    return call("POST", "/api/checkin/lookup-worker", json=body)


@pytest.mark.parametrize("gate", [{}, {"project_id": str(PROJ)}, {"tag_id": "t1"}, {**GATE, "tag_id": "guess"},
                                  {**GATE, "tag_id": {"$ne": ""}}, {**GATE, "project_id": str(ObjectId())}])
def test_a_phone_number_is_only_looked_up_at_a_gate(db, gate, monkeypatch):
    monkeypatch.setattr(server, "TAGLESS_LOOKUP_UNTIL", datetime(2020, 1, 1, tzinfo=timezone.utc))
    known, unknown = lookup(phone=PHONE, **gate), lookup(phone="+15550000000", **gate)
    assert known.status_code == unknown.status_code == 404
    assert known.json() == unknown.json()


def test_a_worker_at_the_gate_is_known_and_his_card_number_stays_here(db):
    r = lookup(phone=PHONE, **GATE)
    body = r.json()
    assert body["found"] and body["name"] == "Jane Worker" and body["card_last4"] == "4567"
    assert CARD not in r.text


def test_a_page_opened_before_the_release_still_knows_him_for_now(db, monkeypatch):
    monkeypatch.setattr(server, "TAGLESS_LOOKUP_UNTIL", datetime(2999, 1, 1, tzinfo=timezone.utc))
    assert lookup(phone=PHONE, project_id=str(PROJ)).json()["found"] is True
    assert lookup(phone=PHONE).status_code == 404
    assert lookup(phone=PHONE, project_id=str(ObjectId())).status_code == 404
    assert lookup(phone=PHONE, project_id=str(PROJ), tag_id="guess").status_code == 404


def test_trying_numbers_stops_answering_but_a_known_phone_still_works(db):
    for _ in range(98):
        server.lookup_miss_limiter.is_allowed("t1")
    assert lookup(phone="+15550000001", **GATE).json() == {"found": False}  # the 99th miss
    assert lookup(phone=PHONE, **GATE).json()["found"] is True
    assert lookup(phone="+15550000002", **GATE).json() == {"found": False}  # the 100th
    assert lookup(phone=PHONE, **GATE).json() == {"found": False}
    assert lookup(phone=PHONE, worker_id=str(WORKER), **GATE).json()["found"] is True


def test_a_crew_of_known_workers_is_never_limited(db):
    assert all(lookup(phone=PHONE, **GATE).json()["found"] for _ in range(120))


def _png(w, h):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                            + chunk(b"IDAT", zlib.compress(b"\0")) + chunk(b"IEND", b"")).decode()


def read_card(image, **body):
    return call("POST", "/api/checkin/upload-osha", json={"image": image, **body})


def test_a_small_file_that_declares_a_huge_picture_is_never_opened(db, monkeypatch):
    monkeypatch.setattr(server, "QWEN_API_KEY", "k")
    with patch("PIL.Image.Image.convert", side_effect=AssertionError("decoded")):
        assert read_card(_png(12000, 12000), tag_id="t1").status_code == 413
    assert read_card("A" * (server.CARD_IMAGE_MAX_B64 + 1), tag_id="t1").status_code == 413
    assert server.card_read_limiter.recent("t1") == 0


def test_paid_card_reads_stop_at_the_gates_daily_limit(db, monkeypatch):
    monkeypatch.setattr(server, "QWEN_API_KEY", "k")
    calls = []

    class Reader:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k):
            calls.append(1)
            return httpx.Response(400, text="no")
    monkeypatch.setattr(server, "ServerHttpClient", Reader)
    for _ in range(599):
        server.card_read_limiter.is_allowed("t1")
    read_card(_png(10, 10), tag_id="t1")  # the 600th is read
    assert len(calls) == 1
    r = read_card(_png(10, 10), tag_id="t1")
    assert r.status_code == 503 and r.json()["detail"]["code"] == server.CARD_READ_UNAVAILABLE and len(calls) == 1
    # made-up tags share one count, so inventing them buys nothing
    read_card(_png(10, 10), tag_id="x1"), read_card(_png(10, 10), tag_id="x2"), read_card(_png(10, 10))
    assert server.card_read_limiter.recent("") == 3 and server.card_read_limiter.recent("x1") == 0


def test_attendance_needs_a_gate_tag(db):
    body = {"worker_id": str(WORKER), "project_id": str(PROJ)}
    assert call("POST", "/api/checkin", json=body).status_code == 404
    assert not db.checkins.docs
