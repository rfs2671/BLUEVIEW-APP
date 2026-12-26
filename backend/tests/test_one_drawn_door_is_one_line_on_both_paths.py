"""On a plan with tag layers one drawn door is one line, whichever way it is found: by its schedule tag, by a width tag,
as a symbol no tag names, or from the drawing. The totals expected are the doors drawn. Synthetic drawings only.
Run alone: python -m pytest tests/test_one_drawn_door_is_one_line_on_both_paths.py"""
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as popen  # noqa: E402
from lib import plan_plan_tags as ppt  # noqa: E402
from test_a_door_is_counted_where_it_is_drawn import Plan  # noqa: E402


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
    assert said == "D-5 (1): no door could be read at this mark. It may be one of the doors counted by its width."
    assert plain.short_reason("Doors & windows", said + " (sheet A-101.00)") \
        == said + " (sheet A-101.00)"                                       # kept whole, not "not confirmed"
    alone = ppt.tags_with_no_door(mark)[0]["detail"]
    assert alone == "D-5 (1): no door could be read at this mark. Check the plan at the mark."
    assert plain.short_reason("Doors & windows", alone + " (sheet A-101.00)") == alone + " (sheet A-101.00)"


def test_the_mark_line_on_a_plan_that_also_tags_by_width(tmp_path):
    plan = Layered()
    for i in range(3):
        _draw(plan, 150 + 300 * i, 150, "width")
    plan.tag((900, 700), "D-5")                          # a mark with no door in reach
    page = plan.read(tmp_path)
    items = ppt.page_items(page, [], set(), [], [])
    assert [i["detail"] for i in items if i["class"] == "tag_no_door"] == [
        "D-5 (1): no door could be read at this mark. It may be one of the doors counted by its width (at the middle of the "
        "sheet)"]
    assert sum(i["count"] for i in items if i["class"] == "width") == 3


# ── a symbol is explained only when all of its door-like ink is ───────────

def _unknown(plan, x, y, way):
    """A door drawn in a style the reader does not know (no thin closed leaf), touching the symbol at (x, y)."""
    if way == "line and arc":            # the leaf one line, with its swing
        plan.line((x, y), (x + 45, y))
        plan.swing((x, y), 45, 0, 1)
    elif way == "arc alone":
        plan.swing((x, y), 45, 0, 1)
    else:                                # a leaf-length line from a jamb
        plan.line((x, y), (x + 32, y + 32))


#: where a neighbour's symbol starts so that it touches a door hinged at (0, 0) without standing in its swing
BESIDE = [(54.5, 0), (-45, -0.5)]


@pytest.mark.parametrize("seed", range(30))
def test_drawn_doors_are_each_counted_or_their_symbol_is_named(seed, tmp_path):
    rng = random.Random(seed)
    plan, hidden = Layered(), []
    for i in range(rng.randint(2, 4)):
        x, y = 200 + 400 * i, 200
        _draw(plan, x, y, rng.choice(["width", "schedule"]))
        others = rng.choice([0, 0, 1, 2])
        for k in range(others):
            dx, dy = BESIDE[k]
            _unknown(plan, x + dx, y + dy, rng.choice(["line and arc", "arc alone", "line"]))
        hidden.append(others)
    got, (records, items) = _count(plan, tmp_path)
    assert got["width"] + got["schedule"] == len(hidden), (seed, got)
    named = [p for i in items if i["class"] == "may_hold" for p in i["places"]]
    loose = [r["symbol_bbox"] for r in records if r["tag"] is None]
    loose += [p for i in items if i["class"] in ("untagged", "unread_door") for p in i["places"]]
    for i, others in enumerate(hidden):
        here = lambda b: 200 + 400 * i - 120 < (b[0] + b[2]) / 2 < 200 + 400 * i + 180  # noqa: E731
        names, read = sum(map(here, named)), sum(map(here, loose))
        # every door drawn beside the tagged one is counted, or the symbol is named, once
        assert names <= (1 if others else 0) and (read >= others or names == 1), (seed, i, others, read, names, items)


@pytest.mark.parametrize("kind", ["width", "schedule"])
def test_a_threshold_drawn_across_the_wall_is_the_doors_own_ink(kind, tmp_path):
    plan = Layered()
    _draw(plan, 300, 200, kind)
    for x in (300, 291):                                  # both faces of the wall, behind the open leaf
        plan.line((x, 200), (x, 254))
    _got, (_records, items) = _count(plan, tmp_path)
    assert not [i for i in items if i["class"] == "may_hold"], items


def test_the_symbol_to_check_is_said_whole_in_the_takeoff():
    from lib import plan_takeoff_plain as plain

    for said in ("A door symbol at this place may hold another door. Check the plan.",
                 "3 door symbols on this sheet may each hold another door. Check the plan."):
        said += " (sheet A-101.00)"
        assert plain.short_reason("Doors & windows", said) == said
