"""A PIPE THAT RUNS SIDEWAYS HAS THE SIZE OF THE RISERS IT RUNS BETWEEN, and a drain the slope of that size - where both ends say one size for one system, and never
otherwise. A SLAB IS OPEN where its own plan and the plan of the floor under it both draw the same elevator, chute or stair. A line of a note is no duct.
Made-up rows on a made-up building."""
import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tests import test_plan_model3d as T  # noqa: E402
from tests.test_model3d_shows_the_trades_and_the_structure import M, build, lines, of, pipes, points  # noqa: E402
try:
    from lib import plan_shafts as SH  # noqa: E402
except ImportError:                             # the code before shafts were read
    SH = None


def riser(n, x, y, tag, size, system="sanitary", way="UP&DN"):
    says = {"tag_system": system, "pipe_systems": [system], "tag_id": tag, "note_lines": [f"{size} {way}"] if size else []}
    return dict(T.stack(n, "FLOOR_1", x, y), **says)


def run_of(segs, *risers, system="sanitary"):
    m = build([pipes("FLOOR_1", [[*s, system] for s in segs], sheet="P-A-1"), *risers])
    e, = of(m, "pipe run")
    return e


class ASizeFromBothEnds(unittest.TestCase):
    LINE = [[300, 600, 660, 600]]

    def test_the_words_are_the_same_whatever_order_the_server_holds_them_in(self):
        """Words that change from one server to the next make another file of the same rows."""
        import os
        import subprocess
        import sys
        code = ("from lib import plan_model3d_systems as L; r = [{'size': s, 'tag': 'V-1', 'system': 'vent'} for s in ('2\\x22', '3\\x22', '4\\x22', '1-1/4\\x22')]; "
                "print(L.size_of_run('vent', r, None)[1])")
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        said = {subprocess.run([sys.executable, "-c", code], cwd=root, env={**os.environ, "PYTHONHASHSEED": str(n)}, capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL).stdout
                for n in range(4)}
        self.assertEqual(len(said), 1, said)

    def test_two_risers_of_one_size_give_it_and_the_slope_of_it(self):
        e = run_of(self.LINE, riser(2, 300, 600, "S-14", '4"', way="UP"), riser(3, 660, 600, "S-16", '4"', way="DN"))
        self.assertEqual((e["size"], e["size_said"], e["size_note"]), ('4"', True, "Size 4 in, from its risers S-14 and S-16."))
        self.assertAlmostEqual(e["pitch"]["in_per_ft"], 1 / 8)
        self.assertAlmostEqual(run_of(self.LINE, riser(2, 300, 600, "S-14", '2"', way="UP"), riser(3, 660, 600, "S-16", '2"', way="DN"))["pitch"]["in_per_ft"], 1 / 4)

    def test_a_riser_of_the_same_size_on_the_way_changes_nothing_and_one_of_another_size_ends_it(self):
        ends = riser(2, 300, 600, "S-14", '4"'), riser(3, 660, 600, "S-16", '4"')
        self.assertEqual(run_of(self.LINE, *ends, riser(4, 480, 600, "S-15", '4"'))["size"], '4"')
        self.assertIsNone(run_of(self.LINE, *ends, riser(4, 480, 600, "S-15", '3"')).get("size"))

    def test_ends_that_differ_one_end_alone_and_a_branch_give_no_size(self):
        differ = run_of(self.LINE, riser(2, 300, 600, "S-14", '4"', way="UP"), riser(3, 660, 600, "S-16", '3"', way="DN"))
        self.assertEqual((differ.get("size"), differ["size_said"]), (None, False))
        self.assertEqual(differ["size_note"], "No size is printed for this pipe. 4 in at riser S-14; 3 in at riser S-16.")
        self.assertAlmostEqual(differ["pitch"]["in_per_ft"], 1 / 4)
        one = run_of(self.LINE, riser(2, 300, 600, "S-14", '4"'))
        self.assertEqual((one.get("size"), one["size_note"]), (None, "No size is printed for this pipe. 4 in at riser S-14."))
        branch = run_of(self.LINE + [[480, 600, 480, 690]], riser(2, 300, 600, "S-14", '4"'), riser(3, 660, 600, "S-16", '4"'))
        self.assertIsNone(branch.get("size"))

    def test_a_riser_with_no_size_or_of_another_system_gives_none(self):
        self.assertIsNone(run_of(self.LINE, riser(2, 300, 600, "S-14", '4"'), riser(3, 660, 600, "S-16", None)).get("size"))
        self.assertIsNone(run_of(self.LINE, riser(2, 300, 600, "S-14", '4"'), riser(3, 660, 600, "V-2", '4"', system="vent")).get("size"))
        self.assertIsNone(run_of(self.LINE).get("size_note"))


