"""The mark a structural plan prints at a shear wall (SW1, SW-3B) is given with the place, only where it surely belongs to that wall."""
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import test_every_column_and_wall_ends_in_the_ledger as E  # noqa: E402
from lib import plan_clash_concrete as X  # noqa: E402
from lib import plan_clash_marks as MK  # noqa: E402
from lib import plan_structural_concrete as SC  # noqa: E402
from lib import plan_structure_vs_arch as V  # noqa: E402

K = 1.5


def el(kind, x, y, w, h):
    return {"element": kind, "polygon": [[a * K, b * K] for a, b in E.rect(x, y, w, h)], "attrs": {}}


def mark(text, x, y, way="ltr"):
    """A word round a point, in inches."""
    w, h = (18, 8) if way == "ltr" else (8, 18)
    return (text, (x - w / 2) * K, (y - h / 2) * K, (x + w / 2) * K, (y + h / 2) * K, way)


LONG, UP, FAR, COL = el("shear_wall", 0, 0, 200, 10), el("shear_wall", 500, 0, 10, 150), el("shear_wall", 0, 500, 120, 12), el("column", 900, 900, 12, 24)


def marks(words, els=(LONG, UP, FAR, COL)):
    return SC.wall_marks(types.SimpleNamespace(directed_word_boxes=words), list(els), K)


def test_a_mark_on_or_close_along_its_wall_is_given():
    assert marks([mark("SW1", 100, 5), mark("SW-2", 494, 70, "btt"), mark("SW-3B", 60, 492)]) == {0: "SW1", 1: "SW-2", 2: "SW-3B"}


@pytest.mark.parametrize("words, els", [
    ([mark("SW1", 100, 40)], None),                                          # too far off: it may point elsewhere
    ([mark("SW1", 230, 5)], None),                                           # past the end of the wall
    ([mark("SW2", 494, 70)], None),                                          # beside a wall, but not written along it
    ([mark("SW1", 100, 5), mark("SW1", 60, 506)], None),                     # printed twice
    ([mark("SW1", 60, 5), mark("SW7", 150, 5)], None),                       # two marks at one wall
    ([mark("SW", 100, 5), mark("SWR", 60, 506), mark("5W1", 60, 506)], None),
    ([mark("SW1", 100, -6)], [LONG, el("shear_wall", 0, -30, 200, 10)]),     # another wall is nearly as near
    ([mark("SW1", 100, -6)], [LONG, el("column", 90, -40, 24, 12)]),
    ([mark("SW1", 903, 910)], None),                                         # on a column
])
def test_a_mark_that_could_belong_elsewhere_is_not_given(words, els):
    assert marks(words, els or (LONG, UP, FAR, COL)) == {}


def test_the_place_of_a_pipe_in_a_marked_wall_names_the_wall():
    W = E.rect(0, 0, 200, 10)
    rows = [dict(E.row("shear_wall", W, size=(200, 10), wall_mark="SW1"), track="t")]
    cols = MK.Columns(rows, {"A": 1.0})
    flag = {"track": "t", "concrete": True, "a_sheet": {"page_id": "A"}, "frame": {"element": "shear_wall", "polygon_a": [list(p) for p in W]}, "entries": [{"x": 50, "y": 5}]}
    MK.locate({"flags": [flag]}, [], cols)
    assert flag["wall_mark"] == "SW1"
    assert X._by_mark("Wall, by Bath and Bedroom", ["SW1", None, "SW1"]) == "Wall SW1, by Bath and Bedroom"
    assert X._by_mark("Stair wall, by Corridor", ["SW-2"]) == "Stair wall SW-2, by Corridor"
    assert X._by_mark("Wall, by Bath", ["SW1", "SW2"]) == "Wall, by Bath"      # another floor prints another mark
    assert cols.wall("t", "A", E.rect(0, 0, 200, 12)) is None
    two = MK.Columns(rows + [dict(rows[0], attrs=dict(rows[0]["attrs"], wall_mark="SW9"))], {"A": 1.0})
    assert two.wall("t", "A", W) is None


def test_a_wall_and_a_core_that_differ_are_named_by_their_marks():
    ppi, k = 1.5, 1.5
    at = lambda x, y, w, h: [(a * k, b * k) for a, b in E.rect(x, y, w, h)]     # noqa: E731
    cols = [at(400 * i, 700, 12, 24) for i in range(6)]
    wall = at(100, 0, 240, 10)
    rows = [E.row("column", c, size=(12, 24)) for c in cols] + [E.row("shear_wall", wall, size=(240, 10), wall_mark="SW4")]
    out = E.check(rows, cols + [at(100, 0, 240, 14)], ppi)
    (v,) = [v for v in X.plan_difference_views(out, "t") if v["status"] == "plan_difference"]
    assert "SW4" in v["place"] and v["place"].startswith("Concrete wall"), v["place"]
    assert next(e for e in out["ledger"] if e["element"] == "wall")["tag"] == "SW4"
    assert V._marks_of(rows) == ["SW4"]
