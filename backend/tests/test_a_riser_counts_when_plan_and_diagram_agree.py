"""THE PLUMBER'S RISERS (lib.plan_takeoff_pipes). A riser is counted when a plumbing plan and the riser diagram both show its number and its
service at one floor. What one drawing alone shows makes the count "at least", with the true reason; feet run only through storeys both
drawings show, at a height the set prints or a person entered; two sizes for one storey are said with both sheets and decide nothing.
Every drawing here is made up."""
import asyncio
import os
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
for k, v in (("MONGO_URL", "mongodb://localhost:27017"), ("DB_NAME", "smoke_test"), ("JWT_SECRET", "smoke_test_secret"), ("APP_BASE_URL", "https://example.test")):
    os.environ.setdefault(k, v)

from lib import plan_takeoff_export as X, plan_takeoff_pipes as T, plan_takeoff_plain as W  # noqa: E402

NTH = {1: "1ST", 2: "2ND", 3: "3RD", 4: "4TH", 5: "5TH"}
SERVICE = {"CW": "cold water", "S": "sanitary", "V": "vent", "G": "gas", "ST": "storm"}


def pipe(floor, tag, note, x=100.0, **more):
    """One riser tag on the plumbing plan of a floor, its note beside it."""
    page = f"p{floor}"
    a = {"page_id": f"a{floor}", "file_id": "ar", "sheet_number": f"A-10{floor}", "sheet_title": f"{NTH[floor]} FLOOR PLAN"}
    word = next((w for w in note.replace('"', " ").split() if w in SERVICE), None)
    return {"record_type": "stack", "status": "located", "track": "filed", "plumbing_page_id": page, "plumbing_sheet": f"P-10{floor}.00", "plumbing_file": "PL.pdf",
            "plumbing_page": floor, "a_sheet": a, "arch_page_id": a["page_id"], "arch_sheet": a["sheet_number"], "tag_id": tag, "tag_at": [x, 50.0], "stack_at": [x + 40, 50.0],
            "at_arch": [x + 40, 50.0], "tag_system": SERVICE.get(word), "system": SERVICE.get(word), "note_lines": [note], **more}


def drawn(tag, service, passes, sizes=(), **more):
    return {"tag": tag, "service": service, "sizes": [{"from": f, "to": g, "inches": i, "text": f'{i}"'} for f, g, i in sizes], "doubt": [], "passes": list(passes), "lines": {},
            "joints": [], "why": None, "at": [1, 1], **more}


def diagram(sheet, services, risers, why=None):
    return {"sheet": sheet, "why": why, "diagrams": [{"title": "RISER DIAGRAM", "services": list(services), "floors": ["roof", "5", "4", "3", "2", "1"], "why": None, "risers": risers}]}


def held(rows, diagrams):
    return {"risers": diagrams, "pipe_names": {}, "titles": {f"p{n}": f"{NTH[n]} FLOOR PLUMBING PLAN" for n in NTH}, "scales": {f"a{n}": 9.0 for n in NTH}, "named": [], "unnamed": []}


def every_floor(tag, note, x=100.0, floors=(1, 2, 3, 4, 5)):
    return [pipe(n, tag, note.replace("UP&DN", "UP") if n == floors[0] else note.replace("UP&DN", "DN") if n == floors[-1] else note, x) for n in floors]


def tens(low=1, high=5):
    """Ten feet from floor to floor, as the section's own text gives them."""
    return {"levels": {"sheet": "A-300", "proof": True, "intervals": [
        {"from": f"{NTH[n]} FLOOR", "to": f"{NTH[n + 1]} FLOOR", "from_token": f"FLOOR_{n}", "to_token": f"FLOOR_{n + 1}", "inches": 120.0, "text": "10'-0\""} for n in range(low, high)]}, "questions": []}


def said(rows, diagrams, built=None, answers=None, setting=None):
    got = T.read(held(rows, diagrams), rows)
    items, left, look = T.items([{"label": "the city-filed set", "got": got, "heights": T.heights(built, answers, setting)}], W.which_set)
    return got, {i.what: i for i in items}, " | ".join(n.what for n in left), " | ".join(n.what for n in look)


COLD = "Cold water riser numbers"
AT_LEAST = " (at least)"