class OnePipeIsOnePart(unittest.TestCase):
    def test_a_sheet_of_three_floors_gives_one_pipe_to_each(self):
        k = dict(T.stack(7, "FLOOR_1", 700, 400), floors=["FLOOR_1", "FLOOR_2"], plumbing_sheet="P-7", a_sheet={"page_id": "p1", "sheet_number": "A-1", "sheet_title": "TYPICAL 1ST, 2ND FLOOR PLAN"},
                 typical_levels=["1", "2"])
        got = [e for e in of(build([k]), "plumbing stack") if "k7" in e["id"]]
        self.assertEqual(sorted(e["level"] for e in got), ["FLOOR_1", "FLOOR_2"])
        self.assertEqual(len({e["id"] for e in got}), 2)
        self.assertTrue(all(e["id"].count("@") == 1 for e in got))

    def test_a_circle_read_twice_is_one_and_two_that_stand_apart_or_differ_are_two(self):
        n = lambda *r: len(of(build(r), "plumbing stack")) - len(of(build(), "plumbing stack"))          # noqa: E731
        self.assertEqual(n(riser(2, 300, 600, "S-14", '4"'), riser(3, 300.4, 600, "S-14", '4"')), 1)
        self.assertEqual(n(riser(2, 300, 600, "S-14", '4"'), riser(3, 306, 600, "S-14", '4"')), 2)
        unsure = dict(riser(2, 300, 600, "S-14", '4"', system="vent"), pipe_systems=["sanitary"])          # its note and its layer do not agree
        for pair in ((unsure, riser(3, 300, 600, "S-14", '4"')), (riser(3, 300, 600, "S-14", '4"'), unsure)):
            got, = [e for e in of(build(pair), "plumbing stack") if e["id"].split(":")[1][:2] in ("k2", "k3")]
            self.assertEqual((got["system"], got["size"], got.get("system_note")), ("sanitary", '4"', None))
        self.assertEqual(n(riser(2, 300, 600, "S-14", '4"'), riser(3, 300, 600, "V-14", '4"', system="vent")), 2)


class APlaceWhereTheCeilingComesDown(unittest.TestCase):
    A, B = {"pts": [[300, 300], [300, 660]], "size": '5"', "width_pt": 7.5, "system": "exhaust air"}, {"pts": [[200, 480], [400, 480]], "size": '5"', "width_pt": 7.5, "system": "exhaust air"}

    def places(self, *some, **k):
        return build(line_rows=[lines("FLOOR_1", "mechanical", some, **k)])["ceiling"]

    def test_of_a_sheet_for_two_floors_is_said_once_with_both(self):
        c, = self.places(self.A, self.B, levels=["FLOOR_1", "FLOOR_2"])
        self.assertEqual((c["level"], c["levels"], len(c["ids"])), ("FLOOR_1", ["FLOOR_1", "FLOOR_2"], 4))

    def test_a_duct_that_ends_on_another_joins_it_and_costs_no_height(self):
        self.assertEqual(len(self.places(self.A, self.B)), 1)
        for x in (296.5, 300.0, 303.5):                                            # short of its middle, on it and a little past it
            self.assertEqual(self.places(self.A, dict(self.B, pts=[[200, 480], [x, 480]])), [])


class WhatASheetDrawsBesideThePlan(unittest.TestCase):
    LINE = {"pts": [[300, 300], [300, 660]], "system": "exhaust air", "width_pt": 13.5}
    NOTE = "2 ducts are drawn on this plan with a note for floor 4, which this plan does not name: shown on the floor it is drawn on"

    def test_is_counted_on_the_list_and_so_is_a_duct_noted_for_another_floor(self):
        m = build(line_rows=[lines("FLOOR_1", "mechanical", [self.LINE], sheet="M-1", beyond=3, notes=[self.NOTE, "3 lines on this sheet stand outside this plan and are not drawn"]),
                             lines("FLOOR_2", "mechanical", [], sheet="M-2", rid="l2", beyond=1, why="no duct on this sheet could be proven"),
                             lines("FLOOR_3", "mechanical", [], sheet="M-3", rid="l3", beyond=9, why="none of its lines is drawn on this floor's plan")])
        t, = M.summary({"filed": m}, "p")["tracks"]
        said = {n["what"]: n["why"] for n in t["not_drawn"] if n["kind"] == "duct run"}
        self.assertEqual(said["Some ducts on floors 1 and 2"], "these lines stand outside the plan of the floor on their sheet: 3 on M-1 and 1 on M-2")
        self.assertEqual(said["Ducts on the 4th floor that a note on M-1 speaks of"], "the plan they are drawn on does not name that floor, so they are shown on the floor of that plan")

    def test_a_sheet_with_nothing_beside_the_plan_says_nothing(self):
        m = build(line_rows=[lines("FLOOR_1", "mechanical", [self.LINE], sheet="M-1", beyond=0, notes=[])])
        self.assertFalse([n for n in m["not_drawn"] if "outside" in n["why"] or "note" in n["what"]])

    def test_a_note_nobody_here_knows_is_not_left_out(self):
        m = build(line_rows=[lines("FLOOR_1", "mechanical", [self.LINE], sheet="M-1", notes=["the zork is frobnicated"])])
        self.assertTrue([n for n in m["not_drawn"] if n["what"] == "Some ducts of M-1"])


