"""lib.plan_model3d: the 3D model built from stored plan rows, for any project.

What is held here:
  - NO PROJECT CONSTANT in the module (a scan that fails when one appears);
  - heights come from printed level marks only, walls are drawn level to
    level marked "height not confirmed" unless a sheet prints a wall height;
  - a project with no level marks, and a sheet that does not register, get a
    NAMED refusal - never a broken or approximately placed file;
  - every row ends as a node or as a named refusal (counts reconcile);
  - the GLB re-parses, every element sits within its level and the outline;
  - the route contract (GET .../plan-model3d and .../{track}.glb).
Synthetic rows only: no PDF, no database.
"""
import asyncio
import copy
import os
import re
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import plan_model3d as M  # noqa: E402

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib", "plan_model3d.py")

#: values of the one project the first model was hand-built for: any of them
#: in this module means a project is hard-wired into it
FORBIDDEN = ("588", "boyland", "thomas", "33.37", "43.37", "53.37", "63.37", "73.37", "83.37", "93.37",
             "A-100", "A-101", "6.9.26", "3.28.25", "ST - 7.29", "10.75", "112 in", "110 in")


def project_constants_in(text: str):
    low = text.lower()
    return [t for t in FORBIDDEN if t.lower() in low]


# ── a small generic project: datum + two floors + roof, elevations of its own ──

LEVELS = {"record_type": "levels", "sheet_number": "A-900.00", "file_name": "set.pdf",
          "payload": {"why": None, "levels": [
              {"name": "GRADE", "token": None, "elevation_ft": 100.0},
              {"name": "SECOND FLOOR", "token": "FLOOR_2", "elevation_ft": 112.5},
              {"name": "THIRD FLOOR", "token": "FLOOR_3", "elevation_ft": 125.0},
              {"name": "ROOF", "token": "ROOF", "elevation_ft": 137.5}]}}
# the S->A / P->A registration a pass stores ON a row, with the numbers the confidence floors read
SREG = {"dx": 40.0, "dy": -20.0, "usable": True, "anchors": 120, "best_peak_anchors": 100, "second_peak_anchors": 40,
        "margin": 2.5, "corners_arch": 500, "corners_other": 600, "independently_confirmed": True}
PAGES = {"FLOOR_1": ("p1", "A-1", "FIRST FLOOR PLAN"), "FLOOR_2": ("p2", "A-2", "SECOND FLOOR PLAN"),
         "FLOOR_3": ("p3", "A-3", "THIRD FLOOR PLAN")}
SCALE = '1/4" = 1\'-0"'      # 18 pt per foot


def wall(i, level, rect, track="filed", typ="W1", status="typed"):
    pid, sn, title = PAGES[level]
    return {"_id": f"w{i}{level}{track}", "record_type": "wall", "status": status, "sheet_number": sn,
            "sheet_title": title, "page_id": pid,
            "payload": {"kind": "wall", "track": track, "floor": level, "wall_type": typ, "scale_text": SCALE,
                        "rect": list(rect), "pieces": [list(rect)]}}


def post(i, level, poly, track="filed"):
    pid, sn, title = PAGES[level]
    return {"_id": f"s{i}{level}{track}", "record_type": "structure", "track": track, "level": level,
            "element": "post", "placement": "placed", "polygon_a": poly, "label": "post",
            "attrs": {"size": "(2) 6J18"}, "a_sheet": {"page_id": pid, "sheet_number": sn, "sheet_title": title},
            "s_sheet": {"page_id": "s-" + pid, "sheet_number": "S-" + sn},
            "registration": dict(SREG)}


def beam(i, level, poly, track="filed"):
    r = post(i, level, poly, track)
    r.update(element="beam", _id=f"b{i}{level}{track}")
    return r


def stack(i, level, x, y, track="filed"):
    pid, sn, title = PAGES[level]
    return {"_id": f"k{i}{level}{track}", "record_type": "stack", "track": track, "status": "located",
            "tag_id": f"S-{i}", "arch_sheet": sn, "arch_page_id": pid,
            "plumbing_page_id": "p-" + pid, "plumbing_sheet": "P-" + sn, "plumbing_file": "pl.pdf", "plumbing_page": 3,
            "registration": dict(SREG),
            "a_sheet": {"page_id": pid, "sheet_number": sn, "sheet_title": title},
            "footprint_arch": {"type": "circle", "x": x, "y": y, "r": 2.25}}


def area(i, level, box, track="filed"):
    pid, sn, title = PAGES[level]
    return {"_id": f"a{i}{level}{track}", "record_type": "area", "status": "agrees", "unit": f"{i}A",
            "sheet_number": sn, "sheet_title": title, "page_id": pid,
            "payload": {"track": track, "printed_box": list(box), "scope": "apartment"}}


def reg(level, track="filed", base=False, usable=True, dx=0.0, dy=0.0, refused=None):
    pid, sn, _t = PAGES[level]
    return {"record_type": M.RECORD_REGISTRATION, "track": track, "page_id": pid, "sheet_number": sn,
            "level": level, "is_base": base, "usable": usable, "dx": dx, "dy": dy, "refused": refused,
            "model_version": M.MODEL_VERSION}


def rows(track="filed"):
    W = []
    for lv in PAGES:       # an outline of four walls, 60 x 36 ft at 18 pt/ft
        W += [wall(1, lv, (100, 100, 1180, 118), track), wall(2, lv, (100, 730, 1180, 748), track, "P1"),
              wall(3, lv, (100, 100, 118, 748), track, status="untyped", typ=None)]
    S = [post(1, "FLOOR_1", [[200, 200], [210, 200], [210, 210], [200, 210]], track),
         post(1, "FLOOR_2", [[200, 200], [210, 200], [210, 210], [200, 210]], track),
         beam(1, "FLOOR_2", [[300, 300], [500, 300], [500, 305], [300, 305]], track)]
    K = [stack(1, "FLOOR_1", 400, 400, track), stack(1, "FLOOR_3", 400, 400, track)]
    A = [area(1, "FLOOR_1", (500, 500, 560, 520), track)]
    return W, S, K, A


REGS = [reg("FLOOR_1", base=True), reg("FLOOR_2", dx=18.0, dy=-9.0), reg("FLOOR_3", dx=0.0, dy=0.0)]


def build(track="filed", regs=None, level=LEVELS, wall_height=None, mutate=None, ftf=None):
    W, S, K, A = rows(track)
    if mutate:
        mutate(W, S, K, A)
    return M.build_track(track, wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A,
                         level_record=level, registrations=regs if regs is not None else REGS,
                         wall_height=wall_height, floor_to_floor=ftf)


class AParapetIsItsPrintedHeight(unittest.TestCase):
    """A wall its own PARAPET note names (lib.plan_walls.name_parapets) stands its printed height, never a full floor:
    a 3'-6" parapet drawn 12'-6" tall is wrong for anyone looking at it (ruled 2026-12-23)."""

    def _parapet(self, height_in):
        def mutate(W, S, K, A):
            W[0]["status"] = "parapet"
            W[0]["payload"]["wall_type"] = None
            W[0]["payload"]["parapet"] = {"height_in": height_in, "note": "3'-6\" HIGH PARAPET", "how": "leader",
                                          "at": [0, 0]}
        m = build(mutate=mutate)
        return [e for e in m["elements"] if e.get("status") == "parapet"], m

    def test_a_parapet_stands_its_printed_height(self):
        els, _m = self._parapet(42.0)
        par = [e for e in els if e.get("status") == "parapet"]
        self.assertEqual(len(par), 1)
        self.assertAlmostEqual(par[0]["z_top_ft"] - par[0]["z_bottom_ft"], 3.5, places=3)
        self.assertIn("42", par[0]["height_status"])
        self.assertIn("parapet", par[0]["height_status"])
        self.assertTrue(par[0]["height_confirmed"])

    def test_even_when_a_wall_height_is_printed(self):
        def mutate(W, S, K, A):
            W[0]["status"] = "parapet"
            W[0]["payload"]["parapet"] = {"height_in": 42.0, "note": "PARAPET", "how": "leader", "at": [0, 0]}
        m = build(mutate=mutate, wall_height={"inches": 110.0, "sheets": ["A-5"]})
        par = [e for e in m["elements"] if e.get("status") == "parapet"][0]
        self.assertAlmostEqual(par["z_top_ft"] - par["z_bottom_ft"], 3.5, places=3)

    def test_a_parapet_note_with_no_height_says_so(self):
        els, _m = self._parapet(None)
        par = [e for e in els if e.get("status") == "parapet"][0]
        self.assertIn("parapet", par["height_status"])
        self.assertIn("no height", par["height_status"])
        self.assertFalse(par["height_confirmed"])

    def test_other_walls_keep_their_height(self):
        els, m = self._parapet(42.0)
        rest = [e for e in m["elements"] if e["kind"] == "wall" and e.get("status") != "parapet" and e["level"] == "FLOOR_2"]
        self.assertTrue(rest)
        for e in rest:
            self.assertEqual((e["z_bottom_ft"], e["z_top_ft"]), (112.5, 125.0))


