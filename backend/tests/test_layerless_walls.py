"""Walls on a drawing with NO CAD layers (lib.plan_walls_unlayered, lib.plan_walls_rooms).

Baily 3846 and Legion 109 print their plans without layers, so every
plan_walls record on them said "no wall layer on this sheet". The walls are
now read from the strokes: two black faces at a legend thickness with the
wall fill between them. A length is kept only where the rooms the walls close
match the areas the sheet prints (the room-area oracle).

What this guards (each fails without the change - the modules do not exist,
and the dispatch in plan_walls.floor_walls does not send a layerless page to
them):

  * a pair of lines at a legend thickness is a wall only with FILL between
    them: a text underline (two lines, no fill) is not;
  * the legend: a thickness followed by a rating names the tag beside it; a
    tag listed 3 times with 3 thicknesses (Baily P1D) keeps all three, so its
    thickness is never one number; "PROPOSED 4" UNRATED" is a 4" row;
  * the room oracle: a closed 10 x 12 ft room measures 120 SF and matches a
    printed 120 SF; against a printed 140 SF it disagrees; with a wall
    missing it is open and nothing is proven; one closed room holding two
    printed areas is checked against their sum;
  * a wall with no matched room beside it is "unproven", never typed;
  * a page with layers is never routed here (588's walls stay byte-identical).
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_walls_rooms as R  # noqa: E402
from lib import plan_walls_unlayered as U  # noqa: E402

PPI = 1.5            # points per inch: 1/4" = 1'-0"
FT = 12 * PPI        # 18 pt


def _evidence(bbox, rects):
    """An Evidence whose fill is True inside `rects` (points)."""
    w = int((bbox[2] - bbox[0]) * U.PPP) + 2
    h = int((bbox[3] - bbox[1]) * U.PPP) + 2
    fill = np.zeros((h, w), bool)
    for x0, y0, x1, y1 in rects:
        fill[int((y0 - bbox[1]) * U.PPP):int((y1 - bbox[1]) * U.PPP),
             int((x0 - bbox[0]) * U.PPP):int((x1 - bbox[0]) * U.PPP)] = True
    return U.Evidence(bbox, fill, np.zeros_like(fill))


class WallNeedsFillTests(unittest.TestCase):
    BBOX = (0.0, 0.0, 400.0, 300.0)

    def test_a_pair_at_a_legend_thickness_with_fill_is_a_wall(self):
        ev = _evidence(self.BBOX, [(50, 100, 250, 109)])           # 6" = 9 pt
        out = U.bands_legend([(100.0, 50.0, 250.0), (109.0, 50.0, 250.0)], PPI, [6.0], ev, "h")
        self.assertEqual(len(out), 1)
        face0, face1, along0, along1, t = out[0]
        self.assertAlmostEqual(face1 - face0, 9.0, places=1)
        self.assertAlmostEqual(along1 - along0, 200.0, places=1)
        self.assertEqual(t, 6.0)

    def test_the_same_pair_with_no_fill_is_not_a_wall(self):
        """A text underline is two lines 6" apart with nothing between."""
        ev = _evidence(self.BBOX, [])
        out = U.bands_legend([(100.0, 50.0, 250.0), (109.0, 50.0, 250.0)], PPI, [6.0], ev, "h")
        self.assertEqual(out, [])

    def test_a_pair_at_no_legend_thickness_is_not_a_wall(self):
        ev = _evidence(self.BBOX, [(50, 100, 250, 124)])           # 16"
        out = U.bands_legend([(100.0, 50.0, 250.0), (124.0, 50.0, 250.0)], PPI, [6.0, 10.0], ev, "h")
        self.assertEqual(out, [])


