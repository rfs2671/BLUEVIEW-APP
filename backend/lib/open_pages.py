"""A drawing file opened in worker processes, each page parsed ONCE.

The index reads every page's content twice: once for what the whole file decides
(plan_text.file_context) and once for the page's own full layout (plan_text.page_layout_at). On a heavy
set that parsing is most of the time, and it is done one page after the other. Here a page is opened once,
in a process of its own, and both are taken from it by the same functions. The layout is kept on disk beside the
PDF until its page is read.

THE RESULT IS THE SAME, BY CONSTRUCTION AND BY TEST: the same code reads the same page object, and pages do not
depend on each other. Whatever cannot be done here (no memory, a worker that died, a page that took too long) is
done as before, in this process.

MEMORY: a page needs 70 MB (long lines) to 290 MB (very many short ones) for each MB of its content, a symbol
counted as often as it is placed. The most is what is promised. Pages run side by
side only while what they may need together fits in what the container has left, with a reserve, and with what
other pools were promised taken off (lib.work_memory). A page heavier than all of it runs alone, as it does today.
"""
from __future__ import annotations

import asyncio
import gzip
import logging
import os
import pickle
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import work_memory

log = logging.getLogger(__name__)

WHO = "open_pages"
MOST_WORKERS = 3
MIN_PAGES = 4
#: bytes a page may need: a worker's own size, and by MB of content (measured up to 290 MB)
WORKER_BYTES, BYTES_PER_MB = 400 << 20, 300 << 20
RESERVE_BYTES = 2 << 30
#: layouts waiting on disk for their page
DISK_BYTES = 1 << 30
#: a page not back in this long means a stuck worker. The heaviest page measured takes about 170 s.
PAGE_SECONDS = 900
_PIECE = 4000


def _keep(layout: Dict[str, Any], path: str) -> int:
    """Write a layout in pieces with one memo: read back piece by piece it is the same object, and the
    server can answer between the pieces."""
    with gzip.open(path, "wb", compresslevel=1) as fh:
        p = pickle.Pickler(fh, protocol=pickle.HIGHEST_PROTOCOL)
        p.dump(len(layout))
        for k, v in layout.items():
            if type(v) is list and len(v) > _PIECE:
                parts = [v[i:i + _PIECE] for i in range(0, len(v), _PIECE)]
                p.dump((k, len(parts)))
                for part in parts:
                    p.dump(part)
            else:
                p.dump((k, 0))
                p.dump(v)
    return os.path.getsize(path)


