"""WHAT THE OPERATOR'S TAPS ON BAILEY SHOWED (2026-12-21), on synthetic drawings only.

  * concrete: a stippled body that is a wall long is a wall (a stair core's, longer than the 200 pt the raster evidence
    reads); a short one is a COLUMN and is never wall length; a stippled sill inside a window is the window's;
  * what is not a wall: a band through a printed room-area figure (a rail under "STAIRS 68SF"), a piece lying on a column,
    a short thin unproven piece that touches nothing (a counter) - never blue, never asked, never counted;
  * a door at a corner: a partition that stops short of a perpendicular wall is bridged when a size label names the gap;
  * the corridor question shows the corridor's walls the apartments share, in blue;
  * the name of the question is in a strip above the drawing, never over it;
  * an outside wall's blue runs through windows and columns;
  * identical apartments are asked once, one answer stored per place.
Run alone: python -m pytest tests/test_walls_from_taps.py
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_wall_confirm as wc  # noqa: E402
from lib import plan_walls_rooms as R  # noqa: E402
from lib import plan_walls_unlayered as U  # noqa: E402
from lib.plan_walls import Piece  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402

PPI = 1.125      # Baily: 3/16" = 1'-0"


def body(x0, y0, x1, y1, marks=14):
    """A grey-filled concrete body with `marks` black stipple marks inside it, as the drawing paints them."""
    ds = [{"colour": (214, 214, 214), "filled": True, "rect": (x0, y0, x1, y1),
           "items": [("re", (x0, y0, x1, y1))]}]
    for i in range(marks):
        mx, my = x0 + (x1 - x0) * (i + 0.5) / marks, y0 + (y1 - y0) / 2
        ds.append({"colour": (0, 0, 0), "filled": False, "rect": (mx, my, mx + 1, my + 1), "items": [("l", (mx, my), (mx + 1, my + 1))]})
    return ds


class Page:
    def __init__(self, drawings):
        self.drawings = drawings


class Concrete(unittest.TestCase):
    LEGEND = [4.0, 6.0, 8.0, 10.0, 12.0]
    BBOX = (0, 0, 1000, 1000)

    def test_a_long_stippled_body_is_a_wall_even_past_200_points_and_a_short_one_is_a_column(self):
        wall = body(100, 100, 410, 113.5)             # 12 in x 276 in: a stair core's wall, 310 pt long
        col = body(500, 100, 513.5, 127)              # 12 x 24 in: Baily's column
        pilaster = body(600, 100, 633.8, 113.5)       # 30 x 12 in: a pilaster in an outside wall
        bodies = U.concrete_bodies(Page(wall + col + pilaster), self.BBOX)
        self.assertEqual(len(bodies), 3)
        walls, cols = U.split_concrete(bodies, PPI, self.LEGEND)
        self.assertEqual([(w.axis, round(w.a), round(w.b)) for w in walls], [("h", 100, 410)])
        self.assertEqual(len(cols), 2)

    def test_a_body_with_too_few_marks_is_no_concrete_and_a_hatch_field_is_not_a_wall(self):
        self.assertEqual(U.concrete_bodies(Page(body(100, 100, 410, 113.5, marks=3)), self.BBOX), [])
        walls, cols = U.split_concrete([(0, 0, 300, 200)], PPI, self.LEGEND)       # a 12 ft x 16 ft field: no legend thickness
        self.assertEqual((walls, cols), ([], []))

    def test_abutting_bodies_of_one_wall_are_one_piece(self):
        walls, _ = U.split_concrete([(100, 100, 250, 113.5), (250.5, 100, 400, 113.5)], PPI, self.LEGEND)
        self.assertEqual([(round(w.a), round(w.b)) for w in walls], [(100, 400)])

    def test_a_piece_lying_on_a_column_is_dropped(self):
        col = (500.0, 100.0, 513.5, 127.0)
        on = Piece("v", 500, 513.5, 100, 127)
        beside = Piece("h", 100, 113.5, 20, 400)
        kept, dropped = U.drop_columns([on, beside], [col])
        self.assertEqual((kept, dropped), ([beside], [on]))


class RoundTwo(unittest.TestCase):
    """Lead review of PR 1134: the stair/elevator concrete was fragmented by the dedupe, a long parking wall painted as
    strips was never read, an outer wall 10 in thick was asked in an apartment only, and closets were blue in the corridor."""
    LEGEND = [4.0, 6.0, 8.0, 10.0, 12.0]

    def test_the_whole_body_replaces_the_fragments_the_dedupe_left_of_the_same_band(self):
        body_wall = Piece("v", 1737, 1750.5, 848.7, 948.6)
        fragments = [Piece("v", 1737, 1750.5, 856.0, 948.6), Piece("v", 1737, 1750.5, 849.8, 852.6)]
        leaf = Piece("v", 1732.5, 1737, 858.5, 954.8)          # a finish layer BESIDE the body: another wall, it stays
        other_axis = Piece("h", 1737, 2014, 948.6, 962.1)
        got = U.concrete_first(fragments + [leaf, other_axis], [body_wall])
        self.assertEqual([(p.axis, p.s, p.a, p.b) for p in got],
                         [("v", 1732.5, 858.5, 954.8), ("h", 1737, 948.6, 962.1), ("v", 1737, 848.7, 948.6)])

    def test_a_long_wall_painted_as_strips_in_one_path_is_read_strip_by_strip_and_the_strips_join(self):
        strips = [(537.3, 51.8, 803.9, 63.1), (988.9, 51.8, 1931.8, 63.1), (2148.0, 51.8, 2349.6, 63.1)]
        d = {"colour": (214, 214, 214), "filled": True, "rect": (537.3, 51.8, 2349.6, 63.1),
             "items": [("re", s_) for s_ in strips]}
        ds = [d]
        for i in range(180):
            mx = 540 + i * 10
            ds.append({"colour": (0, 0, 0), "filled": False, "rect": (mx, 57, mx + 1, 58), "items": [("l", (mx, 57), (mx + 1, 58))]})
        bodies = U.concrete_bodies(Page(ds), (0, 0, 3000, 1000))
        self.assertEqual(sorted(bodies), sorted(strips))

    def test_a_face_onto_open_air_is_the_outside_and_one_onto_a_closet_is_not(self):
        occ = R.Grid((0, 0, 400, 300))
        occ.rect((100, 100, 300, 110.5))                    # the facade wall
        occ.rect((100, 150, 104.5, 190))                    # a closet end 40 pt below it ...
        occ.rect((100, 190, 160, 194.5))
        face_only = [[], ["LIVING ROOM", 200, 150]]         # up: nothing printed; down: a room
        self.assertEqual(U.piece_open_air((100, 100, 300, 110.5), "h", occ, PPI, face_only), [True, False])
        blocked = [[], []]                                  # a wall stands 8 ft away on the low side
        occ2 = R.Grid((0, 0, 400, 300))
        occ2.rect((100, 100, 130, 104.5))
        occ2.rect((100, 130, 130, 134.5))
        self.assertEqual(U.piece_open_air((100, 100, 130, 104.5), "h", occ2, PPI, blocked), [True, False])

    def test_an_outer_wall_with_an_open_face_is_in_the_corridors_question_and_the_apartments(self):
        rows = party_rows()
        rows[2]["payload"]["open_air"] = [[True, False]]                      # 2A's wall at y 300: its low face is open air
        us = {u["kind"]: u for u in wc.questions(rows, {})["units"]}
        self.assertIn(300, [pc["rect"][1] for pc in us["core"]["pieces"]])
        self.assertIn(300, [pc["rect"][1] for pc in us["apartment"]["pieces"]])

    def test_a_closet_wall_is_the_apartments_and_not_blue_in_the_corridor(self):
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 80, 120, status="unproven", lf=4.0, measured="P1A", w=40)]
        rows[0]["payload"]["room_marks"] = [{"name": "LIVING ROOM", "x": 100, "y": 150}]
        rows[1]["payload"]["looks"] = [[[], []]]
        self.assertEqual([u["kind"] for u in wc.questions(rows, {})["units"]], ["apartment"])
        rows[1]["payload"]["lf"] = 20.0
        self.assertEqual([u["kind"] for u in wc.questions(rows, {})["units"]], ["core"])


class NotWalls(unittest.TestCase):
    def test_a_band_through_a_printed_room_figure_is_no_wall(self):
        rail = Piece("h", 724, 733, 1771, 1933)
        wall = Piece("h", 900, 909, 1771, 1933)
        kept, dropped = U.drop_through_labels([rail, wall], [(1877.9, 715.8)])
        self.assertEqual((kept, dropped), ([wall], [rail]))

    def test_a_short_thin_unproven_piece_that_touches_nothing_is_a_fixture_and_a_proven_one_is_kept(self):
        def w(rect, status="unproven", thick=4.0, lf=2.0):
            return {"status": status, "pieces": [rect], "lf": lf, "thick_in": thick, "axis": "h"}
        counter = w([100, 100, 130, 104.5])
        beside_wall = w([300, 100, 330, 104.5])
        long_wall = w([320, 100, 600, 104.5], lf=17.0)
        proven = w([800, 100, 830, 104.5], status="typed")
        kept, gone = U.drop_fixtures([counter, beside_wall, long_wall, proven])
        self.assertEqual(gone, [counter])
        self.assertEqual(len(kept), 3)

    def test_the_confirm_step_keeps_a_rail_under_a_label_out_of_every_picture(self):
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, status="unproven", lf=30.0, measured="P1A", w=60),
                F.wall(15, 90, 400, status="unproven", lf=30.0, measured="P1A", w=60)]
        rows[0]["payload"]["room_marks"] = [{"name": "LIVING ROOM", "x": 120, "y": 94}]     # the figure sits on the first wall
        us = wc.questions(rows, {})["units"]
        rects = [pc["rect"] for u in us for pc in u["pieces"]]
        self.assertEqual(rects, [[90, 400, 150, 404]])


class CornerDoors(unittest.TestCase):
    def grid(self, pieces):
        g = R.Grid((0, 0, 400, 300))
        for p in pieces:
            g.rect(p.rect())
        return g

    def test_a_partition_that_stops_short_of_a_perpendicular_wall_is_bridged_when_a_label_names_the_gap(self):
        part = Piece("h", 100, 104.5, 20, 100)             # runs along x to x = 100
        side = Piece("v", 140, 150, 20, 200)               # the bathroom wall at x = 140: a 40 pt = 35 in gap
        g = self.grid([part, side])
        mid = (120.0, 102.25)
        got = R.perp_bridges([part, side], PPI, g, [(mid[0], mid[1] + 8, 36.0)])
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0][0], round(got[0][1]), round(got[0][2])), ("h", 100, 140))
        self.assertEqual(R.perp_bridges([part, side], PPI, g, []), [])                   # no label: no bridge
        self.assertEqual(R.perp_bridges([part, side], PPI, g, [(mid[0], mid[1] + 8, 60.0)]), [])   # a label of another width


def party_rows():
    """2A's partition looks onto 2A's room on one face and onto the corridor on the other."""
    rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, status="unproven", lf=30.0, measured="P1A", w=80),
            F.wall(15, 90, 300, status="unproven", lf=30.0, measured="P1A", w=80)]
    rows[0]["payload"]["room_marks"] = [{"name": "LIVING ROOM", "x": 120, "y": 150}, {"name": "CORRIDOR", "x": 120, "y": 40}]
    rows[1]["payload"]["looks"] = [[["LIVING ROOM", 120, 150], ["CORRIDOR", 120, 40]]]
    rows[2]["payload"]["looks"] = [[["LIVING ROOM", 120, 150], []]]
    return rows


class TheCorridorAsksItsSharedWalls(unittest.TestCase):
    def test_a_wall_whose_face_looks_onto_the_corridor_is_in_the_corridors_question_too(self):
        us = {u["kind"]: u for u in wc.questions(party_rows(), {})["units"]}
        core_rects = [pc["rect"] for pc in us["core"]["pieces"]]
        self.assertEqual(core_rects, [[90, 90, 170, 94]])
        self.assertEqual(sorted(pc["rect"][1] for pc in us["apartment"]["pieces"]), [90, 300])
        shared = next(pc for pc in us["apartment"]["pieces"] if pc["rect"][1] == 90)
        self.assertEqual(shared["n_units"], 2)


class ThePicture(unittest.TestCase):
    class Black:
        width, height = 2000.0, 600.0

        def render(self, clip, dpi):
            from PIL import Image
            return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)), (0, 0, 0))

    def test_the_name_is_in_a_strip_above_the_drawing_and_the_note_below(self):
        from io import BytesIO
        from PIL import Image
        q = wc.questions(party_rows(), {})
        u = next(x for x in q["units"] if x["kind"] == "core")
        info = {}
        png, w, h = wc.render_crop(self.Black(), u, [x for x in q["units"] if x["id"] != u["id"]], info=info)
        img = Image.open(BytesIO(png)).convert("RGB")
        self.assertEqual(h, info["top"] + info["drawing_height"] + (h - info["top"] - info["drawing_height"]))
        self.assertGreater(info["top"], 20)
        self.assertEqual(img.getpixel((5, 3)), (255, 255, 255))                       # the strip is blank paper
        # the drawing's first row (page = black, faded to grey) is not covered by the name
        row = [img.getpixel((x, info["top"] + 1)) for x in range(0, w, 7)]
        self.assertTrue(all(c != wc.BLUE and c != (255, 255, 255) for c in row))
        self.assertGreater(h, info["top"] + info["drawing_height"])                   # the note has its own strip

    def test_an_outside_walls_blue_runs_through_a_window_and_a_column_but_not_through_a_door(self):
        a = {"row": "r", "axis": "h", "rect": [100, 100, 200, 112]}
        b = {"row": "r2", "axis": "h", "rect": [300, 100, 400, 112]}
        c = {"row": "r3", "axis": "h", "rect": [520, 100, 600, 112]}
        window = [200, 90, 300, 130]
        column = [400, 100, 420, 112]
        self.assertEqual(len(wc.runs([a, b, c])), 3)                                   # nothing explains the gaps
        self.assertEqual([[round(v) for v in r] for r in wc.runs([a, b], [window])], [[100, 100, 400, 112]])
        got = wc.runs([a, b, c], [window, column])                                     # 420 -> 520 is a door: not crossed
        self.assertEqual(sorted(round(r[0]) for r in got), [100, 520])
        self.assertEqual(sorted(round(r[2]) for r in got), [400, 600])


def rooms_rows(apts, shift=0.0, area=95.0, tweak=0.0):
    """Apartments `apts` = [(name, page, x, y)] that print the same rooms and have the same walls (moved by `shift`)."""
    rows = []
    for page in sorted({p for _n, p, _x, _y in apts}):
        rows.append(F.oracle(page, [([n], x, y) for n, p, x, y in apts if p == page]))
        rows[-1]["payload"]["room_marks"] = [{"name": "BEDROOM #1", "x": x + 20, "y": y + 20, "value": area} for n, p, x, y in apts if p == page]
    for n, p, x, y in apts:
        for dx, dy, ax in ((0, 0, "h"), (0, 80, "h"), (0, 0, "v")):
            r = F.wall(p, x - 10 + dx + (tweak if (n == "3B" and dy == 80) else 0), y - 10 + dy, status="unproven", lf=8.0,
                       measured="P1A", axis=ax, w=70)
            r["payload"]["looks"] = [[["BEDROOM #1", x + 20, y + 20], []]]
            rows.append(r)
    return rows


class IdenticalApartmentsAreAskedOnce(unittest.TestCase):
    APTS = [("2B", 15, 100, 100), ("3B", 15, 700, 100)]

    def asked(self, rows):
        return wc.questions(rows, {})

    def test_two_apartments_that_print_the_same_rooms_and_trace_the_same_walls_are_one_question(self):
        q = self.asked(rooms_rows(self.APTS))
        self.assertEqual(len(q["questions"]), 1)
        qq = q["questions"][0]
        self.assertEqual(sorted(c["name"] for c in qq["covers"]), ["2B", "3B"])
        self.assertEqual({u["group"] for u in q["units"] if u["needs_answer"]}, {qq["id"]})
        self.assertIn("also covers 1 identical apartment", wc.person_question(qq, 1, 1)["question"])

    def test_walls_that_differ_by_more_than_the_tolerance_or_rooms_that_differ_are_asked_separately(self):
        self.assertEqual(len(self.asked(rooms_rows(self.APTS, tweak=2.0))["questions"]), 1)          # 2 pt = 1.8 in: inside 2 in
        self.assertEqual(len(self.asked(rooms_rows(self.APTS, tweak=6.0))["questions"]), 2)          # 5.3 in: outside
        rows = rooms_rows(self.APTS)
        rows[0]["payload"]["room_marks"][0]["value"] = 101.0
        self.assertEqual(len(self.asked(rows)["questions"]), 2)                                       # not the same room area

    def test_with_no_printed_rooms_to_compare_nothing_is_grouped(self):
        rows = rooms_rows(self.APTS)
        for r in rows:
            if r["payload"].get("kind") == "oracle_proof":
                r["payload"]["room_marks"] = []
            r["payload"].pop("looks", None)                       # the walls belong to the apartment whose name is nearest
        self.assertEqual(len(self.asked(rows)["questions"]), 2)

    def test_one_answer_is_stored_for_each_place_marked_as_a_group_answer_and_settles_every_place(self):
        rows = rooms_rows(self.APTS)
        q = self.asked(rows)["questions"][0]
        docs = wc.make_group_answers("P", "C", q, "yes", user_id="u", name="Dana", role="pm",
                                     now=datetime(2026, 12, 21, tzinfo=timezone.utc))
        self.assertEqual(sorted(d["name"] for d in docs), ["2B", "3B"])
        self.assertTrue(all(d["from_group"] == q["id"] and len(d["group_places"]) == 2 for d in docs))
        self.assertEqual(len({d["geometry_hash"] for d in docs}), 2)                 # each bound to its own picture
        answers = {d["question_id"]: d for d in docs}
        after = wc.questions(rows, answers)
        self.assertEqual([u["state"] for u in after["units"]], [wc.CONFIRMED, wc.CONFIRMED])
        self.assertEqual(wc.takeoff(rows, answers)["by_person"], 2)

    def test_a_question_that_covers_only_itself_stores_exactly_the_old_document(self):
        rows = F.rows()
        q = wc.questions(rows, {})["questions"][0]
        docs = wc.make_group_answers("P", "C", q, "no", user_id="u", name="Dana", role="pm", now=datetime(2026, 12, 21, tzinfo=timezone.utc),
                                     missing_taps=[(0.5, 0.5)])
        old = wc.make_answer("P", "C", q, "no", user_id="u", name="Dana", role="pm", now=datetime(2026, 12, 21, tzinfo=timezone.utc),
                             missing_taps=[(0.5, 0.5)])
        self.assertEqual(docs, [old])


if __name__ == "__main__":
    unittest.main()
