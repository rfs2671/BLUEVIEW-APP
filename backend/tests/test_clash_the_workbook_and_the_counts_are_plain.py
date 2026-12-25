"""The workbook names the drawings in words and calls no floor "checked" that was not; a pipe is counted once: in a wall, or undecided, never both."""
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash as C                     # noqa: E402
from lib import plan_clash_rooms as R               # noqa: E402

openpyxl = pytest.importorskip("openpyxl")


def test_no_program_word_and_no_floor_called_checked_in_the_workbook():
    pay = {"status": "ready", "items": [{"status": "flag", "track": "filed", "level": "2", "where": "Column", "a": "Pipe", "b": "Column", "note": "n", "title": "Pipe in a column", "place": "Column"}],
           "inconsistencies": [{"track": "post_co", "level": "2", "where": "w", "note": "n"}], "not_checked": [{"what": "x", "why": "y", "track": "filed", "level": "2"}],
           "floors": [{"text": "Floor 2: not checked, no structural plan was read", "track": "filed", "status": "none"}],
           "sheets_compared": [{"sheet": "P-1", "state": "compared", "track": "filed"}], "comparisons": [{"track": "filed", "done": ["x"], "not_done": []}], "summary": {}}
    wb = openpyxl.load_workbook(io.BytesIO(C.xlsx_bytes(pay)))
    said = [str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None]
    assert not [s for s in said if s in ("filed", "post_co", "Track") or "Floor checked" in s]
    assert "City-filed drawings" in said


def test_a_pipe_nobody_could_place_is_not_called_in_a_wall():
    """A small box standing by itself may be a chase or a fixture: the pipes in it are undecided, and only that."""
    import numpy as np
    ppi = 1.5
    box = [(0, 0, 24, 0), (0, 6, 24, 6), (0, 0, 0, 6), (24, 0, 24, 6)]
    S = np.array([[300 + a * ppi, 300 + b * ppi, 300 + c * ppi, 300 + d * ppi] for a, b, c, d in box])
    rows = [{"_xy": (300 + x * ppi, 300 + 3 * ppi), "tag_id": f"S-{n}", "footprint_arch": {"x": 300 + x * ppi, "y": 304.5, "r": 2.0}} for n, x in enumerate((8, 16))]
    g = R.read_group(S, np.zeros((0, 4)), rows, [], ppi, [], S)
    assert len(g["unsure"]) == 2
    assert [p["where"] for p in g["places"]] == ["unknown", "unknown"]