class NoProjectConstants(unittest.TestCase):
    def test_the_module_names_no_project_value(self):
        text = open(SRC, encoding="utf8").read()
        self.assertEqual(project_constants_in(text), [])

    def test_the_scan_finds_one_when_it_is_there(self):
        # the control: the same scan on a module with a hard-wired value
        text = open(SRC, encoding="utf8").read() + "\nLEVEL_ONE = 33.37  # first floor\n"
        self.assertIn("33.37", project_constants_in(text))
        self.assertIn("588", project_constants_in(text + "# 588 Boyland"))


class Scale(unittest.TestCase):
    def test_quarter_inch_is_18_points_a_foot(self):
        self.assertAlmostEqual(M.points_per_foot('1/4" = 1\'-0"'), 18.0)
        self.assertAlmostEqual(M.points_per_foot('3/16" = 1\'-0"'), 13.5)
        self.assertAlmostEqual(M.points_per_foot('1" = 10\'-0"'), 7.2)

    def test_a_note_that_is_no_scale_is_none(self):
        self.assertIsNone(M.points_per_foot("NOT TO SCALE"))
        self.assertIsNone(M.points_per_foot(None))


class Levels(unittest.TestCase):
    def test_a_level_runs_from_its_mark_to_the_next_printed_mark(self):
        lv = M.resolve_levels(LEVELS)
        self.assertTrue(lv["ok"])
        self.assertEqual((lv["levels"]["FLOOR_2"]["bottom"], lv["levels"]["FLOOR_2"]["top"]), (112.5, 125.0))
        # the top mark has no mark above it: that level has no top, so it is not a level the model uses
        self.assertNotIn("ROOF", lv["levels"])

    def test_the_first_storey_runs_from_an_unnamed_datum_as_printed(self):
        v = M.resolve_levels(LEVELS)["levels"]["FLOOR_1"]
        self.assertEqual((v["bottom"], v["top"]), (100.0, 112.5))
        self.assertTrue(v["first_storey_from_datum"])
        self.assertIn("GRADE", v["bottom_mark"])

    def test_no_level_record_is_a_named_refusal(self):
        r = M.resolve_levels(None)
        self.assertFalse(r["ok"])
        self.assertIn("no level marks", r["reason"])

    def test_marks_that_disagree_are_a_named_refusal(self):
        bad = copy.deepcopy(LEVELS)
        bad["payload"]["why"] = "SECOND FLOOR is marked twice"
        r = M.resolve_levels(bad)
        self.assertFalse(r["ok"])
        self.assertIn("do not agree", r["reason"])


class WallHeights(unittest.TestCase):
    def test_none_printed_means_none_used(self):
        got = M.printed_wall_heights([{"quote": "CEILING HEIGHT 9'-0\"", "sheet_number": "A-5"},
                                      {"quote": "FLOOR TO FLOOR 10'-0\"", "sheet_number": "A-300"}])
        self.assertIsNone(got["inches"])

    def test_a_printed_wall_height_is_read_with_its_sheet(self):
        got = M.printed_wall_heights([{"quote": "PARTITION HEIGHT: 9'-2\" TO UNDERSIDE", "sheet_number": "A-5"}])
        self.assertEqual(got["inches"], 110.0)
        self.assertEqual(got["sheets"], ["A-5"])

    def test_two_different_printed_heights_use_neither(self):
        got = M.printed_wall_heights([{"quote": "WALL HEIGHT 9'-2\"", "sheet_number": "A-5"},
                                      {"quote": "WALL HT. 9'-4\"", "sheet_number": "A-6"}])
        self.assertIsNone(got["inches"])
        self.assertIn("different", got["why"])


