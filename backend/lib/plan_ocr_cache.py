"""A persistent cache of OCR reads, keyed on the exact image bytes.

WHY. "Update from drawings" sweeps every sheet in tiles and reads the stack
tags and notes, and the reads are RapidOCR on the CPU: about 1170 sweep tiles
and 634 tag images on Baily, ~1450 s of a 3155 s run on the production host.
The same PNG bytes read by the same engine and models give the same answer, so
a re-press on drawings that have not changed (it happens after every deploy
that adds a stage) can reuse the stored read instead of reading the tile again.

WHAT IS STORED. The engine's raw result for one image, [[box, text, score]],
as floats (zlib-compressed JSON; Python floats round-trip exactly through
repr). The callers (plan_takeoff._read, plan_stacks.ocr_boxes) derive their
own shapes from it, the same code on a fresh read and on a stored one.

THE KEY. sha256 of the PNG bytes, plus the engine's identity: this cache's
CACHE_VERSION, the rapidocr_onnxruntime and onnxruntime versions, the sha256 of
every file the rapidocr package loads (the three .onnx models and config.yaml),
the CPU architecture, and the engine params the callers pass (`params`, e.g.
the one-thread session). Change any of them and every key changes: a model or
library update cannot serve an old read.

TENANCY: CONTENT-ONLY, DELIBERATELY NOT company_id-SCOPED. The value is a pure
function of the key's preimage (the image bytes + the engine): a company that
presents the same bytes would get the same text from its own OCR in a few
hundred ms, so a hit tells it nothing it does not already hold. A document
carries no company, project, file or user id, no filename, no path - only the
read text of a drawing tile. Nothing reads the collection except this module
(no route lists, exports or searches it), so the key (a hash) cannot be
enumerated for content. Scoping it would need the caller's company_id
threaded into every reader, and would stop a standard sheet (the same
general-notes tiles, title-block neighbours, legend) being read once for all.
What it costs: a read of a deleted project's tiles stays until it expires
(TTL_DAYS), and a hit/miss is, in principle, a timing signal that someone
holds identical bytes - which a hash match reveals only to the holder of
those bytes.

BOUNDS. Documents expire TTL_DAYS after they are written (a TTL index, created
by the app on first use); one document is never stored over MAX_DOC_BYTES; no
cache problem ever changes a read: every failure (no database, a timeout, a
bad stored document) falls back to the engine, and after FAIL_LIMIT failures in
a row the cache is off for COOL_OFF_S seconds.

HOW IT REACHES MONGO. The reads run in worker threads (asyncio.to_thread ->
run_pass / run_stacks), the database is the app's motor handle, registered by
server.startup_event (register), so
a lookup is a coroutine run on the handle's own loop and waited for here, and
stores are batched by one daemon writer thread. PLAN_OCR_CACHE=0 turns it off.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import platform
import queue
import threading
import time
import zlib
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, List, Optional

log = logging.getLogger(__name__)

COLLECTION = "plan_ocr_reads"
#: bump to invalidate every stored read
CACHE_VERSION = 1
TTL_DAYS = 120
MAX_DOC_BYTES = 2_000_000
LOOKUP_TIMEOUT_S = 5.0
FAIL_LIMIT = 3
COOL_OFF_S = 120.0
FLUSH_EVERY = 100
FLUSH_AFTER_S = 1.0

_lock = threading.Lock()
_stats = {"hits": 0, "misses": 0, "stored": 0, "errors": 0, "skipped": 0}
_fails = 0
_off_until = 0.0
_identity_cache: dict = {}
_indexed: set = set()
_store_override: Optional[tuple] = None          # (db, loop) - tests
_pending: "queue.Queue" = queue.Queue()
_writer: Optional[threading.Thread] = None
_idle = threading.Event()
_idle.set()


def enabled() -> bool:
    return os.environ.get("PLAN_OCR_CACHE", "1") not in ("0", "false", "off", "")


def stats() -> dict:
    return dict(_stats)


def reset_stats() -> None:
    for k in _stats:
        _stats[k] = 0


def set_store(db, loop=None) -> None:
    """Point the cache at a database handle (tests); None puts the default back."""
    global _store_override, _fails, _off_until
    _store_override = (db, loop) if db is not None else None
    _fails, _off_until = 0, 0.0


def engine_identity() -> str:
    """Everything about the engine that can change a read, hashed. Computed once."""
    if "id" in _identity_cache:
        return _identity_cache["id"]
    parts = [f"cache={CACHE_VERSION}", f"arch={platform.machine()}"]
    try:
        from importlib.metadata import version
        parts.append("rapidocr_onnxruntime=" + version("rapidocr_onnxruntime"))
    except Exception as e:
        parts.append(f"rapidocr_onnxruntime=?{type(e).__name__}")
    try:
        import onnxruntime
        parts.append("onnxruntime=" + onnxruntime.__version__)
    except Exception as e:
        parts.append(f"onnxruntime=?{type(e).__name__}")
    try:
        from importlib.metadata import distribution
        root = str(distribution("rapidocr_onnxruntime").locate_file("rapidocr_onnxruntime"))
        files = []
        for dp, _dn, fn in os.walk(root):
            for f in fn:
                if f.endswith((".onnx", ".yaml", ".yml")):
                    files.append(os.path.join(dp, f))
        for p in sorted(files):
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            parts.append(os.path.relpath(p, root).replace("\\", "/") + "=" + h.hexdigest())
    except Exception as e:
        # the models cannot be identified: the cache must not be trusted with them
        parts.append(f"models=?{type(e).__name__}:{time.time()}")
    ident = hashlib.sha256("\n".join(parts).encode()).hexdigest()
    _identity_cache["id"] = ident
    _identity_cache["parts"] = parts
    return ident


def identity_parts() -> List[str]:
    engine_identity()
    return list(_identity_cache.get("parts", []))


def key_for(png: bytes, params: str = "") -> str:
    return f"{CACHE_VERSION}:{engine_identity()[:16]}:{params}:{hashlib.sha256(png).hexdigest()}"


def normalize(res) -> Optional[list]:
    """The engine's raw result as plain floats and strings - [[box, text, score|None]].
    An item that cannot be put that way is dropped, as both callers drop it."""
    out = []
    for item in (res or []):
        try:
            box = [[float(p[0]), float(p[1])] for p in item[0]]
            text = item[1]
            if not isinstance(text, str):
                continue
            score = float(item[2]) if len(item) > 2 and item[2] is not None else None
            out.append([box, text, score])
        except Exception:
            continue
    return out


def _db_and_loop():
    if _store_override is not None:
        return _store_override
    # THE APP REGISTERS ITS OWN HANDLE (register, from the startup handler) - it is NOT
    # found by module name: production runs `uvicorn backend.server:app`, so the app
    # module is "backend.server" and a lookup of "server" found nothing, silently.
    # Only a handle on a loop that is running is asked: a script, or a test that
    # imported the app, registers nothing.
    if _registered is None:
        return None, None
    db, loop = _registered
    if loop is None or not loop.is_running():
        return None, None
    return db, loop


_registered: Optional[tuple] = None
_status_logged = False


def register(db, loop) -> None:
    """The app's startup handler hands over its motor handle and the running loop."""
    global _registered
    _registered = (db, loop)
    log.info("OCR read cache: database registered (%s)", COLLECTION)


