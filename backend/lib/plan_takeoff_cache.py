"""A per-project cache for the takeoff summary (GET .../takeoff-summary).

Building the takeoff costs 3 to 11 seconds on a real project, and the Quantities card asks on every page open. The
answer only changes when an input of the build changes, so the answer is kept against a FINGERPRINT of those inputs
(server._takeoff_summary_fingerprint lists each one). A call whose fingerprint equals the stored one is served from
memory; any other call rebuilds. The fingerprint is taken BEFORE the build and stored with its result, so an input that
changes during a build makes the next call rebuild: a count is never served for inputs it was not built from.

In-process on purpose: the app runs one uvicorn process (Procfile), and a cold process simply rebuilds. Nothing here is
written to the database, and the downloads (takeoff.xlsx / takeoff.pdf) never read this cache.
"""
import asyncio
import hashlib
import json
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

MAX_ENTRIES = 256

CACHE: Dict[str, Tuple[str, Any]] = {}


def digest(*parts: Any) -> str:
    """A stable hash of plain data (dicts sorted, datetimes and ObjectIds as text)."""
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()


async def get_or_build(pid: str, fingerprint: Callable[[], Awaitable[str]],
                       build: Callable[[], Awaitable[Any]], *, cache: Optional[dict] = None,
                       max_entries: int = MAX_ENTRIES):
    """(value, hit). `hit` is True when the stored value was built from the same fingerprint. A caller whose values are
    big (the 3D file) passes its own `cache` and a smaller `max_entries`."""
    store = CACHE if cache is None else cache
    key = str(pid)
    fp = await fingerprint()
    got = store.get(key)
    if got is not None and got[0] == fp:
        return got[1], True
    # one build at a time per project: a second caller waits for it and then finds it stored
    async with _lock_for(store, key):
        got = store.get(key)
        if got is not None and got[0] == fp:
            return got[1], True
        value = await build()
        if isinstance(value, dict) and value.pop("_do_not_keep", False):
            return value, False
        if len(store) >= max_entries and key not in store:
            store.pop(next(iter(store)))
        store[key] = (fp, value)
        return value, False


_LOCK_BY_KEY: Dict[Tuple[int, str], "asyncio.Lock"] = {}


def _lock_for(store: dict, key: str) -> "asyncio.Lock":
    k = (id(store), key)
    lk = _LOCK_BY_KEY.get(k)
    if lk is None:
        lk = _LOCK_BY_KEY[k] = asyncio.Lock()
    return lk
