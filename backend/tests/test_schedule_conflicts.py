"""The door schedule against itself (lib/plan_schedule_conflicts.py): two figures printed in the SAME column for the same
thing that differ are one item per kind naming every tag; equal figures, a figure printed twice, and a lone figure are
never an item. Synthetic columns only (the repo is public)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from lib import plan_schedule_conflicts as C  # noqa: E402

PAGE = {"label": "A-402", "file_id": "f", "file_hash": "h", "page_number": 3}
BOX = [0, 0, 10, 10]


def col(mark, vert=(), size=(36, 84), title_rated=None, plan_rated=None, fire=None):
    return {"mark": mark, "vertical": [{"inches": v, "box": BOX, "printed": f"{v}"} for v in vert], "horizontal": [],
            "sizes": [{"w": size[0], "h": size[1], "text": f'{size[0]}" x {size[1]}"', "box": BOX}] if size else [],
            "title_rated": title_rated, "plan_rated": plan_rated,
            "fire_rating": {"value": fire, "box": BOX} if fire is not None else None}


def test_a_height_that_differs_in_the_same_column_is_one_item_naming_every_tag():
    cols = [col("F1", (90,)), col("F2", (90,)), col("F3", (90,)), col("F4", (96,), size=(36, 96)), col("S36", (84,))]
    got = C.conflicts_of(cols)
    assert [r["mark"] for r in got["height"]] == ["F1", "F2", "F3"]
    (it,) = C.items_of(got, PAGE, "filed", lambda m: "door", {"F1": {str(f): 16 for f in range(2, 8)}})
    assert it["sentence"] == ("Doors F1, F2 and F3: the door schedule shows 7'-6\" high and 84 inches high. "
                              "Ask the architect before ordering. Openings affected: F1 96 (16 on each of floors 2 to 7).")


def test_two_vertical_figures_or_two_sizes_in_a_column_compare_nothing():
    assert not C.conflicts_of([col("W1", (60, 36))]).get("height")
    c = col("X1", (90,))
    c["sizes"] = c["sizes"] * 2
    assert not C.conflicts_of([c]).get("height")


def test_a_fire_rated_title_against_a_row_that_says_none_is_one_item():
    cols = [col("F1", title_rated={"hours": "1.5", "text": "x"}, fire="None"),
            col("F4", plan_rated={"hours": "1.5", "box": BOX}, fire="None"),
            col("S36", fire="None"), col("F9", title_rated={"hours": "1.5", "text": "x"}, fire="1.5 HR")]
    got = C.conflicts_of(cols)
    assert [r["mark"] for r in got["rating"]] == ["F1", "F4"]
    (it,) = C.items_of(got, PAGE, "filed", lambda m: "door")
    assert "F1 and F4" in it["sentence"] and "FIRE RATING line of the schedule says None" in it["sentence"]


def test_a_type_no_plan_prints_is_said_only_when_no_page_prints_it():
    out = C.unplanned_types(["D30", "F4", "S36"], [], lambda m: m == "S36", "A-402", "filed", lambda m: "door")
    (it,) = out
    assert it["sentence"] == "Door D30 and F4: in the schedule (A-402), not found on the plans read."


def test_a_tag_counted_from_the_plans_is_a_disagreement_item_only_when_every_sheet_is_proven():
    def h(sheet, proven):
        x = {"kind": "plan_tag_not_in_schedule", "sheet": sheet, "subject": "S18", "track": "filed"}
        if proven:
            x["proven"] = {"count": 2, "size": [18.0, 84.0], "places": [{"x": 1, "y": 1, "box": BOX}]}
        return x
    assert len(C.unlisted_items([h("A-101", True), h("A-102", True)])) == 1
    assert C.unlisted_items([h("A-101", True), h("A-102", False)]) == []
