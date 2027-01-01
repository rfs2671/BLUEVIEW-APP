"""THE WALL CONFIRMATION QUESTIONS (lib.plan_wall_confirm; Roy, 2026-12-18), without a drawing or a database.

  window pieces are never walls and never asked about; a unit whose walls the drawings already prove is never asked;
  an answer binds to the geometry shown (changed walls: asked again); no/not-sure leave a unit uncounted with the
  plain reason; a floor's LF is given only when every apartment and the core is proven or confirmed (never partial);
  the typical sheet's answer covers floors 5, 6 and 7 and says so; largest first.
Run alone: python -m pytest tests/test_wall_confirm.py
"""
from __future__ import annotations

import copy
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_wall_confirm as wc  # noqa: E402
from lib import plan_walls_unlayered as U  # noqa: E402
import wall_confirm_fixture as F  # noqa: E402


def ans(u, value, **kw):
    return {u["id"]: wc.make_answer("P", "C", u, value, user_id="u1", name="Dana", role="pm", now=datetime(2026, 12, 18, tzinfo=timezone.utc))}


class Asking(unittest.TestCase):
    def setUp(self):
        self.rows = F.rows()
        self.q = wc.questions(self.rows, {})

    def test_only_units_with_an_unproven_wall_are_asked_and_windows_are_not_walls(self):
        names = [(u["kind"], u["name"]) for u in self.q["questions"]]
        self.assertEqual(sorted(names), [("apartment", "2A"), ("apartment", "5A"), ("core", "core")])
        two_b = next(u for u in self.q["units"] if u["name"] == "2B")
        self.assertEqual(two_b["state"], wc.PROVEN)                       # all proven: no question
        self.assertFalse(two_b["needs_answer"])
        every_wall = [w for u in self.q["units"] for w in u["walls"]]
        self.assertFalse([w for w in every_wall if w["status"] == "window"])

    def test_biggest_first_by_the_length_each_would_confirm(self):
        self.assertEqual([u["name"] for u in self.q["questions"]], ["core", "5A", "2A"])      # 50, 40, 30 LF

    def test_words_name_the_apartment_and_the_typical_plan_covers_three_floors(self):
        u = next(x for x in self.q["questions"] if x["name"] == "2A")
        pq = wc.person_question(u, 1, 3)
        self.assertEqual(pq["question"], "Do the blue lines cover every wall inside apartment 2A?")
        self.assertEqual(pq["buttons"], {"yes": "Yes, all walls are there", "no": "No, some are missing or wrong", "not_sure": "Not sure"})
        t = next(x for x in self.q["questions"] if x["name"] == "5A")
        self.assertEqual(t["floors"], [5, 6, 7])
        self.assertIn("floors 5, 6, 7", wc.person_question(t, 1, 3)["help"])
        self.assertIn("typical", wc.person_question(t, 1, 3)["where"])


class Answering(unittest.TestCase):
    def setUp(self):
        self.rows = F.rows()
        self.q = wc.questions(self.rows, {})
        self.u = next(x for x in self.q["questions"] if x["name"] == "2A")

    def state(self, answers):
        return next(x for x in wc.questions(self.rows, answers)["units"] if x["id"] == self.u["id"])

    def test_yes_confirms_no_and_not_sure_do_not_and_say_why(self):
        self.assertEqual(self.state(ans(self.u, "yes"))["state"], wc.CONFIRMED)
        no = self.state(ans(self.u, "no"))
        self.assertEqual((no["state"], no["reason"]), (wc.MISSING, wc.said_no(ans(self.u, "no")[self.u["id"]])))
        ns = self.state(ans(self.u, "not_sure"))
        self.assertEqual((ns["state"], ns["reason"]), (wc.NOT_CONFIRMED, "not confirmed"))
        self.assertEqual(self.state({})["reason"], "not confirmed")

    def test_a_changed_wall_takes_the_answer_back_and_asks_again(self):
        a = ans(self.u, "yes")
        rows = copy.deepcopy(self.rows)
        w = next(r for r in rows if r["payload"].get("pieces") and r["payload"]["pieces"][0][0] == 90 and r["payload"]["pieces"][0][1] == 90 and r["page_number"] == 15)
        w["payload"]["pieces"] = [[90, 90, 91.5, 94]]                        # the re-read moved the wall
        st = next(x for x in wc.questions(rows, a)["units"] if x["id"] == self.u["id"])
        self.assertEqual(st["state"], wc.NOT_CONFIRMED)
        self.assertTrue(st["stale"])
        self.assertIn("changed", st["reason"])
        self.assertNotEqual(st["geometry_hash"], self.u["geometry_hash"])

    def test_a_better_proof_does_not_change_what_the_person_looked_at(self):
        a = ans(self.u, "yes")
        rows = copy.deepcopy(self.rows)
        next(r for r in rows if r["status"] == "unproven" and r["page_number"] == 15 and r["payload"]["lf"] == 30.0)["status"] = "untyped"
        st = next(x for x in wc.questions(rows, a)["units"] if x["id"] == self.u["id"])
        self.assertEqual(st["geometry_hash"], self.u["geometry_hash"])


