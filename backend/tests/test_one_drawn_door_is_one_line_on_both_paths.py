"""On a plan with tag layers one drawn door is one line, whichever way it is found: by its schedule tag, by a width tag,
as a symbol no tag names, or from the drawing. The totals expected are the doors drawn. Synthetic drawings only.
Run alone: python -m pytest tests/test_one_drawn_door_is_one_line_on_both_paths.py"""
import random

import pytest

from lib import plan_openings as popen
from lib import plan_plan_tags as ppt
from test_a_door_is_counted_where_it_is_drawn import Plan

FAMS = {"DOOR SCHEDULE": {"tags": ["D3"], "kind": "door", "shapes": {"D3": "oval"}, "sheet": "A-601"}}


class Layered(Plan):
    """Doors on a door layer, tags on a door tag layer."""

    def __init__(self):
        super().__init__("XR|A-Door")
        self.iden = self.doc.add_ocg("XR|A-Door-Iden")

    def tag(self, at, words):
        doors, self.oc = self.oc, self.iden
        shape, self.page.new_shape = self.page.new_shape, lambda: _On(shape(), self.iden)
        try:
            self.oval(at, words)
        finally:
            self.oc, self.page.new_shape = doors, shape


class _On:
    def __init__(self, shape, oc):
        self.shape, self.oc = shape, oc

    def finish(self, **kw):
        self.shape.finish(oc=self.oc, **kw)

    def __getattr__(self, name):
        return getattr(self.shape, name)


def _count(plan, tmp_path):
    page = plan.read(tmp_path)
    fams = {k: dict(v) for k, v in FAMS.items()}
    records = popen.floor_records(page, fams, None, "t")["records"]["DOOR SCHEDULE"]
    items = ppt.page_items(page, [], {"door"}, [], records)
    of = lambda cls: sum(i["count"] for i in items if i["class"] == cls)  # noqa: E731
    return {"schedule": sum(r["tag"] == "D3" for r in records), "width": of("width"),
            "untagged": sum(r["tag"] is None for r in records) + of("untagged")}, (records, items)


def _draw(plan, x, y, kind):
    """One place on the plan; -> the doors drawn there, by how each is named."""
    if kind == "width":
        plan.door((x, y), 36, text="")
        plan.tag((x + 27, y + 76), '36"')
        return ["width"]
    if kind == "schedule":
        plan.door((x, y), 36, text="")
        plan.tag((x + 27, y + 76), "D3")
        return ["schedule"]
    if kind == "untagged":
        plan.door((x, y), 30)
        return ["untagged"]
    # a width-tagged door and an untagged one drawn touching it: one symbol on the layer, two doors
    plan.door((x, y), 36, text="")
    plan.tag((x + 12, y + 76), '36"')
    plan.door((x + 54.5, y), 30)
    return ["width", "untagged"]


@pytest.mark.parametrize("seed", range(20))
def test_the_totals_are_the_doors_drawn(seed, tmp_path):
    rng = random.Random(seed)
    plan, drawn = Layered(), []
    kinds = [rng.choice(["width", "schedule", "untagged", "beside"]) for _ in range(rng.randint(2, 6))]
    kinds += ["width", "schedule"]                      # most of a plan's doors are tagged
    for i, kind in enumerate(kinds):
        drawn += _draw(plan, 150 + 300 * (i % 4), 150 + 300 * (i // 4), kind)
    got, seen = _count(plan, tmp_path)
    assert got == {k: drawn.count(k) for k in ("schedule", "width", "untagged")}, (seed, kinds, seen)


def test_a_door_counted_by_its_width_tag_is_not_also_a_symbol_no_tag_names(tmp_path):
    plan = Layered()
    for i in range(3):
        _draw(plan, 150 + 300 * i, 150, "width")
    got, (records, _items) = _count(plan, tmp_path)
    assert got == {"schedule": 0, "width": 3, "untagged": 0} and records == [], (got, records)


def test_a_mark_with_no_door_beside_it_says_it_may_be_one_counted_by_its_width():
    from lib import plan_takeoff_plain as plain

    mark = [{"text": "D-5", "x": 10.0, "y": 10.0}]
    said = ppt.tags_with_no_door(mark, True)[0]["detail"]
    assert said == "D-5 (1): no door drawn beside the mark. It may be one of the doors counted by its width."
    assert plain.short_reason("Doors & windows", said + " (sheet A-101.00)") == said     # kept whole, not "not confirmed"
    alone = ppt.tags_with_no_door(mark)[0]["detail"]
    assert alone == "D-5 (1): no door drawn beside the mark. Check the plan at the mark."
    assert plain.short_reason("Doors & windows", alone + " (sheet A-101.00)") == alone


def test_the_mark_line_on_a_plan_that_also_tags_by_width(tmp_path):
    plan = Layered()
    for i in range(3):
        _draw(plan, 150 + 300 * i, 150, "width")
    plan.tag((900, 700), "D-5")                          # a mark with no door in reach
    page = plan.read(tmp_path)
    items = ppt.page_items(page, [], set(), [], [])
    assert [i["detail"] for i in items if i["class"] == "tag_no_door"] == [
        "D-5 (1): no door drawn beside the mark. It may be one of the doors counted by its width."]
    assert sum(i["count"] for i in items if i["class"] == "width") == 3
