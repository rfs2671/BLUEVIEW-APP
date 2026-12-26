"""A tag printed as a letter word beside a digit word ("S" "36") is ONE printed place; two stacked tags are two, never
three (Codex review of #1136: each letter paired with every nearby number, so a correct count was removed).
Synthetic words only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_tag_symbols as pts  # noqa: E402


def w(text, cx, cy):
    return (text, cx - 3, cy - 4, cx + 3, cy + 4, "ltr")


def test_two_stacked_split_tags_are_two_printed_places():
    boxes = [w("S", 100, 95), w("36", 100, 104), w("S", 100, 115), w("36", 100, 124)]
    assert len(pts._print_hits(boxes, "S36")) == 2


def test_the_unseated_check_counts_two_as_two_too(monkeypatch):
    boxes = [w("S", 100, 95), w("36", 100, 104), w("S", 100, 115), w("36", 100, 124)]
    page = type("P", (), {"drawings": []})()
    monkeypatch.setattr(pts, "word_frame", lambda pg: (boxes, ""))
    got = pts.unseated_labels(page, [], ["S36"])
    assert len(got["S36"]) == 2


def test_one_split_tag_and_one_whole_word_stay_two():
    boxes = [w("S", 100, 95), w("36", 100, 104), w("S36", 300, 50)]
    assert len(pts._print_hits(boxes, "S36")) == 2
