"""lib/json_gzip.py: text goes out compressed, the same bytes come back, and
nothing that is not text is touched."""

import asyncio
import base64
import gzip
import json
import os
import random
import sys
import threading
import unittest
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

import httpx  # noqa: E402
from starlette.applications import Starlette  # noqa: E402
from starlette.middleware.base import BaseHTTPMiddleware  # noqa: E402
from starlette.middleware.cors import CORSMiddleware  # noqa: E402
from starlette.responses import JSONResponse, Response, StreamingResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402

import server  # noqa: E402
from lib.json_gzip import JsonGzipMiddleware, wants_gzip  # noqa: E402

ROWS = [{"id": i, "worker_name": f"Worker {i}", "status": "submitted"} for i in range(400)]
PICTURES = [{"worker_name": f"Worker {i}", "status": "submitted",
             "worker_signature": base64.b64encode(random.Random(i).randbytes(31_000)).decode()}
            for i in range(40)]
HUGE = [{"n": i, "blob": "Zm9v" * 9000} for i in range(40)]


async def _lines():
    yield b'{"a": 1}\n' * 500
    yield b'{"b": 2}\n' * 500

APP = Starlette(routes=[
    Route("/json", lambda r: JSONResponse(ROWS, headers={"ETag": '"v1"'})),
    Route("/pictures", lambda r: JSONResponse(PICTURES)),
    Route("/huge", lambda r: JSONResponse(HUGE)),
    Route("/small", lambda r: JSONResponse({"ok": True})),
    Route("/refused", lambda r: JSONResponse(ROWS, status_code=403)),
    Route("/pdf", lambda r: Response(b"%PDF" + b"0" * 5000, media_type="application/pdf")),
    Route("/done", lambda r: Response(gzip.compress(b"x" * 5000), media_type="application/json",
                                      headers={"Content-Encoding": "gzip"})),
    Route("/as-is", lambda r: JSONResponse(ROWS, headers={"Cache-Control": "no-transform"})),
    Route("/live", lambda r: StreamingResponse(_lines(), media_type="application/json")),
])


async def _through(request, call_next):
    return await call_next(request)
# The server's own shape: other middleware re-sends the body in pieces inside.
APP.add_middleware(BaseHTTPMiddleware, dispatch=_through)
APP.add_middleware(JsonGzipMiddleware)


def ask(path, encoding="gzip", method="GET", app=APP):
    """(status, headers, raw body as sent), straight off the ASGI messages."""
    sent = []

    async def go():
        asked = []

        async def receive():
            if asked:
                await asyncio.Event().wait()   # the client just waits
            asked.append(1)
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(m):
            sent.append(m)
        headers = [(b"host", b"t")] + ([(b"accept-encoding", encoding.encode())] if encoding else [])
        await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                   "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
                   "scheme": "http", "headers": headers, "client": ("t", 1), "server": ("t", 80)},
                  receive, send)
    asyncio.run(go())
    start = next(m for m in sent if m["type"] == "http.response.start")
    head = {k.decode().lower(): v.decode() for k, v in start["headers"]}
    return start["status"], head, b"".join(m.get("body", b"") for m in sent)


class TextIsCompressed(unittest.TestCase):

    def test_a_list_is_smaller_and_reads_the_same(self):
        for path, want in (("/json", ROWS), ("/huge", HUGE)):
            status, head, body = ask(path)
            self.assertEqual((status, head["content-encoding"]), (200, "gzip"), path)
            self.assertEqual(json.loads(gzip.decompress(body)), want)
            self.assertEqual(int(head["content-length"]), len(body))
            self.assertIn("Accept-Encoding", head["vary"])
            _, _, plain = ask(path, encoding="")
            self.assertLess(len(body), len(plain) / 5)

    def test_a_picture_heavy_answer_is_not_searched_for_repeats(self):
        """Pictures: Huffman only (much less work, the same size). Words: not."""
        status, head, body = ask("/pictures")
        self.assertEqual((status, head["content-encoding"]), (200, "gzip"))
        plain = ask("/pictures", encoding="")[2]
        self.assertEqual(gzip.decompress(body), plain)

        def size(strategy):
            c = zlib.compressobj(1, zlib.DEFLATED, 31, zlib.DEF_MEM_LEVEL, strategy)
            return len(c.compress(plain) + c.flush())
        self.assertEqual(len(body), size(zlib.Z_HUFFMAN_ONLY))
        self.assertLess(len(body), 1.03 * size(zlib.Z_DEFAULT_STRATEGY))

    def test_the_servers_own_headers_stay(self):
        self.assertEqual(ask("/json")[1]["etag"], '"v1"')

    def test_everything_else_is_left_alone(self):
        for path, enc, method in (("/json", "", "GET"), ("/json", "br", "GET"), ("/json", "gzip;q=0", "GET"),
                                  ("/json", "gzip", "HEAD"), ("/small", "gzip", "GET"), ("/refused", "gzip", "GET"),
                                  ("/pdf", "gzip", "GET"), ("/as-is", "gzip", "GET"), ("/live", "gzip", "GET")):
            self.assertNotIn("content-encoding", ask(path, enc, method)[1], (path, enc, method))

    def test_a_body_already_compressed_is_not_compressed_twice(self):
        _, head, body = ask("/done")
        self.assertEqual(head["content-encoding"], "gzip")
        self.assertEqual(gzip.decompress(body), b"x" * 5000)

    def test_what_counts_as_asking(self):
        for value, want in (("gzip, deflate, br", True), ("br;q=1, gzip;q=0.5", True), ("GZIP", True),
                            ("gzip; q=0", False), ("gzip;q=0.0", False), ("br", False), ("", False)):
            self.assertIs(wants_gzip(value), want, value)


class OtherSlowWorkDoesNotHoldAListUp(unittest.TestCase):

    def test_with_every_ordinary_thread_busy(self):
        """File storage, PDFs and drawing reads share the default pool."""
        async def go():
            loop = asyncio.get_running_loop()
            free = threading.Event()
            busy = ThreadPoolExecutor(max_workers=1)
            loop.set_default_executor(busy)
            held = loop.run_in_executor(None, free.wait, 20)
            try:
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=APP), base_url="http://t") as c:
                    r = await asyncio.wait_for(c.get("/huge", headers={"Accept-Encoding": "gzip"}), 5)
            finally:
                free.set()
                await held
            return r
        r = asyncio.run(go())
        self.assertEqual((r.headers["content-encoding"], r.json()), ("gzip", HUGE))


class TheServerUsesIt(unittest.TestCase):

    def test_just_inside_cors_and_outside_everything_else(self):
        classes = [m.cls for m in server.app.user_middleware]
        self.assertIn(JsonGzipMiddleware, classes)
        self.assertTrue(issubclass(classes[0], CORSMiddleware))
        self.assertIs(classes[1], JsonGzipMiddleware)

    def test_a_real_answer_from_the_real_app(self):
        """The route map: large, and touches no database. It is not served to
        the public, so it is mounted for this one answer."""
        server.app.add_api_route("/_test_openapi", server.app.openapi, include_in_schema=False)
        try:
            status, head, body = ask("/_test_openapi", app=server.app)
        finally:
            server.app.router.routes.pop()
        self.assertEqual((status, head.get("content-encoding")), (200, "gzip"))
        self.assertIn("/api/logbooks/project/{project_id}", json.loads(gzip.decompress(body))["paths"])


if __name__ == "__main__":
    unittest.main()