class TheTakeoff(unittest.TestCase):
    def test_no_floor_total_until_every_unit_is_proven_or_confirmed(self):
        rows = F.rows()
        t = wc.takeoff(rows, {})
        f2 = next(f for f in t["floors"] if f["sheet"] == "A-15")
        self.assertEqual((f2["state"], f2["lf_by_type"], f2["lf_total"], f2["left"]), ("waiting", None, None, 2))
        self.assertEqual((t["apartments"], t["apartments_settled"], t["by_drawings"], t["by_person"]), (3, 1, 1, 0))
        text = "\n".join(wc.takeoff_text(t))
        self.assertIn("Walls: 1 of 3 apartments confirmed (1 proven by the drawings, 0 confirmed by a person)", text)
        self.assertIn("2nd floor: no wall length yet. 2 of 3 questions still to answer", text)
        self.assertNotIn("LF of wall", text)                                  # never a partial total

    def test_one_yes_is_still_not_a_floor_all_yes_gives_lf_by_wall_type(self):
        rows = F.rows()
        q = wc.questions(rows, {})
        a = {}
        for u in q["questions"]:
            a.update(ans(u, "yes"))
        t = wc.takeoff(rows, a)
        f2 = next(f for f in t["floors"] if f["sheet"] == "A-15")
        self.assertEqual(f2["state"], "complete")
        self.assertEqual(f2["lf_by_type"], {"P1A": 42.0, "P1B": 20.0, "W1": 50.0, "type not shown": 5.0})
        self.assertAlmostEqual(f2["lf_total"], 117.0)
        text = "\n".join(wc.takeoff_text(t))
        self.assertIn("2nd floor: 117.0 LF of wall in all", text)
        self.assertIn("P1A 42.0 LF", text)
        ty = next(f for f in t["floors"] if f["sheet"] == "A-18")
        self.assertEqual(ty["floors"], [5, 6, 7])
        self.assertIn("Floors 5, 6 and 7 (typical plan): 100.0 LF of wall in all on each of these floors", text)
        self.assertIn("3 of 3 apartments confirmed", text)

    def test_a_no_keeps_the_floor_waiting(self):
        rows = F.rows()
        q = wc.questions(rows, {})
        a = {}
        for u in q["questions"]:
            a.update(ans(u, "no" if u["name"] == "2A" else "yes"))
        t = wc.takeoff(rows, a)
        f2 = next(f for f in t["floors"] if f["sheet"] == "A-15")
        self.assertEqual((f2["state"], f2["lf_total"]), ("waiting", None))
        self.assertIn("that walls are missing or wrong", "\n".join(wc.takeoff_text(t)))


class SheetrockFromTheDeckAnswers(unittest.TestCase):
    def test_a_complete_floor_uses_the_existing_picked_deck_height_and_an_unpicked_floor_makes_no_square_feet(self):
        from lib import plan_deck_height as dh
        import test_deck_height as D
        types = dh.full_height_types(D.LEGEND)
        # no structural slab note here (the structural plans would SETTLE the floor, nobody picks): the floor is asked and picked
        qs = dh.build_questions("p", D.LEVELS, dh.slab_facts([r for r in D.SLABS if r["sheet_number"] != "S-202.00"]), types)["questions"]
        q2 = next(x for x in qs if x["floor"] == "2nd floor")
        pick = dh.make_answer("p", "c", q2, "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 18, tzinfo=timezone.utc))
        deck = {"questions": qs, "answers": {q2["id"]: pick}, "types": types}
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, status="typed", lf=100.0, wtype="P1A")]
        t = wc.takeoff(rows, {})
        text = "\n".join(wc.takeoff_text(t, deck))
        self.assertIn("2nd floor: 100.0 LF of wall in all (P1A 100.0 LF)", text)
        self.assertIn("Sheetrock board (full height", text)
        self.assertIn("100 LF x 9'-7 1/2\"", text)
        self.assertIn("height picked by Ann", text)
        self.assertFalse(any("Sheetrock" in ln for ln in wc.takeoff_text(t, {**deck, "answers": {}})))      # no pick, no square feet
        waiting = wc.takeoff([F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, status="unproven", lf=100.0, measured="P1A")], {})
        self.assertFalse(any("Sheetrock" in ln for ln in wc.takeoff_text(waiting, deck)))                   # a floor still waiting: no square feet


