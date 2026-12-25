"""The clash check looks at the nearest pieces first and stops when nothing nearer can come. The number is the one the long way gives. Drawn here."""
from __future__ import annotations

import math
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_clash as C, plan_clash_one_line as ONE  # noqa: E402


def outline(rng, n):
    cx, cy, r = rng.uniform(0, 100), rng.uniform(0, 100), rng.uniform(1, 40)
    at = sorted(rng.uniform(0, 2 * math.pi) for _ in range(n))
    return [[cx + r * rng.uniform(.4, 1) * math.cos(a), cy + r * rng.uniform(.4, 1) * math.sin(a)] for a in at]


@pytest.mark.parametrize("seed", range(20))
def test_the_distance_of_a_path_is_the_least_of_all_its_pieces(seed):
    rng = random.Random(seed)
    for _ in range(60):
        poly = rng.choice([outline(rng, rng.randint(3, 9)), [[10, 10], [40, 10], [40, 22], [10, 22]]])
        x, y = rng.uniform(-60, 160), rng.uniform(-60, 160)
        path = [(x, y)]
        for _k in range(rng.randint(1, 14)):
            x, y = (rng.choice([x, x + rng.uniform(-50, 50)]), rng.choice([y, y + rng.uniform(-50, 50)]))
            path.append((x, y))
        path += rng.choice([[], [(40.0, 10.0), (60.0, 10.0)], [None]])
        pts = [p for p in path if p is not None]
        want = min(C.seg_poly_dist(a, b, poly) for a, b in zip(pts, pts[1:]))
        got = C.path_poly_dist(path, poly)
        assert got == want
        for reach in (0.0, 5.0, 30.0):
            assert C.path_near_poly(path, poly, reach) or want > reach


def test_the_edge_and_the_corner_are_touching():
    box = [[10, 10], [40, 10], [40, 22], [10, 22]]
    for path in ([(40, 0), (40, 30)], [(40, 22), (60, 40)], [(0, 10), (10, 10)], [(20, 15), (21, 15)], [(0, 0), (100, 44)]):
        assert C.path_poly_dist(path, box) == 0.0 and C.path_near_poly(path, box)
    assert C.path_poly_dist([], box) == math.inf and not C.path_near_poly([], box)


def plain_few(a, b):
    """The shift, counted the long way."""
    if min(len(a), len(b)) < 2:
        return None
    votes = []
    for p in a:
        for q in b:
            dx, dy = q[1][0] - p[1][0], q[1][1] - p[1][1]
            votes.append((sum(any(m[0] == o[0] and abs(m[2][0] - o[2][0]) <= 3 and abs(m[2][1] - o[2][1]) <= 3
                                  and math.hypot(o[1][0] - m[1][0] - dx, o[1][1] - m[1][1] - dy) <= 3 for o in b) for m in a), dx, dy))
    n, dx, dy = max(votes)
    if n < min(len(a), len(b)) or any(2 * v[0] > n and math.hypot(v[1] - dx, v[2] - dy) > 6 for v in votes):
        return None
    return {"dx": dx, "dy": dy}


@pytest.mark.parametrize("seed", range(40))
def test_the_shift_of_two_plans_is_the_one_counted_the_long_way(seed):
    rng = random.Random(seed)
    a = [(rng.choice(["column", "shear_wall", "beam"]), (rng.uniform(0, 900), rng.uniform(0, 900)), (rng.choice([12, 14, 24]), rng.choice([12, 24, 90]))) for _ in range(rng.randint(1, 9))]
    dx, dy = rng.uniform(-300, 300), rng.uniform(-300, 300)
    b = [(k, (x + dx + rng.uniform(-1, 1), y + dy + rng.uniform(-1, 1)), s) for k, (x, y), s in a[rng.randint(0, 2):]] + a[:rng.randint(0, 2)]
    stand = lambda s: [m for m in s if m[0] != "beam"]
    assert ONE._few(a, b) == plain_few(stand(a), stand(b))
