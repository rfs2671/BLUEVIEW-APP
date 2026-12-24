"""When a number of concrete columns may be said without "at least". For lib.plan_columns_by_mark and the takeoff.

A number is "at least" unless it is PROVEN: a floor carries a certificate, the closed list of four proofs below, each held or not,
with what shows it. `floor_exact` and `building` are the only places that say a number is exact, and every page, workbook and total
asks them. A stored floor with no certificate is not exact.

Something drawn at a column's size, or a mark of the schedule, that is not counted is left out only when TWO facts of different
kinds say it is no column of this floor (FACTS: closed). One fact alone, whatever it is, leaves it named with its size and place,
and the floor open.

Pure: plain dicts in and out, as they are stored.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Sequence, Tuple

#: the proofs of one floor's number, in the order a person reads them
ONE_DRAWING, NOTHING_LEFT_OUT, SCHEDULE_AGREES, SCALE = "one_drawing", "nothing_left_out", "schedule_agrees", "scale"
PROOFS = (ONE_DRAWING, NOTHING_LEFT_OUT, SCHEDULE_AGREES, SCALE)

#: fact -> (its kind, how it is said). Two facts of one kind are one fact said twice
FACTS: Dict[str, Tuple[str, str]] = {
    # how it is drawn
    "unfilled": ("fill", "not filled or speckled like the columns here"),
    "broken": ("line", "drawn broken"),
    "loose": ("line", "loose specks with no outline round them"),
    # its form. For something filled or speckled only the first four are facts: an odd shape or size is no reason to drop concrete
    "small": ("form", "smaller than every column in the schedule"),
    "thin": ("form", "with no part as thick as a column"),
    "triangle": ("form", "a triangle"),
    "long": ("form", "longer than every column in the schedule"),
    "size": ("form", "of no scheduled size"),
    "shape": ("form", "of a shape the schedule gives no column"),
    # what is written in it
    "sheet_ref": ("text", "with a sheet number in it"),
    "other_text": ("text", "with other words in it"),
    "wall_mark": ("text", "marked as a wall"),
    # where it stands
    "elsewhere": ("place", "at the same place on a sheet that holds no plan"),
    "in_table": ("table", "inside the column schedule's table"),
    "lettering": ("row", "one of a line of filled letters"),
    # what it is joined to
    "bar": ("joined", "on a reinforcing bar with the bar's size beside it"),
    "leader": ("joined", "at the end of a leader line"),
    "pointer": ("joined", "at a section bubble"),
    "joins_wall": ("joined", "running on into a wall"),
    "line_out": ("joined", "with a line running out of it"),
    # a mark
    "no_outline": ("outline", "with no column outline at it"),
    "sentence": ("text", "in a line of words"),
    "text_size": ("form", "in another text size than the column marks"),
    "bar_count": ("joined", "the number of a bar size"),
    "schedule_ends": ("schedule", "the schedule ends it at this floor"),
    "drawn_broken_here": ("line", "it is drawn broken here"),
    "rising_only": ("line", "the plans of this set draw only the columns that rise from a floor"),
}
#: named, and counted all the same: only its size is a question
COUNTED_KINDS = ("size_contradiction", "size_gap")


def excluded(facts: Iterable[str]) -> bool:
    """Two facts of two kinds, both on the closed list."""
    return len({FACTS[f][0] for f in facts or () if f in FACTS}) >= 2


def words(facts: Iterable[str]) -> str:
    """The facts as a person reads them, one of each kind."""
    said: Dict[str, str] = {}
    for f in facts:
        said.setdefault(*FACTS[f])
    return ", ".join(said.values())


def is_open(named: dict) -> bool:
    """Whether something named keeps its floor's number from being whole."""
    return named.get("kind") not in COUNTED_KINDS and not excluded(named.get("facts"))


def proof(name: str, held: bool, said: str) -> dict:
    """`said`: what shows it when it is held, the plain reason when it is not."""
    assert name in PROOFS
    return {"proof": name, "held": bool(held), "said": said}


def floor_exact(floor: Any) -> bool:
    """A number, and every proof of the list held with its evidence."""
    if not isinstance(floor, dict) or floor.get("count") is None:
        return False
    got = {p.get("proof"): p for p in floor.get("certificate") or [] if isinstance(p, dict)}
    return set(got) == set(PROOFS) and all(p.get("held") is True and p.get("said") for p in got.values())


def not_proven(floor: Any) -> List[str]:
    """Why a floor's number is "at least", a sentence part for each proof that is missing."""
    if not isinstance(floor, dict):
        return ["nothing proves it"]
    got = {p.get("proof"): p for p in floor.get("certificate") or [] if isinstance(p, dict)}
    said = [str(got[p]["said"]) for p in PROOFS if p in got and got[p].get("held") is not True and got[p].get("said")]
    return said or ["nothing proves it"]


def building(col: Any) -> Dict[str, Any]:
    """{"exact", "missing": [(level, marks the schedule has there)]} of a set's stored reading. The building's number is exact only
    when every level where the schedule starts a column and every floor the drawings name has an exact number of its own."""
    col = col if isinstance(col, dict) else {}
    floors = col.get("floors") or {}
    at: Dict[str, Sequence[str]] = col.get("schedule_levels") or {}
    need = list(dict.fromkeys([lv for lv, marks in at.items() if marks] + list(col.get("building_levels") or [])))
    missing = [(lv, list(at.get(lv) or [])) for lv in need if lv not in floors]
    whole = bool(at) and not col.get("failed") and not col.get("unread_schedules") \
        and not any(isinstance(s, dict) and s.get("open") for s in col.get("skipped_sheets") or [])
    return {"exact": bool(floors) and whole and not missing and all(floor_exact(f) for f in floors.values()), "missing": missing}


__all__ = ["PROOFS", "FACTS", "COUNTED_KINDS", "excluded", "words", "is_open", "proof", "floor_exact", "not_proven", "building"]
