"""A TYPICAL PLAN counts for each floor its title NAMES, and only those (operator, 2026-12-14 and 2026-12-17). One architect's plan of floors
4 to 6 carries three pipe sheets and three framing sheets, one a floor; one pipe sheet of floors 4 to 6 stands on three plans. Every step of
the reading asks plan_sheet_kind for the plan of a floor, so stacks, structure, clash, sleeves, the 3D model and the takeoff give one answer.

The sets here are invented: floors are cut at random into sheets of one or several, for each trade by itself, and what must pair is told from
that cut alone."""
import os
import random
import sys
import unittest
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

from lib import plan_clash as C  # noqa: E402
from lib import plan_column_proof as CP  # noqa: E402
from lib import plan_model3d as M  # noqa: E402
from lib import plan_sheet_kind as K  # noqa: E402
from lib import plan_sleeves as SL  # noqa: E402
from lib import plan_stacks as SK  # noqa: E402
from lib import plan_structural as ST  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402

GOOD = {"anchors": 209, "best_peak_anchors": 209, "second_peak_anchors": 80, "margin": 2.6, "corners_arch": 900, "corners_other": 800,
        "anchor_fraction": 0.26, "usable": True, "wall_share_best": 0.71, "wall_share_second": 0.22, "wall_check": True,
        "independently_confirmed": True, "rms_in": 0.1, "max_in": 0.3}


def ordinal(n):
    return f"{n}" + ("TH" if 10 <= n % 100 <= 20 else {1: "ST", 2: "ND", 3: "RD"}.get(n % 10, "TH"))


def title(floors, what, rng):
    if len(floors) == 1:
        return f"{ordinal(floors[0])} FLOOR {what} PLAN"
    a, b = ordinal(floors[0]), ordinal(floors[-1])
    listed = ", ".join(ordinal(f) for f in floors)
    return rng.choice([f"{a}-{b} FLOOR {what} PLAN", f"{a} THRU {b} FLOOR {what} PLAN", f"PROPOSED {listed} FLOOR {what} PLAN"]).replace("  ", " ")


def cut(n, rng):
    """floors 1..n on sheets of one floor, or of two to four"""
    out, f = [], 1
    while f <= n:
        k = min(rng.choice([1, 1, 1, 2, 3, 4]), n - f + 1)
        out.append(list(range(f, f + k)))
        f += k
    return out


def sheets(letter, groups, what, rng, first=100):
    return [{"sheet_number": f"{letter}-{first + i}.00", "sheet_title": title(g, what, rng), "page_id": f"{letter}{first + i}", "track": "filed",
             "floors": g} for i, g in enumerate(groups)]


def owner(f, plans):
    """the one plan of floor f, a plan of that floor alone before a typical one; None when there is none or more than one"""
    for some in ([p for p in plans if p["floors"] == [f]], [p for p in plans if len(p["floors"]) > 1 and f in p["floors"]]):
        if some:
            return some[0] if len(some) == 1 else None
    return None


def stack_pairs(P, A):
    got = SK.pair_by_title_level(P, A)
    pairs = [(p["page_id"], a["page_id"], int(lv[6:])) for p, a, _o in got["pairs"] for lv in got["floors"][(id(p), id(a))]]
    lost = [(p["page_id"], int(lv[6:])) for p, lv, _w in got["floors_refused"]]
    whole = [p["page_id"] for p, _w in got["refused"]]
    return pairs, lost, whole, got


def frame_pairs(S, A):
    got = ST.pair_by_level(S + A)
    pairs = [(p["s"]["page_id"], p["a"]["page_id"], int(lv[6:])) for p in got["pairs"] for lv in p["levels"]]
    lost = [(r["page"]["page_id"], int(lv[6:])) for r in got["refused"] for lv in r.get("levels", ())]
    whole = [r["page"]["page_id"] for r in got["refused"] if not r.get("levels")]
    return pairs, lost, whole, got


def refs(sheet, **more):
    return dict({k: sheet[k] for k in ("page_id", "sheet_number", "sheet_title")}, file_id="f", page_number=1, **more)


