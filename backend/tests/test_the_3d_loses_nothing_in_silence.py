"""WHAT THE 3D BUILDING CANNOT SHOW IT SAYS, with the true reason and at the right floor: a riser over a floor whose height was not read, a set with no mechanical
sheet, an electrical sheet the app does not read, a floor without risers, and a stored row with a number that is none. Made-up rows."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

from lib import plan_model3d as M, plan_model3d_systems as L, plan_run_lines as RL  # noqa: E402
import test_model3d_shows_the_trades_and_the_structure as B  # noqa: E402
import test_plan_model3d as T  # noqa: E402

NAN, INF = float("nan"), float("inf")


def said(floors):
    return " on " + ", ".join(floors)


class _Refused:
    def __init__(self):
        self.items = []

    def add(self, *a, **k):
        self.items.append(a)


class AWallThatCanBeOneOrTwoStandsWhereItIsDrawn(unittest.TestCase):
    """The wall reading holds the feet of a wall drawn as two pairs of lines when nothing says if it is one wall or two. Its feet are in no count, and
    the wall is on the plan all the same: without it a floor has no outer wall there, and its slab ends short."""

    def model(self, *places, thick="0'-10\""):
        def mutate(W, S, K, A):
            gone = next(r for r in W if r["payload"]["floor"] == "FLOOR_3" and r["payload"]["rect"][1] == 730)
            W.remove(gone)
            W.append({**gone, "status": "refused", "payload": {
                "kind": "not_measured", "what": "one wall or two", "track": "filed", "floor": "FLOOR_3", "scale_text": T.SCALE, "lf": 60.0, "n": 1,
                "places": [list(q) for q in places], "why": f"two pairs of lines side by side, 0'-3\" and 0'-7\" thick with 0'-0\" between them: one wall {thick} thick "
                "drawn with its layers, or two walls against each other. No wall-type tag on it says which, so its feet are in no figure"}})
        m = T.build(mutate=mutate)
        return [e for e in m["elements"] if e["kind"] == "wall" and e["level"] == "FLOOR_3"], m

    def test_it_is_drawn_once_for_each_place_and_says_what_is_open(self):
        walls, _m = self.model((100, 730, 600, 745), (700, 730, 1180, 745))
        self.assertEqual(len(walls), 4)
        self.assertEqual(sum(e["wall_type"] is None for e in walls), 3)
        self.assertEqual(len({e["id"] for e in walls}), 4)

    def test_it_is_counted_under_a_name_of_its_own_and_never_with_the_walls(self):
        none, one = self.model()[1], self.model((100, 730, 600, 745), (700, 730, 718, 745))[1]
        self.assertEqual((one["counts"]["wall"], one["counts"]["one wall or two"]), (none["counts"]["wall"], 2))
        self.assertNotIn("one wall or two", none["counts"])
        self.assertEqual(one["rows"]["walls"], none["rows"]["walls"])

    def left_out(self, *places, **k):
        return [(n["what"], n["levels"], n["why"]) for n in self.model(*places, **k)[1]["not_drawn"] if "one wall or two" in n["why"]]

    def test_a_place_that_is_not_drawn_is_said(self):
        (what, levels, why), = self.left_out((100, 500, 406, 806), (100, 730, 600, 745))
        self.assertEqual((what, levels), ("1 wall on the 3rd floor", ["FLOOR_3"]))
        self.assertIn("a wall drawn at an angle", why)
        self.assertEqual([w for w, _l, _y in self.left_out((100, 730, 600, 745), (700, 730, 1180, 745), thick="as")], ["2 walls on the 3rd floor"])
        self.assertEqual([w for w, _l, _y in self.left_out()], ["1 wall on the 3rd floor"])

    def test_one_that_is_drawn_is_not_on_that_list(self):
        self.assertEqual(self.left_out((100, 730, 600, 745)), [])

    def test_the_box_round_a_wall_at_an_angle_is_no_wall(self):
        self.assertEqual(len(self.model((100, 500, 600, 745))[0]), 2)

    def test_nothing_is_drawn_when_its_thickness_is_not_told(self):
        self.assertEqual(len(self.model((100, 730, 600, 745), thick="as")[0]), 2)


class ARiserStandsOnTheFloorUnderItsSlab(unittest.TestCase):
    """The roof is over the building's top floor, not over the highest floor whose height happens to be read."""

    def levels(self, *names, top=None):
        out = {k: {"bottom": i * 10.0, "top": i * 10.0 + 10} for i, k in enumerate(names)}
        out[names[-1]]["top_token"] = top
        return out

    def both(self, levels, *floors, known=()):
        rows = [{"floor": f, "page_id": "p", "sheet": "A-1", "pipes": [],
                 "ducts": [{"id": "d" + f, "what": "duct", "service": "exhaust", "tag": None, "at": [30, 30], "outline": None, "in": None, "size": None, "sheet": "M-1"}],
                 "placed": [{"id": "r1", "no": "E-1", "trade": "electric", "service": "electric riser", "each": [[10, 10]], "in": 4, "size": '4"', "count": 1, "by": "A person"}]} for f in floors]
        k = dict(levels=levels, offset_of=lambda p: (0.0, 0.0), slab_ft={}, ppf=9.0, sheets={}, **({"known": known} if known else {}))
        gone = _Refused()
        read = L.riser_parts(rows, refused=gone, **k)
        placed, no = L.placed_parts(rows, said, **k)
        return [e["level"] for e in read], [e["level"] for e in placed], gone.items, no

    def test_the_roof_of_a_building_whose_upper_floors_have_no_height_is_refused(self):
        read, placed, gone, no = self.both(self.levels("FLOOR_1", "FLOOR_2", "FLOOR_3", top="FLOOR_4"), "roof", known=("FLOOR_4", "FLOOR_5"))
        self.assertEqual((read, placed), ([], []))
        self.assertTrue(any("height was not read" in str(i) for i in gone))
        self.assertIn("height of the floor under it was not read", str(no))

    def test_the_roof_over_the_real_top_floor_is_drawn(self):
        self.assertEqual(self.both(self.levels("FLOOR_1", "FLOOR_2", "FLOOR_3", top="ROOF"), "roof")[:2], (["FLOOR_3"], ["FLOOR_3"]))

    def test_a_floor_that_is_known_and_has_no_height_is_not_skipped(self):
        levels = {"FLOOR_1": {"bottom": 0.0, "top": 10.0, "top_token": "FLOOR_2"}, "FLOOR_3": {"bottom": 20.0, "top": 30.0, "top_token": "ROOF"}}
        self.assertEqual(self.both(levels, "3", known=("FLOOR_1", "FLOOR_2", "FLOOR_3"))[:2], ([], []))


