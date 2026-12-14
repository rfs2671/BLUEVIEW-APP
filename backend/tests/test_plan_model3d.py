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
            "registration": {"dx": 40.0, "dy": -20.0, "usable": True}}


def beam(i, level, poly, track="filed"):
    r = post(i, level, poly, track)
    r.update(element="beam", _id=f"b{i}{level}{track}")
    return r


def stack(i, level, x, y, track="filed"):
    pid, sn, title = PAGES[level]
    return {"_id": f"k{i}{level}{track}", "record_type": "stack", "track": track, "status": "located",
            "tag_id": f"S-{i}", "arch_sheet": sn, "arch_page_id": pid,
            "plumbing_page_id": "p-" + pid, "plumbing_sheet": "P-" + sn, "plumbing_file": "pl.pdf", "plumbing_page": 3,
            "registration": {"dx": -25.0, "dy": -66.0, "usable": True},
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
            "level": level, "is_base": base, "usable": usable, "dx": dx, "dy": dy, "refused": refused}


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


def pair(level, kind, track="filed", usable=True, agrees=True, refused=None):
    pid = PAGES[level][0]
    dx, dy = (40.0, -20.0) if kind == "structure" else (-25.0, -66.0)
    return {"record_type": M.RECORD_PAIR, "track": track, "kind": kind,
            "other_page_id": ("s-" if kind == "structure" else "p-") + pid, "a_page_id": pid,
            "usable": usable, "agrees_with_stored": agrees, "dx": dx, "dy": dy, "stored_dx": dx, "stored_dy": dy,
            "refused": refused}


PAIRS = [pair(lv, k) for lv in PAGES for k in ("structure", "stack")]
REGS = [reg("FLOOR_1", base=True), reg("FLOOR_2", dx=18.0, dy=-9.0), reg("FLOOR_3", dx=0.0, dy=0.0)] + PAIRS


def build(track="filed", regs=None, level=LEVELS, wall_height=None, mutate=None, ftf=None):
    W, S, K, A = rows(track)
    if mutate:
        mutate(W, S, K, A)
    return M.build_track(track, wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A,
                         level_record=level, registrations=regs if regs is not None else REGS,
                         wall_height=wall_height, floor_to_floor=ftf)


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
        self.assertEqual(len(m["elements"]), sum(c["drawn"] for c in m["rows"].values()))
        self.assertEqual(len({e["id"] for e in m["elements"]}), len(m["elements"]))

    def test_nodes_carry_kind_sheet_level_status(self):
        js, _b = M.read_glb(self.m["glb"])
        for n in M.element_nodes(js):
            for k in ("kind", "sheet", "level", "status", "height_status", "id"):
                self.assertIn(k, n["extras"])
            self.assertTrue(n["name"].startswith(n["extras"]["kind"]))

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

    def test_every_element_is_inside_its_level_and_the_outline(self):
        js, _b = M.read_glb(self.m["glb"])
        lv = M.resolve_levels(LEVELS)["levels"]
        o = js["asset"]["extras"]["outline_ft"]
        for n in M.element_nodes(js):
            lo, hi = M.node_bounds(js, n)
            L = lv[n["extras"]["level"]]
            self.assertGreaterEqual(float(lo[1]), L["bottom"] - 1e-4)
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
        self.assertTrue([r for r in m["refused"] if "no level mark" in r["why"]])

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
        self.assertEqual(set(s["tracks"][0]), {"track", "label", "url", "elements", "refused", "heights_basis"})
        self.assertTrue(s["tracks"][0]["url"].endswith("/plan-model3d/filed.glb"))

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
        self.assertNotIn("height not confirmed", w["height_status"])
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
        self.assertNotIn("Floor to floor", m["heights_basis"])

    def test_the_setting_is_read_defensively(self):
        self.assertIsNone(M.read_floor_to_floor(None))
        self.assertIsNone(M.read_floor_to_floor({"plan_settings": {"floor_to_floor_in": "abc"}}))
        self.assertIsNone(M.read_floor_to_floor({"plan_settings": {}}))
        self.assertIsNone(M.read_floor_to_floor({"floor_to_floor_in": 0}))
        got = M.read_floor_to_floor({"plan_settings": {"floor_to_floor_in": "120", "confirmed_by": {"name": "N"}}})
        self.assertEqual((got["inches"], got["confirmed_by"]), (120.0, "N"))
        self.assertEqual(M.read_floor_to_floor({"floor_to_floor_in": 120})["inches"], 120.0)