class OneRiser(unittest.TestCase):
    def test_two_drawings_that_agree_are_one_riser_with_its_size_and_its_feet(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        got, items, left, _look = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432", [("2", "3", 2.0), ("4", "5", 2.0)])])], tens())
        self.assertEqual((items[COLD].qty, items[COLD].checked), (1, True))
        feet = items['Cold water risers, 2" pipe (length, whole storeys)' + AT_LEAST]
        self.assertEqual((feet.qty, feet.unit, dict(feet.floors)), (30.0, "LF", {"2": 10.0, "3": 10.0, "4": 10.0}))
        self.assertTrue(feet.minimum)                                 # the ends inside the 1st and the 5th storey are in no feet, and it says so
        self.assertIn("only whole storeys that both drawings show", feet.minimum_why)
        self.assertIn("lies flat", left)

    def test_a_riser_on_the_plans_only_is_not_counted_and_is_named(self):
        rows = every_floor("P-1", '2" CW UP&DN') + every_floor("P-2", '2" CW UP&DN', 300.0)
        _g, items, left, _l = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])], tens())
        self.assertEqual((items[COLD + AT_LEAST].qty, items[COLD + AT_LEAST].minimum), (1, True))
        self.assertIn("P-2", items[COLD + AT_LEAST].minimum_why)
        self.assertIn("P-2 is only on the plans: the number is not on the cold water riser diagram (P-501)", left)

    def test_a_riser_on_the_diagram_only_is_not_counted_and_is_named(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        _g, items, left, _l = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432"), drawn("P-9", "cold water", "5432")])], tens())
        self.assertEqual(items[COLD + AT_LEAST].qty, 1)
        self.assertIn("P-9 is only on the riser diagram (P-501)", left)

    def test_the_same_number_of_another_service_proves_nothing(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        got, items, _left, _l = said(rows, [diagram("P-503.00", ["sanitary"], [drawn("P-1", "sanitary", "5432")])], tens())
        self.assertFalse([r for r in got["risers"] if r.state == "both"])
        self.assertFalse([i for i in items.values() if i.checked or i.unit == "LF"])

    def test_the_same_number_at_other_floors_is_no_agreement(self):
        rows = every_floor("P-1", '2" CW UP&DN', floors=(1, 2))
        got, _i, left, _l = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5")])], tens())
        self.assertEqual([r.state for r in got["risers"]], ["plan"])
        self.assertNotIn("not on the cold water riser diagram", left)

    def test_a_diagram_without_numbers_says_so(self):
        rows = every_floor("G-1", '2" G UP&DN')
        _g, items, _left, look = said(rows, [diagram("P-506.00", ["gas"], [], "its risers carry no tags")], tens())
        g = items["Gas riser numbers, seen on the plans only" + AT_LEAST]
        self.assertEqual(g.qty, 1)
        self.assertIn("G-1 is on the plans only", g.minimum_why)
        self.assertIn("the gas riser diagram (P-506) prints no riser numbers", look)
        self.assertFalse([i for i in items.values() if i.unit == "LF"])

    def test_a_number_that_could_not_be_read_leaves_the_count_open(self):
        rows = every_floor("P-1", '2" CW UP&DN') + [pipe(3, None, '2" CW UP&DN', 300.0)]
        _g, items, _left, _l = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])], tens())
        self.assertIn("1 pipe without a readable number may be more of them", items[COLD + AT_LEAST].minimum_why)

    def test_pipes_that_run_together_are_no_riser_more(self):
        rows = every_floor("V-1", '2" V UP&DN') + every_floor("V-2", '2" V UP&DN', 300.0) + [pipe(5, "V-1-2", '3" V UP&DN', 500.0)]
        _g, items, left, _l = said(rows, [diagram("P-503.00", ["vent"], [drawn("V-1", "vent", "5432"), drawn("V-2", "vent", "5432"), drawn("V-1-2", "vent", "5")])], tens())
        self.assertEqual(items["Vent riser numbers"].qty, 2)
        self.assertIn("V-1-2: several risers run together into this pipe", left)

    def test_a_tag_of_two_numbers_is_a_riser_where_nothing_else_carries_them(self):
        rows = every_floor("V-1-2", '2" V UP&DN')
        _g, items, _left, _l = said(rows, [diagram("P-503.00", ["vent"], [drawn("V-1-2", "vent", "5432")])], tens())
        self.assertEqual(items["Vent riser numbers"].qty, 1)


