"""How high the 3D hangs what the drawings print no height for (lib.plan_model3d_heights): the least ceiling drop, never a fixed order of layers.

Held on made-up floors, all in feet: a drain falls to its riser by the plumbing code's slope and never climbs on the way; no two lines of a floor pass through
each other; nothing is in the slab or in a beam of known depth; a duct is tight to the slab where nothing crosses it; where a drain and a duct cross, both ways are
worked out and the smaller drop is taken; the plan position of a line is never touched by its height."""
import itertools
import math
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

TOP, FLOOR = 109.0, 100.0


def H():
    from lib import plan_model3d_heights
    return plan_model3d_heights


def run(system, *lines, kind="pipe_run", wide=0.2, high=None, inches=None):
    return {"kind": kind, "system": system, "lines": [list(p) for p in lines], "wide": wide, "high": high or wide, "inches": inches}


def duct(*lines, wide=1.0, high=8 / 12):
    return run(None, *lines, kind="duct_run", wide=wide, high=high)


def hang(runs, **k):
    return H().hang(runs, **{"top": TOP, "bottom": FLOOR, **k})


def riser(x, y, system="sanitary", says=None):
    return (x, y, 0.15, system, {None: says} if says is not None else {})


def z_at(g, x, y):
    """The heights at which a hung run passes this place of the plan."""
    out = []
    for p in g["lines"]:
        for a, b in zip(p, p[1:]):
            d = math.dist(a[:2], b[:2])
            t = ((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / d ** 2 if d > 1e-9 else 0.0
            if -1e-9 <= t <= 1 + 1e-9 and math.dist((x, y), (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)) < 1e-6:
                out.append(a[2] + (b[2] - a[2]) * t)
    return out


def cross(a, b, c, d):
    u, v = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
    k = u[0] * v[1] - u[1] * v[0]
    if abs(k) < 1e-9:
        return None
    w = (c[0] - a[0], c[1] - a[1])
    s, t = (w[0] * v[1] - w[1] * v[0]) / k, (w[0] * u[1] - w[1] * u[0]) / k
    return (a[2] + (b[2] - a[2]) * s, c[2] + (d[2] - c[2]) * t, (a[0] + u[0] * s, a[1] + u[1] * s)) if 0 <= s <= 1 and 0 <= t <= 1 else None


def at(line, s):
    """The point this far along a line."""
    for a, b in zip(line, line[1:]):
        d = math.dist(a, b)
        if s <= d + 1e-9:
            return a[0] + (b[0] - a[0]) * s / d, a[1] + (b[1] - a[1]) * s / d
        s -= d
    return line[-1]


def through_each_other(runs, got):
    """Every pair of runs whose bodies share a height where their lines cross in plan."""
    bad = []
    for (r, g), (o, h) in itertools.combinations(zip(runs, got), 2):
        one = [at(r["lines"][i], s) for i, s, _j, _t in H().meetings(r, o, 0.12)]           # there they are one pipe, not two that pass
        for p, q in itertools.product(g["lines"], h["lines"]):
            for (a, b), (c, d) in itertools.product(zip(p, p[1:]), zip(q, q[1:])):
                z = cross(a, b, c, d)
                if z and abs(z[0] - z[1]) < (r["high"] + o["high"]) / 2 - 1e-6 and not any(math.dist(z[2], v) < r["wide"] + o["wide"] + 0.2 for v in one):
                    bad.append((r["system"], o["system"], z))
    return bad


class ADrainFalls(unittest.TestCase):
    def test_toward_its_riser_by_a_quarter_inch_a_foot_and_the_high_end_is_tight_to_the_slab(self):
        g, = hang([run("sanitary", [(0, 0), (12, 0), (12, 12)])], risers=[riser(12, 12)])
        self.assertAlmostEqual(z_at(g, 0, 0)[0] - z_at(g, 12, 12)[0], 24 * 0.25 / 12, places=6)
        self.assertAlmostEqual(z_at(g, 0, 0)[0], TOP - 1 / 12 - 0.1, places=6)
        self.assertEqual(g["pitch"], {"in_per_ft": 0.25, "from": "size not printed"})
        self.assertIn("falls 1/4 in per foot", g["said"])

    def test_the_slope_is_the_codes_for_the_size(self):
        slope = H().slope
        self.assertEqual([slope("sanitary", v)[0] for v in (None, 1.5, 2.5, 3, 4, 6, 7, 8, 12)], [.25, .25, .25, .125, .125, .125, .125, .0625, .0625])
        self.assertEqual(slope("sanitary", 4)[1], "size 4 in")
        self.assertEqual(slope("storm", 4)[1], "assumed as for drains")

    def test_water_never_climbs_on_its_way_through_branches(self):
        main, twig, far = [(0, 0), (30, 0)], [(10, 0), (10, 8), (4, 8)], [(20, 0), (20, -9)]
        g, = hang([run("sanitary", main, twig, far)], risers=[riser(30, 0)])
        for p, way in zip(g["lines"], (30, 20, 10)):
            zs = [q[2] for q in p]
            self.assertTrue(zs == sorted(zs) or zs == sorted(zs, reverse=True))
        low = z_at(g, 30, 0)[0]
        self.assertAlmostEqual(z_at(g, 4, 8)[0] - low, 34 * 0.25 / 12, places=6)          # its whole way: 14 ft of branch and 20 ft of main
        self.assertAlmostEqual(z_at(g, 20, -9)[0] - low, 19 * 0.25 / 12, places=6)

    def test_of_two_risers_it_falls_to_the_one_marked_down(self):
        up, down = riser(0, 0, says=False), riser(20, 0, says=True)
        g, = hang([run("sanitary", [(0, 0), (20, 0)])], risers=[up, down])
        self.assertGreater(z_at(g, 0, 0)[0], z_at(g, 20, 0)[0])

    def test_where_nothing_says_which_riser_it_is_level_and_says_why(self):
        for risers, word in (([], "no riser"), ([riser(0, 0), riser(20, 0)], "2 risers"), ([riser(20, 0, says=False)], "going up only"),
                             ([riser(20, 0, "vent")], "no riser"), ([riser(20, 0, "storm")], "no riser")):
            g, = hang([run("sanitary", [(0, 0), (20, 0)])], risers=risers)
            self.assertEqual(len({round(q[2], 9) for q in g["lines"][0]}), 1)
            self.assertIn(word, g["said"])
            self.assertIsNone(g["pitch"])

    def test_vents_water_gas_and_sprinkler_are_level(self):
        for s, k in (("vent", "pipe_run"), ("cold water", "pipe_run"), ("gas", "pipe_run"), ("sprinkler", "sprinkler_run")):
            g, = hang([run(s, [(0, 0), (20, 0)], kind=k)], risers=[riser(20, 0, s)])
            self.assertEqual({round(q[2], 9) for q in g["lines"][0]}, {round(TOP - 1 / 12 - 0.1, 9)})

    def test_a_drain_too_long_for_the_height_stops_at_seven_feet_and_is_named(self):
        g, = hang([run("sanitary", [(0, 0), (150, 0)])], risers=[riser(150, 0)])
        zs = [q[2] for q in g["lines"][0]]
        self.assertEqual(zs, sorted(zs, reverse=True))
        self.assertAlmostEqual(min(zs) - 0.1, FLOOR + 7.0, places=6)
        self.assertIn("too long to fall 1/4 in per foot", g["stopped"])


class ADrainAndADuct(unittest.TestCase):
    def test_a_duct_is_tight_to_the_slab_where_no_drain_crosses_it(self):
        d, s = duct([(0, 5), (40, 5)]), run("sanitary", [(0, 0), (40, 0)])
        g, h = hang([d, s], risers=[riser(40, 0)])
        self.assertEqual({round(q[2], 9) for q in g["lines"][0]}, {round(TOP - 4 / 12, 9)})
        self.assertAlmostEqual(z_at(h, 0, 0)[0], TOP - 1 / 12 - 0.1, places=6)              # side by side costs no height
        self.assertEqual(H().crossings([d, s], [g, h], TOP), [])

    def test_where_a_long_drain_is_already_low_the_duct_goes_over_it(self):
        s, d = run("sanitary", [(0, 0), (60, 0)]), duct([(55, -10), (55, 10)])
        g, h = hang([s, d], risers=[riser(60, 0)])
        self.assertEqual({round(q[2], 9) for q in h["lines"][0]}, {round(TOP - 4 / 12, 9)})
        self.assertFalse(through_each_other([s, d], [g, h]))

    def test_the_way_that_drops_less_is_taken(self):
        """A wide duct over the low end of a drain: it is cheaper to let the drain down a little than to take the whole duct under it. At the high end of a long
        drain it is the other way round: letting that drain down would lower all of it."""
        for x, high in itertools.product((2, 20, 38), (4 / 12, 8 / 12, 14 / 12)):
            s, d = run("sanitary", [(0, 0), (40, 0)]), duct([(x, -10), (x, 10)], high=high)
            g, h = hang([s, d], risers=[riser(40, 0)])
            self.assertFalse(through_each_other([s, d], [g, h]))
            drop = TOP - min(min(q[2] for q in g["lines"][0]) - 0.1, min(q[2] for q in h["lines"][0]) - high / 2)
            fall, first = 40 * 0.25 / 12, 1 / 12 + 0.2
            there = first + x * 0.25 / 12                                                       # how far the drain's underside is down at the duct
            duct_under = max(first + fall, there + 1 / 12 + high)
            drain_under = max(first + fall, first + fall + max(0.0, high + 1 / 12 + 0.2 - there))
            self.assertAlmostEqual(drop, min(duct_under, drain_under), delta=0.02, msg=(x, high))      # (a duct is as wide as it is)
            if x == 2 and high == 4 / 12:
                self.assertLess(duct_under, drain_under)
            if x == 38 and high == 14 / 12:
                self.assertLess(drain_under, duct_under)

    def test_the_worst_crossing_comes_first_with_its_place(self):
        runs = [run("sanitary", [(0, 0), (40, 0)]), duct([(2, -10), (2, 10)]), duct([(30, -10), (30, 10)], high=1.5), duct([(25, 5), (35, 5)], high=0.5)]
        got = hang(runs, risers=[riser(40, 0)])
        self.assertFalse(through_each_other(runs, got))
        found = H().crossings(runs, got, TOP)
        self.assertEqual({frozenset((c["a"], c["b"])) for c in found}, {frozenset((0, 1)), frozenset((0, 2)), frozenset((2, 3))})
        self.assertEqual([c["drop"] for c in found], sorted((c["drop"] for c in found), reverse=True))
        self.assertEqual({tuple(round(v, 6) for v in c["at"]) for c in found}, {(2, 0), (30, 0), (30, 5)})

    def test_a_duct_goes_under_a_beam_of_known_depth_only_there(self):
        beam = [(19, -5), (21, -5), (21, 5), (19, 5)]
        g, = hang([duct([(0, 0), (40, 0)])], blocks=[(beam, TOP - 1.0, TOP + 0.6)])
        self.assertLessEqual(max(z_at(g, 20, 0)) + 4 / 12, TOP - 1.0 - 1 / 12 + 1e-9)
        for x in (0, 10, 30, 40):
            self.assertAlmostEqual(z_at(g, x, 0)[0], TOP - 4 / 12, places=6)


class NothingRunsThroughAnything(unittest.TestCase):
    def test_on_a_hundred_made_up_floors(self):
        rnd = random.Random(7)
        for n in range(100):
            runs, risers = [], []
            for _ in range(14):
                x, y = rnd.uniform(0, 60), rnd.uniform(0, 40)
                line = [(x, y)]
                for k in range(rnd.randint(1, 3)):
                    x, y = (x + rnd.uniform(-25, 25), y) if k % 2 == rnd.randint(0, 1) else (x, y + rnd.uniform(-20, 20))
                    line.append((x, y))
                s = rnd.choice(["sanitary", "storm", "vent", "cold water", "hot water", "duct", "sprinkler"])
                if s == "duct":
                    runs.append(duct(line, wide=rnd.choice([.5, 1, 2]), high=rnd.choice([.5, 1])))
                else:
                    runs.append(run(s, line, kind="sprinkler_run" if s == "sprinkler" else "pipe_run", wide=rnd.choice([.1, .2, .35])))
                    if s in ("sanitary", "storm"):
                        risers.append(riser(*line[-1], s))
            x = rnd.uniform(5, 50)
            beam = [(x, 0), (x + 1, 0), (x + 1, 40), (x, 40)]
            got = hang(runs, risers=risers, blocks=[(beam, TOP - 0.8, TOP + 0.6)], bottom=60.0)
            self.assertEqual(through_each_other(runs, got), [], n)
            for r, g in zip(runs, got):
                for p, q in zip(r["lines"], g["lines"]):
                    self.assertLessEqual(max(v[2] for v in q) + r["high"] / 2, TOP + 1e-6)          # never in the slab
                    for a, b in zip(q, q[1:]):
                        for i in range(101):
                            t = i / 100
                            v = [u + (w - u) * t for u, w in zip(a, b)]
                            if x < v[0] < x + 1 and 0 < v[1] < 40:
                                self.assertLessEqual(v[2] + r["high"] / 2, TOP - 0.8 + 1e-6)        # never in the beam
                    self._same_plan(p, q)

    def _same_plan(self, flat, hung):
        def near(q, line):
            return min(math.dist(q, (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)) for a, b in zip(line, line[1:]) for d in (math.dist(a, b) or 1.0,)
                       for t in (min(1.0, max(0.0, ((q[0] - a[0]) * (b[0] - a[0]) + (q[1] - a[1]) * (b[1] - a[1])) / d ** 2)),))
        self.assertLess(max(near(q[:2], flat) for q in hung), 1e-6)
        self.assertLess(max(min(math.dist(p, q[:2]) for q in hung) for p in flat), 1e-5)
        self.assertLess(math.dist(hung[0][:2], flat[0]) + math.dist(hung[-1][:2], flat[-1]), 1e-5)

    def test_a_pipe_goes_under_a_duct_only_at_the_duct_and_a_branch_meets_its_main(self):
        runs = [duct([(20, -5), (20, 5)], high=1.0), run("cold water", [(0, 0), (40, 0)], [(20.05, 0), (20.05, 8)])]
        got = hang(runs)
        self.assertFalse(through_each_other(runs, got))
        self.assertAlmostEqual(z_at(got[1], 0, 0)[0], TOP - 1 / 12 - 0.1, places=6)
        low = z_at(got[1], 20.05, 0)
        self.assertAlmostEqual(min(low), min(q[2] for q in got[1]["lines"][0]), places=6)
        self.assertTrue(any(abs(q[2] - min(low)) < 1e-6 for q in (got[1]["lines"][1][0], got[1]["lines"][1][-1])))

    def test_two_ducts_that_meet_at_their_ends_are_one_duct_and_no_crossing(self):
        for x, second in itertools.product((20.0, 20.4, 19.7), ([(20, 0), (20, 9)], [(20, -9), (20, 0.4)], [(20, 0), (31, 0)])):      # an elbow, a tee, straight on
            for a, b in (((12, 8), (12, 8)), ((6, 6), (12, 8))):
                runs = [duct([(0, 0), (x, 0)], wide=a[0] / 12, high=a[1] / 12), duct(second, wide=b[0] / 12, high=b[1] / 12)]
                got = hang(runs)
                self.assertEqual([{round(q[2] + r["high"] / 2, 6) for p in g["lines"] for q in p} for r, g in zip(runs, got)], [{TOP}, {TOP}])
                self.assertEqual(H().crossings(runs, got, TOP), [])

    def test_a_duct_comes_down_to_the_one_it_joins_where_that_is_under_a_beam(self):
        beam = [(19, -5), (21, -5), (21, 1), (19, 1)]
        runs = [duct([(0, 0), (40, 0)]), duct([(20, 0.5), (20, 12)], wide=0.5, high=0.5)]
        g, h = hang(runs, blocks=[(beam, TOP - 1.0, TOP + 0.6)])
        self.assertAlmostEqual(h["lines"][0][0][2] + 0.25, z_at(g, 20, 0)[0] + 4 / 12, places=6)
        self.assertAlmostEqual(h["lines"][0][-1][2] + 0.25, TOP, places=6)

    def test_an_unnamed_branch_meets_the_pipe_it_ends_on(self):
        runs = [run("cold water", [(0, 0), (40, 0)]), run(None, [(10, 0), (10, 9)])]
        g, h = hang(runs)
        self.assertAlmostEqual(h["lines"][0][0][2], z_at(g, 10, 0)[0], places=6)

    def test_the_order_can_be_turned_round_in_the_table_alone(self):
        from unittest.mock import patch
        runs = [run("cold water", [(0, 0), (40, 0)]), run("sprinkler", [(20, -9), (20, 9)], kind="sprinkler_run")]
        self.assertGreater(hang(runs)[1]["lines"][0][0][2], hang(runs)[0]["lines"][0][0][2])
        with patch.object(H(), "ORDER", ("drain", "duct", "pipe", "sprinkler")):
            self.assertLess(hang(runs)[1]["lines"][0][0][2], hang(runs)[0]["lines"][0][0][2])


class EveryMeetingPointIsLookedAtByItself(unittest.TestCase):
    """Two lines that run into one another at one place may cross at another, and they are as wide as they are, not a line."""

    def test_two_ducts_joined_at_one_end_that_cross_again_are_listed_there_and_hang_free(self):
        runs = [duct([(0, 0), (60, 0)]), duct([(5, 0), (5, 10), (40, 10), (40, -10)])]
        got = hang(runs)
        c = H().crossings(runs, got, TOP)
        self.assertEqual([[round(v) for v in x["at"]] for x in c], [[40, 0]])
        z = [z_at(g, 40, 0)[0] for g in got]
        self.assertGreaterEqual(abs(z[0] - z[1]), 8 / 12 - 1e-6)

    def test_a_duct_that_ends_just_past_the_far_side_crosses(self):
        for past, places in ((0.9, 1), (0.3, 1), (-0.2, 0)):                                   # out on the other side; ended inside: joined
            runs = [duct([(0, 0), (60, 0)]), duct([(20, 14), (20, -0.5 - past)], wide=0.5)]
            self.assertEqual(len(H().crossings(runs, hang(runs), TOP)), places, past)

    def test_two_that_overlap_by_their_widths_alone_do_not_share_the_height(self):
        runs = [duct([(0, 0), (40, 0)], wide=2.0), run("sanitary", [(0, 0.9), (40, 0.9)], wide=0.35)]
        a, b = hang(runs, risers=[riser(40, 0.9)])
        for x in (5, 20, 35):
            self.assertGreaterEqual(abs(z_at(a, x, 0)[0] - z_at(b, x, 0.9)[0]), (8 / 12 + 0.35) / 2 - 1e-6)
        self.assertTrue(H().crossings(runs, [a, b], TOP))

    def test_ducts_on_the_roof_stack_upward_from_it(self):
        runs = [duct([(0, 0), (40, 0)]), duct([(20, -9), (20, 9)]), duct([(10, -9), (30, 9)]), run("sanitary", [(5, -9), (5, 9)])]
        got = hang(runs, roof=True, top=FLOOR + 1.5, risers=[riser(5, 9)])
        for r, g in zip(runs, got):
            self.assertGreaterEqual(min(q[2] for p in g["lines"] for q in p) - r["high"] / 2, FLOOR - 1e-6)
        self.assertEqual(through_each_other(runs, got), [])

    def test_what_still_overlaps_on_made_up_floors_is_said_and_every_shared_ground_is_listed(self):
        from shapely.geometry import LineString
        for roof, high in ((False, 9.0), (False, 7.5), (True, 1.5)):
            for seed in range(25):
                rnd = random.Random(seed)
                runs, risers = [], []
                for _ in range(rnd.randint(4, 11)):
                    x, y = rnd.uniform(0, 60), rnd.uniform(0, 40)
                    line = [(x, y)]
                    for _k in range(rnd.randint(1, 3)):
                        line.append((line[-1][0] + rnd.uniform(-22, 22), line[-1][1] + rnd.uniform(-22, 22)))
                    more = [[line[0], (x + rnd.uniform(-12, 12), y + rnd.uniform(-12, 12))]] if rnd.random() < .4 else []
                    s = rnd.choice(["sanitary", "storm", "duct", "duct", "cold water", "sprinkler"])
                    runs.append(duct(line, *more, wide=rnd.choice([.5, 1, 2])) if s == "duct" else
                                run(s, line, *more, kind="sprinkler_run" if s == "sprinkler" else "pipe_run", wide=rnd.choice([.1, .2, .35])))
                    if s in ("sanitary", "storm"):
                        risers.append(riser(*line[-1], s))
                got = hang(runs, risers=risers, top=FLOOR + high, roof=roof)
                listed = {frozenset((c["a"], c["b"])) for c in ([] if roof else H().crossings(runs, got, FLOOR + high))}
                solid = [[(a, b, LineString([a[:2], b[:2]]).buffer(r["wide"] / 2, cap_style=2)) for p in g["lines"] for a, b in zip(p, p[1:]) if math.dist(a[:2], b[:2]) > 1e-6]
                         for r, g in zip(runs, got)]
                for i, j in itertools.combinations(range(len(runs)), 2):
                    if H().meetings(runs[i], runs[j], 0.12):
                        continue
                    kinds = {H().group(runs[k]["kind"], runs[k]["system"]) for k in (i, j)}
                    said = any(w[0] == m for n, m in ((i, j), (j, i)) for w in got[n]["through"])
                    for a, b, s in solid[i]:
                        for c, d, t in solid[j]:
                            if not s.intersects(t) or s.intersection(t).area < 2e-3:
                                continue
                            if not roof and "duct" in kinds and kinds <= {"duct", "drain"}:
                                self.assertIn(frozenset((i, j)), listed, (seed, high, i, j))
                            deep = max(min(u + runs[i]["high"] / 2, v + runs[j]["high"] / 2) - max(u - runs[i]["high"] / 2, v - runs[j]["high"] / 2)
                                       for q in s.intersection(t).exterior.coords for u, v in [(self._z(a, b, q), self._z(c, d, q))])
                            self.assertTrue(deep <= 0.03 or said, (seed, high, i, j, deep))

    def _z(self, a, b, q):
        t = ((q[0] - a[0]) * (b[0] - a[0]) + (q[1] - a[1]) * (b[1] - a[1])) / math.dist(a[:2], b[:2]) ** 2
        return a[2] + (b[2] - a[2]) * min(1.0, max(0.0, t))

    def test_thousands_of_lines_on_one_floor_are_drawn_in_layers_and_soon(self):
        import time
        rnd = random.Random(3)
        runs = [duct([(x, y), (x + rnd.uniform(3, 40), y)] if rnd.random() < .5 else [(x, y), (x, y + rnd.uniform(3, 40))]) for x, y in ((rnd.uniform(0, 90), rnd.uniform(0, 90)) for _ in range(5000))]
        t = time.process_time()
        got = hang(runs)
        self.assertEqual((len(got), H().crossings(runs, got, TOP)), (5000, []))
        self.assertLess(time.process_time() - t, 10)
        self.assertTrue(all(g["layers"] for g in got))


if __name__ == "__main__":
    unittest.main()
