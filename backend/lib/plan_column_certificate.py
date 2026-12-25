"""When a number of concrete columns may be said without "at least". For lib.plan_columns_by_mark and the takeoff.

A number is "at least" unless it is PROVEN: a floor carries a certificate, the closed list of four proofs below, each held or not,
with what shows it. `floor_exact` and `building` are the only places that say a number is exact, and every page, workbook and total
asks them. A stored floor with no certificate is not exact.

Something drawn at a column's size, or a mark of the schedule, that is not counted is left out only when TWO facts of different
kinds say it is no column of this floor (FACTS: closed), and at least one of them says what it IS instead (IS_ELSE): a bar with its size,
a tread, a grid label, a sheet's number. That it differs from the columns here - an odd size, no fill, a beam or a wall that touches it, its
place, a line through it - never settles anything, however many such facts there are: a real column can be drawn with all of them. What is
not settled is named with its size and place, and the floor is open.

Pure: plain dicts in and out, as they are stored.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Sequence, Tuple

#: the proofs of one floor's number, in the order a person reads them
ONE_DRAWING, NOTHING_LEFT_OUT, SCHEDULE_AGREES, SCALE = "one_drawing", "nothing_left_out", "schedule_agrees", "scale"
PROOFS = (ONE_DRAWING, NOTHING_LEFT_OUT, SCHEDULE_AGREES, SCALE)

#: fact -> (its kind, how it is said). Two facts of one kind are one fact said twice
FACTS: Dict[str, Tuple[str, str]] = {
    # ── that it differs from the columns here: never enough, alone or together ──
    "unfilled": ("look", "not filled or speckled like the columns here"),
    "size": ("look", "of no scheduled size"),
    "other_fill": ("look", "filled another way than every counted column here"),
    "shape": ("look", "of a shape the schedule gives no column"),
    "broken": ("line", "drawn broken"),
    "loose": ("line", "loose specks with no outline round them"),
    "crossed": ("sign", "crossed from corner to corner"),
    "cut_across": ("sign", "cut across by a line that ends at it, as a section mark is"),
    "small": ("form", "smaller than every column in the schedule"),
    "thin": ("form", "with no part as thick as a column"),
    "long": ("form", "longer than every column in the schedule"),
    "other_text": ("text", "with other words in it"),
    "outside": ("place", "outside the slab all the counted columns stand in"),
    "apart": ("place", "apart from the one plan drawn on the sheet"),
    "joins_wall": ("joined", "running on into a wall"),
    "line_out": ("joined", "with a line running out of it"),
    "against": ("joined", "with a whole side on the outline of a counted column"),
    "overlaps": ("joined", "lying partly on a counted column, where a second one cannot stand"),
    "signs_in": ("inside", "with an arrow or the dot of a bar in it"),
    "no_outline": ("outline", "with no column outline at it"),
    "drawn_broken_here": ("line", "it is drawn broken here"),
    "drawn_empty_here": ("line", "it is drawn empty here, on a set that fills its columns"),
    "nothing_open": ("sheet", "nothing drawn like a column is left without an answer on the plan"),
    # ── what it is instead ──
    "runs_on": ("line", "a space between lines of other things: every side of it runs on past it"),
    "treads": ("row", "one of a row of like spaces side by side, as the treads of a stair or the cells of a table are"),
    "hatch_space": ("line", "the space between two lines of a hatch"),
    "bar_side": ("line", "a space beside a reinforcing bar: one of its sides is a bar"),
    "layer": ("layer", "drawn with the lines of something else: on the drawing's own layers for the slab's edge, bars, beams and footings, dimensions, labels, grid or what is "
              "below, where no counted column is drawn"),
    "between": ("joined", "the space between two counted columns"),
    "wall_run": ("joined", "a length of a wall: the same ink runs on in line past its end, longer than any column"),
    "step": ("line", "short strokes along one side of a line, the sign of a step in the slab"),
    "goes_under": ("joined", "it goes on under a counted column and comes out behind it, so it is of the floor below"),
    "arrow": ("line", "the arrow head at the end of a line"),
    "opening": ("sign", "an opening: crossed from corner to corner and larger than any column"),
    "opening_words": ("text", "with the words of an opening or a stair in it"),
    "leader_side": ("line", "a space beside a leader or dimension line: one of its sides is that line, with its arrow head on it"),
    "holds": ("joined", "a counted column of its own mark stands whole inside it, so it is a beam, a cap or a pier under that column"),
    "in_sign": ("sign", "inside the circle of a section or detail sign, which has a sheet's number in it"),
    "sheet_ref": ("text", "with the number of another sheet of this set in it"),
    "grid_label": ("text", "the label of a grid line"),
    "note_number": ("text", "a note's number alone in a small circle"),
    "wall_mark": ("text", "with a mark of another schedule of this set"),
    "bar_words": ("text", "with a bar's size, a level or a dimension printed in it"),
    "elsewhere": ("place", "at the same place on a sheet that holds no plan"),
    "in_table": ("table", "inside the column schedule's table"),
    "other_table": ("table", "in a ruled table or the title block, outside the plan"),
    "title_block": ("table", "in the title block of the sheet"),
    "north": ("sign", "a north arrow: a circle with the letter N at it"),
    "letter": ("text", "a printed letter itself"),
    "lettering": ("row", "one of a line of filled letters"),
    "bar": ("joined", "on a reinforcing bar with the bar's size beside it"),
    "leader": ("joined", "the dot at the end of a leader line whose words name something else"),
    "pointer": ("joined", "the pointer of a section bubble"),
    "panel": ("line", "a broken outline round a counted column: its drop panel or capital"),
    # ── a word ──
    "sentence": ("text", "in a line of words"),
    "text_size": ("form", "in another text size than the column marks"),
    "bar_count": ("joined", "the number of a bar size"),
    "schedule_ends": ("schedule", "the schedule ends it at this floor"),
}
#: the facts that say what a thing is instead of a column of this floor
IS_ELSE = frozenset(("leader_side holds in_sign bar_side layer between wall_run step goes_under runs_on treads hatch_space arrow opening opening_words sheet_ref grid_label note_number wall_mark bar_words elsewhere in_table "
                     "other_table title_block north letter lettering bar leader pointer panel sentence text_size bar_count schedule_ends").split())
#: named, and counted all the same: only its size is a question
COUNTED_KINDS = ("size_contradiction", "size_gap")


def excluded(facts: Iterable[str]) -> bool:
    """Two facts of two kinds, both on the closed list, and one of them says what it is instead."""
    known = [f for f in facts or () if f in FACTS]
    return len({FACTS[f][0] for f in known}) >= 2 and any(f in IS_ELSE for f in known)


def words(facts: Iterable[str]) -> str:
    """The facts as a person reads them, one of each kind; what a thing is stands before how it differs."""
    said: Dict[str, str] = {}
    for f in sorted((f for f in facts if f in FACTS), key=lambda f: f not in IS_ELSE):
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


__all__ = ["PROOFS", "FACTS", "IS_ELSE", "COUNTED_KINDS", "excluded", "words", "is_open", "proof", "floor_exact", "not_proven", "building"]