class NothingUnreadIsSilent(unittest.TestCase):
    """A count is exact only when nothing that was not read could be one of its risers."""
    VENT = "Vent riser numbers"

    def two(self, *more):
        """P-1 cold water and V-1 vent, each on both drawings; `more`: rows beside them."""
        return every_floor("P-1", '2" CW UP&DN') + every_floor("V-1", '2" V UP&DN', 300.0) + list(more)

    def sheets(self, *water, **more):
        d = diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432"), *water])
        d["diagrams"][0].update(more)
        return [d, diagram("P-503.00", ["vent"], [drawn("V-1", "vent", "5432")])]

    def least(self, items):
        return {k: next(i for w, i in items.items() if w.startswith(k)).minimum for k in (COLD, self.VENT)}

    def upright(self, n, service=None, **more):
        """An upright pipe with no tag at all on the plan of a floor."""
        r = pipe(n, None, "", 700.0)
        r.update(record_type="pipe_symbols", tag_system=None, system=None, note_lines=[],
                 symbols=[{"kind": "pipe", "x": 740.0, "y": 50.0, "at_arch": [740.0, 50.0], "system": service, **more}])
        return r

    def test_with_everything_read_both_are_exact(self):
        _g, items, left, _look = said(self.two(), self.sheets(), tens())
        self.assertEqual(self.least(items), {COLD: False, self.VENT: False})
        self.assertNotIn("missing", left)

    def test_an_upright_pipe_of_no_known_service_leaves_every_count_open_and_is_named_once(self):
        got, items, left, look = said(self.two(self.upright(3)), self.sheets(), tens())
        self.assertEqual(sum(got["untagged"].values()), 1)
        self.assertEqual(self.least(items), {COLD: True, self.VENT: True})
        self.assertIn("1 pipe without a readable number may be more of them", items[COLD + AT_LEAST].minimum_why)
        self.assertEqual((left + look).count("no riser number that could be read"), 1)
        self.assertIn("missing from the counts and the feet", left)

    def test_an_upright_pipe_of_a_known_service_leaves_only_that_count_open(self):
        # drawn bare, not placed on the architect's plan, or going down with a note beside it: it has no number whichever way it is drawn
        for more in ({}, {"at_arch": None}, {"note": ['2" V DN']}):
            with self.subTest(more):
                got, items, _left, _look = said(self.two(self.upright(3, "vent", **more)), self.sheets(), tens())
                self.assertEqual(sum(got["untagged"].values()), 1)
                self.assertEqual(self.least(items), {COLD: False, self.VENT: True})

    def test_a_pipe_of_two_services_leaves_only_those_open(self):
        row = pipe(3, None, "", 700.0, group_systems=["cold water", "hot water"])
        row.update(tag_system=None, system=None, note_lines=['2" CW UP&DN', '2" HW UP&DN'])
        _g, items, _left, look = said(self.two(row), self.sheets(), tens())
        self.assertEqual(self.least(items), {COLD: True, self.VENT: False})
        self.assertIn("cold water or hot water 1 (on P-103)", look)

    def test_a_tag_without_a_number_and_a_service_leaves_only_that_count_open(self):
        _g, items, _left, _look = said(self.two(pipe(3, None, '2" V UP&DN', 700.0)), self.sheets(), tens())
        self.assertEqual(self.least(items), {COLD: False, self.VENT: True})

    def test_a_number_on_the_diagram_with_no_pipe_is_named(self):
        for q, why, full in ((drawn("P-7", None, "", why="no size stands at its pipe"), "no pipe tied to it", "no pipe that could be tied to the number"),
                             (drawn("P-7", "cold water", ""), "no floors that could be read", "no floors that could be read")):
            _g, items, left, _look = said(self.two(), self.sheets(q), tens())
            self.assertEqual(self.least(items), {COLD: True, self.VENT: False})
            self.assertIn("P-7 is on a riser diagram with " + why, items[COLD + AT_LEAST].minimum_why)
            self.assertIn(f"on the riser diagram (P-501) with {full}: P-7. It may be one more cold water riser", left)
        # the number of a riser that is counted anyway is no riser more
        _g, items, left, _look = said(self.two(), self.sheets() + [diagram("P-502.00", ["cold water"], [drawn("P-1", None, "")])], tens())
        self.assertEqual(self.least(items), {COLD: False, self.VENT: False})
        self.assertNotIn("no pipe that could be tied", left)

    def test_a_circle_on_the_diagram_that_could_not_be_read_is_named(self):
        _g, items, left, _look = said(self.two(), self.sheets(unread_tags=[{"read": "P/1?", "services": ["cold water"], "at": [1, 1]}]), tens())
        self.assertEqual(self.least(items), {COLD: True, self.VENT: False})
        self.assertIn("on the riser diagram (P-501) could not be read", left)

    def test_a_diagram_with_no_readable_number_is_named(self):
        for services, vent in ((["cold water"], False), ([], True)):
            _g, items, left, _look = said(self.two(), self.sheets() + [diagram("P-506.00", services, [], "no floor lines with their names could be read on it")], tens())
            self.assertEqual(self.least(items), {COLD: True, self.VENT: vent})
            self.assertIn("(P-506) with no riser number that could be read", left)

    def test_a_tag_on_a_plan_without_a_readable_service_is_named(self):
        got, items, left, _look = said(self.two(*every_floor("P-7", '2" UP&DN', 700.0)), self.sheets(), tens())
        self.assertEqual(self.least(items), {COLD: True, self.VENT: True})
        self.assertIn("P-7 is on a plan with no readable service", items[COLD + AT_LEAST].minimum_why)
        self.assertEqual(left.count("P-7"), 1)

    def test_a_tag_on_a_plan_with_no_pipe_says_so(self):
        row = pipe(3, "P-7", '2" V UP&DN', 700.0, status="refused", reason="the arrow points at no pipe circle")
        _g, items, left, _look = said(self.two(row), self.sheets(), tens())
        self.assertEqual(self.least(items), {COLD: False, self.VENT: True})
        self.assertIn("with no pipe that could be tied to the number: P-7", left)
        self.assertNotIn("no service that could be read", left)

    def test_letters_that_name_the_service_leave_only_that_count_open(self):
        for r in (rows := every_floor("V-7", '2" UP&DN', 700.0)):
            r.update(tag_system=None, system=None)
        _g, items, _left, _look = said(self.two(*rows), self.sheets(), tens())
        self.assertEqual(self.least(items), {COLD: False, self.VENT: True})


