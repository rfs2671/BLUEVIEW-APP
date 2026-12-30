"""The 3D building shows what runs through it: pipes, sprinkler lines, ducts, their risers, deep beams and the floors' slabs - from the rows a reading stored.

Made-up rows on a made-up building. What is held: a run stands where its own sheet draws it; each line is drawn or refused by name, with its feet; a system or a size is
only said where the drawing gives it; a slab's thickness is a person's answer or it is a thin plate that says so; what was not read is owned up to; a line is one part."""
import asyncio
import json
import math
import os
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import plan_model3d as M  # noqa: E402
try:
    from lib import plan_model3d_systems as LINES  # noqa: E402
except ImportError:                             # the code before there were lines in the building
    LINES = None
from tests import test_plan_model3d as T  # noqa: E402

PT = 18.0


def pipes(level, segs, sheet=None, rid="r1", **more):
    pid, sn, title = T.PAGES[level]
    return {"_id": rid, "record_type": "pipe_segments", "track": "filed", "plumbing_sheet": sheet or "P-" + sn, "arch_sheet": sn, "arch_page_id": pid,
            "a_sheet": {"page_id": pid, "sheet_number": sn, "sheet_title": title}, "frame": "arch_page_pt", "segments": segs, "segments_p": segs, "curves": [], "curves_p": [],
            "registration": dict(T.SREG), "placement_refused": None, **more}


def lines(level, trade, some, sheet="M-1", rid="l1", why=None, **more):
    pid, sn, title = T.PAGES[level]
    return {"_id": rid, "record_type": "model3d_lines", "track": "filed", "level": level, "sheet": sheet, "page_id": "m-" + pid, "arch_page_id": pid,
            "a_sheet": {"page_id": pid, "sheet_number": sn, "sheet_title": title}, "frame": "arch_page_pt", "trade": trade, "registration": dict(T.SREG),
            "lines": [dict({"kind": "run", "system": None, "size": None, "width_pt": None}, **x) for x in some], "why_none": why, **more}


def build(stacks=(), line_rows=(), mutate=None, **k):
    W, S, K, A = T.rows()
    W = W + [T.wall(4, lvl, (1162, 100, 1180, 748), "filed") for lvl in T.PAGES]          # the fourth side: a building that is closed
    K = K + list(stacks)
    if mutate:
        mutate(W, S, K, A)
    return M.build_track("filed", wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A, level_record=T.LEVELS, registrations=T.REGS, line_rows=list(line_rows), **k)


def of(m, kind):
    return [e for e in m["elements"] if e["kind"] == kind]


def points(m, e):
    js, blob = M.read_glb(m["glb"])
    n = next(n for n in M.element_nodes(js) if n["extras"]["id"] == e["id"])
    return M.node_mesh(js, blob, n)