class APlanThatIsNotTheNewWork(unittest.TestCase):
    LINE, ACROSS = {"pts": [[300, 300], [300, 660]], "system": "exhaust air", "width_pt": 13.5}, {"pts": [[200, 480], [400, 480]], "system": "exhaust air", "width_pt": 9.0}
    WORK = "M-2 is titled as an alternate plan: it may not show what will be built."

    def test_says_so_and_is_not_said_to_be_of_an_earlier_plan(self):
        m = build(line_rows=[lines("FLOOR_1", "mechanical", [self.LINE], sheet="M-1", rid="one"), lines("FLOOR_1", "mechanical", [self.ACROSS], sheet="M-2", rid="two", work_said=self.WORK)])
        self.assertEqual(sorted(e.get("place_note", "") for e in of(m, "duct run")), ["", self.WORK])
        self.assertFalse([n for n in m["not_drawn"] if "earlier plan" in n["why"]])
        self.assertIn(f"Ducts on the 1st floor are drawn from M-2. {self.WORK}", m["typical"])
        self.assertEqual([u["said"] for u in m["not_crossed"]], ["Crossings with the lines of M-2 were not worked out on the 1st floor: what is drawn there may not be what will be built."])
        self.assertEqual(m["ceiling"], [])


class ASheetThatMayBeOfAnEarlierPlan(unittest.TestCase):
    LINE, ACROSS = {"pts": [[300, 300], [300, 660]], "system": "exhaust air", "width_pt": 13.5}, {"pts": [[200, 480], [400, 480]], "system": "exhaust air", "width_pt": 9.0}

    def two(self, confirmed, **more):
        rows = [lines("FLOOR_1", "mechanical", [self.LINE], sheet="M-1", rid="one"), lines("FLOOR_1", "mechanical", [self.ACROSS], sheet="M-2", rid="two")]
        rows[1]["registration"] = dict(rows[1]["registration"], independently_confirmed=confirmed, **more)
        return build(line_rows=rows)

    def test_is_drawn_and_every_line_says_so_and_it_makes_no_place_of_the_ceiling(self):
        sure, m = self.two(True), self.two(False, confirmation="only 36% of the parts agree")
        self.assertEqual((len(sure["ceiling"]), len(m["ceiling"])), (1, 0))
        by = {e["id"].split("/")[0]: e for e in of(m, "duct run")}
        self.assertEqual(len(by), 2)
        self.assertEqual(sorted(e.get("place_note", "") for e in by.values()), ["", "This sheet may be drawn over an earlier plan; its place is not confirmed."])
        n, = [n for n in m["not_drawn"] if "earlier plan" in n["why"]]
        self.assertEqual((n["what"], n["levels"]), ("Ducts at a confirmed place on the 1st floor", ["FLOOR_1"]))
        self.assertTrue(n["why"].startswith("M-2 may be drawn over an earlier plan, and its place is not confirmed."))
        self.assertFalse([n for n in sure["not_drawn"] if "earlier plan" in n["why"]])

    def test_one_that_is_laid_badly_is_still_not_drawn(self):
        m = self.two(False, usable=False, refused="no place")
        self.assertEqual(len(of(m, "duct run")), 1)

    def test_a_duct_without_a_printed_size_is_as_wide_as_the_sheet_draws_it_and_says_so(self):
        m = self.two(True)
        self.assertEqual({e["size_note"] for e in of(m, "duct run")}, {"No size printed; drawn as wide as on the sheet."})
        c, = m["ceiling"]
        self.assertIn("drawn as wide as on the sheet, 9 in", c["said"])
        self.assertIn("drawn as wide as on the sheet, 6 in", c["said"])


