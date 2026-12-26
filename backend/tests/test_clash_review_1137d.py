"""Final review (1137d): ONE function says which plan stands for a floor. Each test here is a repro from the review and fails on 305afddb."""
from __future__ import annotations

import copy
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_clash as C  # noqa: E402
from lib import plan_sheet_kind as K  # noqa: E402
from lib import plan_stacks as PS  # noqa: E402
from lib import plan_structural as ST  # noqa: E402
from tests import test_clash_pairs_runs_sensitivity as T  # noqa: E402

REG = {"usable": True, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100,
       "corners_arch": 1000, "corners_other": 1000, "anchor_fraction": 0.9, "max_in": 1.0, "rms_in": 0.5,
       "wall_share_best": 0.5, "wall_share_second": 0.1, "wall_check": True}


class PartialMarkersAreNotTheWholeFloor(unittest.TestCase):
    TITLES = ("FOURTH FLOOR PLAN - EAST", "PARTIAL FOURTH FLOOR PLAN", "FOURTH FLOOR PLAN (PARTIAL)", "FOURTH FLOOR PLAN (1 OF 2)",
              "FOURTH FLOOR PLAN 1/2", "ENLARGED FOURTH FLOOR PLAN")

    def test_the_clash_gate_refuses_every_partial_marker(self):
        for t in self.TITLES:
            res = C.check_gated(T.srows(a_title=t), T.plumbing(a_title=t), T.pages(a_title=t))
            self.assertEqual(res["flags"] + res["within_tolerance"], [], t)
            self.assertTrue([n for n in res["not_checked"] if "pair" in str(n["what"])], t)

    def test_the_structure_pairing_refuses_every_partial_marker(self):
        s = {"page_id": "s", "sheet_number": "S-202", "sheet_title": "2ND FLOOR FRAMING PLAN"}
        for t in self.TITLES:
            a = {"page_id": "a", "sheet_number": "A-102", "sheet_title": t.replace("FOURTH", "SECOND")}
            res = ST.pair_by_level([s, a], series="2", arch_series="1")
            self.assertEqual(res["pairs"], [], t)
            self.assertTrue(res["refused"], t)

    def test_the_s_and_p_sheets_are_held_to_the_same_rule(self):
        res = C.check_gated(T.srows(s_title="4TH FLOOR FRAMING PLAN (1 OF 2)"), T.plumbing(), T.pages(s_title="4TH FLOOR FRAMING PLAN (1 OF 2)"))
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        res = C.check_gated(T.srows(), T.plumbing(), T.pages(p_title="FOURTH FLOOR SANITARY & STORM PLAN - WEST"))
        self.assertTrue([n for n in res["not_checked"] if n["what"] == "plumbing pair"])


