"""A box with its two diagonals is a hole on one office's plans and a column on another's. The mark beside it says which: with a column's mark it is a
column, and a pipe in it is a place for the engineer. Without one it stays an opening. Everything is drawn here."""
from __future__ import annotations

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pytest.importorskip("pypdfium2")
from lib import plan_structural_concrete as SC  # noqa: E402
from tests.test_a_place_the_app_cannot_name_is_an_item import check, sheet  # noqa: E402
from tests.test_clash_concrete_rules import stack  # noqa: E402

P = 1.125


def line(a, b, w=0.5):
    return f"0 G {w} w {a[0]:.2f} {a[1]:.2f} m {b[0]:.2f} {b[1]:.2f} l S\n"


def rect(x, y, w, h):
    return f"0 G 0.7 w {x:.2f} {y:.2f} m {x + w:.2f} {y:.2f} l {x + w:.2f} {y + h:.2f} l {x:.2f} {y + h:.2f} l h S\n"


def word(x, y, t, size=7):
    """`t` with its middle at (x, y)."""
    return f"BT 0 g /F1 {size} Tf 1 0 0 -1 {x - 0.27 * size * len(t):.2f} {y + 0.35 * size:.2f} Tm ({t}) Tj ET\n"


def crossed(x, y, w, h):
    return rect(x - w / 2, y - h / 2, w, h) + line((x - w / 2, y - h / 2), (x + w / 2, y + h / 2)) + line((x - w / 2, y + h / 2), (x + w / 2, y - h / 2))


def column(x, y, w=16, h=27):
    """A column the reader knows: an outline with the small pieces of a concrete fill in it."""
    b = rect(x - w / 2, y - h / 2, w, h)
    for k in range(8):
        a, c = x - w / 2 + w * (k + 1) / 9, y - h / 2 + h * ((k * 5) % 8 + 1) / 9
        b += line((a, c), (a + 1, c + .8), .12)
    return b


OTHERS = "".join(column(x, y) + word(x + 20, y, t) for x, y, t in ((150, 150, "C1"), (150, 420, "C2"), (700, 150, "C3")))


def kinds(tmp_path, body, x=500, y=330):
    got = SC.read_concrete(sheet(tmp_path, body))
    return [e["element"] for e in got["elements"] if SC._bbox_of(e["polygon"])[0] <= x <= SC._bbox_of(e["polygon"])[2]
            and SC._bbox_of(e["polygon"])[1] <= y <= SC._bbox_of(e["polygon"])[3]]


@pytest.mark.parametrize("others", ["", OTHERS], ids=["alone", "beside_others"])
@pytest.mark.parametrize("size", [(12, 12), (24, 24), (14, 40)])
def test_a_crossed_box_with_a_columns_mark_is_a_column(tmp_path, others, size):
    w, h = size[0] * P, size[1] * P
    assert kinds(tmp_path, others + crossed(500, 330, w, h) + word(500 + w / 2 + 9, 330, "C7")) == ["column"]


def test_a_pipe_in_it_is_for_the_engineer(tmp_path):
    body = OTHERS + crossed(500, 330, 27, 27) + word(524, 330, "C7")
    got = SC.read_concrete(sheet(tmp_path, body))
    assert got["elements"][-1]["attrs"].get("crossed_box") or any(e["attrs"].get("crossed_box") for e in got["elements"])
    from lib import plan_clash as C
    from tests.test_clash_concrete_rules import PAGES, SCALES, struct
    rows = [struct(e["element"], e["polygon"]) for e in got["elements"]]
    res = C.check_gated(rows, [stack(505, 330, 2.0)], PAGES, scales=SCALES)
    assert [f["frame"]["element"] for f in res["flags"]] == ["column"]


@pytest.mark.parametrize("mark", ["", "SH1", "D4", "OPNG", "A2"])
def test_without_a_columns_mark_it_is_an_opening(tmp_path, mark):
    assert kinds(tmp_path, OTHERS + crossed(500, 330, 27, 27) + (word(526, 330, mark) if mark else "")) == ["slab_opening"]


def test_the_mark_of_the_column_beside_it_does_not_name_a_hole(tmp_path):
    """A duct's hole 10 in from a column whose mark stands between them, nearer to the column; one whose column no reader knew."""
    for col in (column(540, 330), rect(532, 316, 16, 27)):
        assert kinds(tmp_path, OTHERS + crossed(500, 330, 27, 27) + col + word(527, 324, "C7", 4)) == ["slab_opening"]


def test_a_shaft_is_too_large_to_be_a_column(tmp_path):
    assert kinds(tmp_path, OTHERS + crossed(500, 330, 80 * P, 60 * P) + word(500 + 40 * P + 9, 330, "C7")) == ["slab_opening"]


def test_offices_with_marks_of_their_own_letters(tmp_path):
    """Whatever the letters: those beside the columns that were read are the columns' letters."""
    rng = random.Random(4)
    for k in range(4):
        f = rng.choice(["P", "K", "SC", "Q"])
        others = "".join(column(x, y) + word(x + 20, y, f"{f}{n}") for n, (x, y) in enumerate(((150, 150), (150, 420), (700, 150)), 1))
        assert kinds(tmp_path, others + crossed(500, 330, 27, 27) + word(524, 330, f"{f}9")) == ["column"], f


@pytest.mark.parametrize("seed", range(12))
def test_a_hole_with_a_column_standing_in_it_stays_a_hole(tmp_path, seed):
    """No column is drawn in a column: the mark names the one that stands there, and the hole round it is not lost."""
    rng = random.Random(seed)
    w, h = rng.uniform(24, 40) * P, rng.uniform(24, 40) * P
    cw, ch = rng.uniform(11, 14), rng.uniform(15, 26)
    dx, dy = rng.choice([0, w / 2 - 3, -w / 2 + 3]), rng.choice([0, h / 3, -h / 3])
    body = OTHERS + crossed(500, 330, w, h) + column(500 + dx, 330 + dy, cw, ch) + word(500 + w / 2 + 11, 330, "C7")
    got = SC.read_concrete(sheet(tmp_path, body))
    near = [e for e in got["elements"] if abs(SC._bbox_of(e["polygon"])[0] - 500) < 60 and abs(SC._bbox_of(e["polygon"])[1] - 330) < 60]
    assert not any(e["attrs"].get("crossed_box") for e in near)
    assert any(e["element"] == "slab_opening" for e in near)
