"""lib.plan_stair_direction: which way a stair goes up, from the UP and DN the plans print. Made-up stairs only."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from lib import plan_model3d as M  # noqa: E402
from lib import plan_stair_direction as D  # noqa: E402
from lib import plan_stairs as S  # noqa: E402
import tests.test_plan_model3d as T  # noqa: E402
import tests.test_plan_stairs as TS  # noqa: E402


def lab(direction, x, y, **k):
    return dict({"text": "UP" if direction == "up" else "DN", "direction": direction, "x": x, "y": y}, **k)


def reading(rects, labels, along="x", n=13, sheet="A-1"):
    treads = []
    for x0, y0, x1, y1 in rects:
        for i in range(n):
            q = i / (n - 1)
            treads.append((x0 + (x1 - x0) * q, y0, x0 + (x1 - x0) * q, y1) if along == "x" else (x0, y0 + (y1 - y0) * q, x1, y0 + (y1 - y0) * q))
    return {"outline": rects, "treads": treads, "labels": labels, "sheet": sheet}


BOX = (100.0, 100.0, 280.0, 154.0)
NONE = reading([BOX], [])


class PlaceOfTheWord(unittest.TestCase):
    def test_up_stands_at_the_foot_and_dn_at_the_head(self):
        for x, way in ((90, 1), (290, -1)):
            (u,) = D.goes_up(reading([BOX], [lab("up", x, 127)]), NONE)["up"]
            self.assertEqual((u["dx"], u["dy"]), (way, 0))
            (d,) = D.goes_up(NONE, reading([BOX], [lab("down", x, 127)]))["up"]
            self.assertEqual((d["dx"], d["dy"]), (-way, 0))

    def test_any_stair_any_way_round(self):
        rnd = random.Random(7)
        for _ in range(400):
            along = rnd.choice("xy")
            run, wide = rnd.uniform(60, 400), rnd.uniform(30, 90)
            x0, y0 = rnd.uniform(0, 2000), rnd.uniform(0, 2000)
            box = (x0, y0, x0 + run, y0 + wide) if along == "x" else (x0, y0, x0 + wide, y0 + run)
            up = rnd.choice((1, -1))                                      # the way it really climbs
            foot, head = (0.0, 1.0) if up == 1 else (1.0, 0.0)
            off = rnd.uniform(-0.15 * run, 1.2 * wide)                    # beyond the end, or a little inside it

            def at(end):
                a = (0 if end == 0.0 else run) + (-off if end == 0.0 else off)
                b = wide * rnd.uniform(0.1, 0.9)
                return (x0 + a, y0 + b) if along == "x" else (x0 + b, y0 + a)
            lo = reading([box], [lab("up", *at(foot))] if rnd.random() < 0.8 else [], along)
            hi = reading([box], [lab("down", *at(head))] if rnd.random() < 0.8 or not lo["labels"] else [], along)
            got = D.goes_up(lo, hi)["up"]
            self.assertTrue(got)
            for q in got:
                self.assertEqual((q["dx"], q["dy"]), (up, 0) if along == "x" else (0, up))

    def test_words_about_another_storey_say_nothing_here(self):
        got = D.goes_up(reading([BOX], [lab("down", 90, 127)]), reading([BOX], [lab("up", 90, 127)]))
        self.assertEqual(got["up"], [])
        self.assertIn("no UP or DN", got["why"])

    def test_a_word_in_the_middle_beside_it_or_far_off_proves_nothing(self):
        for x, y in ((190, 127), (100, 60), (100, 200), (-20, 127)):
            self.assertEqual(D.goes_up(reading([BOX], [lab("up", x, y)]), NONE)["up"], [], (x, y))

    def test_two_plans_that_disagree_prove_nothing(self):
        got = D.goes_up(reading([BOX], [lab("up", 90, 127)], sheet="A-1"), reading([BOX], [lab("down", 90, 127)], sheet="A-2"))
        self.assertEqual(got["up"], [])
        self.assertIn("opposite", got["why"])

    def test_a_stair_that_turns_back_climbs_opposite_ways_on_its_two_flights(self):
        a, b = (100.0, 100.0, 220.0, 154.0), (100.0, 160.0, 220.0, 214.0)
        got = D.goes_up(reading([a, b], [lab("up", 92, 127)]), reading([a, b], [lab("down", 92, 187)]))["up"]
        self.assertEqual([(q["dx"], q["dy"], q["end"]) for q in got], [(1, 0, 0), (-1, 0, 1)])       # which flight starts below, which ends above

    def test_the_part_of_a_flight_drawn_under_a_break_line_is_enough(self):
        part = (100.0, 100.0, 150.0, 154.0)
        (q,) = D.goes_up(reading([part], [lab("up", 92, 127)], n=4), NONE)["up"]
        self.assertEqual((q["dx"], q["dy"]), (1, 0))


def head(x, y, dx, dy, long=6.0, wide=3.0):
    """A drawn arrowhead whose point is at (x, y)."""
    bx, by = x - dx * long, y - dy * long
    p, q = (bx - dy * wide / 2, by + dx * wide / 2), (bx + dy * wide / 2, by - dx * wide / 2)
    pts = [(x, y), p, q]
    xs, ys = [v[0] for v in pts], [v[1] for v in pts]
    return {"items": [("l", pts[0], pts[1]), ("l", pts[1], pts[2]), ("l", pts[2], pts[0])], "rect": (min(xs), min(ys), max(xs), max(ys))}


class Arrow(unittest.TestCase):
    def test_a_head_points_from_its_short_side_to_its_corner(self):
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ((_x, _y, a, b),) = D.read_heads([head(150, 127, dx, dy)])
            self.assertAlmostEqual(a, dx, places=3)
            self.assertAlmostEqual(b, dy, places=3)
        self.assertEqual(D.read_heads([head(150, 127, 1, 0, long=2.6, wide=3.0)]), [])          # three like sides point nowhere

    def stair(self, labels, drawings):
        flight = {"rect": BOX, "axis": "v"}
        s = {"flights": [flight], "directions": labels}
        D.say_travel([s], D.read_heads(drawings))
        return reading([BOX], labels)

    def test_a_word_in_the_middle_is_told_by_its_arrow(self):
        (q,) = D.goes_up(self.stair([lab("up", 190, 127)], [head(270, 127, 1, 0)]), NONE)["up"]
        self.assertEqual(q["dx"], 1)
        (q,) = D.goes_up(NONE, self.stair([lab("down", 190, 127)], [head(270, 127, 1, 0)]))["up"]
        self.assertEqual(q["dx"], -1)

    def test_a_word_and_an_arrow_that_disagree_prove_nothing(self):
        got = D.goes_up(self.stair([lab("up", 290, 127)], [head(270, 127, 1, 0)]), NONE)
        self.assertEqual(got["up"], [])
        self.assertIn("opposite", got["why"])

    def test_arrows_both_ways_or_across_say_nothing(self):
        for d in ([head(270, 127, 1, 0), head(110, 127, -1, 0)], [head(190, 130, 0, 1)], [head(600, 127, 1, 0)]):
            self.assertEqual(D.goes_up(self.stair([lab("up", 190, 127)], d), NONE)["up"], [])

    def test_a_flight_with_both_words_takes_no_arrow_for_either(self):
        ls = [lab("up", 190, 120), lab("down", 190, 134)]
        self.stair(ls, [head(270, 127, 1, 0)])
        self.assertTrue(all("travel" not in q for q in ls))


class InTheFile(unittest.TestCase):
    """The model's stair says the way up in feet, where the plans print it, and why not where they do not."""

    RECT = (300.0, 200.0, 354.0, 380.0)

    def rows(self, first, second):
        a, b = TS.stair_row(1, "FLOOR_1", self.RECT), TS.stair_row(2, "FLOOR_2", self.RECT)
        for r, ls in ((a, first), (b, second)):
            x0, y0 = r["payload"]["outline"][0][0]              # the helper moves the second floor's drawing on its sheet
            r["payload"]["labels"] = [dict(q, x=q["x"] - self.RECT[0] + x0, y=q["y"] - self.RECT[1] + y0) for q in ls]
        return a, b

    def node(self, first, second):
        m = TS.build(*self.rows(first, second))
        js, _ = M.read_glb(m["glb"])
        (n,) = [x for x in M.element_nodes(js) if x["extras"]["kind"] == "stair"]
        return n["extras"]

    def test_the_way_up_is_in_the_file(self):
        x = self.node([lab("up", 327, 390)], [lab("down", 327, 190)])
        self.assertEqual([q[2:] for q in x["way_up"]], [[0, -1, 0], [0, -1, 1]])
        self.assertAlmostEqual(x["way_up"][0][0], x["way_up"][1][0], places=1)         # both told of one place, though the sheets lie apart
        self.assertIn("UP on", x["way_up_from"])

    def test_nothing_printed_nothing_said(self):
        x = self.node([], [])
        self.assertNotIn("way_up", x)
        self.assertIn("no UP or DN", x["way_up_from"])


if __name__ == "__main__":
    unittest.main()