class PartialSleeveSheetsAreHeldBack(unittest.TestCase):
    def _fixture(self, sheet_title):
        pages = [{"page_id": "a3", "sheet_number": "A-103", "sheet_title": "THIRD FLOOR PLAN"},
                 {"page_id": "s3", "sheet_number": "S-203", "sheet_title": "3RD FLOOR FRAMING PLAN"},
                 {"page_id": "p3", "sheet_number": "P-203", "sheet_title": "THIRD FLOOR PLUMBING PLAN"},
                 {"page_id": "sl3", "sheet_number": "P-303", "sheet_title": sheet_title}]
        a_ref = {k: pages[0][k] for k in ("page_id", "sheet_number", "sheet_title")}
        sl_ref = {k: pages[3][k] for k in ("page_id", "sheet_number", "sheet_title")}
        riser = {"record_type": "stack", "track": "t", "tag_id": "SS-2", "plumbing_page_id": "p3", "plumbing_sheet": "P-203", "a_sheet": a_ref,
                 "footprint_arch": {"type": "circle", "x": 600.0, "y": 100.0, "r": 3.0}, "pipe_systems": ["sanitary"], "registration": dict(REG)}
        sleeve = {"record_type": "sleeve", "track": "t", "floor": "3", "kind": "round", "system": "sanitary", "a_sheet": a_ref, "sheet": sl_ref,
                  "registration": dict(REG), "footprint_arch": {"type": "circle", "x": 2500.0, "y": 100.0, "r": 3.0, "size_confirmed": True}}
        return pages, a_ref, sl_ref, riser, sleeve

    def test_a_partial_sleeve_sheet_is_not_the_floors_sleeves(self):
        pages, a_ref, sl_ref, riser, sleeve = self._fixture("3RD FLOOR SLEEVES - EAST")
        wall = {"record_type": "structure", "track": "t", "element": "shear_wall", "tag": "SW1", "level": "FLOOR_3",
                "polygon_a": [[100, 0], [113.5, 0], [113.5, 200], [100, 200]], "attrs": {"material": "concrete", "drawn_as": "at_level"},
                "a_sheet": a_ref, "s_sheet": {"page_id": "s3", "sheet_number": "S-203", "sheet_title": "3RD FLOOR FRAMING PLAN"},
                "registration": dict(REG)}
        r1 = copy.deepcopy(riser); r1["tag_id"] = "SS-1"; r1["footprint_arch"]["x"] = 106.0
        res = C.check_gated([wall], [r1, riser], pages, sleeves=[sleeve], scales={"a3": 1.125})
        self.assertTrue([n for n in res["not_checked"] if n["what"] == "sleeve sheet" and "PART of its floor" in n["reason"]], res["not_checked"])
        for f in res["flags"] + res["within_tolerance"]:
            self.assertNotIn("sleeve", str(f.get("kind")), f.get("kind"))
            self.assertFalse((f.get("evidence") or {}).get("sleeves_on_floor"), f)

    def test_a_partial_redraw_is_not_the_floors_walls(self):
        pages, a_ref, sl_ref, riser, sleeve = self._fixture("3RD FLOOR SLEEVES - EAST")
        redraw = {"record_type": "structure", "track": "t", "element": "shear_wall", "tag": None, "level": "3",
                  "polygon_a": [[2400, 0], [2413.5, 0], [2413.5, 200], [2400, 200]],
                  "attrs": {"material": "concrete", "drawn_as": "at_level", "source": "sleeve_sheet_redraw"},
                  "s_sheet": sl_ref, "a_sheet": a_ref, "registration": dict(REG)}
        res = C.check_gated([], [riser], pages, sleeves=[sleeve], redraw=[redraw], scales={"a3": 1.125})
        self.assertTrue([n for n in res["not_checked"] if n["what"] == "sleeve sheet" and "PART of its floor" in n["reason"]])
        self.assertFalse([c for c in res.get("coverage", []) if any("redrawn" in str(x) for x in c.get("checked", []))])


class EveryRowLevelIsGated(unittest.TestCase):
    def test_bulkhead_rows_are_not_compared_with_a_roof_plan(self):
        S_T, A_T, P_T = "ROOF & BULKHEAD FRAMING PLAN", "ROOF PLAN", "ROOF PLUMBING PLAN"
        rows = []
        for lv in ("ROOF", "BULKHEAD"):
            for r in T.srows(a_title=A_T, s_title=S_T, a_sheet="A-106.00"):
                r = copy.deepcopy(r); r["level"] = lv; r["s_sheet"]["sheet_number"] = "S-106.00"; rows.append(r)
        pages = T.pages(a_title=A_T, s_title=S_T, p_title=P_T, a_sheet="A-106.00")
        for p in pages:
            if p["page_id"] == "s104":
                p["sheet_number"] = "S-106.00"
            if p["page_id"] == "p204":
                p["sheet_number"] = "P-206.00"
        pl = T.plumbing(a_title=A_T, a_sheet="A-106.00")
        for r in pl:
            r["plumbing_sheet"] = "P-206.00"
        res = C.check_gated(rows, pl, pages)
        self.assertNotIn("BULKHEAD", {f.get("level") for f in res["flags"] + res["within_tolerance"]})
        held = [n for n in res["not_checked"] if "bulkhead" in str(n.get("reason")).lower()]
        self.assertTrue(held, res["not_checked"])
        self.assertTrue(held[0].get("rows_held_back"))

    def test_a_below_slab_member_goes_to_the_lowest_level_of_any_multi_level_pair(self):
        below = {"attrs": {"drawn_as": "below", "material": "concrete"}}
        self.assertTrue(ST._floor_gets(below, "ROOF", ["ROOF", "BULKHEAD"], False))
        self.assertFalse(ST._floor_gets(below, "BULKHEAD", ["ROOF", "BULKHEAD"], False))
        self.assertTrue(ST._floor_gets(below, "FLOOR_5", ["FLOOR_5", "FLOOR_6"], True))
        self.assertFalse(ST._floor_gets(below, "FLOOR_6", ["FLOOR_5", "FLOOR_6"], True))
        self.assertTrue(ST._floor_gets(below, "FLOOR_2", ["FLOOR_2"], False))             # a single level is never thinned
        self.assertTrue(ST._floor_gets({"attrs": {"drawn_as": "at_level"}}, "BULKHEAD", ["ROOF", "BULKHEAD"], False))


