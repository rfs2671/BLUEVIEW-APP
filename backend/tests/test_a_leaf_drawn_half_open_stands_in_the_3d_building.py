"""A CLOSET DOOR DRAWN HALF OPEN WITH NO SWING STANDS IN THE 3D BUILDING (lib.plan_leaf_doorways): in the doorway its leaf
fits, hung at the jamb its end is at, to the side it is drawn. Left out where the drawing does not say all of that.
Invented walls only."""
import math
import os
import sys

import pytest

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]

from test_a_wall_made_of_windows_is_closed import Sheet  # noqa: E402

SCALE, PPI = '1/4" = 1\'-0"', 1.5


class Closets(Sheet):
    """A long wall along x with doorways in it; the closets' cross walls stand behind it."""

    def leaf(self, x, w, way=1, slant=45.0, side=1):
        """a leaf as two thin lines and its ends, its corner at the wall's face at `x`; `way`: it lies toward +x or -x"""
        y = self.t if side > 0 else 0.0
        r = math.radians(slant)
        u, n = (way * math.cos(r), side * math.sin(r)), (way * math.sin(r), -side * math.cos(r))
        q = [(x + u[0] * s + n[0] * k, y + u[1] * s + n[1] * k) for s, k in ((0, 0), (w, 0), (w, 1.4), (0, 1.4))]
        self._put([("l", self.at(*q[i]), self.at(*q[(i + 1) % 4])) for i in range(4)])

    def cross(self, x, w=6.0, long=60.0):
        """a wall across, whose side is the jamb: it is drawn, and the reader of the walls did not get it"""
        self.box(x, -long, x + w, self.t, fill=(253, 245, 200))
        self.box(x, -long, x + w, self.t)

    def closet(self, w, printed=None, gap=None, slant=45.0, side=1, way=1, pair=False, open_end=False):
        """a doorway between the end of the wall and a cross wall; returns where it starts"""
        a = self.x
        g = gap or w * (2 if pair else 1)
        self.leaf(a if way > 0 else a + g, w, way, slant, side)
        if pair:
            self.leaf(a + g, w, -1, slant, side)
        if printed:
            self.say(f'{printed}"', a + g / 2, self.t + 22 if side > 0 else -22)
        if not open_end:
            self.cross(a + g)
            self.x = a + g + 46.0
            self.wall(40)
        else:
            self.x = a + g + 100.0
            self.wall(40)
        return a


def _sheet(deg=0.0, **last):
    """three closets that print their width, and a fourth that prints none"""
    s = Closets(deg, PPI, 4.7).wall(60)
    for _ in range(3):
        s.closet(18, printed=18)
    at = s.closet(**dict({"w": 18}, **last))
    return s, at


def _at(rows, s, a, g):
    """the door that stands in the doorway from `a` to `a + g`, or None"""
    from lib import plan_doors as PD
    p = s.at(a + g / 2, s.t / 2)
    return next((d for d in rows["doors"] if math.dist(PD._centre_page(d), p) < 4 * PPI), None)


@pytest.mark.parametrize("deg", (0.0, 90.0, 180.0))
@pytest.mark.parametrize("way", (1, -1))
@pytest.mark.parametrize("side", (1, -1))
def test_the_leaf_hangs_at_its_own_jamb_and_opens_to_its_own_side(deg, way, side):
    s, a = _sheet(deg, way=way, side=side)
    d = _at(s.read(SCALE), s, a, 18)
    assert d and d["leaves"] == 1 and abs(d["width_in"] - 18) <= 1.0, d
    turned = {0.0: (1, 1), 90.0: (1, -1), 180.0: (-1, -1)}[deg]              # where the page's own axes lie from the wall's
    assert d["hinge"] == ("a0" if way * turned[0] > 0 else "a1") and d["swing_side"] == side * turned[1], d
    assert abs(d["open_deg"] - 45) <= 4 and (d["arc"] is False or side < 0)


def test_two_leaves_that_fill_one_doorway_are_one_pair():
    s, a = _sheet(pair=True)
    d = _at(s.read(SCALE), s, a, 36)
    assert d and (d["leaves"], d["hinge"]) == (2, "both") and abs(d["width_in"] - 36) <= 1.0, d


@pytest.mark.parametrize("why, last", [("the doorway is wider than the leaf", {"gap": 24}), ("the doorway has no other end", {"open_end": True}),
                                       ("the leaf is drawn square to the wall", {"slant": 90.0}), ("the leaf lies in the wall's line", {"slant": 6.0})])
def test_what_the_drawing_does_not_say_is_left_out(why, last):
    s, a = _sheet(**last)
    assert _at(s.read(SCALE), s, a, last.get("gap") or 18) is None, why


def test_nothing_is_read_where_most_lines_are_no_doors():
    """cabinets and shelves: the same leaves with no doorway, and no width printed at any of them"""
    s = Closets(0.0, PPI, 4.7).wall(60)
    a = s.closet(18)
    for k in range(12):
        s._put([("l", s.at(40 * k, 150 + j), s.at(40 * k + 13, 163 + j)) for j in (0, 1.6)])
        s._put([("l", s.at(40 * k, 150), s.at(40 * k, 151.6)), ("l", s.at(40 * k + 13, 163), s.at(40 * k + 13, 164.6))])
    assert _at(s.read(SCALE), s, a, 18) is None
