"""The 3D model draws the building the plans were read as: every wall row, doors only where a swing is drawn.

Held here (synthetic geometry only, no PDF, no database):
  - EVERY wall row the app read is a node: unproven, window and skewed walls too, each with its own status and
    plain words; a skewed wall is its own rotated shape, never the box round it;
  - walls are trimmed where they overlap, nothing is added;
  - a door is drawn only where the drawing shows a swing at a gap; a gap with no swing is an opening, never a
    door; a gap that is neither is left alone; a leaf lying along its own gap is not a swing;
  - a door's hinge side and swing side are the drawn ones; its height says where it came from;
  - nothing here reads or changes a takeoff quantity (the module only READS wall rows).
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from lib import plan_model3d as M  # noqa: E402
from tests import test_plan_model3d as T  # noqa: E402


def _build(extra_walls=(), door_rows=(), mutate=None):
    W, S, K, A = T.rows()
    W = list(W) + list(extra_walls)
    if mutate:
        mutate(W)
    return M.build_track("filed", wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A,
                         level_record=T.LEVELS, registrations=T.REGS, door_rows=list(door_rows))


def _walls_of(m, level="FLOOR_2"):
    return [e for e in m["elements"] if e["kind"] == "wall" and e["level"] == level]


class EveryWallReadIsDrawn(unittest.TestCase):
    def test_an_unproven_wall_is_drawn_and_says_its_length_is_not_confirmed(self):
        extra = [T.wall(9, "FLOOR_2", (400, 300, 700, 310), status="unproven", typ=None)]
        m = _build(extra)
        got = [e for e in _walls_of(m) if e["status"] == "unproven"]
        self.assertEqual(len(got), 1)
        self.assertIn("length not confirmed", got[0]["read_text"])
        js, _b = M.read_glb(m["glb"])
        self.assertIn("wall_read", [x["name"] for x in js["materials"]])

    def test_a_window_band_is_drawn_as_a_window(self):
        m = _build([T.wall(8, "FLOOR_2", (400, 400, 520, 408), status="window", typ=None)])
        got = [e for e in _walls_of(m) if e["status"] == "window"]
        self.assertEqual(len(got), 1)
        js, _b = M.read_glb(m["glb"])
        self.assertIn("window", [x["name"] for x in js["materials"]])

    def test_every_wall_row_is_a_node_or_a_named_refusal(self):
        extra = [T.wall(7, "FLOOR_2", (400, 300, 700, 310), status="unproven", typ=None),
                 T.wall(8, "FLOOR_2", (400, 400, 520, 408), status="window", typ=None)]
        m = _build(extra)
        c = m["rows"]["walls"]
        self.assertEqual(c["drawn"] + c["refused"], c["rows"])
        self.assertEqual(c["rows"], len(T.rows()[0]) + 2)

    def test_a_skewed_wall_is_its_own_rotated_shape_not_its_box(self):
        th = math.radians(5.0)
        c, s = math.cos(th), math.sin(th)
        base = [(0.0, 0.0), (200.0, 0.0), (200.0, 8.0), (0.0, 8.0)]
        quad = [[500 + x * c - y * s, 500 + x * s + y * c] for x, y in base]
        row = T.wall(6, "FLOOR_2", (500, 500, 700, 520), typ=None, status="untyped")
        row["payload"]["quads"] = [quad]
        m = _build([row])
        el = [e for e in m["elements"] if e["id"].endswith(str(row["_id"]))]
        self.assertEqual(len(el), 1)
        js, b = M.read_glb(m["glb"])
        n = [x for x in M.element_nodes(js) if x["extras"]["id"] == el[0]["id"]][0]
        lo, hi = M.node_bounds(js, n)
        # the true shape is 200 pt long and 8 pt thick: its box is wider than that in the cross direction
        self.assertLess(hi[2] - lo[2], 20.0 / 18.0 + 0.05 + 200 * math.sin(th) / 18.0)
        self.assertGreater(hi[2] - lo[2], 200 * math.sin(th) / 18.0 - 0.01)

    def test_overlapping_walls_are_trimmed_and_nothing_is_added(self):
        extra = [T.wall(5, "FLOOR_2", (100, 100, 1180, 118), status="unproven", typ=None),      # the same place again
                 T.wall(4, "FLOOR_2", (1100, 100, 1300, 118), status="unproven", typ=None)]     # runs on past a corner
        m = _build(extra)

        js, _b = M.read_glb(m["glb"])
        ids = {e["id"] for e in _walls_of(m) if not e.get("above_opening")}

        def area(nodes):
            tot = 0.0
            for n in nodes:
                lo, hi = M.node_bounds(js, n)
                tot += (hi[0] - lo[0]) * (hi[2] - lo[2])
            return tot
        src = [T.wall(1, "FLOOR_2", (100, 100, 1180, 118)), T.wall(2, "FLOOR_2", (100, 730, 1180, 748)),
               T.wall(3, "FLOOR_2", (100, 100, 118, 748)), *extra]
        # nothing outside the union of what was read: the drawn area is the union, not the sum
        union = M._union_area([tuple(r["payload"]["rect"]) for r in src]) / 18.0 ** 2
        drawn = area([n for n in M.element_nodes(js) if n["extras"]["id"] in ids])
        self.assertLessEqual(drawn, union + 1e-6)
        self.assertGreater(drawn, union * 0.999)
        self.assertTrue(any("not drawn twice" in str(x) for x in m["refused_detail"]))


class DoorsWhereSwingsAreDrawn(unittest.TestCase):
    PPI = 13.5 / 12.0

    def _walls(self):
        return [(0, 100, 100, 106), (140.5, 100, 240, 106)]

    def _leaf(self, h, ang, length, sep=1.0):
        ux, uy = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        nx, ny = -uy * sep / 2, ux * sep / 2
        e = (h[0] + ux * length, h[1] + uy * length)
        out = []
        for sg in (1, -1):
            a, b = (h[0] + sg * nx, h[1] + sg * ny), (e[0] + sg * nx, e[1] + sg * ny)
            out.append({"items": [("l", a, b)], "colour": (0, 0, 0), "width": 0.43, "filled": False,
                        "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))})
        return out

    def _line(self, a, b):
        return {"items": [("l", a, b)], "colour": (0, 0, 0), "width": 0.5, "filled": False,
                "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))}

    def test_a_drawn_swing_at_a_gap_is_a_door_with_the_drawn_hinge_and_side(self):
        from lib import plan_doors as PD
        r = PD.find_doors(self._leaf((100, 103), 60, 40.5), self._walls(), self.PPI)
        self.assertEqual(len(r["doors"]), 1)
        d = r["doors"][0]
        self.assertEqual(d["hinge"], "a0")                  # hinged on the low end: where the leaf starts
        self.assertEqual(d["swing_side"], 1)                # swings toward larger y: where the leaf points
        self.assertAlmostEqual(d["width_in"], 36.0, delta=0.5)
        self.assertEqual(r["openings"], [])

    def test_a_core_wall_filled_as_one_shape_keeps_its_doorway(self):
        # the concrete left and right of a stair door drawn as ONE filled shape of two outlines: the box round both runs through the door
        from lib import plan_doors as PD
        ring = lambda a, b, c, d: [("l", p, q) for p, q in zip([(a, b), (c, b), (c, d), (a, d)], [(c, b), (c, d), (a, d), (a, b)])]      # noqa: E731
        core = {"items": ring(40, 97, 100, 109) + ring(140.5, 97, 200, 109), "colour": (192, 192, 192), "width": None, "filled": True, "rect": (40, 97, 200, 109)}
        dots = [self._line((x, 102 + k), (x + 1, 103 + k)) for x in list(range(44, 98, 6)) + list(range(145, 198, 6)) for k in (0, 3)]
        r = PD.find_doors(self._leaf((100, 103), 60, 40.5) + [core] + dots, [], self.PPI)
        self.assertEqual([(round(d["a0"], 1), round(d["a1"], 1)) for d in r["doors"]], [(100, 140.5)])
        whole = dict(core, items=ring(40, 97, 200, 109))
        self.assertEqual(PD.find_doors(self._leaf((100, 103), 60, 40.5) + [whole] + dots, [], self.PPI)["doors"], [])

    def test_a_scrap_of_the_frame_off_the_wall_line_does_not_hide_the_wall_behind_it(self):
        # a door stop, one point thick, stands just before the far jamb and off the line of the hinge: the jamb itself closes the door
        from lib import plan_doors as PD
        scrap = {"items": [("l", p, q) for p, q in zip([(138.9, 98.5), (140, 98.5), (140, 100.1), (138.9, 100.1)], [(140, 98.5), (140, 100.1), (138.9, 100.1), (138.9, 98.5)])],
                 "colour": (90, 90, 90), "width": None, "filled": True, "rect": (138.9, 98.5, 140, 100.1)}
        r = PD.find_doors(self._leaf((100, 103), 60, 40.5) + [scrap], self._walls(), self.PPI)
        self.assertEqual([(d["a0"], d["a1"]) for d in r["doors"]], [(100, 140.5)])

    def test_the_other_hinge_and_the_other_side_are_read_as_drawn(self):
        from lib import plan_doors as PD
        r = PD.find_doors(self._leaf((140.5, 103), 120, 40.5), self._walls(), self.PPI)
        self.assertEqual(len(r["doors"]), 1)
        self.assertEqual(r["doors"][0]["hinge"], "a1")
        r = PD.find_doors(self._leaf((100, 103), -60, 40.5), self._walls(), self.PPI)
        self.assertEqual(r["doors"][0]["swing_side"], -1)

    def test_a_gap_with_no_swing_is_an_opening_never_a_door(self):
        from lib import plan_doors as PD
        caps = [self._line((100, 100), (100, 106)), self._line((140.5, 100), (140.5, 106))]
        r = PD.find_doors(caps, self._walls(), self.PPI)
        self.assertEqual(r["doors"], [])
        self.assertEqual(len(r["openings"]), 1)
        self.assertEqual(r["openings"][0]["kind"], "opening")

    def test_a_gap_with_a_swing_this_reader_cannot_place_is_not_an_opening_either(self):
        from lib import plan_doors as PD
        caps = [self._line((100, 100), (100, 106)), self._line((140.5, 100), (140.5, 106))]
        arc = {"items": [("c", (140.5, 103 + 40.5), (125, 103 + 45), (110, 103 + 30), (100, 103 + 0.0))],
               "colour": (0, 0, 0), "width": 0.3, "filled": False, "rect": (100, 103, 140.5, 144.0)}
        leaf = self._line((100, 106), (100, 146))             # a leaf drawn square to the wall, from an end
        for extra in (arc, leaf):
            r = PD.find_doors(caps + [extra], self._walls(), self.PPI)
            self.assertEqual(r["openings"], [])

    def test_a_gap_that_is_neither_is_left_alone(self):
        from lib import plan_doors as PD
        r = PD.find_doors([], [(0, 100, 100, 106), (300, 100, 400, 106)], self.PPI)
        self.assertEqual((r["doors"], r["openings"]), ([], []))

    def test_a_leaf_lying_along_its_gap_or_the_wrong_length_is_not_a_door(self):
        from lib import plan_doors as PD
        self.assertEqual(PD.find_doors(self._leaf((100, 103), 5, 40.5), self._walls(), self.PPI)["doors"], [])
        self.assertEqual(PD.find_doors(self._leaf((100, 103), 60, 20.0), self._walls(), self.PPI)["doors"], [])

    def _door_row(self, **door):
        d = {"kind": "door", "axis": "h", "c": 103.0, "t": 6.0, "a0": 100.0, "a1": 140.5, "frame_deg": 0.0,
             "hinge": "a0", "swing_side": 1, "open_deg": 60.0, "leaf_free": [120.25, 138.07], "width_in": 36.0,
             "leaf_in": 36.0, "leaves": 1, "swing": "drawn", "arc": False}
        d.update(door)
        return {"record_type": M.RECORD_DOORS, "track": "filed", "page_id": "p2", "sheet_number": "A-2",
                "level": "FLOOR_2", "doors": [d], "openings": []}

    def test_the_model_draws_a_door_node_with_the_contract_extras_and_a_header(self):
        m = _build(door_rows=[self._door_row()])
        doors = [e for e in m["elements"] if e["kind"] == "door"]
        self.assertEqual(len(doors), 1)
        e = doors[0]
        self.assertEqual(e["swing"], "drawn")
        self.assertEqual(e["gap_in"], 36.0)                          # measured: kept as what it is, never as the size
        self.assertEqual((e["sheet"], e["level"]), ("A-2", "FLOOR_2"))
        self.assertIn("not confirmed", e["height_status"])          # no printed height: one nominal, said so
        heads = [x for x in _walls_of(m) if x.get("above_opening")]
        self.assertEqual(len(heads), 1)
        self.assertGreater(heads[0]["z_bottom_ft"], e["z_bottom_ft"])
        js, _b = M.read_glb(m["glb"])
        self.assertIn("door", [x["name"] for x in js["materials"]])

    def test_a_printed_door_height_is_used_and_cited(self):
        m = _build(door_rows=[self._door_row(height_in=84.0)])
        e = [x for x in m["elements"] if x["kind"] == "door"][0]
        self.assertIn("as printed", e["height_status"])
        self.assertAlmostEqual(e["z_top_ft"] - e["z_bottom_ft"], 7.0, places=2)

    def test_an_opening_node_has_a_width_and_no_leaf(self):
        row = self._door_row()
        row["openings"] = [{"kind": "opening", "axis": "h", "c": 103.0, "t": 6.0, "a0": 100.0, "a1": 140.5,
                            "width_in": 36.0}]
        row["doors"] = []
        m = _build(door_rows=[row])
        ops = [e for e in m["elements"] if e["kind"] == "opening"]
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0]["width_in"], 36.0)
        self.assertEqual([e for e in m["elements"] if e["kind"] == "door"], [])


class VersionAndReading(unittest.TestCase):
    def test_the_model_version_moved(self):
        self.assertEqual(M.MODEL_VERSION, 4)

    def test_the_door_step_only_reads_wall_rows(self):
        src = open(M.__file__, encoding="utf8").read()
        body = src[src.index("def door_rows("):src.index("def _door_elements(")]
        for banned in ("status\"] =", "wall_rows.append", "payload\"][", ".update(status"):
            self.assertNotIn(banned, body)


def _L(a, b, w=0.5, colour=(0, 0, 0)):
    return {"items": [("l", a, b)], "colour": colour, "width": w, "filled": False,
            "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))}


class NewReadings(unittest.TestCase):
    PPI = 13.5 / 12.0

    def test_a_leaf_longer_than_its_gap_is_not_a_door(self):
        from lib import plan_doors as PD
        walls = [(0, 100, 100, 106), (121.0, 100, 240, 106)]          # a gap of 21 pt = 18.7 in
        ux, uy = math.cos(math.radians(60)), math.sin(math.radians(60))
        leaf = []
        for sg in (1, -1):
            a = (100 + sg * -0.5 * uy, 103 + sg * 0.5 * ux)
            b = (a[0] + ux * 40.5, a[1] + uy * 40.5)
            leaf.append(_L(a, b, 0.43))
        self.assertEqual(PD.find_doors(leaf, walls, self.PPI)["doors"], [])

    def test_a_door_swung_a_quarter_turn_is_read_only_with_its_arc(self):
        from lib import plan_doors as PD
        walls = [(0, 100, 100, 106), (140.5, 100, 240, 106)]
        leaf = [_L((100.8, 103), (100.8, 143.5), 0.43), _L((99.2, 103), (99.2, 143.5), 0.43)]     # square to the wall
        self.assertEqual(PD.find_doors(leaf, walls, self.PPI)["doors"], [])                      # no arc: a fixture's lines
        arc = []
        for i in range(14):                                                                      # a quarter circle round the hinge
            a0, a1 = math.radians(i * 90 / 14), math.radians((i + 1) * 90 / 14)
            arc.append(_L((100 + 40.5 * math.cos(a0), 103 + 40.5 * math.sin(a0)),
                          (100 + 40.5 * math.cos(a1), 103 + 40.5 * math.sin(a1)), 0.24))
        r = PD.find_doors(leaf + arc, walls, self.PPI)
        self.assertEqual(len(r["doors"]), 1)
        self.assertGreaterEqual(r["doors"][0]["open_deg"], 87.0)

    def test_the_burners_of_a_range_are_not_a_swing(self):
        from lib import plan_doors as PD
        walls = [(0, 100, 100, 106), (121.0, 100, 240, 106)]
        leaf = [_L((100.8, 103), (100.8, 119.0), 0.43), _L((99.2, 103), (99.2, 119.0), 0.43)]
        ring = [_L((100 + 16 * math.cos(i * 0.45), 103 + 16 * math.sin(i * 0.45)),
                   (100 + 16 * math.cos(i * 0.45 + 0.45), 103 + 16 * math.sin(i * 0.45 + 0.45)), 0.24) for i in range(4)]
        self.assertEqual(PD.find_doors(leaf + ring, walls, self.PPI)["doors"], [])

    def test_a_window_is_read_only_where_sash_lines_are_drawn(self):
        from lib import plan_doors as PD
        walls = [(0, 100, 100, 114), (167.5, 100, 300, 114)]            # a 60 in gap in a foot-thick outside wall
        caps = [_L((100, 100), (100, 114)), _L((167.5, 100), (167.5, 114))]
        sash = [_L((100, y), (167.5, y), 0.3) for y in (104.2, 105.8, 108.2, 109.8)]
        self.assertEqual(len(PD.find_doors(caps + sash, walls, self.PPI)["windows"]), 1)
        self.assertEqual(PD.find_doors(caps, walls, self.PPI)["windows"], [])           # no sash lines: not a window

    def test_a_free_standing_concrete_rectangle_is_a_column_and_a_wall_on_a_wall_is_not(self):
        from lib import plan_doors as PD
        body = {"items": [("l", (0, 0), (20, 0))], "colour": (200, 200, 200), "filled": True, "width": None,
                "rect": (100, 100, 120, 130)}
        marks = [{"items": [("l", (101 + i, 101 + j), (101.5 + i, 101 + j))], "colour": (0, 0, 0), "filled": False,
                  "width": 0.2, "rect": (101 + i, 101 + j, 101.5 + i, 101 + j)} for i in range(0, 16, 4) for j in range(0, 24, 6)]
        free = [("a", [(102, 102, 118, 128)])]
        self.assertEqual(PD.free_columns(free, [body] + marks, self.PPI), ["a"])
        touching = free + [("b", [(118, 100, 300, 110)])]
        self.assertEqual(PD.free_columns(touching, [body] + marks, self.PPI), [])
        self.assertEqual(PD.free_columns(free, [body], self.PPI), [])                   # no hatch: stays a wall

    def test_apartment_names_come_from_the_printed_boxes_only(self):
        from lib import plan_doors as PD
        boxes = [("APT", 100.0, 50.0, 118.0, 58.0, "ltr"), ("#", 120.0, 50.0, 125.0, 58.0, "ltr"),
                 ("5M,6M,7M", 100.0, 62.0, 140.0, 70.0, "ltr"),
                 ("APT", 10.0, 300.0, 28.0, 308.0, "ltr"), ("3O", 30.0, 300.0, 40.0, 308.0, "ltr")]    # a table row: no "#"
        got = PD.apartment_boxes(boxes)
        self.assertEqual([g["name"] for g in got], ["5M,6M,7M"])
        self.assertEqual(PD.apartment_boxes([]), [])

    def test_the_model_has_column_window_and_apartment_nodes_and_the_wall_row_is_unchanged(self):
        extra = [T.wall(6, "FLOOR_2", (300, 300, 320, 330), typ=None, status="untyped")]
        W, S, K, A = T.rows()
        row = {"record_type": M.RECORD_DOORS, "track": "filed", "page_id": "p2", "sheet_number": "A-2",
               "level": "FLOOR_2", "doors": [], "openings": [],
               "windows": [{"kind": "window", "axis": "h", "c": 109.0, "t": 18.0, "a0": 400.0, "a1": 467.5,
                            "width_in": 60.0, "sash_lines": 6}],
               "columns": [list(extra[0]["payload"]["pieces"][0])],
               "apartments": [{"name": "2M", "x0": 500.0, "y0": 500.0, "x1": 560.0, "y1": 520.0}]}
        before = [dict(r, payload=dict(r["payload"])) for r in extra]
        m = _build(extra, door_rows=[row])
        kinds = {e["kind"] for e in m["elements"]}
        self.assertTrue({"column", "apartment label"} <= kinds)
        js, _b = M.read_glb(m["glb"])
        self.assertTrue(any(n["extras"]["kind"] == "wall" and n["extras"]["status"] == "window"
                            and n["extras"].get("read_text", "").startswith("window") for n in M.element_nodes(js)))
        apt = [n for n in M.element_nodes(js) if n["extras"]["kind"] == "apartment label"][0]
        self.assertEqual((apt["extras"]["label"], apt["extras"]["level"], apt["extras"]["sheet"]), ("2M", "FLOOR_2", "A-2"))
        self.assertEqual(extra[0]["status"], before[0]["status"])                          # the stored row is untouched
        self.assertEqual(extra[0]["payload"], before[0]["payload"])
        self.assertEqual(sum(1 for e in m["elements"] if e["kind"] == "column"), 1)


class TypicalPlanOnEveryNamedFloor(unittest.TestCase):
    def _m(self, tl):
        w = T.wall(7, "FLOOR_2", (300, 300, 320, 330), typ=None, status="untyped")
        w["payload"]["typical_levels"] = tl
        row = {"record_type": M.RECORD_DOORS, "track": "filed", "page_id": "p2", "sheet_number": "A-2",
               "level": "FLOOR_2", "doors": [], "openings": [], "typical_levels": tl,
               "windows": [{"kind": "window", "axis": "h", "c": 109.0, "t": 18.0, "a0": 400.0, "a1": 467.5,
                            "width_in": 60.0, "sash_lines": 6}],
               "columns": [], "apartments": [{"name": "2M,3M", "x0": 500.0, "y0": 500.0, "x1": 560.0, "y1": 520.0}]}
        return _build([w], door_rows=[row]), w

    def test_each_kind_is_drawn_on_every_named_floor_and_nowhere_else(self):
        m, _w = self._m(["2", "3"])
        for lvl in ("FLOOR_2", "FLOOR_3"):
            kinds = {(e["kind"], e["status"]) for e in m["elements"] if e["level"] == lvl and e["sheet"] == "A-2"}
            self.assertIn(("wall", "untyped"), kinds, lvl)
            self.assertIn(("wall", "window"), kinds, lvl)
            self.assertIn(("apartment label", "printed"), kinds, lvl)
        self.assertFalse([e for e in m["elements"] if e["level"] == "FLOOR_1" and e["sheet"] == "A-2"])
        self.assertEqual(len({e["id"] for e in m["elements"]}), len(m["elements"]), "ids stay unique")
        top = {e["level"]: e["z_bottom_ft"] for e in m["elements"] if e["sheet"] == "A-2" and e["kind"] == "wall"
               and e["status"] == "untyped"}
        self.assertGreater(top["FLOOR_3"], top["FLOOR_2"])
        self.assertTrue(all("share one drawing" in e["typical_note"] for e in m["elements"]
                            if e["sheet"] == "A-2" and (e["kind"] == "apartment label" or e["status"] in ("window", "untyped")
                                                        and e.get("label") != "untyped wall" or e["id"].endswith(("@FLOOR_2", "@FLOOR_3")))))

    def test_the_apartment_name_for_each_floor_and_the_row_count_stays_one(self):
        m, _w = self._m(["2", "3"])
        names = {e["level"]: e["label"] for e in m["elements"] if e["kind"] == "apartment label"}
        self.assertEqual(names, {"FLOOR_2": "2M", "FLOOR_3": "3M"})
        self.assertEqual(m["rows"]["walls"]["drawn"] + m["rows"]["walls"]["refused"], m["rows"]["walls"]["rows"])

    def test_a_plan_with_no_typical_list_is_drawn_once(self):
        m, _w = self._m(None)
        self.assertEqual([e["level"] for e in m["elements"] if e["kind"] == "apartment label"], ["FLOOR_2"])
        self.assertFalse([e for e in m["elements"] if e["level"] == "FLOOR_3" and e["sheet"] == "A-2"])


class ADoorwayThroughAStrongWall(unittest.TestCase):
    """The structural drawing shows a shear wall as one long outline; the plan draws a door swinging in it. A wall does not run through a
    doorway: it is opened there, with the piece over the door kept."""

    def _m(self, shear, door=None):
        W, S, K, A = T.rows()
        s = T.post(7, "FLOOR_2", shear)
        s.update(element="shear_wall", label="S-2 shear_wall", _id="sw7")
        pid, sn, title = T.PAGES["FLOOR_2"]
        d = dict({"kind": "door", "axis": "h", "c": 409.0, "t": 18.0, "a0": 400.0, "a1": 454.0, "frame_deg": 0.0, "hinge": "a0", "swing_side": 1,
                  "open_deg": 80.0, "width_in": 36.0, "leaves": 1, "swing": "drawn"}, **(door or {}))
        row = {"record_type": M.RECORD_DOORS, "track": "filed", "page_id": pid, "sheet_number": sn, "sheet_title": title, "level": "FLOOR_2",
               "doors": [d], "openings": []}
        m = M.build_track("filed", wall_rows=W, structure_rows=list(S) + [s], stack_rows=K, area_rows=A, level_record=T.LEVELS,
                          registrations=T.REGS, door_rows=[row])
        self.assertEqual(m["status"], "ready", m["reason"])
        js, _b = M.read_glb(m["glb"])
        return m, [n for n in M.element_nodes(js) if n["extras"]["kind"] == "shear wall"], js

    LONG = [[300, 400], [600, 400], [600, 418], [300, 418]]

    def test_the_wall_is_open_at_the_door_and_closed_above_it(self):
        m, nodes, js = self._m(self.LONG)
        low = [n for n in nodes if not n["extras"].get("above_opening")]
        high = [n for n in nodes if n["extras"].get("above_opening")]
        self.assertEqual((len(low), len(high)), (1, 1))
        lo, hi = M.node_bounds(js, high[0])
        self.assertAlmostEqual(hi[0] - lo[0], 3.0, places=2)                       # the piece over the door is as wide as the door
        door = next(e for e in m["elements"] if e["kind"] == "door")
        self.assertAlmostEqual(float(lo[1]), door["z_top_ft"], places=3)
        # the wall itself still runs its whole length, in two pieces: twice the corners of one
        prim = lambda n: js["accessors"][js["meshes"][n["mesh"]]["primitives"][0]["attributes"]["POSITION"]]["count"]      # noqa: E731
        _m2, whole, js2 = self._m(self.LONG, {"a0": 900.0, "a1": 954.0})
        self.assertEqual(len(whole), 1)
        self.assertEqual(prim(low[0]), 2 * js2["accessors"][js2["meshes"][whole[0]["mesh"]]["primitives"][0]["attributes"]["POSITION"]]["count"])
        self.assertEqual(m["rows"]["structure"], _m2["rows"]["structure"])

    def test_a_door_read_on_the_face_of_a_thick_wall_opens_it_right_through(self):
        _m, nodes, js = self._m(self.LONG, {"c": 418.2, "t": 6.0})
        high = [n for n in nodes if n["extras"].get("above_opening")]
        self.assertEqual(len(high), 1)
        lo, hi = M.node_bounds(js, high[0])
        self.assertAlmostEqual(hi[2] - lo[2], 1.0, places=2)                       # the wall's own thickness, not the frame's

    def test_a_door_beside_the_wall_or_past_its_end_or_across_it_opens_nothing(self):
        for door in ({"c": 428.0}, {"a0": 580.0, "a1": 634.0}, {"axis": "v", "c": 450.0, "a0": 382.0, "a1": 436.0}, {"frame_deg": 30.0}):
            _m, nodes, _js = self._m(self.LONG, door)
            self.assertEqual([bool(n["extras"].get("above_opening")) for n in nodes], [False], door)


class SymbolWindowsAndArcDoors(unittest.TestCase):
    PPI = 13.5 / 12.0

    def _frame(self, a0, a1, y0=100.0, y1=114.0):
        caps = [_L((a0, y0), (a0, y1)), _L((a1, y0), (a1, y1))]
        sash = [_L((a0, y), (a1, y), 0.3) for y in (y0 + 4.2, y0 + 5.8, y0 + 8.2, y0 + 9.8)]
        return caps + sash

    def test_a_window_is_read_by_its_own_lines_with_a_label_and_a_wall_end_on_one_side(self):
        from lib import plan_doors as PD
        walls = [(0, 100, 100, 114)]                                  # the wall ends at the frame's left edge, nothing is read on its right
        draw = self._frame(100, 167.5)
        label = [(130.0, 140.0, 60.0, 60.0)]
        got = PD.find_doors(draw, walls, self.PPI, label)["windows"]
        self.assertEqual(len(got), 1)
        self.assertAlmostEqual(got[0]["width_in"], 59.6, delta=1.0)
        self.assertEqual(PD.find_doors(draw, walls, self.PPI, [])["windows"], [])      # no label, one side only: not read

    def test_the_lines_of_a_wall_piece_over_its_fill_are_not_a_window(self):
        from lib import plan_doors as PD
        walls = [(0, 100, 100, 114), (167.5, 100, 300, 114)]
        tan = {"items": [("l", (100, 100), (167.5, 100)), ("l", (167.5, 100), (167.5, 114)), ("l", (167.5, 114), (100, 114)),
                         ("l", (100, 114), (100, 100))], "colour": (252, 243, 200), "filled": True, "width": None,
               "rect": (100, 100, 167.5, 114)}
        got = PD.find_doors(self._frame(100, 167.5) + [tan], walls, self.PPI, [(130.0, 140.0, 60.0, 60.0)])["windows"]
        self.assertEqual(got, [])

    def test_lines_in_front_of_a_wall_that_runs_on_behind_them_are_not_a_window(self):
        # A wheel stop, a bench, a radiator: four lines as long as a window, between two wall ends, and the wall is whole behind them.
        from lib import plan_doors as PD
        ends = [(86, 90, 100, 118), (167.5, 60, 181, 118)]             # a pier at one end, a cross wall at the other
        draw = self._frame(100, 167.5, 96, 110)
        self.assertEqual(len(PD.find_doors(draw, ends, self.PPI)["windows"]), 1)              # the same lines in a gap: a window
        whole = ends + [(100, 101.2, 167.5, 114.8)]
        for label in ([], [(130.0, 80.0, 60.0, 60.0)]):
            self.assertEqual(PD.find_doors(draw, whole, self.PPI, label)["windows"], [])

    def test_the_faces_of_partitions_between_a_wall_and_a_column_are_not_a_window(self):
        from lib import plan_doors as PD
        ends = [(87, 40, 100, 200), (128.9, 100, 155.9, 113.5)]        # an outside wall end on, and a concrete column
        thin = [[(100, 103.4, 128.9, 110.2)], [(100, 101.9, 128.9, 108.7), (100, 109.7, 128.9, 116)]]      # one partition, or two side by side
        for walls in thin:
            faces = [_L((100, y), (128.9, y), 0.3) for w in walls for y in (w[1], w[1] + 1, w[3] - 1, w[3])]
            self.assertEqual(PD.find_doors(faces, ends + walls, self.PPI)["windows"], [])

    def test_a_window_with_a_thin_lining_along_it_and_its_printed_size_beside_it_is_kept(self):
        from lib import plan_doors as PD
        walls = [(0, 100, 100, 114), (167.5, 100, 300, 114), (100, 110.8, 167.5, 114.2)]
        got = PD.find_doors(self._frame(100, 167.5), walls, self.PPI, [(130.0, 80.0, 60.0, 60.0)])["windows"]
        self.assertEqual(len(got), 1)

    def test_a_heating_unit_under_a_window_is_not_a_second_window(self):
        from lib import plan_doors as PD
        unit = [_L((100, y), (147.25, y), 0.3) for y in (119.0, 120.6, 122.2, 123.8)]      # as long as the 42 in window it stands under
        label = [(123.0, 88.0, 42.0, 60.0)]
        column, corner = (60, 86, 100, 127), (147.25, 86, 161, 127)                            # deep enough to end the unit as well
        for walls in ([(0, 100, 100, 114), (147.25, 100, 300, 114), column, corner], [column, corner]):
            got = PD.find_doors(self._frame(100, 147.25) + unit, walls, self.PPI, label)["windows"]
            self.assertEqual(len(got), 1, got)
        got = PD.find_doors(self._frame(100, 147.25) + unit, [(0, 100, 100, 114), (147.25, 100, 300, 114), column, corner], self.PPI, label)["windows"]
        self.assertAlmostEqual(got[0]["c"], 107.0, delta=2.0)                                   # the one in the wall, not the one in the room

    def test_a_door_drawn_only_by_its_arc_is_read_with_its_label_and_jambs(self):
        from lib import plan_doors as PD
        R = 40.5
        walls = [(0, 100, 100, 114), (140.5, 100, 300, 114)]
        pts = [(100 + R * math.cos(math.radians(i * 90 / 14)), 107 + R * math.sin(math.radians(i * 90 / 14))) for i in range(15)]
        arc = [{"items": [("l", pts[i], pts[i + 1]) for i in range(14)], "colour": (0, 0, 0), "width": 0.24, "filled": False,
                "rect": (100, 107, 140.5, 147.5)}]                    # one drawn path, as a CAD arc is
        got = PD.find_doors(arc, walls, self.PPI, [(115.0, 150.0, 36.0, 84.0)])["doors"]
        self.assertEqual(len(got), 1)
        self.assertTrue(got[0].get("from_arc_label"))
        self.assertEqual(PD.find_doors(arc, walls, self.PPI, [])["doors"], [])         # no label: not read

    def test_a_leaf_whose_second_jamb_is_a_frame_drawn_in_lines_is_read_with_its_label_and_arc(self):
        from lib import plan_doors as PD
        R = 40.5
        walls = [(0, 100, 100, 114)]
        ux, uy = math.cos(math.radians(60)), math.sin(math.radians(60))
        leaf = []
        for sg in (1, -1):
            a = (100 - sg * 0.9 * uy, 107 + sg * 0.9 * ux)
            leaf.append(_L(a, (a[0] + ux * R, a[1] + uy * R), 0.43))
        arc = [_L((100 + R * math.cos(math.radians(i * 6)), 107 + R * math.sin(math.radians(i * 6))),
                  (100 + R * math.cos(math.radians((i + 1) * 6)), 107 + R * math.sin(math.radians((i + 1) * 6))), 0.24) for i in range(10)]
        frame = [_L((140.5, 100), (140.5, 114))]
        lab = [(120.0, 130.0, 36.0, 84.0)]
        self.assertEqual(len(PD.find_doors(leaf + arc + frame, walls, self.PPI, lab)["doors"]), 1)
        self.assertEqual(PD.find_doors(leaf + arc + frame, walls, self.PPI, [])["doors"], [])
        self.assertEqual(PD.find_doors(leaf + frame, walls, self.PPI, lab)["doors"], [])   # no drawn arc: not a swung door


class ALeafMustAgreeWithItsOpening(unittest.TestCase):
    """The numbers of one door must agree: a leaf is as long as the opening is wide (half of it in a pair) and its
    free end is a leaf's length from its hinge. Two unequal readings of one gap are not a pair of doors."""
    PPI = 1.125

    def _door(self, hinge, leaf_in, free, a0=100.0, a1=140.0, leaves=1):
        return {"kind": "door", "axis": "h", "c": 107.0, "t": 14.0, "a0": a0, "a1": a1, "hinge": hinge, "swing_side": 1,
                "open_deg": 30.0, "leaf_free": list(free), "width_in": (a1 - a0) / self.PPI, "leaf_in": leaf_in,
                "leaves": leaves, "swing": "drawn", "arc": True, "_ppi": self.PPI}

    def test_a_short_jamb_detail_beside_the_real_leaf_is_not_a_second_door_leaf(self):
        from lib import plan_doors as PD
        real = self._door("a0", 34.3, (100 + 34.3 * 1.125 * math.cos(math.radians(30)), 107 + 34.3 * 1.125 * math.sin(math.radians(30))))
        stub = self._door("a1", 17.4, (140.0 - 17.4 * 1.125 * 0.2, 107 + 17.4 * 1.125 * 0.97))
        got = PD._one_per_gap([stub, real])
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["leaves"], 1)
        self.assertEqual(got[0]["hinge"], "a0")
        self.assertEqual(got[0]["leaf_in"], 34.3)

    def test_two_equal_leaves_hinged_at_both_ends_are_still_a_pair(self):
        from lib import plan_doors as PD
        a = self._door("a0", 17.8, (118.0, 125.0))
        b = self._door("a1", 17.8, (122.0, 125.0))
        got = PD._one_per_gap([a, b])
        self.assertEqual((len(got), got[0]["leaves"], got[0]["hinge"]), (1, 2, "both"))

    def test_a_leaf_whose_free_end_is_not_a_leaf_length_from_its_hinge_is_refused(self):
        from lib import plan_doors as PD
        d = self._door("a1", 34.3, (100.0, 107.0 + 20.0))         # hinge at 140: its free end is 49 pt away, a leaf is 38.6
        d["leaf_free"] = [60.0, 107.0 + 20.0]                      # 82 pt from the hinge: a different line altogether
        self.assertEqual(PD._one_per_gap([d]), [])

    def test_an_arc_read_door_states_where_its_leaf_ends_not_zero(self):
        from lib import plan_doors as PD
        R = 40.5
        walls = [(0, 100, 100, 114), (140.5, 100, 300, 114)]
        pts = [(100 + R * math.cos(math.radians(i * 90 / 14)), 107 + R * math.sin(math.radians(i * 90 / 14))) for i in range(15)]
        arc = [{"items": [("l", pts[i], pts[i + 1]) for i in range(14)], "colour": (0, 0, 0), "width": 0.24, "filled": False,
                "rect": (100, 107, 140.5, 147.5)}]
        d = PD.find_doors(arc, walls, self.PPI, [(115.0, 150.0, 36.0, 84.0)])["doors"][0]
        self.assertNotEqual(d["leaf_free"], [0.0, 0.0])
        self.assertNotIn("_ppi", d)
        hx = d["a0"] if d["hinge"] == "a0" else d["a1"]
        self.assertAlmostEqual(math.hypot(d["leaf_free"][0] - hx, d["leaf_free"][1] - d["c"]), R, delta=3.0)


if __name__ == "__main__":
    unittest.main()