class OneFunctionPicksThePlan(unittest.TestCase):
    S = {"page_id": "s", "sheet_number": "S-202", "sheet_title": "2ND FLOOR FRAMING PLAN"}

    def test_a_plan_that_is_not_a_plan_of_the_floor_is_never_a_partner(self):
        for t in ("2ND FLOOR LIFE SAFETY PLAN", "2ND FLOOR KEY PLAN", "2ND FLOOR DEMOLITION PLAN", "ENLARGED 2ND FLOOR PLAN"):
            a = {"page_id": "x", "sheet_number": "A-102", "sheet_title": t}
            self.assertEqual(ST.pair_by_level([self.S, a], series="2", arch_series="1")["pairs"], [], t)
            res = C.check_gated(T.srows(a_title=t.replace("2ND", "FOURTH")), T.plumbing(a_title=t.replace("2ND", "FOURTH")),
                                T.pages(a_title=t.replace("2ND", "FOURTH")))
            self.assertEqual(res["flags"] + res["within_tolerance"], [], t)

    def test_a_demolition_series_does_not_make_the_architect_series(self):
        pages = []
        for n, o in {2: "2ND", 3: "3RD", 4: "4TH"}.items():
            pages += [{"page_id": f"d{n}", "sheet_number": f"A-10{n}", "sheet_title": f"{o} FLOOR DEMOLITION PLAN"},
                      {"page_id": f"a{n}", "sheet_number": f"A-20{n}", "sheet_title": f"{o} FLOOR PLAN"},
                      {"page_id": f"s{n}", "sheet_number": f"S-10{n}", "sheet_title": f"{o} FLOOR FRAMING PLAN"},
                      {"page_id": f"p{n}", "sheet_number": f"P-10{n}", "sheet_title": f"{o} FLOOR PLUMBING PLAN"}]
        pr = ST.pair_by_level(pages, series=ST.plan_series(pages, "S"), arch_series=ST.plan_series(pages, "A"))
        pp = PS.pair_by_title_level([p for p in pages if p["sheet_number"].startswith("P")], [p for p in pages if p["sheet_number"].startswith("A")])
        s_to = {p["s"]["sheet_number"]: p["a"]["sheet_number"] for p in pr["pairs"]}
        p_to = {p["sheet_number"]: a["sheet_number"] for p, a, _o in pp["pairs"]}
        self.assertEqual(sorted(s_to.values()), ["A-202", "A-203", "A-204"])
        self.assertEqual(sorted(p_to.values()), ["A-202", "A-203", "A-204"])            # structure, plumbing and sleeves land on the SAME plans

    def test_the_plain_plan_is_preferred_everywhere_and_only_secondary_plans_are_refused(self):
        plain = {"page_id": "a", "sheet_number": "A-102", "sheet_title": "2ND FLOOR PLAN", "discipline": "A"}
        fire = {"page_id": "f", "sheet_number": "A-112", "sheet_title": "2ND FLOOR FIRE SEPARATION PLAN"}
        self.assertEqual([(p["s"]["sheet_number"], p["a"]["sheet_number"]) for p in ST.pair_by_level([self.S, plain, fire], series="2", arch_series="1")["pairs"]], [("S-202", "A-102")])
        P = {"page_id": "p", "sheet_number": "P-102", "sheet_title": "2ND FLOOR PLUMBING PLAN"}
        got = PS.pair_by_title_level([P], [plain, fire])
        self.assertEqual([(p["sheet_number"], a["sheet_number"]) for p, a, _o in got["pairs"]], [("P-102", "A-102")], got["refused"])
        only = ST.pair_by_level([self.S, fire], series="2", arch_series="1")
        self.assertEqual(only["pairs"], [])
        self.assertIn("another purpose", only["refused"][0]["reason"])
        got = PS.pair_by_title_level([P], [fire])
        self.assertEqual(got["pairs"], [])
        pick, why = K.plan_for([plain, fire], "A", "FLOOR_2")
        self.assertEqual(pick["sheet_number"], "A-102")
        self.assertIsNone(K.plan_for([fire], "A", "FLOOR_2")[0])
        self.assertIn("another purpose", K.plan_for([fire], "A", "FLOOR_2")[1])
        self.assertIsNone(K.plan_for([dict(plain, sheet_title="2ND FLOOR PLAN (1 OF 2)")], "A", 2)[0])

    def test_the_stacks_pairing_has_no_grammar_of_its_own(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "plan_stacks.py"), encoding="utf-8").read()
        for token in ("tokens_in(", "plan_sheet_roles import title_levels", "_SHEET = re.compile", '.startswith("A")', 's[1] != "1"'):
            self.assertFalse(token in src, "plan_stacks still carries: " + token)

    def test_no_title_regex_outside_the_one_module_except_the_listed_narrow_ones(self):
        base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
        kw = re.compile(r"FLOOR|ROOF|CELLAR|BULKHEAD|BASEMENT|MEZZ|\bPLANS?\b|LEVEL|SLEEVE|DEMOL|SITE|FRAMING|SCHEDULE|DETAIL|NOTES|UNDERGROUND|SLAB",
                        re.I)
        allow = {  # (file, a fragment of the line): why it is allowed
            ("plan_sleeves.py", "SLEEVE_TITLE = re.compile"): "recognises a sleeve sheet by its own word: no floor or role grammar",
            ("plan_structural.py", 're.match(r"^FLOOR_(\\d+)$"'): "parses a LEVEL TOKEN the title parser already produced, not a title",
            ("plan_structure_vs_arch.py", 're.match(r"^FLOOR_(\\d+)$"'): "parses a LEVEL TOKEN the title parser already produced, not a title",
            ("plan_structural_concrete.py", "_NO_MEMBER_LAYER = re.compile"): "reads the name of a drawing layer, never a sheet title",
        }
        used = set()
        for f in ("plan_clash.py", "plan_clash_concrete.py", "plan_sleeves.py", "plan_stacks.py", "plan_structural.py",
                  "plan_structural_concrete.py", "plan_structure_vs_arch.py"):
            for i, line in enumerate(open(os.path.join(base, f), encoding="utf-8").read().split("\n"), 1):
                if re.search(r"re\.(compile|search|match)\(", line) and kw.search(line):
                    hit = [k for k in allow if k[0] == f and k[1] in line]
                    self.assertTrue(hit, f"{f}:{i} is a title regex outside plan_sheet_kind: {line.strip()[:120]}")
                    used.update(hit)
        self.assertEqual(used, set(allow))