class Build(unittest.TestCase):
    def setUp(self):
        self.m = build()

    def test_ready_and_every_row_is_a_node_or_a_named_refusal(self):
        m = self.m
        self.assertEqual(m["status"], "ready", m["reason"])
        W, S, K, A = rows()
        for name, rs in (("walls", W), ("structure", S), ("stacks", K), ("areas", A)):
            c = m["rows"][name]
            self.assertEqual(c["rows"], len(rs))
            self.assertEqual(c["drawn"] + c["refused"], c["rows"])
        js, _b = M.read_glb(m["glb"])
        self.assertEqual(len(M.element_nodes(js)), len(m["elements"]))
        self.assertEqual(len(m["elements"]), sum(c["drawn"] for c in m["rows"].values()) + m["stairs"]["shafts"] + m["counts"].get("floor slab", 0))
        self.assertEqual(len({e["id"] for e in m["elements"]}), len(m["elements"]))

    def test_nodes_carry_kind_sheet_level_status(self):
        js, _b = M.read_glb(self.m["glb"])
        for n in M.element_nodes(js):
            for k in ("kind", "sheet", "level", "status", "height_status", "id"):
                self.assertIn(k, n["extras"])
            self.assertTrue(n["name"].startswith(n["extras"]["kind"]))

    def test_a_part_read_from_another_drawing_names_it(self):
        # `sheet` is the plan it stands on; the drawing a person opens to check a beam is the structural one
        said = {}
        js, _b = M.read_glb(self.m["glb"])
        for n in M.element_nodes(js):
            x = n["extras"]
            said.setdefault(x["kind"], set()).add((x["sheet"], x.get("read_sheet")))
        for kind, first in (("structural post", "S-"), ("beam", "S-"), ("plumbing stack", "P-")):
            self.assertTrue(said[kind])
            for sheet, read in said[kind]:
                self.assertEqual(read, first + sheet)
        self.assertEqual({r for _s, r in said["wall"]}, {None})

    def test_walls_are_level_to_level_and_say_the_height_is_not_confirmed(self):
        w = [e for e in self.m["elements"] if e["kind"] == "wall" and e["level"] == "FLOOR_2"]
        self.assertTrue(w)
        for e in w:
            self.assertEqual((e["z_bottom_ft"], e["z_top_ft"]), (112.5, 125.0))
            self.assertIn("height not confirmed", e["height_status"])
            self.assertFalse(e["height_confirmed"])
        self.assertIn("never a quantity", self.m["heights_basis"])
        self.assertIn("GRADE", self.m["heights_basis"])

    def test_a_printed_wall_height_replaces_it_for_walls_only_and_cites_its_sheet(self):
        m = build(wall_height={"inches": 110.0, "sheets": ["A-5"]})
        w = [e for e in m["elements"] if e["kind"] == "wall" and e["level"] == "FLOOR_2"][0]
        self.assertAlmostEqual(w["z_top_ft"] - w["z_bottom_ft"], 110 / 12.0, places=3)
        self.assertTrue(w["height_confirmed"])
        self.assertIn("A-5", w["height_status"])
        p = [e for e in m["elements"] if e["kind"] == "structural post" and e["level"] == "FLOOR_2"][0]
        self.assertEqual(p["z_top_ft"], 125.0)
        self.assertFalse(p["height_confirmed"])

    def test_beams_and_areas_are_flat_outlines_with_no_invented_depth(self):
        for kind in ("beam", "area label"):
            e = [x for x in self.m["elements"] if x["kind"] == kind][0]
            self.assertIsNone(e["z_top_ft"])
            self.assertIn("flat outline" if kind == "beam" else "label", e["height_status"])
        js, _b = M.read_glb(self.m["glb"])
        for n in M.element_nodes(js):
            if n["extras"]["kind"] in ("beam", "area label"):
                lo, hi = M.node_bounds(js, n)
                self.assertAlmostEqual(float(hi[1] - lo[1]), 0.0, places=6)

    def test_a_beam_whose_depth_the_schedule_gives_is_not_said_to_have_none(self):
        def sized(_w, s, _k, _a):
            s[2]["attrs"] = {"width_in": 12.0, "depth_in": 24.0, "schedule": "beam schedule"}
        m = build(mutate=sized)
        e = [x for x in m["elements"] if x["kind"] == "beam"]
        self.assertEqual(len(e), 1)
        self.assertAlmostEqual(e[0]["z_bottom_ft"], 112.5 - 2.0)         # that deep under the line of the floor it carries
        self.assertLess(e[0]["z_top_ft"], 112.5)
        self.assertIn("24 in deep as the beam schedule prints it", e[0]["height_status"])
        self.assertIn("height not confirmed", e[0]["height_status"])
        self.assertNotIn("no depth", "".join(e[0]["height_status"]))
        self.assertNotIn("no printed depth", "".join(m["heights_basis"]))

    def test_a_beam_with_two_depths_in_the_schedule_is_told_so(self):
        def two(_w, s, _k, _a):
            s[2]["attrs"] = {"width_in": 12.0, "depth_in": None, "schedule": "beam schedule", "depth_why": "the beam schedule prints two depths for this mark (24 in and 36 in)"}
        e = [x for x in build(mutate=two)["elements"] if x["kind"] == "beam"]
        self.assertIn("prints two depths for this mark (24 in and 36 in), so none is given here", e[0]["height_status"])
        self.assertNotIn("no depth printed", "".join(e[0]["height_status"]))

    def test_every_element_is_inside_its_level_and_the_outline(self):
        js, _b = M.read_glb(self.m["glb"])
        lv = M.resolve_levels(LEVELS)["levels"]
        o = js["asset"]["extras"]["outline_ft"]
        for n in M.element_nodes(js):
            lo, hi = M.node_bounds(js, n)
            L = lv[n["extras"]["level"]]
            self.assertGreaterEqual(float(lo[1]), L["bottom"] - (1.0 if n["extras"]["kind"] == "floor slab" else 1e-4))       # a slab lies under its floor's line
            self.assertLessEqual(float(hi[1]), L["top"] + 1e-4)
            if n["extras"]["kind"] == "wall":
                self.assertGreaterEqual(float(lo[0]), o["x0"] - 1.0)
                self.assertLessEqual(float(hi[0]), o["x1"] + 1.0)
                self.assertGreaterEqual(float(lo[2]), o["z0"] - 1.0)
                self.assertLessEqual(float(hi[2]), o["z1"] + 1.0)

    def test_a_level_is_stacked_by_its_registered_offset(self):
        # FLOOR_2's plan is offset (18, -9) pt from the base: the same post
        # drawn at the same page point stands 1 ft east and 0.5 ft south-ward
        js, _b = M.read_glb(self.m["glb"])
        pos = {n["extras"]["level"]: M.node_bounds(js, n)[0] for n in M.element_nodes(js)
               if n["extras"]["kind"] == "structural post"}
        self.assertAlmostEqual(float(pos["FLOOR_1"][0] - pos["FLOOR_2"][0]), 1.0, places=3)
        self.assertAlmostEqual(float(pos["FLOOR_1"][2] - pos["FLOOR_2"][2]), -0.5, places=3)

    def test_closed_solids_have_positive_volume(self):
        m = M.Mesh()
        m.box(0, 2, 0, 3, 0, 4)
        self.assertAlmostEqual(M._signed_volume(m), 24.0, places=6)
        c = M.Mesh()
        c.cylinder(0, 0, 1, 0, 2)
        self.assertGreater(M._signed_volume(c), 5.5)

    def test_the_file_is_one_track_and_says_so(self):
        js, _b = M.read_glb(self.m["glb"])
        self.assertEqual(js["asset"]["extras"]["track"], "filed")
        self.assertTrue(js["asset"]["extras"]["tracks_never_summed"])


def stair_label(i, level, box, name="STAIR", track="filed"):
    """An area row that names a stair: the printed label and its box (the only stair data a row stores)."""
    r = area(i, level, box, track)
    r["_id"] = f"st{i}{level}{track}"
    r["unit"] = None
    r["payload"]["scope"] = "room"
    r["payload"]["name"] = name
    return r


#: FLOOR_2's plan is offset (18, -9) pt from the base plan (REGS), so the same registered position
#: is the base box moved by that much on FLOOR_2.
F1_BOX = (500, 500, 560, 520)


def f2_box(dx_pt=0.0, dy_pt=0.0):
    return (F1_BOX[0] + 18 + dx_pt, F1_BOX[1] - 9 + dy_pt, F1_BOX[2] + 18 + dx_pt, F1_BOX[3] - 9 + dy_pt)


def with_stairs(*labels):
    def mutate(_W, _S, _K, A):
        A.extend(labels)
    return mutate


def stairs_of(m):
    return [e for e in m["elements"] if e["kind"] == "stair"]


def stair_refusals(m):
    return [r for r in m["refused_detail"] if r["kind"] == "stair"]


