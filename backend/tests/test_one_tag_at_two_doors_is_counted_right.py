"""ONE TAG AT TWO DOORS. A pair of leaves with one tag is one door. Two single doors side by side with one tag between them
are two doors: the tag counts one, the number says "at least", and the other is listed with its place and its drawn width.
It is never dropped and never counted in the type by guess, whatever lines run from the tag."""
import os
import sys

import pytest

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]

from door_sheet import MODES, Read, Sheet, schedule  # noqa: E402

LIST = schedule({"D-1": "3'-0\"", "D-2": "PAIR 3'-0\""})


def _two_doors(mode, second=36, leaders=0):
    s = Sheet(mode)
    for k in range(3):
        s.cell(300 + 600 * k, 500).door(36, None, "D-1")
    s.cell(300, 1000)
    x = 36 + 14
    s.wall(-30, 0)
    s.wall(36, x)
    s.wall(x + second, x + second + 30)
    s.door(36, walls=False)
    s.door(second, x=x, hand=-1, walls=False)
    mid = (x + 36) / 2
    s.oval(mid, 62, "D-1")
    if leaders:
        s.line((mid + 9, 58), (x + second - 10, 20), "iden", 0.3)
        s.line((mid - 9, 58), (10, 20), "iden", 0.3)
    return s


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("second, leaders", ((36, 0), (36, 2), (30, 0)))
def test_two_single_doors_with_one_tag(tmp_path, mode, second, leaders):
    got = Read(_two_doors(mode, second, leaders).read(tmp_path), [LIST])
    assert not got.order and got.at_least_widths.get("D-1 door") == 4, got.page.rows
    left = [x for x in got.left if x.startswith("1 door has no tag")]
    assert len(left) == 1 and 'drawn about 36" wide' in left[0] and "at the middle left of the sheet" in left[0], got.left


@pytest.mark.parametrize("mode", MODES)
def test_a_pair_with_one_tag_is_one_door(tmp_path, mode):
    s = Sheet(mode)
    s.cell(300, 500).pair(36, None, "D-2")
    s.cell(1000, 500).pair(36, None, "D-2")
    s.cell(300, 1000).door(36, None, "D-1")
    got = Read(s.read(tmp_path), [LIST])
    assert got.order == {"D-1 door": 1, "D-2 door": 2}, (got.page.rows, got.left)