class CavityWallTests(unittest.TestCase):
    """A 10" cavity wall (Baily P1D): black faces 10 in apart, a thin tan leaf hard against each, WHITE air between. Its
    interior fill share is about 20%, so the plain band rule dropped it and every bathroom back wall, closet and chase
    drawn that way was left out of the takeoff. The cavity reading keeps it: both leaves are fill."""
    BBOX = (0.0, 0.0, 400.0, 300.0)
    FACES = [(100.0, 50.0, 250.0), (115.0, 50.0, 250.0)]              # 10" = 15 pt at this test's 1.5 pt/in
    LEAVES = [(50, 100.0, 250, 101.5), (50, 113.5, 250, 115.0)]

    def test_the_plain_rule_drops_it_and_the_cavity_reading_keeps_it(self):
        ev = _evidence(self.BBOX, self.LEAVES)
        self.assertEqual(U.bands_legend(self.FACES, PPI, [10.0], ev, "h"), [])
        out = U.bands_legend(self.FACES, PPI, [10.0], ev, "h", cavity=True)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0][4], 10.0)

    def test_a_wall_with_no_fill_is_still_not_a_wall_and_one_leaf_is_not_enough(self):
        self.assertEqual(U.bands_legend(self.FACES, PPI, [10.0], _evidence(self.BBOX, []), "h", cavity=True), [])
        one = _evidence(self.BBOX, self.LEAVES[:1])
        self.assertEqual(U.bands_legend(self.FACES, PPI, [10.0], one, "h", cavity=True), [])

    def test_the_fill_painted_under_its_black_faces_is_read_from_the_paths(self):
        """A leaf a point wide is lost under the faces in the render; the paths that paint it still say where it is."""
        d = {"items": [("l", (50.0, 101.0), (250.0, 101.0)), ("l", (250.0, 101.0), (250.0, 102.5)),
                       ("l", (250.0, 102.5), (50.0, 102.5)), ("l", (50.0, 102.5), (50.0, 101.0)),
                       ("re", (50.0, 109.5, 250.0, 111.0))]}
        rects = U.subpath_rects(d)
        self.assertEqual(len(rects), 2)
        self.assertEqual({tuple(round(v, 1) for v in r) for r in rects}, {(50.0, 101.0, 250.0, 102.5), (50.0, 109.5, 250.0, 111.0)})

    def test_one_wall_read_twice_is_counted_once(self):
        """Two faces of one 8 inch wall 1.5 inch apart were two pieces and 12 ft of wall counted twice (p16 of Baily)."""
        from lib.plan_walls import Piece
        a, b = Piece("h", 726.0, 735.0, 1770.0, 1932.0), Piece("h", 728.0, 737.0, 1770.0, 1932.0)
        out = U.dedupe_pieces([a, b])
        self.assertEqual(len(out), 1)
        self.assertEqual(round(out[0].b - out[0].a), 162)
        # two REAL walls with a gap between them (a chase) stay two
        c, d = Piece("h", 727.0, 738.0, 1000.0, 1100.0), Piece("h", 741.0, 752.0, 1000.0, 1100.0)
        self.assertEqual(len(U.dedupe_pieces([c, d])), 2)

    def test_a_skewed_band_is_a_counted_wall_with_its_own_quad(self):
        """Baily's southeast wing is drawn about 5 degrees off the axes: its walls are counted (a quad per wall, its bounding
        box only a place to cite), a stub is not, and a band read twice counts once. A negative length is a length."""
        def band(ang, n0, n1, u0, u1, t):
            th = np.radians(ang)
            co, si = np.cos(th), np.sin(th)
            quad = [(u0 * co - n0 * si, u0 * si + n0 * co), (u1 * co - n0 * si, u1 * si + n0 * co),
                    (u1 * co - n1 * si, u1 * si + n1 * co), (u0 * co - n1 * si, u0 * si + n1 * co)]
            return {"angle": ang, "quad": quad, "length_pt": u1 - u0, "thick_in": t, "legend_in": t}
        sk = [band(84.75, 100.0, 105.0, 0.0, 60.0, 4.0),            # a 4 in wall 60 pt long
              band(84.75, 100.5, 105.5, 0.0, 58.0, 4.0),            # the same wall read again
              band(84.75, 300.0, 311.0, 0.0, 12.0, 10.0),           # a stub: 12 pt is 1.1 thicknesses of 10 in
              band(174.75, 50.0, 55.0, 60.0, 0.0, 4.0)]             # drawn the other way round: negative length
        walls = U.skew_walls(sk, PPI, "PLAN")
        self.assertEqual(len(walls), 2)
        for w in walls:
            self.assertEqual(len(w["quads"]), 1)
            self.assertEqual(len(w["quads"][0]), 4)
            self.assertGreater(w["lf"], 0)
            self.assertEqual(w["status"], "untyped")
        self.assertEqual(sorted(w["skew_deg"] for w in walls), [84.75, 174.75])

    def test_what_is_already_read_is_not_read_twice(self):
        from lib.plan_walls import Piece
        have = [Piece("h", 100.0, 111.25, 50.0, 150.0)]
        cand = [Piece("h", 100.1, 111.3, 50.0, 250.0), Piece("v", 100.0, 111.0, 0.0, 50.0)]
        left = U.merge_new(have, cand)
        h = [p for p in left if p.axis == "h"]
        self.assertEqual([(round(p.a), round(p.b)) for p in h], [(150, 250)])      # only the stretch nobody read
        self.assertEqual(len([p for p in left if p.axis == "v"]), 1)                # another axis is another wall