def box(x, y, w=12.0, h=60.0):
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def frame_rows(got):
    """one braced frame per framing sheet and floor, as plan_structural writes them"""
    return [{"record_type": "structure", "track": "filed", "element": "shear_wall", "tag": "SW 1", "label": f"{pr['s']['sheet_number']} SW 1",
             "level": lv, "s_sheet": refs(pr["s"]), "a_sheet": refs(pr["a"]), "polygon_a": box(100, 100), "placement": "placed",
             "attrs": {"typical": True} if pr["typical"] else {}, "registration": dict(GOOD)} for pr in got["pairs"] for lv in pr["levels"]]


def pipe_rows(got):
    """one run through that frame and one stack beside it per pipe sheet, as plan_stacks writes them"""
    out = []
    for p, a, _o in got["pairs"]:
        on = got["floors"][(id(p), id(a))]
        typ = [lv[6:] for lv in on] if len(on) > 1 else None
        base = {"track": "filed", "plumbing_sheet": p["sheet_number"], "plumbing_page_id": p["page_id"], "a_sheet": refs(a),
                "arch_page_id": a["page_id"], "arch_sheet": a["sheet_number"], "registration": dict(GOOD), **SK.floor_marks(on, a, typ)}
        out.append(dict(base, record_type="pipe_segments", segments=[(106.0, 90.0, 106.0, 170.0, "vent")], curves=[]))
        out.append(dict(base, record_type="stack", status="located", tag_id="V-1", tag_letter="V", tag_number="1", tag_at=[1, 1],
                        footprint_arch={"type": "circle", "x": 106.0, "y": 130.0, "r": 2.0}, at_arch=[106.0, 130.0]))
    return out


class EveryCombination(unittest.TestCase):
    """Sets where each floor is on one architect's plan and one sheet of each trade, numbered straight on."""

    def test_each_floor_of_each_sheet_meets_the_plan_that_names_it(self):
        for seed in range(300):
            rng = random.Random(seed)
            n = rng.randint(3, 14)
            A, P, S = (sheets(l, cut(n, rng), w, rng) for l, w in (("A", ""), ("P", "PLUMBING"), ("S", "FRAMING")))
            for others, pairer in ((P, stack_pairs), (S, frame_pairs)):
                want = [(o["page_id"], owner(f, A)["page_id"], f) for o in others for f in o["floors"]]
                pairs, lost, whole, _got = pairer(others, A)
                with self.subTest(seed=seed, trade=others[0]["sheet_number"][0]):
                    self.assertEqual(sorted(pairs), sorted(want))
                    self.assertEqual((lost, whole), ([], []))

    def test_the_clash_is_said_once_per_floor_that_both_trades_draw(self):
        for seed in range(80):
            rng = random.Random(1000 + seed)
            n = rng.randint(3, 10)
            A, P, S = (sheets(l, cut(n, rng), w, rng) for l, w in (("A", ""), ("P", "PLUMBING"), ("S", "FRAMING")))
            framed = [s for s in S if rng.random() < 0.8]
            piped = [p for p in P if rng.random() < 0.8]
            gs, gp = frame_pairs(framed, A)[3], stack_pairs(piped, A)[3]
            srows, prows = frame_rows(gs), pipe_rows(gp)
            res = C.check_gated(srows, prows, A + P + S)
            sf = {int(r["level"][6:]) for r in srows}
            pf = {int(lv[6:]) for p, a, _o in gp["pairs"] for lv in gp["floors"][(id(p), id(a))]}
            of = {f: next(p["sheet_number"] for p in P if f in p["floors"]) for f in range(1, n + 1)}
            runs = [f for f in res["flags"] if f["kind"] == C.KIND_PIPE]
            stacks = [f for f in res["flags"] if f["kind"] == C.KIND_STACK]
            with self.subTest(seed=seed):
                self.assertEqual(sorted((int(f["level"][6:]), f["plumbing"]["sheet_number"]) for f in runs), sorted((f, of[f]) for f in sf & pf))
                self.assertEqual(sorted((int(f["level"][6:]), f["plumbing"]["sheet_number"]) for f in stacks), sorted((f, of[f]) for f in sf & pf))
                ids = [f["flag_id"] for f in res["flags"]]
                self.assertEqual(len(ids), len(set(ids)))
                self.assertEqual(res["inconsistencies"], [])
                # what only one trade draws is said to be unchecked, on its own floor
                said = {(nc["what"], int(nc["level"][6:])) for nc in res["not_checked"] if str(nc.get("level")).startswith("FLOOR_")}
                self.assertTrue({("frame", f) for f in sf - pf} <= said, (sf - pf, said))
                for f in sf & pf:
                    self.assertNotIn(("frame", f), said)
                for f in res["flags"]:
                    a = next(x for x in A if x["page_id"] == f["a_sheet"]["page_id"])
                    self.assertEqual("typical plan of floors" in C.describe(f)["where"], len(a["floors"]) > 1)


