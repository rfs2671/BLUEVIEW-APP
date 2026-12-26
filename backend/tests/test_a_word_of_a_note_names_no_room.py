"""A room's word inside a running note ("... ELECTRIC RACEWAYS SHALL BE PROVIDED ... GARAGE ELECTRICAL PANEL ...") is no name of a place."""
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_sleeves as SL  # noqa: E402

NOTE = ["ELECTRIC VEHICLE CHARGING: AT LEAST TWENTY PERCENT OF THE", "PARKING SPACES SHALL BE CAPABLE OF SUPPORTING CHARGERS WITH", "ELECTRIC RACEWAYS TO THE NEAREST", "GARAGE ELECTRICAL PANEL."]
ROOMS = [["RESIDENTIAL LOBBY"], ["ELECTRIC", "METER ROOM"], ["GARAGE"], ["LIVING / DINING ROOM", "14'-0\" x 11'-2\""], ["TRASH ROOM", "FD"], ["BOILER ROOM", "2 HR RATED"]]


def lay(rows, x, y, h=6.0, turn="ltr", centred=False):
    out = []
    for k, text in enumerate(rows):
        wide = 0.6 * h * len(text)
        u = x - (wide / 2 if centred else 0)
        for w in text.split(" "):
            a, b, c, d = u, y + 1.6 * h * k, u + 0.6 * h * len(w), y + 1.6 * h * k + h
            out.append((w, *{"ltr": (a, b, c, d), "btt": (b, 2000 - c, d, 2000 - a), "ttb": (2000 - d, a, 2000 - b, c), "rtl": (3000 - c, 2000 - d, 3000 - a, 2000 - b)}[turn], turn))
            u += 0.6 * h * (len(w) + 1)
    return out


class Page:
    def __init__(self, boxes):
        self.directed_word_boxes = boxes
        self.words = [(t, (x0 + x1) / 2, (y0 + y1) / 2) for t, x0, y0, x1, y1, _d in boxes]

    def close(self):
        pass


def names(boxes):
    return [l["text"] for l in SL.sheet_labels([("t", [{"page_id": "a"}])], lambda _p: Page(boxes), ["a"])["a"]]


@pytest.mark.parametrize("turn", ["ltr", "ttb", "btt", "rtl"])
def test_the_words_of_a_note_are_left_out(turn):
    assert names(lay(NOTE, 300, 300, turn=turn)) == []


@pytest.mark.parametrize("room", ROOMS, ids=lambda r: r[0])
@pytest.mark.parametrize("centred", [True, False])
def test_a_rooms_own_name_stays_whatever_stands_near_it(room, centred):
    alone = names(lay(room, 600, 500, centred=centred))
    assert alone
    assert names(lay(room, 600, 500, centred=centred) + lay(NOTE, 560, 560) + lay(NOTE, 100, 400)) == alone


@pytest.mark.parametrize("seed", range(20))
def test_random_sheets_keep_every_room_and_no_note(seed):
    rnd = random.Random(seed)
    boxes, want = [], []
    for k in range(rnd.randint(2, 6)):
        room = rnd.choice(ROOMS)
        x, y, h, c = 200 + 400 * k, rnd.uniform(100, 500), rnd.choice((4.5, 6.0, 8.0)), rnd.random() < 0.5
        want += names(lay(room, x, y, h, centred=c))
        boxes += lay(room, x, y, h, centred=c)
        boxes += lay(NOTE[rnd.randint(0, 1):], x, y + 200, h)
    assert sorted(names(boxes)) == sorted(want)