class Stairs(unittest.TestCase):
    """A stair shaft is drawn only where the stored rows PROVE the stair on both floors at one
    registered position (within plan_registration.TOL_WALL_SIDE_IN, the tolerance two floors' readings
    of one stack must agree within). Otherwise nothing is drawn and the stair is named in the refused list."""

    def test_the_version_says_the_file_can_now_hold_stairs(self):
        self.assertGreaterEqual(M.MODEL_VERSION, 3)      # 3 added stairs; 4 (doors, every wall read) keeps them

    def test_the_tolerance_is_the_registration_one_not_a_new_number(self):
        from lib import plan_registration as R
        self.assertEqual(M.STAIR_AGREE_IN, R.TOL_WALL_SIDE_IN)

    def test_a_stair_on_both_floors_at_one_position_is_a_shaft_floor_to_floor(self):
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX), stair_label(1, "FLOOR_2", f2_box())))
        self.assertEqual(m["status"], "ready", m["reason"])
        (e,) = stairs_of(m)
        self.assertEqual((e["level"], e["level_to"]), ("FLOOR_1", "FLOOR_2"))
        self.assertAlmostEqual(e["z_bottom_ft"], 100.0)
        self.assertAlmostEqual(e["z_top_ft"], 112.5)
        self.assertEqual(stair_refusals(m), [])
        self.assertEqual(m["counts"]["stair"], 1)
        self.assertIn("stair", M.COLOURS)
        self.assertNotIn(M.COLOURS["stair"], [v for k, v in M.COLOURS.items() if k != "stair"])
        js, _b = M.read_glb(m["glb"])
        (n,) = [x for x in M.element_nodes(js) if x["extras"]["kind"] == "stair"]
        lo, hi = M.node_bounds(js, n)
        self.assertAlmostEqual(float(lo[1]), 100.0, places=3)
        self.assertAlmostEqual(float(hi[1]), 112.5, places=3)
        self.assertIn("size is not read", n["extras"]["footprint_basis"])

    def test_the_marker_is_a_thin_pole_and_two_discs_whose_size_says_nothing_about_the_stair(self):
        # a big label box and a small one give the same marker: its size is not read from the drawing
        big = stair_label(1, "FLOOR_1", (500, 500, 700, 600))
        big2 = stair_label(1, "FLOOR_2", (518, 491, 718, 591))
        m = build(mutate=with_stairs(big, big2))
        js, _b = M.read_glb(m["glb"])
        (n,) = [x for x in M.element_nodes(js) if x["extras"]["kind"] == "stair"]
        lo, hi = M.node_bounds(js, n)
        self.assertAlmostEqual(float(hi[0] - lo[0]), 2 * M.STAIR_DISC_R_FT, places=2)
        self.assertAlmostEqual(float(hi[2] - lo[2]), 2 * M.STAIR_DISC_R_FT, places=2)
        self.assertAlmostEqual(M.STAIR_POLE_R_FT, 0.2)

    def test_the_label_box_is_not_called_the_stairs_outline(self):
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX), stair_label(1, "FLOOR_2", f2_box())))
        js, _b = M.read_glb(m["glb"])
        (n,) = [x for x in M.element_nodes(js) if x["extras"]["kind"] == "stair"]
        self.assertIn("label", n["extras"]["footprint_basis"])
        self.assertIn("no steps or landings", n["extras"]["height_status"])
        self.assertIsNone(n["extras"]["wall_type"])

    def test_a_stair_two_floors_up_the_same_column_makes_a_shaft_per_floor(self):
        f3 = (F1_BOX[0], F1_BOX[1], F1_BOX[2], F1_BOX[3])        # FLOOR_3 is registered at (0, 0)
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX), stair_label(1, "FLOOR_2", f2_box()),
                                     stair_label(1, "FLOOR_3", f3)))
        self.assertEqual(sorted((e["level"], e["level_to"]) for e in stairs_of(m)),
                         [("FLOOR_1", "FLOOR_2"), ("FLOOR_2", "FLOOR_3")])
        self.assertEqual({e["label"] for e in stairs_of(m)}, {"stair 1"})
        self.assertEqual(len({e["id"] for e in stairs_of(m)}), 2)

    def test_a_position_within_the_tolerance_still_counts(self):
        # 2 pt at 18 pt/ft = 1.33 in, under the 2 in tolerance
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX), stair_label(1, "FLOOR_2", f2_box(2.0, 0.0))))
        self.assertEqual(len(stairs_of(m)), 1)

    def test_the_wrong_position_draws_nothing_and_is_refused_with_the_distance(self):
        # 6 pt = 4 in, over the 2 in tolerance
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX), stair_label(1, "FLOOR_2", f2_box(6.0, 0.0))))
        self.assertEqual(stairs_of(m), [])
        rs = stair_refusals(m)
        self.assertEqual(len(rs), 2)                             # each floor's label is named
        self.assertTrue(all("4.0 in" in r["why"] and "2 in" in r["why"] for r in rs), rs)
        grouped = [g for g in m["refused"] if "stair" in g["what"]]
        self.assertTrue(grouped)

    def test_a_stair_on_one_floor_only_draws_nothing_and_is_refused(self):
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX)))
        self.assertEqual(stairs_of(m), [])
        (r,) = stair_refusals(m)
        self.assertIn("only one floor", r["why"])

    def test_the_top_floor_stair_of_a_proven_run_is_not_refused(self):
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_2", f2_box()),
                                     stair_label(1, "FLOOR_3", F1_BOX)))
        self.assertEqual(len(stairs_of(m)), 1)
        self.assertEqual(stair_refusals(m), [])

    def test_a_word_that_only_starts_like_stair_is_no_stair(self):
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX, name="STAIRWELL LOBBY"),
                                     stair_label(2, "FLOOR_1", F1_BOX, name="MAIN STAIR HALL")))
        self.assertEqual(stairs_of(m), [])
        self.assertEqual(stair_refusals(m), [])

    def test_the_area_label_is_still_drawn_and_every_row_still_counts_once(self):
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX), stair_label(1, "FLOOR_2", f2_box())))
        self.assertEqual(m["rows"]["areas"]["rows"], 3)
        self.assertEqual(m["rows"]["areas"]["drawn"], 3)
        self.assertEqual(m["stairs"], {"candidates": 2, "shafts": 1, "refused": 0, "tread_nodes": 0, "columns": 1})
        self.assertEqual(len(m["elements"]), sum(c["drawn"] for c in m["rows"].values()) + m["stairs"]["shafts"] + m["counts"].get("floor slab", 0))
        self.assertEqual(len({e["id"] for e in m["elements"]}), len(m["elements"]))

    def test_a_stair_on_a_sheet_that_does_not_register_is_never_placed_approximately(self):
        regs = [r for r in REGS if r["level"] != "FLOOR_2"] + [reg("FLOOR_2", usable=False, refused="no")]
        m = build(regs=regs, mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX), stair_label(1, "FLOOR_2", f2_box())))
        self.assertEqual(stairs_of(m), [])

    def test_two_stairs_close_enough_to_be_either_are_not_picked_between(self):
        m = build(mutate=with_stairs(stair_label(1, "FLOOR_1", F1_BOX), stair_label(1, "FLOOR_2", f2_box()),
                                     stair_label(2, "FLOOR_2", f2_box(1.0, 0.0))))
        self.assertEqual(stairs_of(m), [])
        self.assertTrue(any("more than one" in r["why"] for r in stair_refusals(m)))


class StatedTableRows(unittest.TestCase):
    def test_a_figure_read_from_the_apartment_table_is_not_drawn_at_the_table(self):
        def mark(W, S, K, A):
            A[0]["payload"]["stated_by"] = ["Light & Air table", "plan label"]
        base, m = build(), build(mutate=mark)
        self.assertEqual(m["rows"]["areas"]["drawn"], base["rows"]["areas"]["drawn"] - 1)
        self.assertTrue(any("apartment table" in r["why"] for r in m["refused_detail"]))