class Pairs(unittest.TestCase):
    """A structure or stack element also rests on its source sheet's registration
    (S->A, P->A): re-registered by the model step with the one rule, and it must
    land where the stored row put it."""

    def _regs(self, drop=None, **kw):
        regs = [r for r in REGS if r.get("record_type") == M.RECORD_REGISTRATION]
        return regs + [p for p in PAIRS if not (drop and (p["a_page_id"], p["kind"]) == drop)] + (
            [pair(**kw)] if kw else [])

    def test_a_pair_that_is_not_confident_leaves_its_elements_out(self):
        regs = [r for r in REGS if r.get("record_type") == M.RECORD_REGISTRATION] + [
            pair(lv, k, usable=not (lv == "FLOOR_2" and k == "structure"),
                 refused="registration not confident: anchor fraction 0.090 under 0.100"
                 if (lv == "FLOOR_2" and k == "structure") else None)
            for lv in PAGES for k in ("structure", "stack")]
        m = build(regs=regs)
        self.assertFalse([e for e in m["elements"] if e["level"] == "FLOOR_2" and e["kind"] in ("structural post", "beam")])
        self.assertTrue([r for r in m["refused"] if "anchor fraction 0.090" in r["why"]])
        # the same level's walls (not on that pair) and the other levels' structure stay
        self.assertTrue([e for e in m["elements"] if e["level"] == "FLOOR_2" and e["kind"] == "wall"])
        self.assertTrue([e for e in m["elements"] if e["level"] == "FLOOR_1" and e["kind"] == "structural post"])

    def test_a_pair_that_lands_elsewhere_than_the_stored_row_is_refused(self):
        regs = [r for r in REGS if r.get("record_type") == M.RECORD_REGISTRATION] + [
            dict(p, agrees_with_stored=False, dx=p["dx"] + 30) if p["a_page_id"] == "p2" and p["kind"] == "structure" else p
            for p in PAIRS]
        m = build(regs=regs)
        self.assertFalse([e for e in m["elements"] if e["level"] == "FLOOR_2" and e["kind"] == "structural post"])
        self.assertTrue([r for r in m["refused"] if "but the row was placed at" in r["why"]])

    def test_a_pair_the_model_step_never_saw_is_refused_not_trusted(self):
        m = build(regs=self._regs(drop=("p1", "stack")))
        self.assertFalse([e for e in m["elements"] if e["level"] == "FLOOR_1" and e["kind"] == "stack"])
        self.assertTrue([r for r in m["refused"] if "has not re-registered" in r["why"]])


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
        pairs = [r for r in out if r["record_type"] == M.RECORD_PAIR]
        out = [r for r in out if r["record_type"] == M.RECORD_REGISTRATION]
        # one pair row per source sheet the structure / stack rows stand on, with whether it lands where the row put it
        self.assertEqual(sorted((p["kind"], p["a_page_id"]) for p in pairs),
                         sorted((k, pid) for k in ("structure", "stack") for pid in ("p1", "p2", "p3")
                                if (k, pid) in {("structure", "p1"), ("structure", "p2"), ("stack", "p1"), ("stack", "p3")}))
        got = {(p["kind"], p["a_page_id"]): p for p in pairs}
        self.assertFalse(got[("structure", "p1")]["agrees_with_stored"])      # fake says 5, -3; row says 40, -20
        self.assertTrue(all(p["usable"] for p in pairs if p["a_page_id"] != "p3"))
        self.assertFalse(got[("stack", "p3")]["usable"])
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
        self.assertEqual(t["url"], "/api/projects/p1/plan-model3d/filed.glb")
        self.assertIn("wall", t["elements"])
        g = c.get(t["url"])
        self.assertEqual(g.status_code, 200)
        self.assertEqual(g.headers["content-type"], "model/gltf-binary")
        js, _b = M.read_glb(g.content)
        self.assertEqual(len(M.element_nodes(js)), sum(t["elements"].values()))
        self.assertEqual(c.get("/api/projects/p1/plan-model3d/post_co.glb").status_code, 404)
        self.assertEqual(c.get("/api/projects/p1/plan-model3d/other.glb").status_code, 404)

    def test_not_ready_names_the_reason(self):
        c = self._client(self._inputs(levels=None))
        j = c.get("/api/projects/p1/plan-model3d").json()
        self.assertEqual(j["status"], "not_ready")
        self.assertIn("no level marks", j["reason"])
        r = c.get("/api/projects/p1/plan-model3d/filed.glb")
        self.assertEqual(r.status_code, 404)
        self.assertIn("no level marks", r.json()["detail"])


async def _ok():
    return {"_id": "p1"}


if __name__ == "__main__":
    unittest.main()
