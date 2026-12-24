"""Find where a slab note drawn as strokes prints on its sheet, OFF the web process.

A note whose letterforms are outlines (no words in the text layer) can only be found by reading a picture of it. RapidOCR does that
locally, but measured on a Baily notes box (S-202): 4.9 s cold / 1.3 s warm, and +225 MB peak. That is too much to add to the one
process that serves check-ins and photo uploads, so:

  * the read runs in a short-lived CHILD process (this module's __main__), killed after TIMEOUT_S;
  * at most ONE child runs at a time (a semaphore), and a sheet is located at most once: the answer, found or not found, is stored in
    the `plan_note_boxes` collection keyed on (file_hash, page_number, query) - content-addressed, only a box position;
  * a crop request waits at most WAIT_S for it, and then shows the plain zoom (the child carries on and caches for the next open).

Run as a child:  python -m lib.plan_note_locate   (JSON on stdin: pdf, page, clip, needle; JSON on stdout)
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sys
from typing import Any, Dict, Optional, Sequence

logger = logging.getLogger(__name__)

COLLECTION = "plan_note_boxes"
FLAG = "PLAN_NOTE_LOCATE"
TIMEOUT_S = 25.0       # the child is killed after this
WAIT_S = 8.0           # a crop request waits this long for a locate, then shows the plain zoom
_SEM: Optional[tuple] = None      # (event loop, semaphore): one child at a time per running loop
_INFLIGHT: Dict[str, "asyncio.Task"] = {}


def enabled() -> bool:
    """OFF unless the operator turns it on: a child is ~280 MB and the web container's headroom has not been measured. Turning
    PLAN_NOTE_LOCATE on is the operator's call, after container memory is measured."""
    return os.environ.get(FLAG, "").strip().lower() in ("1", "true", "yes", "on")


def cache_key(file_hash: Any, page_number: Any, query: str, clip: Sequence[float]) -> str:
    """One note of one sheet: two notes with the same words are told apart by the region that was searched."""
    where = ",".join(str(round(float(v))) for v in clip)
    return hashlib.sha1(f"{file_hash}|{int(page_number)}|{' '.join(str(query).upper().split())}|{where}".encode("utf-8")).hexdigest()


async def _child(pdf_path: str, page_number: int, clip: Sequence[float], needle: str) -> Optional[Dict[str, Any]]:
    """One locate in a child process. None on any failure or timeout (the caller then keeps the plain zoom)."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    payload = json.dumps({"pdf": pdf_path, "page": int(page_number), "clip": [float(v) for v in clip], "needle": needle}).encode("utf-8")
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "lib.plan_note_locate", cwd=root, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, env={**os.environ, "PYTHONUTF8": "1"})
        out, _ = await asyncio.wait_for(proc.communicate(payload), timeout=TIMEOUT_S)
        return json.loads(out.decode("utf-8").strip().splitlines()[-1])
    except Exception as e:
        logger.warning("note locate failed or timed out: %r", e)
        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
            except Exception:
                pass
        return None


async def locate(db: Any, pdf_path: str, file_hash: Any, page_number: Any, clip: Sequence[float], needle: str) -> Optional[Dict[str, Any]]:
    """The located box ({"box", "lh"}), {"box": None} when the sheet was read and the note is not there, or None when it is not known
    (yet): never blocks longer than WAIT_S, never runs two children at once, never runs a sheet twice."""
    global _SEM
    key = cache_key(file_hash, page_number, needle, clip)
    try:
        doc = await db[COLLECTION].find_one({"_id": key})
    except Exception:
        doc = None
    if doc is not None:
        return {"box": doc.get("box"), "lh": doc.get("lh")}
    task = _INFLIGHT.get(key)
    if task is None:
        loop = asyncio.get_running_loop()
        if _SEM is None or _SEM[0] is not loop:
            _SEM = (loop, asyncio.Semaphore(1))
        sem = _SEM[1]

        async def work():
            async with sem:
                got = await _child(pdf_path, int(page_number), clip, needle)
                if got is not None:
                    try:
                        await db[COLLECTION].update_one({"_id": key}, {"$set": {
                            "file_hash": str(file_hash), "page_number": int(page_number), "query": needle, "box": got.get("box"),
                            "lh": got.get("lh")}}, upsert=True)
                    except Exception:
                        logger.warning("note box not stored", exc_info=True)
                return got
        task = asyncio.ensure_future(work())
        _INFLIGHT[key] = task
        task.add_done_callback(lambda _t, k=key: _INFLIGHT.pop(k, None))
    try:
        return await asyncio.wait_for(asyncio.shield(task), timeout=WAIT_S)
    except Exception:
        return None


def _main() -> None:
    req = json.loads(sys.stdin.read())
    from lib import plan_deck_height as dh
    from lib.plan_page import open_page
    pg = open_page(req["pdf"], int(req["page"]))
    try:
        got = dh.locate_note_box(pg, req["clip"], req["needle"])
    finally:
        pg.close()
    print(json.dumps(got if got is not None else {"box": None, "lh": None}))


if __name__ == "__main__":
    _main()