def _box(text, x0, y0, x1, y1):
    return (text, x0, y0, x1, y1, "ltr")


class LegendTests(unittest.TestCase):
    def _row(self, tag, inches, y, x=100.0, rating="3HRS"):
        return [_box(tag, x, y, x + 20, y + 8),
                _box(f'{inches}"', x + 60, y, x + 76, y + 8),
                _box(rating, x + 80, y, x + 100, y + 8)]

    def test_a_tag_listed_three_times_keeps_all_three_thicknesses(self):
        boxes = (self._row("P1D", 10, 100) + self._row("P1D", 8, 130) + self._row("P1D", 6, 160)
                 + self._row("P1A", 6, 190))
        got = U.legend_types(boxes)
        self.assertEqual(got["by_tag"]["P1D"], [6.0, 8.0, 10.0])
        self.assertEqual(got["by_tag"]["P1A"], [6.0])

    def test_an_unrated_row_is_a_row(self):
        got = U.legend_types(self._row("P2", 4, 100, rating="UNRATED"))
        self.assertEqual(got["by_tag"], {"P2": [4.0]})

    def test_a_dimension_string_is_not_a_legend_row(self):
        boxes = [_box("P2", 100, 100, 120, 108), _box('6"', 160, 100, 176, 108), _box("x", 180, 100, 190, 108)]
        self.assertEqual(U.legend_types(boxes)["by_tag"], {})

    def test_w_dash_1_and_w1_are_one_type(self):
        self.assertEqual(U.norm_tag("W-1"), U.norm_tag("W1"))


def _room_grid(missing=None, size=1200.0):
    """A 10 x 12 ft room (interior) walled in 6" (9 pt) rectangles."""
    g = R.Grid((0.0, 0.0, size, size))
    walls = {"left": (100, 100, 109, 334), "right": (289, 100, 298, 334),
             "top": (100, 100, 298, 109), "bottom": (100, 325, 298, 334)}
    for k, r in walls.items():
        if k != missing:
            g.rect(r)
    return g


def _label(name, value, at):
    return SimpleNamespace(name=name, value=value, at=at, box=(at[0] - 5, at[1] - 3, at[0] + 5, at[1] + 3))


def _measure(grid, labels, kind="oracle"):
    pr = {"labels": labels, "rows": [], "oracle": labels if kind == "oracle" else [],
          "single": labels if kind != "oracle" else []}
    with mock.patch.object(R, "printed_rooms", return_value=pr):
        return R.measure([], grid, [], PPI)