class TheLineOfANote(unittest.TestCase):
    def ducts(self, *some):
        m = build(line_rows=[lines("FLOOR_1", "mechanical", some)])
        return sorted(e["feet"] for e in of(m, "duct run")), m

    def test_a_single_line_along_the_inside_of_a_duct_is_no_second_duct(self):
        wide = {"pts": [[300, 300], [300, 660]], "size": '12"', "width_pt": 18.0, "system": "exhaust air"}
        note = {"pts": [[200, 280], [303, 280], [299, 500]], "size": "10x8", "system": "exhaust air"}
        got, m = self.ducts(wide, note)
        self.assertEqual(got, [20.0])
        self.assertTrue(any("the line of a note" in i["why"] for i in m["refused_detail"]))
        for row in m["run_feet"]:
            self.assertAlmostEqual(row["feet"], row["drawn"] + sum(row["left_out"].values()), places=6)

    def test_a_branch_that_ends_in_a_duct_and_one_that_crosses_it_stay(self):
        wide = {"pts": [[300, 300], [300, 660]], "size": '12"', "width_pt": 18.0, "system": "exhaust air"}
        self.assertEqual(len(self.ducts(wide, {"pts": [[200, 400], [300, 400]], "system": "exhaust air"}, {"pts": [[250, 500], [400, 500]], "system": "supply air"})[0]), 3)


#: a hoistway of 18 x 9 ft with two elevators and two doors in its upper wall, and a chute of 2.5 ft beside it
HOIST = [(200, 200, 230, 212), (290, 200, 400, 212), (460, 200, 548, 212), (188, 200, 200, 386), (548, 200, 560, 386), (188, 374, 560, 386)]
SMALL = [(560, 300, 570, 308), (590, 300, 620, 308), (605, 300, 617, 360), (560, 353, 617, 365)]


def word(text, x, y):
    return (text, x - 20, y - 5, x + 20, y + 5)


class AShaftOnItsPlan(unittest.TestCase):
    def test_is_the_box_the_walls_close_round_its_name(self):
        got = SH.shafts([word("ELEVATOR", 290, 300), word("#1", 320, 300), word("ELEVATOR", 460, 280), word("CHUTE", 582, 330)], HOIST + SMALL, 18.0)
        self.assertEqual([(g["what"], g["box"]) for g in got], [("elevator", [200, 212, 548, 374]), ("trash chute", [560, 308, 605, 353])])

    def test_no_wall_on_one_side_a_wall_through_it_or_no_name_is_none(self):
        for n in (3, 4, 5):
            self.assertEqual(SH.shafts([word("ELEVATOR", 290, 300)], [w for i, w in enumerate(HOIST) if i != n], 18.0), [])
        self.assertEqual(SH.shafts([word("STORAGE", 290, 300)], HOIST, 18.0), [])

    def test_a_lobby_or_a_machine_room_is_none(self):
        for other in ("LOBBY", "MACHINE", "ROOM"):
            self.assertEqual(SH.shafts([word("ELEVATOR", 290, 300), word(other, 290, 312)], HOIST, 18.0), [])

    def test_whatever_way_the_plan_is_turned_and_drawn(self):
        """Any size of shaft, any place of its name, any wall thickness, turned by quarters: the box is the ground between the walls."""
        rng = np.random.default_rng(7)
        for _ in range(200):
            ppf = float(rng.choice([9.0, 13.5, 18.0]))
            w, h, t = rng.uniform(5, 18) * ppf, rng.uniform(5, 10) * ppf, rng.uniform(0.35, 1.2) * ppf
            gap = min(5.0, rng.uniform(0.3, 0.55) * w / ppf) * ppf
            at = rng.uniform(0.1, 0.9) * (w - gap)
            walls = [(-t, -t, at, 0), (at + gap, -t, w + t, 0), (-t, 0, 0, h), (w, 0, w + t, h), (-t, h, w + t, h + t)]
            walls += [(w + t + 3 * ppf, -40 * ppf, w + 2 * t + 3 * ppf, 40 * ppf), (-30 * ppf, -9 * ppf, 40 * ppf, -9 * ppf + t)]
            x, y, box = rng.uniform(0.1, 0.9) * w, rng.uniform(0.1, 0.9) * h, (0.0, 0.0, w, h)
            for _q in range(int(rng.integers(0, 4))):
                x, y = -y, x
                walls, box = [(-d, a, -b, c) for a, b, c, d in walls], (-box[3], box[0], -box[1], box[2])
            got = SH.closed_box(SH.ELEVATOR, x, y, walls, ppf)
            self.assertIsNotNone(got)
            self.assertLess(max(abs(p - q) for p, q in zip(got, box)), 1e-6)


