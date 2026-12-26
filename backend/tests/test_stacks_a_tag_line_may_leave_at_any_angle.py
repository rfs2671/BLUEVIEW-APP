"""A tag's line may leave its circle at any place of the rim. It counts when it ends on an arrowhead at one drawn pipe; whatever else touches the
circle (a wall, a cloud, a neighbour's own line, a line that only goes by) gives the tag nothing."""
import math
import os
import sys
from types import SimpleNamespace as N

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_stacks as P             # noqa: E402

R = 14.25
C0 = (500.0, 500.0)


def draw(items, layer="P-Tag", filled=False):
    xs, ys = [p[0] for it in items for p in it[1:]], [p[1] for it in items for p in it[1:]]
    return {"rect": (min(xs), min(ys), max(xs), max(ys)), "items": items, "layer": layer, "colour": (0, 0, 0), "filled": filled, "width": .7}


def circle(x, y, r):
    k = .5523 * r
    return [("c", (x + r, y), (x + r, y + k), (x + k, y + r), (x, y + r)), ("c", (x, y + r), (x - k, y + r), (x - r, y + k), (x - r, y)),
            ("c", (x - r, y), (x - r, y - k), (x - k, y - r), (x, y - r)), ("c", (x, y - r), (x + k, y - r), (x + r, y - k), (x + r, y))]


def line(*pts):
    return [("l", a, b) for a, b in zip(pts, pts[1:])]


def at(deg, d, c=C0):
    return c[0] + d * math.cos(math.radians(deg)), c[1] + d * math.sin(math.radians(deg))


def pointer(start, elbow, end, head=True, pipe=True):
    n = math.dist(elbow, end)
    u = ((end[0] - elbow[0]) / n, (end[1] - elbow[1]) / n)
    w, tip = (-u[1], u[0]), (end[0] + 6 * u[0], end[1] + 6 * u[1])
    a, b = (end[0] + 1.7 * w[0], end[1] + 1.7 * w[1]), (end[0] - 1.7 * w[0], end[1] - 1.7 * w[1])
    return [draw(line(start, elbow, end))] + ([draw(line(a, tip, b, a), filled=True)] if head else []) \
        + ([draw(circle(tip[0] + 2 * u[0], tip[1] + 2 * u[1], 3), "P-Pipe-SAN")] if pipe else [])


def leads(more, neighbours=()):
    tags, dr = [], []
    for x, y in [C0, *neighbours]:
        dr += [draw(circle(x, y, R)), draw(line((x - R, y), (x + R, y)))]
        tags.append({"x": x, "y": y, "r": R, "layer": "P-Tag"})
    s = P.Sheet(N(drawings=dr + list(more), width=2592., height=1728., directed_word_boxes=[], words=[]))
    for t in tags:
        t["diameter_seg"] = next(i for i, q in enumerate(s.segs) if abs(q[0][1] - t["y"]) < .1 and abs(q[1][1] - t["y"]) < .1 and abs(abs(q[0][0] - q[1][0]) - 2 * R) < .1
                                 and abs((q[0][0] + q[1][0]) / 2 - t["x"]) < .1)
    return [len(P.trace_leaders(s, t, tags)) for t in tags]


@pytest.mark.parametrize("deg", range(0, 360, 15))
def test_a_line_from_any_place_of_the_rim_is_the_tags(deg):
    assert leads(pointer(at(deg, R), at(deg, R + 18), at(deg + 25, R + 110))) == [1]


@pytest.mark.parametrize("deg", [30, 90, 200, 315])
@pytest.mark.parametrize("what", ["no arrowhead", "no pipe"])
def test_a_line_that_points_at_nothing_gives_nothing(deg, what):
    assert leads(pointer(at(deg, R), at(deg, R + 18), at(deg + 25, R + 110), head=what != "no arrowhead", pipe=what != "no pipe")) == [0]


@pytest.mark.parametrize("deg", [90, 270])
def test_a_line_where_two_tags_touch_is_of_the_one_it_points_away_from(deg):
    up = (C0[0], C0[1] + 2 * R * (1 if deg == 90 else -1))                     # the neighbour touches at the very place
    far = at(deg, 3 * R)                                                      # and the line leaves the far side of it
    assert leads(pointer(far, at(deg, 3 * R + 18), at(deg + 25, 3 * R + 110)), [up]) == [0, 1]


@pytest.mark.parametrize("deg", [20, 70, 110, 250])
def test_a_line_that_only_goes_by_is_no_line_of_the_tag(deg):
    a = at(deg, R)
    t = (-math.sin(math.radians(deg)), math.cos(math.radians(deg)))
    by = pointer(a, (a[0] + 20 * t[0], a[1] + 20 * t[1]), (a[0] + 120 * t[0], a[1] + 120 * t[1]))
    assert leads(by) == [0]
