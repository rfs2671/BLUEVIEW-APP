"""One drawn door is counted once, whatever its mark looks like; a door is an elevator's only in the shaft's own
wall; a pair the schedule words as a pair is one door; a row that names a place needs that place; a sheet where
untagged doors were not looked for is named.
Run alone: python -m pytest tests/test_one_drawn_door_is_counted_once.py"""
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as popen  # noqa: E402
from lib import plan_plan_tags as ppt  # noqa: E402
from test_a_door_is_counted_where_it_is_drawn import PPI, Plan, _row, _tag, _tagged  # noqa: E402


FLOORS = [{"arch_p": {"sheet_number": "A-1", "page_number": 1, "sheet_title": "1ST FLOOR PLAN"}}]


def _schedule(marks, width="3'-0\""):
    return {"name": "DOOR SCHEDULE", "tier": "schedule_cell", "sheet_number": "A-600",
            "columns": [{"header": c, "role": "identifier" if c == "MARK" else "text"} for c in ("MARK", "WIDTH", "HEIGHT")],
            "rows": [[m, width, "7'-0\""] for m in marks]}


def _untagged(items):
    return sum(i["count"] for i in items if i["class"] == "untagged")


@pytest.mark.parametrize("seed", range(12))
def test_a_drawn_door_is_a_tag_row_or_untagged_never_both(tmp_path, seed):
    rng = random.Random(seed)
    marks = rng.sample(["D1", "D-12", "E1", "E2", "101", "102", "1A", "SD-3", "X2", "B7", "204B"], 3)
    sch = _schedule(sorted(set(marks)))
    fams = popen.families([sch])
    plan = Plan()
    for x, m in zip((300, 700, 1100), marks):
        plan.door((x, 300), 36)
        plan.oval((x + 25, 250), m)
    pg = plan.read(tmp_path)
    popen.prove_marks(fams, [pg])
    got = popen.floor_records(pg, fams, None, "sheet scope")
    rows = len(got["records"].get("DOOR SCHEDULE", []))
    items = ppt.census(FLOORS, lambda p: pg, [sch], fams)
    assert rows + _untagged(items) <= 3, (marks, rows, items)


def test_a_declared_mark_of_any_shape_takes_its_door(tmp_path, monkeypatch):
    sch = _schedule(["D1", "E1", "E2"])
    plan = Plan()
    for x in (300, 700, 1100):
        plan.door((x, 300), 36)
    _tagged(monkeypatch, [_tag("D1", 330, 270, None), _tag("E1", 730, 270, None), _tag("E2", 1130, 270, None)], False)
    pg = plan.read(tmp_path)
    assert _untagged(ppt.census(FLOORS, lambda p: pg, [sch], popen.families([sch]))) == 0


def test_a_door_that_may_be_an_unreached_tags_door_is_not_counted(tmp_path, monkeypatch):
    plan = Plan()
    plan.door((300, 300), 36, text="")                  # prints no width; the tag is beyond reach, within twice it
    plan.door((700, 300), 36)
    plan.door((1100, 300), 36)
    _tagged(monkeypatch, [_tag("D-1", 300, 300 - 90 * PPI, None)], False)
    items = ppt.page_items(plan.read(tmp_path), [_row("D-1", 36.0)], {"door"}, ["D-1"])
    assert sum(i["count"] for i in items if i["class"] == "untagged" and i["counted"]) == 2
    (asked,) = [i for i in items if i["class"] == "untagged" and not i["counted"]]
    assert asked["count"] == 1 and "D-1" in asked["detail"]


def test_a_door_printing_its_own_width_is_not_given_to_a_tag_that_reaches_no_door(tmp_path, monkeypatch):
    plan = Plan()
    for x in (300, 700, 1100):
        plan.door((x, 300), 36)
    _tagged(monkeypatch, [_tag("D-6", 300, 300 - 90 * PPI, None)], False)
    items = ppt.page_items(plan.read(tmp_path), [_row("D-6", 36.0)], {"door"}, ["D-6"])
    assert sum(i["count"] for i in items if i["class"] == "untagged" and i["counted"]) == 3
    assert [i["subject"] for i in items if i["class"] == "tag_no_door"] == ["D-6"]


@pytest.mark.parametrize("second", [((390, 405), "LOBBY"), ((340, 418), "LOBBY"), ((345, 405), "HALL")])
def test_closet_panels_near_an_elevator_lobby_are_not_elevator_doors(tmp_path, monkeypatch, second):
    plan = Plan()
    for x, y in ((300, 300), (330, 305)):
        plan.leaf((x, y), (x + 34 * PPI, y))
    plan.text((330, 405), "ELEVATOR")
    plan.text(*second)
    plan.door((700, 300), 36)
    _tagged(monkeypatch, [_tag("D-4", 730, 270, None)], False)
    items = ppt.page_items(plan.read(tmp_path), [_row("D-4", 36.0)], {"door"}, ["D-4"])
    if second[1] == "LOBBY":
        assert not [i for i in items if i["class"] == "elevator" and i["count"]]
        assert _untagged(items) >= 1                   # named, never dropped


