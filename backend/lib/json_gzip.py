"""Text answers (JSON and the gate page) leave the server compressed.

Nothing here compressed anything: a 319 KB list of orientations crossed a
phone's connection as 319 KB when it is 6 KB of gzip. Every client already asks
(browsers, Android and iOS all send Accept-Encoding: gzip and undo it below the
app), so an installed app gets the smaller answer without an update and reads
exactly the same bytes.

NOT starlette's GZipMiddleware, for two reasons that matter on this server:
it compresses PDFs, plan tiles and photos again (work that saves nothing), and
it does it on the event loop, where an 8 MB answer holds every other request up
for the best part of a second. Here only text is touched, and a large body is
compressed on a thread.

A body is left alone when: the client did not ask, it is small, it is not a
plain 200, it has no declared length (a live stream), it is already encoded, or
it says no-transform.
"""
from __future__ import annotations

import asyncio
import os
import zlib
from concurrent.futures import ThreadPoolExecutor

from starlette.datastructures import Headers, MutableHeaders

TEXT_TYPES = frozenset({
    "application/json", "application/geo+json", "text/html", "text/css",
    "text/plain", "text/csv", "text/javascript", "application/javascript",
    "image/svg+xml",
})
MIN_BYTES = 1024
#: Level 6 is a few ms on an ordinary list; past a megabyte, 1 is enough.
BIG_BYTES = 1_000_000
THREAD_BYTES = 32 * 1024
#: Inline pictures are already compressed: all there is to save is base64's
#: spare quarter, and Huffman coding alone gets it in a third to a half of the
#: time level 1 spends looking for repeats that are not there. A body is taken
#: for pictures when level 1 leaves this much of a sample of it.
PICTURES = 0.7
#: Compression's own threads. The default pool also carries file storage, PDFs
#: and drawing reads; with all of its threads busy, a list waited behind them.
_POOL = ThreadPoolExecutor(max_workers=max(2, min(4, os.cpu_count() or 2)),
                           thread_name_prefix="gzip")


def wants_gzip(accept_encoding: str) -> bool:
    for part in (accept_encoding or "").lower().split(","):
        name, _, params = part.strip().partition(";")
        if name.strip() == "gzip":
            q = params.replace(" ", "")
            return not (q.startswith("q=") and _zero(q[2:]))
    return False


def _zero(q: str) -> bool:
    try:
        return float(q) == 0
    except ValueError:
        return False


def compressible(status: int, headers: Headers) -> bool:
    if status != 200 or headers.get("content-encoding"):
        return False
    if "no-transform" in headers.get("cache-control", ""):
        return False
    if headers.get("content-type", "").split(";")[0].strip().lower() not in TEXT_TYPES:
        return False
    length = headers.get("content-length", "")
    return length.isdigit() and int(length) >= MIN_BYTES


def packer_for(first: bytes, length: int):
    """The compressor for a body of `length` bytes that starts with `first`."""
    if length < BIG_BYTES:
        return zlib.compressobj(6, zlib.DEFLATED, 31)
    step = max(len(first) // 16, 1)
    sample = b"".join(first[i:i + 4096] for i in range(0, len(first), step))
    pictures = len(zlib.compress(sample, 1)) > PICTURES * len(sample)
    return zlib.compressobj(1, zlib.DEFLATED, 31, zlib.DEF_MEM_LEVEL,
                            zlib.Z_HUFFMAN_ONLY if pictures else zlib.Z_DEFAULT_STRATEGY)


class JsonGzipMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] == "HEAD"
                or not wants_gzip(Headers(scope=scope).get("accept-encoding", ""))):
            await self.app(scope, receive, send)
            return

        start = None      # the held http.response.start, while this body is ours
        packer = None
        packed = []

        async def pack(message):
            nonlocal start, packer
            if message["type"] == "http.response.start":
                headers = Headers(raw=message["headers"])
                if not compressible(message["status"], headers):
                    await send(message)
                    return
                start = message
                return
            if start is None or message["type"] != "http.response.body":
                await send(message)
                return
            chunk = message.get("body", b"")
            if packer is None:
                packer = packer_for(chunk, int(Headers(raw=start["headers"])["content-length"]))
            if chunk:
                packed.append(await asyncio.get_running_loop().run_in_executor(
                    _POOL, packer.compress, chunk)
                    if len(chunk) >= THREAD_BYTES else packer.compress(chunk))
            if message.get("more_body", False):
                return
            packed.append(packer.flush())
            body = b"".join(packed)
            headers = MutableHeaders(raw=start["headers"])
            headers["Content-Encoding"] = "gzip"
            headers["Content-Length"] = str(len(body))
            headers.add_vary_header("Accept-Encoding")
            head, start = start, None
            await send(head)
            await send({"type": "http.response.body", "body": body})

        await self.app(scope, receive, pack)