class Refusals(unittest.TestCase):
    def test_a_project_with_no_levels_gets_no_model_and_the_reason(self):
        m = build(level=None)
        self.assertEqual(m["status"], "refused")
        self.assertIsNone(m["glb"])
        self.assertIn("no level marks", m["reason"])

    def test_a_sheet_that_does_not_register_is_left_out_and_listed(self):
        regs = [reg("FLOOR_1", base=True), reg("FLOOR_2"),
                reg("FLOOR_3", usable=False, refused="two peaks tie: 40 anchors and 40")]
        m = build(regs=regs)
        self.assertEqual(m["status"], "ready")
        self.assertFalse([e for e in m["elements"] if e["level"] == "FLOOR_3"])
        why = [r for r in m["refused"] if "does not register" in r["why"]]
        self.assertTrue(why)
        self.assertIn("two peaks tie", why[0]["why"])
        self.assertIn("A-3", " ".join(r["what"] for r in why))
        # nothing of that sheet is in the file, not even approximately
        js, _b = M.read_glb(m["glb"])
        self.assertFalse([n for n in M.element_nodes(js) if n["extras"]["level"] == "FLOOR_3"])
        # and the rows reconcile: drawn + refused = rows
        for c in m["rows"].values():
            self.assertEqual(c["drawn"] + c["refused"], c["rows"])

    def test_a_sheet_with_no_stored_registration_is_refused_not_guessed(self):
        m = build(regs=[reg("FLOOR_1", base=True)])
        self.assertTrue(all(e["level"] == "FLOOR_1" for e in m["elements"]))
        self.assertTrue([r for r in m["refused"] if "no stored registration" in r["why"]])

    def test_no_registrations_at_all_is_a_named_refusal(self):
        m = build(regs=[])
        self.assertEqual(m["status"], "refused")
        self.assertIn("model step", m["reason"])

    def test_a_scale_that_differs_from_the_base_is_refused(self):
        def mut(W, S, K, A):
            for w in W:
                if w["page_id"] == "p3":
                    w["payload"]["scale_text"] = '3/16" = 1\'-0"'
        m = build(mutate=mut)
        self.assertFalse([e for e in m["elements"] if e["level"] == "FLOOR_3" and e["kind"] != "wall"])
        self.assertTrue([r for r in m["refused"] if "not the base plan's" in r["why"] or "scale" in r["why"]])

    def test_a_level_with_no_mark_above_it_is_refused(self):
        lv = copy.deepcopy(LEVELS)
        lv["payload"]["levels"] = lv["payload"]["levels"][:3]       # the roof mark is gone: no top for FLOOR_3
        m = build(level=lv)
        self.assertFalse([e for e in m["elements"] if e["level"] == "FLOOR_3"])
        self.assertTrue([r for r in m["refused"] if "no height was read on the drawings for the 3rd floor" in r["why"]])

    def test_a_below_slab_stack_and_a_refused_placement_are_listed(self):
        def mut(W, S, K, A):
            K.append(dict(K[0], _id="kb", level="BELOW_SLAB"))
            S.append(dict(S[0], _id="sx", placement="refused", polygon_a=None, refused="registration not usable"))
        m = build(mutate=mut)
        whys = " | ".join(r["why"] for r in m["refused"])
        self.assertIn("below the slab", whys)
        self.assertIn("registration not usable", whys)

    def test_the_tracks_are_built_apart_and_never_summed(self):
        W, S, K, A = rows("filed")
        W2, S2, K2, A2 = rows("post_co")
        out = M.build_all(wall_rows=W + W2, structure_rows=S + S2, stack_rows=K + K2, area_rows=A + A2,
                          level_records={"filed": LEVELS, "post_co": LEVELS},
                          registrations=REGS + [dict(r, track="post_co") for r in REGS])
        self.assertEqual(sorted(out), ["filed", "post_co"])
        self.assertEqual(out["filed"]["counts"], out["post_co"]["counts"])
        self.assertEqual(out["filed"]["rows"]["walls"]["rows"], len(W))
        ids = {e["id"] for e in out["filed"]["elements"]} & {e["id"] for e in out["post_co"]["elements"]}
        self.assertFalse(ids)
        s = M.summary(out, "p1")
        self.assertEqual(s["status"], "ready")
        self.assertEqual({t["track"] for t in s["tracks"]}, {"filed", "post_co"})
        self.assertEqual(set(s["tracks"][0]), {"track", "label", "url", "elements", "refused", "heights_basis", "levels", "not_drawn", "scale", "typical", "alone",
                                                "bytes", "floor_plans", "door_marks", "systems", "drops", "no_room_to_fall", "ceiling", "passes_through", "not_crossed"})
        self.assertEqual(s["tracks"][0]["bytes"], len(out[s["tracks"][0]["track"]]["glb"]))
        self.assertTrue(s["tracks"][0]["url"].split("?v=")[0].endswith("/plan-model3d/filed.glb"))

    def test_summary_is_not_ready_with_the_reasons_when_no_track_can_be_built(self):
        W, S, K, A = rows("filed")
        out = M.build_all(wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A,
                          level_records={"filed": None}, registrations=REGS)
        s = M.summary(out, "p1")
        self.assertEqual(s["status"], "not_ready")
        self.assertIn("no level marks", s["reason"])
        self.assertEqual(s["tracks"], [])


class ConfirmedFloorToFloor(unittest.TestCase):
    """The operator's confirmed floor-to-floor height, against the printed marks."""
    OK = {"inches": 150.0, "confirmed_by": "A. Operator", "confirmed_at": "2026-12-14"}

    def test_a_confirmed_value_that_agrees_with_the_marks_is_named_in_the_basis(self):
        m = build(ftf=self.OK)
        self.assertEqual(m["status"], "ready")
        self.assertIn("Floor to floor, printed on", m["heights_basis"])
        self.assertIn("confirmed by A. Operator", m["heights_basis"])
        self.assertIn("not a clear wall height", m["heights_basis"])
        w = [e for e in m["elements"] if e["kind"] == "wall"][0]
        self.assertIn("floor to floor", w["height_status"])
        self.assertNotIn("height not confirmed", "".join(w["height_status"]))
        self.assertFalse(w["height_confirmed"])             # still no clear wall height

    def test_a_confirmed_value_that_disagrees_refuses_and_gives_both(self):
        m = build(ftf=dict(self.OK, inches=120.0))
        self.assertEqual(m["status"], "refused")
        self.assertIn("120 in", m["reason"])
        self.assertIn("150 in", m["reason"])
        self.assertIsNone(m["glb"])

    def test_unset_keeps_height_not_confirmed(self):
        m = build(ftf=None)
        self.assertIn("height not confirmed", [e for e in m["elements"] if e["kind"] == "wall"][0]["height_status"])
        self.assertNotIn("Floor to floor", "".join(m["heights_basis"]))

    def test_the_setting_is_read_defensively(self):
        self.assertIsNone(M.read_floor_to_floor(None))
        self.assertIsNone(M.read_floor_to_floor({"plan_settings": {"floor_to_floor_in": "abc"}}))
        self.assertIsNone(M.read_floor_to_floor({"plan_settings": {}}))
        self.assertIsNone(M.read_floor_to_floor({"floor_to_floor_in": 0}))
        got = M.read_floor_to_floor({"plan_settings": {"floor_to_floor_in": "120", "confirmed_by": {"name": "N"}}})
        self.assertEqual((got["inches"], got["confirmed_by"]), (120.0, "N"))
        self.assertEqual(M.read_floor_to_floor({"floor_to_floor_in": 120})["inches"], 120.0)


class Pairs(unittest.TestCase):
    """A structure or stack element also rests on the S->A / P->A registration stored on its row:
    the shared confidence floors are applied to it, failing closed; the model step does not re-register it."""

    def _structure_post_count(self, m, level):
        return len([e for e in m["elements"] if e["level"] == level and e["kind"] == "structural post"])

    def _with(self, **change):
        def mutate(W, S, K, A):
            for r in S:
                if r["level"] == "FLOOR_2" and r["element"] == "post":
                    r["registration"] = dict(r["registration"], **change)
        return build(mutate=mutate)

    def test_a_row_under_the_anchor_fraction_floor_is_left_out(self):
        m = self._with(best_peak_anchors=40, margin=2.5)       # 40 of 500 corners = 0.08
        self.assertEqual(self._structure_post_count(m, "FLOOR_2"), 0)
        self.assertEqual(self._structure_post_count(m, "FLOOR_1"), 1)
        self.assertTrue([r for r in m["refused"] if "anchor fraction 0.080" in r["why"]])

    def test_a_row_written_before_the_floors_is_refused_with_run_the_pass_again(self):
        m = self._with(corners_arch=None, corners_other=None)
        self.assertEqual(self._structure_post_count(m, "FLOOR_2"), 0)
        self.assertTrue([r for r in m["refused"] if "run the pass again" in r["why"]])

    def test_an_unusable_row_registration_is_refused(self):
        m = self._with(usable=False, refused="two peaks tie")
        self.assertEqual(self._structure_post_count(m, "FLOOR_2"), 0)
        self.assertTrue([r for r in m["refused"] if "two peaks tie" in r["why"]])

    def test_a_thin_margin_is_refused(self):
        m = self._with(margin=1.1)
        self.assertEqual(self._structure_post_count(m, "FLOOR_2"), 0)

    def test_a_stack_row_is_held_to_the_same_floors(self):
        def mutate(W, S, K, A):
            K[0]["registration"] = dict(K[0]["registration"], corners_arch=None, corners_other=None)
        m = build(mutate=mutate)
        self.assertFalse([e for e in m["elements"] if e["kind"] == "plumbing stack" and e["level"] == "FLOOR_1"])
        self.assertTrue([e for e in m["elements"] if e["kind"] == "plumbing stack" and e["level"] == "FLOOR_3"])


