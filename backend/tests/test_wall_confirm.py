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
        self.assertEqual((no["state"], no["reason"]), (wc.MISSING, "a person said walls are missing"))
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
        self.assertEqual(f2["lf_by_type"], {"P1A": 42.0, "P1B": 20.0, "W1": 50.0, "no wall type": 5.0})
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
        self.assertIn("a person said walls are missing", "\n".join(wc.takeoff_text(t)))


class SheetrockFromTheDeckAnswers(unittest.TestCase):
    def test_a_complete_floor_uses_the_existing_picked_deck_height_and_an_unpicked_floor_makes_no_square_feet(self):
        from lib import plan_deck_height as dh
        import test_deck_height as D
        types = dh.full_height_types(D.LEGEND)
        qs = dh.build_questions("p", D.LEVELS, dh.slab_facts(D.SLABS), types)["questions"]
        q2 = next(x for x in qs if x["floor"] == "2nd floor")
        pick = dh.make_answer("p", "c", q2, "o1", user_id="u", name="Ann", role="pm", now=datetime(2026, 12, 18, tzinfo=timezone.utc))
        deck = {"questions": qs, "answers": {q2["id"]: pick}, "types": types}
        rows = [F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, status="typed", lf=100.0, wtype="P1A")]
        t = wc.takeoff(rows, {})
        text = "\n".join(wc.takeoff_text(t, deck))
        self.assertIn("2nd floor: 100.0 LF of wall in all (P1A 100.0 LF)", text)
        self.assertIn("Sheetrock board (full height", text)
        self.assertIn("100 LF x 9'-8\"", text)
        self.assertIn("height picked by Ann", text)
        self.assertNotIn("Sheetrock", "\n".join(wc.takeoff_text(t, {**deck, "answers": {}})))      # no pick, no square feet
        waiting = wc.takeoff([F.oracle(15, [(["2A"], 100, 100)]), F.wall(15, 90, 90, status="unproven", lf=100.0, measured="P1A")], {})
        self.assertNotIn("Sheetrock", "\n".join(wc.takeoff_text(waiting, deck)))                   # a floor still waiting: no square feet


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
        outer = {"pieces": [[100, 100, 104, 120]], "thick_in": 12.0}
        self.assertEqual(U.mark_windows([inside, beyond, half, outer], labs, 1.125), 1)
        self.assertTrue(inside.get("_window"))
        self.assertFalse(beyond.get("_window") or half.get("_window") or outer.get("_window"))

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


if __name__ == "__main__":
    unittest.main()