#: where the floor lines stand on the made-up diagram, 100 to a storey
AT = {"roof": 0.0, "5": 100.0, "4": 200.0, "3": 300.0, "2": 400.0, "1": 500.0}
STORM = "Storm riser numbers"


def ended(tag, passes, top, foot, x, **more):
    return drawn(tag, "storm", passes, lines=AT, joints=[top, foot], at=[x, top], **more)


def storm(tag, floors, x):
    return every_floor(tag, '4" ST UP&DN', x, floors)


class OnePipeUnderTwoNumbers(unittest.TestCase):
    """P-2 steps aside under the 3rd floor and goes on as P-B: two numbers, one pipe."""

    def two(self, foot=315.0, top=315.0, floors=(1, 2), passes="2", **more):
        rows = storm("P-2", (2, 3, 4, 5), 100.0) + storm("P-9", (1, 2, 3, 4, 5), 300.0) + storm("P-B", floors, 500.0)
        return rows, [diagram("P-505.00", ["storm"], [ended("P-2", "543", 10.0, foot, 100, **more), ended("P-9", "5432", 10.0, 515.0, 300), ended("P-B", passes, top, 515.0, 200)])]

    def test_an_unproven_one_is_said_with_how_many_pipes_they_are_then(self):
        _g, items, _left, look = said(*self.two(), tens())
        row = items[STORM]
        self.assertEqual(row.qty, 3)
        self.assertIn("P-B may be P-2 going on after a side step: the 3 numbers are then 2 pipes", row.checked_text)
        self.assertIn("P-B may be P-2", look)
        self.assertIn("Look on P-505, or ask the engineer", look)

    def test_one_the_drawn_lines_join_is_a_fact_and_asks_nobody(self):
        _g, items, _left, look = said(*self.two(goes_on=["P-B"]), tens())
        self.assertIn("P-B is P-2 going on after a side step: the 3 numbers are 2 pipes", items[STORM].checked_text)
        self.assertNotIn("engineer", look)

    def test_ends_at_two_heights_are_two_pipes(self):
        _g, items, _left, look = said(*self.two(foot=315.0, top=370.0), tens())
        self.assertNotIn("going on", items[STORM].checked_text + look)

    def test_two_that_stand_on_the_same_floors_are_two_pipes(self):
        rows, dg = self.two(top=215.0, floors=(1, 2, 3, 4), passes="432")
        for q in dg[0]["diagrams"][0]["risers"]:
            q["joints"] = []                                     # (no end was read: the floors alone say it)
        _g, items, _left, look = said(rows, dg, tens())
        self.assertNotIn("going on", items[STORM].checked_text + look)

    def test_two_short_ones_side_by_side_are_two_pipes(self):
        rows = storm("P-A", (1, 2), 100.0) + storm("P-B", (1, 2), 500.0)
        _g, items, _left, look = said(rows, [diagram("P-505.00", ["storm"], [ended("P-A", "2", 315.0, 515.0, 100), ended("P-B", "2", 315.0, 515.0, 900)])], tens())
        self.assertEqual(items[STORM].qty, 2)
        self.assertNotIn("going on", items[STORM].checked_text + look)

    def test_a_lower_end_that_runs_together_with_others_is_nobody_elses(self):
        """P-2 goes into the pipe P 2,7 under the 3rd floor: it cannot be P-B too. The tag with the comma is on the diagram only."""
        rows, dg = self.two()
        dg[0]["diagrams"][0]["together"] = [{"letters": "P", "numbers": ["2", "7"], "service": "storm", "storey": ["2", "3"], "at": [150, 320]}]
        _g, items, _left, look = said(rows, dg, tens())
        self.assertNotIn("may be", items[STORM].checked_text + look)
        # of another service, of another number, or on another floor it explains nothing
        for k, v in (("service", "vent"), ("numbers", ["3", "7"]), ("storey", ["roof"])):
            rows, dg = self.two()
            dg[0]["diagrams"][0]["together"] = [{"letters": "P", "numbers": ["2", "7"], "service": "storm", "storey": ["2", "3"], "at": [150, 320], k: v}]
            self.assertIn("P-B may be P-2", said(rows, dg, tens())[1][STORM].checked_text)

    def test_an_upper_end_that_runs_together_with_others_is_nobody_elses(self):
        """V-6 goes up into V-5-6 on the plans of the 2nd and 3rd floors: it is not V-1 going on."""
        rows = every_floor("V-1", '4" V UP&DN', 100.0, (2, 3, 4, 5)) + every_floor("V-6", '4" V UP&DN', 500.0, (1, 2))
        dg = [diagram("P-503.00", ["vent"], [dict(ended("V-1", "543", 10.0, 315.0, 100), service="vent"), dict(ended("V-6", "2", 315.0, 515.0, 200), service="vent")])]
        self.assertIn("V-6 may be V-1", said(rows, dg, tens())[1]["Vent riser numbers"].checked_text)
        rows += every_floor("V-5", '4" V UP&DN', 700.0, (1, 2)) + every_floor("V-5-6", '4" V UP&DN', 600.0, (2, 3, 4))
        dg[0]["diagrams"][0]["risers"].append(dict(ended("V-5", "2", 400.0, 515.0, 300), service="vent"))
        _g, items, _left, look = said(rows, dg, tens())
        self.assertNotIn("may be", items["Vent riser numbers"].checked_text + look)

    def test_an_end_whose_own_number_stands_on_the_next_sheet_is_nobody_elses(self):
        for tag, floors in (("P-2", ["2", "1"]), ("P-B", ["roof", "5", "4", "3"])):
            rows, dg = self.two()
            dg.append(diagram("P-506.00", ["storm"], [{"tag": tag, "service": None, "sizes": [], "doubt": [], "passes": [], "why": "its pipe is also that of P-8", "at": [1, 1]}]))
            dg[1]["diagrams"][0]["floors"] = floors
            _g, items, _left, look = said(rows, dg, tens())
            self.assertNotIn("may be", items[STORM].checked_text + look, tag)
            dg[1]["diagrams"][0]["services"] = ["sanitary"]           # the same number on a diagram of another service explains nothing
            self.assertIn("P-B may be P-2", said(rows, dg, tens())[1][STORM].checked_text, tag)

    def test_another_service_is_another_pipe(self):
        rows, dg = self.two()
        for r in rows:
            if r["tag_id"] == "P-B":
                r.update(tag_system="vent", system="vent", note_lines=[r["note_lines"][0].replace(" ST ", " V ")])
        dg[0]["diagrams"][0]["risers"][2]["service"] = "vent"
        _g, items, _left, look = said(rows, dg, tens())
        self.assertNotIn("going on", " ".join(i.checked_text for i in items.values()) + look)

    def test_three_in_a_chain_are_one_pipe(self):
        rows = storm("P-1", (4, 5), 100.0) + storm("P-A", (3, 4), 300.0) + storm("P-B", (1, 2, 3), 500.0)
        dg = [diagram("P-505.00", ["storm"], [ended("P-1", "5", 10.0, 115.0, 100), ended("P-A", "4", 115.0, 215.0, 200), ended("P-B", "32", 215.0, 515.0, 300)])]
        _g, items, _left, _look = said(rows, dg, tens())
        self.assertIn("P-A may be P-1 going on after a side step, and P-B P-A: the 3 numbers are then 1 pipe", items[STORM].checked_text)

    def test_two_that_fit_two_are_told_apart_by_the_nearer_one(self):
        rows = storm("P-2", (2, 3, 4, 5), 100.0) + storm("P-19", (2, 3, 4, 5), 700.0) + storm("P-B", (1, 2), 200.0) + storm("P-C", (1, 2), 600.0)
        dg = [diagram("P-505.00", ["storm"], [ended("P-2", "543", 10.0, 315.0, 100), ended("P-19", "543", 10.0, 315.0, 700), ended("P-B", "2", 315.0, 515.0, 200), ended("P-C", "2", 315.0, 515.0, 600)])]
        _g, items, _left, _look = said(rows, dg, tens())
        self.assertIn("P-B may be P-2 going on after a side step, and P-C P-19: the 4 numbers are then 2 pipes", items[STORM].checked_text)

    def test_two_that_may_be_the_same_upper_one_take_one_pipe_away_and_not_two(self):
        joins = [{"low": x, "highs": ["P-1"], "proven": False, "sheets": []} for x in ("P-A", "P-B")]
        self.assertEqual(T.pipes_of(joins, 3), (2, 3))

    def test_without_one_the_row_says_nothing_of_it(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        _g, items, _left, _l = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432", [("2", "3", 2.0), ("4", "5", 2.0)])])], tens())
        self.assertEqual(items[COLD].checked_text, 'Read from the drawings: 1 is 2"')


class Feet(unittest.TestCase):
    def test_a_storey_only_one_drawing_shows_is_in_no_feet_and_is_said(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        _g, items, left, look = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "54")])], tens())
        self.assertEqual(sum(i.qty for i in items.values() if i.unit == "LF"), 10.0)
        self.assertIn("P-1 through the 2nd floor and the 3rd floor, read on the plans only", look)       # (the riser is counted: it is not "left out")
        self.assertNotIn("P-1", left)

    def test_no_height_no_feet_and_the_reason(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        dg = [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])]
        _g, items, left, _l = said(rows, dg)
        self.assertEqual(items[COLD].qty, 1)
        self.assertFalse([i for i in items.values() if i.unit == "LF"])
        self.assertIn("print no floor heights", left)
        # marks read off a picture are no proof
        picture = tens()
        picture["levels"]["proof"] = False
        _g, items, left, _l = said(rows, dg, picture)
        self.assertFalse([i for i in items.values() if i.unit == "LF"])
        self.assertIn("A-300", left)

    def test_a_height_a_person_entered_is_used_and_named(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        _g, items, _left, _l = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])], None, None, {"inches": 126.0, "by": "Pat Example", "at": "2026-12-01"})
        feet = next(i for i in items.values() if i.unit == "LF")
        self.assertEqual(feet.qty, 31.5)
        self.assertIn("Pat Example", feet.minimum_why)

    def test_one_height_for_the_project_is_not_used_where_the_drawings_print_another(self):
        h = T.heights(tens(1, 3), None, {"inches": 126.0, "by": "Pat Example"})
        self.assertIsNone(h["person"])
        self.assertIsNone(T._height(h, "4", "5"))

    def test_a_storey_printed_with_two_heights_is_not_the_one_a_person_entered(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        dg = [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])]
        two = tens()
        two["levels"]["intervals"].append(dict(two["levels"]["intervals"][2], inches=108.0))
        _g, items, _left, _l = said(rows, dg, two, None, {"inches": 120.0, "by": "Pat Example", "at": None})
        feet = next(i for i in items.values() if i.unit == "LF")
        self.assertEqual((feet.qty, dict(feet.floors)), (20.0, {"2": 10.0, "4": 10.0}))
        self.assertIn("the storey above the 3rd floor is not in it: the drawings print two heights for it (9'-0\" and 10'-0\")", feet.minimum_why)
        self.assertNotIn("Pat Example", feet.minimum_why)

    def test_a_storey_with_no_height_of_its_own_is_said(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        _g, items, _left, _l = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])], tens(1, 4))
        feet = next(i for i in items.values() if i.unit == "LF")
        self.assertEqual(feet.qty, 20.0)
        self.assertIn("the storey above the 4th floor is not in it: no height was found for it", feet.minimum_why)


