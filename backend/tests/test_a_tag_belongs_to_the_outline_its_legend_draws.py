"""A TAG BELONGS TO THE KIND WHOSE OUTLINE IT IS DRAWN IN, AS THE SET'S OWN LEGEND DRAWS IT.

A plan prints 201 for a door, a room, an apartment and an area; and W1 for a window and a wall type. The outline is what tells
them apart, and a legend says whose it is in words: an outline with a sample mark, and beside it DOOR TAG. Where the legend does
not tell two kinds apart for a mark, the mark is refused by name with that reason; it is never counted for both.

Pages are made up at random: which outline is whose, how many tags, and near misses of the same text in other outlines."""
from __future__ import annotations

import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_openings as O  # noqa: E402
from lib import plan_tag_legend as L  # noqa: E402
from test_a_schedule_mark_is_proven_on_the_plans import FakePage, _poly, diamond, hexagon  # noqa: E402


def box(cx, cy, w, h):
    return [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]


def round_box(cx, cy, w, h, r):
    pts = []
    for ox, oy, a0 in ((cx + w / 2 - r, cy - h / 2 + r, -90), (cx + w / 2 - r, cy + h / 2 - r, 0),
                       (cx - w / 2 + r, cy + h / 2 - r, 90), (cx - w / 2 + r, cy - h / 2 + r, 180)):
        for k in range(7):
            a = math.radians(a0 + 15 * k)
            pts.append((ox + r * math.cos(a), oy + r * math.sin(a)))
    return pts


OUTLINES = {"pill": lambda x, y: round_box(x, y, 22, 10, 4.9), "even round": lambda x, y: round_box(x, y, 19, 17, 5),
            "long box": lambda x, y: box(x, y, 24, 10), "square": lambda x, y: box(x, y, 18, 17),
            "hexagon": lambda x, y: hexagon(x, y, 24, 12), "diamond": lambda x, y: diamond(x, y, 12)}


class Plan(FakePage):
    def __init__(self):
        super().__init__(900.0, 700.0)

    def draw(self, text, x, y, how):
        self.drawings.append(_poly(OUTLINES[how](x, y), (0, 0, 0)))
        return self.word(text, x, y)

    def legend(self, rows, x=700.0, y=60.0):
        for text, how, says in rows:
            self.draw(text, x, y, how)
            at = x + 22
            for w in says.split():
                self.directed_word_boxes.append((w, at, y - 3, at + 4.0 * len(w), y + 3, "ltr"))
                at += 4.0 * len(w) + 2.5
            y += 26
        return self


def spots(rng):
    out = [(60 + 50 * i, 60 + 40 * j) for i in range(11) for j in range(14)]
    rng.shuffle(out)
    return out


def fams(numbers=(), windows=()):
    out = {}
    if numbers:
        out["DOOR SCHEDULE"] = {"kind": "door", "tags": [], "numeric": list(numbers), "shapes": {}, "sheet": "A-400"}
    if windows:
        out["WINDOW SCHEDULE"] = {"kind": "window", "tags": list(windows), "numeric": [], "shapes": {}, "sheet": "A-401"}
    return out


def counted(page, f):
    family_of = {t: n for n, x in f.items() for t in x["tags"]}
    got = O.layerless_records(page, f, family_of, [], None)
    out = {}
    for rs in got["records"].values():
        for r in rs:
            out[r["tag"]] = out.get(r["tag"], 0) + 1
    return {t: n for t, n in out.items() if t not in {r["tag"] for r in got["count_refused"]}}, got