class PipesStandWhereTheirSheetDrawsThem(unittest.TestCase):
    def test_one_line_is_one_part_at_its_place_with_its_feet_and_its_words(self):
        m = build([pipes("FLOOR_2", [[300, 300, 660, 300, "cold water"], [660, 300, 660, 480, "cold water"]])])
        e, = of(m, "pipe run")
        self.assertEqual((e["level"], e["system"], e["size"], e["size_said"], e["feet"]), ("FLOOR_2", "cold water", None, False, 30.0))
        self.assertIn("The drawings don't print its height", e["height_said"])
        pos, _n, _i = points(m, e)
        o = m["origin_pt"]              # the second floor's plan lies (18, -9) points off the base plan
        want = [((x - 18.0 - o["x"]) / PT, (y + 9.0 - o["y"]) / PT) for x, y in ((300, 300), (660, 300), (660, 480))]
        rings = pos.reshape(-1, 6, 3).mean(1)
        self.assertEqual(len(rings), 3)
        for r, w in zip(sorted(rings.tolist()), sorted(want)):
            self.assertLess(math.dist((r[0], r[2]), w), 1e-3)

    def test_the_skin_of_a_pipe_faces_outward(self):
        m = build([pipes("FLOOR_2", [[300, 300, 660, 300, "gas"], [660, 300, 660, 480, "gas"], [660, 480, 800, 620, "gas"]])])
        pos, nrm, idx = points(m, of(m, "pipe run")[0])
        for a, b, c in np.array(idx).reshape(-1, 3):
            face = np.cross(pos[b] - pos[a], pos[c] - pos[a])
            self.assertGreater(float(face @ (nrm[a] + nrm[b] + nrm[c])), 0)

    def test_a_line_that_comes_to_a_riser_goes_on_to_its_middle(self):
        m = build([pipes("FLOOR_1", [[200, 400, 397.7, 400, "sanitary"]], sheet="P-A-1")])
        o = m["origin_pt"]
        pos, _n, _i = points(m, of(m, "pipe run")[0])
        self.assertAlmostEqual(float(pos[:, 0].max()), (400 - o["x"]) / PT, places=2)

    def test_the_feet_of_a_sheet_are_all_drawn_or_left_out_by_name(self):
        segs = [[300, 300, 660, 300, "cold water"], [300, 340, 660, 340, "vent"], [660, 340, 660, 700, "vent"], [500, 500, 500.9, 500, "vent"]]
        m = build([pipes("FLOOR_2", segs)])
        for row in m["run_feet"]:
            self.assertAlmostEqual(row["feet"], row["drawn"] + sum(row["left_out"].values()), places=6)
        self.assertAlmostEqual(sum(r["feet"] for r in m["run_feet"]), sum(math.dist(s[:2], s[2:4]) for s in segs) / PT, places=6)
        said = {(x["system"], x["level"]): x["feet"] for x in m["systems"] if x["kind"] == "pipe run"}
        self.assertEqual(said, {("cold water", "FLOOR_2"): 20.0, ("vent", "FLOOR_2"): 40.0})

    def test_a_line_two_sheets_show_is_drawn_once(self):
        seg = [[300, 300, 660, 300, "gas"]]
        m = build([pipes("FLOOR_2", seg), pipes("FLOOR_2", seg, sheet="P-99", rid="r2")])
        self.assertEqual(len(of(m, "pipe run")), 1)
        self.assertTrue(any("the same line is drawn on" in i["why"] for i in m["refused_detail"]))

    def test_a_line_whose_place_is_not_proven_is_not_drawn_and_the_floor_says_so(self):
        m = build([pipes("FLOOR_2", [[300, 300, 660, 300, "gas"]], placement_refused="too few walls agree")])
        self.assertEqual(of(m, "pipe run"), [])
        n = next(x for x in m["not_drawn"] if x["kind"] == "pipe run")
        self.assertEqual((n["what"], n["levels"]), ("Sideways pipes on the 2nd floor", ["FLOOR_2"]))
        self.assertEqual(n["why"], "the plan of this floor could not be lined up with the plans of the other floors")
        self.assertTrue(any("too few walls agree" in i["why"] for i in m["refused_detail"]))          # the numbers stay beside the refusal

    def test_a_sheet_with_no_line_says_so_for_its_floor(self):
        m = build([pipes("FLOOR_1", []), pipes("FLOOR_2", [[300, 300, 660, 300, "gas"]], rid="r2")])
        self.assertEqual(said(m, "pipe run"), {"FLOOR_1": "only pipes that go up and down were read on P-A-1, no pipe that runs sideways", "FLOOR_3": "no plumbing drawing that was read names this floor"})

    def test_a_sheet_that_gave_no_pipe_at_all_is_not_said_to_hold_upright_ones(self):
        self.assertEqual(said(build([pipes("FLOOR_1", [], sheet="P-7")]), "pipe run")["FLOOR_1"], "no pipe that runs sideways could be read on P-7")

    def test_a_building_made_again_does_not_tell_pipes_from_letters_again(self):
        rows = [pipes("FLOOR_1", [[300, 300, 700, 300, "sanitary"]])]
        LINES._KEPT.clear()
        with patch.object(LINES.PS, "split", side_effect=LINES.PS.split) as split:
            a, b = build(rows), build(rows)
            self.assertEqual((split.call_count, a["glb"]), (1, b["glb"]))
            rows = [pipes("FLOOR_1", [[300, 300, 720, 300, "sanitary"]])]                    # the same row, read again
            self.assertAlmostEqual(of(build(rows), "pipe run")[0]["feet"], 420 / PT, places=1)
            self.assertEqual(split.call_count, 2)

    def test_two_hundred_lines_stay_small(self):
        segs = [[200 + 4 * (i % 50), 150 + 130 * (i // 50), 200 + 4 * (i % 50), 250 + 130 * (i // 50), "vent"] for i in range(200)]
        few, many = build([pipes("FLOOR_2", segs[:1])]), build([pipes("FLOOR_2", segs)])
        self.assertEqual(len(of(many, "pipe run")), 200)
        self.assertLess((len(many["glb"]) - len(few["glb"])) / 199, 1300)


def said(m, kind):
    """{floor: the reason} of what the building owns up to for one trade."""
    return {lvl: n["why"] for n in m["not_drawn"] if kind in n["kinds"] and not n["what"].startswith("Some") for lvl in n["levels"]}


class SprinklerLinesAndDucts(unittest.TestCase):
    def setUp(self):
        p = patch.object(T, "LEVELS", with_f2f())
        p.start()
        self.addCleanup(p.stop)

    def rows(self):
        return [lines("FLOOR_2", "mechanical", [{"pts": [[200, 300], [900, 300]], "system": "exhaust air", "size": "12x8"}, {"pts": [[200, 600], [900, 600]], "width_pt": 27.0}]),
                lines("FLOOR_2", "sprinkler", [{"pts": [[500, 200], [500, 700]], "system": "sprinkler", "size": '2"'}], sheet="SP-1", rid="l2")]

    def test_they_are_drawn_as_the_contract_says(self):
        m = build(line_rows=self.rows())
        a, b = sorted(of(m, "duct run"), key=lambda e: e["size"] is None)
        self.assertEqual((a["system"], a["size"], a["size_said"], a["feet"]), ("exhaust air", "12x8", True, 38.9))
        self.assertAlmostEqual(a["z_top_ft"] - a["z_bottom_ft"], 8 / 12, places=3)
        self.assertEqual((b["system"], b["size"], b["size_said"]), (None, None, False))
        pos, _n, _i = points(m, b)
        self.assertAlmostEqual(float(pos[:, 2].max() - pos[:, 2].min()), 1.5, places=2)      # as wide as it is drawn, for no size is printed
        s, = of(m, "sprinkler run")
        self.assertEqual((s["system"], s["size"], s["size_said"]), ("sprinkler", '2"', True))
        self.assertLess(s["z_bottom_ft"], a["z_bottom_ft"])
        self.assertEqual(said(m, "sprinkler run"), {k: "no sprinkler drawing that was read names these floors" for k in ("FLOOR_1", "FLOOR_3")})

    def test_a_sheet_of_several_floors_stands_on_every_one_and_none_is_forgotten(self):
        m = build(line_rows=[lines("FLOOR_1", "sprinkler", [{"pts": [[500, 200], [500, 700]], "system": "sprinkler"}], sheet="SP-1", levels=["FLOOR_1", "FLOOR_2", "FLOOR_3"])])
        self.assertEqual(sorted(e["level"] for e in of(m, "sprinkler run")), ["FLOOR_1", "FLOOR_2", "FLOOR_3"])
        self.assertEqual({e["typical_note"] for e in of(m, "sprinkler run")}, {"floors 1, 2 and 3 share one drawing"})
        self.assertEqual(said(m, "sprinkler run"), {})

    def test_the_same_reason_is_one_line_that_loses_no_floor_and_no_trade(self):
        far = [dict(lines("FLOOR_1", t, [{"pts": [[500, 200], [500, 700]]}], sheet=f"{t[0].upper()}-{n}", rid=f"{t}{n}"), level=lvl, levels=[lvl])
               for t in ("sprinkler", "mechanical") for n, lvl in enumerate(("CELLAR", "FLOOR_8"))]
        m = build(line_rows=far)
        n, = [x for x in m["not_drawn"] if "no height" in x["why"]]
        self.assertEqual((n["what"], n["kinds"], n["levels"]), ("Sprinkler lines and ducts on the 8th floor and the cellar", ["sprinkler run", "duct run"], ["CELLAR", "FLOOR_8"]))
        n, = [x for x in m["not_drawn"] if "names these floors" in x["why"] and "sprinkler" in x["why"]]
        self.assertEqual(n["levels"], ["FLOOR_1", "FLOOR_2", "FLOOR_3"])
        for part in (build([pipes("FLOOR_1", [], sheet="P-7"), pipes("FLOOR_2", [], rid="r2")]),):
            n, = [x for x in part["not_drawn"] if "could be read on" in x["why"]]
            self.assertEqual((n["why"], n["levels"]), ("no pipe that runs sideways could be read on P-7 and P-A-2", ["FLOOR_1", "FLOOR_2"]))

    def test_what_a_sheet_could_not_tell_apart_is_one_line_with_its_numbers(self):
        rows = [lines(lvl, "mechanical", [{"pts": [[500, 200], [500, 700]]}], sheet=f"M-{n}", rid=str(n), unread=n, unread_said="x") for n, lvl in ((3, "FLOOR_2"), (4, "FLOOR_1"))]
        n, = [x for x in build(line_rows=rows)["not_drawn"] if x["what"].startswith("Some")]
        self.assertEqual((n["what"], n["why"]), ("Some ducts on floors 1 and 2", "these lines could not be told apart from others: 4 on M-4 and 3 on M-3"))

    def test_the_two_legs_of_an_elbow_are_one_duct_and_no_crossing(self):
        legs = [{"pts": [[300, 300], [700, 300]], "size": "12x8", "system": "exhaust air"}, {"pts": [[700, 500], [700, 300]], "size": "12x8", "system": "exhaust air"}]
        m = build(line_rows=[lines("FLOOR_2", "mechanical", legs)])
        e, = of(m, "duct run")
        self.assertAlmostEqual(e["feet"], 600 / PT, places=1)
        self.assertAlmostEqual(e["z_top_ft"] - e["z_bottom_ft"], 8 / 12, places=3)
        tee = legs + [{"pts": [[700, 300], [900, 300]], "size": "6x6", "system": "exhaust air"}]
        m = build(line_rows=[lines("FLOOR_2", "mechanical", tee)])
        self.assertEqual(len(of(m, "duct run")), 3)
        self.assertEqual({round(e["z_top_ft"], 3) for e in of(m, "duct run")}, {round(125 - 8 / 12, 3)})
        self.assertEqual(m["ceiling"], [])

    def test_a_duct_inside_another_is_the_box_round_its_size(self):
        two = [{"pts": [[300, 300], [700, 300]], "size": "12x10", "width_pt": 18.0, "system": "exhaust air"}, {"pts": [[500, 297], [500, 303]], "size": "12x10", "width_pt": 14.0, "system": "supply air"}]
        m = build(line_rows=[lines("FLOOR_2", "mechanical", two)])
        self.assertEqual(len(of(m, "duct run")), 1)
        self.assertEqual(m["ceiling"], [])
        self.assertTrue(any("inside another duct" in i["why"] for i in m["refused_detail"]))
        for row in m["run_feet"]:
            self.assertAlmostEqual(row["feet"], row["drawn"] + sum(row["left_out"].values()), places=6)

    def test_the_flag_of_a_damper_is_no_duct_and_a_ring_of_sprinkler_pipe_is_one(self):
        flag = {"pts": [[700, 300], [704, 296], [704, 304], [700, 300]]}
        m = build(line_rows=[lines("FLOOR_2", "mechanical", [{"pts": [[300, 300], [700, 300]], "size": "12x8", "system": "exhaust air"}, flag])])
        self.assertEqual([round(e["z_top_ft"], 3) for e in of(m, "duct run")], [round(125 - 8 / 12, 3)])
        self.assertTrue(any("closes on itself" in i["why"] for i in m["refused_detail"]))
        for row in m["run_feet"]:
            self.assertAlmostEqual(row["feet"], row["drawn"] + sum(row["left_out"].values()), places=6)
        ring = [{"pts": [[300, 300], [700, 300], [700, 600], [300, 600], [300, 300]], "system": "sprinkler"}]
        self.assertEqual(len(of(build(line_rows=[lines("FLOOR_2", "sprinkler", ring)]), "sprinkler run")), 1)

    def test_a_size_is_wide_the_way_the_plan_draws_it(self):
        for wide, high in ((18.0, 8), (12.0, 12)):
            m = build(line_rows=[lines("FLOOR_2", "mechanical", [{"pts": [[300, 300], [700, 300]], "size": "12x8", "width_pt": wide}])])
            e, = of(m, "duct run")
            self.assertAlmostEqual((e["z_top_ft"] - e["z_bottom_ft"]) * 12, high, places=2)

    def test_a_duct_is_tight_to_the_slab_and_a_crossing_with_a_drain_is_listed(self):
        drain = pipes("FLOOR_2", [[700, 200, 700, 700, "sanitary"]])
        m = build([drain], self.rows()[:1], slab_answers=slab(8.0))
        self.assertEqual({e["system"]: round(e["z_top_ft"], 3) for e in of(m, "duct run")}[None], round(125.0 - 8 / 12, 3))
        worst = m["ceiling"][0]
        self.assertEqual({c for x in m["ceiling"] for c in x["because"]}, {"duct 12x8", "duct, size not printed", "sanitary drain, size not printed"})
        self.assertEqual(worst["level"], "FLOOR_2")
        self.assertEqual(worst["clear_height_in"], 150 - 8 - worst["drop_in"])
        self.assertIn("Assumed", worst["said"])
        self.assertEqual(set(worst["sheets"]), {"M-1", "P-A-2"})
        self.assertEqual([x["drop_in"] for x in m["ceiling"]], sorted((x["drop_in"] for x in m["ceiling"]), reverse=True))
        self.assertIsNone(build([drain], self.rows()[:1])["ceiling"][0]["clear_height_in"])     # nobody confirmed the slab

    def test_a_sheet_that_gave_nothing_says_its_own_reason(self):
        m = build(line_rows=[lines("FLOOR_1", "mechanical", [], why="its ducts are drawn in one line with the walls")])
        self.assertEqual(said(m, "duct run")["FLOOR_1"], "its ducts are drawn in one line with the walls")

    def test_a_set_read_before_says_read_it_again(self):
        n = next(x for x in build()["not_drawn"] if x["kind"] == "sprinkler run")
        self.assertIn("read the plans again", n["why"])

    def test_electric_is_never_made_up(self):
        self.assertIn("no electrical drawing", next(x for x in build()["not_drawn"] if x["kind"] == "electric run")["why"])


def slab(inches, f2f=150.0):
    return [{"kind": "deck_floors", "floors": [{"key": "SECOND FLOOR#1", "floor_keys": ["SECOND FLOOR#1"], "answer": "pick", "picked_slab_in": inches, "answered_by_name": "Ann",
                                                "evidence": {"SECOND FLOOR#1": {"f2f": f2f}}}]}]


def with_f2f():
    rec = json.loads(json.dumps(T.LEVELS))
    lv = rec["payload"]["levels"]
    rec["payload"]["floor_to_floor"] = [{"from": a["name"], "to": b["name"], "from_token": a["token"], "to_token": b["token"], "text": "12'-6\"", "inches": 150.0} for a, b in zip(lv, lv[1:])]
    return rec


class TheStructure(unittest.TestCase):
    def setUp(self):
        p = patch.object(T, "LEVELS", with_f2f())
        p.start()
        self.addCleanup(p.stop)

    def test_a_slab_is_as_thick_as_a_person_confirmed_or_thin_and_says_so(self):
        got = {e["level"]: e for e in of(build(slab_answers=slab(8.0)), "floor slab")}
        self.assertEqual((got["FLOOR_3"]["size"], got["FLOOR_3"]["size_said"]), ('8"', True))
        self.assertAlmostEqual(got["FLOOR_3"]["z_top_ft"] - got["FLOOR_3"]["z_bottom_ft"], 8 / 12, places=3)
        self.assertIn("Ann confirmed", got["FLOOR_3"]["height_said"])
        self.assertEqual((got["FLOOR_2"].get("size"), got["FLOOR_2"]["size_said"]), (None, False))
        self.assertIn("nobody has confirmed", got["FLOOR_2"]["height_said"])

    def test_an_answer_given_for_another_storey_height_does_not_stand(self):
        self.assertTrue(all(e.get("size") is None for e in of(build(slab_answers=slab(8.0, f2f=140.0)), "floor slab")))

    def test_a_slab_opening_of_the_framing_plan_is_cut_out(self):
        def area_of(m, level):
            pos, _n, idx = points(m, next(e for e in of(m, "floor slab") if e["level"] == level))
            top = pos[:, 1].max()
            t = pos[np.array(idx).reshape(-1, 3)]
            t = t[(t[..., 1] > top - 1e-4).all(1)]
            return float(np.abs(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 1]).sum() / 2)

        def hole(_w, s, _k, _a):
            r = T.post(9, "FLOOR_2", [[600, 300], [780, 300], [780, 480], [600, 480]])
            r.update(element="slab_opening", _id="hole")
            s.append(r)
        whole = area_of(build(), "FLOOR_2")
        self.assertAlmostEqual(whole, 60 * 36 + 60 * 0.5 + 35.5, delta=1.0)        # what the walls on it and the walls under it enclose, half a foot and a foot apart
        cut = build(mutate=hole)
        self.assertAlmostEqual(area_of(cut, "FLOOR_2"), whole - 100, delta=0.1)
        self.assertEqual(next(e for e in of(cut, "floor slab") if e["level"] == "FLOOR_2")["openings"], 1)

    def test_a_light_steel_beam_is_as_deep_as_its_makers_name_says_and_a_jobs_own_mark_is_no_depth(self):
        def sized(size, size_from="label", default=None):
            def f(_w, s, _k, _a):
                s[2]["attrs"] = {"size": size, "size_from": size_from, "default": default}
            return of(build(mutate=f), "beam")[0]
        for e in (sized("800S162-54"), sized(None, "legend U.O.N.", "(2) 800S162-54 BOX BEAM U.O.N.")):
            self.assertAlmostEqual(e["z_top_ft"] - e["z_bottom_ft"], 8 / 12, places=3)
            self.assertLess(e["z_top_ft"], 112.5)
        self.assertIsNone(sized("10SW10")["z_top_ft"])

    def test_lines_hang_under_the_joists_of_a_framed_floor(self):
        def joists(_w, s, _k, _a):
            r = T.post(8, "FLOOR_3", [[200, 200], [900, 200], [900, 700], [200, 700]])
            r.update(element="joist_bay", _id="bay", attrs={"size": "10J12(1000S200-97)"})
            s.append(r)
        flat, framed = (of(build([pipes("FLOOR_2", [[300, 300, 660, 300, "gas"]])], mutate=x), "pipe run")[0] for x in (None, joists))
        self.assertAlmostEqual(flat["z_top_ft"] - framed["z_top_ft"], 10 / 12, places=3)
        self.assertIn("joists", framed["height_said"])


class Risers(unittest.TestCase):
    def one(self, **k):
        def f(_w, _s, stacks, _a):
            stacks[0].update(k)
        return next(e for e in of(build(mutate=f), "plumbing stack") if e["level"] == "FLOOR_1")

    def test_a_system_is_said_only_where_tag_and_layer_do_not_disagree(self):
        self.assertEqual(self.one(tag_system="vent", pipe_systems=["vent"])["system"], "vent")
        self.assertEqual(self.one(tag_system=None, pipe_systems=["gas"])["system"], "gas")
        e = self.one(tag_system="vent", pipe_systems=["sanitary"])
        self.assertIsNone(e["system"])
        self.assertIn("not settled", e["system_note"])
        e = self.one(group_systems=["cold water", "sanitary"])
        self.assertIsNone(e["system"])
        self.assertIn("does not say which", e["system_note"])

    def test_a_size_is_the_one_printed_beside_its_own_tag(self):
        e = self.one(tag_system="vent", pipe_systems=["vent"], note_lines=['3" UP&DN'])
        self.assertEqual((e["size"], e["size_said"]), ('3"', True))
        self.assertEqual(self.one(tag_system="vent", pipe_systems=["vent"], note_lines=['3" UP', '4" DN'])["size"], None)

    def passing(self, floor, *xs, page="p3"):
        return [{"record_type": M.RECORD_RISERS, "track": "filed", "floors": [{"floor": floor, "page_id": page, "sheet": "A-3", "pipes": [], "ducts": [
            {"id": f"d{i}", "what": w, "service": s, "tag": t, "at": [x, y], "outline": None, "in": z, "size": z and f'{z:g}"', "sheet": "M-3"} for i, (w, s, t, x, y, z) in enumerate(xs)]}]}]

    def test_what_passes_a_slab_is_drawn_on_the_floor_under_it(self):
        rows = self.passing("3", ("duct", "duct", "KE 1", 500, 500, 10.0), ("sprinkler", "sprinkler", None, 800, 500, None))
        m = build(riser_rows=rows)
        d, = of(m, "duct riser")
        self.assertEqual((d["level"], d["tag"], d["size"], d["system"], d["z_top_ft"]), ("FLOOR_2", "KE 1", '10"', None, 125.0))
        self.assertGreater(d["z_bottom_ft"], 112.5 + 7)                 # nothing says where on the floor it begins
        s, = of(m, "sprinkler riser")
        self.assertEqual((s["system"], s["size_said"]), ("sprinkler", False))
        below = self.passing("2", ("duct", "duct", "KE 1", 518, 491, 10.0), page="p2")[0]["floors"]
        rows[0]["floors"] += below
        self.assertEqual(next(e for e in of(build(riser_rows=rows), "duct riser") if e["level"] == "FLOOR_2")["z_bottom_ft"], 112.5)

    def test_until_they_are_placed_the_building_says_why(self):
        from lib import plan_model3d_systems as L
        m = build(risers_why={"filed": L.RISERS_COMING})
        self.assertIn("in a minute", next(x for x in m["not_drawn"] if x["kind"] == "duct riser")["why"])


class TheRisersAreTakenOutOnce(unittest.TestCase):
    """server._model3d_make_risers: from the kept sleeve drawing into a row of the 3D's own, made again only when a new reading came."""

    def test_made_once_kept_against_its_reading_and_a_failure_is_not_promised_again(self):
        import server
        from lib import plan_model3d_systems as L, plan_sleeve_store as S
        from tests.async_fake_mongo import AsyncFakeDB
        db, calls = AsyncFakeDB(), []

        def floors(held, *a, **k):
            calls.append(held)
            if held == "bad":
                raise ValueError("made up")
            return [{"floor": {"key": "3"}, "frame": {"a_page_id": "p3", "a_sheet": "A-3"}, "sleeves": [], "ducts": [{"id": "d1", "kind": "duct", "service": "duct", "at_pt": [5, 5], "shape": "round",
                     "size": {"status": "printed", "text": "8 in round", "in": 8.0}, "source": {"sheet": "M-3"}}]}]

        async def go():
            self.assertEqual((await server._model3d_risers("p"))[1]["filed"], L.RISERS_NONE)
            await db[S.COLLECTION].insert_one({"_id": "a", "project_id": "p", "record_type": S.R_INPUT, "track": "filed", "data": "one", "created_at": "2026-12-01"})
            self.assertEqual((await server._model3d_risers("p"))[1]["filed"], L.RISERS_COMING)
            self.assertTrue(await server._model3d_make_risers("p"))
            self.assertFalse(await server._model3d_make_risers("p"))
            rows, why = await server._model3d_risers("p")
            self.assertEqual((len(rows), rows[0]["floors"][0]["ducts"][0]["size"], "filed" in why), (1, "8 in round", False))
            await db[S.COLLECTION].delete_many({"project_id": "p"})
            await db[S.COLLECTION].insert_one({"_id": "b", "project_id": "p", "record_type": S.R_INPUT, "track": "filed", "data": "bad", "created_at": "2026-12-02"})
            self.assertEqual((await server._model3d_risers("p"))[0], [])                     # made of an earlier reading: it does not hold
            self.assertTrue(await server._model3d_make_risers("p"))
            self.assertFalse(await server._model3d_make_risers("p"))
            self.assertEqual((await server._model3d_risers("p"))[1]["filed"], L.RISERS_AGAIN)          # (it may have been a full memory: tried again after a rest)
            with patch.object(L, "RISERS_REST_S", 0):
                self.assertTrue(await server._model3d_make_risers("p"))
                self.assertEqual((await server._model3d_risers("p"))[1]["filed"], L.RISERS_AGAIN)
                self.assertTrue(await server._model3d_make_risers("p"))
                self.assertFalse(await server._model3d_make_risers("p"))
                self.assertEqual((await server._model3d_risers("p"))[1]["filed"], L.RISERS_FAILED)
                with patch.object(server, "_code_sha", lambda: "the next version of the app"):
                    self.assertTrue(await server._model3d_make_risers("p"))
        with patch.object(server, "db", db), patch.object(S, "floors", floors), patch.object(S, "unpack", lambda d: d):
            asyncio.run(go())
        self.assertEqual(calls, ["one", "bad", "bad", "bad", "bad"])


if __name__ == "__main__":
    unittest.main()
