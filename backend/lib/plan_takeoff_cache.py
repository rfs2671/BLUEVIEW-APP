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
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Awaitable, Callable, Dict, Iterator, List, Optional, Tuple

MAX_ENTRIES = 256

CACHE: Dict[str, Tuple[str, Any]] = {}


def digest(*parts: Any) -> str:
    """A stable hash of plain data (dicts sorted, datetimes and ObjectIds as text)."""
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode("utf-8")).hexdigest()


#: what the build now running could not read; None when nobody is asking. A context variable, so reads asked together
#: and work handed to a thread note into the same list, and two builds at once never into each other's.
_UNREAD: "ContextVar[Optional[List[str]]]" = ContextVar("plan_build_unread", default=None)

#: an error in working out the rows, not in fetching them: the same rows give it again, so the answer is as good as it
#: gets and is kept (built anew on every open, it would be slow for the same answer)
_SAME_AGAIN = (ValueError, TypeError, LookupError, AttributeError, ArithmeticError)


def could_not_read(what: str, error: BaseException) -> None:
    """Called wherever a build goes on without something it failed to read. What is being built is then served and
    never kept: the next open reads again."""
    unread = _UNREAD.get()
    if unread is not None and not isinstance(error, _SAME_AGAIN):
        unread.append(what)


@contextmanager
def reads_watched() -> Iterator[List[str]]:
    """The list of what could not be read inside the block. It is passed on to whoever is watching outside."""
    outer, unread = _UNREAD.get(), []
    token = _UNREAD.set(unread)
    try:
        yield unread
    finally:
        _UNREAD.reset(token)
        if outer is not None:
            outer.extend(unread)


async def get_or_build(pid: str, fingerprint: Callable[[], Awaitable[str]],
                       build: Callable[[], Awaitable[Any]], *, cache: Optional[dict] = None,
                       max_entries: int = MAX_ENTRIES):
    """(value, hit). `hit` is True when the stored value was built from the same fingerprint. A caller whose values are
    big (the 3D file) passes its own `cache` and a smaller `max_entries`. A value built while something could not be read
    (could_not_read, or its own "_do_not_keep") is served and never stored."""
    store = CACHE if cache is None else cache
    key = str(pid)
    fp = await fingerprint()
    got = store.get(key)
    if got is not None and got[0] == fp:
        return got[1], True
    # one build at a time per project: a second caller waits for it and then finds it stored
    lock = _lock_for(store, key)
    _WAITING[key] = _WAITING.get(key, 0) + 1
    try:
        await lock.acquire()
    finally:
        _WAITING[key] -= 1
        if not _WAITING[key]:
            del _WAITING[key]
    try:
        got = store.get(key)
        if got is not None and got[0] == fp:
            return got[1], True
        with reads_watched() as unread:
            value = await build()
        if (isinstance(value, dict) and value.pop("_do_not_keep", False)) or unread:
            return value, False
        if len(store) >= max_entries and key not in store:
            store.pop(next(iter(store)))
        store[key] = (fp, value)
        return value, False
    finally:
        lock.release()


#: {project: how many callers wait for a build of it now under way}
_WAITING: Dict[str, int] = {}


def somebody_waits(pid: str) -> bool:
    """A build of this project under way is wanted by somebody else than the one who began it."""
    return bool(_WAITING.get(str(pid)))


#: the project now being built before anybody asked for it; None in a build somebody asked for. A context variable, so the
#: reads a build asks for together all know it.
AHEAD: "ContextVar[Optional[str]]" = ContextVar("plan_built_ahead", default=None)


def fields_of(rows: List[dict], fields: Tuple[str, ...]) -> List[str]:
    """A digest of each row's `fields` (dotted for a field inside a field), sorted. Nothing else about a row counts: a
    stamp some job leaves on it changes nothing that is built from it."""
    def at(row: Any, path: str) -> Any:
        for part in path.split("."):
            row = row.get(part) if isinstance(row, dict) else None
        return row
    return sorted(digest(str(r.get("_id")), [at(r, f) for f in fields]) for r in rows)


_LOCK_BY_KEY: Dict[Tuple[int, str], "asyncio.Lock"] = {}


def _lock_for(store: dict, key: str) -> "asyncio.Lock":
    k = (id(store), key)
    lk = _LOCK_BY_KEY.get(k)
    if lk is None:
        lk = _LOCK_BY_KEY[k] = asyncio.Lock()
    return lk