class WindowsInTheReading(unittest.TestCase):
    def boxes(self):
        # a 36" x 60" window label reading left to right at (100, 100), and a 36" x 84" DOOR label at (300, 100)
        def w(t, x):
            return (t, x, 98, x + 14, 106, "ltr")
        return [w('36"', 76), w("x", 90), w('60"', 104), w('36"', 276), w("x", 290), w('84"', 304)]

    def test_only_a_label_whose_height_is_a_window_height_is_a_window(self):
        labs = U.window_labels(self.boxes())
        self.assertEqual(len(labs), 1)
        self.assertAlmostEqual(labs[0][0], 97, delta=3)

    def test_a_wall_whose_every_piece_is_in_a_window_opening_is_marked_and_a_neighbouring_wall_is_not(self):
        labs = U.window_labels(self.boxes())
        inside = {"pieces": [[100, 100, 104, 120]], "thick_in": 4.0}
        beyond = {"pieces": [[300, 100, 304, 120]], "thick_in": 4.0}                 # at the DOOR
        half = {"pieces": [[100, 100, 104, 120], [900, 900, 904, 920]], "thick_in": 4.0}
        jamb = {"pieces": [[100, 100, 104, 120]], "thick_in": 12.0}                  # a jamb block is as thick as the exterior wall
        masonry = {"pieces": [[100, 100, 104, 120]], "thick_in": 16.0}              # a real thick wall stays a wall
        self.assertEqual(U.mark_windows([inside, beyond, half, jamb, masonry], labs, 1.125), 2)
        self.assertTrue(inside.get("_window") and jamb.get("_window"))
        self.assertFalse(beyond.get("_window") or half.get("_window") or masonry.get("_window"))

    def test_apartment_names_need_a_hash_beside_them_and_sit_inside_the_drawing(self):
        def b(t, x, y):
            return (t, x, y, x + 20, y + 8, "ltr")
        boxes = [b("APT", 100, 100), b("#", 125, 100), b("2B", 135, 100),            # a plan tag
                 b("APT", 100, 500), b("2A", 130, 500),                              # the table's "APT 2A": no hash
                 b("5A,6A,7A", 135, 300), b("#", 125, 291)]
        got = U.apartment_marks(boxes, (0, 0, 1000, 1000))
        self.assertEqual([a["name"] for a in got], ["2B", "5A"])
        self.assertEqual(got[1]["names"], ["5A", "6A", "7A"])

    def test_a_legend_swatch_is_no_wall_of_the_building(self):
        # the legend row's type word at (110, 300); its red swatch is drawn at x 5..85 on the same row
        swatch = {"pieces": [[5, 296, 85, 304]], "thick_in": 6.0}
        plan_wall = {"pieces": [[900, 296, 980, 304]], "thick_in": 6.0}
        below = {"pieces": [[5, 400, 85, 408]], "thick_in": 6.0}                     # another row, no type word beside it
        walls = [swatch, plan_wall, below]
        self.assertEqual(U.drop_legend_swatches(walls, [(110.0, 300.0)]), 1)
        self.assertEqual(walls, [plan_wall, below])


def party_rows():
    """Two apartments side by side, 2A (name at x 100) and 2B (name at x 300), on one drawing:
    a wall inside each, ONE party wall between them (x 200: as near one as the other), an outer wall (core), a corridor
    wall that only 2B is near, and a proven wall in 2A."""
    return [
        F.oracle(15, [(["2A"], 100, 100), (["2B"], 300, 100)]),
        F.wall(15, 80, 60, status="unproven", lf=10.0, measured="P1A", axis="v", w=40),       # only 2A's
        F.wall(15, 200, 80, status="unproven", lf=7.0, measured="P1A", axis="v", w=40),       # the party wall: 2A and 2B
        F.wall(15, 320, 60, status="unproven", lf=11.0, measured="P1A", axis="v", w=40),      # only 2B's
        F.wall(15, 90, 120, status="typed", lf=5.0, wtype="P1A", axis="v", w=40),             # proven, 2A's
        F.wall(15, 1500, 90, status="unproven", lf=50.0, thick=12.0, measured="W1"),         # outer: the core
    ]