class Sizes(unittest.TestCase):
    def test_two_sizes_for_one_storey_are_said_with_both_sheets_and_decide_nothing(self):
        rows = every_floor("P-1", '2" CW UP&DN')
        _g, items, _left, look = said(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432", [("3", "4", 3.0)])])], tens())
        self.assertEqual(items['Cold water risers, 2" pipe (length, whole storeys)' + AT_LEAST].qty, 20.0)
        self.assertEqual(items["Cold water risers, size not settled (length, whole storeys)" + AT_LEAST].qty, 10.0)
        self.assertIn('P-1 (3 to 4): 2" on P-103 and P-104 but 3" on P-501', look)

    def test_a_size_that_stands_as_near_to_a_branch_is_not_taken(self):
        rows = every_floor("P-1", "CW UP&DN")
        q = drawn("P-1", "cold water", "5432", doubt=[{"from": "3", "to": "4", "text": '4"', "inches": 4.0, "why": "it stands as near to a branch as to the riser"}])
        _g, items, _left, _l = said(rows, [diagram("P-501.00", ["cold water"], [q])], tens())
        self.assertEqual([k for k in items if "pipe (length" in k], [])
        self.assertIn("as near to a branch", items["Cold water risers, size not settled (length, whole storeys)" + AT_LEAST].minimum_why)

    def test_a_number_drawn_twice_on_one_diagram_goes_only_where_both_go(self):
        got = T._diagram_risers([diagram("P-501.00", ["storm"], [drawn("P-1", "storm", "543"), drawn("P-1", "storm", "432")])])[0]
        self.assertEqual([d["passes"] for d in got[("P-1", "storm")]], [["4", "3"]])


class TheWholeTakeoff(unittest.TestCase):
    def rows(self):
        return every_floor("P-1", '2" CW UP&DN') + every_floor("P-2", '2" CW UP&DN', 300.0)

    def build(self, rows, risers):
        return X.build([], stack_rows=rows, risers=risers)

    def risers(self, rows, dg):
        return {"by_track": {"filed": T.read(held(rows, dg), rows)}, "heights": T.heights(tens())}

    def test_the_page_says_risers_and_a_few_lines_instead_of_one_for_every_tag(self):
        rows = self.rows()
        dg = [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])]
        p = W.plain(self.build(rows, self.risers(rows, dg)))
        mine = [r for r in p.rows if r.trade == "Plumbing pipes (stacks)"]
        self.assertEqual([(r.what, r.qty) for r in mine], [(COLD + AT_LEAST, 1), ('Cold water risers, 2" pipe (length, whole storeys)' + AT_LEAST, 30.0)])
        left = [n for n in p.not_checked if n.trade == "Plumbing pipes (stacks)"]
        self.assertFalse([n for n in left if "could not be confirmed" in n.what])
        self.assertLess(len(left), 4)
        self.assertTrue(X.write(self.build(rows, self.risers(rows, dg)), project_name="P"))

    def test_a_riser_line_names_many_sheets_and_each_plan_keeps_its_own_floor(self):
        """Which floors a sheet is of is read from lines that stand on one sheet (lib.plan_takeoff_plain._sheet_floors): the picture of a floor is found by it."""
        rows = self.rows()
        t = self.build(rows, self.risers(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])]))
        self.assertEqual(W._sheet_floors(t), {f"P-10{n}.00": [str(n)] for n in NTH})

    def test_no_word_the_plan_screens_do_not_use(self):
        rows = self.rows() + every_floor("P-3", '2" CW UP&DN', 500.0, (1, 2)) + [pipe(3, None, "V UP&DN", 700.0), *every_floor("V-1", '2" V UP&DN', 900.0)]
        dg = [diagram("P-501.00", ["cold water", "vent"], [drawn("P-1", "cold water", "5432", [("2", "3", 3.0)]), drawn("P-3", "cold water", "2"), drawn("P-8", "cold water", "54")])]
        t = self.build(rows, self.risers(rows, dg))
        p = W.plain(t)
        words = [r.what + " " + r.checked_text for r in p.rows] + [n.what for n in list(p.not_checked) + p.please_check() + p.may_be_more()] + [
            " ".join(map(str, (l.item, l.detail, l.level, l.method, l.evidence, l.note, l.reason))) for l in t.trades.lines + t.trades.refused]
        self.assertGreater(len(words), 12)
        banned = re.compile(r"\b(track|registration|residual|sigma|refused|verified|modelled|inconsisten\w*|glyphs?|tolerance|post-CO|filed set)\b|\bpass(ed|es)?\b|\bfail(ed|s|ure)?\b|accurate", re.I)
        self.assertEqual([w for w in words if banned.search(w)], [])

    def test_the_other_set_is_cut_away_with_its_risers(self):
        rows = self.rows()
        t = self.build(rows, self.risers(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])]))
        self.assertTrue(W.plain(W.only_set(t, "filed")).rows)
        self.assertFalse(W.plain(W.only_set(t, "latest")).rows)

    def test_risers_of_an_older_reading_of_the_plans_are_not_laid_on_new_rows(self):
        rows = self.rows()
        risers = self.risers(rows, [diagram("P-501.00", ["cold water"], [drawn("P-1", "cold water", "5432")])])
        t = self.build([dict(r, plumbing_page_id="new" + r["plumbing_page_id"]) for r in rows], risers)
        self.assertEqual(tuple(t.pipes), ())
        self.assertEqual(W.plain(t).rows, W.plain(self.build([dict(r, plumbing_page_id="new" + r["plumbing_page_id"]) for r in rows], None)).rows)

    def test_a_reading_without_riser_diagrams_changes_nothing(self):
        rows = self.rows()
        self.assertIsNone(T.read({**held(rows, []), "risers": None}, rows))
        t = self.build(rows, {"by_track": {"filed": None}, "heights": T.heights(None)})
        self.assertEqual(W.plain(t).rows, W.plain(self.build(rows, None)).rows)