class RoomOracleTests(unittest.TestCase):
    def test_a_closed_room_matches_its_printed_area(self):
        m = _measure(_room_grid(), [_label("BEDROOM", 120.0, (200.0, 220.0))])
        row = m["rooms"][0]
        self.assertEqual(row["status"], "matched", row)
        self.assertAlmostEqual(row["area"], 120.0, delta=2.4)
        self.assertTrue(m["matched_mask"].any())

    def test_a_printed_area_that_disagrees_is_not_matched(self):
        m = _measure(_room_grid(), [_label("BEDROOM", 140.0, (200.0, 220.0))])
        row = m["rooms"][0]
        self.assertEqual(row["status"], "disagrees", row)
        self.assertFalse(m["matched_mask"].any())

    def test_a_missing_wall_leaves_the_room_open(self):
        m = _measure(_room_grid(missing="bottom"), [_label("BEDROOM", 120.0, (200.0, 220.0))])
        row = m["rooms"][0]
        self.assertEqual(row["status"], "open", row)
        self.assertFalse(m["matched_mask"].any())

    def test_two_printed_areas_in_one_room_are_checked_against_their_sum(self):
        m = _measure(_room_grid(), [_label("LIVING", 70.0, (150.0, 150.0)),
                                    _label("KITCHEN", 50.0, (240.0, 280.0))])
        self.assertEqual([r["status"] for r in m["rooms"]], ["matched", "matched"])
        self.assertEqual([r["group"] for r in m["rooms"]], [2, 2])

    def test_a_room_only_a_single_figure_vouches_for_proves_nothing(self):
        """A label printed once (no Light & Air row) may match, but it is not the oracle."""
        m = _measure(_room_grid(), [_label("BEDROOM", 120.0, (200.0, 220.0))], kind="single")
        self.assertEqual(m["rooms"][0]["status"], "matched")
        self.assertFalse(m["matched_mask"].any())


class ProofGatingTests(unittest.TestCase):
    def test_a_wall_beside_a_matched_room_is_proven(self):
        g = _room_grid()
        m = _measure(g, [_label("BEDROOM", 120.0, (200.0, 220.0))])
        wall = {"pieces": [(100.0, 100.0, 298.0, 109.0)]}
        self.assertGreaterEqual(U._proof_share(wall, PPI, g, m["matched_mask"]), U.PROOF_SHARE)

    def test_a_wall_with_no_matched_room_beside_it_is_unproven(self):
        g = _room_grid()
        m = _measure(g, [_label("BEDROOM", 140.0, (200.0, 220.0))])
        wall = {"pieces": [(100.0, 100.0, 298.0, 109.0)]}
        self.assertLess(U._proof_share(wall, PPI, g, m["matched_mask"]), U.PROOF_SHARE)


def _dim(a, b, inches, line=500.0, axis="h"):
    r = (b - a) / (inches * PPI)
    return {"axis": axis, "line": line, "a": a, "b": b, "inches": inches, "ratio": r,
            "agrees": abs(r - 1) <= 0.015, "text": f"{inches:g}"}


class DimensionOracleTests(unittest.TestCase):
    def test_a_chain_of_agreeing_strings_spans_a_run_end_to_end(self):
        from lib import plan_walls_dims as D
        dims = [_dim(100, 280, 120), _dim(280, 460, 120)]            # 10' + 10' at 1.5 pt/in
        self.assertEqual(len(D.chain_proves(dims, "h", 480.0, 100.0, 460.0, PPI)), 2)

    def test_a_string_that_disagrees_with_the_drawing_proves_nothing(self):
        from lib import plan_walls_dims as D
        dims = [_dim(100, 460, 120)]                                 # 360 pt printed as 10'
        self.assertFalse(dims[0]["agrees"])
        self.assertIsNone(D.chain_proves(dims, "h", 480.0, 100.0, 460.0, PPI))

    def test_a_chain_that_stops_short_proves_nothing(self):
        from lib import plan_walls_dims as D
        dims = [_dim(100, 280, 120)]
        self.assertIsNone(D.chain_proves(dims, "h", 480.0, 100.0, 460.0, PPI))

    def test_a_string_on_the_other_axis_proves_nothing(self):
        from lib import plan_walls_dims as D
        dims = [_dim(100, 280, 120, axis="v")]
        self.assertIsNone(D.chain_proves(dims, "h", 480.0, 100.0, 280.0, PPI))


