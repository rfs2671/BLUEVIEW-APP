"""The one lock around every pypdfium2 call in this process.

libpdfium is NOT thread-safe: two threads calling into it at once give "Data
format error" at best and a segfault at worst, and a segfault takes the whole API
with it. Anything in the API process that opens, reads or renders a PDF through
pypdfium2 (plan_page, sheet_tiles) takes this lock for the duration of each
pdfium call; it is re-entrant so a call may nest.

The sheet-tile compile does not rely on it in production: it renders in a child
process (lib.sheet_tiles CLI), where pdfium has the process to itself. The lock
covers the in-process users, and the CLI, tests and backfill that call the
library directly.

A PAGE NOBODY CLOSED is closed by pypdfium2 when Python lets go of it: on whatever
thread that happens, without this lock, and so while another thread is inside
pdfium. The process then dies with nothing in the log. So those closes come through here:
done at once when the lock is free, else kept and done by whoever holds it, before it is
let go. Nobody waits for the lock to throw a page away.
"""
import logging
import threading
from collections import deque

log = logging.getLogger(__name__)


class _PdfiumLock:
    """`with PDFIUM_LOCK:`, re-entrant."""

    def __init__(self):
        self._lock = threading.RLock()
        self._waiting: deque = deque()
        self._close = None              # pypdfium2's own close, once ours stands in its place

    def _stand_in(self) -> None:
        try:
            from pypdfium2.internal import bases
        except Exception:               # no such library here: there is nothing to close
            return
        self._close = bases._close_template
        auto = bases._STATE.AUTO

        def close(info, owner):
            if info.state != auto:      # somebody's own .close(): it is done when it returns
                with self:
                    self._close(info, owner)
                return
            self._waiting.append((info, owner))
            self._empty()
        bases._close_template = close

    def _drain(self) -> None:
        while self._waiting:
            try:
                info, owner = self._waiting.popleft()
            except IndexError:
                return
            try:
                if owner.parent is None or not owner.parent._tree_closed():
                    self._close(info, owner)
            except Exception as e:      # one page not closed is memory, not a reason to stop the reading
                log.warning("a dropped PDF page was not closed: %r", e)

    def _empty(self) -> None:
        """Close what waits, if no other thread is inside pdfium; one that is does it on the way out."""
        while self._waiting and self._lock.acquire(blocking=False):
            try:
                self._drain()
            finally:
                self._lock.release()

    def acquire(self, blocking: bool = True) -> bool:
        if not self._lock.acquire(blocking=blocking):
            return False
        if self._close is None:
            self._stand_in()
        return True

    def release(self) -> None:
        try:
            self._drain()
        finally:
            self._lock.release()
        self._empty()                   # one that came between the last look and letting go

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False


PDFIUM_LOCK = _PdfiumLock()
