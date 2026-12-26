"""WHAT A DRAWING LAYER HOLDS, by the whole words of its OWN name.

A layer that comes from a linked file is named "FILE|LAYER" (or "FILE$0$LAYER" once it is bound in), and the file's
name says nothing of the ink: RESIDENTIAL PLAN|A-DOOR holds doors. Nor do letters inside another word: RESIDENTIAL is
no IDEN, COTTAGE no TAG. Words run together are taken apart only when every part is a word known here (DOORTAGS,
KEYNOTES). Pure."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import FrozenSet, List, Optional

_FILE_PART = re.compile(r"^.*(?:\||\$\d+\$)")
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")
#: a word that begins so says the layer is lettering, a dimension, a hatch or a window: no door's own ink
_NOT_DOOR = ("IDEN", "TAG", "TEXT", "TXT", "DEMO", "DIM", "HATCH", "SCHED", "NOTE", "NUMB", "ANNO")
_WINDOW = ("GLAZ", "WINDOW")
_THINGS = ("PLUMB", "FIXT", "SANIT", "FURN", "EQPM", "EQUIP", "APPL", "TITLE")
_LEADER = ("LEADER",)
_DOORS = frozenset(("DOOR", "DOORS"))
#: the words a run-together name is made of
_PARTS = ("DOORS", "DOOR", "WINDOWS", "WINDOW", "WALLS", "WALL", "ROOMS", "ROOM", "FLOOR", "PLAN", "KEY", "FOOT", "AREA",
          "IDENT", "IDEN", "TAGS", "TAG", "TEXT", "TXT", "DIMS", "DIM", "HATCH", "SCHEDULE", "SCHED", "NOTES", "NOTE",
          "DEMO", "GLAZING", "GLAZ", "FIXTURES", "FIXTURE", "FIXT", "FURNITURE", "FURN", "EQUIP", "LEADERS", "LEADER",
          "SWINGS", "SWING", "LEAF", "FRAMES", "FRAME", "NEW")


def own_name(layer: Optional[str]) -> str:
    """The layer's name without the linked file's."""
    return _FILE_PART.sub("", layer or "").strip()


def _parts(word: str) -> Optional[List[str]]:
    if not word:
        return []
    for p in _PARTS:
        if word.startswith(p):
            rest = _parts(word[len(p):])
            if rest is not None:
                return [p] + rest
    return None


@lru_cache(maxsize=4096)
def words(layer: Optional[str]) -> FrozenSet[str]:
    """The whole words of the layer's own name, in capitals."""
    out = set()
    for w in re.findall(r"[^\W\d_]+", _CAMEL.sub(" ", own_name(layer))):
        out.update(_parts(w.upper()) or [w.upper()])
    return frozenset(out)


def _has(layer: Optional[str], stems) -> bool:
    return any(w.startswith(stems) for w in words(layer))


def is_door(layer: Optional[str]) -> bool:
    """A layer of doors: the word DOOR is in its own name and nothing in it says lettering. One layer may hold the
    doors and the windows of a plan (DOOR & WINDOW)."""
    ws = words(layer)
    return bool(ws & _DOORS) and not _has(layer, _NOT_DOOR + ("GLAZ",))


def is_no_leaf(layer: Optional[str]) -> bool:
    """A layer no door's leaf is drawn on: lettering, dimensions, hatches, windows."""
    return _has(layer, _NOT_DOOR + _WINDOW) and not is_door(layer)


def is_no_swing(layer: Optional[str]) -> bool:
    """A layer no door's swing is drawn on: lettering, and the things that stand in a room."""
    return _has(layer, _NOT_DOOR + _THINGS)


def is_window(layer: Optional[str]) -> bool:
    return _has(layer, _WINDOW) and not is_door(layer)


def is_tag(layer: Optional[str]) -> bool:
    """A layer of tags and the lines that lead from them."""
    return _has(layer, ("IDEN", "TAG") + _LEADER)