class PlanDifferencesAreGatedToo(unittest.TestCase):
    """plan_structure_vs_arch.check had no gate of its own: a partial or demolition A plan would give "the architect draws no concrete body"
    for places it does not show."""

    def _result(self, a_title, s_title="3RD FLOOR FRAMING PLAN"):
        a = {"page_id": "a3", "sheet_number": "A-103", "sheet_title": a_title}
        s = {"page_id": "s3", "sheet_number": "S-203", "sheet_title": s_title}
        sq = lambda x: [[x, 0], [x + 20, 0], [x + 20, 20], [x, 20]]          # noqa: E731
        rows = [{"element": "column", "polygon_a": sq(x), "placement": "placed", "level": "FLOOR_3", "a_sheet": a, "s_sheet": s,
                 "attrs": {"material": "concrete", "drawn_as": "at_level"}, "tag": None} for x in (10, 3000)]   # one inside, one far outside the plan
        return {"rows": rows, "summary": {"pairs": []}}

    def _run(self, result):
        from lib import plan_structure_vs_arch as V

        def never(_ref):
            raise AssertionError("the architect's drawing must not be read for a sheet that is not a whole-floor plan")
        return V.check(result, never)

    def test_a_partial_a_plan_is_refused_not_compared(self):
        for t in ("THIRD FLOOR PLAN - EAST", "PARTIAL THIRD FLOOR PLAN", "ENLARGED THIRD FLOOR PLAN"):
            out = self._run(self._result(t))
            self.assertEqual(out["items"], [], t)
            self.assertTrue(any("no architect plan covers this place" in str(n.get("why")) for n in out["not_checked"]), (t, out["not_checked"]))

    def test_a_demolition_plan_as_the_only_a_plan_is_refused(self):
        out = self._run(self._result("THIRD FLOOR DEMOLITION PLAN"))
        self.assertEqual(out["items"], [])
        self.assertTrue(any("not a plan of a floor" in str(n.get("why")) for n in out["not_checked"]), out["not_checked"])

    def test_a_partial_structural_sheet_is_refused_too(self):
        out = self._run(self._result("THIRD FLOOR PLAN", s_title="3RD FLOOR FRAMING PLAN (1 OF 2)"))
        self.assertEqual(out["items"], [])
        self.assertTrue(out["not_checked"])