class WhyATradeIsMissing(unittest.TestCase):
    A = {"sheet_number": "A-101", "sheet_title": "FIRST FLOOR PLAN", "page_id": "a"}
    E = {"sheet_number": "E-101", "sheet_title": "FIRST FLOOR ELECTRICAL PLAN", "page_id": "e"}

    def why(self, *pages, failed=False, read=True):
        rows = RL.other_rows([("filed", pages)], []) if read and not failed else []
        rows = [dict(r, record_type=RL.RECORD) for r in rows + (RL.looked([("filed", pages)], failed=failed) if read else [])]
        out = {x["kinds"][0]: x["why"] for x in L.not_drawn([], [], rows, said, "", ["FLOOR_1"]) if x.get("kinds")}
        return out["electric run"], " ".join(w for k, w in out.items() if k != "electric run")

    def test_a_set_read_today_with_none_says_there_is_none(self):
        electric, other = self.why(self.A)
        self.assertIn("in this set", electric)
        self.assertIn("no sprinkler or mechanical plan was found in this set", other)
        self.assertNotIn("before the app looked", "".join(electric + other))

    def test_a_set_never_looked_at_and_a_step_that_failed_are_told_apart(self):
        self.assertIn("read before the app looked for them", self.why(self.A, read=False)[1])
        other = self.why(self.A, failed=True)[1]
        self.assertIn("could not", other)
        self.assertNotIn("before the app looked", "".join(other))

    def test_an_electrical_sheet_of_the_set_is_named_with_its_reason(self):
        for failed in (False, True):
            electric = self.why(self.A, self.E, failed=failed)[0]
            self.assertIn("E-101", electric)
            self.assertIn("does not read electrical plans yet", electric)
            self.assertNotIn("No electrical", "".join(electric))

    def test_a_sheet_that_is_not_sure_is_said_as_such(self):
        for title, more in (("EXISTING SITE PLAN", ()), ("EXISTING RISER DIAGRAM", ()), ("ELEVATOR PLANS", (self.E,))):
            for failed in (False, True):
                electric = self.why(self.A, {"sheet_number": "ES-101", "sheet_title": title, "page_id": "x"}, *more, failed=failed)[0]
                self.assertIn("ES-101 may show electric: the app does not read electrical plans yet", electric)
                self.assertNotIn("in this set", "".join(electric))
                self.assertEqual("E-101: the app does not read" in electric, bool(more))

    def test_sheets_that_are_surely_none_leave_that_there_is_none(self):
        self.assertIn("no electrical drawing was found in this set", self.why(self.A, {"sheet_number": "EL-1", "sheet_title": "BUILDING ELEVATIONS", "page_id": "x"})[0])

    def test_a_reading_from_before_is_looked_at_again_by_the_names_of_its_sheets(self):
        row = lambda n, t: {"record_type": RL.RECORD, "trade": "electrical", "sheet": n, "sheet_title": t, "why_none": "the app does not read electrical plans yet"}      # noqa: E731
        looked = {"record_type": RL.RECORD, "trade": "looked", "looked": "read", "electric": {"sheets": ["ES-101", "E-101"], "lighting": []}}
        said_ = L._no_electric([row("ES-101", "EXISTING SITE PLAN"), row("E-101", "FIRST FLOOR ELECTRICAL PLAN"), looked])
        self.assertEqual(said_, "E-101: the app does not read electrical plans yet; ES-101 may show electric: the app does not read electrical plans yet")

    def test_the_reading_step_stores_that_it_looked_and_that_it_failed(self):
        import re
        import server
        with open(server.__file__, encoding="utf-8") as f:
            body = re.sub(r"\s+", " ", f.read())
        self.assertIn("_run_lines.looked(by_track, failed=lines_failed)", body)
        self.assertIn("_run_lines.looked(by_track, failed=True)", body)