class SetsThatDisagree(unittest.TestCase):
    """Extra plans, missing plans and plans that name no floor, thrown in: no pair is ever made with a plan that is not the floor's own, and
    every floor a sheet names is either paired once or refused by name."""

    def test_no_wrong_floor_and_no_silent_floor(self):
        for seed in range(400):
            rng = random.Random(5000 + seed)
            n = rng.randint(4, 12)
            A, P, S = (sheets(l, cut(n, rng), w, rng) for l, w in (("A", ""), ("P", "PLUMBING"), ("S", "FRAMING")))
            for some, what, letter in ((A, "", "A"), (P, "PLUMBING", "P"), (S, "FRAMING", "S")):
                roll = rng.random()
                if roll < 0.35:                                                 # a second sheet for floors that have one
                    f = rng.randint(1, n - 1)
                    g = rng.choice([[f], [f, f + 1]])
                    some.append(dict(sheets(letter, [g], what, rng, first=100 + len(some))[0]))
                elif roll < 0.55 and len(some) > 2:
                    some.pop(rng.randrange(len(some)))
                elif roll < 0.65:
                    some.append({"sheet_number": f"{letter}-{100 + len(some)}.00", "sheet_title": f"TYPICAL FLOOR {what} PLAN".replace("  ", " "),
                                 "page_id": f"{letter}typ", "track": "filed", "floors": []})
            for others, pairer in ((P, stack_pairs), (S, frame_pairs)):
                pairs, lost, whole, _got = pairer(others, A)
                with self.subTest(seed=seed, trade=others[0]["sheet_number"][0]):
                    for o, a, f in pairs:
                        self.assertEqual(owner(f, A)["page_id"], a)
                        mine = [x for x in others if f in x["floors"]]
                        self.assertTrue(len(mine) == 1 or next(x for x in mine if x["page_id"] == o)["floors"] == [f])
                    self.assertEqual([k for k, v in Counter((o, f) for o, _a, f in pairs).items() if v > 1], [])
                    for o in others:
                        for f in o["floors"]:
                            here = [1 for x, _a, g in pairs if (x, g) == (o["page_id"], f)]
                            self.assertNotEqual(bool(here), (o["page_id"], f) in lost or o["page_id"] in whole, (o, f, lost, whole))


A4, A5, A9 = ({"sheet_number": s, "sheet_title": t, "page_id": s, "track": "filed"} for s, t in (
    ("A-104.00", "4TH-6TH FLOOR PLAN"), ("A-105.00", "5TH FLOOR PLAN"), ("A-107.00", "5TH THRU 7TH FLOOR PLAN")))


def page(num, t):
    return {"sheet_number": num, "sheet_title": t, "page_id": num, "track": "filed"}