def test_panels_with_a_wall_between_them_and_the_label_are_not_the_shafts(tmp_path, monkeypatch):
    plan = Plan()
    for x, y in ((300, 300), (330, 305)):
        plan.leaf((x, y), (x + 34 * PPI, y))
    plan.page.draw_line((200, 340), (500, 340), width=1.9)
    plan.page.draw_line((200, 348), (500, 348), width=1.9)
    plan.text((340, 380), "ELEVATOR")
    _tagged(monkeypatch, [], False)
    items = ppt.page_items(plan.read(tmp_path), [_row("D-4", 36.0)], {"door"}, ["D-4"])
    assert not [i for i in items if i["class"] == "elevator" and i["count"]]


@pytest.mark.parametrize("cell", ['(2) 3\'-0"', 'PR 3\'-0"', '2 @ 3\'-0"', 'PAIR 3\'-0"', '3\'-0" PR', '6\'-0"'])
def test_a_pair_the_schedule_words_as_a_pair_is_one_door(tmp_path, cell):
    sch = _schedule(["D1", "D2"])
    sch["rows"][0][1] = cell
    fams = popen.families([sch])
    plan = Plan()
    plan.door((300, 300), 36, turn=90, text="")
    plan.leaf((405, 300), (405, 351), thick=-1.9)
    plan.swing((405, 300), 36 * PPI, 180, -1)
    plan.oval((325, 320), "D1")
    plan.oval((380, 320), "D1")
    plan.door((700, 300), 36)
    plan.oval((725, 250), "D2")
    pg = plan.read(tmp_path)
    popen.prove_marks(fams, [pg])
    got = popen.floor_records(pg, fams, None, "sheet scope")
    assert sorted(r["tag"] for r in got["records"]["DOOR SCHEDULE"]) == ["D1", "D2"]


@pytest.mark.parametrize("label,mark", [(None, None), ("BEDROOM", "7")])
def test_a_row_that_names_a_place_needs_that_place(tmp_path, monkeypatch, label, mark):
    plan = Plan()
    plan.door((300, 300), 36, turn=90, text="")
    plan.leaf((405, 300), (405, 351), thick=-1.9)
    plan.swing((405, 300), 36 * PPI, 180, -1)
    if label:
        plan.text((355, 420), label)
    _tagged(monkeypatch, [_tag('36"', 325, 320), _tag('36"', 380, 320)], True)
    rows = [_row("1", 36.0), _row("7", None, "BEDROOM CLOSET DOUBLE DOOR")]
    (pair,) = [i for i in ppt.page_items(plan.read(tmp_path), rows, {"door"}) if i["class"] == "width"]
    assert pair["subject"] == 'pair of 36" doors' and pair["mark"] == mark
    if mark is None:
        assert "cannot be said" in pair["detail"]


def _layer_record(box, tag=None):
    return {"tag": tag, "symbol_bbox": box}


def test_a_layered_sheet_lists_only_the_doors_the_layer_path_does_not(tmp_path, monkeypatch):
    plan = Plan()
    for x in (300, 700, 1100):
        plan.door((x, 300), 36)
    pg = plan.read(tmp_path)
    _tagged(monkeypatch, [], True)
    rows, marks = [_row("D-1", 36.0)], ["D-1"]

    def untagged(records):
        return _untagged(ppt.page_items(pg, rows, {"door"}, marks, records))
    assert untagged([]) == 3
    boxes = [(x - 5, 240, x + 60, 310) for x in (300, 700, 1100)]
    assert untagged([_layer_record(boxes[0])]) == 2                    # a symbol no tag names
    assert untagged([_layer_record(boxes[0]), _layer_record(boxes[1], "D-1")]) == 1
    assert untagged([_layer_record(b) for b in boxes]) == 0
    assert untagged([_layer_record((295, 240, 760, 310))]) == 2        # one symbol lists one door, not the two in it


def test_a_symbol_round_a_tagged_door_does_not_list_the_untagged_door_beside_it(tmp_path, monkeypatch):
    plan = Plan()
    for x in (300, 370):
        plan.door((x, 300), 36)
    pg = plan.read(tmp_path)
    _tagged(monkeypatch, [_tag("D-1", 318, 270, None)], True)
    found, _why = ppt.drawn_doors(pg, [_tag("D-1", 318, 270, None)], ["D-1"])
    assert sorted(bool(o["tags"]) for o in found) == [False, True]
    round_both = (min(o["box"][0] for o in found), 240, max(o["box"][2] for o in found), 310)
    assert ppt.listed_already(found, [_layer_record(round_both)]) == set()


def test_a_dimension_line_and_the_car_inside_a_shaft_are_not_a_wall(tmp_path, monkeypatch):
    plan = Plan()
    for x, y in ((300, 300), (330, 305)):
        plan.leaf((x, y), (x + 34 * PPI, y))
    plan.page.draw_line((250, 370), (430, 315), width=0.3)          # a dimension across the car
    plan.page.draw_line((270, 318), (420, 318), width=0.3)          # the car's own side
    plan.text((340, 380), "ELEVATOR")
    plan.door((700, 300), 36)
    _tagged(monkeypatch, [], False)
    items = ppt.page_items(plan.read(tmp_path), [_row("D-4", 36.0)], {"door"}, ["D-4"])
    assert [i["count"] for i in items if i["class"] == "elevator"] == [1]
