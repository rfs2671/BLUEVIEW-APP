"""On a plan with tag layers, one drawn window is one line: a window too wide to be picked up as the symbol beside its
tag is still that tag's window, and is not listed again as a symbol no tag names. Synthetic drawings only.
Run alone: python -m pytest tests/test_one_drawn_window_is_one_line.py"""
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from test_review_1136e_layered_census import TAGL, _box, page, word  # noqa: E402
from lib import plan_openings as op  # noqa: E402


GLAZ, DOORL = "XR FLOOR PLANS|A-Glaz", "XR FLOOR PLANS|A-Door"
FAMS = {"WINDOW SCHEDULE": {"tags": ["W1"], "kind": "window", "shapes": {"W1": "hexagon"}, "sheet": "A-601"},
        "DOOR SCHEDULE": {"tags": ["D3"], "kind": "door", "shapes": {"D3": "hexagon"}, "sheet": "A-601"}}


def _tag(x, y, mark):
    return [word(mark, x - 6, y - 3, x + 6, y + 3)], [_box(TAGL, x - 12, y - 8, x + 12, y + 8)]


def _rows(got, name):
    return got["records"][name]


@pytest.mark.parametrize("seed", range(30))
def test_every_drawn_window_is_one_row(seed):
    rng = random.Random(seed)
    words, draws, windows = [], [], rng.randint(1, 4)
    unnamed = 0
    for k in range(windows):
        x, y = 150 + 320 * k, 400
        wide = rng.choice([36, 60, 108, 120])
        draws.append(_box(GLAZ, x - wide / 2, y, x + wide / 2, y + 15))
        if rng.random() < 0.75:
            w_, d_ = _tag(x + rng.uniform(-20, 20), y + 15 + rng.uniform(12, 30), "W1")
            words += w_
            draws += d_
        else:
            unnamed += 1
        if rng.random() < 0.6:                     # a door with its own tag, near enough to be looked at
            draws.append(_box(DOORL, x - 120, y - 40, x - 96, y + 40))
            w_, d_ = _tag(x - 108, y - 60, "D3")
            words += w_
            draws += d_
    got = op.floor_records(page(words, draws), FAMS, None, "t")
    rows = _rows(got, "WINDOW SCHEDULE")
    assert len(rows) == windows, (seed, [(r["tag"], r["how"]) for r in rows])
    assert sum(r["tag"] == "W1" for r in rows) == windows - unnamed
    for d in _rows(got, "DOOR SCHEDULE"):
        assert d["tag"] == "D3" and d["how"] == "t", d["how"]     # its own door, not one refused as another's


def test_a_window_no_tag_names_is_still_listed_beside_a_tagged_one():
    words, draws = _tag(200, 440, "W1")
    draws += [_box(GLAZ, 146, 400, 254, 415), _box(GLAZ, 600, 400, 708, 415)]
    rows = _rows(op.floor_records(page(words, draws), FAMS, None, "t"), "WINDOW SCHEDULE")
    assert sorted(str(r["tag"]) for r in rows) == ["None", "W1"]
