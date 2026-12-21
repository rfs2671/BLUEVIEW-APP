"""A phone that hangs up is a 499 and one INFO line, not a Sentry crash.

Starlette's BaseHTTPMiddleware raises RuntimeError("No response returned.")
from call_next when the app below it finishes without sending a response. A
client disconnect produces exactly that. These tests drive the REAL app over
raw ASGI, with a receive that delivers http.disconnect while the endpoint is
still working, and read what escaped.

The negative cases matter as much: the same RuntimeError with a client that is
still connected, any other RuntimeError, and an ordinary endpoint exception
must all propagate exactly as before.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test_db")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

_BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_BACKEND))

import server  # noqa: E402
from starlette.routing import Mount  # noqa: E402

BASE = "/api/__hangup_test__"


async def _returns_without_a_response_once_the_client_is_gone(scope, receive, send):
    while True:
        msg = await receive()
        if msg["type"] == "http.disconnect":
            return


async def _returns_without_a_response_immediately(scope, receive, send):
    return


async def _raises_other_runtime_error(scope, receive, send):
    raise RuntimeError("something else entirely")


async def _raises_value_error(scope, receive, send):
    raise ValueError("a genuine endpoint failure")


_APPS = {
    "gone": _returns_without_a_response_once_the_client_is_gone,
    "silent": _returns_without_a_response_immediately,
    "other": _raises_other_runtime_error,
    "boom": _raises_value_error,
}


def setUpModule():
    for name, app in reversed(list(_APPS.items())):
        server.app.router.routes.insert(0, Mount(f"{BASE}/{name}", app=app))


def tearDownModule():
    server.app.router.routes[:] = [
        r for r in server.app.router.routes
        if not (isinstance(r, Mount) and r.path.startswith(BASE))
    ]


async def _drive(name, disconnect_after=None):
    """Run one request through server.app. Returns (sent_messages, exception)."""
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
        "method": "GET", "scheme": "http", "path": f"{BASE}/{name}/",
        "raw_path": f"{BASE}/{name}/".encode(), "query_string": b"",
        "root_path": "", "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 1), "server": ("testserver", 80),
    }
    gone = asyncio.Event()
    delivered = False
    sent = []

    async def receive():
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await gone.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    if disconnect_after is not None:
        asyncio.get_running_loop().call_later(disconnect_after, gone.set)

    exc = None
    try:
        await asyncio.wait_for(server.app(scope, receive, send), timeout=10)
    except Exception as err:  # noqa: BLE001
        exc = err
    return sent, exc


def _drive_sync(name, disconnect_after=None):
    return asyncio.run(_drive(name, disconnect_after))


class AClientHangupIsA499(unittest.TestCase):

    def test_no_exception_escapes_and_a_499_is_returned(self):
        sent, exc = _drive_sync("gone", disconnect_after=0.05)
        self.assertIsNone(exc, f"escaped: {exc!r}")
        starts = [m for m in sent if m["type"] == "http.response.start"]
        self.assertEqual([m["status"] for m in starts], [499])

    def test_one_info_line_with_method_path_elapsed_and_nothing_else(self):
        with self.assertLogs("levelog.request", level="INFO") as cap:
            _drive_sync("gone", disconnect_after=0.05)
        lines = [r for r in cap.records if "[hangup]" in r.getMessage()]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].levelno, logging.INFO)
        text = lines[0].getMessage()
        self.assertIn("GET", text)
        self.assertIn(f"{BASE}/gone", text)
        self.assertIn("elapsed_ms=", text)


class EverythingElseStillPropagates(unittest.TestCase):

    def test_no_response_with_a_connected_client_still_raises(self):
        sent, exc = _drive_sync("silent")
        self.assertIsInstance(exc, RuntimeError)
        self.assertEqual(str(exc), "No response returned.")
        self.assertNotIn(499, [m.get("status") for m in sent])

    def test_a_different_runtime_error_still_raises(self):
        sent, exc = _drive_sync("other")
        self.assertIsInstance(exc, RuntimeError)
        self.assertEqual(str(exc), "something else entirely")

    def test_a_genuine_endpoint_failure_is_still_a_500_and_still_raises(self):
        sent, exc = _drive_sync("boom")
        self.assertIsInstance(exc, ValueError)
        statuses = [m["status"] for m in sent if m["type"] == "http.response.start"]
        self.assertEqual(statuses, [500])


if __name__ == "__main__":
    unittest.main()