class PassStep(unittest.TestCase):
    """registration_rows: the base plan is the lowest numbered floor with a zero
    offset; every other plan gets register_offset's answer, refused or not."""

    def test_rows_for_each_level_with_the_one_offset_rule(self):
        W, S, K, A = rows()
        for r in W:
            r["file_id"], r["file_name"], r["page_number"] = "f1", "set.pdf", 1

        class Page:
            def close(self):
                pass
        calls = []

        def fake_register(base, other, **kw):
            calls.append((base["name"], other["name"]))
            if other["name"].endswith("p3"):
                return {"usable": False, "dx": 1.0, "dy": 2.0, "refused": "two peaks tie", "anchors": 9}
            return {"usable": True, "dx": 5.0, "dy": -3.0, "anchors": 90, "margin": 2.1}
        with patch("lib.plan_sheet.load_sheet", lambda pg: {"name": pg.pid}), \
                patch("lib.plan_sheet.register_offset", fake_register):
            def opener(pg):
                p = Page()
                p.pid = pg["page_id"]
                return p
            out = M.registration_rows(W + S + K, opener, project_id="proj", company_id="co")
        self.assertEqual({r["record_type"] for r in out}, {M.RECORD_REGISTRATION})   # only the A-to-A step is computed here
        self.assertEqual(calls, [("p1", "p2"), ("p1", "p3"), ("p2", "p3")])       # each on the base once; what the base refuses is asked of the floor under it
        by = {r["page_id"]: r for r in out}
        self.assertTrue(by["p1"]["is_base"] and by["p1"]["usable"] and by["p1"]["dx"] == 0.0)
        self.assertEqual((by["p2"]["dx"], by["p2"]["dy"], by["p2"]["usable"]), (5.0, -3.0, True))
        self.assertFalse(by["p3"]["usable"])
        self.assertEqual(by["p3"]["refused"], "two peaks tie")
        self.assertEqual(calls[:2], [("p1", "p2"), ("p1", "p3")])
        self.assertTrue(all(r["record_type"] == M.RECORD_REGISTRATION and r["track"] == "filed" for r in out))


class Route(unittest.TestCase):
    """The contract, through the app: GET plan-model3d and the .glb."""

    def _client(self, inputs):
        import server
        from fastapi.testclient import TestClient

        async def _user():
            return {"_id": "u1", "id": "u1", "role": "admin", "company_id": "co_a",
                    "account_status": "approved", "full_name": "T", "assigned_projects": []}

        async def _inputs(pid):
            return inputs
        server.app.dependency_overrides[server.get_current_user] = _user
        self.addCleanup(server.app.dependency_overrides.clear)
        p = patch.object(server, "_model3d_inputs", _inputs)
        p.start()
        self.addCleanup(p.stop)
        q = patch.object(server, "_assert_project_access", lambda pid, user: _ok())
        q.start()
        self.addCleanup(q.stop)
        async def _nothing_unread(pid):
            return []
        r = patch.object(server, "_sheet_not_read_items", _nothing_unread)
        r.start()
        self.addCleanup(r.stop)
        # the routes keep the built file against its stored inputs (test_plan_model3d_served_from_store.py): none here
        from async_fake_mongo import AsyncFakeDB
        d = patch.object(server, "db", AsyncFakeDB())
        d.start()
        self.addCleanup(d.stop)
        server._MODEL3D_SERVED.clear()
        self.addCleanup(server._MODEL3D_SERVED.clear)
        server._NOT_READ_SERVED.clear()
        self.addCleanup(server._NOT_READ_SERVED.clear)
        return TestClient(server.app)

    def _inputs(self, levels=LEVELS):
        W, S, K, A = rows()
        return {"walls": W, "structure": S, "stacks": K, "areas": A, "registrations": REGS,
                "levels": {"filed": levels, "post_co": None}, "wall_heights": {}}

    def test_contract_and_file(self):
        c = self._client(self._inputs())
        r = c.get("/api/projects/p1/plan-model3d")
        self.assertEqual(r.status_code, 200, r.text)
        j = r.json()
        self.assertEqual(j["status"], "ready")
        self.assertEqual([t["track"] for t in j["tracks"]], ["filed"])      # post_co has no rows
        t = j["tracks"][0]
        self.assertRegex(t["url"], r"^/api/projects/p1/plan-model3d/filed\.glb\?v=[0-9a-f]{16}$")
        self.assertIn("wall", t["elements"])
        g = c.get(t["url"])
        self.assertEqual(g.status_code, 200)
        self.assertEqual(g.headers["content-type"], "model/gltf-binary")
        js, _b = M.read_glb(g.content)
        self.assertEqual(len(M.element_nodes(js)), sum(t["elements"].values()))
        self.assertEqual(g.headers.get("content-encoding"), "gzip")          # squeezed for whoever can read it
        plain = c.get(t["url"], headers={"accept-encoding": "identity"})
        self.assertIsNone(plain.headers.get("content-encoding"))
        self.assertEqual(plain.content, g.content)
        self.assertEqual(t["bytes"], len(g.content))
        self.assertEqual(c.get("/api/projects/p1/plan-model3d/post_co.glb").status_code, 404)
        self.assertEqual(c.get("/api/projects/p1/plan-model3d/other.glb").status_code, 404)

    def test_opening_builds_the_model_once_and_the_file_may_be_kept(self):
        import server
        built = []
        real = server._model3d_build

        async def counted(pid):
            built.append(1)
            return await real(pid)

        async def of_these(_pid):
            return repr(inputs)
        inputs = self._inputs()
        c = self._client(inputs)
        with patch.object(server, "_model3d_build", counted), patch.object(server, "_model3d_fingerprint", of_these):
            t = c.get("/api/projects/p1/plan-model3d").json()["tracks"][0]
            g = c.get(t["url"])
            self.assertEqual(g.headers["cache-control"], "private, max-age=31536000, immutable")
            c.get("/api/projects/p1/plan-model3d")
            c.get(t["url"])
            self.assertEqual(len(built), 1)                               # twice per open before this
            # without its name, or with an old one, the newest file comes and is not kept by the browser
            for u in ("/api/projects/p1/plan-model3d/filed.glb", "/api/projects/p1/plan-model3d/filed.glb?v=" + "0" * 16):
                r = c.get(u)
                self.assertEqual((r.headers["cache-control"], r.content), ("private, no-cache", g.content))
            # the drawings are read again and one wall is gone: the very next look builds again, and the file has another name
            inputs["walls"] = inputs["walls"][1:]
            t2 = c.get("/api/projects/p1/plan-model3d").json()["tracks"][0]
            self.assertEqual(len(built), 2)
            self.assertNotEqual(t2["url"], t["url"])
            self.assertNotEqual(c.get(t2["url"]).content, g.content)

    def test_every_wall_and_column_that_stands_on_the_plan_is_handed_to_the_look(self):
        W, S, K, A = rows()
        m = M.build_track("filed", wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A, level_record=LEVELS, registrations=REGS)
        kinds = [e["kind"] for e in m["elements"] if e["kind"] in M._STANDS and e["status"] != "window" and not e.get("above_opening")]
        self.assertEqual(sum(len(v) for v in m["solids"].values()), len(kinds))
        self.assertTrue(kinds)
        o = m["outline_ft"]
        for v in m["solids"].values():
            for x0, z0, x1, z1 in v:
                self.assertTrue(o["x0"] - 1.5 <= x0 < x1 <= o["x1"] + 1.5 and o["z0"] - 1.5 <= z0 < z1 <= o["z1"] + 1.5)

    def test_not_ready_names_the_reason(self):
        c = self._client(self._inputs(levels=None))
        j = c.get("/api/projects/p1/plan-model3d").json()
        self.assertEqual(j["status"], "not_ready")
        self.assertIn("no level marks", j["reason"])
        r = c.get("/api/projects/p1/plan-model3d/filed.glb")
        self.assertEqual(r.status_code, 404)
        self.assertIn("no level marks", r.json()["detail"])


# ── a LAYERLESS set: no wall row anywhere, so the scale is the one the stairs were measured at ──

SCALE_316 = '3/16" = 1\'-0"'      # 13.5 pt per foot (a different scale from the walled fixture's 18)


