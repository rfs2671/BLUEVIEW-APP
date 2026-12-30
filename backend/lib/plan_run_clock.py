"""THE TIME A SHEET MAY TAKE, for the lines of the 3D view (lib.plan_run_lines, lib.plan_run_plans) alone. The loops that grow with the ink of a sheet call `tick`;
when the time is up it ends the reading of that sheet at that place. Outside `within` it does nothing.

`TooLong` is no Exception: a step that says "this part could not be read" and goes on must not go on here."""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager


class TooLong(BaseException):
    """The time given to a sheet is used up."""


_at = threading.local()


@contextmanager
def within(seconds: float):
    """The time the work inside may take; inside another one, never longer than that leaves."""
    before = getattr(_at, "end", None)
    end = time.monotonic() + seconds
    _at.end = end if before is None else min(end, before)
    try:
        yield
    finally:
        _at.end = before


def tick() -> None:
    end = getattr(_at, "end", None)
    if end is not None and time.monotonic() > end:
        raise TooLong


__all__ = ["TooLong", "tick", "within"]