class TheOneAnswer(unittest.TestCase):
    def test_a_plan_of_one_floor_wins_over_a_typical_one(self):
        self.assertEqual(K.plans_naming("FLOOR_5", [A4, A5]), [A5])
        self.assertEqual(K.plans_naming("FLOOR_6", [A4, A5]), [A4])

    def test_two_typical_plans_of_one_floor_are_refused_by_name(self):
        P = [page("P-104.00", "4TH FLOOR PLUMBING PLAN"), page("P-105.00", "5TH FLOOR PLUMBING PLAN"), page("P-106.00", "6TH FLOOR PLUMBING PLAN")]
        got = SK.pair_by_title_level(P, [A4, A9])
        why = {p["sheet_number"]: w for p, w in got["refused"]}
        for w in (why["P-105.00"], why["P-106.00"]):
            self.assertIn("A-104.00 (typical plan of floors 4 to 6), A-107.00 (typical plan of floors 5 to 7)", w)
            self.assertIn("none is picked", w)
        S = [page("S-104.00", "4TH FLOOR FRAMING PLAN"), page("S-105.00", "5TH FLOOR FRAMING PLAN")]
        why = {r["page"]["sheet_number"]: r["reason"] for r in ST.pair_by_level(S + [A4, A9])["refused"]}
        self.assertIn("2 plans name floor 5", why["S-105.00"])

    def test_a_range_no_title_states_is_never_assumed(self):
        P = [page("P-104.00", "4TH FLOOR PLUMBING PLAN"), page("P-105.00", "5TH FLOOR PLUMBING PLAN")]
        for t in ("TYPICAL FLOOR PLAN", "TYPICAL UPPER FLOOR PLAN"):
            got = SK.pair_by_title_level(P, [page("A-104.00", t)])
            self.assertEqual(got["pairs"], [])
            self.assertEqual(len(got["refused"]), 2)

    def test_the_series_offset_counts_the_floors_a_sheet_saves_on_either_side(self):
        A = [page("A-101.00", "1ST FLOOR PLAN"), page("A-102.00", "2ND FLOOR PLAN"), page("A-103.00", "3RD FLOOR PLAN")]
        P = [page("P-101.00", "1ST-3RD FLOOR PLUMBING PLAN"), page("P-102.00", "4TH FLOOR PLUMBING PLAN")]
        got = SK.pair_by_title_level(P, A + [page("A-104.00", "4TH FLOOR PLAN")])
        self.assertEqual(len(got["pairs"]), 4)
        self.assertEqual(got["refused"], [])

    def test_subject_reads_past_the_floors(self):
        self.assertEqual({K.subject(t) for t in ("4TH-6TH FLOOR SANITARY PLAN", "5TH FLOOR SANITARY PLAN", "SANITARY PLAN - TYPICAL FLOOR (4TH, 5TH)",
                                                 "FIFTH FLOOR SANITARY PLAN")}, {"SANITARY"})