def status() -> str:
    """Why the cache is on or off, in words."""
    if not enabled():
        return "off: PLAN_OCR_CACHE=0"
    if _store_override is not None:
        return "on: test store"
    if _registered is None:
        return "off: no database registered"
    if _registered[1] is None or not _registered[1].is_running():
        return "off: the registered loop is not running"
    return "on"


def _log_status_once() -> None:
    global _status_logged
    if not _status_logged:
        _status_logged = True
        log.info("OCR read cache %s", status())


def _run(coro, loop, timeout):
    """Run a database coroutine from a worker thread and wait for it."""
    if loop is not None:
        return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout)
    return asyncio.run(asyncio.wait_for(coro, timeout))     # a test store with no loop


def _on_event_loop_thread() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def _note_failure(what: str, e: BaseException) -> None:
    global _fails, _off_until
    _stats["errors"] += 1
    with _lock:
        _fails += 1
        if _fails >= FAIL_LIMIT:
            _off_until = time.time() + COOL_OFF_S
            _fails = 0
            log.warning("OCR read cache off for %.0f s: %s: %r", COOL_OFF_S, what, e)


def _note_ok() -> None:
    global _fails
    _fails = 0


async def _ensure_index(db) -> None:
    try:
        await db[COLLECTION].create_index("created_at", expireAfterSeconds=TTL_DAYS * 86400,
                                          name="ocr_read_ttl")
    except Exception as e:                      # an existing index with other options, no rights: the cache still works
        log.info("OCR read cache index not created: %r", e)