class TheKeptReading(unittest.TestCase):
    """server._riser_inputs: the newest reading's own inputs, one for each drawing set, and never a failure of the takeoff."""

    def setUp(self):
        import server
        from async_fake_mongo import AsyncFakeDB
        self.server, self.old = server, server.db
        server.db = AsyncFakeDB()

    def tearDown(self):
        self.server.db = self.old

    def test_the_newest_run_is_read(self):
        from lib import plan_sleeve_store as S
        old, new = every_floor("P-1", '2" CW UP&DN'), every_floor("P-7", '2" CW UP&DN')

        async def go():
            for run, at, rows in (("r1", "2026-12-01", old), ("r2", "2026-12-02", new)):
                await self.server.db[S.COLLECTION].insert_one({"project_id": "p", "record_type": S.R_INPUT, "track": "filed", "run": run, "created_at": at,
                                                               "data": S.pack({**held(rows, []), "plumbing": rows})})
            return await self.server._riser_inputs("p")
        self.assertEqual({r.tag for r in asyncio.run(go())["filed"]["risers"]}, {"P-7"})

    def test_none_and_a_broken_one_leave_the_takeoff_as_it_was(self):
        from lib import plan_sleeve_store as S

        async def go():
            none = await self.server._riser_inputs("p")
            await self.server.db[S.COLLECTION].insert_one({"project_id": "p", "record_type": S.R_INPUT, "track": "filed", "run": "r", "created_at": "1", "data": b"broken"})
            return none, await self.server._riser_inputs("p")
        self.assertEqual(asyncio.run(go()), ({}, {}))


if __name__ == "__main__":
    unittest.main()
