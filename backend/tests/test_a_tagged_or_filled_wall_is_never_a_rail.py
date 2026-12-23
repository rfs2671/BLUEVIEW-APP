"""A RUN WITH WALL FILL OR A WALL TAG IS NEVER A STAIR RAIL (ruled 2026-12-23, walls on any set; lib.plan_walls).

A pair of lines along a stair flight, starting and stopping with it, is a rail or the flight's open edge, and is named
in not_counted, never counted. Layered set A draws the wall between its two flights and the corridor wall below them
that way: both carry the wall hatch AND a type 9 diamond, and 12 + 11 ft per floor were dropped as "rail or flight
edge" on p28 and p32. A rail is never hatched as a wall and never tagged with a wall type: such a run is a wall.

INVARIANT: nothing is dropped without a named line - every pair the stair rule takes is in not_counted.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_layer_is_named_or_asked as G  # noqa: E402

Q = G.Q
Y, X0, X1 = 300.0, 200.0, 412.0          # a 6" wall 11'-9" long along a flight drawn from x 200 to 412


def flight():
    # the flight's treads run up and down (axis v): the stair climbs along x, the wall runs along it
    return [{"axis": "v", "rect": (X0, Y - 60, X1, Y + 60)}], ""


def read(tag=False, hatch=False, t=6.0):
    dr = [G._draw("A-WALL", G._seg(X0, Y, X1, Y), G._seg(X0, Y + t * Q, X1, Y + t * Q))]
    ws = []
    if tag:
        d, w = G.tag("9", 300, Y + 50, leader_to=(300, Y + 6 * Q))
        dr.append(d)
        ws.append(w)
    if hatch:
        dr.append(G._draw("HATCH", *[G._seg(x, Y + 1, x + 4, Y + 6 * Q - 1) for x in range(204, 408, 8)]))
    with patch("lib.plan_walls.stair_flights", lambda page, sheet: flight()):
        return G.read(dr, ws, widest_door_in=36.0, legend_tags={"9": 6.0})


def stair_named(res):
    return [n for n in res["not_counted"] if n["why"].startswith("stair")]


class ATaggedOrFilledWallIsNeverARail(unittest.TestCase):

    def test_a_bare_pair_along_a_flight_is_still_a_rail_and_is_named(self):
        res = read(t=2.0)                                          # a rail is drawn 1 1/2" to 2 1/2" in plan
        self.assertEqual([w for w in res["walls"] if w["axis"] == "h"], [])
        self.assertEqual(len(stair_named(res)), 1)                 # named, never silently dropped

    def test_a_bare_pair_as_thick_as_a_wall_is_a_wall(self):
        # the reference set's wall between its two flights: 6", untagged, 12'-6" along the flight - counted, untyped
        # (this file's first version drew the rail 6" thick: a drawing proved that wrong)
        res = read()
        got = [(w["status"], round(w["lf"], 1)) for w in res["walls"] if w["axis"] == "h"]
        self.assertEqual(got, [("untyped", round((X1 - X0) / Q / 12, 1))])
        self.assertEqual(stair_named(res), [])

    def test_a_wall_tag_makes_it_a_wall(self):
        res = read(tag=True)
        got = [(w["status"], w.get("type")) for w in res["walls"] if w["axis"] == "h"]
        self.assertEqual(got, [("typed", "9")])
        self.assertEqual(stair_named(res), [])

    def test_wall_fill_makes_it_a_wall(self):
        res = read(hatch=True)
        got = [w["status"] for w in res["walls"] if w["axis"] == "h"]
        self.assertEqual(got, ["untyped"])
        self.assertEqual(stair_named(res), [])

    def test_the_length_is_the_same_as_off_the_stair(self):
        res = read(tag=True)
        w = [w for w in res["walls"] if w["axis"] == "h"][0]
        self.assertAlmostEqual(w["lf"], (X1 - X0) / Q / 12, places=1)


if __name__ == "__main__":
    unittest.main()
