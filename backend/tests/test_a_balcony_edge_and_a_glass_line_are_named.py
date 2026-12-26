"""A BALCONY'S EDGE AND A GLASS PARTITION ARE NAMED FOR WHAT THEY ARE (2026-12-24; lib.plan_walls.balcony_edges,
glazed_partitions).

A single line that closes an outline outside the building with its outer face, or that a rail's note is written along, is
a balcony's or terrace's edge: named with its feet, no wall, and no floor's wall total waits for it. A single line inside
the building, or on its outer wall, stays a wall face with no partner. A pair of lines on a glass layer in no counted wall
and no window opening is named once, with its feet, as glazing.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_tag_names_every_wall_its_leaders_reach as M  # noqa: E402
import test_every_wall_line_ends_somewhere as E  # noqa: E402

G, Q, L = E.G, E.Q, E.L
EDGE, FACE, GLASS = "balcony or terrace edge", "one face only", "glazed partition or storefront"
#: a house: outer walls 10" thick, 400..1000 by 400..800
HOUSE = [E.hb(400, 400, 1000, 10.0), E.hb(785, 400, 1000, 10.0), E.vb(400, 415, 785, 10.0), E.vb(985, 415, 785, 10.0)]


def line(*pts, layer=L):
    return G._draw(layer, *[G._seg(*a, *b) for a, b in zip(pts, pts[1:])])


def reads(dr, words=()):
    rng = random.Random(5)
    for f in M.turns():
        d2, _w, _t = M.moved(dr, [], [], f, rng)
        pg = G.Page(d2, [])
        pg.directed_word_boxes = []
        for t, x, y, along in words:
            hw, hh = (4.0 * len(t) / 2, 4.0) if along == "h" else (4.0, 4.0 * len(t) / 2)
            (x0, y0), (x1, y1) = f(x - hw, y - hh), f(x + hw, y + hh)
            x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
            pg.directed_word_boxes.append((t, x0, y0, x1, y1, "ltr" if x1 - x0 > y1 - y0 else "btt"))
        from lib import plan_walls as pw
        yield pw.floor_walls(pg, scale_sheet=G.Sheet(G.VP((-3000, -3000, 3000, 3000))), legend_thickest_in=12.0,
                             widest_door_in=36.0, legend_tags=dict(E.LEGEND), legend_thicknesses=list(E.ALL))


def said(res):
    return {n["what"]: (n["lf"], n["n"]) for n in E.named(res)}


class ABalconysEdge(unittest.TestCase):

    def test_three_sides_of_a_balcony_outside_the_outer_wall(self):
        for res in reads(HOUSE + [line((600, 400), (600, 330), (780, 330), (780, 400))]):
            got = said(res)
            self.assertNotIn(FACE, got)
            self.assertAlmostEqual(got[EDGE][0], (70 + 180 + 70) / 18, delta=0.3)

    def test_the_edge_of_a_balcony_set_back_between_two_outer_walls(self):
        # the outer wall steps back between two wings; one line closes the front
        dr = [E.hb(400, 400, 600, 10.0), E.vb(585, 415, 500, 10.0), E.hb(500, 585, 815, 10.0), E.vb(800, 415, 500, 10.0),
              E.hb(400, 800, 1000, 10.0), line((600, 440), (800, 440))]
        for res in reads(dr, [('42"', 690, 434, "h"), ("RAIL", 710, 434, "h")]):
            self.assertNotIn(FACE, said(res))
            self.assertAlmostEqual(said(res)[EDGE][0], 200 / 18, delta=0.3)
        for res in reads(dr):                       # with no note it may be the outer wall itself: not settled
            self.assertNotIn(EDGE, said(res))

    def test_a_line_inside_the_building_stays_a_face_with_no_partner(self):
        for res in reads(HOUSE + [line((600, 415), (600, 500), (780, 500), (780, 415))]):
            self.assertNotIn(EDGE, said(res))
            self.assertAlmostEqual(said(res)[FACE][0], 350 / 18, delta=0.3)

    def test_an_outer_wall_drawn_as_one_line_stays_a_face(self):
        # the building's own fourth side: nothing closes behind it but the rooms
        for res in reads([HOUSE[0], HOUSE[2], HOUSE[3], line((400, 800), (1000, 800))] ):
            self.assertNotIn(EDGE, said(res))
            self.assertIn(FACE, said(res))

    def test_a_bay_open_to_the_room_behind_it_stays_a_face(self):
        dr = [E.hb(400, 400, 610, 10.0), E.hb(400, 770, 1000, 10.0)] + HOUSE[1:] + [line((600, 400), (600, 330), (780, 330), (780, 400))]
        for res in reads(dr):
            self.assertNotIn(EDGE, said(res))

    def test_a_rails_note_written_along_a_line_names_it(self):
        edge = line((700, 415), (700, 600))
        for words, want in (([('42"', 706, 470, "v"), ("RAIL", 706, 490, "v")], EDGE), ([("CHAIR", 706, 470, "v"), ("RAIL", 706, 491, "v")], FACE),
                            ([("RAIL", 760, 500, "v")], FACE), ([("RAIL", 706, 500, "h")], FACE)):
            for res in reads(HOUSE + [edge], words):
                self.assertEqual({EDGE, FACE} & set(said(res)), {want}, words)

    def test_no_total_waits_for_it(self):
        from lib import plan_takeoff_trades as tt
        self.assertIn(EDGE, tt.NOT_WALL_INK)
        self.assertIn(GLASS, tt.NOT_WALL_INK)


class AGlassPartition(unittest.TestCase):

    def test_a_pair_on_a_glass_layer_is_named_once(self):
        pair = [line((600, 600), (765, 600), layer="A-GLAZ"), line((600, 606), (765, 606), layer="A-GLAZ"), line((600, 603), (765, 603), layer="A-GLAZ")]
        for res in reads(HOUSE + pair):
            self.assertAlmostEqual(said(res)[GLASS][0], 165 / 18, delta=0.3)
            self.assertEqual(said(res)[GLASS][1], 1)

    def test_glass_in_a_walls_opening_is_that_window(self):
        dr = [E.hb(400, 400, 600, 10.0), E.hb(400, 700, 1000, 10.0)] + HOUSE[1:] + [
            line((600, 405), (700, 405), layer="A-GLAZ"), line((600, 410), (700, 410), layer="A-GLAZ")]
        for res in reads(dr):
            self.assertNotIn(GLASS, said(res))


if __name__ == "__main__":
    unittest.main()
