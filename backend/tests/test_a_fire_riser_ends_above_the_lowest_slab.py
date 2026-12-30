"""A sprinkler plan prints UP/DN at a riser on every floor, also on the lowest one, where nothing is under the pipe. Made-up plans, no customer drawing."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_sleeve_duct_and_riser_holes import floors, mark, reasons, sheet  # noqa: E402


def fire(f, note, x=300):
    return sheet(f, [mark(x, 60, note, d=4, tag="FSP-1")], trade="sprinkler")


@pytest.mark.parametrize("note", ['4" STANDPIPE RISER UP/DN', '4" COMBINED FSP/SPKR RISER UP/DN'])
def test_up_and_down_on_the_lowest_floor_is_no_hole_and_is_said(note):
    d = floors([fire("1", note), fire("2", note), fire("3", note)])
    assert not d["1"]["ducts"]
    why, = reasons(d["1"])
    assert "lowest floor" in why and "no hole is drawn" in why
    assert [len(d[f]["ducts"]) for f in "23"] == [1, 1]                            # the floors above keep theirs, once each


def test_a_note_that_says_down_alone_on_the_lowest_floor_still_goes_down():
    d = floors([fire("1", '4" STANDPIPE RISER DN'), fire("2", '4" STANDPIPE RISER UP/DN')])
    assert len(d["1"]["ducts"]) == 1


def test_a_duct_on_the_lowest_floor_is_judged_as_before():
    d = floors([sheet("1", [mark(300, 60, "12X8 UP/DN", 12, 8)]), sheet("2", [mark(300, 60, "12X8 DN", 12, 8)])])
    assert len(d["1"]["ducts"]) == 1 and len(d["2"]["ducts"]) == 1