class ASkewedWallIsDrawnAsItsOwnPolygon(unittest.TestCase):
    def test_a_quad_survives_into_the_piece_and_is_not_merged_into_a_rectangle_run(self):
        w = F.wall(15, 80, 60, status="unproven", lf=10.0, measured="P1A", axis="v", w=40)
        w["payload"]["quads"] = [[[80.0, 60.0], [84.0, 60.0], [87.0, 100.0], [83.0, 100.0]]]
        pcs = wc.pieces_of(w, 15, "H")
        self.assertEqual(pcs[0]["quad"][2], [87.0, 100.0])
        self.assertEqual(wc.runs(pcs), [])                              # no rectangle is drawn for it
        self.assertEqual(wc.quads_of(pcs), [pcs[0]["quad"]])
        self.assertEqual(wc.quads_of(wc.pieces_of(F.wall(15, 80, 60), 15, "H")), [])      # an axis wall has none


class AWallBelongsToTheApartmentOfTheRoomItBounds(unittest.TestCase):
    """3M's bathroom back wall: its tag sits in the living room, 3L's tag is nearer the wall, so by the nearest name alone the
    wall was 3L's only and 3M's picture showed it grey with no name. The room's label says whose it is."""

    def rows(self, room_name):
        rows = [F.oracle(15, [(["2A"], 100, 100), (["2B"], 100, 330)]),
                F.wall(15, 80, 250, status="unproven", lf=10.0, measured="P1A", w=40)]         # y 250: 150 from 2A, 80 from 2B
        rows[0]["payload"]["room_marks"] = [{"name": room_name, "x": 100, "y": 195}, {"name": "BEDROOM #1", "x": 100, "y": 290}]            # a room label 2A owns (95 from it, 135 from 2B), 55 above the wall
        return rows

    def test_a_bathroom_label_beside_the_wall_makes_it_both_apartments_walls(self):
        q = wc.questions(self.rows("BATHROOM"), {})
        names = sorted(u["name"] for u in q["units"] if u["kind"] == "apartment")
        self.assertEqual(names, ["2A", "2B"])
        self.assertEqual({pc["n_units"] for u in q["units"] for pc in u["pieces"]}, {2})

    def test_a_corridor_or_stair_label_does_not(self):
        for name in ("12.52 SF", ""):                       # not a room of an apartment, not a common room: nearest name only
            q = wc.questions(self.rows(name), {})
            self.assertEqual([u["name"] for u in q["units"] if u["kind"] == "apartment"], ["2B"], name)

    def test_a_wall_that_bounds_only_a_stair_or_corridor_is_the_cores(self):
        rows = self.rows("BATHROOM")
        rows[0]["payload"]["room_marks"] = [{"name": "STAIRS", "x": 100, "y": 195}]
        q = wc.questions(rows, {})
        self.assertEqual([u["name"] for u in q["units"]], ["core"])                 # not even 2B's: the stair's wall
        # ...but a wall that ALSO bounds a bathroom of the apartment is the apartment's
        rows[0]["payload"]["room_marks"] = [{"name": "STAIRS", "x": 100, "y": 195}, {"name": "BATHROOM", "x": 100, "y": 200}]
        self.assertIn("2A", [u["name"] for u in wc.questions(rows, {})["units"]])

    def test_a_wall_far_from_every_room_of_its_apartment_is_the_cores(self):
        """An elevator shaft's wall: the nearest name is 2B's, but no room 2B prints is within 130 pt of it."""
        rows = self.rows("BATHROOM")
        rows[0]["payload"]["room_marks"] = [{"name": "BEDROOM #1", "x": 100, "y": 500}]
        self.assertEqual([u["name"] for u in wc.questions(rows, {})["units"]], ["core"])

    def test_a_wall_whose_nearest_room_is_a_shaft_or_refuse_room_is_the_cores_even_beside_an_apartment_room(self):
        """The refuse chute's block and an elevator shaft: shared with an apartment's bedroom or not, one apartment's Yes must
        never cover them. The shaft word is printed with no area, so it comes as a shaft mark, not a room label."""
        rows = self.rows("BATHROOM")
        rows[0]["payload"]["room_marks"] = [{"name": "BEDROOM #1", "x": 100, "y": 200}]      # 50 above the wall: 2A's room
        self.assertIn("2A", [u["name"] for u in wc.questions(rows, {})["units"]])           # (no shaft: the apartment's)
        rows[0]["payload"]["shaft_marks"] = [{"name": "REFUSE", "x": 100, "y": 235}]        # 15 from the wall: nearer than the bedroom
        self.assertEqual([u["name"] for u in wc.questions(rows, {})["units"]], ["core"])
        rows[0]["payload"]["shaft_marks"] = [{"name": "ELEVATOR", "x": 100, "y": 135}]      # 115 away: not the nearest room, not near
        self.assertIn("2A", [u["name"] for u in wc.questions(rows, {})["units"]])

    def test_a_room_too_far_from_the_wall_does_not(self):
        rows = self.rows("BATHROOM")
        rows[0]["payload"]["room_marks"] = [{"name": "BATHROOM", "x": 100, "y": 100}, {"name": "BEDROOM #1", "x": 100, "y": 290}]
        q = wc.questions(rows, {})
        self.assertEqual([u["name"] for u in q["units"] if u["kind"] == "apartment"], ["2B"])