class ANumberInTheDoorsOutline(unittest.TestCase):
    def test_the_doors_are_counted_and_nothing_else_of_the_same_number(self):
        for seed in range(25):
            rng = random.Random(seed)
            hows = rng.sample(sorted(OUTLINES), 4)
            door, window, wall, flat = hows
            at = iter(spots(rng))
            numbers = [f"{rng.randint(1, 6)}{k:02d}" for k in range(1, rng.randint(3, 12))]
            pg = Plan().legend([("101", door, "DOOR TAG"), ("W1", window, "WINDOW TAG"), ("P1", wall, "WALL TAG"), ("1A", flat, "APARTMENT TAG")])
            truth = {}
            for n in numbers:
                pg.draw(n, *next(at), door)
                truth[n] = 1
            for n in rng.sample(numbers, 2):                    # an apartment of the same number
                pg.draw(n, *next(at), flat)
            f = fams(numbers)
            O.prove_marks(f, [pg])
            got, _all = counted(pg, f)
            with self.subTest(seed=seed, door=door):
                self.assertEqual(got, truth)

    def test_a_number_never_in_that_outline_is_refused_with_the_reason(self):
        pg = Plan().legend([("101", "pill", "DOOR TAG"), ("1A", "even round", "APARTMENT TAG")])
        pg.draw("201", 100, 100, "pill").draw("202", 200, 100, "even round").word("203", 300, 100)
        f = fams(["201", "202", "203"])
        O.prove_marks(f, [pg])
        self.assertEqual(f["DOOR SCHEDULE"]["tags"], ["201"])
        why = dict(f["DOOR SCHEDULE"]["unproven"])
        self.assertIn("the legend draws a door's tag as a long box with round ends, and no plan prints 202 in one", why["202"])
        self.assertIn("no plan prints 203", why["203"])

    def test_without_a_legend_a_number_proves_nothing(self):
        pg = Plan().draw("201", 100, 100, "pill")
        f = fams(["201"])
        O.prove_marks(f, [pg])
        self.assertEqual(f["DOOR SCHEDULE"]["tags"], [])

    def test_two_kinds_of_one_outline_are_not_told_apart(self):
        pg = Plan().legend([("101", "pill", "DOOR TAG"), ("102", "pill", "ROOM TAG")]).draw("201", 100, 100, "pill")
        f = fams(["201"])
        O.prove_marks(f, [pg])
        self.assertEqual(f["DOOR SCHEDULE"]["tags"], [])
        self.assertIn("room", dict(f["DOOR SCHEDULE"]["unproven"])["201"])

    def test_a_legend_that_draws_the_door_two_ways_proves_nothing(self):
        pg = Plan().legend([("101", "pill", "DOOR TAG")]).draw("201", 100, 100, "pill")
        other = Plan().legend([("101", "hexagon", "DOOR TAG")])
        f = fams(["201"])
        O.prove_marks(f, [pg], [other])
        self.assertEqual(f["DOOR SCHEDULE"]["tags"], [])
        self.assertIn("more than one outline", dict(f["DOOR SCHEDULE"]["unproven"])["201"])

    def test_the_legend_may_stand_on_another_sheet(self):
        pg = Plan().draw("201", 100, 100, "pill")
        f = fams(["201"])
        O.prove_marks(f, [pg], [Plan().legend([("101", "pill", "DOOR TAG")])])
        self.assertEqual(counted(pg, f)[0], {"201": 1})

    def test_a_number_in_the_doors_outline_no_schedule_lists_is_named(self):
        pg = Plan().legend([("101", "pill", "DOOR TAG")]).draw("201", 100, 100, "pill").draw("209", 200, 100, "pill").draw("210", 300, 100, "square")
        f = fams(["201"])
        O.prove_marks(f, [pg])
        self.assertEqual([o["text"] for o in counted(pg, f)[1]["orphans"]], ["209"])

    def test_an_area_of_the_same_digits_does_not_open_the_count(self):
        pg = Plan().legend([("101", "pill", "DOOR TAG")]).draw("201", 100, 100, "pill")
        pg.word("201", 300, 300).word("SF", 312, 300)
        f = fams(["201"])
        O.prove_marks(f, [pg])
        self.assertEqual(counted(pg, f)[0], {"201": 1})

    def test_the_same_digits_with_nothing_to_say_what_they_are_do(self):
        """A place nothing settles is a person's: it is never excused."""
        pg = Plan().legend([("101", "pill", "DOOR TAG")]).draw("201", 100, 100, "pill").word("201", 300, 300)
        f = fams(["201"])
        O.prove_marks(f, [pg])
        self.assertEqual(counted(pg, f)[0], {})


    def test_a_length_of_the_same_digits_is_no_place_of_the_door(self):
        pg = Plan().legend([("101", "pill", "DOOR TAG")]).draw("105", 100, 100, "pill")
        pg.word("105'", 300, 300)
        pg.drawings.append(_poly(OUTLINES["long box"](300, 300), (0, 0, 0)))
        f = fams(["105"])
        O.prove_marks(f, [pg])
        self.assertEqual(counted(pg, f)[0], {"105": 1})

    def test_what_was_settled_holds_when_the_sheet_is_opened_again(self):
        """Each step of the reading opens the sheet anew."""
        def sheet():
            pg = Plan().legend([("101", "pill", "DOOR TAG"), ("W1", "hexagon", "WINDOW TAG"), ("W1", "diamond", "WALL TAG"),
                                ("1A", "square", "APARTMENT TAG")])
            pg.draw("101", 100, 100, "pill").draw("101", 100, 200, "square").draw("W1", 200, 100, "hexagon").draw("W1", 300, 100, "diamond")
            pg._tag_ocr_shared = (kept, "p1")
            return pg
        kept: dict = {}
        f = fams(["101"], ["W1"])
        O.prove_marks(f, [sheet()])
        self.assertEqual(counted(sheet(), f)[0], {"101": 1, "W1": 1})

    def test_a_line_drawn_across_the_outline_does_not_lose_the_door(self):
        for seed in range(10):
            rng = random.Random(500 + seed)
            at = iter(spots(rng))
            pg = Plan().legend([("999", "pill", "DOOR TAG"), ("P1", "diamond", "WALL TAG")])
            numbers = [f"2{k:02d}" for k in range(8)]
            for n in numbers:
                pg.draw(n, *next(at), "pill")
            x, y = next(at)
            pg.draw("300", x, y, "pill")
            k = rng.uniform(-4, 4)
            pg.drawings.append({"items": [("l", (x - 30, y + k), (x - 7, y - k)), ("l", (x - 7, y - k), (x + 25, y - 14))], "layer": "", "colour": (0, 0, 0),
                                "rect": (x - 30, y - 14, x + 25, y + 4)})
            f = fams([*numbers, "300"])
            O.prove_marks(f, [pg])
            with self.subTest(seed=seed):
                self.assertEqual(counted(pg, f)[0], {n: 1 for n in [*numbers, "300"]})


