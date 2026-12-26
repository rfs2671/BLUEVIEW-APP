"""ONE READ PER FILE CONTENT. The background plan pass asks several readers the same question of the same page - the set's
wall legend for every track, one plan's wall bodies for every structural sheet laid over it, one pair's evidence for every
stage that lays the two sheets together. Each answer depends only on what the files hold, so it is kept under that content
and worked out once.

The key is the page as it is on disk (path, size, modification time, page number) or a digest of the numbers read, so a file
written again is read again. A store is bounded, least recently used first out, and hands every caller its own copy. An
error is never kept. Nothing here is called from a page request."""
from __future__ import annotations

import copy
import hashlib
import threading
from collections import OrderedDict
from typing import Any, Callable, Optional

import numpy as np


class Once:
    def __init__(self, most: int):
        self._most = most
        self._d: "OrderedDict[Any, Any]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Any, make: Callable[[], Any]) -> Any:
        """make()'s answer, worked out once per `key`. A key of None is never kept."""
        if key is None:
            return make()
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                return copy.deepcopy(self._d[key])
        got = make()
        self.put(key, got)
        return got

    def put(self, key: Any, got: Any) -> None:
        """An answer another reader of the same page already worked out."""
        if key is None:
            return
        with self._lock:
            self._d[key] = copy.deepcopy(got)
            self._d.move_to_end(key)
            while len(self._d) > self._most:
                self._d.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()


def page_key(page: Any) -> Optional[tuple]:
    """What identifies a page's content; None for anything that is not a whole page of a file on disk (a page with a part
    masked out or scaled reads differently from the page it wraps)."""
    from lib.plan_page import PlanPage, _words_key
    return _words_key(page.path, page.page_number) if type(page) is PlanPage else None


def digest(*parts: Any) -> str:
    """A digest of numbers and words, for an answer that depends on them alone."""
    h = hashlib.blake2b(digest_size=20)
    for p in parts:
        if isinstance(p, np.ndarray):
            h.update(str((p.shape, p.dtype.str)).encode())
            h.update(np.ascontiguousarray(p).tobytes())
        else:
            h.update(repr(p).encode("utf-8", "replace"))
        h.update(b"\x00")
    return h.hexdigest()


__all__ = ["Once", "page_key", "digest"]