class AFloorWithoutRisersIsNamed(unittest.TestCase):
    def test_with_the_reason_that_is_kept_with_it_when_other_floors_have_them(self):
        d = {"id": "d1", "what": "duct", "service": "duct", "tag": None, "at": [500, 500], "outline": None, "in": 10.0, "size": '10"', "sheet": "M-3"}
        rows = [{"record_type": M.RECORD_RISERS, "track": "filed", "floors": [
            {"floor": "3", "page_id": "p3", "sheet": "A-3", "pipes": [], "ducts": [d], "none": {"sprinkler_riser": "no sprinkler plan of the floor over it was found in this set"}},
            {"floor": "2", "page_id": "p2", "sheet": "A-2", "pipes": [], "ducts": [], "none": {"duct_riser": "made up reason", "sprinkler_riser": "no sprinkler plan of the floor over it was found in this set"}}]}]
        no = B.build(riser_rows=rows)["not_drawn"]
        duct = [x for x in no if "duct riser" in (x.get("kinds") or ())]
        self.assertTrue(any(x["why"] == "made up reason" and x["levels"] == ["FLOOR_1"] for x in duct), no)
        self.assertFalse(any("FLOOR_2" in (x.get("levels") or ()) for x in duct), duct)
        self.assertTrue(any("no sprinkler plan" in x["why"] and x["levels"] == ["FLOOR_1", "FLOOR_2"] for x in no if "sprinkler riser" in (x.get("kinds") or ())), no)

    def test_also_in_a_set_whose_walls_could_not_be_read(self):
        from test_model3d_says_where_crossings_are_unknown import lines
        _w, _s, _k, areas = T.rows()
        stands = [dict(r, independently_confirmed=True) for r in T.REGS]
        none = {"duct_riser": "made up reason", "sprinkler_riser": "another made up reason"}
        rows = [{"record_type": M.RECORD_RISERS, "track": "filed", "floors": [{"floor": f, "page_id": "", "sheet": None, "pipes": [], "ducts": [], "none": none} for f in ("2", "3")]}]
        m = M.build_track("filed", wall_rows=[], structure_rows=[], stack_rows=[], area_rows=areas, level_record=T.LEVELS, registrations=[dict(r, proven_pt_per_in=1.5) for r in stands],
                          line_rows=[lines("FLOOR_1", 3), lines("FLOOR_2", 3)], riser_rows=rows)
        self.assertEqual(m["status"], "ready", m["reason"])
        said_of = {k: x["levels"] for x in m["not_drawn"] for k in x.get("kinds") or () if x["why"] in none.values()}
        self.assertEqual({k: v[:2] for k, v in said_of.items()}, {"duct riser": ["FLOOR_1", "FLOOR_2"], "sprinkler riser": ["FLOOR_1", "FLOOR_2"]}, m["not_drawn"])