def _ensure_index_once(db, loop) -> None:
    if id(db) in _indexed:
        return
    _indexed.add(id(db))
    try:
        _run(_ensure_index(db), loop, LOOKUP_TIMEOUT_S)
    except Exception as e:
        log.info("OCR read cache index step failed: %r", e)


def _decode(doc) -> Optional[list]:
    try:
        if not doc or doc.get("v") != CACHE_VERSION:
            return None
        data = doc["data"]
        res = json.loads(zlib.decompress(bytes(data)).decode("utf8"))
        if not isinstance(res, list) or len(res) != doc.get("n"):
            return None
        return res
    except Exception:
        return None


def _encode(key: str, res: list) -> Optional[dict]:
    from bson import Binary
    raw = json.dumps(res, separators=(",", ":")).encode("utf8")
    z = zlib.compress(raw, 6)
    if len(z) > MAX_DOC_BYTES:
        return None
    return {"_id": key, "v": CACHE_VERSION, "n": len(res), "data": Binary(z),
            "created_at": datetime.now(timezone.utc)}


def lookup(png: bytes, params: str = "") -> Optional[list]:
    """The stored read of these bytes, or None."""
    db, loop = _db_and_loop()
    if db is None:
        return None
    _ensure_index_once(db, loop)
    _id = key_for(png, params)

    async def get():
        # motor's find_one returns an asyncio Future, not a coroutine, and
        # run_coroutine_threadsafe raises TypeError on a Future: await it here.
        return await db[COLLECTION].find_one({"_id": _id})

    doc = _run(get(), loop, LOOKUP_TIMEOUT_S)
    return _decode(doc)


def _writer_main():
    while True:
        batch = [_pending.get()]
        t0 = time.time()
        while len(batch) < FLUSH_EVERY:
            left = FLUSH_AFTER_S - (time.time() - t0)
            if left <= 0:
                break
            try:
                batch.append(_pending.get(timeout=left))
            except queue.Empty:
                break
        try:
            _write_batch(batch)
        except Exception as e:
            _note_failure("store", e)
        finally:
            for _ in batch:
                _pending.task_done()


def _write_batch(batch: list) -> None:
    db, loop = _db_and_loop()
    if db is None:
        return
    docs = [d for d in batch if d]
    if not docs:
        return

    async def go():
        try:
            await db[COLLECTION].insert_many(docs, ordered=False)
        except Exception as e:                 # a duplicate key (another worker stored it first) is fine
            if "duplicate" not in str(e).lower() and "E11000" not in str(e):
                raise

    _run(go(), loop, LOOKUP_TIMEOUT_S * 3)
    _stats["stored"] += len(docs)
    _note_ok()


def _enqueue(doc: dict) -> None:
    global _writer
    with _lock:
        if _writer is None or not _writer.is_alive():
            _writer = threading.Thread(target=_writer_main, name="ocr-cache-writer", daemon=True)
            _writer.start()
    _pending.put(doc)


def flush(timeout: float = 60.0) -> bool:
    """Wait until every queued store has been written (tests, the replay harness)."""
    end = time.time() + timeout
    while time.time() < end:
        if _pending.unfinished_tasks == 0:
            return True
        time.sleep(0.05)
    return False


def read_through(png: bytes, compute: Callable[[bytes], Optional[list]], params: str = "") -> Optional[list]:
    """The normalized raw read of `png`: the stored one when there is one, else
    compute(png) - which returns the engine's raw result (or None when the engine
    failed, which is never stored) - stored for the next run."""
    _log_status_once()
    if not png or not enabled() or time.time() < _off_until or _on_event_loop_thread():
        res = compute(png)
        return None if res is None else normalize(res)
    try:
        got = lookup(png, params)
        if got is not None:
            _stats["hits"] += 1
            _note_ok()
            return got
    except Exception as e:
        _note_failure("lookup", e)
    _stats["misses"] += 1
    res = compute(png)
    if res is None:
        return None
    res = normalize(res)
    try:
        doc = _encode(key_for(png, params), res)
        if doc is None:
            _stats["skipped"] += 1
        elif _db_and_loop()[0] is not None:
            _enqueue(doc)
    except Exception as e:
        _note_failure("encode", e)
    return res