class APieceIsAnApartmentsOnlyIfAFaceLooksOntoItsRoom(unittest.TestCase):
    """3H's elevator shafts: the partition between two unlabelled boxes stands beside 3H's name and its living room, and by
    nearness it was 3H's. A wall is an apartment's only when one of its long faces looks directly onto that apartment's room."""

    def rows(self, looks, lf=10.0):
        rows = [F.oracle(15, [(["2A"], 100, 100), (["2B"], 100, 330)]),
                F.wall(15, 80, 120, status="unproven", lf=lf, measured="P1A", w=40)]       # 20 pt from 2A's tag
        rows[0]["payload"]["room_marks"] = [{"name": "LIVING ROOM", "x": 100, "y": 150}, {"name": "BEDROOM #1", "x": 100, "y": 330}]
        rows[1]["payload"]["looks"] = [looks]
        return rows

    def names(self, looks):
        return sorted(u["name"] for u in wc.questions(self.rows(looks), {})["units"])

    def test_a_long_piece_between_two_unlabelled_boxes_is_the_cores_however_near_an_apartments_label(self):
        self.assertEqual(sorted(u["name"] for u in wc.questions(self.rows([[], []], lf=20.0), {})["units"]), ["core"])

    def test_a_short_thin_piece_with_nothing_labelled_either_side_is_the_nearest_apartments_closet_wall(self):
        # (a kitchenette back, a closet end: blue in the CORRIDOR's picture they would be a wrong answer to ask about)
        self.assertEqual(self.names([[], []]), ["2A"])

    def test_a_face_that_looks_onto_a_room_of_the_apartment_makes_it_the_apartments(self):
        self.assertEqual(self.names([["LIVING ROOM", 100, 150], []]), ["2A"])

    def test_faces_onto_two_apartments_rooms_make_it_both(self):
        self.assertEqual(self.names([["LIVING ROOM", 100, 150], ["BEDROOM #1", 100, 330]]), ["2A", "2B"])

    def test_a_face_onto_a_stair_or_corridor_alone_is_the_cores(self):
        self.assertEqual(self.names([["STAIRS", 300, 300], []]), ["core"])

    def test_a_building_laundry_room_is_not_an_apartments_room(self):
        # 2P's plan prints "LAUNDRY ROOM 157SF / OCCUPANT LOAD" - the building's. A wall that faces only it is the core's.
        rows = self.rows([])
        rows[0]["payload"]["room_marks"].append({"name": "LAUNDRY ROOM", "x": 100, "y": 170})
        rows[1]["payload"]["looks"] = [[["LAUNDRY ROOM", 100, 170], []]]
        self.assertEqual(sorted(u["name"] for u in wc.questions(rows, {})["units"]), ["core"])