class TheReadingKeepsThem(unittest.TestCase):
    def test_with_the_doors_of_the_plan(self):
        from types import SimpleNamespace as N
        walls = [dict(T.wall(i, "FLOOR_1", w, "filed"), file_id="f", page_number=1, file_name="AR.pdf") for i, w in enumerate(HOIST)]
        page = N(directed_word_boxes=[(*word("ELEVATOR", 290, 300), 1.0, 0.0)], drawings=[], close=lambda: None)
        row, = [r for r in M.door_rows(walls, lambda _p: page, project_id="p", company_id=None) if r["record_type"] == M.RECORD_DOORS]
        self.assertIsNone(row["refused"])
        self.assertEqual(row["shafts"], [{"what": "elevator", "box": [200, 212, 548, 374]}])


class ASlabIsOpenAtAShaft(unittest.TestCase):
    BOX = [600, 300, 780, 480]                  # 10 x 10 ft

    def doors(self, level, shafts):
        pid, sn, title = T.PAGES[level]
        return {"_id": "d" + level, "record_type": M.RECORD_DOORS, "track": "filed", "page_id": pid, "sheet_number": sn, "sheet_title": title, "level": level, "pt_per_ft": 18.0,
                "doors": [], "openings": [], "windows": [], "columns": [], "apartments": [], "leaf_panels": [], "refused": None, "shafts": shafts}

    def slab(self, m, level):
        e = next(e for e in of(m, "floor slab") if e["level"] == level)
        pos, _n, idx = points(m, e)
        t = pos[np.array(idx).reshape(-1, 3)]
        t = t[(t[..., 1] > pos[:, 1].max() - 1e-4).all(1)]
        return float(np.abs(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 1]).sum() / 2), e["height_said"]

    def floors(self, one, two):
        """The second floor's sheet lies (18, -9) points off the first floor's."""
        at = lambda b, dx, dy: [{"what": "elevator", "box": [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]}] if b else []          # noqa: E731
        return build(door_rows=[self.doors("FLOOR_1", at(one, 0, 0)), self.doors("FLOOR_2", at(two, 18, -9))])

    def test_only_where_both_floors_draw_it(self):
        whole, _ = self.slab(self.floors(None, None), "FLOOR_2")
        cut, words = self.slab(self.floors(self.BOX, self.BOX), "FLOOR_2")
        self.assertAlmostEqual(whole - cut, 100.0, places=1)
        self.assertIn("Cut out: 1 elevator shaft.", words)
        for one, two in ((self.BOX, None), (None, self.BOX), (self.BOX, [900, 300, 1080, 480])):
            self.assertAlmostEqual(self.slab(self.floors(one, two), "FLOOR_2")[0], whole, places=1)
        self.assertAlmostEqual(self.slab(self.floors(self.BOX, self.BOX), "FLOOR_1")[0], self.slab(self.floors(None, None), "FLOOR_1")[0], places=1)      # its pit is no opening

    def test_what_the_framing_plan_cuts_out_is_not_told_twice(self):
        def hole(_w, s, _k, _a):
            r = T.post(9, "FLOOR_2", [[618, 291], [798, 291], [798, 471], [618, 471]])
            r.update(element="slab_opening", _id="hole")
            s.append(r)
        m = build(mutate=hole, door_rows=[self.doors("FLOOR_1", [{"what": "elevator", "box": self.BOX}]), self.doors("FLOOR_2", [{"what": "elevator", "box": [618, 291, 798, 471]}])])
        self.assertIn("Cut out: 1 opening the framing plan draws in it.", self.slab(m, "FLOOR_2")[1])


class ASlabThatIsOnlyAPart(unittest.TestCase):
    def test_is_said_with_its_ground_and_a_whole_one_is_not(self):
        def half(w, _s, _k, _a):
            for r in w:                         # the first floor's walls close round its left third only
                p = r["payload"]
                if p["floor"] == "FLOOR_1":
                    p["rect"] = [min(v, 460) if i in (0, 2) else v for i, v in enumerate(p["rect"])] if p["rect"][0] < 1000 else [442, 100, 460, 748]
                    p["pieces"] = [p["rect"]]
        kinds = lambda m: [n for n in m["not_drawn"] if n["kind"] == "floor slab"]          # noqa: E731
        self.assertEqual(kinds(build()), [])
        n, = kinds(build(mutate=half))
        self.assertEqual((n["what"], n["levels"]), ("A part of the floor slab on the 1st floor", ["FLOOR_1"]))
        self.assertRegex(n["why"], r"close round about 7\d\d sq ft only, and the floor over it stands on about 2,1\d\d sq ft")


if __name__ == "__main__":
    unittest.main()
