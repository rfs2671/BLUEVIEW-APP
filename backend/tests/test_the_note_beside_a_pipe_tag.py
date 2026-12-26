"""The note beside a round pipe tag, drawn as strokes: which words are the tag's own, and how few of them are read."""
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash_rooms as R  # noqa: E402
from lib import plan_stacks as S  # noqa: E402
from lib import plan_stacks_notes as N  # noqa: E402

H = 6.0
#: letters as strokes in a box 0..0.6 wide and 0..1 high (y up)
FONT = {"U": [[(0, 1), (0, 0), (.6, 0), (.6, 1)]], "P": [[(0, 0), (0, 1), (.6, 1), (.6, .5), (0, .5)]], "D": [[(0, 0), (0, 1), (.4, 1), (.6, .5), (.4, 0), (0, 0)]],
        "N": [[(0, 0), (0, 1), (.6, 0), (.6, 1)]], "&": [[(.6, 0), (0, .8), (.3, 1), (.4, .8), (0, .2), (.3, 0), (.6, .4)]], "4": [[(.4, 0), (.4, 1), (0, .3), (.6, .3)]],
        '"': [[(.2, .8), (.2, 1)], [(.4, .8), (.4, 1)]], "F": [[(0, 0), (0, 1), (.6, 1)], [(0, .5), (.4, .5)]], "R": [[(0, 0), (0, 1), (.6, 1), (.6, .5), (0, .5), (.6, 0)]],
        "O": [[(0, 0), (0, 1), (.6, 1), (.6, 0), (0, 0)]], "M": [[(0, 0), (0, 1), (.3, .5), (.6, 1), (.6, 0)]], "V": [[(0, 1), (.3, 0), (.6, 1)]]}


def write(text, x, y, h=H, shake=0.0, rnd=None):
    """Strokes of the text from x on, its middle at y (y down), and where it ends."""
    out = []
    for ch in text:
        if ch == " ":
            x += 0.5 * h
            continue
        for pl in FONT[ch]:
            out.append([(x + px * h + (rnd.uniform(-shake, shake) if rnd else 0), y + (0.5 - py) * h + (rnd.uniform(-shake, shake) if rnd else 0)) for px, py in pl])
        x += 0.8 * h
    return out, x - 0.2 * h


def width(text):
    return write(text, 0, 0)[1]


def tag(x=100.0, y=100.0, r=9.0, start=(100.0, 91.0), **notes):
    polys = {"left": [], "right": []}
    for side, lines in notes.items():
        for text, dy, gap in lines:
            at = x + r + gap if side == "right" else x - r - gap - width(text)
            polys[side] += write(text, at, y + dy)[0]
    return {"x": x, "y": y, "r": r, "note_polys": polys, "leaders": [{"path": [start, (start[0], start[1] - 30)], "stack": {"x": 1}}]}


WORDS = N.Words()
KNOWN = {WORDS.put(write(w, 0, 0)[0]): w for w in ("UP", "DN", "UP&DN", '4"', "FROM", "ROOF")}


@pytest.fixture(autouse=True)
def pictures_say_which_strokes_they_show(monkeypatch):
    monkeypatch.setattr(S, "note_image", lambda polys, **_k: (KNOWN.get(WORDS.put(polys), "").encode(), 0.0))


class Reader:
    """Reads a picture by the strokes it was drawn from: the truth, for the words it is told to know."""

    def __init__(self, unknown=()):
        self.n, self.unknown = 0, unknown

    def __call__(self, png):
        self.n += 1
        text = png.decode()
        return [(1, 1, "" if text in self.unknown else text, 0.9)]


def read(*tags, **kw):
    rd = Reader(**kw)
    N.read_notes(tags, rd)
    return [t.get("note") for t in tags], rd.n


def test_the_note_stands_on_the_side_the_line_does_not_leave_from():
    # the line leaves at the right: the lettering there is the next tag's
    t = tag(start=(109.0, 100.0), left=[('4" UP', 0, 3)], right=[('4" DN', 0, 3)])
    (note,), _n = read(t)
    assert note == {"left": '4" UP'} and R.ocr_way({"note_ocr": note}) == "up"
    (note,), _n = read(tag(start=(91.0, 100.0), left=[('4" UP', 0, 3)], right=[('4" DN', 0, 3)]))
    assert note == {"right": '4" DN'}


def test_a_line_that_leaves_at_the_top_leaves_both_sides_open():
    (note,), _n = read(tag(left=[('4" UP', 0, 3)], right=[('4" DN', 0, 3)]))
    assert R.ocr_way({"note_ocr": note}) == "unclear"


def test_the_next_tags_note_past_a_gap_is_not_this_ones():
    t = tag(right=[('4" UP', 0, 3), ('4" DN', 0, 3 + width('4" UP') + 2.2 * H)])
    (note,), _n = read(t)
    assert note == {"right": '4" UP'}


def test_two_lines_are_read_top_to_bottom():
    (note,), _n = read(tag(right=[('4" UP', -4.5, 3), ('4" DN', 4.5, 3)]))
    assert note == {"right": '4" UP 4" DN'} and R.ocr_way({"note_ocr": note}) == "unclear"


def test_a_long_word_nobody_could_read_takes_the_up_beside_it_away():
    (note,), _n = read(tag(right=[("UP FROM", 0, 3)]), unknown=("FROM",))
    assert note == {"right": "UP UNREAD"} and R.ocr_way({"note_ocr": note}) == ""
    (note,), _n = read(tag(right=[('4" UP', 0, 3)]), unknown=('4"',))
    assert R.ocr_way({"note_ocr": note}) == "up"


def test_a_tag_whose_line_reaches_no_pipe_costs_nothing():
    t = tag(right=[('4" UP', 0, 3)])
    t["leaders"][0]["stack"] = None
    (note,), n = read(t)
    assert note is None and n == 0 and "note_polys" not in t


def test_the_same_word_is_read_once_however_the_file_rounds_it():
    rnd = random.Random(4)
    tags = []
    for k in range(60):
        t = tag(x=100.0 + 50 * k)
        word = ("UP", "DN", "UP&DN")[k % 3]
        t["note_polys"]["right"] = write(word, t["x"] + 12.0, 100.0, shake=0.0 if k < 3 else 0.12, rnd=rnd)[0]
        t["leaders"] = [{"path": [(t["x"], 91.0), (t["x"], 60.0)], "stack": {"x": 1}}]
        tags.append(t)
    notes, n = read(*tags)
    assert n == 3 and [q["right"] for q in notes] == [("UP", "DN", "UP&DN")[k % 3] for k in range(60)]


@pytest.mark.parametrize("a", sorted(FONT))
def test_two_different_letters_are_never_one_word(a):
    w = N.Words()
    ids = {b: w.put(write(b + "P", 0, 0)[0]) for b in FONT}
    assert len(set(ids.values())) == len(FONT), a