class ATiedFaceIsJudgedByWhoseRoomsTheCandidatesAre(unittest.TestCase):
    """A face whose top vote was tied between different room names is stored [name, x, y, [candidates]]. Harmless when
    every candidate is a room of ONE apartment; ambiguous (no owner) when they span two apartments or include a room that
    is no apartment's (a corridor, a stair, a bike room). Rows stored before the tie rule have faces of three items."""

    def names(self, looks, extra=()):
        rows = [F.oracle(15, [(["2A"], 100, 100), (["2B"], 100, 330)]),
                F.wall(15, 80, 120, status="unproven", lf=10.0, measured="P1A", w=40)]
        rows[0]["payload"]["room_marks"] = ([{"name": "LIVING ROOM", "x": 100, "y": 150}, {"name": "BATHROOM", "x": 60, "y": 110},
                                              {"name": "BEDROOM #1", "x": 100, "y": 330}, {"name": "CORRIDOR", "x": 300, "y": 120}] + list(extra))
        rows[1]["payload"]["looks"] = [looks]
        return sorted(u["name"] for u in wc.questions(rows, {})["units"])

    def test_a_tie_between_two_rooms_of_one_apartment_is_that_apartments(self):
        tied = ["BATHROOM", 60, 110, [["BATHROOM", 60, 110], ["LIVING ROOM", 100, 150]]]
        self.assertEqual(self.names([tied, []]), ["2A"])

    def test_a_tie_between_two_apartments_rooms_gives_no_owner(self):
        tied = ["LIVING ROOM", 100, 150, [["LIVING ROOM", 100, 150], ["BEDROOM #1", 100, 330]]]
        self.assertEqual(self.names([tied, []]), ["core"])

    def test_a_tie_with_a_corridor_gives_no_owner(self):
        tied = ["LIVING ROOM", 100, 150, [["LIVING ROOM", 100, 150], ["CORRIDOR", 300, 120]]]
        self.assertEqual(self.names([tied, []]), ["core"])

    def test_an_ambiguous_face_does_not_stop_the_other_face_owning_the_piece(self):
        tied = ["LIVING ROOM", 100, 150, [["LIVING ROOM", 100, 150], ["BEDROOM #1", 100, 330]]]
        self.assertEqual(self.names([tied, ["BEDROOM #1", 100, 330]]), ["2B"])

    def test_a_row_stored_before_the_tie_rule_still_loads_and_builds_its_questions(self):
        self.assertEqual(self.names([["LIVING ROOM", 100, 150], []]), ["2A"])                    # three-item faces: unchanged
        self.assertEqual(self.names([["LIVING ROOM", 100, 150], ["BEDROOM #1", 100, 330]]), ["2A", "2B"])


def _unit(kind, name, piece_ids, drawing="d1"):
    pcs = [{"id": i, "lf": 7.0, "status": "unproven", "rect": [0, 0, 10, 10], "axis": "v"} for i in piece_ids]
    return {"id": f"{drawing}:{kind}:{name}", "kind": kind, "name": name, "names": [name], "pieces": pcs, "needs_answer": bool(pcs),
            "floors": [4], "sheet": "A-104", "geometry_hash": "g" + name, "state": wc.NOT_CONFIRMED, "pt_per_in": 1.125,
            "lf_unproven": 7.0 * len(pcs), "drawing": drawing, "rooms": [], "typical": False, "title": name, "lf": 7.0 * len(pcs),
            "stale": False, "answer": None, "reason": "", "sheet_title": "t"}


class TheTakeoffSaysHowATypeWasGot(unittest.TestCase):
    def rows(self):
        def w(x, y, **kw):
            r = F.wall(15, x, y, status=kw.pop("status", "typed"), lf=kw.pop("lf"), thick=kw.pop("thick", 4.0), **kw)
            r["payload"]["proof_by"] = wc.PAINT_PROOF
            return r
        tagged = w(90, 90, lf=30.0, wtype="P2")
        same_line = w(90, 150, lf=12.0, wtype="P2")
        same_line["payload"]["type_by"] = "same line"
        other = w(90, 210, lf=8.0, wtype="P1A", thick=6.0)
        other["payload"]["type_by"] = "other floor"
        none = w(90, 270, lf=20.0, status="untyped")
        none["payload"]["type_options"] = [{"tag": "P2", "says": 'PROPOSED 4" UNRATED'}, {"tag": "P3", "says": "4\" MOLD RESIST."}]
        none["payload"]["wall_kind"] = "partition"
        return [F.oracle(15, [(["2A"], 100, 100)]), tagged, same_line, other, none]

    def test_an_inferred_type_is_worded_apart_from_a_tag_and_an_untyped_wall_is_stated_by_thickness(self):
        t = wc.takeoff(self.rows(), {})
        f = t["floors"][0]
        self.assertEqual(f["state"], "complete")
        self.assertEqual(f["lf_how_typed"], {"other floor": 8.0, "same line": 12.0})
        self.assertEqual(f["lf_not_shown"][0]["text"], "4 inch partitions, type P2 or P3")
        self.assertEqual(f["lf_not_shown"][0]["lf"], 20.0)
        text = "\n".join(wc.takeoff_text(t))
        self.assertIn("12.0 LF type read from the same wall line, not tagged on this wall", text)
        self.assertIn("8.0 LF type read from the same wall on another floor, not tagged on this floor", text)
        self.assertIn('Type not shown on the drawing: 4 inch partitions, type P2 or P3: 20.0 LF (legend: P2 PROPOSED 4" UNRATED; P3 4" MOLD RESIST.)', text)