class DispatchTests(unittest.TestCase):
    def test_a_page_with_a_layer_is_not_unlayered(self):
        page = SimpleNamespace(drawings=[{"layer": "A-Wall"}, {"layer": None}])
        self.assertFalse(U.is_unlayered(page))

    def test_a_page_with_no_layer_anywhere_is_unlayered(self):
        page = SimpleNamespace(drawings=[{"layer": None}, {}])
        self.assertTrue(U.is_unlayered(page))

    def test_floor_walls_sends_a_layerless_page_to_the_unlayered_reader(self):
        from lib import plan_walls as pw
        page = SimpleNamespace(drawings=[{"layer": None}])
        with mock.patch.object(pw, "wall_lines", return_value={"h": [], "v": []}), \
                mock.patch.object(U, "floor_walls", return_value={"walls": [], "source": "unlayered"}) as f:
            out = pw.floor_walls(page, scale_sheet=object())
        f.assert_called_once()
        self.assertEqual(out.get("source"), "unlayered")

    def test_floor_walls_leaves_a_layered_page_with_no_wall_layer_refused(self):
        from lib import plan_walls as pw
        page = SimpleNamespace(drawings=[{"layer": "A-Anno"}])
        with mock.patch.object(pw, "wall_lines", return_value={"h": [], "v": []}), \
                mock.patch.object(U, "floor_walls") as f:
            out = pw.floor_walls(page, scale_sheet=object())
        f.assert_not_called()
        self.assertEqual(out["refusal"], "no wall layer on this sheet")