class EveryPathThatPicksASheetAsksTheOneRule(unittest.TestCase):
    """A caller census: the paths that PICK an A / S / P sheet for a floor, found by what they call, must be exactly the paths that
    call the one rule (plan_sheet_kind.not_whole_why / other_purpose_why / coverage_of / plan_for), plus the two that never pick by
    title but consume rows (V.check, check_gated). A new path that picks without asking fails here, until it asks or is listed with a reason."""

    LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
    MODULES = ("plan_clash", "plan_clash_concrete", "plan_sleeves", "plan_stacks", "plan_structural", "plan_structural_concrete",
               "plan_structure_vs_arch")
    PICKS = {"floors_of", "floor_plans_by_floor", "_K_floor_plans", "pair_by_level", "pair_by_title_level"}
    RULE = {"not_whole_why", "other_purpose_why", "coverage_of", "plan_for", "_gw", "_pw", "_K_whole",
            "_may_stand"}      # (plan_structural's own name for asking it: not_whole_why, coverage_of and other_purpose_why of one plan)
    #: calls a picker's helpers make, listed with the reason they are not themselves a pick
    NOT_PATHS = {
        ("plan_clash", "gate_level"): "reads one title's level for pair_gate, which asks the rule",
        ("plan_clash", "_riser_readings"): "reads the floors of a plan that a stored row was already placed on",
        ("plan_clash_concrete", "floors_of"): "the concrete reader of a title's floors, used by gate (which asks the rule)",
        ("plan_clash_concrete", "check_concrete"): "consumes rows `gate` already held to the rule",
        ("plan_sleeves", "floors_of_title"): "reads the floor a SLEEVE sheet names; the sleeve sheet itself is held to coverage_of in read_sleeve_sheets",
        ("plan_sleeves", "a_plans_by_floor"): "wrapper of floor_plans_by_floor (candidates; the reader applies the rule)",
        ("plan_sleeves", "_K_floor_plans"): "wrapper of floor_plans_by_floor",
        ("plan_sleeves", "a_plan_picks"): "wrapper of floor_plans_by_floor",
        ("plan_stacks", "run_stacks"): "calls pair_by_title_level, which asks the rule",
        ("plan_stacks", "_own_name"): "reads one title's own floor name (GROUND FLOOR) for pair_by_title_level, which holds that plan to the rule",
        ("plan_stacks", "_no_plan"): "words of a refusal: names the plans pair_by_title_level already set aside",
        ("plan_stacks", "floor_marks"): "says which floors a pair that is already made is for",
        ("plan_structural", "title_level"): "reads one title's level",
        ("plan_structural", "title_levels"): "reads one title's levels",
        ("plan_structural", "run_track"): "calls pairing_of, whose pair_by_level asks the rule",
        ("plan_structural", "pairing_of"): "wrapper of pair_by_level (the set's own series), which asks the rule",
        ("plan_structural", "plan_series"): "counts plans; counts only those that pass the rule",
    }

    def _functions(self):
        import ast
        for m in self.MODULES:
            t = ast.parse(open(os.path.join(self.LIB, m + ".py"), encoding="utf-8").read())
            for fn in ast.walk(t):
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    calls = {getattr(n.func, "attr", getattr(n.func, "id", None)) for n in ast.walk(fn) if isinstance(n, ast.Call)}
                    yield m, fn.name, calls

    def test_every_path_that_picks_a_sheet_asks_the_rule(self):
        picked = {(m, n) for m, n, calls in self._functions() if calls & self.PICKS}
        paths = picked - set(self.NOT_PATHS)
        asks = {(m, n) for m, n, calls in self._functions() if calls & self.RULE}
        self.assertEqual(paths - asks, set(), "paths that pick a sheet by title without asking plan_sheet_kind's rule")
        self.assertEqual(paths, {("plan_clash", "pair_gate"), ("plan_clash_concrete", "gate"), ("plan_sleeves", "read_sleeve_sheets"),
                                 ("plan_stacks", "pair_by_title_level")})      # (it reads the floors itself since the title alone names them)

    def test_the_two_paths_that_consume_rows_ask_too(self):
        asks = {(m, n) for m, n, calls in self._functions() if calls & self.RULE}
        for path in (("plan_structure_vs_arch", "_check"), ("plan_structural", "pair_by_level"), ("plan_stacks", "pair_by_title_level")):
            self.assertIn(path, asks)
        self.assertIn(("plan_clash", "_check_gated_core"), asks)


