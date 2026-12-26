"""The memory promised to worker processes, so that two pools started a minute apart do not both count
the same free memory. A pool states what it may need; the other sees that much less."""
from __future__ import annotations

import threading
from typing import Dict

_LOCK = threading.Lock()
_PROMISED: Dict[str, int] = {}


def promise(who: str, amount: int) -> None:
    with _LOCK:
        _PROMISED[who] = max(0, int(amount))


def give_back(who: str) -> None:
    with _LOCK:
        _PROMISED.pop(who, None)


def promised(but: str = "") -> int:
    """Bytes promised to every pool except `but`."""
    with _LOCK:
        return sum(v for k, v in _PROMISED.items() if k != but)