class TurnedWingTests(unittest.TestCase):
    """A wing drawn off the axes is read by turning the page square and running the ordinary detectors."""

    def test_a_negative_length_band_is_never_made(self):
        """Two faces drawn a hair apart (100.04 and 100.06) sorted into separate groups, and the merge test
        `u - end <= 0.1` fired for any u BEFORE the end: a piece with its end before its start, which the stub filter then
        dropped silently (a 71 pt wall of Baily's 3G)."""
        bbox = (0.0, 0.0, 400.0, 300.0)
        ev = _evidence(bbox, [(0, 100, 120, 115)])
        faces = [(100.04, 60.0, 100.0), (100.06, 0.0, 40.0), (115.0, 0.0, 100.0)]
        out = U.bands_legend(faces, PPI, [10.0], ev, "h")
        self.assertTrue(out)
        for s_, e_, a_, b_, _lt in out:
            self.assertGreater(b_, a_)

    def test_the_turned_page_puts_a_skewed_line_on_the_axis_and_back(self):
        th = np.radians(5.25)
        a = (100.0, 100.0)
        b = (100.0 + 200 * np.cos(th), 100.0 + 200 * np.sin(th))
        page = SimpleNamespace(width=500.0, height=500.0, drawings=[
            {"items": [("l", a, b)], "rect": (a[0], a[1], b[0], b[1]), "colour": (0, 0, 0), "filled": False, "width": 0.4}])
        tp = U.TurnedPage(page, -5.25, 200.0, 200.0)
        (x1, y1), (x2, y2) = tp.drawings[0]["items"][0][1:3]
        self.assertAlmostEqual(y1, y2, places=6)
        self.assertAlmostEqual(abs(x2 - x1), 200.0, places=6)
        bx, by = tp.back(x1, y1)
        self.assertAlmostEqual(bx, a[0], places=6)
        self.assertAlmostEqual(by, a[1], places=6)

    def test_the_wing_is_the_heaviest_long_off_axis_direction_and_hatch_is_not_one(self):
        th = np.radians(5.3)
        long_ = [(0.0, 10.0 * k, 300 * np.cos(th), 10.0 * k + 300 * np.sin(th)) for k in range(5)]
        hatch = [(0.0, 0.0, 30.0, 30.0)] * 400                    # 45 degrees, short
        phi, box = U.wing_of(long_ + hatch, PPI)
        self.assertAlmostEqual(phi, -5.3, places=1)
        self.assertIsNone(U.wing_of(hatch, PPI))

    def test_tiles_of_one_band_join_and_a_gap_joins_only_where_the_fill_runs_on(self):
        from lib.plan_walls import Piece
        bbox = (0.0, 0.0, 400.0, 300.0)
        a, b = Piece("h", 100.0, 115.0, 0.0, 29.0), Piece("h", 100.0, 115.0, 29.0, 58.0)
        self.assertEqual(len(U.join_pieces([a, b])), 1)
        c = Piece("h", 100.0, 115.0, 40.0, 69.0)                  # 12 pt of dashed-face gap, then another tile
        self.assertEqual(len(U.join_pieces([a, c])), 2)           # no evidence: no bridge
        filled = _evidence(bbox, [(0, 100, 120, 115)])
        self.assertEqual(len(U.join_pieces([a, c], filled, PPI)), 1)
        bare = _evidence(bbox, [(0, 100, 30, 115), (39, 100, 120, 115)])
        self.assertEqual(len(U.join_pieces([a, c], bare, PPI)), 2)    # a doorway has no fill

    def test_the_edges_of_a_tan_path_are_faces_even_a_hair_off_square(self):
        tan = {"items": [("l", (0.0, 100.0), (177.0, 100.2)), ("l", (177.0, 100.2), (177.0, 110.0)),
                         ("l", (177.0, 110.0), (0.0, 110.0)), ("l", (0.0, 110.0), (0.0, 100.0))],
               "rect": (0.0, 100.0, 177.0, 110.0), "colour": (253, 245, 200), "filled": True, "width": 0.0}
        out = U.fill_edges(SimpleNamespace(drawings=[tan]), (0.0, 0.0, 400.0, 300.0), {"h": [], "v": []})
        self.assertEqual(len(out["h"]), 2)
        self.assertEqual(len(out["v"]), 2)


class WhatAFaceLooksOntoTests(unittest.TestCase):
    """The face rule's probe: straight out from each long face, stopping at the first wall; the room is the nearest printed
    label that can be SEEN (no wall between) from the space reached."""

    def grid(self):
        g = R.Grid((0.0, 0.0, 300.0, 300.0))
        g.rect((50.0, 100.0, 250.0, 109.0))                  # the wall under test: a horizontal 6" wall
        g.rect((50.0, 140.0, 250.0, 149.0))                  # another wall 31 pt below it: inside the 3 ft (40 pt) probe
        return g

    def test_a_face_sees_the_label_of_its_room_and_a_face_onto_a_wall_sees_none(self):
        g = self.grid()
        marks = [("BEDROOM", 150.0, 60.0), ("LIVING", 150.0, 200.0)]
        lo, hi = U.piece_looks((50.0, 100.0, 250.0, 109.0), "h", g, marks, PPI)
        self.assertEqual(lo[0], "BEDROOM")                    # above: open floor, the label stands in plain view
        self.assertEqual(hi, [])                              # below: another wall within 3 ft

    def test_a_label_behind_a_wall_is_not_the_faces_room(self):
        g = R.Grid((0.0, 0.0, 300.0, 300.0))
        g.rect((50.0, 100.0, 250.0, 109.0))
        g.rect((50.0, 40.0, 250.0, 49.0))                     # a wall between the space and the label
        marks = [("BEDROOM", 150.0, 20.0)]
        lo, hi = U.piece_looks((50.0, 100.0, 250.0, 109.0), "h", g, marks, PPI)
        self.assertEqual(lo, [])