def _load(path: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    with gzip.open(path, "rb") as fh:
        u = pickle.Unpickler(fh)
        for _ in range(u.load()):
            k, parts = u.load()
            if parts:
                v: List[Any] = []
                for _i in range(parts):
                    v.extend(u.load())
                out[k] = v
            else:
                out[k] = u.load()
    return out


def open_one(pdf_path: str, page_number: int, layout_path: Optional[str]) -> Tuple[Any, Optional[str], int, float]:
    """In a worker: (the page's facts, what went wrong with them, bytes of layout kept, processor seconds)."""
    from lib import plan_text
    t0 = time.process_time()
    if layout_path is None:
        try:
            return plan_text.page_facts_at(pdf_path, page_number), None, 0, time.process_time() - t0
        except MemoryError:
            raise
        except Exception as e:
            return None, repr(e)[:300], 0, time.process_time() - t0
    box: List[Any] = []
    wrong: List[str] = []

    def first(page) -> None:
        try:
            box.append(plan_text.page_facts(page, page_number, pdf_path))
        except MemoryError:
            raise
        except Exception as e:
            wrong.append(repr(e)[:300])
    size = 0
    try:
        layout = plan_text.page_layout_at(pdf_path, page_number, first=first)
        size = _keep(layout, layout_path)
    except MemoryError:
        raise
    except Exception as e:              # no full layout: its page is parsed when it is read, as before
        if not box and not wrong:
            wrong.append(repr(e)[:300])
        try:
            os.remove(layout_path)
        except OSError:
            pass
    return (box[0] if box else None), (None if box else wrong[0]), size, time.process_time() - t0


def need(mb: float) -> int:
    return int(WORKER_BYTES + BYTES_PER_MB * max(float(mb or 0), 0.0))


def room() -> Optional[int]:
    """Bytes worker processes may use now; None when the memory cannot be read."""
    from lib import plan_set_health as H
    free = H._memory_headroom_bytes()
    return None if free is None else free - RESERVE_BYTES - work_memory.promised(but=WHO)


def workers_for(pages: int) -> int:
    """How many processes: PLAN_OPEN_WORKERS when set (0 = one page after the other, in this process), else the
    cores left over, at most MOST_WORKERS. The memory decides how many of them work at once (can_start)."""
    raw = os.environ.get("PLAN_OPEN_WORKERS", "").strip()
    if raw:
        try:
            return max(0, min(int(raw), 8, pages))
        except ValueError:
            pass
    if pages < MIN_PAGES:
        return 0
    try:
        cores = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cores = os.cpu_count() or 1
    left = room()
    if left is None or left < 2 * WORKER_BYTES:
        return 0
    return max(0, min(cores - 1, MOST_WORKERS, pages))


def can_start(going: Iterable[int], page: int, allowance: Optional[int]) -> bool:
    going = list(going)
    return not going or (allowance is not None and sum(going) + page <= allowance)


class OpenedFile:
    """One file while it is read: its facts, and its layouts until they are taken."""

    def __init__(self, folder: str):
        self.folder = folder
        self.kept: Dict[int, str] = {}

    def layout(self, page: int) -> Optional[Dict[str, Any]]:
        path = self.kept.pop(page, None)
        if path is None:
            return None
        try:
            return _load(path)
        except MemoryError:
            raise
        except Exception as e:
            log.warning("a kept layout was not readable, the page is parsed again: %r", e)
            return None
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    async def read(self, pdf_path: str, weights: Sequence[float], full: Iterable[int], opened=None) -> Optional[dict]:
        """plan_text.file_context's answer, read in worker processes; None when they cannot be used (the caller
        reads the file as before). A page that cannot be read raises, as file_context does."""
        from lib import plan_set_health as H
        from lib import plan_text
        n = len(weights)
        workers = workers_for(n)
        if workers < 1:
            return None
        try:
            pool = await asyncio.to_thread(H._make_pool, workers)
        except Exception as e:
            log.warning("the drawing is opened one page at a time: %r", e)
            return None
        full = set(full)
        todo = sorted(range(1, n + 1), key=lambda p: (-weights[p - 1], p))        # the heaviest first
        facts: Dict[int, dict] = {}
        going: Dict[Any, Tuple[int, int, float]] = {}
        on_disk, trouble = 0, None
        loop = asyncio.get_running_loop()
        try:
            while (todo or going) and trouble is None:
                allowance = room()
                if allowance is not None:
                    # the pages under way are in the free memory already or soon will be: count them once, in full
                    allowance = max(allowance, 0)
                while todo and len(going) < workers:
                    fits = next((p for p in todo if can_start((g[1] for g in going.values()), need(weights[p - 1]),
                                                              allowance)), None)
                    if fits is None:
                        break
                    todo.remove(fits)
                    keep = (os.path.join(self.folder, f"layout-{fits}.bin")
                            if fits in full and on_disk < DISK_BYTES else None)
                    try:
                        f = loop.run_in_executor(pool, open_one, pdf_path, fits, keep)
                    except Exception as e:          # a worker died and took the pool with it
                        trouble = e
                        break
                    going[f] = (fits, need(weights[fits - 1]), time.monotonic())
                    work_memory.promise(WHO, sum(g[1] for g in going.values()))
                if not going:
                    break
                done, _ = await asyncio.wait(set(going), timeout=5, return_when=asyncio.FIRST_COMPLETED)
                for f in done:
                    page = going.pop(f)[0]
                    try:
                        got, wrong, size, seconds = f.result()
                    except Exception as e:          # the worker died or ran out of memory
                        trouble = e
                        todo.append(page)
                        continue
                    if wrong is not None:
                        raise ValueError(wrong)
                    facts[page] = got
                    if size:
                        on_disk += size
                        self.kept[page] = os.path.join(self.folder, f"layout-{page}.bin")
                    if opened is not None:
                        opened(page, seconds)
                work_memory.promise(WHO, sum(g[1] for g in going.values()))
                if going and time.monotonic() - min(g[2] for g in going.values()) > PAGE_SECONDS:
                    trouble = TimeoutError("a page took too long to open")
        finally:
            for f in going:
                f.cancel()
            await asyncio.shield(asyncio.to_thread(H._stop_pool, pool, trouble is None and not going))
            work_memory.give_back(WHO)
        if trouble is not None:
            log.warning("opening in worker processes stopped (%r); the other %d pages are opened here", trouble,
                        n - len(facts))
            for page in range(1, n + 1):
                if page not in facts:
                    t0 = time.monotonic()
                    facts[page] = await asyncio.to_thread(plan_text.page_facts_at, pdf_path, page)
                    if opened is not None:
                        opened(page, time.monotonic() - t0)
        return plan_text.join_facts([facts[p] for p in range(1, n + 1)], pdf_path)