class ABadRowDoesNotStopTheBuilding(unittest.TestCase):
    def test_a_line_or_a_riser_without_a_place_is_left_out_and_said(self):
        good = {"pts": [[300, 300], [660, 300]], "size": "12x8", "width_pt": 18.0}
        for v in (NAN, INF, None):
            m = B.build(line_rows=[B.lines("FLOOR_2", "mechanical", [good, {"pts": [[300, 400], [v, 400]], "size": "12x8"}])],
                        stacks=[B.pipes("FLOOR_2", [[300, 600, 660, 600, "cold water"], [300, v if v is not None else NAN, 660, 650, "gas"]])],
                        riser_rows=[{"record_type": M.RECORD_RISERS, "track": "filed", "floors": [{"floor": "3", "page_id": "p3", "sheet": "A-3", "pipes": [], "ducts": [
                            {"id": "d1", "what": "duct", "service": "duct", "tag": None, "at": [v, 5], "outline": None, "in": 8.0, "size": '8"', "sheet": "M-3"}]}]}])
            self.assertEqual((m["status"], len(B.of(m, "duct run")), len(B.of(m, "pipe run")), len(B.of(m, "duct riser"))), ("ready", 1, 1, 0), v)
            told = str(m["refused"]) + str(m["not_drawn"])
            self.assertGreaterEqual(told.count("its stored points are no numbers"), 1, v)
            self.assertIn("no place on the plan", told)

    def test_a_bad_row_of_any_other_kind_is_left_out_and_named(self):
        for v in (NAN, INF):
            W, S, K, A = T.rows()
            W = W + [T.wall(4, lvl, (1162, 100, 1180, 748), "filed") for lvl in T.PAGES] + [T.wall(77, "FLOOR_2", (300, v, 600, 310), "filed")]
            m = M.build_all(wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A, level_records={"filed": T.LEVELS}, registrations=T.REGS)["filed"]
            self.assertEqual(m["status"], "ready")
            self.assertIn("Some walls", str(m["not_drawn"]))
            self.assertNotIn(b"NaN", m["glb"])

    def test_thousands_of_ducts_on_one_sheet_do_not_hold_the_building(self):
        import random
        import time
        rnd = random.Random(5)
        some = [{"pts": [[x, y], [x + l, y]] if n % 2 else [[x, y], [x, y + l]], "width_pt": 6.0 if n % 3 else None} for n, (x, y, l) in
                enumerate((rnd.uniform(110, 1100), rnd.uniform(110, 700), rnd.uniform(9, 200)) for _ in range(2500))]
        t = time.process_time()
        m = B.build(line_rows=[B.lines("FLOOR_2", "mechanical", some)])
        self.assertEqual(m["status"], "ready")
        self.assertLess(time.process_time() - t, 25)


if __name__ == "__main__":
    unittest.main()