class EachFloorIsItsOwn(unittest.TestCase):
    """Three pipe sheets and three framing sheets on one plan of floors 4 to 6."""

    def setUp(self):
        self.A = [page("A-103.00", "3RD FLOOR PLAN"), dict(A4)]
        self.P = [page(f"P-10{f}.00", f"{ordinal(f)} FLOOR PLUMBING PLAN") for f in (3, 4, 5, 6)]
        self.S = [page(f"S-10{f}.00", f"{ordinal(f)} FLOOR FRAMING PLAN") for f in (3, 4, 5, 6)]
        self.gp, self.gs = SK.pair_by_title_level(self.P, self.A), ST.pair_by_level(self.S + self.A)

    def clash(self, srows, prows):
        return C.check_gated(srows, prows, self.A + self.P + self.S)

    def test_the_pipes_of_floor_5_meet_the_frames_of_floor_5_only(self):
        prows = [r for r in pipe_rows(self.gp) if r["plumbing_sheet"] == "P-105.00"]
        res = self.clash(frame_rows(self.gs), prows)
        self.assertEqual({f["level"] for f in res["flags"]}, {"FLOOR_5"})
        self.assertEqual({f["frame"]["s_sheet"]["sheet_number"] for f in res["flags"]}, {"S-105.00"})
        self.assertIn("floor 5, typical plan of floors 4 to 6", C.item_view(res["flags"][0])["where"])
        why = [n["reason"] for n in res["not_checked"] if n["level"] == "FLOOR_4"]
        self.assertEqual(why, ["no plumbing sheet is placed for floor 4 on this architectural plan"])

    def test_a_row_that_says_another_floor_is_held_back(self):
        prows = pipe_rows(self.gp)
        bad = [dict(r, floors=["FLOOR_4"]) if r["plumbing_sheet"] == "P-105.00" else r for r in prows]
        res = self.clash(frame_rows(self.gs), bad)
        self.assertNotIn("P-105.00", {f["plumbing"]["sheet_number"] for f in res["flags"]})
        self.assertTrue([n for n in res["not_checked"] if n.get("plumbing_sheet") == "P-105.00" and "floor_4" in n["reason"]])

    def test_a_stored_pair_on_a_typical_plan_is_refused_once_the_floor_has_a_plan_of_its_own(self):
        res = C.check_gated(frame_rows(self.gs), pipe_rows(self.gp), self.A + [A5] + self.P + self.S)
        self.assertNotIn("FLOOR_5", {f["level"] for f in res["flags"]})
        self.assertTrue([n for n in res["not_checked"] if "floor 5 has a plan of its own (A-105.00)" in n["reason"]])

    def test_a_floor_of_a_typical_pipe_sheet_with_no_plan_is_said_to_be_unchecked(self):
        got = SK.pair_by_title_level([page("P-104.00", "4TH-7TH FLOOR PLUMBING PLAN")], self.A)
        (p, lv, why), = got["floors_refused"]
        self.assertEqual(lv, "FLOOR_7")
        row = dict(SK.sheet_row("filed", p, "floor_not_placed", why), floors=[lv])
        said = [n for n in C.check_gated([], [row], self.A)["not_checked"]]
        self.assertEqual([(n["level"], n["plumbing_sheet"]) for n in said], [("FLOOR_7", "P-104.00")])
        self.assertIn("no architectural plan that could be used is titled for floor 7", said[0]["reason"])       # the words the joined tree shows a person

    def test_the_position_of_a_stack_is_compared_across_floors_and_not_with_itself(self):
        # one pipe sheet of floors 4 to 6 laid on three plans is one drawing: it cannot outvote the two other sheets
        def st(sheet, x, a, floors):
            return {"record_type": "stack", "track": "filed", "plumbing_sheet": sheet, "tag_id": "V-1", "arch_page_id": a, "floors": floors,
                    "footprint_arch": {"x": x, "y": 0.0, "r": 2.0}}
        rows = [st("P-104.00", 0.0, a, [f]) for a, f in (("a4", "FLOOR_4"), ("a5", "FLOOR_5"), ("a6", "FLOOR_6"))]
        self.assertEqual(C.stack_inconsistencies(rows + [st("P-107.00", 90.0, "a7", ["FLOOR_7"])]), {})

    def test_a_riser_one_sheet_draws_at_two_places_steps_and_is_no_drafting_error(self):
        # the more floors are placed, the more votes: floors 1 and 2 of a riser that steps at floor 3 were outvoted by the floors above it
        def st(n, x):
            return {"record_type": "stack", "track": "filed", "plumbing_sheet": f"P-20{n}.00", "tag_id": "ST-3", "arch_page_id": f"a{n}",
                    "footprint_arch": {"x": x, "y": 0.0, "r": 2.0}}
        apart = [st(1, 0.0), st(2, 0.0)] + [st(n, 400.0) for n in (4, 5, 6, 7)]
        self.assertEqual(C.stack_inconsistencies(apart), {})
        self.assertEqual({k[1] for k in C.riser_places(apart)[1]}, {f"P-20{n}.00" for n in (1, 2, 4, 5, 6, 7)})
        self.assertEqual(C.stack_inconsistencies(apart + [st(3, 0.0), st(3, 400.0)]), {})

    def test_concrete_members_of_floor_5_meet_the_risers_and_sleeves_of_floor_5(self):
        srows = [dict(r, element="column", tag=None, polygon_a=box(100, 120, 20, 20), attrs={"material": "concrete", "drawn_as": "at_level"})
                 for r in frame_rows(self.gs)]
        prows = [r for r in pipe_rows(self.gp) if r["plumbing_sheet"] in ("P-104.00", "P-105.00")]
        res = C.check_gated(srows, prows, self.A + self.P + self.S, scales={"A-104.00": 1.0, "A-103.00": 1.0})
        ups = [f for f in res["flags"] if f.get("source") == "riser"]
        self.assertEqual(sorted((f["level"], f["plumbing"]["sheet_number"], f["frame"]["s_sheet"]["sheet_number"]) for f in ups),
                         [("FLOOR_4", "P-104.00", "S-104.00"), ("FLOOR_5", "P-105.00", "S-105.00")])
        self.assertTrue(all("typical plan of floors 4 to 6" in C.describe(f)["where"] and not f["typical_floors"] for f in ups))
        self.assertEqual(len({f["flag_id"] for f in res["flags"]}), len(res["flags"]))
        six = next(c for c in res["coverage"] if c["level"] == "FLOOR_6")
        self.assertTrue(any("no design riser is placed on this plan for floor 6" in x for x in six["not_checked"]))

    def test_the_model_stands_a_stack_on_its_own_floor(self):
        rows = [r for r in pipe_rows(self.gp) if r["record_type"] == "stack"]
        self.assertEqual([M._levels_of(r) for r in rows], [["FLOOR_3"], ["FLOOR_4"], ["FLOOR_5"], ["FLOOR_6"]])
        # whichever floor's row is read first, the plan is one page at its lowest floor
        self.assertEqual({p["level"] for p in M.level_pages(list(reversed(rows))).values()}, {"FLOOR_3", "FLOOR_4"})

    def test_the_takeoff_counts_a_stack_on_its_own_floor_and_a_typical_sheet_on_each(self):
        rows = [r for r in pipe_rows(self.gp) if r["record_type"] == "stack"]
        for r in rows:
            r.update(tag_read={"votes": 3, "of": 3}, registration=dict(GOOD), findings=[], tag_system="vent")
        ok = TT.tag_vote_ok
        TT.tag_vote_ok = lambda _r: (True, "")
        try:
            got = TT.stack_lines(rows, {})
            self.assertEqual([l.level for l in got.lines], ["3RD FLOOR PLAN", "4TH FLOOR", "5TH FLOOR", "6TH FLOOR"], got.refused)
            typical = SK.pair_by_title_level([page("P-104.00", "4TH-6TH FLOOR PLUMBING PLAN")], self.A)
            one = [dict(rows[0], **{k: r[k] for k in ("plumbing_sheet", "plumbing_page_id", "a_sheet", "arch_sheet", "arch_page_id", "floors")})
                   for r in pipe_rows(typical) if r["record_type"] == "stack"]
            total = [t for t in TT.stack_lines(one, {}).totals if t.basis == "Floor locations"]
            self.assertEqual([t.qty for t in total], [3.0])
        finally:
            TT.tag_vote_ok = ok

    def test_a_column_three_framing_sheets_draw_on_one_plan_is_one_column(self):
        rows = [dict(r, element="column", tag=None, polygon_a=box(100 + d, 120, 20, 20), attrs={"drawn_as": "at_level"})
                for r, d in zip([r for r in frame_rows(self.gs) if r["a_sheet"]["page_id"] == "A-104.00"], (0.0, 0.4, 0.8))]
        self.assertEqual(len(rows), 3)
        self.assertEqual([len(p["columns"]) for p in CP.structure_by_page(rows).values()], [1])
        rows[2]["polygon_a"] = box(100, 120, 20, 30)                      # another size on floor 6 is another column to look at
        self.assertEqual([len(p["columns"]) for p in CP.structure_by_page(rows).values()], [2])