class RefusalsAreRoutedByKind(unittest.TestCase):
    def test_a_cellar_pairing_refusal_on_an_ordinary_level_stays_in_not_checked(self):
        why = "P-100: 2 architectural plans titled at level CELLAR (A-100, A-100A)"
        rows = [{"record_type": "stack", "track": "t", "tag_id": "SS-1", "plumbing_sheet": "P-100", "footprint_arch": None,
                 "placement_refused": why, "status": "located"},
                {"record_type": "pipe_segments", "track": "t", "plumbing_sheet": "P-100", "segments": None, "curves": None, "placement_refused": why}]
        res = C.check_gated([], rows, [])
        self.assertEqual(sorted(n["what"] for n in res["not_checked"]), ["pipes", "stack"])
        self.assertEqual(res["skipped"], [])

    def test_a_below_slab_row_is_still_skipped_by_its_kind(self):
        rows = [{"record_type": "stack", "track": "t", "tag_id": "SS-1", "plumbing_sheet": "P-200", "footprint_arch": None, "level": "BELOW_SLAB",
                 "placement_refused": "registration not usable", "status": "located"}]
        res = C.check_gated([], rows, [])
        self.assertTrue(res["skipped"])

    def test_the_pairing_refusals_of_the_structure_step_reach_not_checked(self):
        res = C.check_gated(T.srows(), T.plumbing(), T.pages(),
                            pair_refusals=[{"track": "filed", "sheet": "S-206.00", "reason": "no architectural plan in this track is titled BULKHEAD"}])
        mine = [n for n in res["not_checked"] if "S-206.00" in str(n.get("label"))]
        self.assertTrue(mine)
        self.assertIn("BULKHEAD", mine[0]["reason"])


if __name__ == "__main__":
    unittest.main()


class LevelsAndFloorsMayBeOffset(unittest.TestCase):
    """LEVEL n and FLOOR n are different naming systems (#1141 same_floor says "unknown"): never paired by number."""
    PAGES = [{"page_id": "1", "sheet_number": "S-201.00", "sheet_title": "LEVEL 2 FRAMING PLAN"},
             {"page_id": "2", "sheet_number": "A-201.00", "sheet_title": "2ND FLOOR PLAN"}]

    def test_an_s_sheet_titled_level_2_against_an_a_sheet_titled_2nd_floor_refuses(self):
        from lib import plan_structural as ST
        got = ST.pair_by_level(self.PAGES, series="2", arch_series="2")
        self.assertEqual(got["pairs"], [])
        self.assertEqual(len(got["refused"]), 1)
        self.assertIn("levels and floors may be offset", got["refused"][0]["reason"])

    def test_the_same_family_still_pairs(self):
        from lib import plan_structural as ST
        pg = [dict(self.PAGES[0], sheet_title="LEVEL 2 FRAMING PLAN"), dict(self.PAGES[1], sheet_title="LEVEL 2 PLAN")]
        self.assertEqual(len(ST.pair_by_level(pg, series="2", arch_series="2")["pairs"]), 1)

    def test_a_stack_sheet_is_refused_the_same_way(self):
        from lib import plan_stacks as PK
        p = {"sheet_number": "P-201.00", "sheet_title": "LEVEL 2 PLUMBING PLAN", "page_id": "p"}
        a = {"sheet_number": "A-201.00", "sheet_title": "2ND FLOOR PLAN", "page_id": "a"}
        got = PK.pair_by_title_level([p], [a])
        self.assertEqual(got["pairs"], [])
        self.assertTrue(any("levels and floors may be offset" in why for _p, why in got["refused"]))
