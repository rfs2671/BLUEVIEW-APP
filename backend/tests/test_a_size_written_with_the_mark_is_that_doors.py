"""The size written with a door's own mark, 36" x 84", is that door's: a closet's depth or a counter's length that happens to be drawn over the same place
is not asked about, and "30-INCH ADJUST" is a counter that moves. Every drawing is generated.
Run alone: python -m pytest tests/test_a_size_written_with_the_mark_is_that_doors.py"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytest.importorskip("fitz")

import test_one_gate_for_every_door_size as gate  # noqa: E402

SCHEDULE = "3'-0\" x 7'-0\""


def _beside_another(d, depth, whole='36" X 84"', far=0.0, drawn=None, other=True):
    """D-3's mark and its size stand between its own door and a door with no mark, and a line as long as `depth` is dimensioned at its opening."""
    x, w = 500, (drawn or depth) * d.p
    d.wall(x - 100, x + 160, 500, [(x, x + w)])
    d.door((x, 500), drawn or depth)
    if other:
        d.wall(x - 100, x + 160, 580, [(x, x + w)])
        d.door((x, 580), drawn or depth, stands=90)
    d.tag((x + w / 2, 540), "D-3")
    if whole:
        d.text((x + w / 2 + 14.3 + 0.7 + gate._FONT.text_length(whole, 6.0) / 2 + far, 540), whole, 6.0)       # right beside the mark's outline
    d.line((x, 516), (x + depth * d.p, 516), 0.3)
    for e in (x, x + depth * d.p):
        d.line((e - 3, 519), (e + 3, 513), 0.8)
    d.text((x + depth * d.p / 2, 521), f"{int(depth // 12)}'-{int(depth % 12)}\"", 6.0)


@pytest.mark.parametrize("depth", [24, 28, 30, 38])
@pytest.mark.parametrize("note", ["", gate.VIF])
def test_a_line_drawn_over_the_door_is_not_asked_where_its_size_is_written_with_its_mark(tmp_path, depth, note):
    by, _said, said = gate._d3(tmp_path, lambda d: _beside_another(d, depth), note=note, cell=SCHEDULE)
    assert all(round(b[0]) == 36 for b in by) and "to confirm" not in said and "to settle" not in said, (by, said)


def _held_for_two(monkeypatch):
    """The reader finds an opening nearer the size than the marked door's own: it holds the size back as one that may be either door's, and gives the
    marked door the line dimensioned at it. (On a real plan this is a counter's front, or a closet's back, taken for the opening.)"""
    from lib import plan_printed_widths as pw
    real = pw.ledger

    def ledger(found, words, *a, **k):
        books = real(found, words, *a, **k)
        for b in books:
            whole = [x for x in ([b["own"]] if b["own"] else []) + b["spare"] if "X" in str(x["text"])]
            line = [x for x in ([b["own"]] if b["own"] else []) + b["spare"] if "X" not in str(x["text"])]
            if whole and line:
                x = line[0]
                b["own"] = {"leaves": 1, "width_in": x["v"], "whole": False, "said": None, "text": x["text"], "box": x["box"], "v": x["v"], "fits": True, "dim": True}
                b["spare"] = [dict({k: whole[0][k] for k in ("text", "width_in", "leaves", "v", "said", "box")}, why="either")]
        return books
    monkeypatch.setattr(pw, "ledger", ledger)


@pytest.mark.parametrize("note", ["", gate.VIF])
@pytest.mark.parametrize("depth", [24, 30, 38])
def test_the_size_with_the_mark_wins_over_a_line_the_reader_took_for_the_opening(tmp_path, monkeypatch, depth, note):
    _held_for_two(monkeypatch)
    by, _asked, said = gate._d3(tmp_path, lambda d: _beside_another(d, depth), note=note, cell=SCHEDULE)
    assert all(round(b[0]) == 36 for b in by) and "to confirm" not in said and "to settle" not in said, (by, said)
    # another mark as near the size: whose it is, is not known, and the line is still asked about
    by, _asked, said = gate._d3(tmp_path, lambda d: (_beside_another(d, depth), d.tag((500 + depth * d.p / 2 + 19, 557), "D-1")), note=note, cell=SCHEDULE)
    assert any(round(b[0]) == depth for b in by) or "to confirm" in said, (by, said)


@pytest.mark.parametrize("depth", [24, 30])
def test_without_that_size_or_with_one_far_from_the_mark_the_line_still_counts(tmp_path, depth):
    without = gate._d3(tmp_path, lambda d: _beside_another(d, depth, whole=None), cell=SCHEDULE)
    assert f"{depth // 12}'-{depth % 12}\"" in without[2], without
    far = gate._d3(tmp_path, lambda d: _beside_another(d, depth, far=60), cell=SCHEDULE)
    assert f"{depth // 12}'-{depth % 12}\"" in far[2], far


@pytest.mark.parametrize("text", ["30-INCH ADJUST", '30" ADJUST.', "30-INCH ADJUSTABLE"])
def test_a_counter_that_adjusts_is_no_door_size(tmp_path, text):
    by, asked, said = gate._d3(tmp_path, lambda d: gate._one(d, text, drawn=30), cell=SCHEDULE)
    assert not by and not asked, (by, said)