def stair_row(level, rect, scale_text=SCALE_316, verified=True, basis="verified", kind="stair"):
    pid, sn, title = PAGES[level]
    x0, y0, x1, y1 = rect
    return {"_id": f"sr-{level}-{scale_text}-{verified}-{x0}", "record_type": "stair", "page_id": pid,
            "sheet_number": sn, "sheet_title": title, "track": "filed", "status": "read",
            "payload": {"kind": kind, "track": "filed", "floor": level, "stair_id": None, "id_text": "STAIRS",
                        "id_conflict": None, "outline": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]],
                        "treads": [], "labels": [], "flights": [], "direction": "up",
                        "scale_text": scale_text, "ppi": 1.125, "scale_verified": verified, "scale_basis": basis}}


def layerless(stairs, areas, regs=None, level=LEVELS):
    return M.build_track("filed", wall_rows=[], structure_rows=[], stack_rows=[], area_rows=areas,
                         level_record=level, registrations=regs if regs is not None else REGS,
                         stair_rows=stairs)


L_STAIR_F1 = (300, 300, 340.5, 340.5)                                   # 3 ft x 3 ft at 13.5 pt/ft
L_STAIR_F2 = (300 + 18, 300 - 9, 340.5 + 18, 340.5 - 9)                 # FLOOR_2 is registered at (18, -9)


class LayerlessScale(unittest.TestCase):
    """No wall row = no wall scale. The model then takes the scale the stairs were MEASURED at (plan_stairs
    scale_verified: the printed note agreed with the drawing's own dimensions), and never a guess."""

    def good(self):
        return ([stair_row("FLOOR_1", L_STAIR_F1), stair_row("FLOOR_2", L_STAIR_F2)],
                [area(1, "FLOOR_1", (500, 500, 560, 520)), area(2, "FLOOR_2", (518, 491, 578, 511))])

    def test_a_layerless_set_gets_the_scale_its_stairs_were_verified_at(self):
        st, ar = self.good()
        m = layerless(st, ar)
        self.assertEqual(m["status"], "ready", m["reason"])
        self.assertAlmostEqual(m["scale"]["pt_per_ft"], 13.5)
        self.assertEqual(m["scale"]["source"], "stairs")

    def test_the_stair_is_sized_at_that_scale_not_at_a_guessed_quarter_inch(self):
        st, ar = self.good()
        m = layerless(st, ar)
        (e,) = [x for x in m["elements"] if x["kind"] == "stair"]
        js, _b = M.read_glb(m["glb"])
        (n,) = [x for x in M.element_nodes(js) if x["extras"]["kind"] == "stair"]
        lo, hi = M.node_bounds(js, n)
        self.assertAlmostEqual(float(hi[0] - lo[0]), 3.0, places=2)        # 40.5 pt / 13.5 = 3 ft; 18 pt/ft would say 2.25
        self.assertAlmostEqual(float(hi[2] - lo[2]), 3.0, places=2)
        self.assertEqual((e["level"], e["level_to"]), ("FLOOR_1", "FLOOR_2"))

    def test_the_stacked_shaft_sits_over_itself_floor_to_floor(self):
        st, ar = self.good()
        m = layerless(st, ar)
        js, _b = M.read_glb(m["glb"])
        (n,) = [x for x in M.element_nodes(js) if x["extras"]["kind"] == "stair"]
        lo, hi = M.node_bounds(js, n)
        self.assertAlmostEqual(float(lo[1]), 100.0, places=3)
        self.assertAlmostEqual(float(hi[1]), 112.5, places=3)

    def test_printed_rooms_with_a_position_are_drawn_and_no_wall_is(self):
        st, ar = self.good()
        m = layerless(st, ar)
        self.assertEqual(m["counts"].get("area label"), 2)
        self.assertNotIn("wall", m["counts"])

    def test_a_printed_note_the_drawing_did_not_verify_is_no_scale(self):
        st = [stair_row("FLOOR_1", L_STAIR_F1, verified=False, basis="printed note, not verified by the drawing's dimensions"),
              stair_row("FLOOR_2", L_STAIR_F2, verified=False, basis="printed note, not verified by the drawing's dimensions")]
        m = layerless(st, self.good()[1])
        self.assertEqual(m["status"], "refused")
        self.assertIn("no single scale proven against the drawing", m["reason"])
        self.assertIsNone(m["glb"])

    def test_no_stair_and_no_wall_means_no_scale_and_no_model(self):
        m = layerless([], self.good()[1])
        self.assertEqual(m["status"], "refused")
        self.assertIn("no single scale proven against the drawing", m["reason"])

    def test_two_verified_scales_on_the_base_sheet_are_no_single_scale(self):
        st, ar = self.good()
        st.append(stair_row("FLOOR_1", (700, 300, 740, 340), scale_text='1/4" = 1\'-0"'))
        m = layerless(st, ar)
        self.assertEqual(m["status"], "refused")
        self.assertIn("no single scale proven against the drawing", m["reason"])

    def test_a_floor_whose_scale_differs_from_the_base_is_refused_by_name_not_drawn(self):
        st, ar = self.good()
        st[1] = stair_row("FLOOR_2", L_STAIR_F2, scale_text='1/4" = 1\'-0"')
        m = layerless(st, ar)
        self.assertEqual(m["status"], "ready", m["reason"])
        whys = " ".join(r["why"] for r in m["refused_detail"])
        self.assertIn("is not the base plan's", whys)
        self.assertEqual([e for e in m["elements"] if e["kind"] == "area" and e["level"] == "FLOOR_2"], [])

    def test_a_floor_with_no_verified_scale_draws_nothing_and_says_so(self):
        st, ar = self.good()
        m = layerless(st[:1], ar)
        self.assertEqual([e for e in m["elements"] if e["level"] == "FLOOR_2"], [])
        self.assertIn("the sheet prints no single scale", " ".join(r["why"] for r in m["refused_detail"]))

    def test_a_wall_scale_still_wins_where_walls_are_read(self):
        # the walled fixture (18 pt/ft) plus a verified stair row at another scale on the same page: walls decide
        W, S, K, A = rows()
        st = [stair_row("FLOOR_1", L_STAIR_F1), stair_row("FLOOR_2", L_STAIR_F2)]
        m = M.build_track("filed", wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A, level_record=LEVELS,
                          registrations=REGS, stair_rows=st)
        self.assertEqual(m["status"], "ready", m["reason"])
        self.assertAlmostEqual(m["scale"]["pt_per_ft"], 18.0)
        self.assertEqual(m["scale"]["source"], "walls")

    def refused_sheet(self, level, why="no wall layer on this sheet"):
        pid, sn, title = PAGES[level]
        return {"_id": f"rs{level}", "record_type": "wall", "status": "refused", "sheet_number": sn, "page_id": pid,
                "payload": {"kind": "refused_sheet", "track": "filed", "floor": level, "why": why}}

    def build_with_walls(self, wall_rows):
        st, ar = self.good()
        return M.build_track("filed", wall_rows=wall_rows, structure_rows=[], stack_rows=[], area_rows=ar,
                             level_record=LEVELS, registrations=REGS, stair_rows=st)

    def test_the_model_says_walls_are_not_drawn_and_why_when_the_sheets_have_no_wall_layer(self):
        m = self.build_with_walls([self.refused_sheet("FLOOR_1"), self.refused_sheet("FLOOR_2")])
        self.assertEqual(m["status"], "ready", m["reason"])
        (w,) = [x for x in m["not_drawn"] if x["kind"] == "wall"]
        self.assertEqual(w["what"], "Walls")
        self.assertEqual(w["why"], "these drawings do not tell walls from other lines, so we could not read them")

    def test_a_wall_refusal_for_another_reason_is_named_as_it_is_not_as_no_layer(self):
        m = self.build_with_walls([self.refused_sheet("FLOOR_1", "no wall legend on this sheet")])
        (w,) = [x for x in m["not_drawn"] if x["kind"] == "wall"]
        self.assertIn("no wall legend on this sheet", w["why"])
        self.assertNotIn("do not tell walls", "".join(w["why"]))

    def test_no_wall_row_at_all_is_said_without_a_reason_that_was_not_read(self):
        (w,) = [x for x in self.build_with_walls([])["not_drawn"] if x["kind"] == "wall"]
        self.assertEqual(w["why"], "no wall could be read from these drawings")

    def test_a_model_that_draws_walls_does_not_say_walls_are_missing(self):
        W, S, K, A = rows()
        m = M.build_track("filed", wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A, level_record=LEVELS,
                          registrations=REGS)
        self.assertEqual([x for x in m["not_drawn"] if x["kind"] == "wall"], [])
        self.assertEqual([x["kind"] for x in m["not_drawn"]], ["stair", "sprinkler run", "electric run"])     # no sheet of these was read

    def test_strong_walls_alone_are_not_the_rooms_walls_and_doors_windows_and_pipes_are_owned_up_to(self):
        why = [self.refused_sheet("FLOOR_1")]
        rows_ = {r["kind"]: r for r in M.not_drawn({"shear wall": 70, "column": 235}, why, [{"element": "shear_wall"}], [])}
        self.assertEqual(list(rows_), ["wall", "door", "stack"])
        self.assertEqual(rows_["wall"]["what"], "Room walls")
        self.assertIn("do not tell walls from other lines", rows_["wall"]["why"])
        self.assertEqual(rows_["door"]["what"], "Doors and windows")
        self.assertEqual(rows_["stack"]["what"], "Pipes")
        self.assertIn("no plumbing drawing", rows_["stack"]["why"])
        placed = {r["kind"]: r for r in M.not_drawn({"wall": 3, "shear wall": 1, "column": 1}, [], [{}], [{"status": "located"}])}
        self.assertEqual(list(placed), ["stack"])
        self.assertNotIn("no plumbing drawing", "".join(placed["stack"]["why"]))
        self.assertEqual(M.not_drawn({"wall": 3, "beam": 1, "plumbing stack": 4}, [], [{}], [{}]), [])

    def test_the_route_summary_carries_what_is_not_drawn_and_the_scale_sentence(self):
        st, ar = self.good()
        m = layerless(st, ar)
        t = M.summary({"filed": m}, "p1")["tracks"][0]
        self.assertEqual([x["kind"] for x in t["not_drawn"]], ["wall", "door", "structure", "stack", "sprinkler run", "electric run"])
        self.assertIn("3/16", t["scale"])
        self.assertIn("agree", t["scale"])
        self.assertNotIn("1/4", "".join(t["scale"]))

    def test_the_top_of_a_run_is_named_when_the_floor_above_has_no_plan(self):
        st, ar = self.good()              # stairs on FLOOR_1 and FLOOR_2; FLOOR_3 is printed but has no plan row
        m = layerless(st, ar)
        top = [r for r in m["refused_detail"] if r["kind"] == "stair"]
        self.assertEqual(len(top), 1)
        self.assertEqual(top[0]["level"], "FLOOR_2")
        self.assertIn("floor 3 has no plan in the model", top[0]["why"])
        self.assertIn("nothing above floor 2 is drawn", top[0]["why"])
        self.assertNotIn("goes on up", "".join(top[0]["why"]))

    def test_nothing_is_said_when_the_floor_above_is_drawn(self):
        st, ar = self.good()
        st.append(stair_row("FLOOR_3", (300, 300, 340.5, 340.5)))          # a plan with a verified scale on FLOOR_3
        ar.append(area(3, "FLOOR_3", (500, 500, 560, 520)))
        m = layerless(st, ar)
        self.assertEqual([r for r in m["refused_detail"] if r["kind"] == "stair" and r["level"] == "FLOOR_2"], [])