class ATiedVoteDoesNotDependOnTheHashSeed(unittest.TestCase):
    """`looks` decides which apartment's question a wall piece is in, so it decides that question's geometry_hash. The
    winner of a tied vote came from a set's iteration order, which follows PYTHONHASHSEED: after a server restart a piece
    could move apartments and a person's answer went stale. Now a tie between DIFFERENT room names is stored with its
    candidates (nearest first) for the confirm step to judge; a tie between the SAME name takes the nearest sighting,
    then x, y. No order or hash dependence."""

    PROBE = (
        "import sys, json\n"
        "sys.path.insert(0, '.')\n"
        "from lib import plan_walls_rooms as R, plan_walls_unlayered as U\n"
        "g = R.Grid((0.0, 0.0, 300.0, 300.0)); g.rect((50.0, 100.0, 250.0, 109.0))\n"
        # three samples (20/50/80 percent) see three labels, one vote each: a 1-1-1 tie
        "marks = %r\n"
        "print(json.dumps(U.piece_looks((50.0, 100.0, 250.0, 109.0), 'h', g, marks, %r)[0]))\n"
    )
    DIFFERENT = [("A", 90.0, 60.0), ("B", 150.0, 70.0), ("C", 210.0, 40.0)]       # seen at 38, 28 and 48 pt
    SAME = [("A", 90.0, 60.0), ("A", 150.0, 70.0), ("A", 210.0, 50.0)]           # the one at x 150 is seen nearest

    def under_seeds(self, marks):
        import os, subprocess, sys
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        got = set()
        for seed in range(8):
            env = dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONUTF8="1")
            r = subprocess.run([sys.executable, "-c", self.PROBE % (marks, PPI)], cwd=root, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            got.add(r.stdout.strip())
        return got

    def test_a_tie_between_different_names_is_stored_with_its_candidates_nearest_first_under_every_seed(self):
        self.assertEqual(self.under_seeds(self.DIFFERENT),
                         {'["B", 150.0, 70.0, [["B", 150.0, 70.0], ["A", 90.0, 60.0], ["C", 210.0, 40.0]]]'})

    def test_a_tie_between_the_same_name_takes_the_nearest_under_every_seed(self):
        self.assertEqual(self.under_seeds(self.SAME), {'["A", 150.0, 70.0]'})

    def test_the_answer_does_not_depend_on_the_order_of_the_votes(self):
        import itertools
        same = [("A", 1.0, 1.0, 9.0), ("A", 2.0, 2.0, 5.0), ("A", 1.0, 1.0, 4.0), ("A", 2.0, 2.0, 6.0)]
        self.assertEqual({repr(U._top_vote(list(p))) for p in itertools.permutations(same)}, {repr((("A", 1.0, 1.0), []))})   # 2-2, same name: nearest sighting (4)
        diff = [("A", 1.0, 1.0, 9.0), ("B", 2.0, 2.0, 5.0), ("A", 1.0, 1.0, 4.0), ("B", 2.0, 2.0, 6.0), ("C", 3.0, 3.0, 1.0)]
        self.assertEqual({repr(U._top_vote(list(p))) for p in itertools.permutations(diff)},
                         {repr((("A", 1.0, 1.0), [("A", 1.0, 1.0), ("B", 2.0, 2.0)]))})                       # 2-2 different names: both, nearest first

    def test_a_clear_majority_still_wins_alone(self):
        self.assertEqual(U._top_vote([("A", 1.0, 1.0, 9.0), ("B", 2.0, 2.0, 1.0), ("A", 1.0, 1.0, 8.0)]), (("A", 1.0, 1.0), []))


if __name__ == "__main__":
    unittest.main()