class OneMarkOfTwoKinds(unittest.TestCase):
    LEGEND = [("W1", "hexagon", "WINDOW TAG"), ("W1", "diamond", "WALL TYPE")]

    def test_the_window_is_counted_and_the_wall_is_not(self):
        for seed in range(15):
            rng = random.Random(100 + seed)
            at, n, walls = iter(spots(rng)), rng.randint(1, 5), rng.randint(1, 9)
            pg = Plan().legend(self.LEGEND)
            for _ in range(n):
                pg.draw("W1", *next(at), "hexagon")
            for _ in range(walls):
                pg.draw("W1", *next(at), "diamond")
            f = fams(windows=["W1"])
            O.prove_marks(f, [pg])
            with self.subTest(seed=seed):
                self.assertEqual(counted(pg, f)[0], {"W1": n})

    def test_printed_as_a_wall_only_it_is_no_window(self):
        pg = Plan().legend(self.LEGEND).draw("W1", 100, 100, "diamond").draw("W1", 200, 100, "diamond")
        f = fams(windows=["W1"])
        O.prove_marks(f, [pg])
        self.assertEqual(f["WINDOW SCHEDULE"]["tags"], [])
        self.assertIn("wall", dict(f["WINDOW SCHEDULE"]["unproven"])["W1"])

    def test_one_outline_for_both_is_refused_by_name(self):
        pg = Plan().legend([("W1", "hexagon", "WINDOW TAG"), ("W1", "hexagon", "WALL TYPE")]).draw("W1", 100, 100, "hexagon")
        f = fams(windows=["W1"])
        O.prove_marks(f, [pg])
        self.assertEqual(f["WINDOW SCHEDULE"]["tags"], [])
        self.assertIn("wall", dict(f["WINDOW SCHEDULE"]["unproven"])["W1"])

    def test_a_window_of_several_parts_counts_as_that_window(self):
        pg = Plan().legend(self.LEGEND)
        for k in range(3):
            pg.draw("W5-2/W6", 100 + 60 * k, 100, "hexagon")
        f = fams(windows=["W1", "W5-2/W6"])
        O.prove_marks(f, [pg])
        self.assertEqual(counted(pg, f)[0], {"W5-2/W6": 3})


class WhatALegendSays(unittest.TestCase):
    def test_the_words(self):
        for text, kind in (("DOOR TAG", "door"), ("WINDOW TYPE", "window"), ("WALL TYPE, SEE SCHEDULE", "wall"), ("ROOM NUMBER", "room"),
                           ("DOOR", None), ("NEW DOOR TO MATCH EXISTING", None), ("DOOR AND WINDOW TAG", None), ("SMOKE DETECTOR SYMBOL", None),
                           ("TAG", None), ("DOOR TAG 3'-0\" WIDE", None)):
            self.assertEqual(L.kind_said(text), kind, text)


if __name__ == "__main__":
    unittest.main()