class SleeveSheets(unittest.TestCase):
    def plans(self, floors, arch):
        sheets_ = []
        got = SL._plans_for({"page_id": "sl"}, "filed", floors, SL.a_plans_by_floor(arch), sheets_)
        return [(a["sheet_number"], on) for a, on in got], [(r["floor"], r["reason"]) for r in sheets_]

    def test_the_sleeves_of_floor_5_stand_on_the_typical_plan_unless_the_floor_has_its_own(self):
        self.assertEqual(self.plans(["5"], [A4]), ([("A-104.00", ["5"])], []))
        self.assertEqual(self.plans(["5"], [A4, A5]), ([("A-105.00", ["5"])], []))
        self.assertEqual(self.plans(["4", "5", "6"], [A4, A5]), ([("A-104.00", ["4", "6"]), ("A-105.00", ["5"])], []))
        got, no = self.plans(["5", "7"], [A4, A9])
        self.assertEqual(got, [("A-107.00", ["7"])])
        self.assertEqual([f for f, _w in no], ["5"])
        self.assertIn("A-104.00, A-107.00", no[0][1])

    def test_a_partial_plan_never_takes_a_floor_from_the_whole_one(self):
        part = page("A-105.01", "PARTIAL 5TH FLOOR PLAN")
        self.assertEqual(self.plans(["5"], [A4, part])[0], [("A-104.00", ["5"])])


if __name__ == "__main__":
    unittest.main()