class TypicalFloorSheet(unittest.TestCase):
    """One plan titled for several floors (payload.typical_levels) is stood on EACH floor it names, once per floor,
    and says so; it must register to the base plan like any other floor, or it is refused by name."""

    TREG = {"record_type": M.RECORD_REGISTRATION, "track": "filed", "page_id": "pT", "sheet_number": "A-T",
            "level": "FLOOR_2", "is_base": False, "usable": True, "dx": 18.0, "dy": -9.0, "refused": None,
            "model_version": M.MODEL_VERSION}

    def rows(self, reg=None):
        pid, sn = "pT", "A-T"
        base = {"sheet_number": sn, "sheet_title": "TYPICAL 2ND, 3RD FLOOR PLAN", "page_id": pid}
        ar = dict(base, _id="aT", record_type="area", status="agrees", unit="9A",
                  payload={"track": "filed", "printed_box": [518, 491, 578, 511], "scope": "apartment",
                           "typical_levels": ["2", "3"]})
        st = dict(base, _id="sT", record_type="stair", track="filed", status="read",
                  payload={"kind": "stair", "track": "filed", "stair_id": None, "id_text": "STAIRS", "id_conflict": None,
                           "outline": [[[318, 291], [358.5, 291], [358.5, 331.5], [318, 331.5]]], "treads": [],
                           "labels": [], "flights": [], "scale_text": SCALE_316, "ppi": 1.125, "scale_verified": True,
                           "typical_levels": ["2", "3"]})
        return ar, st, [r for r in REGS] + [reg or dict(self.TREG)]

    def build(self, reg=None):
        ar, st, regs = self.rows(reg)
        f1 = [stair_row("FLOOR_1", L_STAIR_F1)]
        return M.build_track("filed", wall_rows=[], structure_rows=[], stack_rows=[],
                             area_rows=[area(1, "FLOOR_1", (500, 500, 560, 520)), ar], level_record=LEVELS,
                             registrations=regs, stair_rows=f1 + [st])

    def test_the_typical_rows_stand_on_every_floor_the_title_names(self):
        m = self.build()
        self.assertEqual(m["status"], "ready", m["reason"])
        a = [e for e in m["elements"] if e["kind"] == "area label" and e["sheet"] == "A-T"]
        self.assertEqual(sorted(e["level"] for e in a), ["FLOOR_2", "FLOOR_3"])
        self.assertEqual(len({e["id"] for e in m["elements"]}), len(m["elements"]), "every element id is unique")
        for e in a:
            self.assertEqual(e["typical_note"], "floors 2 and 3 share one drawing")

    def test_the_typical_stair_makes_a_shaft_per_floor_and_carries_the_note(self):
        m = self.build()
        sh = sorted((e["level"], e["level_to"]) for e in m["elements"] if e["kind"] == "stair")
        self.assertEqual(sh, [("FLOOR_1", "FLOOR_2"), ("FLOOR_2", "FLOOR_3")])
        self.assertTrue(all("share one drawing" in e.get("typical_note", "")
                            for e in m["elements"] if e["kind"] == "stair" and e["level"] == "FLOOR_2"))

    def test_a_typical_sheet_that_does_not_register_is_refused_by_name_on_every_floor_it_names(self):
        m = self.build(dict(self.TREG, usable=False, refused="registration not confident: anchor fraction 0.05"))
        self.assertEqual([e for e in m["elements"] if e["sheet"] == "A-T"], [])
        whys = [r["why"] for r in m["refused_detail"] if r["sheet"] == "A-T"]
        self.assertTrue(whys and all("does not register to the base plan" in w for w in whys), whys)

    def test_the_model_says_in_one_sentence_that_the_floors_share_one_plan(self):
        m = self.build()
        self.assertEqual(m["typical"], ["Floors 2 and 3 share one drawing, A-T. It is shown on each of them."])
        self.assertEqual(M.summary({"filed": m}, "p1")["tracks"][0]["typical"], m["typical"])

    def test_the_rows_are_counted_once_however_many_floors_they_stand_on(self):
        m = self.build()
        self.assertEqual(m["rows"]["areas"]["rows"], 2)
        self.assertEqual(m["rows"]["areas"]["drawn"], 2)
        self.assertEqual(m["rows"]["areas"]["refused"], 0)

    def test_a_list_that_is_not_plain_floor_numbers_is_not_expanded(self):
        self.assertEqual(M._levels_of({"record_type": "area", "sheet_title": "PROPOSED 1ST FLOOR PLAN",
                                       "payload": {"typical_levels": ["B", "3"]}}), ["FLOOR_1"])


async def _ok():
    return {"_id": "p1"}


if __name__ == "__main__":
    unittest.main()