class FurringIsNeverAddedToTheConcreteUnderIt(unittest.TestCase):
    def test_the_floor_length_leaves_furring_out_and_says_so(self):
        def w(x, y, **kw):
            r = F.wall(15, x, y, status="typed", lf=kw.pop("lf"), thick=kw.pop("thick", 4.0), **kw)
            r["payload"]["proof_by"] = wc.PAINT_PROOF
            return r
        rows = [F.oracle(15, [(["2A"], 100, 100)]), w(90, 90, lf=50.0, thick=10.0, wtype="W2"), w(90, 150, lf=50.0, thick=2.0, wtype="furring"),
                w(90, 210, lf=20.0, wtype="P2")]
        f = wc.takeoff(rows, {})["floors"][0]
        self.assertEqual(f["lf_by_type"], {"W2": 50.0, "furring": 50.0, "P2": 20.0})
        self.assertEqual(f["lf_total"], 70.0)
        self.assertEqual(f["lf_furring"], 50.0)
        text = "\n".join(wc.takeoff_text(wc.takeoff(rows, {})))
        self.assertIn("70.0 LF of wall in all", text)
        self.assertIn("the furring is NOT in the wall length", text)
        self.assertIn("Furring painted on concrete walls: 50.0 LF, its own work", text)


class OneSpotOneQuestion(unittest.TestCase):
    def test_a_wall_in_doubt_that_is_in_an_apartment_and_in_the_core_is_one_question(self):
        apt, core = _unit(wc.APARTMENT, "4D", ["w1"]), _unit(wc.CORE, "core", ["w1"])
        qs = wc.group_questions([apt, core])
        self.assertEqual(len(qs), 1)
        self.assertEqual(sorted(c["name"] for c in qs[0]["covers"]), ["4D", "core"])
        self.assertEqual(core["group"], apt["id"])
        docs = wc.make_group_answers("P", "C", qs[0], "yes", user_id="u", name="n", role="pm", now=datetime(2026, 12, 21, tzinfo=timezone.utc))
        self.assertEqual(sorted((d["name"], d["unit"]) for d in docs), [("4D", "apartment"), ("core", "core")])
        self.assertIn("settles that too", wc.person_question(qs[0], 1, 1)["question"])

    def test_the_core_with_a_doubt_of_its_own_is_still_asked(self):
        apt, core = _unit(wc.APARTMENT, "4D", ["w1"]), _unit(wc.CORE, "core", ["w1", "w9"])
        qs = wc.group_questions([apt, core])
        self.assertEqual(len(qs), 1)                                   # the core's question holds the apartment's one doubt too
        self.assertEqual(qs[0]["kind"], wc.CORE)
        self.assertEqual(sorted(c["name"] for c in qs[0]["covers"]), ["4D", "core"])
        apt2, core2 = _unit(wc.APARTMENT, "4D", ["w1"]), _unit(wc.CORE, "core", ["w5"])
        self.assertEqual(len(wc.group_questions([apt2, core2])), 2)     # different walls: two spots, two questions


