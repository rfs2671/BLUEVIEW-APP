"""Two units side by side, each with its tag, are two. One tag read twice, and one unit whose tag is printed twice, are one."""
from unittest.mock import patch

import pytest

from lib import plan_takeoff as T

TAG = "PTAC-7"


def read(x, y, text=TAG, w=26.0, h=8.0):
    return (text, x + w / 2, y + h / 2, (x, y, x + w, y + h))


def unit(x, y, w=20.0, h=9.0):
    """a drawn unit: a box"""
    return {"points": [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], "layer": "0", "colour": (0, 0, 0)}


def count(reads, units, tags=(TAG,)):
    from lib import plan_symbols
    with patch("lib.plan_ocr.probe", lambda: (True, "")), patch.object(T, "load_sheet", lambda pg: {"segs": [], "words": [], "corners": []}), \
            patch.object(T, "symbol_objects", lambda pg: units), patch.object(plan_symbols, "MIN_SYMBOL_IN", 3.0):
        return T.run_takeoff(None, object(), list(tags), {}, [], 56.0, reads=reads, unplaced_reason="refused: counted at sheet scope", exact_only=True)


SIDE = [read(100, 100), read(131, 100)]                      # 31 points apart: one label's reach is 36
PAIR = [unit(103, 85), unit(134, 85)]


def test_two_units_each_with_its_tag_are_two():
    res = count(SIDE, PAIR)
    assert res["total"] == 2 and res["twins"] == 1
    assert sorted(r["label_text"] for r in res["records"]) == [TAG, TAG]             # each with its own print
    assert len({r["label_box"] for r in res["records"]}) == 2 and len({r["symbol_bbox"] for r in res["records"]}) == 2


def test_one_over_the_other_too():
    assert count([read(100, 100), read(100, 130)], [unit(130, 100), unit(130, 130)])["total"] == 2


def test_three_in_a_row_are_three():
    assert count(SIDE + [read(162, 100)], PAIR + [unit(165, 85)])["total"] == 3


@pytest.mark.parametrize("reads, units", [
    ([read(100, 100), read(101.5, 100.4)], PAIR),                                    # one print, read in two pictures
    ([read(100, 100), read(104, 106)], PAIR),                                        # and not read at quite the same place
    ([read(100, 100), read(100, 130)], [unit(103, 85)]),                             # the tag printed twice beside one unit
    ([read(100, 100), read(100, 130)], [unit(103, 85), unit(103, 141, 31, 3)]),      # ... and something else beside the second
    ([read(100, 100), read(100, 130)], [unit(103, 85), unit(103, 190)]),             # ... and a unit further off that has no tag
    ([read(100, 100), read(131, 100, "PTAC-")], PAIR),                               # the second is not read whole
    ([read(100, 100), read(131, 100, "PTAC-71")], PAIR),                             # it is another tag
    ([read(100, 100), read(131, 100, "PTAC-7 PTAC-7")], PAIR),                       # a line that says it twice
], ids=["read twice", "read twice a little off", "printed twice", "something else drawn", "a unit further off", "not whole", "another tag", "a line of tags"])
def test_what_is_not_proven_to_be_two_stays_one(reads, units):
    res = count(reads, units)
    assert res["total"] == 1 and not res["twins"]


def test_the_second_symbol_is_not_another_tags():
    """the tag printed twice, and beside it a unit of another type that has a tag of its own"""
    reads = [read(100, 100), read(100, 130), read(100, 165, "PTAC-9")]
    assert count(reads, [unit(103, 85), unit(103, 150)], (TAG, "PTAC-9"))["by_tag"] == {TAG: 1, "PTAC-9": 1}


def test_the_sheets_own_number_of_labels_goes_with_it():
    """what the rows are checked against (payload.mech_count) counts the second unit too, so the sheet does not contradict itself"""
    import inspect
    from lib import plan_glyph_pass
    src = inspect.getsource(plan_glyph_pass.run_pass)
    assert src.count("mech_count(mech_p, reads, name, fam) + (res.get(\"twins\") or 0)") == 2
