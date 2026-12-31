"""The door schedule against itself (lib/plan_schedule_conflicts.py): two figures printed in the SAME column for the same
thing that differ are one item per kind naming every tag; equal figures, a figure printed twice, and a lone figure are
never an item. Synthetic columns only (the repo is public)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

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
    assert it["sentence"] == ("Doors F1, F2 and F3: the door schedule shows both 7'-6\" and 84 inches for the height. "
                              "96 F1 doors. Ask the architect before ordering.")
    assert "16 on each of floors 2 to 7" in it["detail"]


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
    assert it["sentence"] == "Doors F1 and F4: the title or the plan symbol says 1.5 hour rated, the FIRE RATING line says None. Ask the architect before ordering."


def test_a_type_no_plan_prints_is_said_only_when_no_page_prints_it():
    out = C.unplanned_types(["D30", "F4", "S36"], [], lambda m: m == "S36", "A-402", "filed", lambda m: "door")
    (it,) = out
    assert it["sentence"] == ("Doors D30 and F4 are in the door schedule but on no floor plan. "
                              "Ask the architect if they are needed.")


TITLES = {f"A-10{n}.00": f"PROPOSED {w} FLOOR PLAN" for n, w in ((1, '1ST'), (2, '2ND'), (3, '3RD'), (4, '4TH'), (5, '5TH, 6TH, 7TH'))}


def test_the_unlisted_tag_item_says_the_takeoff_rows_building_number_in_one_sentence():
    import test_unlisted_tags_counted as U
    from lib import plan_takeoff_export as X
    hs = U._all()
    rows = [U._row(sh) for sh in U.SHEETS]
    (it,) = C.unlisted_items(hs, rows, {}, TITLES)
    assert it["sentence"] == ("S18 (18 x 84): at least 56 doors on floors 1 to 7, not in the door schedule. "
                              "Ask the architect for the type before ordering.")
    ctx = U._run(hs)
    (b,) = [ln for ln in ctx.out if ln.scope == "Building"]
    assert b.qty == 56            # the same number, from the same function


def test_nothing_is_said_when_one_sheet_is_not_proven_or_its_floor_is_not_known():
    import test_unlisted_tags_counted as U
    hs = U._all()
    rows = [U._row(sh) for sh in U.SHEETS]
    del hs[2]["proven"]
    assert C.unlisted_items(hs, rows, {}, TITLES) == []
    assert C.unlisted_items(U._all(), [], {}) == []