class TheBlueIsTheLengthThatCounts(unittest.TestCase):
    def setUp(self):
        self.rows = party_rows()
        self.q = wc.questions(self.rows, {})
        self.u = {x["name"]: x for x in self.q["units"]}

    def test_the_party_wall_is_in_both_questions_and_counts_once_on_the_floor(self):
        a, b = self.u["2A"], self.u["2B"]
        shared = {pc["id"] for pc in a["pieces"]} & {pc["id"] for pc in b["pieces"]}
        self.assertEqual(len(shared), 1)                                         # exactly the party wall
        self.assertEqual((a["shared_pieces"], b["shared_pieces"]), (1, 1))
        every = sum(pc["lf"] for u in self.q["units"] for pc in {pc["id"]: pc for pc in u["pieces"]}.values())
        self.assertGreater(sum(u["lf"] for u in self.q["units"]), 10 + 7 + 11 + 5 + 50 + 6.9)   # blue LF per question double counts it
        unique = sum(pc["lf"] for pc in wc.unique_pieces(self.q["units"]))
        self.assertEqual(round(unique, 2), 10 + 7 + 11 + 5 + 50)                  # the floor: every piece once
        self.assertEqual(round(sum(u["share"] for u in self.q["units"]), 2), round(unique, 2))   # shares add up to the floor
        self.assertEqual(round(a["share"], 2), round(10 + 5 + 7 / 2, 2))

    def test_a_floors_total_is_the_sum_of_unique_pieces_once_every_question_says_yes(self):
        answers = {}
        for u in self.q["questions"]:
            answers.update(ans(u, "yes"))
        t = wc.takeoff(self.rows, answers)
        self.assertEqual(t["floors"][0]["state"], "complete")
        self.assertEqual(t["floors"][0]["lf_total"], 10 + 7 + 11 + 5 + 50)

    def test_what_yes_says_is_the_blue_length(self):
        u = self.u["2A"]
        w = wc.person_question(u, 1, 1)
        self.assertEqual(u["lf"], round(sum(pc["lf"] for pc in u["pieces"]), 2))
        self.assertIn(f"{u['lf']:.0f} ft", w["finishes"])
        self.assertIn("counts once", w["finishes"])

    def test_a_shared_piece_counts_only_when_every_question_that_shows_it_said_yes(self):
        a, b = self.q["units"][0], self.q["units"][1]
        party = next(pc for pc in a["pieces"] if pc["n_units"] == 2)
        for ya, yb, counted in (("yes", "yes", True), ("yes", "no", False), ("no", "yes", False), ("yes", "not_sure", False)):
            answers = {**ans(a, ya), **ans(b, yb)}
            units = wc.questions(self.rows, answers)["units"]
            ids = {pc["id"] for pc in wc.counted_pieces(units)}
            self.assertEqual(party["id"] in ids, counted, (ya, yb))
        proven = {pc["id"] for pc in wc.counted_pieces(wc.questions(self.rows, {})["units"])}
        self.assertEqual(len(proven), 1)                                         # nothing answered: only the proven piece counts

    def test_the_runs_are_continuous_through_a_label_gap_and_open_at_a_door(self):
        def pc(x0, x1):
            return {"row": "r", "axis": "h", "rect": [x0, 0, x1, 4]}
        got = wc.runs([pc(0, 50), pc(60, 100), pc(140, 200)])                    # a 10 pt gap is a label, a 40 pt gap is a door
        self.assertEqual(got, [[0, 0, 100, 4], [140, 0, 200, 4]])


class ThePictureDrawsExactlyTheCountedPieces(unittest.TestCase):
    def test_blue_where_the_question_counts_and_nowhere_else(self):
        from PIL import Image
        rows = party_rows()
        q = wc.questions(rows, {})
        us = {u["name"]: u for u in q["units"]}
        u = us["2A"]
        others = [x for x in q["units"] if x["id"] != u["id"]]

        class Page:
            width, height = 2000.0, 400.0

            def render(self, clip, dpi):
                return Image.new("RGB", (int((clip[2] - clip[0]) * dpi / 72), int((clip[3] - clip[1]) * dpi / 72)), (255, 255, 255))
        info = {}
        png, w, h = wc.render_crop(Page(), u, others, info=info)
        from io import BytesIO
        img = Image.open(BytesIO(png)).convert("RGB")
        mine = u["pieces"]
        theirs = [pc for o in others for pc in o["pieces"] if pc["id"] not in {m["id"] for m in mine}]
        clip = wc.crop_clip(wc.runs(mine), Page.width, Page.height)
        k = w / (clip[2] - clip[0])
        top = info["top"]                                   # the name lives in a strip ABOVE the drawing

        def at(rect):
            return img.getpixel((int(((rect[0] + rect[2]) / 2 - clip[0]) * k), top + int(((rect[1] + rect[3]) / 2 - clip[1]) * k)))
        for pc in mine:
            self.assertEqual(at(pc["rect"]), wc.BLUE, pc["id"])                   # every counted piece is blue
        for pc in theirs:
            if clip[0] <= pc["rect"][0] and pc["rect"][2] <= clip[2] and clip[1] <= pc["rect"][1] and pc["rect"][3] <= clip[3]:
                self.assertNotEqual(at(pc["rect"]), wc.BLUE)                       # nothing else is
        self.assertAlmostEqual(sum(pc["lf"] for pc in mine), u["lf"], places=2)   # the blue pieces' length is the unit's length


if __name__ == "__main__":
    unittest.main()
